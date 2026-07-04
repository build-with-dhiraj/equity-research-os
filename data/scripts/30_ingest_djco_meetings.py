#!/usr/bin/env python3
"""Ingest Charlie Munger Daily Journal (DJCO) annual-meeting transcripts as
`meeting_transcript` raw notes — closing the vault's spoken-word gap.

Acquisition order per year:
  1. Free: yt-dlp auto/manual English subtitles on the canonical FULL-meeting video.
  2. Fallback: Apify supreme_coder youtube-transcript chain (`youtube_caption`).
  3. (Text-transcript sites latticeworkinvesting etc. are Sucuri-walled; unusable here.)

Each transcript is cleaned with Azure GPT-4.1 then gated at MIN_CHARS (>=20000)
so only FULL meetings land — clips are rejected.

Usage:
  python3 data/scripts/30_ingest_djco_meetings.py            # all years
  python3 data/scripts/30_ingest_djco_meetings.py --years 2020,2021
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
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(SCRIPT_DIR))

from apify_common import load_token, run_chain_for_task  # noqa: E402
from azure_llm import chat  # noqa: E402

RAW_DIR = REPO_ROOT / "vault/mentors/charlie-munger/raw"
SUBS_DIR = REPO_ROOT / "data/djco_subs"
OUT_MANIFEST = REPO_ROOT / "data/manifests/djco-meetings-ingested.json"
MIN_CHARS = 20_000  # hard gate: reject anything that isn't a full meeting

# Canonical FULL-meeting video per year (verified ~90-150 min, AUTO_EN captions).
# 2014: no real DJCO 2014 meeting recording is published on YouTube — only the
#       Berkshire morning session surfaces — so it is intentionally absent.
DJCO_VIDEOS: dict[int, dict] = {
    2015: {"video_id": "GcWYv6vy80Y", "date": "2015-02-11"},
    2016: {"video_id": "PT0d0MEq44k", "date": "2016-02-10"},
    2017: {"video_id": "uzWAvxcb1qE", "date": "2017-02-15"},
    2018: {"video_id": "nqP_JqOSVIA", "date": "2018-02-14"},
    2019: {"video_id": "T6kEVtlc0vQ", "date": "2019-02-14"},
    2020: {"video_id": "Sb0fT1JvqV0", "date": "2020-02-12"},
    2021: {"video_id": "cMKrFPde_W8", "date": "2021-02-24"},
    2022: {"video_id": "22faKkazye4", "date": "2022-02-16"},
    2023: {"video_id": "XmAQ47_9DcY", "date": "2023-02-15"},
}

_TC = re.compile(r"^(\d\d):(\d\d):(\d\d)\.(\d\d\d)\s*-->")


def _video_url(vid: str) -> str:
    return f"https://www.youtube.com/watch?v={vid}"


# ---------------------------------------------------------------------------
# yt-dlp subtitle acquisition
# ---------------------------------------------------------------------------

def download_subs(vid: str) -> Path | None:
    """Download manual EN subs if present, else auto EN. Returns VTT path."""
    SUBS_DIR.mkdir(parents=True, exist_ok=True)
    out_tmpl = str(SUBS_DIR / f"djco-{vid}.%(ext)s")
    # Try manual subs first, then auto.
    for flag in ("--write-subs", "--write-auto-subs"):
        subprocess.run(
            [
                "yt-dlp", "--no-warnings", "--skip-download",
                flag, "--sub-lang", "en", "--sub-format", "vtt",
                "-o", out_tmpl, _video_url(vid),
            ],
            capture_output=True, text=True,
        )
        hits = sorted(SUBS_DIR.glob(f"djco-{vid}*.vtt"))
        if hits:
            return hits[0]
    return None


def parse_vtt(path: Path) -> list[tuple[int, str]]:
    """Parse a (rolling-window) auto-caption VTT into deduped (sec, text) segs."""
    segs: list[tuple[int, str]] = []
    cur: int | None = None
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = _TC.match(ln)
        if m:
            cur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
            continue
        if cur is None:
            continue
        txt = re.sub(r"<[^>]+>", "", ln).strip()
        if not txt or txt == "WEBVTT":
            continue
        segs.append((cur, txt))
    # Collapse rolling repeats: drop lines that are prefix/suffix dupes of the prior.
    clean: list[tuple[int, str]] = []
    for s, t in segs:
        if clean:
            p = clean[-1][1]
            if t == p or p.endswith(t) or t.endswith(p):
                if len(t) > len(p):
                    clean[-1] = (clean[-1][0], t)
                continue
        clean.append((s, t))
    return clean


def segs_to_text(clean: list[tuple[int, str]]) -> str:
    """Join fragmented caption lines into readable prose."""
    return " ".join(t for _, t in clean)


# ---------------------------------------------------------------------------
# Azure cleanup
# ---------------------------------------------------------------------------

def azure_clean(raw: str, year: int) -> str:
    """Lightly clean an ASR transcript: punctuation, paragraphing, filler removal.
    Faithful — no summarizing, no invented content."""
    out_parts: list[str] = []
    # Chunk to respect context; clean each chunk, concatenate.
    CH = 14000
    chunks = [raw[i:i + CH] for i in range(0, len(raw), CH)]
    for idx, ch in enumerate(chunks):
        prompt = f"""This is a raw auto-generated speech-to-text transcript fragment from the {year} Daily Journal annual meeting, where Charlie Munger answers shareholder questions.

