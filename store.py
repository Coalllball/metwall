"""本地数据存储：收藏 + 历史（JSON，数据目录下）。

纯数据层，不依赖 CLI/渲染——未来的 web dashboard 后端直接 import 复用。
"""
import json
import os
import tempfile
import threading
import time
from pathlib import Path

from platforms.base import user_data_dir

DATA_DIR = os.path.join(user_data_dir(), "metwall")
FAVORITES = os.path.join(DATA_DIR, "favorites.json")
HISTORY = os.path.join(DATA_DIR, "history.json")

# 保护完整的读改写。读取也加锁，避免 Windows 在文件打开时拒绝替换。
_LOCK = threading.RLock()


def _load(path, default):
    try:
        with _LOCK, open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _save(path, data):
    os.makedirs(DATA_DIR, exist_ok=True)
    # 同目录临时文件写完并关闭后再原子替换，写入失败时保留旧数据。
    tmp = tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=DATA_DIR, delete=False)
    try:
        with tmp:
            json.dump(data, tmp, ensure_ascii=False, indent=1)
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


# ── 收藏 ────────────────────────────────────────────────────
def list_favorites():
    return _load(FAVORITES, [])


def is_favorite(object_id):
    return object_id in list_favorites()


def add_favorite(object_id):
    with _LOCK:
        favs = list_favorites()
        if object_id in favs:
            return False
        favs.append(object_id)
        _save(FAVORITES, favs)
        return True


def remove_favorite(object_id):
    with _LOCK:
        favs = list_favorites()
        if object_id not in favs:
            return False
        favs.remove(object_id)
        _save(FAVORITES, favs)
        return True


# ── 历史（最近应用过的作品）─────────────────────────────────
def add_history(object_id, style):
    with _LOCK:
        hist = list_history(limit=1000)
        hist = [h for h in hist if h["id"] != object_id]  # 去重，保留最新
        hist.insert(0, {"id": object_id, "style": style, "time": int(time.time())})
        _save(HISTORY, hist[:200])


def list_history(limit=10):
    return _load(HISTORY, [])[:limit]
