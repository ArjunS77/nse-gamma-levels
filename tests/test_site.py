"""The website's data files, built from a made-up chain with no network."""

import json
from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from gex import participants, site_data
from gex.chain import LEG_COLUMNS, ChainSnapshot
from gex.chain_store import read_chain
from gex.clock import IST, MarketCalendar
from gex.nse_client import NoContracts, NSEError, dates_text

WEEKLY, MONTHLY, NEW = date(2026, 12, 29), date(2027, 1, 25), date(2031, 12, 30)
NOW = datetime(2026, 12, 23, 9, 45, tzinfo=IST)
PARTICIPANTS = '''""Participant wise Open Interest (no. of contracts) in Equity Derivatives as on Dec 22, 2026"",,
Client Type,Future Index Long,Option Index Call Long,Option Index Put Long,Option Index Call Short,Option Index Put Short
Client,1,2846431,2042225,2665128,2500822
DII,1,7399,49720,1422,1279
FII,1,505023,723925,671523,391618
Pro,1,821294,678870,842074,601021
TOTAL,4,4180147,3494739,4180147,3494739
'''


class FakeClient:
    """Stands in for NSEClient. `times` are the chain times returned by successive fetches.

    `empty` are expiries that NSE lists but has no contracts for.
    """

    def __init__(self, times=(NOW,), broken=(), fail_far=False, empty=()):
        self.times, self.broken, self.fail_far, self.empty = list(times), broken, fail_far, empty

    def expiries(self, symbol):
        if symbol in self.broken:
            raise NSEError("blocked")
        return sorted({WEEKLY, MONTHLY, *self.empty})

    def chain(self, symbol, expiries):
        if WEEKLY not in expiries:
            if self.fail_far:
                raise NSEError("timeout")
            asof = NOW
        else:
            asof = self.times.pop(0) if len(self.times) > 1 else self.times[0]
        rows = [
            (expiry, strike, side, oi, 0.0, 5.0, 10.0, 12.0)
            for expiry in expiries if expiry not in self.empty
            for strike, side, oi in ((24900.0, "PE", 900.0), (25000.0, "CE", 100.0),
                                     (25000.0, "PE", 100.0), (25100.0, "CE", 800.0), (32000.0, "CE", 1.0))
        ]  # fmt: skip
        if not rows:
            raise NoContracts(f"NSE sent no contracts for {symbol} {dates_text(expiries)}")
        return ChainSnapshot(symbol, 25000.0, asof, pd.DataFrame(rows, columns=LEG_COLUMNS), "NSE website")

    def lot_sizes(self):
        return {"NIFTY": {"DEC-26": 65, "JAN-27": 65}, "BANKNIFTY": {"DEC-26": 30, "JAN-27": 30}}

    def participant_oi(self, day):
        if day != date(2026, 12, 22):
            raise NSEError("404")
        return PARTICIPANTS


@pytest.fixture
def calendar(config):
    return MarketCalendar(config.market_open, config.market_close, {date(2026, 12, 25)})


def run(config, calendar, folder, client, now=NOW, **kwargs):
    done = site_data.update(config, client, calendar, folder, now=lambda: now, **kwargs)
    return done, json.loads((folder / "latest.json").read_text()) if (folder / "latest.json").exists() else None


def test_latest_has_both_views_with_the_same_levels_as_the_calculator(config, calendar, tmp_path):
    done, latest = run(config, calendar, tmp_path, FakeClient())
    assert done == ["NIFTY", "BANKNIFTY"]
    nearest, combined = latest["indices"]["NIFTY"]["nearest"], latest["indices"]["NIFTY"]["all"]
    assert (nearest["call_wall"], nearest["put_wall"], nearest["expiry_count"]) == (25100, 24900, 1)
    assert nearest["put_wall"] < nearest["spot"] < nearest["call_wall"]
    for side in ("call", "put"):
        assert nearest["walls"][side][0] == [nearest[f"{side}_wall"], nearest[f"{side}_wall_net_gex"]]
    assert nearest["max_gamma"] in (24900, 25000, 25100) and nearest["max_gamma_gex"] > 0
    assert combined["expiry_count"] == 2 and combined["call_gex"] > nearest["call_gex"]
    assert nearest["net_gex"] == pytest.approx(nearest["call_gex"] + nearest["put_gex"], abs=0.02)
    assert [row[0] for row in nearest["strikes"]] == [24900, 25000, 25100]  # 32000 is out of range
    daily = (tmp_path / "net_gex_history.csv").read_text().splitlines()
    assert len(daily) == 3
    assert f",{nearest['net_gex']},{nearest['gross_gex']},{combined['net_gex']},{combined['gross_gex']},live" in daily[2]
    assert latest["market"]["holidays"] == ["2026-12-25"]
    assert nearest["monthly"] and 3 < nearest["sessions_to_expiry"] < 4  # 24, 28, 29 December and most of today
    assert 0 < nearest["expected_move"]["points"] < 250 and not nearest["expected_move"]["next_session"]
    split = combined["split"]
    assert split["nearest"]["net_gex"] == nearest["net_gex"] and split["all"]["net_gex"] == combined["net_gex"]
    assert split["nearest"]["share"] + split["later"]["share"] == pytest.approx(1, abs=2e-4)
    assert latest["participants"]["groups"]["FII"]["call_net"] == 505023 - 671523


