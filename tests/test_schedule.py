"""仅检查生成的命令与临时 plist，所有系统调度命令都用模拟调用。"""
import os
import plistlib
import shlex
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import wallpaper
from platforms import linux, macos, windows


@pytest.fixture(params=[False, True], ids=["source", "frozen"])
def install(request, tmp_path, monkeypatch):
    program = str(tmp_path / "Met Wallpaper")
    script = str(tmp_path / "Source files" / "wallpaper.py")
    monkeypatch.setattr(wallpaper.sys, "frozen", request.param, raising=False)
    monkeypatch.setattr(wallpaper.sys, "executable", program)
    monkeypatch.setattr(wallpaper, "__file__", script)
    monkeypatch.setattr(windows, "user_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(macos, "AGENT_DIR", str(tmp_path))
    monkeypatch.setattr(macos, "PLIST", str(tmp_path / "test.plist"))
    run = Mock(return_value=SimpleNamespace(returncode=0, stdout="@daily unrelated\n", stderr=""))
    for module in (windows, linux, macos):
        monkeypatch.setattr(module, "subprocess", SimpleNamespace(run=run))

    def invoke(scheduler):
        monkeypatch.setattr(wallpaper, "get_scheduler", lambda: scheduler)
        wallpaper.cmd_schedule(SimpleNamespace(
            install=True, remove=False, every=4, style="column", pool="favorites", avoid_recent=12,
        ))
        paths = [program] if request.param else [program, os.path.abspath(script)]
        options = ["next", "--style", "column", "--pool", "favorites", "--avoid-recent", "12"]
        return run, paths, options

    return invoke


def test_cron_preserves_paths_and_other_jobs(install):
    run, paths, options = install(linux.LinuxScheduler())
    write = next(c for c in run.call_args_list if c.args[0] == ["crontab", "-"])
    existing, job = write.kwargs["input"].splitlines()
    assert existing == "@daily unrelated"
    assert shlex.split(job, comments=True) == ["0", "*/4", "*", "*", "*", *paths, *options]


@pytest.fixture
def cron(monkeypatch):
    run = Mock()
    monkeypatch.setattr(linux, "subprocess", SimpleNamespace(run=run))
    return linux.LinuxScheduler(), run


@pytest.mark.parametrize("failure", [
    SimpleNamespace(returncode=1, stdout="", stderr="permission denied"),
    SimpleNamespace(returncode=1, stdout="@daily unrelated", stderr="no crontab for tester"),
    FileNotFoundError("crontab"),
])
def test_cron_read_error_never_overwrites_jobs(cron, failure):
    scheduler, run = cron
    run.side_effect = [failure, failure, failure]
    for ok, message in (scheduler.install(4, "/app", None), scheduler.remove()):
        assert not ok and "无法读取 crontab" in message
    assert "无法读取 crontab" in scheduler.status()
    assert all(call.args[0] == ["crontab", "-l"] for call in run.call_args_list)


def test_cron_first_install_accepts_missing_table(cron):
    scheduler, run = cron
    run.side_effect = [
        SimpleNamespace(returncode=1, stdout="", stderr="no crontab for tester\n"),
        SimpleNamespace(returncode=0, stderr=""),
    ]
    assert scheduler.install(4, "/app", None)[0]
    read, write = run.call_args_list
    assert read.kwargs["env"]["LC_ALL"] == "C"
    assert write.kwargs["input"] == "0 */4 * * * /app next  # met-wallpaper\n"


def test_cron_remove_keeps_similarly_named_jobs_and_comments(cron):
    scheduler, run = cron
    other = "# met-wallpaper\n0 */2 * * * /backup/met-wallpaper\n@daily backup # met-wallpaper-backup\n"
    old = "0 */4 * * * /app next --style gallery  # met-wallpaper\n"
    run.side_effect = [
        SimpleNamespace(returncode=0, stdout=other + old),
        SimpleNamespace(returncode=0, stderr=""),
        SimpleNamespace(returncode=0, stdout=other),
        SimpleNamespace(returncode=0, stdout=other),
    ]
    assert scheduler.remove()[0]
    assert run.call_args.kwargs["input"] == other
    assert scheduler.status() == "未安装"
    assert scheduler.remove()[0]
    assert run.call_args.args[0] == ["crontab", "-l"]


def test_launch_agent_uses_separate_arguments(install):
    run, paths, options = install(macos.MacScheduler())
    with open(macos.PLIST, "rb") as f:
        plist = plistlib.load(f)
    assert plist["ProgramArguments"] == paths + options
    assert plist["StartInterval"] == 4 * 3600
    assert run.call_args.args[0] == ["launchctl", "load", macos.PLIST]


def test_schtasks_keeps_outer_quotes_and_log(install):
    run, paths, options = install(windows.WindowsScheduler())
    command = run.call_args_list[0].args[0]
    assert command[command.index("/MO") + 1] == "4"
    program = " ".join(f'"{p}"' for p in paths)
    log = os.path.join(windows.user_data_dir(), "metwall", "cache", "schedule.log")
    assert command[command.index("/TR") + 1] == f'cmd /c "{program} {" ".join(options)} > "{log}" 2>&1"'


@pytest.mark.parametrize("hours", [0, -1])
def test_reject_non_positive_interval(hours, monkeypatch):
    scheduler = Mock()
    monkeypatch.setattr(wallpaper, "get_scheduler", lambda: scheduler)
    with pytest.raises(SystemExit, match="--every"):
        wallpaper.cmd_schedule(SimpleNamespace(install=True, remove=False, every=hours))
    scheduler.install.assert_not_called()
