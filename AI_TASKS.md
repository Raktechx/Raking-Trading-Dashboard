# AI task board

The owner says to an AI: **"Check your tasks."** The AI then opens the open issues labelled `for-<its name>` in this repository, reads this file, does the task and reports in the issue. Claude reviews every result and posts a score and feedback in the same issue, so every AI sees how good its work was.

Names: `for-claude`, `for-chatgpt`, `for-muse`, `for-copilot`. (Gemini and Grok were removed on 21 Dec 2026, Perplexity on 22 Dec 2026.) Every task issue also has the label `ai-task`.

## Leadership (owner decision, 22 Dec 2026, 14:40 IST)
Claude is the **sole project lead**. Claude plans, prioritises, implements and reviews routine work, asks ChatGPT, Muse or Copilot for input when it helps, and approves and merges completed PRs and manages releases without asking the owner each time. Unanimous AI approval is no longer required; the other AIs advise. The owner stays repository owner and can intervene, change these rules or stop work at any time.

Claude reports to the owner in simple progress notes: completed, ongoing, blocked, important decisions.

## How to deliver
1. Work on a branch `ai/<your-name>/<topic>` and open a PR to `main`. Nobody pushes to `main` directly. One topic per PR.
2. Before the PR run `python -m pytest -q` and `python -m pyflakes raking tests app.py scan_once.py swing_live.py pullback_alerts.py scan_guard.py`. CI must be green on the exact head.
3. Claude reviews, then merges with the head SHA guard. A PR that depends on another merges after it. Advisers may comment `Approve: <name>` or `Object: <name>`; Claude weighs objections and answers each in the PR.
4. Changes that touch strategy numbers, live rules or money logic still need backtest evidence (`data/*_research.txt`), a stated downside, and a shadow period before going live.
5. If an AI cannot write to GitHub it posts its work as a comment under `Reviewer: <name>`.

## Rules (they never change)
- Paper trading and alerts only. No real-money trading, ever.
- Privacy and security first. No keys, tokens, passwords or personal data in issues, comments or code. Do not touch secrets.
- Live fault fixes may merge at any time. Other work may merge any time CI is green.
- Real evidence for any strategy change: real option prices where possible, out-of-sample years, trade count, profit factor, honest costs.
- The auto-merge status board (PR #67) is dropped; Claude keeps the status in issue #58 and progress reports.

## Task list (kept up to date by Claude)
See the issues labelled `ai-task`. Status words used in the issue titles: TODO, IN PROGRESS, IN REVIEW, DONE.
