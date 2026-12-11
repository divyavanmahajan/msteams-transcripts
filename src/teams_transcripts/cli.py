"""Command line: browser, list, get, batch."""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import __version__
from .browser import ensure_browser, log
from .cache import CheckedCache
from .config import PROG, SETTINGS, configure
from .download import download_ref
from .errors import RequestFailed, TranscriptError
from .model import (
    cache_entry_fresh,
    chunk_index,
    meetings_from_events,
    parse_date,
    parse_instant,
    refs_from_recap_url,
    rows_for_thread,
    subject_matches,
    thread_id_from,
    transcript_refs_from_contents,
)
from .session import TeamsSession

# Exit status when the command finished but its results are incomplete:
# meetings that could not be checked, or downloads that failed.
EXIT_INCOMPLETE = 3

DESCRIPTION = """\
Download Microsoft Teams meeting transcripts from the command line.

Start the dedicated browser once with the 'browser' command and sign in to Teams
there. Everything else replays the requests the Teams web client makes, so it
reaches exactly the meetings you can already open.
"""

EPILOG = f"""\
examples:
  {PROG} browser
  {PROG} list --from 2026-09-01
  {PROG} list --from 2026-01-01 --title "architecture review" --json
  {PROG} get 3 --details
  {PROG} get "https://teams.cloud.microsoft/l/meetingrecap?driveId=...&driveItemId=..." -f all
  {PROG} batch --from 2026-09-01 --to 2026-09-30 --details --skip-existing -o ./transcripts

exit status:
  0  success
  1  an error you can correct; the message says what to do
  2  invalid arguments
  3  incomplete: meetings that could not be checked, or downloads that failed
"""


def default_out() -> str:
    return str(Path.cwd() / "transcripts")


def compile_filter(expr: str | None, option: str) -> re.Pattern | None:
    """A case-insensitive pattern for --title or --exclude, checked before the browser starts."""
    if not expr:
        return None
    try:
        return re.compile(expr, re.IGNORECASE)
    except re.error as ex:
        raise TranscriptError(f"{option} is not a valid regular expression: {expr!r} ({ex}).") from ex


def date_range(frm: str, to: str) -> tuple[datetime, datetime]:
    try:
        start, end = parse_date(frm), parse_date(to, end=True)
    except ValueError as ex:
        raise TranscriptError(f"Dates must be YYYY-MM-DD or 'today': {ex}.") from ex
    if end <= start:
        raise TranscriptError("--to must not be before --from.")
    return start, end


def _when(row: dict) -> str:
    return (row.get("start") or row.get("meetingStart") or "")[:16].replace("T", " ")


async def scan(s: TeamsSession, args) -> tuple[list[dict], list[dict]]:
    """Find the transcripts in the date range of args.

    Returns the rows, numbered and sorted, and the meetings that could not be
    checked because the service kept refusing requests.
    """
    start, end = args.start, args.end
    events = await s.calendar(start, end)
    meetings = meetings_from_events(events, datetime.now(timezone.utc))
    by_thread: dict[str, list[dict]] = {}
    for m in meetings:
        by_thread.setdefault(m["threadId"], []).append(m)
    # A thread is checked when one of its occurrences matches the title filter.
    wanted = {m["threadId"] for m in meetings if subject_matches(m["subject"], args.title_re, args.exclude_re)}
    msg = f"{len(events)} calendar events, {len(meetings)} past online meetings"
    if args.title_re or args.exclude_re:
        msg += f", {sum(1 for m in meetings if m['threadId'] in wanted)} match the title filter"
    log(msg + ". Checking for transcripts ...")

    chunks: dict[int, list[str]] = {}
    for tid, occ in by_thread.items():
        if tid in wanted:
            chunks.setdefault(chunk_index(occ[0]["start"], start, args.chunk_days), []).append(tid)

    cache = CheckedCache.load(SETTINGS.checked_cache)
    rows: list[dict] = []
    unchecked: list[dict] = []
    keys = sorted(chunks)
    try:
        for n, key in enumerate(keys, 1):
            requested = cached = 0
            failed_before = len(unchecked)
            for tid in chunks[key]:
                occ = by_thread[tid]
                ends = [e for e in (parse_instant(x["end"]) for x in occ) if e]
                entry = None if args.refresh else cache.get(tid)
                if entry and cache_entry_fresh(entry["checkedAt"], max(ends, default=None)):
                    contents = entry["contents"]
                    s.mcps_cache[tid] = contents
                    cached += 1
                else:
                    if args.delay > 0:
                        await asyncio.sleep(args.delay)
                    requested += 1
                    try:
                        contents = await s.meeting_contents(tid, occ[0]["iCalUID"])
                    except RequestFailed as ex:
                        if ex.transient:
                            unchecked.append(occ[0])
                        else:
                            log(f"  skipped {occ[0]['subject']!r}: {ex}")
                        continue
                    cache.put(tid, contents)
                rows.extend(
                    r for r in rows_for_thread(contents, occ, start, end)
                    if subject_matches(r["subject"], args.title_re, args.exclude_re)
                )
            cache.save()
            if len(keys) > 1:
                first = start + timedelta(days=key * args.chunk_days)
                last = min(first + timedelta(days=args.chunk_days), end) - timedelta(days=1)
                log(
                    f"Chunk {n}/{len(keys)} ({first:%Y-%m-%d} to {last:%Y-%m-%d}): "
                    f"{len(chunks[key])} meeting(s), {cached} from the cache, {requested} checked, "
                    f"{len(unchecked) - failed_before} not checked. {len(rows)} transcript(s) so far."
                )
                if requested and n < len(keys) and args.chunk_pause > 0:
                    log(f"Pausing {args.chunk_pause:g}s before the next chunk ...")
                    await asyncio.sleep(args.chunk_pause)
    finally:
        cache.save()

    rows.sort(key=lambda r: r["start"] or r["meetingStart"])
    for i, r in enumerate(rows, 1):
        r["n"] = i
    SETTINGS.state_dir.mkdir(parents=True, exist_ok=True)
    SETTINGS.last_list.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return rows, unchecked


