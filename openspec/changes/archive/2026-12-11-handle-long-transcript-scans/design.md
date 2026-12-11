# Design

## Context

Every Teams and SharePoint request goes through one method,
`TeamsSession._fetch`, which runs `fetch()` inside a signed-in page. `list`
reads the calendar once (paged), then sends one meeting-content request per
meeting thread. That second step causes the HTTP 429 responses: one request per
past online meeting, which is hundreds of requests for a long range.
`meeting_contents` logs any status other than 200 or 404 and returns an empty
resource list, so a rate-limited meeting looks the same as a meeting without a
transcript. `batch` calls `list` and then opens a second browser session for
the downloads.

## Goals / Non-Goals

**Goals:**

- A long scan finishes with complete results, or reports what is missing and
  exits with a non-zero status.
- A scan that runs again costs only the requests whose results can change.
- Users can select meetings by title and refer to a transcript with a stable
  link.

**Non-Goals:**

- Parallel requests.
- A change to the JSON array shape of `list --json`.
- Network calls or browser code in the modules that the tests cover.

## Decisions

### Retry in the shared fetch

`_fetch` retries HTTP 429 and 503 for every request, so the calendar,
meeting-content and SharePoint calls all get the same behaviour. The page-side
JavaScript returns the `Retry-After` header with the status (all requests are
same-origin, so the header is readable). The wait comes from a pure function,
`model.retry_delay(attempt, retry_after, now)`: `Retry-After` in seconds or as
an HTTP date when valid, else `2 × 2^attempt`, never more than 300 seconds.
There is no random jitter: the tool is one client that sends one request at a
time, and a fixed formula is simple to test. The retry count is a setting
(`Settings.retries`, `TT_RETRIES`, global `--retries`), because `get` also
benefits from it.

Alternative: retry only in `meeting_contents`. Rejected, because SharePoint
can also return 429 during a large batch.

### An error that carries the HTTP status

`errors.RequestFailed(TranscriptError)` holds `status` and a `transient`
property (429 or 5xx). `meeting_contents` returns an empty list only for 404,
and raises `RequestFailed` for every other failure. A 429 gets a message that
says Teams is rate-limiting and to try again later. Failures are not put in the
in-memory cache. In the scan, transient failures make a meeting "not checked";
other failures (for example 403 for a meeting the user cannot open) are logged
and the meeting is skipped as before, so that a permanent condition does not
give status 3 on every run. `collect_details` already catches
`TranscriptError`, so `--details` still works when only the shared-file list
fails.

### Scan structure

The scan moves from `cmd_list` into `scan(s, options) -> (rows, unchecked)`,
which takes an open session. `cmd_list` and `cmd_batch` both call it, so
`batch` uses one browser session for scanning and downloading, and the
downloads can use the meeting contents that the scan already has in memory.

1. Read the calendar for the whole range (one paged call).
2. Convert events to meetings with the pure function
   `model.meetings_from_events(events, now)`.
3. Apply the title filters with `model.subject_matches`. The expressions are
   compiled in `main` before the browser starts, so an invalid expression gives
   a quick, clear error.
4. Group threads into chunks of `--chunk-days` by the start of their first
   occurrence (`model.chunk_index`). Matching transcripts to occurrences still
   uses every occurrence in the range, so chunking does not change rows.
5. For each thread: use a fresh cache entry, else wait `--delay`, send the
   request and store the result. After a chunk that sent requests, and when
   more chunks follow, wait `--chunk-pause`.

Chunks are by the meeting date, not separate calendar reads. The calendar read
is one cheap paged request, and one full read keeps the occurrences of a
recurring meeting together.

### Cache

`cache.py` holds a small class over `<state_dir>/checked.json`:
`{"version": 1, "threads": {threadId: {"checkedAt": iso, "contents": {...}}}}`.
It stores the meeting-content response, which holds resource metadata
(identifiers, file titles, links) but no transcript text. Freshness is a pure
function, `model.cache_entry_fresh(checked_at, last_end)`: fresh when
`checked_at >= last_end + 24 h`. The 24 hours allow for the time Teams needs to
process a transcript after a meeting. `last_end` is the latest past occurrence
end of that thread in the scanned range, so a new occurrence of a recurring
meeting causes a new check. The scan saves the file after each chunk, so an
interrupted scan keeps its progress. A file that cannot be read is treated as
empty.

### Stable link

`model.recap_url(ref)` builds
`https://teams.cloud.microsoft/l/meetingrecap?driveId=…&driveItemId=…&sitePath=…&fileUrl=…&threadId=…&iCalUid=…`
from the row. It uses the `/l/` form, not `/_#/l/`, because `get` reads the
query string and the hash form puts it in the fragment. A test checks that
`refs_from_recap_url(recap_url(row))` gives the same drive, item, transcript
and host.

### Skip existing files

`model.output_paths(out_dir, stem, count, fmt, details)` gives the files that a
download would write. `download_ref(..., skip_existing=True)` checks them twice:
once with the stem known before the details are read, and once more if the
details change the subject. This saves the transcript requests, and in the
usual case also the details requests.

`output_paths` appends the extension instead of using `Path.with_suffix`.
The old code used `with_suffix`, which cut a subject such as "Release 2.1 plan"
at the dot. Both the skip check and the download now use `output_paths`, so the
names agree.

### Exit statuses

Command functions return an exit status: 0 for success, 3 for incomplete
results. `main` calls `sys.exit` with it. Status 1 stays for errors the user can
correct, 2 for argument errors (argparse) and 130 for an interrupt. `--json`
output keeps its array shape; status 3 and the stderr summary report the
missing meetings.

## Risks / Trade-offs

- [The 300-second cap can be shorter than a `Retry-After` from the server]
  → The next attempt can get another 429 and wait again; at worst the meeting
  is reported as not checked.
- [Default chunk pause makes multi-month scans slower] → Only after chunks that
  sent requests; `--chunk-pause 0` turns it off.
- [Status 3 is new for incomplete runs] → Documented as a breaking change in
  the release notes; scripts that ignore the status are not affected.
- [A transcript added more than 24 hours after the meeting is missed until
  `--refresh`] → Documented with the `--refresh` option.
