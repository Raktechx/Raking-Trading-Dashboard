# Phase 2 I — staging experience and platform

`raking/phase2_experience.css` and `.js` progressively enhance the static
staging HTML only. They use the existing `section[data-section]`, navigation,
table filtering and token palette. No external libraries, tracking, resources,
network hooks or HTML injection. Visual controls are labelled and keyboard
accessible. Auto respects the OS color scheme, compact/comfortable density and
large text are user selected, reduced motion is respected. The CSV button
remains Phase-1's safe, filtered-row export; JSON export preserves actual number,
null and string types. Daily report print shows Today only, while the original
Print button still supports the full-stage report.

- `Alt+S` global search; `Alt+Left/Right` move among pages; `Alt+T` cycles theme.
  Text entry is not interrupted. Global search scans public rendered tables;
  it returns top 30 matching rows with total match count and opens the table.
- Save/restore stores a bounded preference/filter object in `localStorage`
  under `raking.phase2.experience.v1`; private journal and risk inputs remain
  separate browser-local features. Clear saved view removes saved filters.
  Storage denial or malformed values fall back safely; there is no upload.
- Every `.card`/`[data-p2-widget]` shows source, reported freshness, age and stale
  threshold. Renderers supply `data-p2-source`, `data-p2-observed` (aware ISO
  timestamp), `data-p2-threshold` (seconds) and `data-p2-status`; missing source
  attribution is visibly unknown, not treated as the latest market source.

The manifest and worker are under `docs/next/` and scoped to that directory
only. A secure `/next/` document registers `service-worker.js`, with optional
`data-phase2-cache-version` validated content hash on the root HTML element.
The worker cache is versioned and path-isolated. It accepts only named public
shell files and the two approved snapshot artifacts, network-first and
bounded to 8 MiB per cached resource; query requests, other routes, private
resources, POSTs and credentials are not cached. An offline reload uses the
most recent successful stage shell and explicitly ages the stored source data.
No cache/worker applies to the protected original live dashboard.

CI command: `python -m tools.phase2_experience_check --site-dir docs/next
--artifacts-dir browser-artifacts`. It measures Chromium **first contentful
paint** against 1.5s on an emulated 360×800 phone, 4 Mbps down/1 Mbps up,
100ms latency and 4× CPU slowdown; not a real phone/network or production
SLA. HTML cap 4 MiB raw/1 MiB gzip; measured bytes and FCP, responsive
screenshots, every stage section at 360/768/1280, preferences, global search,
restored filters, JSON export, daily print, and offline PWA cache evidence are
recorded in artifacts. The Phase-1 browser suite continues separately. Sampled
contrast checks are not a comprehensive WCAG audit. Browser tests that fail or
cannot run must not be reported as passed.
