# transcript-listing Specification

## Purpose

Finds the transcripts that exist for the user's past online meetings in a date
range, and gives each one a row that later commands can refer to.

## Requirements

### Requirement: List transcripts in a date range
The `list` command SHALL read the calendar between `--from` and `--to`
(inclusive, UTC days), check each past, non-cancelled online meeting for
transcripts, and print one row per transcript, sorted by start time.

#### Scenario: Meetings with and without transcripts
- **WHEN** the range holds three past online meetings and two of them have a transcript
- **THEN** the output has two rows

#### Scenario: Future meetings
- **WHEN** a meeting in the range has not ended yet
- **THEN** the tool does not check it and it gets no row

#### Scenario: The word today
- **WHEN** the user passes `--to today`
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
`threadId`, `iCalUID`, `driveId`, `driveItemId`, `transcriptId` and `host`.

#### Scenario: JSON output
- **WHEN** the user runs `list --json`
- **THEN** stdout holds a JSON array and each object has the fields above

### Requirement: Cached row numbers
The tool SHALL save the rows of the most recent `list` in the state directory,
so that `get <n>` can refer to row `n` of that run.

#### Scenario: Get by row number
- **WHEN** the user runs `list` and then `get 3`
- **THEN** the tool downloads the transcript of row 3 of that list
