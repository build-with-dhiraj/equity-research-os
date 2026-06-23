#!/usr/bin/env python3
"""
73_refresh_held_universe.py — refresh the tracked held-universe snapshot.

WHY THIS EXISTS
  The News & Results Refresh Loop must sweep the REAL held set (~90 single stocks),
  not the ~10-20 names that happen to have a positions/*.md file or a `status: owned`
  dossier flag. The canonical source of truth for "what do I actually hold" is the live
  INDmoney portfolio (networth_holdings, asset_type=IND_STOCK) — but:
    * INDmoney is an MCP tool (Claude-side); a pure-python cron cannot call it, and we
      do NOT want a live portfolio call on every scheduled loop run.
    * the INDmoney payload carries `investment` (full company name) + `investment_code`
      (an internal INDS##### code), NOT the clean NSE ticker the loop keys on.

  So this script turns a SAVED INDmoney holdings dump into a small, tracked snapshot
  (data/manifests/held_universe.json) that the loop's resolver reads cheaply every run.
  Refresh cadence: re-run this whenever holdings change materially (a buy/sell), by
  saving a fresh networth_holdings dump and pointing --holdings at it. The loop itself
  never calls INDmoney.

RESOLUTION (deterministic, auditable)
  1. DROP ETF / REIT / gold-silver rows — they are the passive sleeve, graded by the
     etf-reit pipeline, not by this stock loop. (name contains ETF/REIT/BeES, or
     assetclass_l2 in {Gold, Silver}.)
  2. Resolve each single-stock `investment` name → clean ticker via the dossier authority
     (vault/research/dossiers/*.md `company:` frontmatter, normalized name match).
  3. For names the dossier authority misses, fall back to ALIAS_MAP (held names whose
     INDmoney company string differs from the dossier/position company string, verified
     against vault/positions/*.md). These are still sweepable (they have research).
  4. Anything left is NET-NEW (held, but no dossier/position research yet). It is RECORDED
     in the snapshot under "net_new" — NEVER silently dropped — but is NOT in the sweepable
     "resolved" set, because the loop has no grade/IV to refresh for it. Onboard a dossier
     to promote it into "resolved".

OUTPUT  data/manifests/held_universe.json (TRACKED — data/state/ is gitignored)
  {
    "generated_at": "<iso>",
    "source": "indmoney:networth_holdings(IND_STOCK)",
    "holdings_total": 105, "etf_reit": [...], "net_new": [...],
    "resolved": ["AWL", "BEL", ...],          # the sweepable held universe
    "alias_resolved": {"Sterlite Technologies Ltd": "STLTECH", ...},
    "stats": {...}
  }

STANDARD LIBRARY ONLY.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
DOSSIER_DIR = REPO_ROOT / "vault" / "research" / "dossiers"
POSITIONS_DIR = REPO_ROOT / "vault" / "positions"
MANIFEST_DIR = REPO_ROOT / "data" / "manifests"
SNAPSHOT = MANIFEST_DIR / "held_universe.json"

# Held names whose INDmoney `investment` string does NOT normalize-match the dossier
# `company:` field, but which DO have repo research (a positions/*.md or dossier under the
# given ticker). Verified 2026-06-22 against vault/positions/*.md company fields. Extend
# this map only with a verified ticker — never guess.
ALIAS_MAP = {
    "Billionbrains Garage Ventures Ltd": "GROWW",
    # Zomato→Eternal rename: the held INDmoney name is "Eternal Ltd" but the REAL graded
    # dossier lives at vault/research/dossiers/ZOMATO.md (ticker ZOMATO, company "Eternal Ltd
    # (formerly Zomato)", status owned). We deliberately point the holding at ZOMATO (not the
    # dossier-less ETERNAL) because the LIVE dashboard-publish path is keyed on ticker ZOMATO:
    # sync_dashboard_extras.js reads "ZOMATO" from the LOCKED Sheet's column B and opens
    # dossiers/ZOMATO.md, and build_consolidation_publish.py maps ZOMATO→ETERNAL only as a
    # display symbol. Renaming the dossier to ETERNAL.md would silently blank ZOMATO's "Why"
    # on the next publish, so the dossier stays under ZOMATO (cosmetic follow-up) and the
    # Eternal holding is swept against the existing ZOMATO.md grade. (positions/ETERNAL.md is
    # a separate position note and is not the loop's grade authority.)
    "Eternal Ltd": "ZOMATO",
    "Federal Bank Ltd": "FEDERALBNK",
    "Inventurus Knowledge Solutions Ltd": "IKS",
    "NMDC Ltd": "NMDC",
    "Rail Vikas Nigam Ltd": "RVNL",
    "Railtel Corporation of India Ltd": "RAILTEL",
    "Reliance Industries Ltd": "RELIANCE",
    "Sterlite Technologies Ltd": "STLTECH",
    "Tata Communications Ltd": "TATACOMM",
    "Time Technoplast Ltd": "TIMETECHNO",
    "Titagarh Rail Systems Ltd": "TITAGARH",
    # Vedanta demerger: INDmoney lists the parent + 4 one-unit demerger stubs as separate
    # rows; the VEDL dossier covers the consolidated entity, so all map to VEDL. (Generic
    # normalization can't resolve these — each stub name is genuinely distinct.)
    "Vedanta Ltd": "VEDL",
    "Vedanta Aluminium Metal Ltd": "VEDL",
    "Vedanta Iron & Steel Ltd": "VEDL",
    "Vedanta Oil and Gas Ltd": "VEDL",
    "Vedanta Power Ltd": "VEDL",
}

_SUFFIXES = (" ltd", " limited", " ltd.", " corporation", " corp", " company",
             " (india)", " plc")


def _norm(name: str) -> str:
    s = (name or "").lower()
    for suf in _SUFFIXES:
        s = s.replace(suf, "")
    return re.sub(r"[^a-z0-9]", "", s)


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


def dossier_company_authority() -> dict[str, str]:
    """normalized company name -> ticker, from dossier frontmatter."""
    authority: dict[str, str] = {}
    for fp in DOSSIER_DIR.glob("*.md"):
        fm = _frontmatter(fp.read_text(encoding="utf-8", errors="ignore"))
        tk = (fm.get("ticker") or fp.stem).upper()
        co = fm.get("company") or ""
        if co:
            authority.setdefault(_norm(co), tk)
    return authority


def is_etf_reit(holding: dict) -> bool:
    name = (holding.get("investment") or "").lower()
    l2 = (holding.get("assetclass_l2") or "")
    if l2 in ("Gold", "Silver"):
        return True
    return any(tok in name for tok in (" etf", "etf ", "etf", " reit", "reit", "bees"))


def load_holdings(path: Path) -> list[dict]:
    """Load INDmoney holdings from a saved dump.

    Accepts either the raw MCP wrapper ({result: "<json string>"}) or an already-unwrapped
    object/array. Returns the list under inner["holdings"]."""
    raw = json.loads(path.read_text())
    inner = raw
    if isinstance(raw, dict) and isinstance(raw.get("result"), str):
        inner = json.loads(raw["result"])
    if isinstance(inner, dict) and "holdings" in inner:
        return inner["holdings"]
    if isinstance(inner, list):
        return inner
    raise ValueError(f"could not find a 'holdings' list in {path}")


def resolve(holdings: list[dict]) -> dict:
    authority = dossier_company_authority()
    resolved: dict[str, str] = {}      # ticker -> company (sweepable)
    alias_resolved: dict[str, str] = {}
    net_new: list[str] = []
    etf_reit: list[str] = []

    for h in holdings:
        company = (h.get("investment") or "").strip()
        if not company:
            continue
        if is_etf_reit(h):
            etf_reit.append(company)
            continue
        tk = authority.get(_norm(company))
        if tk:
            resolved[tk] = company
            continue
        tk = ALIAS_MAP.get(company)
        if tk:
            resolved[tk] = company
            alias_resolved[company] = tk
            continue
        net_new.append(company)

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source": "indmoney:networth_holdings(IND_STOCK)",
        "holdings_total": len(holdings),
        "resolved": sorted(resolved.keys()),
        "resolved_companies": {tk: resolved[tk] for tk in sorted(resolved)},
        "alias_resolved": dict(sorted(alias_resolved.items())),
        "net_new": sorted(net_new),
        "etf_reit": sorted(etf_reit),
        "stats": {
            "etf_reit": len(etf_reit),
            "single_stock": len(holdings) - len(etf_reit),
            "resolved": len(resolved),
            "alias_resolved": len(alias_resolved),
            "net_new": len(net_new),
        },
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Refresh the tracked held-universe snapshot from a saved INDmoney dump.")
    ap.add_argument("--holdings", required=True,
                    help="Path to a saved networth_holdings(IND_STOCK) JSON dump.")
    ap.add_argument("--out", default=str(SNAPSHOT),
                    help=f"Snapshot output path (default: {SNAPSHOT}).")
    ap.add_argument("--dry-run", action="store_true",
                    help="Print the resolution summary but do not write the snapshot.")
    args = ap.parse_args(argv)

    holdings = load_holdings(Path(args.holdings))
    snap = resolve(holdings)

    print("=" * 70)
    print(f"73_refresh_held_universe — {snap['generated_at']}")
    print("=" * 70)
    st = snap["stats"]
    print(f"holdings_total={snap['holdings_total']}  etf_reit={st['etf_reit']}  "
          f"single_stock={st['single_stock']}")
    print(f"resolved(sweepable)={st['resolved']}  (of which alias={st['alias_resolved']})  "
          f"net_new(held,no-research)={st['net_new']}")
    if snap["net_new"]:
        print("\nNET-NEW held names with NO dossier/position research (recorded, NOT swept):")
        for n in snap["net_new"]:
            print(f"  - {n}")

    if args.dry_run:
        print("\n[dry-run] snapshot NOT written.")
        return 0

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(snap, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nsnapshot written → {out}  ({st['resolved']} sweepable tickers)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
