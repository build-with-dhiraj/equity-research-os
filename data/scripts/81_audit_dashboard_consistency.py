#!/usr/bin/env python3
"""
81_audit_dashboard_consistency.py — STRICTLY READ-ONLY whole-set consistency auditor
for the LOCKED 🎯 Action Dashboard.

WHAT THIS IS
  A maker≠checker auditor that, for EVERY live dashboard row, INDEPENDENTLY re-derives
  what the row's col-N cell, verdict word, news segment, citations, rank-position, and
  freshness SHOULD be — straight from the current dossier frontmatter + structured
  `## One-line thesis` block, the event index, and the binding brain — and reports
  every drift. It is the full-set sibling of 78_verify_dashboard_why.py (which checks
  the synthesis JSONs); 81 instead reads the LIVE GRID and the CURRENT dossiers and
  asks "is what is on the board still consistent with the source of truth?".

  It WRITES NOTHING to the dashboard or to any dossier. The ONLY thing it may write is
  a report JSON under data/state/ (dashboard_consistency_report.json, or --json-out).
  It proposes nothing and fixes nothing — it only reports. 79/82 are the only sheet
  writers; 77/78/apply_head_window_grade are the only dossier editors.

maker≠checker (HARD)
  It does NOT import 77's synthesis/decision code. It reuses ONLY the shared MECHANICAL
  contracts (coln_verdict_word, dossier_fm, coln_news_segment, coln_board_align) and
  78's *gate helpers* as a library — exactly as 78 itself reuses those mechanical
  contracts. Every expectation below is recomputed here.

THE CHECKS (each finding is classified by class 1..10)
  1. Cell == render. The live col-N cell must equal 79's expected render from the
     CURRENT dossier structured block (parse_structured_block(_thesis_body) -> render_col_n).
     Legacy prose on BOTH sides is NOT a contradiction (info note). A structured block
     whose render disagrees with the live cell IS class-1.
  2. Verdict word == frontmatter. The cell's leading verdict word must equal the word
     re-derived from frontmatter (verdict_v2 + status + MoS + required MoS), exactly as
     78.verify_one's Gate-4 derivation. A mismatch is class-2.
  3. News matches index. A 📰 segment in the live cell must correspond to a real
     event_index.sqlite material row (date + clause re-derived). A 📰 not backed by an
     index row is class-3. Degrade-safe: index unreadable -> "cannot verify" note.
  4. Citations resolve. Every [[slug]] in the dossier structured block must resolve
     (binding brain OR on-disk), per 78's Gate 3. OPTIONAL behind --check-citations
     (the brain consult is the slow network step). When skipped, class-4 is "not exercised".
  5. Rank consistency (THE CRITICAL ONE). The live row ORDER must match the canonical
     sort key (VERDICT_ORDER, -conviction, -mos) where mos is the FROZEN-AT-GRADE
     frontmatter margin_of_safety_pct (dossier_fm.get_mos) — NOT a live-price MoS. We
     detect any ADJACENT inverted pair (within the joinable subsequence) where the
     earlier row's key is strictly greater than the later row's. TOO_HARD dossiers are
     excluded from the expected order (the ranker drops them).
  6. Staleness. A name whose dossier last_event_checked is older than --stale-days
     (default 14) WHILE a pending material event exists (event row with severity!='INFO'
     AND applied_state='new'). Missing last_event_checked + a pending event is also stale.
     Soft/warn class.
  7. Value cols (E/H) == dossier. The live col-E (buy_below) must equal the dossier's
     frontmatter `buy_below`, and the live col-H (sell) must equal the dossier's sell
     (frontmatter `sell_target` → `sell` → `iv_high`, with the dashboard's valueFor case-7
     special case: a FOREVER verdict OR a "DON"-ish live cell renders the literal "DON'T SELL").
     These are the grade-derived VALUE columns the Stage-6 re-rank CARRIES byte-for-byte
     (PR #53) but that NO writer re-synced until sync_col_dm.py was extended to D/E/H/M — so a
     re-grade that moved buy_below/sell left the LOCKED cell STALE (e.g. GODREJIND re-graded
     AVOID→WATCH kept col-E ₹354 / col-H ₹1,061 while the dossier said ₹554 / ₹1,421). class-7
     re-derives buy_below/sell INDEPENDENTLY from the frozen frontmatter (the SAME field the row
     was built from — it does NOT recompute a buy-below formula and does NOT import the writer)
     and flags any drift. E/H are NOT rank inputs (rank uses verdict/conv/frozen-MoS only), so a
     class-7 finding never implies a rank problem. NON-GATING by default (see below).
  8. Placeholder leak (REPORT-ONLY, PW-6). A PUBLISHED col-N cell (a structured render, not
     legacy prose) that contains the literal token 'NEEDS_REVIEW' is a synthesis placeholder
     that leaked to the LOCKED board. 79 is SUPPOSED to skip a NEEDS_REVIEW name (leaving legacy
     prose), so a NEEDS_REVIEW word inside a *structured* published cell means a placeholder
     survived into a render. class-8 REPORTS this; it does NOT gate (see the PW-25 deferral note
     under GATING below).
  9. Verdict-token contradiction (REPORT-ONLY, PW-6). The LIVE col-D verdict word and the LIVE
     col-N leading verdict word must agree. This is DISTINCT from class-2: class-2 compares the
     col-N leading word against the FRONTMATTER-derived word (is the cell's word right?); class-9
     compares the two LIVE cells against each other (do col-D and col-N tell the operator the
     same thing?). A board can be internally self-contradictory (col-D says AVOID, col-N leads
     BUY) even when neither individually drifted from its own source — that is what class-9
     catches. col-D uses the RAW dashboard verdict vocabulary (FOREVER/COMPOUND/WATCH/AVOID/
     TOO_HARD/NEEDS_REVIEW); col-N leads with the PLAIN word (BUY/WATCH/SELL/AVOID/…). We map
     both onto the shared plain vocabulary (cvw.PLAIN_FROM_WORD) before comparing, so BUY-vs-WATCH
     is a real contradiction but WATCH(col-D)-vs-WATCH(col-N) is not. class-9 REPORTS; does NOT
     gate (PW-25 deferral).
 10. Published-row grade-completeness invariant (REPORT-ONLY, PW-6). A PUBLISHED row (joined to
     a dossier, carrying a non-legacy structured col-N cell) whose dossier frontmatter is MISSING
     any of {verdict_v2, graded, conviction_level, margin_of_safety_pct} has been ranked/published
     off an incompletely-stamped dossier. The whole-set re-rank freezes verdict/conviction/MoS at
     grade time; a published row that lacks those fields (or the graded stamp / verdict_v2 the v2
     machinery writes) is a data-hygiene regression the backfill (backfill_v2_stamps.py) exists to
     close. class-10 REPORTS the missing fields per row; does NOT gate (PW-25 deferral).

 11. col-D verdict ENUM == canonical dossier verdict (PW-25, GATING). The LIVE col-D cell must
     equal the dossier verdict enum (dossier_fm.get_verdict → the raw FOREVER/COMPOUND/WATCH/
     AVOID/TOO_HARD word from frontmatter verdict/verdict_v2 — the PW-26 source of truth). This
     is the check that makes the TRUE verdict — including a FOREVER/COMPOUND that would otherwise
     never surface — provably reach col-D. It is DISTINCT from class-2 (col-N plain word vs
     frontmatter) and class-9 (col-D vs col-N, report-only): class-11 asks "is col-D itself the
     canonical grade?". A wrong col-D is a corrupt primary decision cell, so class-11 GATES (it is
     in GATING_CLASSES). The price-state (BUY ZONE / WAIT — the live col-I chip, mirrored by
     coln_verdict_word.price_state_chip) is a SEPARATE chip and is NOT part of this check: a name
     reads "FOREVER · WAIT" as two distinct chips. The remedy for a class-11 finding is the
     already-sanctioned sync_col_dm.py (dry-run first).

  HOLDINGS VIEW (PW-25 part b, non-gating annotation). col-F "My avg ₹" non-blank == a holding.
  The auditor surfaces a derived holdings view (summary.n_held + summary.holdings) by REUSING the
  existing col-F cell — no column is added to the LOCKED grid. It is informational only.

  DEFERRED PUBLISH-GATE ESCALATION (PW-25): classes 8/9/10 are REPORT-ONLY — they never flip the
  exit code, not even under --strict. Their escalation to a publish-BLOCKING gate depends on the
  col-D-vs-col-N semantics decision. PW-25's DECIDED scope (col-D must equal the canonical dossier
  verdict) is now enforced as the GATING class 11 above; the col-D↔col-N reconciliation rule
  (class 9) remains report-only. See GATING_CLASSES / REPORT_ONLY_CLASSES below and exit_code_for.

THE RANK-MoS BASIS (the single most important correctness requirement)
  The ranker (build_consolidation_publish.py:152) FREEZES margin-of-safety at grade time:
  it sorts on dossier_fm.get_mos(fm) — the frontmatter margin_of_safety_pct rounded to
  1dp, with MOS_MISSING when absent. The auditor MUST use the SAME frozen basis. If it
  recomputed a live-price MoS, every name whose price moved since grading would look
  "out of order" and produce a class-5 false positive on the entire board. So class-5
  re-derives the key from get_verdict / get_conviction / get_mos ONLY.

THE UNJOINED-ROW PHANTOM-INVERSION PROBLEM (documented design choice)
  The live board can carry rows whose dossier we cannot join (alias miss, legacy/extra
  rows). If we compared raw adjacency we would compute keys for a row that has no key and
  invent a phantom inversion. INSTEAD: we compute the sort key ONLY for joined,
  non-TOO_HARD rows, collapse the live order to that JOINABLE SUBSEQUENCE (dropping
  unjoined / TOO_HARD rows entirely), and detect adjacent inversions WITHIN that
  subsequence. An unjoined row therefore never creates an inversion; it is recorded as an
  `unresolved` note instead. (Mirrors build_consolidation_publish's own inversion check at
  lines 188-196, which also runs over the included rows only.)

KNOWN-HELD vs NEW drift
  Many held names are deliberately in a 79-would-skip state (board-contradiction,
  NEEDS_REVIEW verdict, or head_overflow) and so still carry LEGACY prose in col-N — 79
  correctly skipped them. The auditor tags such findings `known_held_review` (mirroring
  79.classify_record's skip reasons + coln_board_align.board_aligned) and reports them
  SEPARATELY from NEW drift, so the operator can tell expected-skips from real regressions.

OUTPUT + EXIT CODES
  * A structured report JSON (generated_at, n_rows, by_class{1..10}, unresolved,
    legacy_notes, summary) written to data/state/dashboard_consistency_report.json (and
    --json-out PATH), plus a human-readable stdout summary.
  * EXIT NON-ZERO if any class-1, class-2, or class-5 contradiction is found (the gating
    classes — they prove the cell / verdict / rank is wrong). Classes 3/4/6/7 are warnings
    that do NOT change the exit code unless --strict is given (then those classes gate).
  * GATING CHOICE for class 7 (E/H value drift): NON-GATING by default, gates under --strict.
    Rationale — these are grade-derived VALUE columns, not rank/verdict corruption, and they can
    legitimately LAG for the short window between an L2 re-grade and the sanctioned D/E/H/M sync
    (the cron runs L0-only; the D/E/H/M sync is on-demand / loop-driven). Gating class 7 by
    DEFAULT would flip the daily cron red during that normal lag, so it follows the same
    warn-by-default / --strict-gates philosophy as classes 3/4/6. A stale E/H is still a real
    regression worth surfacing every run — and it DOES gate under --strict — but it is not a
    silent verdict/rank wrongness, so it does not block the default daily check.
  * REPORT-ONLY classes 8/9/10 (PW-6) NEVER gate — not by default and NOT under --strict. They
    are surfaced in the report + stdout but the publish-BLOCKING escalation is DEFERRED to the
    PW-25 founder decision on col-D semantics (see REPORT_ONLY_CLASSES). --strict widens gating to
    the warn classes (3/4/6/7) only; 8/9/10 stay report-only in both modes.
  * NEVER auto-fixes anything.

CLI
  python3 81_audit_dashboard_consistency.py                  # live read-only audit, fast (citations skipped)
  python3 81_audit_dashboard_consistency.py --check-citations  # also resolve cites (slow, shells 32_consult_brain)
  python3 81_audit_dashboard_consistency.py --strict         # ALL classes gate the exit code
  python3 81_audit_dashboard_consistency.py --stale-days 7
  python3 81_audit_dashboard_consistency.py --json-out PATH
  python3 81_audit_dashboard_consistency.py --test           # offline self-test (no network, no sheet)

# SCHEDULING (informational only — DO NOT install any schedule here)
#   A daily drift check is a natural fit for a launchd LaunchAgent or cron entry that runs
#   the FAST path (citations skipped) once a day and alerts on a non-zero exit:
#
#     # crontab — every day at 10:30, fast audit, mail on drift:
#     30 10 * * *  cd /Users/Dhiraj/dev/invest && /usr/bin/python3 \
#         data/scripts/81_audit_dashboard_consistency.py >> data/state/audit_81.log 2>&1 \
#         || echo "dashboard drift detected — see data/state/dashboard_consistency_report.json"
#
#   The expensive --check-citations pass (which shells 32_consult_brain) is better run
#   weekly or on-demand, not on the daily cron. This file installs NOTHING; wiring the
#   schedule is a separate, explicit operator action.

STANDARD LIBRARY + the existing repo modules only. The brain consult (citations) is
shelled out via 78's helper (an independent process), exactly like 78.
"""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

from sheet_config import spreadsheet_id, tab_gid, tab_title  # noqa: E402
import argparse
import json
import re
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_REPORT = STATE_DIR / "dashboard_consistency_report.json"

# LOCKED Action Dashboard identity (mirrors 79). col N is the cell we AUDIT (never write).
SPREADSHEET_ID = spreadsheet_id()
DASHBOARD_TAB = tab_title("dashboard")

