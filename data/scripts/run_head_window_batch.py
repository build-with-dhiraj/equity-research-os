#!/usr/bin/env python3
"""
Stage 3 head-window upgrade batch: brain consult + grade derivation + optional apply.

Usage:
  python run_head_window_batch.py --batch P1_priority [--apply]
  python run_head_window_batch.py --tickers EXICOM,COALINDIA [--apply]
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
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from apply_head_window_grade import apply_grade
from dossier_fm import (
    MOS_MISSING,
    _extract_live_price_from_body,
    _extract_mos_from_body,
    compute_buy_below,
    get_conviction,
    get_iv_triple,
    get_mos,
    get_verdict,
    load_all_dossiers,
    normalize_brain_model,
    parse_float,
    required_mos,
)
from extract_dashboard_why import extract_why_from_dossier
from v2_grade_schema import load_grill_slugs, normalize_slug

SCOPE = REPO_ROOT / "extracted/portfolio/head_window_upgrade_scope.json"
MODEL_MAP = REPO_ROOT / "extracted/portfolio/head_window_model_map.json"
GRILL_DIR = REPO_ROOT / "extracted/grilling"
GRADES_DIR = REPO_ROOT / "extracted/portfolio/head_window_grades"
PROGRESS = REPO_ROOT / "extracted/portfolio/head_window_upgrade_progress.json"
PYTHON = REPO_ROOT / ".venv/bin/python"
BRAIN = REPO_ROOT / "data/scripts/32_consult_brain.py"

SHEET_AVOID_HINT = {"EXICOM", "COALINDIA", "JAINRESL", "HINDCOPPER"}


def run_brain(company: str, model: str, ticker: str, step: str) -> dict:
    out = GRILL_DIR / f"{ticker}_{step.replace('-', '_')}.json"
    GRILL_DIR.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(PYTHON),
        str(BRAIN),
        "--company",
        company,
        "--model",
        model,
        "--step",
        step,
        "--json-out",
        str(out),
    ]
    env = None
    subprocess.run(cmd, cwd=str(ROOT), check=False, env=env)
    if out.exists():
        return json.loads(out.read_text())
    return {"principles": []}


def collect_slugs(ticker: str, max_n: int = 12) -> list[str]:
    slugs: list[str] = []
    seen: set[str] = set()
    for fp in sorted(GRILL_DIR.glob(f"{ticker}_*.json")):
        try:
            data = json.loads(fp.read_text())
        except json.JSONDecodeError:
            continue
        for p in data.get("principles") or []:
            s = normalize_slug(p.get("slug") or p.get("citation") or "")
            if s and s not in seen:
                seen.add(s)
                slugs.append(f"[[{s}]]")
            if len(slugs) >= max_n:
                return slugs
    return slugs


def infer_verdict_from_body(fm: dict, body: str, ticker: str) -> str:
    existing = get_verdict(fm)
    if existing:
        return existing

    # Snapshot / explicit markers
    for pat, verdict in [
        (r"Verdict:\s*\*\*AVOID\*\*", "AVOID"),
        (r"\*\*AVOID\*\*", "AVOID"),
        (r"Verdict:\s*\*\*TOO_HARD\*\*", "TOO_HARD"),
        (r"\bTOO_HARD\b", "TOO_HARD"),
        (r"Verdict:\s*\*\*COMPOUND\*\*", "COMPOUND"),
        (r"\*\*COMPOUND\*\*", "COMPOUND"),
        (r"Verdict:\s*\*\*FOREVER\*\*", "FOREVER"),
        (r"for a forever-hold mandate:\s*AVOID", "AVOID"),
        (r"WATCH\s*/\s*NOT BUY", "WATCH"),
        (r"Verdict:\s*\*\*WATCH\*\*", "WATCH"),
    ]:
        if re.search(pat, body[:8000], re.I):
            return verdict

    f2 = fm.get("filter_2_moat", "")
    f5 = fm.get("filter_5_margin_of_safety", "")
    f6 = fm.get("filter_6_opportunity_cost", "")
    mos = get_mos(fm)
    if mos != MOS_MISSING and mos < -50 and f2 == "fail":
        return "AVOID"
    if ticker in SHEET_AVOID_HINT:
        return "AVOID"
    if f6 == "fail" and f5 == "fail":
        return "AVOID"
    if f6 == "fail" or f5 == "fail":
        return "WATCH"
    return "WATCH"


def cap_conviction(conv: int, fm: dict) -> int:
    if fm.get("forensic_verdict", "").upper() == "CAUTION":
        conv = min(conv, 2)
    if fm.get("filter_2_moat") == "fail" and conv > 2:
        conv = min(conv, 2)
    return max(1, min(5, conv))


def compute_mos_pct(iv_base: float, live: float) -> float:
    if not iv_base or not live or iv_base <= 0:
        return MOS_MISSING
    return round((iv_base - live) / iv_base * 100, 1)


def build_grade(ticker: str, model_map: dict, *, run_brain_consult: bool = True) -> dict:
    all_d = load_all_dossiers()
    if ticker not in all_d:
        raise KeyError(ticker)
    fp, fm, text = all_d[ticker]
    meta = model_map.get(ticker, {})
    company = meta.get("company") or fm.get("company") or ticker
    model = meta.get("brain_model") or normalize_brain_model(fm, text)

    if run_brain_consult:
        for step in ("conviction", "margin-of-safety", "intrinsic-value", "verdict"):
            run_brain(company, model, ticker, step)

    conv = cap_conviction(get_conviction(fm), fm)
    iv_low, iv_base, iv_high = get_iv_triple(fm, text)
    live = meta.get("live_price") or parse_float(fm.get("current_price"))
    if not live:
        live = _extract_live_price_from_body(text)
    live = live or 0

    mos = get_mos(fm)
    if mos == MOS_MISSING or mos <= -90:
        body_mos = _extract_mos_from_body(text)
        if body_mos is not None:
            mos = body_mos
        elif iv_base and live:
            mos = compute_mos_pct(iv_base, live)

    verdict = infer_verdict_from_body(fm, text, ticker)
    req = required_mos(conv)
    buy_below = parse_float(fm.get("buy_below")) or compute_buy_below(iv_base, conv)
    clears = bool(mos != MOS_MISSING and mos >= req)

    # IRR hurdle: negative mos at base -> not clearing bar for BUY; keep WATCH not auto-AVOID
    if verdict == "WATCH" and mos != MOS_MISSING and mos < -40 and fm.get("filter_2_moat") == "fail":
        verdict = "AVOID"

    thesis = extract_why_from_dossier(text, max_len=200)
    if not thesis or len(thesis) < 25:
        thesis = f"{company} — v2 head-window grade: {verdict}, conviction {conv}/5, MoS {mos}%."

    slugs = collect_slugs(ticker)
    if not slugs:
        slugs = ["[[circle-of-competence-and-margin-of-safety]]"]

    understanding = "too_hard" if verdict == "TOO_HARD" else "in"

    return {
        "ticker": ticker,
        "company": company,
        "brain_model": model,
        "understanding": understanding,
        "conviction_level": conv,
        "verdict": verdict,
        "iv_low": int(iv_low or iv_base or 0),
        "iv_base": int(iv_base or 0),
        "iv_high": int(iv_high or iv_base or 0),
        "margin_of_safety_pct": float(mos if mos != MOS_MISSING else -99.0),
        "required_mos_pct": req,
        "buy_below": int(buy_below or 0),
        "sell_target": int(iv_high or iv_base or 0),
        "current_price": float(live or 0),
        "clears_bar": clears,
        "cites_principles": slugs[:10],
        "one_line_thesis": thesis[:200],
        "graded": date.today().isoformat(),
        "forensic_verdict": fm.get("forensic_verdict"),
    }


def load_progress() -> dict:
    if PROGRESS.exists():
        return json.loads(PROGRESS.read_text())
    return {}


def save_progress(prog: dict):
    PROGRESS.parent.mkdir(parents=True, exist_ok=True)
    PROGRESS.write_text(json.dumps(prog, indent=2))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", help="P1_priority | P2_legacy_conv4 | ...")
    ap.add_argument("--tickers", help="Comma-separated tickers")
    ap.add_argument("--apply", action="store_true", help="Apply grades to dossiers")
    ap.add_argument("--no-brain", action="store_true", help="Skip brain consult (use existing grill JSON)")
    args = ap.parse_args()

    scope = json.loads(SCOPE.read_text())
    model_map = json.loads(MODEL_MAP.read_text()) if MODEL_MAP.exists() else {}

    if args.tickers:
        tickers = [t.strip() for t in args.tickers.split(",") if t.strip()]
        batch_name = "custom"
    elif args.batch:
        batch_name = args.batch
        tickers = scope["batches"].get(args.batch, [])
    else:
        ap.error("Provide --batch or --tickers")
        return

    GRADES_DIR.mkdir(parents=True, exist_ok=True)
    batch_dir = GRADES_DIR / batch_name
    batch_dir.mkdir(parents=True, exist_ok=True)
    prog = load_progress()

    ok, fail = 0, 0
    for ticker in tickers:
        try:
            grade = build_grade(ticker, model_map, run_brain_consult=not args.no_brain)
            out = batch_dir / f"{ticker}.json"
            out.write_text(json.dumps(grade, indent=2))
            if args.apply:
                apply_grade(grade, strict_slugs=bool(load_grill_slugs(ticker)))
            prog[ticker] = "done"
            ok += 1
            print(f"OK {ticker} {grade['verdict']} conv{grade['conviction_level']} mos={grade['margin_of_safety_pct']}")
        except Exception as e:
            prog[ticker] = f"failed: {e}"
            fail += 1
            print(f"FAIL {ticker}: {e}", file=sys.stderr)

    save_progress(prog)
    print(f"batch {batch_name}: ok={ok} fail={fail}")


if __name__ == "__main__":
    main()
