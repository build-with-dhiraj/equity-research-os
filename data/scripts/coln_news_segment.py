#!/usr/bin/env python3
"""coln_news_segment.py — the 📰 segment for the Column-N quick-read.

PURPOSE
  Given a ticker, return the LATEST MATERIAL event as a short, dated, FACTUAL,
  verdict-NEUTRAL clause for the col-N 📰 segment. Returns None when there is no
  material event (→ no 📰 segment; never fabricate).

  This is a DISPLAY layer, not a routing gate. It reads the event-index that
  70_detect_material_events.py builds (data/state/event_index.sqlite) and renders
  the single most-recent material/red event as reportage. It NEVER decides a
  verdict, NEVER re-grades, NEVER fabricates a number or fact not in the stored
  headline. maker≠checker: this module only READS state.

PUBLIC API (imported by 77_synthesize_dashboard_why.py and 78_verify_dashboard_why.py)
  latest_material_event(ticker, *, db_path=DB_FILE, since_iso=None) -> sqlite3.Row | None
  event_to_clause(row) -> str                         # deterministic template
  news_segment(ticker, *, db_path=DB_FILE, since_iso=None,
               polish=False, chat=None) -> tuple[date_iso, clause, meta] | None

DESIGN NOTES
  * "Most recent" = max(event_date), tie-broken by severity (RED>MATERIAL) then
    headline, mirroring 70_detect_material_events.query_material's ORDER BY but
    WITHOUT the `since` lower-bound when since_iso is None.
  * The clause is DETERMINISTIC first: a few per-event-type regexes compress the
    stored (already date-stripped) headline to a short neutral phrase; if that is
    unsafe, fall back to a generic-but-true phrase keyed off the event_type.
  * Optional LLM polish (polish=True + a chat callable) refines ONLY the wording,
    grounded ONLY in the stored headline. Any error / timeout / empty / over-length
    / a digit not present in the headline → the polish is DISCARDED and the
    deterministic clause is kept. Polish can never fabricate.

STANDARD LIBRARY ONLY (sqlite3, json, re, argparse, datetime, pathlib). azure_llm
is imported LAZILY and only when the CLI is asked to polish; --test never hits the
network.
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

import argparse
import re
import sqlite3
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths (resolved the same way the sibling scripts do)
# ---------------------------------------------------------------------------
SCRIPT_DIR = Path(__file__).resolve().parent
DB_FILE = REPO_ROOT / "data" / "state" / "event_index.sqlite"
TAXONOMY_FILE = REPO_ROOT / "data" / "config" / "event_taxonomy.json"

# Severity ordering for the tie-break (RED beats MATERIAL beats INFO). Mirrors
# 70_detect_material_events.SEVERITY_RANK so the two stay in lock-step.
_SEVERITY_RANK = {"INFO": 0, "MATERIAL": 1, "RED": 2}

# Hard cap on a rendered clause. The verdict-word renderer reserves a ~80-char
# news budget; we keep the clause itself comfortably under that.
_CLAUSE_MAX = 60

# Generic-but-TRUE fallbacks per event_type (used only when a safe compression of
# the real headline isn't possible). Never a recommendation, never a number.
_GENERIC_BY_TYPE = {
    "RESULTS": "quarterly results out",
    "DEAL": "new order/contract win",
    "GOVERNANCE": "governance/ownership filing",
    "FILING": "regulatory filing",
}


# ---------------------------------------------------------------------------
# Query: the single most-recent material event for a ticker
# ---------------------------------------------------------------------------
def _connect_ro(db_path: Path) -> sqlite3.Connection | None:
    """Open the event-index read-only. Return None (never raise) if the DB or the
    events table is missing — a missing index simply means 'no 📰 segment'."""
    if not Path(db_path).exists():
        return None
    try:
        con = sqlite3.connect(str(db_path))
        con.row_factory = sqlite3.Row
        has = con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='events'"
        ).fetchone()
        if not has:
            con.close()
            return None
        return con
    except sqlite3.Error:
        return None


def latest_material_event(
    ticker: str,
    *,
    db_path: Path = DB_FILE,
    since_iso: str | None = None,
) -> sqlite3.Row | None:
    """Return the single most-recent MATERIAL/RED event row for `ticker`, or None.

    "Most recent" = max(event_date); ties broken by severity (RED>MATERIAL) then
    headline (ascending, for determinism). Requires severity != 'INFO' and
    event_date IS NOT NULL. When `since_iso` is given, also requires
    event_date >= since_iso (the same lower-bound 70.query_material applies);
    by default (since_iso=None) it returns the latest material event ON RECORD,
    regardless of applied_state or any swept cursor — this is a display of the
    latest real news, not a routing gate.

    Returns None (never raises) if the DB or the events table is missing.
    """
    con = _connect_ro(db_path)
    if con is None:
        return None
    try:
        if since_iso:
            rows = con.execute(
                """
                SELECT * FROM events
                WHERE ticker = ?
                  AND severity != 'INFO'
                  AND event_date IS NOT NULL
                  AND event_date >= ?
                ORDER BY event_date DESC, headline ASC
                """,
                (ticker.upper(), since_iso),
            ).fetchall()
        else:
            rows = con.execute(
                """
                SELECT * FROM events
                WHERE ticker = ?
                  AND severity != 'INFO'
                  AND event_date IS NOT NULL
                ORDER BY event_date DESC, headline ASC
                """,
                (ticker.upper(),),
            ).fetchall()
    except sqlite3.Error:
        return None
    finally:
        con.close()

    if not rows:
        return None
    # rows are already date-DESC, headline-ASC. Among the rows sharing the max
    # event_date, prefer the HIGHEST severity (RED>MATERIAL), then the first
    # headline (ASC) — a deterministic, stable choice.
    top_date = rows[0]["event_date"]
    same_day = [r for r in rows if r["event_date"] == top_date]
    same_day.sort(
        key=lambda r: (-_SEVERITY_RANK.get((r["severity"] or "").upper(), 0),
                       r["headline"] or "")
    )
    return same_day[0]


# ---------------------------------------------------------------------------
# Deterministic clause template (headline -> short neutral phrase)
# ---------------------------------------------------------------------------
def _row_get(row, key: str, default=None):
    """sqlite3.Row has no .get(); support both Row and plain dict."""
    if isinstance(row, dict):
        return row.get(key, default)
    try:
        val = row[key]
    except (IndexError, KeyError):
        return default
    return default if val is None else val


def _digits(s: str) -> set[str]:
    """The set of digit RUNS in a string (e.g. '$1.11 bn' -> {'1', '11'})."""
    return set(re.findall(r"\d+", s or ""))


def _compress_headline(headline: str, max_len: int = _CLAUSE_MAX) -> str:
    """Word-safe shorten a headline to a short clause WITHOUT inventing anything.

    Keeps only words from the source; never appends a fact. Returns "" if the
    headline is empty (caller then uses the generic fallback)."""
    h = re.sub(r"\s+", " ", (headline or "")).strip().strip("-–—•").strip()
    if not h:
        return ""
    if len(h) <= max_len:
        return h
    # word-safe clamp: back up to the last word boundary, drop trailing punctuation
    cut = h[: max_len - 1]
    sp = cut.rfind(" ")
    if sp > int(max_len * 0.6):
        cut = cut[:sp]
    return cut.rstrip(" ,;.:·-–—").strip() + "…"


# A "$X bn / Rs X crore" magnitude that we may surface VERBATIM from the headline
# (the figure is copied, never computed). Used only by the DEAL template.
_DEAL_FIGURE_RE = re.compile(
    r"(?:\$\s?\d[\d,\.]*\s*(?:billion|bn|million|mn|m)\b"
    r"|(?:rs\.?|₹)\s*\d[\d,\.]*\s*(?:lakh\s*crore|crore|cr|billion|bn)\b)",
    re.IGNORECASE,
)
# Strong deal-action phrasings worth surfacing as the verb of the clause.
_DEAL_WIN_RE = re.compile(
    r"\b(secures?|wins?|bags?|awarded|receives?|received|signs?|signed)\b", re.IGNORECASE)
_DEAL_ACQ_RE = re.compile(r"\b(acquir\w*|acquisition|to acquire|merger)\b", re.IGNORECASE)
_DEAL_MOU_RE = re.compile(r"\b(mou|memorandum of understanding)\b", re.IGNORECASE)

# RESULTS direction cues (surfaced only when literally present in the headline).
_PROFIT_UP_RE = re.compile(
    r"\b(net profit|pat|profit|earnings)\b[^.]{0,40}\b(up|rise|rises|rose|jump\w*|surg\w*|grow\w*|higher|gain\w*)\b",
    re.IGNORECASE)
_PROFIT_DOWN_RE = re.compile(
    r"\b(net profit|pat|profit|earnings)\b[^.]{0,40}\b(down|fall\w*|fell|drop\w*|decline\w*|lower|miss\w*)\b",
    re.IGNORECASE)
_QTR_RE = re.compile(r"\bQ[1-4]\b", re.IGNORECASE)

# GOVERNANCE / FILING factual signals.
_GOV_PLEDGE_RE = re.compile(r"\bpledg\w*\b", re.IGNORECASE)
_GOV_PROMOTER_SELL_RE = re.compile(
    r"\bpromoter\b[^.]{0,30}\b(sell\w*|offload\w*|stake sale|stake-sale)\b", re.IGNORECASE)
_GOV_RESIGN_RE = re.compile(r"\b(resign\w*|steps down|stepped down)\b", re.IGNORECASE)
_GOV_INSIDER_RE = re.compile(r"\binsider[- ]?trading\b", re.IGNORECASE)
_GOV_PROBE_RE = re.compile(r"\b(probe|vigilance|qualified opinion|auditor flags)\b", re.IGNORECASE)
_GOV_RPT_RE = re.compile(r"\brelated[- ]party\b", re.IGNORECASE)

_FILING_RATING_DOWN_RE = re.compile(r"\brating\b[^.]{0,20}\bdowngrad\w*\b", re.IGNORECASE)
_FILING_RATING_UP_RE = re.compile(r"\brating\b[^.]{0,20}\bupgrad\w*\b", re.IGNORECASE)
_FILING_SEBI_RE = re.compile(r"\bsebi\b", re.IGNORECASE)


def event_to_clause(row) -> str:
    """DETERMINISTIC map: an event row -> ONE short, factual, verdict-NEUTRAL clause.

    No date prefix (the caller adds the date). Derived ONLY from the stored
    headline / event_type — NEVER invents a number or fact not in the headline.
    <= ~60 chars, plain words, no markdown, no trailing period, no ticker, no
    price target. NOISE/INFO should never reach here (filtered upstream); if it
    does, returns "".
    """
    event_type = (_row_get(row, "event_type", "") or "").upper()
    severity = (_row_get(row, "severity", "") or "").upper()
    headline = (_row_get(row, "headline", "") or "").strip()

    if event_type == "NOISE" or severity == "INFO":
        return ""

    src_digits = _digits(headline)
    generic = _GENERIC_BY_TYPE.get(event_type, "material update")

    def _ok(clause: str) -> str:
        """Final guard: trim, enforce length, and forbid any digit not in source."""
        clause = re.sub(r"\s+", " ", (clause or "")).strip().rstrip(" .;:·")
        if not clause:
            return ""
        if not _digits(clause).issubset(src_digits):
            return ""  # would introduce a number not in the headline
        if len(clause) > _CLAUSE_MAX:
            clause = _compress_headline(clause)
        return clause

    # --- RESULTS ------------------------------------------------------------
    if event_type == "RESULTS":
        qtr = _QTR_RE.search(headline)
        qtr_txt = qtr.group(0).upper() if qtr else ""
        if _PROFIT_UP_RE.search(headline):
            cand = _ok(f"{qtr_txt} net profit up".strip())
            return cand or _ok("net profit up") or "quarterly results out"
        if _PROFIT_DOWN_RE.search(headline):
            cand = _ok(f"{qtr_txt} net profit down".strip())
            return cand or _ok("net profit down") or "quarterly results out"
        if qtr_txt:
            cand = _ok(f"{qtr_txt} results out")
            if cand:
                return cand
        # try to surface the cleaned headline; else generic-but-true
        return _ok(_compress_headline(headline)) or "quarterly results out"

    # --- DEAL ---------------------------------------------------------------
    if event_type == "DEAL":
        fig = _DEAL_FIGURE_RE.search(headline)
        if fig:
            figure = re.sub(r"\s+", " ", fig.group(0)).strip()
            # surface the figure VERBATIM (copied from the headline, not computed)
            verb = "deal" if not _DEAL_ACQ_RE.search(headline) else "acquisition"
            cand = _ok(f"{figure} {verb}")
            if cand:
                return cand
        if _DEAL_ACQ_RE.search(headline):
            return _ok("acquisition / M&A") or "new order/contract win"
        if _DEAL_MOU_RE.search(headline):
            return _ok("signs MoU") or "new order/contract win"
        if _DEAL_WIN_RE.search(headline):
            return _ok("secures major order") or "new order/contract win"
        return _ok(_compress_headline(headline)) or "new order/contract win"

    # --- GOVERNANCE (RED) — factual, NEVER a recommendation -----------------
    if event_type == "GOVERNANCE":
        if _GOV_PROMOTER_SELL_RE.search(headline):
            return _ok("promoter stake sale") or "governance/ownership filing"
        if _GOV_PLEDGE_RE.search(headline):
            return _ok("promoter pledge change") or "governance/ownership filing"
        if _GOV_INSIDER_RE.search(headline):
            return _ok("insider-trading filing") or "governance/ownership filing"
        if _GOV_RESIGN_RE.search(headline):
            return _ok("key resignation") or "governance/ownership filing"
        if _GOV_PROBE_RE.search(headline):
            return _ok("regulatory/vigilance probe") or "governance/ownership filing"
        if _GOV_RPT_RE.search(headline):
            return _ok("related-party filing") or "governance/ownership filing"
        return _ok(_compress_headline(headline)) or "governance/ownership filing"

    # --- FILING -------------------------------------------------------------
    if event_type == "FILING":
        if _FILING_RATING_DOWN_RE.search(headline):
            return _ok("credit-rating downgrade") or "regulatory filing"
        if _FILING_RATING_UP_RE.search(headline):
            return _ok("credit-rating upgrade") or "regulatory filing"
        if _FILING_SEBI_RE.search(headline):
            return _ok("SEBI filing") or "regulatory filing"
        return _ok(_compress_headline(headline)) or "regulatory filing"

    # Unknown material type: surface the headline if safe, else a true generic.
    return _ok(_compress_headline(headline)) or generic


# ---------------------------------------------------------------------------
# Optional LLM polish (grounded ONLY in the stored headline; degrade-safe)
# ---------------------------------------------------------------------------
_POLISH_SYS = (
    "You compress ONE stock-news headline into a short, FACTUAL, verdict-NEUTRAL "
    "clause for a dashboard. STRICT RULES:\n"
    "1. Use ONLY facts in the given headline. Invent NOTHING — no number, figure, "
    "name, or claim that is not literally in the headline.\n"
    "2. <= 60 characters. Plain words. No markdown, no quotes, no trailing period, "
    "no ticker, no price target.\n"
    "3. Verdict-NEUTRAL reportage: NO buy / sell / hold / avoid / upgrade / "
    "downgrade language, NO recommendation, NO adjectives of opinion.\n"
    "4. Return ONLY the clause text — no JSON, no preamble."
)

# Words that would make the clause a recommendation rather than reportage.
_VERDICT_WORDS_RE = re.compile(
    r"\b(buy|sell|hold|avoid|target|upgrade|downgrade|overweight|underweight|"
    r"outperform|underperform|accumulate|book profit|exit)\b",
    re.IGNORECASE,
)


def _polish_clause(headline: str, deterministic: str, chat) -> tuple[str, bool]:
    """Try a single constrained LLM refinement of the clause, grounded ONLY in the
    headline. Returns (clause, polished_bool). On ANY problem, returns the
    deterministic clause untouched. NEVER fabricates."""
    if not chat or not headline:
        return deterministic, False
    try:
        out = chat(
            [{"role": "system", "content": _POLISH_SYS},
             {"role": "user", "content": f"HEADLINE: {headline}\n\nClause:"}],
            temperature=0.0, max_tokens=40,
        )
    except Exception:  # noqa: BLE001 — Azure down / timeout / any error → degrade
        return deterministic, False

    cand = re.sub(r"\s+", " ", (out or "")).strip().strip('"').rstrip(" .;:·")
    # Discard guards (each one falls back to the deterministic clause):
    if not cand:
        return deterministic, False
    if len(cand) > _CLAUSE_MAX:
        return deterministic, False
    if _VERDICT_WORDS_RE.search(cand):
        return deterministic, False
    # no digit may appear in the clause that isn't in the source headline
    if not _digits(cand).issubset(_digits(headline)):
        return deterministic, False
    return cand, True


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
def _dedup_key(row) -> str:
    dk = _row_get(row, "dedup_key", "") or ""
    return dk.strip() if dk.strip() else (_row_get(row, "headline", "") or "").strip()


def news_segment(
    ticker: str,
    *,
    db_path: Path = DB_FILE,
    since_iso: str | None = None,
    polish: bool = False,
    chat=None,
) -> tuple[str, str, dict] | None:
    """Return (event_date_iso, clause, meta) for the latest material event, or None.

    * event_date_iso : the row's event_date ("YYYY-MM-DD").
    * clause         : event_to_clause(row), optionally LLM-refined when polish=True
                       AND a chat callable is supplied AND the refinement passes every
                       grounding guard (else the deterministic clause is kept).
    * meta           : {"event_id", "event_type", "severity", "headline", "source",
                        "polished"}. event_id = "TICKER|event_date|dedup_key".

    Returns None when there is no material event on record (→ no 📰 segment).
    """
    row = latest_material_event(ticker, db_path=db_path, since_iso=since_iso)
    if row is None:
        return None

    event_date = (_row_get(row, "event_date", "") or "").strip()
    headline = (_row_get(row, "headline", "") or "").strip()
    clause = event_to_clause(row)
    if not clause:
        # A material row that compresses to nothing (shouldn't happen, but be safe):
        # don't emit an empty 📰 segment.
        return None

    polished = False
    if polish and chat is not None:
        clause, polished = _polish_clause(headline, clause, chat)

    meta = {
        "event_id": f"{ticker.upper()}|{event_date}|{_dedup_key(row)}",
        "event_type": (_row_get(row, "event_type", "") or "").upper(),
        "severity": (_row_get(row, "severity", "") or "").upper(),
        "headline": headline,
        "source": _row_get(row, "source", "") or "",
        "polished": polished,
    }
    return event_date, clause, meta


# ---------------------------------------------------------------------------
# Offline self-test (temp sqlite db; NEVER hits the network)
# ---------------------------------------------------------------------------
def _build_test_db(path: Path) -> None:
    """Create a tiny events table with the REAL schema columns from 70 and seed it."""
    con = sqlite3.connect(str(path))
    con.execute(
        "CREATE TABLE events ("
        " ticker TEXT NOT NULL, event_date DATE, event_type TEXT NOT NULL,"
        " severity TEXT NOT NULL, source TEXT NOT NULL, url TEXT,"
        " headline TEXT NOT NULL, description TEXT, first_seen TIMESTAMP NOT NULL,"
        " applied_state TEXT NOT NULL DEFAULT 'new', dedup_key TEXT)"
    )
    rows = [
        # BELT: two material rows; the most-recent (RESULTS, 2026-05-26) must win.
        ("BELT", "2026-05-21", "RESULTS", "MATERIAL", "indmoney", None,
         "Belt Co Q4 net profit rises 30%", "d", "2026-05-21T00:00:00", "new",
         "Belt Co Q4 net profit rises 30%"),
        ("BELT", "2026-05-26", "DEAL", "MATERIAL", "indmoney", None,
         "Belt Co Secures Major Defence Orders worth Rs 608 crore", "d",
         "2026-05-26T00:00:00", "new",
         "Belt Co Secures Major Defence Orders worth Rs 608 crore"),
        # TIEDAY: two SAME-DAY rows, one RED one MATERIAL -> RED must win the tie.
        ("TIEDAY", "2026-06-01", "DEAL", "MATERIAL", "indmoney", None,
         "Tie Co Bags Order", "d", "2026-06-01T00:00:00", "new", "Tie Co Bags Order"),
        ("TIEDAY", "2026-06-01", "GOVERNANCE", "RED", "indmoney", None,
         "Tie Co Promoter pledges shares", "d", "2026-06-01T00:00:00", "new",
         "Tie Co Promoter pledges shares"),
        # NOISEONLY: only INFO/NOISE rows -> no material event.
        ("NOISEONLY", "2026-06-02", "NOISE", "INFO", "indmoney", None,
         "Noise Co stock surges on profit booking", "d", "2026-06-02T00:00:00",
         "new", "Noise Co stock surges on profit booking"),
        # DEALBN: a $-figure deal so the verbatim-figure path is exercised.
        ("DEALBN", "2026-05-22", "DEAL", "MATERIAL", "indmoney", None,
         "Deal Co Secures $1.11 Billion Deal", "d", "2026-05-22T00:00:00", "new",
         "Deal Co Secures $1.11 Billion Deal"),
    ]
    con.executemany(
        "INSERT INTO events (ticker,event_date,event_type,severity,source,url,"
        "headline,description,first_seen,applied_state,dedup_key) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        rows,
    )
    con.commit()
    con.close()


def _test() -> int:
    import tempfile

    print("=" * 64)
    print("coln_news_segment.py --test (offline; temp db, no network)")
    print("=" * 64)
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    tmp = Path(tempfile.mkdtemp(prefix="coln_news_test_"))
    db = tmp / "event_index.sqlite"
    _build_test_db(db)

    # --- latest_material_event picks the most-recent row -------------------
    r = latest_material_event("BELT", db_path=db)
    check("latest = most-recent material (2026-05-26 DEAL)",
          r is not None and r["event_date"] == "2026-05-26"
          and r["event_type"] == "DEAL")

    # --- severity tie-break on the same day (RED beats MATERIAL) -----------
    rt = latest_material_event("TIEDAY", db_path=db)
    check("same-day tie -> RED wins (GOVERNANCE)",
          rt is not None and rt["severity"] == "RED"
          and rt["event_type"] == "GOVERNANCE")

    # --- NOISE/INFO-only ticker -> news_segment None -----------------------
    check("NOISE/INFO-only ticker -> news_segment None",
          news_segment("NOISEONLY", db_path=db) is None)

    # --- ticker with no rows -> None ---------------------------------------
    check("unknown ticker -> latest None", latest_material_event("NOPE", db_path=db) is None)
    check("unknown ticker -> news_segment None", news_segment("NOPE", db_path=db) is None)

    # --- missing db path -> None (no raise) --------------------------------
    missing = tmp / "does_not_exist.sqlite"
    check("missing-db -> latest None (no raise)",
          latest_material_event("BELT", db_path=missing) is None)
    check("missing-db -> news_segment None (no raise)",
          news_segment("BELT", db_path=missing) is None)

    # --- since_iso lower-bound respected -----------------------------------
    check("since after the event -> None",
          latest_material_event("BELT", db_path=db, since_iso="2026-12-01") is None)
    check("since before the event -> found",
          latest_material_event("BELT", db_path=db, since_iso="2026-01-01") is not None)

    # --- event_to_clause: deterministic, <=~60, no extra digit, neutral ----
    r_belt = latest_material_event("BELT", db_path=db)
    c1 = event_to_clause(r_belt)
    c2 = event_to_clause(r_belt)
    check("event_to_clause deterministic", c1 == c2)
    check("clause <= 60 chars", len(c1) <= _CLAUSE_MAX)
    check("clause introduces NO digit absent from headline",
          _digits(c1).issubset(_digits(r_belt["headline"])))
    forbidden = ("buy", "sell", "hold", "avoid", "target", "upgrade")
    check("clause is verdict-neutral (no buy/sell/hold/avoid/target/upgrade)",
          not any(w in c1.lower() for w in forbidden))
    print(f"      BELT clause: {c1!r}")

    # RESULTS direction surfaced from a profit-up headline
    r_res = latest_material_event("BELT", db_path=db, since_iso="2026-05-21")
    # (BELT's latest is the DEAL; fetch the RESULTS row directly to test that path)
    con = sqlite3.connect(str(db)); con.row_factory = sqlite3.Row
    res_row = con.execute(
        "SELECT * FROM events WHERE ticker='BELT' AND event_type='RESULTS'").fetchone()
    con.close()
    res_clause = event_to_clause(res_row)
    check("RESULTS profit-up -> 'net profit up' surfaced",
          "net profit up" in res_clause.lower())
    check("RESULTS clause adds no foreign digit",
          _digits(res_clause).issubset(_digits(res_row["headline"])))

    # DEAL $-figure surfaced VERBATIM, no foreign digit
    r_bn = latest_material_event("DEALBN", db_path=db)
    bn_clause = event_to_clause(r_bn)
    check("DEAL clause surfaces the headline's $1.11 figure verbatim",
          "1.11" in bn_clause and _digits(bn_clause).issubset(_digits(r_bn["headline"])))
    print(f"      DEALBN clause: {bn_clause!r}")

    # --- news_segment shape + meta -----------------------------------------
    seg = news_segment("BELT", db_path=db)
    check("news_segment returns a 3-tuple", isinstance(seg, tuple) and len(seg) == 3)
    d, clause, meta = seg
    check("news_segment date = the row's event_date", d == "2026-05-26")
    check("meta.event_id is TICKER|date|dedup_key",
          meta["event_id"].startswith("BELT|2026-05-26|"))
    check("meta carries event_type/severity/headline/source/polished",
          {"event_type", "severity", "headline", "source", "polished"} <= set(meta))
    check("meta.polished False by default (no polish requested)", meta["polished"] is False)

    # --- no-fabrication guard: polish that invents a bogus number is DISCARDED
    def fake_chat_bogus(messages, temperature=0.0, max_tokens=40):
        # invents '₹9999cr' — a figure NOT in the headline
        return "secures ₹9999cr defence order"
    seg_b = news_segment("BELT", db_path=db, polish=True, chat=fake_chat_bogus)
    check("bogus-number polish DISCARDED (clause unchanged, polished False)",
          seg_b is not None and seg_b[1] == clause and seg_b[2]["polished"] is False)

    # --- polish that returns a clean, grounded paraphrase IS accepted ------
    def fake_chat_clean(messages, temperature=0.0, max_tokens=40):
        return "secures major defence order"   # neutral, <=60, no foreign digit
    seg_c = news_segment("BELT", db_path=db, polish=True, chat=fake_chat_clean)
    check("clean grounded polish accepted (polished True)",
          seg_c is not None and seg_c[2]["polished"] is True
          and seg_c[1] == "secures major defence order")

    # --- polish that injects a verdict word is DISCARDED -------------------
    def fake_chat_verdict(messages, temperature=0.0, max_tokens=40):
        return "strong order, a clear buy"
    seg_v = news_segment("BELT", db_path=db, polish=True, chat=fake_chat_verdict)
    check("verdict-word polish DISCARDED (degrade to deterministic)",
          seg_v is not None and seg_v[1] == clause and seg_v[2]["polished"] is False)

    # --- polish that raises (Azure down) degrades safely -------------------
    def fake_chat_raises(messages, temperature=0.0, max_tokens=40):
        raise RuntimeError("Azure OpenAI down")
    seg_e = news_segment("BELT", db_path=db, polish=True, chat=fake_chat_raises)
    check("Azure-down polish degrades to deterministic (no raise)",
          seg_e is not None and seg_e[1] == clause and seg_e[2]["polished"] is False)

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print("=" * 64)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 64)
    return 0 if ok else 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Render the latest-material-event 📰 segment for a ticker (read-only).")
    ap.add_argument("--ticker", help="Print the 📰 segment for this ticker (live db).")
    ap.add_argument("--db", default=str(DB_FILE), help=f"SQLite path (default: {DB_FILE}).")
    ap.add_argument("--since", help="Only consider events with event_date >= this ISO date.")
    ap.add_argument("--polish", action="store_true",
                    help="Try a constrained Azure LLM refinement (degrade-safe; needs creds).")
    ap.add_argument("--test", action="store_true",
                    help="Run the offline self-test (temp db, no network).")
    args = ap.parse_args(argv)

    if args.test:
        return _test()

    if not args.ticker:
        ap.error("provide --ticker T (or --test)")

    chat = None
    if args.polish:
        import azure_llm  # lazy: only when polishing
        chat = azure_llm.chat

    seg = news_segment(args.ticker.upper(), db_path=Path(args.db),
                       since_iso=args.since, polish=args.polish, chat=chat)
    if seg is None:
        print(f"{args.ticker.upper()}: (no material event)")
        return 0
    date_iso, clause, meta = seg
    print(f"{args.ticker.upper()}: 📰 {date_iso}: {clause}")
    print(f"  meta: type={meta['event_type']} severity={meta['severity']} "
          f"polished={meta['polished']}")
    print(f"  event_id: {meta['event_id']}")
    print(f"  headline: {meta['headline']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
