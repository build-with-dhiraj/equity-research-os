// Reorder the Action Dashboard to a new D-Engine ranking WITHOUT re-deriving any content.
// Reads current rows 4..DATA_MAX_ROWS with FORMULA render (preserves every formula exactly),
// optionally applies per-ticker overrides, then rewrites all rows in the new rank order using
// the SAME cell templates as add-stock.js (regenerating row-relative formulas for each new row).
//
// Usage: node republish.js /tmp/republish_spec.json
//   spec: { resultsPath, overrides: { TICKER: {buyBelow,sell,why,priceFallback,company,maxSize,conv,verdict,avgCost} } }
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
import {
  HEADER_ROWS, DATA_MAX_ROWS,
  textFormat, borders, valueFor, buildRowCells,
} from "./lib/dashboard-format.js";

const ROOT = path.dirname(new URL(import.meta.url).pathname);
const SS = "1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY";
const SHEET_ID = 1722681272;
const TAB = "🎯 Action Dashboard";

const spec = JSON.parse(await fs.readFile(process.argv[2], "utf8"));
const c = JSON.parse(await fs.readFile(path.join(ROOT, "credentials.json"), "utf8"));
const auth = new google.auth.OAuth2(c.client_id, c.client_secret);
auth.setCredentials({ refresh_token: c.refresh_token });
const sheets = google.sheets({ version: "v4", auth });

// 1. read current rows with formulas
// E1: was sized for ~75 rows; now reads through HEADER_ROWS + DATA_MAX_ROWS (253) so the
// ceiling matches lock-dashboard-style.js BUFFER_END_INDEX (253) and all 124+ rows are captured.
const cur = await sheets.spreadsheets.values.get({
  spreadsheetId: SS,
  range: `'${TAB}'!A4:P${HEADER_ROWS + DATA_MAX_ROWS}`,
  valueRenderOption: "FORMULA",
});
const rows = cur.data.values || [];
const byTicker = {};
for (const r of rows) {
  // E2: capture the raw col-B value (may be a =HYPERLINK(...) formula)
  const rawB = r[1];
  if (!rawB) continue;
  // Derive ticker: if it's a HYPERLINK formula extract the label; else it IS the ticker
  let ticker = rawB;
  if (typeof rawB === "string" && rawB.trimStart().startsWith("=")) {
    const m = rawB.match(/,\s*"([^"]+)"\)\s*$/);
    ticker = m ? m[1] : rawB;
  }
  if (!ticker) continue;
  const gFormula = String(r[6] || "");
  const m = gFormula.match(/GOOGLEFINANCE\("(NSE|BOM|BSE):([^"]+)"\)\s*,\s*([0-9.]+)\)/);
  byTicker[ticker] = {
    ticker, company: r[2], verdict: r[3],
    buyBelow: r[4] === "" || r[4] == null ? "" : Number(r[4]),
    avgCost: r[5] === "" || r[5] == null ? "" : Number(r[5]),
    sell: typeof r[7] === "string" && r[7].toUpperCase().includes("DON") ? "DON'T SELL" : Number(r[7]),
    maxSize: r[12], conv: Number(r[13]), why: r[14],
    exch: m ? m[1] : "NSE", symbol: m ? m[2] : ticker, priceFallback: m ? Number(m[3]) : 100,
    // E2: preserve HYPERLINK formula so writeBack restores it intact
    colBFormula: (typeof rawB === "string" && rawB.trimStart().startsWith("=")) ? rawB : null,
  };
}

// 2. apply overrides
for (const [tk, ov] of Object.entries(spec.overrides || {})) {
  byTicker[tk] = { ...byTicker[tk], ...ov };
}

// 3. new order
const results = JSON.parse(await fs.readFile(spec.resultsPath, "utf8")).results
  .slice().sort((a, b) => a.rank - b.rank);

const requests = [];
const missing = [];
for (const res of results) {
  const base = byTicker[res.ticker];
  if (!base) { missing.push(res.ticker); continue; }
  const row = HEADER_ROWS + res.rank;
  const p = { ...base, rank: res.rank, verdict: res.verdict, conv: res.conv, row };
  requests.push({
    updateCells: {
      rows: [{ values: buildRowCells(p) }],
      fields: "userEnteredValue,userEnteredFormat(numberFormat,horizontalAlignment,verticalAlignment,wrapStrategy,textFormat,borders)",
      start: { sheetId: SHEET_ID, rowIndex: row - 1, columnIndex: 0 },
    },
  });
}
if (missing.length) { console.error("MISSING tickers:", missing); process.exit(1); }
const res = await sheets.spreadsheets.batchUpdate({ spreadsheetId: SS, requestBody: { requests } });
console.log(`republished ${requests.length} rows in new order. replies=${(res.data.replies || []).length}`);
