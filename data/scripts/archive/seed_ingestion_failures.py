#!/usr/bin/env python3
"""Build ingestion-failures.json from existing manifests."""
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

PROGRESS = REPO_ROOT / "data/manifests/transcription-progress.json"
BERKSHIRE = REPO_ROOT / "data/manifests/berkshire-letters.json"
GATED = REPO_ROOT / "data/manifests/youtube-videos-gated.json"
OUT = REPO_ROOT / "data/manifests/ingestion-failures.json"

SKIP_TITLE = re.compile(r"^(private video|deleted video)$", re.I)


def classify_youtube_failure(title: str, error: str | None) -> str:
    t = (title or "").strip()
    if SKIP_TITLE.search(t):
        return "deleted" if "deleted" in t.lower() else "private"
    if error == "empty_transcript":
        return "no_caption"
    if "TIMESAVER" in t.upper():
        return "unavailable"
    return error or "unknown"


def main() -> None:
    items: dict[str, dict] = {}

    prog = json.loads(PROGRESS.read_text())
    gated = {v["video_id"]: v for v in json.loads(GATED.read_text())["passed"]}
    for vid, info in prog.get("failed", {}).items():
        meta = gated.get(vid, {})
        title = info.get("title") or meta.get("title") or vid
        reason = classify_youtube_failure(title, info.get("error"))
        task = "youtube_alt_url" if reason in {"deleted", "private", "unavailable"} else "youtube_caption"
        items[vid] = {
            "id": vid,
            "task": task,
            "source_url": f"https://www.youtube.com/watch?v={vid}",
            "title": title,
            "failure_reason": reason,
            "attempts": [],
            "resolved": False,
            "meta": {"mentor_bucket": meta.get("mentor_bucket")},
        }

    if BERKSHIRE.exists():
        bl = json.loads(BERKSHIRE.read_text())
        for year, info in bl.get("letters", {}).items():
            status = info.get("status")
            if status in {"exists", "ingested"}:
                continue
            y = int(year)
            if y >= 2003:
                url = f"https://www.berkshirehathaway.com/letters/{year}ltr.pdf"
                task = "pdf_text"
            else:
                url = f"https://www.berkshirehathaway.com/letters/{year}.html"
                task = "web_page"
            items[f"berkshire-letter-{year}"] = {
                "id": f"berkshire-letter-{year}",
                "task": task,
                "source_url": url,
                "title": f"Berkshire Hathaway Shareholder Letter {year}",
                "failure_reason": status or "fetch_fail",
                "attempts": [],
                "resolved": False,
                "meta": {"year": year},
            }

    # Munger Tier-S speeches pending (not yet in vault)
    pending_munger = [
        {
            "id": "munger-practical-thought",
            "title": "Practical Thought About Practical Thought",
            "url": "https://fs.blog/great-talks/practical-thought-about-practical-thought/",
            "published": "1996-07-20",
        },
        {
            "id": "munger-usc-law-2007",
            "title": "USC Law Commencement Address (2007)",
            "url": "https://fs.blog/great-talks/charlie-munger-the-usc-law-school-speech/",
            "published": "2007-05-13",
        },
        {
            "id": "munger-harvard-1995",
            "title": "Harvard University Speech — Psychology of Human Misjudgment (text)",
            "url": "https://fs.blog/great-talks/psychology-human-misjudgment/",
            "published": "1995-06-01",
        },
        {
            "id": "munger-usc-business-1994",
            "title": "USC Business School — Elementary Worldly Wisdom (text)",
            "url": "https://fs.blog/great-talks/a-lesson-on-worldly-wisdom/",
            "published": "1994-04-14",
        },
    ]
    raw_dir = ROOT / "vault/mentors/charlie-munger/raw"
    for spec in pending_munger:
        slug = spec["id"].replace("munger-", "charlie-munger-").replace("munger-", "charlie-munger-")
        # check if already ingested by slug pattern
        exists = any(raw_dir.glob(f"*{spec['id'].split('-', 1)[-1]}*")) or any(
            p.name for p in raw_dir.glob("*.md") if spec["url"] in p.read_text(errors="ignore")[:500]
        )
        if exists:
            continue
        items[spec["id"]] = {
            "id": spec["id"],
            "task": "fs_blog_speech",
            "source_url": spec["url"],
            "title": spec["title"],
            "failure_reason": "not_ingested",
            "attempts": [],
            "resolved": False,
            "meta": {"published": spec["published"]},
        }

    out = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(items),
        "items": list(items.values()),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2))
    print(f"Wrote {len(items)} failure queue items to {OUT}")


if __name__ == "__main__":
    main()
