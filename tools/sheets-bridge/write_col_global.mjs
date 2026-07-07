// write_col_global.mjs — sanctioned SINGLE-COLUMN writer for the 🌍 Global & Passive Base tab (PW-15).
//
// The ETF/REIT/InvIT sleeve had ZERO automation and no sanctioned writer. This is that writer,
// built to the SAME safety discipline as write_col_n.mjs / write_col_l.mjs (single-column assert,
// dry-run default, format-preserving fields) — with ONE inverted guard that is the whole point:
//
//   *** GID-GUARD: this writer REFUSES to touch the LOCKED 🎯 Action Dashboard gid (1722681272). ***
//
// write_col_l.mjs is PINNED TO the dashboard; this writer is PINNED AWAY FROM it. Any payload whose
// targetGid is the dashboard gid throws BEFORE any network call. It writes exactly ONE column
// (a single 0-based colIndex) on ONE non-dashboard tab, one row per request, value-only.
//
// CONTRACT
//   node write_col_global.mjs <payload.json> --dry-run        # backup + asserts, NO write (DEFAULT posture)
//   PUBLISH_SHEET=1 node write_col_global.mjs <payload.json>   # LIVE write (arming flag; GLOBAL_TAB_WRITE=1 alias)
//   node write_col_global.mjs --self-test                     # mock asserts only, NO network, NO creds
//
//   NOTE (PW-15): this ticket ships DRY-RUN ONLY. The live path exists + is arming-gated but is not
//   exercised here. Dry-run needs no flag and never writes.
//
//   payload.json: { spreadsheetId, targetGid, tabTitle, colIndex, rows:[{rowIndex, value}], backupDir }
//     targetGid : the 🌍 tab gid — MUST NOT be the locked dashboard gid (hard-guarded).
//     colIndex  : the single 0-based column this run may write (e.g. the as-of freshness column).
//     rows      : [{rowIndex (0-based grid row), value (string)}] — one column only.
//
// SAFETY LAYERS (mirror write_col_l.mjs, adapted for a non-locked tab)
//   (1) GID-GUARD           — targetGid === LOCKED_DASHBOARD_GID ⇒ FATAL, before anything else.
//   (2) SINGLE-COLUMN ASSERT — every request is [colIndex, colIndex+1], exactly one row,
//                              sheetId === targetGid; re-asserted immediately before batchUpdate.
//   (3) BACKUP FIRST         — the target column is dumped to backupDir before any write.
//   (4) FORMAT PRESERVATION  — fields:"userEnteredValue" only; existing cell format untouched.

import { promises as fs } from "node:fs";
import path from "node:path";

const ROOT = path.dirname(new URL(import.meta.url).pathname);
const LOCKED_DASHBOARD_GID = 1722681272; // the 🎯 Action Dashboard — NEVER a target of this writer.

function fail(msg) {
  console.error(`[write_col_global] FATAL: ${msg}`);
  process.exit(1);
}

// (1) GID-GUARD — the load-bearing refusal. Throws if the target is the locked dashboard.
export function assertNotDashboard(targetGid) {
  if (Number(targetGid) === LOCKED_DASHBOARD_GID) {
    throw new Error(
      `GID-GUARD: refusing to write the LOCKED Action Dashboard (gid ${LOCKED_DASHBOARD_GID}). ` +
        `This writer only touches the 🌍 Global & Passive Base tab.`
    );
  }
}

// (2) SINGLE-COLUMN ASSERT — a request may write exactly one column, one row, on the target gid.
export function assertSingleColumn(req, colIndex, targetGid) {
  const r = req && req.updateCells && req.updateCells.range;
  if (!r) throw new Error("assert: not an updateCells request");
  if (r.sheetId !== Number(targetGid)) throw new Error(`assert: request sheetId ${r.sheetId} !== targetGid ${targetGid}`);
  if (r.startColumnIndex !== colIndex || r.endColumnIndex !== colIndex + 1) {
    throw new Error(`assert: request spans cols [${r.startColumnIndex},${r.endColumnIndex}) — only [${colIndex},${colIndex + 1}) allowed`);
  }
  if (r.endRowIndex - r.startRowIndex !== 1) {
    throw new Error(`assert: request spans ${r.endRowIndex - r.startRowIndex} rows — exactly 1 allowed`);
  }
}

// Build the single-column-only requests. Physically can only emit [colIndex, colIndex+1] ranges.
export function buildRequests(targetGid, colIndex, rows) {
  return rows.map(({ rowIndex, value }) => ({
    updateCells: {
      range: {
        sheetId: Number(targetGid),
        startRowIndex: rowIndex,
        endRowIndex: rowIndex + 1,
        startColumnIndex: colIndex,
        endColumnIndex: colIndex + 1,
      },
      rows: [{ values: [{ userEnteredValue: { stringValue: String(value) } }] }],
      fields: "userEnteredValue", // (4) format-preserving: value only, leave format intact
    },
  }));
}