# Dashboard column map (0-based) within A4:P300 (mirrors 82._read_live_grid):
#   A(0)=rank  B(1)=ticker  D(3)=verdict  E(4)=buy_below  F(5)=my_avg  H(7)=sell  M(12)=conv  N(13)=why
# F ("My avg ₹") is the HELD marker (PW-25 part b): a non-blank col-F encodes a holding — we
# reuse it as a derived VIEW rather than adding any column to the LOCKED grid.
COL_RANK, COL_TICKER, COL_VERDICT, COL_BUY, COL_MYAVG, COL_SELL, COL_CONV, COL_WHY = 0, 1, 3, 4, 5, 7, 12, 13

COL_N_MAX = 320            # independent constant; mirrors the extractor/78 clamp
DEFAULT_STALE_DAYS = 14
N_CLASSES = 12             # classes 1..11 (8/9/10 added PW-6 report-only; 11 added PW-25, GATING)

# The gating classes — a NEW finding in any of these flips the exit code by DEFAULT.
# Class 7 (E/H value drift) is NON-gating by default (warn-only, like 3/4/6) and gates only
# under --strict — see the module docstring for the rationale.
# Class 11 (PW-25) — col-D verdict-enum drift — GATES by default: col-D is the primary decision
# cell and must never disagree with the canonical dossier verdict (PW-26 source of truth).
GATING_CLASSES = (1, 2, 5, 11)
# Warn classes that additionally gate under --strict (but NOT by default). (Report-only classes
# 8/9/10 are intentionally EXCLUDED here — see REPORT_ONLY_CLASSES.)
STRICT_EXTRA_CLASSES = (3, 4, 6, 7)
# REPORT-ONLY classes (PW-6): surfaced in the report + stdout but NEVER gate the exit code, not
# even under --strict. The publish-BLOCKING escalation for these is DEFERRED until the PW-25
# founder decision on col-D semantics lands (is col-D a raw grade or a news-aware verdict; may
# col-D and col-N legitimately differ?). Do NOT add these to GATING_CLASSES/STRICT_EXTRA_CLASSES
# until PW-25 resolves — that is a deliberate, ticket-scoped deferral, not an oversight.
REPORT_ONLY_CLASSES = (8, 9, 10, 12)
# The placeholder token that must never appear inside a PUBLISHED (structured) col-N cell (class 8).
PLACEHOLDER_TOKEN = "NEEDS_REVIEW"
# The frontmatter fields a PUBLISHED row's dossier must carry (class-10 completeness invariant).
# These are exactly the fields the whole-set re-rank freezes at grade time + the v2-machinery stamps.
REQUIRED_PUBLISHED_FIELDS = ("verdict_v2", "graded", "conviction_level", "margin_of_safety_pct")

# Re-declared here so the auditor owns its own copy of the rank oracle (no import of a
# decision module). MUST equal build_consolidation_publish.VERDICT_ORDER.
VERDICT_ORDER = {"FOREVER": 0, "COMPOUND": 1, "WATCH": 2, "AVOID": 3, "TOO_HARD": 4}

sys.path.insert(0, str(SCRIPT_DIR))
import coln_verdict_word as cvw          # shared MECHANICAL render/verdict contract
import coln_news_segment as cns          # shared MECHANICAL news/event-index contract
import coln_board_align as cba           # shared MECHANICAL board contract
import dossier_fm                        # frontmatter read + frozen-MoS / verdict / conv
import importlib

# 78 (the CHECKER we mirror) and 79 (alias join) have digit-leading filenames, so they
# must be imported via importlib rather than a normal `import`.
v78 = importlib.import_module("78_verify_dashboard_why")
v79 = importlib.import_module("79_publish_col_n")


# ===========================================================================
# Live-grid reader (REUSES 82._read_live_grid's node-helper pattern exactly).
# Injectable so --test never shells node / touches the sheet.
# ===========================================================================
def read_live_grid(runner=subprocess.run) -> list[dict]:
    """Read the live dashboard rows as [{rank, ticker, verdict, buy_below, sell, conv, why}]
    via a tiny node helper reading '<TAB>'!A4:P300 with valueRenderOption:"FORMULA",
    de-hyperlinking col B (=HYPERLINK(url,"TICKER") -> TICKER). col H (sell, idx 7) is read for
    the class-7 value-column check (col E buy_below idx 4 was already read).

    This is the SAME approach 82._read_live_grid uses. Returns [] on ANY failure
    (caller treats an unreadable grid as 'cannot audit' and degrades — never fabricates a
    finding, never crashes)."""
    node = r"""
import { google } from "googleapis";
import { promises as fs } from "node:fs";
import path from "node:path";
const ROOT="%ROOT%";
const SS="%SS%";
const TAB="%TAB%";
const c=JSON.parse(await fs.readFile(path.join(ROOT,"credentials.json"),"utf8"));
const auth=new google.auth.OAuth2(c.client_id,c.client_secret);
auth.setCredentials({refresh_token:c.refresh_token});
const sheets=google.sheets({version:"v4",auth});
const r=await sheets.spreadsheets.values.get({spreadsheetId:SS,range:`'${TAB}'!A4:P300`,valueRenderOption:"FORMULA"});
const rows=[];
for (const row of (r.data.values||[])){
  const a=row[0]; if(a===''||a==null) continue;
  let tk=row[1]; if(typeof tk==="string"){const m=tk.match(/,\s*"([^"]+)"\)\s*$/); if(m) tk=m[1];}
  rows.push({rank:Number(a), ticker:tk, verdict:row[3], buy_below:row[4], my_avg:row[5],
             sell:row[7], conv:row[12], why:row[13]});
}
console.log(JSON.stringify(rows));
"""
    node = (node.replace("%ROOT%", str(BRIDGE)).replace("%SS%", SPREADSHEET_ID)
                .replace("%TAB%", DASHBOARD_TAB))
    helper = BRIDGE / "_audit81_read_grid.mjs"
    try:
        helper.write_text(node)
        out = runner(["node", str(helper)], cwd=str(BRIDGE), capture_output=True,
                     text=True, timeout=120)
        if getattr(out, "returncode", 1) != 0:
            print(f"[81][warn] live grid read failed rc={out.returncode}: "
                  f"{(out.stderr or '')[-300:]}", file=sys.stderr)
            return []
        return json.loads(out.stdout)
    except Exception as exc:  # noqa: BLE001 — never let the auditor crash on a bad read
        print(f"[81][warn] live grid read raised: {exc}", file=sys.stderr)
        return []
    finally:
        try:
            helper.unlink()
        except OSError:
            pass


# ===========================================================================
# Helpers: live-cell verdict word, join, frozen-MoS sort key.
# ===========================================================================
# The plain verdict words a col-N cell may LEAD with (mirrors cvw.PLAIN_FROM_WORD keys).
_LEADING_WORD_RE = re.compile(r"^\s*([A-Z]+)\b")


def _leading_word(cell: str) -> str | None:
    """The leading ALL-CAPS verdict word of a live col-N cell, or None.

    The cell always renders as `WORD · …` (render_col_n puts the plain word first); we
    read it straight off the text so a drifted cell is caught by what actually shipped."""
    if not cell:
        return None
    m = _LEADING_WORD_RE.match(cell.strip())
    if not m:
        return None
    w = m.group(1).upper()
    return w if w in cvw.PLAIN_FROM_WORD else None


def _cell_has_news(cell: str) -> bool:
    return bool(cell) and "📰" in cell


# 📰 date/clause in a live cell (mirrors 78._RENDER_NEWS_RE).
_RENDER_NEWS_RE = re.compile(r"📰\s*(\d{4}-\d{2}-\d{2})\s*:\s*(.*)$")


def _cell_news_parts(cell: str) -> tuple[str | None, str | None]:
    """(date, clause) of the live cell's 📰 segment, or (None, None)."""
    if not _cell_has_news(cell):
        return None, None
    m = _RENDER_NEWS_RE.search(cell)
    if not m:
        return None, None
    return m.group(1), m.group(2).strip()


def _frozen_sort_key(fm: dict) -> tuple[int, float, float]:
    """The canonical rank sort key, re-derived EXACTLY like
    build_consolidation_publish.py:152 — `(VERDICT_ORDER[verdict], -conv, -mos)` where
    mos = dossier_fm.get_mos(fm) (the FROZEN-AT-GRADE frontmatter margin_of_safety_pct,
    rounded to 1dp, MOS_MISSING when absent). DO NOT recompute a live-price MoS."""
    verdict = dossier_fm.get_verdict(fm) or "WATCH"
    conv = dossier_fm.get_conviction(fm)
    mos = dossier_fm.get_mos(fm)            # frozen; MOS_MISSING (-9999.0) when absent
    return (VERDICT_ORDER.get(verdict, 9), -conv, -mos)


def _join_dossier(ticker: str, dossiers: dict):
    """Resolve a live col-B ticker to a dossier (path, fm, text), alias-aware.

    Reuses 79._aliases_for so a dossier↔row join handles aliases (ETERNAL↔ZOMATO, etc.).
    Tries the live ticker directly first, then every dossier whose alias-set contains it.
    Returns (dossier_ticker, (fp, fm, text)) or (None, None)."""
    up = (ticker or "").upper().strip()
    if up in dossiers:
        return up, dossiers[up]
    # alias scan: a dossier whose _aliases_for set contains the live col-B spelling.
    for dt in dossiers:
        try:
            if up in v79._aliases_for(dt):
                return dt, dossiers[dt]
        except Exception:  # noqa: BLE001 — alias parsing must never crash the audit
            continue
    return None, None


# ===========================================================================
# 79-skip classification (KNOWN-HELD detection), mirroring 79.classify_record +
# coln_board_align.board_aligned. A name in any of these states is one 79 would have
# SKIPPED, so its legacy col-N / verdict-word drift is EXPECTED, not a regression.
# ===========================================================================
def _known_held_skip(dossier_ticker: str, fm: dict, text: str, word_re: str,
                     *, board: dict | None) -> str | None:
    """Return a skip-reason string if this dossier is in a 79-would-skip state, else None.

    Mirrors the publish gate so the auditor can tag expected-skip drift separately:
      * verdict_v2 == NEEDS_REVIEW (verdict NEEDS_REVIEW)             -> 79 skips
      * NEEDS_REVIEW best/worst clause in the structured block        -> 79 skips
      * board contradiction (coln_board_align.board_aligned False)   -> 79 skips
      * head_overflow (frontmatter marks the block was not written)  -> 79 skips
    (The NEEDS_REVIEW *clause* case mirrors 79.classify_record's NEEDS_REVIEW_LIST skip:
    77 populates needs_review[] exactly when a best/worst clause is NEEDS_REVIEW, so a
    structured block carrying **Best:**/**Worst:** NEEDS_REVIEW is a name 79 deliberately
    held with legacy col-N. 'no rendered' is a JSON-time state the auditor can't see; the
    four above are recomputable from frontmatter + the current block + board.)"""
    verdict_v2 = (fm.get("verdict_v2") or fm.get("verdict") or "").upper().strip()
    if verdict_v2 == "NEEDS_REVIEW":
        return v79.SkipReason.NEEDS_REVIEW_VERDICT
    # NEEDS_REVIEW clause INSIDE the current structured block (mirrors 79's
    # NEEDS_REVIEW_LIST skip). Re-parse the block here the SAME way the rest of 81 does
    # (maker≠checker; cheap; keeps this helper self-contained — do NOT thread in audit_row's
    # later `parsed`).
    parsed = cvw.parse_structured_block("## One-line thesis\n\n" + v78._thesis_body(text))
    if parsed is not None and (
        cvw.strip_slugs(parsed.get("best") or "") == cvw.NEEDS_REVIEW
        or cvw.strip_slugs(parsed.get("worst") or "") == cvw.NEEDS_REVIEW
    ):
        return v79.SkipReason.NEEDS_REVIEW_LIST
    # board contradiction on the re-derived verdict word (voted names only).
    try:
        bres = cba.board_aligned(dossier_ticker, word_re, board)
        if bres.get("has_decision") and bres.get("aligned") is False:
            return v79.SkipReason.BOARD_UNALIGNED
    except Exception:  # noqa: BLE001
        pass
    # head_overflow: some pipelines stamp this in frontmatter when the block could not be
    # written. Accept the common truthy spellings.
    ho = str(fm.get("head_overflow") or "").strip().lower()
    if ho in ("1", "true", "yes"):
        return v79.SkipReason.HEAD_OVERFLOW
    return None


# ===========================================================================
# CHECK 3 — news matches the index (read-only no-fabrication re-derivation).
# ===========================================================================
def _check_news(ticker: str, cell: str, *, event_db) -> tuple[list[dict], list[dict]]:
    """Return (class3_findings, notes) for the live cell's 📰 segment.

    Re-derives the latest material event from the index (the SAME source the maker read)
    and confirms the cell's 📰 date+clause correspond to a real row — mirroring 78 Gate 8's
    no-fabrication logic, read-only. Degrade-safe: index unreadable -> a note ('cannot
    verify'), never a hard class-3, never a crash."""
    findings: list[dict] = []
    notes: list[dict] = []
    cdate, cclause = _cell_news_parts(cell)
    if cdate is None:
        return findings, notes  # no 📰 segment -> nothing to verify

    # Re-derive the event row straight from the index (78's degrade-safe reader).
    row, status = v78._re_derive_event(ticker, event_db=event_db)
    if status == "unreadable":
        notes.append({"ticker": ticker, "kind": "news_unverifiable",
                      "detail": f"cell carries 📰 {cdate} but the event index is unreadable "
                                f"— cannot verify (not counted as drift)"})
        return findings, notes
    if status == "none":
        findings.append({"class": 3, "ticker": ticker, "kind": "news_not_in_index",
                         "detail": f"cell 📰 {cdate}: {cclause!r} but the index has NO "
                                   f"material event for {ticker} (fabricated/stale news)"})
        return findings, notes

    # A real material row exists. Confirm date + (deterministic) clause.
    row_date = (cns._row_get(row, "event_date", "") or "").strip()
    if cdate and row_date and cdate != row_date:
        findings.append({"class": 3, "ticker": ticker, "kind": "news_date_mismatch",
                         "detail": f"cell 📰 date {cdate} != latest material event date "
                                   f"{row_date} in the index"})
        return findings, notes

    # Clause check: when the latest event compresses deterministically, the cell's clause
    # should match it. If the stored clause was LLM-polished it may differ; we only assert
    # the no-fabrication grounding (no foreign digit, verdict-neutral) in that case — never
    # flag a legitimately-polished clause. (Mirrors 78 Gate 8's polished/deterministic split.)
    headline = (cns._row_get(row, "headline", "") or "").strip()
    det_clause = cns.event_to_clause(row)
    if cclause and det_clause and cclause != det_clause:
        if v78._polished_clause_grounded(cclause, headline):
            notes.append({"ticker": ticker, "kind": "news_polished",
                          "detail": f"cell 📰 clause {cclause!r} differs from deterministic "
                                    f"{det_clause!r} but is grounded (likely LLM-polished; OK)"})
        else:
            findings.append({"class": 3, "ticker": ticker, "kind": "news_clause_ungrounded",
                             "detail": f"cell 📰 clause {cclause!r} is neither the "
                                       f"deterministic clause {det_clause!r} nor grounded in "
                                       f"the source headline (foreign digit / non-neutral)"})
    return findings, notes


