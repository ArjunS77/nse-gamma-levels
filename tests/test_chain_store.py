"""Saved option chains, written by a site update with no network and read back."""

from dataclasses import replace
from datetime import date, timedelta

import pandas as pd
import pytest
from test_site import MONTHLY, NOW, WEEKLY, FakeClient, run

from gex.chain import LEG_COLUMNS, ChainSnapshot
from gex.chain_store import read_chain, save_chain
from gex.clock import MarketCalendar
from gex.levels import analyse

LOTS = {WEEKLY: 65, MONTHLY: 65}


@pytest.fixture
def calendar(config):
    return MarketCalendar(config.market_open, config.market_close, {date(2026, 12, 25)})


def saved(config):
    return sorted(path.relative_to(config.chains_dir).as_posix() for path in config.chains_dir.rglob("*.*"))


def a_chain(*expiries):
    """Uneven numbers, and one option that has never traded."""
    rows = [
        (expiry, strike, side, oi, change, volume, price, iv)
        for expiry in expiries
        for strike, side, oi, change, volume, price, iv in (
            (24900.0, "PE", 90123.5, -412.5, 3000451.0, 41.35, 12.07),
            (25000.0, "CE", 60001.0, 77.0, 912345.0, 101.1, 11.93),
            (25000.0, "PE", 50002.0, 0.0, 800001.0, 96.65, 0.0),
            (25100.0, "CE", 80333.0, 1205.0, 2100007.0, 55.05, 11.48),
            (32000.0, "CE", 0.0, 0.0, 0.0, 0.0, 0.0),
        )
    ]
    return ChainSnapshot("NIFTY", 25012.35, NOW, pd.DataFrame(rows, columns=LEG_COLUMNS), "NSE website")


def test_an_update_saves_the_chain_behind_its_levels(config, calendar, tmp_path):
    _, latest = run(config, calendar, tmp_path / "site", FakeClient())
    assert saved(config) == ["2026-12-23/BANKNIFTY_094500.json.gz", "2026-12-23/NIFTY_094500.json.gz"]
    for symbol, lot in (("NIFTY", 65), ("BANKNIFTY", 30)):
        chain, lots = read_chain(config.chains_dir / "2026-12-23" / f"{symbol}_094500.json.gz")
        assert (chain.symbol, chain.asof, chain.expiries) == (symbol, NOW, [WEEKLY, MONTHLY])
        assert lots == {WEEKLY: lot, MONTHLY: lot}
        first = replace(chain, legs=chain.legs[chain.legs["expiry"] == WEEKLY])
        for name, snapshot in (("nearest", first), ("all", chain)):
            levels, view = analyse(snapshot, lots, config).levels, latest["indices"][symbol][name]
            for level in ("net_gex", "call_gex", "put_gex", "call_wall", "put_wall", "max_gamma", "flip", "max_pain"):
                assert view[level] == pytest.approx(getattr(levels, level), abs=0.006), level


def test_a_chain_reads_back_exactly(config):
    original = a_chain(WEEKLY, MONTHLY)
    save_chain(config.chains_dir, original, LOTS)
    chain, lots = read_chain(config.chains_dir / "2026-12-23" / "NIFTY_094500.json.gz")
    pd.testing.assert_frame_equal(chain.legs, original.legs)
    assert (chain.symbol, chain.spot, chain.asof, chain.source) == ("NIFTY", 25012.35, NOW, "NSE website")
    assert lots == LOTS
    assert analyse(chain, lots, config).levels == analyse(original, LOTS, config).levels


def test_the_same_chain_time_is_saved_once(config, calendar, tmp_path):
    config.symbols = ["NIFTY"]
    first = config.chains_dir / "2026-12-23" / "NIFTY_094500.json.gz"
    run(config, calendar, tmp_path / "site", FakeClient())
    written = first.stat().st_mtime_ns
    for moment in (NOW, NOW + timedelta(seconds=20)):
        run(config, calendar, tmp_path / "site", FakeClient([moment]), now=moment)
    assert saved(config) == ["2026-12-23/NIFTY_094500.json.gz", "2026-12-23/NIFTY_094520.json.gz"]
    assert first.stat().st_mtime_ns == written


def test_later_expiries_that_arrive_late_complete_the_chain(config, calendar, tmp_path):
    config.symbols = ["NIFTY"]
    path = config.chains_dir / "2026-12-23" / "NIFTY_094500.json.gz"
    for fail_far, expiries in ((True, [WEEKLY]), (False, [WEEKLY, MONTHLY]), (True, [WEEKLY, MONTHLY])):
        run(config, calendar, tmp_path / "site", FakeClient(fail_far=fail_far))
        assert read_chain(path)[0].expiries == expiries
    assert len(saved(config)) == 1


@pytest.mark.parametrize("damage", [lambda b: b[:60], lambda b: b[:30] + b"\xff" * 40 + b[70:], lambda b: b""])
def test_a_damaged_file_is_replaced(config, damage):
    path = config.chains_dir / "2026-12-23" / "NIFTY_094500.json.gz"
    save_chain(config.chains_dir, a_chain(WEEKLY), LOTS)
    path.write_bytes(damage(path.read_bytes()))
    save_chain(config.chains_dir, a_chain(WEEKLY), LOTS)
    assert read_chain(path)[0].spot == 25012.35


def test_a_failed_save_does_not_stop_the_update(config, calendar, tmp_path, capsys):
    config.chains_dir.write_text("a file where the folder should be")
    done, latest = run(config, calendar, tmp_path / "site", FakeClient())
    assert done == ["NIFTY", "BANKNIFTY"] and set(latest["indices"]["NIFTY"]) == {"nearest", "all"}
    assert "NIFTY: the option chain was not saved (" in capsys.readouterr().out


def test_an_unexpected_value_does_not_stop_the_update(config, capsys):
    broken = a_chain(WEEKLY)
    broken.legs.loc[0, "ltp"] = float("nan")
    save_chain(config.chains_dir, broken, LOTS)
    save_chain(config.chains_dir, a_chain(WEEKLY), {})
    assert capsys.readouterr().out.count("NIFTY: the option chain was not saved (") == 2
    assert saved(config) == []
