"""通过 ASGI 路由跑完整面板流程，使用临时数据目录、随包图片和模拟桌面。"""
import asyncio
import json
from importlib.util import find_spec, module_from_spec
from io import BytesIO
from pathlib import Path
from shutil import copyfile
from unittest.mock import Mock

import pytest
import requests
from PIL import Image

pytest.importorskip("fastapi")

import library
import met
import notes
import platforms
import store

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def desktop(monkeypatch):
    setter = Mock(spec=platforms.WallpaperSetter)
    setter.screen_size.return_value = (1280, 720)
    setter.set.return_value = True
    monkeypatch.setattr(platforms, "get_setter", lambda: setter)
    return setter


@pytest.fixture
async def request_api(tmp_path, monkeypatch, desktop):
    monkeypatch.setattr(met, "CACHE", str(tmp_path))
    monkeypatch.setattr(met, "META_DIR", str(tmp_path / "meta"))
    monkeypatch.setattr(met, "IMG_DIR", str(tmp_path / "img"))
    monkeypatch.setattr(library, "DB", str(tmp_path / "library.db"))
    monkeypatch.setattr(store, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(store, "FAVORITES", str(tmp_path / "favorites.json"))
    monkeypatch.setattr(store, "HISTORY", str(tmp_path / "history.json"))
    monkeypatch.setattr(notes, "CONFIG", str(tmp_path / "config.json"))
    monkeypatch.setattr(notes, "NOTES_DIR", str(tmp_path / "notes"))
    monkeypatch.setattr(requests.Session, "request", lambda *a, **kw: pytest.fail("禁止联网"))

    # 静态目录在挂载时绑定路径。用隔离的模块实例，确保成品路由只读取临时目录。
    spec = find_spec("server.app")
    dashboard = module_from_spec(spec)
    spec.loader.exec_module(dashboard)
    monkeypatch.setattr(dashboard, "_start_prefetch", lambda *args: False)
    app = dashboard.app

    async def request(url, method="GET", *, data=None, status=200, mime=None):
        """直接发送 ASGI HTTP 消息，无需开放端口或引入额外 HTTP 客户端。"""
        path, _, query = url.partition("?")
        scope = {
            "asgi": {"version": "3.0", "spec_version": "2.4"},
            "type": "http", "http_version": "1.1", "method": method, "scheme": "http",
            "path": path, "root_path": "", "query_string": query.encode(),
            "headers": [(b"host", b"localhost"), (b"content-type", b"application/json")],
        }
        messages = []
        delivered = False
        finished = asyncio.Event()

        async def receive():
            # 请求体只投递一次。框架等待客户端断线时必须让出事件循环。
            nonlocal delivered
            if delivered:
                await finished.wait()
                return {"type": "http.disconnect"}
            delivered = True
            return {"type": "http.request", "body": json.dumps(data).encode() if data else b"",
                    "more_body": False}

        async def send(message):
            messages.append(message)
            if message["type"] == "http.response.body" and not message.get("more_body"):
                finished.set()

        await app(scope, receive, send)
        start, *chunks = messages
        body = b"".join(chunk["body"] for chunk in chunks)
        assert start["status"] == status, (url, body[:200])
        content_type = dict(start["headers"])[b"content-type"].decode().split(";")[0]
        if mime:
            assert content_type == mime
        return json.loads(body) if content_type == "application/json" else body

    async with app.router.lifespan_context(app):
        yield request


async def test_home_and_featured_use_packaged_assets(request_api):
    home = await request_api("/", mime="text/html")
    assert b"/app.js" in home
    for asset in ("app.js", "common.js", "detail.js", "style.css", "icons.svg"):
        assert await request_api("/" + asset)

    featured = (await request_api("/api/featured"))["cards"]
    assert len(featured) == len({c["id"] for c in featured}) >= 2
    for card in featured:
        assert card["cached"] and card["title"]
        thumbnail = await request_api(card["thumb"], mime="image/jpeg")
        with Image.open(BytesIO(thumbnail)) as image:
            assert image.width > image.height
            assert card["ratio"] == round(image.width / image.height, 4)

    # 定制种子包缺少单件作品时，精选仍能显示其他作品。
    Path(met._meta_path(featured[0]["id"])).write_text("{}", encoding="utf-8")
    assert (await request_api("/api/featured"))["cards"] == featured[1:]


async def test_browse_and_request_validation(request_api):
    batch = (await request_api("/api/candidates?count=2"))["cards"]
    ids = [card["id"] for card in batch]
    assert len(set(ids)) == 2
    await request_api("/api/seen", "POST", data={"ids": ids})
    assert set(library.seen_ids()) >= set(ids)
    query = ",".join(map(str, ids))
    following = (await request_api("/api/candidates?count=2&exclude=" + query))["cards"]
    assert following and all(card["id"] not in ids for card in following)

    for invalid in ("count=0", "count=61", "exclude=not-an-id"):
        await request_api("/api/candidates?" + invalid, status=422)
    await request_api("/api/search?q=" + "a" * 201, status=422)
    await request_api("/api/seen", "POST", data={"ids": [False]}, status=422)
    await request_api("/api/favorites/0", "POST", status=422)
    await request_api("/api/favorites/1000000000000000000", "POST", status=422)
    await request_api("/api/history?limit=201", status=422)


async def test_search_save_and_remove(request_api, monkeypatch):
    result = await request_api("/api/search?local=true&q=Goya")
    card = result["cards"][0]
    oid = card["id"]
    assert result["local"] and "Goya" in card["artist"]
    favorite = f"/api/favorites/{oid}"
    assert (await request_api(favorite, "POST"))["ok"]
    with monkeypatch.context() as isolated:
        metadata = Mock(side_effect=AssertionError("收藏计数不应获取元数据"))
        isolated.setattr(met, "_meta_path", metadata)
        assert await request_api("/api/favorites?ids_only=true") == {"ids": [oid]}
        metadata.assert_not_called()

    assert (await request_api("/api/favorites"))["items"][0]["title"] == card["title"]
    assert (await request_api(f"/api/work/{oid}"))["favorite"]
    assert (await request_api(favorite, "DELETE"))["ok"]
    assert not (await request_api(f"/api/work/{oid}"))["favorite"]
    assert await request_api("/api/favorites?ids_only=true") == {"ids": []}


async def test_cli_entries_without_cache_remain_accessible(request_api, monkeypatch):
    # CLI 只写了 ID，或用户清理过图片缓存。列表不等待 Met 即可展示和移除。
    oid = 12345
    store.add_favorite(oid)
    store.add_history(oid, "mono")
    favorite = (await request_api("/api/favorites"))["items"][0]
    assert favorite["id"] == oid and str(oid) in favorite["title"]
    assert not favorite["cached"] and favorite["thumb"] == f"/media/img/{oid}_small.jpg"
    history = (await request_api("/api/history"))["items"][0]
    assert history["id"] == oid and history["style"] == "mono"

    # 打开详情时才尝试联网。首次失败后允许重试，获得元数据后，无小图也能显示标题。
    info = {**met.get_object(436970), "objectID": oid}
    source = Mock(side_effect=[requests.Timeout(), info])
    monkeypatch.setattr(met, "_get", source)
    await request_api(f"/api/work/{oid}", status=503)
    details = await request_api(f"/api/work/{oid}")
    assert details["title"] == info["title"] and details["favorite"]
    favorite = (await request_api("/api/favorites"))["items"][0]
    assert favorite["title"] == info["title"] and not favorite["cached"]
    assert (await request_api("/api/history"))["items"][0]["title"] == info["title"]
    assert source.call_count == 2

    # 损坏的缓存也不能使收藏无法取消。
    Path(met._meta_path(oid)).write_text("{", encoding="utf-8")
    assert (await request_api("/api/favorites"))["items"][0]["id"] == oid
    assert (await request_api(f"/api/favorites/{oid}", "DELETE"))["ok"]
    assert not store.list_favorites()


async def test_preview_apply_and_revisit(request_api, desktop):
    oid = (await request_api("/api/featured"))["cards"][0]["id"]
    assert "column" in (await request_api("/api/styles"))["styles"]
    preview = await request_api(f"/api/preview/{oid}?style=column", mime="image/jpeg")
    with Image.open(BytesIO(preview)) as image:
        assert image.size == desktop.screen_size.return_value
    desktop.set.assert_not_called()
    assert not (await request_api("/api/history"))["items"]

    # 用随包图片模拟已缓存的原图，保留真实排版、成品写入、历史和文件路由。
    info = met.get_object(oid)
    copyfile(met._img_path(info, small=True), met._img_path(info))
    result = await request_api(f"/api/apply/{oid}?style=column", "POST")
    assert result["ok"] and result["style"] == "column"
    desktop.set.assert_called_once()
    wallpaper = await request_api(result["wallpaper"], mime="image/jpeg")
    assert wallpaper == Path(desktop.set.call_args.args[0]).read_bytes()
    history = (await request_api("/api/history"))["items"]
    assert [(item["id"], item["style"]) for item in history] == [(oid, "column")]
    assert history[0]["time"]
