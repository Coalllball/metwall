"""macOS 实现：AppKit 获取主屏、osascript 设置壁纸、LaunchAgent 定时轮换。"""

import os
import plistlib
import re
import subprocess
import tempfile
from functools import cached_property
from pathlib import Path
from subprocess import TimeoutExpired

from .base import Scheduler, WallpaperSetter

LABEL = "com.oldspirit.metwallpaper"
AGENT_DIR = os.path.expanduser("~/Library/LaunchAgents")
PLIST = os.path.join(AGENT_DIR, f"{LABEL}.plist")

# NSScreen.screens 的第一项是主屏，frame 已计入显示器旋转。用倍率还原像素。
_SCREEN = """
ObjC.import('AppKit')
const screen = $.NSScreen.screens.firstObject
const size = screen.frame.size
const scale = screen.backingScaleFactor
Math.round(size.width * scale) + 'x' + Math.round(size.height * scale)
"""
_SET_PICTURE = """
on run argv
    set imageFile to POSIX file (item 1 of argv)
    tell application "System Events" to set picture of every desktop to imageFile
end run
"""


def _profile_size(text):
    """AppKit 不可用时，优先识别 Main Display 标记和桌面实际方向。"""
    first = None
    for display in re.split(r"(?m)^\s*Resolution:\s*", text)[1:]:
        match = re.match(r"(\d+)\s*[x×]\s*(\d+)", display)
        if not match or re.search(r"Online:\s*No\b", display):
            continue
        width, height = map(int, match.groups())
        if not width or not height:
            continue
        ui = re.search(r"UI Looks like:\s*(\d+)\s*[x×]\s*(\d+)", display)
        if ui:
            if (int(ui[1]) < int(ui[2])) != (width < height):
                width, height = height, width
        elif width > height and re.search(r"Rotation:\s*(90|270)\b", display):
            width, height = height, width
        if re.search(r"Main Display:\s*Yes\b", display):
            return width, height
        first = first or (width, height)
    return first or (1920, 1080)


class MacSetter(WallpaperSetter):
    name = "macos"

    def screen_size(self):
        try:
            r = subprocess.run(["osascript", "-l", "JavaScript", "-e", _SCREEN],
                               capture_output=True, text=True, timeout=5)
            match = re.fullmatch(r"([1-9]\d*)x([1-9]\d*)", r.stdout.strip())
            if not r.returncode and match:
                return int(match[1]), int(match[2])
        except (OSError, TimeoutExpired):
            pass
        try:
            r = subprocess.run(["system_profiler", "SPDisplaysDataType"],
                               capture_output=True, text=True, timeout=10,
                               env=dict(os.environ, LC_ALL="C"))
            if not r.returncode:
                return _profile_size(r.stdout)
        except (OSError, TimeoutExpired):
            pass
        return 1920, 1080

    def set(self, path):
        # 文件名通过独立参数传入，双引号、反斜线和换行都不会改变脚本。
        try:
            r = subprocess.run(["osascript", "-e", _SET_PICTURE, os.fspath(path)],
                               capture_output=True, text=True, timeout=45)
            return r.returncode == 0
        except (OSError, TimeoutExpired):
            return False


def open_image(path):
    """用系统默认图片查看器打开（预览用）。"""
    subprocess.run(["open", path], check=False)


class MacScheduler(Scheduler):
    name = "macos"

    @staticmethod
    def _run(*args):
        return subprocess.run(["launchctl", *args], capture_output=True, text=True, timeout=12)

    @cached_property
    def _domain(self):
        uid = self._run("manageruid").stdout.strip()
        return f"gui/{uid}" if uid.isdecimal() else None

    def _loaded(self):
        r = (self._run("print", f"{self._domain}/{LABEL}") if self._domain
             else self._run("list", LABEL))
        if r.returncode == 0:
            return True
        if r.returncode in (3, 113) or "could not find service" in r.stderr.lower():
            return False
        raise OSError(r.stderr.strip() or f"launchctl 返回 {r.returncode}")

    def _activate(self, enable):
        if self._domain:
            r = (self._run("bootstrap", self._domain, PLIST) if enable
                 else self._run("bootout", f"{self._domain}/{LABEL}"))
        else:
            # 兼容无法查询登录域的系统。旧版 load 失败时仍可能返回 0。
            r = self._run("load" if enable else "unload", PLIST)
        if r.returncode or (not self._domain and r.stderr.strip()):
            raise OSError(r.stderr.strip() or f"launchctl 返回 {r.returncode}")

    @staticmethod
    def _write(data):
        tmp = tempfile.NamedTemporaryFile(dir=AGENT_DIR, delete=False)
        try:
            with tmp:
                tmp.write(data)
            os.replace(tmp.name, PLIST)
        finally:
            Path(tmp.name).unlink(missing_ok=True)

    def install(self, interval_hours, python, script, extra=""):
        data = plistlib.dumps({
            "Label": LABEL,
            "ProgramArguments": self._next_argv(python, script, extra),
            "StartInterval": interval_hours * 3600,
            "RunAtLoad": False,
        })
        path = Path(PLIST)
        try:
            os.makedirs(AGENT_DIR, exist_ok=True)
            previous = path.read_bytes() if path.exists() else None
            loaded = previous is not None and self._loaded()
            if loaded:
                self._activate(False)
        except (OSError, TimeoutExpired) as exc:
            return False, str(exc)
        try:
            self._write(data)
            self._activate(True)
        except (OSError, TimeoutExpired) as exc:
            # 首次失败不遗留会在登录时执行的任务；更新失败时恢复原任务。
            try:
                if previous is None:
                    path.unlink(missing_ok=True)
                else:
                    self._write(previous)
                    if loaded:
                        self._activate(True)
            except (OSError, TimeoutExpired) as restore:
                return False, f"{exc}，恢复旧配置失败: {restore}"
            return False, str(exc)
        return True, ""

    def remove(self):
        try:
            if self._loaded():
                self._activate(False)
            Path(PLIST).unlink(missing_ok=True)
            return True, ""
        except (OSError, TimeoutExpired) as exc:
            return False, str(exc)

    def status(self):
        if not os.path.exists(PLIST):
            return "未安装"
        try:
            if not self._domain:
                return "已配置（加载状态未确认）"
            return "已安装" if self._loaded() else "已配置但未加载"
        except (OSError, TimeoutExpired) as exc:
            return f"无法查询 LaunchAgent: {exc}"
