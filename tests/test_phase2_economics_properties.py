"""Seeded arithmetic properties and independent long option payoff goldens.

No randomized live orders or network. Fixed seed makes failures reproducible.
"""
from datetime import date, datetime, timezone
import math
import random

import pytest

from raking.costs import opt_charges, opt_charges_detail
from raking.phase2_sizing import calculate_sizing, fee_coefficients
from raking.phase2_workbench import build_workbench, payoff_svg
from raking.staging_snapshot import build_staging_snapshot


def test_seeded_cost_properties():
    rng=random.Random(20261224)
    for _ in range(150):
        buy=rng.uniform(0,700)
        sell=rng.uniform(0,700)
        qty=rng.randint(1,1000)
        brokerage=rng.uniform(0,200)
        d=rng.choice([date(2024,10,1),date(2026,3,1),date(2026,4,1),date(2027,1,1)])
        sym=rng.choice(["NIFTY","SENSEX","ABC"])
        detail=opt_charges_detail(buy,sell,qty,d,brokerage,sym)
        fees=detail["total"]
        assert fees>=0 and all(math.isfinite(v) for v in detail.values())
        assert fees==pytest.approx(sum(v for k,v in detail.items() if k!="total"))
        assert fees==pytest.approx(opt_charges(buy,sell,qty,d,brokerage,sym))
        assert opt_charges(buy+1,sell+1,qty,d,brokerage,sym)>=fees
        coeff=fee_coefficients(d,symbol=sym,brokerage_round_trip=brokerage)
        assert fees==pytest.approx(coeff["fixed"] + qty*(buy*coeff["buy_rate"]+sell*coeff["sell_rate"]))


def test_seeded_sizing_floor_and_break_even_properties():
    rng=random.Random(20261225)
    for _ in range(150):
        capital=rng.uniform(0,2_000_000)
        risk_pct=rng.uniform(0,100)
        premium=rng.uniform(1,500)
        lot=rng.randint(1,200)
        slip=rng.choice([0,.5,1])
        d=rng.choice([date(2026,4,1),date(2027,1,1)])
        sym=rng.choice(["NIFTY","SENSEX","ABC"])
        args=dict(symbol=sym,slippage_pct=slip)
        out=calculate_sizing(capital,risk_pct,premium,lot,d,**args)
        n=out["lots_allowed"];qty=out["quantity"]
        assert isinstance(n,int) and n>=0 and qty==n*lot
        budget=min(capital,capital*risk_pct/100)
        paid=premium*(1+slip/100)
        assert out["max_loss"]<=budget+1e-7
        next_qty=(n+1)*lot
        assert paid*next_qty+opt_charges(paid,0,next_qty,d,symbol=sym)>budget-1e-7
        assert out["policy_option_lots"]==1 and out["policy_swing_quantity"]==10
        if n:
            break_even=out["break_even_premium"]
            assert break_even>premium
            received=break_even*(1-slip/100)
            net=(received-paid)*qty-opt_charges(paid,received,qty,d,symbol=sym)
            assert net==pytest.approx(0,abs=1e-7)
        else:
            assert out["break_even_premium"] is None and out["max_loss"]==0
        larger=calculate_sizing(capital+100,risk_pct,premium,lot,d,**args)
        assert larger["lots_allowed"]>=n


def _signal(side):
    return {"id":"fixture", "index":"NIFTY","group":"INDEX","side":side,
            "day":"2026-12-24","signal_time":"10:00","expiry":"2026-12-31",
            "strike":26000,"option":"NIFTY 26000 "+side,"entry":26000,
            "sl":25990 if side=="CE" else 26010,"tp":26020 if side=="CE" else 25980,
            "opt_entry":100,"opt_sl":90,"opt_tp":120,"lot_size":65,"result":"OPEN"}


@pytest.mark.parametrize("side,expected_be,profit_at", [
    ("CE",26102.707369427947,26650),("PE",25897.292630572053,25350)
])
def test_golden_long_payoff(side,expected_be,profit_at):
    # Independently worked Decimal arithmetic with NSE Dec-2026 rates:
    # paid 100.5, q65, zero-exit charges 97.34245239665; intrinsic650 sale at
    # 646.75, fees 178.075047608425. No actual expiry settlements asserted.
    snap=build_staging_snapshot({"fixture":_signal(side)},
                                generated_at=datetime(2026,12,24,8,tzinfo=timezone.utc))
    payoff=build_workbench(snap)["fixture"]["payoff"]
    assert payoff["max_loss_premium"]==6500
    assert payoff["modeled_zero_exit_loss"]==pytest.approx(6629.84245239665)
    assert payoff["net_break_even"]==pytest.approx(expected_be,abs=1e-7)
    strike=next(p for p in payoff["points"] if p["underlying"]==26000)
    assert strike["gross"]==-6500 and strike["net"]==pytest.approx(-6629.84245239665)
    profitable=next(p for p in payoff["points"] if p["underlying"]==profit_at)
    assert profitable["gross"]==35750 and profitable["net"]==pytest.approx(35328.174952391575)
    svg=payoff_svg(payoff)
    assert svg.count("<polyline")==2 and "Dashed gross, solid modeled net" in svg
    assert "<script" not in svg
