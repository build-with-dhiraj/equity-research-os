#!/usr/bin/env python3
# =============================================================================
# decision_ledger.py — the append-only DECISION LEDGER (PW-21).
#
# The regulatory backbone for the SEBI-RA path: "why did you advise X on date D?"
# must be answerable OFF-MACHINE, forever. Every time the loop changes a graded
# field on a held name — an L1 head-window refresh, an L2 IV/conviction/verdict
# re-grade, or a re-rank publish — ONE immutable row is appended here recording
# the OLD value, the NEW value, WHAT triggered it, WHO applied it, and the exact
# code + corpus version that produced it.
#
# Contract (see data/ledger/README.md):
#   * APPEND-ONLY. History is NEVER rewritten. Each call is a single atomic
#     write() of exactly one JSON line, so concurrent writers (the daily loop +
#     an ad-hoc re-rank) can never interleave or lose a row.
#   * The ledger file (data/ledger/decision_ledger.jsonl) is GIT-TRACKED and
#     nightly-backed-up off-machine (backup_ledger.sh). This is the durable
#     audit record; data/state/ (gitignored cache) is not.
#   * A ledger-write failure must NEVER abort the grade change it records. The
#     wiring in 71/82 calls emit() and treats a False return as a loud no-op.
#
# ---------------------------------------------------------------------------
# ROW SCHEMA (every field; all keys always present)
#   ts               IST ISO-8601 with offset, e.g. "2026-07-04T14:03:11+05:30"
#   ticker           dashboard ticker (matches dossier frontmatter `ticker`)
#   field            the graded field that changed — one of FIELD_ENUM
#   old              prior value (JSON scalar or null)
#   new              new value (JSON scalar or null)
#   trigger_event_id provenance of the triggering event, or null. This is the
#                    event_index composite key "ticker|event_date|event_type|source"
#                    (NOT the sqlite rowid — SELECT * FROM events never surfaces
#                    rowid, and adding it would change that query contract; the
#                    composite key is stable and joins back to the events table.
#                    See data/ledger/RESTORE.md for the reconstruction join.)
#   actor            WHO applied it — one of ACTOR_ENUM
#                      loop-L1  : 71's L1 one-line head refresh
#                      loop-L2  : 71's L2 IV / conviction / verdict re-grade
#                      rerank   : 82's guarded re-rank publish (rank changes)
#                      human    : a manual apply (approved pending_review etc.)
#   code_sha         `git rev-parse HEAD` at write time; "unknown" on failure
#   corpus_hash      cheap stable id of the LanceDB index version (a hash of the
#                    vault/.lancedb/__manifest listing), or null if unavailable.
#                    The full index is gitignored/rebuildable — we fingerprint
#                    the manifest, not the index.
#
# USAGE (library):
#   from decision_ledger import emit
#   emit(ticker="IGI", field="verdict_v2", old="WATCH", new="COMPOUND",
#        trigger_event_id="IGI|2026-07-01|RESULTS|nseindia", actor="loop-L2")
#
# USAGE (cli):
#   python decision_ledger.py --test     # offline fixtures; scratch ledger only
# =============================================================================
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
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
LEDGER_DIR = REPO_ROOT / "data" / "ledger"
LEDGER_PATH = LEDGER_DIR / "decision_ledger.jsonl"
LANCEDB_MANIFEST = REPO_ROOT / "vault" / ".lancedb" / "__manifest"

# IST — the whole system reasons in India time; the ledger timestamps must too.
IST = timezone(timedelta(hours=5, minutes=30))

# The graded fields the loop is allowed to change (and therefore to record). A
# field outside this set is a programming error at the call site, not data.
FIELD_ENUM = frozenset({
    "verdict", "verdict_v2", "conviction", "iv_base", "iv_low", "iv_high",
    "mos", "rank", "buy_below", "sell_target",
})

# Who applied the change. Kept tight so the audit trail is unambiguous.
ACTOR_ENUM = frozenset({"loop-L1", "loop-L2", "rerank", "human"})


class LedgerSchemaError(ValueError):
    """Raised by build_row() on an invalid field / actor. build_row() is the
    strict constructor; emit() swallows this into a loud False so a bad call
    site can never abort the grade change it was trying to record."""


