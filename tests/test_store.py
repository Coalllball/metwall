"""仅使用临时目录，覆盖 Web 并发写入和 CLI 共用的 JSON 格式。"""
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

import store


@pytest.fixture(autouse=True)
def isolated_store(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DATA_DIR", tmp_path)
    monkeypatch.setattr(store, "FAVORITES", tmp_path / "favorites.json")
    monkeypatch.setattr(store, "HISTORY", tmp_path / "history.json")


def test_concurrent_updates_keep_all_changes():
    ids = list(range(1, 17))
    store.FAVORITES.write_text(json.dumps(ids), encoding="utf-8")

    def update(oid):
        assert store.remove_favorite(oid)
        assert store.add_favorite(oid + 100)
        store.add_history(oid, "gallery")

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(update, ids))

    assert sorted(store.list_favorites()) == [oid + 100 for oid in ids]
    assert not store.add_favorite(101)
    assert not store.remove_favorite(1)
    assert sorted(h["id"] for h in store.list_history(200)) == ids


def test_history_is_unique_and_capped():
    entries = [{"id": oid, "style": "mono", "time": 1} for oid in range(1, 201)]
    store.HISTORY.write_text(json.dumps(entries), encoding="utf-8")
    store.add_history(2, "poster")
    store.add_history(201, "gallery")
    history = store.list_history(1000)
    assert [h["id"] for h in history] == [201, 2, 1, *range(3, 200)]
    assert history[1]["style"] == "poster"
    assert len(store.list_history()) == 10


def test_partial_write_never_replaces_existing_data(tmp_path, monkeypatch):
    store.add_favorite(1)

    def fail_write(data, file, **kwargs):
        file.write("[")
        file.flush()
        assert json.loads(store.FAVORITES.read_text(encoding="utf-8")) == [1]
        raise OSError("disk full")

    monkeypatch.setattr(store.json, "dump", fail_write)
    with pytest.raises(OSError, match="disk full"):
        store.add_favorite(2)
    assert store.list_favorites() == [1]
    assert list(tmp_path.iterdir()) == [store.FAVORITES]
