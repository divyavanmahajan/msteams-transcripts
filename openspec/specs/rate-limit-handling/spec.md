# rate-limit-handling Specification

## Purpose

Defines how the tool reacts when Teams or SharePoint refuse requests because
of rate limits, so that long scans finish with complete results or clearly
report what is missing.

## Requirements

### Requirement: Retry rate-limited requests
When a Teams or SharePoint request returns HTTP 429 or 503, the tool SHALL send
it again, up to the configured number of retries. The retry count SHALL come
from `--retries N`, else from `TT_RETRIES`, else 5. A value of 0 SHALL disable
retries.

#### Scenario: Request succeeds after a 429
- **WHEN** the meeting-content service returns HTTP 429 once and then HTTP 200
- **THEN** the tool uses the second response and does not report an error

#### Scenario: Retries disabled
- **WHEN** the user passes `--retries 0` and a request returns HTTP 429
- **THEN** the tool does not send the request again

### Requirement: Backoff between retries
The wait before retry `k` (counted from 0) SHALL be the value of the
`Retry-After` response header when it is present and valid, given either in
seconds or as an HTTP date. Otherwise it SHALL be 2 × 2^k seconds. No wait
SHALL be longer than 300 seconds. The tool SHALL log each wait to stderr.

#### Scenario: Retry-After in seconds
- **WHEN** a 429 response has the header `Retry-After: 7`
- **THEN** the tool waits 7 seconds before it sends the request again

#### Scenario: No Retry-After header
- **WHEN** the third retry is due and the response has no `Retry-After` header
- **THEN** the tool waits 8 seconds

#### Scenario: Very long Retry-After
- **WHEN** a response has the header `Retry-After: 3600`
- **THEN** the tool waits 300 seconds

### Requirement: Delay between meeting checks
`list` and `batch` SHALL accept `--delay SECONDS` (default 0). The tool SHALL
wait that long before each request to the meeting-content service. Meetings
taken from the cache SHALL NOT cause a wait.

#### Scenario: Delay set
- **WHEN** the user runs `list --delay 1.5` and four meetings need a check
- **THEN** the tool waits 1.5 seconds before each of the four requests

### Requirement: Rate limiting is distinct from no transcript
When the meeting-content request still fails with HTTP 429 or 503 after all
retries, the tool SHALL treat the meeting as not checked. It SHALL NOT treat
the meeting as one without a transcript.

#### Scenario: Get after repeated 429
- **WHEN** the user runs `get` with a thread identifier and every attempt returns HTTP 429
- **THEN** the tool stops with a message that says Teams is rate-limiting requests and that the user can try again later, and exits with status 1
