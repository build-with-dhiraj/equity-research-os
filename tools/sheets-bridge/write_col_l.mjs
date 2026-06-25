// write_col_l.mjs — a SECOND audited exception that writes the LOCKED 🎯 Action Dashboard.
//
// It writes COLUMN L ("1-yr trend" SPARKLINE, 0-indexed col 11) AND NOTHING ELSE, EVER. It is
// the exact sibling of write_col_n.mjs (which writes ONLY col N) and reuses that file's headless
// OAuth and its inverted-checksum idea — but pinned to col L, and the cell value is a FORMULA
// (the SPARKLINE), not a plain string.
//
// CONTRACT
//   COL_L_DASHBOARD_WRITE=1 node write_col_l.mjs <payload.json>     # LIVE write (arming flag REQUIRED)
//   node write_col_l.mjs <payload.json> --dry-run                   # backup+asserts, NO write (no flag needed)
//   node write_col_l.mjs --self-test                                # temp/mock, NO live sheet (no flag needed)
//   payload.json: { spreadsheetId, dashboardGid, rows:[{rowIndex, formula}], backupDir }
//     spreadsheetId : the workbook id
//     dashboardGid  : the 🎯 Action Dashboard gid — the ONLY tab this writer touches, col L only
//     rows          : [{rowIndex (0-based grid row), formula (string starting with "=")}] —
//                     col L values ONLY. No other column is ever named, built, or written.
//     backupDir     : dir for col_l_before.json + before/after checksums
//
// LIVE-WRITE ARMING SWITCH
//   Because col L drives the visible 1-yr-trend sparkline on the LOCKED dashboard, a LIVE write
//   additionally requires the env flag COL_L_DASHBOARD_WRITE === "1". --dry-run and --self-test
//   never write and so do NOT require the flag. (write_col_n has no env flag; this writer adds
//   one per the Phase-0 plan.)
//
// THE THREE SAFETY LAYERS (defense in depth) — identical shape to write_col_n.mjs
//   (1) SINGLE-COLUMN ASSERT — every updateCells request is built with
//       startColumnIndex:11,endColumnIndex:12 and sheetId===dashboardGid, and these are
//       HARD-ASSERTED again immediately before the batchUpdate. A request that ranges any
//       other column, or any other sheet, or more than one row, throws BEFORE any network write.
//   (2) INVERTED CHECKSUM — a sha256 of the dashboard grid with the SAME excluded set as
//       write_col_n (excluded = {6,8,10,11,13,18}: the live price cols + col N + col L) is
//       snapshotted BEFORE and AFTER the write. Col L (11) is already in the live-price set, so
//       this checksum covers EVERYTHING EXCEPT col L (and col N + live cols). It MUST be
//       byte-identical after the write — proving nothing but col L moved. If it differs, we
//       REVERT col L and exit non-zero loudly.
//   (3) PER-ROW L DIFF — col L is read BEFORE and AFTER; we assert L changed ONLY on the
//       intended rowIndexes and is untouched on every other row.
//
//   BACKUP FIRST: 'L1:L2000' (FORMULA render) is dumped to backupDir/col_l_before.json before
//   any write, so a revert is always possible. col_l_after.json is dumped after.
//
//   FORMAT PRESERVATION: col L's existing cell format is LOCKED and must not change. Each write
//   sets fields:"userEnteredValue" ONLY, so the formula changes and the userEnteredFormat is
//   left exactly as-is on the sheet.
//
// Prints a JSON result to stdout.

import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
import crypto from "node:crypto";

const ROOT = path.dirname(new URL(import.meta.url).pathname);

