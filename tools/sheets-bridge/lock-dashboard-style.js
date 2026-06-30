// Lock the Action Dashboard styling so future rows auto-inherit colors + banding.
//
// What it does (idempotent):
//   1. Extends the banded range (id 801702171) to end at BUFFER_END_ROW.
//   2. Re-creates the 9 conditional-format rules with ranges extended to BUFFER_END_ROW,
//      preserving the exact colors/conditions captured in action-dashboard-style.json.
//
// It does NOT touch values, formulas, the title merge, header, or the per-cell
// number formats of rows 4-13. Banding + conditional rules are layered on top, so
// the visible look of the current 10 rows is unchanged (their data-block range stays
// rows 4-13 inside the larger 4-BUFFER band; empty rows below simply pick up banding
// and stay un-highlighted until they contain matching text).
//
// Usage:
//   node lock-dashboard-style.js            # apply
//   node lock-dashboard-style.js --dry-run  # print the batchUpdate payload only
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";

const ROOT = path.dirname(new URL(import.meta.url).pathname);
const CREDENTIALS_PATH = process.env.GDRIVE_CREDENTIALS_PATH || path.join(ROOT, "credentials.json");
const STYLE_JSON = "/Users/Dhiraj/dev/invest/dashboards/action-dashboard-style.json";

const SPREADSHEET_ID = "1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY";
const SHEET_ID = 1722681272;

// Data block starts at sheet row 4 (0-indexed 3). Extend the auto-styling buffer well
// beyond the current 124-row extent so future adds inherit banding + conditional rules.
// E1: was 75 (sized for ~75 rows); raised to 253 (HEADER_ROWS=3 + DATA_MAX_ROWS=250).
const DATA_START_INDEX = 3; // sheet row 4 (0-indexed)
const BUFFER_END_INDEX = 253; // exclusive → covers through sheet row 253 (≥ 250 data rows)

const DRY = process.argv.includes("--dry-run");

async function getSheets() {
  const c = JSON.parse(await fs.readFile(CREDENTIALS_PATH, "utf8"));
  const auth = new google.auth.OAuth2(c.client_id, c.client_secret);
  auth.setCredentials({ refresh_token: c.refresh_token });
  return google.sheets({ version: "v4", auth });
}

async function main() {
  const sheets = await getSheets();
  const style = JSON.parse(await fs.readFile(STYLE_JSON, "utf8"));

  // --- Read current sheet state fresh (grid row count + live conditional formats) ---
  const cur = await sheets.spreadsheets.get({
    spreadsheetId: SPREADSHEET_ID,
    fields:
      "sheets.properties(sheetId,gridProperties),sheets.conditionalFormats,sheets.bandedRanges",
  });
  const sheet = cur.data.sheets.find((s) => s.properties.sheetId === SHEET_ID);
  if (!sheet) throw new Error("sheet not found");

  const currentRowCount = sheet.properties.gridProperties.rowCount || 0;
  const liveCFs = sheet.conditionalFormats || [];
  const liveBands = sheet.bandedRanges || [];

  const requests = [];

  // 0. Ensure the grid has at least BUFFER_END_INDEX rows so banding/CF ranges are valid.
  if (currentRowCount < BUFFER_END_INDEX) {
    requests.push({
      appendDimension: { sheetId: SHEET_ID, dimension: "ROWS", length: BUFFER_END_INDEX - currentRowCount },
    });
  }

  // 1. Extend banded range. Take captured band props, extend its range end row.
  const band = (style.bandedRanges || [])[0];
  if (band) {
    const liveBand = liveBands.find((b) => b.bandedRangeId === band.bandedRangeId) || band;
    requests.push({
      updateBanding: {
        bandedRange: {
          bandedRangeId: band.bandedRangeId,
          range: {
            sheetId: SHEET_ID,
            startRowIndex: band.range.startRowIndex, // keep original start (row 4, index 3)
            endRowIndex: BUFFER_END_INDEX,
            startColumnIndex: band.range.startColumnIndex,
            endColumnIndex: band.range.endColumnIndex,
          },
          rowProperties: liveBand.rowProperties || band.rowProperties,
        },
        fields: "range,rowProperties",
      },
    });
  }

  // 2. Conditional formats: delete all existing (high index -> low), then re-add
  //    the captured 9 rules with ranges extended to BUFFER_END_INDEX.
  for (let i = liveCFs.length - 1; i >= 0; i--) {
    requests.push({ deleteConditionalFormatRule: { sheetId: SHEET_ID, index: i } });
  }

  const capturedCFs = style.conditionalFormats || [];
  capturedCFs.forEach((cf, idx) => {
    const rule = JSON.parse(JSON.stringify(cf)); // deep clone
    rule.ranges = (rule.ranges || []).map((r) => ({
      sheetId: SHEET_ID,
      startRowIndex: DATA_START_INDEX, // start at data row 4 (index 3); header excluded
      endRowIndex: BUFFER_END_INDEX,
      startColumnIndex: r.startColumnIndex,
      endColumnIndex: r.endColumnIndex,
    }));
    requests.push({ addConditionalFormatRule: { rule, index: idx } });
  });

  if (DRY) {
    console.log(JSON.stringify({ requests }, null, 2));
    console.log(`\n[dry-run] ${requests.length} requests. currentRowCount=${currentRowCount}, liveCFs=${liveCFs.length}`);
    return;
  }

  const res = await sheets.spreadsheets.batchUpdate({
    spreadsheetId: SPREADSHEET_ID,
    requestBody: { requests },
  });
  console.log(`Applied ${requests.length} requests. Replies=${(res.data.replies || []).length}`);
  console.log(`Banding + ${capturedCFs.length} conditional rules now cover sheet rows 4..${BUFFER_END_INDEX}.`);
}

main().catch((e) => { console.error(e); process.exit(1); });
