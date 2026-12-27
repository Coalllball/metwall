"""Web dashboard 后端：FastAPI 单体。

数据层全部复用 met.py / store.py / render.py，本文件只做 HTTP 壳。
启动：wallpaper serve（或 uvicorn server.app:app）
"""
import json
import os
import re
import threading
import time
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, TimeoutError, as_completed
from contextlib import asynccontextmanager
from typing import Annotated

import requests
from fastapi import FastAPI, HTTPException, Path, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

import library
import met
import notes
import render
import store

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
WP_DIR = os.path.join(met.CACHE, "wallpapers")
SEED_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "seed")


@asynccontextmanager
async def lifespan(app):
    """启动时准备好本地资源，导入模块不写磁盘、不联网。"""
    os.makedirs(WP_DIR, exist_ok=True)
    met.init_from_seed(os.path.abspath(SEED_DIR))
    cached = _init_library()
    if cached < 24:
        _start_prefetch(24 - cached)
    yield


app = FastAPI(title="Met Wallpaper Dashboard", version="0.1.0", lifespan=lifespan)


# ── API ─────────────────────────────────────────────────────
def _img_ratio(info):
    """作品图宽高比：库里查，无则从文件懒读并记录。"""
    oid = info["objectID"]
    r = library.ratio(oid)
    if r:
        return r
    try:
        p = met._img_path(info, small=True)
        if p and os.path.exists(p):
            from PIL import Image as _I
            with _I.open(p) as im:
                r = round(im.width / im.height, 4)
                library.set_ratio(oid, r)
    except Exception:
        pass
    return r or 4 / 3


def _card(info, cached=False, group=None):
    oid = info["objectID"]
    s = met.summarize(info)
    return {
        "id": oid,
        "title": s["title"],
        "artist": s["artist"],
        "date": s["date"],
        "department": s["department"],
        "medium": s["medium"],
        "thumb": f"/media/img/{oid}_small.jpg",
        "image": f"/media/img/{oid}.jpg",
        "cached": cached,
        "ratio": _img_ratio(info) if cached else 4 / 3,
        "group": group or {"count": 1, "ids": [oid]},
    }


def _group_by_title(rows):
    """(id, title, artist) 行按 (标题, 作者) 分组：同标题且同作者并一组（堆叠）。

    同标题不同作者（如不同画家的《天使报喜》）是不同作品，不并组。
    组代表 = 第一个（最新入库）。
    """
    groups = {}
    for oid, title, artist in rows:
        key = (title or f"#{oid}", artist or "")
        groups.setdefault(key, []).append(oid)
    return groups


def _local_metadata(oid):
    """只读本地元数据。CLI 收藏和历史可能有元数据但尚未下载小图。"""
    try:
        with open(met._meta_path(oid), encoding="utf-8") as f:
            info = json.load(f)
        if not isinstance(info, dict) or info.get("objectID") != oid or not info.get("title"):
            return None
        fields = ("title", "artistDisplayName", "description", "primaryImage", "primaryImageSmall")
        if all(isinstance(info.get(field) or "", str) for field in fields):
            return info
    except (OSError, ValueError):
        pass
    return None


def _has_thumbnail(info):
    try:
        return os.path.isfile(met._img_path(info, small=True) or "")
    except ValueError:  # 旧缓存中的图片 URL 格式有误
        return False


def _cached_info(oid):
    """浏览和精选只显示元数据及小图都在本地的作品。"""
    info = _local_metadata(oid)
    return info if info and _has_thumbnail(info) else None


def _saved_card(oid):
    """不联网补齐列表。只有编号的作品也能查看详情、按需取图或取消收藏。"""
    info = _local_metadata(oid)
    if info:
        return _card(info, cached=_has_thumbnail(info))
    card = _card({"objectID": oid, "title": f"藏品 #{oid}"})
    card["artist"] = ""  # 尚未加载艺术家信息，不能表示为佚名。
    return card