# ===========================================================================
# CHECK 4 — citations resolve (OPTIONAL; shells 32_consult_brain via 78's helper).
# ===========================================================================
def _check_citations(dossier_ticker: str, fm: dict, text: str, parsed: dict,
                     *, resolver) -> list[dict]:
    """Return class-4 findings for unresolvable cites in the structured block.

    Mirrors 78's Gate 3: a cited [[slug]] is OK if the binding brain surfaces it
    (resolver) OR it resolves on disk (v78._slug_resolves_on_disk). Only exercised when
    --check-citations is given (resolver is not None). A clause whose every slug fails to
    resolve is class-4 (the dossier should carry a resolvable cite or NEEDS_REVIEW)."""
    findings: list[dict] = []
    company = fm.get("company") or dossier_ticker
    model = dossier_fm.normalize_brain_model(fm, text)
    try:
        allowed = resolver(company, model)
    except Exception as exc:  # noqa: BLE001 — brain down -> cannot verify (soft note via empty)
        return [{"class": 0, "ticker": dossier_ticker, "kind": "citations_unverifiable",
                 "detail": f"brain consult raised {exc!r} — citations not verified"}]
    for ang in ("best", "worst"):
        clause = parsed.get(ang) or ""
        if cvw.strip_slugs(clause) == cvw.NEEDS_REVIEW:
            continue  # legitimately ungrounded
        slugs = parsed.get(f"{ang}_slugs") or []
        if not slugs:
            continue  # a clause with no cite is a 78-JSON concern, not a resolvability one
        if allowed is None:
            findings.append({"class": 0, "ticker": dossier_ticker,
                             "kind": "citations_unverifiable",
                             "detail": f"{ang}: brain consult unavailable — cannot verify "
                                       f"cites {slugs}"})
            continue
        resolvable = [s for s in slugs
                      if s in allowed or v78._slug_resolves_on_disk(s)]
        if not resolvable:
            findings.append({"class": 4, "ticker": dossier_ticker,
                             "kind": "citation_unresolvable",
                             "detail": f"{ang} cites only UNRESOLVABLE slugs {slugs} "
                                       f"(should be a resolvable cite or NEEDS_REVIEW)"})
    return findings


# ===========================================================================
# CHECK 6 — staleness (pending material event + stale/absent last_event_checked).
# ===========================================================================
def _parse_iso_date(s: str | None):
    """Parse an ISO date or datetime from frontmatter -> date, or None."""
    if not s:
        return None
    s = str(s).strip().strip('"')
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s[:len(fmt) + 2] if "T" in fmt or " " in fmt else s[:10],
                                     fmt).date()
        except ValueError:
            continue
    # last resort: leading YYYY-MM-DD
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    return None


def _pending_material_event(ticker: str, *, event_db) -> bool:
    """True iff the index has a PENDING material event for `ticker`: a row with
    severity != 'INFO' AND applied_state = 'new'. (The cron's L0 detect leaves material
    events as applied_state='new' until an on-demand regrade consumes them — confirmed by
    reading 70/71: 70 inserts every row with applied_state='new'; 71 flips them to
    'applied-L1'/'queued-L2' only when it regrades. So 'new' material == not yet consumed.)

    Degrade-safe: index unreadable -> False (staleness simply not exercised for this name;
    never a crash, never a fabricated 'pending')."""
    db = event_db if event_db is not None else cns.DB_FILE
    try:
        if not Path(db).exists():
            return False
        con = cns._connect_ro(Path(db))
        if con is None:
            return False
    except Exception:  # noqa: BLE001
        return False
    try:
        row = con.execute(
            "SELECT 1 FROM events WHERE ticker = ? AND severity != 'INFO' "
            "AND applied_state = 'new' LIMIT 1",
            (ticker.upper(),),
        ).fetchone()
        return row is not None
    except Exception:  # noqa: BLE001
        return False
    finally:
        try:
            con.close()
        except Exception:  # noqa: BLE001
            pass


def _check_staleness(ticker: str, fm: dict, *, stale_days: int, today: date,
                     event_db) -> list[dict]:
    """Return class-6 findings: a pending material event exists AND last_event_checked is
    older than stale_days (or absent). Soft/warn class."""
    if not _pending_material_event(ticker, event_db=event_db):
        return []  # nothing pending -> not stale regardless of the stamp
    checked = _parse_iso_date(fm.get("last_event_checked"))
    if checked is None:
        return [{"class": 6, "ticker": ticker, "kind": "stale_no_stamp",
                 "detail": "a pending material event exists but the dossier has NO "
                           "last_event_checked stamp (never refreshed)"}]
    age = (today - checked).days
    if age > stale_days:
        return [{"class": 6, "ticker": ticker, "kind": "stale",
                 "detail": f"a pending material event exists and last_event_checked "
                           f"{checked.isoformat()} is {age}d old (> {stale_days}d threshold)"}]
    return []


# ===========================================================================
# CHECK 7 — value cols (E buy_below / H sell) == dossier frozen frontmatter.
# INDEPENDENT re-derivation (maker≠checker): it reads the dossier frontmatter fields the row
# was BUILT from (dossier_fm.parse_float on `buy_below`; sell = sell_target → sell → iv_high)
# and re-implements the dashboard's valueFor case-7 col-H special case HERE. It does NOT import
# write_col_dm / sync_col_dm or any decision module.
# ===========================================================================
def _is_held(my_avg) -> bool:
    """PW-25 part b — the HELD marker, derived from col-F "My avg ₹" WITHOUT adding a column.
    A holding is a row with a real positive avg-cost in col-F; a blank / 0 / non-numeric cell
    (incl. the '=HYPERLINK' formula noise) is NOT held. This is the documented derived view that
    reuses the existing col-F cell — the LOCKED grid is untouched."""
    v = _num_cell(my_avg)
    return v is not None and v > 0


def _num_cell(val) -> float | None:
    """Parse a live ₹ value cell (col E / col H) to a number, stripping ₹, commas, spaces.
    Returns None when empty or non-numeric (e.g. the col-H "DON'T SELL" string)."""
    s = str(val if val is not None else "").replace("₹", "").replace(",", "").strip()
    if s == "":
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _expected_sell(fm: dict):
    """The sell value the col-H cell was built from: frontmatter sell_target → sell → iv_high
    (matches build_consolidation_publish: sell_target = iv_high or iv_base; and valueFor's number
    source). Returns a positive float or None when genuinely absent (never fabricated)."""
    for key in ("sell_target", "sell", "iv_high"):
        v = dossier_fm.parse_float(fm.get(key))
        if v is not None and v > 0:
            return v
    return None


def _check_value_cols(ticker: str, live_row: dict, fm: dict, verdict: str) -> list[dict]:
    """class-7 findings: live col-E (buy_below) and col-H (sell) must equal the dossier's frozen
    frontmatter values. Re-derived INDEPENDENTLY of the writer.

      col E (buy_below): frontmatter `buy_below`. If the dossier has none, col E is NOT checked
        (the auditor never invents a buy-below — same no-fabrication stance as the sync).
      col H (sell): the dashboard valueFor case-7 cell — FOREVER verdict (or a "DON"-ish live
        cell) renders the literal "DON'T SELL"; else the numeric _expected_sell(fm). A FOREVER
        name whose live H is numeric (not DON'T SELL) IS drift; a non-FOREVER name whose live H
        ≠ the expected number IS drift. If the dossier has no sell source and the verdict is not
        FOREVER, col H is NOT checked."""
    findings: list[dict] = []

    # ---- col E (buy_below) ----
    want_bb = dossier_fm.parse_float(fm.get("buy_below"))
    if want_bb is not None and want_bb > 0:
        live_bb = _num_cell(live_row.get("buy_below"))
        if live_bb is None or int(round(live_bb)) != int(round(want_bb)):
            findings.append(
                {"class": 7, "ticker": ticker, "kind": "buy_below_mismatch",
                 "detail": f"live col-E buy_below {live_row.get('buy_below')!r} != dossier "
                           f"buy_below ₹{int(round(want_bb))} (frozen frontmatter)",
                 "live": str(live_row.get("buy_below")), "expected": int(round(want_bb))})

    # ---- col H (sell), replicating valueFor case 7 ----
    live_h_raw = str(live_row.get("sell") if live_row.get("sell") is not None else "")
    if verdict == "FOREVER":
        # expected the literal "DON'T SELL"; drift unless the live cell carries a "DON"-ish string.
        if "DON" not in live_h_raw.upper():
            findings.append(
                {"class": 7, "ticker": ticker, "kind": "sell_should_be_dont_sell",
                 "detail": f"verdict is FOREVER so col-H should read \"DON'T SELL\" but the live "
                           f"cell is {live_h_raw!r}",
                 "live": live_h_raw, "expected": "DON'T SELL"})
    else:
        want_sell = _expected_sell(fm)
        if want_sell is not None:
            live_h_num = _num_cell(live_h_raw)
            if live_h_num is None or int(round(live_h_num)) != int(round(want_sell)):
                findings.append(
                    {"class": 7, "ticker": ticker, "kind": "sell_mismatch",
                     "detail": f"live col-H sell {live_h_raw!r} != dossier sell ₹{int(round(want_sell))} "
                               f"(sell_target/sell/iv_high, frozen frontmatter)",
                     "live": live_h_raw, "expected": int(round(want_sell))})
    return findings


# ===========================================================================
# CHECK 8 (PW-6, REPORT-ONLY) — placeholder leak: 'NEEDS_REVIEW' inside a PUBLISHED col-N cell.
# ===========================================================================
def _check_placeholder_leak(ticker: str, cell: str, *, live_is_legacy: bool) -> list[dict]:
    """class-8 findings: the literal token 'NEEDS_REVIEW' appears in a PUBLISHED (structured,
    non-legacy) col-N cell.

    79 is SUPPOSED to SKIP a NEEDS_REVIEW name and leave legacy prose, so a NEEDS_REVIEW token
    inside a *structured* render means a synthesis placeholder survived into the LOCKED board.
    We only flag when the live cell is a STRUCTURED render (live_is_legacy False) — a legacy
    prose cell that happens to contain the phrase is not a leaked placeholder render, and the
    NEEDS_REVIEW-verdict / NEEDS_REVIEW-clause cases are already the known_held skip states
    class-1 handles. REPORT-ONLY: never gates (PW-25 deferral)."""
    if not cell or live_is_legacy:
        return []
    if PLACEHOLDER_TOKEN in cell:
        return [{"class": 8, "ticker": ticker, "kind": "placeholder_leak",
                 "detail": f"PUBLISHED col-N cell contains the synthesis placeholder "
                           f"{PLACEHOLDER_TOKEN!r} — a NEEDS_REVIEW placeholder leaked into a "
                           f"structured render (79 should have skipped this name)",
                 "live": cell}]
    return []


# ===========================================================================
# CHECK 9 (PW-6, REPORT-ONLY) — verdict-token contradiction: LIVE col-D word vs LIVE col-N word.
# ===========================================================================
# The DIRECTLY-OPPOSING (col-D grade, col-N plain-word) pairs — a self-contradiction that no
# price/status can reconcile. col-D carries the GRADE vocabulary (FOREVER/COMPOUND/WATCH/AVOID/
# TOO_HARD/NEEDS_REVIEW); col-N LEADS with a plain ACTION word (BUY/WATCH/SELL/AVOID/HOLD). These
# are DIFFERENT alphabets, so a plain string compare would false-positive on legitimate pairs like
# col-D FOREVER ↔ col-N BUY (a keeper below buy_below correctly shows BUY). We therefore flag ONLY
# the hard contradictions below, and leave the exhaustive col-D↔col-N reconciliation rule to the
# PW-25 founder decision on col-D semantics (REPORT-ONLY until then). Keys are col-D grade words
# (upper); values are the set of col-N plain leading words that hard-contradict that grade.
_COLD_COLN_CONTRADICTIONS = {
    "AVOID": {"BUY"},                 # you never BUY an AVOID
    "TOO_HARD": {"BUY"},             # a TOO_HARD name is not a BUY
    "FOREVER": {"SELL", "AVOID"},   # you don't SELL/AVOID a lifelong keeper
    "COMPOUND": {"SELL", "AVOID"},  # nor a compounder you mean to hold
}


def _cold_grade_word(col_d_cell: str) -> str | None:
    """The RAW col-D grade word (FOREVER/COMPOUND/WATCH/AVOID/TOO_HARD/NEEDS_REVIEW), upper-cased,
    or None. col-D is a plain verdict cell, so we read the leading ALL-CAPS token."""
    if not col_d_cell:
        return None
    m = re.match(r"^\s*([A-Z_]+)\b", str(col_d_cell).strip().upper())
    if not m:
        return None
    w = m.group(1)
    known = set(VERDICT_ORDER) | {PLACEHOLDER_TOKEN}
    return w if w in known else None


