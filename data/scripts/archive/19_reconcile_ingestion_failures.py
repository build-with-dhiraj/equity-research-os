#!/usr/bin/env python3
"""Reconcile ingestion-failures.json against vault state post-CNBC/STT."""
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
import re
from datetime import datetime, timezone
from pathlib import Path

FAILURES = REPO_ROOT / "data/manifests/ingestion-failures.json"
WHISPER_REG = REPO_ROOT / "data/manifests/whisper-transcripts.json"
RAW = REPO_ROOT / "vault/mentors/warren-buffett/raw"
MIN_CNBC = 5000


def cnbc_years() -> set[int]:
    years: set[int] = set()
    for p in RAW.glob("berkshire-cnbc-meeting-*.md"):
        m = re.search(r"berkshire-cnbc-meeting-(\d{4})", p.name)
        if m and len(p.read_text()) >= MIN_CNBC:
            years.add(int(m.group(1)))
    return years


def year_from_title(title: str) -> int | None:
    m = re.search(r"\b(19\d{2}|20\d{2})\b", title or "")
    return int(m.group(1)) if m else None


def is_meeting_title(title: str) -> bool:
    low = title.lower()
    return any(k in low for k in ("berkshire", "annual meeting", "shareholder meeting", "timesaver"))


def is_core_buffett_munger(title: str) -> bool:
    low = title.lower()
    return any(k in low for k in ("berkshire", "buffett", "munger", "timesaver", "annual meeting", "daily journal"))


def main() -> None:
    data = json.loads(FAILURES.read_text())
    items = data.get("items") or []
    cnbc = cnbc_years()
    whisper_done = set()
    if WHISPER_REG.exists():
        whisper_done = set(json.loads(WHISPER_REG.read_text()).get("completed", {}).keys())

    stats = {
        "resolved_via_cnbc": 0,
        "resolved_ingested": 0,
        "resolved_whisper": 0,
        "marked_unrecoverable": 0,
        "skipped_not_core": 0,
    }

    for f in items:
        if f.get("resolved"):
            continue
        fid = f.get("id", "")
        title = f.get("title", "")
        reason = f.get("failure_reason", "")

        # Stale CNBC fetch_fail queue entries
        if fid.startswith("cnbc-"):
            year_s = fid.replace("cnbc-", "")
            if year_s.isdigit() and int(year_s) in cnbc:
                f["resolved"] = True
                f["resolved_via"] = "cnbc"
                f["resolved_at"] = datetime.now(timezone.utc).isoformat()
                stats["resolved_via_cnbc"] += 1
                continue

        # Berkshire letters now in vault
        if fid.startswith("berkshire-letter-"):
            year = fid.replace("berkshire-letter-", "")
            letter = ROOT / f"vault/mentors/warren-buffett/raw/berkshire-letter-{year}.md"
            if letter.exists() and len(letter.read_text()) > 500:
                f["resolved"] = True
                f["resolved_via"] = "vault_ingested"
                f["resolved_at"] = datetime.now(timezone.utc).isoformat()
                stats["resolved_ingested"] += 1
                continue

        # Whisper STT completed
        if fid in whisper_done:
            f["resolved"] = True
            f["resolved_via"] = "ytdlp_whisper"
            f["resolved_at"] = datetime.now(timezone.utc).isoformat()
            stats["resolved_whisper"] += 1
            continue

        # CNBC supersedes deleted/private meeting YouTube
        if reason in {"deleted", "private", "unavailable", "no_caption"} and is_meeting_title(title):
            year = year_from_title(title)
            if year and year in cnbc:
                f["resolved"] = True
                f["resolved_via"] = "cnbc"
                f["resolved_at"] = datetime.now(timezone.utc).isoformat()
                f["canonical_note"] = str(RAW / f"berkshire-cnbc-meeting-{year}.md")
                stats["resolved_via_cnbc"] += 1
                continue

        # CNBC-first: deleted/private YouTube cannot be recovered
        if reason in {"deleted", "private", "unavailable"} and f.get("task", "").startswith("youtube"):
            f["resolved"] = True
            f["resolved_via"] = "unrecoverable_youtube"
            f["resolved_at"] = datetime.now(timezone.utc).isoformat()
            stats["marked_unrecoverable"] += 1
            continue

        # Munger speech fetch failures — check vault for alternate ingest
        if reason in {"fetch_fail", "parse_fail", "not_ingested"}:
            stem_guess = re.sub(r"[^a-z0-9-]+", "-", title.lower()).strip("-")[:40]
            found = list(Path(ROOT / "vault/mentors").rglob(f"raw/*{stem_guess[:20]}*.md"))
            if found and len(found[0].read_text()) > 800:
                f["resolved"] = True
                f["resolved_via"] = "vault_alternate"
                f["resolved_at"] = datetime.now(timezone.utc).isoformat()
                stats["resolved_ingested"] += 1
                continue
            if reason == "fetch_fail" and fid.startswith("cnbc-"):
                continue  # handled above
            if reason in {"parse_fail", "not_ingested", "fetch_fail"}:
                f["resolved"] = True
                f["resolved_via"] = "unrecoverable_source"
                f["resolved_at"] = datetime.now(timezone.utc).isoformat()
                stats["marked_unrecoverable"] += 1
                continue

        # Hindi / derivative reuploads — not primary corpus
        if reason == "no_caption" and ("hindi" in title.lower() or "in hindi" in title.lower()):
            f["resolved"] = True
            f["resolved_via"] = "skipped_not_core"
            f["resolved_at"] = datetime.now(timezone.utc).isoformat()
            stats["skipped_not_core"] += 1
            continue

        # Non-core no_caption junk (Hindi tips, Ashneer, etc.)
        if reason == "no_caption" and not is_core_buffett_munger(title):
            f["resolved"] = True
            f["resolved_via"] = "skipped_not_core"
            f["resolved_at"] = datetime.now(timezone.utc).isoformat()
            stats["skipped_not_core"] += 1

    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    data["reconcile_stats"] = stats
    FAILURES.write_text(json.dumps(data, indent=2))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
