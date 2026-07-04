#!/usr/bin/env python3
"""
44_price_alerts.py — Daily IRR-beater BUY-ZONE price alert checker.

READ PATH: yfinance (live NSE prices) + a config block seeded from the Action
Dashboard.  The Google Sheets MCP is not callable from a plain Python script;
refresh BUY_BELOW_CONFIG from the live dashboard periodically (column E).

SHEET (READ-ONLY, never written):
  fileId  1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY
  Tab     🎯 Action Dashboard, range A3:P200
  Col map A=rank B=ticker C=company D=verdict E=buy_below G=live I=status

SCHEDULE:  ~/Library/LaunchAgents/com.invest.price-alerts.plist (daily 16:00 IST)
  Load:    launchctl load -w ~/Library/LaunchAgents/com.invest.price-alerts.plist
  Unload:  launchctl unload ~/Library/LaunchAgents/com.invest.price-alerts.plist
  Run now: launchctl start com.invest.price-alerts

STATE:
  data/state/price_alert_state.json  — last-known BUY-ZONE set (dedupe)
  data/state/price_alerts.log        — timestamped crossing log
  data/state/price_alerts.cron.log   — stdout/stderr captured by launchd

USAGE:
  python 44_price_alerts.py           # live run (yfinance + notify)
  python 44_price_alerts.py --test    # mock run (no network, assert logic)
  python 44_price_alerts.py --reset   # wipe state (force re-notify everything)
"""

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
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
STATE_FILE = STATE_DIR / "price_alert_state.json"
LOG_FILE = STATE_DIR / "price_alerts.log"

# ---------------------------------------------------------------------------
# Config block — seed from Action Dashboard col E (Buy below ₹)
# IRR-beaters + FOREVER-in-waiting on the dashboard.
# Ticker format: NSE symbol + ".NS" for yfinance.
# REFRESH THIS from the live sheet whenever buy-belows are updated.
#
# Dashboard as of 2026-06-16:
#   PFC ₹362, RECLTD ₹300, NEWGEN ₹400, AZAD ₹1500, AARTIDRUGS ₹300,
#   MEDIASSIST ₹250, HINDUNILVR ₹1488, TITAN ₹1590, NESTLEIND ₹402
# ---------------------------------------------------------------------------
WATCH_CONFIG = [
    # (display_ticker, yfinance_symbol, buy_below_inr, company_short)
    ("PFC",        "PFC.NS",        362,  "Power Finance Corp"),
    ("RECLTD",     "RECLTD.NS",     300,  "REC Ltd"),
    ("NEWGEN",     "NEWGEN.NS",     400,  "Newgen Software"),
    ("AZAD",       "AZAD.NS",      1500,  "Azad Engineering"),
    ("AARTIDRUGS", "AARTIDRUGS.NS", 300,  "Aarti Drugs"),
    ("MEDIASSIST", "MEDIASSIST.NS", 250,  "Medi Assist"),
    ("HINDUNILVR", "HINDUNILVR.NS",1488,  "Hindustan Unilever"),
    ("TITAN",      "TITAN.NS",     1590,  "Titan Company"),
    ("NESTLEIND",  "NESTLEIND.NS",  402,  "Nestle India"),
]

# Set of tickers flagged as IRR-beaters / FOREVER-in-waiting (for special tagging)
IRR_BEATERS = {w[0] for w in WATCH_CONFIG}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def strip_price(val: str) -> float | None:
    """Strip ₹ and commas, return float or None if non-numeric."""
    if not val or not val.strip():
        return None
    cleaned = re.sub(r"[₹,\s]", "", val.strip())
    try:
        return float(cleaned)
    except ValueError:
        return None


def ts() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def log(msg: str) -> None:
    line = f"{ts()} | {msg}"
    print(line, flush=True)
    with open(LOG_FILE, "a") as f:
        f.write(line + "\n")


def load_state() -> set:
    """Return the set of tickers that were in BUY-ZONE at last run."""
    if STATE_FILE.exists():
        try:
            data = json.loads(STATE_FILE.read_text())
            return set(data.get("buy_zone", []))
        except Exception:
            return set()
    return set()


def save_state(buy_zone_tickers: set) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps({
        "updated": ts(),
        "buy_zone": sorted(buy_zone_tickers),
    }, indent=2))


