"""NSE client, CSV reader and expiry choice, without touching the network."""

import os
from datetime import date, datetime

import pytest
import requests

from gex import csv_source, loader
from gex.clock import IST, MarketCalendar
from gex.loader import Request, choose_expiries, load_chain
from gex.nse_client import NSEClient, NSEError, parse_chain, parse_lot_sizes
from gex.reference import lot_sizes_for

EXPIRY = date(2026, 12, 29)
CLOSE = datetime(2026, 12, 22, 15, 30, tzinfo=IST)

# Copied from NSE's live table: extra top row, "No text" cells, Indian commas, "-" for blanks.
CSV_TEXT = """CALLS,No text,PUTS
No text,OI,Chng in OI,Volume,IV,LTP,Chng,Bid Qty,Bid,Ask,Ask Qty,Strike,Bid Qty,Bid,Ask,Ask Qty,Chng,LTP,IV,Volume,Chng in OI,OI,No text
,17,-1,2,-,"2,595.85",-142.20,195,"2,569.25","2,589.00",390,"22,850.00",-,-,0.10,"5,785",-0.20,0.10,62.81,"55,975","-2,115","5,737",
,"59,555","-54,301","36,83,525",7.17,150.00,-23.00,"30,31,275",0.05,0.10,"93,795","25,500.00",130,323.60,323.70,130,127.50,155.00,26.58,"1,64,934","-11,134","5,850",
"""


class Reply:
    def __init__(self, status=200, payload=None, text=""):
        self.status_code, self._payload, self.text = status, payload, text

    def json(self):
        if self._payload is None:
            raise ValueError("not JSON")
        return self._payload


def client_with(config, replies):
    """A client whose API calls get `replies` in turn. Page visits for cookies always work."""
    log = {"sleeps": [], "sessions": 0}

    class Session:
        def __init__(self):
            self.headers = {}
            log["sessions"] += 1

        def get(self, url, params=None, headers=None, timeout=None):
            if headers is None:
                return Reply()
            reply = replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply

    return NSEClient(config, sleep=log["sleeps"].append, session_factory=Session), log


