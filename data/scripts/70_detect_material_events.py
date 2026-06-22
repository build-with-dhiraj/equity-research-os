#!/usr/bin/env python3
"""
70_detect_material_events.py — Phase-1 MVP DETECTOR for the News & Results Refresh Loop.

WHAT THIS IS
  The "process" half of fetch != process. INDmoney news is an MCP tool (Claude-side),
  so a pure-python cron cannot call it. The pipeline is split:

    fetch   = a JSON dump of per-ticker news (data/state/news_dump_mvp.json).
              For the MVP the onboarding AGENT produces it via
              mcp__indmoney__get_indian_stocks_details(segments=["news"]).
    process = THIS script. It consumes that dump, parses each item's embedded date,
              classifies it via data/config/event_taxonomy.json (event_type + severity),
              and UPSERTs material/recorded events into a SQLite event-index.

  Phase-5 note: an UNATTENDED scheduled run needs headless-claude or the Tier-0
  scrapers (screener.in / BSE-NSE corporate announcements) to regenerate the dump.
  That is OUT OF SCOPE for this detector stage. This script only reads the dump.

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
    description, first_seen, applied_state DEFAULT 'new'
  )  with  UNIQUE(ticker, event_date, headline)   -> idempotent re-runs (0 new on re-run)
  swept(ticker, last_event_checked)               -> per-ticker "checked up to" stamp
    (the dossier-frontmatter stamp comes in the NEXT stage; here we record it in SQLite)

CLI
  python 70_detect_material_events.py                       # run on default dump
  python 70_detect_material_events.py <path/to/dump.json>   # run on a specific dump
  python 70_detect_material_events.py --query STLTECH --since 2026-06-19
                                                            # print MATERIAL events since a date
  python 70_detect_material_events.py --show-all            # print ALL stored rows (incl INFO)
  python 70_detect_material_events.py --test                # self-contained unit test (temp db)

ENV/VENV (repo pattern, mirrors 44_price_alerts.py)
  Run under the repo venv:  /Users/pw/invest/.venv/bin/python data/scripts/70_detect_material_events.py
  No creds needed here (the MCP fetch is done by the agent, not this script). If a future
  fetch-in-script path needs .env, follow the repo pattern: `set -a && source .env`.

STANDARD LIBRARY ONLY (sqlite3, json, argparse, datetime, re) — no new deps.
"""
from __future__ import annotations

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
REPO_ROOT = SCRIPT_DIR.parent.parent                         # /Users/pw/invest
STATE_DIR = REPO_ROOT / "data" / "state"
CONFIG_DIR = REPO_ROOT / "data" / "config"

DEFAULT_DUMP = STATE_DIR / "news_dump_mvp.json"
DB_FILE = STATE_DIR / "event_index.sqlite"
TAXONOMY_FILE = CONFIG_DIR / "event_taxonomy.json"

SOURCE = "indmoney"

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


def init_schema(con: sqlite3.Connection) -> None:
    con.executescript(
        """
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
            UNIQUE(ticker, event_date, headline)
        );

        CREATE TABLE IF NOT EXISTS swept (
            ticker             TEXT PRIMARY KEY,
            last_event_checked TIMESTAMP NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_events_ticker_date
            ON events(ticker, event_date);
        """
    )
    con.commit()


# ---------------------------------------------------------------------------
# Ingest
# ---------------------------------------------------------------------------
def ingest_dump(con: sqlite3.Connection, dump: dict, taxonomy: dict) -> dict:
    """
    Classify + UPSERT every news item in the dump.
    Returns a summary dict with counts and the per-ticker rows for reporting.
    """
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

            summary["total_items"] += 1
            if severity != "INFO":
                t_material += 1

            if event_date and (max_event_date is None or event_date > max_event_date):
                max_event_date = event_date

            # Idempotent UPSERT: INSERT OR IGNORE on UNIQUE(ticker, event_date, headline).
            cur = con.execute(
                """
                INSERT OR IGNORE INTO events
                    (ticker, event_date, event_type, severity, source, url,
                     headline, description, first_seen, applied_state)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'new')
                """,
                (ticker, event_date, event_type, severity, SOURCE, url,
                 headline, description, now_iso),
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

    # ---- query ----
    mat = query_material(con, "TEST", "2026-06-01")
    assert len(mat) == 1 and mat[0]["event_type"] == "DEAL", mat
    none_since = query_material(con, "TEST", "2026-12-01")
    assert none_since == [], none_since
    print("[PASS] --query material filter")

    con.close()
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
        help=f"Path to the news dump JSON (default: {DEFAULT_DUMP})",
    )
    parser.add_argument("--query", metavar="TICKER",
                        help="Print MATERIAL events (severity != INFO) for a ticker.")
    parser.add_argument("--since", metavar="ISO_DATE",
                        help="Lower bound event_date for --query (e.g. 2026-06-19).")
    parser.add_argument("--show-all", action="store_true",
                        help="Print ALL stored rows (including INFO) and exit.")
    parser.add_argument("--db", default=str(DB_FILE),
                        help=f"SQLite path (default: {DB_FILE}).")
    parser.add_argument("--test", action="store_true",
                        help="Run the self-contained unit test (temp db, no network).")
    args = parser.parse_args(argv)

    if args.test:
        test_mode()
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

    # Ingest mode.
    dump_path = Path(args.dump)
    if not dump_path.exists():
        print(f"[error] dump not found: {dump_path}", file=sys.stderr)
        con.close()
        return 2

    taxonomy = load_taxonomy()
    dump = json.loads(dump_path.read_text())
    print(f"[70_detect] taxonomy v{taxonomy['version']}  dump={dump_path}")
    summary = ingest_dump(con, dump, taxonomy)
    print_ingest_report(con, summary)
    con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
