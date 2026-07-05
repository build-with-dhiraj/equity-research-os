#!/usr/bin/env python3
"""heartbeat_check.py — a SEPARATE watchdog that detects a MISSED or WEDGED daily loop.

This is the safety net for the June-outage gap: the daily news-refresh loop (73)
can silently stop firing (closed laptop, scheduler wedge, stale input) and nobody
would notice, because the loop itself only reports when it runs. This watchdog runs
on its OWN schedule (twice daily via a separate LaunchAgent) and alerts if the loop
looks missed, wedged, or fed stale input.

It reads these state files (all under data/state/, plus one manifest under data/manifests/):
  - news_refresh.last_success  — ISO ts, written by 73 ONLY on a clean+fresh run.
  - DEGRADED                   — flag file (reason + ts) written by 72 on stale input.
  - news_dump_auto.json        — _meta.fetched_at ISO, the headless news input.
  - dashboard_universe.json    — generated_at ISO, the sweep-universe manifest (data/manifests/).
                                 FROZEN if build_sweep_universe.py can't resolve node (PW-19).
  - news_refresh.last_status   — the last cycle's rollup status; "degraded" == a sanctioned
                                 sheet-write stage failed (73 also writes news_refresh.sheet_write_fail).
  - news_refresh.dashboard_drift — marker (reason + ts) written by 73's stage 6d when the read-only
                                 whole-board audit (81) finds GATING drift (classes 1/2/5). PW-6.

Alert reasons (any one fires an alert):
  (a) last_success MISSING or older than max_age  -> "loop missed/wedged ..."
  (b) DEGRADED present                            -> "last run stale-input: ..."
  (c) news_dump_auto.json missing or _meta.fetched_at older than max_age -> "input dump stale"
  (d) dashboard_universe.json missing or generated_at older than max_age -> "universe-stale ..."
  (e) last_status == "degraded" (sanctioned sheet-write failed last cycle) -> "sheet-write-failed ..."
  (f) news_refresh.dashboard_drift present (81 found gating board drift last cycle) -> "dashboard-drift ..."

Degrade-safe: any missing / malformed / unparseable file is TREATED AS AN ALERT
REASON, never a crash. This is a watchdog — failing silent is the one thing it
must never do.

CLI:  heartbeat_check.py [--max-age-hours N] [--test]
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

from thresholds import DEFAULT_MAX_AGE_HOURS, PRICE_ALERT_MAX_AGE_HOURS, SKEW_TOLERANCE_HOURS  # noqa: E402
import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent.parent
STATE = REPO_ROOT / "data" / "state"
MANIFESTS = REPO_ROOT / "data" / "manifests"

LAST_SUCCESS = STATE / "news_refresh.last_success"
DEGRADED = STATE / "DEGRADED"
NEWS_DUMP = STATE / "news_dump_auto.json"
HEARTBEAT_LOG = STATE / "heartbeat.log"
# PW-19 probes: the sweep-universe manifest (frozen if build_sweep_universe can't resolve node)
# and the last-cycle status + sheet-write-fail reason 73's rollup persists on a sanctioned
# sheet-write failure (status=="degraded").
UNIVERSE_MANIFEST = MANIFESTS / "dashboard_universe.json"
LAST_STATUS = STATE / "news_refresh.last_status"
SHEET_WRITE_FAIL = STATE / "news_refresh.sheet_write_fail"
# PW-6 probe: the dashboard-drift marker 73's stage 6d writes when the read-only whole-board audit
# (81_audit_dashboard_consistency) finds GATING drift (its classes 1/2/5: cell≠dossier render /
# verdict-word mismatch / rank inversion). Its presence == the LOCKED board drifted from the dossier
# source of truth. Distinct from DEGRADED (stale input) and the sheet-write-fail (a failed write):
# a drift is a data-hygiene alert, not a loop stop-condition — 73 writes it WITHOUT touching
# last_status. This probe fires on the marker's presence and is quiet when it's absent (clean board).
DASHBOARD_DRIFT = STATE / "news_refresh.dashboard_drift"
# PW-7 probe: the brain-reverted marker 73's stage 3b writes when a post-L1 index rebuild dropped
# Recall@10 into the WARN band (kept, no revert) or the HARD-FAIL band (last-good index restored).
# Its presence == the LIVE brain is NOT this cycle's rebuild (a bad rebuild was caught + rolled back,
# or flagged). Distinct from DEGRADED (stale INPUT): this is a degraded OUTPUT (bad rebuild). Cleared
# at cycle start; fires on presence, quiet when absent (healthy rebuild). Same marker-probe pattern.
BRAIN_REVERTED = STATE / "news_refresh.brain_reverted"
# PW-37 probe: 82_rerank_guard wrote news_refresh.rerank_corrupt when _auto_revert
# returned False (LOCKED sheet may be mid-corruption). NOT cleared at cycle start —
# operator must restore manually then clear. Distinct from sheet-write-fail (clean abort).
RERANK_CORRUPT = STATE / "news_refresh.rerank_corrupt"
# PW-12 probe: 44_price_alerts daily buy-zone crossing checker (com.invest.price-alerts @ 16:00 IST).
PRICE_ALERT_STATE = STATE / "price_alert_state.json"
PRICE_ALERT_CRON_LOG = STATE / "price_alerts.cron.log"

# Lower bound on plausible signal age (failclosed-4, mirrors 72.SKEW_TOLERANCE_HOURS). A
# FUTURE-dated last_success / dump fetched_at (clock skew / bad server date / corrupt file) yields
# a NEGATIVE age that would slip the "> max_age" staleness check and silently pass. We tolerate a
# small benign skew, then ALERT: a future-dated signal is implausible and must fail closed.


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def mac_notify(title: str, body: str) -> None:
    """Fire a macOS notification via osascript (best-effort).

    Mirrors data/scripts/44_price_alerts.mac_notify.
    """
    # Escape embedded double-quotes so the AppleScript string stays valid.
    safe_body = body.replace('"', "'")
    safe_title = title.replace('"', "'")
    script = f'display notification "{safe_body}" with title "{safe_title}"'
    try:
        subprocess.run(
            ["osascript", "-e", script],
            capture_output=True, timeout=5,
        )
    except Exception as e:  # noqa: BLE001 - best-effort, never crash the watchdog
        print(f"[notify] osascript failed: {e}", file=sys.stderr)


def _parse_iso(raw: str) -> datetime | None:
    """Parse a tz-AWARE ISO timestamp; return an aware datetime. None on failure OR if NAIVE.

    UNIFIED with 72_verify_refresh._parse_iso (correctness-3): 73 and fetch_news ALWAYS write
    ``now.astimezone().isoformat(timespec="seconds")`` — a tz-aware offset. A NAIVE (offset-less)
    timestamp is anomalous, and the two parsers previously disagreed (72 attached the LOCAL/IST
    offset, this one assumed UTC — a 5.5h skew). We now treat a naive value as UNPARSEABLE in BOTH:
    return None so the caller fails CLOSED (alert). 'Z' is still accepted (it IS an explicit UTC
    offset). Fail-closed + consistent.
    """
    raw = raw.strip()
    if not raw:
        return None
    # datetime.fromisoformat handles offsets like +00:00 natively (3.11+ also 'Z').
    candidate = raw.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(candidate)
    except (ValueError, TypeError):
        return None
    if dt.tzinfo is None:
        return None            # naive => unparseable (fail-closed + consistent with 72)
    return dt


def _parse_iso_local_ok(raw: str) -> datetime | None:
    """Parse an ISO ts, TOLERATING a naive value by interpreting it as LOCAL time.

    Unlike _parse_iso (which fails closed on naive, matching 72's tz-aware writes), the
    sweep-universe manifest's generated_at is written by build_sweep_universe.py as
    ``datetime.now().isoformat(timespec="seconds")`` — a LOCAL NAIVE ts with no offset. Treating
    that as unparseable would make a HEALTHY manifest always alert. So here we attach the local
    offset to a naive value (via .astimezone()) and return an aware datetime. None only on a truly
    malformed/empty value.
    """
    raw = (raw or "").strip()
    if not raw:
        return None
    candidate = raw.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(candidate)
    except (ValueError, TypeError):
        return None
    if dt.tzinfo is None:
        return dt.astimezone()   # naive -> attach the local offset (matches the writer's clock)
    return dt


def _age_hours(then: datetime, now: datetime) -> float:
    return (now - then).total_seconds() / 3600.0


def _fmt_age(hours: float) -> str:
    return f"{hours:.1f}h"


def append_log(line: str, log_path: Path, now: datetime) -> None:
    """Append a timestamped line to the heartbeat log (best-effort)."""
    stamp = now.astimezone(timezone.utc).isoformat(timespec="seconds")
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(f"{stamp}  {line}\n")
    except Exception as e:  # noqa: BLE001 - logging must never crash the watchdog
        print(f"[log] failed to append heartbeat.log: {e}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Core check (pure, testable) — all IO paths + now + notifier injectable
# ---------------------------------------------------------------------------

def collect_reasons(
    *,
    now: datetime,
    max_age_hours: float,
    last_success_path: Path,
    degraded_path: Path,
    news_dump_path: Path,
    universe_manifest_path: Path = UNIVERSE_MANIFEST,
    last_status_path: Path = LAST_STATUS,
    sheet_write_fail_path: Path = SHEET_WRITE_FAIL,
    dashboard_drift_path: Path = DASHBOARD_DRIFT,
    brain_reverted_path: Path = BRAIN_REVERTED,
    rerank_corrupt_path: Path = RERANK_CORRUPT,
    price_alert_state_path: Path = PRICE_ALERT_STATE,
    price_alert_cron_log_path: Path = PRICE_ALERT_CRON_LOG,
    price_alert_max_age_hours: float = PRICE_ALERT_MAX_AGE_HOURS,
) -> list[str]:
    """Return the list of alert reasons. Empty list == healthy.

    Every failure mode (missing / malformed / unparseable) becomes a reason,
    never an exception.
    """
    reasons: list[str] = []

    # (a) last_success MISSING or too old.
    try:
        if not last_success_path.exists():
            reasons.append("loop missed/wedged (last success never)")
        else:
            dt = _parse_iso(last_success_path.read_text(encoding="utf-8"))
            if dt is None:
                reasons.append("loop missed/wedged (last success unparseable)")
            else:
                age = _age_hours(dt, now)
                if age < -SKEW_TOLERANCE_HOURS:
                    # failclosed-4: a future-dated last_success (clock skew / corrupt file) would
                    # otherwise slip the staleness check. Alert.
                    reasons.append(
                        f"loop missed/wedged (last success is in the FUTURE {_fmt_age(age)} — "
                        f"implausible clock skew)"
                    )
                elif age > max_age_hours:
                    reasons.append(
                        f"loop missed/wedged (last success {_fmt_age(age)} ago)"
                    )
    except Exception as e:  # noqa: BLE001
        reasons.append(f"loop missed/wedged (last success unreadable: {e})")

    # (b) DEGRADED flag present -> last run ran on stale input.
    try:
        if degraded_path.exists():
            first_line = ""
            try:
                content = degraded_path.read_text(encoding="utf-8").strip()
                first_line = content.splitlines()[0].strip() if content else ""
            except Exception:  # noqa: BLE001
                first_line = "(flag present, body unreadable)"
            first_line = first_line or "(flag present, empty)"
            reasons.append(f"last run stale-input: {first_line}")
    except Exception as e:  # noqa: BLE001
        reasons.append(f"last run stale-input: (flag check failed: {e})")

    # (c) news_dump_auto.json missing or _meta.fetched_at too old / malformed.
    try:
        if not news_dump_path.exists():
            reasons.append("input dump stale (news_dump_auto.json missing)")
        else:
            raw = news_dump_path.read_text(encoding="utf-8")
            try:
                data = json.loads(raw)
            except Exception:  # noqa: BLE001 - malformed JSON
                reasons.append("input dump stale (news_dump_auto.json malformed)")
            else:
                meta = data.get("_meta") if isinstance(data.get("_meta"), dict) else {}
                # CONTENT-STALENESS (mirrors 72's must-fix-2 belt-and-braces): a dump whose _meta
                # records a TOTAL FETCH FAILURE is BLIND even with a current fetched_at — the
                # fetcher reached no source. Alert regardless of timestamp age. Two signals (either):
                #   (1) _meta.total_fetch_failure truthy (fetch_news set it), OR
                #   (2) tickers_fetched == 0 while tickers_requested > 0 (nothing fetched at all).
                # A genuine quiet day (tickers_fetched > 0, 0 material) trips NEITHER -> no alert.
                req = meta.get("tickers_requested")
                fetched = meta.get("tickers_fetched")
                if meta.get("total_fetch_failure"):
                    reasons.append(
                        "input dump stale (total fetch failure — all requested tickers "
                        "failed to fetch; blind outage despite a fresh timestamp)"
                    )
                elif isinstance(req, (int, float)) and isinstance(fetched, (int, float)) \
                        and req > 0 and fetched == 0:
                    reasons.append(
                        "input dump stale (fetched 0 of %d requested tickers — blind fetch)"
                        % int(req)
                    )
                fetched_at = meta.get("fetched_at")
                if not fetched_at:
                    reasons.append(
                        "input dump stale (news_dump_auto.json missing _meta.fetched_at)"
                    )
                else:
                    dt = _parse_iso(str(fetched_at))
                    if dt is None:
                        reasons.append(
                            "input dump stale (news_dump_auto.json fetched_at unparseable)"
                        )
                    else:
                        age = _age_hours(dt, now)
                        if age < -SKEW_TOLERANCE_HOURS:
                            # failclosed-4: future-dated fetched_at (clock skew / corrupt dump).
                            reasons.append(
                                f"input dump stale (fetched_at is in the FUTURE {_fmt_age(age)} — "
                                f"implausible clock skew)"
                            )
                        elif age > max_age_hours:
                            reasons.append(
                                f"input dump stale (fetched {_fmt_age(age)} ago)"
                            )
    except Exception as e:  # noqa: BLE001
        reasons.append(f"input dump stale (unreadable: {e})")

    # (d) dashboard_universe.json missing or generated_at too old (PW-19: build_sweep_universe
    #     froze the manifest when it couldn't resolve node — the sweep universe silently stopped
    #     refreshing). generated_at is written LOCAL-NAIVE by build_sweep_universe.py, so parse it
    #     with the naive-tolerant helper (NOT _parse_iso, which fails closed on naive).
    try:
        if not universe_manifest_path.exists():
            reasons.append("universe-stale (dashboard_universe.json missing)")
        else:
            raw = universe_manifest_path.read_text(encoding="utf-8")
            try:
                data = json.loads(raw)
            except Exception:  # noqa: BLE001 - malformed JSON
                reasons.append("universe-stale (dashboard_universe.json malformed)")
            else:
                gen = data.get("generated_at")
                if not gen:
                    reasons.append("universe-stale (dashboard_universe.json missing generated_at)")
                else:
                    dt = _parse_iso_local_ok(str(gen))
                    if dt is None:
                        reasons.append("universe-stale (generated_at unparseable)")
                    else:
                        age = _age_hours(dt, now)
                        if age < -SKEW_TOLERANCE_HOURS:
                            reasons.append(
                                f"universe-stale (generated_at is in the FUTURE {_fmt_age(age)} — "
                                f"implausible clock skew)"
                            )
                        elif age > max_age_hours:
                            reasons.append(
                                f"universe-stale (dashboard_universe.json generated {_fmt_age(age)} "
                                f"ago — build_sweep_universe not refreshing; node unresolvable?)"
                            )
    except Exception as e:  # noqa: BLE001
        reasons.append(f"universe-stale (dashboard_universe.json unreadable: {e})")

    # (e) last cycle recorded a SANCTIONED sheet-write failure. 73's rollup writes
    #     news_refresh.last_status == "degraded" and a reason to news_refresh.sheet_write_fail
    #     when stage 4 publish (75) or stage 3c re-rank (82) exits non-zero (e.g. dead OAuth).
    try:
        status = ""
        if last_status_path.exists():
            status = last_status_path.read_text(encoding="utf-8").strip()
        if status == "degraded":
            detail = ""
            try:
                if sheet_write_fail_path.exists():
                    body = sheet_write_fail_path.read_text(encoding="utf-8").strip()
                    detail = body.splitlines()[0].strip() if body else ""
            except Exception:  # noqa: BLE001
                detail = "(reason file unreadable)"
            detail = detail or "(no reason recorded)"
            reasons.append(f"sheet-write-failed: {detail}")
    except Exception as e:  # noqa: BLE001
        reasons.append(f"sheet-write-failed (status check failed: {e})")

    # (f) DASHBOARD DRIFT (PW-6): 73's stage 6d wrote news_refresh.dashboard_drift because the
    #     read-only whole-board audit (81) found GATING drift (its classes 1/2/5 — cell≠dossier
    #     render / verdict-word mismatch / rank inversion). The marker's PRESENCE is the alert; we
    #     surface its first line (the reason 73 wrote). Marker ABSENT == clean board (73 clears it at
    #     cycle start and only re-writes it on a gating-drift audit). Mirrors the DEGRADED (b) /
    #     sheet-write-fail (e) marker-presence pattern; degrade-safe on an unreadable body.
    try:
        if dashboard_drift_path.exists():
            first_line = ""
            try:
                body = dashboard_drift_path.read_text(encoding="utf-8").strip()
                first_line = body.splitlines()[0].strip() if body else ""
            except Exception:  # noqa: BLE001
                first_line = "(marker present, body unreadable)"
            first_line = first_line or "(marker present, empty)"
            reasons.append(f"dashboard-drift: {first_line}")
    except Exception as e:  # noqa: BLE001
        reasons.append(f"dashboard-drift (marker check failed: {e})")

    # (g) BRAIN REVERTED (PW-7): 73's stage 3b wrote news_refresh.brain_reverted because a post-L1
    #     index rebuild dropped Recall@10 into the WARN band (kept, no revert) or the HARD-FAIL band
    #     (last-good index restored). The marker's PRESENCE is the alert; we surface its first line
    #     (the reason 73 wrote, incl. the recall + band). Marker ABSENT == healthy rebuild (73 clears
    #     it at cycle start, re-writes only on warn/revert). Same marker-presence pattern as (b)/(f);
    #     degrade-safe on an unreadable/empty body.
    try:
        if brain_reverted_path.exists():
            first_line = ""
            try:
                body = brain_reverted_path.read_text(encoding="utf-8").strip()
                first_line = body.splitlines()[0].strip() if body else ""
            except Exception:  # noqa: BLE001
                first_line = "(marker present, body unreadable)"
            first_line = first_line or "(marker present, empty)"
            reasons.append(f"brain-reverted: {first_line}")
    except Exception as e:  # noqa: BLE001
        reasons.append(f"brain-reverted (marker check failed: {e})")


    # (i) RERANK CORRUPT (PW-37): 82 wrote news_refresh.rerank_corrupt when programmatic
    #     auto-revert failed after a re-rank write anomaly — the LOCKED sheet may be mid-
    #     corruption. Marker persists until operator clears (NOT cleared at cycle start).
    try:
        if rerank_corrupt_path.exists():
            first_line = ""
            try:
                body = rerank_corrupt_path.read_text(encoding="utf-8").strip()
                first_line = body.splitlines()[0].strip() if body else ""
            except Exception:  # noqa: BLE001
                first_line = "(marker present, body unreadable)"
            first_line = first_line or "(marker present, empty)"
            reasons.append(f"rerank-corrupt: {first_line}")
    except Exception as e:  # noqa: BLE001
        reasons.append(f"rerank-corrupt (marker check failed: {e})")

    # (h) PRICE ALERTS STALE (PW-12): 44_price_alerts has not run recently. The LaunchAgent
    #     com.invest.price-alerts fires daily at 16:00 IST and writes price_alert_state.json
    #     (`updated` = local naive 'YYYY-MM-DD HH:MM'). We also accept a fresh cron-log mtime as
    #     a fallback signal. Either missing/stale -> alert (degrade-safe; never silent).
    try:
        fresh = False
        if price_alert_state_path.exists():
            try:
                data = json.loads(price_alert_state_path.read_text(encoding="utf-8"))
                updated = (data or {}).get("updated")
                if updated:
                    dt = _parse_iso_local_ok(str(updated))
                    if dt is not None:
                        age = _age_hours(dt, now)
                        if age <= price_alert_max_age_hours and age >= -SKEW_TOLERANCE_HOURS:
                            fresh = True
            except Exception:  # noqa: BLE001
                pass
        if not fresh and price_alert_cron_log_path.exists():
            try:
                mtime = datetime.fromtimestamp(
                    price_alert_cron_log_path.stat().st_mtime, tz=timezone.utc)
                age = _age_hours(mtime, now)
                if age <= price_alert_max_age_hours and age >= -SKEW_TOLERANCE_HOURS:
                    fresh = True
            except Exception:  # noqa: BLE001
                pass
        if not fresh:
            detail = "state missing/stale"
            if price_alert_state_path.exists():
                detail = "last run older than %.0fh or unparseable" % price_alert_max_age_hours
            reasons.append(f"price-alerts stale/missed ({detail}; 44_price_alerts / com.invest.price-alerts)")
    except Exception as e:  # noqa: BLE001
        reasons.append(f"price-alerts stale/missed (check failed: {e})")

    # (i) global sleeve NAV freshness (PW-15) — distinct from stock DEGRADED (stale news input)
    global_nav_path = STATE / "global_tab_nav.json"
    try:
        if global_nav_path.exists():
            gdata = json.loads(global_nav_path.read_text(encoding="utf-8"))
            if gdata.get("status") == "degraded":
                stamp = (gdata.get("as_of_stamp") or "source unreachable")[:120]
                reasons.append(f"global sleeve NAV degraded: {stamp}")
            else:
                funds = gdata.get("funds") or []
                stale_n = sum(1 for f in funds if f.get("status") == "stale")
                if stale_n:
                    reasons.append(
                        f"global sleeve NAV: {stale_n}/{len(funds)} fund(s) stale"
                    )
    except Exception as e:  # noqa: BLE001
        reasons.append(f"global sleeve NAV (check failed: {e})")

    return reasons


def run_check(
    *,
    max_age_hours: float,
    notifier=mac_notify,
    now: datetime | None = None,
    last_success_path: Path = LAST_SUCCESS,
    degraded_path: Path = DEGRADED,
    news_dump_path: Path = NEWS_DUMP,
    log_path: Path = HEARTBEAT_LOG,
    universe_manifest_path: Path = UNIVERSE_MANIFEST,
    last_status_path: Path = LAST_STATUS,
    sheet_write_fail_path: Path = SHEET_WRITE_FAIL,
    dashboard_drift_path: Path = DASHBOARD_DRIFT,
    brain_reverted_path: Path = BRAIN_REVERTED,
    rerank_corrupt_path: Path = RERANK_CORRUPT,
    price_alert_state_path: Path = PRICE_ALERT_STATE,
    price_alert_cron_log_path: Path = PRICE_ALERT_CRON_LOG,
    price_alert_max_age_hours: float = PRICE_ALERT_MAX_AGE_HOURS,
) -> int:
    """Run the watchdog. Returns exit code (0 healthy, 1 alert)."""
    if now is None:
        now = datetime.now(timezone.utc)

    reasons = collect_reasons(
        now=now,
        max_age_hours=max_age_hours,
        last_success_path=last_success_path,
        degraded_path=degraded_path,
        news_dump_path=news_dump_path,
        universe_manifest_path=universe_manifest_path,
        last_status_path=last_status_path,
        sheet_write_fail_path=sheet_write_fail_path,
        dashboard_drift_path=dashboard_drift_path,
        brain_reverted_path=brain_reverted_path,
        rerank_corrupt_path=rerank_corrupt_path,
        price_alert_state_path=price_alert_state_path,
        price_alert_cron_log_path=price_alert_cron_log_path,
        price_alert_max_age_hours=price_alert_max_age_hours,
    )

    # Best-effort read of last_success age for the healthy message.
    def _last_success_age_str() -> str:
        try:
            if last_success_path.exists():
                dt = _parse_iso(last_success_path.read_text(encoding="utf-8"))
                if dt is not None:
                    return f"{_fmt_age(_age_hours(dt, now))} ago"
        except Exception:  # noqa: BLE001
            pass
        return "unknown"

    if reasons:
        msg = "news loop watchdog: " + " | ".join(reasons)
        # Keep the notification body concise (osascript truncates long strings).
        short = msg if len(msg) <= 200 else (msg[:197] + "...")
        try:
            notifier("Invest loop ALERT", short)
        except Exception as e:  # noqa: BLE001 - notifier must never crash the watchdog
            print(f"[notify] notifier raised: {e}", file=sys.stderr)
        append_log("ALERT  " + " | ".join(reasons), log_path, now)
        print("HEARTBEAT ALERT:", file=sys.stderr)
        for r in reasons:
            print(f"  - {r}", file=sys.stderr)
        return 1

    ok_line = f"OK (last success {_last_success_age_str()})"
    append_log(ok_line, log_path, now)
    print(ok_line)
    return 0


# ---------------------------------------------------------------------------
# Self-test — isolated temp dir, fake notifier, fixed now; NEVER touches live state
# ---------------------------------------------------------------------------

def _run_tests() -> int:
    import tempfile
    from datetime import timedelta

    passed = 0
    failed = 0

    def check(label: str, cond: bool) -> None:
        nonlocal passed, failed
        if cond:
            passed += 1
            print(f"PASS  {label}")
        else:
            failed += 1
            print(f"FAIL  {label}")

    FIXED_NOW = datetime(2026, 7, 1, 12, 0, 0, tzinfo=timezone.utc)

    class FakeNotifier:
        def __init__(self) -> None:
            self.calls: list[tuple[str, str]] = []

        def __call__(self, title: str, body: str) -> None:
            self.calls.append((title, body))

    def iso(dt: datetime) -> str:
        return dt.isoformat(timespec="seconds")

    def make_env(tmp: Path):
        """Return (last_success, degraded, news_dump, log) paths in an isolated dir."""
        state = tmp / "state"
        state.mkdir(parents=True, exist_ok=True)
        return (
            state / "news_refresh.last_success",
            state / "DEGRADED",
            state / "news_dump_auto.json",
            state / "heartbeat.log",
        )

    def write_fresh_dump(path: Path, dt: datetime) -> None:
        path.write_text(json.dumps({"_meta": {"fetched_at": iso(dt)}}), encoding="utf-8")

    def _run(**kw) -> int:
        """run_check wrapper that ISOLATES the PW-19 (d/e) + PW-6 (f) probe paths by default.

        The original tests only inject the first 4 paths; without this, the newer probes (d/e/f)
        would read the LIVE manifest/status/marker and break isolation + those tests. So unless a
        test overrides them, we seed a HEALTHY state (fresh manifest, status='done', no
        sheet-write-fail, no dashboard-drift marker) in the SAME isolated state dir the test's
        log_path lives in — keeping every test hermetic.
        """
        state = Path(kw["log_path"]).parent
        if "universe_manifest_path" not in kw:
            um = state / "dashboard_universe.json"
            # naive local ts like build_sweep_universe.py writes (fresh relative to FIXED_NOW).
            fresh_local = (FIXED_NOW - timedelta(hours=1)).astimezone().isoformat(timespec="seconds")
            um.write_text(json.dumps({"generated_at": fresh_local, "resolved": ["X"]}),
                          encoding="utf-8")
            kw["universe_manifest_path"] = um
        if "last_status_path" not in kw:
            st = state / "news_refresh.last_status"
            st.write_text("done", encoding="utf-8")
            kw["last_status_path"] = st
        if "sheet_write_fail_path" not in kw:
            kw["sheet_write_fail_path"] = state / "news_refresh.sheet_write_fail"  # absent
        if "dashboard_drift_path" not in kw:
            kw["dashboard_drift_path"] = state / "news_refresh.dashboard_drift"  # absent == clean
        if "brain_reverted_path" not in kw:
            kw["brain_reverted_path"] = state / "news_refresh.brain_reverted"  # absent == healthy rebuild
        if "rerank_corrupt_path" not in kw:
            kw["rerank_corrupt_path"] = state / "news_refresh.rerank_corrupt"  # absent == no corrupt re-rank
        if "price_alert_state_path" not in kw:
            # Fresh price-alert state (naive local ts like 44_price_alerts writes).
            pa = state / "price_alert_state.json"
            fresh_local = (FIXED_NOW - timedelta(hours=2)).astimezone().strftime("%Y-%m-%d %H:%M")
            pa.write_text(json.dumps({"updated": fresh_local}), encoding="utf-8")
            kw["price_alert_state_path"] = pa
        if "price_alert_cron_log_path" not in kw:
            pl = state / "price_alerts.cron.log"
            pl.write_text("ok\n", encoding="utf-8")
            kw["price_alert_cron_log_path"] = pl
        return run_check(**kw)

    # --- Test 1: fresh last_success + fresh dump -> OK / exit 0 / no notify.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")  # 0h old
        write_fresh_dump(nd, FIXED_NOW)                  # 0h old
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
        )
        check("fresh last_success -> exit 0", rc == 0)
        check("fresh last_success -> no notification", len(notifier.calls) == 0)
        check("fresh last_success -> OK line logged", lg.exists() and "OK" in lg.read_text())

    # --- Test 2: missing last_success -> alert / exit 1 / notified.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        # ls not written -> missing.
        write_fresh_dump(nd, FIXED_NOW)
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
        )
        check("missing last_success -> exit 1", rc == 1)
        check("missing last_success -> notified once", len(notifier.calls) == 1)
        check(
            "missing last_success -> 'never' in message",
            bool(notifier.calls) and "never" in notifier.calls[0][1],
        )

    # --- Test 3: last_success 40h old -> alert / exit 1.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW - timedelta(hours=40)), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW)  # keep dump fresh so only (a) fires
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
        )
        check("40h-old last_success -> exit 1", rc == 1)
        check("40h-old last_success -> notified", len(notifier.calls) == 1)
        check(
            "40h-old last_success -> 'missed/wedged' reason",
            bool(notifier.calls) and "missed/wedged" in notifier.calls[0][1],
        )

    # --- Test 3b: last_success 20h old (within window) + fresh dump -> OK / exit 0.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW - timedelta(hours=20)), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW - timedelta(hours=20))
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
        )
        check("20h-old last_success (in window) -> exit 0", rc == 0)
        check("20h-old last_success -> no notification", len(notifier.calls) == 0)

    # --- Test 4: DEGRADED present (with fresh last_success + dump) -> alert / exit 1.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW)
        dg.write_text("stale news input: fetched_at 55h ago\n2026-07-01T11:00:00+00:00\n", encoding="utf-8")
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
        )
        check("DEGRADED present -> exit 1", rc == 1)
        check("DEGRADED present -> notified", len(notifier.calls) == 1)
        check(
            "DEGRADED present -> first line surfaced",
            bool(notifier.calls) and "stale news input: fetched_at 55h ago" in notifier.calls[0][1],
        )

    # --- Test 5: malformed dump (fresh last_success, no DEGRADED) -> alert / exit 1.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        nd.write_text("{ this is not valid json ", encoding="utf-8")
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
        )
        check("malformed dump -> exit 1", rc == 1)
        check("malformed dump -> notified", len(notifier.calls) == 1)
        check(
            "malformed dump -> 'malformed' reason",
            bool(notifier.calls) and "malformed" in notifier.calls[0][1],
        )

    # --- Test 5b: MUST-FIX 2 — a FRESH-timestamp dump whose _meta records a TOTAL FETCH FAILURE
    #     (blind outage) alerts, even with fresh last_success + fresh timestamp + no DEGRADED flag.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        nd.write_text(json.dumps({"_meta": {"fetched_at": iso(FIXED_NOW),
                      "tickers_requested": 3, "tickers_fetched": 3,
                      "total_fetch_failure": True}}), encoding="utf-8")
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
        )
        check("total_fetch_failure dump -> exit 1", rc == 1)
        check(
            "total_fetch_failure dump -> 'total fetch failure' reason",
            bool(notifier.calls) and "total fetch failure" in notifier.calls[0][1],
        )

    # --- Test 5c: a genuine QUIET DAY (fetched>0, 0 material, no flag) does NOT alert (exit 0).
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        nd.write_text(json.dumps({"_meta": {"fetched_at": iso(FIXED_NOW),
                      "tickers_requested": 3, "tickers_fetched": 3, "tickers_with_news": 0,
                      "total_items": 0, "total_fetch_failure": False}}), encoding="utf-8")
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
        )
        check("quiet-day dump (fetched>0, 0 material) -> exit 0 (NOT an outage)", rc == 0)
        check("quiet-day dump -> no notification", len(notifier.calls) == 0)

    # --- Test 6: tz-aware isoformat(timespec="seconds") with explicit offset parses OK.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        # Write with an explicit +05:30 offset to mimic a real local write.
        ist = timezone(timedelta(hours=5, minutes=30))
        ls.write_text(FIXED_NOW.astimezone(ist).isoformat(timespec="seconds"), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW)
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
        )
        check("tz-aware offset last_success parses -> exit 0", rc == 0)
        check("tz-aware offset last_success -> no notification", len(notifier.calls) == 0)

    # --- Test 7 (failclosed-4): a FUTURE-dated last_success -> alert / exit 1.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW + timedelta(hours=100)), encoding="utf-8")  # +100h future
        write_fresh_dump(nd, FIXED_NOW)                                          # dump fresh
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
        )
        check("(failclosed-4) future-dated last_success -> exit 1", rc == 1)
        check(
            "(failclosed-4) future-dated last_success -> 'FUTURE' reason",
            bool(notifier.calls) and "FUTURE" in notifier.calls[0][1],
        )

    # --- Test 7b (failclosed-4): a FUTURE-dated dump fetched_at -> alert / exit 1.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")                          # last_success fresh
        write_fresh_dump(nd, FIXED_NOW + timedelta(hours=100))                   # dump +100h future
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
        )
        check("(failclosed-4) future-dated dump fetched_at -> exit 1", rc == 1)
        check(
            "(failclosed-4) future-dated dump -> 'FUTURE' reason",
            bool(notifier.calls) and "FUTURE" in notifier.calls[0][1],
        )

    # --- Test 8 (correctness-3): a NAIVE (offset-less) last_success is UNPARSEABLE -> alert.
    #     Unified with 72: naive timestamps fail closed in BOTH (no 5.5h IST-vs-UTC disagreement).
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text("2026-07-01T12:00:00", encoding="utf-8")                   # NAIVE, no offset
        write_fresh_dump(nd, FIXED_NOW)
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
        )
        check("(correctness-3) naive last_success -> exit 1 (unparseable, fail-closed)", rc == 1)
        check(
            "(correctness-3) naive last_success -> 'unparseable' reason",
            bool(notifier.calls) and "unparseable" in notifier.calls[0][1],
        )
        # Both parsers must agree: 72._parse_iso on the SAME naive value also returns None.
        import importlib.util as _ilu
        _spec = _ilu.spec_from_file_location("_m72_tzcheck", SCRIPT_DIR / "72_verify_refresh.py")
        _m72 = _ilu.module_from_spec(_spec); _spec.loader.exec_module(_m72)
        check("(correctness-3) 72._parse_iso AND heartbeat._parse_iso both reject a naive value",
              _m72._parse_iso("2026-07-01T12:00:00") is None
              and _parse_iso("2026-07-01T12:00:00") is None)

    # --- Test 9 (PW-19 probe d): universe manifest STALE (generated_at older than max_age) alerts.
    #     build_sweep_universe froze the manifest (couldn't resolve node) and it aged out. Everything
    #     ELSE is healthy (fresh last_success/dump seeded by _run) so ONLY the universe probe fires.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW)
        um = tmp / "dashboard_universe.json"
        # generated_at 40h old, LOCAL-NAIVE like build_sweep_universe.py writes it.
        stale_local = (FIXED_NOW - timedelta(hours=40)).astimezone().isoformat(timespec="seconds")
        um.write_text(json.dumps({"generated_at": stale_local, "resolved": ["X"]}), encoding="utf-8")
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
            universe_manifest_path=um,
        )
        check("(PW-19 d) stale universe manifest -> exit 1", rc == 1)
        check(
            "(PW-19 d) stale universe manifest -> 'universe-stale' reason",
            bool(notifier.calls) and "universe-stale" in notifier.calls[0][1],
        )

    # --- Test 9b (PW-19 probe d): MISSING universe manifest alerts (build_sweep_universe never ran).
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW)
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
            universe_manifest_path=tmp / "does-not-exist.json",
        )
        check("(PW-19 d) missing universe manifest -> exit 1", rc == 1)
        check(
            "(PW-19 d) missing universe manifest -> 'missing' reason",
            bool(notifier.calls) and "universe-stale" in notifier.calls[0][1]
            and "missing" in notifier.calls[0][1],
        )

    # --- Test 9c (PW-19 probe d): a FRESH naive-local manifest does NOT alert (no false positive).
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW)
        um = tmp / "dashboard_universe.json"
        fresh_local = (FIXED_NOW - timedelta(hours=2)).astimezone().isoformat(timespec="seconds")
        um.write_text(json.dumps({"generated_at": fresh_local, "resolved": ["X"]}), encoding="utf-8")
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
            universe_manifest_path=um,
        )
        check("(PW-19 d) fresh naive-local manifest -> exit 0 (no false alert)", rc == 0)
        check("(PW-19 d) fresh naive-local manifest -> no notification", len(notifier.calls) == 0)

    # --- Test 10 (PW-19 probe e): last_status=="degraded" (sanctioned sheet-write failed) alerts,
    #     and the persisted sheet_write_fail reason's first line is surfaced. Everything else healthy.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW)
        st = tmp / "news_refresh.last_status"
        st.write_text("degraded", encoding="utf-8")
        swf = tmp / "news_refresh.sheet_write_fail"
        swf.write_text("sheet-write-failed 2026-07-02T10:00:00+05:30\n"
                       "reason: stage 4 publish (75) exit=2\n", encoding="utf-8")
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
            last_status_path=st, sheet_write_fail_path=swf,
        )
        check("(PW-19 e) last_status=degraded -> exit 1", rc == 1)
        check(
            "(PW-19 e) last_status=degraded -> 'sheet-write-failed' reason surfaced",
            bool(notifier.calls) and "sheet-write-failed" in notifier.calls[0][1],
        )

    # --- Test 10b (PW-19 probe e): last_status=="done" does NOT alert on the sheet-write probe.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW)
        st = tmp / "news_refresh.last_status"
        st.write_text("done", encoding="utf-8")
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
            last_status_path=st, sheet_write_fail_path=tmp / "absent.sheet_write_fail",
        )
        check("(PW-19 e) last_status=done -> exit 0 (no sheet-write alert)", rc == 0)
        check("(PW-19 e) last_status=done -> no notification", len(notifier.calls) == 0)

    # --- Test 11 (PW-6 probe f): dashboard-drift MARKER present (81 found gating board drift)
    #     alerts, and the marker's first line is surfaced. Everything else healthy -> ONLY (f) fires.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW)
        drift = tmp / "news_refresh.dashboard_drift"
        # 73's stage 6d writes the header line first ('dashboard-drift <ts>'), then the reason line.
        # The probe surfaces the FIRST line (mirroring the DEGRADED/sheet-write-fail probes), so the
        # header line — which carries the 'dashboard-drift' marker + timestamp — is what gets shown.
        drift.write_text("dashboard-drift 2026-07-04T10:00:00+05:30\n"
                         "reason: 81 audit found gating drift (classes 1/2/5) — see report\n",
                         encoding="utf-8")
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
            dashboard_drift_path=drift,
        )
        check("(PW-6 f) dashboard-drift marker present -> exit 1", rc == 1)
        check("(PW-6 f) dashboard-drift marker present -> notified", len(notifier.calls) == 1)
        check(
            "(PW-6 f) dashboard-drift marker -> 'dashboard-drift' reason + first line surfaced",
            bool(notifier.calls) and "dashboard-drift:" in notifier.calls[0][1]
            and "2026-07-04T10:00:00+05:30" in notifier.calls[0][1],
        )

    # --- Test 11b (PW-6 probe f): NO drift marker (clean board) -> quiet (exit 0, no notify).
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW)
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
            dashboard_drift_path=tmp / "absent.dashboard_drift",  # clean board == no marker
        )
        check("(PW-6 f) no drift marker (clean board) -> exit 0 (no alert)", rc == 0)
        check("(PW-6 f) no drift marker -> no notification", len(notifier.calls) == 0)

    # --- Test 11c (PW-6 probe f): marker present but EMPTY body -> still alerts (degrade-safe),
    #     with a fallback reason (never silent, never a crash).
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW)
        drift = tmp / "news_refresh.dashboard_drift"
        drift.write_text("", encoding="utf-8")   # present but empty
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
            dashboard_drift_path=drift,
        )
        check("(PW-6 f) empty drift marker -> still exit 1 (degrade-safe, never silent)", rc == 1)
        check(
            "(PW-6 f) empty drift marker -> 'dashboard-drift' reason with fallback body",
            bool(notifier.calls) and "dashboard-drift" in notifier.calls[0][1],
        )

    # --- Test 11d (PW-6 integration): a fully-healthy loop (fresh success/dump/manifest,
    #     status=done, no sheet-write-fail, NO drift marker) -> exit 0, quiet. Proves the drift
    #     probe adds NO false positive to an otherwise-green watchdog run.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW)
        notifier = FakeNotifier()
        rc = _run(  # _run seeds fresh manifest/status/absent-fail/absent-drift by default
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
        )
        check("(PW-6 f) all-green loop incl. clean board -> exit 0", rc == 0)
        check("(PW-6 f) all-green loop -> no notification", len(notifier.calls) == 0)

    # --- Test 12 (PW-7 probe g): brain-reverted MARKER present (73 stage 3b reverted/warned a bad
    #     index rebuild) alerts, and the marker's first line (recall+band) is surfaced. Everything
    #     else healthy -> ONLY (g) fires.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW)
        br = tmp / "news_refresh.brain_reverted"
        br.write_text("brain-reverted 2026-07-04T10:00:00+05:30\n"
                      "recall_at_10=0.8600 band=revert (<0.90) — restored last-good index\n",
                      encoding="utf-8")
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
            brain_reverted_path=br,
        )
        check("(PW-7 g) brain-reverted marker present -> exit 1", rc == 1)
        check("(PW-7 g) brain-reverted marker present -> notified", len(notifier.calls) == 1)
        check(
            "(PW-7 g) brain-reverted marker -> 'brain-reverted' reason + first line surfaced",
            bool(notifier.calls) and "brain-reverted:" in notifier.calls[0][1]
            and "2026-07-04T10:00:00+05:30" in notifier.calls[0][1],
        )

    # --- Test 12b (PW-7 g): NO brain-reverted marker (healthy rebuild) -> quiet (exit 0, no notify).
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW)
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
            brain_reverted_path=tmp / "absent.brain_reverted",  # healthy rebuild == no marker
        )
        check("(PW-7 g) no brain-reverted marker (healthy rebuild) -> exit 0 (no alert)", rc == 0)
        check("(PW-7 g) no brain-reverted marker -> no notification", len(notifier.calls) == 0)


    # --- Test 13 (PW-37 probe i): rerank-corrupt MARKER present (82 auto-revert failed) -> alert.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW)
        rc_marker = tmp / "news_refresh.rerank_corrupt"
        rc_marker.write_text("RERANK_CORRUPT 2026-07-04T10:00:00+05:30\nreason: post-write revert failed\n", encoding="utf-8")
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
            rerank_corrupt_path=rc_marker,
        )
        check("(PW-37 i) rerank-corrupt marker present -> exit 1", rc == 1)
        check("(PW-37 i) rerank-corrupt marker present -> notified", len(notifier.calls) == 1)
        check(
            "(PW-37 i) rerank-corrupt marker -> reason surfaced",
            bool(notifier.calls) and "rerank-corrupt:" in notifier.calls[0][1],
        )

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW)
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
            rerank_corrupt_path=tmp / "absent.rerank_corrupt",
        )
        check("(PW-37 i) no rerank-corrupt marker -> exit 0 (no alert)", rc == 0)
        check("(PW-37 i) no rerank-corrupt marker -> no notification", len(notifier.calls) == 0)

    # --- Test 14 (PW-12 probe h): stale/missing price-alert run alerts; fresh state is quiet.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW)
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
            price_alert_state_path=tmp / "missing_price_alert_state.json",
            price_alert_cron_log_path=tmp / "missing_price_alerts.cron.log",
        )
        check("(PW-12 h) missing price-alert state -> exit 1", rc == 1)
        check(
            "(PW-12 h) missing price-alert state -> 'price-alerts' reason",
            bool(notifier.calls) and "price-alerts" in notifier.calls[0][1],
        )

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ls, dg, nd, lg = make_env(tmp)
        ls.write_text(iso(FIXED_NOW), encoding="utf-8")
        write_fresh_dump(nd, FIXED_NOW)
        pa = tmp / "price_alert_state.json"
        pa.write_text(json.dumps({"updated": "2026-06-20 10:00"}), encoding="utf-8")
        notifier = FakeNotifier()
        rc = _run(
            max_age_hours=30, notifier=notifier, now=FIXED_NOW,
            last_success_path=ls, degraded_path=dg, news_dump_path=nd, log_path=lg,
            price_alert_state_path=pa,
            price_alert_cron_log_path=tmp / "missing.cron.log",
            price_alert_max_age_hours=26,
        )
        check("(PW-12 h) 40h-old price-alert state -> exit 1", rc == 1)

    print()
    if failed == 0:
        print(f"ALL TESTS PASSED ({passed} assertions)")
        return 0
    print(f"{failed} FAILED, {passed} passed")
    return 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Watchdog: alert on a missed / wedged / stale daily news loop."
    )
    parser.add_argument(
        "--max-age-hours",
        type=float,
        default=DEFAULT_MAX_AGE_HOURS,
        help=f"Alert if signals are older than this (default {DEFAULT_MAX_AGE_HOURS}).",
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Run the isolated self-test suite (no real notifications, no live state).",
    )
    args = parser.parse_args(argv)

    if args.test:
        return _run_tests()

    return run_check(max_age_hours=args.max_age_hours)


if __name__ == "__main__":
    sys.exit(main())