def test_history_grows_without_repeats(config, calendar, tmp_path):
    later = NOW + timedelta(minutes=30)
    for moment in (NOW, NOW, later):
        run(config, calendar, tmp_path, FakeClient([moment]), now=moment)
    day = json.loads((tmp_path / "history" / "2026-12-23.json").read_text())
    rows = day["indices"]["NIFTY"]["nearest"]
    assert [row["chain_time"][11:16] for row in rows] == ["09:45", "10:15"]
    assert set(rows[0]) == set(site_data.HISTORY_FIELDS)


def test_one_failed_index_keeps_its_old_numbers(config, calendar, tmp_path):
    run(config, calendar, tmp_path, FakeClient())
    later = NOW + timedelta(minutes=30)
    done, latest = run(config, calendar, tmp_path, FakeClient([later], broken=("NIFTY",)), now=later)
    assert done == ["BANKNIFTY"]
    assert latest["indices"]["NIFTY"]["nearest"]["chain_time"][11:16] == "09:45"
    assert latest["indices"]["BANKNIFTY"]["nearest"]["chain_time"][11:16] == "10:15"


def test_nothing_is_written_when_everything_fails(config, calendar, tmp_path):
    done, latest = run(config, calendar, tmp_path, FakeClient(broken=("NIFTY", "BANKNIFTY")))
    assert (done, latest) == ([], None)


def test_nearest_still_updates_when_far_expiries_fail(config, calendar, tmp_path):
    done, latest = run(config, calendar, tmp_path, FakeClient(fail_far=True))
    assert done == ["NIFTY", "BANKNIFTY"] and "all" not in latest["indices"]["NIFTY"]


def views_and_results(config, calendar, folder, client, now=NOW):
    results = {}
    _, latest = run(config, calendar, folder, client, now=now, results=results)
    return latest["indices"]["NIFTY"], results["NIFTY"]


def test_a_new_expiry_without_contracts_does_not_hold_back_the_others(config, calendar, tmp_path):
    whole, complete = views_and_results(config, calendar, tmp_path / "a", FakeClient())
    views, result = views_and_results(config, calendar, tmp_path / "b", FakeClient(empty=(NEW,)))
    assert views == whole  # it had nothing in it, so no number changes
    assert complete == (NOW.isoformat(), None)
    assert result == (NOW.isoformat(), "2 of 3 expiries. NSE sent no contracts for 30-Dec-2031")
    saved, _ = read_chain(config.chains_dir / "2026-12-23" / "NIFTY_094500.json.gz")
    assert saved.expiries == [WEEKLY, MONTHLY]


def test_the_combined_view_is_not_updated_without_an_expiry_that_matters(config, calendar, tmp_path):
    before, _ = views_and_results(config, calendar, tmp_path, FakeClient())
    assert before["all"]["main_expiries"] == ["2026-12-29", "2027-01-25"]
    for minutes in (30, 60):  # it is remembered for as long as it is missing
        later = NOW + timedelta(minutes=minutes)
        client = FakeClient([later], empty=(MONTHLY, NEW))
        client.chain = with_a_little_of(NEW, client.chain) if minutes == 60 else client.chain
        views, result = views_and_results(config, calendar, tmp_path, client, now=later)
        assert views["nearest"]["chain_time"] == later.isoformat() and views["all"] == before["all"]
        assert "NSE sent no contracts for" in result[1] and "25-Jan-2027" in result[1]


def with_a_little_of(expiry, chain):
    """The same client, but `expiry` now has a single contract open."""

    def changed(symbol, expiries):
        if expiry not in expiries:
            return chain(symbol, expiries)
        legs = pd.DataFrame([(expiry, 25000.0, "CE", 1.0, 0.0, 1.0, 10.0, 12.0)], columns=LEG_COLUMNS)
        return ChainSnapshot(symbol, 25000.0, NOW, legs, "NSE website")

    return changed


def test_an_expiry_with_almost_no_open_interest_does_not_matter():
    legs = pd.DataFrame({"expiry": [WEEKLY, WEEKLY, MONTHLY, NEW], "oi": [600.0, 400.0, 1.5, 0.5]})
    assert site_data.main_expiries(legs) == ["2026-12-29", "2027-01-25"]


def test_a_failure_part_way_is_reported_as_partial(config, calendar, tmp_path):
    _, result = views_and_results(config, calendar, tmp_path, FakeClient(fail_far=True))
    assert result == (NOW.isoformat(), "1 of 2 expiries. timeout")


def test_waits_at_the_open_for_todays_chain(config, calendar, tmp_path):
    yesterday, opening, naps = NOW - timedelta(days=1), NOW.replace(hour=9, minute=15), []
    config.symbols = ["NIFTY"]
    client = FakeClient([yesterday, yesterday, opening])
    _, latest = run(config, calendar, tmp_path, client, now=opening, sleep=naps.append)
    assert naps == [60, 60]
    assert latest["indices"]["NIFTY"]["nearest"]["chain_time"][:16] == "2026-12-23T09:15"


@pytest.mark.parametrize(
    "moment,expected",
    [("2026-12-23T09:14", False), ("2026-12-23T09:15", True), ("2026-12-23T16:10", True),
     ("2026-12-23T18:00", False), ("2026-12-25T11:00", False), ("2026-12-26T11:00", False)],
)  # fmt: skip
def test_runs_only_on_trading_days(calendar, moment, expected):
    assert site_data.should_run(calendar, datetime.fromisoformat(moment).replace(tzinfo=IST)) is expected


def test_participants_fall_back_to_the_last_published_day(calendar):
    evening = NOW.replace(hour=16)
    found = participants.latest(FakeClient(), calendar, evening, None)
    assert found["date"] == "2026-12-22"
    assert found["groups"]["Client"]["put_net"] == 2042225 - 2500822
    assert participants.latest(FakeClient(), calendar, NOW, found) is found
