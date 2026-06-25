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
