"""Linux 桌面输出模拟。不得向运行测试的机器发送任何桌面命令。"""

import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from platforms import linux


def response(stdout="", code=0, stderr=""):
    return SimpleNamespace(returncode=code, stdout=stdout, stderr=stderr)


@pytest.fixture
def desktop(monkeypatch):
    for key in ("DISPLAY", "WAYLAND_DISPLAY", "XDG_SESSION_TYPE", "XDG_CURRENT_DESKTOP",
                "DESKTOP_SESSION", "XDG_SESSION_DESKTOP"):
        monkeypatch.delenv(key, raising=False)
    run = Mock(return_value=response())
    monkeypatch.setattr(linux.subprocess, "run", run)
    return linux.LinuxSetter(), run


def test_x11_rotated_primary_after_secondary(desktop):
    setter, run = desktop
    run.return_value = response(
        "HDMI-1 connected 1920x1080-1920+0\n   1920x1080 60.00*+\n"
        "DP-2 connected primary 1440x2560+0+0 left\n   2560x1440 60.00*+\n"
    )
    assert setter.screen_size() == (1440, 2560)


@pytest.mark.parametrize("error", [FileNotFoundError(), subprocess.TimeoutExpired("xrandr", 3)])
def test_no_display_tools(desktop, error):
    setter, run = desktop
    run.side_effect = error
    assert setter.screen_size() == (1920, 1080)
    assert not setter.set("wall.jpg")


def test_kde_wayland_uses_active_primary_size(desktop, monkeypatch):
    setter, run = desktop
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    run.return_value = response(json.dumps({"outputs": [
        {"enabled": False, "priority": 1},
        {"priority": 2, "size": {"width": 1920, "height": 1080}},
        {"priority": 1, "size": {"width": 1080, "height": 1920}, "rotation": 2},
    ]}))
    assert setter.screen_size() == (1080, 1920)
    assert run.call_args.args[0] == ["kscreen-doctor", "-j"]


def test_gnome_wayland_rotated_primary(desktop, monkeypatch):
    setter, run = desktop
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    current = {"is-current": {"type": "b", "data": True}}
    monitors = [
        [["HDMI"], [["a", 1024, 768, current]], {}],
        [["DP"], [["b", 1920, 1080, {}], ["c", 3840, 2160, current]], {}],
    ]
    logical = [[0, 0, 1, 0, False, [["HDMI"]], {}], [1024, 0, 2, 3, True, [["DP"]], {}]]
    run.return_value = response(json.dumps({"data": [1, monitors, logical, {}]}))
    assert setter.screen_size() == (2160, 3840)
    assert run.call_args.args[0][-1] == "GetCurrentState"


def test_wayland_falls_back_to_xwayland(desktop, monkeypatch):
    setter, run = desktop
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    run.side_effect = [response("unexpected"), response("XWAYLAND0 connected 2560x1440+0+0")]
    assert setter.screen_size() == (2560, 1440)


def test_wlroots_origin_and_transform(desktop, monkeypatch):
    setter, run = desktop
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-1")
    run.return_value = response(
        "DP-1\n  1920x1080 px, 60 Hz (current)\n  Position: -1920,0\n"
        "DP-2\n  3840x2160 px, 60 Hz (preferred, current)\n  Position: 0,0\n  Transform: 90"
    )
    assert setter.screen_size() == (2160, 3840)
    assert not setter.set("wall.jpg")
    assert run.call_count == 1


@pytest.mark.parametrize("dark_error", [False, True])
def test_gnome_sets_both_schemes_and_escapes_path(desktop, monkeypatch, tmp_path, dark_error):
    setter, run = desktop
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")
    path = tmp_path / "a #1.jpg"
    run.side_effect = [response("picture-uri\npicture-uri-dark\n"), response(), response(code=int(dark_error))]
    assert setter.set(path) is not dark_error
    assert [call.args[0][-2:] for call in run.call_args_list[1:]] == [
        ["picture-uri", path.as_uri()], ["picture-uri-dark", path.as_uri()],
    ]


def test_gnome_legacy_dconf_failure(desktop, monkeypatch):
    setter, run = desktop
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    run.side_effect = [response("picture-uri\n"), response(stderr="failed to commit changes to dconf")]
    assert not setter.set("wall.jpg")
    assert run.call_count == 2


def test_gnome_missing_schema_does_not_try_other_desktops(desktop, monkeypatch):
    setter, run = desktop
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    run.return_value = response(code=1)
    assert not setter.set("wall.jpg")
    assert run.call_count == 1


@pytest.mark.parametrize("name,tool", [("KDE", "plasma-apply-wallpaperimage"), ("i3", "feh")])
def test_uses_only_active_desktop_tool(desktop, monkeypatch, name, tool):
    setter, run = desktop
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", name)
    monkeypatch.setenv("DISPLAY", ":1")
    assert setter.set("wall.jpg")
    assert run.call_args.args[0][0] == tool
    run.side_effect = FileNotFoundError()
    assert not setter.set("wall.jpg")
    assert run.call_count == 2
