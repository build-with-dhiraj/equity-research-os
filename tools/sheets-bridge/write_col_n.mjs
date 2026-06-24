// write_col_n.mjs — the ONE audited exception that writes the LOCKED 🎯 Action Dashboard.
//
// It writes COLUMN N ("Why", 0-indexed col 13) AND NOTHING ELSE, EVER. It is the sibling
// of publish_refresh_log.mjs and reuses that file's headless OAuth and its dashboardChecksum()
// idea — but where publish_refresh_log REFUSES to touch the dashboard gid at all, this writer
// writes ONLY col N of the dashboard gid, behind three independent safety layers.
//
// CONTRACT
//   node write_col_n.mjs <payload.json> [--dry-run]
//   node write_col_n.mjs --self-test                # temp/mock, NO live sheet
//   payload.json: { spreadsheetId, dashboardGid, rows:[{rowIndex, why}], backupDir }
//     spreadsheetId : the workbook id
//     dashboardGid  : the 🎯 Action Dashboard gid — the ONLY tab this writer touches, col N only
//     rows          : [{rowIndex (0-based grid row), why (string)}] — col N values ONLY.
//                     No other column is ever named, built, or written.
//     backupDir     : dir for col_n_before.json + before/after checksums
//
// THE THREE SAFETY LAYERS (defense in depth)
//   (1) SINGLE-COLUMN ASSERT — every updateCells request is built with
//       startColumnIndex:13,endColumnIndex:14 and sheetId===dashboardGid, and these are
//       HARD-ASSERTED again immediately before the batchUpdate. A request that ranges any
//       other column, or any other sheet, throws BEFORE any network write.
//   (2) INVERTED CHECKSUM — a sha256 of the dashboard grid with col N (13) ADDED to the
//       excluded set (excluded = {6,8,10,11,13,18}: the live price cols + col N itself) is
//       snapshotted BEFORE and AFTER the write. Because col N is excluded, this checksum
//       covers EVERYTHING EXCEPT col N. It MUST be byte-identical after the write — proving
//       nothing but col N moved. If it differs, we REVERT col N and exit non-zero loudly.
//   (3) PER-ROW N DIFF — col N is read BEFORE and AFTER; we assert N changed ONLY on the
//       intended rowIndexes and is untouched on every other row.
//
//   BACKUP FIRST: 'N1:N2000' is dumped to backupDir/col_n_before.json before any write, so a
//   revert is always possible.
//
// Prints a JSON result to stdout.

import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
import crypto from "node:crypto";

const ROOT = path.dirname(new URL(import.meta.url).pathname);

// 0-indexed grid column of "Why" on the dashboard. The ONLY column this writer may write.
const COL_N_START = 13; // inclusive
const COL_N_END = 14; // exclusive  → exactly column N
// Live/auto-recomputing price cols excluded from the dashboardChecksum (mirrors
// publish_refresh_log.mjs): G=6, I=8, K=10, L=11, S=18. The INVERTED checksum ALSO excludes
// col N (13) so the backstop covers everything-but-col-N.
const LIVE_COLS = [6, 8, 10, 11, 18];
const NON_N_EXCLUDED = new Set([...LIVE_COLS, COL_N_START]); // {6,8,10,11,13,18}

function fail(msg) {
  console.error(`[write_col_n] FATAL: ${msg}`);
  process.exit(1);
}

async function getSheets() {
  const c = JSON.parse(await fs.readFile(path.join(ROOT, "credentials.json"), "utf8"));
  const auth = new google.auth.OAuth2(c.client_id, c.client_secret);
  auth.setCredentials({ refresh_token: c.refresh_token });
  return google.sheets({ version: "v4", auth });
}

