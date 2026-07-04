#!/usr/bin/env python3
"""L5 dedup — step 2: Azure confirm pass.

For every merge-candidate cluster from 50_l5_cluster.py, ONE Azure call
(azure_llm.chat, temperature 0.0) that:
  (a) partitions the members into groups that state the SAME claim
      (mere related / refinement / tension pairs must NOT be grouped), and
  (b) writes the single best canonical claim sentence per group.

Unit construction: clusters of size <= MAX_UNIT go to the LLM whole; bigger
chained components are pre-split with COMPLETE-linkage agglomerative
clustering at the same cosine threshold (every pair inside a unit is
>= threshold), so the LLM never sees an incoherent 61-member chain.

Code-side hard constraints (applied to whatever the LLM returns):
  - groups must be subsets of the unit;
  - a group containing a tension_with pair is split (rejected-by-tension);
  - all members same mentor (guaranteed upstream).

Resumable: ledger at data/state/l5_dedup_progress.json keyed by unit id;
per-unit try/except; --limit N for chunked runs.

Usage:
  set -a && source <repo>/.env && set +a
  .venv/bin/python data/scripts/51_l5_confirm.py [--limit 50] [--retry-failures]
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
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(SCRIPT_DIR))
from azure_llm import chat  # noqa: E402

CLUSTERS = REPO_ROOT / "data/state/l5_clusters.json"
LEDGER = REPO_ROOT / "data/state/l5_dedup_progress.json"
DB = REPO_ROOT / "vault/.lancedb"
MAX_UNIT = 8
THRESHOLD = 0.92

SYSTEM = (
    "You are a meticulous knowledge-base editor for a Charlie Munger / Warren "
    "Buffett investing-wisdom vault. You judge whether distilled atomic notes "
    "state the SAME underlying claim (true duplicates from different sources) "
    "or merely RELATED claims. Be conservative: refinements, specializations, "
    "tensions, or claims about different objects must NOT be grouped."
)

PROMPT = """Below are {n} atomic notes from the same speaker ({mentor}), all pairwise similar by embedding. Partition them into groups where every note in a group states the SAME claim — i.e. they are duplicates distilled from different sources and can be merged into one note without losing meaning. Notes that add a genuinely distinct nuance, scope, mechanism, or object stay alone.

Rules:
- SAME claim = same assertion, same subject, same prescription. Wording may differ.
- Do NOT group: refinements (one adds a real condition), different scopes (e.g. buybacks vs acquisitions; operating earnings vs macro forecasts), different mechanisms, opposing or qualifying claims.
- Every slug must appear exactly once, either in a group or in "singletons".
- For each group of 2+, write the single best canonical claim sentence: precise, complete, in the vault's imperative/declarative style, capturing the strongest formulation among the members (no new content).

Notes:
{notes}

