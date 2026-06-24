// Add a stock row to the 🎯 Action Dashboard, visually identical to existing rows.
//
// It writes BOTH the cell formats (number format ₹#,##0 on E-H, center/middle/wrap,
// bg #e8eaf4, the canonical per-column bold/font-size pattern, borders) AND the
// values/formulas (G live price, I status, J to-buy, K upside, L sparkline with the
// right blue/grey color by verdict, P dossier hyperlink to rank+1). Banding +
// conditional formatting are already locked over rows 4-60, so the row also auto-gets
// the verdict/status color overlays.
//
// The new row is placed at sheet row (3 + rank): rank 1 -> row 4, rank 11 -> row 14.
// (Keep ranks contiguous; this appends stock #11 at row 14, #12 at row 15, etc.)
//
// USAGE (flags or positional JSON):
//   node add-stock.js --rank 11 --ticker XYZ --symbol XYZLTD --company "Xyz Ltd" \
//        --verdict WATCH --buyBelow 500 --avgCost "" --sell 900 --maxSize "≤4%" \
//        --conv 3 --why "One-line thesis" --priceFallback 720
//   node add-stock.js --dry-run ...   # preview the batchUpdate payload, write nothing
//
// verdict must be one of FOREVER | COMPOUND | WATCH | AVOID.
//   COMPOUND = quality long-runway compounder, build & hold for years; its Status/Upside
//   use the same watch-logic / %-to-target branches as WATCH, and its sparkline is blue.
// For FOREVER names pass --sell "DON'T SELL" (string). For AVOID names buyBelow/avgCost
// are usually blank and maxSize "0%".
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
import {
  HEADER_ROWS, textFormat, borders, valueFor, buildRowCells,
} from "./lib/dashboard-format.js";

const ROOT = path.dirname(new URL(import.meta.url).pathname);
const CREDENTIALS_PATH = process.env.GDRIVE_CREDENTIALS_PATH || path.join(ROOT, "credentials.json");
const SPREADSHEET_ID = "1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY";
const SHEET_ID = 1722681272;

// NOTE: data rows 5-13 carry NO explicit background — their visible shade comes from
// the banded range (alternating #ffffff / #f4f4f7). We must NOT stamp a background on
// new rows or they'd override banding and look like a different shade. (Only the owner's
// row 4 outlier has an explicit #e8eaf4 bg.) Likewise wrapStrategy=WRAP is set ONLY on
// columns I (status) and O (why) on the canonical rows; all other columns leave it unset.
// WRAP_COLS, BORDER_INNER, BORDER_OUTER, textFormat, borders, valueFor, buildRowCells
// are all imported from ./lib/dashboard-format.js (E4 de-duplicate).

function parseArgs(argv) {
  const a = {};
  for (let i = 0; i < argv.length; i++) {
    if (argv[i].startsWith("--")) {
      const k = argv[i].slice(2);
      if (k === "dry-run") { a.dryRun = true; continue; }
      a[k] = argv[i + 1];
      i++;
    }
  }
  return a;
}

async function getSheets() {
  const c = JSON.parse(await fs.readFile(CREDENTIALS_PATH, "utf8"));
  const auth = new google.auth.OAuth2(c.client_id, c.client_secret);
  auth.setCredentials({ refresh_token: c.refresh_token });
  return google.sheets({ version: "v4", auth });
}

// textFormat, borders, valueFor, buildRowCells are all imported from ./lib/dashboard-format.js

async function main() {
  const a = parseArgs(process.argv.slice(2));
  const required = ["rank", "ticker", "symbol", "company", "verdict", "sell", "maxSize", "conv", "why", "priceFallback"];
  for (const k of required) {
    if (a[k] === undefined) throw new Error(`Missing --${k}`);
  }
  if (!["FOREVER", "COMPOUND", "WATCH", "AVOID"].includes(a.verdict)) throw new Error("verdict must be FOREVER|COMPOUND|WATCH|AVOID");

  const rank = Number(a.rank);
  const sheetRow = HEADER_ROWS + rank; // rank 11 -> row 14
  const p = {
    rank, ticker: a.ticker, symbol: a.symbol, company: a.company, verdict: a.verdict,
    buyBelow: a.buyBelow, avgCost: a.avgCost, sell: a.sell, maxSize: a.maxSize,
    conv: a.conv, why: a.why, priceFallback: a.priceFallback, row: sheetRow,
  };

  const rowCells = buildRowCells(p);
  const rowHeightRequest = {
    updateDimensionProperties: {
      range: { sheetId: SHEET_ID, dimension: "ROWS", startIndex: sheetRow - 1, endIndex: sheetRow },
      properties: { pixelSize: 42 },
      fields: "pixelSize",
    },
  };
  const cellRequest = {
    updateCells: {
      rows: [{ values: rowCells }],
      fields: "userEnteredValue,userEnteredFormat(numberFormat,horizontalAlignment,verticalAlignment,wrapStrategy,textFormat,borders)",
      start: { sheetId: SHEET_ID, rowIndex: sheetRow - 1, columnIndex: 0 },
    },
  };
  const requests = [cellRequest, rowHeightRequest];

  if (a.dryRun) {
    console.log(JSON.stringify({ requests }, null, 2));
    console.log(`\n[dry-run] would write rank ${rank} -> sheet row ${sheetRow}`);
    return;
  }

  const sheets = await getSheets();
  const res = await sheets.spreadsheets.batchUpdate({
    spreadsheetId: SPREADSHEET_ID,
    requestBody: { requests },
  });
  console.log(`Added ${p.ticker} (rank ${rank}) at sheet row ${sheetRow}. Replies=${(res.data.replies || []).length}`);
}

main().catch((e) => { console.error(e); process.exit(1); });