// sha256 of the dashboard grid EXCLUDING a given set of 0-indexed columns. With
// excludeCols = NON_N_EXCLUDED this is the INVERTED checksum: it hashes every column
// EXCEPT col N (and the live price cols), so any change outside col N is detected while a
// GOOGLEFINANCE tick or our own col-N write does not trip it.
async function gridChecksum(sheets, spreadsheetId, dashboardTitle, excludeCols) {
  const res = await sheets.spreadsheets.values.get({
    spreadsheetId,
    range: `'${dashboardTitle}'!A1:S2000`,
    valueRenderOption: "FORMULA", // catch formula edits too, not just displayed values
  });
  const values = res.data.values || [];
  const stable = values.map((row) => row.filter((_, i) => !excludeCols.has(i)));
  const json = JSON.stringify(stable);
  return crypto.createHash("sha256").update(json).digest("hex");
}

// Read col N as a 0-indexed-row → string map (only non-empty cells kept, but we also return
// the raw array so callers can diff every row positionally).
async function readColN(sheets, spreadsheetId, dashboardTitle) {
  const res = await sheets.spreadsheets.values.get({
    spreadsheetId,
    range: `'${dashboardTitle}'!N1:N2000`,
    valueRenderOption: "FORMULA",
  });
  // values is [[cell],[cell],...]; normalise to a flat array of strings (row i = index i).
  return (res.data.values || []).map((r) => (r && r[0] != null ? String(r[0]) : ""));
}

// Build the col-N-ONLY updateCells requests. This is the ONLY place requests are built; it
// can physically only emit col-N ranges.
function buildColNRequests(dashGidNum, rows) {
  return rows.map(({ rowIndex, why }) => ({
    updateCells: {
      range: {
        sheetId: dashGidNum,
        startRowIndex: rowIndex,
        endRowIndex: rowIndex + 1,
        startColumnIndex: COL_N_START,
        endColumnIndex: COL_N_END,
      },
      rows: [
        {
          values: [
            {
              userEnteredValue: { stringValue: why == null ? "" : String(why) },
              userEnteredFormat: {
                wrapStrategy: "WRAP",
                verticalAlignment: "MIDDLE",
                textFormat: { fontSize: 9 },
              },
            },
          ],
        },
      ],
      fields: "userEnteredValue,userEnteredFormat",
    },
  }));
}

// LAYER 1 — hard single-column / single-sheet assert over a built request list. Throws on
// the FIRST violation. Returns the set of rowIndexes the write will touch.
function assertSingleColumn(requests, dashGidNum) {
  const touched = new Set();
  for (const req of requests) {
    const uc = req.updateCells;
    if (!uc) throw new Error(`non-updateCells request present: ${JSON.stringify(Object.keys(req))}`);
    const r = uc.range || {};
    if (r.startColumnIndex !== COL_N_START || r.endColumnIndex !== COL_N_END) {
      throw new Error(
        `SINGLE-COLUMN ASSERT FAILED: range cols [${r.startColumnIndex},${r.endColumnIndex}) ` +
          `≠ [${COL_N_START},${COL_N_END}) (col N). Refusing ALL writes.`,
      );
    }
    if (String(r.sheetId) !== String(dashGidNum)) {
      throw new Error(
        `SHEET ASSERT FAILED: request sheetId ${r.sheetId} ≠ dashboard gid ${dashGidNum}. ` +
          `Refusing ALL writes.`,
      );
    }
    if (!(r.endRowIndex === r.startRowIndex + 1)) {
      throw new Error(
        `ROW-SPAN ASSERT FAILED: range rows [${r.startRowIndex},${r.endRowIndex}) is not a ` +
          `single row. Refusing ALL writes.`,
      );
    }
    touched.add(r.startRowIndex);
  }
  return touched;
}

// LAYER 3 — assert col N changed ONLY on the intended rows. before/after are flat string
// arrays (index = 0-based row). touched is the Set of rowIndexes the write was allowed to move.
function assertPerRowNDiff(before, after, touched) {
  const maxLen = Math.max(before.length, after.length);
  const unexpected = [];
  for (let i = 0; i < maxLen; i++) {
    const b = before[i] ?? "";
    const a = after[i] ?? "";
    if (b !== a && !touched.has(i)) unexpected.push(i);
  }
  if (unexpected.length) {
    throw new Error(
      `PER-ROW N DIFF FAILED: col N changed on un-targeted rows ${JSON.stringify(unexpected)}. ` +
        `Only rows ${JSON.stringify([...touched])} were authorised.`,
    );
  }
  // also report which targeted rows actually changed (informational)
  const changed = [...touched].filter((i) => (before[i] ?? "") !== (after[i] ?? ""));
  return changed;
}

