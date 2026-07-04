#!/usr/bin/env python3
"""Per-director KEYWORD-ALIGNMENT SCREEN over each director's vault prose.

WHAT THIS ACTUALLY IS (honest mechanism description — PW-30)
  This is NOT per-director reasoning or deliberation. There is no model in the
  loop that "thinks like" a director. Each so-called "vote" is a deterministic
  KEYWORD-REGEX SCREEN run over the top-few atomics retrieved (hybrid FTS+vector,
  equal-weight RRF) from inside that director's own vault path_prefix. The screen
  counts SELL_KW / HOLD_KW / DEFER_KW / TRIM_KW hits in the retrieved prose and
  emits the highest-scoring ballot (SELL_100 / TRIM_50 / HOLD / DEFER / ABSTAIN),
  nudged by a few non-authoritative fact tie-breakers. "Director" here means only
  "which vault folder we scoped retrieval to" — the ballot reflects vocabulary
  present in that folder's notes, not a considered per-person judgment.

  One director folder, one ticker, one keyword-screened ballot. No _layer_weight,
  no binding corpus, equal weight across folders.

NOTE (function/flag names are unchanged for call-site compatibility): the public
symbols still read `cast_vote` / `classify_ballot` / `runoff_ballot` / `--director`.
Read every "vote"/"ballot" as "the keyword-alignment ballot for that vault folder".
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
import importlib.util
import json
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
VAULT = REPO_ROOT / "vault"
LANCEDB_PATH = VAULT / ".lancedb"
TABLE_NAME = "items"
EMBED_MODEL = "BAAI/bge-small-en-v1.5"
RRF_C = 60

BALLOTS = ("SELL_100", "TRIM_50", "HOLD", "DEFER", "ABSTAIN")

SELL_KW = re.compile(
    r"\b(sell|exit|avoid|mania|overvalu|speculat|loss|cut|trim|reduce|"
    r"too hard|walk away|take profit|attention tax|noise|mistake|overpriced)\b",
    re.I,
)
HOLD_KW = re.compile(
    r"\b(hold|forever|compound|quality|wonderful|moat|patience|sit tight|"
    r"long.?term|franchise|do not sell|keep)\b",
    re.I,
)
DEFER_KW = re.compile(
    r"\b(defer|wait|revisit|later|margin of safety|buy.?below|patience|"
    r"no urgency|optional)\b",
    re.I,
)
TRIM_KW = re.compile(r"\b(trim|partial|half|reduce exposure|take some)\b", re.I)

sys.path.insert(0, str(SCRIPT_DIR))


def _load(modname: str, filename: str):
    path = SCRIPT_DIR / filename
    spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cb = _load("consult_brain", "32_consult_brain.py")
vc = _load("vault_chat", "29_vault_chat.py")


def build_query(company: str, facts: dict) -> str:
    pl = facts.get("pl_pct")
    pls = f"{pl:+.0f}%" if pl is not None else "unknown"
    return (
        f"Should a holder SELL 100%, TRIM 50%, HOLD, or DEFER {company} "
        f"(position ₹{facts.get('market_value', 0):,.0f}, P/L {pls})?"
    )


def wc_ballot(ticker: str, facts: dict, wc_overlay: dict) -> dict:
    tickers = wc_overlay.get("tickers", {})
    entry = tickers.get(ticker, {})
    target_hits = set(wc_overlay.get("target_hit_tickers") or [])
    fv = entry.get("fair_value")
    live = facts.get("live_price")
    upside = None
    if fv and live and live > 0:
        upside = round((fv / live - 1) * 100, 1)

    if ticker in target_hits:
        ballot, reason = "SELL_100", "WC target achieved"
    elif upside is not None and upside > 15:
        ballot, reason = "DEFER", f"WC +{upside:.0f}% to FV"
    elif entry:
        ballot, reason = "HOLD", "WC active reco, upside ≤15%"
    else:
        ballot, reason = "ABSTAIN", "No WC coverage"

    return {
        "director": "wealth-compass",
        "display": "Wealth Compass",
        "ticker": ticker,
        "ballot": ballot,
        "confidence": "high",
        "cited_vault_path": None,
        "claim_excerpt": reason,
        "method": "wc_rules",
        "atomics": [],
    }


_BACKEND = None
_TABLE = None
_EMBEDDER = None


def _get_backend():
    global _BACKEND
    if _BACKEND is None:
        from obsidian_brain_eval.backends import LanceDBBackend

        _BACKEND = LanceDBBackend(
            db_path=LANCEDB_PATH, table_name=TABLE_NAME, embedding_model=EMBED_MODEL
        )
    return _BACKEND


def _get_table():
    global _TABLE, _EMBEDDER
    if _TABLE is None:
        import lancedb
        from fastembed import TextEmbedding

        db = lancedb.connect(str(LANCEDB_PATH))
        _TABLE = db.open_table(TABLE_NAME)
        _EMBEDDER = TextEmbedding(model_name=EMBED_MODEL)
    return _TABLE, _EMBEDDER


def _scoped_paths(prefix_norm: str, query: str, fetch_n: int) -> list[str]:
    """Hybrid FTS+vector within a single director's vault prefix."""
    from obsidian_brain_eval.backends import _merge_dedup

    table, embedder = _get_table()
    where = f"vault_path LIKE '{prefix_norm}%'"

    try:
        rows_fts = table.search(query, query_type="fts").where(where).limit(fetch_n).to_list()
    except Exception:
        rows_fts = []

    try:
        vec = next(iter(embedder.embed([query])))
        rows_vec = table.search(vec).where(where).limit(fetch_n).to_list()
    except Exception:
        rows_vec = []

    merged = _merge_dedup([rows_fts, rows_vec], top_n=fetch_n)
    return [r.get("vault_path", "") for r in merged if r.get("vault_path")]


