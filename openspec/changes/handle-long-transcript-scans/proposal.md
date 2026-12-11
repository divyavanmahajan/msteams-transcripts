# Proposal

## Why

GitHub issue #1 reports that a scan of about nine months of meetings for one
title pattern needed several workarounds. The meeting-content service returned
HTTP 429 for 70 to 130 meetings in each month. The tool logged these errors,
skipped the meetings and exited with status 0, so the results were incomplete
and nothing showed it. `get` reported "No transcript was found" after a 429.
There was no title filter, and row numbers change between runs, so
`batch --only` was not reliable. The user had to split the scan into months
and run each month again until no 429 occurred.

## What Changes

- Add `--title REGEX` and `--exclude REGEX` to `list` and `batch`. The filter
  applies to the meeting subject before the tool asks the meeting-content
  service, so fewer requests are made.
- Retry requests that return HTTP 429 or 503 with exponential backoff. Obey a
  `Retry-After` header. Add the global option `--retries N` (environment
  variable `TT_RETRIES`, default 5).
- Add `--delay SECONDS` to `list` and `batch`: a wait before each
  meeting-content request.
- Check meetings in date chunks (`--chunk-days`, default 31) with a pause
  between chunks that made requests (`--chunk-pause`, default 10 seconds), and
  log progress for each chunk.
- Keep a cache of checked meetings in the state directory, so that a run again
  only checks meetings that failed, are new, or had an occurrence after the
  last check. `--refresh` ignores the cache.
- When meetings could not be checked, print a summary of them at the end and
  exit with status 3. **BREAKING** for scripts that expect status 0 from an
  incomplete `list` or `batch`; `batch` also exits with status 3 when a
  download fails.
- In `get`, report rate limiting as rate limiting, not as "no transcript".
- Add `recapUrl` to each row of `list --json`. `get` accepts that link.
- Add `--skip-existing` to `get` and `batch`: do not download a transcript when
  its output files already exist.
- `--to` on `list` and `batch` defaults to `today`.
- Document that `--json` keeps stdout clean and document the exit statuses.

Out of scope:

- Parallel requests and a `--max-concurrency` option. The tool sends one
  request at a time; more concurrency would cause more 429 responses.
- A change to the shape of `--json` output. It stays a JSON array of rows.
- Retries for the calendar read. It is one paged request and the issue does
  not report failures there; the shared retry logic covers it all the same.

## Capabilities

### New Capabilities

- `rate-limit-handling`: how the tool reacts when Teams or SharePoint refuse a
  request because of rate limits: retries, backoff, throttling and how it
  reports requests that still fail.
- `scan-cache`: the record of meetings already checked for transcripts, which
  makes a scan that runs again cheaper.

### Modified Capabilities

- `transcript-listing`: title filters, chunked scanning, the `recapUrl`
  field, the `today` default for `--to`, and the exit status for incomplete
  results.
- `transcript-download`: `--skip-existing`, the rate-limit message in `get`,
  filters on `batch`, and the exit status of `batch`.

## Impact

- Code: `cli.py` (options, scan loop, exit statuses), `session.py` (retry in
  the shared fetch, errors from the meeting-content request), `download.py`
  (skip existing files), `model.py` (pure helpers), new `cache.py`,
  `errors.py` (an error type that carries the HTTP status).
- Files: new `checked.json` in the state directory (default
  `~/.teams_transcripts`). It holds meeting-content metadata, never transcript
  text.
- Documentation: README.md and the agent skill.
- Version: minor release (1.1.0), because of new options and the new exit
  status.