def print_rows(rows: list[dict], as_json: bool) -> None:
    if as_json:
        print(json.dumps(rows, indent=1))
        return
    print(f"{'#':>3}  {'Start (UTC)':<17} {'Subject':<50} Organizer")
    for r in rows:
        print(f"{r['n']:>3}  {_when(r):<17} {r['subject'][:50]:<50} {r['organizer']}")


def report_unchecked(unchecked: list[dict]) -> None:
    if not unchecked:
        return
    log(
        f"{len(unchecked)} meeting(s) could not be checked because Teams kept refusing requests. "
        "Run the same command again later; meetings already checked come from the cache:"
    )
    for m in sorted(unchecked, key=lambda x: x["start"]):
        log(f"  {_when(m):<17} {m['subject']}")


async def cmd_list(args) -> int:
    """Print one row per transcript and cache the rows for 'get N'."""
    async with TeamsSession() as s:
        rows, unchecked = await scan(s, args)
    print_rows(rows, args.json)
    if not args.json:
        log(f"{len(rows)} transcript(s). Use:  {PROG} get <#>   or   {PROG} batch --from ... --to ...")
    report_unchecked(unchecked)
    return EXIT_INCOMPLETE if unchecked else 0


async def _download_by_thread(s: TeamsSession, thread_id: str, args) -> None:
    refs = transcript_refs_from_contents(await s.meeting_contents(thread_id))
    if not refs:
        raise TranscriptError("No transcript was found for that meeting.")
    for r in refs:
        await download_ref(s, r, Path(args.out), args.format, args.details, args.skip_existing)


async def cmd_get(args) -> int:
    """Download one transcript, named by row number, recap link or thread id."""
    target: str = args.target
    async with TeamsSession() as s:
        if target.isdigit():
            if not SETTINGS.last_list.exists():
                raise TranscriptError(f"No previous list. Run:  {PROG} list --from ... --to ...")
            rows = json.loads(SETTINGS.last_list.read_text(encoding="utf-8"))
            ref = next((r for r in rows if r["n"] == int(target)), None)
            if not ref:
                raise TranscriptError(f"There is no row {target} in the last list.")
        elif target.startswith("http"):
            ref = refs_from_recap_url(target)
            if ref is None:
                tid = thread_id_from(target)
                if not tid:
                    raise TranscriptError("That link has neither drive identifiers nor a meeting thread id.")
                await _download_by_thread(s, tid, args)
                return 0
        else:
            await _download_by_thread(s, thread_id_from(target) or target, args)
            return 0
        if args.sharepoint_host:
            ref["host"] = args.sharepoint_host
        await download_ref(s, ref, Path(args.out), args.format, args.details, args.skip_existing)
    return 0


async def cmd_batch(args) -> int:
    """Download every transcript in a date range."""
    async with TeamsSession() as s:
        rows, unchecked = await scan(s, args)
        print_rows(rows, False)
        if args.only:
            want = {int(x) for x in re.split(r"[,\s]+", args.only.strip()) if x}
            rows = [r for r in rows if r["n"] in want]
        ok = skipped = fail = 0
        for r in rows:
            try:
                written = await download_ref(s, r, Path(args.out), args.format, args.details, args.skip_existing)
            except Exception as ex:
                fail += 1
                log(f"  FAILED {r.get('subject')}: {ex}")
                continue
            if written:
                ok += 1
            elif args.skip_existing:
                skipped += 1
            else:
                fail += 1
        if rows:
            log(f"Done: {ok} downloaded, {skipped} skipped, {fail} failed. Output: {Path(args.out).resolve()}")
    report_unchecked(unchecked)
    return EXIT_INCOMPLETE if fail or unchecked else 0