function colLetter(i) {
  let s = "";
  for (let n = i + 1; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(65 + ((n - 1) % 26)) + s;
  return s;
}

async function getSheets() {
  const { google } = await import("googleapis");
  const c = JSON.parse(await fs.readFile(path.join(ROOT, "credentials.json"), "utf8"));
  const auth = new google.auth.OAuth2(c.client_id, c.client_secret);
  auth.setCredentials({ refresh_token: c.refresh_token });
  return google.sheets({ version: "v4", auth });
}

async function dryRunOrWrite(payload, live) {
  const { spreadsheetId, targetGid, tabTitle, colIndex, rows, backupDir } = payload;
  if (colIndex == null || !Array.isArray(rows)) fail("payload needs colIndex + rows[]");

  assertNotDashboard(targetGid); // (1) refuse the locked dashboard — before any network call

  const requests = buildRequests(targetGid, colIndex, rows);
  for (const req of requests) assertSingleColumn(req, colIndex, targetGid); // (2)

  const sheets = await getSheets();
  const letter = colLetter(colIndex);

  // (3) BACKUP FIRST — dump the target column before touching anything.
  const before = await sheets.spreadsheets.values.get({
    spreadsheetId,
    range: `'${tabTitle}'!${letter}1:${letter}2000`,
    valueRenderOption: "FORMULA",
  });
  if (backupDir) {
    await fs.mkdir(backupDir, { recursive: true });
    await fs.writeFile(path.join(backupDir, `col_${letter}_before.json`), JSON.stringify(before.data.values || [], null, 2));
  }

  const plan = rows.map((r) => `  ${letter}${r.rowIndex + 1} = ${JSON.stringify(r.value)}`).join("\n");
  console.log(`[write_col_global] tab="${tabTitle}" gid=${targetGid} col=${letter} rows=${rows.length}`);
  console.log(plan);

  if (!live) {
    console.log("[write_col_global] DRY-RUN — asserts + backup done, NO write.");
    return;
  }

  // re-assert immediately before the network write (defense in depth)
  assertNotDashboard(targetGid);
  for (const req of requests) assertSingleColumn(req, colIndex, targetGid);
  const res = await sheets.spreadsheets.batchUpdate({ spreadsheetId, requestBody: { requests } });
  console.log(`[write_col_global] WROTE ${requests.length} cells. replies=${(res.data.replies || []).length}`);
}

// --self-test — no network, no creds. Proves the two load-bearing asserts.
function selfTest() {
  let passed = 0;
  const NONDASH = 1626172876; // the 🌍 tab
  const COL = 12;

  // gid-guard: dashboard target must throw; non-dashboard must not
  try { assertNotDashboard(LOCKED_DASHBOARD_GID); fail("gid-guard did NOT throw on dashboard gid"); }
  catch { passed++; }
  assertNotDashboard(NONDASH); passed++; // must not throw

  // a valid single-column request passes both asserts
  const good = buildRequests(NONDASH, COL, [{ rowIndex: 1, value: "as of X" }]);
  assertSingleColumn(good[0], COL, NONDASH); passed++;

  // multi-column request must throw
  const twoCol = { updateCells: { range: { sheetId: NONDASH, startRowIndex: 1, endRowIndex: 2, startColumnIndex: COL, endColumnIndex: COL + 2 } } };
  try { assertSingleColumn(twoCol, COL, NONDASH); fail("single-col assert did NOT throw on 2-col span"); }
  catch { passed++; }

  // multi-row request must throw
  const twoRow = { updateCells: { range: { sheetId: NONDASH, startRowIndex: 1, endRowIndex: 3, startColumnIndex: COL, endColumnIndex: COL + 1 } } };
  try { assertSingleColumn(twoRow, COL, NONDASH); fail("single-col assert did NOT throw on 2-row span"); }
  catch { passed++; }

  // wrong-sheet request must throw
  const wrongSheet = { updateCells: { range: { sheetId: 999, startRowIndex: 1, endRowIndex: 2, startColumnIndex: COL, endColumnIndex: COL + 1 } } };
  try { assertSingleColumn(wrongSheet, COL, NONDASH); fail("single-col assert did NOT throw on wrong sheetId"); }
  catch { passed++; }

  console.log(`[write_col_global] SELF-TEST PASS — ${passed}/6 assertions (gid-guard + single-column). No network touched.`);
}

async function main() {
  const args = process.argv.slice(2);
  if (args.includes("--self-test")) { selfTest(); return; }

  const payloadPath = args.find((a) => !a.startsWith("--"));
  if (!payloadPath) fail("usage: write_col_global.mjs <payload.json> [--dry-run] | --self-test");
  const payload = JSON.parse(await fs.readFile(payloadPath, "utf8"));

  const live = (process.env.PUBLISH_SHEET === "1" || process.env.GLOBAL_TAB_WRITE === "1")
    && !args.includes("--dry-run");
  if (live) console.log("[write_col_global] LIVE mode (PUBLISH_SHEET/GLOBAL_TAB_WRITE).");
  await dryRunOrWrite(payload, live);
}

main().catch((e) => { console.error(e); process.exit(1); });
