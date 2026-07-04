#!/usr/bin/env python3
"""
Apify fallback router — walk actor registry chains for ingestion-failures queue.

Usage:
  set -a && source <repo>/.env && set +a
  python3 data/scripts/seed_ingestion_failures.py
  python3 data/scripts/08_apify_fallback_router.py --rebuild-queue
  python3 data/scripts/08_apify_fallback_router.py --youtube-recovery --limit 5
  python3 data/scripts/08_apify_fallback_router.py --task web_page --limit 3
  python3 data/scripts/08_apify_fallback_router.py --write-vault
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
import copy
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(SCRIPT_DIR))

from apify_common import (  # noqa: E402
    append_routing,
    extract_text_from_item,
    load_failures,
    load_registry,
    load_token,
    mark_failure_attempt,
    render_template,
    resolve_failure,
    run_actor,
    run_chain_for_task,
    save_failures,
    video_id_from_url,
)

GATED = REPO_ROOT / "data/manifests/youtube-videos-gated.json"
PROGRESS = REPO_ROOT / "data/manifests/transcription-progress.json"
TRANSCRIPTS = REPO_ROOT / "data/transcripts"
API_KEY = os.environ.get("YOUTUBE_API_KEY", "").strip()

SKIP_TITLE = re.compile(r"^(private video|deleted video)$", re.I)


def slugify(title: str, vid: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    return (slug[:80].rstrip("-") or vid.lower())


def yt_search(query: str, max_results: int = 5) -> list[dict]:
    if not API_KEY:
        return []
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
        out.append({
            "video_id": item["id"]["videoId"],
            "title": item["snippet"]["title"],
            "url": f"https://www.youtube.com/watch?v={item['id']['videoId']}",
        })
    return out


def try_youtube_alt_url(item: dict) -> str | None:
    title = (item.get("title") or "").strip()
    if SKIP_TITLE.search(title):
        return None
    q = re.sub(r"TIMESAVER EDIT\s*-\s*", "", title, flags=re.I).strip()
    q = re.sub(r"\s+", " ", q)[:100]
    orig = video_id_from_url(item.get("source_url", ""))
    for r in yt_search(q, max_results=8):
        if r["video_id"] == orig:
            continue
        if "timesaver" in r["title"].lower():
            continue
        return r["url"]
    return None


def walk_youtube_caption_chain(token: str, source_url: str) -> tuple[str | None, str | None, str | None, list]:
    registry = load_registry()
    actors = registry["chains"]["youtube_caption"]["actors"]
    for spec in actors:
        actor_id = spec["actor_id"]
        actor_input = render_template(copy.deepcopy(spec["input_template"]), {"source_url": source_url})
        try:
            final, items = run_actor(token, actor_id, actor_input)
            run_id = final.get("id")
            mark_failure_attempt(video_id_from_url(source_url) or source_url, actor_id, run_id, final.get("status", "unknown"))
            if final.get("status") != "SUCCEEDED":
                continue
            for it in items:
                text, segs = extract_text_from_item(it, spec.get("output_fields", []))
                if text.strip():
                    return text, actor_id, run_id, segs
        except Exception as e:
            mark_failure_attempt(video_id_from_url(source_url) or source_url, actor_id, None, "error", str(e))
    return None, None, None, []


def walk_youtube_stt_chain(token: str, source_url: str) -> tuple[str | None, str | None, str | None, list]:
    return run_chain_for_task(token, "youtube_stt", source_url)


def save_youtube_transcript(item: dict, text: str, segs: list, actor: str, run_id: str | None, *, alt_url: str | None = None) -> None:
    vid = item["id"]
    meta = item.get("meta") or {}
    TRANSCRIPTS.mkdir(parents=True, exist_ok=True)
    out = {
        "video_id": vid,
        "title": item.get("title"),
        "url": item.get("source_url"),
        "transcript_text": text,
        "segments": segs,
        "run_id": run_id,
        "apify_actor": actor,
        "ingestion_path": "fallback",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }
    if alt_url:
        out["alternate_url"] = alt_url
        out["recovered_via_alternate"] = True
    (TRANSCRIPTS / f"{vid}.json").write_text(json.dumps(out, indent=2))

    prog = json.loads(PROGRESS.read_text()) if PROGRESS.exists() else {"completed": {}, "failed": {}, "runs": []}
    prog.setdefault("completed", {})[vid] = {
        "title": item.get("title"),
        "run_id": run_id,
        "chars": len(text),
        "recovered": True,
        "apify_actor": actor,
        "ingestion_path": "fallback",
    }
    prog.get("failed", {}).pop(vid, None)
    prog["updated_at"] = datetime.now(timezone.utc).isoformat()
    PROGRESS.write_text(json.dumps(prog, indent=2))
    resolve_failure(vid, actor, "fallback")


def process_youtube_item(token: str, item: dict, *, use_stt: bool) -> bool:
    item_id = item["id"]
    source_url = item["source_url"]
    reason = item.get("failure_reason", "")

    # Step 1: alt URL for deleted/private/unavailable
    url_to_try = source_url
    alt_url = None
    if item.get("task") == "youtube_alt_url" or reason in {"deleted", "private", "unavailable"}:
        alt_url = try_youtube_alt_url(item)
        if alt_url:
            url_to_try = alt_url
            append_routing({"task": "youtube_alt_url", "id": item_id, "alternate": alt_url})

    # Step 2: caption chain
    text, actor, run_id, segs = walk_youtube_caption_chain(token, url_to_try)
    if text:
        save_youtube_transcript(item, text, segs, actor or "unknown", run_id, alt_url=alt_url)
        return True

    # Step 3: STT on original URL (quality-first) then alt
    if use_stt:
        for u in [source_url, url_to_try]:
            if u != source_url and u == url_to_try and not alt_url:
                continue
            text, actor, run_id, segs = walk_youtube_stt_chain(token, u)
            if text:
                save_youtube_transcript(item, text, segs, actor or "grizzlygriff/video-llm-analyzer", run_id, alt_url=alt_url if u != source_url else None)
                return True

    mark_failure_attempt(item_id, "chain_exhausted", None, "failed", "all actors exhausted")
    return False


def process_web_item(token: str, item: dict) -> bool:
    task = item.get("task", "web_page")
    if task == "fs_blog_speech":
        task = "web_page"
    text, actor, run_id, _ = run_chain_for_task(token, task, item["source_url"])
    if not text:
        return False
    resolve_failure(item["id"], actor or "unknown", "fallback")
    append_routing({"id": item["id"], "task": task, "chars": len(text), "actor": actor, "run_id": run_id})
    # Store scratch for downstream ingest scripts
    scratch = ROOT / "data/scratch/fallback" / f"{item['id']}.json"
    scratch.parent.mkdir(parents=True, exist_ok=True)
    scratch.write_text(json.dumps({
        "id": item["id"],
        "title": item.get("title"),
        "source_url": item["source_url"],
        "text": text,
        "actor": actor,
        "run_id": run_id,
    }, indent=2))
    return True


def write_vault_from_transcripts() -> int:
    if not GATED.exists() or not PROGRESS.exists():
        return 0
    gated = {v["video_id"]: v for v in json.loads(GATED.read_text())["passed"]}
    prog = json.loads(PROGRESS.read_text())
    written = 0
    for vid in prog.get("completed", {}):
        info = prog["completed"][vid]
        if info.get("ingestion_path") != "fallback" and not info.get("recovered"):
            continue
        tpath = TRANSCRIPTS / f"{vid}.json"
        if not tpath.exists():
            continue
        t = json.loads(tpath.read_text())
        meta = gated.get(vid, {})
        bucket = meta.get("mentor_bucket") or "shared"
        mentor = "charlie-munger" if bucket == "munger" else ("joint" if bucket == "shared" else "warren-buffett")
        title = t.get("title") or meta.get("title") or vid
        raw_dir = ROOT / "vault/mentors" / ("warren-buffett" if mentor == "joint" else mentor) / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        out_path = raw_dir / f"{slugify(title, vid)}.md"
        if out_path.exists():
            continue
        segs = t.get("segments") or []
        body = [f"# {title}", "", f"Source: {t.get('url')}", ""]
        if segs:
            body += ["## Transcript", ""]
            for i, seg in enumerate(segs, 1):
                txt = (seg.get("text") or "").strip()
                if txt:
                    start = seg.get("start", 0)
                    body.append(f"**[{int(start//60):02d}:{int(start%60):02d}]** {txt} ^ts-{i}")
                    body.append("")
        else:
            body += ["## Transcript", ""]
            for i, para in enumerate((t.get("transcript_text") or "").split("\n\n"), 1):
                para = para.strip()
                if para:
                    body.append(para + f" ^p-{i}")
                    body.append("")
        actor = t.get("apify_actor", "")
        fm = f"""---
