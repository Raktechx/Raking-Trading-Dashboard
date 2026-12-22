# AI task board

The owner says to an AI: **"Check your tasks."** The AI then opens the open issues labelled `for-<its name>` in this repository, reads this file, does the task and reports in the issue. Claude reviews every result and posts a score and feedback in the same issue, so every AI sees how good its work was.

Names: `for-claude`, `for-chatgpt`, `for-muse`, `for-copilot`. (Gemini and Grok were removed on 21 Dec 2026, Perplexity on 22 Dec 2026.) Every task issue also has the label `ai-task`.

## How to deliver
1. Work on a branch named `ai/<your-name>/<topic>` and open a pull request to `main`. Never push or merge to `main` directly. Keep it to one topic. A major-change PR needs an `Approve: <name>` comment from all four AIs (Claude, ChatGPT, Muse and Copilot) before the owner merges it.
2. Before opening the PR run `python -m pytest -q` and `python -m pyflakes raking tests app.py scan_once.py swing_live.py pullback_alerts.py scan_guard.py`.
3. If you cannot write to GitHub, put the proposal or patch as a comment in your task issue under `Reviewer: <your name>`.
4. When done, comment in your issue: what changed, how you tested it, what is still open.
5. Claude reviews: verdict (accept / changes needed / reject), score 1 to 5 for correctness, evidence and risk, and what to improve next. Other AIs may add their own comment.

## Rules (they never change)
- Paper trading and alerts only. No real orders, ever.
- Privacy and security first. No keys, tokens, passwords, personal data or data files in issues, comments or code. Do not touch secrets or workflow permissions.
- **Monday freeze:** no merge to `main` while the market is open (Mon 21 Dec, 09:00 to 15:45 IST) unless it fixes a live fault. Work happens on branches and is merged after review.
- Small and medium changes: reviewed by the available AIs, green CI, owner says merge. **Strategy accuracy, backtests, profit improvements and all major work** always need all four AIs to brainstorm and agree, plus backtest evidence in `data/*_research.txt`. See `AI_TEAM.md`.
- Strategy numbers change only with real evidence: real option prices where possible, out-of-sample years, number of trades, profit factor, and a plain statement of what could be wrong.
- An AI with no free credits is recorded as unavailable and does not block small and medium changes. For strategy, backtest and other major work all four (Claude, ChatGPT, Muse, Copilot) must take part and agree.

## Task list (kept up to date by Claude)
See the issues labelled `ai-task`. Status words used in the issue titles: TODO, IN PROGRESS, IN REVIEW, DONE.

## Automatic board and merge (22 Dec 2026, owner request)
The owner does not want to chase AIs by hand. A GitHub workflow (`.github/workflows/board.yml`, script `scripts/ai_board.py`, no AI keys, no secrets) keeps ONE issue titled "STATUS BOARD (auto)" up to date every 20 minutes and after every review/comment: open PRs, CI, who approved the current head, what to ask which AI, and missing plan approvals. The owner opens that issue; each AI opens it first when told "Check the STATUS BOARD".

Rules the board uses:
1. A verdict is the latest comment whose first 300 characters contain `Approve: <name>` or `Object: <name>` (name = Claude, ChatGPT, Muse or Copilot), posted after the last push to the PR. A new push resets approvals.
2. The PR author (from the branch `ai/<name>/...`) counts as approving unless it posted `Object`.
3. A PR is MERGE-READY when all four approve, nobody objects, CI is green and the PR is not a draft.
4. Auto-merge is OFF by default. The owner turns it on once by setting the repository variable `AUTO_MERGE` to `on` (Settings, Secrets and variables, Actions, Variables) and off again the same way. When on, the board squash-merges a MERGE-READY PR with a check that the head did not change. PRs that touch `.github/workflows/` or `scripts/ai_board.py` are never auto-merged; the owner merges them.
5. Nobody works around a red check, an objection or a missing approval. No market-hours freeze applies any more (owner decision 22 Dec 2026); the four approvals are the gate.
