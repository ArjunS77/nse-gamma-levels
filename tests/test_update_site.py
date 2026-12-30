"""Whole runs of update_site.py by a laptop and GitHub, with a made-up clock and NSE.

Both work in one folder, as if git had already shared their files. test_archive.py covers the sharing itself.
"""

import argparse
import csv
from datetime import date, datetime, timedelta

import pytest
from test_runlog import CALENDAR_HOLIDAYS, at
from test_site import NEW, FakeClient

import update_site
from gex import alerts, archive, site_data
from gex.clock import MarketCalendar

BLOCKED = ("NIFTY", "BANKNIFTY")


class World:
    """`laptop` and `github` do what one scheduled update does on each."""

    def __init__(self, folder, config, patch):
        self.config, self.patch, self.now = config, patch, None
        self.chains_dir, self.data = config.chains_dir, folder / "site"
        self.calendar = MarketCalendar(config.market_open, config.market_close, CALENDAR_HOLIDAYS)
        self.sent, self.closed, self.published = [], [], []
        patch.setattr(update_site, "now_ist", lambda: self.now)
        patch.setattr(update_site, "update", self.update)
        patch.setattr(update_site, "sync", lambda: None)
        patch.setattr(update_site, "publish", lambda message: self.published.append(message) or "Published.")
        patch.setattr(archive, "attach", lambda folder, root: folder.mkdir(parents=True, exist_ok=True))
        patch.setattr(archive, "publish", lambda folder, message, prepare: prepare() or "Saved.")
        patch.setattr(alerts, "open_issue", lambda title, text: self.sent.append(("issue", title)) or True)
        patch.setattr(alerts, "notify", lambda title, text: self.sent.append(("laptop", title)) or True)
        patch.setattr(alerts, "close_issues", lambda text: self.closed.append(text) or 1)

    def laptop(self, *args, **kwargs):
        return self.run("false", *args, **kwargs)

    def github(self, *args, **kwargs):
        return self.run("true", *args, **kwargs)

    def run(self, on_github, now, chain="same", broken=(), force=False, empty=()):
        """`chain` is the time NSE's chain carries, or the same as `now`."""
        self.now = now if isinstance(now, datetime) else at(now)
        client = FakeClient([self.now if chain == "same" else chain], broken=broken, empty=empty)
        client.participant_oi = lambda day: ""
        self.patch.setenv("GITHUB_ACTIONS", on_github)
        self.patch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
        args = argparse.Namespace(force=force, push=True, out=self.data, scheduled=False)
        return update_site.run(args, self.config, client, self.calendar)

    def update(self, config, client, calendar, folder, results):
        def sleep(seconds):
            self.now += timedelta(seconds=seconds)

        return site_data.update(config, client, calendar, folder, now=lambda: self.now, sleep=sleep, results=results)

    def files(self, pattern):
        return sorted(path.relative_to(self.chains_dir).as_posix() for path in self.chains_dir.glob(pattern))

    def day(self):
        return list(csv.DictReader(open(self.chains_dir / "log.csv", encoding="utf-8")))[-1]


@pytest.fixture
def world(tmp_path, config, monkeypatch):
    return World(tmp_path, config, monkeypatch)


def test_partial_updates_are_marked_in_the_log_without_an_alert(world, capsys):
    for time in ("09:15:40", "09:45:40", "10:15:40"):
        assert world.github(time, empty=(NEW,)) == 0
    assert world.github("10:45:40") == 0
    assert "Slot 09:15: partial. NIFTY 09:15:40 (partial, 2 of 3 expiries." in capsys.readouterr().out
    day = world.day()
    assert (day["successful"], day["missed"], day["partial"]) == ("4", "0", "3")
    assert day["partial_times"] == "09:15 09:45 10:15" and world.sent == []
    page = (world.chains_dir / "LOG.md").read_text(encoding="utf-8")
    assert "| 2026-12-28 | 4 | 4 | 0 | 3 (09:15, 09:45, 10:15) | 0 of 0 | 4 of 4 | 8 |" in page
    assert "BANKNIFTY 09:15:40 (partial, 2 of 3 expiries. NSE sent no contracts for 30-Dec-2031)" in page


LAST_SESSION = at("15:45", date(2026, 12, 24))
ITS_CHAINS = ["2026-12-24/BANKNIFTY_154500.json.gz", "2026-12-24/NIFTY_154500.json.gz"]


def test_both_computers_are_logged_and_the_same_chain_is_kept_once(world):
    stamp = at("09:15:40")
    assert world.laptop("09:15:45", chain=stamp) == 0
    assert world.github("09:16:10", chain=stamp) == 0
    assert world.github("09:46:10") == 0
    assert world.files("*/*.gz") == [
        f"2026-12-28/{symbol}_{time}.json.gz" for symbol in ("BANKNIFTY", "NIFTY") for time in ("091540", "094610")
    ]
    day = world.day()
    assert (day["expected"], day["successful"], day["missed"], day["chains_saved"]) == ("2", "2", "0", "4")
    assert (day["laptop_ok"], day["laptop_runs"], day["github_ok"], day["github_runs"]) == ("1", "1", "2", "2")


