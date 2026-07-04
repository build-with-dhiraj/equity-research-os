#!/usr/bin/env python3
"""Audit dossiers for v2 ranking metadata completeness (dashboard scope)."""
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

from sheet_config import node_sheet_vars  # noqa: E402

import json
import re
import subprocess
from pathlib import Path

OUT = REPO_ROOT / "extracted/portfolio/dossier_v2_metadata_audit_20260619.json"

VALID_VERDICTS = {"FOREVER", "COMPOUND", "WATCH", "AVOID", "TOO_HARD"}
GDRIVE = BRIDGE

# Fields required for automated v2 rank (build_consolidation_publish.py)
RANK_REQUIRED = [
    ("verdict", "verdict or verdict_v2 (5-tier)"),
    ("conviction", "conviction_level, conviction_v2, or conviction (1-5)"),
    ("margin_of_safety_pct", "margin_of_safety_pct (MoS sort key)"),
]

# Full v2 publish / sheet row (Stage 3 output)
V2_FULL = [
    ("verdict", "verdict or verdict_v2"),
    ("conviction", "conviction field"),
    ("margin_of_safety_pct", "margin_of_safety_pct"),
    ("buy_below", "buy_below"),
    ("iv_base", "iv_base or intrinsic_value_estimate"),
    ("iv_high", "iv_high, intrinsic_value_high, or sell_target"),
    ("required_mos_pct", "required_mos_pct"),
    ("current_price", "current_price"),
]

RANKING_HELPERS = {
    "verdict": ["verdict", "verdict_v2"],
    "conviction": ["conviction_level", "conviction_v2", "conviction"],
    "margin_of_safety_pct": ["margin_of_safety_pct", "margin_of_safety"],
    "buy_below": ["buy_below", "buy_below_v2"],
    "iv_base": ["iv_base", "intrinsic_value_estimate"],
    "iv_high": ["iv_high", "intrinsic_value_high", "sell_target", "sell"],
    "required_mos_pct": ["required_mos_pct", "required_margin_of_safety_pct"],
    "current_price": ["current_price"],
}


def fetch_dashboard():
    node = node_sheet_vars(bridge=GDRIVE) + """
import { google } from 'googleapis'; import { readFileSync } from 'fs';
const c=JSON.parse(readFileSync('credentials.json'));
const auth=new google.auth.OAuth2(c.client_id,c.client_secret);
auth.setCredentials({refresh_token:c.refresh_token});
const sheets=google.sheets({version:'v4',auth});
const g=await sheets.spreadsheets.values.get({
  spreadsheetId:SS,
  range:`'${TAB}'!A4:M300`,
  valueRenderOption:'UNFORMATTED_VALUE'
});
console.log(JSON.stringify(g.data.values||[]));
"""
    raw = subprocess.check_output(["node", "-e", node], cwd=GDRIVE, text=True)
    rows = json.loads(raw)
    out = {}
    for r in rows:
        if not r or len(r) < 2 or not r[1]:
            continue
        t = r[1]
        if t in out:
            continue
        out[t] = {
            "rank": int(float(r[0])),
            "sheet_verdict": (r[3] if len(r) > 3 else "").upper().strip(),
            "sheet_conv": int(float(r[12])) if len(r) > 12 and r[12] != "" else None,
        }
    return out


def parse_fm(text: str) -> dict:
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    if not m:
        return {}
    fm = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k = k.strip()
        v = v.strip().strip('"')
        if v.startswith("[") and v.endswith("]"):
            continue
        fm[k] = v
    return fm


def first_val(fm: dict, keys: list):
    for k in keys:
        if k in fm and fm[k] not in ("", "null", "None"):
            return fm[k], k
    return None, None


def normalize_verdict(fm: dict) -> tuple[str | None, str | None]:
    v, src = first_val(fm, ["verdict", "verdict_v2"])
    if v:
        v = v.upper().strip()
        if v in VALID_VERDICTS:
            return v, src
        return None, src  # invalid e.g. status word in verdict field
    # Legacy: status field is NOT v2 verdict
    status = fm.get("status", "").lower()
    if status in ("avoid", "owned", "watch", "watching", "watchlist", "graded"):
        return None, f"status:{status}"
    return None, None


