# Action Dashboard — Conditional-Format Auto-Coloring (C / J / K)

> Applied 2026-06-16 (Dhiraj-directed). The dashboard auto-colors three columns from the live numbers (E/G/H) via native Google Sheets conditional formatting. **Never hand-paint C/J/K** — the colors recompute live. The sheet is otherwise LOCKED/canonical.

## The rules (5 CUSTOM_FORMULA conditional-format rules)

Sheet: `🎯 Action Dashboard` (gid 1722681272). Ranges: startRowIndex 3, endRowIndex 178 (data rows 4+, header excluded). Rules sit at CF indices 9–13; the original 9 status/verdict rules (indices 0–8) are untouched. Green RGB = (0,255,0); Yellow RGB = (255,255,0). Green ranks above Yellow on each column (first match wins).

Cols (0-idx): C=2 Company, D=3 Verdict, E=4 Buy-below, G=6 Live, H=7 Sell, J=9 To-buy, K=10 Upside.

| # | Col | Color | Custom formula (relative to row 4) |
|---|---|---|---|
| 9  | C | GREEN  | `=IFERROR(IF(OR($D4="FOREVER",$D4="COMPOUND"),TRUE,AND($D4<>"AVOID",$D4<>"TOO_HARD",ISNUMBER($G4),ISNUMBER($H4),$G4>0,($H4-$G4)/$G4>0.5)),FALSE)` |
| 10 | K | GREEN  | (identical to #9) |
| 11 | C | YELLOW | `=IFERROR(AND($D4<>"AVOID",$D4<>"TOO_HARD",$D4<>"FOREVER",$D4<>"COMPOUND",ISNUMBER($G4),ISNUMBER($H4),$G4>0,($H4-$G4)/$G4>=0.3,($H4-$G4)/$G4<=0.5),FALSE)` |
| 12 | K | YELLOW | (identical to #11) |
| 13 | J | YELLOW | `=IFERROR(AND($D4<>"AVOID",$D4<>"TOO_HARD",ISNUMBER($E4),ISNUMBER($G4),$G4>0,($E4-$G4)/$G4>=-0.2),FALSE)` |

## Plain-English logic
- **K (Upside) & C (Company) mirror each other:** GREEN when upside `(H−G)/G > 50%` OR Verdict is FOREVER/COMPOUND; YELLOW when upside is 30–50%.
- **J (To buy):** YELLOW when `(E−G)/G ≥ −20%` — live price within 20% of buy-below, or already in the buy-zone.
- **AVOID / TOO_HARD are never colored** (prevents an AVOID with high upside, e.g. RAIN, from being painted).
- **Column F (My avg) is NOT colored** by these rules.

## Why IFERROR / IF guards
FOREVER & COMPOUND rows store `H = "DON'T SELL"` (a string). Google Sheets `OR()` evaluates every argument (no short-circuit), so an unguarded `(H−G)/G` term throws `#VALUE!` and voids the whole rule. The `IF(OR(FOREVER,COMPOUND),TRUE,…)` routing + outer `IFERROR(...,FALSE)` make FOREVER/COMPOUND resolve to TRUE before any string arithmetic runs.

## Saved filter views (value-based, not color-based)
Color-filtering doesn't reliably see conditional-format colors, so the two views filter on the underlying VALUE via CUSTOM_FORMULA on column K (index 10):
- **"Green"** (filterViewId 30823060): `=IFERROR(IF(OR($D4="FOREVER",$D4="COMPOUND"),TRUE,AND($D4<>"AVOID",ISNUMBER($G4),ISNUMBER($H4),$G4>0,($H4-$G4)/$G4>0.5)),FALSE)`
- **"Yellow"** (filterViewId 1568404423): `=IFERROR(AND($D4<>"AVOID",$D4<>"FOREVER",$D4<>"COMPOUND",ISNUMBER($G4),ISNUMBER($H4),$G4>0,($H4-$G4)/$G4>=0.3,($H4-$G4)/$G4<=0.5),FALSE)`

## Restore / re-apply
Pre-change backup: `extracted/dengine/backup_condformat_20260616_2345/` (`conditionalFormats.json`, `filterViews.json`, `bgcolor_CJK_rows4-172.json`). To re-apply after a wipe, re-add rules 9–13 above via the Sheets API `addConditionalFormatRule` (greens before yellows) and set the two filter views' CUSTOM_FORMULA criteria. Auth via the local `~/.cursor/mcp-servers/google-drive` credentials.

## Independently verified 2026-06-16: 0 mismatches vs recomputed expectations; 9 original CF rules byte-identical; all E/G/H numeric; live render = 20 GREEN + 14 YELLOW in column C.
