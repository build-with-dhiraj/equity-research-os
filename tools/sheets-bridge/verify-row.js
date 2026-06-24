import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
const ROOT = path.dirname(new URL(import.meta.url).pathname);
const c = JSON.parse(await fs.readFile(path.join(ROOT, "credentials.json"), "utf8"));
const auth = new google.auth.OAuth2(c.client_id, c.client_secret);
auth.setCredentials({ refresh_token: c.refresh_token });
const sheets = google.sheets({ version: "v4", auth });
const COL = "ABCDEFGHIJKLMNOP".split("");
const SS = "1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY";
const TAB = "🎯 Action Dashboard";
const refRow = Number(process.argv[2] || 5);
const newRow = Number(process.argv[3] || 14);
const r = await sheets.spreadsheets.get({
  spreadsheetId: SS,
  ranges: [`'${TAB}'!A${refRow}:P${refRow}`, `'${TAB}'!A${newRow}:P${newRow}`],
  includeGridData: true,
  fields: "sheets.data.rowData.values(userEnteredFormat,effectiveFormat,userEnteredValue,formattedValue)",
});
const hex = (cc) => cc ? "#" + [cc.red, cc.green, cc.blue].map((x) => Math.round((x || 0) * 255).toString(16).padStart(2, "0")).join("") : null;
function sig(cell) {
  const f = (cell && cell.userEnteredFormat) || {};
  const tf = f.textFormat || {};
  return [
    f.numberFormat ? f.numberFormat.pattern : "-",
    f.horizontalAlignment, f.verticalAlignment, f.wrapStrategy,
    hex(f.backgroundColor), (tf.fontSize || "-") + (tf.bold ? "B" : "."),
    f.borders ? [f.borders.left, f.borders.right].map((b) => hex(b && b.color)).join("/") : "noborder",
  ].join("|");
}
const data = r.data.sheets[0].data;
const a0 = data[0].rowData[0].values, b0 = data[1].rowData[0].values;
let allMatch = true;
for (let i = 0; i < 16; i++) {
  const a = sig(a0[i]), b = sig(b0[i]);
  const m = a === b;
  if (!m) allMatch = false;
  console.log(`${COL[i]}: ${m ? "MATCH" : "DIFF"}` + (m ? "" : `\n    ref: ${a}\n    new: ${b}`));
}
console.log(`\nALL 16 COLUMNS IDENTICAL userEnteredFormat: ${allMatch}`);
const eff = (cc) => cc && cc.effectiveFormat ? hex(cc.effectiveFormat.backgroundColor) : null;
console.log(`new row D(verdict) effective bg (WATCH should be #fff1cc): ${eff(b0[3])}`);
console.log(`new row I(status) effective bg: ${eff(b0[8])}  formattedValue: ${b0[8].formattedValue}`);
console.log(`new row G(live) formattedValue: ${b0[6].formattedValue}  J: ${b0[9].formattedValue}  K: ${b0[10].formattedValue}`);
console.log(`new row E formattedValue: ${b0[4].formattedValue}  H: ${b0[7].formattedValue}  P: ${b0[15].formattedValue}`);
