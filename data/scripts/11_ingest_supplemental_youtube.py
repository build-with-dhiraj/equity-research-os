#!/usr/bin/env python3
"""Ingest curated YouTube URLs from Buffett Munger YouTube Learning Resources.md.

Caption path first (Apify supreme_coder); tags canonical_source: true for Tier-S Munger speeches.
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

import argparse
import hashlib
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(SCRIPT_DIR))

from apify_common import actor_ref, load_token, wait_for_run  # noqa: E402

LEARNING_MD = REPO_ROOT / "Buffett Munger YouTube Learning Resources.md"
REGISTRY = REPO_ROOT / "data/manifests/supplemental-youtube.json"
TRANSCRIPTS = REPO_ROOT / "data/transcripts"
RAW = REPO_ROOT / "vault/mentors"
ACTOR = "supreme_coder/youtube-transcript-scraper"
APIFY_BASE = "https://api.apify.com/v2"

TIER_S_VIDEO_IDS = {
    "4ICaAKuAudQ",  # Psychology of Human Misjudgment
    "NkLHxMWAZgQ", "u81l7rM2yl8", "dEgInpXxxHI", "KzD0Nd1KIyY", "OIXJ9-7W6II",  # USC 2007
    "Pph3Bg8Pihg", "K6RS_PqudxU", "ZFZXrllDOfY", "hbQTcaFw0Xs", "amSfTR6jNn0",  # Ross 2017
}


def parse_learning_md() -> list[dict]:
    text = LEARNING_MD.read_text()
    entries: list[dict] = []
    for m in re.finditer(r"https?://(?:www\.|music\.)?youtube\.com/(?:watch\?v=|playlist\?list=)([^\s|)]+)", text):
        ref = m.group(1).split("&")[0].replace("\\_", "_")
        if ref.startswith("PL"):
            entries.append({"kind": "playlist", "ref": ref})
        else:
            vid = ref[:11]
            entries.append({"kind": "video", "video_id": vid, "url": f"https://www.youtube.com/watch?v={vid}"})
    # dedupe videos
    seen: set[str] = set()
    out: list[dict] = []
    for e in entries:
        key = e.get("video_id") or e.get("ref")
        if key in seen:
            continue
        seen.add(key)
        out.append(e)
    return out


def apify_post(token: str, path: str, body: dict) -> dict:
    req = urllib.request.Request(
        f"{APIFY_BASE}{path}",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        if e.code == 402:
            return {"data": {"id": ""}}
        raise


def transcribe_via_ytdlp(url: str) -> str:
    import subprocess
    import tempfile

    ytdlp = "/opt/homebrew/bin/yt-dlp"
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "sub"
        cmd = [
            ytdlp,
            "--write-auto-subs",
            "--write-subs",
            "--sub-langs", "en.*,en",
            "--convert-subs", "vtt",
            "--skip-download",
            "-o", str(out),
            url,
        ]
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=300)
        except Exception:
            return ""
        vtts = list(Path(tmp).glob("*.vtt"))
        if not vtts:
            return ""
        raw = vtts[0].read_text(errors="replace")
        lines = []
        for line in raw.splitlines():
            if line.startswith("WEBVTT") or "-->" in line or line.strip().isdigit():
                continue
            t = re.sub(r"<[^>]+>", "", line).strip()
            if t and (not lines or t != lines[-1]):
                lines.append(t)
        return " ".join(lines)


def transcribe_video(token: str, url: str) -> tuple[str, str | None]:
    text = transcribe_via_ytdlp(url)
    if len(text) >= 300:
        return text, "yt-dlp-subs"
    run = apify_post(
        token,
        f"/acts/{actor_ref(ACTOR)}/runs",
        {"urls": [{"url": url}], "outputFormat": "json", "languages": ["en"]},
    )
    run_id = (run.get("data") or {}).get("id")
    if not run_id:
        return "", None
    final = wait_for_run(token, run_id, max_wait_sec=900)
    if final.get("status") != "SUCCEEDED":
        return "", None
    ds = final.get("defaultDatasetId")
    req = urllib.request.Request(
        f"{APIFY_BASE}/datasets/{ds}/items",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        items = json.loads(resp.read().decode())
    if not items:
        return "", ACTOR
    item = items[0]
    segs = item.get("transcript") or item.get("segments") or []
    if isinstance(segs, list):
        text = " ".join(
            (s.get("text") if isinstance(s, dict) else str(s)).strip() for s in segs
        )
    else:
        text = item.get("text") or item.get("transcript") or ""
    return text.strip(), ACTOR


def mentor_for(video_id: str, title: str) -> str:
    if video_id in TIER_S_VIDEO_IDS or "munger" in title.lower():
        return "charlie-munger"
    return "warren-buffett"


def write_note(video_id: str, url: str, title: str, text: str, *, actor: str | None) -> Path:
    mentor = mentor_for(video_id, title)
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:50] + f"-{video_id}"
    out_dir = RAW / mentor / "raw"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{slug}.md"
    canonical = video_id in TIER_S_VIDEO_IDS
    h = hashlib.sha256(text.encode()).hexdigest()[:16]
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if len(p.strip()) > 40]
    body = ["## Transcript", ""]
    for i, p in enumerate(paras[:500], 1):
        body.append(p + f" ^p-{i}")
        body.append("")
    fm = f"""---
note_type: raw
mentor: {mentor}
source_type: video_transcript
title: "{title.replace('"', "'")}"
source_url: "{url}"
video_id: "{video_id}"
canonical_source: {str(canonical).lower()}
captured_at: {datetime.now(timezone.utc).date().isoformat()}
status: draft
content_hash: "{h}"
apify_actor: "{actor or ''}"
ingestion_path: supplemental-learning-resources
also_seen_in: []
---

# {title}

Source: {url}

"""
    out.write_text(fm + "\n".join(body))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="0 = all")
    ap.add_argument("--videos-only", action="store_true")
    args = ap.parse_args()

    token = load_token()
    reg = json.loads(REGISTRY.read_text()) if REGISTRY.exists() else {"completed": {}, "failed": {}}
    entries = [e for e in parse_learning_md() if e["kind"] == "video"] if args.videos_only else parse_learning_md()

    done = 0
    for e in entries:
        if e["kind"] != "video":
            continue
        if args.limit and done >= args.limit:
            break
        vid = e["video_id"]
        if vid in reg.get("completed", {}):
            continue
        url = e["url"]
        print(f"Transcribing {vid}...", flush=True)
        text, actor = transcribe_video(token, url)
        if len(text) < 300:
            reg.setdefault("failed", {})[vid] = {"url": url, "chars": len(text)}
            REGISTRY.write_text(json.dumps(reg, indent=2))
            print(f"  failed ({len(text)} chars)", flush=True)
            continue
        title = f"Supplemental YouTube {vid}"
        note = write_note(vid, url, title, text, actor=actor)
        reg.setdefault("completed", {})[vid] = {"path": str(note), "chars": len(text)}
        TRANSCRIPTS.mkdir(parents=True, exist_ok=True)
        (TRANSCRIPTS / f"{vid}.json").write_text(json.dumps({"video_id": vid, "transcript_text": text}, indent=2))
        REGISTRY.write_text(json.dumps(reg, indent=2))
        done += 1
        print(f"  -> {note.name} ({len(text)} chars)", flush=True)
        time.sleep(1)

    print(json.dumps({"ingested": done, "completed": len(reg.get("completed", {}))}, indent=2))


if __name__ == "__main__":
    main()