// 0-indexed grid column of the "1-yr trend" sparkline on the dashboard. The ONLY column this
// writer may write.
const COL_L_START = 11; // inclusive
const COL_L_END = 12; // exclusive  → exactly column L
// Live/auto-recomputing price cols excluded from the gridChecksum (mirrors write_col_n.mjs):
// G=6, I=8, K=10, L=11, S=18. The INVERTED checksum ALSO excludes col N (13) so the excluded
// set is byte-identical to write_col_n's {6,8,10,11,13,18}. Col L (11) is already in LIVE_COLS,
// so this checksum covers everything-but-col-L (and -col-N and -live-cols).
const LIVE_COLS = [6, 8, 10, 11, 18];
const NON_L_EXCLUDED = new Set([...LIVE_COLS, 13]); // {6,8,10,11,13,18}

function fail(msg) {
  console.error(`[write_col_l] FATAL: ${msg}`);
  process.exit(1);
}

async function getSheets() {
  const c = JSON.parse(await fs.readFile(path.join(ROOT, "credentials.json"), "utf8"));
  const auth = new google.auth.OAuth2(c.client_id, c.client_secret);
  auth.setCredentials({ refresh_token: c.refresh_token });
  return google.sheets({ version: "v4", auth });
}

// sha256 of the dashboard grid EXCLUDING a given set of 0-indexed columns. With
// excludeCols = NON_L_EXCLUDED this is the INVERTED checksum: it hashes every column EXCEPT
// col L (and col N + the live price cols), so any change outside col L is detected while a
// GOOGLEFINANCE tick or our own col-L write does not trip it.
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

// Read col L as a flat array of FORMULA strings (row i = index i). Empty cells become "".
async function readColL(sheets, spreadsheetId, dashboardTitle) {
  const res = await sheets.spreadsheets.values.get({
    spreadsheetId,
    range: `'${dashboardTitle}'!L1:L2000`,
    valueRenderOption: "FORMULA",
  });
  return (res.data.values || []).map((r) => (r && r[0] != null ? String(r[0]) : ""));
}

// Build the col-L-ONLY updateCells requests. This is the ONLY place requests are built; it can
// physically only emit col-L ranges. The cell value is a FORMULA (the SPARKLINE). fields is
// "userEnteredValue" ONLY so the LOCKED cell FORMAT is left untouched.
function buildColLRequests(dashGidNum, rows) {
  return rows.map(({ rowIndex, formula }) => ({
    updateCells: {
      range: {
        sheetId: dashGidNum,
        startRowIndex: rowIndex,
        endRowIndex: rowIndex + 1,
        startColumnIndex: COL_L_START,
        endColumnIndex: COL_L_END,
      },
      rows: [
        {
          values: [
            {
              userEnteredValue: { formulaValue: String(formula) },
            },
          ],
        },
      ],
      // userEnteredValue ONLY — leave the existing (locked) userEnteredFormat intact.
      fields: "userEnteredValue",
    },
  }));
}

