#!/usr/bin/env python3
"""Ingest Berkshire shareholder letters as vault raw notes.

Uses berkshirehathaway.com PDF URLs. Text extraction via pdftotext when available,
else stores PDF path + fetches via simple HTTP and skips if no extractor.

Output: vault/mentors/warren-buffett/raw/berkshire-letter-YYYY.md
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
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zlib
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(SCRIPT_DIR))

from apify_common import enqueue_failure, load_token, run_chain_for_task  # noqa: E402

RAW_DIR = REPO_ROOT / "vault/mentors/warren-buffett/raw"
PDF_CACHE = REPO_ROOT / "data/scratch/berkshire-letters"
MANIFEST = REPO_ROOT / "data/manifests/berkshire-letters.json"

# Letters published annually; skip 2025 until published
YEARS = list(range(1977, 2025))


def decompress_body(data: bytes, encoding: str | None) -> bytes:
    enc = (encoding or "").lower().strip()
    if enc == "gzip":
        return gzip.decompress(data)
    if enc == "deflate":
        return zlib.decompress(data)
    if enc == "br":
        try:
            import brotli  # type: ignore

            return brotli.decompress(data)
        except ImportError:
            curl = shutil.which("curl")
            if curl:
                return data  # caller should use curl fetch instead
            raise RuntimeError("brotli response but brotli module not installed")
    if data[:2] == b"\x1f\x8b":
        return gzip.decompress(data)
    return data


def letter_text_ok(text: str) -> bool:
    lower = text.lower()
    return "berkshire" in lower and ("shareholder" in lower or "buffett" in lower)


def fetch_url(url: str) -> bytes | None:
    curl = shutil.which("curl")
    if curl:
        try:
            proc = subprocess.run(
                [curl, "-sL", "--compressed", "-A", "invest-vault/1.0", url],
                capture_output=True,
                timeout=120,
                check=True,
            )
            data = proc.stdout
            if len(data) >= 500:
                return data
        except Exception:
            pass
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "invest-vault/1.0", "Accept-Encoding": "gzip, deflate, br"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = resp.read()
            data = decompress_body(data, resp.headers.get("Content-Encoding"))
            if len(data) < 500:
                return None
            return data
    except Exception:
        return None


def fetch_letter_bytes(year: int) -> tuple[bytes | None, str]:
    if year >= 2003:
        url = f"https://www.berkshirehathaway.com/letters/{year}ltr.pdf"
        data = fetch_url(url)
        return data, url
    # Pre-2003: some years ship as {year}pdf.pdf instead of scrapeable HTML
    pdf_url = f"https://www.berkshirehathaway.com/letters/{year}pdf.pdf"
    pdf_data = fetch_url(pdf_url)
    if pdf_data:
        return pdf_data, pdf_url
    url = f"https://www.berkshirehathaway.com/letters/{year}.html"
    data = fetch_url(url)
    return data, url


def html_to_text(html_bytes: bytes) -> str:
    import re as _re

    html = html_bytes.decode("utf-8", errors="replace")
    html = _re.sub(r"<script[\s\S]*?</script>", " ", html, flags=_re.I)
    html = _re.sub(r"<style[\s\S]*?</style>", " ", html, flags=_re.I)
    html = _re.sub(r"<br\s*/?>", "\n", html, flags=_re.I)
    html = _re.sub(r"</p>", "\n\n", html, flags=_re.I)
    html = _re.sub(r"<[^>]+>", " ", html)
    html = _re.sub(r"\s+\n", "\n", html)
    html = _re.sub(r"\n{3,}", "\n\n", html)
    return html.strip()


def pdf_to_text(pdf_bytes: bytes) -> str:
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        return ""
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(pdf_bytes)
        pdf_path = tmp.name
    txt_path = pdf_path + ".txt"
    try:
        subprocess.run([pdftotext, "-layout", pdf_path, txt_path], check=True, capture_output=True)
        return Path(txt_path).read_text(errors="replace").strip()
    except Exception:
        return ""
    finally:
        for p in (pdf_path, txt_path):
            try:
                os.unlink(p)
            except OSError:
                pass


def slug_paragraphs(text: str) -> str:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    lines = ["## Letter body", ""]
    for i, para in enumerate(paras, 1):
        lines.append(para + f" ^p-{i}")
        lines.append("")
    return "\n".join(lines)


def write_letter_note(year: int, text: str, source_url: str) -> Path:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    slug = f"berkshire-letter-{year}"
    out = RAW_DIR / f"{slug}.md"
    content_hash = hashlib.sha256(text.encode()).hexdigest()[:16]
    fm = f"""---
