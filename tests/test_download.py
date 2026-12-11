"""download_ref with a fake session: file names and --skip-existing."""
from __future__ import annotations

import asyncio
import json

from teams_transcripts.download import download_ref

DOC = {"entries": [{"speakerDisplayName": "A", "text": "Hello.", "startOffset": "00:00:01.0"}]}
REF = {
    "subject": "Release 2.1 plan",
    "start": "2025-09-03T14:00:00+00:00",
    "host": "contoso-my.sharepoint.com",
    "driveId": "d",
    "driveItemId": "i",
    "transcriptId": "t",
}


class FakeSession:
    def __init__(self):
        self.fetches = 0

    async def fetch_transcript(self, host, drive, item, tid, fmt):
        self.fetches += 1
        return json.dumps(DOC) if fmt == "json" else "WEBVTT\n"

    async def event_details(self, object_id="", ical=""):
        return {}


def get(s, out, fmt="txt", skip=False):
    return asyncio.run(download_ref(s, dict(REF), out, fmt, False, skip))


def test_name_keeps_the_dot_in_the_subject(tmp_path):
    [p] = get(FakeSession(), tmp_path)
    assert p.name == "2025-09-03 1400 - Release 2.1 plan.txt"


def test_second_run_is_skipped(tmp_path):
    s = FakeSession()
    get(s, tmp_path, skip=True)
    assert get(s, tmp_path, skip=True) == []
    assert s.fetches == 1


def test_missing_format_is_downloaded(tmp_path):
    s = FakeSession()
    get(s, tmp_path, skip=True)
    written = get(s, tmp_path, fmt="all", skip=True)
    assert sorted(p.suffix for p in written) == [".json", ".txt", ".vtt"]


def test_without_the_option_files_are_overwritten(tmp_path):
    s = FakeSession()
    get(s, tmp_path)
    assert len(get(s, tmp_path)) == 1 and s.fetches == 2
