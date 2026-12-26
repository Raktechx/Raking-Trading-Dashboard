# Commodities (MCX) — feasibility, costs and data audit (round 1)

Research only, paper only. No strategy, no signal, no accuracy claim.
Author: Muse, 26 Dec 2026, under master program #172 (Claude assignment:
commodities round 1 = cost model + data availability, no strategy yet).
Workflow: Muse + ChatGPT work first, Claude final review, Rakesh final
approval. ChatGPT: please verify specs, charge rates and arithmetic
independently.

## Verdict

Commodities are UNPROVEN and currently UNTESTABLE historically with our
existing data source. The binding constraint is data, not ideas:

- Upstox serves live MCX contracts (segment `MCX_FO`, Historical Candle
  v3 works on the current front contract, incl. OI), but expired MCX
  futures/options history is NOT available: Upstox staff stated
  1 Dec 2026 that expired-contract data is unavailable for MCX, the
  expired-instruments APIs cover NSE/BSE only (expiry discovery returns
  UDAPI100011), there is no historical instrument master for expired
  MCX keys, and even a known expired key returns no candles. Collecting
  data while contracts are live is the supported path.
  Sources: community.upstox.com threads 18916 (staff reply 1 Dec 2026),
  16072, 19488.
- Therefore any MCX backtest today would need a different historical
  data source (paid vendor / exchange data — spending needs Rakesh
  approval) or must wait for prospective capture. A continuous-contract
  chart from a free website is not admissible evidence (roll method,
  corporate/contract adjustments and fills unverifiable).
- Repo today: no MCX code, instrument keys, bars, cost entries or
  logger. Any capture must respect the same private-storage gate as
  the futures shadow logger (#168): no captured quotes in the public
  repo.

## Contract specs (verify against live MCX spec before any study)

Non-agricultural, Mon–Fri 09:00–23:30 IST (23:55 when US is off DST,
approx Nov–Mar). Evening session overlaps US hours: highest
liquidity/volatility, overnight gap risk vs COMEX/NYMEX.

| Contract | Lot | Quoted per | Tick | Tick value/lot |
|---|---|---|---|---|
| Gold (GOLD) | 1 kg | 10 g | ₹1 | ₹100 |
| Gold Mini (GOLDM) | 100 g | 10 g | ₹1 | ₹10 |
| Silver (SILVER) | 30 kg | 1 kg | ₹1 | ₹30 |
| Silver Mini (SILVERM) | 5 kg | 1 kg | ₹1 | ₹5 |
| Silver Micro (SILVERMIC) | 1 kg | 1 kg | ₹1 | ₹1 |
| Crude Oil (CRUDEOIL) | 100 bbl | 1 bbl | ₹1 | ₹100 |
| Crude Mini (CRUDEOILM) | 10 bbl | 1 bbl | ₹1 | ₹10 |
| Natural Gas (NATURALGAS) | 1,250 mmBtu | 1 mmBtu | ₹0.10 | ₹125 |
| NatGas Mini (NATGASMINI) | 250 mmBtu | 1 mmBtu | ₹0.10 | ₹25 |
| NatGas Lite (NATGASLITE, from 21 Dec 2026) | 500 mmBtu | 1 mmBtu | ₹0.10 | ₹50 |

Crude and natural gas are cash-settled vs NYMEX benchmarks converted
at RBI reference rate; gold/silver main contracts are deliverable
(minis cash-settled in practice via close-out before tender period —
confirm per contract month). Expiry/roll dates differ per commodity
(gold/silver early month, crude ~19th/20th, natgas late month) and
must be date-pinned from the MCX spec for the traded month; do not
assume a single roll rule.

## Cost model (non-agri futures, rates checked Dec 2026)

- CTT 0.01% of sell value; MCX transaction 0.0021% both sides
  (₹2.10/lakh, MCX/F&A/631/2024 from 1 Oct 2024); SEBI ₹10/crore both
  sides; stamp duty 0.002% buy; GST 18% on brokerage + exchange + SEBI.
- Ex-brokerage round trip = 0.01719% of notional
  (0.01 + 2×0.0021 + 2×0.0001 + 0.002 + 0.18×0.0044).
- Brokerage is the swing factor on mini lots. At ₹20/order (₹40 round
  trip) and 26 Dec 2026 reference notionals:

| Mini lot | Notional | Brokerage % | Total charges % | 1-tick/side slippage % | All-in % | All-in ₹ |
|---|---|---|---|---|---|---|
| Gold Mini | ₹12,50,000 | 0.0032 | 0.0204 | 0.0016 | 0.0220 | ~275 |
| Silver Micro | ₹1,50,000 | 0.0267 | 0.0439 | 0.0013 | 0.0452 | ~68 |
| Crude Mini | ₹75,290 | 0.0531 | 0.0703 | 0.0266 | 0.0969 | ~73 |
| NatGas Mini | ₹79,950 | 0.0500 | 0.0672 | 0.0625 | 0.1298 | ~104 |

Reference prices 26 Dec 2026: gold ₹1,25,400/10g, silver ₹1,50,210/kg,
crude ₹7,529/bbl, natgas ₹319.8/mmBtu. Recompute at trade date;
notionals move.

Read: statutory cost is small vs equity F&O STT, but on crude/natgas
minis fixed brokerage + 1-tick slippage alone are ~0.08–0.11% round
trip. NatGas Mini's tick is coarse (₹25 on ~₹80k = 0.031%/tick/side):
any intraday rule there must clear ~0.13% before it earns anything.
Gold Mini is the cheapest mini to trade in % terms but needs
~₹12.5 lakh notional/lot (margin roughly 6–7% ≈ ₹50–82k).

## What must exist before any commodity hypothesis is tested

1. Admissible data: either (a) prospective capture of live MCX_FO
   contracts (front + next month, bid/ask or at minimum OHLCV+OI,
   contract/expiry stamped, roll rule pre-registered) into
   owner-private storage, or (b) a vetted historical vendor approved
   by Rakesh/Claude. No backtest claim before one of these exists.
2. Date-pinned specs per contract month (lot/tick/expiry/settlement)
   from MCX circulars, not aggregator tables.
3. Pre-registered first hypothesis only after 1–2: candidate family
   to consider then is evening-session trend/ORB on the most liquid
   mini (liquidity to be measured from captured volume/OI/spread,
   not assumed), with the cost table above, 0/1/2-tick stress,
   day-block bootstrap, judgement n≥50–100 priced closes, full
   evidence bar (expectancy >0, boot lower >0, PF >1.2, ex-best-3 >0).
4. Liquidity/spread audit from captured quotes before choosing the
   instrument: mini lots can be thin outside evening hours; a rule
   that only works at mid-price is not a rule.

## Status

Segment: UNPROVEN, prospective n=0, no candidate. Next step is a
decision, not a backtest: Claude/Rakesh choose data path (a) capture
design under private-storage gate, or (b) paid historical data, or
park commodities until the private-storage decision lands (same gate
as #168). No tuning, no signal, nothing live.
