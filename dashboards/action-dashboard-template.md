# 🎯 Action Dashboard — Style Template (LOCKED)

Source of truth for the styling of the **🎯 Action Dashboard** tab in the
"decision cockpit" spreadsheet. **Owner-manually locked 2026-06-19** — font,
sizes, column widths, row heights, banding, and conditional formatting on the
live sheet are canonical. Re-captured via `introspect-dashboard.js` on the date
in the JSON spec. Do not hand-edit the sheet's look; use the helper scripts so
every new stock row reproduces this exactly.

- **Spreadsheet fileId:** `1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY`
- **Tab:** `🎯 Action Dashboard` — sheetId/gid `1722681272`
- **Raw captured spec:** `dashboards/action-dashboard-style.json`
- **Helper scripts:** in `/Users/Dhiraj/.cursor/mcp-servers/google-drive/`
  (`introspect-dashboard.js`, `lock-dashboard-style.js`, `add-stock.js`,
  `clear-row.js`, `verify-row.js`)

---

## 1. Grid / frozen / merges

| Property | Value |
|---|---|
| Total columns | **18 (A–R)** |
| Total rows | 1253 (grid); banding/CF buffer rows **4–253** via `lock-dashboard-style.js` |
| Frozen rows | 3 (banner + spacer + header) |
| Frozen columns | 0 |
| **Merges (ONLY this one)** | `A1:R1` (banner). **Never merge anything over B–R** — that is the "header-merge trap" that swallows writes. |

## 2. Row heights

| Row | Purpose | Height |
|---|---|---|
| 1 | Title banner | 40 px |
| 2 | Spacer | 6 px |
| 3 | Header | 20 px |
| 4+ | Data rows | **40 px** each (owner-locked) |
| buffer | Empty pre-styled rows | default (≈21 px) — helpers stamp new data rows at **40 px** |

## 3. Column widths (sheet-level, persist for all rows)

| Col | Field | Width |
|---|---|---|
| A | Rank | 36 px |
| B | Stock | 69 px |
| C | Company | 107 px |
| D | Verdict | 69 px |
| E | Buy below ₹ | 70 px |
| F | My avg ₹ | 55 px |
| G | Live ₹ | 48 px |
| H | Sell ₹ | 63 px |
| I | Status (live) | 84 px |
| J | To buy | 46 px |
| K | Upside | 47 px |
| L | 1-yr trend | 110 px |
| M | Conv | 36 px |
| N | Why (1-line) | **360 px** |
| O | Dossier | 48 px |
| P | P/E (TTM) | 62 px |
| Q | P/S | 49 px |
| R | EV/Sales | 54 px |

> Header label note: column F's actual header text is **"My avg ₹"** (the owner's
> wording), and the data header row is row 3.

## 4. Title banner (A1, merged A1:R1)

- Text: `🎯 LIFETIME-STOCK STUDY LIST · rank = Verdict → Conviction → Margin-of-Safety (v2) · target: 1–3 lifelong holds, acted on rarely · see ⚙️ Machinery v2`
- Background `#1e2838`, text **white #ffffff, bold, 14 pt**, centered / middle.

## 5. Spacer (row 2)

- Empty, 6 px tall. Cell format: italic 9 pt `#666666`, middle-aligned (irrelevant — empty).

## 6. Header row (row 3, A3:R3)

- Background `#2b3d4f`, text **white #ffffff, bold, 9 pt**, **center / middle / WRAP**.
- 18 labels A→R: `Rank, Stock, Company, Verdict, Buy below ₹, My avg ₹, Live ₹,
  Sell ₹, Status (live), To buy, Upside, 1-yr trend, Conv, Why (1-line), Dossier,
  P/E (TTM), P/S, EV/Sales`.

## 7. Data rows (canonical = rows 5–13)

Per-cell `userEnteredFormat` that every data row MUST have. All cells are
**center / middle**. Background is **NOT set per cell** — the visible shade comes
from the banded range (see §8). Borders: every cell has SOLID `#dbdbe0` on all
sides, EXCEPT the outer edges — **A's left** and **P's right** are SOLID `#b2b2bf`.

| Col | Field | Number format | Wrap | Font |
|---|---|---|---|---|
| A | Rank | — | no | **bold**, no explicit size (inherits 10 pt) |
| B | Stock | — | no | 9 pt |
| C | Company | — | no | 10 pt |
| D | Verdict | — | no | 9 pt **bold** |
| E | Buy below ₹ | `₹#,##0` | no | 9 pt |
| F | My avg ₹ | `₹#,##0` | no | 9 pt |
| G | Live ₹ | `₹#,##0` | no | 9 pt |
| H | Sell ₹ | `₹#,##0` | no | 9 pt |
| I | Status (live) | — | **WRAP** | 9 pt **bold** |
| J | To buy | — | no | 9 pt |
| K | Upside | — | no | 9 pt |
| L | 1-yr trend | — | no | 9 pt |
| M | Max size | — | no | 9 pt |
| N | Conv | — | no | 9 pt |
| O | Why (1-line) | — | **WRAP** | 9 pt |
| P | Dossier | — | no | 9 pt |

