# msteams-transcripts

Download Microsoft Teams meeting transcripts from the command line, including
the meetings where the Download button is greyed out.

It drives a browser you are already signed in to, so it needs no admin consent,
no app registration and no Graph permissions, and it reaches exactly the
meetings you can open yourself. Anything you can read in the Recap tab, this
can save to a file.

```powershell
uvx msteams-transcripts browser
uvx msteams-transcripts list --from 2026-09-01
uvx msteams-transcripts get 3 --details
```

## Why the Download button being disabled does not matter

- **Listing meetings.** The Teams web client loads your calendar from its
  middle-tier API. Each online meeting carries a thread identifier.
- **Finding the transcript.** The Recap tab asks the meeting-content service
  about that thread. The reply lists resources; a transcript resource holds the
  OneDrive drive, item and transcript identifiers.
- **Reading the transcript.** The recap page renders it from SharePoint, at
  `/_api/v2.1/drives/<driveId>/items/<itemId>/media/transcripts/<id>/content`,
  in JSON or WebVTT. That call is authenticated by your SharePoint cookies
  alone. The whole transcript is already delivered to your browser in one
  request, so no scrolling or scraping is involved. The disabled button is a
  user-interface policy, not an access control.
- **Tokens.** The two Teams APIs want bearer tokens that the web client keeps
  encrypted in local storage. The tool captures them from the requests the
  Teams tab makes as it loads.

## Install

