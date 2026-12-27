"""仅在 GitHub 托管 runner 上验证桌面适配，使用已安装 wheel 的种子作品。"""
import json
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

import render
from platforms import get_setter

SEED = Path(render.__file__).parent / "seed"
OUT = Path("preview").resolve()


def compose(oid, size, expected=None):
    info = json.loads((SEED / "meta" / f"{oid}.json").read_text(encoding="utf-8"))
    image = SEED / "img" / f"{oid}_small.jpg"
    canvas, style = render.render(info, "auto", size, image)
    assert canvas.size == size and (not expected or style == expected), (size, style, expected)
    path = OUT / f"{oid}-{size[0]}x{size[1]}-{style}.jpg"
    canvas.save(path, quality=95)
    print(f"- {path.name} 排版通过")
    return path


def check_x11(setter, path):
    assert setter.set(str(path)), "feh 设置失败"
    shot = path.with_suffix(".png")
    subprocess.run(["scrot", str(shot)], check=True, timeout=10)
    with Image.open(path) as source, Image.open(shot) as screen:
        assert screen.size == source.size
        # JPEG 解码器可能有舍入差异。空白屏幕或沿用上一张壁纸都不能通过。
        delta = ImageChops.difference(screen.convert("RGB"), source.convert("RGB"))
        error = max(ImageStat.Stat(delta).mean)
        assert error < 3, f"回读与壁纸不符，通道平均误差 {error:.2f}"
        print(f"- Xvfb 桌面回读通过，通道平均误差 {error:.2f}")


def main():
    if os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        sys.exit("只允许在 GitHub 托管 runner 中验证壁纸")
    setter = get_setter()
    actual = setter.screen_size()
    print(f"- {setter.name} 主屏适配器返回 {actual[0]}×{actual[1]}")
    OUT.mkdir(exist_ok=True)
    if setter.name == "linux":
        assert os.environ.get("DISPLAY") and sys.argv[1] == f"{actual[0]}x{actual[1]}"
        screens = [actual]
    elif setter.name == "macos":
        # macOS 不旋转宿主屏幕。先离线验证两种画幅，再按主屏尺寸真实应用一次。
        screens = [(1280, 720), (720, 1280)]
    else:
        sys.exit("仅支持 macOS 和 Linux Xvfb 验证")

    for size in screens:
        wide = size[0] > size[1]
        for oid, style in [(10799, "gallery" if wide else "pedestal"),
                           (436548, "column" if wide else "gallery")]:
            path = compose(oid, size, style)
            if setter.name == "linux":
                check_x11(setter, path)

    if setter.name == "macos":
        path = compose(10799, actual)
        print(f"- 设置前主屏壁纸为 {setter.current_path()}")
        success = setter.set(str(path))
        value = setter.current_path()
        print(f"- 设置后主屏壁纸为 {value}")
        assert success and value and path.samefile(value), f"未能确认主屏壁纸已切换为 {path}"
        print("- macOS 主屏壁纸路径回读通过")


if __name__ == "__main__":
    main()
