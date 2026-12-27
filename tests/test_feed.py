"""离线验证 dashboard 首次启动、分页、堆叠和搜索，不接触用户目录。"""
import asyncio
import json
from pathlib import Path
from shutil import copyfile
from unittest.mock import Mock

import pytest
import requests

pytest.importorskip("fastapi")
from fastapi import HTTPException

import library
import met
from server import app as dashboard


@pytest.fixture
def feed(tmp_path, monkeypatch):
    # 固定两件测试输入，扩充发行版种子包不影响断言。
    seed = tmp_path / "seed"
    for folder, suffix in (("meta", ".json"), ("img", "_small.jpg")):
        (seed / folder).mkdir(parents=True)
        for oid in (436970, 436548):
            name = f"{oid}{suffix}"
            copyfile(Path(dashboard.SEED_DIR) / folder / name, seed / folder / name)
    monkeypatch.setattr(dashboard, "SEED_DIR", str(seed))
    monkeypatch.setattr(library, "DB", str(tmp_path / "library.db"))
    monkeypatch.setattr(met, "META_DIR", str(tmp_path / "meta"))
    monkeypatch.setattr(met, "IMG_DIR", str(tmp_path / "img"))
    monkeypatch.setattr(dashboard, "WP_DIR", str(tmp_path / "wallpapers"))
    monkeypatch.setattr(dashboard, "_start_prefetch", Mock(return_value=True))
    monkeypatch.setattr(requests, "get", lambda *a, **kw: pytest.fail("不应联网"))

    async def start():
        async with dashboard.lifespan(dashboard.app):
            assert Path(dashboard.WP_DIR).is_dir()

    asyncio.run(start())
    return set(met.cached_ids())


def test_cached_feed_never_waits_for_network_or_other_clients(feed):
    first = dashboard.api_candidates()
    assert first["prefetching"]
    assert {c["id"] for c in first["cards"]} == feed
    assert all(c["cached"] and c["ratio"] > 0 for c in first["cards"])
    assert library.unseen_count() == len(feed)
    dashboard.api_seen({"ids": list(feed)})
    assert not library.unseen_count()
    assert not dashboard.api_candidates(exclude=",".join(map(str, feed)))["cards"]
    # 新标签页或刷新时，即使所有作品都已上报为 seen，仍可浏览整个本地库。
    assert {c["id"] for c in dashboard.api_candidates()["cards"]} == feed


def test_mixed_seen_series_is_excluded_as_a_whole(feed):
    info = met.get_object(436970)
    info["objectID"] = 123
    Path(met._meta_path(123)).write_text(json.dumps(info), encoding="utf-8")
    copyfile(Path(met.IMG_DIR) / "436970_small.jpg", met._img_path(info, small=True))
    dashboard._init_library()
    library.mark_seen([436970])
    cards = dashboard.api_candidates()["cards"]
    assert len(cards) == len(feed)
    assert next(c for c in cards if c["id"] == 123)["group"] == {
        "count": 2, "ids": [123, 436970],
    }
    assert not {123, 436970} & {c["id"] for c in dashboard.api_candidates(exclude="436970")["cards"]}


def test_unknown_artist_does_not_hide_named_artist(feed):
    library.ensure([1, 2, 3], {1: "Vase", 2: "Vase", 3: "Vase"}, {3: "Named artist"})
    dashboard.api_seen({"ids": [1]})
    assert set(library.seen_ids()) == {1, 2}
    assert library.siblings([3]) == []


def test_stale_rows_and_damaged_metadata_are_skipped_without_network(feed):
    library.ensure([77])
    Path(met._meta_path(436970)).write_text("{", encoding="utf-8")
    (Path(met.IMG_DIR) / "other_small.jpg").touch()
    dashboard._init_library()
    assert {c["id"] for c in dashboard.api_candidates()["cards"]} == feed - {436970}


@pytest.mark.parametrize("query", ["penelope", "  MARCHAL  ", "436970"])
def test_local_search_by_title_artist_or_id(feed, query):
    result = dashboard.api_search(query, local=True)
    assert [c["id"] for c in result["cards"]] == [436970]
    assert result["local"]


def test_search_falls_back_on_network_failure(feed, monkeypatch):
    monkeypatch.setattr(met, "search", Mock(side_effect=requests.Timeout()))
    assert dashboard.api_search("Goya") == dashboard.api_search("Goya", local=True)
    assert dashboard.api_search("not a match") == {"cards": [], "local": True}


def test_search_deduplicates_and_prioritizes_artist(feed, monkeypatch):
    monkeypatch.setattr(met, "search", Mock(return_value=[436970, 436548, 436548]))
    result = dashboard.api_search("Goya")
    assert not result["local"]
    assert [c["id"] for c in result["cards"]] == [436548]


@pytest.mark.parametrize("ids", [[-1], [True], [2**63], "1", [1] * 201])
def test_reject_bad_seen_ids(feed, ids):
    with pytest.raises(HTTPException) as exc:
        dashboard.api_seen({"ids": ids})
    assert exc.value.status_code == 422
    assert library.unseen_count() == len(feed)


def test_missing_thumbnail_uses_full_image_with_distinct_cache(feed, monkeypatch):
    info = {"objectID": 123, "primaryImage": "https://example.invalid/original.jpg?v=1"}
    content = (Path(met.IMG_DIR) / "436970_small.jpg").read_bytes()
    request = Mock(return_value=Mock(content=content))
    monkeypatch.setattr(requests, "get", request)
    assert Path(met.fetch_image(info, small=True)).read_bytes() == content
    assert not Path(met._img_path(info)).exists()
    assert met.fetch_image(info, small=True) == met._img_path(info, small=True)
    request.assert_called_once()


def test_invalid_image_response_is_not_cached(feed, monkeypatch):
    info = {"objectID": 123, "primaryImage": "https://example.invalid/original.jpg"}
    monkeypatch.setattr(requests, "get", Mock(return_value=Mock(content=b"<html>Error</html>")))
    with pytest.raises(OSError):
        met.fetch_image(info)
    assert not Path(met._img_path(info)).exists()


def test_failed_cache_replace_keeps_previous_version(feed, monkeypatch):
    original = met.get_object(436970)
    files = set(Path(met.META_DIR).iterdir())
    monkeypatch.setattr(met, "_get", Mock(return_value={**original, "title": "New title"}))
    monkeypatch.setattr(met.os, "replace", Mock(side_effect=PermissionError()))
    with pytest.raises(PermissionError):
        met.get_object(436970, use_cache=False)
    assert met.get_object(436970) == original
    assert set(Path(met.META_DIR).iterdir()) == files
