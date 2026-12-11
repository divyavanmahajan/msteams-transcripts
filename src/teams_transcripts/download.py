"""Writing a transcript to disk, optionally with the meeting details."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .browser import log
from .errors import TranscriptError
from .formats import invite_description, speakers_of, transcript_to_text
from .model import output_paths, safe_name, shared_files_from_contents
from .session import TeamsSession

# Recording file names look like "<subject>-20260903_141403-Transcription....mp4"
RECORDING_NAME_RE = re.compile(r"^(.*?)-(\d{8})_(\d{6})(?:-.*)?$")


async def collect_details(s: TeamsSession, ref: dict) -> dict:
    """Calendar event and shared files for a transcript reference."""
    details = {"event": await s.event_details(ref.get("objectId", ""), ref.get("iCalUID", ""))}
    if ref.get("threadId"):
        try:
            details["files"] = shared_files_from_contents(await s.meeting_contents(ref["threadId"], ref.get("iCalUID", "")))
        except TranscriptError:
            details["files"] = []
    return details


def _meta_document(ref: dict, det: dict, doc: dict, subject: str, when: str) -> dict:
    ev = det.get("event") or {}
    return {
        "subject": subject,
        "start": when,
        "organizer": {"name": ev.get("organizerName", ""), "email": ev.get("organizerAddress", "")},
        "location": ev.get("location", ""),
        "attendees": ev.get("attendees", []),
        "speakers": [{"name": n, "segments": c} for n, c in speakers_of(doc)],
        "files": det.get("files", []),
        "description": invite_description(ev.get("bodyContent", "")),
        "threadId": ref.get("threadId", ""),
        "iCalUID": ref.get("iCalUID", ""),
        "source": ref.get("webUrl") or ref.get("location") or "",
    }


async def download_ref(
    s: TeamsSession,
    ref: dict,
    out_dir: Path,
    fmt: str = "txt",
    details: bool = False,
    skip_existing: bool = False,
) -> list[Path]:
    """Download one transcript reference. Returns the files written.

    fmt is 'txt', 'json', 'vtt' or 'all'. With details, a header is added to the
    text file and a '.meta.json' sidecar is written alongside it. With
    skip_existing, nothing is downloaded when every file it would write already
    exists; an empty list is returned and a line is logged.
    """
    host, drive, item = ref["host"], ref["driveId"], ref["driveItemId"]
    if not host:
        raise TranscriptError("No SharePoint host is known for this transcript; pass --sharepoint-host.")
    tids = [ref["transcriptId"]] if ref.get("transcriptId") else [t["id"] for t in await s.list_transcripts(host, drive, item)]
    if not tids:
        log(f"  no transcript found for {ref.get('subject')}")
        return []

    subject = ref.get("subject") or ref.get("fileTitle") or ""
    name_match = RECORDING_NAME_RE.match(subject)
    if name_match:
        subject = name_match.group(1)
    when = (ref.get("start") or ref.get("meetingStart") or "")[:16].replace("T", " ")
    if not when:
        # The recording's creation time is UTC, matching the times shown by 'list'.
        when = (await s.item_created(host, drive, item) or "")[:16].replace("T", " ")
    if not when and name_match:
        d, t = name_match.group(2), name_match.group(3)
        when = f"{d[:4]}-{d[4:6]}-{d[6:]} {t[:2]}:{t[2:4]}"

    def stem_for(subj: str) -> str:
        return safe_name(f"{when.replace(':', '')} - {subj or 'meeting'}".strip(" -"))

    def already_saved(stem: str) -> bool:
        groups = output_paths(out_dir, stem, len(tids), fmt, details)
        return all(p.exists() for group in groups for p in group)

    # Check before reading the details too, as that is usually the same name
    # and saves the details requests.
    if skip_existing and already_saved(stem_for(subject)):
        log(f"  skipped {stem_for(subject)}  (files exist)")
        return []

    det = await collect_details(s, ref) if details else None
    if det and det.get("event", {}).get("subject"):
        subject = det["event"]["subject"]

    stem = stem_for(subject)
    if skip_existing and already_saved(stem):
        log(f"  skipped {stem}  (files exist)")
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for tid, paths in zip(tids, output_paths(out_dir, stem, len(tids), fmt, details)):
        doc_json = await s.fetch_transcript(host, drive, item, tid, "json")
        doc = json.loads(doc_json)
        source = ref.get("webUrl") or ref.get("location") or ""
        for p in paths:
            name = p.name
            if name.endswith(".meta.json"):
                text = json.dumps(_meta_document(ref, det or {}, doc, subject, when), indent=1, ensure_ascii=False)
            elif name.endswith(".txt"):
                text = transcript_to_text(doc, subject or stem, when or "unknown", source, det)
            elif name.endswith(".json"):
                text = doc_json
            else:
                text = await s.fetch_transcript(host, drive, item, tid, "vtt")
            p.write_text(text, encoding="utf-8")
            written.append(p)
        log(f"  saved {written[-1].name}  ({len(doc.get('entries', []))} entries)")
    return written