def retrieve_director(prefix: str, query: str, k: int = 5) -> list[dict]:
    """Flat RRF within director prefix only."""
    prefix_norm = prefix.rstrip("/") + "/"
    fetch_n = max(8 * k + 20, 40)

    paths = _scoped_paths(prefix_norm, query, fetch_n)

    rrf: dict[str, float] = {}
    for rank, p in enumerate(paths):
        rrf[p] = 1.0 / (RRF_C + rank)  # equal weight — no layer multiplier

    ordered = sorted(rrf, key=lambda x: (-rrf[x], x))
    out: list[dict] = []
    for p in ordered:
        pr = cb._build_principle(p, vc)
        if pr is None:
            continue
        out.append({
            "rank": len(out) + 1,
            "score": round(rrf[p], 6),
            "vault_path": p,
            "claim": pr["claim"],
            "slug": pr.get("slug"),
        })
        if len(out) >= k:
            break
    return out


def classify_ballot(atomics: list[dict], facts: dict) -> tuple[str, str, str]:
    """KEYWORD-ALIGNMENT ballot from top retrieved claims — NOT a reasoned judgment.

    Scores the top-3 retrieved atomics by SELL/HOLD/DEFER/TRIM keyword-regex hits
    (plus non-authoritative fact tie-breakers) and returns the highest-scoring
    ballot. Returns (ballot, cited_path, excerpt). This is a lexical screen over
    that director folder's prose; it does not deliberate."""
    if not atomics:
        return "ABSTAIN", "", "No atomics matched for this director"

    scores = {b: 0 for b in BALLOTS}
    cited = atomics[0]["vault_path"]
    excerpt = atomics[0]["claim"][:200]

    for a in atomics[:3]:
        c = a["claim"]
        if SELL_KW.search(c):
            scores["SELL_100"] += 2
        if TRIM_KW.search(c):
            scores["TRIM_50"] += 1
        if HOLD_KW.search(c):
            scores["HOLD"] += 2
        if DEFER_KW.search(c):
            scores["DEFER"] += 1

    # Facts nudges (non-authoritative tie-breakers)
    pl = facts.get("pl_pct") or 0
    mv = facts.get("market_value") or 0
    if pl < -20 and facts.get("verdict") == "AVOID":
        scores["SELL_100"] += 1
    if pl > 15 and mv < 5000:
        scores["TRIM_50"] += 1
    if mv < 5000 and pl > -10:
        scores["SELL_100"] += 1  # attention tax

    best = max(scores, key=lambda b: scores[b])
    if scores[best] == 0:
        # Participate when retrieval matched but keywords are neutral
        return "HOLD", cited, excerpt

    conf = "high" if scores[best] >= 3 else "medium"
    return best, cited, excerpt


