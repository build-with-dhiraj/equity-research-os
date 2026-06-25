// write_col_dm.mjs — a THIRD audited exception that writes the LOCKED 🎯 Action Dashboard.
//
// It writes COLUMN D ("Verdict", 0-indexed col 3) AND/OR COLUMN M ("Conviction / Max-size",
// 0-indexed col 12) AND NOTHING ELSE, EVER. It is the exact sibling of write_col_n.mjs (col N)
// and write_col_l.mjs (col L) and reuses their headless OAuth + inverted-checksum idea — but
// pinned to the TWO-column allowlist {D, M}, the cells a Stage-6 re-rank CARRIES byte-for-byte.
//
// WHY THIS WRITER EXISTS
//   The Stage-6 re-rank (multi_insert_dashboard.js) CARRIES the live col-D verdict + col-M conv
//   verbatim; sync_dashboard_extras.js only re-keys col N + P/Q/R. So there was NO sanctioned
//   path to SYNC a re-graded verdict/conviction onto the sheet. When the live D/M cells disagree
//   with the dossier oracle, 82_rerank_guard's carried-cell assertion ABORTS the re-rank. This
//   writer is the narrow, defense-in-depth path to reconcile exactly those two columns.
//
// CONTRACT
//   COL_DM_DASHBOARD_WRITE=1 node write_col_dm.mjs <payload.json>   # LIVE write (arming flag REQUIRED)
//   node write_col_dm.mjs <payload.json> --dry-run                  # backup+asserts, NO write (no flag needed)
//   node write_col_dm.mjs --self-test                               # temp/mock, NO live sheet (no flag needed)
//   payload.json: { spreadsheetId, dashboardGid, rows:[{rowIndex, verdict?, conv?}], backupDir }
//     spreadsheetId : the workbook id
//     dashboardGid  : the 🎯 Action Dashboard gid — the ONLY tab this writer touches, cols D/M only
//     rows          : [{rowIndex (0-based grid row), verdict? (string), conv? (number)}].
//                     Each row writes col D iff `verdict` is present, col M iff `conv` is present;
//                     AT LEAST ONE of verdict/conv per row. Mixed rows allowed (D-only / M-only /
//                     both). No other column is ever named, built, or written.
//     backupDir     : dir for col_dm_before.json + before/after checksums
//
// LIVE-WRITE ARMING SWITCH
//   Because col D (verdict) + col M (conviction/max-size) are visible decision cells on the LOCKED
//   dashboard, a LIVE write additionally requires the env flag COL_DM_DASHBOARD_WRITE === "1".
//   --dry-run and --self-test never write and so do NOT require the flag. (Mirrors write_col_l's
//   COL_L_DASHBOARD_WRITE arming switch.)
//
// THE THREE SAFETY LAYERS (defense in depth) — identical shape to write_col_n.mjs / write_col_l.mjs
//   (1) STRICT 2-COLUMN ASSERT — every updateCells request is built with a single-row span on
//       EITHER col D ([3,4)) OR col M ([12,13)) and sheetId===dashboardGid, and these are
//       HARD-ASSERTED again immediately before the batchUpdate. A request that ranges any OTHER
//       column, a multi-column span (e.g. D..M [3,13)), any other sheet, or more than one row,
//       throws BEFORE any network write and refuses ALL writes.
//   (2) INVERTED CHECKSUM — a sha256 of the dashboard grid with cols D(3) + M(12) ADDED to the
//       live-price excluded set (excluded = {3,6,8,10,11,12,18}) is snapshotted BEFORE and AFTER
//       the write. Because D + M are excluded, this checksum covers EVERYTHING EXCEPT D and M. It
//       MUST be byte-identical after the write — proving nothing but D/M moved. If it differs we
//       REVERT D + M and exit non-zero loudly.
//   (3) PER-ROW D/M DIFF — col D and col M are read BEFORE and AFTER; we assert D changed ONLY on
//       rows whose payload carried a verdict (touchedD), M changed ONLY on rows whose payload
//       carried a conv (touchedM), and neither changed on any other row.
//
//   BACKUP FIRST: 'D1:D2000' + 'M1:M2000' (FORMULA render) are dumped to backupDir/col_dm_before.json
//   before any write, so a revert is always possible. col_dm_after.json is dumped after.
//
//   FORMAT PRESERVATION: col D + col M formatting is LOCKED (owned by lock-dashboard-style.js) and
//   must not change. Each write sets fields:"userEnteredValue" ONLY, so the value changes and the
//   userEnteredFormat is left exactly as-is on the sheet (matches how the re-rank CARRIES D/M).
//   Verdict is written as {stringValue}; conv as {numberValue}.
//
// Prints a JSON result to stdout.

