// Shared dashboard formatting helpers extracted from multi_insert_dashboard.js,
// republish.js, and add-stock.js (E4 — de-duplicate + parameterize).
// CommonJS-style exports so the test harness can require() them without ESM plumbing.

// --- sheet geometry ---
export const HEADER_ROWS = 3; // rows 1-3 are banner/spacer/header; data starts at row 4

// E1 — safe upper bound; keeps well above the current 124-row extent.
// Any read range or legend placed using DATA_MAX_ROWS will land below row 127.
export const DATA_MAX_ROWS = 250; // generous constant; update comment if schema changes significantly

// --- cell style constants ---
export const WRAP_COLS = new Set([8 /*I status*/, 13 /*N why*/]);
export const BORDER_INNER = {
  style: "SOLID",
  color: { red: 0.85882354, green: 0.85882354, blue: 0.8784314 },
};
export const BORDER_OUTER = {
  style: "SOLID",
  color: { red: 0.69803923, green: 0.69803923, blue: 0.7490196 },
};

/**
 * Canonical per-column text format for a data row.
 *   col 0 (A rank): bold, no explicit fontSize
 *   col 2 (C company): 10pt non-bold
 *   col 3 (D verdict), col 8 (I status): 9pt bold
 *   everything else: 9pt non-bold
 */
export function textFormat(col) {
  const bold = new Set([0, 3, 8]).has(col);
  if (col === 0) return { bold: true };
  return { fontSize: col === 2 ? 10 : 9, bold };
}

/**
 * Border spec for a cell at `col` (0-indexed, 0=A … 15=P).
 */
export function borders(col) {
  return {
    top: BORDER_INNER,
    bottom: BORDER_INNER,
    left: col === 0 ? BORDER_OUTER : BORDER_INNER,
    right: col === 15 ? BORDER_OUTER : BORDER_INNER,
  };
}

/**
 * Build the userEnteredValue for a column given stock params `p`.
 *
 * E3 — reads p.exch (default "NSE") for exchange-aware GOOGLEFINANCE / SPARKLINE formulas.
 * E2 — col 1 (B): if p.colBFormula is set (a pre-existing =HYPERLINK(...) formula), emit
 *      it as a formulaValue so the author link is preserved.  Plain tickers stay as
 *      stringValue.
 *
 * @param {number} col   0-indexed column
 * @param {object} p     stock params:
 *   row, rank, ticker, symbol, company, verdict, buyBelow, avgCost, sell,
 *   conv, why, priceFallback,
 *   exch        – exchange code, e.g. "NSE" | "BOM" | "BSE" (default "NSE")
 *   colBFormula – optional: existing =HYPERLINK(...) formula string for col B (E2)
 */
