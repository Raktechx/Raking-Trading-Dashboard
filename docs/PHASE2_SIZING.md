# Phase 2 what-if sizing (paper-only)

`calculate_sizing(capital, risk_pct, premium, lot_size, trade_date, symbol=...)`
is a pure function. Percentages are entered as percent units (1 = 1%).
There is no broker, order, network request, persistence or live risk-setting
change. The staged UI must keep typed capital only in the browser; never send
it to a server, repository, analytics service, URL or exported public snapshot.
The paper defaults remain one option lot / ten swing shares, independently of
the calculator's hypothetical lots allowed. Swing sizing is not inferred from
the option model.

The risk budget is capital × risk%, capped by capital. The hypothetical grouped
option entry/exit order pays premium plus adverse entry slippage and the same
date-aware round-trip fees used by `raking.costs` at a hypothetical zero sale.
The fixed default brokerage is Rs 80 round trip; adverse slippage defaults to
0.5% per side. The floor of `(budget-fixed fee)/(per-lot premium+variable buy fees)`
is checked against the actual fee model (zero lots incur zero fees). This uses
full loss of premium, not a stop that might fail; lot counts must be whole,
nonnegative, within capital and risk budget. Large/invalid/non-finite inputs
fail closed. No guarantee of actual expiry fees or fills.

`fee_coefficients(trade_date, symbol=..., brokerage_round_trip=80)` returns
`fixed, buy_rate, sell_rate` from the shared existing fee schedule. UI can embed
these verified public coefficients and reproduce the calculation wholly in
browser. Charges = fixed + buy_rate × paid premium × qty + sell_rate × received
premium × qty. Break-even quoted premium = modeled max loss divided by
qty × (1 - slippage fraction) × (1 - sell rate). Cost drag is both modeled adverse
slippage losses and fees assuming unchanged quoted premium. All outputs are
informational what-if scenarios, not orders or personalized recommendations.
