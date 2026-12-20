# AI review team (Free-tier first)

Several AI models review each pull request, then one chair model merges their reviews into a single decision.
They advise only. CI tests and the repository owner decide. Strategy numbers change only with backtest evidence (data/*_research.txt).

**We only use free-tier / free API models by default.**

## Who does what

| Model | Role | Secret name | Cost |
|---|---|---|---|
| **Gemini** | Architecture & data flow | `GEMINI_API_KEY` | Free tier |
| **Groq** | Fast sanity + strategy logic | `GROQ_API_KEY` | Free tier |
| **Claude** | Security + preferred chair | `ANTHROPIC_API_KEY` | Paid (optional) |
| **Meta Muse** | Deep trading-math reasoning | `MODEL_API_KEY` | Optional |
| **ChatGPT** | Runtime bugs & performance | `OPENAI_API_KEY` | Optional |

> Note: The free "Grok" API on GitHub is **Groq**, not xAI Grok. We do not use the paid xAI API.

## How they work together (same track)

1. **Round 1** — Every model that has a key **and** is listed in `AI_REVIEW_MODELS` reviews the **same** filtered diff with its own role.
2. **Round 2** — The chair merges all reviews into one decision:
   - Verdict: APPROVE or CHANGES REQUESTED
   - Must fix / Should fix / Nice to have
   - Resolves disagreements
3. One comment is posted (and updated) on the pull request + shown in the Actions summary.

**Chair order:** Claude (if present) → Gemini → Groq → Muse → ChatGPT

## Recommended free-only setup

In **Settings → Secrets and variables → Actions**:

1. Make sure these secrets exist:
   - `GEMINI_API_KEY`
   - `GROQ_API_KEY`

2. Set the repository **variable** `AI_REVIEW_MODELS` to:

```text
gemini,groq
```

(If you also want Claude as chair, use: `anthropic,gemini,groq`)

A model runs **only** if it has a key **and** is listed in that variable. Empty = nothing runs.

Optional model name overrides (repository variables):
- `GEMINI_MODEL`, `GROQ_MODEL`, `CLAUDE_MODEL`, etc.

Start a review by:
- Opening / pushing to a pull request, or
- Commenting `/review` on a PR (owner/collaborators only), or
- Actions → "AI review team" → Run workflow

## Privacy rules (built-in)
- Only code is sent. `data/`, `docs/`, spreadsheets, `.json`, `.env`, `LIVE.md`, `STRATEGY_NOTES.md` are never sent.
- Secret-looking text is masked.
- Keys are never printed.
- The script always runs from the default branch (a PR cannot change the reviewer or steal secrets).
- Forks get nothing.
- Opt-in only.
