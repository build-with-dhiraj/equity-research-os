"""v2 Stage-3 head-window grade schema validation."""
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
from pathlib import Path

VALID_VERDICTS = frozenset({"FOREVER", "COMPOUND", "WATCH", "AVOID", "TOO_HARD"})
GRILL_DIR = EXTRACTED_DIR / "grilling"

REQUIRED_FIELDS = (
    "ticker",
    "company",
    "brain_model",
    "understanding",
    "conviction_level",
    "verdict",
    "iv_low",
    "iv_base",
    "iv_high",
    "margin_of_safety_pct",
    "required_mos_pct",
    "buy_below",
    "sell_target",
    "current_price",
    "clears_bar",
    "cites_principles",
    "one_line_thesis",
)


def load_grill_slugs(ticker: str) -> set[str]:
    slugs: set[str] = set()
    for fp in GRILL_DIR.glob(f"{ticker}_*.json"):
        try:
            data = json.loads(fp.read_text())
        except (json.JSONDecodeError, OSError):
            continue
        for p in data.get("principles") or []:
            s = p.get("slug") or ""
            if s:
                slugs.add(s.strip("[]"))
    return slugs


def normalize_slug(s: str) -> str:
    s = s.strip()
    m = re.match(r"\[\[(.+?)\]\]", s)
    if m:
        s = m.group(1).split("|")[0]
    return s.strip("[]")


def validate_grade(grade: dict, *, strict_slugs: bool = True) -> list[str]:
    errors: list[str] = []
    for f in REQUIRED_FIELDS:
        if f not in grade or grade[f] is None:
            errors.append(f"missing field: {f}")
    v = (grade.get("verdict") or "").upper()
    if v not in VALID_VERDICTS:
        errors.append(f"invalid verdict: {v}")
    conv = grade.get("conviction_level")
    if not isinstance(conv, int) or not 1 <= conv <= 5:
        errors.append(f"invalid conviction_level: {conv}")
    cites = grade.get("cites_principles") or []
    if not isinstance(cites, list):
        errors.append("cites_principles must be a list")
    elif strict_slugs:
        allowed = load_grill_slugs(grade.get("ticker", ""))
        if allowed:
            for c in cites:
                slug = normalize_slug(str(c))
                if slug not in allowed:
                    errors.append(f"slug not in grill output: {slug}")
        elif cites:
            errors.append("cites_principles present but no grill JSON found for ticker")
    thesis = grade.get("one_line_thesis") or ""
    if len(thesis) < 20:
        errors.append("one_line_thesis too short")
    return errors
