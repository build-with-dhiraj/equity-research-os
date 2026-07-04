#!/usr/bin/env python3
"""Ingest Buffett Partnership letters (1957-1969) via csinvesting.org + Apify fallback."""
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
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(SCRIPT_DIR))

from apify_common import enqueue_failure, load_token, run_chain_for_task  # noqa: E402
from azure_llm import split_partnership_letters  # noqa: E402

MANIFEST = REPO_ROOT / "data/manifests/partnership-letters.json"
RAW_DIR = REPO_ROOT / "vault/mentors/warren-buffett/raw"
OUT_MANIFEST = REPO_ROOT / "data/manifests/partnership-letters-ingested.json"
COMPLETE_PDF_URLS = [
    "https://www.ivey.uwo.ca/media/2975913/buffett-partnership-letters.pdf",
    "https://www.safalniveshak.com/wp-content/uploads/2013/12/Warren-Buffett-Berkshire-Letters-1957-2012.pdf",
    "https://csinvesting.org/wp-content/uploads/2015/03/Buffett-Partnership-Letters-1957-1970-Complete.pdf",
    "https://web.archive.org/web/20181226000000/https://csinvesting.org/wp-content/uploads/2015/03/Buffett-Partnership-Letters-1957-1970-Complete.pdf",
]


def letter_url(year: int, slug: str) -> str:
    return f"https://csinvesting.org/{year}/01/01/{slug}/"


def fetch_url(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "invest-vault/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        html = resp.read().decode("utf-8", errors="replace")
    html = re.sub(r"<script[\s\S]*?</script>", " ", html, flags=re.I)
    html = re.sub(r"<style[\s\S]*?</style>", " ", html, flags=re.I)
    html = re.sub(r"<[^>]+>", "\n", html)
    html = re.sub(r"\n{3,}", "\n\n", html)
    lines = [ln.strip() for ln in html.splitlines() if ln.strip()]
    return "\n\n".join(lines)


def discover_from_index(index_url: str) -> dict[int, str]:
    """Parse index page for letter links."""
    text = fetch_url(index_url)
    found: dict[int, str] = {}
    for m in re.finditer(r"https?://csinvesting\.org[^\s\"']+", text):
        url = m.group(0).rstrip(").,]")
        ym = re.search(r"/(19\d{2})/", url)
        if ym:
            found[int(ym.group(1))] = url
    return found


def write_letter(year: int, url: str, text: str, *, actor: str | None, ingestion_path: str) -> Path:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    out = RAW_DIR / f"buffett-partnership-letter-{year}.md"
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if len(p.strip()) > 30]
    body = ["## Letter body", ""]
    for i, p in enumerate(paras[:300], 1):
        body.append(p + f" ^p-{i}")
        body.append("")
    h = hashlib.sha256(text.encode()).hexdigest()[:16]
    fm = f"""---
note_type: raw
mentor: warren-buffett
source_type: letter
title: "Buffett Partnership Letter {year}"
source_url: "{url}"
published: {year}-01-31
captured_at: {datetime.now(timezone.utc).date().isoformat()}
status: draft
content_hash: "{h}"
apify_actor: "{actor or ''}"
ingestion_path: {ingestion_path}
also_seen_in: []
---

# Buffett Partnership Letter {year}

Source: {url}

"""
    out.write_text(fm + "\n".join(body))
    return out


