"""The scan loop with a fake session: filters, cache, chunks and rate limiting."""
from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timezone

import pytest

from teams_transcripts import cli
from teams_transcripts.config import SETTINGS
from teams_transcripts.errors import RequestFailed

from test_model import CONTENTS

UTC = timezone.utc


def thread(n: int) -> str:
    return f"19:meeting_THREAD{n:04d}@thread.v2"


def event(n: int, subject: str, day: int, month: int = 9) -> dict:
    return {
        "subject": subject,
        "startTime": f"2025-{month:02d}-{day:02d}T12:00:00Z",
        "endTime": f"2025-{month:02d}-{day:02d}T13:00:00Z",
        "isOnlineMeeting": True,
        "skypeTeamsMeetingUrl": "https://teams.microsoft.com/l/meetup-join/" + thread(n).replace(":", "%3a").replace("@", "%40"),
        "iCalUID": f"ical{n}",
        "organizerName": "Organizer",
        "objectId": f"obj{n}",
    }


def contents_for(day: int, month: int = 9) -> dict:
    """Meeting contents whose transcript starts inside the meeting on that day."""
    res = json.loads(json.dumps(CONTENTS["resources"][1]))
    start = datetime(2025, month, day, 12, 5, tzinfo=UTC)
    ticks = int((start - datetime(1, 1, 1, tzinfo=UTC)).total_seconds() * 10_000_000)
    res["metadata"]["startTime"] = str(ticks)
    res["metadata"]["endTime"] = str(ticks)
    return {"resources": [res]}


class FakeSession:
    def __init__(self, events, answers):
        self.events = events
        self.answers = answers  # thread id -> contents, or an HTTP status to fail with
        self.requests: list[str] = []
        self.mcps_cache: dict = {}

    async def calendar(self, start, end):
        return self.events

    async def meeting_contents(self, tid, ical=""):
        self.requests.append(tid)
        answer = self.answers[tid]
        if isinstance(answer, int):
            raise RequestFailed(f"HTTP {answer}", answer)
        return answer


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(SETTINGS, "state_dir", tmp_path)
    sleeps: list[float] = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(cli.asyncio, "sleep", fake_sleep)
    return sleeps


def args(**kw):
    base = dict(
        start=datetime(2025, 9, 1, tzinfo=UTC), end=datetime(2025, 11, 1, tzinfo=UTC),
        title_re=None, exclude_re=None, delay=0.0, chunk_days=31, chunk_pause=10.0, refresh=False,
    )
    base.update(kw)
    return argparse.Namespace(**base)


def run(session, **kw):
    return asyncio.run(cli.scan(session, args(**kw)))


def test_rows_are_numbered_and_saved(state):
    s = FakeSession([event(1, "Design review", 3), event(2, "Team sync", 10)], {thread(1): contents_for(3), thread(2): {"resources": []}})
    rows, unchecked = run(s)
    assert [r["n"] for r in rows] == [1] and rows[0]["subject"] == "Design review"
    assert rows[0]["recapUrl"].startswith("https://teams.cloud.microsoft/l/meetingrecap?")
    assert unchecked == []
    assert json.loads(SETTINGS.last_list.read_text())[0]["n"] == 1


def test_title_filter_avoids_requests(state):
    import re

    s = FakeSession([event(1, "Design review", 3), event(2, "Team sync", 10)], {thread(1): contents_for(3)})
    run(s, title_re=re.compile("review", re.I))
    assert s.requests == [thread(1)]


def test_rate_limited_meeting_is_reported_and_not_cached(state):
    s = FakeSession([event(1, "A", 3), event(2, "B", 10)], {thread(1): 429, thread(2): contents_for(10)})
    rows, unchecked = run(s)
    assert [m["subject"] for m in unchecked] == ["A"]
    assert len(rows) == 1
    # A second run checks only the meeting that failed.
    s2 = FakeSession(s.events, {thread(1): contents_for(3), thread(2): 500})
    rows, unchecked = run(s2)
    assert s2.requests == [thread(1)] and unchecked == [] and len(rows) == 2


def test_permanent_failure_is_skipped_not_unchecked(state):
    s = FakeSession([event(1, "A", 3)], {thread(1): 403})
    rows, unchecked = run(s)
    assert rows == [] and unchecked == []


def test_refresh_ignores_the_cache(state):
    s = FakeSession([event(1, "A", 3)], {thread(1): contents_for(3)})
    run(s)
    run(s, refresh=True)
    assert s.requests == [thread(1), thread(1)]


def test_chunks_pause_only_after_requests(state):
    events = [event(1, "A", 3, 9), event(2, "B", 5, 10)]
    s = FakeSession(events, {thread(1): contents_for(3, 9), thread(2): contents_for(5, 10)})
    run(s, delay=0.5)
    assert state == [0.5, 10.0, 0.5]
    state.clear()
    run(s, delay=0.5)  # everything from the cache: no delay, no pause
    assert state == []
