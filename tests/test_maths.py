"""Black-Scholes, GEX, and the levels, checked against hand-worked or independent values."""

import math
from datetime import date, datetime

import numpy as np
import pandas as pd
import pytest

from gex import blackscholes as bs
from gex.chain import LEG_COLUMNS, ChainSnapshot
from gex.clock import IST, years_to_expiry
from gex.levels import analyse, total_gex, ranked_walls

EXPIRY = date(2026, 12, 29)
ASOF = datetime(2026, 12, 22, 15, 30, tzinfo=IST)


def snapshot(rows, spot=100.0, asof=ASOF):
    """rows: (strike, side, oi, iv percent[, ltp])"""
    legs = [(EXPIRY, float(k), s, float(oi), 0.0, 1.0, float(p[0]) if p else 0.0, float(iv))
            for k, s, oi, iv, *p in rows]  # fmt: skip
    return ChainSnapshot("TEST", spot, asof, pd.DataFrame(legs, columns=LEG_COLUMNS), "test")


def run(rows, config, **kwargs):
    return analyse(snapshot(rows, **kwargs), {EXPIRY: 10}, config)


def test_textbook_values():
    # Hull, Options, Futures and Other Derivatives: S=49, K=50, r=5%, vol=20%, T=20 weeks
    years = 20 / 52
    assert bs.gamma(49, 50, years, 0.05, 0.2) == pytest.approx(0.066, abs=0.0005)
    assert bs.price(49, 50, years, 0.05, 0.2, 1) == pytest.approx(2.40, abs=0.005)


def test_gamma_matches_second_derivative_of_price():
    strikes = np.array([24000.0, 25000.0, 25500.0, 26500.0])
    up, mid, down = (bs.price(s, strikes, 7 / 365, 0.065, 0.12, 1) for s in (25501, 25500, 25499))
    assert bs.gamma(25500, strikes, 7 / 365, 0.065, 0.12) == pytest.approx(up - 2 * mid + down, rel=1e-3)


@pytest.mark.parametrize("sign", [1, -1])
def test_implied_vol_recovers_the_input(sign):
    strikes = np.array([24500.0, 25500.0, 26500.0])
    prices = bs.price(25500, strikes, 7 / 365, 0.065, 0.14, sign)
    assert bs.implied_vol(prices, 25500, strikes, 7 / 365, 0.065, sign) == pytest.approx(0.14, abs=1e-6)


def test_implied_vol_is_nan_below_intrinsic():
    assert math.isnan(bs.implied_vol(400, 25500, 25000, 7 / 365, 0.065, 1))


def test_time_to_expiry_runs_to_1530_ist():
    assert years_to_expiry(EXPIRY, ASOF) == pytest.approx(7 / 365)
    assert years_to_expiry(EXPIRY, datetime(2026, 12, 29, 9, 30, tzinfo=IST)) == pytest.approx(0.25 / 365)
    assert years_to_expiry(EXPIRY, datetime(2026, 12, 29, 15, 29, tzinfo=IST), 5) == pytest.approx(5 / 525600)


def test_gex_formula_and_signs(config):
    result = run([(100, "CE", 2000, 20), (100, "PE", 500, 20)], config)
    vol, years = 0.20, 7 / 365
    d1 = (config.risk_free_rate + vol**2 / 2) * years / (vol * math.sqrt(years))
    gamma = math.exp(-d1 * d1 / 2) / math.sqrt(2 * math.pi) / (100 * vol * math.sqrt(years))
    per_contract = 100**2 * gamma * 10 * 0.01 / 1e7
    assert result.levels.call_gex == pytest.approx(2000 * per_contract)
    assert result.levels.put_gex == pytest.approx(-500 * per_contract)
    assert result.levels.net_gex == pytest.approx(1500 * per_contract)


def test_walls_and_ratios(config):
    rows = [(95, "PE", 900, 20), (98, "PE", 300, 20), (102, "CE", 400, 20), (104, "CE", 1000, 20)]
    levels = run(rows, config).levels
    # The put wall is 98, not 95 with three times the open interest: gamma counts too.
    assert (levels.call_wall, levels.put_wall) == (104, 98)
    assert levels.call_wall_net_gex > 0 > levels.put_wall_net_gex
    assert levels.pcr_oi == pytest.approx(1200 / 1400)


def test_walls_use_calls_minus_puts(config):
    # 102 has the most call GEX and 98 the most put GEX, but there the two sides nearly cancel.
    rows = [(96, "PE", 1000, 20), (98, "PE", 3000, 20), (98, "CE", 2900, 20),
            (102, "CE", 3000, 20), (102, "PE", 2600, 20), (104, "CE", 2000, 20)]  # fmt: skip
    result = run(rows, config)
    levels, strikes = result.levels, result.strikes
    assert (strikes["put_gex"].idxmin(), strikes["call_gex"].idxmax()) == (98, 102)
    assert (levels.put_wall, levels.call_wall) == (96, 104)
    assert levels.call_wall_net_gex == pytest.approx(strikes.loc[104, "net_gex"])
    assert levels.put_wall_net_gex == pytest.approx(strikes.loc[96, "net_gex"])