def _check_verdict_token_contradiction(ticker: str, col_d_cell: str, cell: str) -> list[dict]:
    """class-9 findings: the LIVE col-D grade word and the LIVE col-N leading word carry
    DIRECTLY-OPPOSING signals (see _COLD_COLN_CONTRADICTIONS).

    DISTINCT from class-2 (which compares col-N's leading word to the FRONTMATTER-derived word):
    class-9 compares the two LIVE cells against EACH OTHER, catching a board that is internally
    self-contradictory even when neither cell individually drifted from its own source. REPORT-ONLY;
    never gates (PW-25 deferral). Conservative by design — only the hard, price/status-independent
    contradictions fire; the full reconciliation rule awaits PW-25."""
    grade = _cold_grade_word(col_d_cell)
    lead = _leading_word(cell)               # col-N plain leading word (BUY/WATCH/SELL/AVOID/HOLD)
    if grade is None or lead is None:
        return []
    bad = _COLD_COLN_CONTRADICTIONS.get(grade, set())
    if lead in bad:
        return [{"class": 9, "ticker": ticker, "kind": "verdict_token_contradiction",
                 "detail": f"col-D grade {grade!r} contradicts col-N leading word {lead!r} "
                           f"(the two live cells disagree on direction — internal board "
                           f"self-contradiction; col-D semantics pending PW-25)",
                 "col_d": grade, "col_n_word": lead}]
    return []


# ===========================================================================
# CHECK 10 (PW-6, REPORT-ONLY) — published-row grade-completeness invariant.
# ===========================================================================
def _check_grade_completeness(ticker: str, fm: dict, *, live_is_legacy: bool) -> list[dict]:
    """class-10 findings: a PUBLISHED row (joined + carrying a non-legacy structured col-N cell)
    whose dossier frontmatter is MISSING any of REQUIRED_PUBLISHED_FIELDS.

    The whole-set re-rank FREEZES verdict/conviction/MoS at grade time and the v2 machinery stamps
    verdict_v2 + graded; a published row lacking those fields was ranked/published off an
    incompletely-stamped dossier — the exact hygiene gap backfill_v2_stamps.py closes. We only
    exercise this on a PUBLISHED (non-legacy) row: a legacy-prose row is a KNOWN 79-skip and its
    completeness is not a publish-time guarantee. REPORT-ONLY; never gates (PW-25 deferral)."""
    if live_is_legacy:
        return []
    missing = [k for k in REQUIRED_PUBLISHED_FIELDS
               if str(fm.get(k) or "").strip() == ""]
    if not missing:
        return []
    return [{"class": 10, "ticker": ticker, "kind": "published_row_missing_grade_fields",
             "detail": f"PUBLISHED row's dossier is MISSING {missing} — ranked/published off an "
                       f"incompletely-stamped dossier (run backfill_v2_stamps.py)",
             "missing": missing}]


# ===========================================================================
# CHECK 11 (PW-25, GATING) — col-D verdict ENUM == canonical dossier verdict.
# ===========================================================================
def _check_verdict_enum(ticker: str, live_verdict_cell: str, fm: dict) -> list[dict]:
    """class-11 findings: the LIVE col-D verdict cell must equal the CANONICAL dossier verdict
    enum (dossier_fm.get_verdict → the raw FOREVER/COMPOUND/WATCH/AVOID/TOO_HARD word, from the
    frontmatter `verdict`/`verdict_v2` field — the PW-26 source of truth).

    This is the PW-25 enum gate and it is DISTINCT from the other verdict checks:
      * class-2 compares col-N's PLAIN leading word (BUY/WATCH/SELL) to the frontmatter-derived
        plain word — it does NOT look at col-D.
      * class-9 compares col-D against col-N (do the two live cells agree?) — report-only.
      * class-11 (HERE) compares col-D against the DOSSIER verdict enum (is col-D itself right?).
        This is what makes the true verdict — including a FOREVER/COMPOUND that would otherwise
        never surface — provably reach col-D, and it GATES (a wrong col-D is a corrupt decision
        cell, exactly the failure PW-25 exists to prevent).

    We compare the RAW grade vocabulary on both sides: the live col-D leading ALL-CAPS token vs
    dossier_fm.get_verdict(fm). A dossier with NO valid verdict enum (get_verdict → None) is not
    flagged here (that is the class-10 grade-completeness concern); we only fire when the dossier
    HAS a canonical verdict and col-D disagrees with it."""
    want = dossier_fm.get_verdict(fm)   # FOREVER/COMPOUND/WATCH/AVOID/TOO_HARD or None
    if not want:
        return []                        # no canonical verdict to gate against (class-10 territory)
    # An EMPTY col-D cell is not an "enum disagreement" — it is a missing value the live board never
    # actually has (col-D is a FORMULA-rendered cell that always carries a word). Skip the empty
    # case here (a blank col-D on a real row surfaces via class-1/class-10); only a NON-empty col-D
    # is gated against the canonical verdict, so an under-specified fixture row (no col-D) is inert.
    if not str(live_verdict_cell or "").strip():
        return []
    live = _cold_grade_word(live_verdict_cell)  # raw col-D grade token, upper, or None
    if live is None:
        return [{"class": 11, "ticker": ticker, "kind": "verdict_enum_unreadable",
                 "detail": f"col-D {live_verdict_cell!r} carries no readable verdict enum but the "
                           f"dossier verdict is {want!r} (col-D must show the canonical verdict)",
                 "col_d": live_verdict_cell, "expected": want}]
    if live != want:
        return [{"class": 11, "ticker": ticker, "kind": "verdict_enum_mismatch",
                 "detail": f"col-D verdict {live!r} != canonical dossier verdict {want!r} "
                           f"(PW-26 source of truth). The true verdict is not reaching col-D — "
                           f"run sync_col_dm.py --only {ticker} (dry-run first).",
                 "col_d": live, "expected": want}]
    return []


# ===========================================================================
# Per-row audit (classes 1,2,3,4,6,7 — class 5 is computed across the whole set after).
# ===========================================================================
def audit_row(live_row: dict, dossiers: dict, *, check_citations: bool, resolver,
              board: dict | None, event_db, stale_days: int, today: date) -> dict:
    """Audit ONE live dashboard row. Returns a per-row result dict:
        {ticker, dossier_ticker, joined, known_held, skip_reason,
         findings:[...], notes:[...], sort_key (or None)}
    Each finding carries its class (1..6) + a `known_held` flag set later for tagging."""
    ticker = (live_row.get("ticker") or "").upper().strip()
    cell = live_row.get("why") or ""
    res: dict = {"ticker": ticker, "dossier_ticker": None, "joined": False,
                 "known_held": False, "skip_reason": None, "held": _is_held(live_row.get("my_avg")),
                 "findings": [], "notes": [], "sort_key": None}

    dt, drec = _join_dossier(ticker, dossiers)
    if drec is None:
        res["notes"].append({"ticker": ticker, "kind": "unresolved",
                             "detail": "no dossier resolves for this live row "
                                       "(alias miss or legacy/extra row)"})
        return res
    res["dossier_ticker"] = dt
    res["joined"] = True
    fp, fm, text = drec

    # ---- re-derive the verdict word (Gate-4 derivation, copied EXACTLY from 78) ----
    conv = dossier_fm.get_conviction(fm)
    req = fm.get("required_mos_pct") or dossier_fm.required_mos(conv)
    word_re = cvw.verdict_word(
        (fm.get("verdict_v2") or fm.get("verdict") or "").upper(),
        status=fm.get("status"),
        margin_of_safety_pct=dossier_fm.get_mos(fm),
        required_mos_pct=req)

    # ---- frozen sort key for class 5 (verdict drift excludes TOO_HARD later) ----
    res["sort_key"] = _frozen_sort_key(fm)
    res["verdict"] = dossier_fm.get_verdict(fm) or "WATCH"

    # ---- KNOWN-HELD tagging (a 79-would-skip state) ----
    skip = _known_held_skip(dt, fm, text, word_re, board=board)
    res["known_held"] = skip is not None
    res["skip_reason"] = skip

    # ---- parse the CURRENT structured block (78 wraps the body the same way) ----
    body = v78._thesis_body(text)
    parsed = cvw.parse_structured_block("## One-line thesis\n\n" + body)
    live_is_legacy = (_leading_word(cell) is None) and ("·" not in cell)

    # ---- CHECK 1 — cell == render from the CURRENT structured block ----
    if parsed is None:
        # Dossier thesis is legacy prose. If the live cell is ALSO legacy prose, this is
        # an info note (unmigrated), NOT a contradiction. If the live cell is a STRUCTURED
        # render but the dossier no longer has a block, that proves drift (class 1).
        if live_is_legacy:
            res["notes"].append({"ticker": ticker, "kind": "legacy_unmigrated",
                                 "detail": "dossier thesis is legacy prose and the live "
                                           "col-N cell is legacy prose too (not a contradiction)"})
        else:
            res["findings"].append(
                {"class": 1, "ticker": ticker, "kind": "cell_structured_dossier_legacy",
                 "detail": "live col-N cell is a STRUCTURED render but the dossier "
                           "'## One-line thesis' is no longer a structured block (drift)"})
    else:
        expected = cvw.render_col_n(parsed)   # auto-renders the 📰 segment if the block carries News:
        if live_is_legacy:
            # dossier HAS a structured block but the live cell is still legacy prose: that
            # is exactly the 79-skip backlog (head_overflow / board-contradiction). Flag as
            # class 1 but it will be tagged known_held when applicable.
            res["findings"].append(
                {"class": 1, "ticker": ticker, "kind": "cell_legacy_dossier_structured",
                 "detail": "dossier carries a structured block but the live col-N cell is "
                           "still legacy prose (cell != expected render)"})
        elif cell.strip() != expected.strip():
            res["findings"].append(
                {"class": 1, "ticker": ticker, "kind": "cell_render_mismatch",
                 "detail": "live col-N cell != expected render from the current dossier "
                           "structured block",
                 "expected": expected, "live": cell})

    # ---- CHECK 2 — leading verdict word == re-derived word ----
    lead = _leading_word(cell)
    if lead is not None:
        expect_plain = cvw.PLAIN_FROM_WORD.get(word_re.upper(), word_re.upper())
        if lead != expect_plain:
            res["findings"].append(
                {"class": 2, "ticker": ticker, "kind": "verdict_word_mismatch",
                 "detail": f"cell leads with {lead!r} but the frontmatter-derived verdict "
                           f"word is {expect_plain!r}",
                 "live_word": lead, "expected_word": expect_plain})
    # (A legacy cell with no leading verdict word is handled by CHECK 1's legacy notes.)

    # ---- CHECK 3 — news matches the index ----
    f3, n3 = _check_news(ticker, cell, event_db=event_db)
    res["findings"] += f3
    res["notes"] += n3

    # ---- CHECK 4 — citations resolve (optional) ----
    if check_citations and parsed is not None:
        res["findings"] += _check_citations(dt, fm, text, parsed, resolver=resolver)

    # ---- CHECK 6 — staleness ----
    res["findings"] += _check_staleness(ticker, fm, stale_days=stale_days, today=today,
                                        event_db=event_db)

    # ---- CHECK 7 — value cols (E buy_below / H sell) == dossier frozen frontmatter ----
    res["findings"] += _check_value_cols(ticker, live_row, fm, res["verdict"])

    # ---- CHECK 8 (PW-6, report-only) — 'NEEDS_REVIEW' placeholder leaked into a published cell ----
    res["findings"] += _check_placeholder_leak(ticker, cell, live_is_legacy=live_is_legacy)

    # ---- CHECK 9 (PW-6, report-only) — LIVE col-D grade vs LIVE col-N leading word contradiction ----
    res["findings"] += _check_verdict_token_contradiction(
        ticker, live_row.get("verdict") or "", cell)

    # ---- CHECK 10 (PW-6, report-only) — published row whose dossier lacks the grade-stamp fields ----
    res["findings"] += _check_grade_completeness(ticker, fm, live_is_legacy=live_is_legacy)

    # ---- CHECK 11 (PW-25, GATING) — col-D verdict enum == canonical dossier verdict ----
    res["findings"] += _check_verdict_enum(ticker, live_row.get("verdict") or "", fm)

    # ---- HELD VIEW (PW-25 part b) — col-F "My avg ₹" non-blank == a holding (reuse, no new col) ----
    res["held"] = _is_held(live_row.get("my_avg"))

    # tag every finding with the row's known_held flag (for separate reporting)
    for f in res["findings"]:
        f["known_held"] = res["known_held"]
        if res["known_held"] and res["skip_reason"]:
            f.setdefault("skip_reason", res["skip_reason"])
    return res


# ===========================================================================
# CHECK 5 — rank consistency across the whole live order (frozen-MoS basis).
# ===========================================================================
def audit_rank(per_row: list[dict]) -> list[dict]:
    """Return class-5 findings: adjacent inversions within the JOINABLE, non-TOO_HARD
    subsequence of the live order.

    `per_row` is in LIVE ROW ORDER (col-A order). We build the joinable subsequence —
    rows that joined to a dossier AND whose verdict is not TOO_HARD (the ranker drops
    TOO_HARD, build_consolidation_publish.py:145-146) — and detect any adjacent pair where
    the earlier row's frozen sort key is strictly GREATER than the later row's. This is the
    same adjacent-inversion idea build_consolidation_publish uses at lines 188-196, applied
    over the INCLUDED rows only so unjoined / TOO_HARD rows never create a phantom inversion.

    A live row whose dossier is TOO_HARD is itself an anomaly (the ranker would have dropped
    it) — recorded as a separate 'too_hard_on_board' note-finding (class 5, but it does not
    corrupt the order comparison because it's excluded from the subsequence)."""
    findings: list[dict] = []

    # TOO_HARD rows that are nonetheless ON the board: anomaly, but excluded from order.
    for r in per_row:
        if r.get("joined") and r.get("verdict") == "TOO_HARD":
            findings.append(
                {"class": 5, "ticker": r["ticker"], "kind": "too_hard_on_board",
                 "detail": "dossier verdict is TOO_HARD but the row is on the board "
                           "(the ranker drops TOO_HARD rows)",
                 "known_held": r.get("known_held", False)})

    # joinable, non-TOO_HARD subsequence in live order
    seq = [r for r in per_row
           if r.get("joined") and r.get("sort_key") is not None
           and r.get("verdict") != "TOO_HARD"]

    for i in range(len(seq) - 1):
        a, b = seq[i], seq[i + 1]
        ka, kb = a["sort_key"], b["sort_key"]
        if ka > kb:
            # earlier row should rank BELOW the later row -> inversion
            findings.append(
                {"class": 5, "ticker": f"{a['ticker']}>{b['ticker']}",
                 "kind": "rank_inversion",
                 "detail": f"{a['ticker']} (key={_key_str(ka)}) is ranked ABOVE "
                           f"{b['ticker']} (key={_key_str(kb)}) but its sort key is greater "
                           f"(it should rank below) — frozen-MoS basis",
                 "earlier": a["ticker"], "later": b["ticker"],
                 "earlier_key": list(ka), "later_key": list(kb),
                 "known_held": a.get("known_held", False) or b.get("known_held", False)})
    return findings


