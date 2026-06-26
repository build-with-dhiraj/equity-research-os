/**
 * Phase 5 unit test harness — LOCAL ONLY, zero Sheets API calls.
 *
 * Asserts on pure functions from lib/dashboard-format.js using mock data.
 *
 * Run: node test/phase5.test.mjs
 */
import { strict as assert } from "node:assert";
import {
  DATA_MAX_ROWS,
  HEADER_ROWS,
  valueFor,
  buildRowCells,
  assertNoTooHard,
} from "../lib/dashboard-format.js";

let passed = 0;
let failed = 0;

function test(name, fn) {
  try {
    fn();
    console.log(`  PASS  ${name}`);
    passed++;
  } catch (err) {
    console.error(`  FAIL  ${name}`);
    console.error(`         ${err.message}`);
    failed++;
  }
}

// ---------------------------------------------------------------------------
// E3 — exchange-aware GOOGLEFINANCE formula in col 6
// ---------------------------------------------------------------------------
console.log("\n--- E3: exchange-aware formula ---");

test("buildNewRow with exch=BOM produces BOM:TECHNVI in GOOGLEFINANCE formula", () => {
  const p = {
    rank: 1,
    row: 4,
    ticker: "TECHNVI",
    symbol: "TECHNVI",
    company: "Techno Electric & Engineering",
    verdict: "WATCH",
    buyBelow: 100,
    avgCost: null,
    sell: 200,
    maxSize: "<=4%",
    conv: 3,
    why: "test",
    priceFallback: 150,
    exch: "BOM",            // BSE-only ticker
    colBFormula: null,
  };
  const col6 = valueFor(6, p);
  assert.ok(col6.formulaValue, "col 6 should produce a formulaValue");
  assert.ok(
    col6.formulaValue.includes("BOM:TECHNVI"),
    `formula should contain BOM:TECHNVI but got: ${col6.formulaValue}`
  );
  assert.ok(
    !col6.formulaValue.includes("NSE:TECHNVI"),
    "formula must NOT contain NSE:TECHNVI for a BOM ticker"
  );
});

test("buildNewRow with exch=NSE (default) produces NSE: prefix", () => {
  const p = {
    rank: 2, row: 5, ticker: "HDFCBANK", symbol: "HDFCBANK", company: "HDFC Bank",
    verdict: "WATCH", buyBelow: 1500, avgCost: null, sell: 2200, maxSize: "<=10%",
    conv: 5, why: "test", priceFallback: 1800, exch: "NSE", colBFormula: null,
  };
  const col6 = valueFor(6, p);
  assert.ok(col6.formulaValue.includes("NSE:HDFCBANK"), `got: ${col6.formulaValue}`);
});

test("sparkline (col 11) also uses exch field for BOM ticker", () => {
  const p = {
    rank: 1, row: 4, ticker: "TECHNVI", symbol: "TECHNVI", company: "Test",
    verdict: "WATCH", buyBelow: 100, avgCost: null, sell: 200, maxSize: "<=4%",
    conv: 3, why: "test", priceFallback: 150, exch: "BOM", colBFormula: null,
  };
  const col11 = valueFor(11, p);
  assert.ok(col11.formulaValue.includes("BOM:TECHNVI"), `sparkline got: ${col11.formulaValue}`);
});

// ---------------------------------------------------------------------------
// E2 — preserve existing HYPERLINK formula in col B
// ---------------------------------------------------------------------------
console.log("\n--- E2: preserve HYPERLINK formula ---");

test("col B with colBFormula set outputs formulaValue (not stringValue)", () => {
  const formula = '=HYPERLINK("https://example.com/article","IGI")';
  const p = {
    rank: 1, row: 4, ticker: "IGI", symbol: "IGI", company: "IGI Ltd",
    verdict: "FOREVER", buyBelow: 500, avgCost: 400, sell: "DON'T SELL", maxSize: "<=20%",
    conv: 7, why: "test", priceFallback: 600, exch: "NSE", colBFormula: formula,
  };
  const col1 = valueFor(1, p);
  assert.ok(col1.formulaValue, "should produce formulaValue when colBFormula is set");
  assert.equal(col1.formulaValue, formula, "formulaValue should be the original HYPERLINK formula");
  assert.equal(col1.stringValue, undefined, "stringValue should NOT be set");
});

