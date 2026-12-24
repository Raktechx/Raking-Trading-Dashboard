# Paper alerts and delivery

The formatter is pure; Telegram transport remains separate. Entry alerts retain the existing
Strong/grade eligibility and blocked-signal policy. A Weak entry is intentionally skipped;
the pre-existing result-alert policy is unchanged. Swing cards retain Strong RSI2 < 2,
10 shares; options remain one lot. No real orders are placed.

Result cards use the ledger's modeled net when the required inputs are present (dated
option costs and 0.5% adverse slippage per side). Otherwise net is unavailable, not zero;
any available gross indication is expressly gross. No risk-sizing advice is introduced.
The daily close summary distinguishes unblocked modeled net, blocked counterfactuals,
equity costs unavailable, count, and classified blocked reasons.

The serialized scanner persists an attempted delivery before calling the transport,
then immediately persists its outcome. Confirmed sends and stale record copies are not
retried. Retry-only cooldown is 60 seconds for the same date, symbol, explicit strategy
(if known), and alert kind; first alerts are not throttled. At most three retries per
record and only today's eligible signals; closed entries are never retried. Ambiguous
outcomes are labelled Repeat, not assumed sent. Telegram offers no sender idempotency
key, so exactly-once delivery cannot be guaranteed after transport ambiguity or a crash.
Persistence and delivery failures are isolated, and raw exceptions are not logged here.
No Telegram traffic was sent during tests.
