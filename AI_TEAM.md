# AI review team

Several AI models review each pull request, then one chair model merges their reviews into a single decision.
They advise only. CI tests and the repository owner decide. Strategy numbers change only with backtest evidence (data/*_research.txt).

## Who does what
| Model | Role | Secret name | Cost reality (checked Dec 2026) |
|---|---|---|---|
| Groq (open model gpt-oss-120b) | Fast sanity: syntax, imports, typos | `GROQ_API_KEY` | free tier, no card, about 8K tokens a minute (not the same as xAI Grok) |
| Gemini | Architecture and data flow | `GEMINI_API_KEY` | free tier, but free-tier prompts may be used for training |
| Meta Muse | Deep reasoning, trading-math edge cases | `MODEL_API_KEY` | US developers, about $20 starter credit, then pay as you go |
| ChatGPT | Runtime bugs, performance | `OPENAI_API_KEY` | no free API, prepaid credits |
| Claude | Security and privacy, and chair of the team | `ANTHROPIC_API_KEY` | no free API, prepaid credits (small one-time trial) |

The free chat apps (claude.ai, ChatGPT, Gemini app) do not give API access. Only keys work in GitHub.

## How they work together
1. Round 1: each model with a key reviews the same filtered diff with its own role.
2. Round 2: the chair (first available of Claude, ChatGPT, Gemini, Muse, Groq) merges duplicates, rules on disagreements, ranks Must fix / Should fix / Nice to have.
3. One comment on the pull request (updated on every push) and the same text in the run summary.

## Turn it on (you add the keys, nobody else handles them)
GitHub repo, Settings, Secrets and variables, Actions: add only the secrets you want. Then set the repository variable `AI_REVIEW_MODELS`
(for example `groq,anthropic`): a model runs only if it has a key AND is listed there. With the variable empty, nothing runs. Model names can be changed with variables `GEMINI_MODEL`, `MUSE_MODEL`,
`OPENAI_MODEL`, `CLAUDE_MODEL`, `GROQ_MODEL`. Start a review with a pull request, a comment `/review` (owner and collaborators only),
or Actions, "AI review team", Run workflow (a PR number, or a commit range such as HEAD~5..HEAD).

## Privacy rules built in
- Only code is sent. `data/`, `docs/`, spreadsheets, `.json`, `.env`, `LIVE.md` and `STRATEGY_NOTES.md` are left out.
- Secret-looking text is masked before sending. Keys are never printed. The Gemini key goes in a header, not the URL.
- The script always runs from the default branch, so a pull request cannot change it or read the secrets. Forks get nothing.
- A model that has no key, or is not listed by name in `AI_REVIEW_MODELS`, is never called (opt-in, nothing runs by default).
- Gemini's free tier may train on prompts: keep it out of the list unless you accept that. Check each vendor's data terms before listing it.
- The strategy code is your edge: leave out any vendor whose data terms you do not accept.

## Shared board: every model in one thread (works for Muse without an API key)
Models that cannot run inside GitHub Actions (for example Muse, connected to GitHub from a phone) take part through GitHub issues labelled `ai-team`.
1. Claude opens an issue from the template with the topic, the files to read and the questions.
2. You tell Muse (or any model with repository access): "Read issue #N in this repository and reply as a comment in the reply format."
   If the model cannot write to GitHub, paste its answer as a comment on the issue yourself.
3. Claude reads all comments, checks every point against the code and tests, accepts or rejects each with a reason, and closes the issue with the outcome.
4. Gemini and Groq reviews (the workflow) can be pasted or linked into the same issue, so the whole discussion sits in one place.
Rules: never put keys, tokens, data files or personal information in an issue; replies are advice only; strategy numbers change only with a backtest in the repository.
