// Hyperlink Substack-sourced stock names (col B) to their article + color by author.
// Reads /tmp/link_spec.json. Adds a legend below the table. New (non-Substack) rows untouched (plain black).
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
import { DATA_MAX_ROWS } from "./lib/dashboard-format.js";

const ROOT = path.dirname(new URL(import.meta.url).pathname);
const SS = "1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY";
const SHEET_ID = 1722681272; // Action Dashboard
const c = JSON.parse(await fs.readFile(path.join(ROOT, "credentials.json"), "utf8"));
const auth = new google.auth.OAuth2(c.client_id, c.client_secret);
auth.setCredentials({ refresh_token: c.refresh_token });
const sheets = google.sheets({ version: "v4", auth });
const { spec, colors } = JSON.parse(await fs.readFile("/tmp/link_spec.json", "utf8"));
const rgb = (a) => ({ red: a[0], green: a[1], blue: a[2] });

// E1: compute legend position dynamically — land 2 rows below the last data row.
// spec[].row uses 1-based sheet row numbers, but those only cover Substack-linked
// rows, which may NOT be the bottom of the data block (the dashboard has many
// non-Substack rows below the last linked one). Using max(spec.row) would drop the
// legend INSIDE the data and overwrite real stocks. So prefer an explicit
// LEGEND_AFTER_ROW (the TRUE last data row, 1-based) when provided.
// Fall back to max(spec.row), then DATA_MAX_ROWS + 3 (header offset) if spec is empty.
const legendAfterEnv = Number(process.env.LEGEND_AFTER_ROW);
const lastDataRow = Number.isFinite(legendAfterEnv) && legendAfterEnv > 0
  ? legendAfterEnv
  : spec.length > 0
    ? Math.max(...spec.map((s) => s.row))
    : DATA_MAX_ROWS + 3;
// E1: was hardcoded at rowIndex 71 (sheet row 72), which is now INSIDE the 124-row data block.
const legendLabelIndex = lastDataRow + 1; // 0-indexed: lastDataRow is 1-based, so +1 = skip 1 blank row
const legendTagsIndex = legendLabelIndex + 1;

const requests = [];
for (const s of spec) {
  const r = s.row - 1; // 0-indexed
  const link = s.url.replace(/"/g, '%22');
  requests.push({
    updateCells: {
      rows: [{ values: [{
        userEnteredValue: { formulaValue: `=HYPERLINK("${link}","${s.ticker}")` },
        userEnteredFormat: { textFormat: { fontSize: 9, bold: false, underline: true, foregroundColor: rgb(s.color) } },
      }] }],
      fields: "userEnteredValue,userEnteredFormat.textFormat",
      start: { sheetId: SHEET_ID, rowIndex: r, columnIndex: 1 }, // col B
    },
  });
}
// Legend below the table — row indexes are dynamic (E1 fix)
const legendLabel = "Stock name underlined + colored = Substack pick (click → article) · color = author · plain black = newly added (not Substack)";
requests.push({
  updateCells: {
    rows: [{ values: [{ userEnteredValue: { stringValue: legendLabel },
      userEnteredFormat: { textFormat: { fontSize: 9, italic: true, foregroundColor: { red: 0.4, green: 0.4, blue: 0.4 } } } }] }],
    fields: "userEnteredValue,userEnteredFormat.textFormat",
    start: { sheetId: SHEET_ID, rowIndex: legendLabelIndex, columnIndex: 1 },
  },
});
// Legend tags: document EVERY author that has links, each in their own color.
// Built from the `colors` dict (display-name -> rgb) passed in /tmp/link_spec.json.
// Ordered by descending prominence (link count) so the busiest authors read first.
// 15 authors won't fit on one row without spilling past column S, so we lay them
// across TWO rows (~8 + ~7) starting at column B, then append the no-link marker.
const LEGEND_ORDER = [
  "Sajal Kapoor",
  "Karan Shah",
  "Vaibhav Tambade",
  "The Megatrend Investor",
  "Uday Chandak",
  "Gaurav Tambade",
  "Zennivesh",
  "Dhruva",
  "91capital",
  "Margin of Safety",
  "Rohit Tomar",
  "Manthan Rastogi",
  "First Principles",
  "Neel Chhabra",
  "The Loggical Investor",
];
// Only emit a tag if we actually have a color for that author (guards against typos).
const authorTags = LEGEND_ORDER
  .filter((name) => Array.isArray(colors[name]))
  .map((name) => [name, colors[name]]);
const marker = ["● newly added (no link)", [0, 0, 0]];
// Split authors across two rows; keep each row well under column S.
const PER_ROW = Math.ceil(authorTags.length / 2); // e.g. 15 -> 8 on row 1, 7 on row 2
const row1Tags = authorTags.slice(0, PER_ROW);
const row2Tags = [...authorTags.slice(PER_ROW), marker]; // marker rides at the end of row 2
const toValues = (tags) => tags.map(([name, col]) => ({
  userEnteredValue: { stringValue: name },
  userEnteredFormat: { textFormat: { fontSize: 9, bold: true, foregroundColor: rgb(col) } },
}));
const legendTagsIndex2 = legendTagsIndex + 1;
// Guard: the data block is rows <= lastDataRow (1-based). Legend rows must all sit below it.
if (legendLabelIndex < lastDataRow || legendTagsIndex < lastDataRow || legendTagsIndex2 < lastDataRow) {
  throw new Error(`Legend would land inside the data block (lastDataRow=${lastDataRow}). Aborting to protect data.`);
}
requests.push({
  updateCells: {
    rows: [{ values: toValues(row1Tags) }],
    fields: "userEnteredValue,userEnteredFormat.textFormat",
    start: { sheetId: SHEET_ID, rowIndex: legendTagsIndex, columnIndex: 1 },
  },
});
requests.push({
  updateCells: {
    rows: [{ values: toValues(row2Tags) }],
    fields: "userEnteredValue,userEnteredFormat.textFormat",
    start: { sheetId: SHEET_ID, rowIndex: legendTagsIndex2, columnIndex: 1 },
  },
});
console.log(`Legend: label@row ${legendLabelIndex + 1}, tags@rows ${legendTagsIndex + 1}-${legendTagsIndex2 + 1} ` +
  `(${authorTags.length} authors: ${row1Tags.length}+${row2Tags.length - 1}+marker; last data row = ${lastDataRow}).`);
const res = await sheets.spreadsheets.batchUpdate({ spreadsheetId: SS, requestBody: { requests } });
console.log(`linked+colored ${spec.length} stock names + legend. replies=${(res.data.replies || []).length}`);
