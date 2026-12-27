"""Dashboard 壁纸预览及应用回归。只用临时目录、随包小图和模拟桌面。"""
from io import BytesIO
from pathlib import Path
from shutil import copyfile
from unittest.mock import Mock

import pytest
import requests
from PIL import Image

pytest.importorskip("fastapi")
from fastapi import HTTPException

import met
import platforms
import store
from server import app as dashboard


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    monkeypatch.setattr(met, "META_DIR", str(tmp_path / "meta"))
    monkeypatch.setattr(met, "IMG_DIR", str(tmp_path / "img"))
    monkeypatch.setattr(dashboard, "WP_DIR", str(tmp_path / "wallpapers"))
    monkeypatch.setattr(store, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(store, "HISTORY", str(tmp_path / "history.json"))
    monkeypatch.setattr(requests, "get", lambda *a, **kw: pytest.fail("不应发起网络请求"))
    for folder, name in (("meta", "436970.json"), ("img", "436970_small.jpg")):
        (tmp_path / folder).mkdir()
        copyfile(Path(dashboard.SEED_DIR) / folder / name, tmp_path / folder / name)
    setter = Mock(spec=platforms.WallpaperSetter)
    setter.screen_size.return_value = (1280, 720)
    setter.set.return_value = True
    monkeypatch.setattr(platforms, "get_setter", lambda: setter)
    return setter


@pytest.mark.parametrize("screen, expected", [
    ((3840, 2160), (1440, 810)),
    ((1080, 1920), (810, 1440)),
    ((1024, 768), (1024, 768)),
    ((0, 0), (1280, 720)),
    ((1, 1), (1280, 720)),
])
def test_preview_is_offline_and_does_not_apply(desktop, screen, expected):
    desktop.screen_size.return_value = screen
    response = dashboard.api_preview(436970, "mono")
    assert response.media_type == "image/jpeg"
    with Image.open(BytesIO(response.body)) as preview:
        assert preview.format == "JPEG"
        assert preview.size == expected
        assert len(set(preview.getextrema())) == 1  # 真实黑白风格
    desktop.set.assert_not_called()
    assert not Path(dashboard.WP_DIR).exists()
    assert not Path(store.HISTORY).exists()


@pytest.mark.parametrize("exc", [FileNotFoundError("xrandr"), ValueError("invalid resolution")])
def test_preview_without_display_tool(desktop, exc):
    desktop.screen_size.side_effect = exc
    assert dashboard._preview_size() == (1280, 720)


@pytest.mark.parametrize("style", ["random", "nonexistent"])
def test_preview_requires_concrete_style(desktop, style):
    with pytest.raises(HTTPException) as error:
        dashboard.api_preview(1, style)
    assert error.value.status_code == 400


def test_missing_image_is_not_a_server_error(desktop, monkeypatch):
    monkeypatch.setattr(met, "get_object", lambda oid: {"objectID": oid})
    for endpoint in (dashboard.api_preview, dashboard.api_apply):
        with pytest.raises(HTTPException) as error:
            endpoint(1)
        assert error.value.status_code == 400
    desktop.set.assert_not_called()


def test_offline_apply_reports_download_error(desktop, monkeypatch):
    monkeypatch.setattr(met, "fetch_image", Mock(side_effect=requests.Timeout()))
    with pytest.raises(HTTPException) as error:
        dashboard.api_apply(436970)
    assert error.value.status_code == 503
    desktop.set.assert_not_called()
    assert not store.list_history()


@pytest.mark.parametrize("name", ["xxx.jpg", "1.jpg.png", "42", "0.jpg", "-2_small.jpg"])
def test_reject_malformed_image_names(desktop, name):
    with pytest.raises(HTTPException) as error:
        dashboard.media_img(name)
    assert error.value.status_code == 404


@pytest.mark.parametrize("success", [True, False])
def test_history_only_after_success(desktop, success):
    img = Path(met.IMG_DIR)
    copyfile(img / "436970_small.jpg", img / "436970.jpg")
    desktop.set.return_value = success
    if success:
        result = dashboard.api_apply(436970, "column")
        assert result["ok"] and result["style"] == "column"
        assert store.list_history()[0]["style"] == "column"
    else:
        with pytest.raises(HTTPException) as error:
            dashboard.api_apply(436970, "column")
        assert error.value.status_code == 500
        assert not store.list_history()
    desktop.set.assert_called_once_with(str(Path(dashboard.WP_DIR) / "436970_column.jpg"))


def test_history_write_failure_does_not_report_failed_apply(desktop, monkeypatch):
    img = Path(met.IMG_DIR)
    copyfile(img / "436970_small.jpg", img / "436970.jpg")
    monkeypatch.setattr(store, "add_history", Mock(side_effect=OSError("disk full")))
    result = dashboard.api_apply(436970, "gallery")
    assert result["ok"] and "历史" in result["warning"]
    desktop.set.assert_called_once()


def test_auto_preview_and_apply_match(desktop):
    img = Path(met.IMG_DIR)
    copyfile(img / "436970_small.jpg", img / "436970.jpg")
    response = dashboard.api_preview(436970)
    assert response.headers["X-Wallpaper-Style"] == "column"
    desktop.set.assert_not_called()
    assert dashboard.api_apply(436970)["style"] == "column"
    assert store.list_history()[0]["style"] == "column"
