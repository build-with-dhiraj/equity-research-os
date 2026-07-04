#!/usr/bin/env python3
"""Loop tick: monitor distill, run next batch, report whether to continue looping."""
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
import subprocess
import sys
from pathlib import Path

SCRIPTS = REPO_ROOT / "data/scripts"
DISTILL_LOG = REPO_ROOT / "data/scratch/distill-batch.log"
DISTILL_LOCK = REPO_ROOT / "data/scratch/distill-batch.pid"


def distill_running() -> bool:
    if not DISTILL_LOCK.exists():
        return False
    pid = DISTILL_LOCK.read_text().strip()
    if not pid.isdigit():
        return False
    return subprocess.call(["kill", "-0", pid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0


def main() -> None:
    status = json.loads(
        subprocess.check_output([sys.executable, str(SCRIPTS / "20_corpus_ingestion_status.py")], cwd=ROOT)
    )
    continue_loop = False
    last_distilled = -1

    if distill_running():
        print("distill batch still running", flush=True)
        continue_loop = True
    else:
        log_tail = DISTILL_LOG.read_text(errors="replace")[-2000:] if DISTILL_LOG.exists() else ""
        if "Distilled 0 raw notes" in log_tail:
            last_distilled = 0
        elif "Done. Distilled" in log_tail:
            import re

            m = re.search(r"Distilled (\d+) raw notes", log_tail)
            last_distilled = int(m.group(1)) if m else 0

        if last_distilled != 0:
            print("starting distill batch --limit 50", flush=True)
            proc = subprocess.Popen(
                [sys.executable, str(SCRIPTS / "15_distill_atomics_azure.py"), "--limit", "50"],
                cwd=ROOT,
                stdout=open(DISTILL_LOG, "a"),
                stderr=subprocess.STDOUT,
            )
            DISTILL_LOCK.write_text(str(proc.pid))
            continue_loop = True
        else:
            print("distill backlog exhausted", flush=True)

    out = {**status, "continue_loop": continue_loop, "last_distilled": last_distilled}
    print(json.dumps(out, indent=2), flush=True)


if __name__ == "__main__":
    main()
