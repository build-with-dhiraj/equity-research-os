#!/usr/bin/env python3
"""_validate_80_iv_sample.py — end-to-end proof that the enriched fundamentals cache makes
80_estimate_iv produce REAL price-independent IVs (no sheet write, no dossier change).

For ~5 names spanning the brain_model method paths it:
  1. loads the REAL dossier fm+body (so this exercises 80's on-disk cache-read path),
  2. runs estimate_iv -> asserts a REAL (iv_low, iv_base, iv_high) + cited binding slugs for
     names that now have fundamentals; still needs_review for an unfetchable name,
  3. PRICE-INDEPENDENCE re-check: re-runs with fm['current_price'] perturbed x1000 and
     asserts the IV triple is byte-identical (live price never moves IV).

Read-only. Uses the live binding-brain consult (brain server on :8077) for grounding.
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
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from dossier_fm import load_all_dossiers, parse_float  # noqa: E402
import importlib                                        # noqa: E402
iv_mod = importlib.import_module("80_estimate_iv")      # module name starts with a digit

# (ticker, expected method-family label) — chosen across brain_models.
SAMPLE = [
    ("DABUR", "DCF / compounder (consumer-brand)"),
    ("ASHOKLEY", "DCF / compounder (capital-goods)"),
    ("FEDERALBNK", "justified-P/B (bank)"),
    ("AIAENG", "mid-cycle DCF (commodity-cyclical)"),
    ("ALTIUS", "thin / unfetchable -> needs_review"),
]


def run_one(ticker: str, fm: dict, body: str) -> dict:
    return iv_mod.estimate_iv(ticker, fm, body)


def main() -> int:
    all_d = load_all_dossiers()
    ok = True
    print("=" * 78)
    print("80_estimate_iv SAMPLE VALIDATION  (real cache read; live brain; no writes)")
    print("=" * 78)

    for tk, fam in SAMPLE:
        print(f"\n--- {tk}  [{fam}] ---")
        if tk not in all_d:
            print(f"  [skip] no dossier for {tk}")
            continue
        _fp, fm, body = all_d[tk]
        live = parse_float(fm.get("current_price"), None)
        res = run_one(tk, fm, body)
        triple = (res["iv_low"], res["iv_base"], res["iv_high"])
        print(f"  live_price(fm)={live}  ->  IV={triple}  method={res['method']}")
        print(f"  needs_review={res['needs_review']}  degraded={res['degraded']}")
        print(f"  cites_principles={res['cites_principles'][:4]}")
        if res.get("assumptions"):
            a = res["assumptions"]
            keys = [k for k in ("oe0_ps", "roic", "book_ps", "roe", "justified_pb",
                                "oe_normalized_ps", "ke") if k in a]
            print(f"  assumptions: " + ", ".join(f"{k}={a[k]}" for k in keys))

        unfetchable = "unfetchable" in fam
        if unfetchable:
            # 80's documented contract for a name with NO price-free fundamentals: it must
            # NOT emit a clean fundamental IV. It either returns iv_base==0 (nothing to stand
            # on) OR — if the dossier still carries a live price — the FLAGGED price-anchored
            # cold-start fallback, which is always needs_review=True + degraded=True +
            # method=coldstart-price-anchored-fallback. Both are "no fabricated fundamental
            # IV". The hard invariant: needs_review is raised AND no fundamental method ran.
            no_fundamental_iv = (
                res["iv_base"] == 0
                or res["method"] == "coldstart-price-anchored-fallback")
            cond = (res["needs_review"] is True and res["degraded"] is True
                    and no_fundamental_iv)
            print(f"  [{'PASS' if cond else 'FAIL'}] unfetchable -> no fundamental IV; "
                  f"needs_review+degraded raised (method={res['method']}, "
                  f"no fabricated fundamental number)")
            ok &= cond
            # Strip the live price too -> prove the PURE degrade: with no fundamentals AND no
            # price anchor, 80 returns iv_base==0 + needs_review (never a fabricated number).
            fm_nopx = {k: v for k, v in fm.items()
                       if k not in ("current_price", "price")}
            res_pure = run_one(tk, fm_nopx, body)
            pure = (res_pure["iv_base"] == 0 and res_pure["needs_review"] is True)
            print(f"  [{'PASS' if pure else 'FAIL'}] unfetchable + no price -> "
                  f"iv_base==0 (pure no-IV degrade, no fabrication)")
            ok &= pure
            continue

        # real-IV expectations
        real = res["iv_base"] > 0 and res["iv_low"] <= res["iv_base"] <= res["iv_high"]
        print(f"  [{'PASS' if real else 'FAIL'}] real ordered IV triple (base>0)")
        ok &= real
        grounded = len(res["cites_principles"]) > 0
        print(f"  [{'PASS' if grounded else 'WARN'}] grounded with >=1 binding slug "
              f"({'ok' if grounded else 'brain returned none -> needs_review set'})")
        if not grounded:
            # not a hard fail (brain may be cold), but the flag must then be raised
            ok &= res["needs_review"] is True

        # PRICE-INDEPENDENCE: perturb the live price x1000, IV must not move.
        fm_perturbed = dict(fm)
        base_price = live if live else 100.0
        fm_perturbed["current_price"] = base_price * 1000.0
        res2 = run_one(tk, fm_perturbed, body)
        triple2 = (res2["iv_low"], res2["iv_base"], res2["iv_high"])
        identical = triple == triple2
        print(f"  perturbed_price={base_price * 1000.0}  ->  IV={triple2}")
        print(f"  [{'PASS' if identical else 'FAIL'}] PRICE-INDEPENDENT "
              f"(IV byte-identical across {base_price} vs {base_price * 1000.0})")
        ok &= identical

    print("\n" + "=" * 78)
    print("SAMPLE VALIDATION PASSED" if ok else "SAMPLE VALIDATION FAILED")
    print("=" * 78)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