async function restoreColN(sheets, spreadsheetId, dashboardTitle, dashGidNum, beforeArr) {
  // Rebuild the entire col N (rows that existed before) verbatim and write it back.
  const reqs = beforeArr.map((why, rowIndex) => ({
    updateCells: {
      range: {
        sheetId: dashGidNum,
        startRowIndex: rowIndex,
        endRowIndex: rowIndex + 1,
        startColumnIndex: COL_N_START,
        endColumnIndex: COL_N_END,
      },
      rows: [{ values: [{ userEnteredValue: { stringValue: why == null ? "" : String(why) } }] }],
      fields: "userEnteredValue",
    },
  }));
  // The restore itself is still col-N-only — assert before sending.
  assertSingleColumn(reqs, dashGidNum);
  await sheets.spreadsheets.batchUpdate({ spreadsheetId, requestBody: { requests: reqs } });
}

async function run(spec, dryRun) {
  const { spreadsheetId, dashboardGid, rows, backupDir } = spec;
  if (!spreadsheetId || dashboardGid == null || !Array.isArray(rows) || !backupDir) {
    fail("payload missing one of: spreadsheetId, dashboardGid, rows[], backupDir");
  }
  if (rows.some((r) => !Number.isInteger(r.rowIndex) || typeof r.why !== "string")) {
    fail("every row must be {rowIndex:int, why:string}");
  }
  const dashGid = String(dashboardGid);
  const dashGidNum = Number(dashboardGid);
  await fs.mkdir(backupDir, { recursive: true });

  const sheets = await getSheets();

  // resolve the dashboard title from its gid (the ONLY sheet we ever address).
  const meta = await sheets.spreadsheets.get({
    spreadsheetId,
    fields: "sheets.properties(sheetId,title)",
  });
  const dashSheet = (meta.data.sheets || [])
    .map((s) => s.properties)
    .find((p) => String(p.sheetId) === dashGid);
  if (!dashSheet) fail(`dashboard gid ${dashGid} not found in workbook — refusing.`);
  const dashboardTitle = dashSheet.title;

  // ---- build the col-N-ONLY requests + LAYER 1 assert (before any network write) ----
  const requests = buildColNRequests(dashGidNum, rows);
  const touched = assertSingleColumn(requests, dashGidNum);

  // ---- BACKUP first: dump col N before anything ----
  const colNBefore = await readColN(sheets, spreadsheetId, dashboardTitle);
  await fs.writeFile(
    path.join(backupDir, "col_n_before.json"),
    JSON.stringify({ gid: dashGid, title: dashboardTitle, colN: colNBefore }, null, 2),
  );

  // ---- INVERTED checksum BEFORE (everything EXCEPT col N) ----
  const invBefore = await gridChecksum(sheets, spreadsheetId, dashboardTitle, NON_N_EXCLUDED);
  await fs.writeFile(
    path.join(backupDir, "inverted_checksum_before.json"),
    JSON.stringify(
      { gid: dashGid, title: dashboardTitle, excludedCols: [...NON_N_EXCLUDED], sha256: invBefore },
      null,
      2,
    ),
  );

  if (dryRun) {
    process.stdout.write(
      JSON.stringify(
        {
          dryRun: true,
          dashboardTitle,
          targetGid: dashGid,
          rowsToWrite: rows.map((r) => ({ rowIndex: r.rowIndex, why: r.why })),
          touchedRows: [...touched],
          singleColumnAssert: "PASS",
          invertedChecksumBefore: invBefore,
          backupDir,
        },
        null,
        2,
      ) + "\n",
    );
    return;
  }

  // ---- LAYER 1 re-assert IMMEDIATELY before the write, then write ----
  assertSingleColumn(requests, dashGidNum);
  await sheets.spreadsheets.batchUpdate({ spreadsheetId, requestBody: { requests } });

  // ---- INVERTED checksum AFTER — must equal BEFORE (LAYER 2) ----
  const invAfter = await gridChecksum(sheets, spreadsheetId, dashboardTitle, NON_N_EXCLUDED);
  await fs.writeFile(
    path.join(backupDir, "inverted_checksum_after.json"),
    JSON.stringify({ gid: dashGid, title: dashboardTitle, sha256: invAfter }, null, 2),
  );
  const colNAfter = await readColN(sheets, spreadsheetId, dashboardTitle);
  await fs.writeFile(
    path.join(backupDir, "col_n_after.json"),
    JSON.stringify({ gid: dashGid, title: dashboardTitle, colN: colNAfter }, null, 2),
  );

  const nonNUnchanged = invBefore === invAfter;
  if (!nonNUnchanged) {
    // REVERT col N to its pre-write state and exit non-zero LOUDLY.
    console.error(
      `[write_col_n] INVERTED CHECKSUM CHANGED (before=${invBefore} after=${invAfter}). ` +
        `A non-col-N cell moved — REVERTING col N and aborting.`,
    );
    try {
      await restoreColN(sheets, spreadsheetId, dashboardTitle, dashGidNum, colNBefore);
      console.error("[write_col_n] col N restored from col_n_before.json.");
    } catch (e) {
      console.error(`[write_col_n] REVERT FAILED: ${e && e.stack ? e.stack : e}`);
    }
    fail(
      `non-col-N change detected (inverted checksum differs). This must NEVER happen. ` +
        `col N was reverted. Investigate immediately.`,
    );
  }

  // ---- LAYER 3 — col N changed ONLY on intended rows ----
  let changedRows;
  try {
    changedRows = assertPerRowNDiff(colNBefore, colNAfter, touched);
  } catch (e) {
    console.error(`[write_col_n] ${e.message} — REVERTING col N.`);
    await restoreColN(sheets, spreadsheetId, dashboardTitle, dashGidNum, colNBefore);
    fail("per-row N diff failed; col N reverted.");
  }

  process.stdout.write(
    JSON.stringify({
      wrote: true,
      dashboardTitle,
      targetGid: dashGid,
      requestedRows: [...touched],
      changedRows,
      nonNUnchanged: true,
      invertedChecksumBefore: invBefore,
      invertedChecksumAfter: invAfter,
      backupDir,
    }) + "\n",
  );
}