> ⚠️ **E/F/G/H stay NUMERIC** with the `₹#,##0` pattern (so `280` displays `₹280`).
> Never write the literal string `"₹280"`. The one exception: **H may hold the
> literal text `DON'T SELL`** for FOREVER names — that is a string in a cell that
> still carries the `₹#,##0` number format (the format is ignored for text).
>
> Row 4 (IGI) is a deliberate owner outlier — it has extra bold on several columns
> and an explicit `#e8eaf4` background. **Do not copy row 4**; rows 5–13 are the
> canonical pattern the helper reproduces.

### Verdict tiers (column D) — 4-tier vocabulary

| Tier | Meaning | Verdict-cell color (CF) | Sparkline | Sell (H) |
|---|---|---|---|---|
| **FOREVER** | core forever-hold | `#d9ead2` green, bold `#38751c` | blue `#1a73e8` | `DON'T SELL` (string) |
| **COMPOUND** | quality long-runway compounder, build & hold for years | `#c9daf8` light-blue, bold `#1c4587` | blue `#1a73e8` | long-term multi-year target (number) |
| **WATCH** | on the bench, wait for price | `#fff1cc` amber, bold `#997200` | blue `#1a73e8` | numeric target |
| **AVOID** | no edge to own (may still carry a cycle-trade entry) | `#f4cccc` red, bold `#990000` | grey `#999999` | numeric |

> **COMPOUND's Sell (H) is a long-term multi-year target, not a cycle-trade exit;
> FOREVER's H is `DON'T SELL`.**
>
> COMPOUND uses the **same** Status (I) and Upside (K) formulas as WATCH with no
> change: it is neither `AVOID` nor `FOREVER`, so Status falls into the watch-logic
> else-branch (BUY ZONE / APPROACHING / WAIT vs Buy-below) and Upside shows the
> `($H−$G)/$G` %-to-target. Its sparkline is blue (only AVOID is grey).

### Formula patterns (data row `r`, NSE symbol `SYM`)

- **G Live ₹:** `=IFERROR(GOOGLEFINANCE("NSE:SYM"),<priceFallback>)`
- **I Status:** `=IF($D{r}="AVOID","⛔ AVOID",IF($D{r}="FOREVER",IF($G{r}<=$E{r},"🟢 BUY ZONE → re-grill",IF($G{r}<=$E{r}*1.1,"🟡 APPROACHING","🔒 HOLD / wait price")),IF($G{r}<=$E{r},"🟢 BUY ZONE → re-grill+verify",IF($G{r}<=$E{r}*1.1,"🟡 APPROACHING","⏳ WAIT"))))`
- **J To buy:** `=IF($E{r}="","—",IF($G{r}<=$E{r},"↑"&TEXT(($E{r}-$G{r})/$G{r},"0%"),"↓"&TEXT(($G{r}-$E{r})/$G{r},"0%")))`
  (directional, denominated on live price G: blank Buy-below E → `—` (U+2014); live > buy-below →
  `↓X%` (U+2193), the % G must fall to reach E; live ≤ buy-below → `↑X%` (U+2191), the room E sits above G.)
- **K Upside:** `=IF($D{r}="FOREVER","∞ hold",TEXT(($H{r}-$G{r})/$G{r},"+0%;-0%"))`
  (two-section format `+0%;-0%` so negative upside renders cleanly as `-31%`, not `-+31%`;
  negative upside = bull target (H) below live price (G) = overvalued.)
- **L 1-yr trend:** `=IFERROR(SPARKLINE(GOOGLEFINANCE("NSE:SYM","price",TODAY()-365,TODAY(),"WEEKLY"),{"charttype","line";"linewidth",1.5;"color","COLOR"}),"")`
  where **COLOR = `#1a73e8` (blue)** for FOREVER/COMPOUND/WATCH, **`#999999` (grey)** for AVOID.
- **P Dossier:** `=HYPERLINK("#gid=508986127&range=A{rank+1}","view")` (rank R lives at row R+1 in the Deep Ranking tab gid 508986127).

GOOGLEFINANCE symbols in use: IGI→IGIL, CAMS→CAMS, MSTC→MSTCLTD, IKS→IKS,
AJAX→AJAXENGG, SHARDA→SHARDACROP, SHILCHAR→SHILCTECH, ECOS→ECOSMOBLTY,
TINNA→TINNARUBR, NORTHARC→NORTHARC.

## 8. Banded range (row striping)

- **bandedRangeId `801702171`**, range **rows 4–60, cols A–P** (extended from 4–13).
- First band `#ffffff`, second band `#f4f4f7`. No header/footer color.
- This is what gives data rows their alternating white / very-light-grey shade.

