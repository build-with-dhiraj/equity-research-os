#!/usr/bin/env python3
"""One ingestion-completion tick: reconcile failures, optional distill batch, status."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path("/Users/Dhiraj/dev/invest")
SCRIPTS = ROOT / "data/scripts"


def run(script: str, *args: str) -> int:
    cmd = [sys.executable, str(SCRIPTS / script), *args]
    print(f"\n>>> {' '.join(cmd)}", flush=True)
    return subprocess.call(cmd, cwd=ROOT)


def main() -> None:
    run("19_reconcile_ingestion_failures.py")
    run("18_resolve_youtube_via_cnbc.py")

    # Mark whisper-completed again after reconcile
    run("19_reconcile_ingestion_failures.py")

    status = subprocess.check_output([sys.executable, str(SCRIPTS / "20_corpus_ingestion_status.py")], cwd=ROOT)
    st = json.loads(status.decode())
    print("\n=== STATUS ===", flush=True)
    print(json.dumps(st, indent=2), flush=True)

    if not st.get("ingestion_complete"):
        # One Munger Hindi clip left in core queue — skip; ingestion = sources not distill
        pass

    # Processing: distill prioritized batch while ingestion winds down
    run("15_distill_atomics_azure.py", "--limit", "50")

    status2 = subprocess.check_output([sys.executable, str(SCRIPTS / "20_corpus_ingestion_status.py")], cwd=ROOT)
    print("\n=== FINAL STATUS ===", flush=True)
    print(status2.decode(), flush=True)


if __name__ == "__main__":
    main()
