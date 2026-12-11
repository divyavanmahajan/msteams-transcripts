"""Argument handling and exit statuses. Nothing here starts a browser."""
from __future__ import annotations

import pytest

from teams_transcripts import cli
from teams_transcripts.config import SETTINGS


@pytest.fixture(autouse=True)
def no_browser(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("a browser was started")

    monkeypatch.setattr(cli, "TeamsSession", refuse)
    monkeypatch.setattr(cli, "ensure_browser", refuse)
    retries = SETTINGS.retries
    yield
    SETTINGS.retries = retries


def parse(*argv):
    return cli.build_parser().parse_args(list(argv))


def test_to_defaults_to_today():
    assert parse("list", "--from", "2026-09-01").to == "today"
    assert parse("batch", "--from", "2026-09-01").to == "today"


def test_scan_options_on_list_and_batch():
    for cmd in ("list", "batch"):
        a = parse(cmd, "--from", "2026-01-01", "--title", "review", "--exclude", "code", "--delay", "1.5",
                  "--chunk-days", "7", "--chunk-pause", "0", "--refresh")
        assert (a.title, a.exclude, a.delay, a.chunk_days, a.chunk_pause, a.refresh) == ("review", "code", 1.5, 7, 0, True)


def test_scan_defaults():
    a = parse("list", "--from", "2026-01-01")
    assert (a.delay, a.chunk_days, a.chunk_pause, a.refresh, a.title) == (0, 31, 10, False, None)


def test_skip_existing_on_get_and_batch():
    assert parse("get", "3", "--skip-existing").skip_existing
    assert parse("batch", "--from", "2026-01-01", "--skip-existing").skip_existing


def test_negative_values_are_refused():
    with pytest.raises(SystemExit) as ex:
        parse("list", "--from", "2026-01-01", "--delay", "-1")
    assert ex.value.code == 2


def test_retries_option_sets_the_setting():
    with pytest.raises(SystemExit):
        cli.main(["--retries", "2", "list", "--from", "2026-01-01", "--title", "("])
    assert SETTINGS.retries == 2


def test_invalid_title_stops_before_the_browser():
    with pytest.raises(SystemExit) as ex:
        cli.main(["list", "--from", "2026-01-01", "--title", "("])
    assert "--title is not a valid regular expression" in str(ex.value.code)


def test_invalid_date_is_a_readable_error():
    with pytest.raises(SystemExit) as ex:
        cli.main(["list", "--from", "01/09/2026"])
    assert "YYYY-MM-DD" in str(ex.value.code)


def test_end_before_start():
    with pytest.raises(SystemExit) as ex:
        cli.main(["batch", "--from", "2026-09-02", "--to", "2026-09-01"])
    assert "--to must not be before --from" in str(ex.value.code)


def test_incomplete_results_exit_with_status_3(monkeypatch):
    seen = {}

    async def fake_list(args):
        seen["title"] = args.title_re.pattern
        return cli.EXIT_INCOMPLETE

    monkeypatch.setattr(cli, "cmd_list", fake_list)
    with pytest.raises(SystemExit) as ex:
        cli.main(["list", "--from", "2026-01-01", "--title", "review"])
    assert ex.value.code == 3
    assert seen["title"] == "review"


def test_success_does_not_exit(monkeypatch):
    async def fake_list(args):
        return 0

    monkeypatch.setattr(cli, "cmd_list", fake_list)
    cli.main(["list", "--from", "2026-01-01"])
