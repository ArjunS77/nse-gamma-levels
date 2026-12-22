"""Bar chart of net GEX by strike, saved as a PNG."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.ticker import FuncFormatter, MaxNLocator  # noqa: E402

from .levels import GexResult  # noqa: E402
from .report import expiry_label  # noqa: E402

POSITIVE, NEGATIVE = "#257de0", "#ec4647"
INK, INK_SOFT, GRID = "#191919", "#666666", "#e6e6e6"


def save_chart(result: GexResult, path: Path, range_pct: float) -> Path:
    snap, levels = result.snapshot, result.levels
    low, high = _window(result, range_pct)
    shown = result.strikes.loc[low:high, "net_gex"]
    step = float(np.median(np.diff(shown.index))) if len(shown) > 1 else 50.0

    fig, ax = plt.subplots(figsize=(13, 6.8), dpi=140)
    fig.subplots_adjust(left=0.07, right=0.98, top=0.77, bottom=0.14)
    colours = np.where(shown.to_numpy() >= 0, POSITIVE, NEGATIVE)
    ax.bar(shown.index, shown.to_numpy(), width=step * 0.72, color=colours, zorder=3)
    ax.axhline(0, color=INK_SOFT, linewidth=0.8, zorder=4)
    ax.set_xlim(low - step, high + step)
    ax.margins(y=0.08)

    ax.yaxis.grid(True, color=GRID, linewidth=0.8, zorder=0)
    ax.set_axisbelow(True)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=INK_SOFT, length=0, labelsize=10)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=14, steps=[1, 2, 2.5, 5, 10]))
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.set_xlabel("Strike", color=INK_SOFT, fontsize=10)
    ax.set_ylabel("Net GEX, Rs crore per 1% move", color=INK_SOFT, fontsize=10)

    _mark_levels(ax, _lines(result), low, high)

    fig.text(0.07, 0.945, f"{snap.symbol} net gamma exposure by strike", fontsize=16, color=INK, weight="bold")
    subtitle = (
        f"Expiry: {expiry_label(snap.expiries)}   |   Chain: {snap.asof:%d-%b-%Y %H:%M} IST   |   "
        f"Total net GEX: {levels.net_gex:+,.0f} Cr   |   Blue: net call gamma, red: net put gamma"
    )
    fig.text(0.07, 0.905, subtitle, fontsize=10.5, color=INK_SOFT)
    footnote = (
        "Bars are calls minus puts. Call wall: most call GEX at or above spot. Put wall: most put GEX at or "
        "below spot. Max gamma: most call and put GEX together, so its net bar can be small."
    )
    fig.text(0.07, 0.025, footnote, fontsize=9.5, color=INK_SOFT)

    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    return path


def _lines(result: GexResult) -> list[tuple[float, str, bool]]:
    """(level, label, is_spot), with one label for levels that share a strike."""
    levels, spot = result.levels, result.snapshot.spot
    lines = [(spot, f"Spot {spot:,.0f}", True)]
    names: dict[float, list[str]] = {}
    for name, strike in (
        ("Call wall", levels.call_wall), ("Put wall", levels.put_wall), ("Max gamma", levels.max_gamma),
    ):  # fmt: skip
        if strike is not None:
            names.setdefault(strike, []).append(name)
    lines += [(strike, f"{' + '.join(found)} {strike:,.0f}", False) for strike, found in names.items()]
    if levels.flip is not None:
        lines.append((levels.flip, f"Gamma flip {levels.flip:,.0f}", False))
    return sorted(lines)


def _window(result: GexResult, range_pct: float) -> tuple[float, float]:
    """Strikes within range_pct of spot, widened so every marked level is visible."""
    spot = result.snapshot.spot
    marked = [level for level, _, _ in _lines(result)]
    return (
        min(spot * (1 - range_pct / 100), *(m * 0.997 for m in marked)),
        max(spot * (1 + range_pct / 100), *(m * 1.003 for m in marked)),
    )


def _mark_levels(ax, lines, low: float, high: float) -> None:
    """Vertical lines, with labels above the plot stacked so neighbours never overlap.

    Lines are in ascending order and each label sits to the left of its own line, so the
    taller leader of a line further right never runs through it.
    """
    clearance = (high - low) * 0.2  # wider than the longest label
    pad = (high - low) * 0.004
    last_at_height: list[float] = []
    for level, label, is_spot in lines:
        row = next((i for i, x in enumerate(last_at_height) if level - x > clearance), None)
        if row is None:
            row = len(last_at_height)
            last_at_height.append(level)
        else:
            last_at_height[row] = level
        height = 1.05 + 0.045 * row
        ax.axvline(
            level, color=INK if is_spot else INK_SOFT, linewidth=1.6 if is_spot else 1.4,
            linestyle="-" if is_spot else (0, (6, 4)), zorder=5,
        )  # fmt: skip
        ax.plot([level, level], [1.0, height], transform=ax.get_xaxis_transform(),
                color=INK_SOFT, linewidth=0.8, clip_on=False)  # fmt: skip
        fits_left = level - low > clearance
        ax.text(
            level - pad if fits_left else level + pad, height, label,
            transform=ax.get_xaxis_transform(), ha="right" if fits_left else "left", va="top",
            fontsize=10.5, color=INK, weight="bold" if is_spot else "normal", zorder=6,
            bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.5},
        )  # fmt: skip
