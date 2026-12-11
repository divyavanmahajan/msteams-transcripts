# scan-cache Specification

## Purpose

Records which meetings were already checked for transcripts and what was
found, so that a scan that runs again only sends requests for meetings whose
result can have changed.

## Requirements

### Requirement: Record checked meetings
After a successful meeting-content request during `list` or `batch`, the tool
SHALL store the response and the check time for that meeting thread in
`checked.json` in the state directory. A failed request SHALL NOT be stored.
The file SHALL NOT hold transcript text.

#### Scenario: Successful check
- **WHEN** `list` checks a meeting and the service answers
- **THEN** `checked.json` holds an entry for that thread with the check time

#### Scenario: Failed check
- **WHEN** the meeting-content request for a meeting fails after all retries
- **THEN** `checked.json` gets no entry for that thread

### Requirement: Use fresh cache entries
During `list` and `batch`, the tool SHALL use a cached entry instead of a
request when the entry was checked at least 24 hours after the end of the
latest past occurrence of that thread in the scanned range. Otherwise it SHALL
check the meeting again.

#### Scenario: Old meeting already checked
- **WHEN** a meeting ended on 1 March and its entry was checked on 5 March
- **THEN** a scan on 10 March uses the entry and sends no request for that meeting

#### Scenario: New occurrence of a recurring meeting
- **WHEN** an entry was checked on 5 March and the thread has an occurrence that ended on 8 March
- **THEN** a scan on 10 March checks that meeting again

#### Scenario: Check soon after the meeting
- **WHEN** a meeting ended at 10:00 and its entry was checked at 11:00 on the same day
- **THEN** the next scan checks that meeting again, because the transcript can appear later

### Requirement: Ignore the cache on request
`list` and `batch` SHALL accept `--refresh`. With it, the tool SHALL check
every meeting again and SHALL update the cache with the new results.

#### Scenario: Refresh
- **WHEN** the user runs `list --refresh`
- **THEN** the tool sends a meeting-content request for every meeting it checks

### Requirement: Damaged cache file
If `checked.json` cannot be read or parsed, the tool SHALL continue as if the
cache were empty and SHALL replace the file with a valid one.

#### Scenario: Cache file is not valid JSON
- **WHEN** `checked.json` holds text that is not JSON
- **THEN** `list` checks every meeting and completes without an error
