# browser-session Specification

## Purpose

Gives the tool an authenticated way to reach Teams and SharePoint through a
dedicated browser profile that the user signs in to, without app registration,
admin consent or stored credentials.

## Requirements

### Requirement: Dedicated browser profile
The tool SHALL start Edge or Chrome with a dedicated profile directory and a
remote debugging port, and SHALL reuse a browser that already listens on that
port.

#### Scenario: Browser already running
- **WHEN** the user runs `browser` and the debugging port answers
- **THEN** the tool returns at once without starting a second browser

#### Scenario: Browser not running
- **WHEN** the user runs any command and the debugging port does not answer
- **THEN** the tool starts the browser with the dedicated profile on the configured port and opens Teams

#### Scenario: No browser executable
- **WHEN** no Edge or Chrome executable is found
- **THEN** the tool stops with a message that tells the user to set `TT_BROWSER_EXE` or pass `--browser`

### Requirement: Configurable settings
The debugging port, the profile directory, the browser executable and the
state directory SHALL be configurable through the environment variables
`TT_CDP_PORT`, `TT_PROFILE_DIR`, `TT_BROWSER_EXE` and `TT_STATE_DIR`, and the
first three also through `--port`, `--profile` and `--browser`.

#### Scenario: Command-line override
- **WHEN** the user passes `--port 9333`
- **THEN** the tool uses port 9333 even if `TT_CDP_PORT` has a different value

### Requirement: Token capture
The tool SHALL get the bearer tokens for the Teams calendar and meeting-content
services only from requests that the signed-in Teams tab makes. It SHALL NOT
store tokens on disk.

#### Scenario: Teams is not signed in
- **WHEN** no calendar token appears within the wait period
- **THEN** the tool stops with a message that tells the user to sign in to Teams in the dedicated browser window

### Requirement: Readable errors
Errors that the user can correct SHALL be printed as one message without a
traceback, and the process SHALL exit with a non-zero status.

#### Scenario: Error the user can correct
- **WHEN** a command fails because of a condition that the user can correct
- **THEN** the tool prints the message to stderr and exits with status 1

### Requirement: Clean standard output
Progress and error messages SHALL go to stderr, so that stdout holds only the
`list` table or JSON output.

#### Scenario: Scripted use
- **WHEN** the user runs `list --json` and sends stdout to a JSON parser
- **THEN** the parser receives only the JSON array
