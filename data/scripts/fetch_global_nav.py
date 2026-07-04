#!/usr/bin/env python3
"""fetch_global_nav.py — degrade-safe NAV/TER/AUM fetcher for the 🌍 Global & Passive Base tab (PW-15).

Loop-parity for the ETF/REIT/InvIT sleeve, which today has ZERO automation: no NAV
refresh, no freshness, no staleness signal (the stock dashboard has the full guarded
machinery). This module fetches per-fund NAV (+NAV-date) from AMFI's public NAVAll feed
and produces a freshness-stamped cache the sanctioned single-column writer
(tools/sheets-bridge/write_col_global.mjs) consumes to stamp the tab's OWN as-of cell.

DEGRADE-SAFE CONTRACT (the whole point):
  - The fetcher NEVER crashes on a dead/absent source and NEVER fabricates a number.
  - If the source is unreachable (offline, timeout, HTTP error) the whole run is marked
    status="degraded", every fund goes status="stale" with nav=None, and the as-of stamp
    says so honestly (mirrors the loop's honest-degraded-status discipline).
  - TER and AUM are NOT in the AMFI feed. They are left null with source_needed pointing
    at the richer INDmoney source, never guessed.

SCOPE CARVE-OUT (PW-15): staleness is surfaced in the tab's OWN as-of cell ONLY. It is NOT
wired into heartbeat_check.py or the digest (85/87) — see the TODO below.

USAGE
  python3 data/scripts/fetch_global_nav.py                 # real fetch → writes the cache JSON
  python3 data/scripts/fetch_global_nav.py --out <path>    # override cache path
  python3 data/scripts/fetch_global_nav.py --self-test     # OFFLINE self-test, no network, asserts

Grading stays the founder's etf-reit-onboarding skill — this does NOT re-grade funds.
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
import datetime as _dt
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

# repo-root-relative (no /Users/... literal — matches the portable pattern in 70/71/80/fetch_news)
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CONFIG_PATH = REPO_ROOT / "data" / "config" / "global_tab.json"
DEFAULT_OUT = REPO_ROOT / "data" / "state" / "global_tab_nav.json"

# TODO(PW-15): heartbeat/digest wiring after the sibling agents land — surface this cache's
# status=="degraded"/stale funds in heartbeat_check.py + the digest (85/87). Deliberately NOT
# done here per the ticket scope carve-out (those files are owned by other agents right now).

_FETCH_TIMEOUT_S = 15


def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat()


def load_config(path: Path = CONFIG_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def parse_navall(text: str) -> dict:
    """Parse AMFI NAVAll.txt → {amfi_code: {"nav": float|None, "nav_date": str, "name": str}}.

    NAVAll is ';'-delimited: Scheme Code;ISIN Payout;ISIN Reinvest;Scheme Name;NAV;Date.
    Header/blank/category lines (no ';') are skipped. A non-numeric NAV ('N.A.') → None.
    """
    out: dict[str, dict] = {}
    for line in text.splitlines():
        if line.count(";") < 5:
            continue  # header, blank, or AMC/category divider line
        parts = line.split(";")
        code, name, nav_raw, date_raw = parts[0].strip(), parts[3].strip(), parts[4].strip(), parts[5].strip()
        if not code.isdigit():
            continue  # column-header row ("Scheme Code;...")
        try:
            nav = float(nav_raw)
        except ValueError:
            nav = None  # 'N.A.' etc. — recorded as unavailable, NOT fabricated
        out[code] = {"nav": nav, "nav_date": date_raw, "name": name}
    return out


def _match_fund(fund: dict, navall: dict) -> dict | None:
    """Resolve a config fund to a NAVAll row by amfi_code, else by scheme-name substring."""
    code = fund.get("amfi_code")
    if code and str(code) in navall:
        return navall[str(code)]
    # name-substring fallback (first two significant words), degrade-safe
    scheme = (fund.get("scheme") or "").lower()
    key = " ".join(w for w in scheme.split() if len(w) > 2)[:24]
    if key:
        for row in navall.values():
            if key[:12] and key[:12] in row["name"].lower():
                return row
    return None


def _staleness(nav_date: str, staleness_days: int) -> str:
    """fresh|stale from a 'dd-Mon-YYYY' NAV date; unknown/unparseable → 'stale' (honest)."""
    for fmt in ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            d = _dt.datetime.strptime(nav_date, fmt).date()
            age = (_dt.date.today() - d).days
            return "fresh" if age <= staleness_days else "stale"
        except (ValueError, TypeError):
            continue
    return "stale"


def build_report(config: dict, navall: dict | None) -> dict:
    """Assemble the freshness-stamped cache. navall=None ⇒ degraded (source unreachable)."""
    staleness_days = int(config.get("staleness_days", 4))
    degraded = navall is None
    funds_out = []
    for fund in config.get("funds", []):
        base = {
            "scheme": fund.get("scheme"),
            "indmoney_code": fund.get("indmoney_code"),
            "amfi_code": fund.get("amfi_code"),
            "tab_row_index": fund.get("tab_row_index"),
            "nav": None,
            "nav_date": None,
            "ter_pct": None,
            "aum_cr": None,
            # TER/AUM are NOT in AMFI — never fabricated; flagged for the richer source
            "ter_aum_source_needed": "indmoney:get_mf_funds_details",
            "status": "stale",
        }
        if not degraded:
            row = _match_fund(fund, navall)
            if row and row["nav"] is not None:
                base["nav"] = row["nav"]
                base["nav_date"] = row["nav_date"]
                base["status"] = _staleness(row["nav_date"], staleness_days)
        funds_out.append(base)

    status = "degraded" if degraded else "ok"
    fresh_n = sum(1 for f in funds_out if f["status"] == "fresh")
    if degraded:
        as_of = f"NAV unavailable · source unreachable · fetched {_now_iso()} · DEGRADED"
    else:
        as_of = f"NAV fresh for {fresh_n}/{len(funds_out)} funds · fetched {_now_iso()} · {status.upper()}"
    return {
        "generated_at": _now_iso(),
        "status": status,
        "source": config.get("nav_source", {}).get("amfi_navall_url"),
        "staleness_days": staleness_days,
        "as_of_stamp": as_of,
        "funds": funds_out,
    }


def fetch_navall(url: str) -> str | None:
    """Fetch NAVAll text; return None on ANY failure (degrade-safe, never raises)."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "invest-global-nav/1.0"})
        with urllib.request.urlopen(req, timeout=_FETCH_TIMEOUT_S) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        print(f"[fetch_global_nav] source unreachable ({type(e).__name__}: {e}) — DEGRADED", file=sys.stderr)
        return None


