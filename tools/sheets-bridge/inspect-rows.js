// Inspect per-column bold/fontSize across data rows 4..13 to find the canonical pattern,
// plus full L-column sparkline formulas to confirm blue/grey colors by verdict.
import { promises as fs } from "node:fs";
const data = JSON.parse(await fs.readFile("/Users/Dhiraj/dev/invest/dashboards/action-dashboard-style.json", "utf8"));
const COL = "ABCDEFGHIJKLMNOP".split("");
const rowData = data.grid.rowData;
function cell(r, c) { const row = rowData[r]; return row && row.values ? row.values[c] : null; }

console.log("Per-column (bold|size) for data rows 4..13 (sheet rows):");
const header = "row " + COL.join("    ");
console.log(header);
for (let r = 3; r <= 12; r++) {
  const out = [];
  for (let c = 0; c < 16; c++) {
    const cl = cell(r, c) || {};
    const tf = (cl.userEnteredFormat || {}).textFormat || {};
    out.push((tf.bold ? "B" : ".") + (tf.fontSize || "-"));
  }
  console.log(`${r + 1}: ` + out.join(" "));
}

console.log("\nL column (1-yr trend) formulas by row + verdict:");
for (let r = 3; r <= 12; r++) {
  const d = ((cell(r, 3) || {}).userEnteredValue || {}).stringValue || "";
  const l = ((cell(r, 11) || {}).userEnteredValue || {}).formulaValue || "";
  const colorMatch = l.match(/"color","(#[0-9a-fA-F]+)"/);
  console.log(`  row${r + 1} verdict=${d} -> color=${colorMatch ? colorMatch[1] : "?"}`);
}

console.log("\nH column (Sell) values by row:");
for (let r = 3; r <= 12; r++) {
  const uev = (cell(r, 7) || {}).userEnteredValue || {};
  const v = uev.stringValue !== undefined ? `"${uev.stringValue}"` : uev.numberValue;
  console.log(`  row${r + 1}: ${v}`);
}

console.log("\nFull formulas from row 5 (CAMS or 2nd row) for I/J/K/P templates:");
for (const c of [6, 8, 9, 10, 15]) {
  const f = ((cell(4, c) || {}).userEnteredValue || {}).formulaValue || "(not formula)";
  console.log(`  ${COL[c]}5: ${f}`);
}
console.log("\nFull L5 sparkline:");
console.log("  " + (((cell(4, 11) || {}).userEnteredValue || {}).formulaValue || ""));