Respond with ONLY this JSON (no markdown fences):
{{"groups": [{{"members": ["slug-a", "slug-b"], "canonical_claim": "..."}}], "singletons": ["slug-c"]}}"""


def load_ledger() -> dict:
    if LEDGER.exists():
        return json.loads(LEDGER.read_text())
    return {"units": {}}


def save_ledger(led: dict) -> None:
    LEDGER.write_text(json.dumps(led, indent=1))


def complete_linkage_split(members: list[dict], threshold: float) -> list[list[dict]]:
    """Split a chained component into complete-linkage subunits at `threshold`."""
    import lancedb
    from scipy.cluster.hierarchy import fcluster, linkage
    from scipy.spatial.distance import squareform

    db = lancedb.connect(str(DB))
    tbl = db.open_table("items")
    rows = {r["vault_path"]: r["vector"] for r in tbl.to_arrow().to_pylist()
            if "/atomic/" in r["vault_path"]}
    vecs = np.array([rows[m["path"]] for m in members], dtype=np.float32)
    vecs /= (np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-12)
    sims = np.clip(vecs @ vecs.T, -1.0, 1.0)
    dist = 1.0 - sims
    np.fill_diagonal(dist, 0.0)
    Z = linkage(squareform(dist, checks=False), method="complete")
    labels = fcluster(Z, t=1.0 - threshold, criterion="distance")
    out: dict[int, list[dict]] = {}
    for lab, m in zip(labels, members):
        out.setdefault(int(lab), []).append(m)
    return [g for g in out.values()]


def build_units() -> list[dict]:
    data = json.loads(CLUSTERS.read_text())
    units = []
    for c in data["clusters"]:
        if c["size"] <= MAX_UNIT:
            units.append({"unit_id": f"c{c['id']}", "cluster_id": c["id"],
                          "members": c["members"],
                          "tension_pairs": c["tension_pairs"],
                          "split": False})
        else:
            subs = complete_linkage_split(c["members"], THRESHOLD)
            slug_t = {tuple(sorted(tp)) for tp in c["tension_pairs"]}
            for k, sub in enumerate(sorted(subs, key=len, reverse=True)):
                sl = {m["slug"] for m in sub}
                tps = [list(tp) for tp in slug_t
                       if tp[0] in sl and tp[1] in sl]
                units.append({"unit_id": f"c{c['id']}s{k}",
                              "cluster_id": c["id"], "members": sub,
                              "tension_pairs": tps, "split": True})
    # only units with >= 2 members can merge
    return [u for u in units if len(u["members"]) >= 2]


def notes_block(members: list[dict]) -> str:
    lines = []
    for m in members:
        q = (m.get("quote") or "")[:240]
        lines.append(f"- slug: {m['slug']}\n  kind: {m.get('kind','')}\n"
                     f"  claim: {m['claim']}\n  quote: \"{q}\"\n"
                     f"  source: {', '.join(m.get('source_note') or [])}")
    return "\n".join(lines)


def parse_response(raw: str) -> dict:
    s = raw.strip()
    s = re.sub(r"^```(json)?\s*|\s*```$", "", s, flags=re.S)
    start, end = s.find("{"), s.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"no JSON object in response: {raw[:200]}")
    return json.loads(s[start:end + 1])


def enforce(unit: dict, resp: dict) -> dict:
    """Apply hard constraints; return {groups, singletons, tension_rejected}."""
    slugs = {m["slug"] for m in unit["members"]}
    tension = {tuple(sorted(tp)) for tp in unit["tension_pairs"]}
    groups, singles, tension_rejected = [], set(resp.get("singletons", [])), []
    for g in resp.get("groups", []):
        members = [s for s in g.get("members", []) if s in slugs]
        members = list(dict.fromkeys(members))
        # tension split: greedily drop the member that breaks a tension pair
        changed = True
        while changed:
            changed = False
            for a, b in tension:
                if a in members and b in members:
                    drop = b  # keep first-listed (higher inbound upstream sort)
                    members.remove(drop)
                    singles.add(drop)
                    tension_rejected.append([a, b])
                    changed = True
                    break
        if len(members) >= 2:
            groups.append({"members": members,
                           "canonical_claim": str(g.get("canonical_claim", "")).strip()})
        else:
            singles.update(members)
    grouped = {s for g in groups for s in g["members"]}
    singles = (slugs - grouped) | (singles & slugs) - grouped
    return {"groups": groups, "singletons": sorted(singles),
            "tension_rejected": tension_rejected}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=1000)
    ap.add_argument("--retry-failures", action="store_true")
    args = ap.parse_args()

    units = build_units()
    led = load_ledger()
    led.setdefault("units", {})
    print(f"units to confirm: {len(units)} "
          f"(done: {sum(1 for u in led['units'].values() if u.get('status')=='confirmed')})")

    done = 0
    calls = 0
    for u in units:
        uid = u["unit_id"]
        st = led["units"].get(uid, {})
        if st.get("status") == "confirmed":
            continue
        if st.get("status") == "failed" and not args.retry_failures:
            continue
        if done >= args.limit:
            break
        mentor = u["members"][0]["mentor"]
        prompt = PROMPT.format(n=len(u["members"]), mentor=mentor,
                               notes=notes_block(u["members"]))
        try:
            raw = chat([{"role": "system", "content": SYSTEM},
                        {"role": "user", "content": prompt}],
                       temperature=0.0, max_tokens=4000)
            calls += 1
            resp = parse_response(raw)
            result = enforce(u, resp)
            led["units"][uid] = {
                "status": "confirmed", "cluster_id": u["cluster_id"],
                "n_members": len(u["members"]),
                "member_slugs": [m["slug"] for m in u["members"]],
                **result,
            }
            ng = len(result["groups"])
            print(f"  [{uid}] n={len(u['members'])} -> groups={ng} "
                  f"singles={len(result['singletons'])} "
                  f"tension_rejects={len(result['tension_rejected'])}", flush=True)
        except Exception as exc:  # noqa: BLE001
            led["units"][uid] = {"status": "failed", "error": str(exc)[:500],
                                 "cluster_id": u["cluster_id"]}
            print(f"  [{uid}] FAILED: {exc}", flush=True)
        save_ledger(led)
        done += 1

    led["azure_calls_total"] = led.get("azure_calls_total", 0) + calls
    save_ledger(led)
    confirmed = [v for v in led["units"].values() if v.get("status") == "confirmed"]
    n_groups = sum(len(v["groups"]) for v in confirmed)
    n_merge_members = sum(len(g["members"]) for v in confirmed for g in v["groups"])
    print(f"\nconfirmed units: {len(confirmed)}/{len(units)}  merge-groups: {n_groups}  "
          f"notes-in-groups: {n_merge_members}  azure_calls(now/total): "
          f"{calls}/{led['azure_calls_total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
