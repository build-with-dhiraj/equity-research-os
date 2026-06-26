// write_col_dm.mjs — a THIRD audited exception that writes the LOCKED 🎯 Action Dashboard.
//
// It writes the FOUR grade-derived value columns and NOTHING ELSE, EVER:
//   COLUMN D ("Verdict",            0-indexed col 3)
//   COLUMN E ("Buy below",          0-indexed col 4)   ← grade-derived (frontmatter buy_below)
//   COLUMN H ("Sell",               0-indexed col 7)   ← grade-derived (frontmatter sell_target)
//   COLUMN M ("Conviction/Max-size",0-indexed col 12)
// These are EXACTLY the four cells a Stage-6 re-rank CARRIES byte-for-byte for an existing row
// (multi_insert_dashboard.js copies B,C,D,E,F,G,H,M verbatim; see PR #53). So when a re-grade
// changes verdict / buy_below / sell / conviction, the LOCKED sheet keeps the STALE value until a
// sanctioned single-column writer syncs it. This writer is that path for D + E + H + M. It is the
// exact sibling of write_col_n.mjs (col N) and write_col_l.mjs (col L) and reuses their headless
// OAuth + inverted-checksum idea — but pinned to the FOUR-column allowlist {D, E, H, M}.
//
// WHY E + H WERE ADDED (the gap this closes)
//   There was already a sanctioned writer for D/M (this file, formerly D/M-only) driven by
//   sync_col_dm.py, but NONE for the grade-derived value columns E (buy_below) and H (sell).
//   82_rerank_guard CARRIES col-E (idx 4, read as buy_below/iv_base) and col-H (idx 7, sell)
//   byte-for-byte; its ticker-keyed checksum asserts only (verdict, conv, iv_base) — and iv_base
//   is verified PRE-write against the order file, never re-derived from the after-grid — so E/H
//   are NOT rank inputs and a re-rank never re-syncs them. They drift stale (e.g. GODREJIND
//   re-graded AVOID→WATCH: dossier buy_below ₹554 / sell ₹1,421, but the live sheet showed col-E
//   ₹354 / col-H ₹1,061). E/H are not in the rank key (rank = verdict_order, -conv, -mos; mos
//   frozen at grade time) → syncing them needs NO re-rank.
//
// CONTRACT
//   COL_DM_DASHBOARD_WRITE=1 node write_col_dm.mjs <payload.json>   # LIVE write (arming flag REQUIRED)
//   node write_col_dm.mjs <payload.json> --dry-run                  # backup+asserts, NO write (no flag needed)
//   node write_col_dm.mjs --self-test                               # temp/mock, NO live sheet (no flag needed)
//   payload.json: { spreadsheetId, dashboardGid, rows:[{rowIndex, verdict?, conv?, buyBelow?, sell?}], backupDir }
//     spreadsheetId : the workbook id
//     dashboardGid  : the 🎯 Action Dashboard gid — the ONLY tab this writer touches, cols D/E/H/M only
//     rows          : [{rowIndex (0-based grid row), verdict? (string), conv? (number),
//                       buyBelow? (number), sell? (number|string)}].
//                     Each row writes col D iff `verdict` present, col E iff `buyBelow` present,
//                     col H iff `sell` present, col M iff `conv` present. AT LEAST ONE of the four
//                     per row. Mixed rows allowed (any subset). No other column is ever named,
//                     built, or written.
//     backupDir     : dir for col_dehm_before.json + before/after checksums
//
//   COL-H "DON'T SELL" SPECIAL CASE (replicates lib/dashboard-format.js valueFor case 7 EXACTLY):
//     col H is written as the STRING "DON'T SELL" when the row's `verdict` === "FOREVER" OR its
//     `sell` is a string containing "DON" (case-insensitive); otherwise as {numberValue:Number(sell)}.
//     The writer resolves this itself from (verdict, sell) on the payload row — so the col-H
//     business rule lives beside the other value-building logic and the self-test is self-contained.
//     (verdict is already on the row for col D; an H-only FOREVER row may carry verdict purely to
//     drive this rule even when col D is in-sync — the Python driver includes it when needed.)
//
// LIVE-WRITE ARMING SWITCH
//   Because D/E/H/M are visible decision/value cells on the LOCKED dashboard, a LIVE write
//   additionally requires the env flag COL_DM_DASHBOARD_WRITE === "1" (ONE gate for the whole
//   D/E/H/M write). --dry-run and --self-test never write and so do NOT require the flag.
//   (Mirrors write_col_l's COL_L_DASHBOARD_WRITE arming switch.)
//
// THE THREE SAFETY LAYERS (defense in depth) — identical shape to write_col_n.mjs / write_col_l.mjs
//   (1) STRICT 4-COLUMN ASSERT — every updateCells request is built with a single-row span on
//       EXACTLY ONE of col D ([3,4)), col E ([4,5)), col H ([7,8)) or col M ([12,13)) and
//       sheetId===dashboardGid, and these are HARD-ASSERTED again immediately before the
//       batchUpdate. A request that ranges any OTHER column (e.g. col C, col N), a multi-column
//       span (e.g. D..M [3,13)), any other sheet, or more than one row, throws BEFORE any network
//       write and refuses ALL writes.
//   (2) INVERTED CHECKSUM — a sha256 of the dashboard grid with cols D(3)+E(4)+H(7)+M(12) ADDED to
//       the live-price excluded set is snapshotted BEFORE and AFTER the write. Excluded set =
//       {3,4,6,7,8,10,11,12,18} (live price cols G=6,I=8,K=10,L=11,S=18 PLUS the four written cols
//       D=3,E=4,H=7,M=12). Because the four written cols + live cols are excluded, this checksum
//       covers EVERYTHING EXCEPT them. It MUST be byte-identical after the write — proving nothing
//       but D/E/H/M (and the live ticks) moved. Col N (13) is NON-excluded, so a stray col-N change
//       STILL trips it (correct — this writer must never move col N). If it differs we REVERT
//       D+E+H+M and exit non-zero loudly.
//   (3) PER-ROW PER-COLUMN DIFF — D, E, H and M are each read BEFORE and AFTER; we assert col D
//       changed ONLY on rows whose payload carried a verdict (touchedD), col E ONLY on buyBelow
//       rows (touchedE), col H ONLY on sell rows (touchedH), col M ONLY on conv rows (touchedM),
//       and none changed on any other row. Each column's per-row diff is INDEPENDENT.
//
//   BACKUP FIRST: 'D1:D2000' + 'E1:E2000' + 'H1:H2000' + 'M1:M2000' (FORMULA render) are dumped to
//   backupDir/col_dehm_before.json before any write, so a revert is always possible. The revert
//   restores ALL FOUR columns from the pre-write backup. col_dehm_after.json is dumped after.
//
//   FORMAT PRESERVATION: D/E/H/M formatting is LOCKED (owned by lock-dashboard-style.js) and must
//   not change. In particular cols E + H carry a ₹ numberFormat ("₹#,##0", set by
//   buildRowCells for cols 4..7). Each write sets fields:"userEnteredValue" ONLY, so the value
//   changes and the userEnteredFormat (incl. the ₹ pattern) is left exactly as-is on the sheet
//   (matches how the re-rank CARRIES D/E/H/M). Verdict + the col-H DON'T-SELL string are written as
//   {stringValue}; conv, buyBelow + a numeric sell as {numberValue}.
//
// Prints a JSON result to stdout.

