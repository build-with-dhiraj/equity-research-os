#!/usr/bin/env python3
"""Retry failed YouTube transcriptions via alternate search + Apify."""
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
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(SCRIPT_DIR))

from apify_common import enqueue_failure, resolve_failure  # noqa: E402

PROGRESS = REPO_ROOT / "data/manifests/transcription-progress.json"
GATED = REPO_ROOT / "data/manifests/youtube-videos-gated.json"
ALTERNATES_MANIFEST = REPO_ROOT / "data/manifests/youtube-alternate-retries.json"

API_KEY = os.environ.get("YOUTUBE_API_KEY", "").strip()
APIFY_TOKEN = os.environ.get("APIFY_TOKEN", "").strip()
ACTOR = "supreme_coder/youtube-transcript-scraper"

SKIP_TITLE_PATTERNS = [
    re.compile(r"^private video$", re.I),
    re.compile(r"^deleted video$", re.I),
]


def yt_search(query: str, max_results: int = 5) -> list[dict]:
    params = {
        "part": "snippet",
        "q": query,
        "type": "video",
        "maxResults": max_results,
        "key": API_KEY,
    }
    url = f"https://www.googleapis.com/youtube/v3/search?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=30) as resp:
        data = json.loads(resp.read().decode())
    out = []
    for item in data.get("items", []):
        vid = item["id"]["videoId"]
        sn = item["snippet"]
        out.append({"video_id": vid, "title": sn["title"], "channel": sn["channelTitle"]})
    return out


def apify_transcribe(urls: list[str]) -> list[dict]:
    import time

    body = json.dumps({
        "urls": [{"url": u} for u in urls],
        "outputFormat": "json",
        "languages": ["en"],
    }).encode()
    req = urllib.request.Request(
        f"https://api.apify.com/v2/acts/{ACTOR.replace('/', '~')}/runs",
        data=body,
        headers={"Authorization": f"Bearer {APIFY_TOKEN}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        run = json.loads(resp.read().decode())["data"]
    run_id = run["id"]
    dataset_id = run["defaultDatasetId"]
    for _ in range(120):
        req2 = urllib.request.Request(
            f"https://api.apify.com/v2/actor-runs/{run_id}",
            headers={"Authorization": f"Bearer {APIFY_TOKEN}"},
        )
        with urllib.request.urlopen(req2, timeout=60) as resp2:
            status = json.loads(resp2.read().decode())["data"]["status"]
        if status in {"SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT"}:
            break
        time.sleep(5)
    req3 = urllib.request.Request(
        f"https://api.apify.com/v2/datasets/{dataset_id}/items",
        headers={"Authorization": f"Bearer {APIFY_TOKEN}"},
    )
    with urllib.request.urlopen(req3, timeout=120) as resp3:
        return json.loads(resp3.read().decode())


def main():
    if not API_KEY or not APIFY_TOKEN:
        print("Need YOUTUBE_API_KEY and APIFY_TOKEN", file=sys.stderr)
        sys.exit(1)

    prog = json.loads(PROGRESS.read_text())
    gated = {v["video_id"]: v for v in json.loads(GATED.read_text())["passed"]}
    failed = prog.get("failed", {})

    retryable = []
    unrecoverable = []
    for vid, info in failed.items():
        title = (info.get("title") or "").strip()
        if any(p.search(title) for p in SKIP_TITLE_PATTERNS):
            unrecoverable.append(vid)
            continue
        retryable.append((vid, title, gated.get(vid, {})))

    print(f"retryable={len(retryable)} unrecoverable={len(unrecoverable)}")

    recovered = 0
    alternates_manifest = {"alternates": {}, "unrecoverable": unrecoverable}

    for orig_vid, title, meta in retryable:
        q = re.sub(r"TIMESAVER EDIT\s*-\s*", "", title, flags=re.I).strip()
        q = re.sub(r"\s+", " ", q)[:100]
        results = yt_search(q, max_results=5)
        alt = None
        for r in results:
            if r["video_id"] == orig_vid:
                continue
            if "timesaver" in r["title"].lower():
                continue
            alt = r
            break
        if not alt:
            alternates_manifest["alternates"][orig_vid] = {"status": "no_alternate", "query": q}
            enqueue_failure(orig_vid, "youtube_alt_url", f"https://www.youtube.com/watch?v={orig_vid}", "unavailable", title=title)
            continue
        url = f"https://www.youtube.com/watch?v={alt['video_id']}"
        print(f"Retry {orig_vid} -> {alt['video_id']} | {alt['title'][:60]}", flush=True)
        try:
            items = apify_transcribe([url])
        except Exception as e:
            alternates_manifest["alternates"][orig_vid] = {"status": "apify_error", "error": str(e)}
            continue
        text = ""
        segs = []
        for item in items:
            if item.get("transcript") and isinstance(item["transcript"], list):
                segs = item["transcript"]
                text = "\n".join((s.get("text") or "").strip() for s in segs if s.get("text"))
        if not text.strip():
            alternates_manifest["alternates"][orig_vid] = {"status": "empty", "alternate": alt}
            continue
        # Save transcript + mark recovered
        tpath = ROOT / "data/transcripts" / f"{orig_vid}.json"
        tpath.write_text(json.dumps({
            "video_id": orig_vid,
            "alternate_video_id": alt["video_id"],
            "title": meta.get("title") or title,
            "alternate_title": alt["title"],
            "transcript_text": text,
            "segments": segs,
            "recovered_via_alternate": True,
        }, indent=2))
        prog["completed"][orig_vid] = {
            "title": title,
            "chars": len(text),
            "recovered": True,
            "ingestion_path": "fallback",
            "apify_actor": ACTOR,
        }
        prog["failed"].pop(orig_vid, None)
        alternates_manifest["alternates"][orig_vid] = {"status": "recovered", "alternate": alt}
        resolve_failure(orig_vid, ACTOR, "fallback")
        recovered += 1

    PROGRESS.write_text(json.dumps(prog, indent=2))
    ALTERNATES_MANIFEST.write_text(json.dumps(alternates_manifest, indent=2))
    print(f"recovered={recovered}")


if __name__ == "__main__":
    main()
