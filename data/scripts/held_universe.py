"""held_universe.py — single source of truth for the loop's held stock universe.

The News & Results Refresh Loop must sweep the REAL held set (~90 single stocks), not
just the ~10-20 names with a positions/*.md file or a `status: owned` dossier flag.

CANONICAL SOURCE: the tracked snapshot data/manifests/held_universe.json, generated from
the live INDmoney portfolio by 73_refresh_held_universe.py (see that file for the why and
the refresh cadence). The snapshot's "resolved" list is the sweepable held universe —
every held single stock that has a dossier/position to refresh. (Held-but-un-researched
"net_new" names are recorded in the snapshot but are NOT swept, because the loop has no
grade/IV to refresh; onboard a dossier to promote them.)

DEGRADE-SAFE: if the snapshot is missing or stale, this resolver LOGS LOUDLY to stderr and
falls back to the legacy positions ∪ status:owned set — it never silently sweeps only ~10
names without telling you. Staleness is a warning, not a hard fail (the held set rarely
changes day-to-day); a missing snapshot is a louder warning.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
POSITIONS_DIR = REPO_ROOT / "vault" / "positions"
DOSSIER_DIR = REPO_ROOT / "vault" / "research" / "dossiers"
SNAPSHOT = REPO_ROOT / "data" / "manifests" / "held_universe.json"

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
