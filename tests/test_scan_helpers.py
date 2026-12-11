"""Pure helpers behind filters, chunking, retries, the cache rule and file names."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from teams_transcripts.errors import RequestFailed, TranscriptError
from teams_transcripts.model import (
    cache_entry_fresh,
    chunk_index,
    meetings_from_events,
    output_paths,
    parse_instant,
    recap_url,
    refs_from_recap_url,
    retry_delay,
    rows_for_thread,
    subject_matches,
)

from test_model import CONTENTS

UTC = timezone.utc
NOW = datetime(2026, 10, 1, 12, 0, tzinfo=UTC)
JOIN = "https://teams.microsoft.com/l/meetup-join/19%3ameeting_ZDQwNGFmZmYtNTY1ZC00M2NhLWE2OTgtY2E4ZWMxMzgyZGEy%40thread.v2/0"


def event(subject="Weekly sync", start="2026-09-03T14:00:00Z", end="2026-09-03T15:00:00Z", **extra):
    e = {
        "subject": subject,
        "startTime": start,
        "endTime": end,
        "isOnlineMeeting": True,
        "skypeTeamsMeetingUrl": JOIN,
        "iCalUID": "040000008200E000",
        "organizerName": "Organizer",
        "objectId": "obj-" + start,
    }
    e.update(extra)
    return e


class TestErrors:
    def test_rate_limit_and_server_errors_are_transient(self):
        assert RequestFailed("x", 429).transient
        assert RequestFailed("x", 503).transient

    def test_forbidden_is_not_transient(self):
        assert not RequestFailed("x", 403).transient

    def test_is_a_transcript_error(self):
        assert isinstance(RequestFailed("x", 429), TranscriptError)


class TestRetryDelay:
    def test_retry_after_in_seconds(self):
        assert retry_delay(0, "7") == 7

    def test_retry_after_as_http_date(self):
        now = datetime(2026, 9, 3, 12, 0, 0, tzinfo=UTC)
        assert retry_delay(0, "Thu, 03 Sep 2026 12:00:30 GMT", now=now) == 30

    def test_http_date_in_the_past_means_no_wait(self):
        now = datetime(2026, 9, 3, 12, 0, 0, tzinfo=UTC)
        assert retry_delay(3, "Thu, 03 Sep 2026 11:00:00 GMT", now=now) == 0

    def test_exponential_without_header(self):
        assert [retry_delay(k) for k in range(4)] == [2, 4, 8, 16]

    def test_invalid_header_falls_back(self):
        assert retry_delay(1, "soon") == 4
        assert retry_delay(1, "-5") == 4
        assert retry_delay(1, "inf") == 4

    def test_cap(self):
        assert retry_delay(0, "3600") == 300
        assert retry_delay(20) == 300


class TestParseInstant:
    def test_seven_fraction_digits_and_z(self):
        assert parse_instant("2026-09-15T05:41:00.0000000Z") == datetime(2026, 9, 15, 5, 41, tzinfo=UTC)

    def test_offset(self):
        assert parse_instant("2026-09-15T07:41:00+02:00") == datetime(2026, 9, 15, 5, 41, tzinfo=UTC)

    def test_no_offset_is_utc(self):
        assert parse_instant("2026-09-15T05:41:00") == datetime(2026, 9, 15, 5, 41, tzinfo=UTC)

    def test_garbage(self):
        assert parse_instant("") is None
        assert parse_instant("yesterday") is None


class TestMeetingsFromEvents:
    def test_past_online_meeting_is_kept(self):
        [m] = meetings_from_events([event()], NOW)
        assert m["threadId"].startswith("19:meeting_ZDQw")
        assert m["subject"] == "Weekly sync"

    def test_cancelled_offline_and_future_meetings_are_dropped(self):
        events = [
            event(isCancelled=True),
            event(isOnlineMeeting=False),
            event(start="2026-10-01T11:30:00Z", end="2026-10-01T12:30:00Z"),
            event(skypeTeamsMeetingUrl=""),
        ]
        assert meetings_from_events(events, NOW) == []

    def test_occurrences_of_a_recurring_meeting_share_the_thread(self):
        ms = meetings_from_events([event(), event(start="2026-09-10T14:00:00Z", end="2026-09-10T15:00:00Z")], NOW)
        assert len(ms) == 2 and ms[0]["threadId"] == ms[1]["threadId"]


class TestSubjectFilter:
    def test_no_filter_keeps_all(self):
        assert subject_matches("anything")

    def test_include_is_a_case_insensitive_search(self):
        include = re.compile("architecture review", re.I)
        assert subject_matches("Architecture Review: storage", include)
        assert not subject_matches("Team sync", include)

    def test_exclude(self):
        include, exclude = re.compile("review", re.I), re.compile("code review", re.I)
        assert subject_matches("Design review", include, exclude)
        assert not subject_matches("Weekly code review", include, exclude)

    def test_empty_subject(self):
        assert not subject_matches("", re.compile("x"))
        assert subject_matches(None, None, re.compile("x"))


class TestChunks:
    START = datetime(2026, 1, 1, tzinfo=UTC)

    def test_first_and_last_day_of_a_chunk(self):
        assert chunk_index("2026-01-01T00:00:00Z", self.START, 31) == 0
        assert chunk_index("2026-01-31T23:59:00Z", self.START, 31) == 0
        assert chunk_index("2026-02-01T00:00:00Z", self.START, 31) == 1

    def test_zero_days_is_one_chunk(self):
        assert chunk_index("2026-06-01T00:00:00Z", self.START, 0) == 0

    def test_unparseable_start_goes_first(self):
        assert chunk_index("", self.START, 31) == 0


class TestCacheFreshness:
    END = datetime(2026, 3, 1, 15, 0, tzinfo=UTC)

    def test_checked_days_after_the_meeting(self):
        assert cache_entry_fresh("2026-03-05T09:00:00+00:00", self.END)

    def test_new_occurrence_after_the_check(self):
        assert not cache_entry_fresh("2026-03-05T09:00:00+00:00", datetime(2026, 3, 8, 15, 0, tzinfo=UTC))

    def test_checked_soon_after_the_meeting(self):
        assert not cache_entry_fresh("2026-03-01T16:00:00+00:00", self.END)

    def test_exactly_one_day_later(self):
        assert cache_entry_fresh((self.END + timedelta(hours=24)).isoformat(), self.END)

    def test_unknown_values(self):
        assert not cache_entry_fresh("", self.END)
        assert not cache_entry_fresh("2026-03-05T09:00:00+00:00", None)


class TestStableLink:
    def test_round_trip_through_get(self):
        [m] = meetings_from_events([event()], NOW)
        [row] = rows_for_thread(CONTENTS, [m], datetime(2026, 9, 1, tzinfo=UTC), datetime(2026, 10, 1, tzinfo=UTC))
        back = refs_from_recap_url(row["recapUrl"])
        for key in ("driveId", "driveItemId", "transcriptId", "host", "threadId", "iCalUID"):
            assert back[key] == row[key], key

    def test_uses_the_form_whose_query_get_reads(self):
        url = recap_url({"driveId": "d", "driveItemId": "i"})
        assert url.startswith("https://teams.cloud.microsoft/l/meetingrecap?")

    def test_transcript_id_survives_without_a_site_path(self):
        url = recap_url({"driveId": "d", "driveItemId": "i", "transcriptId": "t9", "webUrl": "https://h.example/x.mp4"})
        assert refs_from_recap_url(url)["transcriptId"] == "t9"

    def test_no_link_without_drive_identifiers(self):
        assert recap_url({"driveId": "", "driveItemId": "i"}) == ""


class TestRowsForThread:
    START, END = datetime(2026, 9, 1, tzinfo=UTC), datetime(2026, 10, 1, tzinfo=UTC)

    def test_transcript_matches_its_occurrence(self):
        occ = meetings_from_events(
            [
                event(start="2026-08-27T12:00:00Z", end="2026-08-27T13:00:00Z", subject="Old title"),
                event(start="2026-09-03T12:00:00Z", end="2026-09-03T13:00:00Z", subject="New title"),
            ],
            NOW,
        )
        [row] = rows_for_thread(CONTENTS, occ, self.START, self.END)
        assert row["subject"] == "New title"
        assert row["meetingStart"] == "2026-09-03T12:00:00Z"
        assert row["threadId"] == occ[0]["threadId"]

    def test_transcript_outside_the_range_is_dropped(self):
        occ = meetings_from_events([event()], NOW)
        assert rows_for_thread(CONTENTS, occ, datetime(2026, 9, 5, tzinfo=UTC), self.END) == []

    def test_no_occurrences(self):
        assert rows_for_thread(CONTENTS, [], self.START, self.END) == []


class TestOutputPaths:
    OUT = Path("out")

    def test_default_text(self):
        assert output_paths(self.OUT, "s", 1, "txt", False) == [[self.OUT / "s.txt"]]

    def test_all_with_details(self):
        [paths] = output_paths(self.OUT, "s", 1, "all", True)
        assert [p.name for p in paths] == ["s.txt", "s.meta.json", "s.json", "s.vtt"]

    def test_several_transcripts_are_numbered(self):
        groups = output_paths(self.OUT, "s", 2, "vtt", False)
        assert [g[0].name for g in groups] == ["s (1).vtt", "s (2).vtt"]

    def test_dot_in_the_subject_is_kept(self):
        assert output_paths(self.OUT, "2026-09-03 1400 - Release 2.1 plan", 1, "txt", False)[0][0].name == (
            "2026-09-03 1400 - Release 2.1 plan.txt"
        )