def fetch_pdf_text(token: str) -> tuple[str, str | None]:
    import shutil
    import subprocess
    import tempfile

    pdf_bytes = None
    used_url = COMPLETE_PDF_URLS[0]
    for url in COMPLETE_PDF_URLS:
        req = urllib.request.Request(url, headers={"User-Agent": "invest-vault/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                pdf_bytes = resp.read()
                used_url = url
                break
        except Exception:
            continue
    if not pdf_bytes:
        for url in COMPLETE_PDF_URLS:
            text, actor, _, _ = run_chain_for_task(token, "pdf_text", url)
            if text and len(text) > 5000:
                return text, actor
        text, actor, _, _ = run_chain_for_task(token, "web_page", COMPLETE_PDF_URLS[0])
        return text or "", actor

    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(pdf_bytes)
            pdf_path = tmp.name
        txt_path = pdf_path + ".txt"
        try:
            subprocess.run([pdftotext, "-layout", pdf_path, txt_path], check=True, capture_output=True)
            return Path(txt_path).read_text(errors="replace"), None
        except Exception:
            pass
    text, actor, _, _ = run_chain_for_task(token, "pdf_text", used_url)
    return text or "", actor


YEAR_END_FALLBACKS: dict[int, str] = {
    1961: "July 6, 1962",
}


def split_pdf_by_year(full_text: str) -> dict[int, str]:
    chunks: dict[int, str] = {}
    for year in range(1957, 1970):
        markers = [f"{year} Letter", f"Letter {year}"]
        start = -1
        for m in markers:
            start = full_text.find(m)
            if start >= 0:
                break
        if start < 0:
            continue
        end = len(full_text)
        for y2 in range(year + 1, 1971):
            pos = full_text.find(f"{y2} Letter", start + 10)
            if pos > start:
                end = min(end, pos)
        if year in YEAR_END_FALLBACKS:
            pos = full_text.find(YEAR_END_FALLBACKS[year], start + 10)
            if pos > start:
                end = min(end, pos)
        chunks[year] = full_text[start:end].strip()
    return chunks


def main() -> None:
    data = json.loads(MANIFEST.read_text())
    token = load_token()
    index_url = data["index_url"]

    url_map: dict[int, str] = {}
    try:
        url_map = discover_from_index(index_url)
        print(f"Discovered {len(url_map)} links from index", flush=True)
    except Exception as e:
        print(f"Index discovery failed: {e}", flush=True)

    index_crawl_text = ""
    index_actor = None
    pdf_by_year: dict[int, str] = {}
    missing_years = [
        e["year"] for e in data["years"]
        if not (RAW_DIR / f"buffett-partnership-letter-{e['year']}.md").exists()
    ]
    if missing_years:
        print("Fetching complete partnership PDF...", flush=True)
        pdf_text, pdf_actor = fetch_pdf_text(token)
        if len(pdf_text) > 5000:
            pdf_by_year = split_pdf_by_year(pdf_text)
            if len(pdf_by_year) < 5:
                try:
                    pdf_by_year = split_partnership_letters(pdf_text)
                    index_actor = (pdf_actor or "pdftotext") + "+azure-gpt-4.1"
                    print(f"  Azure split into {len(pdf_by_year)} year chunks", flush=True)
                except Exception as e:
                    print(f"  Azure split failed: {e}", flush=True)
            else:
                index_actor = pdf_actor
            print(f"  PDF split into {len(pdf_by_year)} year chunks", flush=True)
        elif len(url_map) < len(missing_years) // 2:
            print("Running Apify index crawl (once)...", flush=True)
            index_crawl_text, index_actor, _, _ = run_chain_for_task(token, "partnership_letters", index_url)

    results = {"as_of": datetime.now(timezone.utc).isoformat(), "letters": {}}
    ok = skip = fail = 0

    for entry in data["years"]:
        year = entry["year"]
        slug = entry["slug"]
        out = RAW_DIR / f"buffett-partnership-letter-{year}.md"
        if out.exists():
            results["letters"][str(year)] = {"status": "exists"}
            skip += 1
            continue

        url = url_map.get(year) or letter_url(year, slug)
        print(f"Fetching partnership {year}...", flush=True)
        text = pdf_by_year.get(year, "")
        actor = index_actor
        path = "fallback" if text else "primary"
        if not text:
            try:
                text = fetch_url(url)
            except Exception:
                pass
        if len(text) < 800 and index_crawl_text and str(year) in index_crawl_text:
            idx = index_crawl_text.find(str(year))
            text = index_crawl_text[idx : idx + 15000]
            actor = index_actor
            path = "fallback"
        if len(text) < 800:
            text2, actor2, _, _ = run_chain_for_task(token, "partnership_letters", url)
            if text2 and len(text2) > len(text):
                text = text2
                actor = actor2
                path = "fallback"
        if len(text) < 800:
            enqueue_failure(f"partnership-{year}", "partnership_letters", url, "fetch_fail", title=f"Partnership {year}")
            results["letters"][str(year)] = {"status": "failed", "url": url}
            fail += 1
            continue
        p = write_letter(year, url, text, actor=actor, ingestion_path=path)
        results["letters"][str(year)] = {"status": "ingested", "chars": len(text), "path": str(p)}
        ok += 1
        print(f"  -> {len(text)} chars", flush=True)

    results["stats"] = {"ingested": ok, "skipped": skip, "failed": fail}
    OUT_MANIFEST.write_text(json.dumps(results, indent=2))
    print(json.dumps(results["stats"], indent=2))


if __name__ == "__main__":
    main()