def runoff_ballot(
    atomics: list[dict], option_a: str, option_b: str
) -> tuple[str, str, str]:
    """Force a two-way ballot by KEYWORD-REGEX hit-count over the retrieved claims.

    Same lexical screen as classify_ballot, restricted to two options — not a
    reasoned tie-break, just which option's keyword class appears more."""
    if not atomics:
        return option_a, "", "runoff default"

    score_a = score_b = 0
    for a in atomics[:5]:
        c = a["claim"].lower()
        if option_a == "SELL_100" and SELL_KW.search(c):
            score_a += 2
        if option_a == "HOLD" and HOLD_KW.search(c):
            score_a += 2
        if option_a == "DEFER" and DEFER_KW.search(c):
            score_a += 2
        if option_a == "TRIM_50" and TRIM_KW.search(c):
            score_a += 2
        if option_b == "SELL_100" and SELL_KW.search(c):
            score_b += 2
        if option_b == "HOLD" and HOLD_KW.search(c):
            score_b += 2
        if option_b == "DEFER" and DEFER_KW.search(c):
            score_b += 2
        if option_b == "TRIM_50" and TRIM_KW.search(c):
            score_b += 2

    pick = option_a if score_a >= score_b else option_b
    return pick, atomics[0]["vault_path"], atomics[0]["claim"][:200]


def cast_vote(
    ticker: str,
    director: dict,
    facts: dict,
    wc_overlay: dict,
    *,
    runoff: tuple[str, str] | None = None,
    k: int = 5,
) -> dict:
    slug = director["slug"]
    if director.get("type") == "wc":
        return wc_ballot(ticker, facts, wc_overlay)

    prefix = director["path_prefix"]
    if not prefix:
        return {
            "director": slug,
            "display": director.get("display", slug),
            "ticker": ticker,
            "ballot": "ABSTAIN",
            "confidence": "low",
            "cited_vault_path": None,
            "claim_excerpt": "no path prefix",
            "method": "error",
            "atomics": [],
        }

    query = build_query(facts.get("company", ticker), facts)
    atomics = retrieve_director(prefix, query, k=k)

    if runoff:
        ballot, cited, excerpt = runoff_ballot(atomics, runoff[0], runoff[1])
        method = "runoff"
    else:
        ballot, cited, excerpt = classify_ballot(atomics, facts)
        method = "heuristic"

    return {
        "director": slug,
        "display": director.get("display", slug),
        "layer": director.get("layer"),
        "ticker": ticker,
        "ballot": ballot,
        "confidence": "high" if atomics else "low",
        "cited_vault_path": cited or None,
        "claim_excerpt": excerpt,
        "method": method,
        "atomics": atomics,
        "runoff_options": list(runoff) if runoff else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Per-director-folder keyword-alignment screen over vault prose "
        "(equal-weight; emits a SELL/TRIM/HOLD/DEFER/ABSTAIN ballot — not a reasoned vote)"
    )
    ap.add_argument("--ticker", required=True)
    ap.add_argument("--director", required=True)
    ap.add_argument("--facts-json", required=True)
    ap.add_argument("--directors-json", default=str(REPO_ROOT / "data/config/board_directors.json"))
    ap.add_argument("--wc-json", default=str(REPO_ROOT / "extracted/portfolio/wc_fv_overlay.json"))
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--runoff", default=None, help="comma-separated two ballots e.g. SELL_100,HOLD")
    ap.add_argument("--k", type=int, default=5)
    args = ap.parse_args()

    facts = json.loads(Path(args.facts_json).read_text())
    wc = json.loads(Path(args.wc_json).read_text())
    reg = json.loads(Path(args.directors_json).read_text())
    directors = {d["slug"]: d for d in reg["directors"]}
    if args.director not in directors:
        print(f"unknown director {args.director}", file=sys.stderr)
        return 1

    runoff = None
    if args.runoff:
        parts = [p.strip() for p in args.runoff.split(",")]
        if len(parts) == 2:
            runoff = (parts[0], parts[1])

    result = cast_vote(
        args.ticker,
        directors[args.director],
        facts,
        wc,
        runoff=runoff,
        k=args.k,
    )

    text = json.dumps(result, indent=2, ensure_ascii=False)
    if args.json_out:
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json_out).write_text(text)
        print(f"wrote {args.json_out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