test("col B with no colBFormula outputs stringValue (plain ticker)", () => {
  const p = {
    rank: 1, row: 4, ticker: "CAMS", symbol: "CAMS", company: "CAMS Ltd",
    verdict: "FOREVER", buyBelow: 2000, avgCost: 1800, sell: "DON'T SELL", maxSize: "<=20%",
    conv: 7, why: "test", priceFallback: 2100, exch: "NSE", colBFormula: null,
  };
  const col1 = valueFor(1, p);
  assert.equal(col1.stringValue, "CAMS", `should be plain ticker, got: ${JSON.stringify(col1)}`);
  assert.equal(col1.formulaValue, undefined, "formulaValue should NOT be set for plain ticker");
});

test("col B with colBFormula that is a plain string (no = prefix) outputs stringValue", () => {
  const p = {
    rank: 1, row: 4, ticker: "XYZ", symbol: "XYZ", company: "XYZ Ltd",
    verdict: "WATCH", buyBelow: 100, avgCost: null, sell: 200, maxSize: "<=4%",
    conv: 3, why: "test", priceFallback: 150, exch: "NSE",
    colBFormula: "XYZ", // not a formula (no = prefix)
  };
  const col1 = valueFor(1, p);
  // "XYZ" doesn't start with "=" so it should fall through to plain ticker
  assert.equal(col1.stringValue, "XYZ");
});

// ---------------------------------------------------------------------------
// Column-map — M/N/O/P land in their true LOCKED columns (regression for the
// valueFor cases 12-15 drift). True layout: M(12)=Conv, N(13)=Why, O(14)=Dossier
// view HYPERLINK, P(15)=null (P/Q/R filled by sync_dashboard_extras.js, not here).
// ---------------------------------------------------------------------------
console.log("\n--- Column-map: M/N/O/P ---");

test("buildRowCells places conv@M(12), why@N(13), dossier@O(14), null@P(15)", () => {
  const p = {
    rank: 9, row: 13, ticker: "IGI", symbol: "IGI", company: "IGI Ltd",
    verdict: "FOREVER", buyBelow: 500, avgCost: 400, sell: "DON'T SELL",
    conv: 7, why: "durable trust-franchise moat", priceFallback: 600,
    exch: "NSE", colBFormula: null,
  };
  const cells = buildRowCells(p);

  // M (12) — Conv as a numberValue
  assert.deepEqual(cells[12].userEnteredValue, { numberValue: 7 },
    `M(12) should be {numberValue:7}, got: ${JSON.stringify(cells[12].userEnteredValue)}`);

  // N (13) — Why as a stringValue, WRAP'd
  assert.deepEqual(cells[13].userEnteredValue, { stringValue: "durable trust-franchise moat" },
    `N(13) should be the why stringValue, got: ${JSON.stringify(cells[13].userEnteredValue)}`);
  assert.equal(cells[13].userEnteredFormat.wrapStrategy, "WRAP",
    "N(13) Why must be WRAP'd");

  // O (14) — Dossier view HYPERLINK into the Deep tab at rank+1
  assert.ok(cells[14].userEnteredValue.formulaValue,
    "O(14) should be a formulaValue (HYPERLINK)");
  assert.equal(
    cells[14].userEnteredValue.formulaValue,
    '=HYPERLINK("#gid=508986127&range=A10","view")',
    `O(14) should be the view HYPERLINK at A${p.rank + 1}, got: ${cells[14].userEnteredValue.formulaValue}`
  );

  // P (15) — NOT written by the builder (sync_dashboard_extras.js owns P/Q/R)
  assert.equal(cells[15].userEnteredValue, undefined,
    `P(15) must be unwritten by the builder, got: ${JSON.stringify(cells[15].userEnteredValue)}`);
});