def numeric_ok(v) -> bool:
    if v is None:
        return False
    if isinstance(v, (int, float)):
        return True
    s = str(v).strip()
    if not s or s.lower() in ("null", "none"):
        return False
    # reject prose IV
    if any(c.isalpha() for c in s.replace("e", "").replace("E", "").replace(".", "").replace("-", "")):
        if not re.match(r"^-?\d+(\.\d+)?$", s.replace(",", "")):
            return False
    try:
        float(s.replace(",", ""))
        return True
    except ValueError:
        return False


def audit_dossier(ticker: str, fm: dict, body: str) -> dict:
    missing_rank = []
    missing_full = []
    present = {}

    for logical, _ in RANK_REQUIRED:
        val, src = first_val(fm, RANKING_HELPERS[logical])
        if logical == "verdict":
            vnorm, vsrc = normalize_verdict(fm)
            if vnorm:
                present["verdict"] = vnorm
                present["verdict_src"] = vsrc
            else:
                missing_rank.append(
                    "verdict" if not vsrc else f"verdict (has legacy {vsrc}, not 5-tier verdict/verdict_v2)"
                )
            continue
        if logical == "conviction":
            val, src = first_val(fm, RANKING_HELPERS["conviction"])
            if val is not None and str(val).isdigit() or (val and numeric_ok(val) and 1 <= float(str(val).replace(",", "")) <= 5):
                present["conviction"] = int(float(str(val).replace(",", "")))
                present["conviction_src"] = src
            else:
                missing_rank.append("conviction (conviction_level / conviction_v2 / conviction)")
            continue
        if logical == "margin_of_safety_pct":
            val, src = first_val(fm, RANKING_HELPERS["margin_of_safety_pct"])
            if numeric_ok(val):
                present["margin_of_safety_pct"] = float(str(val).replace(",", ""))
            else:
                missing_rank.append("margin_of_safety_pct")
            continue

    for logical, _ in V2_FULL:
        if logical in ("verdict", "conviction", "margin_of_safety_pct"):
            continue
        val, src = first_val(fm, RANKING_HELPERS[logical])
        if logical == "iv_base" and val and not numeric_ok(val):
            missing_full.append(f"{logical} (non-numeric: {str(val)[:40]}...)")
        elif val is not None and (logical != "iv_base" or numeric_ok(val)):
            if numeric_ok(val):
                present[logical] = float(str(val).replace(",", ""))
            else:
                present[logical] = val
        else:
            missing_full.append(logical)

    machinery = fm.get("machinery", "")
    has_filters = any(k.startswith("filter_") for k in fm)
    has_status = "status" in fm and "verdict" not in fm and "verdict_v2" not in fm
    has_one_line = bool(re.search(r"## One-line thesis", body))

    if not missing_rank and not missing_full:
        tier = "v2_complete"
    elif not missing_rank:
        tier = "v2_rank_ok_publish_thin"
    elif has_filters and has_status:
        tier = "legacy_6filter"
    elif fm.get("verdict") or fm.get("verdict_v2"):
        tier = "v2_partial"
    elif fm.get("machinery") == "v2":
        tier = "v2_body_only"
    else:
        tier = "legacy_or_unknown"

    return {
        "ticker": ticker,
        "tier": tier,
        "machinery": machinery or None,
        "graded": fm.get("graded") or fm.get("created"),
        "missing_rank_fields": missing_rank,
        "missing_publish_fields": missing_full,
        "present": present,
        "legacy_status": fm.get("status"),
        "has_6_filters": has_filters,
        "has_one_line_thesis": has_one_line,
        "rankable": len(missing_rank) == 0,
    }