def test_client_retries_with_backoff_and_fresh_cookies(config):
    good = Reply(payload={"expiryDates": ["29-Dec-2026", "22-Dec-2026"]})
    client, log = client_with(config, [Reply(403), requests.ConnectionError("reset"), Reply(payload={}), good])
    assert client.expiries("NIFTY") == [date(2026, 12, 22), EXPIRY]
    assert log["sessions"] == 4
    assert [round(s // 2 * 2) for s in log["sleeps"]] == [2, 4, 8]


def test_client_gives_up_after_max_attempts(config):
    client, _ = client_with(config, [Reply(403)] * 4)
    with pytest.raises(NSEError, match="HTTP 403"):
        client.expiries("NIFTY")


def test_client_does_not_retry_a_missing_endpoint(config):
    client, log = client_with(config, [Reply(404)])
    with pytest.raises(NSEError, match="404"):
        client.expiries("NIFTY")
    assert log["sleeps"] == []


def test_parse_chain_skips_padding_legs():
    leg = {"expiryDate": "29-12-2026", "openInterest": 5, "lastPrice": 3, "impliedVolatility": 11}
    padding = {"expiryDate": None, "strikePrice": 0, "openInterest": 0}
    payload = {"records": {"underlyingValue": 25465.2, "timestamp": "22-Dec-2026 15:45:00",
                           "data": [{"strikePrice": 25000, "CE": padding, "PE": leg}]}}  # fmt: skip
    legs, spot, asof = parse_chain(payload, EXPIRY)
    assert (len(legs), legs.side[0], legs.strike[0], spot, asof.hour) == (1, "PE", 25000, 25465.2, 15)


def test_parse_chain_refuses_another_expirys_contracts():
    leg = {"expiryDate": "29-12-2026", "openInterest": 5, "lastPrice": 3, "impliedVolatility": 11}
    records = {"timestamp": "22-Dec-2026 15:30:00", "underlyingValue": 100, "data": [{"strikePrice": 100, "CE": leg}]}
    with pytest.raises(NSEError, match="when asked for 05-Jan-2027"):
        parse_chain({"records": records}, date(2027, 1, 5))


def reply_for(expiry, oi=5, spot=25465.2):
    leg = {"expiryDate": f"{expiry:%d-%m-%Y}", "openInterest": oi, "lastPrice": 3, "impliedVolatility": 11}
    return Reply(payload={"records": {"timestamp": "30-Dec-2026 09:45:00", "underlyingValue": spot,
                                      "data": [{"strikePrice": 25000, "CE": leg}]}})  # fmt: skip


# What NSE sends for an expiry it has listed that has no contracts yet, seen on 30 December 2026.
EMPTY = Reply(payload={
    "records": {"data": [], "timestamp": "", "underlyingValue": 0, "expiryDates": ["05-Jan-2027"], "strikePrices": [1]},
    "filtered": {"data": [], "CE": {"totOI": 0, "totVol": 0}, "PE": {"totOI": 0, "totVol": 0}},
})  # fmt: skip
NEW = [date(2027, 1, 5), date(2027, 1, 12), date(2031, 12, 30)]


@pytest.mark.parametrize("position", [0, 1, 2])
def test_an_expiry_without_contracts_is_left_out_and_the_rest_are_kept(config, position):
    replies = [reply_for(expiry) for expiry in NEW]
    replies[position] = EMPTY
    client, log = client_with(config, replies)
    snap = client.chain("NIFTY", NEW)
    assert snap.expiries == [expiry for expiry in NEW if expiry != NEW[position]]
    assert (snap.spot, snap.asof) == (25465.2, datetime(2026, 12, 30, 9, 45, tzinfo=IST))
    assert snap.notes == [f"NSE has no contracts yet for {NEW[position]:%d-%b-%Y}."]
    assert log["sessions"] == 1  # an empty expiry is an answer, so it is not asked for again


def test_a_chain_with_nothing_in_it_is_still_a_failure(config):
    client, _ = client_with(config, [EMPTY] * 3)
    with pytest.raises(NSEError, match="no contracts for NIFTY 05-Jan-2027, 12-Jan-2027, 30-Dec-2031"):
        client.chain("NIFTY", NEW)


@pytest.mark.parametrize("records", [{}, {"timestamp": "", "underlyingValue": 0}, {"data": [{"strikePrice": 1}]}])
def test_a_damaged_reply_is_not_taken_for_an_empty_expiry(config, records):
    client, _ = client_with(config, [reply_for(NEW[0]), Reply(payload={"records": records, "filtered": {}})])
    with pytest.raises(NSEError, match="no spot price or timestamp"):
        client.chain("NIFTY", NEW[:2])


def test_lot_sizes_by_month_and_config_backup(config):
    text = "UNDERLYING ,SYMBOL ,DEC-26 ,JAN-27 \nNIFTY 50 ,NIFTY ,65 ,75 \n"
    assert parse_lot_sizes(text) == {"NIFTY": {"DEC-26": 65, "JAN-27": 75}}
    client, _ = client_with(config, [Reply(text=text)])
    sizes, warning = lot_sizes_for(config, client, "NIFTY", [EXPIRY, date(2027, 1, 5)])
    assert (list(sizes.values()), warning) == ([65, 75], None)
    sizes, warning = lot_sizes_for(config, client, "BANKNIFTY", [EXPIRY])
    assert sizes == {EXPIRY: 30} and "config.toml" in warning


def test_expiry_choice_skips_an_expiry_after_its_close():
    dates = [date(2026, 12, 22), EXPIRY, date(2027, 1, 5)]
    assert choose_expiries(dates, "nearest", datetime(2026, 12, 22, 15, 29, tzinfo=IST)) == dates[:1]
    assert choose_expiries(dates, "nearest", CLOSE) == [EXPIRY]
    assert choose_expiries(dates, "all", CLOSE) == dates[1:]
    assert choose_expiries(dates, "05-Jan-2027", CLOSE) == dates[2:]
    with pytest.raises(ValueError, match="29-Dec-2026"):
        choose_expiries(dates, "22-Dec-2026", CLOSE)


def test_csv_reader_on_nse_layout(tmp_path):
    path = tmp_path / "option-chain-ED-NIFTY-29-Dec-2026 (1).csv"
    path.write_text(CSV_TEXT, encoding="utf-8-sig")
    assert csv_source.symbol_from_name(path) == "NIFTY"
    assert csv_source.expiry_from_name(path) == EXPIRY
    legs = csv_source.parse_file(path, EXPIRY).set_index(["strike", "side"])
    assert len(legs) == 4
    call, put = legs.loc[(25500, "CE")], legs.loc[(25500, "PE")]
    assert (call.oi, call.chg_oi, call.volume, call.nse_iv, call.ltp) == (59555, -54301, 3683525, 7.17, 150)
    assert (put.oi, put.chg_oi, put.volume, put.nse_iv, put.ltp) == (5850, -11134, 164934, 26.58, 155)
    assert legs.loc[(22850, "CE"), "nse_iv"] == 0


def test_banknifty_file_is_not_taken_for_nifty(tmp_path):
    (tmp_path / "option-chain-ED-BANKNIFTY-29-Dec-2026.csv").write_text(CSV_TEXT)
    assert csv_source.newest_files("NIFTY", tmp_path) == {}


def test_falls_back_to_saved_csv_then_to_instructions(config, monkeypatch):
    monkeypatch.setattr(loader, "now_ist", lambda: CLOSE)
    calendar = MarketCalendar(config.market_open, config.market_close)
    client, _ = client_with(config, [Reply(403)] * 8)
    with pytest.raises(csv_source.CSVError, match="Download"):
        load_chain("NIFTY", Request(), config, client, calendar)
    path = config.manual_csv_dir / "option-chain-ED-NIFTY-29-Dec-2026.csv"
    path.write_text(CSV_TEXT)
    evening = datetime(2026, 12, 22, 20, 0, tzinfo=IST).timestamp()
    os.utime(path, (evening, evening))
    snap = load_chain("NIFTY", Request(), config, client, calendar)
    assert snap.asof == CLOSE
    assert snap.spot == pytest.approx(25500 - 5 - 32, abs=2)  # parity: C - P + K x discount
    assert "NSE did not respond" in snap.notes[0]
