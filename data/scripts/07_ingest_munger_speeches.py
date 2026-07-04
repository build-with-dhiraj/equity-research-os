#!/usr/bin/env python3
"""Fetch Munger canonical speech text from public HTML sources + Apify fallback."""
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
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(SCRIPT_DIR))

from apify_common import enqueue_failure, load_token, run_chain_for_task  # noqa: E402

RAW_DIR = REPO_ROOT / "vault/mentors/charlie-munger/raw"
MANIFEST_PATH = REPO_ROOT / "data/manifests/munger-speeches.json"

SOURCES = [
    {
        "slug": "charlie-munger-psychology-of-human-misjudgment",
        "title": "The Psychology of Human Misjudgment (USC Law, 1995 revised)",
        "url": "https://fs.blog/great-talks/psychology-human-misjudgment/",
        "published": "1995-06-01",
    },
    {
        "slug": "charlie-munger-elementary-worldly-wisdom",
        "title": "A Lesson on Elementary, Worldly Wisdom (USC Business, 1994)",
        "url": "https://fs.blog/great-talks/a-lesson-on-worldly-wisdom/",
        "published": "1994-04-14",
    },
    {
        "slug": "charlie-munger-practical-thought",
        "title": "Practical Thought About Practical Thought",
        "url": "https://fs.blog/charlie-munger-notions/",
        "published": "1996-07-20",
    },
    {
        "slug": "charlie-munger-thinking-backward-forward",
        "title": "Thinking Backward and Forward (Inversion)",
        "url": "https://fs.blog/charlie-munger-thinking-backward-forward/",
        "published": "1996-07-20",
    },
    {
        "slug": "charlie-munger-usc-law-commencement-2007",
        "title": "USC Law Commencement Address (2007)",
        "url": "https://fs.blog/great-talks/charlie-munger-usc-law-commencement-speech/",
        "published": "2007-05-13",
    },
]


def fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "invest-vault/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        html = resp.read().decode("utf-8", errors="replace")
    html = re.sub(r"<script[\s\S]*?</script>", " ", html, flags=re.I)
    html = re.sub(r"<style[\s\S]*?</style>", " ", html, flags=re.I)
    html = re.sub(r"<[^>]+>", "\n", html)
    html = re.sub(r"\n{3,}", "\n\n", html)
    lines = [ln.strip() for ln in html.splitlines() if ln.strip()]
    return "\n\n".join(lines)


def write_raw(spec: dict, text: str, *, actor: str | None = None, ingestion_path: str = "primary") -> Path:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    out = RAW_DIR / f"{spec['slug']}.md"
    paras = [p.strip() for p in text.split("\n\n") if len(p.strip()) > 40]
    body = ["## Transcript", ""]
    for i, p in enumerate(paras[:300], 1):
        body.append(p + f" ^p-{i}")
        body.append("")
    h = hashlib.sha256(text.encode()).hexdigest()[:16]
    fm = f"""---
note_type: raw
mentor: charlie-munger
source_type: speech
title: "{spec['title']}"
source_url: "{spec['url']}"
published: {spec['published']}
captured_at: {datetime.now(timezone.utc).date().isoformat()}
status: draft
content_hash: "{h}"
apify_actor: "{actor or ''}"
ingestion_path: {ingestion_path}
also_seen_in: []
---

# {spec['title']}

Source: {spec['url']}

"""
    out.write_text(fm + "\n".join(body))
    return out


def main():
    token = load_token()
    manifest = {}
    for spec in SOURCES:
        out = RAW_DIR / f"{spec['slug']}.md"
        if out.exists():
            manifest[spec['slug']] = "exists"
            continue
        print(f"Fetching {spec['slug']}...", flush=True)
        text = ""
        actor = None
        path = "primary"
        try:
            text = fetch_text(spec["url"])
        except Exception as e:
            print(f"  primary failed: {e}", flush=True)
        if len(text) < 1000:
            search_q = f"{spec['title']} charlie munger transcript site:fs.blog"
            fb, actor, _, _ = run_chain_for_task(token, "web_page", search_q)
            if fb and len(fb) > len(text):
                text = fb
                path = "fallback"
        if len(text) < 1000:
            enqueue_failure(spec["slug"], "fs_blog_speech", spec["url"], "parse_fail", title=spec["title"])
            manifest[spec['slug']] = {"error": "too_short_or_failed"}
            continue
        path_written = write_raw(spec, text, actor=actor, ingestion_path=path)
        manifest[spec['slug']] = {"path": str(path_written), "chars": len(text), "ingestion_path": path}
        print(f"  -> {len(text)} chars ({path})", flush=True)
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