def _interleave(groups):
    """多部门轮询交错（用于分隔符池，防尾部同部门扎堆）。"""
    g = defaultdict(deque)
    for c in groups:
        g[c.get("department", "")].append(c)
    keys = sorted(g, key=lambda k: -len(g[k]))
    out = []
    while any(g[k] for k in keys):
        for k in keys:
            if g[k]:
                out.append(g[k].popleft())
    return out


def _diversify(cards, max_same=3):
    """打散：最大组均匀切段，其他部门作分隔符插入（对标平台显式多样化）。

    例：12 张 Asian Art + 4 张其他 → A A A E A A A E A A A E A A A E（3 连封顶）。
    分隔符剩余部分先做部门轮询交错，避免尾部同部门扎堆。
    空列表直接返回（防 keys[0] 越界）。
    """
    if not cards:
        return cards
    groups = defaultdict(list)
    for c in cards:
        groups[c.get("department", "")].append(c)
    keys = sorted(groups, key=lambda k: -len(groups[k]))
    main = groups[keys[0]]
    others = _interleave([c for k in keys[1:] for c in groups[k]])

    n_seg = (len(main) + max_same - 1) // max_same
    out = []
    seg = max(len(main) / n_seg, 1) if n_seg else 1
    oi = 0
    for s in range(n_seg):
        start = int(s * seg)
        end = int((s + 1) * seg) if s < n_seg - 1 else len(main)
        out.extend(main[start:end])
        if oi < len(others):
            out.append(others[oi])
            oi += 1
    out.extend(others[oi:])
    return out


BatchSize = Annotated[int, Query(ge=1, le=60)]
_search_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="metwall-search")


def _rank(q, title, artist):
    """艺术家优先，其次是精确标题、前缀和其他命中。"""
    if q in (artist or "").casefold():
        return 0
    title = (title or "").casefold()
    if title == q:
        return 1
    if title.startswith(q):
        return 2
    return 3


def _local_search(q, count):
    rows = [(oid, title, artist) for oid, title, artist in library.catalog_rows()
            if q == str(oid) or q in (title or "").casefold() or q in (artist or "").casefold()]
    rows.sort(key=lambda r: _rank(q, r[1], r[2]))
    cards = []
    for oid, _, _ in rows:
        info = _cached_info(oid)
        if info:
            cards.append(_card(info, cached=True))
            if len(cards) == count:
                break
    return cards


def _remote_search(q, count):
    """共享有上限的线程池。只等一轮详情请求，避免超时后仍继续发出排队的请求。"""
    search = _search_pool.submit(met.search, q, timeout=4, retries=1)
    try:
        ids = search.result(timeout=5)[:count * 3]
    except Exception:
        search.cancel()
        return [], False

    futures = [_search_pool.submit(met.get_object, oid, timeout=4, retries=1) for oid in ids]
    cards = {}
    try:
        for future in as_completed(futures, timeout=7):
            try:
                info = future.result()
                if met._usable(info):
                    cards[info["objectID"]] = _card(info, cached=_has_thumbnail(info))
            except Exception:
                continue
            if len(cards) >= count:
                break
    except TimeoutError:
        pass
    finally:
        for future in futures:
            future.cancel()
    # 保留 Met 的相关度顺序，避免并行请求完成速度影响结果排序。
    return [cards[oid] for oid in ids if oid in cards], bool(cards) or not ids


@app.get("/api/search")
def api_search(q: Annotated[str, Query(max_length=200)], count: BatchSize = 24, local: bool = False):
    """按标题和艺术家搜索。可只查本地库，Met 不可用时自动回退到本地。"""
    q = q.strip()
    if not q:
        return {"cards": [], "local": local}
    key = q.casefold()
    cards = _local_search(key, count)
    if not local:
        remote, available = _remote_search(q, count)
        local = not available
        cards.extend(remote)
    unique = {c["id"]: c for c in cards}
    ranked = sorted(unique.values(), key=lambda c: _rank(key, c["title"], c["artist"]))
    artists = [c for c in ranked if key in c["artist"].casefold()]
    return {"cards": (artists or ranked)[:count], "local": local}


