"""Builds the website that gets published: the site folder, the Net GEX Meter and plain copies of the levels.

  latest.json   every level for both indices, without the per-strike detail
  latest.txt    the same as plain text
  index.html    the same as a table in the page itself, which app.js replaces with the full cards

The publish workflow runs this each time, so all three always match site/data/latest.json, and a new
meter lookback in config.toml shows up at once. It uses only the standard library, so nothing has to be
installed first.

Scripts and styles get a version in their address. Browsers may reuse a file for 10 minutes, so without it a
visitor could get a new page with an old script just after a release.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import posixpath
import re
import shutil
from datetime import date, datetime
from pathlib import Path

from gex import meter
from gex.config import load_config

ROOT = Path(__file__).resolve().parent
MARKER = "<!-- levels -->"
NAMES = {"NIFTY": "NIFTY 50", "BANKNIFTY": "BANK NIFTY"}
VIEWS = {"nearest": "Nearest expiry", "all": "All expiries"}
ASSUMPTION = "Assumes dealers are long calls and short puts. NSE does not publish their positions, so this is not observed."


def grouped(value: float, digits: int = 0) -> str:
    """Indian digit grouping, like the rest of the page: 1,24,430."""
    whole, _, decimals = f"{abs(value):.{digits}f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    while head:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return tail + (f".{decimals}" if decimals else "")


def level(value: float | None) -> str:
    return "none" if value is None else grouped(value)


def crore(value: float) -> str:
    sign = "" if round(value) == 0 else "+" if value > 0 else "-"
    return f"{sign}{grouped(value)} Cr"


def ratio(value: float | None) -> str:
    return "none" if value is None else f"{value:.2f}"


def day(moment: date) -> str:
    return f"{moment.day} {moment:%b %Y}"


def share(value: float) -> str:
    return f"{100 * value:+.1f}%"


def percentile(reading: dict) -> str:
    if reading["percentile"] is None:
        return "none"
    low, high = reading["sessions"]
    span = f"{low}" if low == high else f"{low} to {high}"
    return f"{reading['percentile']}, of {reading['days']} past days with {span} sessions to expiry"


def expected_move(view: dict) -> str:
    move = view["expected_move"]
    if move is None:
        return "none"
    if move["next_session"]:
        return f"{grouped(move['points'])} points either side of the next open"
    low, high = view["spot"] - move["points"], view["spot"] + move["points"]
    return f"{grouped(low)} to {grouped(high)} for the rest of the day"


def zero_gamma(view: dict) -> str:
    if view["flip"] is None:
        return "none"
    return f"{grouped(view['flip_low'])} to {grouped(view['flip_high'])}, crossing at {grouped(view['flip'])}"


def add_meters(latest: dict, history: meter.History, lookback: int, similar_days: int) -> None:
    for symbol, views in latest["indices"].items():
        for name, view in views.items():
            view["meter"] = meter.reading(history, symbol, name, view, lookback, similar_days)


def rows(view: dict) -> list[tuple[str, str]]:
    """Every level of one view, as (name, text)."""
    chain, expiry = datetime.fromisoformat(view["chain_time"]), day(date.fromisoformat(view["expiry"]))
    count = view["expiry_count"]
    return [
        ("Updated", f"{chain:%H:%M} IST, {day(chain)}"),
        ("Expiry", expiry if count == 1 else f"{count} expiries from {expiry}"),
        ("Spot", grouped(view["spot"], 2)),
        ("Expected move", expected_move(view)),
        ("Net GEX per 1% move", crore(view["net_gex"])),
        ("Net GEX / total GEX", share(view["ratio"])),
        ("Neutral zone", f"within {100 * view['neutral_width']:.1f}% of zero"),
        ("Net GEX meter", view["meter"]["name"]),
        ("Net GEX percentile", percentile(view["meter"])),
        ("Call wall", level(view["call_wall"])),
        ("Put wall", level(view["put_wall"])),
        ("Max gamma strike", level(view["max_gamma"])),
        ("Zero gamma", zero_gamma(view)),
        ("Max pain", level(view["max_pain"])),
        ("Put-call ratio (open interest)", ratio(view["pcr_oi"])),
        ("Put-call ratio (volume)", ratio(view["pcr_volume"])),
    ]


def as_json(latest: dict) -> str:
    def clean(view: dict) -> dict:
        return {
            "chain_time": view["chain_time"],
            "expiry": view["expiry"],
            "expiry_count": view["expiry_count"],
            "spot": view["spot"],
            "expected_move": view["expected_move"],
            "net_gex": view["net_gex"],
            "total_gex": view["gross_gex"],
            "net_gex_meter": {
                "zone": view["meter"]["name"],
                "net_to_total": view["ratio"],
                "neutral_within": view["neutral_width"],
                "percentile": view["meter"]["percentile"],
                "days_used": view["meter"]["days"],
                "sessions_to_expiry_of_those_days": view["meter"]["sessions"],
            },
            "call_gex": view["call_gex"],
            "put_gex": view["put_gex"],
            "call_wall": view["call_wall"],
            "call_wall_net_gex": view["call_wall_net_gex"],
            "put_wall": view["put_wall"],
            "put_wall_net_gex": view["put_wall_net_gex"],
            "max_gamma_strike": view["max_gamma"],
            "max_gamma_gex": view["max_gamma_gex"],
            "zero_gamma": view["flip"],
            "zero_gamma_low": view["flip_low"],
            "zero_gamma_high": view["flip_high"],
            "max_pain": view["max_pain"],
            "pcr_open_interest": view["pcr_oi"],
            "pcr_volume": view["pcr_volume"],
        }

    indices = {
        symbol: {f"{name}_expiry" if name == "nearest" else "all_expiries": clean(views[name])
                 for name in VIEWS if name in views}
        for symbol, views in latest["indices"].items()
    }  # fmt: skip
    for symbol, views in latest["indices"].items():
        indices[symbol]["nearest_is_monthly"] = views["nearest"]["monthly"]
        if "all" in views:
            indices[symbol]["net_gex_by_expiry"] = views["all"]["split"]
    data = {
        "generated_at": latest["generated_at"], "gex_unit": "Rs crore per 1% move", "assumption": ASSUMPTION,
        "indices": indices,
    }  # fmt: skip
    return json.dumps(data, indent=2, allow_nan=False) + "\n"


def as_text(latest: dict) -> str:
    lines = ["NSE gamma levels", f"Generated {latest['generated_at']}", ASSUMPTION]
    for symbol, views in latest["indices"].items():
        for name, title in VIEWS.items():
            if name in views:
                lines += ["", f"{symbol}: {title.lower()}"]
                lines += [f"{label}: {text}" for label, text in rows(views[name])]
    return "\n".join(lines) + "\n"


def as_html(latest: dict) -> str:
    cards = []
    for symbol, views in latest["indices"].items():
        shown = [name for name in VIEWS if name in views]
        head = "".join(f'<th scope="col">{VIEWS[name]}</th>' for name in shown)
        body = "".join(
            f'<tr><th scope="row">{same[0][0]}</th>'
            + "".join(f"<td>{html.escape(text).replace('-', '−')}</td>" for _, text in same)
            + "</tr>\n"
            for same in zip(*(rows(views[name]) for name in shown))
        )
        cards.append(
            f'<article class="card">\n<h2>{html.escape(NAMES.get(symbol, symbol))}</h2>\n'
            f'<table class="plain">\n<thead><tr><th scope="col">Level</th>{head}</tr></thead>\n'
            f"<tbody>\n{body}</tbody>\n</table>\n</article>"
        )
    return "\n".join(cards)


# A script or style named in src="", href="", from "" or import("").
LINK = re.compile(r'((?:src=|href=|from |import |import\()")([\w./-]+\.(?:js|css))"')


def add_versions(name: str, folder: Path, done: dict[str, str | None]) -> str:
    """Adds a fingerprint to each script and style address in a file, and in the files it leads to.

    Returns the file's own fingerprint. The files it leads to are finished first, so a change in one of them also
    changes the address of every file on the way to it. Libraries in vendor are left as they are.
    """
    if name in done:
        if done[name] is None:
            raise ValueError(f"{name} leads back to itself")
        return done[name]
    done[name] = None
    path = folder / name
    if not name.startswith("vendor/"):

        def with_version(match: re.Match) -> str:
            target = posixpath.normpath(posixpath.join(posixpath.dirname(name), match[2]))
            return f'{match[1]}{match[2]}?v={add_versions(target, folder, done)}"'

        text = LINK.sub(with_version, path.read_text(encoding="utf-8"))
        path.write_text(text, encoding="utf-8", newline="\n")
    done[name] = hashlib.sha256(path.read_bytes()).hexdigest()[:10]
    return done[name]


def build(source: Path, out: Path, lookback: int, similar_days: int) -> None:
    latest = json.loads((source / "data" / "latest.json").read_text(encoding="utf-8"))
    add_meters(latest, meter.read_history(source / "data" / meter.HISTORY_FILE), lookback, similar_days)
    if (source / "index.html").read_text(encoding="utf-8").count(MARKER) != 1:
        raise ValueError(f"index.html must contain {MARKER} exactly once")
    shutil.copytree(source, out, dirs_exist_ok=True)
    add_versions("index.html", out, {})
    page = (out / "index.html").read_text(encoding="utf-8")
    for name, text in (
        ("data/latest.json", json.dumps(latest, separators=(",", ":"), allow_nan=False)),
        ("latest.json", as_json(latest)),
        ("latest.txt", as_text(latest)),
        ("index.html", page.replace(MARKER, as_html(latest))),
    ):
        (out / name).write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the website that gets published.")
    parser.add_argument("out", type=Path, nargs="?", default=ROOT / "_site", help="folder to write (default: _site)")
    folder = parser.parse_args().out
    config = load_config()
    build(ROOT / "site", folder, config.meter_lookback_days, config.intraday.similar_days)
    print(f"Built {folder}")
