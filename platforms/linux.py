"""Linux 实现：按桌面环境尝试 gsettings / plasma-apply / feh，调度用 crontab。

⚠️ 未在真机实测，按各 DE 通用做法实现。
"""

import json
import os
import re
import shlex
import subprocess
from pathlib import Path

from .base import Scheduler, WallpaperSetter

CRON_MARKER = "# met-wallpaper"


def _desktop():
    session = (os.getenv("XDG_CURRENT_DESKTOP") or os.getenv("XDG_SESSION_DESKTOP")
               or os.getenv("DESKTOP_SESSION") or "").lower()
    if "kde" in session or "plasma" in session:
        return "kde"
    if "gnome" in session or session in ("ubuntu", "ubuntu-wayland", "unity"):
        return "gnome"
    return session


def _wayland():
    return os.getenv("XDG_SESSION_TYPE") == "wayland" or bool(os.getenv("WAYLAND_DISPLAY"))


def _run(*args, timeout=3):
    """工具缺失、会话不可用、超时等返回 None。成功的设置命令可返回空串。"""
    try:
        result = subprocess.run(list(args), capture_output=True, text=True, timeout=timeout)
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        return None
    if result.returncode == 0 and "failed to commit changes" not in result.stderr:
        return result.stdout
    return None


def _xrandr_size():
    # connected 行给出旋转后的几何尺寸，带 * 的模式行是旋转前的原始像素。
    text = _run("xrandr", "--current") or ""
    outputs = re.findall(r" connected (primary )?(\d+)x(\d+)[+-]\d+[+-]\d+", text)
    if outputs:
        _, width, height = max(outputs, key=lambda row: bool(row[0]))
        return int(width), int(height)
    mode = re.search(r"^\s+(\d+)x(\d+)\b.*\*", text, re.M)
    if mode:
        return int(mode[1]), int(mode[2])


def _wayland_size(desktop):
    if desktop == "kde":
        state = json.loads(_run("kscreen-doctor", "-j") or "{}")
        active = [o for o in state["outputs"] if o.get("enabled", True) and o.get("connected", True)]
        primary = min(active, key=lambda o: o.get("priority") or 999)
        size = primary["size"]  # KScreen 已应用旋转
        return size["width"], size["height"]
    if desktop == "gnome":
        service = "org.gnome.Mutter.DisplayConfig"
        raw = _run("busctl", "--user", "--json=short", "call", service,
                   "/org/gnome/Mutter/DisplayConfig", service, "GetCurrentState")
        # Mutter 将物理屏模式与逻辑屏方向分开存储。按连接器匹配，保留原生分辨率。
        _, monitors, logical, _ = json.loads(raw or "{}")["data"]
        primary = max(logical, key=lambda monitor: monitor[4])
        connector = primary[5][0][0]
        for spec, modes, _ in monitors:
            if spec[0] == connector:
                for mode in modes:
                    if mode[-1].get("is-current", {}).get("data"):
                        size = mode[1], mode[2]
                        return size[::-1] if primary[3] % 2 else size
    else:
        # wlroots 没有统一的主屏标志，优先选桌面原点所在的活动输出。
        text = _run("wlr-randr") or ""
        first = None
        for output in re.split(r"\n(?=\S)", text):
            mode = re.search(r"(\d+)x(\d+) px,.*\bcurrent\b", output)
            if not mode:
                continue
            size = int(mode[1]), int(mode[2])
            if re.search(r"Transform:\s*(?:flipped-)?(?:90|270)\b", output):
                size = size[::-1]
            if re.search(r"Position:\s*0,\s*0\b", output):
                return size
            first = first or size
        return first


class LinuxSetter(WallpaperSetter):
    name = "linux"

    def screen_size(self):
        if _wayland():
            try:
                size = _wayland_size(_desktop())
                if size and all(type(n) is int and n > 0 for n in size):
                    return size
            except (ValueError, KeyError, IndexError, TypeError, AttributeError):
                pass  # 不同桌面版本的输出可能不同，继续尝试 XWayland。
        size = _xrandr_size()
        return size if size and min(size) > 0 else (1920, 1080)

    def set(self, path):
        desktop = _desktop()
        path = Path(path).absolute()
        if desktop == "kde":
            return _run("plasma-apply-wallpaperimage", str(path), timeout=20) is not None
        if desktop == "gnome":
            schema = "org.gnome.desktop.background"
            keys = (_run("gsettings", "list-keys", schema) or "").splitlines()
            if "picture-uri" not in keys:
                return False
            # 旧版 GNOME 仅有浅色键。新版两套背景都必须成功。
            targets = ("picture-uri", "picture-uri-dark")
            return all(_run("gsettings", "set", schema, key, path.as_uri()) is not None
                       for key in targets if key in keys)
        if (not _wayland() and os.getenv("DISPLAY")
                and desktop in ("", "i3", "bspwm", "openbox", "awesome", "dwm")):
            return _run("feh", "--bg-fill", str(path), timeout=20) is not None
        return False


def open_image(path):
    """用系统默认图片查看器打开（预览用）。"""
    import subprocess
    subprocess.run(["xdg-open", path], check=False)


class LinuxScheduler(Scheduler):
    name = "linux"

    @staticmethod
    def _managed(line):
        # 只匹配本程序生成的行，保留路径或注释中含 met-wallpaper 的其他任务。
        return line.lstrip().startswith("0 */") and line.rstrip().endswith(" " + CRON_MARKER)

    def _crontab(self):
        r = subprocess.run(["crontab", "-l"], capture_output=True, text=True,
                           env={**os.environ, "LC_ALL": "C"})
        if r.returncode == 0:
            return r.stdout.splitlines()
        # 首次安装时允许没有任务表。其他读取错误不能当作空表覆盖。
        if r.returncode == 1 and not r.stdout and re.fullmatch(r"no crontab for \S+", r.stderr.strip()):
            return []
        raise OSError(r.stderr.strip() or f"crontab -l 退出码 {r.returncode}")

    def _update(self, job=None):
        try:
            current = self._crontab()
        except (OSError, UnicodeError) as exc:
            return False, f"无法读取 crontab，未修改任何任务：{exc}"
        lines = [line for line in current if not self._managed(line)]
        if job:
            lines.append(job)
        if lines == current:
            return True, ""
        try:
            r = subprocess.run(["crontab", "-"], input="".join(line + "\n" for line in lines),
                               capture_output=True, text=True)
        except (OSError, UnicodeError) as exc:
            return False, f"无法写入 crontab：{exc}"
        return r.returncode == 0, r.stderr

    def install(self, interval_hours, python, script, extra=""):
        # cron 会在 shell 解析命令之前处理百分号，包括引号内的百分号。
        command = shlex.join(self._next_argv(python, script, extra)).replace("%", r"\%")
        return self._update(f"0 */{interval_hours} * * * {command}  {CRON_MARKER}")

    def remove(self):
        return self._update()

    def status(self):
        try:
            return "已安装" if any(self._managed(line) for line in self._crontab()) else "未安装"
        except (OSError, UnicodeError) as exc:
            return f"无法读取 crontab：{exc}"
