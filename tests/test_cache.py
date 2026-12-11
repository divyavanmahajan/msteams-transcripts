from __future__ import annotations

import json
from datetime import datetime, timezone

from teams_transcripts.cache import CheckedCache


def test_missing_file_is_an_empty_cache(tmp_path):
    cache = CheckedCache.load(tmp_path / "checked.json")
    assert cache.get("t") is None
    cache.save()
    assert not (tmp_path / "checked.json").exists()


def test_round_trip(tmp_path):
    path = tmp_path / "state" / "checked.json"
    cache = CheckedCache.load(path)
    when = datetime(2026, 3, 5, 9, 0, tzinfo=timezone.utc)
    cache.put("t1", {"resources": [{"type": "TranscriptV2"}]}, when)
    cache.save()
    again = CheckedCache.load(path)
    assert again.get("t1") == {"checkedAt": when.isoformat(), "contents": {"resources": [{"type": "TranscriptV2"}]}}


def test_damaged_file_is_replaced(tmp_path):
    path = tmp_path / "checked.json"
    path.write_text("not json", encoding="utf-8")
    cache = CheckedCache.load(path)
    assert cache.get("t1") is None
    cache.save()
    assert json.loads(path.read_text(encoding="utf-8")) == {"version": 1, "threads": {}}


def test_unknown_format_and_bad_entries_are_dropped(tmp_path):
    path = tmp_path / "checked.json"
    path.write_text(json.dumps({"version": 1, "threads": {"ok": {"checkedAt": "x", "contents": {}}, "bad": 3}}))
    assert set(CheckedCache.load(path).threads) == {"ok"}
    path.write_text(json.dumps([1, 2]))
    assert CheckedCache.load(path).threads == {}


def test_path_follows_the_state_directory(tmp_path, monkeypatch):
    from teams_transcripts.config import Settings

    monkeypatch.setenv("TT_STATE_DIR", str(tmp_path))
    assert Settings().checked_cache == tmp_path / "checked.json"
