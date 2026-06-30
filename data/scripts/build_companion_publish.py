#!/usr/bin/env python3
"""Build companion tab order + new-row payloads for a publish tag."""
import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path("/Users/Dhiraj/dev/invest")
sys.path.insert(0, str(ROOT / "data/scripts"))

# Reuse row builders from consolidation companion
from build_consolidation_companion import conv_row, deep_row  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="headwindow")
    args = ap.parse_args()
    tag = args.tag
    out = ROOT / "extracted/portfolio"

    order = json.load(open(out / f"dashboard_order_{tag}.json"))
    grades = {g["ticker"]: g for g in json.load(open(out / f"v2_regrade_{tag}.json"))}
    new_path = out / f"new_stocks_{tag}.json"
    new_tickers = set(json.load(open(new_path)).keys()) if new_path.exists() else set()

    comp_order = [{**o, "is_new": o["ticker"] in new_tickers} for o in order]
    conv_new = {t: conv_row(t, grades[t]) for t in new_tickers if t in grades}
    deep_new = {t: deep_row(t, grades[t]) for t in new_tickers if t in grades}

    json.dump(comp_order, open(out / f"comp_order_{tag}.json", "w"), indent=2)
    json.dump(conv_new, open(out / f"conv_new_{tag}.json", "w"), indent=2)
    json.dump(deep_new, open(out / f"deep_new_{tag}.json", "w"), indent=2)

    shutil.copy(out / f"comp_order_{tag}.json", "/tmp/order_headwindow_comp.json")
    shutil.copy(out / f"conv_new_{tag}.json", "/tmp/conv_headwindow_rows.json")
    shutil.copy(out / f"deep_new_{tag}.json", "/tmp/deep_headwindow_rows.json")
    # legacy script paths
    shutil.copy(out / f"comp_order_{tag}.json", "/tmp/order31_comp.json")
    shutil.copy(out / f"conv_new_{tag}.json", "/tmp/conv31_rows.json")
    shutil.copy(out / f"deep_new_{tag}.json", "/tmp/deep31_rows.json")
    print(f"comp_order={len(comp_order)} new={len(new_tickers)} -> /tmp/*_headwindow_*")


if __name__ == "__main__":
    main()