@app.get("/api/candidates")
def api_candidates(count: BatchSize = 24, exclude: Annotated[str, Query(max_length=16000)] = ""):
    """立即返回当前可浏览的本地作品。补货只在后台进行，去重由浏览页单独控制。"""
    excluded = set()
    if exclude:
        for token in exclude.split(","):
            if not re.fullmatch(r"[0-9]{1,19}", token.strip()):
                raise HTTPException(422, "exclude 需为逗号分隔的作品编号")
            excluded.add(int(token))

    cards = []
    for ids in _group_by_title(library.catalog_rows()).values():
        # 先合并 seen 和 unseen 中的同系列，再排除整组，防止组员单独出卡。
        if not excluded.isdisjoint(ids):
            continue
        members = []
        for oid in ids:
            info = _cached_info(oid)
            if not info:
                continue
            if not members:
                representative = info
            members.append(oid)
            if len(members) == 20:
                break
        if members:
            group = {"count": len(ids), "ids": members}
            cards.append(_card(representative, cached=True, group=group))
            if len(cards) == count:
                break

    prefetching = False
    if len(cards) < count or library.unseen_count() < 60:
        prefetching = _start_prefetch()
    return {"cards": _diversify(cards), "prefetching": prefetching}


@app.post("/api/seen")
def api_seen(payload: dict):
    """仅标记页面实际展示的作品及其同系列组员。"""
    ids = payload.get("ids", [])
    if (not isinstance(ids, list) or len(ids) > 200
            or any(type(oid) is not int or not 0 < oid < 2**63 for oid in ids)):
        raise HTTPException(422, "ids 需为作品编号数组，每次最多 200 件")
    library.mark_seen(ids + library.siblings(ids))
    return {"ok": True}


_prefetch_thread = None
_prefetch_lock = threading.Lock()
_retry_after = 0


def _start_prefetch(limit=12):
    """预热、滚动补货和手动请求共享一个任务。失败后短暂退避。"""
    global _prefetch_thread

    def worker():
        global _retry_after
        added = 0
        try:
            for info in met.random_candidates(limit):
                try:
                    if met.fetch_image(info, small=True):
                        added += 1
                except Exception:
                    continue
        except Exception:
            pass
        if not added:
            with _prefetch_lock:
                _retry_after = time.monotonic() + 15

    with _prefetch_lock:
        if _prefetch_thread and _prefetch_thread.is_alive():
            return True
        if time.monotonic() < _retry_after:
            return False
        _prefetch_thread = threading.Thread(target=worker, daemon=True, name="metwall-prefetch")
        _prefetch_thread.start()
        return True


@app.post("/api/prefetch")
def api_prefetch():
    """用户进入页面时调用：后台开始拉新图入库。"""
    return {"ok": True, "prefetching": _start_prefetch()}


def _init_library():
    """登记 seed 和已有缓存，缺失或损坏的元数据不阻塞其他作品。"""
    titles, artists = {}, {}
    for oid in met.cached_ids():
        info = _cached_info(oid)
        if info:
            titles[oid] = info["title"]
            artists[oid] = info.get("artistDisplayName") or ""
    library.ensure(list(titles), titles, artists)
    return len(titles)


@app.get("/api/featured")
def api_featured():
    """随包发布的宽幅精选。定制种子包缺少某幅作品时跳过它。"""
    cards = []
    for oid in (436535, 437853, 436965, 436528):
        info = _cached_info(oid)
        if info:
            cards.append(_card(info, cached=True))
    return {"cards": cards}


ObjectID = Annotated[int, Path(gt=0, lt=10**18)]  # 与图片路由的编号范围一致


