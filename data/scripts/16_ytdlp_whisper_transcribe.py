#!/usr/bin/env python3
"""Local yt-dlp audio + Whisper STT + Azure cleanup for no-caption YouTube failures.

JoVE-style: gate on failure_reason=no_caption only; idempotent registry; slug includes video_id.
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
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(SCRIPT_DIR))

from azure_llm import chat, ensure_azure_env  # noqa: E402

FAILURES = REPO_ROOT / "data/manifests/ingestion-failures.json"
REGISTRY = REPO_ROOT / "data/manifests/whisper-transcripts.json"
TRANSCRIPTS = REPO_ROOT / "data/transcripts"
RAW_DIR = REPO_ROOT / "vault/mentors"
YTDLP = shutil.which("yt-dlp") or "/opt/homebrew/bin/yt-dlp"
WHISPER_PYTHON = os.environ.get("WHISPER_PYTHON", "").strip() or str(ROOT / ".venv/bin/python")
if not Path(WHISPER_PYTHON).exists():
    WHISPER_PYTHON = shutil.which("python3.11") or shutil.which("python3.12") or sys.executable
MAX_WHISPER_BYTES = 24 * 1024 * 1024  # Azure/OpenAI limit ~25MB


def slugify(title: str, video_id: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60]
    return f"{base}-{video_id}"


def load_no_caption_failures(*, meetings_only: bool = False) -> list[dict]:
    data = json.loads(FAILURES.read_text())
    items = data.get("items") or data.get("failures") or []
    out: list[dict] = []
    for f in items:
        if f.get("resolved") is True or f.get("status") == "resolved":
            continue
        if f.get("failure_reason") != "no_caption":
            continue
        if meetings_only:
            low = f.get("title", "").lower()
            if not any(
                k in low
                for k in ("berkshire", "annual meeting", "shareholder meeting", "timesaver", "warren buffett", "charlie munger")
            ):
                continue
        out.append(f)
    return out


def load_registry() -> dict:
    if REGISTRY.exists():
        return json.loads(REGISTRY.read_text())
    return {"completed": {}, "failed": {}}


def save_registry(reg: dict) -> None:
    REGISTRY.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY.write_text(json.dumps(reg, indent=2))


def download_audio(url: str, out_dir: Path) -> Path | None:
    out_dir.mkdir(parents=True, exist_ok=True)
    template = str(out_dir / "%(id)s.%(ext)s")
    cmd = [
        YTDLP,
        "-x",
        "--audio-format", "mp3",
        "--audio-quality", "5",
        "-o", template,
        "--no-playlist",
        url,
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=3600)
    except Exception as e:
        print(f"  yt-dlp failed: {e}", flush=True)
        return None
    for p in out_dir.glob("*.mp3"):
        return p
    return None


def transcribe_whisper(audio_path: Path) -> str:
    """Azure Whisper if configured, else faster-whisper via Python 3.11 venv."""
    ensure_azure_env()
    whisper_dep = os.environ.get("AZURE_OPENAI_WHISPER_DEPLOYMENT", "").strip()
    if whisper_dep and audio_path.stat().st_size <= MAX_WHISPER_BYTES:
        try:
            return _transcribe_azure_whisper(audio_path, whisper_dep)
        except Exception as e:
            print(f"  Azure Whisper failed ({e}); falling back to local", flush=True)
    return _transcribe_faster_whisper(audio_path)


def _transcribe_azure_whisper(audio_path: Path, deployment: str) -> str:
    import urllib.request

    endpoint = os.environ["AZURE_OPENAI_ENDPOINT"].rstrip("/")
    api_key = os.environ["AZURE_OPENAI_API_KEY"]
    api_version = os.environ.get("AZURE_OPENAI_API_VERSION", "2024-10-21")
    url = f"{endpoint}/openai/deployments/{deployment}/audio/transcriptions?api-version={api_version}"
    boundary = "----investboundary"
    body = b""
    body += f"--{boundary}\r\n".encode()
    body += b'Content-Disposition: form-data; name="file"; filename="audio.mp3"\r\n'
    body += b"Content-Type: audio/mpeg\r\n\r\n"
    body += audio_path.read_bytes()
    body += f"\r\n--{boundary}\r\n".encode()
    body += b'Content-Disposition: form-data; name="response_format"\r\n\r\n'
    body += b"verbose_json\r\n"
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        url,
        data=body,
        headers={"api-key": api_key, "Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=600) as resp:
        data = json.loads(resp.read().decode())
    return data.get("text") or ""


def _transcribe_faster_whisper(audio_path: Path) -> str:
    """Run faster-whisper in a Python 3.11 venv (Python 3.14 breaks pip/pyexpat)."""
    helper = ROOT / "data/scripts/_whisper_once.py"
    helper.write_text(
        """#!/usr/bin/env python3