## 9. Conditional formatting (10 rules, all now span rows 4–60)

Verdict column may be amber/green/red; status/sell get overlay colors. Exact rules:

| # | Range (cols) | Condition | Background | Text |
|---|---|---|---|---|
| 0 | I–J (8–9) | TEXT_CONTAINS `AVOID` | `#efefef` | `#7f7f7f` |
| 1 | I–J (8–9) | TEXT_CONTAINS `WAIT` | `#e1e8f4` | — |
| 2 | I–J (8–9) | TEXT_CONTAINS `HOLD` | `#cfe1f3` | — |
| 3 | I–J (8–9) | TEXT_CONTAINS `APPROACHING` | `#ffe499` | bold |
| 4 | I–J (8–9) | TEXT_CONTAINS `BUY ZONE` | `#b6d6a8` | bold `#195e19` |
| 5 | H–I (7–8) | TEXT_EQ `DON'T SELL` | `#d9ead2` | bold `#38751c` |
| 6 | D–E (3–4) | TEXT_EQ `AVOID` | `#f4cccc` | bold `#990000` |
| 7 | D–E (3–4) | TEXT_EQ `WATCH` | `#fff1cc` | bold `#997200` |
| 8 | D–E (3–4) | TEXT_EQ `FOREVER` | `#d9ead2` | bold `#38751c` |
| 9 | D (3–4)¹ | TEXT_EQ `COMPOUND` | `#c9daf8` | bold `#1c4587` |

¹ The COMPOUND rule was added on the live sheet over **D4:D60** (column D only).

> The verdict/sell/status colors are produced by these rules, not by per-cell
> formatting — that is why a freshly stamped row lights up correctly the moment its
> verdict / status text is present.

## 10. Borders

SOLID `#dbdbe0` on all interior cell edges of the data block; the block's outer-left
(A) and outer-right (P) edges are SOLID `#b2b2bf` (slightly darker frame).

---

# How to add a stock to the Action Dashboard

New rows automatically inherit **column widths** (sheet-level), **banding**, and
**conditional formatting** (locked to rows 4–60). The helper additionally stamps the
per-cell number formats, alignment, fonts, borders, row height, and all formulas so
the row is pixel-identical to the existing ones.

### One command

```bash
cd /Users/Dhiraj/.cursor/mcp-servers/google-drive
node add-stock.js \
  --rank 11 \
  --ticker XYZ \
  --symbol XYZLTD \          # NSE symbol for GOOGLEFINANCE
  --company "Xyz Industries Ltd" \
  --verdict WATCH \          # FOREVER | COMPOUND | WATCH | AVOID
  --buyBelow 500 \           # number, or "" to leave blank
  --avgCost "" \             # number, or "" if not held
  --sell 900 \               # number; for FOREVER use:  --sell "DON'T SELL"
  --maxSize "≤4%" \          # text, e.g. ≤10% / 0%
  --conv 3 \                 # conviction 1–5
  --why "One-line thesis." \
  --priceFallback 720        # last-known price for the IFERROR fallback in G
```

The new row lands at **sheet row `3 + rank`** (rank 11 → row 14, rank 12 → row 15…).
Keep ranks contiguous so rows stay packed under the existing 10.

### Rules of thumb by verdict

- **FOREVER:** `--sell "DON'T SELL"`, sparkline auto-blue, usually `--buyBelow` set.
- **COMPOUND:** numeric `--sell` = long-term multi-year target (NOT a cycle-trade exit),
  sparkline auto-blue, `--buyBelow` set. Status/Upside use the same watch-logic as WATCH.
- **WATCH:** numeric `--sell`, sparkline auto-blue.
- **AVOID:** usually `--buyBelow ""` `--avgCost ""` `--maxSize "0%"`, sparkline auto-grey
  (an AVOID with a cycle-trade entry in `--buyBelow` will still show its To-buy gap).

### Preview before writing

```bash
node add-stock.js --dry-run --rank 11 ...   # prints the batchUpdate payload, writes nothing
```

### Verify a row matches the canonical look

```bash
node verify-row.js 5 14    # compares row 14's format signature to canonical row 5
```
Expect `ALL 16 COLUMNS IDENTICAL userEnteredFormat: true`.

### Undo / fix a row

```bash
node clear-row.js 14       # wipes values + formatting of one row back to default
```
(Banding + conditional formatting still apply to the now-empty row.)

### Re-locking after a manual restyle

If the owner re-polishes the look, re-capture and re-extend:

```bash
node introspect-dashboard.js          # re-dump action-dashboard-style.json
node lock-dashboard-style.js          # re-extend banding + CF to row 60 (idempotent)
```
`lock-dashboard-style.js` is safe to re-run: it reads the current rules, deletes and
re-adds them with ranges extended to row 60, and never touches values or the A1:P1
merge.
