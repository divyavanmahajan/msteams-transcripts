# transcript-download Specification

## Purpose

Saves transcripts to files in readable text and in the raw formats that the
Recap page receives, optionally with the meeting details.

## Requirements

### Requirement: Download one transcript
The `get` command SHALL accept a row number from the last `list`, a Teams recap
link, or a meeting thread identifier, and SHALL download the transcripts that
it identifies.

#### Scenario: Recap link with drive identifiers
- **WHEN** the user passes a recap link that holds `driveId` and `driveItemId`
- **THEN** the tool downloads the transcript without reading the calendar

#### Scenario: Thread identifier
- **WHEN** the user passes a `19:meeting_...@thread.v2` identifier
- **THEN** the tool asks the meeting-content service for the transcripts of that meeting and downloads them

#### Scenario: Meeting without a transcript
- **WHEN** the meeting-content service reports no transcript for the meeting
- **THEN** the tool stops with the message "No transcript was found for that meeting."

#### Scenario: Meeting-content service refuses
- **WHEN** the meeting-content request fails with an HTTP status other than 404, after all retries
- **THEN** the tool stops with a message that gives the HTTP status, not the message for a meeting without a transcript

### Requirement: Output formats and file names
The tool SHALL write `<DIR>/<YYYY-MM-DD HHMM> - <subject>` with the extension
`.txt` (readable text, the default), `.json` (raw document) or `.vtt` (WebVTT),
or all three with `-f all`. The default directory SHALL be `./transcripts`.
Files with the same name SHALL be overwritten, unless `--skip-existing` is
given.

#### Scenario: Default format
- **WHEN** the user runs `get 3` with no format option
- **THEN** the tool writes one `.txt` file in `./transcripts`

#### Scenario: Several transcripts for one recording
- **WHEN** one recording has two transcripts
- **THEN** the file names get the suffixes ` (1)` and ` (2)`

### Requirement: Meeting details
With `--details`, the tool SHALL add the organizer, location, invited
attendees with response status, speakers with segment counts, files shared in
the meeting chat and the invitation text to the head of the text file, and
SHALL write the same data to a `.meta.json` file.

#### Scenario: Details requested
- **WHEN** the user runs `get 3 --details`
- **THEN** the tool writes a `.txt` file with the details header and a `.meta.json` file

### Requirement: Batch download
The `batch` command SHALL list the transcripts in a date range in the same way
as `list`, with the same filter, throttling, chunking and cache options, and
download each one. `--only` SHALL limit the download to the given row numbers.
At the end it SHALL report how many downloads succeeded, were skipped and
failed. It SHALL exit with status 3 when a download failed or a meeting could
not be checked.

#### Scenario: One download fails
- **WHEN** one of five downloads fails
- **THEN** the tool continues with the others, reports 4 downloaded and 1 failed, and exits with status 3

#### Scenario: Batch with a title filter
- **WHEN** the user runs `batch --from 2026-01-01 --title "steering group"`
- **THEN** the tool downloads only transcripts of meetings whose subject holds "steering group"

### Requirement: Skip existing files
`get` and `batch` SHALL accept `--skip-existing`. With it, the tool SHALL NOT
download a transcript when every file that the chosen format and options would
write already exists, and SHALL log that it skipped the transcript.

#### Scenario: Run a batch again
- **WHEN** the user runs the same `batch --skip-existing` twice
- **THEN** the second run downloads no transcript that the first run saved, and reports them as skipped

#### Scenario: Format adds a file
- **WHEN** the `.txt` file exists and the user runs `get 3 -f all --skip-existing`
- **THEN** the tool downloads the transcript, because the `.json` and `.vtt` files do not exist
