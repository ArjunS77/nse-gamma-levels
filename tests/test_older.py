"""The code that scores the older sessions, on made-up prices where the right answer is known."""

import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backtest" / "older"))

import decide  # noqa: E402
import moves  # noqa: E402
import ranges  # noqa: E402
import walls  # noqa: E402
from sessions import Sessions  # noqa: E402

FIELD = {name: i for i, name in enumerate(walls.FIELDS)}


def prices(*closes, spread=0.0):
    c = np.array(closes, dtype=float)
    o = np.concatenate([[c[0]], c[:-1]])
    return np.stack([o, np.maximum(o, c) + spread, np.minimum(o, c) - spread, c])


def one(bars, level):
    return dict(zip(walls.FIELDS, walls.score(bars, np.array([level]))[0]))


def test_a_break_goes_beyond_before_it_comes_back():
    r = one(prices(0, 0.5, 1.0, 1.3, 1.4), 1.0)
    assert (r["touched"], r["settled"], r["broke"]) == (1, 1, 1)
    assert r["beyond"] == pytest.approx(0.4)
    assert r["furthest"] == pytest.approx(0.4)


def test_a_hold_comes_back_first_even_if_price_breaks_later():
    r = one(prices(0, 1.0, 0.7, 1.5), 1.0)
    assert (r["settled"], r["broke"]) == (1, 0)
    assert r["beyond"] == pytest.approx(0.5)


def test_a_touch_that_never_settles_counts_for_neither():
    r = one(prices(0, 1.0, 1.1, 0.9), 1.0)
    assert (r["touched"], r["settled"], r["broke"]) == (1, 0, 0)


def test_levels_already_passed_at_the_open_or_missing_are_not_in_play():
    assert one(prices(1.2, 1.5), 1.0)["in_play"] == 0
    assert one(prices(0, 1.5), np.nan)["in_play"] == 0
    assert one(prices(0, 0.5), 1.0) == dict.fromkeys(walls.FIELDS, 0) | {"in_play": 1}


def fake(n=160, planted=0.0, seed=3):
    """Random walks with random walls. `planted` pushes price on, once it has touched its own main call wall."""
    rng, rows, bars = np.random.default_rng(seed), [], []
    for i in range(n):
        spot, em = 20000.0, 200.0
        up, down = np.sort(rng.uniform(0.1, 1.6, 7)), np.sort(rng.uniform(0.1, 1.6, 7))
        call, put = np.round((spot + rng.permutation(up) * em) / 50) * 50, np.round((spot - rng.permutation(down) * em) / 50) * 50
        path = spot + np.cumsum(rng.normal(0, em / 75**0.5, 75))
        hit = np.flatnonzero(path >= call[0])
        if len(hit) and planted:
            path[hit[0]:] += planted * em * np.minimum(1, np.arange(1, 76 - hit[0]) / 5)
        rows.append({"spot": spot, "em": em, "call": call.tolist(), "put": put.tolist()})
        bars.append(prices(spot, *path))
    return pd.DataFrame(rows), bars


def scored(rows, bars, step=50):
    n, symbols = len(rows), ("NIFTY",)
    tables = {(s, side): walls.one_table((rows, bars, side, step)) for s in symbols for side in ("call", "put")}
    found = walls.gaps(walls.Totals(tables, {"NIFTY": np.arange(n) % 5 == 0}))
    return found, walls.test(found, walls.picks(n, draws=500))


def test_a_planted_continuation_is_found_at_the_right_rank_only():
    found, result = scored(*fake(n=600, planted=0.5))  # about as many as the development sessions
    assert result["C"]["value"][0] > 0.12 and result["C"]["p"][0] < 0.01
    assert result["C"]["p"][1:].min() > 0.001
    assert found["touched"][:, 0].sum() > 250


def test_nothing_is_found_in_random_walks():
    values = np.concatenate([[r["C"]["p"], r["B"]["p"]] for r in (scored(*fake(seed=s))[1] for s in range(4))])
    assert (values < 0.05).mean() < 0.15


def test_a_wall_is_never_its_own_random_level():
    rows, bars = fake(n=12)
    table = walls.one_table((rows, bars, "call", 50))
    totals = walls.Totals({("NIFTY", "call"): table}, {"NIFTY": np.zeros(12, bool)})
    by_hand = sum(table[j, 4] for j in range(12) if j != 4)
    assert totals.sums["NIFTY", "call", False][4] == pytest.approx(by_hand, rel=1e-5)


def folder_with(tmp_path, n=60):
    """A folder like the real one: `n` weekdays of flat-ish prices, and the levels of every close."""
    rng, days = np.random.default_rng(1), pd.bdate_range("2024-01-01", periods=n)
    (tmp_path / "prices").mkdir()
    for symbol in ("NIFTY", "BANKNIFTY"):
        parts = []
        for day in days:
            path = 20000 + np.cumsum(rng.normal(0, 5, 375))
            t = pd.date_range(day + timedelta(hours=9, minutes=15), periods=375, freq="min")
            parts.append(pd.DataFrame({"t": t, "o": path, "h": path + 2, "l": path - 2, "c": path}))
        pd.concat(parts, ignore_index=True).to_pickle(tmp_path / "prices" / f"{symbol}.pkl")
    rows = [
        {"day": f"{d:%Y-%m-%d}", "symbol": s, "spot": 20000.0, "em": 150.0, "iv": 0.13, "expiry": date(2024, 12, 26), "to_expiry": 5,
         "next_iv": 0.13, "next_expiry": date(2025, 1, 30), "to_next": 25, "ratio_near": 0.1, "ratio_all": 0.1,
         "call": [20100.0] * 7, "put": [19900.0] * 7}
        for d in days for s in ("NIFTY", "BANKNIFTY")
    ]  # fmt: skip
    pd.DataFrame(rows).to_pickle(tmp_path / "levels.pkl")
    return tmp_path