test("valueFor map: M=conv, N=why, O=HYPERLINK, P=null (direct)", () => {
  const p = {
    rank: 4, row: 8, ticker: "CAMS", symbol: "CAMS", company: "CAMS Ltd",
    verdict: "WATCH", buyBelow: 2000, avgCost: null, sell: 3000,
    conv: 5, why: "RTA duopoly", priceFallback: 2500, exch: "NSE", colBFormula: null,
  };
  assert.deepEqual(valueFor(12, p), { numberValue: 5 });
  assert.deepEqual(valueFor(13, p), { stringValue: "RTA duopoly" });
  assert.equal(valueFor(14, p).formulaValue, '=HYPERLINK("#gid=508986127&range=A5","view")');
  assert.equal(valueFor(15, p), null, "P(15) must be null from valueFor");
});

// ---------------------------------------------------------------------------
// E5 — dashboard-order TOO_HARD guard
// ---------------------------------------------------------------------------
console.log("\n--- E5: TOO_HARD guard ---");

test("assertNoTooHard throws when order contains a TOO_HARD row", () => {
  const order = [
    { ticker: "AAPL", verdict: "WATCH" },
    { ticker: "TECHNVI", verdict: "TOO_HARD" },
    { ticker: "CAMS", verdict: "FOREVER" },
  ];
  assert.throws(
    () => assertNoTooHard(order),
    (err) => {
      assert.ok(
        err.message.includes("TOO_HARD"),
        `error should mention TOO_HARD, got: ${err.message}`
      );
      assert.ok(
        err.message.includes("TECHNVI"),
        `error should name the offending ticker, got: ${err.message}`
      );
      return true;
    },
    "should throw when a TOO_HARD row is present"
  );
});

test("assertNoTooHard does NOT throw for clean order", () => {
  const order = [
    { ticker: "AAPL", verdict: "WATCH" },
    { ticker: "CAMS", verdict: "FOREVER" },
    { ticker: "HDFCBANK", verdict: "COMPOUND" },
    { ticker: "AVOID_ME", verdict: "AVOID" },
  ];
  assert.doesNotThrow(() => assertNoTooHard(order));
});

test("assertNoTooHard is case-insensitive for verdict check", () => {
  const order = [{ ticker: "XYZ", verdict: "too_hard" }];
  assert.throws(() => assertNoTooHard(order), /TOO_HARD/);
});

// ---------------------------------------------------------------------------
// E1 — widened constants are >= data extent (static check)
// ---------------------------------------------------------------------------
console.log("\n--- E1: widened range constants ---");

test("DATA_MAX_ROWS >= 200 (covers 124-row extent with headroom)", () => {
  assert.ok(DATA_MAX_ROWS >= 200, `DATA_MAX_ROWS=${DATA_MAX_ROWS}, expected >= 200`);
});

test("BUFFER_END_INDEX in lock-dashboard-style.js >= 200 (static source check)", () => {
  // We read the source file and extract the constant — pure static parse, no API calls
  import("node:fs").then(async ({ promises: fss }) => {
    const src = await fss.readFile(
      new URL("../lock-dashboard-style.js", import.meta.url),
      "utf8"
    );
    const m = src.match(/const BUFFER_END_INDEX\s*=\s*(\d+)/);
    assert.ok(m, "BUFFER_END_INDEX constant not found in lock-dashboard-style.js");
    const val = Number(m[1]);
    assert.ok(val >= 200, `BUFFER_END_INDEX=${val}, expected >= 200`);
  }).catch((e) => {
    // If this async check fails, mark it as a failure
    console.error(`  FAIL  (async BUFFER_END_INDEX check): ${e.message}`);
    failed++;
  });
});

