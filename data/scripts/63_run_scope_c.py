#!/usr/bin/env python3
"""63_run_scope_c.py — detached, resumable, halt-on-failure Scope-C ingest runner.

Drives the proven per-channel harness ``62_ingest_youtube_channel.py`` across the
14 RESOLVED Scope-C channels, SERIALLY, smallest/safest-first so any problem
surfaces cheap. Mirrors the jove ``round3_runner.py`` discipline: subprocess the
harness, parse its structured result, append a single human-readable run log, and
HALT THE WHOLE RUNNER the moment a binding-canary auto-revert occurs.

Why a separate runner (not ``62 --manifest``):
  * ``62 --manifest`` runs ALL channels then commits ONCE at the end and keeps
    going past a revert. For an unattended multi-hour run we instead invoke the
    harness ONE CHANNEL AT A TIME (each commits itself), so:
      - a re-launch RESUMES from the first not-yet-done channel (idempotent),
      - the Apify capture registry cache means no channel ever re-spends Apify,
      - a canary auto-revert on channel N HALTS immediately (channels N+1.. are
        never touched) and leaves a clear FAILED marker.

Resume signals (a channel is "done" and skipped if ANY hold):
  1. ``vault/perspectives/<author_slug>/`` already exists  (the durable, committed
     artifact — survives across launches), OR
  2. the channel-ingest-log records a terminal-success result for this label
     (``written`` / ``written-no-commit`` / ``nothing-accepted`` / ``no-*``).

HALT signals (stop the whole runner, write FAILED marker, exit non-zero):
  * the harness exits non-zero, OR
  * its logged result is ``reverted`` (binding canary displaced -> auto-revert), OR
  * its logged result is ``error``.

Launch (detached, survives the launching shell/turn):
    cd <repo> && set -a && source .env && set +a && \
      PYTHONPATH=. nohup .venv/bin/python data/scripts/63_run_scope_c.py \
      >> data/manifests/scope-c-run.log 2>&1 &

Re-launch the SAME command after an interruption to resume. The runner is safe to
re-run: done channels are skipped, the in-flight channel (if any) replays its
cached transcripts for free.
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
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


PY = str(REPO_ROOT / ".venv/bin/python")
HARNESS = str(REPO_ROOT / "data/scripts/62_ingest_youtube_channel.py")
MANIFEST_PATH = REPO_ROOT / "data/manifests/youtube-scope-c.json"
INGEST_LOG = REPO_ROOT / "data/manifests/youtube-channel-ingest-log.json"
PERSPECTIVES_ROOT = REPO_ROOT / "vault/perspectives"
RUN_LOG = REPO_ROOT / "data/manifests/scope-c-run.log"
FAILED_MARKER = REPO_ROOT / "data/manifests/scope-c-run.FAILED"
DONE_MARKER = REPO_ROOT / "data/manifests/scope-c-run.DONE"

# Smallest/safest-first order (the two already-committed channels stay in the list
# so the resume-skip is explicit and auditable, not implied by omission).
CHANNEL_ORDER = [
    "Solidarity / Manish Gupta",          # 4   uploads   (DONE — committed)
    "Stallion Asset / Amit Jeswani",      # 71  uploads
    "ValueQuest / Ravi Dharamshi",        # 109 uploads
    "WhiteOak Capital / Prashant Khemka",  # 267 uploads  (filter:longform)
    "Mohnish Pabrai",                     # 121 uploads
    "Guy Spier",                          # 154 uploads
    "Safal Niveshak / Vishal Khandelwal",  # 256 uploads
    "Howard Marks",                       # 285 uploads  (Oaktree)
    "Marcellus / Saurabh Mukherjea",      # 425 uploads
    "SOIC",                               # 556 uploads
    "PPFAS Mutual Fund / Rajeev Thakkar",  # 560 uploads
    "Fundsmith / Terry Smith",            # 27  uploads   (DONE — committed)
    "Aswath Damodaran",                   # 1406 uploads
    "Motilal Oswal WCS / Raamdeo Agrawal",  # 5547 uploads (filter:longform; long pole)
]

# Harness results that mean "this channel is finished, move on" (not a failure).
TERMINAL_OK = {
    "written", "written-no-commit", "nothing-accepted",
    "no-transcripts", "no-videos-after-filter", "skipped-unresolved", "dry-run",
}
# Harness results that mean "HALT the whole runner".
HALT_RESULTS = {"reverted", "error"}


def _slugify(s: str) -> str:
    """Match 60_ingest_external._slugify exactly (so author-dir skip lines up)."""
    return re.sub(r"[^a-z0-9-]+", "-", s.lower()).strip("-")[:80]


def log(msg: str) -> None:
    line = f"[{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}] {msg}"
    print(line, flush=True)
    with RUN_LOG.open("a") as f:
        f.write(line + "\n")


def load_manifest_by_label() -> dict:
    data = json.loads(MANIFEST_PATH.read_text())
    return {e["label"]: e for e in data}


def author_slug_for(label: str) -> str:
    return _slugify(label.split("/")[-1].strip() or label)


def latest_logged_result(label: str) -> str | None:
    """Most recent channel-ingest-log result for this label (None if never run)."""
    if not INGEST_LOG.exists():
        return None
    try:
        runs = json.loads(INGEST_LOG.read_text()).get("runs", [])
    except Exception:
        return None
    for r in reversed(runs):
        if r.get("label") == label:
            return r.get("result")
    return None


def latest_log_entry(label: str) -> dict | None:
    if not INGEST_LOG.exists():
        return None
    try:
        runs = json.loads(INGEST_LOG.read_text()).get("runs", [])
    except Exception:
        return None
    for r in reversed(runs):
        if r.get("label") == label:
            return r
    return None


def is_done(label: str) -> tuple[bool, str]:
    """A channel is done if its committed perspectives dir exists OR the ingest-log
    records a terminal-success result. Returns (done, reason)."""
    author_dir = PERSPECTIVES_ROOT / author_slug_for(label)
    if author_dir.exists() and any(author_dir.rglob("*.md")):
        return True, f"perspectives dir exists ({author_dir.name})"
    res = latest_logged_result(label)
    if res in TERMINAL_OK:
        return True, f"ingest-log result={res}"
    return False, ""


def items_row_count() -> int | None:
    try:
        import lancedb
        db = lancedb.connect(str(REPO_ROOT / "vault/.lancedb"))
        if "items" not in db.table_names():
            return None
        return db.open_table("items").count_rows()
    except Exception:
        return None


def report_channel(label: str, entry: dict | None, rc: int) -> None:
    """Append the rich per-channel summary line from the harness's ingest-log
    entry (tier breakdown, atomics, canary, items delta)."""
    if not entry:
        log(f"    [{label}] no ingest-log entry found (exit={rc}); "
            f"check raw harness output above.")
        return
    tx = entry.get("transcription", {}) or {}
    delta = entry.get("items_delta", {}) or {}
    log(f"    [{label}] result={entry.get('result')} "
        f"canary={'PASS' if entry.get('canary_passed') else 'FAIL'} "
        f"written={entry.get('n_written')} (exit={rc})")
    log(f"      tiers: requested={tx.get('requested')} cache={tx.get('from_cache')} "
        f"apify_batch={tx.get('apify_batch')} whisper_backlog={tx.get('whisper_backlog')} "
        f"errors={tx.get('errors')} apify_runs={tx.get('apify_runs')}")
    log(f"      enum={entry.get('n_enumerated')} kept={entry.get('n_kept_after_filter')} "
        f"transcribed={entry.get('n_transcribed')} "
        f"accepted={entry.get('n_checker_accepted')} "
        f"items_delta={delta.get('before')}->{delta.get('after')} "
        f"(+{delta.get('delta')})")


def run_channel(label: str, entry: dict) -> tuple[int, dict | None]:
    """Invoke the harness for ONE channel. The harness commits itself on success.
    Returns (exit_code, latest_ingest_log_entry_for_this_label)."""
    cmd = [PY, HARNESS, "--channel", label]
    log(f"    invoking: {' '.join(cmd[:2])} --channel {label!r}")
    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd, cwd=str(REPO_ROOT),
        env={**os.environ, "PYTHONPATH": "."},
        stdout=sys.stdout, stderr=sys.stderr,  # stream through to the run log
    )
    dt = time.perf_counter() - t0
    log(f"    harness exit={proc.returncode} in {dt/60:.1f} min")
    return proc.returncode, latest_log_entry(label)


def write_failed(label: str, reason: str, entry: dict | None) -> None:
    payload = {
        "failed_at": datetime.now(timezone.utc).isoformat(),
        "channel": label,
        "reason": reason,
        "ingest_log_entry": entry,
        "note": "Runner HALTED. Fix the cause, then re-launch the SAME nohup "
                "command — done channels are skipped, the failed channel retries "
                "(cached transcripts replay for free).",
    }
    FAILED_MARKER.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    log(f"!!! FAILED MARKER -> {FAILED_MARKER}")


def main() -> int:
    log("=" * 78)
    log("### SCOPE-C RUN START — 14 resolved channels, serial, smallest-first, "
        "HALT-on-canary-revert")
    # a stale FAILED marker from a prior aborted run shouldn't block a fresh launch;
    # we clear it at start (its content is preserved in this run's log history).
    if FAILED_MARKER.exists():
        log(f"    clearing prior FAILED marker {FAILED_MARKER.name} (re-launch)")
        FAILED_MARKER.unlink()
    if DONE_MARKER.exists():
        DONE_MARKER.unlink()

    by_label = load_manifest_by_label()
    rows0 = items_row_count()
    log(f"    items table rows at start: {rows0}")

    processed = 0
    for label in CHANNEL_ORDER:
        entry = by_label.get(label)
        if entry is None:
            log(f"  -- {label}: NOT IN MANIFEST — skipping (manifest drift?)")
            continue
        if entry.get("status") != "resolved":
            log(f"  -- {label}: status={entry.get('status')} — skipping "
                f"(no official channel)")
            continue

        done, why = is_done(label)
        if done:
            log(f"  == {label}: already done ({why}) — SKIP")
            continue

        log("-" * 78)
        log(f"  >> CHANNEL: {label} "
            f"(filter={entry.get('filter') or 'keep-all'}, "
            f"videoCount~{entry.get('videoCount')})")
        try:
            rc, log_entry = run_channel(label, entry)
        except Exception as e:  # noqa: BLE001 — runner-level fault
            log(f"!!! RUNNER EXCEPTION on {label}: {e!r}")
            write_failed(label, f"runner exception: {e!r}", latest_log_entry(label))
            return 1

        report_channel(label, log_entry, rc)
        result = (log_entry or {}).get("result")

        # ---- HALT conditions ------------------------------------------------
        if rc != 0:
            log(f"!!! HALT: harness exited non-zero (exit={rc}) on {label}.")
            write_failed(label, f"harness exit={rc} result={result}", log_entry)
            return 1
        if result in HALT_RESULTS:
            log(f"!!! HALT: harness result={result} on {label} "
                f"(binding canary auto-revert / error). NOT continuing past a revert.")
            write_failed(label, f"harness result={result}", log_entry)
            return 1
        if result not in TERMINAL_OK:
            # unknown/None result with a zero exit — be conservative and halt for
            # review rather than silently marching on.
            log(f"!!! HALT: harness returned 0 but result={result!r} is not a known "
                f"terminal-OK state on {label}. Stopping for review.")
            write_failed(label, f"unexpected result={result!r} exit=0", log_entry)
            return 1

        processed += 1
        log(f"  ++ {label}: OK ({result}). Continuing.")

    rows1 = items_row_count()
    log("=" * 78)
    log(f"### SCOPE-C RUN COMPLETE — channels processed this launch: {processed}. "
        f"items rows {rows0} -> {rows1}.")
    DONE_MARKER.write_text(json.dumps({
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "channels_processed_this_launch": processed,
        "items_rows": {"before": rows0, "after": rows1},
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