def test_each_session_uses_the_close_before_it_and_the_last_third_is_kept_apart(tmp_path):
    data = Sessions(folder_with(tmp_path))
    rows = data.rows["NIFTY"]
    assert len(rows) == 59 and (rows["close_day"] < rows["day"]).all()
    assert rows["close_day"].tolist()[1:] == rows["day"].tolist()[:-1]
    first, last = data.period("development"), data.period("final")
    assert first.stop == last.start == 39 and len(data.days[last]) == 20


def test_blocks_keep_neighbouring_sessions_together():
    chosen = ranges.blocks(100, draws=50)
    assert chosen.shape == (50, 100) and chosen.min() >= 0 and chosen.max() < 100
    assert (np.diff(chosen.reshape(50, 10, 10), axis=2) == 1).all()


def test_the_ratio_is_found_only_when_it_matters():
    rng, n = np.random.default_rng(2), 400
    table = pd.DataFrame({"session": np.arange(n), "bank": 0.0, "em": rng.normal(-4.5, 0.3, n), "ratio_near": rng.normal(0, 0.2, n)})
    for effect in (0.0, -0.8):
        table["range"] = table["em"] + effect * table["ratio_near"] + rng.normal(0, 0.35, n)
        r = ranges.fit(table, ("em", "ratio_near"), ranges.blocks(n, draws=400), 0)
        assert r["value"] == pytest.approx(effect, abs=0.25)
        assert (r["p"] < 0.001) == (effect != 0)


def test_the_band_matches_the_live_formula():
    from gex import intraday
    from gex.clock import IST, MarketCalendar, years_to_expiry
    from gex.config import load_config

    config = load_config()
    calendar = MarketCalendar(config.market_open, config.market_close, set())
    row = pd.Series({"day": "2024-01-02", "close_day": "2024-01-01", "iv": 0.13, "expiry": date(2024, 1, 4), "to_expiry": 3,
                     "next_iv": 0.15, "next_expiry": date(2024, 1, 11), "to_next": 8})  # fmt: skip
    for expiry_day, minutes in ((False, 0), (False, 225), (True, 225), (True, 315)):
        case = row.copy()
        if expiry_day:
            case["expiry"], case["to_expiry"], case["next_expiry"], case["to_next"] = date(2024, 1, 2), 1, date(2024, 1, 9), 6
        moment = datetime(2024, 1, 2, 9, 15, tzinfo=IST) + timedelta(minutes=minutes)
        legs = pd.DataFrame([
            {"expiry": e, "strike": 20000.0, "side": side, "ltp": 0.0, "nse_iv": 100 * iv, "oi": 1.0,
             "sign": 1.0, "years": years_to_expiry(e, moment, config.min_minutes_to_expiry)}
            for e, iv in ((case["expiry"], case["iv"]), (case["next_expiry"], case["next_iv"])) for side in ("CE", "PE")
        ])  # fmt: skip
        live = intraday.expected_move(legs, 20000.0, moment, calendar, config.risk_free_rate, config.intraday)
        band, daily = moves.site_band(case, minutes, 375, config)
        assert band == pytest.approx(live.points / 200, rel=1e-6)
        assert daily == pytest.approx(live.daily / 200, rel=1e-6)


def test_a_wider_band_does_not_win_by_being_wider():
    size = np.abs(np.random.default_rng(4).normal(0, 1, 20000))
    right = np.array([0.674, 0.994, 1.645])
    score = {k: moves.interval_score(size, np.tile(k * right, (len(size), 1))).mean() for k in (0.7, 1.0, 1.4)}
    assert score[1.0] < score[0.7] and score[1.0] < score[1.4]


def test_the_fit_finds_the_time_of_day_and_covers_what_it_should():
    rng, n = np.random.default_rng(6), 6000
    late = np.arange(n) % 2 == 1
    table = pd.DataFrame({"move": rng.normal(0, np.where(late, 0.3, 1.0)), "band": 0.8, "one": 1.0, "is_gap": 0.0, "log_iv": 0.0})
    for name in ("at 11:00", "at 13:00"):
        table[name] = 0.0
    table["at 14:30"] = late.astype(float)
    use = table.assign(**{"at 11:00": rng.normal(0, 1e-3, n), "at 13:00": rng.normal(0, 1e-3, n)})
    model = moves.learn(use, "B time of day")
    assert model["beta"][3] == pytest.approx(np.log(0.3), abs=0.06)
    half = moves.half_widths(use, model)
    assert (np.abs(use["move"].to_numpy())[:, None] <= half).mean(axis=0) == pytest.approx([0.5, 0.68, 0.9], abs=0.005)


def test_holm_adjusts_for_the_number_of_tests():
    assert decide.holm({"a": 0.01, "b": 0.04, "c": 0.03}) == pytest.approx({"a": 0.03, "c": 0.06, "b": 0.06})