@app.get("/api/work/{object_id}")
def api_work(object_id: ObjectID):
    """作品详情（元数据；大图走 /media/img/{id}.jpg 按需下载）。堆叠组附带同组成员。"""
    try:
        info = met.get_object(object_id, timeout=8, retries=1)
    except requests.RequestException as exc:
        if exc.response is not None and exc.response.status_code == 404:
            raise HTTPException(404, "作品不存在（可能已被 Met 下架）") from exc
        raise HTTPException(503, "暂时无法获取作品详情，请检查网络后重试") from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(500, "无法读取或保存作品缓存") from exc
    s = met.summarize(info)
    out = {
        **s,
        "id": object_id,
        "image": f"/media/img/{object_id}.jpg",
        "thumb": f"/media/img/{object_id}_small.jpg",
        "favorite": store.is_favorite(object_id),
        "ratio": _img_ratio(info),
    }
    try:
        sib = library.siblings([object_id])
        if sib:
            out["group"] = {"count": len(sib) + 1, "ids": [object_id] + sib}
    except Exception:
        pass
    return out


# ── 收藏 / 历史 ─────────────────────────────────────────────
@app.get("/api/favorites")
def api_favorites(ids_only: bool = False):
    """顶栏和收藏按钮只需 ID，无需逐件载入元数据。"""
    ids = [oid for oid in store.list_favorites() if type(oid) is int]
    if ids_only:
        return {"ids": ids}
    return {"ids": ids, "items": [_saved_card(oid) for oid in ids]}


@app.post("/api/favorites/{object_id}")
def api_favorite_add(object_id: ObjectID):
    return {"ok": store.add_favorite(object_id)}


@app.delete("/api/favorites/{object_id}")
def api_favorite_remove(object_id: int):
    return {"ok": store.remove_favorite(object_id)}


@app.get("/api/history")
def api_history(limit: Annotated[int, Query(ge=1, le=200)] = 20):
    items = []
    for h in store.list_history(limit):
        try:
            if type(h["id"]) is not int:
                continue
            c = _saved_card(h["id"])
            c["style"] = h["style"]
            c["time"] = time.strftime("%m-%d %H:%M", time.localtime(h["time"]))
        except (KeyError, TypeError, ValueError, OSError, OverflowError):
            continue
        items.append(c)
    return {"items": items}


@app.get("/api/styles")
def api_styles():
    return {"styles": ["auto", *render.STYLES, "random"]}


@app.get("/api/notes/{object_id}")
def api_notes(object_id: int, lang: str = "zh"):
    """作品背景简介（Wikipedia 多语言 / Met 官网兜底）。无简介返回空。"""
    if lang not in ("zh", "en"):
        raise HTTPException(400, "lang 仅支持 zh/en")
    try:
        info = met.get_object(object_id)
    except Exception:
        return {"note": None}
    note = notes.get_notes(object_id, lang=lang, info=info)
    if not note:
        return {"note": None}
    return {"note": {"title": note["title"], "extract": note["extract"],
                     "url": note["url"], "lang": lang}}


# ── 壁纸预览 / 应用 ─────────────────────────────────────────
def _artwork(object_id: int, *, small: bool):
    """预览和应用共用图片获取逻辑。只有原图的作品也可以预览。"""
    if object_id <= 0:
        raise HTTPException(400, "作品编号必须为正整数")
    try:
        info = met.get_object(object_id)
        img_path = met.fetch_image(info, small=small)
    except requests.RequestException as exc:
        if exc.response is not None and exc.response.status_code == 404:
            raise HTTPException(404, "作品或图片已下架") from exc
        raise HTTPException(503, "暂时无法从 Met 下载作品，请检查网络后重试") from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(500, "无法读取或保存作品缓存") from exc
    if not img_path:
        raise HTTPException(400, "该作品没有可用图片")
    return info, img_path


