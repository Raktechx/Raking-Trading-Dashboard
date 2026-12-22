"""Corrected STT research (issue #24, Muse audit). Research only, no live change.

STRATEGY.md states STT 0.15% on option sell premium from Apr 2026, and
run_optbuy_research.stt_opt implements it. But run_all2022_research.idx_charges
and run_stockopt_research.opt_charges cap STT at 0.10%, and
raking/analysis.COSTS uses a flat 0.10%. Every research run importing those
helpers therefore understates costs for trades on/after 2026-04-01.
This script quantifies the understatement per lot. Run via backtest.yml
with years=sttfix; output data/sttfix_research.txt.
"""
from datetime import date

def stt_old(d):  # run_all2022_research.py:129 / run_stockopt_research.py:66
    return 0.001 if d >= date(2024, 10, 1) else 0.000625

def stt_new(d):  # run_optbuy_research.py:43-44, STRATEGY.md:80
    return 0.000625 if d < date(2024, 10, 1) else 0.001 if d < date(2026, 4, 1) else 0.0015

def main():
    print("STT correction audit (issue #24) - research only")
    print("Missing step: 0.10% -> 0.15% of sell premium from 2026-04-01")
    print("Understatement = 0.05% of sell premium value, per lot, per trade")
    for prem in (20, 50, 100, 200, 400):
        for lot in (25, 50, 75):
            delta = prem * lot * (stt_new(date(2026, 4, 1)) - stt_old(date(2026, 4, 1)))
            print(f" sell premium Rs{prem:>4} lot {lot:>3}: understated Rs{delta:6.2f}/trade"
                  f"  (100 trades: Rs{delta*100:,.0f})")
    print("Verdict: small per trade (Rs0.25-15/lot) but systematic and one-signed;")
    print("it cannot flip a strongly positive result, but can flip marginal PF~1.0")
    print("filters selected on Apr-Dec 2026 data. Fix helpers to date-aware STT")
    print("before trusting any 2026 filter selection. Bigger audit items (same-candle")
    print("entry fill, modelled IV, 0.3-0.5% slippage) are in issue #24 comment.")

if __name__ == "__main__":
    main()
