// Fully clear a single row's values AND formatting (back to default) on the dashboard.
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
const ROOT = path.dirname(new URL(import.meta.url).pathname);
const c = JSON.parse(await fs.readFile(path.join(ROOT, "credentials.json"), "utf8"));
const auth = new google.auth.OAuth2(c.client_id, c.client_secret);
auth.setCredentials({ refresh_token: c.refresh_token });
const sheets = google.sheets({ version: "v4", auth });
const SS = "1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY";
const SHEET_ID = 1722681272;
const sheetRow = Number(process.argv[2]);
if (!sheetRow) throw new Error("usage: node clear-row.js <sheetRow>");
const res = await sheets.spreadsheets.batchUpdate({
  spreadsheetId: SS,
  requestBody: {
    requests: [
      {
        // updateCells with empty rows + all-fields '*' resets values and userEnteredFormat to default.
        updateCells: {
          range: { sheetId: SHEET_ID, startRowIndex: sheetRow - 1, endRowIndex: sheetRow, startColumnIndex: 0, endColumnIndex: 16 },
          fields: "*",
        },
      },
    ],
  },
});
console.log(`Cleared row ${sheetRow} (values+format). Replies=${(res.data.replies || []).length}`);
