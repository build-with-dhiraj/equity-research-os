"""held_universe.py — single source of truth for the loop's stock universe(s).

Two distinct universes, two functions:

  * held_tickers()  — what I OWN (~90 single stocks). HELD/OWNED semantics. Backed by the
    tracked snapshot data/manifests/held_universe.json (built from the live INDmoney
    portfolio by 73_refresh_held_universe.py). Used where the owned distinction matters
    (e.g. the AVOID-owned → SELL col-N word). UNCHANGED.

  * sweep_tickers() — what the loop SWEEPS for material events (~241+ names): the FULL
    Action Dashboard ∪ the held set. SWEEP semantics. Backed by the tracked snapshot
    data/manifests/dashboard_universe.json (re-derived from the LIVE dashboard col B by
    build_sweep_universe.py EVERY cycle, so a newly-onboarded dashboard row auto-joins the
    sweep next run with NO manual step). The held set is unioned in so an owned name that is
    not (yet) on the dashboard is never dropped.

CANONICAL SOURCES
  held_tickers : held_universe.json "resolved" list (the sweepable held universe — every
    held single stock that has a dossier/position to refresh). Held-but-un-researched
    "net_new" names are recorded but NOT swept (no grade/IV to refresh; onboard a dossier).
  sweep_tickers: dashboard_universe.json "resolved" ∪ held_universe.json "resolved".

DEGRADE-SAFE (both functions): on a missing/unreadable/empty snapshot they LOG LOUDLY to
stderr and fall back down a chain — never a silent shrink:
  held_tickers : held snapshot → legacy positions∪status:owned set.
  sweep_tickers: (dashboard ∪ held) → held alone → legacy. Each fallback warns.
Staleness is a warning, not a hard fail (the sets rarely change day-to-day); a missing
snapshot is a louder warning.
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
import re
import sys
from datetime import date, datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
POSITIONS_DIR = REPO_ROOT / "vault" / "positions"
SNAPSHOT = REPO_ROOT / "data" / "manifests" / "held_universe.json"
DASHBOARD_SNAPSHOT = REPO_ROOT / "data" / "manifests" / "dashboard_universe.json"

# Snapshot older than this many days → warn (holdings may have drifted). Not a hard fail.
STALE_DAYS = 30


def _warn(msg: str) -> None:
    print(f"[held_universe][WARN] {msg}", file=sys.stderr)


def _frontmatter(text: str) -> dict[str, str]:
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    if not m:
        return {}
    out: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip().strip('"')
    return out


def _legacy_held() -> set[str]:
    """Legacy fallback: positions/*.md tickers ∪ dossiers flagged status: owned/held.

    Excludes non-ticker files (README.md etc.): a positions file only counts if it has a
    `ticker:` field OR a plausibly-ticker stem (all-caps alnum, len 2-12)."""
    held: set[str] = set()
    if POSITIONS_DIR.exists():
        for fp in POSITIONS_DIR.glob("*.md"):
            fm = _frontmatter(fp.read_text(encoding="utf-8", errors="ignore"))
            tk = fm.get("ticker")
            if not tk:
                stem = fp.stem
                if not (stem.isupper() and stem.isalnum() and 2 <= len(stem) <= 12):
                    continue  # skip README.md and other non-ticker files
                tk = stem
            held.add(tk.upper())
    for fp in DOSSIER_DIR.glob("*.md"):
        fm = _frontmatter(fp.read_text(encoding="utf-8", errors="ignore"))
        if (fm.get("status") or "").lower() in ("owned", "held"):
            held.add((fm.get("ticker") or fp.stem).upper())
    held.discard("")
    return held


def _snapshot_age_days(generated_at: str) -> int | None:
    try:
        d = datetime.fromisoformat(generated_at).date()
        return (date.today() - d).days
    except (TypeError, ValueError):
        return None


def held_tickers(snapshot: Path = SNAPSHOT) -> set[str]:
    """The sweepable held universe.

    Primary: the tracked snapshot's "resolved" list. Falls back to the legacy set (with a
    loud warning) when the snapshot is missing or unreadable, so a missing snapshot can
    never silently shrink the sweep to ~10 names without surfacing it."""
    if not snapshot.exists():
        legacy = _legacy_held()
        _warn(f"snapshot {snapshot} MISSING — falling back to legacy positions∪owned set "
              f"({len(legacy)} names). Run 73_refresh_held_universe.py to restore the full "
              f"(~90-name) held universe.")
        return legacy
    try:
        snap = json.loads(snapshot.read_text())
    except (json.JSONDecodeError, OSError) as exc:
        legacy = _legacy_held()
        _warn(f"snapshot {snapshot} UNREADABLE ({exc}) — falling back to legacy set "
              f"({len(legacy)} names).")
        return legacy

    resolved = {str(t).upper() for t in (snap.get("resolved") or [])}
    if not resolved:
        legacy = _legacy_held()
        _warn(f"snapshot {snapshot} has an EMPTY resolved set — falling back to legacy "
              f"({len(legacy)} names).")
        return legacy

    age = _snapshot_age_days(snap.get("generated_at", ""))
    if age is not None and age > STALE_DAYS:
        _warn(f"snapshot is {age} days old (> {STALE_DAYS}); holdings may have drifted. "
              f"Re-run 73_refresh_held_universe.py with a fresh INDmoney dump. "
              f"Sweeping the {len(resolved)} resolved names anyway.")
    net_new = snap.get("net_new") or []
    if net_new:
        _warn(f"{len(net_new)} held name(s) are NET-NEW (no dossier research) and are NOT "
              f"being swept; onboard a dossier to include them. See snapshot 'net_new'.")
    return resolved


def _dashboard_resolved(snapshot: Path = DASHBOARD_SNAPSHOT) -> set[str] | None:
    """dashboard_universe.json "resolved" as an upper-cased set, or None if unavailable.

    None (not an empty set) signals "no usable dashboard snapshot" to sweep_tickers, so it
    can fall back to the held set rather than treat a broken read as an empty universe."""
    if not snapshot.exists():
        _warn(f"dashboard snapshot {snapshot} MISSING — sweep falls back to the held set. "
              f"Run build_sweep_universe.py to restore the full (~241-name) dashboard sweep.")
        return None
    try:
        snap = json.loads(snapshot.read_text())
    except (json.JSONDecodeError, OSError) as exc:
        _warn(f"dashboard snapshot {snapshot} UNREADABLE ({exc}) — sweep falls back to held.")
        return None
    resolved = {str(t).upper() for t in (snap.get("resolved") or [])}
    if not resolved:
        _warn(f"dashboard snapshot {snapshot} has an EMPTY resolved set — sweep falls back "
              f"to the held set.")
        return None
    age = _snapshot_age_days(snap.get("generated_at", ""))
    if age is not None and age > STALE_DAYS:
        _warn(f"dashboard snapshot is {age} days old (> {STALE_DAYS}); the dashboard may have "
              f"drifted. Re-run build_sweep_universe.py. Sweeping the {len(resolved)} names anyway.")
    no_dossier = snap.get("no_dossier") or []
    if no_dossier:
        _warn(f"{len(no_dossier)} dashboard data-row(s) have NO dossier and are NOT swept; "
              f"onboard a dossier to include them. See dashboard snapshot 'no_dossier'.")
    return resolved


def sweep_tickers(dashboard_snapshot: Path = DASHBOARD_SNAPSHOT,
                  held_snapshot: Path = SNAPSHOT) -> set[str]:
    """The set of tickers the loop SWEEPS for material events.

    = dashboard_universe.json "resolved" ∪ held_universe.json "resolved" (the FULL Action
    Dashboard plus any owned name not on it). Degrade chain, each step warning loudly:
        1. dashboard snapshot present+usable  → dashboard ∪ held   (the normal ~241+ path)
        2. dashboard missing/unreadable/empty → held alone         (held_tickers fallback)
        3. (held itself degrades to the legacy positions∪owned set inside held_tickers)
    NEVER silently shrinks: a broken dashboard read still sweeps the full held set, and a
    broken held snapshot still sweeps the legacy set.
    """
    held = held_tickers(held_snapshot)               # already degrade-safe (held → legacy)
    dash = _dashboard_resolved(dashboard_snapshot)
    if dash is None:
        _warn(f"sweep universe = HELD ONLY ({len(held)} names) — dashboard snapshot "
              f"unavailable. Onboarded dashboard names are NOT swept until "
              f"build_sweep_universe.py succeeds.")
        return held
    return dash | held
