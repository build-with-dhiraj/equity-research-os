#!/usr/bin/env python3
"""
70_detect_material_events.py — Phase-1 MVP DETECTOR for the News & Results Refresh Loop.

WHAT THIS IS
  The "process" half of fetch != process. INDmoney news is an MCP tool (Claude-side),
  so a pure-python cron cannot call it. The pipeline is split:

    fetch   = a JSON dump of per-ticker news (data/state/news_dump_auto.json).
              For the MVP the onboarding AGENT produces it via
              mcp__indmoney__get_indian_stocks_details(segments=["news"]).
    process = THIS script. It consumes that dump, parses each item's embedded date,
              classifies it via data/config/event_taxonomy.json (event_type + severity),
              and UPSERTs material/recorded events into a SQLite event-index.

  Phase-5 note: an UNATTENDED scheduled run needs headless-claude or the Tier-0
  scrapers (screener.in / BSE-NSE corporate announcements) to regenerate the dump.
  That is OUT OF SCOPE for this detector stage. This script only reads the dump.

MULTI-DUMP INGESTION (degrade-safe)
  70 can fold SEVERAL dump files into the SAME event index in one run, via the SAME
  idempotent UPSERT (dedup on ticker+event_date+dedup_key). The primary positional dump
  is ingested first; then each --extra-dump PATH (repeatable). An orchestrator can drop a
  FRESH INDmoney news-segment dump next to the primary and have 70 fold in the newer
  events; overlapping items re-ingest as 0 new rows. Each dump load is DEGRADE-SAFE: a
  missing / unreadable / invalid-JSON dump is WARNED to stderr and SKIPPED, never crashing
  the run — the others still ingest. A headless run whose only fresh dump is missing simply
  re-ingests 0 rows = SUCCESS (return 0). The plain single-arg "missing primary dump ->
  exit 2" contract is preserved when no --extra-dump/--ownership-dump is given.

OWNERSHIP / SHAREHOLDING SIGNALS (DEFERRED stub, taxonomy-ready)
  Ownership-DELTA data (FII/DII/MF stake changes, block/bulk deals, promoter buys) is NOT
  available from the current INDmoney MCP, which exposes only the analyst+news segments.
  So this is DEFERRED to a FUTURE shareholding source (BSE/NSE shareholding filings,
  screener.in). The plumbing is ready: a shareholding dump would be ingested via the SAME
  multi-dump path with --ownership-dump (source="indmoney:ownership"), and the taxonomy
  (v1.2.0) already classifies such signals as FILING / MATERIAL (an ownership CHANGE is
  informational; a promoter PLEDGE/SELL or a SEBI/insider probe stays GOVERNANCE / RED).
  No fabrication: nothing is invented; this path only ingests dumps that actually exist.

WHAT THIS IS NOT
  It does NOT touch the LOCKED Action Dashboard, does NOT write dossier frontmatter,
  does NOT reindex the brain, and does NOT mutate verdict/conviction/rank. Those are
  later stages (71_refresh_orchestrator / 72_verify_refresh). Here we only DETECT and
  record events + a per-ticker last_event_checked stamp in SQLite.

NEWS ITEM SHAPE (Source A = INDmoney)
  { "title": "...- DD Mon, YYYY", "description": "...", "sentiment": "positive|neutral|negative" }
  The event date is embedded at the END of the title as "- DD Mon, YYYY". We parse it out.

EVENT INDEX  (data/state/event_index.sqlite)
  events(
    ticker, event_date, event_type, severity, source, url, headline,
    description, first_seen, applied_state DEFAULT 'new', dedup_key
  )  with  UNIQUE(ticker, event_date, dedup_key)  -> idempotent re-runs (0 new on re-run)
    dedup_key = COALESCE(NULLIF(url,''), headline): URL when a feed carries one
      (BSE/NSE corporate announcements), else the headline (INDmoney Source A, null URLs).
      This keeps two distinct same-day same-headline filings with different URLs DISTINCT.
      migrate_schema() upgrades an older headline-only-UNIQUE DB to this safely & idempotently.
  swept(ticker, last_event_checked)               -> per-ticker "checked up to" stamp
    (the dossier-frontmatter stamp comes in the NEXT stage; here we record it in SQLite)

CLI
  python 70_detect_material_events.py                       # run on default dump
  python 70_detect_material_events.py <path/to/dump.json>   # run on a specific dump
  python 70_detect_material_events.py <primary.json> --extra-dump <fresh.json>
                                                            # fold a FRESH dump into the same
                                                            # index (repeatable; degrade-safe)
  python 70_detect_material_events.py <primary.json> --ownership-dump <holdings.json>
                                                            # DEFERRED stub: ingest a shareholding
                                                            # dump tagged source=indmoney:ownership
  python 70_detect_material_events.py --query STLTECH --since 2026-06-19
                                                            # print MATERIAL events since a date
  python 70_detect_material_events.py --show-all            # print ALL stored rows (incl INFO)
  python 70_detect_material_events.py --test                # self-contained unit test (temp db)

ENV/VENV (repo pattern, mirrors 44_price_alerts.py)
  Run under the repo venv:  .venv/bin/python data/scripts/70_detect_material_events.py
  No creds needed here (the MCP fetch is done by the agent, not this script). If a future
  fetch-in-script path needs .env, follow the repo pattern: `set -a && source .env`.

STANDARD LIBRARY ONLY (sqlite3, json, argparse, datetime, re) — no new deps.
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
import json
import re
import sqlite3
import sys
from datetime import datetime, date
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths (mirror 44_price_alerts.py / 61_harvest_primary_research.py)
# ---------------------------------------------------------------------------
SCRIPT_DIR = Path(__file__).resolve().parent

DEFAULT_DUMP = STATE_DIR / "news_dump_auto.json"
DB_FILE = STATE_DIR / "event_index.sqlite"
TAXONOMY_FILE = CONFIG_DIR / "event_taxonomy.json"

SOURCE = "indmoney"

# Sentinel: pass this as `source` to ingest_dump / in the ingest_dumps list to mean
# "tag rows with the dump's OWN _meta.source, falling back to SOURCE when absent". This is
# how the PRIMARY news dump gets its honest provenance: a plain `70 <dump>` used to hardcode
# every row's source to the invocation default ("indmoney") and IGNORE the dump's real
# _meta.source. A dump written by fetch_news.py carries _meta.source="nseindia"; with the
# sentinel those rows are tagged "nseindia" (their true origin), while a legacy dump with no
# _meta.source still falls back to "indmoney" (unchanged behavior). Ownership dumps keep their
# explicit "indmoney:ownership" tag and are NOT resolved from _meta (a distinct semantic feed).
USE_DUMP_META_SOURCE = "__dump_meta_source__"


def resolve_source(dump: dict, requested: str) -> str:
    """Resolve the row `source` tag for a dump.

    * requested == USE_DUMP_META_SOURCE -> read dump["_meta"]["source"] (a non-empty string),
      else fall back to the module default SOURCE. This is the primary/news-dump path: honor the
      dump's real provenance (e.g. "nseindia" from fetch_news.py) instead of hardcoding "indmoney".
    * any explicit string (e.g. "indmoney:ownership", or a caller-forced tag) -> used verbatim.

    Degrade-safe: a missing/blank/non-string _meta.source falls back to SOURCE; never raises."""
    if requested != USE_DUMP_META_SOURCE:
        return requested
    meta = dump.get("_meta") if isinstance(dump, dict) else None
    src = (meta or {}).get("source") if isinstance(meta, dict) else None
    if isinstance(src, str) and src.strip():
        return src.strip()
    return SOURCE


# Shared, snapshot-backed sweep universe (FULL Action Dashboard ∪ held). The detector
# PROCESSES whatever news the dump carries; the sweep universe defines which names SHOULD be
# covered (and is what 71/72 sweep/verify). Used for --universe coverage reporting and to tag
# each ingested ticker as on/off the sweep set — never to filter out events (we record every
# item we are handed; off-universe names are reported, not dropped).
sys.path.insert(0, str(SCRIPT_DIR))
from held_universe import sweep_tickers  # noqa: E402  (degrade-safe: dashboard→held→legacy)

# Severity ordering for "max severity" logic.
SEVERITY_RANK = {"INFO": 0, "MATERIAL": 1, "RED": 2}

# Month-name -> number, for parsing "- DD Mon, YYYY".
_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
# Trailing date pattern: "- 22 May, 2026"  /  "- 5 Jun 2026"  (comma optional)
_DATE_RE = re.compile(
    r"-\s*(\d{1,2})\s+([A-Za-z]{3,4})\.?,?\s*(\d{4})\s*$"
)


# ---------------------------------------------------------------------------
# Taxonomy loading
# ---------------------------------------------------------------------------
def load_taxonomy(path: Path = TAXONOMY_FILE) -> dict:
    """Load and lightly validate the event taxonomy config."""
    if not path.exists():
        raise FileNotFoundError(f"taxonomy not found: {path}")
    data = json.loads(path.read_text())
    cats = data.get("categories")
    if not cats:
        raise ValueError(f"taxonomy has no 'categories': {path}")
    # Pre-lowercase keywords once for fast matching; keep precedence + severity.
    compiled = {}
    for name, spec in cats.items():
        compiled[name] = {
            "base_severity": spec["base_severity"],
            "precedence": int(spec["precedence"]),
            "keywords": [k.lower() for k in spec.get("keywords", [])],
        }
    meta = data.get("_meta", {})
    rules = meta.get("classification_rules", {})
    strength = rules.get("deal_strength", {})
    return {
        "version": meta.get("version", "?"),
        "categories": compiled,
        # v1.1.0 precision controls (all lowercased; empty-safe defaults).
        "negation_guarded": [k.lower() for k in meta.get("negation_guarded", [])],
        "negators": [n.lower() for n in meta.get("negators", [])],
        "deal_monetary": [m.lower() for m in strength.get("monetary", [])],
        "deal_action_verbs": [v.lower() for v in strength.get("action_verbs", [])],
    }


# ---------------------------------------------------------------------------
# Date parsing
# ---------------------------------------------------------------------------
def parse_event_date(title: str) -> str | None:
    """
    Extract the trailing '- DD Mon, YYYY' from a news title -> ISO 'YYYY-MM-DD'.
    Returns None if no parseable trailing date is present (item is recorded with a
    null-ish marker by the caller's choice; we never fabricate a date).
    """
    if not title:
        return None
    m = _DATE_RE.search(title.strip())
    if not m:
        return None
    day, mon_raw, year = m.group(1), m.group(2).lower(), m.group(3)
    mon = _MONTHS.get(mon_raw) or _MONTHS.get(mon_raw[:3])
    if not mon:
        return None
    try:
        return date(int(year), mon, int(day)).isoformat()
    except ValueError:
        return None


def strip_date_from_headline(title: str) -> str:
    """Return the headline with the trailing '- DD Mon, YYYY' removed (cleaner storage)."""
    return _DATE_RE.sub("", title.strip()).strip().rstrip("-").strip()


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------
def _keyword_hits(text: str, keyword: str, guarded: set[str], negators: list[str]) -> bool:
    """
    True if `keyword` occurs in `text`. If `keyword` is negation-guarded, every
    occurrence that is immediately preceded by a negator ('not a ', 'no ', ...) is
    suppressed; the keyword only "hits" if at least one UN-negated occurrence exists.

    This stops '...is NOT a related-party transaction' from firing GOVERNANCE/RED.
    """
    if keyword not in text:
        return False
    if keyword not in guarded:
        return True
    # Scan each occurrence; a hit requires at least one without a preceding negator.
    start = 0
    while True:
        idx = text.find(keyword, start)
        if idx == -1:
            return False
        prefix = text[:idx]
        if not any(prefix.endswith(neg) for neg in negators):
            return True  # un-negated occurrence -> genuine hit
        start = idx + len(keyword)


def classify(title: str, description: str, taxonomy: dict) -> tuple[str, str, list[str]]:
    """
    Classify a news item into (event_type, severity, matched_categories).

    Logic (see taxonomy _meta.classification_rules):
      * Case-insensitive substring match of keywords against 'title + " " + description'.
        Negation-guarded keywords ('related party') are suppressed when negated.
      * event_type = highest-precedence (lowest precedence number) category with a hit,
        but NOISE never wins if any material category (GOVERNANCE/RESULTS/DEAL/FILING) hit.
      * severity = max base_severity over matched MATERIAL categories
        (RED > MATERIAL > INFO). If only NOISE matched -> INFO.
      * weak_deal_demotion: a DEAL-only hit inside a NOISE-titled item, with no monetary
        magnitude and no strong deal-action verb, is demoted to NOISE/INFO.
      * Nothing matched -> ('FILING', 'INFO', []): recorded, never silently dropped.
    """
    title_l = (title or "").lower()
    text = f"{title} {description}".lower()
    cats = taxonomy["categories"]
    guarded = set(taxonomy.get("negation_guarded", []))
    negators = taxonomy.get("negators", [])

    matched = []  # (precedence, name, base_severity)
    for name, spec in cats.items():
        if any(_keyword_hits(text, kw, guarded, negators) for kw in spec["keywords"]):
            matched.append((spec["precedence"], name, spec["base_severity"]))

    if not matched:
        # Unclassified-but-recorded: INFO, lowest, never fabricated as material.
        return "FILING", "INFO", []

    matched.sort(key=lambda t: t[0])  # by precedence asc
    matched_names = [m[1] for m in matched]

    material = [m for m in matched if m[1] != "NOISE"]
    has_noise = any(m[1] == "NOISE" for m in matched)

    if not material:
        return "NOISE", "INFO", matched_names

    # event_type = highest-precedence material category; severity = max over material.
    event_type = material[0][1]
    severity = max((m[2] for m in material), key=lambda s: SEVERITY_RANK[s])

    # weak_deal_demotion: only when the single material category is DEAL, the TITLE is
    # noisy, and the deal is "weak" (no magnitude / no strong action verb anywhere).
    material_names = {m[1] for m in material}
    if material_names == {"DEAL"} and has_noise:
        title_is_noisy = any(
            _keyword_hits(title_l, kw, guarded, negators)
            for kw in cats["NOISE"]["keywords"]
        )
        if title_is_noisy:
            strong = any(tok in text for tok in taxonomy.get("deal_monetary", [])) or \
                     any(v in text for v in taxonomy.get("deal_action_verbs", []))
            if not strong:
                return "NOISE", "INFO", matched_names

    return event_type, severity, matched_names


# ---------------------------------------------------------------------------
# SQLite schema
# ---------------------------------------------------------------------------
def connect(db_path: Path = DB_FILE) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    return con


def compute_dedup_key(url: str | None, headline: str) -> str:
    """Idempotency key for an event row.

    Uses the URL when the feed carries one (BSE/NSE corporate announcements in Phase-0),
    else falls back to the headline (INDmoney Source A, whose URLs are null today). This
    keeps two distinct same-day same-headline filings with different URLs as DISTINCT rows,
    while URL-less feeds dedup on headline exactly as before. COALESCE(NULLIF(url,''),headline).
    """
    u = (url or "").strip()
    return u if u else (headline or "").strip()


# Canonical (post-migration) events schema. The ONLY uniqueness is the URL-robust
# dedup index below — the legacy table-level UNIQUE(ticker,event_date,headline) is
# intentionally gone so two distinct-URL same-headline filings stay DISTINCT rows.
_EVENTS_DDL = """
CREATE TABLE IF NOT EXISTS events (
    ticker        TEXT NOT NULL,
    event_date    DATE,
    event_type    TEXT NOT NULL,
    severity      TEXT NOT NULL,
    source        TEXT NOT NULL,
    url           TEXT,
    headline      TEXT NOT NULL,
    description   TEXT,
    first_seen    TIMESTAMP NOT NULL,
    applied_state TEXT NOT NULL DEFAULT 'new',
    dedup_key     TEXT
);
"""


def init_schema(con: sqlite3.Connection) -> None:
    # Fresh DBs get the canonical schema directly; existing DBs are upgraded idempotently
    # by migrate_schema() (which rebuilds the table to drop the legacy headline UNIQUE).
    con.executescript(
        _EVENTS_DDL
        + """
        CREATE TABLE IF NOT EXISTS swept (
            ticker             TEXT PRIMARY KEY,
            last_event_checked TIMESTAMP NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_events_ticker_date
            ON events(ticker, event_date);
        """
    )
    con.commit()
    migrate_schema(con)


def _events_has_legacy_unique(con: sqlite3.Connection) -> bool:
    """True if the events table still carries the legacy UNIQUE(...,headline) constraint."""
    row = con.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='events'"
    ).fetchone()
    sql = (row["sql"] if row else "") or ""
    return "UNIQUE(ticker, event_date, headline)" in sql or \
           "UNIQUE (ticker, event_date, headline)" in sql


def migrate_schema(con: sqlite3.Connection) -> None:
    """Idempotently upgrade an existing event-index to the URL-robust dedup key.

    Steps (all guarded so re-running is a no-op):
      1. Add the `dedup_key` column if absent.
      2. Backfill dedup_key = COALESCE(NULLIF(url,''), headline) for any NULL/empty rows.
      3. If the legacy table-level UNIQUE(ticker,event_date,headline) is still present,
         REBUILD the table without it (the legacy constraint would wrongly collapse two
         distinct-URL same-headline filings). The rebuild preserves rowid order so
         first_seen stays stable.
      4. Collapse any pre-existing duplicates on (ticker,event_date,dedup_key), keeping the
         earliest rowid (= stable first_seen) before enforcing the new constraint.
      5. Create UNIQUE INDEX idx_events_dedup on (ticker,event_date,dedup_key) IF NOT EXISTS.

    PRESERVES Phase-3 idempotency: re-runs add 0 rows and first_seen stays stable. Running
    this on an already-migrated DB is a no-op (no legacy UNIQUE, column present, index present).
    """
    cols = {r["name"] for r in con.execute("PRAGMA table_info(events)").fetchall()}
    if "dedup_key" not in cols:
        con.execute("ALTER TABLE events ADD COLUMN dedup_key TEXT")
    # Backfill any rows missing a dedup_key (new column, or older inserts).
    con.execute(
        "UPDATE events SET dedup_key = "
        "  CASE WHEN url IS NOT NULL AND TRIM(url) <> '' THEN TRIM(url) "
        "       ELSE TRIM(headline) END "
        "WHERE dedup_key IS NULL OR dedup_key = ''"
    )

    # Drop the legacy headline-based UNIQUE via a table rebuild (SQLite can't ALTER a
    # constraint). Guarded: only when the legacy constraint is actually present.
    if _events_has_legacy_unique(con):
        con.executescript(
            _EVENTS_DDL.replace("events (", "events_new (")
            + """
            INSERT INTO events_new
                (rowid, ticker, event_date, event_type, severity, source, url,
                 headline, description, first_seen, applied_state, dedup_key)
            SELECT rowid, ticker, event_date, event_type, severity, source, url,
                   headline, description, first_seen, applied_state, dedup_key
            FROM events;
            DROP TABLE events;
            ALTER TABLE events_new RENAME TO events;
            CREATE INDEX IF NOT EXISTS idx_events_ticker_date
                ON events(ticker, event_date);
            """
        )

    # Collapse duplicates on the NEW key before enforcing it, keeping the earliest rowid
    # (= earliest first_seen) so the idempotency 'first_seen stable' guarantee holds.
    con.execute(
        "DELETE FROM events WHERE rowid NOT IN ("
        "  SELECT MIN(rowid) FROM events GROUP BY ticker, event_date, dedup_key)"
    )
    con.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_events_dedup "
        "ON events(ticker, event_date, dedup_key)"
    )
    con.commit()


# ---------------------------------------------------------------------------
# Ingest
# ---------------------------------------------------------------------------
def ingest_dump(con: sqlite3.Connection, dump: dict, taxonomy: dict,
                source: str = SOURCE) -> dict:
    """
    Classify + UPSERT every news item in the dump.
    Returns a summary dict with counts and the per-ticker rows for reporting.

    `source` tags every row's `source` column. It may be:
      * USE_DUMP_META_SOURCE (the sentinel) -> resolve from the dump's OWN _meta.source
        (e.g. "nseindia" for a fetch_news.py dump), falling back to SOURCE="indmoney" when
        the dump carries no _meta.source. This is the PRIMARY/news-dump path: it gives each
        row its honest provenance instead of hardcoding "indmoney" regardless of origin.
      * an explicit string -> used verbatim (e.g. "indmoney:ownership" for a shareholding
        dump folded in via --ownership-dump; that ownership-DELTA feed is a distinct semantic
        source and is NOT resolved from _meta).
    The SAME idempotent UPSERT serves additional dumps folded in via the multi-dump path in
    main() (see --extra-dump / --ownership-dump); the taxonomy (v1.2.0+) classifies ownership
    signals as FILING/MATERIAL. No fabrication: this path only ingests dumps that exist.
    """
    source = resolve_source(dump, source)
    now_iso = datetime.now().isoformat(timespec="seconds")
    tickers = dump.get("tickers", {})

    summary = {
        "tickers": {},
        "total_items": 0,
        "new_rows": 0,
        "dup_rows": 0,
        "material_rows": 0,
    }

    for ticker, payload in tickers.items():
        news = payload.get("news", []) or []
        t_new = t_dup = t_material = 0
        max_event_date = None

        for item in news:
            title = (item.get("title") or "").strip()
            description = (item.get("description") or "").strip()
            url = item.get("url")  # may be null for INDmoney

            event_date = parse_event_date(title)
            headline = strip_date_from_headline(title) or title
            event_type, severity, _matched = classify(title, description, taxonomy)
            dedup_key = compute_dedup_key(url, headline)

            summary["total_items"] += 1
            if severity != "INFO":
                t_material += 1

            if event_date and (max_event_date is None or event_date > max_event_date):
                max_event_date = event_date

            # Idempotent UPSERT: INSERT OR IGNORE on UNIQUE(ticker, event_date, dedup_key).
            # dedup_key = url when present (BSE/NSE feeds), else headline (INDmoney Source A).
            cur = con.execute(
                """
                INSERT OR IGNORE INTO events
                    (ticker, event_date, event_type, severity, source, url,
                     headline, description, first_seen, applied_state, dedup_key)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?)
                """,
                (ticker, event_date, event_type, severity, source, url,
                 headline, description, now_iso, dedup_key),
            )
            if cur.rowcount == 1:
                t_new += 1
            else:
                t_dup += 1

        # Per-ticker last_event_checked stamp: "checked through" = now (run time).
        # (The dossier-frontmatter stamp is the NEXT stage; here it lives in SQLite.)
        con.execute(
            """
            INSERT INTO swept (ticker, last_event_checked)
            VALUES (?, ?)
            ON CONFLICT(ticker) DO UPDATE SET last_event_checked = excluded.last_event_checked
            """,
            (ticker, now_iso),
        )

        summary["tickers"][ticker] = {
            "items": len(news),
            "new": t_new,
            "dup": t_dup,
            "material": t_material,
            "max_event_date": max_event_date,
            "last_event_checked": now_iso,
        }
        summary["new_rows"] += t_new
        summary["dup_rows"] += t_dup
        summary["material_rows"] += t_material

    con.commit()
    return summary


# ---------------------------------------------------------------------------
# Multi-dump ingestion (degrade-safe). Mirrors the fetch != process split: an
# orchestrator can drop a FRESH INDmoney news dump (and, in future, a shareholding
# dump) alongside the primary, and 70 folds each into the SAME event index via the
# SAME idempotent UPSERT (dedup on ticker+event_date+dedup_key). No MCP/network here.
# ---------------------------------------------------------------------------
def _load_dump_safe(path: Path) -> dict | None:
    """Load one dump JSON, degrade-safe. Returns the parsed dict, or None if the file
    is missing / unreadable / invalid JSON / not a dict — logging a clear stderr warning
    and NEVER raising. A missing fresh dump simply contributes 0 rows = success."""
    try:
        if not path.exists():
            print(f"[70_detect][warn] dump not found / unreadable, skipping: {path}",
                  file=sys.stderr)
            return None
        data = json.loads(path.read_text())
        if not isinstance(data, dict):
            print(f"[70_detect][warn] dump is not a JSON object, skipping: {path}",
                  file=sys.stderr)
            return None
        return data
    except (json.JSONDecodeError, OSError, UnicodeDecodeError) as exc:
        print(f"[70_detect][warn] dump not found / unreadable, skipping: {path} ({exc})",
              file=sys.stderr)
        return None


def ingest_dumps(con: sqlite3.Connection, taxonomy: dict,
                 dumps: list[tuple[Path, str]]) -> tuple[dict, int]:
    """Ingest an ORDERED list of (path, source) dumps into the same open connection,
    accumulating counts. Each dump is loaded degrade-safe: a missing/unreadable/bad-JSON
    dump is warned + skipped and the remaining dumps still ingest. Returns
    (combined_summary, ingested_count) where ingested_count = how many dumps actually
    contributed (0 means nothing was ingestable -> the caller decides the exit code).

    `dumps` order is meaningful (primary first, then --extra-dump, then --ownership-dump);
    the idempotent UPSERT makes the order irrelevant to the FINAL row set, but the
    per-dump report prints in this order. The ownership dumps carry source
    "indmoney:ownership" (a DEFERRED stub today — see ingest_dump's docstring)."""
    combined = {
        "tickers": {},
        "total_items": 0,
        "new_rows": 0,
        "dup_rows": 0,
        "material_rows": 0,
    }
    ingested = 0
    for path, source in dumps:
        data = _load_dump_safe(path)
        if data is None:
            continue
        # Resolve the row-source tag ONCE (so the log line shows the RESOLVED provenance, e.g.
        # "nseindia" for a fetch_news.py primary dump, not the internal sentinel). ingest_dump
        # re-resolves the same value idempotently.
        resolved = resolve_source(data, source)
        s = ingest_dump(con, data, taxonomy, source=resolved)
        ingested += 1
        # Per-dump line so a partial multi-dump run is visible in the log. Tag when the resolved
        # source differs from the default (an nseindia primary or an indmoney:ownership dump).
        tag = f" [{resolved}]" if resolved != SOURCE else ""
        print(f"[70_detect] ingested{tag} {path}: "
              f"{s['new_rows']} new / {s['dup_rows']} dup "
              f"({s['total_items']} items, {s['material_rows']} material)")
        # Accumulate. Later dumps overwrite a ticker's per-ticker snapshot in `combined`
        # (the final DB state is authoritative and re-read by print_ingest_report anyway).
        combined["tickers"].update(s["tickers"])
        combined["total_items"] += s["total_items"]
        combined["new_rows"] += s["new_rows"]
        combined["dup_rows"] += s["dup_rows"]
        combined["material_rows"] += s["material_rows"]
    return combined, ingested


# ---------------------------------------------------------------------------
# Query / display
# ---------------------------------------------------------------------------
def _fmt_rows(rows) -> str:
    if not rows:
        return "  (none)"
    out = []
    for r in rows:
        ed = r["event_date"] or "????-??-??"
        out.append(
            f"  {ed} | {r['event_type']:<10} | {r['severity']:<8} | "
            f"{r['source']:<8} | {r['headline']}"
        )
    return "\n".join(out)


def query_material(con: sqlite3.Connection, ticker: str, since_iso: str) -> list:
    """Material (severity != INFO) events for a ticker on/after `since_iso` (event_date)."""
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
    return rows


def all_rows_for(con: sqlite3.Connection, ticker: str | None = None) -> list:
    if ticker:
        return con.execute(
            "SELECT * FROM events WHERE ticker = ? ORDER BY event_date DESC, headline ASC",
            (ticker.upper(),),
        ).fetchall()
    return con.execute(
        "SELECT * FROM events ORDER BY ticker ASC, event_date DESC, headline ASC"
    ).fetchall()


def print_ingest_report(con: sqlite3.Connection, summary: dict) -> None:
    print("=" * 78)
    print(f"70_detect_material_events — ingest complete  ({datetime.now():%Y-%m-%d %H:%M})")
    print("=" * 78)
    # The sweep universe is the FULL Action Dashboard ∪ held (~241+). The dump may cover only
    # a subset on any given run (the agent/scrapers populate it incrementally); report the
    # universe size + dump coverage so a partial dump is visible, never silently mistaken for
    # "nothing material happened across the dashboard".
    try:
        universe = sweep_tickers()
        dump_tickers = {t.upper() for t in summary["tickers"].keys()}
        covered = sorted(dump_tickers & universe)
        uncovered = sorted(universe - dump_tickers)
        print(f"sweep universe={len(universe)} (full dashboard ∪ held)  "
              f"dump covered {len(covered)}/{len(universe)}  "
              f"not-in-dump-this-run={len(uncovered)}")
    except Exception as exc:  # universe reporting must never break ingest
        print(f"[warn] sweep-universe coverage unavailable ({exc})")
    print(
        f"items={summary['total_items']}  new_rows={summary['new_rows']}  "
        f"dup_rows={summary['dup_rows']}  material_rows={summary['material_rows']}"
    )
    for ticker, s in summary["tickers"].items():
        print(
            f"\n[{ticker}] items={s['items']} new={s['new']} dup={s['dup']} "
            f"material={s['material']}  last_event_checked={s['last_event_checked']}"
        )
        rows = all_rows_for(con, ticker)
        print(_fmt_rows(rows))
    print()


def print_universe(dump_path: Path | None = None) -> None:
    """Report the sweep universe (FULL dashboard ∪ held) and, if a dump exists, its coverage.

    READ-ONLY: resolves the universe via the shared snapshot-backed resolver and inspects the
    dump file; touches NO database, NO dossier, and NEVER the LOCKED dashboard. This is the
    'what does the detector sweep' proof — it now sweeps the full Action Dashboard, not just
    the ~90 INDmoney holdings."""
    universe = sweep_tickers()
    print("=" * 78)
    print(f"70_detect_material_events — SWEEP UNIVERSE  ({datetime.now():%Y-%m-%d %H:%M})")
    print("=" * 78)
    print(f"sweep universe size: {len(universe)}  (FULL Action Dashboard ∪ held; "
          f"re-derived live each cycle by build_sweep_universe.py)")

    if dump_path is not None and dump_path.exists():
        try:
            dump = json.loads(dump_path.read_text())
            dump_tickers = {t.upper() for t in (dump.get("tickers") or {}).keys()}
        except (json.JSONDecodeError, OSError) as exc:
            print(f"[warn] dump unreadable ({exc}); coverage skipped.")
            dump_tickers = set()
        covered = sorted(dump_tickers & universe)
        uncovered = sorted(universe - dump_tickers)
        print(f"dump: {dump_path}")
        print(f"  covered this run: {len(covered)}/{len(universe)}")
        print(f"  NOT in dump this run ({len(uncovered)}): "
              f"{', '.join(uncovered[:20])}{' …' if len(uncovered) > 20 else ''}")
    else:
        print(f"(no dump at {dump_path} — universe size only)" if dump_path
              else "(coverage not requested)")
    print()


# ---------------------------------------------------------------------------
# Self-test (temp db, no network, no real dump touched)
# ---------------------------------------------------------------------------
def test_mode() -> None:
    import tempfile

    print("\n" + "=" * 60)
    print("70_detect_material_events.py  --test mode")
    print("=" * 60)

    tax = load_taxonomy()

    # ---- date parsing ----
    assert parse_event_date("Foo Deal - 22 May, 2026") == "2026-05-22"
    assert parse_event_date("Foo - 5 Jun 2026") == "2026-06-05"
    assert parse_event_date("No date here") is None
    print("[PASS] date parsing")

    # ---- classification ----
    et, sev, _ = classify(
        "Sterlite Technologies Secures $1.11 Billion Deal",
        "multi-year supply agreement worth approximately $1.11 billion", tax)
    assert (et, sev) == ("DEAL", "MATERIAL"), (et, sev)

    et, sev, _ = classify(
        "Bharat Electronics Expands Operations",
        "strong order book of Rs 73,882 crore", tax)
    assert (et, sev) == ("DEAL", "MATERIAL"), (et, sev)

    et, sev, _ = classify(
        "Bharat Electronics Secures Major Defence Orders",
        "order worth Rs 608 crore ... 4.61% rise in Q4 FY26 net profit", tax)
    # matches RESULTS(2) + DEAL(3) + NOISE -> RESULTS wins, MATERIAL
    assert (et, sev) == ("RESULTS", "MATERIAL"), (et, sev)

    et, sev, _ = classify(
        "Sterlite Technologies Faces Profit Booking After Rally",
        "shares fell 5% due to profit-booking after a significant rally", tax)
    assert (et, sev) == ("NOISE", "INFO"), (et, sev)

    et, sev, _ = classify(
        "Bharat Electronics Shows Strong Performance",
        "breakout above Rs 418 ... Bajaj Broking recommends it as a top buy", tax)
    assert (et, sev) == ("NOISE", "INFO"), (et, sev)
    print("[PASS] classification (DEAL/RESULTS material, noise->INFO)")

    # ---- v1.1.0 precision: negation guard (NOT a related-party => not RED) ----
    et, sev, _ = classify(
        "Paras Defence Secures Order from Bharat Electronics",
        "Rs 52.82 crore order for Electro-Optics ... is not a related-party transaction",
        tax)
    assert sev != "RED", ("negation guard failed", et, sev)
    assert (et, sev) == ("DEAL", "MATERIAL"), (et, sev)

    # ---- v1.1.0 precision: routine CVO APPOINTMENT is not RED ----
    et, sev, _ = classify(
        "Bharat Electronics Engages in Major Defence Project",
        "Request for Proposal for AMCA ... P M Saravanan appointed as the Chief "
        "Vigilance Officer of BEL", tax)
    assert sev != "RED", ("routine CVO appointment wrongly RED", et, sev)

    # ---- v1.1.0 precision: weak deal under a NOISE title -> INFO ----
    # 'Massive Stock Surge' (noise title) + only a passing 'supply contract' (no value,
    # no action verb) must demote to INFO.
    et, sev, _ = classify(
        "Sterlite Technologies Sees Massive Stock Surge",
        "270% rally ... driven by strong demand and a multi-year supply contract. "
        "The stock is now under ASM Stage 4", tax)
    assert (et, sev) == ("NOISE", "INFO"), ("weak-deal demotion failed", et, sev)

    # ---- v1.1.0 precision: 'acquired N lakh shares' by a fund is NOT a DEAL ----
    et, sev, _ = classify(
        "Sterlite Technologies Faces Profit Booking After Rally",
        "shares fell 5% due to profit-booking ... Motilal Oswal Mutual Fund acquired "
        "36.48 lakh shares", tax)
    assert (et, sev) == ("NOISE", "INFO"), ("fund share-buy wrongly DEAL", et, sev)
    print("[PASS] v1.1.0 precision (negation guard, CVO-appointment, weak-deal demotion)")

    # ---- idempotent ingest ----
    tmp = Path(tempfile.mkdtemp(prefix="event_index_test_"))
    db = tmp / "event_index.sqlite"
    con = connect(db)
    init_schema(con)

    dump = {
        "tickers": {
            "TEST": {
                "news": [
                    {"title": "Test Co Secures $2 Billion Deal - 01 Jun, 2026",
                     "description": "supply agreement worth $2 billion"},
                    {"title": "Test Co Faces Profit Booking - 02 Jun, 2026",
                     "description": "shares fell on profit-booking, ASM stage"},
                ]
            }
        }
    }
    s1 = ingest_dump(con, dump, tax)
    assert s1["new_rows"] == 2, s1
    assert s1["material_rows"] == 1, s1
    s2 = ingest_dump(con, dump, tax)  # re-run same dump
    assert s2["new_rows"] == 0, ("idempotency broken", s2)
    assert s2["dup_rows"] == 2, s2
    print("[PASS] idempotent ingest (run1=2 new, run2=0 new)")

    # ---- URL-robust dedup (Phase-0 BSE/NSE feeds) ----
    # Two distinct same-day SAME-HEADLINE filings with DIFFERENT urls must be DISTINCT.
    url_dump = {
        "tickers": {
            "URLT": {
                "news": [
                    {"title": "Board Meeting Outcome - 03 Jun, 2026",
                     "description": "outcome filing",
                     "url": "https://bse.example/ann/A1"},
                    {"title": "Board Meeting Outcome - 03 Jun, 2026",
                     "description": "outcome filing",
                     "url": "https://bse.example/ann/A2"},
                ]
            }
        }
    }
    su1 = ingest_dump(con, url_dump, tax)
    assert su1["new_rows"] == 2, ("url-distinct same-headline collapsed", su1)
    su2 = ingest_dump(con, url_dump, tax)  # re-run: both already present
    assert su2["new_rows"] == 0, ("url dedup not idempotent", su2)
    # And a URL-less feed still dedups on headline (same-headline null-url collapses).
    nourl_dump = {"tickers": {"NOURL": {"news": [
        {"title": "Same Headline - 04 Jun, 2026", "description": "x"},
        {"title": "Same Headline - 04 Jun, 2026", "description": "x"},
    ]}}}
    sn = ingest_dump(con, nourl_dump, tax)
    assert sn["new_rows"] == 1, ("null-url same-headline should dedup to 1", sn)
    print("[PASS] URL-robust dedup (distinct urls=2 rows, null-url same-headline=1 row)")

    # ---- migration is idempotent on a legacy (headline-UNIQUE) DB ----
    legacy = tmp / "legacy.sqlite"
    lcon = connect(legacy)
    lcon.executescript(
        "CREATE TABLE events (ticker TEXT NOT NULL, event_date DATE, event_type TEXT NOT NULL,"
        " severity TEXT NOT NULL, source TEXT NOT NULL, url TEXT, headline TEXT NOT NULL,"
        " description TEXT, first_seen TIMESTAMP NOT NULL, applied_state TEXT NOT NULL DEFAULT 'new',"
        " UNIQUE(ticker, event_date, headline));"
        "CREATE TABLE swept(ticker TEXT PRIMARY KEY, last_event_checked TIMESTAMP NOT NULL);"
    )
    lcon.execute(
        "INSERT INTO events(ticker,event_date,event_type,severity,source,url,headline,"
        "description,first_seen) VALUES('LEG','2026-06-01','RESULTS','MATERIAL','indmoney',"
        "NULL,'Legacy headline','d','2026-06-01T00:00:00')")
    lcon.commit()
    fs_before = lcon.execute("SELECT first_seen FROM events").fetchone()["first_seen"]
    migrate_schema(lcon)                       # first migration: rebuilds table
    assert not _events_has_legacy_unique(lcon), "legacy UNIQUE not dropped"
    migrate_schema(lcon)                        # second: must be a no-op
    rows = lcon.execute("SELECT count(*), first_seen FROM events").fetchone()
    assert rows[0] == 1, ("migration changed row count", rows[0])
    assert rows[1] == fs_before, ("migration changed first_seen", rows[1], fs_before)
    lcon.close()
    print("[PASS] migration idempotent (legacy UNIQUE dropped, count+first_seen stable)")

    # ---- query ----
    mat = query_material(con, "TEST", "2026-06-01")
    assert len(mat) == 1 and mat[0]["event_type"] == "DEAL", mat
    none_since = query_material(con, "TEST", "2026-12-01")
    assert none_since == [], none_since
    print("[PASS] --query material filter")

    con.close()

    # ---- sweep universe wiring: detector knows the FULL dashboard ∪ held set ----
    # The live universe is snapshot-backed and degrade-safe; here we just assert the detector
    # is wired to it (callable, returns a non-trivial set) and that print_universe runs
    # read-only against a fixture dump without error. We don't pin the exact count (it tracks
    # the live dashboard), but a healthy wiring yields well more than the ~90 held names.
    uni = sweep_tickers()
    assert isinstance(uni, set) and len(uni) >= 90, ("sweep universe too small", len(uni))
    fixture_dump = tmp / "uni_dump.json"
    fixture_dump.write_text(json.dumps({"tickers": {"BEL": {"news": []}}}), encoding="utf-8")
    print_universe(fixture_dump)  # must not raise; read-only
    print(f"[PASS] detector wired to sweep universe ({len(uni)} names; ≥90; dashboard∪held)")

    # ---- v1.2.0 multi-dump ingestion: B adds new, no dup, re-ingest=0 new ----
    # Drive the REAL --extra-dump code path: write two dumps to temp JSON files and run
    # main([... primary, "--extra-dump", B]) so the ordered-ingest + flag handling is exercised.
    md_db = tmp / "multidump.sqlite"
    dumpA = {"tickers": {"MDT": {"news": [
        {"title": "MDT Secures $3 Billion Deal - 01 Jun, 2026",
         "description": "supply agreement worth $3 billion"},
        {"title": "MDT Q4 Results - 02 Jun, 2026",
         "description": "net profit rose 10% in Q4 FY26 on higher revenue"},
    ]}}}
    # Dump B: one item ALSO in A (the deal) + one NEW item not in A (an order win).
    dumpB = {"tickers": {"MDT": {"news": [
        {"title": "MDT Secures $3 Billion Deal - 01 Jun, 2026",
         "description": "supply agreement worth $3 billion"},
        {"title": "MDT Wins Order Worth Rs 500 Crore - 03 Jun, 2026",
         "description": "bags order worth Rs 500 crore from a PSU"},
    ]}}}
    pathA = tmp / "dumpA.json"
    pathB = tmp / "dumpB.json"
    pathA.write_text(json.dumps(dumpA), encoding="utf-8")
    pathB.write_text(json.dumps(dumpB), encoding="utf-8")
    rc = main(["--db", str(md_db), str(pathA), "--extra-dump", str(pathB)])
    assert rc == 0, ("multi-dump run rc", rc)
    mcon = connect(md_db)
    n_rows = mcon.execute("SELECT count(*) FROM events WHERE ticker='MDT'").fetchone()[0]
    # A has 2 unique; B adds exactly 1 NEW (the order win); the shared deal does not dup.
    assert n_rows == 3, ("multi-dump expected 3 unique rows", n_rows)
    mcon.close()
    # Re-ingest BOTH again -> 0 new rows (idempotent across the multi-dump path).
    rc2 = main(["--db", str(md_db), str(pathA), "--extra-dump", str(pathB)])
    assert rc2 == 0, ("multi-dump re-run rc", rc2)
    mcon = connect(md_db)
    n_rows2 = mcon.execute("SELECT count(*) FROM events WHERE ticker='MDT'").fetchone()[0]
    assert n_rows2 == 3, ("multi-dump re-ingest must add 0 new rows", n_rows2)
    mcon.close()
    print("[PASS] multi-dump ingestion (B adds new, no dup, re-ingest=0 new)")

    # ---- v1.2.0 degrade-safety: missing extra-dump is logged + skipped, no crash ----
    # A real primary dump + a NON-EXISTENT --extra-dump path: must NOT raise, must return
    # success, and the present primary dump's rows MUST still ingest.
    ms_db = tmp / "missingextra.sqlite"
    missing_path = tmp / "does_not_exist_extra.json"
    assert not missing_path.exists()
    rc3 = main(["--db", str(ms_db), str(pathA), "--extra-dump", str(missing_path)])
    assert rc3 == 0, ("missing extra-dump should still succeed", rc3)
    mcon = connect(ms_db)
    n_present = mcon.execute("SELECT count(*) FROM events WHERE ticker='MDT'").fetchone()[0]
    assert n_present == 2, ("primary dump rows missing after skipped extra-dump", n_present)
    mcon.close()
    print("[PASS] missing extra-dump skipped (no crash, other dumps still ingest)")

    # ---- v1.2.0 keyword classification (Part-1 design decision) ----
    et, sev, _ = classify(
        "Reliance FII Stake Rises",
        "FII stake increased to 12% and mutual fund stake up this quarter", tax)
    assert et == "FILING" and sev == "MATERIAL" and sev != "RED", \
        ("ownership change should be FILING/MATERIAL not RED", et, sev)

    et, sev, _ = classify(
        "Acme Promoter Pledges Shares",
        "promoter pledged 4% of shares to lenders", tax)
    assert (et, sev) == ("GOVERNANCE", "RED"), ("pledge should stay GOVERNANCE/RED", et, sev)

    et, sev, _ = classify(
        "Acme Q4 Results",
        "net profit rose 4.61% in Q4 FY26 on higher revenue", tax)
    assert (et, sev) == ("RESULTS", "MATERIAL"), ("results should be RESULTS/MATERIAL", et, sev)

    et, sev, _ = classify(
        "Acme Stock In Focus",
        "Bajaj Broking recommends it as a top buy with target price 585", tax)
    assert (et, sev) == ("NOISE", "INFO"), ("analyst noise should stay NOISE/INFO", et, sev)
    print("[PASS] v1.2.0 keywords (FII/MF stake=FILING/MATERIAL, pledge=GOVERNANCE/RED, "
          "results=MATERIAL, analyst=NOISE/INFO)")

    # ---- v1.3.0 governance: escalate real integrity-NEGATIVE events to GOVERNANCE/RED ----
    # These use the REAL headlines from data/state/news_dump_live_20260626.json that v1.2.0
    # mis-classified (SEBI fine -> FILING, ED probe -> FILING, going-concern -> DEAL) or
    # dropped (the data-centre fire -> INFO). The fix is taxonomy-only (additive keywords).

    # (1) SEBI FINE FOR MISCONDUCT must be GOVERNANCE/RED (was FILING because 'sebi' alone
    #     is a routine FILING keyword). Real SUZLON #9 (29 May) and #8 (01 Jun).
    et, sev, _ = classify(
        "SEBI Fines Suzlon Energy for Financial Misconduct",
        "SEBI has imposed penalties totaling ₹28.95 crore on Suzlon Energy and its "
        "executives for misleading financial statements and irregularities in intra-group "
        "transactions from FY14 to FY21.", tax)
    assert (et, sev) == ("GOVERNANCE", "RED"), ("SEBI fine-for-misconduct must be RED", et, sev)

    et, sev, _ = classify(
        "Suzlon Faces SEBI Penalties Amid Leadership Changes",
        "Suzlon Energy shares dropped 6% following a ₹28.6 crore SEBI fine for financial "
        "misconduct. Despite this, the company reported strong Q4 earnings and appointed "
        "Ashok Ramachandran as President.", tax)
    # NOTE: also matches RESULTS ('q4'); GOVERNANCE has higher precedence + RED severity.
    assert (et, sev) == ("GOVERNANCE", "RED"), ("SEBI penalties must stay RED over RESULTS", et, sev)

    # (2) ED INVESTIGATION / searches must be GOVERNANCE/RED (was FILING). Real VEDL #11 (02 Jun).
    et, sev, _ = classify(
        "Vedanta Under ED Investigation Amid Royalty Payment Scrutiny",
        "The Enforcement Directorate conducted searches at Vedanta Ltd's offices regarding "
        "royalty payments to its parent company. The investigation has impacted investor "
        "sentiment, causing stock fluctuations despite recent credit rating upgrades.", tax)
    assert (et, sev) == ("GOVERNANCE", "RED"), ("ED investigation/searches must be RED", et, sev)

    # (3) GOING-CONCERN / substantial doubt must be GOVERNANCE/RED (was DEAL via '$2.7 billion').
    #     Real VEDL #9 (08 Jun).
    et, sev, _ = classify(
        "Vedanta Faces Going-Concern Doubts Ahead of Listing",
        "Auditors have expressed substantial doubt regarding Vedanta Group's CopperTech "
        "Metals' ability to continue as a going concern, impacting its planned NYSE listing "
        "and $2.7 billion expansion.", tax)
    assert (et, sev) == ("GOVERNANCE", "RED"), ("going-concern/substantial-doubt must be RED", et, sev)

    # (4) OPERATIONAL data-centre FIRE must be MATERIAL but NOT RED (§1c OPTION A -> FILING).
    #     Real TATACOMM #0 (24 Jun). This is a disruption, not a governance red flag.
    et, sev, _ = classify(
        "Tata Data Centre Fire Causes Major Disruptions",
        "A significant fire at a Tata Communications data centre in Delhi has led to "
        "extensive damage, affecting cloud services and raising concerns about data "
        "recovery for clients.", tax)
    assert sev == "MATERIAL", ("data-centre fire must be MATERIAL (surfaced)", et, sev)
    assert sev != "RED", ("data-centre fire must NOT be a false RED", et, sev)
    assert et == "FILING", ("§1c option A: fire lives in FILING", et, sev)

    # (5) NEGATED EXONERATION must NOT be a false RED. Real VEDL #10 (04 Jun): 'announced no
    #     penalties after the ED's FEMA search'. 'penalt' is negation-guarded ('no penalties'
    #     suppresses it); bare 'ed search' was DELIBERATELY not added (the negator precedes
    #     'penalties', not 'ed search', so it would fire a false RED). It surfaces as MATERIAL
    #     via the benign 'fema search' FILING keyword — never RED.
    et, sev, _ = classify(
        "Vedanta Reports ED Search Conclusion and Sustainability Efforts",
        "Vedanta announced no penalties after the ED's FEMA search, confirmed the renaming "
        "of its power subsidiary, and highlighted significant carbon emission reductions in "
        "its operations.", tax)
    assert sev != "RED", ("negated ED exoneration must NOT be a false RED", et, sev)
    assert (et, sev) == ("FILING", "MATERIAL"), ("exoneration surfaces as FILING/MATERIAL", et, sev)

    # (6) ADDITIVE-SAFETY REGRESSION GUARD: prove v1.3.0 did NOT weaken any existing mapping.
    #     A routine institutional ownership change stays FILING/MATERIAL (not RED), and a pure
    #     analyst call stays NOISE/INFO. (The v1.2.0 block above asserts these too; repeated
    #     here as the explicit additive-safety guard for this change.)
    et, sev, _ = classify(
        "Reliance FII Stake Rises",
        "FII stake increased to 12% and mutual fund stake up this quarter", tax)
    assert (et, sev) == ("FILING", "MATERIAL") and sev != "RED", \
        ("REGRESSION: routine FII/MF stake must stay FILING/MATERIAL, not RED", et, sev)
    et, sev, _ = classify(
        "Acme Stock In Focus",
        "Bajaj Broking recommends it as a top buy with target price 585", tax)
    assert (et, sev) == ("NOISE", "INFO"), \
        ("REGRESSION: pure analyst top-buy/target must stay NOISE/INFO", et, sev)
    # And the canonical v1.1.0 negation guard still holds (a NON-related-party deal is not RED).
    et, sev, _ = classify(
        "Paras Defence Secures Order from Bharat Electronics",
        "Rs 52.82 crore order for Electro-Optics ... is not a related-party transaction", tax)
    assert sev != "RED" and (et, sev) == ("DEAL", "MATERIAL"), \
        ("REGRESSION: v1.1.0 related-party negation guard must still hold", et, sev)
    print("[PASS] v1.3.0 governance (SEBI-fine/ED-probe/going-concern=GOVERNANCE/RED, "
          "fire=FILING/MATERIAL-not-RED, negated-exoneration not-false-RED, "
          "additive-safety regression guards hold)")

    # ---- v1.2.0 ownership source tag: ingest via --ownership-dump, tagged indmoney:ownership ----
    # DEFERRED-ready stub: a shareholding dump folds in through the SAME idempotent path and
    # its rows carry source="indmoney:ownership" with MATERIAL severity (FILING).
    own_db = tmp / "ownership.sqlite"
    own_dump = {"tickers": {"OWN": {"news": [
        {"title": "OWN Block Deal Executed - 05 Jun, 2026",
         "description": "a block deal saw FII stake increase by 2 percentage points"},
    ]}}}
    own_path = tmp / "ownership_dump.json"
    own_path.write_text(json.dumps(own_dump), encoding="utf-8")
    # Primary is missing on purpose; the ownership flag makes a missing primary degrade-safe.
    rc4 = main(["--db", str(own_db), str(tmp / "no_primary.json"),
                "--ownership-dump", str(own_path)])
    assert rc4 == 0, ("ownership-only run should succeed (missing primary degrades)", rc4)
    ocon = connect(own_db)
    orow = ocon.execute(
        "SELECT source, severity, event_type FROM events WHERE ticker='OWN'").fetchone()
    assert orow is not None, "ownership dump produced no row"
    assert orow["source"] == "indmoney:ownership", ("source tag wrong", orow["source"])
    assert orow["severity"] == "MATERIAL", ("ownership severity wrong", orow["severity"])
    ocon.close()
    print("[PASS] ownership dump tagged indmoney:ownership (MATERIAL, deferred-ready)")

    import shutil
    shutil.rmtree(tmp)

    print("\n" + "=" * 60)
    print("ALL TESTS PASSED")
    print("=" * 60 + "\n")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Phase-1 MVP detector: classify INDmoney news -> SQLite event-index."
    )
    parser.add_argument(
        "dump", nargs="?", default=str(DEFAULT_DUMP),
        help=f"Path to the PRIMARY news dump JSON (default: {DEFAULT_DUMP})",
    )
    parser.add_argument(
        "--extra-dump", action="append", default=None, metavar="PATH",
        help="Ingest an ADDITIONAL dump into the SAME index via the same idempotent "
             "UPSERT (repeatable). Lets an orchestrator drop a FRESH INDmoney news dump "
             "alongside the primary and have 70 fold in the newer events. Degrade-safe: "
             "a missing/unreadable/bad-JSON path is warned to stderr and SKIPPED, never "
             "crashing the run.",
    )
    parser.add_argument(
        "--ownership-dump", action="append", default=None, metavar="PATH",
        help="Ingest an ADDITIONAL shareholding/ownership dump tagged source="
             "'indmoney:ownership' via the SAME idempotent path (repeatable, degrade-safe). "
             "DEFERRED STUB: ownership-DELTA data is NOT available from the current INDmoney "
             "MCP (analyst+news segments only); this is ready for a future shareholding "
             "source (BSE/NSE shareholding filings, screener.in). Taxonomy v1.2.0 already "
             "classifies such signals as FILING/MATERIAL.",
    )
    parser.add_argument("--query", metavar="TICKER",
                        help="Print MATERIAL events (severity != INFO) for a ticker.")
    parser.add_argument("--since", metavar="ISO_DATE",
                        help="Lower bound event_date for --query (e.g. 2026-06-19).")
    parser.add_argument("--show-all", action="store_true",
                        help="Print ALL stored rows (including INFO) and exit.")
    parser.add_argument("--universe", action="store_true",
                        help="Print the sweep universe (FULL dashboard ∪ held) + dump "
                             "coverage and exit. READ-ONLY; never touches the dashboard.")
    parser.add_argument("--db", default=str(DB_FILE),
                        help=f"SQLite path (default: {DB_FILE}).")
    parser.add_argument("--test", action="store_true",
                        help="Run the self-contained unit test (temp db, no network).")
    args = parser.parse_args(argv)

    if args.test:
        test_mode()
        return 0

    # Universe report (read-only; no DB needed). Uses the requested dump path for coverage.
    if args.universe:
        print_universe(Path(args.dump))
        return 0

    con = connect(Path(args.db))
    init_schema(con)

    # Query-only modes (read the existing index; do NOT require a dump).
    if args.query:
        if not args.since:
            print("[error] --query requires --since <ISO_DATE>", file=sys.stderr)
            return 2
        tk = args.query.upper()
        rows = query_material(con, tk, args.since)
        stamp = con.execute(
            "SELECT last_event_checked FROM swept WHERE ticker = ?", (tk,)
        ).fetchone()
        checked = stamp["last_event_checked"] if stamp else "(never swept)"
        print(f"MATERIAL events for {tk} since {args.since} "
              f"({len(rows)} found)  [last_event_checked={checked}]:")
        print(_fmt_rows(rows))
        if not rows:
            # Disambiguate "nothing NEW since X" from "nothing ever recorded".
            total_mat = con.execute(
                "SELECT count(*), min(event_date), max(event_date) FROM events "
                "WHERE ticker = ? AND severity != 'INFO' AND event_date IS NOT NULL",
                (tk,),
            ).fetchone()
            if total_mat[0]:
                print(f"  note: {total_mat[0]} material event(s) ARE on record for {tk} "
                      f"(span {total_mat[1]}..{total_mat[2]}), all OLDER than "
                      f"--since {args.since}. Empty here = 'nothing new since that date', "
                      f"not 'detector blind'.")
            else:
                print(f"  note: no material events on record for {tk} at all.")
        con.close()
        return 0

    if args.show_all:
        rows = all_rows_for(con)
        print(f"ALL stored rows ({len(rows)}):")
        print(_fmt_rows(rows))
        con.close()
        return 0

    # Ingest mode (multi-dump, degrade-safe).
    #
    # Build an ORDERED list of (path, source) dumps: the primary positional dump first,
    # then each --extra-dump (source="indmoney"), then each --ownership-dump
    # (source="indmoney:ownership"). All are folded into the SAME open connection via the
    # SAME idempotent UPSERT, so a fresh dump dropped alongside the primary just adds the
    # newer events (re-ingesting overlapping items = 0 new rows).
    #
    # EXIT-CODE CONTRACT (degrade-safety):
    #   * Plain single-arg invocation (no --extra-dump / --ownership-dump) with a MISSING
    #     primary dump -> return 2 (preserves the original "missing primary dump is an
    #     error" contract; do NOT regress it).
    #   * If ANY --extra-dump / --ownership-dump was requested, a missing primary degrades
    #     to a warning (not exit-2): the run ingests whatever dumps ARE present.
    #   * Guiding principle: "ingest whatever dumps ARE present; only error if the user
    #     asked for ingestion and literally NOTHING was ingestable." So we return 2 ONLY
    #     when nothing was ingested AND no extra/ownership dumps were requested. A headless
    #     run whose only fresh dump is missing simply re-ingests 0 rows = SUCCESS (return 0).
    taxonomy = load_taxonomy()
    extra = list(args.extra_dump or [])
    ownership = list(args.ownership_dump or [])
    has_secondary = bool(extra or ownership)

    # PRIMARY + extra news dumps resolve their row-source from the dump's OWN _meta.source
    # (USE_DUMP_META_SOURCE), so a fetch_news.py dump (_meta.source="nseindia") is tagged
    # "nseindia" while a legacy dump with no _meta.source still falls back to "indmoney".
    # Ownership dumps keep the explicit "indmoney:ownership" tag (a distinct semantic feed).
    dumps: list[tuple[Path, str]] = [(Path(args.dump), USE_DUMP_META_SOURCE)]
    dumps += [(Path(p), USE_DUMP_META_SOURCE) for p in extra]
    dumps += [(Path(p), "indmoney:ownership") for p in ownership]

    print(f"[70_detect] taxonomy v{taxonomy['version']}  "
          f"dumps={len(dumps)} (primary + {len(extra)} extra + {len(ownership)} ownership)")
    summary, ingested = ingest_dumps(con, taxonomy, dumps)

    if ingested == 0 and not has_secondary:
        # Original contract preserved: a plain run with a missing/unreadable primary dump
        # and no secondary dumps is a hard error.
        print(f"[error] dump not found: {args.dump}", file=sys.stderr)
        con.close()
        return 2
    if ingested == 0:
        # Secondary dumps were requested but nothing was ingestable -> degrade-safe success
        # (0 new rows). The per-dump warnings already explain which paths were skipped.
        print("[70_detect] no ingestable dumps this run (all skipped) — 0 new rows.",
              file=sys.stderr)

    print_ingest_report(con, summary)
    con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
