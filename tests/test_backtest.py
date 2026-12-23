"""The backtest's touch, hold and break rules, and the levels that were tried and dropped."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backtest"))

import candidates  # noqa: E402
import score  # noqa: E402


def bars(*prices):
    """One bar per step, spanning the move from the previous price."""
    path = np.array(prices, dtype=float)
    before = np.concatenate([path[:1], path[:-1]])
    return np.array([before, np.maximum(before, path), np.minimum(before, path), path])


@pytest.mark.parametrize(
    "path, expected",
    [
        ((100, 105, 109, 100), [1, 0, 0, 0, 0]),  # never gets there
        ((100, 110, 106, 104), [1, 1, 1, 0, 0]),  # touches, then moves 5 back
        ((100, 110, 113, 115, 104), [1, 1, 0, 1, 0]),  # goes 5 beyond first
        ((100, 110, 112, 108, 112), [1, 1, 0, 0, 1]),  # neither before the close
        ((100, 116, 104), [1, 1, 0, 1, 0]),  # one bar crosses the level and the break line
        ((112, 104, 116), [0, 0, 0, 0, 0]),  # opened beyond it, so not tested
    ],
)
def test_outcomes_of_a_level_above(path, expected):
    assert score.outcomes([110], "call", bars(*path), 5)[0].tolist() == expected
    mirrored = bars(*(220 - p for p in path))  # the same path upside down tests a level below
    assert score.outcomes([110], "put", mirrored, 5)[0].tolist() == expected


def test_a_missing_level_is_never_in_play():
    assert score.outcomes([np.nan, 110], "call", bars(100, 110), 5)[:, 0].tolist() == [0, 1]


def test_inner_walls_stay_within_reach_and_measure_their_lead():
    net = pd.Series({24800.0: -90.0, 24900.0: -30.0, 25000.0: 5.0, 25100.0: 40.0, 25200.0: 50.0, 25600.0: 500.0})
    outer = candidates.best_level(net, 25010, "call", near=200)
    inner = candidates.best_level(net, 25010, "call", near=200, reach=200)
    assert (outer.strike, inner.strike) == (25600, 25200)
    assert inner.lead == pytest.approx(50 / 40) and inner.share == pytest.approx(50 / 95)
    assert candidates.best_level(net, 25010, "put", near=200, reach=150).strike == 24900
    assert candidates.best_level(net, 25010, "put", near=200, reach=50) is None


def test_activity_counts_both_added_and_closed_contracts():
    legs = pd.DataFrame({"strike": [100.0, 100.0, 110.0], "side": ["CE", "PE", "CE"], "chg_oi": [10.0, -30.0, 5.0],
                         "gamma": [0.01, 0.01, 0.01], "lot_size": [10, 10, 10]})  # fmt: skip
    table = candidates.activity(legs, 100.0)
    assert table.loc[100, "calls"] > 0 > table.loc[100, "puts"]
    assert table.loc[100, "size"] == pytest.approx(8 * table.loc[110, "size"])
