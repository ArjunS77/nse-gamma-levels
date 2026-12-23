"""The Net GEX Meter: the daily history, the percentile and the zones."""

from datetime import date, timedelta

import pytest

from gex import meter
from gex.config import ROOT, load_config

START = date(2026, 1, 1)


def view(day, net_gex, clock="15:30"):
    return {"chain_time": f"{day}T{clock}:00+05:30", "spot": 25000, "net_gex": net_gex}


def history(values, symbol="NIFTY"):
    """One row per day, oldest first."""
    days = [(START + timedelta(days=i)).isoformat() for i in range(len(values))]
    return {
        (day, symbol): {"date": day, "symbol": symbol, "net_gex_nearest": str(value), "net_gex_all": ""}
        for day, value in zip(days, values)
    }


def read(past, value, lookback=90, name="nearest", symbol="NIFTY"):
    today = (START + timedelta(days=len(past))).isoformat()
    return meter.reading(history(past), symbol, name, view(today, value), lookback)


def test_lowest_is_0_highest_is_100_and_ties_sit_between():
    past = [10, 20, 30, 40]
    assert [read(past, v)["percentile"] for v in (5, 45, 25, 20)] == [0, 100, 50, 38]


@pytest.mark.parametrize(
    "rank,name",
    [(0, "Extreme negative gamma"), (9, "Extreme negative gamma"), (10, "Negative gamma"), (29, "Negative gamma"),
     (30, "Neutral"), (69, "Neutral"), (70, "Positive gamma"), (89, "Positive gamma"),
     (90, "Extreme positive gamma"), (100, "Extreme positive gamma")],
)  # fmt: skip
def test_zone_edges(rank, name):
    result = read(list(range(100)), rank - 0.5, lookback=101)
    assert (result["percentile"], result["name"]) == (rank, name)
    assert bool(result["text"]) == name.startswith("Extreme")


def test_zones_never_claim_a_direction():
    words = " ".join(f"{name} {text}" for _, _, name, text in meter.ZONES).lower()
    assert "bull" not in words and "bear" not in words


def test_the_lookback_sets_how_far_back_it_looks():
    # High values long ago, low ones for the last 59 days, and today in the middle.
    past = [1000] * 70 + [1] * 59
    assert read(past, 500, lookback=60)["percentile"] == 100
    longer = read(past, 500, lookback=120)
    assert longer["percentile"] == round(100 * 59 / 119)
    assert (longer["days"], longer["lookback"]) == (120, 120)


def test_short_history_uses_what_there_is():
    result = read([1, 2, 3], 2.5)
    assert (result["percentile"], result["days"], result["lookback"]) == (67, 4, 90)


def test_a_single_day_has_no_percentile():
    result = read([], 8012)
    assert (result["percentile"], result["zone"], result["days"]) == (None, None, 1)


def test_other_indices_missing_values_and_later_days_are_ignored():
    rows = history([1, 2, 3]) | history([100, 200, 300], "BANKNIFTY")
    second_day = view("2026-01-02", 2)
    assert meter.reading(rows, "NIFTY", "nearest", second_day, 90)["days"] == 2
    assert meter.reading(rows, "NIFTY", "all", view("2026-01-09", 5), 90)["days"] == 1


def test_a_note_explains_a_zone_that_disagrees_with_the_sign():
    assert "still above zero" in read([10, 20, 30], 5)["note"]
    assert "below zero" in read([-30, -20, -10], -5)["note"]
    assert read([-10, 20, 30], -50)["note"] == "" == read([10, 20, 30], 25)["note"]


def test_each_day_keeps_its_latest_value(tmp_path):
    path = tmp_path / "net_gex_history.csv"
    meter.record(path, "NIFTY", {"nearest": view("2026-12-22", 1, "09:15"), "all": view("2026-12-22", 9, "09:15")})
    meter.record(path, "NIFTY", {"nearest": view("2026-12-22", 2, "15:30")})  # no all-expiries value this time
    meter.record(path, "NIFTY", {"nearest": view("2026-12-22", 3, "11:15")})  # an older chain arriving late
    meter.record(path, "BANKNIFTY", {"nearest": view("2026-12-22", 7)})
    meter.record(path, "NIFTY", {"nearest": view("2026-12-23", 4, "09:15")})
    lines = path.read_text().splitlines()
    assert lines[0] == ",".join(meter.FIELDS)
    assert [line.split(",")[:2] + line.split(",")[4:] for line in lines[1:]] == [
        ["2026-12-22", "BANKNIFTY", "7", "", "live"],
        ["2026-12-22", "NIFTY", "2", "9", "live"],
        ["2026-12-23", "NIFTY", "4", "", "live"],
    ]


def test_lookback_comes_from_the_config(tmp_path):
    text = (ROOT / "config.toml").read_text(encoding="utf-8")
    assert load_config().meter_lookback_days == 90
    changed = tmp_path / "config.toml"
    changed.write_text(text.replace("lookback_days = 90", "lookback_days = 60"), encoding="utf-8")
    assert load_config(changed).meter_lookback_days == 60
    changed.write_text(text.replace("lookback_days = 90", "lookback_days = 1"), encoding="utf-8")
    with pytest.raises(ValueError, match="2 or more"):
        load_config(changed)