import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
import crypto from "node:crypto";

const ROOT = path.dirname(new URL(import.meta.url).pathname);

// 0-indexed grid columns this writer may write. The ONLY columns, EVER. (start inclusive, end excl)
const COLS = {
  D: { start: 3, end: 4 },   // Verdict
  E: { start: 4, end: 5 },   // Buy below (grade-derived)
  H: { start: 7, end: 8 },   // Sell      (grade-derived)
  M: { start: 12, end: 13 }, // Conviction / Max-size
};
// quick membership: a [start,end) span is one of the four allowed single-column spans.
const ALLOWED_SPANS = Object.values(COLS); // [{3,4},{4,5},{7,8},{12,13}]

// Live/auto-recomputing price cols excluded from the gridChecksum (mirrors write_col_n.mjs):
// G=6, I=8, K=10, L=11, S=18. The INVERTED checksum ALSO excludes the four WRITTEN cols
// D(3)+E(4)+H(7)+M(12), so the backstop covers everything-but-{D,E,H,M}-and-live-cols.
// NOTE: col N (13) is NOT excluded here, so a stray col-N change WOULD trip this checksum
// (correct — this writer must never move col N).
const LIVE_COLS = [6, 8, 10, 11, 18];
const WRITTEN_COLS = [COLS.D.start, COLS.E.start, COLS.H.start, COLS.M.start]; // [3,4,7,12]
const NON_WRITTEN_EXCLUDED = new Set([...LIVE_COLS, ...WRITTEN_COLS]); // {3,4,6,7,8,10,11,12,18}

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
// excludeCols = NON_WRITTEN_EXCLUDED this is the INVERTED checksum: it hashes every column EXCEPT
// the four written cols D/E/H/M (and the live price cols), so any change outside D/E/H/M is
// detected while a GOOGLEFINANCE tick or our own D/E/H/M write does not trip it.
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

