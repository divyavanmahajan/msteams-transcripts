"""Pure functions over Teams and SharePoint data: identifiers, dates, references.

Nothing here touches the network or a browser, which makes it the part that is
easy to test.
"""
from __future__ import annotations

import base64
import email.utils
import json
import math
import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

MT_RE = re.compile(r"^(https://teams\.cloud\.microsoft/api/mt/part/[^/]+)/")
MCPS_RE = re.compile(r"^(https://teams\.cloud\.microsoft/api/mcps/[^/]+)/")
THREAD_RE = re.compile(r"19(?::|%3a)meeting_[A-Za-z0-9_-]+(?:@|%40)thread\.v2", re.I)
RECAP_URL = "https://teams.cloud.microsoft/l/meetingrecap"

RETRY_BASE_SECONDS = 2.0
RETRY_MAX_SECONDS = 300.0
# Teams needs time to process a transcript after a meeting ends. A check made
# within this period after the latest occurrence is not trusted as final.
TRANSCRIPT_SETTLE = timedelta(hours=24)


def jwt_claims(bearer: str) -> dict:
    """Claims of a bearer token, or an empty dict if it cannot be read."""
    try:
        payload = bearer.split(" ", 1)[1].split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload))
    except Exception:
        return {}


def ticks_to_dt(ticks) -> datetime | None:
    """.NET ticks (100 ns since year 1) to an aware datetime."""
    try:
        t = int(ticks)
        if t <= 0:
            return None
        return datetime(1, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=t // 10)
    except Exception:
        return None


def parse_date(s: str, end: bool = False) -> datetime:
    """'2026-09-01' or 'today' to a UTC midnight boundary."""
    if s.lower() == "today":
        d = datetime.now(timezone.utc).date()
    else:
        d = datetime.strptime(s, "%Y-%m-%d").date()
    dt = datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
    return dt + timedelta(days=1) if end else dt


def iso_z(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def safe_name(s: str, limit: int = 80) -> str:
    """A file name that Windows and POSIX both accept."""
    s = re.sub(r"[\\/:*?\"<>|\r\n\t]+", " ", s).strip()
    s = re.sub(r"\s+", " ", s)
    return s[:limit].rstrip(" .") or "meeting"


def thread_id_from(text: str) -> str | None:
    """Pull a meeting thread id out of a join link, a recap link, or raw text.

    The middle of the identifier is case-sensitive base64 and must be preserved
    exactly; only the prefix and suffix are normalised.
    """
    m = THREAD_RE.search(text or "")
    if not m:
        return None
    tid = urllib.parse.unquote(m.group(0))
    return "19:" + tid[3:-10] + "@thread.v2"


def shared_files_from_contents(contents: dict) -> list[dict]:
    """Files posted in the meeting chat, as listed by the meeting-content service."""
    files = []
    for res in contents.get("resources", []):
        if str(res.get("type", "")) == "MeetingChat" and res.get("location"):
            md = res.get("metadata", {}) or {}
            files.append(
                {
                    "title": md.get("fileTitle") or Path(urllib.parse.urlsplit(res["location"]).path).name,
                    "url": res["location"],
                    "type": md.get("fileType", ""),
                }
            )
    return files


def transcript_refs_from_contents(contents: dict, subject: str = "") -> list[dict]:
    """Transcript references (drive, item, transcript id, host) from a meeting-content response."""
    refs = []
    ical_any = next(
        (r.get("metadata", {}).get("iCalUid", "") for r in contents.get("resources", []) if (r.get("metadata") or {}).get("iCalUid")),
        "",
    )
    for res in contents.get("resources", []):
        if "transcript" not in str(res.get("type", "")).lower():
            continue
        md = res.get("metadata", {}) or {}
        loc = res.get("location") or ""
        host = urllib.parse.urlsplit(loc).netloc if loc else ""
        tid = md.get("transcriptId") or ""
        if not tid and "/transcripts/" in loc:
            tid = loc.split("/transcripts/")[1].split("/")[0]
        start = ticks_to_dt(md.get("startTime"))
        refs.append(
            {
                "subject": subject or md.get("fileTitle") or "",
                "fileTitle": md.get("fileTitle", ""),
                "driveId": md.get("driveId", ""),
                "driveItemId": md.get("driveItemId", ""),
                "transcriptId": tid,
                "host": host,
                "location": loc,
                "start": start.isoformat() if start else "",
                "end": (ticks_to_dt(md.get("endTime")) or start).isoformat() if start else "",
                "webUrl": md.get("webUrl", ""),
                "iCalUID": md.get("iCalUid") or ical_any,
                "threadId": md.get("threadId", ""),
            }
        )
    return refs


def refs_from_recap_url(url: str) -> dict | None:
    """Everything needed to download a transcript, taken from a recap link.

    Returns None when the link carries no drive identifiers, in which case the
    caller should fall back to looking the meeting up by its thread id.
    """
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)

    def g(k: str) -> str:
        return q.get(k, [""])[0]

    if not g("driveId") or not g("driveItemId"):
        return None
    site = g("sitePath")
    host = urllib.parse.urlsplit(site).netloc if site else urllib.parse.urlsplit(g("fileUrl")).netloc
    tid = site.split("/transcripts/")[1].split("/")[0] if "/transcripts/" in site else g("transcriptId")
    title = ""
    if g("fileUrl"):
        title = Path(urllib.parse.urlsplit(g("fileUrl")).path).name
        title = urllib.parse.unquote(title).rsplit(".", 1)[0]
    return {
        "subject": title,
        "fileTitle": title,
        "driveId": g("driveId"),
        "driveItemId": g("driveItemId"),
        "transcriptId": tid,
        "host": host,
        "location": site,
        "start": "",
        "end": "",
        "webUrl": g("fileUrl"),
        "iCalUID": g("iCalUid"),
        "threadId": thread_id_from(g("threadId")) or "",
    }


def web_recap_url(thread_id: str, ical: str, tenant: str = "") -> str:
    """A recap link that opens in the web client instead of the desktop-app prompt.

    The "/_#/l/" form bypasses the launcher page that asks whether to open the
    Teams desktop app; the documented suppression flags do not.
    """
    q = {"threadId": thread_id, "iCalUid": ical, "threadType": "meeting", "meetingType": "Scheduled"}
    if tenant:
        q["tenantId"] = tenant
    return "https://teams.cloud.microsoft/_#/l/meetingrecap?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote)


def recap_url(ref: dict) -> str:
    """A recap link for a transcript row that 'get' accepts in any later run.

    Row numbers are valid for one 'list' run only; this link carries the drive
    identifiers themselves. It uses the "/l/" form because the "/_#/l/" form
    puts the parameters in the fragment, where 'get' does not read them.
    """
    q = {
        "driveId": ref.get("driveId", ""),
        "driveItemId": ref.get("driveItemId", ""),
        "sitePath": ref.get("location", ""),
        "fileUrl": ref.get("webUrl", ""),
        "transcriptId": ref.get("transcriptId", ""),
        "threadId": ref.get("threadId", ""),
        "iCalUid": ref.get("iCalUID", ""),
    }
    if not q["driveId"] or not q["driveItemId"]:
        return ""
    q = {k: v for k, v in q.items() if v}
    return RECAP_URL + "?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote)


def parse_instant(s: str) -> datetime | None:
    """An ISO 8601 instant from the calendar to an aware datetime, or None.

    Accepts a trailing 'Z' and up to seven fractional digits, which Python 3.10
    does not parse on its own. A value without an offset is taken as UTC.
    """
    if not s:
        return None
    m = re.match(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?)(?:\.(\d+))?(Z|[+-]\d{2}:?\d{2})?$", s.strip())
    if not m:
        return None
    text = m.group(1)
    if m.group(2):
        text += "." + m.group(2)[:6].ljust(6, "0")
    zone = m.group(3) or "+00:00"
    text += "+00:00" if zone == "Z" else zone
    try:
        return datetime.fromisoformat(text).astimezone(timezone.utc)
    except ValueError:
        return None


def meetings_from_events(events: list[dict], now: datetime) -> list[dict]:
    """Past, non-cancelled online meetings that carry a thread id, from calendar events."""
    meetings = []
    for e in events:
        if not e.get("isOnlineMeeting") or e.get("isCancelled"):
            continue
        tid = thread_id_from(e.get("skypeTeamsMeetingUrl", "")) or thread_id_from(
            json.dumps(e.get("skypeTeamsDataObject") or e.get("skypeTeamsData") or "")
        )
        if not tid:
            continue
        ends = parse_instant(e.get("endTime", "")) or now
        if ends > now:
            continue
        meetings.append(
            {
                "subject": e.get("subject", ""),
                "start": e.get("startTime", ""),
                "end": e.get("endTime", ""),
                "threadId": tid,
                "iCalUID": e.get("iCalUID", ""),
                "organizer": e.get("organizerName", ""),
                "objectId": e.get("objectId", ""),
            }
        )
    return meetings


def subject_matches(subject: str, include: re.Pattern | None = None, exclude: re.Pattern | None = None) -> bool:
    """True when the subject matches 'include' (if given) and not 'exclude' (if given)."""
    subject = subject or ""
    if include is not None and not include.search(subject):
        return False
    if exclude is not None and exclude.search(subject):
        return False
    return True


def chunk_index(meeting_start: str, range_start: datetime, days: int) -> int:
    """Which chunk of 'days' days, counted from range_start, a meeting falls in."""
    if days <= 0:
        return 0
    start = parse_instant(meeting_start)
    if start is None:
        return 0
    return max(0, (start - range_start).days // days)


def cache_entry_fresh(checked_at: str, last_end: datetime | None, settle: timedelta = TRANSCRIPT_SETTLE) -> bool:
    """True when a cached check can stand in for a new request.

    The check must be later than the end of the thread's latest occurrence by
    at least 'settle', because a transcript can appear after the meeting ends.
    """
    checked = parse_instant(checked_at)
    if checked is None or last_end is None:
        return False
    return checked >= last_end + settle


def retry_delay(
    attempt: int,
    retry_after: str = "",
    now: datetime | None = None,
    base: float = RETRY_BASE_SECONDS,
    cap: float = RETRY_MAX_SECONDS,
) -> float:
    """Seconds to wait before retry number 'attempt' (counted from 0).

    A valid Retry-After header wins, in seconds or as an HTTP date. Otherwise
    the wait doubles with each attempt. No wait is longer than 'cap'.
    """
    wait: float | None = None
    value = (retry_after or "").strip()
    if value:
        try:
            wait = float(value)
            if not math.isfinite(wait) or wait < 0:
                wait = None
        except ValueError:
            try:
                when = email.utils.parsedate_to_datetime(value)
            except (TypeError, ValueError, IndexError):
                when = None
            if when is not None:
                if when.tzinfo is None:
                    when = when.replace(tzinfo=timezone.utc)
                wait = max(0.0, (when - (now or datetime.now(timezone.utc))).total_seconds())
    if wait is None:
        wait = base * (2 ** max(0, attempt))
    return min(wait, cap)


def output_paths(out_dir: Path, stem: str, count: int, fmt: str, details: bool) -> list[list[Path]]:
    """The files a download writes, one list per transcript of the recording.

    The extension is appended rather than substituted, so that a subject that
    contains a dot keeps its full name.
    """
    exts = []
    if fmt in ("txt", "all"):
        exts.append(".txt")
    if details:
        exts.append(".meta.json")
    if fmt in ("json", "all"):
        exts.append(".json")
    if fmt in ("vtt", "all"):
        exts.append(".vtt")
    groups = []
    for i in range(count):
        suffix = f" ({i + 1})" if count > 1 else ""
        groups.append([out_dir / f"{stem}{suffix}{ext}" for ext in exts])
    return groups


def rows_for_thread(contents: dict, occurrences: list[dict], start: datetime, end: datetime) -> list[dict]:
    """Transcript rows for one meeting thread, each matched to its occurrence.

    Occurrences of a recurring meeting share the thread, so one meeting-content
    response lists the transcripts of all of them. Each transcript goes to the
    occurrence whose time window holds its start; one outside [start, end) is
    dropped.
    """
    if not occurrences:
        return []
    first = occurrences[0]
    rows = []
    for ref in transcript_refs_from_contents(contents, first["subject"]):
        occ = next((x for x in occurrences if ref["start"] and x["start"] <= ref["start"] <= x["end"]), None) or first
        ref["subject"] = occ["subject"]
        ref["meetingStart"] = occ["start"]
        ref["threadId"] = first["threadId"]
        ref["organizer"] = occ["organizer"]
        ref["objectId"] = occ["objectId"]
        ref["iCalUID"] = occ["iCalUID"]
        ref["recapUrl"] = recap_url(ref)
        if start.isoformat() <= (ref["start"] or ref["meetingStart"]) <= end.isoformat():
            rows.append(ref)
    return rows
