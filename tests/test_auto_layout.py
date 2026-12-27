"""自动排版回归，使用随包原始画幅和模拟显示器，不接触用户桌面。"""
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image, ImageChops

import render
import wallpaper

SEED = Path(__file__).resolve().parents[1] / "seed"


def artwork(oid):
    metadata = (SEED / "meta" / f"{oid}.json").read_text(encoding="utf-8")
    return json.loads(metadata), SEED / "img" / f"{oid}_small.jpg"


@pytest.mark.parametrize("image, screen, expected", [
    ((1600, 900), (3840, 2160), "gallery"),
    ((600, 1000), (1080, 1920), "gallery"),
    ((1700, 1000), (2000, 1000), "gallery"),  # 上下裁剪后恰好保留 85%
    ((2000, 1000), (1700, 1000), "gallery"),  # 左右裁剪后恰好保留 85%
    ((1200, 900), (1920, 1080), "label"),  # 普通横幅更接近展签的图片区
    ((600, 1000), (1920, 1080), "column"),
    ((1000, 1000), (1920, 1080), "column"),
    ((1600, 900), (1080, 1920), "pedestal"),
    ((10000, 300), (1920, 1080), "pedestal"),
])
def test_auto_style(image, screen, expected):
    assert render.auto_style(image, screen) == expected


@pytest.mark.parametrize("image, screen", [
    ((1699, 1000), (2000, 1000)),
    ((2000, 1000), (1699, 1000)),
    ((970, 1000), (1030, 1000)),  # 即使裁剪量小，横竖方向仍然不同
])
def test_auto_avoids_cover_when_too_much_is_lost_or_orientation_differs(image, screen):
    assert render.auto_style(image, screen) in {"column", "pedestal"}


@pytest.mark.parametrize("oid, screen, expected", [
    (436548, (1280, 720), "column"),
    (436548, (660, 1000), "gallery"),
    (10799, (720, 1280), "pedestal"),
])
def test_auto_uses_the_actual_image_and_returns_the_rendered_style(oid, screen, expected):
    info, path = artwork(oid)
    canvas, used = render.render(info, "auto", screen, path)
    manual, _ = render.render(info, expected, screen, path)
    assert used == expected and canvas.size == screen
    assert ImageChops.difference(canvas.convert("RGB"), manual.convert("RGB")).getbbox() is None


def test_auto_respects_exif_orientation(tmp_path):
    # JPEG 存储为横图，按 EXIF 顺时针转 90° 后为竖幅。
    path = tmp_path / "rotated.jpg"
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (640, 360)).save(path, exif=exif.tobytes())
    info, _ = artwork(436548)
    assert render.render(info, "auto", (1280, 720), path)[1] == "column"


def test_explicit_and_random_styles_bypass_auto(monkeypatch):
    info, path = artwork(436548)
    choose = Mock(return_value="label")
    monkeypatch.setattr(render.random, "choice", choose)
    assert render.render(info, "poster", (1280, 720), path)[1] == "poster"
    choose.assert_not_called()
    assert render.render(info, "random", (1280, 720), path)[1] == "label"
    choose.assert_called_once()
    assert "auto" not in choose.call_args.args[0]


@pytest.mark.parametrize("command", [
    ["next"], ["set", "436548"], ["browse"], ["schedule", "--install", "--every", "4"],
])
def test_cli_defaults_to_auto_and_accepts_overrides(command, monkeypatch):
    handler = Mock()
    monkeypatch.setattr(wallpaper, "cmd_" + command[0], handler)
    monkeypatch.setattr(wallpaper, "setup_console", lambda: None)
    for option in (None, "auto", "random", "mono"):
        args = ["wallpaper", *command]
        if option:
            args.extend(["--style", option])
        monkeypatch.setattr(wallpaper.sys, "argv", args)
        wallpaper.main()
        assert handler.call_args.args[0].style == (option or "auto")


@pytest.mark.parametrize("mode, primary_style, secondary_style", [
    ("auto", "column", "gallery"),
    ("random", "mono", "mono"),
    ("label", "label", "label"),
])
def test_multi_monitor_styles_and_primary_output(
        mode, primary_style, secondary_style, tmp_path, monkeypatch):
    info, path = artwork(436548)
    # 主屏刻意放在前面，避免把最后渲染的副屏风格写入主屏历史。
    screens = [
        {"w": 1280, "h": 720, "primary": True},
        {"w": 660, "h": 1000, "primary": False},
    ]
    desktop = Mock()
    desktop.screen_size.return_value = (1280, 720)
    monkeypatch.setattr(wallpaper, "setter", desktop)
    monkeypatch.setattr(wallpaper, "monitors", lambda: screens)
    monkeypatch.setattr(wallpaper.met, "fetch_image", lambda info: str(path))
    monkeypatch.setattr(wallpaper, "OUT_DIR", str(tmp_path))
    choose = Mock(return_value="mono")
    monkeypatch.setattr(render.random, "choice", choose)

    paths, primary, used = wallpaper.make_wallpaper(info, mode)
    assert choose.call_count == (1 if mode == "random" else 0)
    assert len(paths) == 2
    assert used == primary_style and primary_style in Path(primary).name
    files = list(tmp_path.glob("*.jpg"))
    assert len(files) == 2
    for output in files:
        with Image.open(output) as image:
            if output == Path(primary):
                assert image.size == (1280, 720)
            else:
                assert image.size == (660, 1000)
                assert secondary_style in output.name
    desktop.set.assert_not_called()
