# Tasks

## 1. Retry and errors

- [x] 1.1 Add `RequestFailed` with `status` and `transient` to `errors.py`; verify with a unit test for 429, 503 and 403
- [x] 1.2 Add `model.retry_delay` (Retry-After in seconds or as an HTTP date, exponential fallback, 300-second cap); verify with unit tests for each case
- [x] 1.3 Add `Settings.retries` (`TT_RETRIES`, default 5) and the global `--retries` option; verify that `msteams-transcripts --help` shows it
- [x] 1.4 Return `Retry-After` from the page-side fetch and retry 429 and 503 in `TeamsSession._fetch`, with a log line for each wait; verify by review, as the tests cannot run a browser
- [x] 1.5 Make `meeting_contents` raise `RequestFailed` for every status other than 200 and 404, with a rate-limit message for 429, and keep failures out of the in-memory cache; verify by review

## 2. Pure helpers for the scan

- [x] 2.1 Move the event-to-meeting conversion into `model.meetings_from_events`; verify with tests for cancelled, future, offline and recurring meetings
- [x] 2.2 Add `model.subject_matches` for `--title` and `--exclude`; verify with tests for include, exclude, both and case
- [x] 2.3 Add `model.chunk_index` and `model.cache_entry_fresh`; verify with tests for chunk edges and the 24-hour rule
- [x] 2.4 Add `model.recap_url`; verify with a round-trip test through `refs_from_recap_url`
- [x] 2.5 Add `model.output_paths`; verify with tests for each format, `--details` and several transcripts

## 3. Cache

- [x] 3.1 Add `cache.py` with load, get, put and save over `checked.json`; verify with tests for a missing file, a damaged file and a round trip
- [x] 3.2 Add the cache path to `Settings`; verify in the cache tests through `TT_STATE_DIR`

## 4. Command line

- [x] 4.1 Move the scan into `scan()` with filters, chunks, delay, cache and the list of meetings not checked; verify the code path by review and the helpers by the tests above
- [x] 4.2 Add `--title`, `--exclude`, `--delay`, `--chunk-days`, `--chunk-pause` and `--refresh` to `list` and `batch`, make `--to` default to `today`, and compile the expressions before the browser starts; verify with parser tests and a test that an invalid expression exits before any browser work
- [x] 4.3 Add `recapUrl` to the rows; verify with the round-trip test
- [x] 4.4 Make `batch` use one session for scan and download, count skipped files, and return status 3 for failures or meetings not checked; verify by review
- [x] 4.5 Add `--skip-existing` to `get` and `batch` and pass it to `download_ref`; verify with a parser test
- [x] 4.6 Make `main` exit with the status that the command returns; verify with a test that `main` passes status 3 to `sys.exit`

## 5. Documentation and release

- [x] 5.1 Update README.md: new options, exit statuses, the cache, `recapUrl`, clean stdout with `--json`, and the `--to` default; verify that every option in `--help` is documented
- [x] 5.2 Update `.claude/skills/teams-transcripts/SKILL.md` with the same changes; verify by review
- [x] 5.3 Bump the version to 1.1.0 with `hatch version minor`; verify with `msteams-transcripts --version`
- [x] 5.4 Run `python -m pytest` and `openspec validate --all --strict`; verify that both pass

## Workflow follow-up

- Archive the change with `openspec archive handle-long-transcript-scans` after the implementation is complete, and validate the main specs.
- Merge to `main`, then push the tag `v1.1.0` to publish to PyPI.