// The col-H value resolver — replicates lib/dashboard-format.js valueFor case 7 EXACTLY:
//   FOREVER verdict OR a "DON"-ish sell string  -> {stringValue:"DON'T SELL"}
//   else                                         -> {numberValue:Number(sell)}
// Exported-by-name only for the self-test (module is run as a script; not imported elsewhere).
function colHValue(sell, verdict) {
  const isDontSell =
    (typeof sell === "string" && sell.toUpperCase().includes("DON")) ||
    verdict === "FOREVER";
  return isDontSell ? { stringValue: "DON'T SELL" } : { numberValue: Number(sell) };
}

// Build the col-D/E/H/M-ONLY updateCells requests. This is the ONLY place requests are built; it
// can physically only emit col-D/E/H/M single-row ranges. Per row it emits a request per present
// field: D iff `verdict`, E iff `buyBelow`, H iff `sell`, M iff `conv`. fields is
// "userEnteredValue" ONLY so the LOCKED cell FORMAT (incl. the ₹ numberFormat on E/H) is untouched.
function buildColDehmRequests(dashGidNum, rows) {
  const reqs = [];
  const mk = (rowIndex, col, uev) => ({
    updateCells: {
      range: {
        sheetId: dashGidNum,
        startRowIndex: rowIndex,
        endRowIndex: rowIndex + 1,
        startColumnIndex: col.start,
        endColumnIndex: col.end,
      },
      rows: [{ values: [{ userEnteredValue: uev }] }],
      fields: "userEnteredValue",
    },
  });
  for (const { rowIndex, verdict, conv, buyBelow, sell } of rows) {
    if (verdict != null) reqs.push(mk(rowIndex, COLS.D, { stringValue: String(verdict) }));
    if (buyBelow != null) reqs.push(mk(rowIndex, COLS.E, { numberValue: Number(buyBelow) }));
    if (sell != null) reqs.push(mk(rowIndex, COLS.H, colHValue(sell, verdict)));
    if (conv != null) reqs.push(mk(rowIndex, COLS.M, { numberValue: Number(conv) }));
  }
  return reqs;
}

