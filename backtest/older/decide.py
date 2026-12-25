"""Step 5: which tests are carried forward, and which pass, by the rules in PLAN_OLDER.md.

  python backtest/older/decide.py DATA            after development
  python backtest/older/decide.py DATA final      after the final check
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

TESTS = [f"C{r}" for r in range(7)] + [f"B{r}" for r in range(7)] + ["R1", "D1", "D2", "D3"]
CARRY = 0.10


def holm(p: dict[str, float]) -> dict[str, float]:
    """p-values adjusted for having run all of these tests."""
    out, worst = {}, 0.0
    for place, name in enumerate(sorted(p, key=p.get)):
        worst = max(worst, min(1.0, (len(p) - place) * p[name]))
        out[name] = worst
    return out


def read(folder: Path, period: str) -> dict:
    return pd.read_pickle(folder / f"walls_{period}.pkl") | pd.read_pickle(folder / f"ranges_{period}.pkl")


def main() -> None:
    folder = Path(sys.argv[1])
    early = read(folder, "development")
    every = holm({name: early[name][1] for name in TESTS})
    carried = [name for name in TESTS if early[name][1] < CARRY]
    print("Development")
    for name in TESTS:
        print(f"  {name}  {early[name][0]:+.3f}  p {early[name][1]:.3f}  Holm over {len(TESTS)}: {every[name]:.2f}{'  carried forward' if name in carried else ''}")
    if "final" not in sys.argv:
        return
    late = read(folder, "final")
    adjusted = holm({name: late[name][1] for name in carried})
    print("Final check")
    for name in carried:
        passed = adjusted[name] < 0.05 and np.sign(late[name][0]) == np.sign(early[name][0])
        note = ""
        if name == "R1":
            value, p = late["R1 controls"]
            passed &= p < 0.05 and np.sign(value) == np.sign(early[name][0]) and late["R1 error"] < 0
            note = f"  with controls {value:+.3f} p {p:.3f}, prediction error {late['R1 error']:+.2f}%"
        print(f"  {name}  {late[name][0]:+.3f}  p {late[name][1]:.3f}  Holm over {len(carried)}: {adjusted[name]:.2f}  {'PASS' if passed else 'fail'}{note}")


if __name__ == "__main__":
    main()