import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
import crypto from "node:crypto";

const ROOT = path.dirname(new URL(import.meta.url).pathname);

// 0-indexed grid columns this writer may write. The ONLY columns, EVER.
const COL_D_START = 3; // inclusive
const COL_D_END = 4; // exclusive  → exactly column D
const COL_M_START = 12; // inclusive
const COL_M_END = 13; // exclusive  → exactly column M
// Live/auto-recomputing price cols excluded from the gridChecksum (mirrors write_col_n.mjs):
// G=6, I=8, K=10, L=11, S=18. The INVERTED checksum ALSO excludes col D (3) + col M (12) so the
// backstop covers everything-but-D-and-M (and -live-cols). NOTE: col N (13) is NOT excluded here,
// so a stray col-N change WOULD trip this checksum (correct — this writer must never move col N).
const LIVE_COLS = [6, 8, 10, 11, 18];
const NON_DM_EXCLUDED = new Set([...LIVE_COLS, COL_D_START, COL_M_START]); // {3,6,8,10,11,12,18}

function fail(msg) {
  console.error(`[write_col_dm] FATAL: ${msg}`);
  process.exit(1);
}

async function getSheets() {
  const c = JSON.parse(await fs.readFile(path.join(ROOT, "credentials.json"), "utf8"));
  const auth = new google.auth.OAuth2(c.client_id, c.client_secret);
  auth.setCredentials({ refresh_token: c.refresh_token });
  return google.sheets({ version: "v4", auth });
}

// sha256 of the dashboard grid EXCLUDING a given set of 0-indexed columns. With
// excludeCols = NON_DM_EXCLUDED this is the INVERTED checksum: it hashes every column EXCEPT
// col D + col M (and the live price cols), so any change outside D/M is detected while a
// GOOGLEFINANCE tick or our own D/M write does not trip it.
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

// Read a single column (by A1 letter) as a flat array of FORMULA strings (row i = index i).
// Empty cells become "".
async function readCol(sheets, spreadsheetId, dashboardTitle, colLetter) {
  const res = await sheets.spreadsheets.values.get({
    spreadsheetId,
    range: `'${dashboardTitle}'!${colLetter}1:${colLetter}2000`,
    valueRenderOption: "FORMULA",
  });
  return (res.data.values || []).map((r) => (r && r[0] != null ? String(r[0]) : ""));
}

// Build the col-D/col-M-ONLY updateCells requests. This is the ONLY place requests are built; it
// can physically only emit col-D or col-M single-row ranges. Per row it emits a col-D request iff
// `verdict` is present and a col-M request iff `conv` is present. fields is "userEnteredValue" ONLY
// so the LOCKED cell FORMAT is left untouched.
function buildColDmRequests(dashGidNum, rows) {
  const reqs = [];
  for (const { rowIndex, verdict, conv } of rows) {
    if (verdict != null) {
      reqs.push({
        updateCells: {
          range: {
            sheetId: dashGidNum,
            startRowIndex: rowIndex,
            endRowIndex: rowIndex + 1,
            startColumnIndex: COL_D_START,
            endColumnIndex: COL_D_END,
          },
          rows: [{ values: [{ userEnteredValue: { stringValue: String(verdict) } }] }],
          fields: "userEnteredValue",
        },
      });
    }
    if (conv != null) {
      reqs.push({
        updateCells: {
          range: {
            sheetId: dashGidNum,
            startRowIndex: rowIndex,
            endRowIndex: rowIndex + 1,
            startColumnIndex: COL_M_START,
            endColumnIndex: COL_M_END,
          },
          rows: [{ values: [{ userEnteredValue: { numberValue: Number(conv) } }] }],
          fields: "userEnteredValue",
        },
      });
    }
  }
  return reqs;
}

