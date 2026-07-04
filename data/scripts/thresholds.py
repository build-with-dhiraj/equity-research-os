#!/usr/bin/env python3
"""thresholds.py — byte-exact loop thresholds in one place (PW-22).

Values copied from their pre-PW-22 homes; importing here must not change behavior.
Maker≠checker pairs (e.g. FRESH_EVENT_GRACE_DAYS vs STALE_NEW_GRACE_DAYS) stay as
separate names even when numerically equal.
"""
from __future__ import annotations

# Head window / dossier edits
HEAD_LIMIT = 4000

# Brain recall canary (72 / 78)
RECALL_FLOOR = 0.95

# Conviction → required MoS (dossier_fm / 71 / audit_dashboard_rank)
REQ_MOS_BY_CONV: dict[int, int] = {5: 10, 4: 15, 3: 25, 2: 40, 1: 55}

# 71 orchestrator lifecycle
ONBOARD_RECENT_DAYS = 7
BACKFILL_DAYS = 90
DRAIN_BUDGET = 25
FRESH_EVENT_GRACE_DAYS = 2
CYCLE_CONSULT_BUDGET = 25

# 72 verify / freshness gate (independent of 71 — maker≠checker)
FRESH_MAX_HOURS = 26.0
SKEW_TOLERANCE_HOURS = 2.0
STALE_NEW_GRACE_DAYS = 2

# heartbeat_check.py
DEFAULT_MAX_AGE_HOURS = 30
PRICE_ALERT_MAX_AGE_HOURS = 26.0

# 74_token_guard.py
TOKEN_CEILING_DEFAULT = 200_000
TOKENS_PER_CONSULT_DEFAULT = 8000

# 81 audit (observability only)
COL_N_MAX = 320
DEFAULT_STALE_DAYS = 14


def _self_test() -> int:
    ok = True

    def check(label: str, cond: bool) -> None:
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    check("HEAD_LIMIT == 4000", HEAD_LIMIT == 4000)
    check("RECALL_FLOOR == 0.95", RECALL_FLOOR == 0.95)
    check("REQ_MOS_BY_CONV[5] == 10", REQ_MOS_BY_CONV[5] == 10)
    check("CYCLE_CONSULT_BUDGET == DRAIN_BUDGET == 25",
          CYCLE_CONSULT_BUDGET == DRAIN_BUDGET == 25)
    check("FRESH_MAX_HOURS == 26.0", FRESH_MAX_HOURS == 26.0)
    check("DEFAULT_MAX_AGE_HOURS == 30", DEFAULT_MAX_AGE_HOURS == 30)
    check("TOKEN_CEILING_DEFAULT == 200000", TOKEN_CEILING_DEFAULT == 200_000)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    import sys
    sys.exit(_self_test())