test("legend rowIndex is dynamic in link-authors.js (not hardcoded 71)", () => {
  // Static parse: ensure rowIndex 71 is NOT used for the legend start call
  import("node:fs").then(async ({ promises: fss }) => {
    const src = await fss.readFile(
      new URL("../link-authors.js", import.meta.url),
      "utf8"
    );
    // The old hardcoded value was rowIndex: 71 for the legend label
    // Verify the legend uses a dynamic variable, not the literal 71
    const hasHardcoded71 = /rowIndex:\s*71/.test(src);
    assert.ok(
      !hasHardcoded71,
      "link-authors.js must not have hardcoded rowIndex: 71 for the legend"
    );
    const hasLegendLabelIndex = /legendLabelIndex/.test(src);
    assert.ok(
      hasLegendLabelIndex,
      "link-authors.js should use legendLabelIndex variable for dynamic legend placement"
    );
  }).catch((e) => {
    console.error(`  FAIL  (async legend dynamic check): ${e.message}`);
    failed++;
  });
});

test("republish.js read range uses DATA_MAX_ROWS (not hardcoded P75)", () => {
  import("node:fs").then(async ({ promises: fss }) => {
    const src = await fss.readFile(
      new URL("../republish.js", import.meta.url),
      "utf8"
    );
    const hasOldRange = /A4:P75/.test(src);
    assert.ok(!hasOldRange, "republish.js must not have hardcoded A4:P75 range");
    const hasDataMaxRows = /DATA_MAX_ROWS/.test(src);
    assert.ok(hasDataMaxRows, "republish.js should use DATA_MAX_ROWS for the read range");
  }).catch((e) => {
    console.error(`  FAIL  (async republish range check): ${e.message}`);
    failed++;
  });
});

// ---------------------------------------------------------------------------
// Carry-path dossier-link drift — multi_insert_dashboard.js re-order path.
// On a re-rank, an EXISTING carried row must re-stamp the dossier "view"
// HYPERLINK at O(14) with the NEW rank, leave P(15) carried (sync re-keys it),
// and carry M(12)/N(13) byte-for-byte. (Mirror of the PR #35 builder fix for
// the existing-row path.)
// ---------------------------------------------------------------------------
console.log("\n--- Carry-path: dossier link at O(14), P(15) carried ---");

// Re-stamp logic copied verbatim from multi_insert_dashboard.js carry path
// (lines 150-152). A static source-parse guard below pins the real file to
// index 14 so this copy cannot silently drift from production.
function carryRow(src, sheetRow, newRank, verdict) {
  // regenFormulas deep-clones src then regenerates I/J/K/L; for this column-map
  // test we only need the clone + the two caller re-stamps (A rank, O link).
  const rowValues = src.map((v) => JSON.parse(JSON.stringify(v || {})));
  rowValues[0] = { userEnteredFormat: (src[0] || {}).userEnteredFormat, userEnteredValue: { numberValue: newRank } };
  rowValues[14] = { userEnteredFormat: (src[14] || {}).userEnteredFormat, userEnteredValue: { formulaValue: `=HYPERLINK("#gid=508986127&range=A${newRank + 1}","view")` } };
  return rowValues;
}

test("carry path: O(14)=new-rank view link, P(15)=carried src, M/N carried", () => {
  // Fixture source row at OLD rank 5 (sheetRow 8): O holds the stale-rank link,
  // P holds a P/E numberValue, M=conv, N=why.
  const src = [];
  for (let i = 0; i < 16; i++) src.push({ userEnteredFormat: { textFormat: { fontSize: 9 } } });
  src[0].userEnteredValue = { numberValue: 5 };
  src[12].userEnteredValue = { numberValue: 6 };                       // M Conv
  src[13].userEnteredValue = { stringValue: "carried moat note" };     // N Why
  src[14].userEnteredValue = { formulaValue: '=HYPERLINK("#gid=508986127&range=A6","view")' }; // O stale link (old rank 5)
  src[15].userEnteredValue = { numberValue: 42.7 };                    // P P/E (owned by sync)

  const NEW_RANK = 9;            // moving rank 5 -> 9
  const out = carryRow(src, HEADER_ROWS + NEW_RANK, NEW_RANK, "WATCH");

  // O(14) — dossier link re-stamped to the NEW rank (A<newRank+1> = A10)
  assert.equal(
    out[14].userEnteredValue.formulaValue,
    '=HYPERLINK("#gid=508986127&range=A10","view")',
    `O(14) must be the view link at A${NEW_RANK + 1}, got: ${out[14].userEnteredValue.formulaValue}`
  );

  // P(15) — left CARRIED from src (NOT the link); sync_dashboard_extras re-keys it
  assert.deepEqual(out[15].userEnteredValue, { numberValue: 42.7 },
    `P(15) must carry the src P/E value, got: ${JSON.stringify(out[15].userEnteredValue)}`);
  assert.equal(out[15].userEnteredValue.formulaValue, undefined,
    "P(15) must NOT hold the dossier HYPERLINK");

  // M(12)/N(13) — carried byte-for-byte
  assert.deepEqual(out[12].userEnteredValue, { numberValue: 6 }, "M(12) Conv must carry unchanged");
  assert.deepEqual(out[13].userEnteredValue, { stringValue: "carried moat note" }, "N(13) Why must carry unchanged");

  // A(0) — re-stamped to the new rank
  assert.deepEqual(out[0].userEnteredValue, { numberValue: NEW_RANK }, "A(0) rank must be the new rank");
});