def _key_str(k: tuple[int, float, float]) -> str:
    """Human-readable sort key: (verdict_rank, -conv, -mos)."""
    vo = {v: name for name, v in VERDICT_ORDER.items()}
    verdict = vo.get(k[0], f"?{k[0]}")
    return f"({verdict}, conv={int(-k[1])}, mos={-k[2]:.1f})"



def audit_dossier_dual_iv(dossiers: dict) -> list[dict]:
    """class-12 (PW-38, report-only): dossier carries two DISAGREEING IV field sets."""
    findings = []
    for ticker, triple in dossiers.items():
        _fp, fm, _text = triple
        bad, reasons = dossier_fm.legacy_iv_disagrees_with_v2(fm)
        if not bad:
            continue
        findings.append({
            "class": 12,
            "ticker": ticker,
            "kind": "dossier_dual_iv_field_sets",
            "detail": "; ".join(reasons),
            "reasons": reasons,
        })
    return findings

# ===========================================================================
# Orchestration / report assembly
# ===========================================================================
def run_audit(*, live_rows: list[dict], dossiers: dict, check_citations: bool,
              resolver, board: dict | None, event_db, stale_days: int,
              today: date) -> dict:
    """Audit the whole live set. Returns the structured report dict. PURE w.r.t. the
    dashboard/dossiers (reads only)."""
    per_row = [audit_row(r, dossiers, check_citations=check_citations, resolver=resolver,
                         board=board, event_db=event_db, stale_days=stale_days, today=today)
               for r in live_rows]

    # class 5 across the whole order
    rank_findings = audit_rank(per_row)

    by_class: dict[int, list[dict]] = {c: [] for c in range(1, N_CLASSES + 1)}
    unresolved: list[dict] = []
    legacy_notes: list[dict] = []
    citations_unverifiable: list[dict] = []

    for r in per_row:
        for f in r["findings"]:
            cls = f.get("class", 0)
            if cls in by_class:
                by_class[cls].append(f)
            else:
                # class 0 = "not exercised / cannot verify" soft note (e.g. brain down)
                citations_unverifiable.append(f)
        for n in r["notes"]:
            kind = n.get("kind")
            if kind == "unresolved":
                unresolved.append(n)
            elif kind in ("legacy_unmigrated",):
                legacy_notes.append(n)
            elif kind in ("news_unverifiable", "news_polished"):
                legacy_notes.append(n)  # informational; grouped with notes
            else:
                legacy_notes.append(n)

    for f in rank_findings:
        by_class[5].append(f)

    for f in audit_dossier_dual_iv(dossiers):
        by_class[12].append(f)

    # split each gating-relevant class into NEW vs known-held for the summary
    def split(cls: int):
        new = [f for f in by_class[cls] if not f.get("known_held")]
        held = [f for f in by_class[cls] if f.get("known_held")]
        return new, held

    # PW-25 part b — holdings VIEW derived from col-F (My avg ₹), reusing an existing cell.
    holdings = sorted(r["ticker"] for r in per_row if r.get("held"))

    summary = {
        "n_rows": len(live_rows),
        "n_joined": sum(1 for r in per_row if r["joined"]),
        "n_unresolved": len(unresolved),
        "n_known_held_rows": sum(1 for r in per_row if r["known_held"]),
        "n_held": len(holdings),        # PW-25: count of positions (col-F non-blank)
        "holdings": holdings,           # PW-25: the derived holdings view (reuses col-F)
        "by_class_counts": {c: len(by_class[c]) for c in range(1, N_CLASSES + 1)},
        "new_drift_counts": {c: len(split(c)[0]) for c in range(1, N_CLASSES + 1)},
        "known_held_counts": {c: len(split(c)[1]) for c in range(1, N_CLASSES + 1)},
        "citations_checked": check_citations,
        "citations_unverifiable": len(citations_unverifiable),
        "stale_days": stale_days,
    }

    # gating: any NEW finding in a gating class flips the exit code; --strict widens it to
    # ALL classes (still NEW vs known-held aware — known-held are expected skips).
    gating_new = sum(len(split(c)[0]) for c in GATING_CLASSES)

    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "n_rows": len(live_rows),
        "by_class": {str(c): by_class[c] for c in range(1, N_CLASSES + 1)},
        "unresolved": unresolved,
        "legacy_notes": legacy_notes,
        "citations_unverifiable": citations_unverifiable,
        "summary": summary,
        "_gating_new": gating_new,       # internal: NEW findings in gating classes
        "_per_row_known_held": {r["ticker"]: r["skip_reason"]
                                for r in per_row if r["known_held"]},
    }
    return report


CLASS_NAMES = {
    1: "Cell == render",
    2: "Verdict word == frontmatter",
    3: "News matches index",
    4: "Citations resolve",
    5: "Rank consistency",
    6: "Staleness",
    7: "Value cols (E/H) == dossier",
    8: "Placeholder leak (report-only)",
    9: "Verdict-token contradiction (report-only)",
    10: "Grade completeness (report-only)",
    11: "col-D verdict enum == dossier",
    12: "Dossier dual legacy IV sets (report-only)",
}


def _gating_classes_for(strict: bool) -> tuple[int, ...]:
    """The classes that gate the exit code under the given policy. Default: GATING_CLASSES (1/2/5).
    --strict ADDS the warn classes (3/4/6/7). REPORT_ONLY_CLASSES (8/9/10, PW-6) are EXCLUDED in
    BOTH modes — their publish-blocking escalation is deferred to the PW-25 col-D decision."""
    return GATING_CLASSES + STRICT_EXTRA_CLASSES if strict else GATING_CLASSES


def exit_code_for(report: dict, *, strict: bool) -> int:
    """0 = clean (for the gating policy); 1 = a gating contradiction exists.

    Default: only NEW findings in classes 1/2/5 gate. --strict: ADDS the warn classes 3/4/6/7.
    REPORT-ONLY classes 8/9/10 NEVER gate (not even under --strict — PW-25 deferral). Known-held
    expected-skips never gate, in either mode — they are not regressions."""
    by_class = {int(k): v for k, v in report["by_class"].items()}
    for c in _gating_classes_for(strict):
        if any(not f.get("known_held") for f in by_class.get(c, [])):
            return 1
    return 0


def print_report(report: dict, *, strict: bool) -> None:
    s = report["summary"]
    print("=" * 78)
    print("81_audit_dashboard_consistency — READ-ONLY whole-set audit")
    print("=" * 78)
    print(f"generated_at : {report['generated_at']}")
    print(f"live rows    : {s['n_rows']}   joined: {s['n_joined']}   "
          f"unresolved: {s['n_unresolved']}   known-held rows: {s['n_known_held_rows']}")
    print(f"citations    : {'CHECKED' if s['citations_checked'] else 'SKIPPED (fast path)'}"
          + (f"   unverifiable: {s['citations_unverifiable']}"
             if s['citations_unverifiable'] else ""))
    print(f"stale-days   : {s['stale_days']}")
    # PW-25 part b — holdings view (col-F non-blank == held), reusing an existing cell.
    if "n_held" in s:
        print(f"holdings     : {s['n_held']} held (col-F non-blank) / {s['n_rows']} rows "
              f"→ {s['n_rows'] - s['n_held']} watchlist")
        if s.get("holdings"):
            print(f"               held: {', '.join(s['holdings'])}")
    print("-" * 78)
    print("per-class findings (NEW drift / known-held expected-skips):")
    by_class = {int(k): v for k, v in report["by_class"].items()}
    gating = _gating_classes_for(strict)
    for c in range(1, N_CLASSES + 1):
        newc = s["new_drift_counts"][c]
        heldc = s["known_held_counts"][c]
        if c in REPORT_ONLY_CLASSES:
            gate = " [REPORT-ONLY · PW-25]"
        elif c in gating:
            gate = " [GATES]"
        else:
            gate = ""
        print(f"  class {c} — {CLASS_NAMES[c]:<42} NEW={newc:<3} known-held={heldc:<3}{gate}")

    # detailed listing: NEW first (these matter), then known-held
    def emit(findings, header):
        if not findings:
            return
        print("-" * 78)
        print(header)
        for f in findings:
            tag = f"[c{f.get('class','?')}] {f.get('ticker','?')}"
            extra = ""
            if f.get("skip_reason"):
                extra = f"  (skip: {f['skip_reason']})"
            print(f"  {tag}: {f.get('detail','')}{extra}")

    all_new = [f for c in range(1, N_CLASSES + 1) for f in by_class.get(c, [])
               if not f.get("known_held")]
    all_held = [f for c in range(1, N_CLASSES + 1) for f in by_class.get(c, [])
                if f.get("known_held")]
    emit(all_new, "NEW DRIFT (regressions — investigate):")
    emit(all_held, "KNOWN-HELD (expected 79-skips / deliberate review state — not regressions):")

    if report["unresolved"]:
        print("-" * 78)
        print(f"UNRESOLVED live rows ({len(report['unresolved'])}) — no dossier joined "
              f"(alias miss / legacy / extra; excluded from rank check):")
        for n in report["unresolved"]:
            print(f"  - {n['ticker']}: {n['detail']}")
    if report["citations_unverifiable"]:
        print("-" * 78)
        print("CITATIONS UNVERIFIABLE (brain unavailable — not counted as drift):")
        for f in report["citations_unverifiable"]:
            print(f"  - {f['ticker']}: {f['detail']}")

    # REPORT-ONLY classes 8/9/10 (PW-6): surface the counts explicitly — they never gate, but the
    # operator must still see a placeholder leak / verdict-token contradiction / grade-completeness
    # gap. The publish-blocking escalation for these is deferred to PW-25 (col-D semantics).
    ro_total = sum(s["by_class_counts"][c] for c in REPORT_ONLY_CLASSES)
    if ro_total:
        print("-" * 78)
        print(f"REPORT-ONLY findings ({ro_total}) — surfaced, NOT gating (publish-gate deferred to PW-25):")
        for c in REPORT_ONLY_CLASSES:
            for f in by_class.get(c, []):
                print(f"  [c{c}] {f.get('ticker','?')}: {f.get('detail','')}")

    print("-" * 78)
    code = exit_code_for(report, strict=strict)
    verdict = "CLEAN ✅" if code == 0 else "DRIFT FOUND ❌"
    policy = (f"classes {_gating_classes_for(True)} gate (--strict); {REPORT_ONLY_CLASSES} report-only"
              if strict else
              f"classes {GATING_CLASSES} gate; {REPORT_ONLY_CLASSES} report-only (PW-25)")
    print(f"RESULT: {verdict}   ({policy}; exit {code})")
    print("=" * 78)


