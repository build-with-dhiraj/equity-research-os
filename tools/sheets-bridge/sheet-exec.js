// Generic Stage-5 sheet publisher. Reads a JSON ops file and executes against Sheets API.
// Usage: node sheet-exec.js /tmp/ops.json
// ops.json: { spreadsheetId, ops: [ {type, ...}, ... ] }
//   expandRows  {sheetId, rowCount}
//   updateValues{range, values, valueInputOption?="USER_ENTERED"}
//   clearValues {range}
//   sortRange   {sheetId, startRow, endRow, startCol, endCol, sortCol, order?="ASCENDING"}
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
const ROOT = path.dirname(new URL(import.meta.url).pathname);
const c = JSON.parse(await fs.readFile(path.join(ROOT, "credentials.json"), "utf8"));
const auth = new google.auth.OAuth2(c.client_id, c.client_secret);
auth.setCredentials({ refresh_token: c.refresh_token });
const sheets = google.sheets({ version: "v4", auth });
const spec = JSON.parse(await fs.readFile(process.argv[2], "utf8"));
const SS = spec.spreadsheetId;
for (const op of spec.ops) {
  if (op.type === "expandRows") {
    await sheets.spreadsheets.batchUpdate({ spreadsheetId: SS, requestBody: { requests: [
      { updateSheetProperties: { properties: { sheetId: op.sheetId, gridProperties: { rowCount: op.rowCount } }, fields: "gridProperties.rowCount" } },
    ] } });
    console.log(`expandRows sheet ${op.sheetId} -> ${op.rowCount}`);
  } else if (op.type === "clearValues") {
    await sheets.spreadsheets.values.clear({ spreadsheetId: SS, range: op.range });
    console.log(`clear ${op.range}`);
  } else if (op.type === "updateValues") {
    const r = await sheets.spreadsheets.values.update({ spreadsheetId: SS, range: op.range,
      valueInputOption: op.valueInputOption || "USER_ENTERED", requestBody: { values: op.values } });
    console.log(`update ${r.data.updatedRange} (${r.data.updatedCells} cells)`);
  } else if (op.type === "sortRange") {
    await sheets.spreadsheets.batchUpdate({ spreadsheetId: SS, requestBody: { requests: [
      { sortRange: { range: { sheetId: op.sheetId, startRowIndex: op.startRow, endRowIndex: op.endRow, startColumnIndex: op.startCol, endColumnIndex: op.endCol },
        sortSpecs: [{ dimensionIndex: op.sortCol, sortOrder: op.order || "ASCENDING" }] } },
    ] } });
    console.log(`sortRange sheet ${op.sheetId} rows ${op.startRow}-${op.endRow} by col ${op.sortCol}`);
  } else { throw new Error("unknown op " + op.type); }
}
console.log("DONE");
