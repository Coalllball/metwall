"""macOS 模拟测试，系统程序均替换为 mock，LaunchAgent 文件只写临时目录。"""
import plistlib
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
from unittest.mock import Mock

import pytest

from platforms import macos


def result(stdout="", code=0, stderr=""):
    return CompletedProcess([], code, stdout, stderr)


@pytest.fixture
def run(monkeypatch, tmp_path):
    monkeypatch.setattr(macos, "AGENT_DIR", str(tmp_path))
    monkeypatch.setattr(macos, "PLIST", str(tmp_path / "test.plist"))
    process = Mock()
    monkeypatch.setattr(macos.subprocess, "run", process)
    return process


def test_primary_screen_from_appkit(run):
    run.return_value = result("1800x2880\n")
    assert macos.MacSetter().screen_size() == (1800, 2880)
    assert run.call_count == 1
    assert "backingScaleFactor" in run.call_args.args[0][-1]


@pytest.mark.parametrize("mode, expected", [
    ("Resolution: 3840 x 2160 Retina\nUI Looks like: 1080 x 1920", (2160, 3840)),
    ("Resolution: 3840 x 2160\nRotation: 90", (2160, 3840)),
    ("Resolution: 1080 × 1920\nRotation: 270", (1080, 1920)),
    ("Resolution: 2560 x 1440\nRotation: Supported", (2560, 1440)),
])
def test_profiler_selects_main_and_avoids_double_rotation(run, mode, expected):
    output = f"External:\nResolution: 1920 x 1080\nOnline: Yes\nMain:\n{mode}\nMain Display: Yes"
    run.side_effect = [result(code=1), result(output)]
    assert macos.MacSetter().screen_size() == expected
    assert run.call_args.kwargs["env"]["LC_ALL"] == "C"


def test_no_screen_tools(run):
    run.side_effect = [FileNotFoundError(), TimeoutExpired("system_profiler", 10)]
    assert macos.MacSetter().screen_size() == (1920, 1080)


def test_path_never_becomes_script_source(run, monkeypatch):
    path = '/Users/A B/艺术 "宁静"\\photo.jpg'
    sleep = Mock()
    monkeypatch.setattr(macos.time, "sleep", sleep)
    run.side_effect = [result(), result("/old.jpg\n"), result(path + "\n")]
    assert macos.MacSetter().set(path)
    command = run.call_args_list[0].args[0]
    assert command[:4] == ["osascript", "-l", "JavaScript", "-e"]
    assert "argv[0]" in command[4] and path not in command[4]
    assert command[5:] == [path]
    assert "desktopImageURLForScreen" in run.call_args.args[0][-1]
    sleep.assert_called_once()


def test_current_path_unavailable(run):
    run.side_effect = [result("undefined\n"), result(code=1)]
    assert macos.MacSetter().current_path() is None


def test_events_compatibility_when_appkit_unavailable(run):
    path = "/Users/Shared/My Art.jpg"
    run.side_effect = [result(code=1), result(), result(code=1), result(path + "\n")]
    assert macos.MacSetter().set(path)
    command = run.call_args_list[1].args[0]
    assert command[:2] == ["osascript", "-e"]
    assert "item 1 of argv" in command[2] and path not in command[2]
    assert command[3:] == [path]


def test_same_basename_in_other_directory_is_not_success(run, monkeypatch):
    monkeypatch.setattr(macos.time, "monotonic", Mock(side_effect=[1, 8, 9, 16]))
    run.side_effect = [result(), result("/other/wall.jpg\n")] * 2
    assert not macos.MacSetter().set("/correct/wall.jpg")


@pytest.mark.parametrize("failure", [result(code=1), TimeoutExpired("osascript", 45)])
def test_wallpaper_failure_is_reported(run, failure):
    run.side_effect = [failure, failure]
    assert not macos.MacSetter().set("/image.jpg")


def test_frozen_launch_agent_and_remove(run):
    agent = macos.MacScheduler()
    path = Path(macos.PLIST)
    app = "/Applications/Met Wallpaper.app/Contents/MacOS/Met Wallpaper"
    run.side_effect = [result("501\n"), result(), result(), result(), result()]
    assert agent.install(3, app, None, "--style column --pool favorites")[0]
    data = plistlib.loads(path.read_bytes())
    assert data["ProgramArguments"] == [app, "next", "--style", "column", "--pool", "favorites"]
    assert data["StartInterval"] == 10800
    assert run.call_args.args[0] == ["launchctl", "bootstrap", "gui/501", macos.PLIST]
    assert agent.status() == "已安装"
    assert agent.remove()[0]
    assert run.call_args.args[0] == ["launchctl", "bootout", f"gui/501/{macos.LABEL}"]
    assert not path.exists()


def test_failed_initial_install_has_no_login_side_effect(run):
    run.side_effect = [result("501"), result(code=5, stderr="bootstrap failed")]
    ok, error = macos.MacScheduler().install(2, "/app", None)
    assert not ok and "bootstrap failed" in error
    assert not Path(macos.PLIST).exists()


def test_failed_update_restores_previous_job(run):
    path = Path(macos.PLIST)
    path.write_bytes(b"previous")
    run.side_effect = [result("501"), result(), result(), result(code=5, stderr="failed"), result()]
    assert not macos.MacScheduler().install(8, "/app", None)[0]
    assert [call.args[0][1] for call in run.call_args_list] == [
        "manageruid", "print", "bootout", "bootstrap", "bootstrap"]
    assert path.read_bytes() == b"previous"


def test_failed_remove_keeps_previous_config(run):
    path = Path(macos.PLIST)
    path.write_bytes(b"previous")
    run.side_effect = [result("501"), result(), result(code=1, stderr="denied")]
    assert not macos.MacScheduler().remove()[0]
    assert path.read_bytes() == b"previous"


def test_unloaded_config_can_be_removed(run):
    path = Path(macos.PLIST)
    path.write_bytes(b"previous")
    run.side_effect = [result("501"), result(code=113), result(code=113)]
    scheduler = macos.MacScheduler()
    assert scheduler.status() == "已配置但未加载"
    assert scheduler.remove()[0]
    assert not path.exists()