Clean it into readable prose WITHOUT changing meaning:
- Restore sentence capitalization and punctuation.
- Merge the fragmented caption lines into natural paragraphs.
- Remove obvious ASR stutters/duplications (e.g. "it it it").
- Do NOT summarize, paraphrase, add, or omit substantive content. Preserve Munger's words and questioner turns.
- Do NOT add speaker labels you are unsure of; only mark "Q:" for an audience question and "Munger:" when clearly Munger answering.
- Output ONLY the cleaned transcript text for THIS fragment.

Fragment {idx + 1}/{len(chunks)}:
---
{ch}
"""
        cleaned = chat(
            [
                {"role": "system", "content": "You faithfully clean spoken-word investment transcripts. Never summarize."},
                {"role": "user", "content": prompt},
            ],
            max_tokens=8000,
        )
        out_parts.append(cleaned.strip())
    return "\n\n".join(out_parts).strip()


# ---------------------------------------------------------------------------
# Note writing
# ---------------------------------------------------------------------------

def write_note(year: int, vid: str, date: str, cleaned: str,
               clean_segs: list[tuple[int, str]], *, method: str) -> Path:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    slug = f"djco-meeting-{year}"
    out = RAW_DIR / f"{slug}.md"
    url = _video_url(vid)

    # Build body with ^ts-<sec> anchors at ~90s intervals over the cleaned prose.
    # Anchors are derived from the deduped segment timeline so they are traceable.
    body_lines = ["## Transcript", ""]
    paras = [p.strip() for p in cleaned.split("\n\n") if p.strip()]
    # Distribute timestamp anchors across paragraphs.
    n = max(1, len(paras))
    times = [s for s, _ in clean_segs] or [0]
    for i, p in enumerate(paras):
        ts = times[min(len(times) - 1, int(i / n * len(times)))]
        body_lines.append(f"{p} ^ts-{ts}")
        body_lines.append("")

    h = hashlib.sha256(cleaned.encode()).hexdigest()[:16]
    fm = f"""---
note_type: raw
mentor: charlie-munger
source_type: meeting_transcript
title: "Daily Journal Annual Meeting {year} (Charlie Munger)"
year: {year}
source_url: "{url}"
published: {date}
captured_at: {datetime.now(timezone.utc).date().isoformat()}
created: 2026-06-10
status: draft
canonical_source: true
content_hash: "{h}"
ingestion_path: {method}
also_seen_in: []
---

# Daily Journal Annual Meeting {year} (Charlie Munger)

Source: {url}

"""
    out.write_text(fm + "\n".join(body_lines))
    return out


# ---------------------------------------------------------------------------
# Per-year acquisition
# ---------------------------------------------------------------------------

def acquire_year(year: int, spec: dict, token: str) -> dict:
    vid = spec["video_id"]
    date = spec["date"]
    slug = f"djco-meeting-{year}"
    out = RAW_DIR / f"{slug}.md"
    if out.exists() and len(out.read_text()) >= MIN_CHARS:
        return {"status": "exists", "path": str(out)}

    method = None
    raw_text = ""
    clean_segs: list[tuple[int, str]] = []

    # 1) yt-dlp subs (free)
    vtt = download_subs(vid)
    if vtt:
        clean_segs = parse_vtt(vtt)
        raw_text = segs_to_text(clean_segs)
        if len(raw_text) >= MIN_CHARS:
            method = "yt-dlp-subs"

    # 2) Apify youtube_caption fallback
    if not method:
        txt, actor, _rid, segs = run_chain_for_task(token, "youtube_caption", _video_url(vid))
        if txt and len(txt) >= MIN_CHARS:
            raw_text = txt
            clean_segs = [(int(s.get("start", 0)), s.get("text", "")) for s in segs] if segs else []
            method = f"apify:{actor}"

    if not method or len(raw_text) < MIN_CHARS:
        return {"status": "failed", "reason": "no_transcript_>=20k", "raw_chars": len(raw_text)}

    # Azure cleanup (faithful).
    cleaned = azure_clean(raw_text, year)
    if len(cleaned) < MIN_CHARS:
        # Cleanup must not shrink below gate; if it does, keep the raw deduped text.
        cleaned = raw_text
        method += "+rawkept"
    else:
        method += "+azure-gpt-4.1"

    p = write_note(year, vid, date, cleaned, clean_segs, method=method)
    return {
        "status": "ingested",
        "path": str(p),
        "raw_chars": len(raw_text),
        "clean_chars": len(cleaned),
        "method": method,
        "video_id": vid,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", help="Comma-separated years (default: all known)")
    args = ap.parse_args()
    year_filter = {int(y) for y in args.years.split(",")} if args.years else None

    token = load_token()
    results = {"as_of": datetime.now(timezone.utc).isoformat(), "years": {}}
    ok = skip = fail = 0

    for year in sorted(DJCO_VIDEOS):
        if year_filter and year not in year_filter:
            continue
        print(f"==== DJCO {year} ====", flush=True)
        r = acquire_year(year, DJCO_VIDEOS[year], token)
        results["years"][str(year)] = r
        st = r["status"]
        if st in ("ingested",):
            ok += 1
        elif st == "exists":
            skip += 1
        else:
            fail += 1
        print(f"  -> {json.dumps(r)}", flush=True)

    # Record the explicitly-missing 2014.
    results["years"]["2014"] = {
        "status": "unavailable",
        "reason": "No public DJCO 2014 full-meeting recording exists on YouTube; "
                  "only the 2014 Berkshire morning session surfaces. DJCO meetings "
                  "were first regularly recorded/published starting 2015.",
    }

    results["stats"] = {"ingested": ok, "skipped": skip, "failed": fail, "unavailable": 1}
    OUT_MANIFEST.write_text(json.dumps(results, indent=2))
    print(json.dumps(results["stats"], indent=2))


if __name__ == "__main__":
    main()
