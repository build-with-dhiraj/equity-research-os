// Re-sync col N (Why) and cols P/Q/R (multiples) after multi_insert_dashboard reorder.
// multi_insert only writes A–O; P/Q/R stay on old physical rows until this runs.
//
// Usage:
//   node sync_dashboard_extras.js [--dry-run] [multiplesJsonPath]
// Default multiples: /Users/pw/invest/extracted/research/dashboard_multiples_live.json
//                    merged with consolidation_multiples_new.json if present
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";

const ROOT = path.dirname(new URL(import.meta.url).pathname); // bridge root (self-relative); credentials.json sits beside this file
const SS = "1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY";
const SHEET_ID = 1722681272;
const TAB = "🎯 Action Dashboard";
const DOSSIER_DIR = "/Users/pw/invest/vault/research/dossiers";
const WHY_MAX = 320;
const DRY = process.argv.includes("--dry-run");
const multiplesArg = process.argv.slice(2).find((a) => !a.startsWith("--"));

const c = JSON.parse(await fs.readFile(path.join(ROOT, "credentials.json"), "utf8"));
const auth = new google.auth.OAuth2(c.client_id, c.client_secret);
auth.setCredentials({ refresh_token: c.refresh_token });
const sheets = google.sheets({ version: "v4", auth });

function stripMd(s) {
  return s
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/\*([^*]+)\*/g, "$1")
    .replace(/\[\[([^\]|]+)(?:\|[^\]]+)?\]\]/g, "$1")
    .trim();
}

function skipBoilerplate(line) {
  const low = line.toLowerCase();
  if (line.startsWith("[!")) return true;
  if (low.includes("v2 machinery grade")) return true;
  if (low.includes("vault (munger")) return true;
  if (low.includes("only principles invoked")) return true;
  if (low.includes("dossier snapshot")) return true;
  if (line.startsWith("Status:")) return true;
  return false;
}

// ---------------------------------------------------------------------------
// Structured quick-read contract — a faithful JS mirror of coln_verdict_word.py
// (render_col_n / parse_structured_block / strip_slugs / _word_safe_clamp).
// The Python MAKER (77_synthesize_dashboard_why) writes the block; this renders
// the SAME col-N string so the manual JS sync and the Python extractor agree
// byte-for-byte. Keep the separators (" · "), the ✅/⚠️ glyphs, and the
// word-safe clamp identical to the Python side.
// ---------------------------------------------------------------------------
const NEEDS_REVIEW = "NEEDS_REVIEW";
const SLUG_RE = /\s*\[\[([^\]|]+)(?:\|[^\]]+)?\]\]/g;

function stripSlugs(clause) {
  return (clause || "").replace(SLUG_RE, "").replace(/\s+/g, " ").trim();
}

function hasStructuredBlock(body) {
  if (!body) return false;
  return (
    /^\*\*Verdict:\*\*\s*(.+?)\s*$/m.test(body) &&
    /^\*\*Best:\*\*\s*(.+?)\s*$/m.test(body) &&
    /^\*\*Worst:\*\*\s*(.+?)\s*$/m.test(body)
  );
}

function parseStructuredBlock(body) {
  if (!hasStructuredBlock(body)) return null;
  const vraw = body.match(/^\*\*Verdict:\*\*\s*(.+?)\s*$/m)[1].trim();
  const best = body.match(/^\*\*Best:\*\*\s*(.+?)\s*$/m)[1].trim();
  const worst = body.match(/^\*\*Worst:\*\*\s*(.+?)\s*$/m)[1].trim();
  // "HOLD (WATCH, conviction 4/5)" -> word=HOLD
  const mp = vraw.match(/^([A-Z]+)\s*\(\s*([A-Z_]+)\s*(?:,\s*conviction\s*([0-9]+)\s*\/\s*5)?\s*\)/);
  const word = mp ? mp[1] : (vraw.split(/\s+/)[0] || "");
  return { verdict_word: word, best, worst };
}

function wordSafeClamp(s, maxLen) {
  if (s.length <= maxLen) return s;
  let cut = s.slice(0, maxLen - 1);
  const sp = cut.lastIndexOf(" ");
  if (sp > Math.floor(maxLen * 0.6)) cut = cut.slice(0, sp);
  return cut.replace(/[ ,;.·]+$/, "") + "…";
}

function renderColN(parsed, maxLen = WHY_MAX) {
  const word = (parsed.verdict_word || "").toUpperCase();
  const b = stripSlugs(parsed.best || "");
  const w = stripSlugs(parsed.worst || "");
  const parts = [word];
  if (b) parts.push(`✅ best: ${b}`);
  if (w) parts.push(`⚠️ worst: ${w}`);
  return wordSafeClamp(parts.join(" · "), maxLen);
}

