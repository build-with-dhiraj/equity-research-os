#!/usr/bin/env python3
"""Run 8-agent MF pipeline on saved IndMoney MCP outputs."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MF_DIR = ROOT / "extracted" / "mf"
AGENT_TOOLS = Path("/Users/Dhiraj/.cursor/projects/Users-pw-invest/agent-tools")
STOCK_FILE = AGENT_TOOLS / "93f69f2b-f977-4057-ad39-5055dddb0420.txt"
FUND_FILES = [
    AGENT_TOOLS / "8103259b-0d74-4e36-9a14-f671544458a5.txt",
    AGENT_TOOLS / "cc62dee7-6e6b-4a66-bd5b-c24f0bfa88e9.txt",
]
HOLDINGS_RAW = MF_DIR / "_mcp_holdings_raw.json"
SIPS_RAW = MF_DIR / "_mcp_sips_raw.json"


def save_mcp_payload(payload: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2))

WEIGHTS = {"M1": 0.20, "M2": 0.15, "M3": 0.20, "M4": 0.20, "M5": 0.18, "M6": 0.07}

CATEGORY_MAP = {
    "small-cap": "Small-Cap",
    "flexi-cap": "Flexi Cap",
    "mid-cap": "Mid-Cap",
    "value": "Value",
    "sectoral/thematic": "Sectoral",
    "index funds": "Index",
    "global": "Global",
    "equity - other": "Thematic",
    "sector - healthcare": "Healthcare",
}


def load_json(path: Path) -> dict:
    return json.loads(path.read_text())


def consolidate_holdings(rows: list[dict]) -> list[dict]:
    by_code: dict[str, dict] = {}
    for h in rows:
        code = str(h["investment_code"])
        if code not in by_code:
            by_code[code] = {
                "code": code,
                "scheme": h["investment"],
                "assetclass_l2": h.get("assetclass_l2", "Equity"),
                "market_value": 0.0,
                "invested_amount": 0.0,
                "folios": 0,
                "pnl_per": 0.0,
                "broker": h.get("broker", "INDmoney"),
            }
        by_code[code]["market_value"] += h.get("market_value", 0)
        by_code[code]["invested_amount"] += h.get("invested_amount", 0)
        by_code[code]["folios"] += 1
    out = []
    for v in by_code.values():
        inv = v["invested_amount"]
        mv = v["market_value"]
        v["total_pnl"] = mv - inv
        v["pnl_per"] = ((mv - inv) / inv * 100) if inv else 0
        v["tier"] = (
            "Tier 1" if mv >= 100_000 else "Tier 2" if mv >= 25_000 else "Tier 3" if mv >= 5_000 else "Tracker"
        )
        out.append(v)
    return sorted(out, key=lambda x: -x["market_value"])


def parse_rank(rank_str: str) -> tuple[int, int] | None:
    if not rank_str or rank_str == "--":
        return None
    m = re.match(r"(\d+)/(\d+)", str(rank_str))
    return (int(m.group(1)), int(m.group(2))) if m else None


def rank_score(rank_str: str) -> float:
    parsed = parse_rank(rank_str)
    if not parsed:
        return 3.0
    pos, total = parsed
    pct = pos / total
    if pct <= 0.25:
        return 5.0
    if pct <= 0.5:
        return 4.0
    if pct <= 0.75:
        return 3.0
    if pct <= 0.9:
        return 2.0
    return 1.0


def score_m1(fd: dict) -> float:
    ir = fd.get("ind_ranking") or {}
    perf = ir.get("performance_score", 0.5)
    risk = ir.get("risk_score", 0.5)
    base = 2 + perf * 2 + (1 - abs(risk - 0.5)) * 1
    return min(5.0, max(1.0, round(base, 1)))


def score_m2(fd: dict) -> float:
    ir = fd.get("ind_ranking") or {}
    cr = ir.get("cost_rank", 5)
    er = fd.get("expense_ratio", 1.0)
    if cr == 1:
        s = 5.0
    elif cr <= 3:
        s = 4.0
    elif cr <= 8:
        s = 3.0
    else:
        s = 2.0
    if er > 1.0:
        s -= 1.0
    return max(1.0, min(5.0, s))


def score_m3(fp: dict, fd: dict) -> float:
    scores = []
    for horizon in ("3Y", "5Y", "1Y"):
        cat = fp.get("category_returns", {}).get(horizon)
        ret = fp.get("returns", {}).get(horizon) or fd.get("returns", {}).get(horizon)
        if cat is not None and ret is not None:
            diff = ret - cat
            if diff > 5:
                scores.append(5.0)
            elif diff > 2:
                scores.append(4.0)
            elif diff > -2:
                scores.append(3.0)
            elif diff > -5:
                scores.append(2.0)
            else:
                scores.append(1.0)
    if not scores:
        return rank_score((fp.get("category_rank") or {}).get("3Y", ""))
    return round(sum(scores) / len(scores), 1)


def top_holdings(data: dict) -> list[str]:
    holds = (data.get("holdings") or {}).get("holdings") or []
    names = []
    for block in holds:
        for h in block.get("holds", []):
            n = h.get("name", "")
            if n:
                names.append(n)
    return names[:10]


def normalize_stock_name(name: str) -> str:
    return re.sub(r"\s+(Ltd|Limited|Inc)\.?$", "", name, flags=re.I).strip().lower()


def load_direct_stocks() -> dict[str, float]:
    raw = load_json(STOCK_FILE)
    stocks = {}
    for h in raw.get("holdings", []):
        mv = h.get("market_value", 0) or 0
        if mv > 0:
            stocks[normalize_stock_name(h["investment"])] = mv
    return stocks


def overlap_pct(mf_names: list[str], stocks: dict[str, float]) -> tuple[float, list[str]]:
    if not mf_names:
        return 0.0, []
    hits = []
    for n in mf_names:
        key = normalize_stock_name(n)
        if key in stocks and stocks[key] >= 5000:
            hits.append(n)
    return len(hits) / len(mf_names), hits


def score_m4(hits: list[str], overlap: float) -> float:
    if overlap >= 0.5:
        return 1.5
    if overlap >= 0.3:
        return 2.5
    if overlap >= 0.2:
        return 3.0
    if overlap >= 0.1:
        return 3.5
    return 4.5 if hits else 4.0


def score_m5(
    code: str,
    category: str,
    mv: float,
    mf_book: float,
    overlap: float,
    dup_groups: dict[str, list[str]],
    sip_amt: float,
) -> float:
    s = 3.0
    cat_l = category.lower()
    # duplication penalty
    for grp, codes in dup_groups.items():
        if code in codes and len(codes) > 1:
            s -= 1.0
            break
    if overlap >= 0.35:
        s -= 1.5
    elif overlap >= 0.2:
        s -= 0.8
    if mv < 5000:
        s -= 1.0
    if mv / mf_book > 0.25:
        s -= 0.3
    if "global" in cat_l or "greater china" in cat_l or "us tech" in cat_l:
        s -= 0.5  # sprawl — adjusted in global sleeve
    if sip_amt >= 2000 and mv >= 25000:
        s += 0.5
    return max(1.0, min(5.0, round(s, 1)))


def score_m6(fp: dict, pnl_per: float) -> float:
    r1y = fp.get("returns", {}).get("1Y", 0)
    if pnl_per < -8:
        return 1.5
    if pnl_per < -4:
        return 2.5
    if r1y and r1y > 15:
        return 2.0
    if r1y and r1y > 5:
        return 3.5
    return 3.0


def verdict(score: float) -> str:
    if score >= 75:
        return "Core hold"
    if score >= 60:
        return "Hold"
    if score >= 45:
        return "Trim candidate"
    return "Exit candidate"


def action_for(
    verdict: str, code: str, category: str, overlap: float, dup_groups: dict, sip: float, pnl: float
) -> str:
    actions = []
    if verdict == "Exit candidate":
        actions.append("Switch/consolidate")
    elif verdict == "Trim candidate":
        actions.append("Stop new SIP")
    for grp, codes in dup_groups.items():
        if code in codes and len(codes) > 1 and code != codes[0]:
            actions.append(f"Merge into {codes[0]}")
    if overlap >= 0.3:
        actions.append("Overlap with direct book")
    if sip and verdict in ("Trim candidate", "Exit candidate"):
        actions.append(f"Cancel Rs {sip:,.0f}/mo SIP")
    if pnl < -8:
        actions.append("Tax-loss harvest review")
    if not actions:
        if verdict == "Core hold":
            return "Continue SIP"
        return "Monitor"
    return "; ".join(actions)


def build_dup_groups(consolidated: list[dict]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = defaultdict(list)
    for h in consolidated:
        name = h["scheme"].lower()
        code = h["code"]
        if "small cap" in name or "smallcap" in name:
            groups["small_cap"].append(code)
        if "psu" in name or "bharat 22" in name:
            groups["psu"].append(code)
        if "healthcare" in name or "pharma" in name or " p.h.d" in name or "phd" in name:
            groups["healthcare"].append(code)
        if "greater china" in name or "china" in name:
            groups["china"].append(code)
        if "infrastructure" in name or "transport" in name or "logistics" in name:
            groups["infra_logistics"].append(code)
        if "global" in name or "us tech" in name or "asia pacific" in name or "emerging market" in name:
            groups["global_fof"].append(code)
        if "flexi cap" in name or "flexi-cap" in name:
            groups["flexi"].append(code)
        if "value" in name:
            groups["value"].append(code)
    for k in groups:
        groups[k] = sorted(groups[k], key=lambda c: -next(x["market_value"] for x in consolidated if x["code"] == c))
    return dict(groups)


def main():
    MF_DIR.mkdir(parents=True, exist_ok=True)
    (MF_DIR / "mf_enriched").mkdir(exist_ok=True)

    raw_h = load_json(HOLDINGS_RAW)
    raw_s = load_json(SIPS_RAW)
    consolidated = consolidate_holdings(raw_h["holdings"])
    mf_total = sum(h["market_value"] for h in consolidated)

    mf_book = {
        "as_of": str(date.today()),
        "source": "indmoney_mcp",
        "folio_rows": len(raw_h["holdings"]),
        "unique_schemes": len(consolidated),
        "total_market_value": mf_total,
        "total_invested": sum(h["invested_amount"] for h in consolidated),
        "holdings": consolidated,
    }
    (MF_DIR / "mf_book.json").write_text(json.dumps(mf_book, indent=2))

    # SIP map by fund_id
    sip_map: dict[str, float] = defaultdict(float)
    sip_details = []
    for entry in raw_s.get("mf_sips", []):
        for s in entry.get("active_sips", []):
            fid = str(s.get("fund_id", ""))
            amt = s.get("amount", 0) or 0
            sip_map[fid] += amt
            sip_details.append({"fund_id": fid, "name": entry["name"], "amount": amt, "start": s.get("sip_start_date")})

    # Load fund details
    funds: dict[str, dict] = {}
    for fp in FUND_FILES:
        if not fp.exists():
            continue
        blob = load_json(fp)
        for item in blob.get("data", []):
            fid = str(item["fund_id"])
            funds[fid] = item["data"]

    stocks = load_direct_stocks()
    dup_groups = build_dup_groups(consolidated)

    # Agent 2: enriched per fund
    for fid, data in funds.items():
        slug = re.sub(r"[^a-z0-9]+", "_", (data.get("fund_detail") or {}).get("name", fid).lower())[:60]
        (MF_DIR / "mf_enriched" / f"{fid}_{slug}.json").write_text(json.dumps(data, indent=2))

    # Agent 3: holdings quality
    hq = []
    for h in consolidated[:20]:
        data = funds.get(h["code"], {})
        names = top_holdings(data)
        ov, hits = overlap_pct(names, stocks)
        hq.append({"code": h["code"], "scheme": h["scheme"], "top10": names, "overlap_pct": round(ov * 100, 1), "overlap_hits": hits})
    (MF_DIR / "mf_holdings_quality.json").write_text(json.dumps(hq, indent=2))

    # Agent 4: overlap matrix
    overlap_matrix = {"direct_stocks": len(stocks), "pairs": []}
    for h in consolidated:
        data = funds.get(h["code"], {})
        names = top_holdings(data)
        ov, hits = overlap_pct(names, stocks)
        if ov >= 0.15 or hits:
            overlap_matrix["pairs"].append(
                {"code": h["code"], "scheme": h["scheme"], "value": h["market_value"], "overlap_pct": round(ov * 100, 1), "stocks": hits}
            )
    for grp, codes in dup_groups.items():
        if len(codes) > 1:
            overlap_matrix.setdefault("mf_duplication", []).append({"group": grp, "codes": codes})
    (MF_DIR / "overlap_matrix.json").write_text(json.dumps(overlap_matrix, indent=2))

    # Agent 5: category benchmarks
    cat_bench = []
    for h in consolidated:
        data = funds.get(h["code"], {})
        fd = data.get("fund_detail") or {}
        fp = data.get("fund_performance") or {}
        cat_bench.append(
            {
                "code": h["code"],
                "scheme": h["scheme"],
                "category": fd.get("category"),
                "rank_3y": (fp.get("category_rank") or {}).get("3Y"),
                "rank_1y": (fp.get("category_rank") or {}).get("1Y"),
                "return_3y": fd.get("returns", {}).get("3Y"),
                "cat_return_3y": fp.get("category_returns", {}).get("3Y"),
            }
        )
    (MF_DIR / "category_benchmarks.json").write_text(json.dumps(cat_bench, indent=2))

    # Agent 6: cost & SIP audit
    cost_audit = {"total_monthly_sip": sum(sip_map.values()), "sip_count": len(sip_details), "funds": []}
    for h in consolidated:
        data = funds.get(h["code"], {})
        fd = data.get("fund_detail") or {}
        cost_audit["funds"].append(
            {
                "code": h["code"],
                "scheme": h["scheme"],
                "expense_ratio": fd.get("expense_ratio"),
                "cost_rank": (fd.get("ind_ranking") or {}).get("cost_rank"),
                "monthly_sip": sip_map.get(h["code"], 0),
                "value": h["market_value"],
                "plan": "Direct",
            }
        )
    cost_audit["funds"].sort(key=lambda x: -x.get("monthly_sip", 0))
    (MF_DIR / "cost_audit.json").write_text(json.dumps(cost_audit, indent=2))

    # Agent 7: debt sleeve
    debt = [h for h in consolidated if "debt" in h.get("assetclass_l2", "").lower() or "liquid" in h["scheme"].lower()]
    (MF_DIR / "debt_sleeve.json").write_text(
        json.dumps({"count": len(debt), "total_value": sum(d["market_value"] for d in debt), "funds": debt, "note": "No dedicated debt/liquid MF sleeve; Rs 1.56L in STOCK_WALLET"}, indent=2)
    )

    # Agent 8: global sleeve
    global_funds = [h for h in consolidated if h.get("assetclass_l2") == "Global Equity"]
    global_mv = sum(g["market_value"] for g in global_funds)
    etf_global = sum(v for k, v in stocks.items() if "etf" in k or "fang" in k or "s&p" in k or "nasdaq" in k)
    (MF_DIR / "global_sleeve.json").write_text(
        json.dumps(
            {
                "mf_global_count": len(global_funds),
                "mf_global_value": global_mv,
                "mf_global_pct_of_mf_book": round(global_mv / mf_total * 100, 1),
                "etf_global_estimate": etf_global,
                "combined_global": global_mv + etf_global,
                "funds": [{"code": g["code"], "scheme": g["scheme"], "value": g["market_value"]} for g in global_funds],
                "recommendation": "Consolidate 10+ intl FOFs to 2-3 sleeves; prefer Mirae ETFs for US exposure",
            },
            indent=2,
        )
    )

    # Score all consolidated schemes
    scores_out = []
    for h in consolidated:
        data = funds.get(h["code"], {})
        fd = data.get("fund_detail") or {}
        fp = data.get("fund_performance") or {}
        names = top_holdings(data)
        ov, hits = overlap_pct(names, stocks)
        cat = fd.get("category", h.get("assetclass_l2", ""))
        sip = sip_map.get(h["code"], 0)

        factor_scores = {
            "M1": score_m1(fd),
            "M2": score_m2(fd),
            "M3": score_m3(fp, fd),
            "M4": score_m4(hits, ov),
            "M5": score_m5(h["code"], cat, h["market_value"], mf_total, ov, dup_groups, sip),
            "M6": score_m6(fp, h["pnl_per"]),
        }
        blended = sum(factor_scores[k] * WEIGHTS[k] for k in WEIGHTS) * 20
        v = verdict(blended)
        act = action_for(v, h["code"], cat, ov, dup_groups, sip, h["pnl_per"])

        scores_out.append(
            {
                "code": h["code"],
                "scheme": h["scheme"],
                "value": round(h["market_value"]),
                "pnl_per": round(h["pnl_per"], 1),
                "category": cat,
                **factor_scores,
                "score": round(blended, 1),
                "verdict": v,
                "action": act,
                "monthly_sip": sip,
                "overlap_pct": round(ov * 100, 1),
            }
        )

    (MF_DIR / "_mf_principles_scores.json").write_text(json.dumps(scores_out, indent=2))

    # Portfolio gates
    sc_mf = sum(h["market_value"] for h in consolidated if "small" in h["scheme"].lower())
    gates = {
        "mf_book": mf_total,
        "scheme_count": len(consolidated),
        "small_cap_mf_value": sc_mf,
        "small_cap_mf_pct_of_mf": round(sc_mf / mf_total * 100, 1),
        "global_mf_value": global_mv,
        "monthly_sip_total": cost_audit["total_monthly_sip"],
        "gates_triggered": [],
    }
    if sc_mf / mf_total > 0.35:
        gates["gates_triggered"].append("CAP_BUCKET: small-cap MF >35% of MF book — freeze new small-cap SIPs")
    if global_mv / mf_total > 0.28:
        gates["gates_triggered"].append("GLOBAL: intl FOF >28% of MF — consolidate")
    if len(consolidated) > 15:
        gates["gates_triggered"].append("FRAGMENTATION: 37 schemes — target 8-12")
    (MF_DIR / "portfolio_gates.json").write_text(json.dumps(gates, indent=2))

    print(f"MF book: Rs {mf_total:,.0f} across {len(consolidated)} schemes")
    print(f"Scored {len(scores_out)} schemes; enriched {len(funds)} with fund details")
    print(f"Monthly SIPs: Rs {cost_audit['total_monthly_sip']:,.0f}")
    print(f"Gates: {gates['gates_triggered']}")
    return scores_out, mf_book, gates


if __name__ == "__main__":
    main()
