# transcript-listing Specification

## Purpose

Finds the transcripts that exist for the user's past online meetings in a date
range, and gives each one a row that later commands can refer to.

## Requirements

### Requirement: List transcripts in a date range
The `list` command SHALL read the calendar between `--from` and `--to`
(inclusive, UTC days), check each past, non-cancelled online meeting for
transcripts, and print one row per transcript, sorted by start time. When
`--to` is not given, the range SHALL end with the current UTC day.

#### Scenario: Meetings with and without transcripts
- **WHEN** the range holds three past online meetings and two of them have a transcript
- **THEN** the output has two rows

#### Scenario: Future meetings
- **WHEN** a meeting in the range has not ended yet
- **THEN** the tool does not check it and it gets no row

#### Scenario: The word today
- **WHEN** the user passes `--to today`
- **THEN** the range ends at the end of the current UTC day

#### Scenario: No end date
- **WHEN** the user runs `list --from 2026-09-01` without `--to`
- **THEN** the range ends at the end of the current UTC day

### Requirement: One row per transcript of a recurring meeting
Occurrences of a recurring meeting share one thread. The tool SHALL check each
thread once and SHALL give each transcript its own row, matched to the
occurrence whose time window holds the transcript start.

#### Scenario: Recurring meeting recorded twice
- **WHEN** two occurrences of one recurring meeting have transcripts
- **THEN** the output has two rows, each with the start time of its own occurrence

### Requirement: Table and JSON output
Without `--json`, the command SHALL print a table with row number, start time
in UTC, subject and organizer. With `--json`, it SHALL print a JSON array of
row objects that hold at least `n`, `subject`, `start`, `organizer`,
`threadId`, `iCalUID`, `driveId`, `driveItemId`, `transcriptId`, `host` and
`recapUrl`. `recapUrl` SHALL be a Teams recap link that `get` accepts and
that identifies the same transcript in later runs.

#### Scenario: JSON output
- **WHEN** the user runs `list --json`
- **THEN** stdout holds a JSON array and each object has the fields above

#### Scenario: Recap link in a later run
- **WHEN** the user takes `recapUrl` from a row and runs `get "<recapUrl>"` after other `list` runs
- **THEN** the tool downloads the transcript of that row

### Requirement: Cached row numbers
The tool SHALL save the rows of the most recent `list` in the state directory,
so that `get <n>` can refer to row `n` of that run.

#### Scenario: Get by row number
- **WHEN** the user runs `list` and then `get 3`
- **THEN** the tool downloads the transcript of row 3 of that list

### Requirement: Filter by title
`list` and `batch` SHALL accept `--title REGEX` and `--exclude REGEX`. A
meeting SHALL be kept only when its subject matches `--title` (if given) and
does not match `--exclude` (if given). Matching SHALL be a case-insensitive
search anywhere in the subject. The tool SHALL apply the filter before it
checks meetings for transcripts.

#### Scenario: Title filter
- **WHEN** the user runs `list --title "architecture review"` and the range holds "Architecture Review: storage" and "Team sync"
- **THEN** the tool checks only "Architecture Review: storage" for transcripts

#### Scenario: Exclude filter
- **WHEN** the user runs `list --title review --exclude "code review"`
- **THEN** meetings whose subject holds "code review" get no row

#### Scenario: Invalid expression
- **WHEN** the user passes `--title "("`
- **THEN** the tool stops before it starts the browser, with a message that names the invalid expression

### Requirement: Chunked scanning
`list` and `batch` SHALL check meetings in chronological chunks of
`--chunk-days` days (default 31), log progress after each chunk, and wait
`--chunk-pause` seconds (default 10) after a chunk that sent at least one
meeting-content request when more chunks follow.

#### Scenario: Three-month scan
- **WHEN** the user lists 90 days with the default options
- **THEN** the tool checks the meetings in three chunks and logs the progress of each chunk to stderr

#### Scenario: Chunk served from the cache
- **WHEN** every meeting of a chunk comes from the cache
- **THEN** the tool does not pause after that chunk

### Requirement: Report incomplete results
When one or more meetings could not be checked because requests still failed
after all retries, `list` SHALL print its rows as usual, then print to stderr
the date and subject of each such meeting, and exit with status 3.

#### Scenario: Two meetings not checked
- **WHEN** the meeting-content requests for two meetings fail with HTTP 429 after all retries
- **THEN** `list` prints the rows that it found, names the two meetings on stderr, and exits with status 3

#### Scenario: Run again after rate limiting
- **WHEN** the user runs the same `list` again after an incomplete run
- **THEN** the tool sends requests only for the meetings that were not checked and for meetings whose cache entries are not fresh
