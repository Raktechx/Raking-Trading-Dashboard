# AI team

Five members. Claude leads and monitors; ChatGPT, Muse (Meta), Copilot and Perplexity do the assigned tasks and independent reviews. Perplexity (Perplexity Computer) joined on 21 Dec 2026. Nobody calls an AI through an API key: ChatGPT, Muse, Copilot and Perplexity work through their own GitHub connections, and the owner says "Check your tasks". Gemini and Grok were removed on 21 Dec 2026 (Gemini has no GitHub connection, Grok's free limit is too low). No AI API keys are used by this repository.

| Member | Role |
|---|---|
| **Claude** | Lead and monitor: sets tasks, reviews and scores every result, implements agreed items, merges when the owner says so, watches the live system. Kept to a small share of work to save credits. |
| **ChatGPT** | Runtime bugs, state and race conditions, performance, tests. |
| **Muse (Meta)** | Trading math, look-ahead bias, edge and strategy research, edge cases. |
| **Copilot** | Workflows and CI, tests, documentation, code hygiene. |
| **Perplexity** | Independent research and analysis: market-structure and cost facts checked against current sources (NSE, SEBI, Upstox), statistical validity of backtests, cross-checks of other members' results, code review. |

## How work flows
1. Claude writes tasks as GitHub issues labelled `ai-task` and `for-<name>` (see `AI_TASKS.md`).
2. The owner tells each AI: "Check your tasks."
3. Each AI works on a branch and opens a pull request, or posts a proposal in its issue, signed `Reviewer: <name>`.
4. Claude reviews, scores (1 to 5) and gives feedback in the same issue so every AI sees how its work was judged.
5. Claude merges only when the owner says so.

## Approval levels (owner decisions)
- **Small and medium changes** (reliability, tests, docs, bug fixes, no strategy change): reviewed by the available AIs (at least two), green CI, then the owner says merge. An AI without free credits is recorded as unavailable and does not block.
- **Strategy accuracy, backtests, profit improvements and every other major improvement** (major upgrades, dashboard redesign, live rules, money logic): **always all five, Claude, ChatGPT, Muse, Copilot and Perplexity, brainstorm together and agree** before anything is built, with backtest evidence in `data/*_research.txt`. The owner then approves.

## Privacy rules
- Paper trading and alerts only. No real orders.
- No keys, tokens, passwords, personal data or data files in issues, comments or code.
- Reviews are advice only; code changes go through pull requests. Nobody pushes to `main` except Claude for approved changes.
- **No direct merge to `main` (owner rule, 21 Dec 2026):** every change goes through a pull request. Perplexity never pushes or merges to `main`; it only opens PRs from `ai/perplexity/<topic>` branches.
- **Major changes need approval from all AIs:** a PR with a major change (strategy, live rules, backtests, money logic, dashboard redesign) is merged only after every member (Claude, ChatGPT, Muse, Copilot, Perplexity) has posted an approval comment on the PR (`Approve: <name>`) and the owner says merge. A missing or timed-out member is not an approval.
- Strategy numbers change only with evidence: real option prices where possible, out-of-sample periods, number of trades, profit factor and what could be wrong.
