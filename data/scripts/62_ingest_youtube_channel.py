#!/usr/bin/env python3
"""62_ingest_youtube_channel.py — channel-aware YouTube ingest for the vault.

A thin CHANNEL layer on top of the proven single-source orchestrator
``60_ingest_external.py``. It does NOT re-implement distillation, verification,
the atomic writer, the snapshot/reindex/canary gate, or the auto-revert — all of
those are imported verbatim from ``60_ingest_external`` and reused. What this
adds is the channel front-end the single-source script lacks:

    enumerate (YouTube Data API: playlistItems.list + videos.list)
      -> filter (per-channel rule; default keep-all, or "longform" for the
         flagged-noise MOFSL/WhiteOak channels)
      -> transcribe BROAD (Apify youtube_caption chain, idempotent per-channel
         capture registry under extracted/research/youtube_captures/<slug>/)
      -> distill TIGHT (distill_external_principle, HARD CAP ~8-15 atomics/channel,
         deduped against everything already in vault/perspectives/**)
      -> maker != checker (60_ingest_external.check_atomics)
      -> snapshot vault/.lancedb -> reindex -> BINDING canary
         -> commit  OR  auto-revert (restore snapshot + archive batch)

Channels are processed SERIALLY: the LanceDB write + canary must be atomic, so we
never run two channels' index writes concurrently. The capture registry makes the
whole thing resumable — a re-run replays cached transcripts for free and never
re-spends Apify.

CLI:
    set -a && source .env && set +a
    # one channel by manifest label:
    62_ingest_youtube_channel.py --channel "Solidarity / Manish Gupta"
    # the smoke set (2 smallest channels), end-to-end:
    62_ingest_youtube_channel.py --manifest --smoke
    # everything in the manifest (the big run — NOT for the smoke test):
    62_ingest_youtube_channel.py --manifest
    # capture/distill/check only, no vault/index/git writes:
    62_ingest_youtube_channel.py --channel "Fundsmith / Terry Smith" --dry-run
    # write+index+canary but no git commit:
    62_ingest_youtube_channel.py --channel "Fundsmith / Terry Smith" --no-commit

Env: YOUTUBE_API_KEY (enumeration), APIFY_TOKEN (transcription),
AZURE_OPENAI_* (distill + checker). Load with `set -a && source .env && set +a`.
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
import importlib.util
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
VAULT = REPO_ROOT / "vault"
PERSPECTIVES_ROOT = VAULT / "perspectives"
MANIFEST_PATH = REPO_ROOT / "data/manifests/youtube-scope-c.json"
CAPTURE_ROOT = REPO_ROOT / "extracted/research/youtube_captures"
INGEST_LOG = REPO_ROOT / "data/manifests/youtube-channel-ingest-log.json"
YT_API = "https://www.googleapis.com/youtube/v3"

sys.path.insert(0, str(SCRIPT_DIR))

import apify_common as ac  # noqa: E402


# ---------------------------------------------------------------------------
# Reuse 60_ingest_external verbatim (it owns distill/check/write/snapshot/canary).
# It is a digit-prefixed module, so load it by path the same way it loads its own
# siblings. We import the STAGE functions and orchestrate them per channel — we do
# NOT duplicate any of that logic here.
# ---------------------------------------------------------------------------

def _load(modname: str, filename: str):
    spec = importlib.util.spec_from_file_location(modname, SCRIPT_DIR / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_ext = _load("ingest_external", "60_ingest_external.py")
# proven stages reused verbatim:
distill_units          = _ext.distill_units
check_atomics          = _ext.check_atomics
write_raw_provenance   = _ext.write_raw_provenance
write_accepted         = _ext.write_accepted
snapshot_index         = _ext.snapshot_index
restore_index          = _ext.restore_index
reindex                = _ext.reindex
run_canary             = _ext.run_canary
prove_blended          = _ext.prove_blended
archive_rejected_batch = _ext.archive_rejected_batch
_slugify               = _ext._slugify


# ---------------------------------------------------------------------------
# STAGE 1 — enumerate the channel via the YouTube Data API
# ---------------------------------------------------------------------------

def _yt_api_key() -> str:
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not key:
        print("ERROR: YOUTUBE_API_KEY not set. `set -a && source .env && set +a`.",
              file=sys.stderr)
        sys.exit(1)
    return key


def _yt_get(path: str, params: dict) -> dict:
    url = f"{YT_API}/{path}?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode())


_ISO_DUR = re.compile(
    r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?")


def _iso8601_to_seconds(dur: str) -> int:
    """'PT1H39M47S' -> 5987. Returns 0 for unparseable / live (P0D)."""
    m = _ISO_DUR.fullmatch(dur or "")
    if not m:
        return 0
    h, mn, s = (int(x) if x else 0 for x in m.groups())
    return h * 3600 + mn * 60 + s


def enumerate_channel(uploads_playlist_id: str, api_key: str) -> list[dict]:
    """All uploads of a channel: [{videoId, title, publishedAt, duration_s}].

    playlistItems.list paginates 50/page; then videos.list (contentDetails) in
    batches of 50 stamps each video's ISO8601 duration -> seconds.
    """
    vids: list[dict] = []
    page_token = ""
    while True:
        params = {
            "part": "snippet,contentDetails",
            "playlistId": uploads_playlist_id,
            "maxResults": 50,
            "key": api_key,
        }
        if page_token:
            params["pageToken"] = page_token
        data = _yt_get("playlistItems", params)
        for it in data.get("items", []):
            vid = it.get("contentDetails", {}).get("videoId")
            sn = it.get("snippet", {})
            if vid:
                vids.append({
                    "videoId": vid,
                    "title": sn.get("title", ""),
                    "publishedAt": (it.get("contentDetails", {})
                                    .get("videoPublishedAt")
                                    or sn.get("publishedAt", "")),
                })
        page_token = data.get("nextPageToken", "")
        if not page_token:
            break

    # videos.list for durations, 50 ids per batch
    by_id = {v["videoId"]: v for v in vids}
    ids = list(by_id)
    for i in range(0, len(ids), 50):
        batch = ids[i:i + 50]
        data = _yt_get("videos", {
            "part": "contentDetails",
            "id": ",".join(batch),
            "key": api_key,
        })
        for it in data.get("items", []):
            vid = it.get("id")
            dur = it.get("contentDetails", {}).get("duration", "")
            if vid in by_id:
                by_id[vid]["duration_s"] = _iso8601_to_seconds(dur)
                by_id[vid]["duration_iso"] = dur
    for v in vids:
        v.setdefault("duration_s", 0)
        v.setdefault("duration_iso", "")
    return vids


# ---------------------------------------------------------------------------
# STAGE 2 — per-channel filter
# ---------------------------------------------------------------------------

# Motilal Oswal + WhiteOak ONLY: keep a video only if it is long (>=20min) OR its
# title smells like a high-signal lecture/AGM/study. Everything else (default
# high-signal channels) keeps all uploads.
_LONGFORM_TITLE_RE = re.compile(
    r"wealth creation|WCS|raamdeo|annual|lecture|study|AGM|conviction",
    re.IGNORECASE)
_LONGFORM_MIN_SECONDS = 20 * 60


def filter_videos(videos: list[dict], rule: str | None,
                  allow_ids: list[str] | None = None) -> tuple[list[dict], list[dict]]:
    """Return (kept, dropped).
    rule == 'curated'  -> keep ONLY videoIds present in allow_ids (hand-picked
                          allowlist; used for noisy high-volume channels like
                          Damodaran where wholesale would over-weight one voice).
    rule == 'longform' -> noise filter (>= _LONGFORM_MIN_SECONDS or title match).
    any other value (incl. None) -> default keep-ALL behaviour."""
    if rule == "curated":
        allow = set(allow_ids or [])
        kept, dropped = [], []
        for v in videos:
            (kept if v.get("videoId") in allow else dropped).append(v)
        return kept, dropped
    if rule != "longform":
        return list(videos), []
    kept, dropped = [], []
    for v in videos:
        if v.get("duration_s", 0) >= _LONGFORM_MIN_SECONDS \
                or _LONGFORM_TITLE_RE.search(v.get("title", "")):
            kept.append(v)
        else:
            dropped.append(v)
    return kept, dropped


# ---------------------------------------------------------------------------
# STAGE 3 — transcribe BROAD (two tiers, idempotent registry, NEVER drops)
# ---------------------------------------------------------------------------
# At ~4,300 videos the old one-video-per-Apify-run path is both too slow and too
# expensive, and silently DROPPED captionless videos. This stage fixes both:
#   Tier 1  Apify BATCH — chunk uncached IDs into runs of ~CHUNK URLs each, one
#           actor run per chunk (proven ~1 run/chunk, not 1/video).
#   Tier 2  local Whisper — yt-dlp pulls the audio, faster-whisper transcribes it
#           (FREE, offline). NOTHING is ever dropped: a kept video with no caption
#           falls through to Whisper. A video is only a real error if yt-dlp itself
#           fails (deleted / private / age-gated / no audio).
# The per-video JSON cache shape is unchanged (downstream stages untouched); only
# `captured_via` gains "whisper-local" and a "language" field on the Whisper path.

YT_TRANSCRIPT_ACTOR = "supreme_coder/youtube-transcript-scraper"
_APIFY_CHUNK = 120          # URLs per Apify batch run (within the 100-150 band)
# Whisper backend (see _whisper_backend): PREFER mlx-whisper large-v3 on Apple
# Silicon (Metal-accelerated, most accurate for Indian-accented founder English);
# fall back to faster-whisper "medium" (CPU/int8) when mlx-whisper is unavailable.
_MLX_WHISPER_REPO = "mlx-community/whisper-large-v3-mlx"   # Tier-2 preferred (Metal)
_WHISPER_MODEL = "medium"   # faster-whisper CPU/int8 fallback size
YT_DLP_BIN = "/opt/homebrew/bin/yt-dlp"


def _video_id_from_item(item: dict) -> str:
    """Map an Apify dataset item back to its YouTube videoId.

    Mirrors the gold reference (_video_id_from_item): prefer an explicit videoId
    (top-level or under videoDetails), else parse it out of inputUrl/url.
    """
    details = item.get("videoDetails")
    if isinstance(details, dict) and details.get("videoId"):
        return str(details["videoId"])
    for key in ("videoId", "inputUrl", "url"):
        val = item.get(key)
        if not val:
            continue
        m = re.search(r"(?:v=|youtu\.be/|/watch\?.*v=)([A-Za-z0-9_-]{11})", str(val))
        if m:
            return m.group(1)
        m = re.fullmatch(r"[A-Za-z0-9_-]{11}", str(val).strip())
        if m:
            return str(val).strip()
    return ""


def _apify_batch_transcripts(
    token: str, video_ids: list[str],
) -> tuple[dict[str, str], int]:
    """Tier 1: transcribe a LIST of video ids in batched Apify runs.

    Chunks ``video_ids`` into runs of ~_APIFY_CHUNK URLs; each chunk is ONE actor
    run (start_actor_run -> wait_for_run -> fetch_dataset_items). Returns
    ({video_id: transcript_text} for videos that came back captioned, n_runs).
    Videos the actor returns nothing for are simply absent — Tier 2 handles them.
    """
    by_id: dict[str, str] = {}
    n_runs = 0
    for i in range(0, len(video_ids), _APIFY_CHUNK):
        chunk = video_ids[i:i + _APIFY_CHUNK]
        actor_input = {
            "urls": [{"url": f"https://www.youtube.com/watch?v={v}"} for v in chunk],
            "outputFormat": "json",
            "languages": ["en"],
        }
        run = ac.start_actor_run(token, YT_TRANSCRIPT_ACTOR, actor_input)
        n_runs += 1
        run_data = run.get("data", run)
        run_id = run_data.get("id")
        print(f"   [apify] run {n_runs}: {len(chunk)} urls -> run_id={run_id}")
        done = ac.wait_for_run(token, run_id)
        if done.get("status") != "SUCCEEDED":
            print(f"   [apify] run {run_id} status={done.get('status')} "
                  f"(chunk falls through to Whisper)", file=sys.stderr)
            continue
        items = ac.fetch_dataset_items(token, done.get("defaultDatasetId"))
        for item in items:
            vid = _video_id_from_item(item)
            if not vid:
                continue
            text, _segs = ac.extract_text_from_item(
                item, ["transcript", "captions", "text", "markdown"])
            if text and text.strip():
                by_id[vid] = text.strip()
        print(f"   [apify] run {n_runs}: {len(items)} items -> "
              f"{sum(1 for v in chunk if v in by_id)}/{len(chunk)} captioned")
    return by_id, n_runs


# Lazily-loaded faster-whisper backend (model loaded ONCE, reused across videos).
_WHISPER_STATE: dict[str, object] = {}


def _audio_seconds_probe(audio_path: Path) -> float:
    """Best-effort audio duration via ffprobe (mp3 has no wav header). 0.0 on any
    failure — only used to populate the reported realtime factor, never gates."""
    import subprocess
    for ffprobe in ("/opt/homebrew/bin/ffprobe", "ffprobe"):
        try:
            out = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)],
                capture_output=True, text=True, timeout=30)
            if out.returncode == 0 and out.stdout.strip():
                return float(out.stdout.strip())
        except Exception:
            continue
    return 0.0


def _whisper_backend():
    """Return a singleton object exposing .transcribe(Path) -> (text, language, secs).

    PREFERS mlx-whisper (``large-v3`` on Apple Silicon, Metal-accelerated — most
    accurate for Indian-accented founder English) and loads the model ONCE on first
    call, reusing it across all videos. If mlx-whisper is not importable on this
    machine, falls back to faster-whisper (``_WHISPER_MODEL``, cpu/int8). The return
    contract is identical for both paths: ``(text, language, secs)`` where ``secs``
    is the audio duration in seconds.
    """
    be = _WHISPER_STATE.get("backend")
    if be is not None:
        return be

    # ---- Tier-2a: mlx-whisper (preferred on Apple Silicon) --------------------
    try:
        import mlx_whisper  # type: ignore[import]
    except Exception as exc:  # noqa: BLE001 — any import failure -> faster-whisper
        mlx_whisper = None
        print(f"   [whisper] mlx-whisper unavailable ({str(exc)[:80]}); "
              f"falling back to faster-whisper", file=sys.stderr)

    if mlx_whisper is not None:
        repo = _MLX_WHISPER_REPO
        print(f"   [whisper] using mlx-whisper repo={repo} (Metal; "
              f"loads/caches on first transcribe) ...")

        class _MlxBackend:
            backend_name = "mlx-whisper"

            def transcribe(self, audio_path: Path):
                # mlx_whisper.transcribe -> {text, segments:[{start,end,text}], language}
                res = mlx_whisper.transcribe(
                    str(audio_path), path_or_hf_repo=repo)
                text = (res.get("text") or "").strip()
                language = res.get("language", "unknown")
                segs = res.get("segments") or []
                secs = max((float(s.get("end", 0.0)) for s in segs), default=0.0)
                if secs <= 0.0:
                    secs = _audio_seconds_probe(audio_path)
                return text, language, float(secs)

        be = _MlxBackend()
        _WHISPER_STATE["backend"] = be
        return be

    # ---- Tier-2b: faster-whisper fallback (CPU/int8) --------------------------
    from faster_whisper import WhisperModel  # type: ignore[import]
    print(f"   [whisper] loading faster-whisper model={_WHISPER_MODEL} (cpu/int8) ...")
    t0 = datetime.now(timezone.utc)
    model = WhisperModel(_WHISPER_MODEL, device="cpu", compute_type="int8")
    print(f"   [whisper] model loaded in "
          f"{(datetime.now(timezone.utc) - t0).total_seconds():.1f}s")

    class _Backend:
        backend_name = "faster-whisper"

        def transcribe(self, audio_path: Path):
            segs, info = model.transcribe(
                str(audio_path), beam_size=5, vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500})
            text = " ".join(s.text.strip() for s in segs)
            return text, info.language, float(info.duration)

    be = _Backend()
    _WHISPER_STATE["backend"] = be
    return be


def _whisper_transcribe_video(vid: str) -> tuple[str, str, float]:
    """Tier 2 core: yt-dlp audio (mp3) -> faster-whisper -> (text, language, secs).

    Raises on a yt-dlp / download failure (the ONLY true error case) so the caller
    can record it as an error rather than silently dropping the video.
    """
    import subprocess
    import tempfile

    url = f"https://www.youtube.com/watch?v={vid}"
    with tempfile.TemporaryDirectory(prefix="yt_whisper_") as tmp:
        out_tmpl = str(Path(tmp) / f"{vid}.%(ext)s")
        cmd = [YT_DLP_BIN, "-x", "--audio-format", "mp3",
               "-o", out_tmpl, "--no-playlist", "--quiet",
               "--retries", "3", url]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        audio = Path(tmp) / f"{vid}.mp3"
        if proc.returncode != 0 or not audio.exists():
            err = (proc.stderr or proc.stdout or "yt-dlp failed").strip().splitlines()
            raise RuntimeError(err[-1] if err else "yt-dlp produced no audio")
        be = _whisper_backend()
        text, language, secs = be.transcribe(audio)
    return text.strip(), language, secs


WHISPER_BACKLOG_PATH = REPO_ROOT / "data/manifests/whisper-backlog.json"


def _append_whisper_backlog(channel_slug: str, videos: list[dict]) -> int:
    """Append captionless videos to the deferred Whisper backlog, dedup by
    video_id across the whole file. Returns the count of NEWLY added records.
    These are transcribed later by a Fast-Whisper batch pass — never dropped."""
    try:
        existing = json.loads(WHISPER_BACKLOG_PATH.read_text()) \
            if WHISPER_BACKLOG_PATH.exists() else []
    except Exception:  # noqa: BLE001 — corrupt/empty file -> start fresh
        existing = []
    seen = {r.get("video_id") for r in existing}
    added = 0
    for v in videos:
        vid = v.get("videoId")
        if not vid or vid in seen:
            continue
        existing.append({
            "video_id": vid,
            "channel_slug": channel_slug,
            "title": v.get("title") or vid,
            "url": f"https://www.youtube.com/watch?v={vid}",
            "duration_iso": v.get("duration_iso"),
            "published_at": v.get("publishedAt"),
            "enqueued_at": datetime.now(timezone.utc).isoformat(),
            "status": "pending-whisper",
        })
        seen.add(vid)
        added += 1
    WHISPER_BACKLOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    WHISPER_BACKLOG_PATH.write_text(
        json.dumps(existing, ensure_ascii=False, indent=1))
    return added


def capture_channel_transcripts(
    videos: list[dict], channel_slug: str, token: str, *, smoke_cap: int | None,
) -> tuple[list[tuple[str, str, Path]], dict]:
    """Two-tier transcribe; cache per-video under the channel registry. NEVER drops.

    Idempotent: a video whose <videoId>.json already exists (Apify- OR
    Whisper-sourced) is replayed from disk and never re-spends Apify or re-runs
    Whisper. Uncached kept videos go through Tier 1 (one Apify BATCH run per ~120
    URLs); whatever comes back captionless falls through to Tier 2 (local
    faster-whisper over yt-dlp audio). A video is only a true error if yt-dlp
    itself fails — those are cached as a "yt-dlp-error" stub (counted, retryable on
    a later run only if the stub is deleted) and NOT emitted as a unit. Returns
    (units, stats) where units = [(transcript_text, title, cache_path)] and stats
    reports the tier breakdown + Apify-run count.
    """
    cache_dir = CAPTURE_ROOT / channel_slug
    cache_dir.mkdir(parents=True, exist_ok=True)

    todo = videos if smoke_cap is None else videos[:smoke_cap]
    units: list[tuple[str, str, Path]] = []
    stats = {"requested": len(todo), "from_cache": 0, "apify_batch": 0,
             "whisper_backlog": 0, "errors": 0, "apify_runs": 0}
    by_vid = {v["videoId"]: v for v in todo}

    def _cache_path(vid: str) -> Path:
        return cache_dir / f"{vid}.json"

    def _emit_unit(text: str, title: str, cache: Path) -> None:
        units.append((text, title, cache))

    def _write_cache(vid: str, payload: dict) -> Path:
        cache = _cache_path(vid)
        cache.write_text(json.dumps(payload, ensure_ascii=False))
        return cache

    # ---- pass 0: replay cache (free), collect the uncached remainder ----------
    uncached: list[str] = []
    for vid, v in by_vid.items():
        cache = _cache_path(vid)
        if not cache.exists():
            uncached.append(vid)
            continue
        d = json.loads(cache.read_text())
        text = d.get("text", "")
        stats["from_cache"] += 1
        if text.strip():
            _emit_unit(text, d.get("title", v.get("title") or vid), cache)
        # a cached error-stub (empty text) is intentionally not re-emitted;
        # delete the stub to force a retry on a future run.

    print(f"   [capture] {stats['from_cache']} from cache, "
          f"{len(uncached)} to fetch")
    if not uncached:
        return units, stats

    # ---- Tier 1: Apify batch over the uncached remainder ----------------------
    apify_by_id, n_runs = _apify_batch_transcripts(token, uncached)
    stats["apify_runs"] = n_runs

    captionless: list[str] = []
    for vid in uncached:
        v = by_vid[vid]
        title = v.get("title") or vid
        text = apify_by_id.get(vid, "")
        if text and text.strip():
            cache = _write_cache(vid, {
                "video_id": vid, "title": title,
                "url": f"https://www.youtube.com/watch?v={vid}",
                "published_at": v.get("publishedAt"),
                "duration_iso": v.get("duration_iso"),
                "captured_via": f"apify:{YT_TRANSCRIPT_ACTOR}",
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "text": text,
            })
            stats["apify_batch"] += 1
            _emit_unit(text, title, cache)
            print(f"   [yt] {vid}: apify -> {len(text)} chars  ({title[:50]})")
        else:
            captionless.append(vid)

    # ---- Tier 2: captionless -> Whisper BACKLOG (deferred, never dropped) ------
    # Simplified pipeline: Apify transcribes captioned videos NOW; captionless
    # videos are NOT transcribed inline (local Whisper was the run's bottleneck).
    # Each captionless video is appended to data/manifests/whisper-backlog.json for
    # a later Fast-Whisper batch pass, and a stub is cached so a re-run never
    # re-spends Apify on it. NOTHING is dropped — only deferred. The _whisper_backend
    # / _whisper_transcribe_video helpers remain for that future backlog processor.
    if captionless:
        added = _append_whisper_backlog(
            channel_slug, [by_vid[v] for v in captionless])
        for vid in captionless:
            v = by_vid[vid]
            _write_cache(vid, {
                "video_id": vid, "title": v.get("title") or vid,
                "url": f"https://www.youtube.com/watch?v={vid}",
                "published_at": v.get("publishedAt"),
                "duration_iso": v.get("duration_iso"),
                "captured_via": "whisper-backlog", "text": "",
                "captured_at": datetime.now(timezone.utc).isoformat(),
            })
        stats["whisper_backlog"] += len(captionless)
        print(f"   [backlog] {len(captionless)} captionless -> "
              f"whisper-backlog.json ({added} new) — deferred, not dropped")

    return units, stats


# ---------------------------------------------------------------------------
# STAGE 4b — dedup against everything already held in vault/perspectives/**
# ---------------------------------------------------------------------------

_STOP = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "as", "is",
    "are", "be", "by", "with", "that", "this", "it", "at", "from", "not", "but",
    "into", "over", "vs", "than", "when", "even", "its", "their", "they",
}


def _claim_tokens(text: str) -> set[str]:
    toks = re.findall(r"[a-z][a-z0-9-]+", (text or "").lower())
    return {t for t in toks if t not in _STOP and len(t) > 2}


def _existing_perspective_fingerprints() -> list[tuple[str, set[str]]]:
    """(slug, token-set) for every atomic already under vault/perspectives/**.

    Used to drop a freshly-distilled principle we already hold — we are NOT
    dumping one-atomic-per-video; a principle already captured (by ANY author) is
    not re-written.
    """
    out: list[tuple[str, set[str]]] = []
    for p in PERSPECTIVES_ROOT.rglob("atomic/*.md"):
        text = p.read_text(errors="replace")
        # claim = the H1 line
        m = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
        claim = m.group(1) if m else p.stem
        out.append((p.stem, _claim_tokens(p.stem.replace("-", " ") + " " + claim)))
    return out


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


_DEDUP_THRESHOLD = 0.6  # >= this Jaccard vs an existing claim -> already held


def dedup_against_existing(candidates: list[dict], existing: list[tuple[str, set[str]]]
                           ) -> tuple[list[dict], list[dict]]:
    """Split candidates into (novel, duplicates). A candidate is a duplicate if its
    claim tokens overlap an existing perspective claim at >= _DEDUP_THRESHOLD, or
    if its slug already exists. Also dedups WITHIN this batch."""
    novel, dups = [], []
    seen_in_batch: list[set[str]] = []
    existing_slugs = {s for s, _ in existing}
    for c in candidates:
        slug = _slugify(c.get("slug") or c.get("claim", "")[:60])
        toks = _claim_tokens((c.get("slug") or "").replace("-", " ")
                             + " " + (c.get("claim") or ""))
        dup_reason = None
        if slug in existing_slugs:
            dup_reason = f"slug-exists:{slug}"
        if dup_reason is None:
            for es, et in existing:
                if _jaccard(toks, et) >= _DEDUP_THRESHOLD:
                    dup_reason = f"near-dup-of:{es}"
                    break
        if dup_reason is None:
            for bt in seen_in_batch:
                if _jaccard(toks, bt) >= _DEDUP_THRESHOLD:
                    dup_reason = "near-dup-within-batch"
                    break
        if dup_reason:
            c["_dedup_reason"] = dup_reason
            dups.append(c)
        else:
            seen_in_batch.append(toks)
            novel.append(c)
    return novel, dups


# ---------------------------------------------------------------------------
# STAGE 5b — extra checker pass: faithfulness to the transcript source
# ---------------------------------------------------------------------------
# 60_ingest_external.check_atomics already does the skeptical maker!=checker pass
# (fabricated/overlong quote, no-real-theme, bare-buy-call, not-a-principle). For
# a CHANNEL ingest we add one more guard the prompt calls for: confirm each kept
# atomic's QUOTE (if any) actually appears in one of this channel's transcripts.
# A claim is a paraphrase (allowed); a QUOTE must be groundable verbatim or it is
# stripped. This is deterministic (no extra LLM spend) and catches a fabricated
# quote that slipped past the skeptical pass.

def verify_quotes_grounded(accepted: list[dict], transcripts: list[str]
                           ) -> tuple[list[dict], int]:
    """Strip any quote not found (case-insensitively, whitespace-normalised) in the
    channel transcripts. Returns (accepted_with_safe_quotes, n_quotes_stripped).
    The CLAIM is always kept — only an ungroundable quote is removed."""
    norm_sources = [" ".join(t.lower().split()) for t in transcripts]
    stripped = 0
    for c in accepted:
        q = (c.get("quote") or "").strip()
        if not q:
            continue
        nq = " ".join(q.lower().split())
        # allow a short quote that is a contiguous substring of any transcript
        if not any(nq in src for src in norm_sources):
            c["quote"] = ""
            c["_quote_stripped_ungrounded"] = True
            stripped += 1
    return accepted, stripped


# ---------------------------------------------------------------------------
# Per-channel orchestration
# ---------------------------------------------------------------------------

def log_ingest(entry: dict) -> None:
    data = {"runs": []}
    if INGEST_LOG.exists():
        try:
            data = json.loads(INGEST_LOG.read_text())
        except Exception:
            pass
    data.setdefault("runs", []).append(entry)
    INGEST_LOG.parent.mkdir(parents=True, exist_ok=True)
    INGEST_LOG.write_text(json.dumps(data, indent=2, ensure_ascii=False))


# canon weight + RRF down-weight for the perspectives layer (mirrors 60's default)
_PERSPECTIVE_CANON_WEIGHT = 0.7


def ingest_channel(entry: dict, *, api_key: str, apify_token: str,
                   max_atomics: int, smoke: bool, dry_run: bool,
                   no_commit: bool) -> dict:
    """Run the full channel pipeline for one manifest entry. Returns a result dict
    (also appended to the ingest log)."""
    label = entry["label"]
    channel_slug = _slugify(entry.get("channelTitle") or label)
    author_slug = _slugify(label.split("/")[-1].strip() or channel_slug)
    author_display = label
    source_layer = entry.get("layer", "external-investor")
    source_origin = f"YouTube channel: {entry.get('channelTitle', label)} " \
                    f"({entry.get('channelId', '')})"
    rule = entry.get("filter")
    tag = f"yt-{channel_slug}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}"

    print(f"\n{'='*78}\n=== CHANNEL: {label}")
    print(f"=== slug={channel_slug} author={author_slug} "
          f"layer={source_layer} filter={rule or 'keep-all'} "
          f"dry_run={dry_run} ===")

    result: dict = {"label": label, "channel_slug": channel_slug,
                    "author_slug": author_slug, "tag": tag,
                    "at": datetime.now(timezone.utc).isoformat()}

    if entry.get("status") != "resolved" or not entry.get("uploadsPlaylistId"):
        result["result"] = "skipped-unresolved"
        print(f"   SKIP: status={entry.get('status')} "
              f"uploads={entry.get('uploadsPlaylistId')!r}")
        return result

    # STAGE 1 — enumerate
    videos = enumerate_channel(entry["uploadsPlaylistId"], api_key)
    print(f"[enumerate] {len(videos)} uploads")
    result["n_enumerated"] = len(videos)

    # STAGE 2 — filter
    kept, dropped = filter_videos(videos, rule, entry.get("video_ids"))
    print(f"[filter:{rule or 'keep-all'}] kept={len(kept)} dropped={len(dropped)}")
    result["n_kept_after_filter"] = len(kept)
    result["n_dropped_by_filter"] = len(dropped)

    if not kept:
        result["result"] = "no-videos-after-filter"
        print("   nothing kept after filter — done.")
        return result

    # STAGE 3 — transcribe broad (idempotent). --smoke caps total Apify spend per
    # channel; for the 2 named smoke channels (4 + 27) we don't actually cap, but
    # the guard protects against an accidental huge channel sneaking through.
    smoke_cap = 30 if smoke else None
    units, cap_stats = capture_channel_transcripts(
        kept, channel_slug, apify_token, smoke_cap=smoke_cap)
    print(f"[transcribe] requested={cap_stats['requested']} "
          f"cached={cap_stats['from_cache']} "
          f"apify_batch={cap_stats['apify_batch']} "
          f"whisper_backlog={cap_stats.get('whisper_backlog', 0)} "
          f"errors={cap_stats['errors']} "
          f"(apify_runs={cap_stats['apify_runs']})")
    result["transcription"] = cap_stats
    result["n_transcribed"] = len(units)

    if not units:
        result["result"] = "no-transcripts"
        print("   no usable transcripts (all captionless/errored) — done.")
        return result

    # STAGE 4 — distill TIGHT (hard cap), then dedup against what we already hold
    candidates = distill_units(
        units, source_layer=source_layer, source_origin=source_origin,
        author_display=author_display, analyst_role=None,
        max_per_source=max_atomics)
    print(f"[distill] {len(candidates)} raw candidate atomics")

    existing = _existing_perspective_fingerprints()
    novel, dups = dedup_against_existing(candidates, existing)
    print(f"[dedup] novel={len(novel)} duplicates-of-held={len(dups)}")
    for c in dups[:12]:
        print(f"   DUP [{c.get('_dedup_reason')}]: {(c.get('claim') or '')[:80]}")
    result["n_candidates"] = len(candidates)
    result["n_after_dedup"] = len(novel)

    # STAGE 5 — maker != checker (reused) + transcript-quote grounding
    accepted, rejected = check_atomics(
        novel, author_display=author_display, source_origin=source_origin)
    transcripts = [u[0] for u in units]
    accepted, n_quote_stripped = verify_quotes_grounded(accepted, transcripts)

    # hard cap (quality > volume) — surplus logged as capped, not a failure
    if len(accepted) > max_atomics:
        for c in accepted[max_atomics:]:
            c["_reject_reason"] = "over-cap"
        rejected.extend(accepted[max_atomics:])
        accepted = accepted[:max_atomics]

    print(f"[checker] accepted={len(accepted)} rejected={len(rejected)} "
          f"quotes-stripped(ungrounded)={n_quote_stripped}")
    for c in rejected:
        print(f"   REJECT [{c.get('_reject_reason')}]: {(c.get('claim') or '')[:80]}")

    result["n_checker_accepted"] = len(accepted)
    result["n_checker_rejected"] = len(rejected)
    result["n_quotes_stripped"] = n_quote_stripped
    result["checker_drops"] = [
        {"reason": c.get("_reject_reason"), "claim": (c.get("claim") or "")[:120]}
        for c in rejected]

    if dry_run:
        print("\n[dry-run] would WRITE these atomics (no vault/index/git writes):")
        for c in accepted:
            print(f"  + ({c.get('kind')}) themes={c.get('themes')}")
            print(f"    {c.get('claim')}")
            if c.get("quote"):
                print(f"    quote: {c.get('quote')!r}")
        result["result"] = "dry-run"
        result["would_write"] = [c.get("claim") for c in accepted]
        return result

    if not accepted:
        result["result"] = "nothing-accepted"
        print("   checker/dedup accepted 0 atomics — nothing to write.")
        return result

    # STAGE 6 — write + tag atomics (reused 60 writers)
    author_dir = PERSPECTIVES_ROOT / author_slug
    captured_inputs = [str((CAPTURE_ROOT / channel_slug).relative_to(REPO_ROOT))]
    raw_stub = write_raw_provenance(
        author_dir, author_slug, author_display, source_origin,
        captured_inputs, source_layer)
    written = write_accepted(
        accepted, author_dir=author_dir, author_slug=author_slug,
        author_display=author_display, source_layer=source_layer,
        source_origin=source_origin, canon_weight=_PERSPECTIVE_CANON_WEIGHT,
        analyst_role=None, raw_stub=raw_stub)
    written_slugs = [p.stem for p in written]
    print(f"[write] {len(written)} atomics -> {author_dir / 'atomic'}")
    for s in written_slugs:
        print(f"   + {s}")
    result["written_slugs"] = written_slugs
    result["n_written"] = len(written)

    # STAGE 7 — snapshot -> reindex -> binding canary (serial, atomic)
    rows_before = _items_row_count()
    snap = snapshot_index(tag)
    print(f"[snapshot] {snap.name}")
    reindex()
    rows_after = _items_row_count()
    result["items_delta"] = {"before": rows_before, "after": rows_after,
                             "delta": (rows_after - rows_before)
                             if (rows_before is not None and rows_after is not None)
                             else None}

    passed, canary_rows = run_canary()
    print("\n[canary] binding gate (top-1 must stay binding):")
    for r in canary_rows:
        flag = "OK " if r["binding"] else "FAIL"
        print(f"  {flag} {r['model']:18s} {r['step']:16s} -> {r['top']}")
    result["canary"] = canary_rows
    result["canary_passed"] = passed

    if not passed:
        print("\n[REVERT] a binding canary was displaced -> auto-reverting.")
        restore_index(snap)
        reindex()
        dest = archive_rejected_batch(written, raw_stub, tag)
        reindex()
        import shutil
        shutil.rmtree(snap, ignore_errors=True)
        result["result"] = "reverted"
        result["archived_to"] = str(dest.relative_to(REPO_ROOT))
        log_ingest(result)
        print(f"[REVERT] archived batch -> {dest}; index restored. FAILURE.")
        return result

    # blended sanity proof (binding still ranks first; perspectives now surface)
    blended = prove_blended()
    result["blended_proof"] = {
        "top_is_binding": blended["top_is_binding"],
        "n_perspectives_returned": blended["n_perspectives"]}
    print(f"[blended] top_is_binding={blended['top_is_binding']} "
          f"n_perspectives_returned={blended['n_perspectives']}")

    import shutil
    shutil.rmtree(snap, ignore_errors=True)

    result["result"] = "written-no-commit" if no_commit else "written"
    log_ingest(result)
    return result


def _items_row_count() -> int | None:
    """Row count of the LanceDB `items` table (for the row-delta report)."""
    try:
        import lancedb
        db = lancedb.connect(str(VAULT / ".lancedb"))
        if "items" not in db.table_names():
            return None
        return db.open_table("items").count_rows()
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Git commit for the whole run (one commit covering all channels in this run)
# ---------------------------------------------------------------------------

def git_commit_run(results: list[dict]) -> str | None:
    import subprocess
    written_any = [r for r in results if r.get("result") in ("written",)
                   and r.get("written_slugs")]
    if not written_any:
        return None
    add = [
        "vault/perspectives",
        "data/manifests/youtube-scope-c.json",
        str(INGEST_LOG.relative_to(REPO_ROOT)),
        str(Path(__file__).relative_to(REPO_ROOT)),
    ]
    # capture registries for the ingested channels (resumability artifact)
    for r in written_any:
        cap = CAPTURE_ROOT / r["channel_slug"]
        if cap.exists():
            add.append(str(cap.relative_to(REPO_ROOT)))
    add = [p for p in add if (REPO_ROOT / p).exists()]
    subprocess.run(["git", "add"] + add, cwd=str(REPO_ROOT), check=True)
    chans = ", ".join(f"{r['label'].split('/')[0].strip()} ({r['n_written']})"
                      for r in written_any)
    msg = (f"feat(canon): YouTube-channel ingest — {chans}\n\n"
           "Channel-aware ingest (62_ingest_youtube_channel.py) wrapping the proven "
           "60_ingest_external orchestrator: enumerate -> longform-filter -> Apify "
           "transcribe -> distill TIGHT (capped, deduped vs vault/perspectives) -> "
           "maker!=checker + transcript-quote grounding -> snapshot/reindex/binding "
           "canary. Atomics land in vault/perspectives/<author>/ as NON-BINDING, "
           "down-weighted (0.7) PERSPECTIVEs; binding Munger/Buffett canary PASSED.\n\n"
           "Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>")
    subprocess.run(["git", "commit", "-m", msg], cwd=str(REPO_ROOT), check=True)
    out = subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                         cwd=str(REPO_ROOT), capture_output=True, text=True)
    return out.stdout.strip()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

# The smoke set: EXACTLY the 2 smallest resolved channels, by label.
SMOKE_LABELS = ["Solidarity / Manish Gupta", "Fundsmith / Terry Smith"]


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--channel", help="ingest ONE channel by its manifest label")
    g.add_argument("--manifest", action="store_true",
                   help="ingest channels from the manifest (with --smoke = the 2 "
                        "smallest only; without = ALL resolved channels)")
    ap.add_argument("--smoke", action="store_true",
                    help="limit --manifest to the 2 smoke channels + cap Apify "
                         "spend per channel (safety)")
    ap.add_argument("--max-atomics", type=int, default=15,
                    help="hard cap on accepted atomics per channel (8-15 typical)")
    ap.add_argument("--dry-run", action="store_true",
                    help="capture+distill+check only; no vault/index/git writes")
    ap.add_argument("--no-commit", action="store_true",
                    help="write+index+canary-gate but do NOT git commit")
    args = ap.parse_args()

    manifest = json.loads(MANIFEST_PATH.read_text())
    by_label = {e["label"]: e for e in manifest}

    if args.channel:
        if args.channel not in by_label:
            print(f"unknown channel label {args.channel!r}; choose from:",
                  file=sys.stderr)
            for lbl in by_label:
                print(f"  - {lbl}", file=sys.stderr)
            return 2
        targets = [by_label[args.channel]]
    else:
        if args.smoke:
            targets = [by_label[l] for l in SMOKE_LABELS if l in by_label]
            missing = [l for l in SMOKE_LABELS if l not in by_label]
            if missing:
                print(f"ERROR: smoke labels not in manifest: {missing}",
                      file=sys.stderr)
                return 2
        else:
            targets = [e for e in manifest if e.get("status") == "resolved"]

    api_key = _yt_api_key()
    apify_token = ac.load_token()

    print(f"### YouTube channel ingest — {len(targets)} channel(s), "
          f"smoke={args.smoke} dry_run={args.dry_run} no_commit={args.no_commit}")

    results: list[dict] = []
    for entry in targets:                       # SERIAL — atomic index writes
        try:
            res = ingest_channel(
                entry, api_key=api_key, apify_token=apify_token,
                max_atomics=args.max_atomics, smoke=args.smoke,
                dry_run=args.dry_run, no_commit=args.no_commit)
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            res = {"label": entry.get("label"), "result": "error", "error": str(e)}
            log_ingest(res)
        results.append(res)

    # one commit for the run (unless dry-run / no-commit)
    sha = None
    if not args.dry_run and not args.no_commit:
        sha = git_commit_run(results)
        if sha:
            print(f"\n[commit] {sha}")

    # final summary
    print(f"\n{'='*78}\n### RUN SUMMARY")
    any_fail = False
    for r in results:
        line = (f"  {r.get('label'):40s} -> {r.get('result')}")
        if "n_written" in r:
            line += (f"  (enum={r.get('n_enumerated')} kept={r.get('n_kept_after_filter')} "
                     f"transcribed={r.get('n_transcribed')} written={r.get('n_written')} "
                     f"canary={'PASS' if r.get('canary_passed') else 'FAIL'})")
        print(line)
        if r.get("result") in ("reverted", "error"):
            any_fail = True
    if sha:
        print(f"  committed: {sha}")
    return 1 if any_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
