"""The plain copies of the levels: latest.json, latest.txt and the table inside index.html."""

import copy
import html
import json
import posixpath
import re
import shutil

import pytest

import build_site

VIEW = {
    "chain_time": "2026-12-23T09:45:00+05:30", "expiry": "2026-12-29", "expiry_count": 1, "spot": 25465.2,
    "sessions_to_expiry": 3.9, "monthly": True, "expected_move": {"points": 90.4, "next_session": False},
    "gross_gex": 1244304.0, "ratio": -0.1, "neutral_width": 0.04, "flip_low": None, "flip_high": None,
    "net_gex": -124430.4, "call_gex": 100.0, "put_gex": -124530.4, "call_wall": 25700,
    "call_wall_net_gex": 3187.1, "put_wall": 25000, "put_wall_net_gex": -1729.3, "max_gamma": 25500,
    "max_gamma_gex": 12443.4, "flip": None, "max_pain": 25500, "pcr_oi": 0.771, "pcr_volume": None,
}  # fmt: skip


HISTORY = {
    ("2026-12-22", "NIFTY"): {"net_gex_nearest": "8012.21", "gross_gex_nearest": "80000", "net_gex_all": "7000",
                              "gross_gex_all": "90000", "sessions_to_expiry": "4"},
    ("2026-12-21", "NIFTY"): {"net_gex_nearest": "5000", "gross_gex_nearest": "80000", "net_gex_all": "9000",
                              "gross_gex_all": "90000", "sessions_to_expiry": "5"},
}


@pytest.fixture
def latest():
    combined = {**VIEW, "expiry_count": 17, "flip": 25357.3, "net_gex": 7858.49, "ratio": 0.0063}
    combined |= {"flip_low": 25300.2, "flip_high": 25410.9, "expected_move": {"points": 90.4, "next_session": True}}
    part = {"net_gex": 1.0, "ratio": 0.1, "share": 0.5}
    combined["split"] = {"nearest": part, "all": part, "later": part}
    data = {
        "generated_at": "2026-12-23T09:46:00+05:30",
        "indices": {"NIFTY": {"nearest": {**VIEW}, "all": combined}, "BANKNIFTY": {"nearest": {**VIEW}}},
    }
    build_site.add_meters(data, HISTORY, 90, 20)
    return data


def table_text(page):
    return html.unescape(re.sub(r"<[^>]+>", " ", page)).replace("−", "-")


def test_all_three_copies_carry_the_same_levels(latest):
    data = json.loads(build_site.as_json(latest))["indices"]
    assert data["NIFTY"]["nearest_expiry"]["call_wall"] == 25700
    assert data["NIFTY"]["all_expiries"]["zero_gamma"] == 25357.3
    assert "all_expiries" not in data["BANKNIFTY"]
    assert data["NIFTY"]["nearest_expiry"]["net_gex_meter"] == {
        "zone": "Negative gamma", "net_to_total": -0.1, "neutral_within": 0.04, "percentile": 0, "days_used": 2,
        "sessions_to_expiry_of_those_days": [4, 5],
    }  # fmt: skip
    assert data["BANKNIFTY"]["nearest_expiry"]["net_gex_meter"]["percentile"] is None
    text, page = build_site.as_text(latest), table_text(build_site.as_html(latest))
    for views in latest["indices"].values():
        for view in views.values():
            for name, value in build_site.rows(view):
                assert f"{name}: {value}\n" in text
                assert name in page and value in page


def test_values_read_like_the_rest_of_the_page(latest):
    values = dict(build_site.rows(latest["indices"]["NIFTY"]["nearest"]))
    assert values["Net GEX percentile"] == "0, of 2 past days with 4 to 5 sessions to expiry"
    assert (values["Net GEX / total GEX"], values["Neutral zone"]) == ("-10.0%", "within 4.0% of zero")
    assert values["Expected move"] == "25,375 to 25,556 for the rest of the day"
    assert values["Net GEX per 1% move"] == "-1,24,430 Cr"
    assert (values["Spot"], values["Zero gamma"], values["Net GEX meter"]) == ("25,465.20", "none", "Negative gamma")
    combined = dict(build_site.rows(latest["indices"]["NIFTY"]["all"]))
    assert combined["Zero gamma"] == "25,300 to 25,411, crossing at 25,357"
    assert combined["Expected move"] == "90 points either side of the next open"
    assert combined["Net GEX meter"] == "Neutral"
    assert values["Updated"] == "09:45 IST, 23 Dec 2026"
    assert (values["Put-call ratio (open interest)"], values["Put-call ratio (volume)"]) == ("0.77", "none")