def test_ranked_walls_start_with_the_main_wall_and_get_weaker(config):
    rows = [(strike, side, oi, 20) for strike, side, oi in (
        (95, "PE", 500), (97, "PE", 900), (98, "PE", 300), (99, "CE", 700), (100, "CE", 200), (101, "PE", 100),
        (102, "CE", 400), (103, "CE", 1000), (104, "CE", 600))]  # fmt: skip
    result = run(rows, config)
    levels, net = result.levels, result.strikes["net_gex"]
    walls = ranked_walls(net, 100, 3)
    assert walls["call"][0] == (levels.call_wall, pytest.approx(levels.call_wall_net_gex))
    assert walls["put"][0] == (levels.put_wall, pytest.approx(levels.put_wall_net_gex))
    calls, puts = ([size for _, size in walls[side]] for side in ("call", "put"))
    assert calls == sorted(calls, reverse=True) and puts == sorted(puts) and len(calls) == 3
    everything = ranked_walls(net, 100, 20)
    # 99 is a call strike below spot and 101 a put strike above it, so neither is a wall.
    assert {strike for strike, _ in everything["call"]} == {100, 102, 103, 104}
    assert {strike for strike, _ in everything["put"]} == {95, 97, 98}


def test_walls_stay_on_their_own_side_of_spot(config):
    # The largest positive net GEX is below spot and the largest negative is above. Neither is a wall.
    rows = [(97, "PE", 500, 20), (99, "CE", 9000, 20), (99, "PE", 1000, 20),
            (101, "CE", 1000, 20), (101, "PE", 9000, 20), (103, "CE", 500, 20)]  # fmt: skip
    result = run(rows, config)
    assert (result.strikes["net_gex"].idxmin(), result.strikes["net_gex"].idxmax()) == (101, 99)
    assert (result.levels.put_wall, result.levels.call_wall) == (97, 103)


def test_max_gamma_counts_calls_and_puts_together(config):
    # The net bar at 100 is zero, but it still has the most gamma.
    rows = [(100, "CE", 1000, 20), (100, "PE", 1000, 20), (102, "CE", 1200, 20), (98, "PE", 900, 20)]
    result = run(rows, config)
    assert result.strikes.loc[100, "net_gex"] == pytest.approx(0)
    assert result.levels.max_gamma == 100
    both_sides = result.strikes.loc[100, "call_gex"] - result.strikes.loc[100, "put_gex"]
    assert result.levels.max_gamma_gex == pytest.approx(both_sides)


def test_a_strike_exactly_at_spot_is_one_wall_at_most(config):
    rows = [(97, "PE", 300, 20), (100, "CE", 1000, 20), (100, "PE", 200, 20)]
    levels = run(rows, config).levels
    assert (levels.put_wall, levels.call_wall) == (97, 100)


def test_no_wall_when_no_strike_has_the_right_sign(config):
    levels = run([(97, "CE", 500, 20), (103, "PE", 1000, 20)], config).levels
    assert (levels.call_wall, levels.put_wall) == (None, None)
    assert (levels.call_wall_net_gex, levels.put_wall_net_gex) == (0, 0)


def test_flip_is_a_real_zero_between_put_and_call_strikes(config):
    result = run([(97, "PE", 1000, 15), (103, "CE", 1000, 15)], config)
    flip = result.levels.flip
    assert 97 < flip < 103
    below, at, above = total_gex(result.legs, [flip - 1, flip, flip + 1], config.risk_free_rate)
    assert below < 0 < above
    assert abs(at) < 1e-3 * abs(above)


def test_all_expiries_is_the_sum_of_each_one_at_its_own_time(config):
    later = date(2027, 3, 30)
    near = snapshot([(98, "PE", 700, 18), (103, "CE", 1000, 15)])
    far = near.legs.assign(expiry=later, oi=[400.0, 900.0])
    lots = {EXPIRY: 10, later: 10}
    both = ChainSnapshot("TEST", 100.0, ASOF, pd.concat([near.legs, far], ignore_index=True), "test")
    combined = analyse(both, lots, config)
    alone = [analyse(ChainSnapshot("TEST", 100.0, ASOF, legs, "test"), lots, config) for legs in (near.legs, far)]
    assert combined.levels.net_gex == pytest.approx(sum(result.levels.net_gex for result in alone))
    years = combined.legs.groupby("expiry")["years"].unique()
    assert [list(values) for values in years] == [[years_to_expiry(e, ASOF)] for e in (EXPIRY, later)]
    # Using the nearest expiry's time for both would give a clearly different total.
    wrong = combined.legs.assign(years=years_to_expiry(EXPIRY, ASOF))
    assert abs(total_gex(wrong, 100, config.risk_free_rate)[0] / combined.levels.net_gex - 1) > 0.05


