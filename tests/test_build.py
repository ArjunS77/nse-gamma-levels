"""The plain copies of the levels: latest.json, latest.txt and the table inside index.html."""

import copy
import html
import json
import re

import pytest

import build_site

VIEW = {
    "chain_time": "2026-12-23T09:45:00+05:30", "expiry": "2026-12-29", "expiry_count": 1, "spot": 25465.2,
    "net_gex": -124430.4, "call_gex": 100.0, "put_gex": -124530.4, "call_wall": 25700,
    "call_wall_net_gex": 3187.1, "put_wall": 25000, "put_wall_net_gex": -1729.3, "max_gamma": 25500,
    "max_gamma_gex": 12443.4, "flip": None, "max_pain": 25500, "pcr_oi": 0.771, "pcr_volume": None,
}  # fmt: skip


HISTORY = {
    ("2026-12-22", "NIFTY"): {"net_gex_nearest": "8012.21", "net_gex_all": "7000"},
    ("2026-12-21", "NIFTY"): {"net_gex_nearest": "5000", "net_gex_all": "9000"},
}


@pytest.fixture
def latest():
    combined = {**VIEW, "expiry_count": 17, "flip": 25357.3, "net_gex": 7858.49}
    data = {
        "generated_at": "2026-12-23T09:46:00+05:30",
        "indices": {"NIFTY": {"nearest": {**VIEW}, "all": combined}, "BANKNIFTY": {"nearest": {**VIEW}}},
    }
    build_site.add_meters(data, HISTORY, 90)
    return data


def table_text(page):
    return html.unescape(re.sub(r"<[^>]+>", " ", page)).replace("−", "-")


def test_all_three_copies_carry_the_same_levels(latest):
    data = json.loads(build_site.as_json(latest))["indices"]
    assert data["NIFTY"]["nearest_expiry"]["call_wall"] == 25700
    assert data["NIFTY"]["all_expiries"]["zero_gamma"] == 25357.3
    assert "all_expiries" not in data["BANKNIFTY"]
    assert data["NIFTY"]["nearest_expiry"]["net_gex_meter"] == {
        "zone": "Extreme negative gamma", "percentile": 0, "days_used": 3, "lookback_days": 90,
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
    assert values["Net GEX percentile"] == "0, based on 3 days (lookback 90)"
    assert values["Net GEX per 1% move"] == "-1,24,430 Cr"
    assert (values["Spot"], values["Zero gamma"], values["Regime"]) == ("25,465.20", "none", "Negative gamma")
    assert values["Updated"] == "09:45 IST, 23 Dec 2026"
    assert (values["Put-call ratio (open interest)"], values["Put-call ratio (volume)"]) == ("0.77", "none")


def test_the_real_page_is_built_with_its_levels(latest, tmp_path):
    source, out = tmp_path / "site", tmp_path / "out"
    (source / "data").mkdir(parents=True)
    template = (build_site.ROOT / "site" / "index.html").read_text(encoding="utf-8")
    (source / "index.html").write_text(template, encoding="utf-8")
    (source / "data" / "latest.json").write_text(json.dumps(latest))
    build_site.build(source, out, 60)
    page = (out / "index.html").read_text(encoding="utf-8")
    for_the_page = json.loads((out / "data" / "latest.json").read_text())
    assert for_the_page["indices"]["NIFTY"]["nearest"]["meter"]["lookback"] == 60
    assert build_site.MARKER not in page and page.count('class="plain"') == 2
    assert "25,357" in page.split("<template")[0]
    assert (out / "latest.txt").exists() and json.loads((out / "latest.json").read_text())
    assert (source / "index.html").read_text(encoding="utf-8") == template  # the original is untouched

    newer = copy.deepcopy(latest)
    newer["indices"]["NIFTY"]["all"]["flip"] = 25111.0
    (source / "data" / "latest.json").write_text(json.dumps(newer))
    build_site.build(source, out, 60)
    for name in ("index.html", "latest.txt"):
        rebuilt = (out / name).read_text(encoding="utf-8")
        assert "25,111" in rebuilt and "25,357" not in rebuilt


def test_a_page_without_the_marker_is_refused(latest, tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "latest.json").write_text(json.dumps(latest))
    (tmp_path / "index.html").write_text("<html></html>")
    with pytest.raises(ValueError, match="exactly once"):
        build_site.build(tmp_path, tmp_path / "out", 90)