note_type: raw
mentor: warren-buffett
source_type: letter
title: "Berkshire Hathaway Shareholder Letter {year}"
source_url: "{source_url}"
published: {year}-02-28
captured_at: {datetime.now(timezone.utc).date().isoformat()}
status: draft
content_hash: "{content_hash}"
also_seen_in: []
---

# Berkshire Hathaway Shareholder Letter {year}

Source: {source_url}

"""
    out.write_text(fm + slug_paragraphs(text))
    return out


def ingest_year(year: int) -> tuple[str, dict]:
    """Fetch and write one letter. Returns (status, manifest entry)."""
    print(f"Fetching {year}...", flush=True)
    blob, source_url = fetch_letter_bytes(year)
    if not blob:
        return "not_found", {"status": "not_found"}
    is_pdf = year >= 2003 or source_url.endswith(".pdf")
    ext = ".pdf" if is_pdf else ".html"
    (PDF_CACHE / f"{year}{ext}").write_bytes(blob)
    text = pdf_to_text(blob) if is_pdf else html_to_text(blob)
    actor = None
    ingestion_path = "primary"
    if not letter_text_ok(text):
        text = ""
    if len(text) < 500:
        task = "web_page" if year < 2003 else "pdf_text"
        try:
            token = load_token()
            fallback_url = source_url
            if year < 2003:
                fallback_url = f"https://web.archive.org/web/20021201000000*/{source_url}"
            fb_text, actor, _, _ = run_chain_for_task(token, task, fallback_url)
            if fb_text and letter_text_ok(fb_text):
                text = fb_text
                ingestion_path = "fallback"
        except Exception as e:
            print(f"  Apify fallback failed: {e}", flush=True)
    if len(text) < 500 or not letter_text_ok(text):
        task = "web_page" if year < 2003 else "pdf_text"
        enqueue_failure(
            f"berkshire-letter-{year}",
            task,
            source_url,
            "no_text_extractor",
            title=f"Berkshire Hathaway Shareholder Letter {year}",
        )
        print(f"  !! no text for {year}", flush=True)
        return "no_text_extractor", {"status": "no_text_extractor", "bytes": len(blob)}
    path = write_letter_note(year, text, source_url)
    entry = {"status": "ingested", "chars": len(text), "path": str(path), "ingestion_path": ingestion_path}
    if actor:
        entry["apify_actor"] = actor
    print(f"  -> {len(text)} chars", flush=True)
    return "ingested", entry


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--years", default="", help="Comma-separated years to ingest (default: all missing)")
    parser.add_argument("--force", action="store_true", help="Re-fetch even if raw note exists")
    args = parser.parse_args()

    PDF_CACHE.mkdir(parents=True, exist_ok=True)
    if MANIFEST.exists():
        manifest = json.loads(MANIFEST.read_text())
    else:
        manifest = {"letters": {}}
    manifest["as_of"] = datetime.now(timezone.utc).isoformat()

    if args.years.strip():
        years = [int(y.strip()) for y in args.years.split(",") if y.strip()]
    else:
        years = YEARS

    ok = skip = fail = 0
    for year in years:
        out_path = RAW_DIR / f"berkshire-letter-{year}.md"
        if out_path.exists() and not args.force:
            manifest["letters"][str(year)] = manifest["letters"].get(str(year), {"status": "exists", "path": str(out_path)})
            skip += 1
            continue
        status, entry = ingest_year(year)
        manifest["letters"][str(year)] = entry
        if status == "ingested":
            ok += 1
        else:
            fail += 1

    manifest["stats"] = {"ingested": ok, "skipped_existing": skip, "failed": fail}
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, indent=2))
    print(json.dumps(manifest["stats"], indent=2))


if __name__ == "__main__":
    main()
