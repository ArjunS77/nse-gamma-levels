"""The backtest's touch, hold and break rules, on hand-made price paths."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backtest"))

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