test("source guard: multi_insert carry path re-stamps link at rowValues[14], not [15]", () => {
  import("node:fs").then(async ({ promises: fss }) => {
    const src = await fss.readFile(
      new URL("../multi_insert_dashboard.js", import.meta.url),
      "utf8"
    );
    // The dossier HYPERLINK re-stamp must target index 14 (O), never 15 (P).
    // Match per-line (the object literal nests braces, so keep the test on the
    // "rowValues[N] = ... HYPERLINK(\"#gid=508986127" prefix only).
    const linkLines = src
      .split("\n")
      .filter((ln) => ln.includes('HYPERLINK("#gid=508986127'));
    assert.ok(
      linkLines.some((ln) => ln.includes("rowValues[14]")),
      "carry path must re-stamp the dossier HYPERLINK at rowValues[14] (col O)"
    );
    assert.ok(
      !linkLines.some((ln) => ln.includes("rowValues[15]")),
      "carry path must NOT write the dossier HYPERLINK at rowValues[15] (col P — owned by sync)"
    );
  }).catch((e) => {
    console.error(`  FAIL  (async carry-path source guard): ${e.message}`);
    failed++;
  });
});

// ---------------------------------------------------------------------------
// Pure re-rank empty-batch guard — multi_insert_dashboard.js firstNew.
// On a PURE re-rank (zero is_new rows, e.g. headwindow re-rank where
// new_stocks_headwindow.json = {}), Math.min(...[]) returns Infinity, which
// made the rewrite loop skip EVERY row (rank < Infinity) and emit an empty
// requests[] → Sheets batchUpdate 400 "Must specify at least one request".
// firstNew must default to 1 so all rows are rewritten. A static source-parse
// guard below pins the real file so this copied logic cannot drift.
// ---------------------------------------------------------------------------
console.log("\n--- Pure re-rank: firstNew empty-batch guard ---");

// firstNew logic copied verbatim from multi_insert_dashboard.js line 133.
function computeFirstNew(order) {
  const newRanks = order.filter((o) => o.is_new).map((o) => o.rank);
  return newRanks.length ? Math.min(...newRanks) : 1;
}

test("pure re-rank (zero is_new): firstNew is 1, not Infinity", () => {
  const order = [];
  for (let i = 1; i <= 241; i++) order.push({ rank: i, ticker: `T${i}`, is_new: false });
  const firstNew = computeFirstNew(order);
  assert.equal(firstNew, 1, `firstNew must be 1 on a pure re-rank, got: ${firstNew}`);
  assert.notEqual(firstNew, Infinity, "firstNew must NOT be Infinity");
});

