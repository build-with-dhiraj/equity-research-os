#!/usr/bin/env python3
"""Ingest CNBC / buffett.cnbc.com Berkshire annual meeting transcripts as vault raw notes."""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(SCRIPT_DIR))

from apify_common import enqueue_failure, load_token, run_chain_for_task  # noqa: E402
from azure_llm import extract_transcript_from_markdown  # noqa: E402

MANIFEST = REPO_ROOT / "data/manifests/cnbc-meetings.json"
RAW_DIR = REPO_ROOT / "vault/mentors/warren-buffett/raw"
OUT_MANIFEST = REPO_ROOT / "data/manifests/cnbc-meetings-ingested.json"
MIN_CHARS = 5000

CNBC_LIVE_UPDATES = {
    2024: "https://www.cnbc.com/2024/05/04/live-updates-warren-buffett-at-berkshire-hathaway-annual-meeting-2024.html",
    2023: "https://www.cnbc.com/2023/05/06/live-updates-warren-buffett-at-berkshire-hathaway-annual-meeting-2023.html",
    2022: "https://www.cnbc.com/2022/04/30/live-updates-warren-buffett-at-berkshire-hathaway-annual-meeting-2022.html",
    2021: "https://www.cnbc.com/2021/05/01/live-updates-warren-buffett-at-berkshire-hathaway-annual-meeting-2021.html",
    2020: "https://www.cnbc.com/2020/05/02/warren-buffett-berkshire-hathaway-annual-meeting-live-updates.html",
}


def hub_url(year: int) -> str:
    return f"https://buffett.cnbc.com/{year}-berkshire-hathaway-annual-meeting/"


def meeting_urls(entry: dict) -> list[str]:
    if entry.get("urls"):
        return list(entry["urls"])
    urls = [entry.get("url") or entry.get("primary_url") or hub_url(entry["year"])]
    year = entry["year"]
    if year in CNBC_LIVE_UPDATES:
        urls.append(CNBC_LIVE_UPDATES[year])
    if hub_url(year) not in urls:
        urls.insert(0, hub_url(year))
    deduped: list[str] = []
    seen: set[str] = set()
    for u in urls:
        if u and u not in seen:
            seen.add(u)
            deduped.append(u)
    return deduped


def fetch_via_apify(token: str, url: str, year: int) -> tuple[str, str | None]:
    text, actor, _, _ = run_chain_for_task(token, "cnbc_meeting", url)
    if text and len(text) >= MIN_CHARS:
        return text, actor
    search_q = f"site:buffett.cnbc.com {year} berkshire morning afternoon session transcript"
    text2, actor2, _, _ = run_chain_for_task(
        token, "cnbc_meeting", url, extra_vars={"search_query": search_q}
    )
    return (text2 or text or ""), actor2 or actor


def write_note(year: int, url: str, text: str, *, actor: str | None, ingestion_path: str) -> Path:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    slug = f"berkshire-cnbc-meeting-{year}"
    out = RAW_DIR / f"{slug}.md"
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if len(p.strip()) > 40]
    body = ["## Transcript", ""]
    for i, p in enumerate(paras[:800], 1):
        body.append(p + f" ^p-{i}")
        body.append("")
    h = hashlib.sha256(text.encode()).hexdigest()[:16]
    fm = f"""---
note_type: raw
mentor: joint
source_type: meeting_transcript
title: "Berkshire Hathaway Annual Meeting {year} (CNBC)"
source_url: "{url}"
published: {year}-05-01
captured_at: {datetime.now(timezone.utc).date().isoformat()}
status: draft
canonical_source: true
content_hash: "{h}"
apify_actor: "{actor or ''}"
ingestion_path: {ingestion_path}
also_seen_in: []
---

# Berkshire Hathaway Annual Meeting {year} (CNBC)

Source: {url}

"""
    out.write_text(fm + "\n".join(body))
    return out


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--years", help="Comma-separated years only (e.g. 2024,2020)")
    args = ap.parse_args()
    year_filter = {int(y) for y in args.years.split(",")} if args.years else None

    data = json.loads(MANIFEST.read_text())
    token = load_token()
    results = {"as_of": datetime.now(timezone.utc).isoformat(), "meetings": {}}
    ok = skip = fail = 0

    for m in data["meetings"]:
        year = m["year"]
        if year_filter and year not in year_filter:
            continue
        slug = f"berkshire-cnbc-meeting-{year}"
        out = RAW_DIR / f"{slug}.md"
        if out.exists() and len(out.read_text()) >= MIN_CHARS:
            results["meetings"][str(year)] = {"status": "exists", "path": str(out)}
            skip += 1
            continue

        urls = meeting_urls(m)
        print(f"Fetching CNBC {year} ({len(urls)} urls)...", flush=True)
        combined: list[str] = []
        actor = None
        primary_url = urls[0]
        for url in urls:
            chunk, act = fetch_via_apify(token, url, year)
            if act:
                actor = act
            if chunk and len(chunk) > 400:
                combined.append(f"## Source: {url}\n\n{chunk}")
        text = "\n\n".join(combined)
        path = "apify-multi"
        if text and len(text) < MIN_CHARS:
            cleaned = extract_transcript_from_markdown(text, title=f"CNBC Berkshire Meeting {year}", year=year)
            if cleaned and len(cleaned) >= MIN_CHARS:
                text = cleaned
                actor = (actor or "apify") + "+azure-gpt-4.1"
                path = "apify+azure"
        if not text or len(text) < MIN_CHARS:
            enqueue_failure(f"cnbc-{year}", "cnbc_meeting", primary_url, "fetch_fail", title=f"CNBC meeting {year}")
            results["meetings"][str(year)] = {"status": "failed", "chars": len(text or "")}
            fail += 1
            continue
        p = write_note(year, primary_url, text, actor=actor, ingestion_path=path)
        results["meetings"][str(year)] = {"status": "ingested", "chars": len(text), "path": str(p), "ingestion_path": path}
        ok += 1
        print(f"  -> {len(text)} chars ({path})", flush=True)

    results["stats"] = {"ingested": ok, "skipped": skip, "failed": fail}
    OUT_MANIFEST.write_text(json.dumps(results, indent=2))
    print(json.dumps(results["stats"], indent=2))


if __name__ == "__main__":
    main()