note_type: raw
mentor: {mentor}
source_type: youtube
source_id: "{vid}"
title: "{title.replace(chr(34), chr(39))}"
url: "{t.get('url')}"
apify_actor: "{actor}"
ingestion_path: fallback
status: draft
created: {datetime.now(timezone.utc).date().isoformat()}
---
"""
        out_path.write_text(fm + "\n".join(body))
        written += 1
    return written


def batch_youtube_recovery(token: str, items: list[dict], *, batch_size: int, use_stt: bool) -> tuple[int, int]:
    """Batch caption actors, then per-video STT for survivors."""
    registry = load_registry()
    actors = registry["chains"]["youtube_caption"]["actors"]
    unresolved = {i["id"]: i for i in items}
    ok = fail = 0

    for spec in actors:
        pending_ids = [vid for vid in unresolved if vid in json.loads(PROGRESS.read_text()).get("failed", {})]
        if not pending_ids:
            break
        actor_id = spec["actor_id"]
        print(f"\n=== Caption actor {actor_id} on {len(pending_ids)} videos ===", flush=True)
        for i in range(0, len(pending_ids), batch_size):
            batch_ids = pending_ids[i : i + batch_size]
            batch_items = [unresolved[vid] for vid in batch_ids]
            url_map: dict[str, str] = {}
            urls = []
            for item in batch_items:
                u = item["source_url"]
                if item.get("task") == "youtube_alt_url":
                    alt = try_youtube_alt_url(item)
                    if alt:
                        u = alt
                url_map[item["id"]] = u
                urls.append(u)
            tmpl = copy.deepcopy(spec["input_template"])
            if "urls" in tmpl:
                sample = tmpl["urls"][0] if tmpl.get("urls") else ""
                if isinstance(sample, dict):
                    actor_input = {**tmpl, "urls": [{"url": u} for u in urls]}
                else:
                    actor_input = {**tmpl, "urls": urls}
            elif "videoUrls" in tmpl:
                actor_input = {**tmpl, "videoUrls": urls}
            elif "startUrls" in tmpl:
                # Actor does not support batching — skip in batch mode
                continue
            else:
                actor_input = render_template(tmpl, {"source_url": urls[0]})
            try:
                final, dataset_items = run_actor(token, actor_id, actor_input)
                run_id = final.get("id")
            except Exception as e:
                print(f"  batch error: {e}", flush=True)
                continue
            for it in dataset_items:
                got_vid = video_id_from_url(it.get("url") or it.get("inputUrl") or "") or ""
                vd = (it.get("videoDetails") or {}).get("videoId") or ""
                if vd:
                    got_vid = vd
                text, segs = extract_text_from_item(it, spec.get("output_fields", []))
                if not text.strip():
                    continue
                for item in batch_items:
                    orig = item["id"]
                    used = url_map.get(orig, item["source_url"])
                    if got_vid in {orig, video_id_from_url(used)}:
                        save_youtube_transcript(item, text, segs, actor_id, run_id, alt_url=used if used != item["source_url"] else None)
                        ok += 1
                        break

    # STT per remaining failure (quality-first)
    if use_stt:
        prog = json.loads(PROGRESS.read_text())
        for vid, item in unresolved.items():
            if vid not in prog.get("failed", {}):
                continue
            print(f"\n--- STT {vid} ---", flush=True)
            if process_youtube_item(token, item, use_stt=True):
                ok += 1
            else:
                fail += 1
    else:
        prog = json.loads(PROGRESS.read_text())
        fail = len([v for v in unresolved if v in prog.get("failed", {})])
    return ok, fail


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rebuild-queue", action="store_true")
    parser.add_argument("--youtube-recovery", action="store_true")
    parser.add_argument("--task", default="", help="Filter by task (web_page, pdf_text, cnbc_meeting, etc.)")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--batch-size", type=int, default=15, help="YouTube caption batch size")
    parser.add_argument("--no-stt", action="store_true", help="Skip video-llm-analyzer STT step")
    parser.add_argument("--write-vault", action="store_true")
    args = parser.parse_args()

    if args.rebuild_queue:
        import subprocess
        subprocess.run([sys.executable, str(ROOT / "data/scripts/seed_ingestion_failures.py")], check=True)

    if args.write_vault:
        n = write_vault_from_transcripts()
        print(f"Wrote {n} fallback vault raw notes")
        return

    token = load_token()
    data = load_failures()
    pending = [i for i in data.get("items", []) if not i.get("resolved")]

    if args.youtube_recovery:
        pending = [i for i in pending if i.get("task", "").startswith("youtube") or i["id"] in json.loads(PROGRESS.read_text()).get("failed", {})]
    elif args.task:
        pending = [i for i in pending if i.get("task") == args.task or (args.task == "web_page" and i.get("task") == "fs_blog_speech")]

    if args.limit:
        pending = pending[: args.limit]

    print(f"Processing {len(pending)} failure queue items...")
    ok = fail = 0
    use_stt = not args.no_stt

    if args.youtube_recovery and len(pending) > 3:
        ok, fail = batch_youtube_recovery(token, pending, batch_size=args.batch_size, use_stt=use_stt)
        print(f"\n=== FALLBACK ROUTER SUMMARY ===\nResolved: {ok}\nFailed:   {fail}")
        return

    for item in pending:
        item_id = item["id"]
        print(f"\n--- {item_id} ({item.get('task')}) ---", flush=True)
        try:
            if item.get("task", "").startswith("youtube") or item_id in (json.loads(PROGRESS.read_text()).get("failed", {}) if PROGRESS.exists() else {}):
                if process_youtube_item(token, item, use_stt=use_stt):
                    ok += 1
                else:
                    fail += 1
            else:
                if process_web_item(token, item):
                    ok += 1
                else:
                    fail += 1
        except Exception as e:
            print(f"ERROR {item_id}: {e}", file=sys.stderr)
            mark_failure_attempt(item_id, "router", None, "error", str(e))
            fail += 1

    print(f"\n=== FALLBACK ROUTER SUMMARY ===\nResolved: {ok}\nFailed:   {fail}")


if __name__ == "__main__":
    main()