export function valueFor(col, p) {
  const r = p.row;
  const sym = p.symbol;
  const exch = p.exch || "NSE";
  const sparkColor = p.verdict === "AVOID" ? "#999999" : "#1a73e8";

  switch (col) {
    case 0: return { numberValue: Number(p.rank) };

    // E2 — preserve existing HYPERLINK formula if present; else plain ticker string
    case 1:
      // Contract: ONLY a "="-prefixed colBFormula is preserved as a live formula (E2 —
      // keeps the author HYPERLINK). Any non-formula value (plain string, null, undefined)
      // falls back to the plain ticker by design — colBFormula is not a generic value slot.
      if (p.colBFormula && p.colBFormula.trimStart().startsWith("=")) {
        return { formulaValue: p.colBFormula };
      }
      return { stringValue: p.ticker };

    case 2: return { stringValue: p.company };
    case 3: return { stringValue: p.verdict };
    case 4:
      return p.buyBelow === "" || p.buyBelow == null
        ? null
        : { numberValue: Number(p.buyBelow) };
    case 5:
      return p.avgCost === "" || p.avgCost == null
        ? null
        : { numberValue: Number(p.avgCost) };

    // E3 — use exch field instead of hardcoded "NSE"
    case 6:
      return {
        formulaValue: `=IFERROR(GOOGLEFINANCE("${exch}:${sym}"),${p.priceFallback})`,
      };

    case 7:
      return (typeof p.sell === "string" && p.sell.toUpperCase().includes("DON")) ||
        p.verdict === "FOREVER"
        ? { stringValue: "DON'T SELL" }
        : { numberValue: Number(p.sell) };

    case 8:
      return {
        formulaValue: `=IF($D${r}="AVOID","⛔ AVOID",IF($D${r}="FOREVER",IF($G${r}<=$E${r},"🟢 BUY ZONE → re-grill",IF($G${r}<=$E${r}*1.1,"🟡 APPROACHING","🔒 HOLD / wait price")),IF($G${r}<=$E${r},"🟢 BUY ZONE → re-grill+verify",IF($G${r}<=$E${r}*1.1,"🟡 APPROACHING","⏳ WAIT"))))`,
      };
    case 9:
      return {
        formulaValue: `=IF($E${r}="","—",IF($G${r}<=$E${r},"↑"&TEXT(($E${r}-$G${r})/$G${r},"0%"),"↓"&TEXT(($G${r}-$E${r})/$G${r},"0%")))`,
      };
    case 10:
      return {
        formulaValue: `=IF($D${r}="FOREVER","∞ hold",TEXT(($H${r}-$G${r})/$G${r},"+0%;-0%"))`,
      };
    // E3 — sparkline also uses exch
    // Phase-0 fix: the IFERROR fallback is "—" (em-dash), NOT "" — a dead GOOGLEFINANCE
    // history (e.g. an SME ticker not in Google Finance's universe, like CGRAPHICS) then
    // renders a VISIBLE, diagnosable marker instead of an invisible blank cell.
    case 11:
      return {
        formulaValue: `=IFERROR(SPARKLINE(GOOGLEFINANCE("${exch}:${sym}","price",TODAY()-365,TODAY(),"WEEKLY"),{"charttype","line";"linewidth",1.5;"color","${sparkColor}"}),"—")`,
      };
    case 12: return { numberValue: Number(p.conv) }; // M Conv
    case 13: return { stringValue: p.why }; // N Why
    case 14: // O Dossier — view-link into the Deep tab at this rank's row
      return {
        formulaValue: `=HYPERLINK("#gid=508986127&range=A${Number(p.rank) + 1}","view")`,
      };
    // P/Q/R (15/16/17) P/E·P/S·EV/Sales are filled by sync_dashboard_extras.js from
    // dashboard_multiples_live.json by ticker — the row builder must NOT write them.
    case 15: return null; // P P/E (TTM)
    default: return null;
  }
}

/**
 * Build a full 16-cell array (cols A–P) with userEnteredFormat + userEnteredValue
 * for a dashboard data row.
 *
 * @param {object} p  stock params (see valueFor above)
 * @param {object} [colBFormat]  optional explicit userEnteredFormat override for col 1
 *                               (used by multi_insert when carrying over existing cell format)
 */
export function buildRowCells(p, colBFormat) {
  const values = [];
  for (let col = 0; col < 16; col++) {
    const uef = {
      numberFormat:
        col >= 4 && col <= 7
          ? { type: "NUMBER", pattern: "₹#,##0" }
          : undefined,
      horizontalAlignment: "CENTER",
      verticalAlignment: "MIDDLE",
      wrapStrategy: WRAP_COLS.has(col) ? "WRAP" : undefined,
      textFormat: textFormat(col),
      borders: borders(col),
    };
    if (!uef.numberFormat) delete uef.numberFormat;
    if (!uef.wrapStrategy) delete uef.wrapStrategy;

    // Apply caller-supplied col-B format override when carrying over existing rows
    if (col === 1 && colBFormat) {
      Object.assign(uef, colBFormat);
    }

    const cell = { userEnteredFormat: uef };
    const v = valueFor(col, p);
    if (v) cell.userEnteredValue = v;
    values.push(cell);
  }
  return values;
}

/**
 * E5 — Guard: assert no row in the dashboard order has verdict TOO_HARD.
 * Throws a descriptive Error if any violation is found.
 *
 * @param {Array<{ticker: string, verdict?: string}>} order
 */
export function assertNoTooHard(order) {
  const violations = order.filter(
    (o) => o.verdict && o.verdict.toUpperCase() === "TOO_HARD"
  );
  if (violations.length > 0) {
    const names = violations.map((o) => o.ticker).join(", ");
    throw new Error(
      `E5 guard: dashboard order contains TOO_HARD rows — these belong in the companion tab, not the dashboard. Offending tickers: ${names}`
    );
  }
}

// Re-export as CommonJS-compatible default for test harness that uses require()
// (package.json has "type":"module" so we use a trick: export a named object too)
export default {
  HEADER_ROWS,
  DATA_MAX_ROWS,
  WRAP_COLS,
  BORDER_INNER,
  BORDER_OUTER,
  textFormat,
  borders,
  valueFor,
  buildRowCells,
  assertNoTooHard,
};
