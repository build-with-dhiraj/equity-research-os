#!/usr/bin/env python3
"""Discover CNBC / buffett.cnbc.com Berkshire meeting URLs via Apify crawl.

Writes data/manifests/cnbc-meetings.json with hub + session URLs per year.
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
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(SCRIPT_DIR))

from apify_common import load_token, run_chain_for_task  # noqa: E402

OUT = REPO_ROOT / "data/manifests/cnbc-meetings.json"
ARCHIVE_HUB = "https://buffett.cnbc.com/warren-buffett-archive/"
YEARS = list(range(1994, 2025))

# Known live-updates fallbacks when buffett.cnbc.com hub is thin
CNBC_LIVE_UPDATES = {
    2024: "https://www.cnbc.com/2024/05/04/live-updates-warren-buffett-at-berkshire-hathaway-annual-meeting-2024.html",
    2023: "https://www.cnbc.com/2023/05/06/live-updates-warren-buffett-at-berkshire-hathaway-annual-meeting-2023.html",
    2022: "https://www.cnbc.com/2022/04/30/live-updates-warren-buffett-at-berkshire-hathaway-annual-meeting-2022.html",
    2021: "https://www.cnbc.com/2021/05/01/live-updates-warren-buffett-at-berkshire-hathaway-annual-meeting-2021.html",
    2020: "https://www.cnbc.com/2020/05/02/warren-buffett-berkshire-hathaway-annual-meeting-live-updates.html",
    2019: "https://www.cnbc.com/2019/05/04/warren-buffett-live-updates-berkshire-hathaway-annual-shareholder-meeting.html",
    2018: "https://www.cnbc.com/2018/05/05/warren-buffett-live-updates-berkshire-hathaway-annual-shareholder-meeting.html",
}


def hub_url(year: int) -> str:
    return f"https://buffett.cnbc.com/{year}-berkshire-hathaway-annual-meeting/"


def extract_session_links(text: str, year: int) -> list[str]:
    links: list[str] = []
    for m in re.finditer(r"https?://buffett\.cnbc\.com[^\s\"')]+", text):
        url = m.group(0).rstrip(").,]")
        low = url.lower()
        if str(year) in low and ("session" in low or "meeting" in low):
            links.append(url)
    # dedupe preserving order
    seen: set[str] = set()
    out: list[str] = []
    for u in links:
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def main() -> None:
    token = load_token()
    print("Crawling Warren Buffett Archive index...", flush=True)
    archive_text, actor, _, _ = run_chain_for_task(token, "cnbc_meeting", ARCHIVE_HUB)

    meetings = []
    for year in YEARS:
        urls: list[str] = [hub_url(year)]
        hub_text, _, _, _ = run_chain_for_task(token, "cnbc_meeting", hub_url(year))
        sessions = extract_session_links(hub_text or "", year)
        if not sessions and archive_text:
            sessions = extract_session_links(archive_text, year)
        urls.extend(sessions)
        if year in CNBC_LIVE_UPDATES:
            urls.append(CNBC_LIVE_UPDATES[year])
        # dedupe
        deduped: list[str] = []
        seen: set[str] = set()
        for u in urls:
            if u not in seen:
                seen.add(u)
                deduped.append(u)
        meetings.append(
            {
                "year": year,
                "canonical_source": True,
                "urls": deduped,
                "primary_url": deduped[0],
            }
        )
        print(f"  {year}: {len(deduped)} urls", flush=True)

    payload = {
        "description": "Berkshire annual meetings — buffett.cnbc.com hub + session pages + CNBC live-updates",
        "discovered_at": datetime.now(timezone.utc).isoformat(),
        "discovery_actor": actor,
        "meetings": meetings,
    }
    OUT.write_text(json.dumps(payload, indent=2))
    print(f"Wrote {OUT} ({len(meetings)} years)", flush=True)


if __name__ == "__main__":
    main()
