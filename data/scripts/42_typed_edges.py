#!/usr/bin/env python3
"""L1 typed relation edges: classify each atomic's similarity-neighbors into a
typed reasoning graph (Azure GPT-4.1, ONE call per atomic).

For each atomic note in vault/mentors/*/atomic/, read its `related:` similarity
neighbors (cap 6), classify each relation as exactly one of
  supports | refines | tension_with | prerequisite_of | example_of | generalizes | unrelated
and write the non-empty, non-unrelated buckets as FRONTMATTER-ONLY keys
(`supports:`, `refines:`, `tension_with:`, `prerequisite_of:`, `example_of:`,
`generalizes:`) with [[slug]] wikilinks. `related:` stays untouched; the body
stays byte-identical (the LanceDB index body-hash gating depends on that — and
typed-edge keys are NOT folded into 26_build_lancedb_index.py's index_hash,
which hashes only body + applies_to_model/filter/entities scope_text).

Execution discipline:
  - Idempotent: skips atomics already carrying any typed-edge key OR already in
    the progress ledger (covers the all-unrelated/empty case).
  - Resumable: ledger at data/state/typed_edges_progress.json.
  - Bounded chunks: --limit N (default 100); per-note try/except, failures are
    logged in the ledger and skipped on later runs unless --retry-failures.

Usage:
  set -a && source <repo>/.env && set +a
  .venv/bin/python data/scripts/42_typed_edges.py --limit 100
  .venv/bin/python data/scripts/42_typed_edges.py --retry-failures
  .venv/bin/python data/scripts/42_typed_edges.py --report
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
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import yaml

sys.path.insert(0, str(SCRIPT_DIR))
from azure_llm import chat  # noqa: E402

LEDGER = REPO_ROOT / "data/state/typed_edges_progress.json"
TYPED_KEYS = ["supports", "refines", "tension_with", "prerequisite_of", "example_of", "generalizes"]
RELATIONS = set(TYPED_KEYS) | {"unrelated"}
MAX_NEIGHBORS = 6

SYSTEM = (
    "You classify the logical relation between distilled investing principles of "
    "Charlie Munger and Warren Buffett, to build a typed reasoning graph. "
    "Output strict JSON only — no prose, no markdown fences."
)

USER_TMPL = """FOCAL PRINCIPLE (A): {claim}
{quote_line}
NEIGHBOR PRINCIPLES:
{neighbors}

For each neighbor (B), classify the relation FROM focal A TO neighbor B as exactly one of:
- supports: A and B reinforce the same conclusion; A gives reasons or evidence for B.
- refines: A adds nuance, a qualification, or a sharper condition to B (same idea, made more precise).
- tension_with: A and B pull in OPPOSITE directions — a genuine trade-off or contradiction a thoughtful investor must consciously weigh (e.g. "pay up for a great business" vs "demand a deep margin of safety"; "concentrate your bets" vs "stay within your circle"). Reserve this for real conflict; mere difference of topic or emphasis is NOT tension.
- prerequisite_of: one must understand or apply A before B makes sense or works.
- example_of: A is a specific instance or case-study of the more general principle B.
- generalizes: A is the general principle and B is a specific instance of it.
- unrelated: same broad universe at most; no meaningful logical relation worth an edge.

Be honest and conservative: most neighbor pairs are supports or unrelated. Do NOT force tension_with — flag it ONLY when A and B genuinely conflict or trade off against each other. Two phrasings of the same idea are supports/refines, never tension.

