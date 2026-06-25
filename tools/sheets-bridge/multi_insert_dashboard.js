// Generalized formula-preserving multi-insert for the Action Dashboard.
// Reads the current data block (ranks 1..N at rows 4..3+N) as full grid data,
// then writes the NEW order from the order file. Each output rank is either:
//   - an EXISTING shifted row: source row carried BYTE-FOR-BYTE (col B hyperlink/plain,
//     col D/E/F/H/M/O values+formats), with row-relative formulas (I/J/K/L) regenerated for
//     the new row number and col A rank + col O view-link re-stamped (P carried for sync to re-key).
//   - a NEW row (is_new): built fresh from the newStocks file, with a COLORED col-B
//     hyperlink (=HYPERLINK(url,ticker), author_rgb, underline, 9pt) and numeric E/G/H.
// Only rows at/below the first insertion point are rewritten (rows above are untouched).
//
// E4: filenames are parameterized — pass them as positional args or set env vars:
//   node multi_insert_dashboard.js [orderFile] [newStocksFile]
//   ORDER_FILE=/tmp/order31_dash.json NEW_STOCKS_FILE=/tmp/new_stocks31.json node multi_insert_dashboard.js
//   Defaults: /tmp/order31_dash.json and /tmp/new_stocks31.json (backward-compatible)
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
import {
  HEADER_ROWS,
  textFormat, borders, valueFor, buildRowCells, assertNoTooHard,
} from "./lib/dashboard-format.js";

const ROOT = path.dirname(new URL(import.meta.url).pathname); // bridge root (self-relative); credentials.json sits beside this file
const SS = "1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY";
const SHEET_ID = 1722681272;
const DRY = process.argv.includes("--dry-run");

// E4: parameterized filenames (argv[2]/[3] or env vars, defaults kept for backward-compat)
const nonFlagArgs = process.argv.slice(2).filter((a) => !a.startsWith("--"));
const ORDER_FILE = nonFlagArgs[0] || process.env.ORDER_FILE || "/tmp/order31_dash.json";
const NEW_STOCKS_FILE = nonFlagArgs[1] || process.env.NEW_STOCKS_FILE || "/tmp/new_stocks31.json";

const c = JSON.parse(await fs.readFile(path.join(ROOT, "credentials.json"), "utf8"));
const auth = new google.auth.OAuth2(c.client_id, c.client_secret);
auth.setCredentials({ refresh_token: c.refresh_token });
const sheets = google.sheets({ version: "v4", auth });

const order = JSON.parse(await fs.readFile(ORDER_FILE, "utf8")); // [{rank,ticker,verdict,conv,mos,is_new}]
const newStocks = JSON.parse(await fs.readFile(NEW_STOCKS_FILE, "utf8")); // {TICKER:{...}}

// E5: guard — no TOO_HARD row may appear in the dashboard order
assertNoTooHard(order);

const oldMax = order.filter((o) => !o.is_new).length;
const newMax = order.length;

// read current grid for old ranks 1..oldMax (rows 4..3+oldMax)
const got = await sheets.spreadsheets.get({
  spreadsheetId: SS,
  ranges: [`'🎯 Action Dashboard'!A4:P${3 + oldMax}`],
  includeGridData: true,
  fields: "sheets.data.rowData.values(userEnteredValue,userEnteredFormat)",
});
const grid = got.data.sheets[0].data[0].rowData || [];
const byOldRank = {};
grid.forEach((rd, i) => {
  const vals = rd.values || [];
  const a = vals[0] && vals[0].userEnteredValue;
  if (!a || a.numberValue == null) return;
  byOldRank[a.numberValue] = vals;
});
console.log(`read ${Object.keys(byOldRank).length} existing rows (ranks 1..${oldMax})`);

// build an old-rank lookup by ticker (to find the source row for each shifted existing stock)
const oldRankByTicker = {};
for (const o of order) if (!o.is_new) { /* fill from existing order */ }
// derive ticker->oldRank from the grid col B (handles hyperlink + plain)
function tickerOf(vals) {
  const uev = vals[1] && vals[1].userEnteredValue;
  if (!uev) return null;
  if (uev.stringValue) return uev.stringValue;
  if (uev.formulaValue) { const m = uev.formulaValue.match(/,\s*"([^"]+)"\)\s*$/); return m ? m[1] : null; }
  return null;
}
for (const [rk, vals] of Object.entries(byOldRank)) { const t = tickerOf(vals); if (t) oldRankByTicker[t] = Number(rk); }

// ---- formatting templates (textFormat, borders imported from lib/dashboard-format.js) ----
// WRAP_COLS, BORDER_INNER, BORDER_OUTER also live in the shared lib but are used inline below.