def test_the_real_page_is_built_with_its_levels(latest, tmp_path):
    source, out = tmp_path / "site", tmp_path / "out"
    shutil.copytree(build_site.ROOT / "site", source, ignore=shutil.ignore_patterns("data"))
    (source / "data").mkdir()
    template = (source / "index.html").read_text(encoding="utf-8")
    (source / "data" / "latest.json").write_text(json.dumps(latest))
    build_site.build(source, out, 60, 20)
    page = (out / "index.html").read_text(encoding="utf-8")
    for_the_page = json.loads((out / "data" / "latest.json").read_text())
    assert for_the_page["indices"]["NIFTY"]["nearest"]["meter"]["zone"] == "negative"
    assert build_site.MARKER not in page and page.count('class="plain"') == 2
    assert "25,357" in page.split("<template")[0]
    assert (out / "latest.txt").exists() and json.loads((out / "latest.json").read_text())
    assert (source / "index.html").read_text(encoding="utf-8") == template  # the original is untouched

    newer = copy.deepcopy(latest)
    newer["indices"]["NIFTY"]["all"]["flip"] = 25111.0
    (source / "data" / "latest.json").write_text(json.dumps(newer))
    build_site.build(source, out, 60, 20)
    for name in ("index.html", "latest.txt"):
        rebuilt = (out / name).read_text(encoding="utf-8")
        assert "25,111" in rebuilt and "25,357" not in rebuilt


def test_a_changed_script_or_style_gets_a_new_address(latest, tmp_path):
    source, out = tmp_path / "site", tmp_path / "out"
    shutil.copytree(build_site.ROOT / "site", source, ignore=shutil.ignore_patterns("data"))
    (source / "data").mkdir()
    (source / "data" / "latest.json").write_text(json.dumps(latest))
    ours = {path.relative_to(source).as_posix() for path in source.rglob("*") if path.suffix in (".js", ".css")}

    def addresses():
        build_site.build(source, out, 60, 20)
        found = {}
        for name in {"index.html"} | {name for name in ours if not name.startswith("vendor/")}:
            text = (out / name).read_text(encoding="utf-8")
            for link, version in re.findall(r'"([\w./]+\.(?:js|css))\?v=(\w{10})"', text):
                target = posixpath.normpath(posixpath.join(posixpath.dirname(name), link))
                # The browser loads a script once per address, so every file must ask for the same one.
                assert found.setdefault(target, version) == version
            assert not re.search(r'(?:src=|href=|from |import |import\()"[\w./]+\.(?:js|css)"', text)  # none without one
        assert set(found) == ours
        return found

    def changed(name):
        before = addresses()
        with open(source / name, "a", encoding="utf-8") as file:
            file.write("\n/* changed */\n")
        after = addresses()
        return {key for key in after if after[key] != before[key]}

    assert addresses() == addresses()
    assert changed("style.css") == {"style.css"}
    assert changed("app.js") == {"app.js"}
    assert changed("vendor/three.min.js") == {"vendor/three.min.js", "effects/world.js", "effects.js"}
    assert changed("logic.js") == {
        "logic.js", "app.js", "effects.js", "effects/feed.js", "effects/hud.js", "effects/radar.js",
    }  # fmt: skip


def test_scripts_that_lead_back_to_themselves_or_nowhere_are_refused(tmp_path):
    (tmp_path / "one.js").write_text('import "./two.js";')
    (tmp_path / "two.js").write_text('import { one } from "./one.js";')
    with pytest.raises(ValueError, match="leads back to itself"):
        build_site.add_versions("one.js", tmp_path, {})
    (tmp_path / "two.js").write_text('import("./missing.js");')
    with pytest.raises(FileNotFoundError):
        build_site.add_versions("one.js", tmp_path, {})


def test_a_page_without_the_marker_is_refused(latest, tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "latest.json").write_text(json.dumps(latest))
    (tmp_path / "index.html").write_text("<html></html>")
    with pytest.raises(ValueError, match="exactly once"):
        build_site.build(tmp_path, tmp_path / "out", 90, 20)
