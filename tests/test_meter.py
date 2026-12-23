"""The Net GEX Meter: the daily history, the zones and the percentile."""

from datetime import date, timedelta

import pytest

from gex import meter
from gex.config import ROOT, load_config

START = date(2026, 1, 1)


def view(day, net_gex, clock="15:30", sessions=3, gross=100.0, width=0.05):
    return {
        "chain_time": f"{day}T{clock}:00+05:30", "spot": 25000, "net_gex": net_gex, "gross_gex": gross,
        "ratio": net_gex / gross, "neutral_width": width, "sessions_to_expiry": sessions,
    }  # fmt: skip


def history(values, sessions=None, symbol="NIFTY"):
    """One row per day, oldest first. Total GEX is always 100, so net GEX is also the ratio in percent."""
    rows = {}
    for i, value in enumerate(values):
        day = (START + timedelta(days=i)).isoformat()
        rows[day, symbol] = {
            "date": day, "symbol": symbol, "sessions_to_expiry": str(sessions[i] if sessions else 3),
            "net_gex_nearest": str(value), "gross_gex_nearest": "100", "net_gex_all": "", "gross_gex_all": "",
        }  # fmt: skip
    return rows


def read(past, value, lookback=90, enough=20, sessions=None, **kwargs):
    today = (START + timedelta(days=len(past))).isoformat()
    return meter.reading(history(past, sessions), "NIFTY", "nearest", view(today, value, **kwargs), lookback, enough)


@pytest.mark.parametrize("ratio,zone", [(-6, "negative"), (-5, "neutral"), (0, "neutral"), (5, "neutral"), (6, "positive")])
def test_the_neutral_zone_is_as_wide_as_the_reading_says(ratio, zone):
    assert read([1, 2], ratio)["zone"] == zone
    assert read([1, 2], ratio, width=0.0)["zone"] == ("neutral" if ratio == 0 else "positive" if ratio > 0 else "negative")


def test_zones_never_claim_a_direction_or_a_range():
    words = " ".join(f"{name} {text}" for name, text in meter.ZONES.values()).lower()
    assert not any(word in words for word in ("bull", "bear", "support", "resistance", "range", "trend"))


def test_lowest_is_0_highest_is_100_and_ties_sit_between():
    past = [10, 20, 30, 40]
    assert [read(past, v)["percentile"] for v in (5, 45, 25, 20)] == [0, 100, 50, 38]


def test_only_days_at_a_similar_time_to_expiry_count():
    past, sessions = [1] * 10 + [50] * 10, [1] * 10 + [5] * 10
    near = read(past, 20, enough=5, sessions=sessions, **{"width": 0.05})
    assert (near["days"], near["percentile"]) == (20, 50)  # 3 sessions left is as far from both groups
    close = meter.reading(history(past, sessions), "NIFTY", "nearest", view("2026-02-01", 20, sessions=5), 90, 5)
    assert (close["days"], close["sessions"], close["percentile"]) == (10, [5, 5], 0)
    more = meter.reading(history(past, sessions), "NIFTY", "nearest", view("2026-02-01", 20, sessions=5), 90, 15)
    assert (more["days"], more["sessions"]) == (20, [1, 5])  # too few, so it widens until there are enough


def test_the_lookback_sets_how_far_back_it_looks():
    # High values long ago, low ones for the last 59 days, and today in the middle.
    past = [90] * 70 + [1] * 59
    assert (read(past, 50, lookback=60)["percentile"], read(past, 50, lookback=60)["days"]) == (100, 59)
    assert read(past, 50, lookback=120)["percentile"] == round(100 * 59 / 119)


def test_the_first_day_has_a_zone_but_no_percentile():
    result = read([], 80)
    assert (result["zone"], result["percentile"], result["days"], result["sessions"]) == ("positive", None, 0, [])


def test_other_indices_old_rows_and_later_days_are_ignored():
    rows = history([1, 2, 3]) | history([70, 80, 90], symbol="BANKNIFTY")
    assert meter.reading(rows, "NIFTY", "nearest", view("2026-01-02", 2), 90, 20)["days"] == 1
    assert meter.reading(rows, "NIFTY", "all", view("2026-01-09", 5), 90, 20)["days"] == 0
    del rows["2026-01-01", "NIFTY"]["gross_gex_nearest"]  # as saved by an earlier version
    assert meter.reading(rows, "NIFTY", "nearest", view("2026-01-09", 5), 90, 20)["days"] == 2


def test_each_day_keeps_its_latest_value(tmp_path):
    path = tmp_path / "net_gex_history.csv"
    path.write_text("date,symbol,chain_time,spot,net_gex_nearest,net_gex_all,source\n2026-12-21,NIFTY,x,1,5,6,live\n")
    meter.record(path, "NIFTY", {"nearest": view("2026-12-22", 1, "09:15"), "all": view("2026-12-22", 9, "09:15")})
    meter.record(path, "NIFTY", {"nearest": view("2026-12-22", 2, "15:30")})  # no all-expiries value this time
    meter.record(path, "NIFTY", {"nearest": view("2026-12-22", 3, "11:15")})  # an older chain arriving late
    meter.record(path, "BANKNIFTY", {"nearest": view("2026-12-22", 7)})
    meter.record(path, "NIFTY", {"nearest": view("2026-12-23", 4, "09:15")})
    rows = meter.read_history(path)
    assert path.read_text().splitlines()[0] == ",".join(meter.FIELDS)
    assert {key: (row["net_gex_nearest"], row["net_gex_all"]) for key, row in rows.items()} == {
        ("2026-12-21", "NIFTY"): ("5", "6"), ("2026-12-22", "BANKNIFTY"): ("7", ""),
        ("2026-12-22", "NIFTY"): ("2", "9"), ("2026-12-23", "NIFTY"): ("4", ""),
    }  # fmt: skip
    assert not meter.is_complete(rows["2026-12-21", "NIFTY"]) and meter.is_complete(rows["2026-12-22", "NIFTY"])


def test_lookback_comes_from_the_config(tmp_path):
    text = (ROOT / "config.toml").read_text(encoding="utf-8")
    assert load_config().meter_lookback_days == 90
    changed = tmp_path / "config.toml"
    changed.write_text(text.replace("lookback_days = 90", "lookback_days = 60"), encoding="utf-8")
    assert load_config(changed).meter_lookback_days == 60
    changed.write_text(text.replace("lookback_days = 90", "lookback_days = 1"), encoding="utf-8")
    with pytest.raises(ValueError, match="2 or more"):
        load_config(changed)
