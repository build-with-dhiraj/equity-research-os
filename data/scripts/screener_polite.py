#!/usr/bin/env python3
"""screener_polite.py — shared screener.in request spacing for fetch_news + fetch_shareholding.

Both scripts hit screener.in on the daily refresh path (stage 1c shareholding, stage 1d news).
This module keeps ONE cross-process politeness budget so a back-to-back shareholding sweep and
news screener pass do not double-hit the domain inside the minimum interval.

State: data/state/screener_polite.json  {last_request_at: ISO-with-offset}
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

import json
import time
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_STATE = STATE_DIR / "screener_polite.json"
DEFAULT_MIN_INTERVAL_S = 1.5


def _read_last_at(state_path: Path) -> datetime | None:
    if not state_path.exists():
        return None
    try:
        raw = json.loads(state_path.read_text(encoding="utf-8"))
        ts = (raw or {}).get("last_request_at")
        if not ts:
            return None
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return dt.astimezone()
        return dt
    except Exception:  # noqa: BLE001 — degrade-safe; treat as no prior request
        return None


def wait_turn(*, min_interval: float = DEFAULT_MIN_INTERVAL_S,
              state_path: Path = DEFAULT_STATE) -> None:
    """Sleep if needed so at least min_interval seconds since the last screener.in GET."""
    last = _read_last_at(state_path)
    if last is None:
        return
    elapsed = (datetime.now().astimezone() - last).total_seconds()
    if elapsed < min_interval:
        time.sleep(min_interval - elapsed)


def mark_request(*, state_path: Path = DEFAULT_STATE) -> None:
    """Record that a screener.in request just completed (best-effort)."""
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(
            json.dumps({
                "last_request_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            }),
            encoding="utf-8",
        )
    except Exception:  # noqa: BLE001 — politeness is best-effort; never crash callers
        pass
