"""The record of due, successful and missed updates, on made-up days."""

import csv
import json
from datetime import date, datetime, timedelta

import pytest

from gex import runlog
from gex.clock import IST, MarketCalendar

MONDAY = date(2026, 12, 28)
CALENDAR_HOLIDAYS = {date(2026, 12, 25)}


def at(text, day=MONDAY):
    return datetime.fromisoformat(f"{day}T{text}").replace(tzinfo=IST)


def add(config, time, who="laptop", nifty="same", bank="same"):
    """A run started at `time`. An index's chain is from `same` time, another time, or None if it failed."""
    started = at(time)
    chains = {
        symbol: (None, "HTTP 403") if chain is None else ((started if chain == "same" else at(chain)).isoformat(), None)
        for symbol, chain in (("NIFTY", nifty), ("BANKNIFTY", bank))
    }
    return runlog.record(config.chains_dir, started, started + timedelta(seconds=30), who, chains, config)


def test_updates_are_due_every_half_hour_until_the_closing_chain(config):
    times = [f"{slot:%H:%M}" for slot in runlog.slots(MONDAY, config)]
    assert (times[0], times[1], times[-2], times[-1], len(times)) == ("09:15", "09:45", "15:15", "15:45", 14)
    assert runlog.slot_of(at("09:14:59"), config) is None
    assert f"{runlog.slot_of(at('09:44:59'), config):%H:%M}" == "09:15"
    assert f"{runlog.slot_of(at('17:30'), config):%H:%M}" == "15:45"


def test_an_old_chain_does_not_count_as_a_new_one(config):
    assert add(config, "09:15:20")["ok"]
    friday = runlog.outcome("2026-12-24T15:45:00+05:30", at("09:15"))
    assert friday == runlog.OLD
    frozen = add(config, "12:15:20", nifty="11:20:00")
    assert not frozen["ok"] and frozen["indices"]["BANKNIFTY"]["status"] == runlog.OK
    assert "NIFTY old chain from 2026-12-28 11:20:00" in runlog.describe(frozen)


def test_a_slot_needs_every_index_from_any_computer(config):
    add(config, "09:15:10", "laptop", bank=None)
    add(config, "09:15:50", "github-timer", nifty=None)
    add(config, "09:45:10", "github-timer", nifty=None, bank=None)
    due, lost = runlog.missed(config.chains_dir, MONDAY, at("09:46"), config)
    assert (due, lost) == (["09:15", "09:45"], ["09:45"])
    add(config, "09:47:10", "laptop")
    assert runlog.missed(config.chains_dir, MONDAY, at("09:48"), config) == (["09:15", "09:45"], [])


def test_a_partial_chain_counts_as_saved_but_is_marked(config):
    short = {"NIFTY": (at("09:15:05").isoformat(), "1 of 18 expiries. No reply | HTTP 403"),
             "BANKNIFTY": (at("09:15:06").isoformat(), None)}  # fmt: skip
    run = runlog.record(config.chains_dir, at("09:15:10"), at("09:16"), "github-timer", short, config)
    assert run["ok"] and runlog.verdict(run) == "partial"
    assert runlog.describe(run) == "NIFTY 09:15:05 (partial, 1 of 18 expiries. No reply / HTTP 403), BANKNIFTY 09:15:06"
    assert runlog.missed(config.chains_dir, MONDAY, at("09:20"), config) == (["09:15"], [])
    assert runlog.partial(config.chains_dir, MONDAY, ["09:15"], config) == ["09:15"]
    assert runlog.verdict(add(config, "09:17:10", "laptop", bank=None)) == "missed"
    assert runlog.partial(config.chains_dir, MONDAY, ["09:15"], config) == []  # the laptop had all of NIFTY


def test_an_old_partial_chain_is_still_old(config):
    assert runlog.outcome("2026-12-24T15:45:00+05:30", at("09:15"), "1 of 18 expiries") == runlog.OLD


def test_a_slot_nobody_tried_counts_only_once_it_is_over(config):
    add(config, "09:15:10")
    assert runlog.missed(config.chains_dir, MONDAY, at("10:14"), config) == (["09:15"], [])
    assert runlog.missed(config.chains_dir, MONDAY, at("10:15"), config) == (["09:15", "09:45"], ["09:45"])
    due, lost = runlog.missed(config.chains_dir, MONDAY, at("10:00", MONDAY + timedelta(days=1)), config)
    assert (len(due), len(lost)) == (14, 13)


@pytest.mark.parametrize(
    "lost,expected",
    [("", []), ("b", []), ("ab", [["a", "b"]]), ("bcd", [["b", "c", "d"]]), ("abde", [["a", "b"], ["d", "e"]]),
     ("ace", [])],
)  # fmt: skip
def test_gaps_are_two_or_more_in_a_row(lost, expected):
    assert runlog.gaps(list("abcde"), list(lost)) == expected


def test_the_log_has_every_trading_day_and_no_others(config):
    calendar = MarketCalendar(config.market_open, config.market_close, CALENDAR_HOLIDAYS | {date(2026, 12, 30)})
    add(config, "09:15:10")
    add(config, "09:15:50", "github-timer", nifty=None, bank=None)
    config.log_start = date(2026, 12, 25)  # a holiday, then a weekend
    runlog.write_log(config.chains_dir, calendar, at("12:00", date(2026, 12, 31)), config)
    rows = list(csv.DictReader(open(config.chains_dir / "log.csv", encoding="utf-8")))
    assert [row["date"] for row in rows] == ["2026-12-28", "2026-12-29", "2026-12-31"]
    first, second, today = rows
    assert (first["expected"], first["successful"], first["missed"]) == ("14", "1", "13")
    assert (first["laptop_ok"], first["laptop_runs"], first["github_ok"], first["github_runs"]) == ("1", "1", "0", "1")
    assert (second["successful"], second["missed"]) == ("0", "14")
    assert (today["expected"], today["missed_times"].split()[-1]) == ("5", "11:15")
    assert "| 2026-12-28 | 14 | 1 | 13 (09:45, " in (config.chains_dir / "LOG.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "event,forced,expected",
    [(None, False, "laptop"), (None, True, "laptop-by-hand"), ("workflow_dispatch", False, "github-timer"),
     ("workflow_dispatch", True, "github-by-hand"), ("schedule", False, "github-schedule")],
)  # fmt: skip
def test_the_source_is_named(monkeypatch, event, forced, expected):
    for name, value in (("GITHUB_ACTIONS", event and "true"), ("GITHUB_EVENT_NAME", event)):
        monkeypatch.setenv(name, value) if value else monkeypatch.delenv(name, raising=False)
    assert runlog.source(forced) == expected


def test_a_run_reads_back(config):
    add(config, "09:15:10", bank=None)
    (path,) = (config.chains_dir / "runs" / "2026-12-28").iterdir()
    assert path.name == "091510_laptop.json"
    assert json.loads(path.read_text())["indices"]["BANKNIFTY"] == {
        "status": "failed", "chain_time": None, "problem": "HTTP 403",
    }  # fmt: skip
