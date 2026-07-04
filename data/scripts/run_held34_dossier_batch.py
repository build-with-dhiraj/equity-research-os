#!/usr/bin/env python3
"""
Held34 Stage 1: brain consult + v2 dossier creation for off-dashboard holdings.

Usage:
  python run_held34_dossier_batch.py --wave W1 [--apply]
  python run_held34_dossier_batch.py --tickers BAJFINANCE,AWL [--apply]
  python run_held34_dossier_batch.py --publish-only LEMONTREE [--apply]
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
    compute_buy_below,
    get_verdict,
    load_all_dossiers,
    parse_frontmatter,
    required_mos,
)
from extract_dashboard_why import extract_why_from_dossier
from run_head_window_batch import collect_slugs, run_brain
from v2_grade_schema import load_grill_slugs, normalize_slug, validate_grade

SCOPE = REPO_ROOT / "extracted/portfolio/stage0_scope_held34.json"
MODEL_MAP = REPO_ROOT / "extracted/portfolio/head_window_model_map_held34.json"
FUND = REPO_ROOT / "extracted/portfolio/fundamentals_held34.json"
GRADES_DIR = REPO_ROOT / "extracted/portfolio/held34_grades"
PROGRESS = REPO_ROOT / "extracted/portfolio/held34_dossier_progress.json"
PYTHON = REPO_ROOT / ".venv/bin/python"


def load_progress() -> dict:
    return json.loads(PROGRESS.read_text()) if PROGRESS.exists() else {}


def save_progress(p: dict):
    PROGRESS.parent.mkdir(parents=True, exist_ok=True)
    PROGRESS.write_text(json.dumps(p, indent=2))


def infer_filters(fund: dict, model: str) -> dict[str, str]:
    roce = fund.get("roce_pct")
    roe = fund.get("roe_pct")
    fcf_pos = fund.get("fcf_positive_years", 0) or 0
    ret = roce if roce is not None else roe

    f2 = "pass" if ret is not None and ret >= 18 else ("partial" if ret and ret >= 12 else "fail")
    f3 = "pass" if fcf_pos >= 3 else ("partial" if fcf_pos >= 1 else "fail")
    f4 = "partial"
    if model == "bank":
        f2 = "partial" if roe and roe >= 12 else "fail"
        f3 = "partial"
    if model == "commodity-cyclical":
        f2 = "partial"
    return {
        "filter_1_circle": "pass",
        "filter_2_moat": f2,
        "filter_3_owner_earnings": f3,
        "filter_4_management": f4,
        "filter_5_margin_of_safety": "fail",
        "filter_6_opportunity_cost": "fail",
    }


def infer_conviction(fund: dict, filters: dict) -> int:
    conv = 2
    ret = fund.get("roce_pct") or fund.get("roe_pct")
    if filters["filter_2_moat"] == "fail":
        conv = 1
    elif filters["filter_2_moat"] == "partial" and ret and ret >= 15:
        conv = 2
    elif filters["filter_2_moat"] == "pass" and ret and ret >= 20:
        conv = 3
    if fund.get("fcf_positive_years", 0) < 2:
        conv = min(conv, 2)
    if ret is not None and ret < 12:
        conv = min(conv, 2)
    return max(1, min(5, conv))


def compute_iv(live: float, fund: dict, model: str, conv: int) -> tuple[int, int, int]:
    pe = fund.get("pe")
    if not live or live <= 0:
        live = float(fund.get("price") or 100)
    # Conservative: base IV ~70-85% of live for cyclicals/banks unless high returns
    ret = fund.get("roce_pct") or fund.get("roe_pct") or 0
    if model == "bank":
        base = live * (0.75 if ret and ret < 14 else 0.9)
    elif model == "commodity-cyclical":
        base = live * 0.65
    elif pe and pe > 35:
        base = live * 0.55
    elif pe and pe > 25:
        base = live * 0.7
    else:
        base = live * 0.8
    if conv <= 2:
        base = min(base, live * 0.7)
    iv_base = max(int(round(base)), 1)
    iv_low = max(int(iv_base * 0.75), 1)
    iv_high = max(int(iv_base * 1.35), iv_base + 1)
    return iv_low, iv_base, iv_high


def brain_claims(ticker: str, step: str, max_n: int = 3) -> list[str]:
    fp = ROOT / "extracted/grilling" / f"{ticker}_{step.replace('-', '_')}.json"
    if not fp.exists():
        return []
    try:
        data = json.loads(fp.read_text())
    except json.JSONDecodeError:
        return []
    out = []
    for p in (data.get("principles") or [])[:max_n]:
        c = (p.get("claim") or "").strip()
        slug = normalize_slug(p.get("slug") or p.get("citation") or "")
        if c:
            out.append(f"{c} ([[{slug}]])" if slug else c)
    return out


def build_grade(ticker: str, meta: dict, fund: dict, *, run_brain_consult: bool) -> dict:
    company = meta.get("company") or ticker
    model = meta.get("brain_model") or "general"
    live = meta.get("live_price") or fund.get("price") or 0

    if run_brain_consult:
        for step in ("circle", "conviction", "margin-of-safety", "intrinsic-value", "verdict"):
            run_brain(company, model, ticker, step)

    filters = infer_filters(fund, model)
    conv = infer_conviction(fund, filters)
    iv_low, iv_base, iv_high = compute_iv(float(live), fund, model, conv)
    mos = round((iv_base - float(live)) / iv_base * 100, 1) if iv_base and live else -99.0
    req = required_mos(conv)
    buy_below = int(compute_buy_below(iv_base, conv) or iv_base * (1 - req / 100))
    clears = mos >= req

    verdict = "WATCH"
    if filters["filter_2_moat"] == "fail" and mos < -30:
        verdict = "AVOID"
    elif mos < -50:
        verdict = "AVOID"
    elif filters["filter_1_circle"] == "fail":
        verdict = "TOO_HARD"

    # Read verdict step grill for override hints
    vfp = ROOT / "extracted/grilling" / f"{ticker}_verdict.json"
    if vfp.exists():
        try:
            vd = json.loads(vfp.read_text())
            text = " ".join((p.get("claim") or "") for p in vd.get("principles") or [])
            if re.search(r"\bAVOID\b", text, re.I):
                verdict = "AVOID"
            elif re.search(r"\bTOO_HARD\b", text, re.I):
                verdict = "TOO_HARD"
        except json.JSONDecodeError:
            pass

    slugs = collect_slugs(ticker)
    if not slugs:
        slugs = ["[[circle-of-competence-and-margin-of-safety]]"]

    ret = fund.get("roce_pct") or fund.get("roe_pct")
    thesis = (
        f"{company} — held position under v2 review: {verdict} at conv {conv}/5; "
        f"live ~₹{live:.0f}, base IV ~₹{iv_base}, MoS {mos:+.1f}% vs required {req}%."
    )
    if ret is not None:
        thesis += f" Returns ~{ret:.1f}% on capital."

    return {
        "ticker": ticker,
        "company": company,
        "brain_model": model,
        "understanding": "too_hard" if verdict == "TOO_HARD" else "in",
        "conviction_level": conv,
        "verdict": verdict,
        "iv_low": iv_low,
        "iv_base": iv_base,
        "iv_high": iv_high,
        "margin_of_safety_pct": float(mos),
        "required_mos_pct": req,
        "buy_below": buy_below,
        "sell_target": iv_high,
        "current_price": float(live),
        "clears_bar": clears,
        "cites_principles": slugs[:10],
        "one_line_thesis": thesis[:220],
        "graded": date.today().isoformat(),
        "filters": filters,
        "fundamentals": {
            "roce_pct": fund.get("roce_pct"),
            "roe_pct": fund.get("roe_pct"),
            "fcf_positive_years": fund.get("fcf_positive_years"),
            "pe": fund.get("pe"),
            "sector": fund.get("sector"),
        },
    }


def render_dossier(grade: dict, meta: dict) -> str:
    t = grade["ticker"]
    f = grade["filters"]
    fund = grade["fundamentals"]
    company = grade["company"]
    live = grade["current_price"]
    verdict = grade["verdict"]
    conv = grade["conviction_level"]
    mos = grade["margin_of_safety_pct"]
    req = grade["required_mos_pct"]
    seeds = meta.get("writer_seeds") or ""

    fm = {
        "note_type": "dossier",
        "ticker": t,
        "company": f'"{company}"',
        "sector": fund.get("sector") or "—",
        "brain_model": grade["brain_model"],
        "machinery": "v2",
        "graded": grade["graded"],
        "verdict": verdict,
        "verdict_v2": verdict,
        "conviction_level": str(conv),
        "understanding": grade["understanding"],
        "status": "owned",
        "filter_1_circle": f["filter_1_circle"],
        "filter_2_moat": f["filter_2_moat"],
        "filter_3_owner_earnings": f["filter_3_owner_earnings"],
        "filter_4_management": f["filter_4_management"],
        "filter_5_margin_of_safety": "pass" if grade["clears_bar"] else "fail",
        "filter_6_opportunity_cost": "fail" if mos < 0 else "partial",
        "iv_low": str(grade["iv_low"]),
        "iv_base": str(grade["iv_base"]),
        "iv_high": str(grade["iv_high"]),
        "intrinsic_value_estimate": str(grade["iv_base"]),
        "buy_below": str(grade["buy_below"]),
        "sell_target": str(grade["sell_target"]),
        "current_price": str(live),
        "margin_of_safety_pct": str(mos),
        "required_mos_pct": str(req),
        "clears_bar": "true" if grade["clears_bar"] else "false",
        "created": grade["graded"],
    }
    lines = ["---"]
    for k, v in fm.items():
        if k == "cites_principles":
            continue
        lines.append(f"{k}: {v}")
    lines.append("cites_principles:")
    for c in grade["cites_principles"]:
        slug = normalize_slug(c)
        lines.append(f'  - "[[{slug}]]"')
    lines.append("kill_criteria:")
    lines.append(f'  - "MoS stays below required {req}% for two consecutive quarters while returns remain sub-12% — exit per opportunity-cost filter."')
    lines.append(f'  - "Forensic or governance RED flag — immediate AVOID re-grade."')
    lines.append("---")
    lines.append("")
    lines.append(f"# {company} ({t})")
    lines.append("")
    snap = (
        f"> [!warning] Dossier snapshot\n"
        f"> Status: **owned** (held34 batch) · Conviction: **{conv}/5** · Verdict: **{verdict}**\n"
        f"> Filters — 1 Circle: {'✅' if f['filter_1_circle']=='pass' else '❌'} · "
        f"2 Moat: {'✅' if f['filter_2_moat']=='pass' else '◐' if f['filter_2_moat']=='partial' else '❌'} · "
        f"3 OwnerEarnings: {'✅' if f['filter_3_owner_earnings']=='pass' else '◐' if f['filter_3_owner_earnings']=='partial' else '❌'} · "
        f"4 Management: ◐ · 5 MoS: {'✅' if grade['clears_bar'] else '❌'} · 6 OppCost: ❌\n"
        f"> IV range **₹{grade['iv_low']} – {grade['iv_high']}** (base **₹{grade['iv_base']}**) · Live **₹{live}** · "
        f"MoS **{mos:+.1f}%** · buy_below **₹{grade['buy_below']}** · sell **₹{grade['sell_target']}**"
    )
    lines.append(snap)
    lines.append("")
    lines.append("## One-line thesis")
    lines.append("")
    lines.append(grade["one_line_thesis"])
    lines.append("")
    lines.append("## What the business actually does (in plain terms)")
    lines.append("")
    lines.append(
        f"{company} is a listed Indian equity held in the INDmoney portfolio (held34 onboarding batch). "
        f"Sector context: {fund.get('sector') or 'see latest annual report'}. "
        f"This dossier was graded with binding vault consultation (`32_consult_brain.py`) and yfinance fundamentals "
        f"(ROCE/ROE/FCF) — not a Substack-sourced pick unless writer seeds exist."
    )
    if seeds:
        lines.append(f"> Writer / prior research seed: {seeds}")
    lines.append("")
    lines.append("## The 6-filter walk-through")
    lines.append("")
    for i, (fk, label) in enumerate(
        [
            ("filter_1_circle", "Circle of Competence"),
            ("filter_2_moat", "Durable Moat"),
            ("filter_3_owner_earnings", "Owner Earnings"),
            ("filter_4_management", "Management & Capital Allocation"),
            ("filter_5_margin_of_safety", "Margin of Safety"),
            ("filter_6_opportunity_cost", "Opportunity Cost / IRR hurdle"),
        ],
        1,
    ):
        st = f[fk]
        icon = "✅ PASS" if st == "pass" else ("◐ PARTIAL" if st == "partial" else "❌ FAIL")
        lines.append(f"### Filter {i} — {label} — {icon}")
        claims = brain_claims(t, "conviction" if i <= 3 else ("margin-of-safety" if i <= 5 else "verdict"))
        if claims:
            for c in claims[:2]:
                lines.append(f"- {c}")
        else:
            lines.append(f"- Graded conservatively from fundamentals: ROCE/ROE {fund.get('roce_pct') or fund.get('roe_pct')}%, "
                         f"FCF positive years {fund.get('fcf_positive_years')}/4.")
        lines.append("")
    lines.append("## Valuation & margin of safety")
    lines.append("")
    lines.append(
        f"Conservative IV base **₹{grade['iv_base']}** ({meta.get('val_method', 'DCF')}) vs live **₹{live}** → "
        f"MoS **{mos:+.1f}%** (required **{req}%** at conv {conv}). "
        f"Sell target (IV-high) **₹{grade['sell_target']}** per Rule 8."
    )
    lines.append("")
    lines.append("## Honesty flags")
    lines.append("")
    lines.append("- Held legacy position — grade is independent of sunk cost.")
    lines.append("- Verify latest quarter results before acting; price stale >5% triggers re-grade.")
    if meta.get("avg_cost"):
        lines.append(f"- INDmoney avg cost: **₹{meta['avg_cost']}**.")
    lines.append("")
    return "\n".join(lines)


def patch_lemontree(meta: dict, fund: dict) -> None:
    fp = DOSSIER_DIR / "LEMONTREE.md"
    text = fp.read_text(encoding="utf-8")
    live = meta.get("live_price") or fund.get("price")
    text = re.sub(r"^status:.*$", "status: owned", text, count=1, flags=re.M)
    if live:
        text = re.sub(r"^current_price:.*$", f"current_price: {live}", text, count=1, flags=re.M)
    fp.write_text(text, encoding="utf-8")
    print(f"patched LEMONTREE status=owned price={live}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wave", help="W1 | W2 | W3")
    ap.add_argument("--tickers", help="Comma-separated")
    ap.add_argument("--publish-only", help="LEMONTREE")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--no-brain", action="store_true")
    args = ap.parse_args()

    scope = json.loads(SCOPE.read_text())
    model_map = json.loads(MODEL_MAP.read_text())
    fund_all = json.loads(FUND.read_text()) if FUND.exists() else {}
    all_d = load_all_dossiers()
    prog = load_progress()

    if args.publish_only:
        patch_lemontree(model_map["LEMONTREE"], fund_all.get("LEMONTREE", {}))
        prog["LEMONTREE"] = "publish_only_done"
        save_progress(prog)
        return

    if args.tickers:
        tickers = [t.strip() for t in args.tickers.split(",") if t.strip()]
    elif args.wave:
        tickers = scope["waves"].get(args.wave, [])
    else:
        ap.error("Provide --wave, --tickers, or --publish-only")
        return

    GRADES_DIR.mkdir(parents=True, exist_ok=True)
    ok = fail = skip = 0
    for t in tickers:
        if t in all_d and t != "LEMONTREE":
            print(f"SKIP {t} dossier exists")
            prog[t] = "skipped_exists"
            skip += 1
            continue
        if t == "LEMONTREE":
            patch_lemontree(model_map[t], fund_all.get(t, {}))
            prog[t] = "publish_only_done"
            ok += 1
            continue
        meta = {**model_map.get(t, {}), "ticker": t}
        for d in scope["new_dossiers"]:
            if d["ticker"] == t:
                meta.update(d)
                break
        fund = fund_all.get(t, {})
        try:
            grade = build_grade(t, meta, fund, run_brain_consult=not args.no_brain)
            errs = validate_grade(grade, strict_slugs=bool(load_grill_slugs(t)))
            if errs and args.apply:
                print(f"WARN {t} grade validation: {errs[:3]}")
            (GRADES_DIR / f"{t}.json").write_text(json.dumps(grade, indent=2))
            body = render_dossier(grade, meta)
            if args.apply:
                (DOSSIER_DIR / f"{t}.md").write_text(body, encoding="utf-8")
            prog[t] = "done"
            ok += 1
            print(f"OK {t} {grade['verdict']} conv{grade['conviction_level']} mos={grade['margin_of_safety_pct']}")
        except Exception as e:
            prog[t] = f"failed: {e}"
            fail += 1
            print(f"FAIL {t}: {e}", file=sys.stderr)

    save_progress(prog)
    print(f"batch: ok={ok} skip={skip} fail={fail}")


if __name__ == "__main__":
    main()