test("pure re-rank: rewrite loop emits one request per row (non-empty)", () => {
  const order = [];
  for (let i = 1; i <= 241; i++) order.push({ rank: i, ticker: `T${i}`, is_new: false });
  const firstNew = computeFirstNew(order);
  // mirror the request-building loop's gate (line 137): rows below firstNew skipped
  const written = order.filter((o) => o.rank >= firstNew).length;
  assert.equal(written, order.length,
    `every row must be rewritten on a pure re-rank, got ${written}/${order.length}`);
  assert.ok(written > 0, "requests must be non-empty (would be 0 with the old Math.min(...[]) bug)");
});

test("old Math.min(...[]) behavior would have skipped every row (sanity)", () => {
  const order = [];
  for (let i = 1; i <= 241; i++) order.push({ rank: i, ticker: `T${i}`, is_new: false });
  // reproduce the pre-fix expression
  const oldFirstNew = Math.min(...order.filter((o) => o.is_new).map((o) => o.rank));
  assert.equal(oldFirstNew, Infinity, "pre-fix firstNew was Infinity (the bug)");
  const writtenOld = order.filter((o) => o.rank >= oldFirstNew).length;
  assert.equal(writtenOld, 0, "pre-fix loop would emit ZERO requests → empty batchUpdate 400");
});

test("mixed order (has is_new): firstNew is the min new rank (unchanged behavior)", () => {
  const order = [
    { rank: 1, ticker: "A", is_new: false },
    { rank: 2, ticker: "B", is_new: true },
    { rank: 3, ticker: "C", is_new: false },
    { rank: 4, ticker: "D", is_new: true },
  ];
  assert.equal(computeFirstNew(order), 2, "firstNew must be the min is_new rank when new rows exist");
});