def _preview_size():
    """保留主屏比例，限制长边。无显示器或缺少系统工具时仍可预览。"""
    from platforms import get_setter

    fallback = (1280, 720)
    try:
        width, height = get_setter().screen_size()
        scale = 1440 / max(1440, width, height)
        size = round(width * scale), round(height * scale)
    except Exception:
        # 系统命令可能不可用、超时或无法解析显示器信息。
        return fallback
    # 个别远程桌面会在未连接时返回极小的虚拟分辨率。
    return size if min(size) >= 320 else fallback


@app.get("/api/preview/{object_id}", response_class=Response)
def api_preview(object_id: int, style: str = "auto"):
    """用小图和真实排版引擎预览具体风格，不写成品、历史或更改桌面。"""
    from io import BytesIO

    if style != "auto" and style not in render.STYLES:
        raise HTTPException(400, "请选择自动排版或具体的壁纸风格")
    info, img_path = _artwork(object_id, small=True)
    try:
        canvas, used = render.render(info, style, _preview_size(), img_path)
        image = BytesIO()
        canvas.save(image, "JPEG", quality=88)
    except (OSError, ValueError) as exc:
        raise HTTPException(500, "无法生成预览，请尝试其他作品或风格") from exc
    return Response(image.getvalue(), media_type="image/jpeg",
                    headers={"Cache-Control": "private, no-cache", "X-Wallpaper-Style": used})


@app.post("/api/apply/{object_id}")
def api_apply(object_id: int, style: str = "auto"):
    """渲染 + 设为壁纸 + 记历史。同步执行，耗时约 5-30 秒（首次下大图）。"""
    from platforms import get_setter

    if style not in ("auto", "random") and style not in render.STYLES:
        raise HTTPException(400, f"未知风格: {style}")
    info, img_path = _artwork(object_id, small=False)
    try:
        setter = get_setter()
        canvas, used = render.render(info, style, setter.screen_size(), img_path)
        os.makedirs(WP_DIR, exist_ok=True)
        out = os.path.join(WP_DIR, f"{object_id}_{used}.jpg")
        canvas.save(out, "JPEG", quality=95)
        applied = setter.set(out)
    except Exception as exc:
        raise HTTPException(500, "壁纸生成或设置失败，请检查磁盘空间和桌面权限") from exc
    if not applied:
        raise HTTPException(500, "系统未能设置壁纸，请检查桌面环境和权限")

    result = {"ok": True, "style": used, "title": info.get("title", ""),
              "wallpaper": f"/media/wallpapers/{os.path.basename(out)}"}
    try:
        store.add_history(object_id, used)
    except OSError:
        result["warning"] = "壁纸已应用，但历史记录未能保存"
    return result


# ── 图片路由（按需下载 + 缓存）──────────────────────────────
def _serve_image(object_id: int, small: bool):
    try:
        info = met.get_object(object_id)
    except Exception:
        raise HTTPException(404, "作品不存在")
    try:
        p = met.fetch_image(info, small=small)
    except Exception:
        p = None
    if not p or not os.path.exists(p):
        raise HTTPException(404, "图片不可用")
    return FileResponse(p, headers={"Cache-Control": "public, max-age=86400"})


@app.get("/media/img/{name}")
def media_img(name: str):
    """按需下载并返回缓存图。name 形如 {id}.jpg 或 {id}_small.jpg。"""
    match = re.fullmatch(r"([1-9][0-9]{0,17})(_small)?\.jpg", name)
    if not match:
        raise HTTPException(404, "图片不存在")
    return _serve_image(int(match[1]), bool(match[2]))


# ── 静态资源（最后挂载，兜底）──────────────────────────────
class NoCacheStaticFiles(StaticFiles):
    """给静态响应加 no-cache（开发迭代频繁，避免浏览器缓存旧版前端）。
    用子类而非 headers 参数：兼容旧版 starlette。"""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/media/wallpapers", NoCacheStaticFiles(directory=WP_DIR, check_dir=False), name="wallpapers")
app.mount("/", NoCacheStaticFiles(directory=STATIC_DIR, html=True), name="static")