// LAYER 1 — hard single-column / single-sheet / single-row assert over a built request list.
// Throws on the FIRST violation. Returns the set of rowIndexes the write will touch.
function assertSingleColumn(requests, dashGidNum) {
  const touched = new Set();
  for (const req of requests) {
    const uc = req.updateCells;
    if (!uc) throw new Error(`non-updateCells request present: ${JSON.stringify(Object.keys(req))}`);
    const r = uc.range || {};
    if (r.startColumnIndex !== COL_L_START || r.endColumnIndex !== COL_L_END) {
      throw new Error(
        `SINGLE-COLUMN ASSERT FAILED: range cols [${r.startColumnIndex},${r.endColumnIndex}) ` +
          `≠ [${COL_L_START},${COL_L_END}) (col L). Refusing ALL writes.`,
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

// LAYER 3 — assert col L changed ONLY on the intended rows. before/after are flat string arrays
// (index = 0-based row). touched is the Set of rowIndexes the write was allowed to move.
function assertPerRowLDiff(before, after, touched) {
  const maxLen = Math.max(before.length, after.length);
  const unexpected = [];
  for (let i = 0; i < maxLen; i++) {
    const b = before[i] ?? "";
    const a = after[i] ?? "";
    if (b !== a && !touched.has(i)) unexpected.push(i);
  }
  if (unexpected.length) {
    throw new Error(
      `PER-ROW L DIFF FAILED: col L changed on un-targeted rows ${JSON.stringify(unexpected)}. ` +
        `Only rows ${JSON.stringify([...touched])} were authorised.`,
    );
  }
  const changed = [...touched].filter((i) => (before[i] ?? "") !== (after[i] ?? ""));
  return changed;
}

// Revert helper — rewrite col L verbatim from the before-array. A saved cell starting with "="
// is restored as a formulaValue; anything else (incl. empty) as a stringValue. col-L-only asserted.
async function restoreColL(sheets, spreadsheetId, dashboardTitle, dashGidNum, beforeArr) {
  const reqs = beforeArr.map((cell, rowIndex) => {
    const s = cell == null ? "" : String(cell);
    const uev = s.trimStart().startsWith("=") ? { formulaValue: s } : { stringValue: s };
    return {
      updateCells: {
        range: {
          sheetId: dashGidNum,
          startRowIndex: rowIndex,
          endRowIndex: rowIndex + 1,
          startColumnIndex: COL_L_START,
          endColumnIndex: COL_L_END,
        },
        rows: [{ values: [{ userEnteredValue: uev }] }],
        fields: "userEnteredValue",
      },
    };
  });
  // The restore itself is still col-L-only — assert before sending.
  assertSingleColumn(reqs, dashGidNum);
  await sheets.spreadsheets.batchUpdate({ spreadsheetId, requestBody: { requests: reqs } });
}

async function run(spec, dryRun) {
  const { spreadsheetId, dashboardGid, rows, backupDir } = spec;
  if (!spreadsheetId || dashboardGid == null || !Array.isArray(rows) || !backupDir) {
    fail("payload missing one of: spreadsheetId, dashboardGid, rows[], backupDir");
  }
  if (
    rows.some(
      (r) =>
        !Number.isInteger(r.rowIndex) ||
        typeof r.formula !== "string" ||
        !r.formula.trimStart().startsWith("="),
    )
  ) {
    fail('every row must be {rowIndex:int, formula:string} and formula must start with "="');
  }

  // LIVE-WRITE ARMING SWITCH — refuse a live write unless explicitly armed.
  if (!dryRun && process.env.COL_L_DASHBOARD_WRITE !== "1") {
    fail(
      "live write to col L is NOT armed. Set COL_L_DASHBOARD_WRITE=1 to perform the write, " +
        "or pass --dry-run to preview without writing.",
    );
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

  // ---- build the col-L-ONLY requests + LAYER 1 assert (before any network write) ----
  const requests = buildColLRequests(dashGidNum, rows);
  const touched = assertSingleColumn(requests, dashGidNum);

  // ---- BACKUP first: dump col L (FORMULA) before anything ----
  const colLBefore = await readColL(sheets, spreadsheetId, dashboardTitle);
  await fs.writeFile(
    path.join(backupDir, "col_l_before.json"),
    JSON.stringify({ gid: dashGid, title: dashboardTitle, colL: colLBefore }, null, 2),
  );

  // ---- INVERTED checksum BEFORE (everything EXCEPT col L) ----
  const invBefore = await gridChecksum(sheets, spreadsheetId, dashboardTitle, NON_L_EXCLUDED);
  await fs.writeFile(
    path.join(backupDir, "inverted_checksum_before.json"),
    JSON.stringify(
      { gid: dashGid, title: dashboardTitle, excludedCols: [...NON_L_EXCLUDED], sha256: invBefore },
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
          rowsToWrite: rows.map((r) => ({ rowIndex: r.rowIndex, formula: r.formula })),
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
  const invAfter = await gridChecksum(sheets, spreadsheetId, dashboardTitle, NON_L_EXCLUDED);
  await fs.writeFile(
    path.join(backupDir, "inverted_checksum_after.json"),
    JSON.stringify({ gid: dashGid, title: dashboardTitle, sha256: invAfter }, null, 2),
  );
  const colLAfter = await readColL(sheets, spreadsheetId, dashboardTitle);
  await fs.writeFile(
    path.join(backupDir, "col_l_after.json"),
    JSON.stringify({ gid: dashGid, title: dashboardTitle, colL: colLAfter }, null, 2),
  );

  const nonLUnchanged = invBefore === invAfter;
  if (!nonLUnchanged) {
    // REVERT col L to its pre-write state and exit non-zero LOUDLY.
    console.error(
      `[write_col_l] INVERTED CHECKSUM CHANGED (before=${invBefore} after=${invAfter}). ` +
        `A non-col-L cell moved — REVERTING col L and aborting.`,
    );
    try {
      await restoreColL(sheets, spreadsheetId, dashboardTitle, dashGidNum, colLBefore);
      console.error("[write_col_l] col L restored from col_l_before.json.");
    } catch (e) {
      console.error(`[write_col_l] REVERT FAILED: ${e && e.stack ? e.stack : e}`);
    }
    fail(
      `non-col-L change detected (inverted checksum differs). This must NEVER happen. ` +
        `col L was reverted. Investigate immediately.`,
    );
  }

  // ---- LAYER 3 — col L changed ONLY on intended rows ----
  let changedRows;
  try {
    changedRows = assertPerRowLDiff(colLBefore, colLAfter, touched);
  } catch (e) {
    console.error(`[write_col_l] ${e.message} — REVERTING col L.`);
    await restoreColL(sheets, spreadsheetId, dashboardTitle, dashGidNum, colLBefore);
    fail("per-row L diff failed; col L reverted.");
  }

  process.stdout.write(
    JSON.stringify({
      wrote: true,
      dashboardTitle,
      targetGid: dashGid,
      requestedRows: [...touched],
      changedRows,
      nonLUnchanged: true,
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
  const SPARK = (sym) =>
    `=IFERROR(SPARKLINE(GOOGLEFINANCE("NSE:${sym}","price",TODAY()-365,TODAY(),"WEEKLY"),{"charttype","line";"linewidth",1.5;"color","#1a73e8"}),"—")`;

  // (a) a GOOD col-L payload (formulaValue) builds requests that pass the single-column assert.
  const goodRows = [
    { rowIndex: 3, formula: SPARK("IGIL") },
    { rowIndex: 73, formula: SPARK("CGRAPHICS") },
  ];
  const goodReqs = buildColLRequests(dashGidNum, goodRows);
  // confirm the built cell carries a formulaValue (not a stringValue)
  const builtVal = goodReqs[0].updateCells.rows[0].values[0].userEnteredValue;
  log(builtVal && typeof builtVal.formulaValue === "string" && builtVal.stringValue === undefined,
    "good col-L payload builds a formulaValue cell (not stringValue)");
  // confirm fields is userEnteredValue ONLY (locked format preserved)
  log(goodReqs[0].updateCells.fields === "userEnteredValue",
    "col-L write uses fields:'userEnteredValue' only (format left untouched)");
  let touched;
  try {
    touched = assertSingleColumn(goodReqs, dashGidNum);
    log(touched.has(3) && touched.has(73) && touched.size === 2, "good col-L payload passes single-column assert");
  } catch (e) {
    log(false, `good payload unexpectedly threw: ${e.message}`);
  }

  // (b) a BAD payload that ranges col M (12..13) FAILS the assert (fabricated, not buildable by
  //     buildColLRequests — proves the guard catches a tampered request list).
  const badColM = [
    {
      updateCells: {
        range: { sheetId: dashGidNum, startRowIndex: 3, endRowIndex: 4, startColumnIndex: 12, endColumnIndex: 13 },
        rows: [{ values: [{ userEnteredValue: { stringValue: "x" } }] }],
        fields: "userEnteredValue",
      },
    },
  ];
  let threw = false;
  try {
    assertSingleColumn(badColM, dashGidNum);
  } catch {
    threw = true;
  }
  log(threw, "bad payload touching col M is REJECTED by single-column assert");

  // (b2) a BAD payload spanning L..N (11..14) also fails (multi-col range).
  threw = false;
  try {
    assertSingleColumn(
      [
        {
          updateCells: {
            range: { sheetId: dashGidNum, startRowIndex: 3, endRowIndex: 4, startColumnIndex: 11, endColumnIndex: 14 },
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
  log(threw, "bad payload spanning L..N is REJECTED by single-column assert");

  // (c) a payload targeting the WRONG sheet fails.
  threw = false;
  try {
    assertSingleColumn(buildColLRequests(999, goodRows), dashGidNum);
  } catch {
    threw = true;
  }
  log(threw, "payload on wrong sheetId is REJECTED");

  // (d) INVERTED checksum logic: hashing two grids that differ ONLY in col L yields the SAME
  //     inverted checksum (col L excluded); a change to a NON-excluded decision column (col O,
  //     index 14, or col M, index 12) yields a DIFFERENT one. Col L (11), col N (13), col S (18)
  //     and the price cols are intentionally excluded by design, so a change there must not trip
  //     the backstop.
  const mkGrid = (lVal, mVal, oVal) => [
    // cols:  0      1       2    3    4    5    6     7    8     9    10    11    12    13    14    15   16   17   18
    ["Rank", "Stock", "v", "p", "x", "y", "g6", "z", "i8", "q", "k10", lVal, mVal, "n13", oVal, "P", "Q", "R", "s18"],
  ];
  const hashInv = (grid) => {
    const stable = grid.map((row) => row.filter((_, i) => !NON_L_EXCLUDED.has(i)));
    return crypto.createHash("sha256").update(JSON.stringify(stable)).digest("hex");
  };
  const base = hashInv(mkGrid("L-A", "M-A", "O-A"));
  const colLChangedOnly = hashInv(mkGrid("L-DIFFERENT", "M-A", "O-A"));
  const colMChanged = hashInv(mkGrid("L-A", "M-CHANGED", "O-A")); // col M = index 12, a decision col
  const colOChanged = hashInv(mkGrid("L-A", "M-A", "O-CHANGED")); // col O = index 14, a decision col
  log(base === colLChangedOnly, "inverted checksum IGNORES a col-L-only change (as designed)");
  log(base !== colMChanged, "inverted checksum DETECTS a non-col-L decision change (col M)");
  log(base !== colOChanged, "inverted checksum DETECTS a non-col-L decision change (col O)");

  // (e) per-row L diff: an unexpected row change is caught; an expected one is allowed.
  const before = ["", "", "", "=OLD(IGIL)", "", "=keepA", "=keepB"];
  const afterExpected = ["", "", "", "=NEW(IGIL)", "", "=keepA", "=keepB"];
  const afterRogue = ["", "", "", "=NEW(IGIL)", "", "=ROGUE", "=keepB"];
  threw = false;
  let changed;
  try {
    changed = assertPerRowLDiff(before, afterExpected, new Set([3]));
  } catch {
    threw = true;
  }
  log(!threw && changed.length === 1 && changed[0] === 3, "per-row L diff allows the targeted row change");
  threw = false;
  try {
    assertPerRowLDiff(before, afterRogue, new Set([3]));
  } catch {
    threw = true;
  }
  log(threw, "per-row L diff REJECTS an un-targeted row change (row 5 rogue)");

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
  if (!payloadPath) fail("usage: COL_L_DASHBOARD_WRITE=1 node write_col_l.mjs <payload.json> [--dry-run] | --self-test");
  const spec = JSON.parse(await fs.readFile(payloadPath, "utf8"));
  await run(spec, dryRun);
}

main().catch((e) => fail(e && e.stack ? e.stack : String(e)));