Return ONLY a JSON object mapping each neighbor number to its relation, e.g. {{"1": "supports", "2": "unrelated"}}. Cover every neighbor number exactly once."""


def lkey(p: Path) -> str:
    """Ledger key: mentor-scoped (64 atomic stems collide across the two mentors)."""
    return f"{p.parent.parent.name}/{p.stem}"


def split_fm(t: str) -> tuple[str | None, str]:
    """Split '---\\nfm\\n---<body>' keeping body bytes EXACTLY as t[e+4:]."""
    if not t.startswith("---"):
        return None, t
    e = t.find("\n---", 3)
    if e == -1:
        return None, t
    return t[3:e].strip("\n"), t[e + 4 :]


def claim_of(body: str) -> str:
    m = re.search(r"^#\s+(.+)$", body, re.M)
    return m.group(1).strip() if m else ""


def quote_of(body: str) -> str:
    m = re.search(r"^>\s*(.+)$", body, re.M)
    return m.group(1).strip() if m else ""


def related_slugs(fm_text: str) -> list[str]:
    try:
        fm = yaml.safe_load(fm_text) or {}
    except yaml.YAMLError:
        return []
    out = []
    for v in fm.get("related") or []:
        s = str(v).replace("[[", "").replace("]]", "").strip()
        if s:
            out.append(s)
    return out


def has_typed_key(fm_text: str) -> bool:
    return any(re.search(rf"^{k}:", fm_text, re.M) for k in TYPED_KEYS)


def load_ledger() -> dict:
    if LEDGER.exists():
        return json.loads(LEDGER.read_text())
    return {"processed": {}, "failures": {}}


def save_ledger(led: dict) -> None:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    LEDGER.write_text(json.dumps(led, indent=0))


def classify(claim: str, quote: str, neighbor_claims: list[str]) -> dict[int, str]:
    neighbors = "\n".join(f"{i+1}. {c}" for i, c in enumerate(neighbor_claims))
    quote_line = f'QUOTE: "{quote}"\n' if quote else ""
    out = chat(
        [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": USER_TMPL.format(claim=claim, quote_line=quote_line, neighbors=neighbors)},
        ],
        temperature=0.1,
        max_tokens=200,
    )
    m = re.search(r"\{.*\}", out, re.S)
    if not m:
        raise ValueError(f"no JSON in response: {out[:120]!r}")
    raw = json.loads(m.group(0))
    rels: dict[int, str] = {}
    for k, v in raw.items():
        try:
            i = int(str(k).strip())
        except ValueError:
            continue
        rel = str(v).strip().lower().replace("-", "_")
        rels[i] = rel if rel in RELATIONS else "unrelated"
    return rels


def process_note(p: Path, claims: dict[str, str]) -> dict[str, list[str]]:
    """Return {typed_key: [neighbor_slug, ...]} for one atomic (Azure call)."""
    t = p.read_text()
    fm_text, body = split_fm(t)
    neigh = [s for s in related_slugs(fm_text or "") if s in claims and s != p.stem][:MAX_NEIGHBORS]
    if not neigh:
        return {}
    rels = classify(claim_of(body), quote_of(body), [claims[s] for s in neigh])
    edges: dict[str, list[str]] = {}
    for i, slug in enumerate(neigh, 1):
        rel = rels.get(i, "unrelated")
        if rel in TYPED_KEYS:
            edges.setdefault(rel, []).append(slug)
    return edges


def write_edges(p: Path, edges: dict[str, list[str]]) -> None:
    """Append typed-edge keys to frontmatter; body stays byte-identical."""
    if not edges:
        return
    t = p.read_text()
    fm_text, body = split_fm(t)
    if fm_text is None:
        raise ValueError("no frontmatter")
    add = [
        f'{k}: [{", ".join(json.dumps(f"[[{s}]]") for s in edges[k])}]'
        for k in TYPED_KEYS
        if edges.get(k)
    ]
    new_fm = fm_text.rstrip() + "\n" + "\n".join(add)
    new_text = "---\n" + new_fm + "\n---" + body
    # safety: body byte-identity + YAML validity before touching disk
    _, new_body = split_fm(new_text)
    assert new_body == body, f"body drift in {p.stem}"
    yaml.safe_load(new_fm)  # raises if we produced invalid YAML
    p.write_text(new_text)


def report() -> dict:
    paths = sorted(ROOT.glob("vault/mentors/*/atomic/*.md"))
    counts = {k: 0 for k in TYPED_KEYS}
    tagged = 0
    tension_by_target: dict[str, int] = {}
    for p in paths:
        fm_text, _ = split_fm(p.read_text())
        if not fm_text or not has_typed_key(fm_text):
            continue
        tagged += 1
        fm = yaml.safe_load(fm_text)
        for k in TYPED_KEYS:
            vals = fm.get(k) or []
            counts[k] += len(vals)
            if k == "tension_with":
                for v in vals:
                    s = str(v).replace("[[", "").replace("]]", "").strip()
                    tension_by_target[s] = tension_by_target.get(s, 0) + 1
                # the focal note itself is also a party to the tension
                if vals:
                    tension_by_target[p.stem] = tension_by_target.get(p.stem, 0) + len(vals)
    led = load_ledger()
    top_tension = sorted(tension_by_target.items(), key=lambda kv: -kv[1])[:10]
    return {
        "atomics_total": len(paths),
        "atomics_with_typed_keys": tagged,
        "ledger_processed": len(led["processed"]),
        "ledger_failures": len(led["failures"]),
        "edge_counts": counts,
        "edges_total": sum(counts.values()),
        "top_contested": top_tension,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--retry-failures", action="store_true")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()

    if a.report:
        print(json.dumps(report(), indent=2))
        return 0

    paths = sorted(ROOT.glob("vault/mentors/*/atomic/*.md"))
    claims: dict[str, str] = {}
    for p in paths:
        _, body = split_fm(p.read_text())
        c = claim_of(body)
        if c:
            claims[p.stem] = c

    led = load_ledger()
    todo: list[Path] = []
    for p in paths:
        fm_text, _ = split_fm(p.read_text())
        if fm_text is None:
            continue
        if has_typed_key(fm_text) or lkey(p) in led["processed"]:
            continue
        if lkey(p) in led["failures"] and not a.retry_failures:
            continue
        todo.append(p)
    if a.retry_failures:
        todo = [p for p in todo if lkey(p) in led["failures"]]
    eligible = len(todo)
    if not a.all:
        todo = todo[: a.limit]
    print(f"eligible: {eligible} | this chunk: {len(todo)}", flush=True)

    done = failed = 0
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(process_note, p, claims): p for p in todo}
        for fut in as_completed(futs):
            p = futs[fut]
            try:
                edges = fut.result()
                write_edges(p, edges)  # main thread does all disk writes
                led["processed"][lkey(p)] = {k: len(v) for k, v in edges.items()}
                led["failures"].pop(lkey(p), None)
                done += 1
            except Exception as e:  # per-note: log + skip
                led["failures"][lkey(p)] = str(e)[:160]
                failed += 1
                print(f"  ! {p.stem}: {str(e)[:100]}", flush=True)
            if (done + failed) % 10 == 0:
                save_ledger(led)
                print(f"  {done + failed}/{len(todo)} (ok={done} fail={failed})", flush=True)
    save_ledger(led)
    remaining = eligible - len(todo)
    print(json.dumps({"chunk_ok": done, "chunk_failed": failed, "remaining_eligible": remaining}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