def run(out_path: Path) -> int:
    config = load_config()
    text = fetch_navall(config.get("nav_source", {}).get("amfi_navall_url", ""))
    navall = parse_navall(text) if text is not None else None
    report = build_report(config, navall)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"[fetch_global_nav] status={report['status']} → {out_path}")
    print(f"[fetch_global_nav] {report['as_of_stamp']}")
    return 0  # degrade-safe: a degraded run is still a successful, honest run


def _self_test() -> int:
    """OFFLINE self-test — no network. Proves parse, match, degrade-safety, no fabrication."""
    cfg = {
        "staleness_days": 4,
        "nav_source": {"amfi_navall_url": "http://unused.invalid"},
        "funds": [
            {"scheme": "Axis Greater China Equity Fund", "indmoney_code": "1006301", "amfi_code": "120500", "tab_row_index": 4},
            {"scheme": "Missing Fund Not In Feed", "indmoney_code": "9999", "amfi_code": "999999", "tab_row_index": 5},
        ],
    }
    today = _dt.date.today().strftime("%d-%b-%Y")
    fixture = (
        "Open Ended Schemes ( Equity )\n"
        "Scheme Code;ISIN Div Payout;ISIN Div Reinvest;Scheme Name;Net Asset Value;Date\n"
        f"120500;INF000000001;INF000000002;Axis Greater China Equity Fund;42.5;{today}\n"
        "120600;INF000000003;INF000000004;Some Other Fund;N.A.;01-Jan-2020\n"
    )

    navall = parse_navall(fixture)
    assert navall["120500"]["nav"] == 42.5, "known code NAV must parse"
    assert navall["120600"]["nav"] is None, "'N.A.' must be None, never fabricated"

    ok = build_report(cfg, navall)
    assert ok["status"] == "ok"
    f0, f1 = ok["funds"]
    assert f0["nav"] == 42.5 and f0["status"] == "fresh", "matched+today ⇒ fresh"
    assert f1["nav"] is None and f1["status"] == "stale", "unmatched ⇒ stale, no fabricated NAV"
    assert all(f["ter_pct"] is None and f["aum_cr"] is None for f in ok["funds"]), "TER/AUM never invented from AMFI"

    degraded = build_report(cfg, None)  # source unreachable
    assert degraded["status"] == "degraded", "None navall ⇒ degraded"
    assert all(f["nav"] is None and f["status"] == "stale" for f in degraded["funds"]), "degraded ⇒ all stale, no data"
    assert "DEGRADED" in degraded["as_of_stamp"], "as-of stamp must say DEGRADED honestly"

    # fetch of a bogus URL must return None (never raise) — degrade-safety of the fetch itself
    assert fetch_navall("http://127.0.0.1:0/nope") is None, "unreachable fetch must degrade to None, not raise"

    assert _staleness("01-Jan-2000", 4) == "stale" and _staleness("garbage", 4) == "stale"
    print("[fetch_global_nav] SELF-TEST PASS — parse, match, degrade-safe, no fabrication, honest stamp")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Degrade-safe NAV/TER/AUM fetcher for the 🌍 Global tab (PW-15).")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="cache output path")
    ap.add_argument("--self-test", action="store_true", help="offline self-test, no network")
    args = ap.parse_args()
    if args.self_test:
        return _self_test()
    return run(args.out)


if __name__ == "__main__":
    raise SystemExit(main())