// ---------------------------------------------------------------------------
// Self-test — NO live sheet. Exercises the pure-logic safety layers on mock data.
// ---------------------------------------------------------------------------
function selfTest() {
  let ok = true;
  const log = (cond, label) => {
    ok = ok && cond;
    console.log(`[${cond ? "PASS" : "FAIL"}] ${label}`);
  };

  const dashGidNum = 1722681272;

  // (a) a GOOD col-N payload builds requests that pass the single-column assert.
  const goodRows = [
    { rowIndex: 3, why: "IGI line" },
    { rowIndex: 122, why: "MARICO line" },
  ];
  const goodReqs = buildColNRequests(dashGidNum, goodRows);
  let touched;
  try {
    touched = assertSingleColumn(goodReqs, dashGidNum);
    log(touched.has(3) && touched.has(122) && touched.size === 2, "good col-N payload passes single-column assert");
  } catch (e) {
    log(false, `good payload unexpectedly threw: ${e.message}`);
  }

  // (b) a BAD payload that ranges col O (14..15) FAILS the assert (fabricated, not buildable
  //     by buildColNRequests — proves the guard catches a tampered request list).
  const badCol = [
    {
      updateCells: {
        range: { sheetId: dashGidNum, startRowIndex: 3, endRowIndex: 4, startColumnIndex: 14, endColumnIndex: 15 },
        rows: [{ values: [{ userEnteredValue: { stringValue: "x" } }] }],
        fields: "userEnteredValue",
      },
    },
  ];
  let threw = false;
  try {
    assertSingleColumn(badCol, dashGidNum);
  } catch {
    threw = true;
  }
  log(threw, "bad payload touching col O is REJECTED by single-column assert");

  // (b2) a BAD payload spanning N..P (13..16) also fails (multi-col range).
  threw = false;
  try {
    assertSingleColumn(
      [
        {
          updateCells: {
            range: { sheetId: dashGidNum, startRowIndex: 3, endRowIndex: 4, startColumnIndex: 13, endColumnIndex: 16 },
            rows: [{ values: [] }],
            fields: "userEnteredValue",
          },
        },
      ],
      dashGidNum,
    );
  } catch {
    threw = true;
  }
  log(threw, "bad payload spanning N..P is REJECTED by single-column assert");

  // (c) a payload targeting the WRONG sheet fails.
  threw = false;
  try {
    assertSingleColumn(buildColNRequests(999, goodRows), dashGidNum);
  } catch {
    threw = true;
  }
  log(threw, "payload on wrong sheetId is REJECTED");

  // (d) INVERTED checksum logic: hashing two grids that differ ONLY in col N yields the SAME
  //     inverted checksum (col N excluded); a change to a NON-excluded decision column (col M,
  //     index 12 — conviction/max-size) yields a DIFFERENT one. Col S (18) and the price cols
  //     are intentionally NOT used here: they live in LIVE_COLS and are excluded by design, so
  //     a change there does not (and must not) trip the backstop.
  const mkGrid = (nVal, mVal) => [
    // cols:  0      1       2    3    4    5    6     7    8     9    10     11     12    13    14   15   16   17   18
    ["Rank", "Stock", "v", "p", "x", "y", "g6", "z", "i8", "q", "k10", "l11", mVal, nVal, "o", "P", "Q", "R", "s18"],
  ];
  const hashInv = (grid) => {
    const stable = grid.map((row) => row.filter((_, i) => !NON_N_EXCLUDED.has(i)));
    return crypto.createHash("sha256").update(JSON.stringify(stable)).digest("hex");
  };
  const base = hashInv(mkGrid("why-A", "M-A"));
  const colNChangedOnly = hashInv(mkGrid("why-DIFFERENT", "M-A"));
  const nonNChanged = hashInv(mkGrid("why-A", "M-CHANGED")); // col M = index 12, a real decision col
  log(base === colNChangedOnly, "inverted checksum IGNORES a col-N-only change (as designed)");
  log(base !== nonNChanged, "inverted checksum DETECTS a non-col-N decision change (col M)");

  // (e) per-row N diff: an unexpected row change is caught; an expected one is allowed.
  const before = ["", "", "", "old-IGI", "", "keepA", "keepB"];
  const afterExpected = ["", "", "", "new-IGI", "", "keepA", "keepB"];
  const afterRogue = ["", "", "", "new-IGI", "", "ROGUE", "keepB"];
  threw = false;
  let changed;
  try {
    changed = assertPerRowNDiff(before, afterExpected, new Set([3]));
  } catch {
    threw = true;
  }
  log(!threw && changed.length === 1 && changed[0] === 3, "per-row N diff allows the targeted row change");
  threw = false;
  try {
    assertPerRowNDiff(before, afterRogue, new Set([3]));
  } catch {
    threw = true;
  }
  log(threw, "per-row N diff REJECTS an un-targeted row change (row 5 rogue)");

  console.log(ok ? "\nALL SELF-TESTS PASSED\n" : "\nSELF-TESTS FAILED\n");
  return ok ? 0 : 1;
}

async function main() {
  const args = process.argv.slice(2);
  if (args.includes("--self-test")) {
    process.exit(selfTest());
  }
  const dryRun = args.includes("--dry-run");
  const payloadPath = args.find((a) => !a.startsWith("--"));
  if (!payloadPath) fail("usage: node write_col_n.mjs <payload.json> [--dry-run] | --self-test");
  const spec = JSON.parse(await fs.readFile(payloadPath, "utf8"));
  await run(spec, dryRun);
}

main().catch((e) => fail(e && e.stack ? e.stack : String(e)));