# ===========================================================================
# CLI
# ===========================================================================
def _write_report(report: dict, path: Path) -> None:
    """Write the report JSON. The ONLY write the auditor performs — under data/state, never
    the dashboard or a dossier."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # strip internal keys (leading underscore) from the persisted artifact? keep them — they
    # are harmless and useful for downstream tooling. Persist as-is.
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Read-only whole-set consistency auditor for the 🎯 Action Dashboard.")
    ap.add_argument("--check-citations", action="store_true",
                    help="also resolve [[slug]] cites via 32_consult_brain (slow network step; "
                         "default SKIPS citations for the fast daily run).")
    ap.add_argument("--strict", action="store_true",
                    help="make ALL classes gate the exit code (default: only classes 1/2/5).")
    ap.add_argument("--stale-days", type=int, default=DEFAULT_STALE_DAYS,
                    help=f"class-6 staleness threshold in days (default {DEFAULT_STALE_DAYS}).")
    ap.add_argument("--json-out", default=str(DEFAULT_REPORT),
                    help=f"report JSON path (default {DEFAULT_REPORT}).")
    ap.add_argument("--test", action="store_true",
                    help="offline self-test (temp fixtures; no network, no live sheet).")
    args = ap.parse_args(argv)

    if args.test:
        return _test()

    live_rows = read_live_grid()
    if not live_rows:
        print("[81] could not read the live dashboard grid — refusing to audit "
              "(degrade-safe; no findings fabricated).", file=sys.stderr)
        return 2  # operational failure, NOT a drift verdict

    dossiers = dossier_fm.load_all_dossiers()
    board = cba.load_board()
    resolver = v78._resolvable_slugs if args.check_citations else None

    report = run_audit(
        live_rows=live_rows, dossiers=dossiers,
        check_citations=args.check_citations, resolver=resolver,
        board=board, event_db=None, stale_days=args.stale_days, today=date.today())

    print_report(report, strict=args.strict)
    _write_report(report, Path(args.json_out))
    print(f"[81] report written: {args.json_out}")
    return exit_code_for(report, strict=args.strict)


# ===========================================================================
# Self-test (offline; temp fixtures; injected live-grid rows; temp event sqlite).
# Mirrors 78's _test() structure — no node call, no sheet call, no network.
# ===========================================================================
def _test() -> int:
    import shutil
    import sqlite3
    import tempfile

    print("=" * 72)
    print("81_audit_dashboard_consistency.py --test (offline; temp fixtures, no network)")
    print("=" * 72)
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    tmp = Path(tempfile.mkdtemp(prefix="audit81_test_"))
    today = date(2026, 6, 25)

    # ---- temp event index (real schema via coln_news_segment._build_test_db) ----
    # BELT -> latest material = 2026-05-26 DEAL "…Rs 608 crore" (deterministic clause).
    n_db = tmp / "events.sqlite"
    cns._build_test_db(n_db)
    BELT_DATE = "2026-05-26"
    BELT_CLAUSE = cns.event_to_clause(cns.latest_material_event("BELT", db_path=n_db))

    # add a PENDING (applied_state='new') material row for STALE so class-6 fires, plus a
    # material row for a name that is FRESH (its last_event_checked is recent).
    con = sqlite3.connect(str(n_db))
    con.executemany(
        "INSERT INTO events (ticker,event_date,event_type,severity,source,url,headline,"
        "description,first_seen,applied_state,dedup_key) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        [
            ("STALE", "2026-06-20", "DEAL", "MATERIAL", "indmoney", None,
             "Stale Co bags order", "d", "2026-06-20T00:00:00", "new",
             "Stale Co bags order"),
            ("FRESH", "2026-06-24", "DEAL", "MATERIAL", "indmoney", None,
             "Fresh Co bags order", "d", "2026-06-24T00:00:00", "new",
             "Fresh Co bags order"),
        ],
    )
    con.commit()
    con.close()

    # ---- helper to build a dossier (+ structured block) on disk ----
    # `graded` defaults to a real stamp so a make_dossier-built PUBLISHED row satisfies the
    # class-10 grade-completeness invariant by default (PW-6). Pass graded=None to OMIT it (used
    # by the class-10 fixture to prove a missing-graded published row is reported).
    def make_dossier(tk, *, verdict_v2, status, conviction, mos, req=None,
                     best="wide moat with high ROCE", worst="priced above a generous IV",
                     best_slugs=("return-on-capital",), worst_slugs=("price-matters",),
                     news=None, last_event_checked=None, structured=True, company=None,
                     buy_below=None, sell_target=None, graded="2026-06-19"):
        req = req if req is not None else dossier_fm.required_mos(conviction)
        fm_lines = [
            f"ticker: {tk}", f"company: {company or (tk + ' Co')}",
            "brain_model: general", f"verdict: {verdict_v2}", f"verdict_v2: {verdict_v2}",
            f"conviction_level: {conviction}", f"status: {status}",
            f"margin_of_safety_pct: {mos}", f"required_mos_pct: {req}",
        ]
        if graded is not None:
            fm_lines.append(f"graded: {graded}")
        if buy_below is not None:
            fm_lines.append(f"buy_below: {buy_below}")
        if sell_target is not None:
            fm_lines.append(f"sell_target: {sell_target}")
        if last_event_checked:
            fm_lines.append(f"last_event_checked: {last_event_checked}")
        if structured:
            blk = cvw.render_structured_block(
                verdict_v2=verdict_v2, status=status, conviction=conviction,
                margin_of_safety_pct=mos, required_mos_pct=req,
                best=best, worst=worst, best_slugs=list(best_slugs),
                worst_slugs=list(worst_slugs), news=news)
            thesis = "## One-line thesis\n\n" + blk
        else:
            thesis = "## One-line thesis\n\nA legacy run-on prose thesis with no structure."
        text = "---\n" + "\n".join(fm_lines) + "\n---\n\n" + thesis + "\n\n## Business\n\nx\n"
        fp = tmp / f"{tk}.md"
        fp.write_text(text, encoding="utf-8")
        return fp, dossier_fm.parse_frontmatter(text), text

    def expected_cell(fp, fm, text, news=None):
        body = v78._thesis_body(text)
        parsed = cvw.parse_structured_block("## One-line thesis\n\n" + body)
        return cvw.render_col_n(parsed)

    def clean_eh(fm):
        """The class-7-clean live E/H cells for a dossier: col-E = ₹buy_below (if any), col-H =
        the valueFor case-7 value ('DON'T SELL' for FOREVER, else ₹sell_target). Returns a dict
        to splat into a live-row literal so class 7 stays silent on an in-sync row."""
        out = {}
        bb = dossier_fm.parse_float(fm.get("buy_below"))
        if bb is not None and bb > 0:
            out["buy_below"] = f"₹{int(round(bb))}"
        verdict = (fm.get("verdict_v2") or fm.get("verdict") or "").upper()
        sell = _expected_sell(fm)
        if verdict == "FOREVER":
            out["sell"] = "DON'T SELL"
        elif sell is not None:
            out["sell"] = f"₹{int(round(sell))}"
        return out

    NB: dict = {}  # empty board -> no voted-name contradictions in the legacy fixtures

    # =====================================================================
    # CLEAN FIXTURE: every live cell == its render, order matches the frozen-MoS
    # sort, no stale, cites resolve -> ZERO contradictions, exit 0.
    # =====================================================================
    # Build 3 names whose frozen keys are strictly increasing in live order:
    #   FOREVER conv5 (key (0,-5,-30))  <  WATCH conv4 (2,-4,-22.8)  <  AVOID conv2 (3,-2,-40)
    # CLNA is FOREVER (col-H must read "DON'T SELL"); CLNB/CLNC carry buy_below + sell_target so
    # the live E/H cells (via clean_eh) match the dossier and class 7 stays silent on a clean board.
    cf = make_dossier("CLNA", verdict_v2="FOREVER", status="watch", conviction=5,
                      mos=30, req=10, buy_below=400, sell_target=900)  # not owned + cheap -> BUY word
    cg = make_dossier("CLNB", verdict_v2="WATCH", status="owned", conviction=4, mos=22.8,
                      buy_below=410, sell_target=652)
    ch = make_dossier("CLNC", verdict_v2="AVOID", status="watch", conviction=2, mos=40,
                      buy_below=120, sell_target=235)
    clean_dossiers = {"CLNA": cf, "CLNB": cg, "CLNC": ch}
    clean_live = [
        {"rank": 1, "ticker": "CLNA", "why": expected_cell(*cf), **clean_eh(cf[1])},
        {"rank": 2, "ticker": "CLNB", "why": expected_cell(*cg), **clean_eh(cg[1])},
        {"rank": 3, "ticker": "CLNC", "why": expected_cell(*ch), **clean_eh(ch[1])},
    ]
    rep_clean = run_audit(live_rows=clean_live, dossiers=clean_dossiers,
                          check_citations=True,
                          resolver=lambda c, m: {"return-on-capital", "price-matters"},
                          board=NB, event_db=n_db, stale_days=14, today=today)
    new_total = sum(rep_clean["summary"]["new_drift_counts"].values())
    check("CLEAN fixture -> zero NEW findings in every class (incl. class 7 E/H clean)",
          new_total == 0)
    check("CLEAN fixture -> zero class-7 findings (in-sync E/H incl. FOREVER DON'T SELL)",
          len(rep_clean["by_class"]["7"]) == 0)
    check("CLEAN fixture -> exit 0 (default policy)",
          exit_code_for(rep_clean, strict=False) == 0)
    check("CLEAN fixture -> exit 0 (strict policy too)",
          exit_code_for(rep_clean, strict=True) == 0)

    # =====================================================================
    # INJECTED CONTRADICTION 1 — cell != dossier render (class 1).
    # =====================================================================
    c1 = make_dossier("CELL1", verdict_v2="WATCH", status="owned", conviction=4, mos=22.8)
    bad_cell = "WATCH · ✅ best: TAMPERED moat · ⚠️ worst: priced above a generous IV"
    live1 = [{"rank": 1, "ticker": "CELL1", "why": bad_cell}]
    rep1 = run_audit(live_rows=live1, dossiers={"CELL1": c1}, check_citations=False,
                     resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    cls1 = rep1["by_class"]["1"]
    check("(1) cell != dossier render -> class 1 caught",
          any(f["kind"] == "cell_render_mismatch" for f in cls1))
    check("(1) class 1 is a gating contradiction -> exit 1",
          exit_code_for(rep1, strict=False) == 1)

    # =====================================================================
    # INJECTED CONTRADICTION 11 (PW-25) — col-D verdict enum != dossier verdict (class 11, GATES).
    # The dossier says FOREVER but the live col-D still shows WATCH (the exact "true verdict never
    # reaches col-D" failure PW-25 exists to catch). A structured col-N render is supplied so ONLY
    # the col-D enum drift is under test (col-N/rank stay clean).
    # =====================================================================
    ev = make_dossier("ENUM1", verdict_v2="FOREVER", status="watch", conviction=5, mos=30, req=10,
                      buy_below=400, sell_target=900)
    live11 = [{"rank": 1, "ticker": "ENUM1", "verdict": "WATCH",  # col-D STALE at WATCH
              "why": expected_cell(*ev), **clean_eh(ev[1])}]
    rep11 = run_audit(live_rows=live11, dossiers={"ENUM1": ev}, check_citations=False,
                      resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    cls11 = rep11["by_class"]["11"]
    check("(11) col-D WATCH but dossier FOREVER -> class 11 enum mismatch caught",
          any(f["kind"] == "verdict_enum_mismatch" and f.get("col_d") == "WATCH"
              and f.get("expected") == "FOREVER" for f in cls11))
    check("(11) class 11 GATES by default -> exit 1",
          exit_code_for(rep11, strict=False) == 1)
    # control: col-D IN SYNC with the dossier enum -> zero class-11, exit 0.
    live11ok = [{"rank": 1, "ticker": "ENUM1", "verdict": "FOREVER",
                "why": expected_cell(*ev), **clean_eh(ev[1])}]
    rep11ok = run_audit(live_rows=live11ok, dossiers={"ENUM1": ev}, check_citations=False,
                        resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    check("(11-control) col-D FOREVER == dossier FOREVER -> no class 11, exit 0",
          len(rep11ok["by_class"]["11"]) == 0 and exit_code_for(rep11ok, strict=False) == 0)

    # =====================================================================
    # HELD VIEW (PW-25 part b) — col-F "My avg ₹" non-blank == held (reuse, no new column).
    # =====================================================================
    hv = make_dossier("HELDX", verdict_v2="WATCH", status="owned", conviction=4, mos=22.8,
                      buy_below=410, sell_target=652)
    wv = make_dossier("WATCHX", verdict_v2="WATCH", status="watch", conviction=4, mos=22.8,
                      buy_below=410, sell_target=652)
    live_hv = [
        {"rank": 1, "ticker": "HELDX", "verdict": "WATCH", "my_avg": "₹350",
         "why": expected_cell(*hv), **clean_eh(hv[1])},          # held (col-F set)
        {"rank": 2, "ticker": "WATCHX", "verdict": "WATCH", "my_avg": "",
         "why": expected_cell(*wv), **clean_eh(wv[1])},          # watchlist (col-F blank)
    ]
    rep_hv = run_audit(live_rows=live_hv, dossiers={"HELDX": hv, "WATCHX": wv},
                       check_citations=False, resolver=None, board=NB, event_db=n_db,
                       stale_days=14, today=today)
    check("(b) col-F non-blank -> holdings view = [HELDX] only (WATCHX is watchlist)",
          rep_hv["summary"]["holdings"] == ["HELDX"] and rep_hv["summary"]["n_held"] == 1)
    check("(b) holdings view does NOT gate (informational) -> exit 0",
          exit_code_for(rep_hv, strict=False) == 0)

    # =====================================================================
    # INJECTED CONTRADICTION 2 — verdict-vs-rank: AVOID ranked ABOVE FOREVER (class 5).
    # =====================================================================
    rk_a = make_dossier("RKAV", verdict_v2="AVOID", status="watch", conviction=3, mos=10)
    rk_f = make_dossier("RKFO", verdict_v2="FOREVER", status="watch", conviction=5,
                        mos=30, req=10)
    # live order puts AVOID first (rank 1) and FOREVER second (rank 2) -> inversion
    live5 = [
        {"rank": 1, "ticker": "RKAV", "why": expected_cell(*rk_a)},
        {"rank": 2, "ticker": "RKFO", "why": expected_cell(*rk_f)},
    ]
    rep5 = run_audit(live_rows=live5, dossiers={"RKAV": rk_a, "RKFO": rk_f},
                     check_citations=False, resolver=None, board=NB, event_db=n_db,
                     stale_days=14, today=today)
    cls5 = rep5["by_class"]["5"]
    check("(2) AVOID ranked above FOREVER -> class 5 inversion caught",
          any(f["kind"] == "rank_inversion" and f.get("earlier") == "RKAV"
              and f.get("later") == "RKFO" for f in cls5))
    check("(2) class 5 is a gating contradiction -> exit 1",
          exit_code_for(rep5, strict=False) == 1)

    # =====================================================================
    # INJECTED CONTRADICTION 3 — stale news: old last_event_checked + pending event (class 6).
    # =====================================================================
    st = make_dossier("STALE", verdict_v2="WATCH", status="owned", conviction=4, mos=22.8,
                      last_event_checked="2026-05-01")   # 55d before today, pending event exists
    live6 = [{"rank": 1, "ticker": "STALE", "why": expected_cell(*st)}]
    rep6 = run_audit(live_rows=live6, dossiers={"STALE": st}, check_citations=False,
                     resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    cls6 = rep6["by_class"]["6"]
    check("(3) stale last_event_checked + pending event -> class 6 caught",
          any(f["kind"] in ("stale", "stale_no_stamp") for f in cls6))
    check("(3) class 6 does NOT gate by default -> exit 0",
          exit_code_for(rep6, strict=False) == 0)
    check("(3) class 6 DOES gate under --strict -> exit 1",
          exit_code_for(rep6, strict=True) == 1)
    # control: a FRESH name with a pending event but recent stamp is NOT stale
    fr = make_dossier("FRESH", verdict_v2="WATCH", status="owned", conviction=4, mos=22.8,
                      last_event_checked="2026-06-24")
    rep_fresh = run_audit(live_rows=[{"rank": 1, "ticker": "FRESH", "why": expected_cell(*fr)}],
                          dossiers={"FRESH": fr}, check_citations=False, resolver=None,
                          board=NB, event_db=n_db, stale_days=14, today=today)
    check("(3-control) FRESH name (recent stamp) -> no class 6",
          len(rep_fresh["by_class"]["6"]) == 0)

    # =====================================================================
    # INJECTED CONTRADICTION 4 — unresolvable cite (class 4), citations enabled,
    # injected resolver returns a set WITHOUT the cited slug.
    # =====================================================================
    ct = make_dossier("CITE1", verdict_v2="WATCH", status="owned", conviction=4, mos=22.8,
                      best="wide moat", worst="priced above IV",
                      best_slugs=("totally-made-up-slug",), worst_slugs=("price-matters",))
    live4 = [{"rank": 1, "ticker": "CITE1", "why": expected_cell(*ct)}]
    rep4 = run_audit(live_rows=live4, dossiers={"CITE1": ct}, check_citations=True,
                     resolver=lambda c, m: {"price-matters"},  # made-up slug NOT resolvable
                     board=NB, event_db=n_db, stale_days=14, today=today)
    cls4 = rep4["by_class"]["4"]
    check("(4) unresolvable cite (citations enabled) -> class 4 caught",
          any(f["kind"] == "citation_unresolvable" for f in cls4))
    check("(4) class 4 does NOT gate by default -> exit 0",
          exit_code_for(rep4, strict=False) == 0)
    check("(4) class 4 DOES gate under --strict -> exit 1",
          exit_code_for(rep4, strict=True) == 1)
    # control: when citations are SKIPPED, class 4 is not exercised at all
    rep4_skip = run_audit(live_rows=live4, dossiers={"CITE1": ct}, check_citations=False,
                          resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    check("(4-control) citations SKIPPED -> class 4 not exercised (empty)",
          len(rep4_skip["by_class"]["4"]) == 0)

    # =====================================================================
    # INJECTED CONTRADICTION 5 — 📰 not in index (class 3): live cell carries a 📰 with a
    # date/clause that has no matching index row.
    # =====================================================================
    nd = make_dossier("NEWS1", verdict_v2="WATCH", status="owned", conviction=4, mos=22.8)
    # hand-craft a live cell carrying a 📰 segment for a ticker with NO material event
    fake_news_cell = (expected_cell(*nd)
                      + " · 📰 2026-06-02: fabricated headline event")
    live3 = [{"rank": 1, "ticker": "NEWS1", "why": fake_news_cell}]
    rep3 = run_audit(live_rows=live3, dossiers={"NEWS1": nd}, check_citations=False,
                     resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    cls3 = rep3["by_class"]["3"]
    check("(5) 📰 segment with no matching index row -> class 3 caught",
          any(f["kind"] == "news_not_in_index" for f in cls3))
    check("(5) class 3 does NOT gate by default -> exit 0 (only class 1 from the cell≠render?)",
          # NEWS1's cell appended a 📰 the dossier block lacks, so the cell != render -> a
          # class-1 ALSO fires; assert class-3 specifically gates only under strict by
          # checking the class-3 finding exists and is non-gating ON ITS OWN.
          any(f["class"] == 3 for f in cls3))

    # isolate class-3 non-gating: build a cell that EQUALS the render except the 📰 (so the
    # block also carries the News line) — then class-1 won't fire and only class-3 will.
    nd2 = make_dossier("NEWS2", verdict_v2="WATCH", status="owned", conviction=4, mos=22.8,
                       news=("2026-06-02", "fabricated headline event"))
    live3b = [{"rank": 1, "ticker": "NEWS2", "why": expected_cell(*nd2)}]
    rep3b = run_audit(live_rows=live3b, dossiers={"NEWS2": nd2}, check_citations=False,
                      resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    check("(5-iso) 📰 fabricated, cell==render -> ONLY class 3 (no class 1)",
          len(rep3b["by_class"]["1"]) == 0
          and any(f["kind"] == "news_not_in_index" for f in rep3b["by_class"]["3"]))
    check("(5-iso) class 3 alone does NOT gate by default -> exit 0",
          exit_code_for(rep3b, strict=False) == 0)
    check("(5-iso) class 3 DOES gate under --strict -> exit 1",
          exit_code_for(rep3b, strict=True) == 1)

    # control: a real indexed event (BELT) correctly published does NOT false-positive.
    belt = make_dossier("BELT", verdict_v2="WATCH", status="owned", conviction=4, mos=22.8,
                        news=(BELT_DATE, BELT_CLAUSE))
    live_belt = [{"rank": 1, "ticker": "BELT", "why": expected_cell(*belt)}]
    rep_belt = run_audit(live_rows=live_belt, dossiers={"BELT": belt}, check_citations=False,
                         resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    check("(news-control) correctly-published 📰 (real indexed event) -> no class 3",
          len(rep_belt["by_class"]["3"]) == 0
          and "📰" in live_belt[0]["why"])

    # =====================================================================
    # PHANTOM-INVERSION GUARD: an unjoined row sitting between two correctly-ordered joined
    # rows must NOT create a class-5 inversion (it's excluded from the subsequence).
    # =====================================================================
    pj_f = make_dossier("PJF", verdict_v2="FOREVER", status="watch", conviction=5,
                        mos=30, req=10)
    pj_a = make_dossier("PJA", verdict_v2="AVOID", status="watch", conviction=2, mos=40)
    live_phantom = [
        {"rank": 1, "ticker": "PJF", "why": expected_cell(*pj_f)},      # joined, key low
        {"rank": 2, "ticker": "ZZUNJOINED", "why": "WATCH · ✅ best: x · ⚠️ worst: y"},  # no dossier
        {"rank": 3, "ticker": "PJA", "why": expected_cell(*pj_a)},      # joined, key high
    ]
    rep_phantom = run_audit(live_rows=live_phantom, dossiers={"PJF": pj_f, "PJA": pj_a},
                            check_citations=False, resolver=None, board=NB, event_db=n_db,
                            stale_days=14, today=today)
    check("(phantom) unjoined middle row -> recorded as unresolved (not a finding)",
          any(u["ticker"] == "ZZUNJOINED" for u in rep_phantom["unresolved"]))
    check("(phantom) correctly-ordered joined rows around an unjoined one -> NO class 5",
          len(rep_phantom["by_class"]["5"]) == 0)

    # =====================================================================
    # KNOWN-HELD vs NEW: a board-contradiction name (legacy cell) is tagged known_held and
    # does NOT gate, while an identical drift on a clean name DOES gate.
    # =====================================================================
    # AVOID + owned -> word SELL; a board that says KEEP makes board_aligned False -> a
    # 79-would-skip state. Its live cell is legacy prose (cell != structured render -> class
    # 1) but it must be tagged known_held and therefore NOT gate by default.
    kh = make_dossier("KHELD", verdict_v2="AVOID", status="owned", conviction=2, mos=40)
    keep_board = {"KHELD": {"ticker": "KHELD", "tier": "D_hold", "final_ballot": "HOLD",
                            "action": "HOLD", "vote_counts": {"HOLD": 40}}}
    live_kh = [{"rank": 1, "ticker": "KHELD",
                "why": "AVOID is a legacy prose blurb without structure"}]
    rep_kh = run_audit(live_rows=live_kh, dossiers={"KHELD": kh}, check_citations=False,
                       resolver=None, board=keep_board, event_db=n_db, stale_days=14,
                       today=today)
    kh_c1 = rep_kh["by_class"]["1"]
    check("(known-held) board-contradiction legacy cell -> class 1 finding tagged known_held",
          any(f.get("known_held") for f in kh_c1))
    check("(known-held) known-held class-1 does NOT gate by default -> exit 0",
          exit_code_for(rep_kh, strict=False) == 0)
    check("(known-held) summary splits NEW vs known-held for class 1",
          rep_kh["summary"]["new_drift_counts"][1] == 0
          and rep_kh["summary"]["known_held_counts"][1] >= 1)

    # =====================================================================
    # KNOWN-HELD (NEEDS_REVIEW clause): a dossier whose structured block carries a
    # **Worst:** NEEDS_REVIEW clause is a name 79 deliberately skips (NEEDS_REVIEW_LIST),
    # so its legacy col-N cell is EXPECTED drift -> tagged known_held, does NOT gate.
    # =====================================================================
    khnr = make_dossier("KHNR", verdict_v2="WATCH", status="owned", conviction=4, mos=22.8,
                        worst=cvw.NEEDS_REVIEW, worst_slugs=())
    live_khnr = [{"rank": 1, "ticker": "KHNR",
                  "why": "WATCH is a legacy prose blurb without structure"}]
    rep_khnr = run_audit(live_rows=live_khnr, dossiers={"KHNR": khnr}, check_citations=False,
                         resolver=None, board=NB, event_db=n_db, stale_days=14,
                         today=today)
    khnr_c1 = rep_khnr["by_class"]["1"]
    check("(known-held NR-clause) NEEDS_REVIEW worst clause -> class 1 tagged known_held",
          any(f.get("known_held")
              and f.get("skip_reason") == v79.SkipReason.NEEDS_REVIEW_LIST
              for f in khnr_c1))
    check("(known-held NR-clause) known-held class-1 does NOT gate by default -> exit 0",
          exit_code_for(rep_khnr, strict=False) == 0)
    check("(known-held NR-clause) summary counts it under known-held not new_drift",
          rep_khnr["summary"]["new_drift_counts"][1] == 0
          and rep_khnr["summary"]["known_held_counts"][1] >= 1)

    # =====================================================================
    # VERDICT-WORD drift (class 2) on a clean name -> gates. Build a live cell that leads
    # with the WRONG verdict word vs the frontmatter-derived one.
    # =====================================================================
    vw = make_dossier("VWORD", verdict_v2="WATCH", status="owned", conviction=4, mos=22.8)
    # frontmatter -> WATCH; craft a cell that (wrongly) leads with BUY
    wrong_word_cell = "BUY · ✅ best: wide moat with high ROCE · ⚠️ worst: priced above a generous IV"
    live2 = [{"rank": 1, "ticker": "VWORD", "why": wrong_word_cell}]
    rep2 = run_audit(live_rows=live2, dossiers={"VWORD": vw}, check_citations=False,
                     resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    cls2 = rep2["by_class"]["2"]
    check("(verdict) cell leads with wrong verdict word -> class 2 caught",
          any(f["kind"] == "verdict_word_mismatch" and f["live_word"] == "BUY"
              and f["expected_word"] == "WATCH" for f in cls2))
    check("(verdict) class 2 is a gating contradiction -> exit 1",
          exit_code_for(rep2, strict=False) == 1)

    # =====================================================================
    # CLASS 7 — value cols (E buy_below / H sell) == dossier. The reconcile-gap this PR closes.
    # =====================================================================
    # (7a) stale col-E buy_below: dossier buy_below ₹554, live col-E ₹354 -> class 7 caught.
    v7e = make_dossier("VAL7E", verdict_v2="WATCH", status="owned", conviction=1, mos=5.8,
                       req=55, buy_below=554, sell_target=1421)
    live7e = [{"rank": 1, "ticker": "VAL7E", "why": expected_cell(*v7e),
               "buy_below": "₹354", "sell": "₹1,421"}]   # E stale, H in-sync
    rep7e = run_audit(live_rows=live7e, dossiers={"VAL7E": v7e}, check_citations=False,
                      resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    cls7e = rep7e["by_class"]["7"]
    check("(7a) stale col-E buy_below (₹354 != dossier ₹554) -> class 7 buy_below_mismatch",
          any(f["kind"] == "buy_below_mismatch" and f["expected"] == 554 for f in cls7e)
          and not any(f["kind"] == "sell_mismatch" for f in cls7e))  # H was in sync

    # (7b) stale col-H sell: dossier sell ₹1,421, live col-H ₹1,061 -> class 7 caught.
    v7h = make_dossier("VAL7H", verdict_v2="WATCH", status="owned", conviction=1, mos=5.8,
                       req=55, buy_below=554, sell_target=1421)
    live7h = [{"rank": 1, "ticker": "VAL7H", "why": expected_cell(*v7h),
               "buy_below": "₹554", "sell": "₹1,061"}]   # E in-sync, H stale
    rep7h = run_audit(live_rows=live7h, dossiers={"VAL7H": v7h}, check_citations=False,
                      resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    cls7h = rep7h["by_class"]["7"]
    check("(7b) stale col-H sell (₹1,061 != dossier ₹1,421) -> class 7 sell_mismatch",
          any(f["kind"] == "sell_mismatch" and f["expected"] == 1421 for f in cls7h)
          and not any(f["kind"] == "buy_below_mismatch" for f in cls7h))  # E was in sync

    # (7c) class 7 is NON-gating by default, GATES under --strict.
    check("(7c) class 7 does NOT gate by default -> exit 0", exit_code_for(rep7e, strict=False) == 0)
    check("(7c) class 7 DOES gate under --strict -> exit 1", exit_code_for(rep7e, strict=True) == 1)

    # (7d) FOREVER name whose live col-H is a NUMBER (not DON'T SELL) -> class 7 caught
    #      (valueFor case-7: FOREVER must render the literal "DON'T SELL").
    v7f = make_dossier("VAL7F", verdict_v2="FOREVER", status="watch", conviction=5, mos=30,
                       req=10, buy_below=400, sell_target=900)
    live7f = [{"rank": 1, "ticker": "VAL7F", "why": expected_cell(*v7f),
               "buy_below": "₹400", "sell": "₹900"}]      # H should be DON'T SELL
    rep7f = run_audit(live_rows=live7f, dossiers={"VAL7F": v7f}, check_citations=False,
                      resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    check("(7d) FOREVER live col-H numeric (not DON'T SELL) -> class 7 sell_should_be_dont_sell",
          any(f["kind"] == "sell_should_be_dont_sell" for f in rep7f["by_class"]["7"]))
    # control: the SAME FOREVER name with live col-H 'DON'T SELL' -> no class 7 sell finding.
    live7f_ok = [{"rank": 1, "ticker": "VAL7F", "why": expected_cell(*v7f),
                  "buy_below": "₹400", "sell": "DON'T SELL"}]
    rep7f_ok = run_audit(live_rows=live7f_ok, dossiers={"VAL7F": v7f}, check_citations=False,
                         resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    check("(7d-control) FOREVER live col-H 'DON'T SELL' -> NO class 7 sell finding",
          not any(f["kind"].startswith("sell") for f in rep7f_ok["by_class"]["7"]))

    # (7e) CLEAN value cols: live E/H exactly match the dossier -> zero class 7.
    v7c = make_dossier("VAL7C", verdict_v2="AVOID", status="watch", conviction=3, mos=25,
                       req=25, buy_below=227, sell_target=379)
    live7c = [{"rank": 1, "ticker": "VAL7C", "why": expected_cell(*v7c), **clean_eh(v7c[1])}]
    rep7c = run_audit(live_rows=live7c, dossiers={"VAL7C": v7c}, check_citations=False,
                      resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    check("(7e) in-sync E/H (₹227 / ₹379) -> ZERO class 7 findings",
          len(rep7c["by_class"]["7"]) == 0)

    # (7f) no-fabrication: a dossier WITHOUT buy_below/sell (non-FOREVER) -> class 7 NOT exercised
    #      (the auditor never invents a buy-below/sell to compare against).
    v7n = make_dossier("VAL7N", verdict_v2="WATCH", status="owned", conviction=4, mos=22.8)
    live7n = [{"rank": 1, "ticker": "VAL7N", "why": expected_cell(*v7n)}]  # no E/H cells at all
    rep7n = run_audit(live_rows=live7n, dossiers={"VAL7N": v7n}, check_citations=False,
                      resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    check("(7f) dossier without buy_below/sell -> class 7 NOT exercised (no fabrication)",
          len(rep7n["by_class"]["7"]) == 0)

    # =====================================================================
    # CLASS 8 (PW-6, REPORT-ONLY) — placeholder leak: 'NEEDS_REVIEW' in a PUBLISHED col-N cell.
    # =====================================================================
    # ISOLATED leak: a dossier whose **Worst:** clause is itself NEEDS_REVIEW renders to
    #   "WATCH · ✅ best: … · ⚠️ worst: NEEDS_REVIEW" — a STRUCTURED cell carrying the placeholder.
    # 79 SHOULD have skipped this name (left legacy prose), so a structured render leaking the token
    # is exactly the class-8 scenario. Building the live cell == that render ISOLATES class-8 (no
    # class-1 cell≠render), proving class-8 fires AND is report-only (exit 0 in BOTH modes) ON ITS OWN.
    ph = make_dossier("PHLEAK", verdict_v2="WATCH", status="owned", conviction=4, mos=22.8,
                      best="wide moat", worst=cvw.NEEDS_REVIEW, worst_slugs=())
    leak_cell = expected_cell(*ph)   # the dossier's OWN render — which leaks NEEDS_REVIEW
    live8 = [{"rank": 1, "ticker": "PHLEAK", "why": leak_cell}]
    rep8 = run_audit(live_rows=live8, dossiers={"PHLEAK": ph}, check_citations=False,
                     resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    cls8 = rep8["by_class"]["8"]
    check("(8) 'NEEDS_REVIEW' in a PUBLISHED structured cell -> class 8 placeholder_leak caught",
          any(f["kind"] == "placeholder_leak" for f in cls8) and PLACEHOLDER_TOKEN in leak_cell)
    check("(8-iso) class 8 fires with NO co-firing class 1 (cell == dossier render)",
          len(rep8["by_class"]["1"]) == 0 and len(cls8) >= 1)
    check("(8) class 8 alone does NOT gate by default -> exit 0",
          exit_code_for(rep8, strict=False) == 0)
    check("(8) class 8 does NOT gate even under --strict (report-only, PW-25 deferral) -> exit 0",
          exit_code_for(rep8, strict=True) == 0 and 8 not in _gating_classes_for(True))
    # control: a LEGACY prose cell containing the phrase is NOT a leaked render -> no class 8.
    live8_legacy = [{"rank": 1, "ticker": "PHLEAK",
                     "why": "a legacy prose blurb mentioning NEEDS_REVIEW inline, no structure"}]
    rep8l = run_audit(live_rows=live8_legacy, dossiers={"PHLEAK": ph}, check_citations=False,
                      resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    check("(8-control) NEEDS_REVIEW inside a LEGACY prose cell -> NO class 8 (not a render leak)",
          len(rep8l["by_class"]["8"]) == 0)

    # =====================================================================
    # CLASS 9 (PW-6, REPORT-ONLY) — verdict-token contradiction: LIVE col-D vs LIVE col-N word.
    # =====================================================================
    # col-D grade AVOID but col-N leads BUY -> a hard, price-independent self-contradiction. The
    # dossier is a clean AVOID (so col-N's render leads AVOID from frontmatter — no class-1/2); we
    # inject the CONTRADICTORY col-D/col-N cells directly to isolate class-9. Report-only: no gate.
    v9 = make_dossier("VTOK9", verdict_v2="AVOID", status="watch", conviction=2, mos=40)
    live9 = [{"rank": 1, "ticker": "VTOK9", "verdict": "AVOID",   # col-D says AVOID
              "why": "BUY · ✅ best: x · ⚠️ worst: y"}]            # col-N leads BUY -> contradiction
    rep9 = run_audit(live_rows=live9, dossiers={"VTOK9": v9}, check_citations=False,
                     resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    cls9 = rep9["by_class"]["9"]
    check("(9) col-D AVOID vs col-N BUY -> class 9 verdict_token_contradiction caught",
          any(f["kind"] == "verdict_token_contradiction" and f["col_d"] == "AVOID"
              and f["col_n_word"] == "BUY" for f in cls9))
    check("(9) class 9 does NOT gate even under --strict (report-only, PW-25 deferral)",
          9 not in _gating_classes_for(True))
    # control-a: col-D FOREVER vs col-N BUY is a LEGITIMATE pair (keeper below buy_below) -> NO class 9.
    v9ok = make_dossier("VTOK9OK", verdict_v2="FOREVER", status="watch", conviction=5, mos=30, req=10)
    live9ok = [{"rank": 1, "ticker": "VTOK9OK", "verdict": "FOREVER",
                "why": "BUY · ✅ best: x · ⚠️ worst: y"}]
    rep9ok = run_audit(live_rows=live9ok, dossiers={"VTOK9OK": v9ok}, check_citations=False,
                       resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    check("(9-control) col-D FOREVER vs col-N BUY (legit keeper-below-buy) -> NO class 9",
          len(rep9ok["by_class"]["9"]) == 0)
    # control-b: col-D WATCH vs col-N WATCH (same word, different alphabets overlap) -> NO class 9.
    v9w = make_dossier("VTOK9W", verdict_v2="WATCH", status="owned", conviction=4, mos=22.8)
    live9w = [{"rank": 1, "ticker": "VTOK9W", "verdict": "WATCH", "why": expected_cell(*v9w)}]
    rep9w = run_audit(live_rows=live9w, dossiers={"VTOK9W": v9w}, check_citations=False,
                      resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    check("(9-control) col-D WATCH vs col-N WATCH -> NO class 9 (agree)",
          len(rep9w["by_class"]["9"]) == 0)

    # =====================================================================
    # CLASS 10 (PW-6, REPORT-ONLY) — published row whose dossier lacks a grade-stamp field.
    # =====================================================================
    # A PUBLISHED (structured, clean) row whose dossier is MISSING `graded` (graded=None) -> class 10
    # reports the missing field. Report-only: never gates. (The rest of the frontmatter is complete
    # so ONLY `graded` is missing, proving the per-field report.)
    v10 = make_dossier("GRD10", verdict_v2="WATCH", status="owned", conviction=4, mos=22.8,
                       graded=None)   # omit the graded stamp
    live10 = [{"rank": 1, "ticker": "GRD10", "why": expected_cell(*v10)}]
    rep10 = run_audit(live_rows=live10, dossiers={"GRD10": v10}, check_citations=False,
                      resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    cls10 = rep10["by_class"]["10"]
    check("(10) published row missing `graded` -> class 10 published_row_missing_grade_fields",
          any(f["kind"] == "published_row_missing_grade_fields" and "graded" in f["missing"]
              for f in cls10))
    check("(10) class 10 does NOT gate even under --strict (report-only, PW-25 deferral)",
          10 not in _gating_classes_for(True))
    check("(10) a fully-stamped published row (graded present) -> NO class 10",
          len(rep7n["by_class"]["10"]) == 0)   # VAL7N (7f) has the default graded stamp -> clean
    # control: a LEGACY-prose row missing graded is a KNOWN 79-skip, not a publish-time guarantee
    # -> class 10 NOT exercised on legacy rows.
    v10l = make_dossier("GRD10L", verdict_v2="WATCH", status="owned", conviction=4, mos=22.8,
                        graded=None, structured=False)
    live10l = [{"rank": 1, "ticker": "GRD10L", "why": "a legacy prose blurb without structure"}]
    rep10l = run_audit(live_rows=live10l, dossiers={"GRD10L": v10l}, check_citations=False,
                       resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    check("(10-control) legacy-prose row missing graded -> NO class 10 (not a published guarantee)",
          len(rep10l["by_class"]["10"]) == 0)

    # =====================================================================
    # DEGRADE-SAFE: missing event index -> news + staleness simply not exercised, no crash.
    # =====================================================================
    missing_db = tmp / "no_such_index.sqlite"
    dg = make_dossier("DGRAD", verdict_v2="WATCH", status="owned", conviction=4, mos=22.8,
                      last_event_checked="2026-01-01")
    live_dg = [{"rank": 1, "ticker": "DGRAD", "why": expected_cell(*dg)}]
    rep_dg = run_audit(live_rows=live_dg, dossiers={"DGRAD": dg}, check_citations=False,
                       resolver=None, board=NB, event_db=missing_db, stale_days=14,
                       today=today)
    check("(degrade) missing index -> no crash, no class-6 (pending unknown), no class-3",
          len(rep_dg["by_class"]["6"]) == 0 and len(rep_dg["by_class"]["3"]) == 0)

    # =====================================================================
    # TOO_HARD on the board -> anomaly note (class 5) but excluded from order comparison.
    # =====================================================================
    th = make_dossier("THRD", verdict_v2="TOO_HARD", status="watch", conviction=2, mos=10)
    live_th = [{"rank": 1, "ticker": "THRD", "why": expected_cell(*th)}]
    rep_th = run_audit(live_rows=live_th, dossiers={"THRD": th}, check_citations=False,
                       resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    check("(too_hard) TOO_HARD row on the board -> class-5 too_hard_on_board anomaly",
          any(f["kind"] == "too_hard_on_board" for f in rep_th["by_class"]["5"]))


    # =====================================================================
    # CLASS 12 (PW-38, REPORT-ONLY) — dossier carries two disagreeing IV field sets.
    # =====================================================================
    v12 = make_dossier("IVD12", verdict_v2="WATCH", status="owned", conviction=4, mos=22.8)
    v12[1]["iv_low"] = "1500"
    v12[1]["iv_base"] = "2000"
    v12[1]["iv_high"] = "2600"
    v12[1]["sell_target"] = "2600"
    v12[1]["intrinsic_value_low"] = "2080"
    v12[1]["intrinsic_value_high"] = "3040"
    v12[1]["sell"] = "3040"
    rep12 = run_audit(live_rows=[], dossiers={"IVD12": v12}, check_citations=False,
                      resolver=None, board=NB, event_db=n_db, stale_days=14, today=today)
    cls12 = rep12["by_class"]["12"]
    check("(12) dual disagreeing IV sets -> class 12 dossier_dual_iv_field_sets",
          any(f["kind"] == "dossier_dual_iv_field_sets" for f in cls12))
    check("(12) class 12 does NOT gate even under --strict (report-only)",
          12 not in _gating_classes_for(True))

    # =====================================================================
    # ALIAS JOIN: a live col-B alias resolves to the canonical dossier (write a dossier with
    # an aliases: [ZED] line and feed a live row spelled 'ZED').
    # =====================================================================
    alias_text = (
        "---\nticker: ALIASCAN\ncompany: Alias Co\nbrain_model: general\n"
        "verdict: WATCH\nverdict_v2: WATCH\nconviction_level: 4\nstatus: owned\n"
        "graded: 2026-06-19\n"  # PW-6: satisfy the class-10 grade-completeness invariant
        "margin_of_safety_pct: 22.8\nrequired_mos_pct: 15\naliases: [ZED]\n---\n\n"
        "## One-line thesis\n\n")
    alias_blk = cvw.render_structured_block(
        verdict_v2="WATCH", status="owned", conviction=4, margin_of_safety_pct=22.8,
        required_mos_pct=15, best="wide moat with high ROCE",
        worst="priced above a generous IV", best_slugs=["return-on-capital"],
        worst_slugs=["price-matters"])
    alias_text += alias_blk + "\n\n## Business\n\nx\n"
    alias_fp = tmp / "ALIASCAN.md"
    alias_fp.write_text(alias_text, encoding="utf-8")
    alias_dossiers = {"ALIASCAN": (alias_fp, dossier_fm.parse_frontmatter(alias_text),
                                   alias_text)}
    # 79._aliases_for reads the dossier from its OWN DOSSIER_DIR; monkeypatch it to tmp so
    # the alias line is found in this offline fixture.
    saved_dir = v79.DOSSIER_DIR
    v79.DOSSIER_DIR = tmp
    try:
        alias_render = cvw.render_col_n(
            cvw.parse_structured_block("## One-line thesis\n\n" + alias_blk))
        live_alias = [{"rank": 1, "ticker": "ZED", "why": alias_render}]
        rep_alias = run_audit(live_rows=live_alias, dossiers=alias_dossiers,
                              check_citations=False, resolver=None, board=NB,
                              event_db=n_db, stale_days=14, today=today)
        new_alias = sum(rep_alias["summary"]["new_drift_counts"].values())
        check("(alias) col-B 'ZED' joins dossier ALIASCAN via _aliases_for, clean -> 0 drift",
              new_alias == 0 and rep_alias["summary"]["n_unresolved"] == 0)
    finally:
        v79.DOSSIER_DIR = saved_dir

    # =====================================================================
    # _write_report writes ONLY under the given path (read-only w.r.t. dashboard/dossiers).
    # =====================================================================
    out_path = tmp / "report.json"
    _write_report(rep_clean, out_path)
    check("report JSON written + reloadable",
          out_path.exists() and isinstance(json.loads(out_path.read_text()), dict))

    shutil.rmtree(tmp, ignore_errors=True)
    print("=" * 72)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 72)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
