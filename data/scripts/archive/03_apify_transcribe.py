#!/usr/bin/env python3
"""
Phase 3 — Transcribe gated YouTube videos via Apify supreme_coder/youtube-transcript-scraper.

Reads:  data/manifests/youtube-videos-gated.json  (passed[])
Writes: data/apify_runs/<run_id>/items.json
        data/transcripts/<video_id>.json
        vault/mentors/<mentor>/raw/<slug>.md  (when --write-vault)

Actor: supreme_coder/youtube-transcript-scraper
  - Transcribes even when auto-captions are missing (uses speech-to-text fallback).

Usage:
  set -a && source <repo>/.env && set +a

  # Smoke test (3 videos)
  python3 data/scripts/03_apify_transcribe.py --smoke

  # Full run (561 videos, batched)
  python3 data/scripts/03_apify_transcribe.py --batch-size 20

  # Resume failed only
  python3 data/scripts/03_apify_transcribe.py --retry-failed

  # Write vault raw notes from completed transcripts
  python3 data/scripts/03_apify_transcribe.py --write-vault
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
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

GATED_MANIFEST = REPO_ROOT / "data/manifests/youtube-videos-gated.json"
TRANSCRIPTS_DIR = REPO_ROOT / "data/transcripts"
APIFY_RUNS_DIR = REPO_ROOT / "data/apify_runs"
PROGRESS_FILE = REPO_ROOT / "data/manifests/transcription-progress.json"

ACTOR_ID = "supreme_coder/youtube-transcript-scraper"
APIFY_BASE = "https://api.apify.com/v2"

SMOKE_VIDEO_IDS = [
    "rEZukMdkQiA",   # shared playlist canonical
    "bOhMySO2KvE",   # munger M1 seed
    "KfDB9e_cO4k",   # buffett B1 seed
]


def load_token() -> str:
    token = os.environ.get("APIFY_TOKEN", "").strip()
    if not token:
        print("ERROR: APIFY_TOKEN not set. source .env first.", file=sys.stderr)
        sys.exit(1)
    return token


def apify_request(token: str, method: str, path: str, body: dict | None = None, timeout: int = 120):
    url = f"{APIFY_BASE}{path}"
    data = None
    headers = {"Authorization": f"Bearer {token}"}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        err_body = e.read().decode()
        raise RuntimeError(f"HTTP {e.code} {method} {path}: {err_body[:500]}") from e


def slugify(title: str, video_id: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    if not slug:
        slug = video_id.lower()
    return slug[:80].rstrip("-")


def load_gated() -> list[dict]:
    data = json.loads(GATED_MANIFEST.read_text())
    return data["passed"]


def load_progress() -> dict:
    if PROGRESS_FILE.exists():
        return json.loads(PROGRESS_FILE.read_text())
    return {"completed": {}, "failed": {}, "runs": []}


def save_progress(progress: dict) -> None:
    PROGRESS_FILE.parent.mkdir(parents=True, exist_ok=True)
    progress["updated_at"] = datetime.now(timezone.utc).isoformat()
    PROGRESS_FILE.write_text(json.dumps(progress, indent=2))


def build_actor_input(urls: list[str]) -> dict:
    """Input schema for supreme_coder/youtube-transcript-scraper."""
    return {
        "urls": [{"url": u} for u in urls],
        "outputFormat": "json",
        "languages": ["en"],
    }


def start_actor_run(token: str, urls: list[str]) -> dict:
    actor_ref = ACTOR_ID.replace("/", "~")
    body = build_actor_input(urls)
    return apify_request(token, "POST", f"/acts/{actor_ref}/runs", body)


def wait_for_run(token: str, run_id: str, poll_sec: int = 5, max_wait_sec: int = 3600) -> dict:
    started = time.time()
    while True:
        run = apify_request(token, "GET", f"/actor-runs/{run_id}")
        data = run.get("data", run)
        status = data.get("status")
        if status in {"SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT"}:
            return data
        if time.time() - started > max_wait_sec:
            raise TimeoutError(f"Run {run_id} did not finish within {max_wait_sec}s (status={status})")
        time.sleep(poll_sec)


def fetch_dataset_items(token: str, dataset_id: str) -> list[dict]:
    items: list[dict] = []
    offset = 0
    limit = 1000
    while True:
        payload = apify_request(token, "GET", f"/datasets/{dataset_id}/items?offset={offset}&limit={limit}")
        if isinstance(payload, list):
            batch = payload
        else:
            batch = payload.get("data", {}).get("items") or payload.get("items") or []
        if not batch:
            break
        items.extend(batch)
        if len(batch) < limit:
            break
        offset += limit
    return items


def extract_transcript_text(item: dict) -> tuple[str, list[dict]]:
    """Normalize actor output to plain text + timestamp segments."""
    if "transcript" in item and isinstance(item["transcript"], list):
        segs = []
        for c in item["transcript"]:
            text = (c.get("text") or "").strip()
            if not text:
                continue
            segs.append({
                "start": c.get("start", 0),
                "duration": c.get("duration"),
                "text": text,
            })
        return "\n".join(s["text"] for s in segs), segs
    if "transcript" in item and isinstance(item["transcript"], str):
        return item["transcript"], item.get("segments") or []
    if "text" in item and isinstance(item["text"], str):
        return item["text"], item.get("segments") or []
    if "captions" in item and isinstance(item["captions"], list):
        segs = []
        for c in item["captions"]:
            start = c.get("start") or c.get("startTime") or 0
            text = c.get("text") or c.get("caption") or ""
            segs.append({"start": start, "text": text})
        text = "\n".join(s["text"] for s in segs if s["text"])
        return text, segs
    if "segments" in item and isinstance(item["segments"], list):
        segs = item["segments"]
        text = "\n".join((s.get("text") or "").strip() for s in segs if s.get("text"))
        return text, segs
    return "", []


def video_id_from_item(item: dict, fallback_url: str | None = None) -> str:
    vd = item.get("videoDetails") or {}
    if vd.get("videoId"):
        return str(vd["videoId"])
    for key in ("videoId", "video_id", "id"):
        if item.get(key):
            return str(item[key])
    url = item.get("inputUrl") or item.get("url") or item.get("videoUrl") or fallback_url or ""
    m = re.search(r"(?:v=|youtu\.be/)([A-Za-z0-9_-]{11})", url)
    return m.group(1) if m else ""


def process_batch(token: str, batch: list[dict], progress: dict) -> None:
    urls = [f"https://www.youtube.com/watch?v={v['video_id']}" for v in batch]
    print(f"Starting Apify run for {len(urls)} videos...", flush=True)
    run_resp = start_actor_run(token, urls)
    run_data = run_resp.get("data", run_resp)
    run_id = run_data["id"]
    dataset_id = run_data.get("defaultDatasetId")
    print(f"  run_id={run_id} dataset={dataset_id}", flush=True)

    APIFY_RUNS_DIR.mkdir(parents=True, exist_ok=True)
    run_dir = APIFY_RUNS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "input.json").write_text(json.dumps(build_actor_input(urls), indent=2))

    final = wait_for_run(token, run_id)
    (run_dir / "run.json").write_text(json.dumps(final, indent=2))
    progress["runs"].append({"run_id": run_id, "count": len(urls), "status": final.get("status")})

    if final.get("status") != "SUCCEEDED":
        for v in batch:
            progress["failed"][v["video_id"]] = {
                "title": v.get("title"),
                "run_id": run_id,
                "status": final.get("status"),
                "error": final.get("statusMessage"),
            }
        save_progress(progress)
        raise RuntimeError(f"Apify run {run_id} ended with {final.get('status')}: {final.get('statusMessage')}")

    items = fetch_dataset_items(token, dataset_id)
    (run_dir / "items.json").write_text(json.dumps(items, indent=2))

    by_id = {v["video_id"]: v for v in batch}
    TRANSCRIPTS_DIR.mkdir(parents=True, exist_ok=True)

    seen_ids: set[str] = set()
    for item in items:
        vid = video_id_from_item(item)
        if not vid:
            continue
        seen_ids.add(vid)
        text, segs = extract_transcript_text(item)
        meta = by_id.get(vid, {})
        out = {
            "video_id": vid,
            "title": item.get("title") or meta.get("title"),
            "channel_title": item.get("channelTitle") or meta.get("channel_title"),
            "mentor_bucket": meta.get("mentor_bucket"),
            "url": f"https://www.youtube.com/watch?v={vid}",
            "transcript_text": text,
            "segments": segs,
            "run_id": run_id,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
        }
        (TRANSCRIPTS_DIR / f"{vid}.json").write_text(json.dumps(out, indent=2))
        if text.strip():
            progress["completed"][vid] = {"title": out["title"], "run_id": run_id, "chars": len(text)}
            progress["failed"].pop(vid, None)
        else:
            progress["failed"][vid] = {"title": out["title"], "run_id": run_id, "error": "empty_transcript"}

    for v in batch:
        if v["video_id"] not in seen_ids:
            progress["failed"][v["video_id"]] = {
                "title": v.get("title"),
                "run_id": run_id,
                "error": "missing_from_dataset",
            }

    save_progress(progress)
    ok = sum(1 for v in batch if v["video_id"] in progress["completed"])
    print(f"  batch done: {ok}/{len(batch)} transcripts saved", flush=True)


def mentor_folder(bucket: str) -> str:
    if bucket == "munger":
        return "charlie-munger"
    if bucket == "buffett":
        return "warren-buffett"
    return "warren-buffett"  # shared/joint default to buffett raw; atomic attribution later


def write_vault_notes(gated: list[dict], progress: dict) -> int:
    by_id = {v["video_id"]: v for v in gated}
    written = 0
    for vid in progress.get("completed", {}):
        tpath = TRANSCRIPTS_DIR / f"{vid}.json"
        if not tpath.exists():
            continue
        t = json.loads(tpath.read_text())
        meta = by_id.get(vid, {})
        bucket = meta.get("mentor_bucket") or t.get("mentor_bucket") or "shared"
        mentor = mentor_folder(bucket)
        title = t.get("title") or meta.get("title") or vid
        slug = slugify(title, vid)
        raw_dir = ROOT / "vault/mentors" / mentor / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        out_path = raw_dir / f"{slug}.md"

        segs = t.get("segments") or []
        body_lines = [f"# {title}", "", f"Source: {t.get('url')}", ""]
        if segs:
            body_lines.append("## Transcript")
            body_lines.append("")
            for i, seg in enumerate(segs, 1):
                start = seg.get("start", 0)
                text = (seg.get("text") or "").strip()
                if not text:
                    continue
                mins = int(start // 60)
                secs = int(start % 60)
                body_lines.append(f"**[{mins:02d}:{secs:02d}]** {text} ^ts-{i}")
                body_lines.append("")
        else:
            body_lines.append("## Transcript")
            body_lines.append("")
            for i, para in enumerate((t.get("transcript_text") or "").split("\n\n"), 1):
                para = para.strip()
                if para:
                    body_lines.append(para + f" ^p-{i}")
                    body_lines.append("")

        published = meta.get("published_at", "")[:10]
        fm = {
            "note_type": "raw",
            "mentor": mentor,
            "source_type": "youtube",
            "source_id": vid,
            "title": title,
            "channel": t.get("channel_title") or meta.get("channel_title"),
            "published": published or None,
            "url": t.get("url"),
            "status": "draft",
            "created": datetime.now(timezone.utc).date().isoformat(),
        }
        if bucket == "shared":
            fm["mentor"] = "joint"

        yaml_lines = ["---"]
        for k, v in fm.items():
            if v is None:
                continue
            if isinstance(v, str) and (":" in v or '"' in v):
                yaml_lines.append(f'{k}: "{v.replace(chr(34), chr(39))}"')
            else:
                yaml_lines.append(f"{k}: {v}")
        yaml_lines.append("---")
        yaml_lines.append("")

        out_path.write_text("\n".join(yaml_lines + body_lines))
        written += 1
    return written


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true", help="Run 3-video smoke test")
    parser.add_argument("--batch-size", type=int, default=20, help="Videos per Apify run")
    parser.add_argument("--limit", type=int, default=0, help="Max videos to process (0=all pending)")
    parser.add_argument("--retry-failed", action="store_true", help="Retry only failed video IDs")
    parser.add_argument("--write-vault", action="store_true", help="Write vault raw notes from transcripts")
    args = parser.parse_args()

    token = load_token()
    gated = load_gated()
    by_id = {v["video_id"]: v for v in gated}
    progress = load_progress()

    if args.write_vault:
        n = write_vault_notes(gated, progress)
        print(f"Wrote {n} vault raw notes")
        return

    if args.smoke:
        pending = [by_id[vid] for vid in SMOKE_VIDEO_IDS if vid in by_id]
    elif args.retry_failed:
        pending = [by_id[vid] for vid in progress.get("failed", {}) if vid in by_id]
    else:
        done = set(progress.get("completed", {}))
        pending = [v for v in gated if v["video_id"] not in done]

    if args.limit:
        pending = pending[: args.limit]

    print(f"Pending videos: {len(pending)}")
    if not pending:
        print("Nothing to do.")
        return

    for i in range(0, len(pending), args.batch_size):
        batch = pending[i : i + args.batch_size]
        print(f"\n=== Batch {i // args.batch_size + 1} ({len(batch)} videos) ===")
        try:
            process_batch(token, batch, progress)
        except Exception as e:
            print(f"ERROR in batch: {e}", file=sys.stderr)
            # continue to next batch on partial infrastructure failures
            continue

    completed = len(progress.get("completed", {}))
    failed = len(progress.get("failed", {}))
    print("\n=== TRANSCRIPTION SUMMARY ===")
    print(f"Completed: {completed}")
    print(f"Failed:    {failed}")
    print(f"Progress:  {PROGRESS_FILE}")


if __name__ == "__main__":
    main()