// LAYER 1 — hard 4-column / single-sheet / single-row assert over a built request list. Throws on
// the FIRST violation. Returns {touchedD, touchedE, touchedH, touchedM}: the sets of rowIndexes the
// write will touch in cols D/E/H/M respectively.
function assertWritableColumns(requests, dashGidNum) {
  const touched = { D: new Set(), E: new Set(), H: new Set(), M: new Set() };
  for (const req of requests) {
    const uc = req.updateCells;
    if (!uc) throw new Error(`non-updateCells request present: ${JSON.stringify(Object.keys(req))}`);
    const r = uc.range || {};
    const key = Object.keys(COLS).find(
      (k) => r.startColumnIndex === COLS[k].start && r.endColumnIndex === COLS[k].end,
    );
    if (!key) {
      throw new Error(
        `COLUMN ASSERT FAILED: range cols [${r.startColumnIndex},${r.endColumnIndex}) is none of ` +
          `col D [3,4) / col E [4,5) / col H [7,8) / col M [12,13). Refusing ALL writes.`,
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
    touched[key].add(r.startRowIndex);
  }
  return { touchedD: touched.D, touchedE: touched.E, touchedH: touched.H, touchedM: touched.M };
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

// Revert helper — rewrite one column verbatim from its before-array. A saved cell starting with
// "=" is restored as a formulaValue; a numeric string as a numberValue; anything else (incl. empty)
// as a stringValue. The column span is asserted before sending.
function buildRestoreRequests(dashGidNum, beforeArr, col) {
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
          startColumnIndex: col.start,
          endColumnIndex: col.end,
        },
        rows: [{ values: [{ userEnteredValue: uev }] }],
        fields: "userEnteredValue",
      },
    };
  });
}

