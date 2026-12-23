"""Filling the meter's history from NSE's end-of-day files, with made-up files and no network."""

import io
import zipfile
from datetime import date

import pytest

import backfill
from gex import meter
from gex.clock import MarketCalendar
from gex.nse_client import NotFound

COLUMNS = "FinInstrmTp,TckrSymb,XpryDt,StrkPric,OptnTp,LastPric,UndrlygPric,OpnIntrst,ChngInOpnIntrst,TtlTradgVol,NewBrdLotQty"
EXPIRY_DAY = date(2026, 12, 22)


def bhavcopy(day=EXPIRY_DAY):
    """Two indices with a contract expiring on 22 December and two later ones, plus rows to ignore."""
    rows = ["STO,RELIANCE,2026-12-29,1400,CE,10,1390,500,0,5,500", "IDF,NIFTY,2026-12-29,,,25010,25000,6500,0,5,65"]
    for symbol, lot in (("NIFTY", 65), ("BANKNIFTY", 30)):
        for expiry, contracts in (("2026-12-22", 90000), ("2026-12-29", 1000), ("2027-01-25", 400)):
            rows += [
                f"IDO,{symbol},{expiry},24900,PE,95,25000,{2 * contracts * lot},0,50,{lot}",
                f"IDO,{symbol},{expiry},25100,CE,120,25000,{contracts * lot},0,50,{lot}",
                f"IDO,{symbol},{expiry},25200,CE,999,25000,{contracts * lot},0,0,{lot}",  # never traded today
            ]
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        archive.writestr("file.csv", "\n".join([COLUMNS, *rows]))
    return packed.getvalue()


class FakeClient:
    def __init__(self, closed=()):
        self.closed, self.asked = closed, []

    def bhavcopy(self, day):
        self.asked.append(day)
        if day in self.closed:
            raise NotFound("404")
        return bhavcopy(day)


@pytest.fixture
def calendar(config):
    return MarketCalendar(config.market_open, config.market_close, {date(2026, 12, 18), date(2026, 12, 25)})


def test_chain_at_the_close(config, calendar):
    options = backfill.read_bhavcopy(bhavcopy())
    chain, lots = backfill.chain_at_close(options, "NIFTY", EXPIRY_DAY, config)
    assert chain.expiries == [date(2026, 12, 29), date(2027, 1, 25)]  # the one that just expired is gone
    assert set(lots.values()) == {65}
    legs = chain.legs.set_index(["expiry", "strike", "side"])
    assert legs.loc[(date(2026, 12, 29), 24900.0, "PE"), "oi"] == 2000  # contracts, not units
    assert legs.loc[(date(2026, 12, 29), 25200.0, "CE"), "ltp"] == 0  # its old price is not used
    views = backfill.day_views(chain, lots, config, calendar)
    assert views["nearest"]["sessions_to_expiry"] == 4  # 23, 24, 28 and 29 December
    assert views["all"]["gross_gex"] > views["nearest"]["gross_gex"] > 0
    assert views["nearest"]["net_gex"] != views["all"]["net_gex"]
    assert views["all"]["chain_time"] == "2026-12-22T15:30:00+05:30"


def test_fills_only_missing_trading_days(config, calendar, tmp_path):
    path, client = tmp_path / "history.csv", FakeClient(closed=[date(2026, 12, 17)])
    live = {"nearest": {"chain_time": "2026-12-21T15:30:00+05:30", "spot": 1, "net_gex": 123.0, "gross_gex": 500.0, "sessions_to_expiry": 1}}
    for symbol in config.symbols:
        meter.record(path, symbol, live)
    today = date(2026, 12, 23)
    assert backfill.fill(config, client, calendar, path, 3, today, sleep=lambda _: None) == 2
    # Not today, not the live 21st, not the weekend, not the holiday on the 18th. The 17th had no file.
    assert client.asked == [date(2026, 12, 22), date(2026, 12, 17), date(2026, 12, 16)]
    rows = meter.read_history(path)
    assert (rows["2026-12-21", "NIFTY"]["net_gex_nearest"], rows["2026-12-21", "NIFTY"]["source"]) == ("123.0", "live")
    assert rows["2026-12-22", "BANKNIFTY"]["source"] == "end-of-day file"
    client.asked.clear()
    assert backfill.fill(config, client, calendar, path, 3, today, sleep=lambda _: None) == 0
    assert client.asked == [date(2026, 12, 17)]  # only the day without a file is tried again


def test_gives_up_when_nse_has_no_files_at_all(config, calendar, tmp_path):
    class Empty(FakeClient):
        def bhavcopy(self, day):
            raise NotFound("404")

    with pytest.raises(backfill.NSEError, match="too many days"):
        backfill.fill(config, Empty(), calendar, tmp_path / "h.csv", 5, date(2026, 12, 23), sleep=lambda _: None)