// regenerate row-relative formulas on a carried-over existing row
function regenFormulas(values, r, verdict) {
  const out = values.map((v) => JSON.parse(JSON.stringify(v || {})));
  const gm = String((values[6] && values[6].userEnteredValue && values[6].userEnteredValue.formulaValue) || "").match(/GOOGLEFINANCE\("(NSE|BOM|NASDAQ|NYSE):([^"]+)"\)/);
  const exch = gm ? gm[1] : "NSE", sym = gm ? gm[2] : null;
  const sparkColor = verdict === "AVOID" ? "#999999" : "#1a73e8";
  if (out[8]) out[8].userEnteredValue = { formulaValue: `=IF($D${r}="AVOID","⛔ AVOID",IF($D${r}="FOREVER",IF($G${r}<=$E${r},"🟢 BUY ZONE → re-grill",IF($G${r}<=$E${r}*1.1,"🟡 APPROACHING","🔒 HOLD / wait price")),IF($G${r}<=$E${r},"🟢 BUY ZONE → re-grill+verify",IF($G${r}<=$E${r}*1.1,"🟡 APPROACHING","⏳ WAIT"))))` };
  if (out[9]) out[9].userEnteredValue = { formulaValue: `=IF($E${r}="","—",IF($G${r}<=$E${r},"↑"&TEXT(($E${r}-$G${r})/$G${r},"0%"),"↓"&TEXT(($G${r}-$E${r})/$G${r},"0%")))` };
  if (out[10]) out[10].userEnteredValue = { formulaValue: `=IF($D${r}="FOREVER","∞ hold",IF($H${r}="","—",TEXT(($H${r}-$G${r})/$G${r},"+0%;-0%")))` };
  if (out[11] && sym) out[11].userEnteredValue = { formulaValue: `=IFERROR(SPARKLINE(GOOGLEFINANCE("${exch}:${sym}","price",TODAY()-365,TODAY(),"WEEKLY"),{"charttype","line";"linewidth",1.5;"color","${sparkColor}"}),"")` };
  return out;
}

// build a fresh NEW row (colored hyperlink col B, numeric E/G/H)
// E3: reads spec.exch (default "NSE") so BSE-only tickers get BOM:TICKER not NSE:TICKER.
// E4: delegates cell building to shared buildRowCells from lib/dashboard-format.js.
function buildNewRow(spec, r, rank) {
  const rgb = spec.author_rgb;
  // Map the newStocks spec shape to the shared param shape
  const p = {
    rank,
    row: r,
    ticker: spec.ticker,
    symbol: spec.symbol || spec.ticker,
    company: spec.company,
    verdict: spec.verdict || "WATCH",
    buyBelow: spec.buy_below,
    avgCost: null,
    sell: spec.sell_target,
    maxSize: spec.maxSize,
    conv: spec.conviction,
    why: spec.why,
    priceFallback: spec.current_price,
    // E3: use spec.exch if provided; fall back to "NSE"
    exch: spec.exch || "NSE",
    // col B: always a new colored HYPERLINK formula for new rows
    colBFormula: `=HYPERLINK("${spec.source_url}","${spec.ticker}")`,
  };
  // col-B format override: colored underlined author link
  const colBFormat = rgb
    ? {
        textFormat: {
          foregroundColor: { red: rgb[0], green: rgb[1], blue: rgb[2] },
          fontSize: 9,
          bold: false,
          underline: true,
        },
      }
    : undefined;
  return buildRowCells(p, colBFormat);
}

// first insertion point = min new rank; on a pure re-rank (no new rows) rewrite from rank 1
const newRanks = order.filter((o) => o.is_new).map((o) => o.rank);
const firstNew = newRanks.length ? Math.min(...newRanks) : 1;
const requests = [];
const plan = [];
for (const o of order) {
  if (o.rank < firstNew) continue; // untouched
  const sheetRow = HEADER_ROWS + o.rank;
  let rowValues, label;
  if (o.is_new) {
    const spec = newStocks[o.ticker];
    if (!spec) throw new Error(`no spec for new ${o.ticker}`);
    rowValues = buildNewRow(spec, sheetRow, o.rank);
    label = `NEW ${o.ticker} (rank ${o.rank})`;
  } else {
    const oldRank = oldRankByTicker[o.ticker];
    const src = byOldRank[oldRank];
    if (!src) throw new Error(`missing source row for ${o.ticker} (oldRank ${oldRank})`);
    const verdict = (src[3] && src[3].userEnteredValue && src[3].userEnteredValue.stringValue) || "";
    rowValues = regenFormulas(src, sheetRow, verdict);
    rowValues[0] = { userEnteredFormat: (src[0] || {}).userEnteredFormat, userEnteredValue: { numberValue: o.rank } };
    rowValues[14] = { userEnteredFormat: (src[14] || {}).userEnteredFormat, userEnteredValue: { formulaValue: `=HYPERLINK("#gid=508986127&range=A${o.rank + 1}","view")` } };
    label = `${o.ticker}: oldRank ${oldRank} -> ${o.rank}`;
  }
  requests.push({
    updateCells: {
      rows: [{ values: rowValues }],
      fields: "userEnteredValue,userEnteredFormat",
      start: { sheetId: SHEET_ID, rowIndex: sheetRow - 1, columnIndex: 0 },
    },
  });
  plan.push(`row${sheetRow} (rank ${o.rank}): ${label}`);
}

console.log(`\nfirst insertion at rank ${firstNew}; ${requests.length} row writes (rows ${HEADER_ROWS + firstNew}..${HEADER_ROWS + newMax}):`);
plan.forEach((p) => console.log("  " + p));
if (DRY) { console.log("\n[dry-run] no write."); process.exit(0); }
const res = await sheets.spreadsheets.batchUpdate({ spreadsheetId: SS, requestBody: { requests } });
console.log(`\nWROTE ${requests.length} rows. replies=${(res.data.replies || []).length}`);