With [uv](https://docs.astral.sh/uv/), nothing to install:

```powershell
uvx msteams-transcripts --help
```

Or install it permanently:

```powershell
uv tool install msteams-transcripts     # or: pipx install msteams-transcripts
pip install msteams-transcripts         # into the current environment
```

Both `msteams-transcripts` and the shorter `teams-transcripts` are installed as
commands. Python 3.10 or newer is required. Playwright comes as a dependency,
but **do not run `playwright install`**: the tool attaches to the Edge or Chrome
already on your machine and downloads no browsers of its own.

## Walkthrough

A first session from a clean machine, start to finish.

**1. Start the browser.**

```powershell
uvx msteams-transcripts browser
```

An Edge window opens on Teams using a profile of its own. On a corporate,
Entra-joined PC it usually signs in by itself. If a sign-in page appears,
complete it there once. Leave the window open; you can minimise it. Recent Edge
and Chrome refuse remote debugging on your everyday profile, which is why a
separate one is used.

**2. See what is available.**

```powershell
uvx msteams-transcripts list --from 2026-09-01
```

`--to` defaults to `today`.

```
  #  Start (UTC)       Subject                                            Organizer
  1  2026-09-15 05:41  Weekly one to one                                  Priya Raman
  2  2026-09-15 06:09  Platform team sync                                 Tomas Lindqvist
  3  2026-09-16 09:02  Architecture review: storage tiering               Maya Okonkwo
12 transcript(s). Use:  msteams-transcripts get <#>
```

The first run takes 30 to 60 seconds while Teams loads and issues its tokens;
later runs in the same browser session are quicker. Rows are transcripts rather
than meetings, so a recurring meeting recorded twice appears twice.

To see only some meetings, filter by title. Both options are case-insensitive
regular expressions that can match anywhere in the subject:

```powershell
uvx msteams-transcripts list --from 2026-01-01 --title "architecture review" --exclude "cancelled"
```

**3. Download one transcript with the meeting details.**

```powershell
uvx msteams-transcripts get 3 --details
```

This writes `transcripts\2026-09-16 0902 - Architecture review storage tiering.txt`:

```
# Architecture review: storage tiering
# Date: 2026-09-16 09:02
# Source: https://contoso-my.sharepoint.com/personal/.../Recordings/Architecture-review....mp4
# Organizer: Maya Okonkwo <maya.okonkwo@example.com>
# Location: Microsoft Teams Meeting
# Invited (13):
#   Priya Raman <priya.raman@example.com> (Required, Accepted)
#   Tomas Lindqvist <tomas.lindqvist@example.com> (Required, Tentative)
#   ...
# Speakers in transcript (5):
#   Priya Raman (84 segments)
#   Maya Okonkwo (72 segments)
#   ...
# Files shared in meeting chat (1):
#   capacity-plan.xlsx  https://contoso.sharepoint.com/sites/...
# Invitation text:
#   Agenda: ...

[00:00:03] Priya Raman:
    Good morning everyone, let's start with the architecture review.
```

A sidecar `...meta.json` holds the same details as structured data: attendees
with response status, speakers with segment counts, shared files, invitation
text and the thread identifier.

**4. Download from a link instead.** Open the meeting in Teams, go to the Recap
tab, copy the address bar, and pass it:

```powershell
uvx msteams-transcripts get "https://teams.cloud.microsoft/l/meetingrecap?driveId=...&driveItemId=...&sitePath=..." --details -f all
```

This path does not touch the calendar and finishes in a few seconds.

**5. Archive a whole period.**

```powershell
uvx msteams-transcripts batch --from 2026-09-01 --to 2026-09-30 --details -o C:\Archive\teams
uvx msteams-transcripts batch --from 2026-01-01 --title "steering group" --skip-existing
uvx msteams-transcripts batch --from 2026-09-01 --to 2026-09-30 --only 3,7,12
```

Files with the same name are overwritten, unless you pass `--skip-existing`:
then a transcript whose files all exist is not downloaded again, so you can run
the same batch many times. Batch ends with a count of what was downloaded,
skipped and failed.

**6. Skipping the "Stay better connected with the Teams desktop app" popup**
when you open recap links yourself: change `/l/meetingrecap?` in the address to
`/_#/l/meetingrecap?`. That form opens the web client directly. The tool
already uses it internally.

## Long date ranges and rate limits

`list` and `batch` send one meeting-content request for each past online
meeting in the range. Over many months, Teams answers some of these with
HTTP 429 (too many requests). The tool handles this as follows:

- **Retry.** A request refused with HTTP 429 or 503 is sent again, up to
  `--retries` times (default 5). The wait is the `Retry-After` value from
  Teams when there is one, else 2, 4, 8, 16, ... seconds, never more than
  5 minutes.
- **Filter first.** With `--title` or `--exclude`, only matching meetings are
  checked, so fewer requests are sent.
- **Chunks.** Meetings are checked in chunks of `--chunk-days` days (default
  31), with progress after each chunk and a pause of `--chunk-pause` seconds
  (default 10) after a chunk that sent requests. `--delay` adds a wait before
  every request.
- **Cache.** Each answer is kept in `checked.json` in the state directory. A
  later run uses it for meetings checked at least a day after their latest
  occurrence ended, and asks again only for the others. `--refresh` checks
  everything again.
- **Report.** If a meeting still could not be checked, the rows that were found
  are printed as usual, the meetings that were not checked are named on
  stderr, and the exit status is 3. Run the same command again later; only
  those meetings, and new ones, are checked.

In `get`, a meeting that Teams kept refusing gives a rate-limit message, not
"No transcript was found".

## Commands

```
msteams-transcripts browser
msteams-transcripts list  --from YYYY-MM-DD [--to YYYY-MM-DD|today] [SCAN OPTIONS] [--json]
msteams-transcripts get   <row#|recap-url|thread-id> [-d] [-f txt|json|vtt|all] [-o DIR] [--skip-existing]
msteams-transcripts batch --from D [--to D] [SCAN OPTIONS] [-d] [-f FMT] [-o DIR] [--only 3,7,12] [--skip-existing]
```

| Option | Meaning |
|---|---|
| `-d`, `--details` | organizer, location, invited attendees with response status, speakers, shared files, invitation text, plus a `.meta.json` sidecar |
| `-f`, `--format` | `txt` (default), `json` for the raw Stream document, `vtt` for WebVTT, or `all` |
| `-o`, `--out` | output directory, `./transcripts` by default |
| `--skip-existing` | on `get` and `batch`, do not download a transcript whose files all exist |
| `--json` | on `list`, print the rows as JSON for scripting |
| `--only` | on `batch`, restrict to given row numbers |
| `--to` | on `list` and `batch`, the last day of the range; `today` by default |
| `--title REGEX`, `--exclude REGEX` | on `list` and `batch`, keep only meetings whose subject matches, or leave out those that match (case-insensitive) |
| `--delay SECONDS` | on `list` and `batch`, wait before each meeting check (default 0) |
| `--chunk-days DAYS`, `--chunk-pause SECONDS` | on `list` and `batch`, check meetings in chunks of this many days (default 31; 0 for one chunk) and pause after each chunk that sent requests (default 10) |
| `--refresh` | on `list` and `batch`, ignore the cache of checked meetings |
| `--retries N` | before the command: retries for a request refused with HTTP 429 or 503 (default 5) |
| `--port`, `--profile`, `--browser` | override the debugging port, profile directory or browser executable |

With `--json`, stdout holds only the JSON array; progress and errors go to
stderr. Each row has `n`, `subject`, `start` (ISO, UTC), `organizer`,
`threadId`, `iCalUID`, `driveId`, `driveItemId`, `transcriptId`, `host` and
`recapUrl`.

| Exit status | Meaning |
|---|---|
| 0 | success |
| 1 | an error you can correct; the message says what to do |
| 2 | invalid arguments |
| 3 | incomplete: meetings that could not be checked, or downloads that failed |
| 130 | interrupted |

The text format is:

```
[00:00:03] Speaker Name:
    what they said
    the next sentence by the same speaker
```

Timestamps are offsets from the start of the recording, not wall-clock time.
Row numbers used by `get N` come from the most recent `list`, cached in
`~/.teams_transcripts/last_list.json`, so they change between runs. For a
reference that stays valid, use the row's `recapUrl` from `list --json`:
`get "<recapUrl>"` works in any later run.

## Using it from an agent

`.claude/skills/teams-transcripts/SKILL.md` describes the tool for Claude Code
or another agent: preconditions, commands, output format, typical flows and
error handling. Claude Code picks it up automatically when working in this
project.

## Library use

```python
import asyncio
from pathlib import Path
from teams_transcripts import TeamsSession, download_ref, refs_from_recap_url

async def main():
    async with TeamsSession() as s:
        ref = refs_from_recap_url("https://teams.cloud.microsoft/l/meetingrecap?...")
        await download_ref(s, ref, Path("out"), "txt", details=True)

asyncio.run(main())
```

Anything the user can act on raises `TranscriptError`.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `TT_CDP_PORT` | `9222` | browser debugging port |
| `TT_PROFILE_DIR` | platform application-data directory | browser profile |
| `TT_BROWSER_EXE` | Edge, then Chrome, from the usual locations | browser executable |
| `TT_RETRIES` | `5` | retries for a request refused with HTTP 429 or 503 |
| `TT_STATE_DIR` | `~/.teams_transcripts` | where the last listing and the cache of checked meetings (`checked.json`) are kept |

## Troubleshooting

- **"The browser did not expose its debugging port"**: another window is
  already using the dedicated profile without the port. Close it, then run
  `browser` again.
- **"Could not capture a Teams token"**: the Teams tab in that window is not
  signed in. Sign in there, then retry.
- **"Could not capture the meeting-content token"**: open any meeting's Recap
  tab in that window, then retry.
- **"Teams is rate-limiting requests (HTTP 429)"**, or exit status 3 with
  meetings that could not be checked: wait a few minutes and run the same
  command again. Meetings already checked come from the cache. For long
  ranges, add `--title` to check fewer meetings, or `--delay 1` to send
  requests more slowly.
- **HTTP 403 when listing or downloading**: the recording belongs to a tenant
  or site you cannot read. The Recap tab would be empty for you too.
- **Not available through this tool**: the attendance report of who actually
  joined and when, collaborative Loop notes, and Copilot AI notes. `--details`
  gives the invited list from the calendar and who actually spoke per the
  transcript.
- **Recurring meetings** share one thread identifier. Each occurrence's
  transcript is listed separately with its own start time.

## Development

```powershell
git clone https://github.com/divyavanmahajan/msteams-transcripts
cd msteams-transcripts
pip install -e ".[dev]"
python -m pytest
```

The tests cover the pure functions in `model.py` and `formats.py`, the cache in
`cache.py`, the argument handling and the scan loop with a fake session. They
need neither a browser nor the network.

Behaviour is specified with [OpenSpec](https://github.com/Fission-AI/OpenSpec)
in `openspec/specs/`. A change starts as a proposal in `openspec/changes/` and
is archived into the specs when it ships; see `CLAUDE.md`.

Hatchling owns the version, read from `__version__` in
`src/teams_transcripts/__init__.py`. To release:

```powershell
hatch version patch            # or minor, major, or an explicit 1.2.3
git commit -am "Release 0.1.1"
git tag v0.1.1
git push --follow-tags
```

Pushing the tag runs `.github/workflows/publish.yml`, which refuses to continue
if the tag and the package version disagree, then builds, publishes to PyPI
through trusted publishing and creates a GitHub release. Trusted publishing is
configured once on PyPI under Publishing, naming this repository, the
`publish.yml` workflow and the `pypi` environment; no API token is stored.
Running the workflow by hand offers TestPyPI as the target.

## Licence

MIT. Transcripts are meeting content belonging to the people in them; this tool
only fetches what you already have access to, and what you do with it afterwards
is your responsibility.
