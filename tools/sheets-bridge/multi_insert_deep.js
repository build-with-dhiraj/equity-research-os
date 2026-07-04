// Multi-insert into Buffett-Munger Deep Ranking (gid 508986127), 23 cols A..W.
// Re-stamps col A rank for shifted rows, adds the new rows (C&W prose, 22 vals B..W; rank
// prepended), and writes the whole block in rank order (= the sort, so dashboard view-links
// resolve: row = rank+1). Values only (USER_ENTERED) preserves formatting.
// Col I (verdict/tier) for existing rows is unchanged (carried byte-for-byte; no grade changes).
//
// PW-10 (E1/E2): the companion ORDER is read from the CANONICAL, tag-named order file
//   extracted/portfolio/comp_order_<tag>.json
// via COMP_ORDER_FILE (set by 82_rerank_guard.js _live_publish) or a positional arg — NOT the
// mutable /tmp/order31_comp.json. A stale/left-over /tmp order file (from an earlier or aborted
// run) could otherwise silently re-order this tab against a DIFFERENT order than the dashboard.
// The legacy /tmp path is kept ONLY as a last-resort fallback for ad-hoc manual runs.
//   node multi_insert_deep.js [orderFile] [newRowsFile] [--dry-run]
//   COMP_ORDER_FILE=/abs/comp_order_<tag>.json DEEP_ROWS_FILE=/abs/deep_new_<tag>.json node multi_insert_deep.js
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
const ROOT = path.dirname(new URL(import.meta.url).pathname); // bridge root (self-relative); credentials.json sits beside this file
const SS = "1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY";
const SHEET = "Buffett-Munger Deep Ranking";
const DRY = process.argv.includes("--dry-run");
const c = JSON.parse(await fs.readFile(path.join(ROOT, "credentials.json"), "utf8"));
const auth = new google.auth.OAuth2(c.client_id, c.client_secret);
auth.setCredentials({ refresh_token: c.refresh_token });
const sheets = google.sheets({ version: "v4", auth });

// Resolve the order file: positional arg > COMP_ORDER_FILE env > legacy /tmp fallback.
const nonFlagArgs = process.argv.slice(2).filter((a) => !a.startsWith("--"));
const ORDER_FILE = nonFlagArgs[0] || process.env.COMP_ORDER_FILE || "/tmp/order31_comp.json";
const DEEP_ROWS_FILE = nonFlagArgs[1] || process.env.DEEP_ROWS_FILE || "/tmp/deep31_rows.json";
if (ORDER_FILE === "/tmp/order31_comp.json") {
  console.error("[multi_insert_deep][warn] falling back to legacy /tmp/order31_comp.json — " +
    "prefer COMP_ORDER_FILE=extracted/portfolio/comp_order_<tag>.json (the canonical order).");
}
console.log(`order file: ${ORDER_FILE}`);
const order = JSON.parse(await fs.readFile(ORDER_FILE, "utf8"));
const newRows = JSON.parse(await fs.readFile(DEEP_ROWS_FILE, "utf8")); // {TICKER:[22 vals B..W]}

const cur = await sheets.spreadsheets.values.get({ spreadsheetId: SS, range: `'${SHEET}'!A2:W600`, valueRenderOption: "UNFORMATTED_VALUE" });
const rows = (cur.data.values || []).filter(r => r.length && /^\d+$/.test(String(r[0]))).map(r => { const x = r.slice(); while (x.length < 23) x.push(""); return x; });
const byTicker = {};
for (const r of rows) byTicker[r[1]] = r;
console.log(`read ${rows.length} existing deep rows`);

const out = [];
for (const o of order) {
  if (o.is_new) {
    const v = newRows[o.ticker];
    if (!v) throw new Error(`no deep row for new ${o.ticker}`);
    out.push([o.rank, ...v]); // 1 + 22 = 23
  } else {
    const src = byTicker[o.ticker];
    if (!src) throw new Error(`missing deep row for ${o.ticker}`);
    const copy = src.slice(); copy[0] = o.rank;
    out.push(copy);
  }
}
out.forEach((r, i) => { if (r.length !== 23) throw new Error(`row ${i} (${r[1]}) has ${r.length} cols`); });
const ranks = out.map(r => Number(r[0]));
if (!ranks.every((v, i) => v === i + 1)) throw new Error("ranks not contiguous");
console.log(`assembled ${out.length} rows, contiguous 1..${ranks[ranks.length - 1]}`);
console.log("new positions:", out.filter(r => order.find(o => o.is_new && o.ticker === r[1])).map(r => `${r[0]}:${r[1]}`).join(" "));

if (DRY) { console.log("[dry-run] no write"); process.exit(0); }
const res = await sheets.spreadsheets.values.update({
  spreadsheetId: SS, range: `'${SHEET}'!A2:W${1 + out.length}`,
  valueInputOption: "USER_ENTERED", requestBody: { values: out },
});
console.log(`updated ${res.data.updatedRange} (${res.data.updatedCells} cells)`);