async function restoreColDehm(sheets, spreadsheetId, dashGidNum, before) {
  const reqs = [
    ...buildRestoreRequests(dashGidNum, before.D, COLS.D),
    ...buildRestoreRequests(dashGidNum, before.E, COLS.E),
    ...buildRestoreRequests(dashGidNum, before.H, COLS.H),
    ...buildRestoreRequests(dashGidNum, before.M, COLS.M),
  ];
  // The restore itself is still D/E/H/M-only — assert before sending.
  assertWritableColumns(reqs, dashGidNum);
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
        (r.verdict == null && r.conv == null && r.buyBelow == null && r.sell == null) ||
        (r.verdict != null && typeof r.verdict !== "string") ||
        (r.conv != null && typeof r.conv !== "number") ||
        (r.buyBelow != null && typeof r.buyBelow !== "number") ||
        (r.sell != null && !(typeof r.sell === "number" || typeof r.sell === "string")),
    )
  ) {
    fail(
      "every row must be {rowIndex:int, verdict?:string, conv?:number, buyBelow?:number, " +
        "sell?:number|string} with at least one of verdict/conv/buyBelow/sell",
    );
  }

  // LIVE-WRITE ARMING SWITCH — refuse a live write unless explicitly armed.
  if (!dryRun && process.env.COL_DM_DASHBOARD_WRITE !== "1") {
    fail(
      "live write to col D/E/H/M is NOT armed. Set COL_DM_DASHBOARD_WRITE=1 to perform the write, " +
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

  // ---- build the D/E/H/M-ONLY requests + LAYER 1 assert (before any network write) ----
  const requests = buildColDehmRequests(dashGidNum, rows);
  const { touchedD, touchedE, touchedH, touchedM } = assertWritableColumns(requests, dashGidNum);

  // ---- BACKUP first: dump col D + E + H + M (FORMULA) before anything ----
  const before = {
    D: await readCol(sheets, spreadsheetId, dashboardTitle, "D"),
    E: await readCol(sheets, spreadsheetId, dashboardTitle, "E"),
    H: await readCol(sheets, spreadsheetId, dashboardTitle, "H"),
    M: await readCol(sheets, spreadsheetId, dashboardTitle, "M"),
  };
  await fs.writeFile(
    path.join(backupDir, "col_dehm_before.json"),
    JSON.stringify(
      { gid: dashGid, title: dashboardTitle, colD: before.D, colE: before.E, colH: before.H, colM: before.M },
      null,
      2,
    ),
  );

  // ---- INVERTED checksum BEFORE (everything EXCEPT col D + E + H + M and the live cols) ----
  const invBefore = await gridChecksum(sheets, spreadsheetId, dashboardTitle, NON_WRITTEN_EXCLUDED);
  await fs.writeFile(
    path.join(backupDir, "inverted_checksum_before.json"),
    JSON.stringify(
      { gid: dashGid, title: dashboardTitle, excludedCols: [...NON_WRITTEN_EXCLUDED], sha256: invBefore },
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
            ...(r.buyBelow != null ? { buyBelow: r.buyBelow } : {}),
            ...(r.sell != null ? { sell: r.sell } : {}),
            ...(r.conv != null ? { conv: r.conv } : {}),
          })),
          touchedD: [...touchedD],
          touchedE: [...touchedE],
          touchedH: [...touchedH],
          touchedM: [...touchedM],
          columnAssert: "PASS",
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
  assertWritableColumns(requests, dashGidNum);
  await sheets.spreadsheets.batchUpdate({ spreadsheetId, requestBody: { requests } });

  // ---- INVERTED checksum AFTER — must equal BEFORE (LAYER 2) ----
  const invAfter = await gridChecksum(sheets, spreadsheetId, dashboardTitle, NON_WRITTEN_EXCLUDED);
  await fs.writeFile(
    path.join(backupDir, "inverted_checksum_after.json"),
    JSON.stringify({ gid: dashGid, title: dashboardTitle, sha256: invAfter }, null, 2),
  );
  const after = {
    D: await readCol(sheets, spreadsheetId, dashboardTitle, "D"),
    E: await readCol(sheets, spreadsheetId, dashboardTitle, "E"),
    H: await readCol(sheets, spreadsheetId, dashboardTitle, "H"),
    M: await readCol(sheets, spreadsheetId, dashboardTitle, "M"),
  };
  await fs.writeFile(
    path.join(backupDir, "col_dehm_after.json"),
    JSON.stringify(
      { gid: dashGid, title: dashboardTitle, colD: after.D, colE: after.E, colH: after.H, colM: after.M },
      null,
      2,
    ),
  );

  const nonWrittenUnchanged = invBefore === invAfter;
  if (!nonWrittenUnchanged) {
    // REVERT D + E + H + M to their pre-write state and exit non-zero LOUDLY.
    console.error(
      `[write_col_dm] INVERTED CHECKSUM CHANGED (before=${invBefore} after=${invAfter}). ` +
        `A non-D/E/H/M cell moved — REVERTING col D + E + H + M and aborting.`,
    );
    try {
      await restoreColDehm(sheets, spreadsheetId, dashGidNum, before);
      console.error("[write_col_dm] col D + E + H + M restored from col_dehm_before.json.");
    } catch (e) {
      console.error(`[write_col_dm] REVERT FAILED: ${e && e.stack ? e.stack : e}`);
    }
    fail(
      `non-D/E/H/M change detected (inverted checksum differs). This must NEVER happen. ` +
        `col D + E + H + M were reverted. Investigate immediately.`,
    );
  }

  // ---- LAYER 3 — per-column per-row diff (each column independent) ----
  let changedD, changedE, changedH, changedM;
  try {
    changedD = assertPerRowDiff(before.D, after.D, touchedD, "D");
    changedE = assertPerRowDiff(before.E, after.E, touchedE, "E");
    changedH = assertPerRowDiff(before.H, after.H, touchedH, "H");
    changedM = assertPerRowDiff(before.M, after.M, touchedM, "M");
  } catch (e) {
    console.error(`[write_col_dm] ${e.message} — REVERTING col D + E + H + M.`);
    await restoreColDehm(sheets, spreadsheetId, dashGidNum, before);
    fail("per-row D/E/H/M diff failed; col D + E + H + M reverted.");
  }

  process.stdout.write(
    JSON.stringify({
      wrote: true,
      dashboardTitle,
      targetGid: dashGid,
      requestedD: [...touchedD],
      requestedE: [...touchedE],
      requestedH: [...touchedH],
      requestedM: [...touchedM],
      changedD,
      changedE,
      changedH,
      changedM,
      // back-compat field name kept so existing confirm checks (sync_col_dm.call_writer) pass:
      nonDmUnchanged: true,
      nonWrittenUnchanged: true,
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

  // (a) a GOOD mixed payload builds requests that pass the 4-column assert + correct cell types.
  const goodRows = [
    { rowIndex: 229, conv: 2 }, // M only
    { rowIndex: 230, verdict: "WATCH", conv: 1, buyBelow: 554, sell: 1421 }, // D+M+E+H (GODREJIND-shape)
    { rowIndex: 231, verdict: "FOREVER", sell: "DON'T SELL" }, // D + H DON'T-SELL string
    { rowIndex: 232, verdict: "FOREVER", buyBelow: 4000, sell: 9999 }, // FOREVER verdict forces H string
  ];
  const goodReqs = buildColDehmRequests(dashGidNum, goodRows);
  const reqAt = (col, rowIndex) =>
    goodReqs.find(
      (r) => r.updateCells.range.startColumnIndex === col.start && r.updateCells.range.startRowIndex === rowIndex,
    );
  // D -> stringValue, M -> numberValue, E -> numberValue
  log(
    typeof reqAt(COLS.D, 230).updateCells.rows[0].values[0].userEnteredValue.stringValue === "string",
    "verdict builds a stringValue col-D cell",
  );
  log(
    typeof reqAt(COLS.M, 229).updateCells.rows[0].values[0].userEnteredValue.numberValue === "number",
    "conv builds a numberValue col-M cell",
  );
  log(
    reqAt(COLS.E, 230).updateCells.rows[0].values[0].userEnteredValue.numberValue === 554,
    "buyBelow builds a numberValue col-E cell (=554)",
  );
  // H numeric branch: WATCH + numeric sell -> numberValue
  log(
    reqAt(COLS.H, 230).updateCells.rows[0].values[0].userEnteredValue.numberValue === 1421,
    "sell (WATCH, numeric) builds a numberValue col-H cell (=1421)",
  );
  // H DON'T-SELL branch via a "DON"-ish STRING sell
  log(
    reqAt(COLS.H, 231).updateCells.rows[0].values[0].userEnteredValue.stringValue === "DON'T SELL",
    "sell='DON\\'T SELL' string builds the col-H DON'T-SELL stringValue",
  );
  // H DON'T-SELL branch via FOREVER verdict even though sell is a NUMBER
  log(
    reqAt(COLS.H, 232).updateCells.rows[0].values[0].userEnteredValue.stringValue === "DON'T SELL",
    "FOREVER verdict forces col-H DON'T-SELL even with a numeric sell",
  );
  // colHValue replicates valueFor case 7 exactly (unit-level)
  log(colHValue(1421, "WATCH").numberValue === 1421, "colHValue: WATCH+numeric -> numberValue");
  log(colHValue(9999, "FOREVER").stringValue === "DON'T SELL", "colHValue: FOREVER -> DON'T SELL");
  log(colHValue("don't sell", "AVOID").stringValue === "DON'T SELL", "colHValue: DON-ish string -> DON'T SELL");
  // confirm fields is userEnteredValue ONLY (locked ₹ format preserved) on every request.
  log(
    goodReqs.every((r) => r.updateCells.fields === "userEnteredValue"),
    "every D/E/H/M write uses fields:'userEnteredValue' only (locked ₹ format untouched)",
  );
  let touchedD, touchedE, touchedH, touchedM;
  try {
    ({ touchedD, touchedE, touchedH, touchedM } = assertWritableColumns(goodReqs, dashGidNum));
    log(
      touchedD.has(230) && touchedD.has(231) && touchedD.has(232) && touchedD.size === 3,
      "good payload 4-col assert: touchedD={230,231,232}",
    );
    log(touchedM.has(229) && touchedM.has(230) && touchedM.size === 2, "touchedM={229,230}");
    log(touchedE.has(230) && touchedE.has(232) && touchedE.size === 2, "touchedE={230,232}");
    log(touchedH.has(230) && touchedH.has(231) && touchedH.has(232) && touchedH.size === 3, "touchedH={230,231,232}");
  } catch (e) {
    log(false, `good payload unexpectedly threw: ${e.message}`);
  }

  // (b) fabricated requests on the WRONG columns are REJECTED. col C(2), col F(5), col G(6),
  //     col N(13), a D..M span [3,13), wrong sheet, multi-row span — each must throw.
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
      assertWritableColumns(reqs, dashGidNum);
    } catch {
      threw = true;
    }
    log(threw, label);
  };
  rejects(mkReq(2, 3), "fabricated col C (2..3) is REJECTED");
  rejects(mkReq(5, 6), "fabricated col F (5..6) is REJECTED");
  rejects(mkReq(6, 7), "fabricated col G (6..7, live price) is REJECTED");
  rejects(mkReq(13, 14), "fabricated col N (13..14) is REJECTED");
  rejects(mkReq(COLS.D.start, COLS.M.end), "fabricated D..M span (3..13) is REJECTED (multi-col)");
  rejects(mkReq(COLS.E.start, COLS.H.end), "fabricated E..H span (4..8) is REJECTED (multi-col)");
  rejects(mkReq(COLS.D.start, COLS.D.end, 999), "payload on wrong sheetId is REJECTED");
  rejects(mkReq(COLS.D.start, COLS.D.end, dashGidNum, 3, 5), "multi-row span (3..5) is REJECTED");
  // each of the four allowed single-col spans is ACCEPTED
  for (const [k, col] of Object.entries(COLS)) {
    let accepted = true;
    try {
      assertWritableColumns(mkReq(col.start, col.end), dashGidNum);
    } catch {
      accepted = false;
    }
    log(accepted, `allowed single-col span col ${k} [${col.start},${col.end}) is ACCEPTED`);
  }

  // (c) INVERTED checksum logic: hashing grids that differ ONLY in col D / E / H / M yields the
  //     SAME inverted checksum (those four + live cols excluded); a change to a NON-excluded
  //     decision column (col N, index 13) yields a DIFFERENT one.
  const mkGrid = (dVal, eVal, hVal, mVal, nVal) => [
    // cols:  0      1       2    3     4     5    6     7     8     9    10     11    12    13    14   15   16   17   18
    ["Rank", "Stk", "co", dVal, eVal, "y", "g6", hVal, "i8", "q", "k10", "l11", mVal, nVal, "o", "P", "Q", "R", "s18"],
  ];
  const hashInv = (grid) => {
    const stable = grid.map((row) => row.filter((_, i) => !NON_WRITTEN_EXCLUDED.has(i)));
    return crypto.createHash("sha256").update(JSON.stringify(stable)).digest("hex");
  };
  const base = hashInv(mkGrid("AVOID", "354", "1061", "1", "N-A"));
  const dOnly = hashInv(mkGrid("WATCH", "354", "1061", "1", "N-A")); // col D changed only
  const eOnly = hashInv(mkGrid("AVOID", "554", "1061", "1", "N-A")); // col E changed only
  const hOnly = hashInv(mkGrid("AVOID", "354", "1421", "1", "N-A")); // col H changed only
  const mOnly = hashInv(mkGrid("AVOID", "354", "1061", "2", "N-A")); // col M changed only
  const allFour = hashInv(mkGrid("WATCH", "554", "1421", "1", "N-A")); // D+E+H changed (GODREJIND)
  const nChanged = hashInv(mkGrid("AVOID", "354", "1061", "1", "N-CHANGED")); // col N = index 13
  log(base === dOnly, "inverted checksum IGNORES a col-D-only change (as designed)");
  log(base === eOnly, "inverted checksum IGNORES a col-E-only change (as designed)");
  log(base === hOnly, "inverted checksum IGNORES a col-H-only change (as designed)");
  log(base === mOnly, "inverted checksum IGNORES a col-M-only change (as designed)");
  log(base === allFour, "inverted checksum IGNORES a combined D+E+H change (GODREJIND-shape)");
  log(base !== nChanged, "inverted checksum DETECTS a non-D/E/H/M decision change (col N)");

  // (d) per-row diff is INDEPENDENT per column. A change on a row authorised for col E must NOT be
  //     accepted as a col-H change, and vice versa; an un-targeted change is rejected.
  // col E: targeted row 5 allowed; un-targeted row 6 rejected.
  const eBefore = ["", "", "", "", "", "354", "354"];
  const eAfterOk = ["", "", "", "", "", "554", "354"];     // row 5 changed (authorised)
  const eAfterRogue = ["", "", "", "", "", "554", "999"];  // row 6 also changed (NOT authorised)
  let threw = false;
  let changed;
  try {
    changed = assertPerRowDiff(eBefore, eAfterOk, new Set([5]), "E");
  } catch {
    threw = true;
  }
  log(!threw && changed.length === 1 && changed[0] === 5, "per-row E diff allows the targeted row change");
  threw = false;
  try {
    assertPerRowDiff(eBefore, eAfterRogue, new Set([5]), "E");
  } catch {
    threw = true;
  }
  log(threw, "per-row E diff REJECTS an un-targeted row change (row 6 rogue)");

  // col H independence: an H change on a row only authorised for col E is rejected.
  const hBefore = ["", "", "", "", "", "1061", "1061"];
  const hAfterRogue = ["", "", "", "", "", "1421", "1061"]; // row 5 H changed, but touchedH does NOT include 5
  threw = false;
  try {
    assertPerRowDiff(hBefore, hAfterRogue, new Set([7]), "H"); // touchedH = {7}, not 5
  } catch {
    threw = true;
  }
  log(threw, "per-row H diff REJECTS a col-H change on a row only authorised for col E (independence)");
  // and ALLOWS an H change on a row that IS in touchedH.
  const hAfterOk = ["", "", "", "", "", "1061", "1061"];
  hAfterOk[7] = "1421";
  threw = false;
  try {
    assertPerRowDiff(hBefore, hAfterOk, new Set([7]), "H");
  } catch {
    threw = true;
  }
  log(!threw, "per-row H diff ALLOWS a col-H change on an authorised (touchedH) row");

  // (e) the revert request-builder produces ONLY D/E/H/M ranges (and they pass the 4-col assert),
  //     and maps numeric strings to numberValue, words to stringValue.
  const restoreReqs = [
    ...buildRestoreRequests(dashGidNum, ["", "", "", "AVOID"], COLS.D),
    ...buildRestoreRequests(dashGidNum, ["", "", "", "", "354"], COLS.E),
    ...buildRestoreRequests(dashGidNum, ["", "", "", "", "", "", "", "1061"], COLS.H),
    ...buildRestoreRequests(dashGidNum, ["", "", "", "1"], COLS.M),
  ];
  threw = false;
  try {
    assertWritableColumns(restoreReqs, dashGidNum);
  } catch {
    threw = true;
  }
  log(!threw, "revert request-builder produces only D/E/H/M ranges (passes 4-col assert)");
  const at = (col, rowIndex) =>
    restoreReqs.find(
      (r) => r.updateCells.range.startColumnIndex === col.start && r.updateCells.range.startRowIndex === rowIndex,
    );
  log(
    at(COLS.E, 4).updateCells.rows[0].values[0].userEnteredValue.numberValue === 354,
    "restore maps a numeric col-E cell to numberValue",
  );
  log(
    at(COLS.H, 7).updateCells.rows[0].values[0].userEnteredValue.numberValue === 1061,
    "restore maps a numeric col-H cell to numberValue",
  );
  log(
    at(COLS.D, 3).updateCells.rows[0].values[0].userEnteredValue.stringValue === "AVOID",
    "restore maps a word col-D cell to stringValue",
  );
  // a carried col-H "DON'T SELL" string restores as a stringValue (not coerced to a number).
  const restoreH = buildRestoreRequests(dashGidNum, ["", "", "", "", "", "", "", "DON'T SELL"], COLS.H);
  log(
    restoreH[7].updateCells.rows[0].values[0].userEnteredValue.stringValue === "DON'T SELL",
    "restore maps a col-H DON'T-SELL string to stringValue (not a number)",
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
