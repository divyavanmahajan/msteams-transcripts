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

### Requirement: Output formats and file names
The tool SHALL write `<DIR>/<YYYY-MM-DD HHMM> - <subject>` with the extension
`.txt` (readable text, the default), `.json` (raw document) or `.vtt` (WebVTT),
or all three with `-f all`. The default directory SHALL be `./transcripts`.
Files with the same name SHALL be overwritten.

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
as `list` and download each one. `--only` SHALL limit the download to the given
row numbers. At the end it SHALL report how many downloads succeeded and how
many failed.

#### Scenario: One download fails
- **WHEN** one of five downloads fails
- **THEN** the tool continues with the others and reports 4 downloaded and 1 failed
