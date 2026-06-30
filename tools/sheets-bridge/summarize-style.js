// Read the captured style JSON and print a compact, human-readable summary.
import { promises as fs } from "node:fs";

const SRC = "/Users/Dhiraj/dev/invest/dashboards/action-dashboard-style.json";
const COL = "ABCDEFGHIJKLMNOP".split("");

function hex(c) {
  if (!c) return null;
  const r = Math.round((c.red || 0) * 255);
  const g = Math.round((c.green || 0) * 255);
  const b = Math.round((c.blue || 0) * 255);
  return "#" + [r, g, b].map((x) => x.toString(16).padStart(2, "0")).join("");
}

function fmtSummary(f) {
  if (!f) return "(none)";
  const parts = [];
  if (f.numberFormat) parts.push(`nf=${f.numberFormat.type}:${f.numberFormat.pattern || ""}`);
  if (f.horizontalAlignment) parts.push(`h=${f.horizontalAlignment}`);
  if (f.verticalAlignment) parts.push(`v=${f.verticalAlignment}`);
  if (f.wrapStrategy) parts.push(`wrap=${f.wrapStrategy}`);
  if (f.backgroundColor) parts.push(`bg=${hex(f.backgroundColor)}`);
  if (f.textFormat) {
    const tf = f.textFormat;
    const t = [];
    if (tf.fontFamily) t.push(tf.fontFamily);
    if (tf.fontSize) t.push(tf.fontSize + "pt");
    if (tf.bold) t.push("bold");
    if (tf.italic) t.push("italic");
    if (tf.foregroundColor) t.push("fg=" + hex(tf.foregroundColor));
    parts.push("txt[" + t.join(" ") + "]");
  }
  return parts.join(" ");
}

const data = JSON.parse(await fs.readFile(SRC, "utf8"));
const rowData = data.grid.rowData || [];

function cell(r, c) {
  const row = rowData[r];
  if (!row || !row.values) return null;
  return row.values[c] || null;
}

console.log("=== FROZEN / GRID ===");
console.log(JSON.stringify(data.sheetProperties.gridProperties));

console.log("\n=== MERGES ===");
for (const m of data.merges) {
  console.log(`  rows ${m.startRowIndex}-${m.endRowIndex} cols ${m.startColumnIndex}-${m.endColumnIndex}`);
}

console.log("\n=== COLUMN WIDTHS ===");
const cw = data.grid.columnMetadata || [];
COL.forEach((c, i) => console.log(`  ${c}: ${cw[i] && cw[i].pixelSize}px`));

console.log("\n=== ROW HEIGHTS (sheet rows 1..) ===");
const rh = data.grid.rowMetadata || [];
rh.forEach((r, i) => console.log(`  row ${i + 1}: ${r.pixelSize}px`));

console.log("\n=== BANNER (row1, A1) userEnteredFormat ===");
console.log("  " + fmtSummary((cell(0, 0) || {}).userEnteredFormat));
console.log("  value: " + ((cell(0, 0) || {}).formattedValue || ""));

console.log("\n=== SPACER (row2 A2) ===");
console.log("  " + fmtSummary((cell(1, 0) || {}).userEnteredFormat));

console.log("\n=== HEADER ROW (row3) per-column userEnteredFormat ===");
for (let c = 0; c < 16; c++) {
  const cl = cell(2, c) || {};
  console.log(`  ${COL[c]}3 "${cl.formattedValue || ""}": ${fmtSummary(cl.userEnteredFormat)}`);
}

console.log("\n=== DATA ROW 4 (first data row) per-column userEnteredFormat ===");
for (let c = 0; c < 16; c++) {
  const cl = cell(3, c) || {};
  const uev = cl.userEnteredValue || {};
  const val = uev.formulaValue || uev.stringValue || (uev.numberValue !== undefined ? uev.numberValue : "");
  console.log(`  ${COL[c]}4 [${String(val).slice(0, 40)}]: ${fmtSummary(cl.userEnteredFormat)}`);
}

console.log("\n=== DATA ROW 5 (sanity, second data row) number formats E-H + L color ===");
for (const c of [4, 5, 6, 7, 11]) {
  const cl = cell(4, c) || {};
  console.log(`  ${COL[c]}5: ${fmtSummary(cl.userEnteredFormat)}`);
}

console.log("\n=== BANDED RANGES ===");
for (const b of data.bandedRanges) {
  const r = b.range;
  console.log(`  id=${b.bandedRangeId} rows ${r.startRowIndex}-${r.endRowIndex} cols ${r.startColumnIndex}-${r.endColumnIndex}`);
  const rp = b.rowProperties || {};
  console.log(`    header=${hex(rp.headerColor)} first=${hex(rp.firstBandColor)} second=${hex(rp.secondBandColor)} footer=${hex(rp.footerColor)}`);
}

console.log("\n=== CONDITIONAL FORMATS ===");
data.conditionalFormats.forEach((cf, i) => {
  const rngs = (cf.ranges || []).map((r) => `rows ${r.startRowIndex}-${r.endRowIndex} cols ${r.startColumnIndex}-${r.endColumnIndex}`).join("; ");
  const rule = cf.booleanRule;
  if (rule) {
    const cond = rule.condition || {};
    const vals = (cond.values || []).map((v) => v.userEnteredValue).join(",");
    const fmt = rule.format || {};
    console.log(`  [${i}] ${rngs}`);
    console.log(`      cond=${cond.type}(${vals}) -> bg=${hex(fmt.backgroundColor)} ${fmt.textFormat ? "txt=" + (fmt.textFormat.bold ? "bold " : "") + (fmt.textFormat.foregroundColor ? hex(fmt.textFormat.foregroundColor) : "") : ""}`);
  } else if (cf.gradientRule) {
    console.log(`  [${i}] ${rngs} GRADIENT`);
  }
});

console.log("\n=== BORDERS (row4 sample, per col) ===");
for (let c = 0; c < 16; c++) {
  const cl = cell(3, c) || {};
  const b = (cl.userEnteredFormat || {}).borders;
  if (b) {
    const d = ["top", "bottom", "left", "right"].filter((k) => b[k]).map((k) => `${k}:${b[k].style}/${hex(b[k].color)}`).join(" ");
    console.log(`  ${COL[c]}4: ${d}`);
  }
}