@pytest.mark.parametrize("day", [date(2026, 12, 25), date(2026, 12, 26), date(2026, 12, 27)])
def test_nothing_is_saved_on_holidays_and_weekends(world, day, capsys):
    for run in (world.laptop, world.github):
        assert run(at("09:15:05", day), chain=LAST_SESSION) == 0
    assert not world.chains_dir.exists() and not world.data.exists() and not world.published and not world.sent
    assert capsys.readouterr().out.count("is not a trading day. Nothing to do.") == 2


def test_an_old_chain_is_never_a_new_session(world):
    """A closure missing from the holiday list: NSE keeps showing the last session's chain."""
    world.laptop(LAST_SESSION + timedelta(minutes=5), chain=LAST_SESSION)
    world.github("09:15:30", chain=LAST_SESSION)
    world.github("09:45:30", chain=LAST_SESSION)
    assert world.files("*/*.gz") == ITS_CHAINS
    assert [path.name for path in (world.data / "history").iterdir()] == ["2026-12-24.json"]
    assert world.day()["successful"] == "0"
    assert world.sent == [("issue", "NSE levels: 2 updates in a row missed on 28 Dec (09:15 to 09:45)")]


def test_nse_blocking_github_alerts_only_if_the_laptop_is_off_too(world):
    for time in ("09:15", "09:45", "10:15"):
        world.laptop(f"{time}:05")
        assert world.github(f"{time}:40", broken=BLOCKED) == 0  # not a red run on GitHub: it is on record
    assert not world.sent and world.day()["successful"] == "3"
    for time in ("10:45", "11:15", "11:45"):
        world.github(f"{time}:40", broken=BLOCKED)
    assert world.sent == [("issue", "NSE levels: 2 updates in a row missed on 28 Dec (10:45 to 11:15)")]
    world.closed.clear()
    world.github("12:15:40")
    assert world.closed == ["Updates are working again, at 12:15."]
    assert world.day()["missed_times"] == "10:45 11:15 11:45"


def test_the_laptop_reports_a_gap_if_github_is_not_running(world):
    world.laptop("09:15:05")
    world.laptop("11:20:05")
    assert world.sent == [("laptop", "NSE levels: 3 updates in a row missed on 28 Dec (09:45 to 10:45)")]


def test_the_first_run_waits_for_todays_chain_and_the_last_for_the_closing_one(world, capsys):
    world.laptop("09:15:05", chain=LAST_SESSION)
    assert capsys.readouterr().out.count("NSE is still showing the chain from 2026-12-24T15:45") == 5
    assert world.day()["successful"] == "0"
    world.laptop("15:45:05", chain=at("15:44:50"))
    assert capsys.readouterr().out.count("NSE is still showing the chain from 2026-12-28T15:44") == 5
    assert world.day()["successful"] == "1"


def test_late_runs_only_check_the_day(world):
    world.laptop("09:15:05")
    assert world.github("20:40:00", broken=BLOCKED) == 0
    assert world.sent == [("issue", "NSE levels: 13 updates in a row missed on 28 Dec (09:45 to 15:45)")]
    assert (world.day()["github_runs"], world.day()["expected"]) == ("0", "14")


def test_a_forced_run_on_a_holiday_updates_but_is_not_logged(world):
    assert world.github(at("10:00", date(2026, 12, 25)), chain=LAST_SESSION, force=True) == 0
    assert world.files("*/*.gz") == ITS_CHAINS and not world.files("runs/*")
    assert len(world.published) == 1 and (world.data / "history" / "2026-12-24.json").exists()


def test_a_crash_in_one_index_is_logged_and_the_other_still_updates(world):
    def odd(self, symbol, expiries, real=FakeClient.chain):
        if symbol == "NIFTY":
            raise KeyError("records")
        return real(self, symbol, expiries)

    world.patch.setattr(FakeClient, "chain", odd)
    assert world.laptop("09:15:05") == 1
    assert "NIFTY failed: KeyError: 'records', BANKNIFTY 09:15:05" in (world.chains_dir / "LOG.md").read_text()


def test_no_connection_to_github_still_saves_the_chain(world):
    def unreachable(*args):
        raise update_site.PublishError("no connection")

    undone = []
    for module, name in ((update_site, "sync"), (archive, "attach"), (archive, "publish")):
        world.patch.setattr(module, name, unreachable)
    world.patch.setattr(update_site, "discard", lambda: undone.append(1))
    assert world.laptop("09:15:05") == 1
    assert len(world.files("*/*.gz")) == 2 and undone and not world.published
