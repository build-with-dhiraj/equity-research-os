# data/transcripts — search index

This folder holds **YouTube/Apify transcript JSON** at ingest time (`<video_id>.json`). Those files are gitignored; see `data/scripts/03_apify_transcribe.py`.

If you landed here from a search for **Action Dashboard green/yellow coloring** (cols C, J, K), the answers live elsewhere:

| Topic | Canonical source |
|-------|------------------|
| C/J/K conditional-format thresholds, formulas, CF rule indices | [`dashboards/conditional-format-rules.md`](../../dashboards/conditional-format-rules.md) |
| Session that added native CF (2026-06-16 @ 23:55) | [`.kernel/log/2026-06-16.md`](../../.kernel/log/2026-06-16.md) |
| Locked decision + landmine (never hand-paint C/J/K) | [`.kernel/KERNEL.md`](../../.kernel/KERNEL.md) — search `Dashboard C/J/K auto-color` |
| Live machine spec (14 CF rules, rows 4–253) | [`dashboards/action-dashboard-style.json`](../../dashboards/action-dashboard-style.json) |

**Automatic coloring:** New dashboard rows inherit the same logic — CF applies to **ranges** (cols C, J, K; sheet rows 4–253), not per ticker. Colors recompute from D (verdict), E (price), G (buy-below), H (sell) via 5 `CUSTOM_FORMULA` rules; publish scripts do not set fills.

---

## Portfolio onboarding index (held off-dashboard batches)

| Topic | Canonical source |
|-------|------------------|
| Held34 scope (33 tickers, waves W1–W3) | [`extracted/portfolio/stage0_scope_held34.json`](../../extracted/portfolio/stage0_scope_held34.json) |
| INDmoney holdings snapshot | [`extracted/portfolio/holdings_inventory_held34.json`](../../extracted/portfolio/holdings_inventory_held34.json) |
| Dossier batch runner | [`data/scripts/run_held34_dossier_batch.py`](../../data/scripts/run_held34_dossier_batch.py) |
| Publish order / new rows | [`extracted/portfolio/dashboard_order_held34.json`](../../extracted/portfolio/dashboard_order_held34.json) |
| Sell/hold after grading | [`extracted/portfolio/sell_list_held34.json`](../../extracted/portfolio/sell_list_held34.json) |
| Track D write-up | [`PORTFOLIO_CONSOLIDATION_20260619.md`](../../PORTFOLIO_CONSOLIDATION_20260619.md) — § Track D |
| Col F (My avg ₹) sync | INDmoney `networth_holdings` → `build_consolidation_publish.py` (`avg_cost`) → `multi_insert_dashboard.js` / `add_multiples_columns.js` |
| Held vs dashboard audit | `python data/scripts/build_held34_preflight.py` (after refreshing `_mcp_holdings_raw_held34.json`) |