def main():
    dashboard = fetch_dashboard()
    # Index dossiers by ticker
    by_ticker = {}
    for fp in DOSSIER_DIR.glob("*.md"):
        text = fp.read_text(encoding="utf-8", errors="ignore")
        fm = parse_fm(text)
        t = fm.get("ticker") or fp.stem
        by_ticker[t] = audit_dossier(t, fm, text)

    dashboard_audits = []
    for t, sheet in sorted(dashboard.items(), key=lambda x: x[1]["rank"]):
        d = by_ticker.get(t)
        if not d:
            dashboard_audits.append(
                {
                    "ticker": t,
                    "on_dashboard": True,
                    "tier": "NO_DOSSIER",
                    "rankable": False,
                    "sheet_verdict": sheet["sheet_verdict"],
                    "sheet_conv": sheet["sheet_conv"],
                }
            )
            continue
        entry = {**d, "on_dashboard": True, "dashboard_rank": sheet["rank"]}
        entry["sheet_verdict"] = sheet["sheet_verdict"]
        entry["sheet_conv"] = sheet["sheet_conv"]
        dv = d["present"].get("verdict")
        if dv and sheet["sheet_verdict"] and dv != sheet["sheet_verdict"]:
            entry["sheet_dossier_verdict_drift"] = {
                "sheet": sheet["sheet_verdict"],
                "dossier": dv,
            }
        dc = d["present"].get("conviction")
        if dc is not None and sheet["sheet_conv"] is not None and dc != sheet["sheet_conv"]:
            entry["sheet_dossier_conv_drift"] = {
                "sheet": sheet["sheet_conv"],
                "dossier": dc,
            }
        dashboard_audits.append(entry)

    not_rankable = [a for a in dashboard_audits if not a.get("rankable")]
    legacy = [a for a in dashboard_audits if a.get("tier") == "legacy_6filter"]
    partial = [a for a in dashboard_audits if a.get("tier") in ("v2_partial", "v2_body_only", "v2_rank_ok_publish_thin")]
    complete = [a for a in dashboard_audits if a.get("tier") == "v2_complete"]
    drift = [a for a in dashboard_audits if "sheet_dossier_verdict_drift" in a or "sheet_dossier_conv_drift" in a]

    summary = {
        "dashboard_count": len(dashboard),
        "v2_complete": len(complete),
        "v2_rank_ok_publish_thin": len([a for a in dashboard_audits if a.get("tier") == "v2_rank_ok_publish_thin"]),
        "legacy_6filter": len(legacy),
        "v2_partial": len([a for a in dashboard_audits if a.get("tier") == "v2_partial"]),
        "v2_body_only": len([a for a in dashboard_audits if a.get("tier") == "v2_body_only"]),
        "not_rankable_on_dashboard": len(not_rankable),
        "sheet_dossier_drift": len(drift),
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(
            {"summary": summary, "not_rankable": not_rankable, "legacy_6filter": legacy, "drift": drift, "all": dashboard_audits},
            indent=2,
        )
    )

    print("=== DOSSIER v2 METADATA AUDIT (Action Dashboard scope) ===\n")
    print(json.dumps(summary, indent=2))
    print(f"\nFull report: {OUT}\n")

    print(f"NOT RANKABLE — missing verdict and/or conviction and/or MoS ({len(not_rankable)}):")
    for a in sorted(not_rankable, key=lambda x: x.get("dashboard_rank", 999)):
        miss = ", ".join(a.get("missing_rank_fields", ["NO_DOSSIER"]))
        sv = a.get("sheet_verdict", "?")
        print(f"  #{a.get('dashboard_rank','?'):>3} {a['ticker']:12} sheet={sv:8} tier={a.get('tier')}  missing: {miss}")

    print(f"\nSHEET ↔ DOSSIER DRIFT ({len(drift)}):")
    for a in drift:
        parts = []
        if "sheet_dossier_verdict_drift" in a:
            d = a["sheet_dossier_verdict_drift"]
            parts.append(f"verdict sheet={d['sheet']} dossier={d['dossier']}")
        if "sheet_dossier_conv_drift" in a:
            d = a["sheet_dossier_conv_drift"]
            parts.append(f"conv sheet={d['sheet']} dossier={d['dossier']}")
        print(f"  {a['ticker']:12}  {' | '.join(parts)}")

    print(f"\nLEGACY 6-FILTER (status, no verdict field) — {len(legacy)} on dashboard:")
    tickers = [a["ticker"] for a in sorted(legacy, key=lambda x: x.get("dashboard_rank", 999))]
    for i in range(0, len(tickers), 8):
        print("  " + ", ".join(tickers[i : i + 8]))


if __name__ == "__main__":
    main()