# ---------------------------------------------------------------------------
# Cheap, cached provenance stamps (computed once per process).
# ---------------------------------------------------------------------------
_CODE_SHA_CACHE: str | None = None
_CORPUS_HASH_CACHE: str | None = None
_CORPUS_HASH_DONE = False


def code_sha() -> str:
    """`git rev-parse HEAD` (full sha). Cheap subprocess, cached, never raises —
    returns "unknown" if git is unavailable or this is not a work tree."""
    global _CODE_SHA_CACHE
    if _CODE_SHA_CACHE is not None:
        return _CODE_SHA_CACHE
    sha = "unknown"
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=10,
        )
        if out.returncode == 0 and out.stdout.strip():
            sha = out.stdout.strip()
    except Exception:
        sha = "unknown"
    _CODE_SHA_CACHE = sha
    return sha


def corpus_hash() -> str | None:
    """A cheap, stable fingerprint of the LanceDB index VERSION.

    The full index (vault/.lancedb/) is gitignored and rebuildable, so we do NOT
    read it. Instead we hash the small __manifest directory's listing (relative
    path + size + mtime of every file), which changes exactly when the index is
    rebuilt/reindexed. Returns None (documented, not an error) if the manifest is
    absent — e.g. a machine where the vault has not been indexed yet."""
    global _CORPUS_HASH_CACHE, _CORPUS_HASH_DONE
    if _CORPUS_HASH_DONE:
        return _CORPUS_HASH_CACHE
    _CORPUS_HASH_DONE = True
    _CORPUS_HASH_CACHE = None
    try:
        if not LANCEDB_MANIFEST.is_dir():
            return None
        h = hashlib.sha256()
        for p in sorted(LANCEDB_MANIFEST.rglob("*")):
            if p.is_file():
                st = p.stat()
                rel = p.relative_to(LANCEDB_MANIFEST).as_posix()
                h.update(f"{rel}:{st.st_size}:{int(st.st_mtime)}\n".encode())
        _CORPUS_HASH_CACHE = "lancedb-manifest:" + h.hexdigest()[:16]
    except Exception:
        _CORPUS_HASH_CACHE = None
    return _CORPUS_HASH_CACHE


def now_ist_iso() -> str:
    """Current time as an IST ISO-8601 string with +05:30 offset, seconds precision."""
    return datetime.now(IST).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Row construction (strict) + atomic append.
# ---------------------------------------------------------------------------
def build_row(ticker: str, field: str, old, new, *,
              trigger_event_id: str | None, actor: str,
              ts: str | None = None,
              code_sha_value: str | None = None,
              corpus_hash_value: str | None = "__auto__") -> dict:
    """Assemble one validated ledger row. STRICT: raises LedgerSchemaError on a
    bad field or actor (a call-site bug). `old`/`new` may be any JSON scalar or
    None. `ts`/`code_sha_value`/`corpus_hash_value` are injectable for tests;
    corpus_hash_value defaults to the sentinel "__auto__" so a caller can pass an
    explicit None to mean "no corpus hash" without triggering auto-detection."""
    if field not in FIELD_ENUM:
        raise LedgerSchemaError(
            f"unknown ledger field {field!r} (allowed: {sorted(FIELD_ENUM)})")
    if actor not in ACTOR_ENUM:
        raise LedgerSchemaError(
            f"unknown ledger actor {actor!r} (allowed: {sorted(ACTOR_ENUM)})")
    return {
        "ts": ts if ts is not None else now_ist_iso(),
        "ticker": str(ticker),
        "field": field,
        "old": old,
        "new": new,
        "trigger_event_id": trigger_event_id,
        "actor": actor,
        "code_sha": code_sha_value if code_sha_value is not None else code_sha(),
        "corpus_hash": (corpus_hash() if corpus_hash_value == "__auto__"
                        else corpus_hash_value),
    }


