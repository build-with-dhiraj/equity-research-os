#!/usr/bin/env python3
"""discover_candidates.py — market-wide new-name candidate discovery (PW-14).

WHAT THIS IS
  Blind spot fix: fetch_news.fetch_universe() only hits NSE per-symbol for KNOWN tickers.
  This script runs a MARKET-WIDE pass (NSE corporate-announcements index, no symbol filter),
  classifies each row via 70.classify() on the subject only, keeps MATERIAL/RED, subtracts
  held_universe.sweep_tickers(), applies a quality bar, dedups, and appends survivors to
  data/state/candidate_queue.jsonl with the dated cited filing.

  Human-gated: NEVER auto-onboards (act-rarely doctrine). Surfaces read-only in DIGEST.md via
  87_build_digest.py as "New-name signals (not yet onboarded)".

QUALITY BAR (surface only when):
  * A repeated material event (2+ MATERIAL/RED filings for the same symbol in the tracking window), OR
  * A DEAL whose cited text carries an order/deal size >= DEAL_SIZE_THRESHOLD_CR crore, OR
  * Any RED-severity governance filing (credit-integrity / probe class — always surfaces).

CLI
  discover_candidates.py                  # live market-wide pass + append queue
  discover_candidates.py --since-hours 48
  discover_candidates.py --test           # offline fixture self-test (no network)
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
import http.cookiejar
import importlib.util
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent

NSE_HOME = "https://www.nseindia.com/"
NSE_MARKET_API = "https://www.nseindia.com/api/corporate-announcements?index=equities"
NSE_ANN_REFERER = "https://www.nseindia.com/companies-listing/corporate-filings-announcements"
_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

CANDIDATE_QUEUE = STATE_DIR / "candidate_queue.jsonl"
MATERIAL_COUNTS = STATE_DIR / "candidate_material_counts.json"

# Order/deal size threshold (crore). Parsed ONLY from text literally present in the filing subject/body.
DEAL_SIZE_THRESHOLD_CR = 100.0

sys.path.insert(0, str(SCRIPT_DIR))
from held_universe import sweep_tickers  # noqa: E402

# Reuse fetch_news source-shaping + windowing (single classification authority stays in 70).
_fn_spec = importlib.util.spec_from_file_location("_fetch_news", SCRIPT_DIR / "fetch_news.py")
_fetch_news = importlib.util.module_from_spec(_fn_spec)
_fn_spec.loader.exec_module(_fetch_news)

_m70_spec = importlib.util.spec_from_file_location("_m70", SCRIPT_DIR / "70_detect_material_events.py")
_m70 = importlib.util.module_from_spec(_m70_spec)
_m70_spec.loader.exec_module(_m70)

_DEAL_SIZE_RE = re.compile(
    r"(?:rs\.?|inr)\s*([\d,]+(?:\.\d+)?)\s*(?:crore|cr\.?|crs\.?)\b",
    re.I,
)


def extract_deal_size_crore(text: str) -> float | None:
    """Return a deal size in crore if (and only if) the text literally states one."""
    m = _DEAL_SIZE_RE.search(text or "")
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def _build_primed_opener(*, timeout: int = 15) -> urllib.request.OpenerDirector:
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    req = urllib.request.Request(NSE_HOME, headers={"User-Agent": _UA})
    try:
        with opener.open(req, timeout=timeout):
            pass
    except Exception:  # noqa: BLE001
        pass
    return opener


def fetch_market_announcements(*, opener: urllib.request.OpenerDirector | None = None,
                               timeout: int = 30) -> tuple[list | None, str]:
    """GET the market-wide NSE corporate-announcements feed (no symbol filter)."""
    if opener is None:
        opener = _build_primed_opener()
    req = urllib.request.Request(NSE_MARKET_API, headers={
        "User-Agent": _UA,
        "Referer": NSE_ANN_REFERER,
        "Accept": "application/json, text/plain, */*",
    })
    try:
        with opener.open(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return None, f"http_{e.code}"
    except urllib.error.URLError as e:
        return None, f"urlerror:{getattr(e, 'reason', e)}"
    except (TimeoutError, OSError) as e:
        return None, f"neterror:{type(e).__name__}"
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return None, "non_json"
    if isinstance(data, list):
        return data, "ok"
    if isinstance(data, dict) and isinstance(data.get("data"), list):
        return data["data"], "ok"
    return None, "unexpected_shape"


def load_material_counts(path: Path = MATERIAL_COUNTS) -> dict[str, int]:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return {str(k).upper(): int(v) for k, v in (raw or {}).items()}
    except Exception:  # noqa: BLE001
        return {}


def save_material_counts(counts: dict[str, int], path: Path = MATERIAL_COUNTS) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(counts, indent=2, sort_keys=True), encoding="utf-8")


def load_queue_urls(path: Path = CANDIDATE_QUEUE) -> set[str]:
    urls: set[str] = set()
    if not path.exists():
        return urls
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
            u = row.get("url")
            if u:
                urls.add(str(u))
        except json.JSONDecodeError:
            continue
    return urls


def classify_row(row: dict, *, classify_fn, taxonomy) -> tuple[str, str] | None:
    """Return (event_type, severity) for a market row, or None if immaterial/noise."""
    subject = _fetch_news._clean_subject(row.get("desc") or "")
    if not subject:
        return None
    canonical = _fetch_news.canonicalize_subject(subject)
    if _fetch_news.is_noise_subject(canonical):
        return None
    verdict = _fetch_news.classify_subject(canonical, subject, classify_fn, taxonomy)
    if verdict is None:
        return None
    event_type, severity = verdict
    if severity not in ("MATERIAL", "RED"):
        return None
    return event_type, severity


def passes_quality_bar(*, symbol: str, event_type: str, severity: str, subject: str,
                       body: str, material_counts: dict[str, int]) -> tuple[bool, str]:
    """Quality gate: repeated material OR big DEAL OR RED."""
    sym = symbol.upper()
    if severity == "RED":
        return True, "red-severity"
    if event_type == "DEAL":
        size = extract_deal_size_crore(f"{subject} {body}")
        if size is not None and size >= DEAL_SIZE_THRESHOLD_CR:
            return True, f"deal>={DEAL_SIZE_THRESHOLD_CR}Cr(size={size})"
    if material_counts.get(sym, 0) >= 1:
        return True, "repeated-material"
    return False, "below-quality-bar"


def process_market_rows(rows: list[dict], *, since_hours: int, now: datetime,
                        held: set[str], material_counts: dict[str, int],
                        known_urls: set[str], classify_fn, taxonomy) -> tuple[list[dict], dict[str, int]]:
    """Filter market rows into candidate queue entries; return (new_entries, updated_counts)."""
    cutoff = now - timedelta(hours=since_hours)
    future_cutoff = now + timedelta(hours=24)
    new_entries: list[dict] = []
    counts = dict(material_counts)

    for row in rows:
        if not isinstance(row, dict):
            continue
        symbol = (row.get("symbol") or "").strip().upper()
        if not symbol or symbol in held:
            continue
        an_dt = (row.get("an_dt") or "").strip()
        dt = _fetch_news.parse_an_dt(an_dt)
        if dt is None or dt < cutoff or dt > future_cutoff:
            continue
        attach = (row.get("attchmntFile") or "").strip()
        if not attach or attach in known_urls:
            continue
        subject = _fetch_news._clean_subject(row.get("desc") or "")
        body = (row.get("attchmntText") or "").strip()
        verdict = classify_row(row, classify_fn=classify_fn, taxonomy=taxonomy)
        if verdict is None:
            continue
        event_type, severity = verdict
        counts[symbol] = counts.get(symbol, 0) + 1
        ok, reason = passes_quality_bar(
            symbol=symbol, event_type=event_type, severity=severity,
            subject=subject, body=body, material_counts=material_counts)
        if not ok:
            continue
        title = f"{subject} {_fetch_news._title_date_suffix(dt)}"
        new_entries.append({
            "symbol": symbol,
            "ticker": symbol,
            "event_type": event_type,
            "severity": severity,
            "title": title,
            "url": attach,
            "sm_name": (row.get("sm_name") or "").strip(),
            "discovered_at": now.astimezone().isoformat(timespec="seconds"),
            "quality_reason": reason,
            "deal_size_cr": extract_deal_size_crore(f"{subject} {body}"),
        })
        known_urls.add(attach)
    return new_entries, counts


def append_queue(entries: list[dict], path: Path = CANDIDATE_QUEUE) -> int:
    if not entries:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        for e in entries:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    return len(entries)


def load_recent_candidates(*, lookback_days: int = 14,
                           path: Path = CANDIDATE_QUEUE) -> list[dict]:
    """Read queue entries from the last N days (for DIGEST surfacing)."""
    if not path.exists():
        return []
    cutoff = datetime.now() - timedelta(days=lookback_days)
    out: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        ts = row.get("discovered_at") or ""
        try:
            dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.astimezone()
        except (ValueError, TypeError):
            dt = cutoff
        if dt >= cutoff.astimezone(dt.tzinfo) if dt.tzinfo else dt >= cutoff:
            out.append(row)
    # newest first; one line per symbol (most recent filing)
    seen: set[str] = set()
    deduped: list[dict] = []
    for row in sorted(out, key=lambda r: r.get("discovered_at", ""), reverse=True):
        sym = (row.get("symbol") or "").upper()
        if sym and sym not in seen:
            seen.add(sym)
            deduped.append(row)
    return deduped


def run_discovery(*, since_hours: int = 48, now: datetime | None = None,
                  fetch_fn=None, held: set[str] | None = None) -> dict:
    if now is None:
        now = datetime.now()
    classify_fn, taxonomy = _fetch_news._load_classifier()
    if held is None:
        held = {t.upper() for t in sweep_tickers()}
    material_counts = load_material_counts()
    known_urls = load_queue_urls()
    if fetch_fn is None:
        opener = _build_primed_opener()
        rows, note = fetch_market_announcements(opener=opener)
    else:
        rows, note = fetch_fn()
    if rows is None:
        return {"appended": 0, "error": note, "scanned": 0}
    entries, counts = process_market_rows(
        rows, since_hours=since_hours, now=now, held=held,
        material_counts=material_counts, known_urls=known_urls,
        classify_fn=classify_fn, taxonomy=taxonomy)
    save_material_counts(counts)
    appended = append_queue(entries)
    return {
        "appended": appended,
        "scanned": len(rows),
        "held_universe_size": len(held),
        "material_counts_updated": len(counts),
        "entries": entries,
    }


def _test() -> int:
    passed = failed = 0
    classify_fn, taxonomy = _fetch_news._load_classifier()
    now = datetime(2026, 7, 5, 12, 0, 0)
    held = {"BEL", "CAMS"}

    def check(label: str, cond: bool) -> None:
        nonlocal passed, failed
        if cond:
            passed += 1
            print(f"PASS  {label}")
        else:
            failed += 1
            print(f"FAIL  {label}")

    def row(symbol, desc, body, hours_ago=2, url=None):
        dt = now - timedelta(hours=hours_ago)
        return {
            "symbol": symbol,
            "desc": desc,
            "attchmntText": body,
            "an_dt": _fetch_news._an(dt),
            "attchmntFile": url or f"https://nsearchives.nseindia.com/corporate/{symbol}_{hours_ago}.pdf",
            "sm_name": f"{symbol} Ltd",
        }

    # Noise-only filing for a new name -> dropped
    noise_rows = [row("NEWNOISE", "Trading Window", "Window closed.", url="https://n/u1.pdf")]
    e1, c1 = process_market_rows(
        noise_rows, since_hours=48, now=now, held=held, material_counts={},
        known_urls=set(), classify_fn=classify_fn, taxonomy=taxonomy)
    check("noise filing for new name -> 0 queue entries", len(e1) == 0)

    # Universe name -> dropped even if material
    uni_rows = [row("BEL", "Outcome of Board Meeting", "Results approved.", url="https://n/u2.pdf")]
    e2, _ = process_market_rows(
        uni_rows, since_hours=48, now=now, held=held, material_counts={},
        known_urls=set(), classify_fn=classify_fn, taxonomy=taxonomy)
    check("held-universe name BEL -> dropped", len(e2) == 0)

    # Big DEAL first filing -> surfaces
    deal_rows = [row("NEWDEAL", "Awarding of order(s)/contract(s)",
                     "Company secured orders worth Rs 1,081 crore.", url="https://n/u3.pdf")]
    e3, c3 = process_market_rows(
        deal_rows, since_hours=48, now=now, held=held, material_counts={},
        known_urls=set(), classify_fn=classify_fn, taxonomy=taxonomy)
    check("NEWDEAL big order (1081 Cr) -> 1 queue entry", len(e3) == 1)
    check("big deal quality reason mentions deal threshold",
          e3 and "deal>=" in e3[0].get("quality_reason", ""))

    # Repeated material (2nd filing) -> surfaces without big deal
    counts_after_first = {"NEWREP": 1}
    rep_rows = [row("NEWREP", "Outcome of Board Meeting", "Q1 results.", url="https://n/u4.pdf")]
    e4, _ = process_market_rows(
        rep_rows, since_hours=48, now=now, held=held, material_counts=counts_after_first,
        known_urls=set(), classify_fn=classify_fn, taxonomy=taxonomy)
    check("NEWREP 2nd material filing -> 1 queue entry", len(e4) == 1)
    check("repeated-material reason", e4 and e4[0].get("quality_reason") == "repeated-material")

    # Single immaterial RESULTS without repeat or big deal -> still dropped if first count not enough
    # First OBM for NEWONCE increments count but doesn't queue
    once_rows = [row("NEWONCE", "Outcome of Board Meeting", "Results.", url="https://n/u5.pdf")]
    e5, c5 = process_market_rows(
        once_rows, since_hours=48, now=now, held=held, material_counts={},
        known_urls=set(), classify_fn=classify_fn, taxonomy=taxonomy)
    check("first OBM alone (no big deal) -> 0 queue entries", len(e5) == 0)
    check("first OBM increments material count", c5.get("NEWONCE") == 1)

    check("deal size parser reads crore from text",
          extract_deal_size_crore("orders worth Rs 1,081 crore") == 1081.0)

    print()
    if failed:
        print(f"{failed} FAILED, {passed} passed")
        return 1
    print(f"ALL TESTS PASSED ({passed} assertions)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Market-wide new-name candidate discovery (human-gated).")
    ap.add_argument("--since-hours", type=int, default=48)
    ap.add_argument("--test", action="store_true")
    args = ap.parse_args(argv)
    if args.test:
        return _test()
    summary = run_discovery(since_hours=args.since_hours)
    if summary.get("error"):
        print(f"[discover] FAILED: {summary['error']}", file=sys.stderr)
        return 2
    print(f"[discover] scanned={summary['scanned']} appended={summary['appended']} "
          f"held={summary['held_universe_size']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