def _non_negative(kind):
    def parse(text: str):
        value = kind(text)
        if value < 0:
            raise argparse.ArgumentTypeError(f"must not be negative: {text}")
        return value

    parse.__name__ = kind.__name__
    return parse


def _add_scan_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--from", dest="frm", required=True, metavar="YYYY-MM-DD")
    p.add_argument("--to", default="today", metavar="YYYY-MM-DD", help="a date, or 'today' (the default)")
    p.add_argument("--title", metavar="REGEX", help="only meetings whose subject matches (case-insensitive search)")
    p.add_argument("--exclude", metavar="REGEX", help="leave out meetings whose subject matches (case-insensitive search)")
    p.add_argument(
        "--delay", type=_non_negative(float), default=0.0, metavar="SECONDS",
        help="wait before each meeting check, to stay under rate limits (default 0)",
    )
    p.add_argument(
        "--chunk-days", type=_non_negative(int), default=31, metavar="DAYS",
        help="check meetings in chunks of this many days, 0 for one chunk (default 31)",
    )
    p.add_argument(
        "--chunk-pause", type=_non_negative(float), default=10.0, metavar="SECONDS",
        help="pause after a chunk that sent requests (default 10)",
    )
    p.add_argument("--refresh", action="store_true", help="check every meeting again instead of using the cache")


def _add_download_options(p: argparse.ArgumentParser, details_help: str) -> None:
    p.add_argument("-o", "--out", default=None, help="output directory (default ./transcripts)")
    p.add_argument("-f", "--format", choices=["txt", "json", "vtt", "all"], default="txt")
    p.add_argument("-d", "--details", action="store_true", help=details_help)
    p.add_argument(
        "--skip-existing", action="store_true",
        help="do not download a transcript when all the files it would write already exist",
    )


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog=PROG,
        description=DESCRIPTION,
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    ap.add_argument("--port", type=int, default=0, help="browser debugging port (default 9222, or TT_CDP_PORT)")
    ap.add_argument("--profile", default="", help="browser profile directory (or TT_PROFILE_DIR)")
    ap.add_argument("--browser", default="", help="path to the Edge or Chrome executable (or TT_BROWSER_EXE)")
    ap.add_argument(
        "--retries", type=_non_negative(int), default=None, metavar="N",
        help="retries for a request refused with HTTP 429 or 503 (default 5, or TT_RETRIES)",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("browser", help="start or check the dedicated browser instance")

    p = sub.add_parser("list", help="list past online meetings that have transcripts")
    _add_scan_options(p)
    p.add_argument("--json", action="store_true", help="print JSON instead of a table; stdout then holds only the JSON")

    p = sub.add_parser("get", help="download one transcript")
    p.add_argument("target", help="row number from 'list', a recap URL, or 19:meeting_...@thread.v2")
    _add_download_options(
        p,
        "add organizer, location, invited attendees, speakers, shared files and invitation text; also writes .meta.json",
    )
    p.add_argument("--sharepoint-host", default="", help="override the SharePoint host, e.g. contoso-my.sharepoint.com")

    p = sub.add_parser("batch", help="download every transcript in a date range")
    _add_scan_options(p)
    _add_download_options(p, "same as for 'get'")
    p.add_argument("--only", default="", help="comma-separated row numbers instead of all, e.g. 3,7,12")
    return ap


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    configure(port=args.port, profile=args.profile, browser=args.browser, retries=args.retries)
    if getattr(args, "out", None) is None:
        args.out = default_out()
    try:
        if args.cmd == "browser":
            ensure_browser()
            log(f"Debugging endpoint: {SETTINGS.cdp_url}   profile: {SETTINGS.profile_dir}")
            return
        if args.cmd in ("list", "batch"):
            # Check what can be checked before the browser starts.
            args.title_re = compile_filter(args.title, "--title")
            args.exclude_re = compile_filter(args.exclude, "--exclude")
            args.start, args.end = date_range(args.frm, args.to)
        runner = {"list": cmd_list, "get": cmd_get, "batch": cmd_batch}[args.cmd]
        code = asyncio.run(runner(args))
    except TranscriptError as ex:
        sys.exit(str(ex))
    except KeyboardInterrupt:
        sys.exit(130)
    if code:
        sys.exit(code)


if __name__ == "__main__":
    main()