import sys
from faster_whisper import WhisperModel
audio, model_name = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "base"
m = WhisperModel(model_name, device="cpu", compute_type="int8")
segments, _ = m.transcribe(audio, language="en", vad_filter=True)
print(" ".join(s.text.strip() for s in segments))
"""
    )
    cmd = [WHISPER_PYTHON, str(helper), str(audio_path), "base"]
    try:
        proc = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=7200)
    except subprocess.CalledProcessError as e:
        err = (e.stderr or e.stdout or str(e))[:800]
        if "No module named 'faster_whisper'" in err:
            raise RuntimeError(
                "faster-whisper not installed. Run: "
                "python3.11 -m venv .venv && .venv/bin/pip install faster-whisper"
            ) from e
        raise RuntimeError(err) from e
    return proc.stdout.strip()


def cleanup_transcript(raw: str, title: str) -> str:
    prompt = f"""Clean this speech-to-text transcript of "{title}".
Fix punctuation and paragraph breaks. Keep wording faithful; do not summarize.
Output only the cleaned transcript."""
    return chat(
        [{"role": "user", "content": f"{prompt}\n\n---\n\n{raw[:120000]}"}],
        temperature=0.1,
        max_tokens=16000,
    )


def write_vault(failure: dict, text: str, *, path_tag: str) -> Path:
    video_id = failure["id"].replace("youtube-", "") if failure["id"].startswith("youtube-") else failure["id"]
    url = failure.get("source_url") or f"https://www.youtube.com/watch?v={video_id}"
    mentor = "charlie-munger" if "munger" in failure.get("title", "").lower() else "warren-buffett"
    if "munger" in url.lower() and "buffett" not in failure.get("title", "").lower():
        mentor = "charlie-munger"
    slug = slugify(failure.get("title", video_id), video_id)
    out_dir = RAW_DIR / mentor / "raw"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{slug}.md"
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if len(p.strip()) > 30]
    body = ["## Transcript", ""]
    for i, p in enumerate(paras[:800], 1):
        body.append(p + f" ^p-{i}")
        body.append("")
    fm = f"""---
note_type: raw
mentor: {mentor}
source_type: video_transcript
title: "{failure.get('title', slug).replace('"', "'")}"
source_url: "{url}"
video_id: "{video_id}"
captured_at: {datetime.now(timezone.utc).date().isoformat()}
status: draft
ingestion_path: {path_tag}
stt_engine: ytdlp-whisper-azure
also_seen_in: []
---

# {failure.get('title', slug)}

Source: {url}

"""
    out.write_text(fm + "\n".join(body))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=15)
    ap.add_argument(
        "--meetings-only",
        action="store_true",
        default=True,
        help="Only Buffett/Munger/Berkshire no_caption items (default: on)",
    )
    ap.add_argument("--all-no-caption", action="store_true", help="Include non-meeting no_caption junk")
    ap.add_argument("--video-id", help="Single video id override")
    args = ap.parse_args()

    reg = load_registry()
    meetings_only = not args.all_no_caption
    failures = load_no_caption_failures(meetings_only=meetings_only)
    if args.video_id:
        failures = [f for f in failures if args.video_id in f.get("id", "") or args.video_id in f.get("source_url", "")]
    if not failures:
        scope = "meetings-only" if meetings_only else "all no_caption"
        print(f"No unresolved {scope} failures in ingestion-failures.json", flush=True)
        print(json.dumps({"processed": 0, "completed_total": len(reg.get("completed", {}))}, indent=2))
        return
    print(f"Queue: {len(failures)} unresolved no_caption ({'meetings' if meetings_only else 'all'})", flush=True)
    print(f"Whisper Python: {WHISPER_PYTHON}", flush=True)

    done = 0
    for f in failures:
        if done >= args.limit:
            break
        vid = f.get("id", "")
        if vid in reg.get("completed", {}):
            print(f"Skip {vid} (registry)", flush=True)
            continue
        url = f.get("source_url", "")
        if not url:
            continue
        print(f"STT {vid}: {f.get('title', '')[:60]}", flush=True)
        with tempfile.TemporaryDirectory() as tmp:
            audio = download_audio(url, Path(tmp))
            if not audio:
                reg.setdefault("failed", {})[vid] = {"at": datetime.now(timezone.utc).isoformat(), "reason": "ytdlp_fail"}
                save_registry(reg)
                continue
            raw = transcribe_whisper(audio)
            if len(raw) < 500:
                reg.setdefault("failed", {})[vid] = {"at": datetime.now(timezone.utc).isoformat(), "reason": "stt_short", "chars": len(raw)}
                save_registry(reg)
                continue
            cleaned = cleanup_transcript(raw, f.get("title", vid))
            text = cleaned if len(cleaned) > len(raw) * 0.5 else raw
            TRANSCRIPTS.mkdir(parents=True, exist_ok=True)
            vid_key = re.search(r"[\w-]{11}", url)
            video_id = vid_key.group(0) if vid_key else vid
            (TRANSCRIPTS / f"{video_id}.json").write_text(
                json.dumps({"video_id": video_id, "source": "ytdlp-whisper", "transcript_text": text}, indent=2)
            )
            note = write_vault(f, text, path_tag="ytdlp-whisper+azure")
            reg.setdefault("completed", {})[vid] = {
                "at": datetime.now(timezone.utc).isoformat(),
                "chars": len(text),
                "path": str(note),
            }
            save_registry(reg)
            done += 1
            print(f"  -> {len(text)} chars -> {note.name}", flush=True)

    save_registry(reg)
    print(json.dumps({"processed": done, "completed_total": len(reg.get("completed", {}))}, indent=2))


if __name__ == "__main__":
    main()