function extractWhy(text) {
  const m = text.match(/## One-line thesis(?:[^\n]*)?\s*\n+([\s\S]+?)(?:\n## |\s*$)/);

  // FIRST PATH (structured quick-read): canonical **Verdict:**/**Best:**/**Worst:**
  // block from 77_synthesize_dashboard_why -> render as
  //   VERDICT · ✅ best: <best> · ⚠️ worst: <worst>   (slugs stripped, clamped).
  // Legacy fallbacks below are kept for un-migrated dossiers.
  if (m && hasStructuredBlock(m[1])) {
    const parsed = parseStructuredBlock(m[1]);
    if (parsed) {
      const rendered = renderColN(parsed, WHY_MAX);
      if (rendered) return rendered;
    }
  }

  if (m) {
    const body = m[1];
    const mg = body.match(/\*\*My grade:\*\*\s*(.+?)(?:\n\n|\n\*\*|\s*$)/s);
    if (mg) {
      const line = stripMd(mg[1].split("\n")[0]);
      if (line && !skipBoilerplate(line)) return line.slice(0, WHY_MAX);
    }
    for (const line of body.split("\n")) {
      const s = line.trim();
      if (!s || s.startsWith("**Writer")) continue;
      if (s.startsWith(">")) continue;
      const plain = stripMd(s);
      if (plain.length > 25 && !skipBoilerplate(plain)) return plain.slice(0, WHY_MAX);
    }
  }
  for (const heading of [
    /## What the business actually does[^\n]*\s*\n+([\s\S]+?)(?:\n## |\s*$)/,
    /## What the business is\s*\n+([\s\S]+?)(?:\n## |\s*$)/,
    /## 1\. The business[^\n]*\s*\n+([\s\S]+?)(?:\n## |\s*$)/,
  ]) {
    const bm = text.match(heading);
    if (bm) {
      const para = stripMd(bm[1].trim().split("\n\n")[0].replace(/\n/g, " "));
      if (para.length > 30 && !skipBoilerplate(para)) return para.slice(0, WHY_MAX);
    }
  }
  for (const line of text.split("\n")) {
    const s = line.trim();
    if (s.startsWith("> [!")) continue;
    if (s.startsWith("> ") && s.length > 30) {
      const inner = stripMd(s.slice(2));
      if (!skipBoilerplate(inner)) return inner.slice(0, WHY_MAX);
    }
  }
  return "";
}

// Build an alias-aware index of dossier frontmatter `ticker` + `aliases[]` -> absolute filepath,
// by scanning the dossier .md files ONCE. Lets a Sheet col-B ticker that differs from the dossier's
// canonical ticker (e.g. col-B "ZOMATO" after the file was renamed to ETERNAL.md with
// `aliases: [ZOMATO]`) still resolve to the right dossier. Canonical-ticker and stem keys win over
// alias keys (an alias never shadows a real dossier of the same name).
async function buildDossierIndex() {
  const canon = {}; // ticker/stem (UPPER) -> filepath  (authoritative)
  const alias = {}; // alias (UPPER)      -> filepath  (fallback only)
  let files = [];
  try {
    files = (await fs.readdir(DOSSIER_DIR)).filter((f) => f.endsWith(".md"));
  } catch {
    return { canon, alias };
  }
  for (const f of files) {
    const fp = path.join(DOSSIER_DIR, f);
    let text = "";
    try {
      text = await fs.readFile(fp, "utf8");
    } catch {
      continue;
    }
    const fmM = text.match(/^---\n([\s\S]*?)\n---/);
    const fm = fmM ? fmM[1] : "";
    const stem = f.replace(/\.md$/, "").toUpperCase();
    const tkM = fm.match(/^ticker:\s*(.+?)\s*$/m);
    const ticker = (tkM ? tkM[1].trim().replace(/^["']|["']$/g, "") : stem).toUpperCase();
    // canonical keys (frontmatter ticker + filename stem)
    if (!(ticker in canon)) canon[ticker] = fp;
    if (!(stem in canon)) canon[stem] = fp;
    // aliases: supports inline `aliases: [ZOMATO, FOO]` and YAML block list form
    const inlineM = fm.match(/^aliases:\s*\[(.*?)\]\s*$/m);
    const aliasVals = [];
    if (inlineM) {
      for (const a of inlineM[1].split(",")) {
        const v = a.trim().replace(/^["']|["']$/g, "");
        if (v) aliasVals.push(v.toUpperCase());
      }
    } else {
      const blockM = fm.match(/^aliases:\s*\n((?:\s*-\s*.+\n?)+)/m);
      if (blockM) {
        for (const line of blockM[1].split("\n")) {
          const am = line.match(/^\s*-\s*(.+?)\s*$/);
          if (am) {
            const v = am[1].trim().replace(/^["']|["']$/g, "");
            if (v) aliasVals.push(v.toUpperCase());
          }
        }
      }
    }
    for (const a of aliasVals) if (!(a in alias)) alias[a] = fp;
  }
  return { canon, alias };
}

// Resolve a Sheet col-B ticker to a dossier filepath: prefer an exact `${ticker}.md` (common case),
// then the canonical-ticker index, then the alias index. Returns null if nothing matches.
function resolveDossierPath(ticker, index) {
  const key = String(ticker).toUpperCase();
  const direct = path.join(DOSSIER_DIR, `${ticker}.md`);
  if (key in index.canon) return index.canon[key];
  if (key in index.alias) return index.alias[key];
  return direct; // fallback: let the readFile attempt (and its catch) handle a true miss
}

async function loadMultiples() {
  const basePath =
    multiplesArg || "/Users/pw/invest/extracted/research/dashboard_multiples_live.json";
  const raw = JSON.parse(await fs.readFile(basePath, "utf8"));
  const by = {};
  for (const r of raw.rows || []) {
    by[r.ticker] = {
      pe: r.pe_trailing ?? r.pe ?? null,
      ps: r.ps ?? null,
      ev_sales: r.ev_sales ?? null,
    };
  }
  const extraPath = "/Users/pw/invest/extracted/portfolio/consolidation_multiples_new.json";
  try {
    const extra = JSON.parse(await fs.readFile(extraPath, "utf8"));
    Object.assign(by, extra);
  } catch {
    /* optional */
  }
  return by;
}

function multCell(v) {
  if (v == null || v === "" || Number.isNaN(v)) {
    return {
      userEnteredValue: { stringValue: "—" },
      userEnteredFormat: {
        horizontalAlignment: "CENTER",
        textFormat: { fontSize: 9, foregroundColor: { red: 0.6, green: 0.6, blue: 0.6 } },
      },
    };
  }
  return {
    userEnteredValue: { numberValue: Number(v) },
    userEnteredFormat: {
      horizontalAlignment: "RIGHT",
      numberFormat: { type: "NUMBER", pattern: "#,##0.0" },
      textFormat: { fontSize: 9 },
    },
  };
}

const multiples = await loadMultiples();
const dossierIndex = await buildDossierIndex();
const got = await sheets.spreadsheets.values.get({
  spreadsheetId: SS,
  range: `'${TAB}'!B4:B300`,
});
const tickers = got.data.values || [];
const requests = [];
let whyCount = 0;
let multCount = 0;

for (let i = 0; i < tickers.length; i++) {
  const ticker = tickers[i]?.[0];
  if (!ticker) break;
  const rowNum = 4 + i;

  const dossierPath = resolveDossierPath(ticker, dossierIndex);
  let why = "";
  try {
    const text = await fs.readFile(dossierPath, "utf8");
    why = extractWhy(text);
  } catch {
    /* no dossier */
  }
  if (why) {
    whyCount++;
    requests.push({
      updateCells: {
        range: {
          sheetId: SHEET_ID,
          startRowIndex: rowNum - 1,
          endRowIndex: rowNum,
          startColumnIndex: 13,
          endColumnIndex: 14,
        },
        rows: [
          {
            values: [
              {
                userEnteredValue: { stringValue: why },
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
    });
  }

  const m = multiples[ticker];
  if (m) {
    multCount++;
    requests.push({
      updateCells: {
        range: {
          sheetId: SHEET_ID,
          startRowIndex: rowNum - 1,
          endRowIndex: rowNum,
          startColumnIndex: 15,
          endColumnIndex: 18,
        },
        rows: [{ values: [multCell(m.pe), multCell(m.ps), multCell(m.ev_sales)] }],
        fields: "userEnteredValue,userEnteredFormat",
      },
    });
  }
}

console.log(`tickers=${tickers.filter((t) => t[0]).length} why=${whyCount} mult=${multCount} requests=${requests.length}`);
if (DRY) {
  console.log("[dry-run] no write");
  process.exit(0);
}
await sheets.spreadsheets.batchUpdate({ spreadsheetId: SS, requestBody: { requests } });
console.log("✓ synced col N + P/Q/R by ticker row");