def mac_notify(title: str, body: str) -> None:
    """Fire a macOS notification via osascript (best-effort)."""
    script = f'display notification "{body}" with title "{title}"'
    try:
        subprocess.run(
            ["osascript", "-e", script],
            capture_output=True, timeout=5,
        )
    except Exception as e:
        print(f"[notify] osascript failed: {e}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Price fetch — yfinance
# ---------------------------------------------------------------------------

def fetch_live_prices(symbols: list[str]) -> dict[str, float | None]:
    """Return {symbol: price_inr} using yfinance. None on fetch failure."""
    try:
        import yfinance as yf
    except ImportError:
        print("[error] yfinance not installed — run: pip install yfinance", file=sys.stderr)
        return {}

    result: dict[str, float | None] = {}
    for sym in symbols:
        try:
            ticker = yf.Ticker(sym)
            hist = ticker.history(period="1d")
            if hist.empty:
                result[sym] = None
            else:
                result[sym] = float(hist["Close"].iloc[-1])
        except Exception as e:
            print(f"[warn] yfinance fetch failed for {sym}: {e}", file=sys.stderr)
            result[sym] = None
    return result


# ---------------------------------------------------------------------------
# Core logic
# ---------------------------------------------------------------------------

def evaluate_crossings(rows: list[dict]) -> list[dict]:
    """
    Given rows with keys: ticker, company, buy_below, live_price, status
    Return list of crossing rows (BUY-ZONE condition met).

    A crossing is:
      - status contains "BUY-ZONE" (🟢), OR
      - live_price is numeric AND live_price <= buy_below (for any non-FOREVER row)

    FOREVER rows are only crossing if explicitly in BUY-ZONE status.
    """
    crossings = []
    for r in rows:
        status = r.get("status", "")
        live = r.get("live_price")
        below = r.get("buy_below")
        verdict = r.get("verdict", "")

        is_buy_zone_status = "BUY-ZONE" in status or "🟢" in status
        is_price_below = (
            live is not None
            and below is not None
            and live <= below
            and verdict != "FOREVER"   # FOREVER = wait for explicit BUY-ZONE
        )

        if is_buy_zone_status or is_price_below:
            crossings.append(r)

    return crossings


def run_alert_cycle(rows: list[dict], *, dry_run: bool = False) -> dict:
    """
    Evaluate crossings, dedupe against saved state, notify for NEW ones.
    Returns result dict for test assertions.
    """
    prev_zone = load_state()
    crossings = evaluate_crossings(rows)
    current_zone = {r["ticker"] for r in crossings}
    new_crossings = [r for r in crossings if r["ticker"] not in prev_zone]

    # Build log line
    if current_zone:
        def _crossing_label(r: dict) -> str:
            live = r.get("live_price")
            below = r.get("buy_below")
            if live and below and live <= below:
                return f"{r['ticker']} ₹{live:.0f}<{below:.0f}"
            elif "BUY-ZONE" in r.get("status", "") or "🟢" in r.get("status", ""):
                return f"{r['ticker']} (status=BUY-ZONE)"
            return r["ticker"]

        crossing_str = ", ".join(_crossing_label(r) for r in crossings)
        irr_new = [r["ticker"] for r in new_crossings if r["ticker"] in IRR_BEATERS]

        if not dry_run:
            log(f"BUY-ZONE ({len(current_zone)} stocks): {crossing_str}")
            if new_crossings:
                new_str = ", ".join(
                    f"{r['ticker']} ₹{r['live_price']}"
                    if r.get("live_price") else r["ticker"]
                    for r in new_crossings
                )
                notify_body = f"NEW: {new_str}"
                if irr_new:
                    notify_body += f" ⭐ IRR-BEATER: {', '.join(irr_new)}"
                mac_notify("Investing: BUY-ZONE", notify_body)
                log(f"NOTIFY sent: {notify_body}")
            else:
                log("no new crossings (all already in BUY-ZONE state)")
    else:
        if not dry_run:
            log("none")

    # Persist new state
    if not dry_run:
        save_state(current_zone)

    return {
        "current_zone": current_zone,
        "new_crossings": [r["ticker"] for r in new_crossings],
        "prev_zone": prev_zone,
        "all_crossings": [r["ticker"] for r in crossings],
    }


# ---------------------------------------------------------------------------
# Live run
# ---------------------------------------------------------------------------

def live_run() -> None:
    print(f"[44_price_alerts] {ts()} starting live run")
    STATE_DIR.mkdir(parents=True, exist_ok=True)

    symbols = [w[1] for w in WATCH_CONFIG]
    prices = fetch_live_prices(symbols)

    rows = []
    for (ticker, symbol, buy_below, company) in WATCH_CONFIG:
        live = prices.get(symbol)
        # Status is inferred from price since we can't read the sheet directly.
        # A live sheet read via MCP (at alert-design time) shows no stock is
        # currently in BUY-ZONE; status col I encodes 🟢 BUY-ZONE when price
        # drops below. We replicate that logic here from price alone.
        status = "🟢 BUY-ZONE" if (live is not None and live <= buy_below) else "⏳ WAIT"
        rows.append({
            "ticker": ticker,
            "company": company,
            "buy_below": buy_below,
            "live_price": round(live, 2) if live else None,
            "status": status,
            "verdict": "WATCH",  # all 9 watch names are WATCH on the dashboard
        })
        price_str = f"₹{live:.0f}" if live else "N/A"
        print(f"  {ticker:12s} live={price_str:10s} buy_below=₹{buy_below}")

    run_alert_cycle(rows)


# ---------------------------------------------------------------------------
# --test mode (mock, no network)
# ---------------------------------------------------------------------------

def test_mode() -> None:
    """
    Inject two mock rows:
      - TESTLOW:  live=290 < buy_below=300  → CROSSING
      - TESTHIGH: live=450 > buy_below=300  → silent

    Run twice to assert DEDUPE (second run → no new notification).
    """
    import tempfile, shutil

    print("\n" + "=" * 60)
    print("44_price_alerts.py  --test mode")
    print("=" * 60)

    # Patch state/log paths to a temp dir so we don't pollute real state
    tmp = Path(tempfile.mkdtemp(prefix="price_alert_test_"))
    global STATE_FILE, LOG_FILE
    real_state = STATE_FILE
    real_log = LOG_FILE
    STATE_FILE = tmp / "price_alert_state.json"
    LOG_FILE = tmp / "price_alerts.log"

    mock_rows = [
        {
            "ticker": "TESTLOW",
            "company": "Test Co Below",
            "buy_below": 300.0,
            "live_price": 290.0,   # BELOW buy-below → CROSSING
            "status": "⏳ WAIT",   # status alone doesn't trigger; price does
            "verdict": "WATCH",
        },
        {
            "ticker": "TESTHIGH",
            "company": "Test Co Above",
            "buy_below": 300.0,
            "live_price": 450.0,   # ABOVE buy-below → silent
            "status": "⏳ WAIT",
            "verdict": "WATCH",
        },
    ]

    # ---- RUN 1 -------------------------------------------------------
    print("\n--- Run 1 (empty state → TESTLOW should be NEW crossing) ---")
    r1 = run_alert_cycle(mock_rows, dry_run=False)
    print(f"  current_zone  : {r1['current_zone']}")
    print(f"  new_crossings : {r1['new_crossings']}")
    print(f"  all_crossings : {r1['all_crossings']}")

    assert "TESTLOW" in r1["all_crossings"], "FAIL: TESTLOW not in crossings"
    assert "TESTHIGH" not in r1["all_crossings"], "FAIL: TESTHIGH should be silent"
    assert "TESTLOW" in r1["new_crossings"], "FAIL: TESTLOW should be NEW on run 1"
    print("  [PASS] Run 1: TESTLOW crossing detected; TESTHIGH silent")

    # ---- RUN 2 (same state file) -------------------------------------
    print("\n--- Run 2 (state persisted → TESTLOW should NOT be new) ---")
    r2 = run_alert_cycle(mock_rows, dry_run=False)
    print(f"  current_zone  : {r2['current_zone']}")
    print(f"  new_crossings : {r2['new_crossings']}")

    assert "TESTLOW" in r2["all_crossings"], "FAIL: TESTLOW should still be crossing"
    assert "TESTLOW" not in r2["new_crossings"], "FAIL: TESTLOW should be DEDUPED on run 2"
    assert "TESTHIGH" not in r2["all_crossings"], "FAIL: TESTHIGH should remain silent"
    print("  [PASS] Run 2: TESTLOW deduped (already in BUY-ZONE state); no new notification")

    # ---- BUY-ZONE STATUS flag test -----------------------------------
    print("\n--- Run 3 (status=BUY-ZONE flag triggers even above price) ---")
    # Wipe state so TESTHIGH_ZONE is fresh
    STATE_FILE.write_text('{"buy_zone": []}')
    status_rows = [
        {
            "ticker": "TESTHIGH_ZONE",
            "company": "Test Co Status Trigger",
            "buy_below": 300.0,
            "live_price": 450.0,   # price is ABOVE buy-below
            "status": "🟢 BUY-ZONE",  # but status explicitly flags BUY-ZONE
            "verdict": "WATCH",
        },
    ]
    r3 = run_alert_cycle(status_rows, dry_run=False)
    assert "TESTHIGH_ZONE" in r3["all_crossings"], "FAIL: BUY-ZONE status should trigger"
    assert "TESTHIGH_ZONE" in r3["new_crossings"], "FAIL: should be new"
    print("  [PASS] Run 3: BUY-ZONE status flag triggers crossing regardless of price")

    # Cleanup
    shutil.rmtree(tmp)
    STATE_FILE = real_state
    LOG_FILE = real_log

    print("\n" + "=" * 60)
    print("ALL TESTS PASSED")
    print("=" * 60 + "\n")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Daily IRR-beater BUY-ZONE price alert")
    parser.add_argument("--test",  action="store_true", help="Mock test (no network)")
    parser.add_argument("--reset", action="store_true", help="Wipe state (force re-notify)")
    args = parser.parse_args()

    if args.test:
        test_mode()
        sys.exit(0)

    if args.reset:
        if STATE_FILE.exists():
            STATE_FILE.unlink()
            print(f"[reset] Deleted {STATE_FILE}")
        else:
            print("[reset] No state file found")
        sys.exit(0)

    live_run()