test("source guard: multi_insert firstNew guards the empty-array case (not raw Math.min)", () => {
  import("node:fs").then(async ({ promises: fss }) => {
    const src = await fss.readFile(
      new URL("../multi_insert_dashboard.js", import.meta.url),
      "utf8"
    );
    // The production firstNew must NOT spread the filtered array straight into
    // Math.min (that yields Infinity on a pure re-rank). It must guard length.
    const hasRawSpreadMathMin =
      /Math\.min\(\.\.\.order\.filter\(\(o\)\s*=>\s*o\.is_new\)\.map/.test(src);
    assert.ok(
      !hasRawSpreadMathMin,
      "multi_insert_dashboard.js must NOT use Math.min(...order.filter(is_new).map(...)) directly — it returns Infinity on a pure re-rank"
    );
    assert.ok(
      /newRanks\.length\s*\?\s*Math\.min\(\.\.\.newRanks\)\s*:\s*1/.test(src),
      "firstNew must default to 1 when there are no new rows (newRanks.length ? Math.min(...newRanks) : 1)"
    );
  }).catch((e) => {
    console.error(`  FAIL  (async firstNew source guard): ${e.message}`);
    failed++;
  });
});

// ---------------------------------------------------------------------------
// CARRY-DRIFT regression — col-N (and every carried col) must travel with its
// TICKER on a reorder, NOT stay pinned to a row position.
//
// THE BUG (observed in PR #50's valuation-rederive re-rank): the carry path indexed
// ticker -> col-A numberValue -> source row (a byOldRank map keyed by the LIVE col-A
// rank). That double-indirection is position-coupled: when the live grid's col-A is
// stale/duplicated (an interrupted/partial prior write leaves two rows numbered 128),
// the rank->row map COLLAPSES (last-write-wins) and a moved ticker silently inherits
// the previous occupant's whole row — KFINTECH moved 128->147, BIKAJI rose into slot
// 128 and inherited KFINTECH's col-N.
//
// THE FIX: build the source map DIRECTLY keyed by the col-B ticker (srcByTicker), so
// every carried cell travels with its ticker regardless of col-A.
//
// Below: the SAME swap is run through BOTH the OLD (rank-keyed) and NEW (ticker-keyed)
// carry over a live grid with a STALE DUPLICATE col-A rank. OLD drifts (fails); NEW is
// correct (passes). A static source-parse guard pins the real file to the ticker-keyed
// shape so this copied logic cannot silently drift from production.
// ---------------------------------------------------------------------------
console.log("\n--- Carry-drift: col-N travels with TICKER, not row position ---");

function tickerOf(vals) {
  const uev = vals[1] && vals[1].userEnteredValue;
  if (!uev) return null;
  if (uev.stringValue) return uev.stringValue;
  if (uev.formulaValue) { const m = uev.formulaValue.match(/,\s*"([^"]+)"\)\s*$/); return m ? m[1] : null; }
  return null;
}
// Build a 16-col grid row: A=rank, B=ticker, D=verdict, M=conv, N=why.
function mkGridRow(rank, ticker, verdict, conv, why) {
  const vals = [];
  for (let i = 0; i < 16; i++) vals.push({ userEnteredFormat: {} });
  vals[0].userEnteredValue = { numberValue: rank };
  vals[1].userEnteredValue = { stringValue: ticker };
  vals[3].userEnteredValue = { stringValue: verdict };
  vals[12].userEnteredValue = { numberValue: conv };
  vals[13].userEnteredValue = { stringValue: why };
  return vals;
}

// OLD carry (pre-fix, VERBATIM from the buggy logic): byOldRank keyed by col-A numberValue,
// then ticker -> oldRank -> row. Returns { ticker: carriedWhy } for the new order.
function carryOLD_rankKeyed(grid, order) {
  const byOldRank = {};
  grid.forEach((vals) => {
    const a = vals[0] && vals[0].userEnteredValue;
    if (!a || a.numberValue == null) return;
    byOldRank[a.numberValue] = vals; // last-write-wins on a duplicate col-A
  });
  const oldRankByTicker = {};
  for (const [rk, vals] of Object.entries(byOldRank)) { const t = tickerOf(vals); if (t) oldRankByTicker[t] = Number(rk); }
  const out = {};
  for (const o of order) {
    const src = byOldRank[oldRankByTicker[o.ticker]];
    out[o.ticker] = src ? src[13].userEnteredValue.stringValue : "__MISSING__";
  }
  return out;
}

// NEW carry (post-fix, VERBATIM from the production logic): srcByTicker keyed directly by ticker.
function carryNEW_tickerKeyed(grid, order) {
  const srcByTicker = {};
  grid.forEach((vals) => { const t = tickerOf(vals); if (t) srcByTicker[t] = vals; });
  const out = {};
  for (const o of order) {
    const src = srcByTicker[o.ticker];
    out[o.ticker] = {
      why: src ? src[13].userEnteredValue.stringValue : "__MISSING__",
      verdict: src ? src[3].userEnteredValue.stringValue : "__MISSING__",
      conv: src ? src[12].userEnteredValue.numberValue : null,
    };
  }
  return out;
}

// (a) CLEAN grid, two tickers SWAP positions: NEW keeps each ticker's OWN col-N + carried cols.
test("carry-drift (a) ticker-keyed: SWAP keeps each ticker's own col-N / verdict / conv", () => {
  const grid = [
    mkGridRow(128, "KFINTECH", "AVOID", 3, "KFINTECH why: RTA/registry"),
    mkGridRow(129, "BIKAJI", "WATCH", 4, "BIKAJI why: snacks brand moat"),
  ];
  // NEW order: the two SWAP — BIKAJI rises to 128, KFINTECH falls to 129.
  const order = [
    { rank: 128, ticker: "BIKAJI", is_new: false },
    { rank: 129, ticker: "KFINTECH", is_new: false },
  ];
  const got = carryNEW_tickerKeyed(grid, order);
  assert.equal(got.BIKAJI.why, "BIKAJI why: snacks brand moat", "BIKAJI must keep its OWN col-N after rising");
  assert.equal(got.KFINTECH.why, "KFINTECH why: RTA/registry", "KFINTECH must keep its OWN col-N after falling");
  // other carried cols travel too (the same indirection moved them all)
  assert.equal(got.BIKAJI.verdict, "WATCH"); assert.equal(got.BIKAJI.conv, 4);
  assert.equal(got.KFINTECH.verdict, "AVOID"); assert.equal(got.KFINTECH.conv, 3);
});

// (b) STALE-DUPLICATE col-A grid (interrupted prior write): OLD logic DRIFTS, NEW is correct.
//     This is the exact corruption that produced the BIKAJI col-N inheritance.
test("carry-drift (b) OLD rank-keyed DRIFTS on a stale-duplicate col-A (proves the bug)", () => {
  // An interrupted re-rank left BIKAJI's row still numbered 128 (KFINTECH's old rank).
  const corruptGrid = [
    mkGridRow(128, "KFINTECH", "AVOID", 3, "KFINTECH why: RTA/registry"),
    mkGridRow(128, "BIKAJI", "WATCH", 4, "BIKAJI why: snacks brand moat"), // stale dup rank 128
  ];
  const order = [{ rank: 128, ticker: "KFINTECH", is_new: false }];
  const oldOut = carryOLD_rankKeyed(corruptGrid, order);
  // OLD: byOldRank[128] was clobbered by BIKAJI; KFINTECH's lookup either drifts or misses.
  assert.notEqual(
    oldOut.KFINTECH, "KFINTECH why: RTA/registry",
    "OLD rank-keyed carry must FAIL to return KFINTECH's own col-N (it drifts/misses) — this is the bug"
  );
});

test("carry-drift (b) NEW ticker-keyed is CORRECT on the same stale-duplicate col-A (the fix)", () => {
  const corruptGrid = [
    mkGridRow(128, "KFINTECH", "AVOID", 3, "KFINTECH why: RTA/registry"),
    mkGridRow(128, "BIKAJI", "WATCH", 4, "BIKAJI why: snacks brand moat"),
  ];
  const order = [{ rank: 128, ticker: "KFINTECH", is_new: false }];
  const newOut = carryNEW_tickerKeyed(corruptGrid, order);
  assert.equal(
    newOut.KFINTECH.why, "KFINTECH why: RTA/registry",
    "NEW ticker-keyed carry returns KFINTECH's OWN col-N even when col-A is stale/duplicated"
  );
});

// (c) source guard: pin the production file to the ticker-keyed carry (no col-A indirection).
test("carry-drift (c) source guard: multi_insert builds srcByTicker, not byOldRank[col-A]", () => {
  import("node:fs").then(async ({ promises: fss }) => {
    const src = await fss.readFile(
      new URL("../multi_insert_dashboard.js", import.meta.url),
      "utf8"
    );
    // Must build a direct ticker-keyed source map …
    assert.ok(
      /srcByTicker\s*\[\s*tickerOf\([^)]*\)\s*\]\s*=/.test(src) ||
      /srcByTicker\[t\]\s*=\s*vals/.test(src),
      "multi_insert_dashboard.js must build srcByTicker keyed by the col-B ticker"
    );
    // … and the carry consumer must read srcByTicker[o.ticker] directly.
    assert.ok(
      /srcByTicker\[o\.ticker\]/.test(src),
      "carry path must pull the source row via srcByTicker[o.ticker] (direct ticker key)"
    );
    // The position-keyed indirection (byOldRank / oldRankByTicker) must be GONE.
    assert.ok(
      !/byOldRank/.test(src),
      "the col-A-rank-keyed byOldRank map must be removed (it caused col-N carry drift)"
    );
    assert.ok(
      !/oldRankByTicker/.test(src),
      "the ticker->oldRank->row indirection (oldRankByTicker) must be removed"
    );
  }).catch((e) => {
    console.error(`  FAIL  (async carry-drift source guard): ${e.message}`);
    failed++;
  });
});

// Give async checks a tick to settle
await new Promise((r) => setTimeout(r, 200));

// ---------------------------------------------------------------------------
// Summary
// ---------------------------------------------------------------------------
console.log(`\n${"─".repeat(50)}`);
console.log(`Results: ${passed} passed, ${failed} failed`);
if (failed > 0) {
  console.error("\nSome tests FAILED. Review output above.");
  process.exit(1);
} else {
  console.log("\nAll tests PASSED. Zero Sheets API calls were made.");
}
