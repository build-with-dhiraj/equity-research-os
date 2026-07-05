---
note_type: reference
title: "PW-18 — Client-facing surface design (per-client statement, decoupled from the LOCKED sheet)"
status: reviewed
created: 2026-07-04
mockup: dashboards/client-statement-mockup.html
---

# PW-18 — Client Surface Design

A design + architecture spec for the surface a paying HNW client sees. Drafted with the `impeccable` skill (product register). The viewable reference implementation is `dashboards/client-statement-mockup.html` — open it in a browser; this doc is the rationale and the build spec.

## The core decision: render, never share

The founder's 🎯 Action Dashboard is a **working instrument** — 18 tabs, scratch history, cost-basis hardcoded to the founder's own entries, the guarded re-rank machinery. A client must **never** see it (PW-5 product-surface verdict). Instead the system **renders a per-client statement** from three sources it already produces:

1. **Dossier verdicts** (`vault/research/dossiers/*.md`) — the canonical grade/IV/conviction/thesis (col-N one-liner).
2. **The decision ledger** (PW-21, `data/ledger/decision_ledger.jsonl`) — the "what changed this period" audit trail, with event provenance. This is the trust artifact a regulator/client asks for.
3. **Per-client holdings** (`data/clients/<client_id>.json`, NEW) — that client's names, cost basis, mandate, weights, injected per-statement and **never** on the shared grid.

Plus a benchmark series (Nifty) for the performance line. **v1 = a generated static HTML statement** (like `DIGEST.md` is generated), emailed or served at a per-client link. No app backend, no React — the lazy-correct v1. Multi-tenancy is a later wave (PW-27 architecture Wave 3); v1 renders the founder's own book as `PSP-0001` to prove the surface.

## Design system (product register)

**Scene sentence** (forces the theme): *a 50-something HNW client opening a monthly statement link on their phone in evening light, wanting reassurance their capital is handled patiently.* → **light, warm-paper**, not dark. A trust document reads like paper, not a trading terminal.

**Register:** product (design serves the task), but the task is *earning trust* — so restraint + craft, not decoration. The bar is "a client fluent in good statements trusts this at a glance."

**Anti-slop guard rails (why this doesn't look AI-generated or fintech-generic):**
- Dodges **both** finance reflexes: not navy+gold (first-order), not terminal-dark-mode (second-order). A *never-trade, hold-forever* firm should look like the **opposite** of a trading app.
- No hero-metric block (the portfolio value is a stated sentence, not a big-number-gradient). No identical card grid (holdings = a real table; the page is an editorial flow). No side-stripe borders (verdict chips are full-tint). No gradient text, no glass, no modal, no neon up/down.

**Tokens** (OKLCH, tinted toward warm; see the mockup `:root`):
| Role | Value | Use |
|---|---|---|
| paper / paper-2 | `oklch(0.985 0.007 85)` / `0.965 0.008 82` | surface / recessed rows |
| ink / soft / faint | `0.26 / 0.46 / 0.60` (hue ~72) | text hierarchy |
| accent | `oklch(0.46 0.058 195)` deep muted teal | the single accent — links, kicker, ledger arrow |
| up / down | sage `0.50 0.070 150` / clay `0.52 0.095 42` | performance delta only, small, secondary |
| verdict chips | forever/compound teal-green band, watch sand, avoid clay | full-tint, `--paper` text |

**Typography:** a purposeful pairing, not decoration.
- **Serif** (`Iowan/Palatino/Georgia` system stack) carries the **Manager's Note only** — the one prose block that channels Buffett's letter voice and signals a human is thinking. This is the thing the client actually pays for.
- **Tabular sans** (`system-ui`) carries all data, labels, tables, chrome; `font-variant-numeric: tnum` so digits align in a statement.
- Fixed rem scale, ratio ~1.2. No fluid/clamp headings.

**Layout:** a single-column statement (~40rem measure), read top-to-bottom like a letter, with *varied* rhythm (not uniform padding). Section anatomy, in order:
1. **Masthead** — firm name + "conviction advisory" + as-of date.
2. **The one number** — portfolio value, period return vs Nifty, since-inception vs Nifty, cash-held-deliberately. Stated in a sentence, serif.
3. **Manager's Note** — 3–4 short serif paragraphs: what I did and (mostly) *didn't* do, what changed and why, where the next rupee should go. Generated from the ledger + digest but voiced.
4. **Holdings** — a table: name, verdict chip + price-state, one-line thesis (col-N), weight, cost→now. Thesis column folds away on phone.
5. **What changed this period** — the ledger as a dated list: `IKS → WATCH to AVOID · IV ₹1,251→₹588` + the trigger event. The audit trail *is* the trust.
6. **On the study list (not owned)** — the holdings/watchlist split PW-25 established; names crossing buy-below surfaced here *before* they'd ever appear in holdings.
7. **Footer** — method one-pager link, per-figure as-of dates, and the compliance line: **advisory only, never executes trades, you self-execute via your own broker** (the RA/smallcase framing from PW-17).

Every interactive element (v1 has few — links) carries default/hover/focus. Responsive is structural (thesis column collapses), not fluid type.

## What Cursor builds (the ticket)

1. **`data/clients/PSP-0001.json`** — schema: `{client_id, name, mandate, holdings:[{ticker, cost_basis, units_or_weight}], since_inception_date}`. Founder's own book for v1. Gitignored (client PII); `_EXAMPLE.json` tracked.
2. **`data/scripts/render_client_statement.py`** — reads the client file + the dossiers (verdict/IV/thesis via `dossier_fm`) + `decision_ledger.jsonl` (period-filtered) + a Nifty series; emits a self-contained HTML statement matching the mockup (inline CSS, no external deps). Degrade-safe (missing benchmark → omit the vs-Nifty line, never fabricate). Offline; **read-only** — it never writes a dossier or the sheet.
3. **The Manager's Note generator** — v1: a templated composition from the ledger's period changes + the digest's ACT_NOW + the cash-held figure, in the letter voice; the founder edits before send (see gate). Do **not** fabricate conviction language the grades don't support.
4. **The sign-off gate (compliance-critical):** a statement is generated → written to `data/state/client_statements/<client>_<period>.html` → the **founder reviews and approves** → only then is it sent/served. Never auto-sent. Log the approver + timestamp in the decision ledger (reuse the FOREVER-promotion human-gate pattern, one gate further out — the RA-compliance requirement from PW-17).
5. Self-test: render against a fixture client + fixture ledger, assert the HTML contains the holdings/verdicts/changes and **no** founder-only or cross-client data leaks; assert degrade-safe on a missing benchmark.

**Not in v1 (YAGNI):** live web app, auth, multi-client tenancy store, interactive charts. v1 is one generated static statement, founder-gated, proving the surface. Tenancy is Wave 3 once the RA beachhead validates demand.

## Provenance
Drafted 2026-07-04 (`impeccable`, product register). Companion to `cto-cio-system-review-2026-07.md` (product-surface verdict) + `sebi-regulatory-path-2026.md` (the RA/never-executes framing this surface must honor). Mockup: `dashboards/client-statement-mockup.html`.
