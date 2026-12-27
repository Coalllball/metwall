"""CLI 壁纸应用与历史记录。模拟取画、出图、桌面和存储。"""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import wallpaper


@pytest.fixture
def run(monkeypatch):
    first = {"objectID": 11, "title": "First"}
    target = {"objectID": 22, "title": "Second"}
    client = Mock()
    client.get_object.return_value = target
    client.random_artwork.return_value = target
    client.random_candidates.return_value = [first, target]
    client.summarize.return_value = dict(
        title="Example", artist="", date="", department="", medium="", description="", url="")
    monkeypatch.setattr(wallpaper, "met", client)
    monkeypatch.setattr(wallpaper, "store", Mock())
    monkeypatch.setattr(wallpaper, "setter", Mock())
    monkeypatch.setattr(wallpaper, "open_image", Mock())
    monkeypatch.setattr(wallpaper, "make_wallpaper",
                        Mock(return_value=(None, "output.jpg", "column")))

    def invoke(command, no_apply=False, answers=("2", "q")):
        monkeypatch.setattr("builtins.input", Mock(side_effect=answers))
        args = SimpleNamespace(object_id=22, pool="all", count=2, style="random", no_apply=no_apply)
        command(args)

    return invoke


@pytest.mark.parametrize("command", [wallpaper.cmd_set, wallpaper.cmd_next, wallpaper.cmd_browse])
def test_records_selected_work_and_actual_style(command, run):
    wallpaper.setter.set.return_value = True
    run(command)
    wallpaper.setter.set.assert_called_once_with("output.jpg")
    wallpaper.store.add_history.assert_called_once_with(22, "column")


@pytest.mark.parametrize("command", [wallpaper.cmd_set, wallpaper.cmd_next])
def test_generate_only_skips_desktop_and_history(command, run):
    run(command, no_apply=True)
    wallpaper.make_wallpaper.assert_called_once()
    wallpaper.setter.set.assert_not_called()
    wallpaper.store.add_history.assert_not_called()


def test_browse_preview_does_not_apply(run):
    run(wallpaper.cmd_browse, answers=("", "q"))
    wallpaper.open_image.assert_called_once()
    wallpaper.setter.set.assert_not_called()
    wallpaper.store.add_history.assert_not_called()


@pytest.mark.parametrize("command", [wallpaper.cmd_set, wallpaper.cmd_next, wallpaper.cmd_browse])
@pytest.mark.parametrize("result", [False, PermissionError("denied")])
def test_apply_failure_never_records_success(command, result, run, capsys):
    wallpaper.setter.set.side_effect = [result]
    if command is wallpaper.cmd_browse:
        run(command)  # 失败后仍可选择其他作品或输入 q。
    else:
        with pytest.raises(SystemExit) as failure:
            run(command)
        assert failure.value.code == 1
    wallpaper.setter.set.assert_called_once()
    wallpaper.store.add_history.assert_not_called()
    output = capsys.readouterr()
    assert "壁纸应用失败" in output.err and "output.jpg" in output.err
    assert "壁纸已应用" not in output.out


def test_history_write_failure_does_not_undo_success(run, capsys):
    wallpaper.setter.set.return_value = True
    wallpaper.store.add_history.side_effect = OSError("disk full")
    run(wallpaper.cmd_set)
    output = capsys.readouterr()
    assert "历史记录未能保存" in output.err
    assert "壁纸已应用" in output.out
