// One-off introspection: dump full format spec for the Action Dashboard tab.
// Reuses the saved MCP credentials (authorized_user refresh token).
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";

const ROOT = path.dirname(new URL(import.meta.url).pathname);
const CREDENTIALS_PATH = process.env.GDRIVE_CREDENTIALS_PATH || path.join(ROOT, "credentials.json");

const SPREADSHEET_ID = "1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY";
const SHEET_ID = 1722681272;
const OUT_PATH = process.argv[2] || "/Users/Dhiraj/dev/invest/dashboards/action-dashboard-style.json";

async function getSheets() {
  const raw = await fs.readFile(CREDENTIALS_PATH, "utf8");
  const c = JSON.parse(raw);
  const auth = new google.auth.OAuth2(c.client_id, c.client_secret);
  auth.setCredentials({ refresh_token: c.refresh_token });
  return google.sheets({ version: "v4", auth });
}

async function main() {
  const sheets = await getSheets();
  // Pull grid data for rows 1..14 (banner, spacer, header, 10 data rows, +1 buffer) cols A..P.
  const res = await sheets.spreadsheets.get({
    spreadsheetId: SPREADSHEET_ID,
    ranges: ["'🎯 Action Dashboard'!A1:P14"],
    includeGridData: true,
    fields: [
      "spreadsheetId",
      "properties.title",
      "sheets.properties(sheetId,title,index,gridProperties,tabColor)",
      "sheets.merges",
      "sheets.conditionalFormats",
      "sheets.bandedRanges",
      "sheets.basicFilter",
      "sheets.protectedRanges",
      "sheets.data.startRow",
      "sheets.data.startColumn",
      "sheets.data.rowMetadata.pixelSize",
      "sheets.data.columnMetadata.pixelSize",
      "sheets.data.rowData.values.userEnteredValue",
      "sheets.data.rowData.values.formattedValue",
      "sheets.data.rowData.values.effectiveValue",
      "sheets.data.rowData.values.userEnteredFormat",
      "sheets.data.rowData.values.effectiveFormat",
    ].join(","),
  });

  const sheet = (res.data.sheets || []).find(
    (s) => s.properties && s.properties.sheetId === SHEET_ID,
  );
  if (!sheet) throw new Error(`Sheet ${SHEET_ID} not found`);

  const dump = {
    capturedAt: new Date().toISOString(),
    spreadsheetId: res.data.spreadsheetId,
    spreadsheetTitle: res.data.properties && res.data.properties.title,
    sheetProperties: sheet.properties,
    merges: sheet.merges || [],
    conditionalFormats: sheet.conditionalFormats || [],
    bandedRanges: sheet.bandedRanges || [],
    basicFilter: sheet.basicFilter || null,
    protectedRanges: sheet.protectedRanges || [],
    grid: sheet.data && sheet.data[0],
  };

  await fs.mkdir(path.dirname(OUT_PATH), { recursive: true });
  await fs.writeFile(OUT_PATH, JSON.stringify(dump, null, 2));
  console.log(`Wrote ${OUT_PATH}`);

  // Console summary so we can read key facts without opening the big JSON.
  const cols = sheet.data[0].columnMetadata || [];
  const rows = sheet.data[0].rowMetadata || [];
  console.log("FROZEN:", JSON.stringify(sheet.properties.gridProperties));
  console.log("COLUMN_WIDTHS(A..P):", cols.map((c) => c.pixelSize).join(","));
  console.log("ROW_HEIGHTS(1..14):", rows.map((r) => r.pixelSize).join(","));
  console.log("MERGES:", JSON.stringify(sheet.merges || []));
  console.log("BANDED#:", (sheet.bandedRanges || []).length);
  console.log("CONDFMT#:", (sheet.conditionalFormats || []).length);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