// LAYER 1 — hard 2-column / single-sheet / single-row assert over a built request list. Throws on
// the FIRST violation. Returns {touchedD, touchedM}: the sets of rowIndexes the write will touch in
// col D and col M respectively.
function assertTwoColumn(requests, dashGidNum) {
  const touchedD = new Set();
  const touchedM = new Set();
  for (const req of requests) {
    const uc = req.updateCells;
    if (!uc) throw new Error(`non-updateCells request present: ${JSON.stringify(Object.keys(req))}`);
    const r = uc.range || {};
    const isD = r.startColumnIndex === COL_D_START && r.endColumnIndex === COL_D_END;
    const isM = r.startColumnIndex === COL_M_START && r.endColumnIndex === COL_M_END;
    if (!isD && !isM) {
      throw new Error(
        `TWO-COLUMN ASSERT FAILED: range cols [${r.startColumnIndex},${r.endColumnIndex}) ` +
          `is neither col D [${COL_D_START},${COL_D_END}) nor col M [${COL_M_START},${COL_M_END}). ` +
          `Refusing ALL writes.`,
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
    (isD ? touchedD : touchedM).add(r.startRowIndex);
  }
  return { touchedD, touchedM };
}

// LAYER 3 — assert a single column changed ONLY on the intended rows. before/after are flat string
// arrays (index = 0-based row). touched is the Set of rowIndexes the write was allowed to move in
// THAT column. Returns the list of targeted rows that actually changed (informational).
function assertPerRowDiff(before, after, touched, colLabel) {
  const maxLen = Math.max(before.length, after.length);
  const unexpected = [];
  for (let i = 0; i < maxLen; i++) {
    const b = before[i] ?? "";
    const a = after[i] ?? "";
    if (b !== a && !touched.has(i)) unexpected.push(i);
  }
  if (unexpected.length) {
    throw new Error(
      `PER-ROW ${colLabel} DIFF FAILED: col ${colLabel} changed on un-targeted rows ` +
        `${JSON.stringify(unexpected)}. Only rows ${JSON.stringify([...touched])} were authorised.`,
    );
  }
  return [...touched].filter((i) => (before[i] ?? "") !== (after[i] ?? ""));
}

// Revert helper — rewrite col D + col M verbatim from the before-arrays. A saved cell starting with
// "=" is restored as a formulaValue; a numeric string as a numberValue; anything else (incl. empty)
// as a stringValue. col-D/col-M-only asserted before sending.
function buildRestoreRequests(dashGidNum, beforeArr, colStart, colEnd) {
  return beforeArr.map((cell, rowIndex) => {
    const s = cell == null ? "" : String(cell);
    let uev;
    if (s.trimStart().startsWith("=")) {
      uev = { formulaValue: s };
    } else if (s !== "" && !Number.isNaN(Number(s))) {
      uev = { numberValue: Number(s) };
    } else {
      uev = { stringValue: s };
    }
    return {
      updateCells: {
        range: {
          sheetId: dashGidNum,
          startRowIndex: rowIndex,
          endRowIndex: rowIndex + 1,
          startColumnIndex: colStart,
          endColumnIndex: colEnd,
        },
        rows: [{ values: [{ userEnteredValue: uev }] }],
        fields: "userEnteredValue",
      },
    };
  });
}

async function restoreColDm(sheets, spreadsheetId, dashGidNum, beforeD, beforeM) {
  const reqs = [
    ...buildRestoreRequests(dashGidNum, beforeD, COL_D_START, COL_D_END),
    ...buildRestoreRequests(dashGidNum, beforeM, COL_M_START, COL_M_END),
  ];
  // The restore itself is still D/M-only — assert before sending.
  assertTwoColumn(reqs, dashGidNum);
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
        (r.verdict == null && r.conv == null) ||
        (r.verdict != null && typeof r.verdict !== "string") ||
        (r.conv != null && typeof r.conv !== "number"),
    )
  ) {
    fail("every row must be {rowIndex:int, verdict?:string, conv?:number} with at least one of verdict/conv");
  }

  // LIVE-WRITE ARMING SWITCH — refuse a live write unless explicitly armed.
  if (!dryRun && process.env.COL_DM_DASHBOARD_WRITE !== "1") {
    fail(
      "live write to col D/M is NOT armed. Set COL_DM_DASHBOARD_WRITE=1 to perform the write, " +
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

  // ---- build the D/M-ONLY requests + LAYER 1 assert (before any network write) ----
  const requests = buildColDmRequests(dashGidNum, rows);
  const { touchedD, touchedM } = assertTwoColumn(requests, dashGidNum);

  // ---- BACKUP first: dump col D + col M (FORMULA) before anything ----
  const colDBefore = await readCol(sheets, spreadsheetId, dashboardTitle, "D");
  const colMBefore = await readCol(sheets, spreadsheetId, dashboardTitle, "M");
  await fs.writeFile(
    path.join(backupDir, "col_dm_before.json"),
    JSON.stringify({ gid: dashGid, title: dashboardTitle, colD: colDBefore, colM: colMBefore }, null, 2),
  );

  // ---- INVERTED checksum BEFORE (everything EXCEPT col D + col M) ----
  const invBefore = await gridChecksum(sheets, spreadsheetId, dashboardTitle, NON_DM_EXCLUDED);
  await fs.writeFile(
    path.join(backupDir, "inverted_checksum_before.json"),
    JSON.stringify(
      { gid: dashGid, title: dashboardTitle, excludedCols: [...NON_DM_EXCLUDED], sha256: invBefore },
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
          rowsToWrite: rows.map((r) => ({
            rowIndex: r.rowIndex,
            ...(r.verdict != null ? { verdict: r.verdict } : {}),
            ...(r.conv != null ? { conv: r.conv } : {}),
          })),
          touchedD: [...touchedD],
          touchedM: [...touchedM],
          twoColumnAssert: "PASS",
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
  assertTwoColumn(requests, dashGidNum);
  await sheets.spreadsheets.batchUpdate({ spreadsheetId, requestBody: { requests } });

  // ---- INVERTED checksum AFTER — must equal BEFORE (LAYER 2) ----
  const invAfter = await gridChecksum(sheets, spreadsheetId, dashboardTitle, NON_DM_EXCLUDED);
  await fs.writeFile(
    path.join(backupDir, "inverted_checksum_after.json"),
    JSON.stringify({ gid: dashGid, title: dashboardTitle, sha256: invAfter }, null, 2),
  );
  const colDAfter = await readCol(sheets, spreadsheetId, dashboardTitle, "D");
  const colMAfter = await readCol(sheets, spreadsheetId, dashboardTitle, "M");
  await fs.writeFile(
    path.join(backupDir, "col_dm_after.json"),
    JSON.stringify({ gid: dashGid, title: dashboardTitle, colD: colDAfter, colM: colMAfter }, null, 2),
  );

  const nonDmUnchanged = invBefore === invAfter;
  if (!nonDmUnchanged) {
    // REVERT D + M to their pre-write state and exit non-zero LOUDLY.
    console.error(
      `[write_col_dm] INVERTED CHECKSUM CHANGED (before=${invBefore} after=${invAfter}). ` +
        `A non-D/M cell moved — REVERTING col D + col M and aborting.`,
    );
    try {
      await restoreColDm(sheets, spreadsheetId, dashGidNum, colDBefore, colMBefore);
      console.error("[write_col_dm] col D + col M restored from col_dm_before.json.");
    } catch (e) {
      console.error(`[write_col_dm] REVERT FAILED: ${e && e.stack ? e.stack : e}`);
    }
    fail(
      `non-D/M change detected (inverted checksum differs). This must NEVER happen. ` +
        `col D + col M were reverted. Investigate immediately.`,
    );
  }

  // ---- LAYER 3 — col D changed ONLY on verdict rows; col M ONLY on conv rows ----
  let changedD, changedM;
  try {
    changedD = assertPerRowDiff(colDBefore, colDAfter, touchedD, "D");
    changedM = assertPerRowDiff(colMBefore, colMAfter, touchedM, "M");
  } catch (e) {
    console.error(`[write_col_dm] ${e.message} — REVERTING col D + col M.`);
    await restoreColDm(sheets, spreadsheetId, dashGidNum, colDBefore, colMBefore);
    fail("per-row D/M diff failed; col D + col M reverted.");
  }

  process.stdout.write(
    JSON.stringify({
      wrote: true,
      dashboardTitle,
      targetGid: dashGid,
      requestedD: [...touchedD],
      requestedM: [...touchedM],
      changedD,
      changedM,
      nonDmUnchanged: true,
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

  // (a) a GOOD mixed D+M payload builds requests that pass the 2-column assert.
  const goodRows = [
    { rowIndex: 229, conv: 2 }, // TEXRAIL — M only
    { rowIndex: 230, verdict: "WATCH", conv: 2 }, // AWL — both D and M
  ];
  const goodReqs = buildColDmRequests(dashGidNum, goodRows);
  // confirm the D request carries a stringValue, the M request a numberValue.
  const dReq = goodReqs.find((r) => r.updateCells.range.startColumnIndex === COL_D_START);
  const mReq = goodReqs.find((r) => r.updateCells.range.startColumnIndex === COL_M_START);
  log(
    dReq && typeof dReq.updateCells.rows[0].values[0].userEnteredValue.stringValue === "string",
    "verdict builds a stringValue col-D cell",
  );
  log(
    mReq && typeof mReq.updateCells.rows[0].values[0].userEnteredValue.numberValue === "number",
    "conv builds a numberValue col-M cell",
  );
  // confirm fields is userEnteredValue ONLY (locked format preserved) on every request.
  log(
    goodReqs.every((r) => r.updateCells.fields === "userEnteredValue"),
    "every D/M write uses fields:'userEnteredValue' only (locked format untouched)",
  );
  let touchedD, touchedM;
  try {
    ({ touchedD, touchedM } = assertTwoColumn(goodReqs, dashGidNum));
    log(
      touchedD.has(230) && touchedD.size === 1 && touchedM.has(229) && touchedM.has(230) && touchedM.size === 2,
      "good mixed payload passes 2-column assert (touchedD={230}, touchedM={229,230})",
    );
  } catch (e) {
    log(false, `good payload unexpectedly threw: ${e.message}`);
  }

  // (b) fabricated requests on the WRONG columns are REJECTED. col C(2), col E(4), col N(13),
  //     a D..M span [3,13), wrong sheet, multi-row span — each must throw.
  const mkReq = (sc, ec, sheet = dashGidNum, sr = 3, er = 4) => [
    {
      updateCells: {
        range: { sheetId: sheet, startRowIndex: sr, endRowIndex: er, startColumnIndex: sc, endColumnIndex: ec },
        rows: [{ values: [{ userEnteredValue: { stringValue: "x" } }] }],
        fields: "userEnteredValue",
      },
    },
  ];
  const rejects = (reqs, label) => {
    let threw = false;
    try {
      assertTwoColumn(reqs, dashGidNum);
    } catch {
      threw = true;
    }
    log(threw, label);
  };
  rejects(mkReq(2, 3), "fabricated col C (2..3) is REJECTED");
  rejects(mkReq(4, 5), "fabricated col E (4..5) is REJECTED");
  rejects(mkReq(13, 14), "fabricated col N (13..14) is REJECTED");
  rejects(mkReq(COL_D_START, COL_M_END), "fabricated D..M span (3..13) is REJECTED (multi-col)");
  rejects(mkReq(COL_D_START, COL_D_END, 999), "payload on wrong sheetId is REJECTED");
  rejects(mkReq(COL_D_START, COL_D_END, dashGidNum, 3, 5), "multi-row span (3..5) is REJECTED");

  // (c) INVERTED checksum logic: hashing grids that differ ONLY in col D, or ONLY in col M,
  //     yields the SAME inverted checksum (D + M excluded); a change to a NON-excluded decision
  //     column (col N, index 13) yields a DIFFERENT one. (Live price cols + D + M are excluded by
  //     design; col N is NOT excluded so a stray col-N move IS detected — this writer must never
  //     move col N.)
  const mkGrid = (dVal, mVal, nVal) => [
    // cols:  0      1       2    3     4    5    6     7    8     9    10    11    12    13    14   15   16   17   18
    ["Rank", "Stock", "v", dVal, "by", "y", "g6", "z", "i8", "q", "k10", "l11", mVal, nVal, "o", "P", "Q", "R", "s18"],
  ];
  const hashInv = (grid) => {
    const stable = grid.map((row) => row.filter((_, i) => !NON_DM_EXCLUDED.has(i)));
    return crypto.createHash("sha256").update(JSON.stringify(stable)).digest("hex");
  };
  const base = hashInv(mkGrid("AVOID", "1", "N-A"));
  const dOnly = hashInv(mkGrid("WATCH", "1", "N-A")); // col D changed only
  const mOnly = hashInv(mkGrid("AVOID", "2", "N-A")); // col M changed only
  const nChanged = hashInv(mkGrid("AVOID", "1", "N-CHANGED")); // col N = index 13, a decision col
  log(base === dOnly, "inverted checksum IGNORES a col-D-only change (as designed)");
  log(base === mOnly, "inverted checksum IGNORES a col-M-only change (as designed)");
  log(base !== nChanged, "inverted checksum DETECTS a non-D/M decision change (col N)");

  // (d) per-row D diff: an unexpected col-D row change is caught; a targeted one is allowed.
  const dBefore = ["", "", "", "AVOID", "", "keepA", "keepB"];
  const dAfterExpected = ["", "", "", "WATCH", "", "keepA", "keepB"];
  const dAfterRogue = ["", "", "", "WATCH", "", "ROGUE", "keepB"];
  let threw = false;
  let changed;
  try {
    changed = assertPerRowDiff(dBefore, dAfterExpected, new Set([3]), "D");
  } catch {
    threw = true;
  }
  log(!threw && changed.length === 1 && changed[0] === 3, "per-row D diff allows the targeted row change");
  threw = false;
  try {
    assertPerRowDiff(dBefore, dAfterRogue, new Set([3]), "D");
  } catch {
    threw = true;
  }
  log(threw, "per-row D diff REJECTS an un-targeted row change (row 5 rogue)");

  // (e) per-row M diff is INDEPENDENT of D: an M change on a row NOT in touchedM is rejected,
  //     even if that same row was a legitimate D target. (touchedD and touchedM are separate.)
  const mBefore = ["", "", "", "1", "", "1", "1"];
  const mAfterRogue = ["", "", "", "2", "", "1", "1"]; // row 3 M changed but row 3 is NOT in touchedM
  threw = false;
  try {
    assertPerRowDiff(mBefore, mAfterRogue, new Set([229]), "M"); // touchedM = {229}, not 3
  } catch {
    threw = true;
  }
  log(threw, "per-row M diff REJECTS a col-M change on a row only authorised for col D");
  // and ALLOWS an M change on a row that IS in touchedM.
  const mAfterOk = ["", "", "", "1", "", "1", "1"];
  mAfterOk[229] = "2";
  threw = false;
  try {
    assertPerRowDiff(mBefore, mAfterOk, new Set([229]), "M");
  } catch {
    threw = true;
  }
  log(!threw, "per-row M diff ALLOWS a col-M change on an authorised (touchedM) row");

  // (f) the revert request-builder produces ONLY D/M ranges (and they pass the 2-col assert).
  const restoreReqs = [
    ...buildRestoreRequests(dashGidNum, ["", "", "", "AVOID"], COL_D_START, COL_D_END),
    ...buildRestoreRequests(dashGidNum, ["", "", "", "1"], COL_M_START, COL_M_END),
  ];
  threw = false;
  try {
    assertTwoColumn(restoreReqs, dashGidNum);
  } catch {
    threw = true;
  }
  log(!threw, "revert request-builder produces only D/M ranges (passes 2-col assert)");
  // and the restore builder maps a numeric string to numberValue, a word to stringValue.
  // (pick the row-3 request specifically — earlier rows are empty leading cells -> stringValue "")
  const at = (col, rowIndex) =>
    restoreReqs.find(
      (r) => r.updateCells.range.startColumnIndex === col && r.updateCells.range.startRowIndex === rowIndex,
    );
  log(
    at(COL_M_START, 3).updateCells.rows[0].values[0].userEnteredValue.numberValue === 1,
    "restore maps a numeric col-M cell to numberValue",
  );
  log(
    at(COL_D_START, 3).updateCells.rows[0].values[0].userEnteredValue.stringValue === "AVOID",
    "restore maps a word col-D cell to stringValue",
  );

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
  if (!payloadPath) {
    fail("usage: COL_DM_DASHBOARD_WRITE=1 node write_col_dm.mjs <payload.json> [--dry-run] | --self-test");
  }
  const spec = JSON.parse(await fs.readFile(payloadPath, "utf8"));
  await run(spec, dryRun);
}

main().catch((e) => fail(e && e.stack ? e.stack : String(e)));
