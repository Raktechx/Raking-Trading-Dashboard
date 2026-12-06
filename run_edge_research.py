"""Edge research (7 Dec 2026) on data/sigfeat_research.xlsx - stock signals 2022-26.

1. Walk-forward test of an automatic filter search (train on all years before Y, test on Y):
   does searching for "best filters" find an edge that holds on unseen years?
2. Current live rules year by year, traded as bought ATM option vs stock FUTURE,
   with extra futures slippage stress.
Output: data/edge_research.txt (run: python run_edge_research.py | tee data/edge_research.txt)
"""
import pandas as pd

d = pd.read_excel("data/sigfeat_research.xlsx")
FEATS = ["nifty_trend", "nifty_from_open", "nifty_from_prev", "nifty_or", "gap", "stock_from_open", "prev_day",
         "ret5", "vs20", "vs50", "relvol", "or_width_atr", "bar_vol", "vwap_dist", "rs_nifty", "dte", "rv20", "sl_pct"]


def base(rr=3, slmin=0.8):
    return d[(d.rr == rr) & (d.time <= "10:00") & d.sl_pct.between(slmin, 1.5) & (d.rs_nifty.fillna(-9) >= 1.5)]


def live(g):
    return g[(g.sl_pct >= 0.9) & (g.prev_day.fillna(0) <= 2.7) & (g.vs50.fillna(0) <= 10) & (g.nifty_or != -1)]


def score(g, c="ATM_base"):
    v = g[c].dropna()
    if len(v) < 5:
        return f"n{len(v)}"
    return (f"n{len(v)} win {(v > 0).mean() * 100:.1f}% avg Rs {v.mean():+,.0f} "
            f"PF {v[v > 0].sum() / max(-v[v <= 0].sum(), 1):.2f}")


def conds(train):
    out = []
    for f in FEATS:
        for q in train[f].quantile([.1, .2, .3, .5, .7, .8, .9]).unique():
            out.append(lambda g, f=f, q=q: g[f].fillna(-1e9) >= q)
            out.append(lambda g, f=f, q=q: g[f].fillna(1e9) <= q)
    return out


def obj(tr):
    if len(tr) < 100:
        return -1e9
    ys = tr.groupby("year").ATM_base.mean()
    return ys.mean() + ys.min()


print("1. WALK-FORWARD: automatic filter search vs current live rules (bought ATM option, fair pricing)")
for k in (1, 2, 4):
    print(f"  search with up to {k} filters")
    for Y in (2024, 2025, 2026):
        g = base(slmin=0.3)
        cur, sel = g[g.year < Y], []
        cs = conds(cur)
        for _ in range(k):
            o, c = max(((obj(cur[c(cur)]), c) for c in cs), key=lambda x: x[0])
            if o <= obj(cur) + 50:
                break
            sel.append(c)
            cur = cur[c(cur)]
        te = g[g.year == Y]
        for c in sel:
            te = te[c(te)]
        print(f"    {Y}: search {score(te)} | live rules {score(live(base())[lambda x: x.year == Y])}")

print("\n2. CURRENT LIVE RULES (target 3R): bought ATM option vs stock future, Rs per lot after costs")
c = live(base()).copy()
m = c.R.abs() > 0.5
c["notional"] = (c.FUT.abs() / (c.R.abs() * c.sl_pct / 100)).where(m)
c["notional"] = c.notional.fillna(c.notional.median())
t = c.groupby("year").agg(trades=("FUT", "size"), option_fair=("ATM_base", "sum"), option_harsh=("ATM_harsh", "sum"),
                          future=("FUT", "sum"))
for slip in (0.05, 0.1):
    t[f"future_+{slip}%slip"] = (c.FUT - c.notional * slip / 100).groupby(c.year).sum()
t.loc["ALL"] = t.sum()
print(t.round(0).astype(int).to_string())
print(f"\n  option: {score(c)}\n  future: {score(c, 'FUT')}")
print(f"  median future contract value Rs {c.notional.median():,.0f} (margin roughly 20%)")
