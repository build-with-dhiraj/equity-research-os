# DONE: FOREVER-30 + P2 published — dashboard now 169 stocks

## Batch history
| Batch | Status | Stocks | Dashboard after |
|-------|--------|--------|-----------------|
| FOREVER-30 | DONE 2026-06-16 | 26 WATCH + 4 AVOID dossier-only | 150 rows |
| P2 (20 stocks) | DONE 2026-06-16 | 1 COMPOUND (INDIAMART) + 18 WATCH + 1 AVOID dossier-only | 169 rows |

**P2 headline:** INDIAMART is the FIRST COMPOUND (#3 in dashboard, conv 4) and the ONLY name in BUY-ZONE across the entire hunt (live ₹2,090 < buy-below ₹2,125, IRR ~14%). Not FOREVER — contestable classifieds moat + FY26 EBIT/PAT −9%/−14%. Re-verify before acting. 18 P2 WATCH all ⏳ WAIT. Maker≠checker caught 2 data errors (no verdict change).

---

# NEXT: P3 — 14 unclear-moat names

**Update 2026-06-19 (Track D held34):** KPRMILL, GODREJIND, PETRONET, SOMANYCERA, FINCABLES, KIRLOSBROS are on Action Dashboard with v2 dossiers. VMM dossiered in held34. Remaining P3 not dossiered: ITCHOTELS, DHARMAJ, VISHAL.

**Source:** These are stocks where the moat type is unclear or contested — require deeper qualitative work before a confident FOREVER/COMPOUND verdict is possible.

## P3 ticker list (14 names)
| # | Ticker | Moat note |
|---|--------|-----------|
| 1 | RELIANCE | Conglomerate — which segment? Retail/Jio/refining need separate moat analysis |
| 2 | ETERNAL | (Zomato) Platform network effects vs sustainability of unit economics |
| 3 | TATACOMM | B2B telecom — pricing power unclear vs hyperscalers |
| 4 | ITCHOTELS | Spin-off — asset-heavy hospitality, moat vs peers unclear |
| 5 | VGUARD | Regional consumer electricals — distribution moat vs branded peers |
| 6 | KPRMILL | Textile + FMCG pivot — capital allocation moat strength unclear |
| 7 | GODREJIND | Holding company structure — NAV discount, which underlying has moat? |
| 8 | PETRONET | Regulated infra — moat = contract lock-in, but renewal risk |
| 9 | SOMANYCERA | Tiles — brand vs pricing power vs Chinese import threat |
| 10 | TIMETECHNO | Auto-ancillary — customer concentration, moat durability unclear |
| 11 | KIRLOSBROS | Industrial pumps — niche B2B, pricing power vs global OEMs |
| 12 | FINCABLES | Cables — commodity vs brand, capex-heavy |
| 13 | DHARMAJ | Agri-input distribution — thin moat, needs scrutiny |
| 14 | VISHAL | Retail — value retail moat vs D-Mart, unit economics |

## How to run P3
1. Use `stock-onboarding-pipeline` (v2 vault-aligned machinery) one-at-a-time or in a loop-engineered wave.
2. Vault is BINDING — if the vault can't confirm the moat, grade conservatively (WATCH or TOO_HARD, never force COMPOUND).
3. Re-rank the WHOLE set (169 existing + new) on each publish; never restructure existing rows.
4. Use helpers: `multi_insert_dashboard.js` / `multi_insert_conv.js` / `multi_insert_deep.js` (Phase-5-fixed, hyperlinks preserved).
5. Reindex after publish: `python data/scripts/26_build_lancedb_index.py` (auto-reloads daemon).
6. E/F/G/H cols must be NUMBERS. Rule 8: WATCH/AVOID/TOO_HARD must have numeric Sell price (=IV-high).

## Context
- FOREVER set: still IGI & CAMS only. INDIAMART COMPOUND is the only BUY-ZONE name.
- P1 (high-moat-clarity names: KFINTECH, TRENT, DABUR, GILLETTE, HAVELLS, ASTRAL…) is the higher-value batch — run P1 in parallel or after P3 if moat-clarity unlocks faster FOREVER candidates.
- Dashboard is LOCKED/canonical — additive re-rank only, never restructure.
