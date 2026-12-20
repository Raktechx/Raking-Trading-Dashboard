# AI review team

The project review team has four model participants. Only Gemini is called by the GitHub Actions workflow; Grok, ChatGPT, and Meta Muse review through the user's GitHub-connected mobile app and must share their findings on the pull request before consensus can be recorded.

| Model | Review role | How it participates |
|---|---|---|
| **Gemini** | Architecture, data flow, and implementation consistency | Automated review using `GEMINI_API_KEY` |
| **Grok** | Independent sanity check and strategy logic | GitHub-connected mobile app; add its review to the PR |
| **ChatGPT** | Runtime bugs, logic, race conditions, and performance | GitHub-connected mobile app; add its review to the PR |
| **Meta Muse** | Edge cases, trading math, state handling, and look-ahead bias | GitHub-connected mobile app; add its review to the PR |

> **GitHub Models note:** GitHub Models' inference API was retired on July 30, 2026. The project does not call that retired API for Grok or Gemini. The mobile app's GitHub connector is a separate, user-driven review path.

## Review and approval process

1. **Independent reviews:** Gemini's Actions review is posted to the PR. Ask Grok, ChatGPT, and Meta Muse through their GitHub connectors to review the same PR, and share their comments there.
2. **Consensus:** A request is approved for implementation only after all four reviewers have considered the same request and agree. Missing reviews, unresolved disagreement, or any must-fix finding means consensus is still pending.
3. **Implementation:** After consensus, the repository owner can ask any model to implement the approved request. Implementing a change does not itself approve or merge the PR.
4. **CI and merge:** CI must pass and the repository owner retains final approval and merge authority. No AI workflow automatically approves, pushes, or merges code.

Strategy changes still require evidence from the relevant backtests in `data/*_research.txt`.

## Automated Gemini review setup

In **Settings → Secrets and variables → Actions**:

1. Add the `GEMINI_API_KEY` repository secret.
2. Set the repository variable `AI_REVIEW_MODELS` to:

```text
gemini
```

Gemini runs only when both the key is present and `gemini` is listed. An empty variable disables automated reviews. Grok, ChatGPT, and Meta Muse are not configured with API keys in this workflow.

Start a review by:
- Opening or pushing to a pull request, or
- Commenting `/review` on a PR (owner/collaborators only), or
- Actions → "AI review team" → Run workflow

## Privacy rules

- Only filtered code diffs are sent to Gemini. `data/`, `docs/`, spreadsheets, `.json`, `.env`, `LIVE.md`, and `STRATEGY_NOTES.md` are excluded.
- Secret-looking text is masked before sending.
- API keys are never printed.
- The workflow checks out the default branch, so a PR cannot change the reviewer code that receives secrets.
- Fork PRs do not receive secrets or run the review workflow.

## Approval levels (owner decision, 20 Dec 2026)
- **Small or medium changes** (reliability fixes, tests, docs, dashboard text, bug fixes, no strategy change): review by the AIs that are available (at least 2, one of them an independent reviewer), green CI, no open must-fix item, then the owner says merge. An AI without free credits is recorded as unavailable and does not block.
- **Critical and major work** (strategy changes for accuracy or profit, major upgrades, a whole-dashboard redesign or structure change, anything touching live rules or money logic): all available AIs must review and agree, with backtest evidence for strategy numbers, before the owner approves.
- Always: no real orders, no secrets or personal data in issues, advice-only reviews.