def test_later_expiries_move_the_flip(config):
    # Why the site's Nearest and All expiries views show different zero gamma at the same spot.
    later = date(2027, 1, 5)
    near = snapshot([(97, "PE", 1000, 15), (103, "CE", 1000, 15)])
    far = near.legs.assign(expiry=later, oi=[1000.0, 200.0])  # mostly puts
    both = ChainSnapshot("TEST", 100.0, ASOF, pd.concat([near.legs, far], ignore_index=True), "test")
    lots = {EXPIRY: 10, later: 10}
    alone, combined = analyse(near, lots, config), analyse(both, lots, config)
    assert combined.levels.flip > alone.levels.flip
    assert total_gex(combined.legs, alone.levels.flip, config.risk_free_rate)[0] < 0


def test_total_at_spot_matches_the_strike_sum(config):
    result = run([(97, "PE", 1000, 15), (103, "CE", 700, 18)], config)
    assert total_gex(result.legs, 100, config.risk_free_rate)[0] == pytest.approx(result.levels.net_gex)


def test_no_flip_when_only_calls_have_open_interest(config):
    assert run([(100, "CE", 1000, 15), (100, "PE", 0, 15)], config).levels.flip is None


def test_max_pain_by_hand(config):
    rows = [(90, "CE", 100, 20), (100, "CE", 10, 20), (100, "PE", 10, 20), (105, "PE", 300, 20)]
    # Paid to holders if the index settles at:
    #   90: puts 100 + 4500 = 4600;  100: calls 1000 + puts 1500 = 2500;  105: calls 1500 + 50 = 1550
    assert run(rows, config).levels.max_pain == 105


def test_calls_and_puts_at_a_strike_share_one_iv(config):
    rows = [(k, side, 1000, iv) for k in (98, 100, 102) for side, iv in (("CE", 12), ("PE", 18))]
    result = run(rows, config)
    ivs = result.legs.pivot(index="strike", columns="side", values="iv")
    assert (ivs["CE"] == ivs["PE"]).all()
    # Even at spot. Away from it, the side that is out of the money counts for more.
    assert ivs.loc[98, "CE"] > 0.16 > ivs.loc[100, "CE"] > 0.14 > ivs.loc[102, "CE"]
    # Equal open interest on both sides now cancels exactly, whatever gap their own IVs had.
    assert result.strikes["net_gex"].tolist() == pytest.approx([0, 0, 0])


def test_shared_iv_cancels_an_index_out_of_step_with_option_prices(config):
    """Prices made with a 10% IV at 25,490 while the index says 25,525, as on 23 December 2026."""
    strikes, years = np.arange(25200.0, 25801, 100), 7 / 365
    rows = [
        (k, side, 1000, 0, float(bs.price(25490, k, years, config.risk_free_rate, 0.10, sign)))
        for k in strikes for side, sign in (("CE", 1), ("PE", -1))
    ]  # fmt: skip
    legs = run(rows, config, spot=25525).legs
    near = legs[abs(legs["strike"] - 25525) < 200]
    own = [
        float(bs.implied_vol(leg.ltp, 25525, leg.strike, leg.years, config.risk_free_rate, leg.sign))
        for leg in near.itertuples()
    ]
    assert max(own) - min(own) > 0.025  # each side's own IV is well off
    assert near["iv"].to_numpy() == pytest.approx(0.10, abs=0.003)


def test_iv_fallback_order(config):
    price = float(bs.price(100, 101, 7 / 365, config.risk_free_rate, 0.25, 1))
    rows = [
        (99, "CE", 10, 20), (99, "PE", 10, 0),  # no price: use the call's IV
        (100, "CE", 10, 0), (100, "PE", 10, 0),  # nothing at this strike: interpolate
        (101, "CE", 10, 0, price), (101, "PE", 10, 30),  # solve from last price
    ]  # fmt: skip
    legs = run(rows, config).legs.set_index(["strike", "side"])
    assert legs["iv_source"].to_dict() == {
        (99, "CE"): "nse", (99, "PE"): "other side",
        (100, "CE"): "interpolated", (100, "PE"): "interpolated",
        (101, "CE"): "last price", (101, "PE"): "nse",
    }  # fmt: skip
    assert legs.loc[(99, "PE"), "iv"] == pytest.approx(0.20)
    assert 0.25 < legs.loc[(101, "CE"), "iv"] < 0.30  # its own 0.25 combined with the put's 0.30
    assert 0.20 < legs.loc[(100, "CE"), "iv"] < 0.28
