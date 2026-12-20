# AI review team

Several AI models review each pull request, then one chair model merges their reviews into a single decision.
They advise only. CI tests and the repository owner decide. Strategy numbers change only with backtest evidence (data/*_research.txt).

**Claude is the leader / chair** of the team.

## Who does what

| Model | Role | Secret name | Notes |
|---|---|---|---|
| **Claude** | Security, privacy + **team chair** | `ANTHROPIC_API_KEY` | Preferred chair. Makes the final merged decision. |
| **Grok (xAI)** | Truth-seeking & strategy logic | `XAI_API_KEY` | Trading rules consistency, edge cases, over-fitting risk |
| **Gemini** | Architecture & data flow | `GEMINI_API_KEY` | Free tier available (prompts may be used for training) |
| **Meta Muse** | Deep reasoning / trading-math | `MODEL_API_KEY` | Subtle edge cases, look-ahead bias, state handling |
| **ChatGPT** | Runtime bugs & performance | `OPENAI_API_KEY` | Logic errors, race conditions, API/rendering performance |
| **Groq** | Fast sanity check | `GROQ_API_KEY` | Free tier (syntax, imports, typos). Different from xAI Grok |

## How they work together (same track)

1. **Round 1** — Every model that has a key **and** is listed in `AI_REVIEW_MODELS` reviews the **same** filtered diff with its own role.
2. **Round 2** — Claude (or the next available model in chair order) merges all reviews into one decision:
   - Verdict: APPROVE or CHANGES REQUESTED
   - Must fix / Should fix / Nice to have
   - Resolves disagreements
3. One comment is posted (and updated) on the pull request + shown in the Actions summary.

Chair preference order: **Claude → Grok → ChatGPT → Gemini → Muse → Groq**

## Turn it on

1. Go to **Settings → Secrets and variables → Actions**
2. Add the secrets you have (only the ones you want to use):
   - `ANTHROPIC_API_KEY`
   - `XAI_API_KEY`          ← xAI Grok
   - `GEMINI_API_KEY`
   - `MODEL_API_KEY`       ← Meta Muse
   - `OPENAI_API_KEY`
   - `GROQ_API_KEY`        ← optional free fast check
3. Set the repository **variable** `AI_REVIEW_MODELS` to the models you want, for example:

   ```
   anthropic,grok,gemini,muse,openai,groq
   ```

   A model runs **only** if it has a key **and** is listed here. Empty = nothing runs.

4. Optional model overrides (repository variables):
   - `CLAUDE_MODEL`, `GROK_MODEL`, `GEMINI_MODEL`, `MUSE_MODEL`, `OPENAI_MODEL`, `GROQ_MODEL`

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

## Shared board (for models without API key in Actions)
Models that connect to GitHub another way (e.g. Muse from phone) can still join via issues labelled `ai-team`.
Claude can open the issue, everyone comments, Claude closes with the final decision.