def append(row: dict, *, ledger_path: Path = LEDGER_PATH) -> None:
    """Atomically append ONE row as a single JSON line.

    Uses a single os.write() of the whole line to a file opened O_APPEND, so the
    kernel serializes concurrent appends and a line can never interleave with or
    clobber another writer's line (the classic append-only-log guarantee). This
    is why the ledger tolerates the daily loop and an ad-hoc re-rank writing at
    once. RAISES on I/O error — callers that must not abort use emit() instead."""
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    line = (json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8")
    fd = os.open(ledger_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    try:
        os.write(fd, line)
    finally:
        os.close(fd)


def emit(ticker: str, field: str, old, new, *,
         trigger_event_id: str | None, actor: str,
         ledger_path: Path = LEDGER_PATH,
         ts: str | None = None,
         code_sha_value: str | None = None,
         corpus_hash_value: str | None = "__auto__") -> bool:
    """build_row + append, but NEVER raises. Returns True on success, or False
    after printing a loud [LEDGER][WARN] line on any failure (bad schema or I/O).

    This is the function the 71/82 wiring calls at each grade-change apply point:
    a ledger failure is loud but MUST NOT abort the change it was recording."""
    try:
        row = build_row(ticker, field, old, new,
                        trigger_event_id=trigger_event_id, actor=actor,
                        ts=ts, code_sha_value=code_sha_value,
                        corpus_hash_value=corpus_hash_value)
        append(row, ledger_path=ledger_path)
        return True
    except Exception as exc:  # noqa: BLE001 — audit write is best-effort by contract
        print(f"[LEDGER][WARN] failed to record {actor} {ticker}.{field} "
              f"{old!r}->{new!r}: {exc} (grade change NOT aborted)",
              file=sys.stderr)
        return False


# ---------------------------------------------------------------------------
# Self-test (offline; scratch ledger only — the real ledger is never touched).
# ---------------------------------------------------------------------------
def _test() -> int:
    import tempfile
    import threading

    print("=" * 68)
    print("decision_ledger.py --test  (offline; scratch ledger; real ledger untouched)")
    print("=" * 68)
    ok = True

    def check(label: str, cond: bool) -> None:
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    tmp = Path(tempfile.mkdtemp(prefix="ledger_test_"))
    scratch = tmp / "decision_ledger.jsonl"

    # ---- (1) a well-formed row round-trips with every schema key present ----
    emit("IGI", "verdict_v2", "WATCH", "COMPOUND",
         trigger_event_id="IGI|2026-07-01|RESULTS|nseindia", actor="loop-L2",
         ledger_path=scratch, ts="2026-07-04T14:00:00+05:30",
         code_sha_value="deadbeef", corpus_hash_value="lancedb-manifest:abc123")
    lines = scratch.read_text(encoding="utf-8").splitlines()
    check("(1) exactly one line written", len(lines) == 1)
    row = json.loads(lines[0])
    required = {"ts", "ticker", "field", "old", "new",
                "trigger_event_id", "actor", "code_sha", "corpus_hash"}
    check("(1) all schema keys present", set(row) == required)
    check("(1) values round-trip",
          row["ticker"] == "IGI" and row["field"] == "verdict_v2"
          and row["old"] == "WATCH" and row["new"] == "COMPOUND"
          and row["actor"] == "loop-L2" and row["code_sha"] == "deadbeef"
          and row["trigger_event_id"] == "IGI|2026-07-01|RESULTS|nseindia")
    check("(1) ts carries the +05:30 IST offset", row["ts"].endswith("+05:30"))

    # ---- (2) null old / null trigger / numeric fields serialize cleanly ----
    emit("BEL", "rank", None, 7, trigger_event_id=None, actor="rerank",
         ledger_path=scratch, ts="2026-07-04T14:01:00+05:30",
         code_sha_value="cafef00d", corpus_hash_value=None)
    row2 = json.loads(scratch.read_text(encoding="utf-8").splitlines()[1])
    check("(2) null old + null trigger + null corpus + int new serialize",
          row2["old"] is None and row2["trigger_event_id"] is None
          and row2["corpus_hash"] is None and row2["new"] == 7
          and row2["actor"] == "rerank")

    # ---- (3) schema enforcement: bad field / bad actor rejected by build_row ----
    try:
        build_row("X", "not_a_field", 1, 2, trigger_event_id=None, actor="human")
        bad_field_raised = False
    except LedgerSchemaError:
        bad_field_raised = True
    check("(3) build_row rejects an unknown field", bad_field_raised)
    try:
        build_row("X", "rank", 1, 2, trigger_event_id=None, actor="robot")
        bad_actor_raised = False
    except LedgerSchemaError:
        bad_actor_raised = True
    check("(3) build_row rejects an unknown actor", bad_actor_raised)

    # every valid actor + a representative field build cleanly
    valid_actor_ok = True
    for a in sorted(ACTOR_ENUM):
        try:
            build_row("X", "verdict", "A", "B", trigger_event_id=None, actor=a)
        except LedgerSchemaError:
            valid_actor_ok = False
    check("(3) all four valid actors accepted", valid_actor_ok)
    field_ok = True
    for fld in sorted(FIELD_ENUM):
        try:
            build_row("X", fld, 1, 2, trigger_event_id=None, actor="human")
        except LedgerSchemaError:
            field_ok = False
    check("(3) all enumerated fields accepted", field_ok)

    # ---- (3b) emit() NEVER raises on a bad schema — returns False, loud, no line ----
    scratch_bad = tmp / "bad.jsonl"
    res_bad = emit("X", "not_a_field", 1, 2, trigger_event_id=None,
                   actor="human", ledger_path=scratch_bad)
    check("(3b) emit() on bad field returns False (never raises)", res_bad is False)
    check("(3b) emit() on bad field wrote NO line",
          not scratch_bad.exists() or scratch_bad.read_text() == "")

    # ---- (4) ATOMICITY: many concurrent appends all land, none interleaved ----
    scratch_atom = tmp / "atomic.jsonl"
    N = 200

    def _writer(i: int) -> None:
        emit("ATOM", "rank", i, i + 1, trigger_event_id=None, actor="rerank",
             ledger_path=scratch_atom, ts="2026-07-04T14:02:00+05:30",
             code_sha_value="x", corpus_hash_value=None)

    threads = [threading.Thread(target=_writer, args=(i,)) for i in range(N)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    atom_lines = scratch_atom.read_text(encoding="utf-8").splitlines()
    check(f"(4) all {N} concurrent appends landed (no loss)", len(atom_lines) == N)
    # every line is independently valid JSON with the full schema (no interleave)
    all_valid = True
    seen_new = set()
    for ln in atom_lines:
        try:
            r = json.loads(ln)
            if set(r) != required:
                all_valid = False
            seen_new.add(r["new"])
        except Exception:
            all_valid = False
    check("(4) every concurrent line is intact, well-formed JSON (no interleave)",
          all_valid)
    check(f"(4) all {N} distinct 'new' values present (no clobber)",
          len(seen_new) == N)

    # ---- (5) append() is pure-append: it never rewrites earlier lines ----
    before = scratch.read_text(encoding="utf-8")
    emit("CAMS", "iv_base", 3800, 4100,
         trigger_event_id="CAMS|2026-07-02|RESULTS|nseindia", actor="loop-L2",
         ledger_path=scratch, ts="2026-07-04T14:03:00+05:30",
         code_sha_value="x", corpus_hash_value=None)
    after = scratch.read_text(encoding="utf-8")
    check("(5) prior content is a byte-prefix of the post-append content "
          "(history never rewritten)", after.startswith(before))

    # ---- (6) code_sha() fallback is 'unknown' when git is unreachable ----
    # (We do not mutate the process git env; just assert the contract on a bogus
    #  cwd via a direct subprocess mirror of the helper's call.)
    out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(tmp),
                         capture_output=True, text=True)
    check("(6) code_sha() would fall back to 'unknown' outside a work tree "
          "(bogus-cwd git rev-parse fails)", out.returncode != 0)

    print("-" * 68)
    print(f"decision_ledger self-test: {'ALL PASS' if ok else 'FAILURES ABOVE'}")
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Append-only decision ledger (PW-21).")
    ap.add_argument("--test", action="store_true",
                    help="Run the offline self-test (scratch ledger; real ledger untouched).")
    args = ap.parse_args(argv)
    if args.test:
        return _test()
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
