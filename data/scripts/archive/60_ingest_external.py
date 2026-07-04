#!/usr/bin/env python3
"""60_ingest_external.py — the reusable EXTERNAL-canon ingestion orchestrator.

Phase 1 of the External-Investor Canon Layer plan. ONE CLI that takes a source
through the full, safety-gated pipeline:

    capture/locate raw  ->  distill (Azure GPT-4.1)  ->  maker!=checker verify
      ->  write+tag atomics (+ raw provenance stub)  ->  snapshot LanceDB
      ->  reindex (26_build_lancedb_index.py)        ->  CANARY GATE (binding)
      ->  commit (git)  OR  auto-revert (restore snapshot + archive the batch)

Design goals (from the plan):
  * REUSABLE across future sources. A source is declared in
    data/manifests/external-sources.json with a `capture` method; the orchestrator
    routes on that. Phase 1 ships ONE working capture path — `captured`
    (distill-from-already-held content, zero scraping) — proven on the Tambade
    brothers. The scrape paths (pdf / defuddle / youtube) are stubbed with clear
    TODOs that point at the proven repo-native / JoVE-Apify tooling.
  * Munger/Buffett stay BINDING by construction. New atomics land in
    vault/perspectives/<author>/ (or vault/canon/<source>/), tagged
    source_layer + canon_weight, and are invisible to `--corpus binding`. The
    canary gate is the verifier-of-last-resort: if any binding canary's top hit is
    displaced by an external note, the whole batch auto-reverts.
  * maker != checker. The distiller (Azure, optimistic extraction) and the checker
    (a second Azure call with a skeptical prompt) are different passes; an atomic
    is admitted only if the checker accepts it. Rejects are logged, never written.

CLI:
    60_ingest_external.py --source <id> \
        --layer {perspectives,canon,substack-author} \
        [--author <slug>] [--role <analyst_role>] \
        [--max-per-source N] [--dry-run] [--no-commit]

`--source` is a key in external-sources.json. `--layer` selects the vault tree:
  perspectives | substack-author -> vault/perspectives/<author>/   (down-weight 0.7)
  canon                          -> vault/canon/<author>/           (down-weight 0.5)
(The frontmatter `source_layer` is taken from the manifest; --layer only routes
the on-disk tree + the canon_weight. substack-author lands in perspectives/.)

Read-mostly until the commit step: a --dry-run does capture+distill+verify and
prints what WOULD be written, touching neither the vault nor the index nor git.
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
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
VAULT = REPO_ROOT / "vault"
LANCEDB_PATH = VAULT / ".lancedb"
SIDECAR = LANCEDB_PATH / ".content_hashes.json"
PERSPECTIVES_ROOT = VAULT / "perspectives"
CANON_ROOT = VAULT / "canon"
ARCHIVE_ROOT = VAULT / "_archive" / "rejected-external"
MANIFEST = REPO_ROOT / "data/manifests/external-sources.json"
INGEST_LOG = REPO_ROOT / "data/manifests/external-ingest-log.json"
INDEXER = SCRIPT_DIR / "26_build_lancedb_index.py"

sys.path.insert(0, str(SCRIPT_DIR))

from azure_llm import (  # noqa: E402
    chat,
    distill_external_principle,
    VAULT_THEMES,
)

# Per-layer down-weight hint stamped onto the atomic (mirrors
# 32_consult_brain._LAYER_WEIGHTS). The model never decides this.
LAYER_CANON_WEIGHT = {
    "perspectives": 0.7,
    "substack-author": 0.7,
    "canon": 0.5,
}

# --- scoped-retrieval columns for canon METHOD atomics --------------------
# The single-index scope/route lever (31_vault_scoped) BOOSTS notes whose
# applies_to_model / applies_to_filter match the query's scope; an empty tag
# gets no boost, so a method-atomic with no scope tag ranks below the fetch
# window on a model-scoped consult (e.g. --model bank). We therefore stamp
# canon atomics with the scope columns derived deterministically from:
#   * analyst_role -> the business model(s) the method is FOR (banks valuation
#     are about lending/insurance businesses; the other roles are model-
#     agnostic methods, left untagged so they apply across all models).
#   * the atomic's canonical themes -> the subset that are also the 6 scoped
#     investing filters (so an intrinsic-value/owner-earnings method boosts on
#     an intrinsic-value-step consult).
# These columns are ADDITIVE retrieval hints; they never touch the binding
# corpus (canon paths are invisible to --corpus binding) and never change a
# canon atomic's down-weight. write_atomic already supports both columns.
_ROLE_TO_MODELS: dict[str, list[str]] = {
    "banks": ["bank", "insurance"],
    # ETF/REIT machinery (Phase 1): a valuation-role METHOD (Damodaran on REIT
    # NAV/FFO/cap-rate/distributable-DCF, country/equity-risk-premium for valuing
    # a trend) is FOR the new fund models, so it must boost on a model-scoped
    # consult (e.g. --model reit --step conviction). These slugs match the four
    # fund brain models added in Phase 2 of the ETF/REIT plan.
    "valuation": ["reit", "invit", "passive-etf", "commodity-etf"],
}
# canonical-theme slug -> scoped-filter slug (only where they map; the rest of
# the 11 themes have no scoped-filter twin and are simply not emitted as filters)
_THEME_TO_FILTER: dict[str, str] = {
    "circle-of-competence": "circle",
    "moats": "moat",
    "owner-earnings": "owner-earnings",
    "margin-of-safety": "margin-of-safety",
    # intrinsic-value has no 1:1 scoped-filter twin, but in this vault owner-
    # earnings is the cash-flow primitive every IV/DCF method operates on, and
    # the intrinsic-value STEP filters on owner-earnings + margin-of-safety.
    # Mapping it lets DCF method-atomics (themed intrinsic-value) surface on an
    # intrinsic-value-step consult, matching how binding IV atomics are filtered.
    "intrinsic-value": "owner-earnings",
}


def _scope_columns(themes: list[str], analyst_role: str | None
                   ) -> tuple[list[str], list[str]]:
    """Derive (applies_to_filter, applies_to_model) for a canon method-atomic.

    Pure, deterministic, vocabulary-constrained — the model never decides this.
    """
    filt = []
    for t in themes:
        f = _THEME_TO_FILTER.get(t)
        if f and f not in filt:
            filt.append(f)
    models = _ROLE_TO_MODELS.get(analyst_role or "", [])
    return filt, list(models)


# ---------------------------------------------------------------------------
# Lazy load of the digit-prefixed consult module (for the canary gate)
# ---------------------------------------------------------------------------

def _load(modname: str, filename: str):
    spec = importlib.util.spec_from_file_location(modname, SCRIPT_DIR / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# 15_distill_atomics_azure.write_atomic — reused verbatim for the external tree.
_dist = _load("distill_atomics_azure", "15_distill_atomics_azure.py")
write_atomic = _dist.write_atomic


# ---------------------------------------------------------------------------
# STAGE 1 — capture / locate raw content
# ---------------------------------------------------------------------------

def _tambade_lens_corpus(captured_json: Path) -> tuple[str, str]:
    """Turn a captured Tambade pick-summary JSON into a LENS corpus for distill.

    We deliberately feed the DISTILLER the reasoning signal, not a buy list:
      * each pick's `thesis_crux` (WHY the business compounds) + `key_risk`
        (what the author thinks the bear case gets wrong / the one risk he can't
        refute) — these encode the repeatable lens.
      * each `no_pick_posts.reason` — what the author REFUSES to turn into a buy
        call (macro/UX/framework essays) — equally lens-defining (discipline).

    Returns (corpus_text, author_display_name).
    """
    d = json.loads(captured_json.read_text())
    author = d.get("author") or captured_json.stem
    lines: list[str] = [
        f"# Reasoning lens of {author} (distilled from his single-stock theses)\n",
        "Below are the THESIS CRUX and KEY RISK framing the author wrote for each "
        "business he chose to study in depth, plus the reasons he declined to issue "
        "a buy call on other posts. Extract the REPEATABLE REASONING PATTERN — how "
        "he decides a business is a durable, mispriced franchise — NOT the specific "
        "tickers.\n",
        "## How he reasons about businesses he studies deeply\n",
    ]
    for s in d.get("stocks", []):
        crux = (s.get("thesis_crux") or "").strip()
        risk = (s.get("key_risk") or "").strip()
        sector = (s.get("sector") or "").strip()
        if not crux:
            continue
        lines.append(f"- [{sector}] thesis crux: {crux}")
        if risk:
            lines.append(f"  key risk / what the bear case misjudges: {risk}")
    lines.append("\n## What he refuses to turn into a stock pick (discipline)\n")
    for p in d.get("no_pick_posts", []):
        reason = (p.get("reason") or "").strip()
        if reason:
            lines.append(f"- {reason}")
    return "\n".join(lines), author


# capture-method dispatch. Only `captured` works in Phase 1; the rest are
# stubbed so a future source declaring them fails LOUD with a pointer, instead
# of silently producing nothing.
def capture_raw(src: dict) -> list[tuple[str, str, Path]]:
    """Return a list of (raw_text, source_title, captured_path) units to distill.

    Routes on src['capture']. For Tambades (`captured`) we build the lens corpus
    from the already-held extract JSON — ZERO scraping.
    """
    method = src.get("capture")
    if method == "captured":
        units: list[tuple[str, str, Path]] = []
        for rel in src.get("captured_inputs", []):
            p = REPO_ROOT / rel
            if not p.exists():
                raise FileNotFoundError(f"captured input not found: {p}")
            # Tambade extracts are pick-summary JSON -> build the lens corpus.
            if p.suffix == ".json" and "tambade" in p.stem.lower():
                text, author = _tambade_lens_corpus(p)
                units.append((text, f"{author} — reasoning lens", p))
            else:
                # Generic captured text/markdown (future already-held dossiers).
                units.append((p.read_text(errors="replace"), p.stem, p))
        return units

    if method == "pdf":
        return capture_pdf(src)

    if method == "web":
        return capture_web(src)

    # ---- stubbed scrape paths (Phase 1 routes these but they do not run) ----
    if method == "youtube":
        return capture_youtube(src)
    raise ValueError(f"unknown capture method {method!r} for source")


# ---- PDF capture (free text PDFs: Nomad IGY letters, Motilal Oswal WCS) ----
# Download a free PDF URL -> `pdftotext` (local, free) -> raw text for the
# distiller. Mirrors the YouTube path's structure: idempotent per-URL cache under
# data/apify_runs/_external_captures/<source>/<sha10>.{pdf,txt}, so a re-run reuses
# the extracted text and never re-downloads / re-extracts.
#
# These are TEXT PDFs, so NO Apify is needed. pdftotext (poppler) is the local,
# free extractor. The ONLY fallback (and only if pdftotext yields ~no text, i.e.
# a SCANNED/image PDF) is the parseforge/pdf-to-json-parser Apify actor — we do
# NOT wire it automatically; we STOP loud with a pointer so a human decides,
# because for the Phase-1 sources pdftotext is sufficient and we never want to
# silently spend Apify or write empty atomics.
#
# To add a future PDF source (e.g. Damodaran NYU materials), declare in the
# manifest: "capture": "pdf", "pdf_urls": ["https://.../file.pdf", ...],
# optionally "pdf_titles": {"https://.../file.pdf": "Human title"}, and an
# "author_slug". Then run:
#   60_ingest_external.py --source <id> --layer {perspectives|canon} [--role ...]

_MIN_PDF_TEXT_CHARS = 600  # below this we treat the PDF as scanned/unreadable


def _pdf_urls(src: dict) -> list[str]:
    """Ordered, de-duped list of PDF URLs declared for this source."""
    urls: list[str] = []
    for u in src.get("pdf_urls") or ([src["pdf_url"]] if src.get("pdf_url") else []):
        if u and u not in urls:
            urls.append(u)
    return urls


def _pdftotext(pdf_path: Path) -> str:
    """Local poppler extraction. -layout keeps tables/columns readable; on any
    failure return empty string (caller decides scanned-PDF fallback)."""
    try:
        r = subprocess.run(
            ["pdftotext", "-layout", "-q", str(pdf_path), "-"],
            capture_output=True, text=True, timeout=300)
    except FileNotFoundError as e:  # noqa: BLE001
        raise RuntimeError(
            "pdftotext (poppler) is not installed — `brew install poppler`. "
            "Required for the pdf capture path.") from e
    except Exception as e:  # noqa: BLE001
        print(f"   [pdf] pdftotext failed for {pdf_path.name}: {e}", file=sys.stderr)
        return ""
    return (r.stdout or "").strip()


def capture_pdf(src: dict) -> list[tuple[str, str, Path]]:
    """Download each manifest PDF URL, extract its text with pdftotext, cache both.

    Idempotent: the extracted .txt is cached per URL (sha10 of the URL); a re-run
    reads the cache and never re-downloads / re-extracts. Returns (raw_text, title,
    cache_txt_path) units for the distiller. If pdftotext yields almost no text
    (a scanned/image PDF), STOP loud pointing at the parseforge Apify fallback —
    we never write empty atomics or silently spend Apify.
    """
    import hashlib
    import urllib.request

    source_id = src.get("author_slug") or "external"
    cache_dir = _YT_CAPTURE_DIR / source_id
    cache_dir.mkdir(parents=True, exist_ok=True)

    urls = _pdf_urls(src)
    if not urls:
        raise ValueError("pdf capture: no pdf_urls/pdf_url in manifest for source")
    titles = src.get("pdf_titles") or {}

    units: list[tuple[str, str, Path]] = []
    scanned: list[str] = []
    for url in urls:
        sha = hashlib.sha1(url.encode()).hexdigest()[:10]
        txt_cache = cache_dir / f"{sha}.txt"
        pdf_cache = cache_dir / f"{sha}.pdf"
        title = titles.get(url, url.rsplit("/", 1)[-1])
        if txt_cache.exists():  # idempotent: reuse, never re-download/extract
            text = txt_cache.read_text(errors="replace")
            print(f"   [pdf] {title}: cached ({len(text)} chars)")
            if text.strip():
                units.append((text, title, txt_cache))
            continue
        # download (cache the raw bytes too, so re-extraction never re-downloads)
        if not pdf_cache.exists():
            try:
                req = urllib.request.Request(
                    url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=180) as resp:
                    blob = resp.read()
                pdf_cache.write_bytes(blob)
                print(f"   [pdf] {title}: downloaded {len(blob)} bytes")
            except Exception as e:  # noqa: BLE001
                raise RuntimeError(f"pdf download failed for {url}: {e}") from e
        text = _pdftotext(pdf_cache)
        if len(text) < _MIN_PDF_TEXT_CHARS:
            print(f"   [pdf] {title}: pdftotext yielded only {len(text)} chars "
                  "-> likely SCANNED/image PDF")
            scanned.append(url)
            continue
        txt_cache.write_text(text)
        print(f"   [pdf] {title}: pdftotext -> {len(text)} chars (cached)")
        units.append((text, title, txt_cache))

    if not units:
        raise RuntimeError(
            "pdf capture produced no usable text. "
            + (f"Scanned/image PDF(s): {scanned}. These need OCR — run the "
               "parseforge/pdf-to-json-parser Apify actor "
               "(data/config/apify-actor-registry.json) on them manually, cache "
               "the result as <sha10>.txt under "
               f"{cache_dir}, and re-run. " if scanned else "")
            + "STOP — do not write empty atomics.")
    if scanned:
        print(f"   [pdf] NOTE: {len(scanned)} PDF(s) were scanned and skipped: "
              f"{scanned} (OCR via parseforge Apify actor if needed).")
    print(f"   [pdf] usable units={len(units)} "
          f"({sum(len(u[0]) for u in units)} chars total)")
    return units


# ---- Web / HTML capture (free blog posts: 25iq, Fundoo Professor, etc.) ----
# Capture a public HTML URL -> clean markdown for the distiller.
#
# PRIMARY path: `defuddle parse <url> --md` (local, free, no API spend).
#   defuddle 0.18.1 can take a URL directly (fetches + parses in-process).
#   The result is article-only markdown — boilerplate stripped.
#
# FALLBACK path: when defuddle yields < _MIN_WEB_TEXT_CHARS (JS-heavy / gated
#   pages), run the `web_page` Apify chain (apify/rag-web-browser first, then
#   apify/website-content-crawler) via the proven run_chain_for_task() helper.
#   Cost: ~$0.001–$0.005 per page (cap via the budget guard in the manifest).
#
# Idempotent: cached under data/apify_runs/_external_captures/<author_slug>/
#   <sha10>.md  — defuddle result
#   <sha10>.txt — Apify result  (mutually exclusive per URL, first one wins)
#   <sha10>.meta.json — provenance (url, captured_via, char_count)
# A re-run reads the cache and never re-fetches / re-spends.
#
# To add a web source to the manifest:
#   "capture": "web",
#   "web_urls": ["https://25iq.com/2014/..."],          # list of essay URLs
#   "web_titles": {"https://...": "Human title"},        # optional
#   "author_slug": "25iq"
#
# STOP loud if a page is empty after both paths — never write empty atomics.

_MIN_WEB_TEXT_CHARS = 400  # below this we treat the page as blocked/empty


def _web_urls(src: dict) -> list[str]:
    """Ordered, de-duped list of web URLs declared for this source."""
    urls: list[str] = []
    for u in src.get("web_urls") or ([src["web_url"]] if src.get("web_url") else []):
        if u and u not in urls:
            urls.append(u)
    return urls


def _defuddle_url(url: str) -> str:
    """Run `defuddle parse <url> --md` and return the markdown text.

    Returns empty string on any failure (caller falls through to Apify)."""
    try:
        r = subprocess.run(
            ["defuddle", "parse", url, "--md"],
            capture_output=True, text=True, timeout=90)
        if r.returncode != 0:
            # defuddle exits non-zero for network errors, JS-only pages, etc.
            return ""
        return (r.stdout or "").strip()
    except FileNotFoundError:
        # defuddle not installed — fall through to Apify (don't abort)
        return ""
    except Exception as e:  # noqa: BLE001
        print(f"   [web] defuddle failed for {url}: {e}", file=sys.stderr)
        return ""


def capture_web(src: dict) -> list[tuple[str, str, Path]]:
    """Capture each manifest web URL to clean markdown; idempotent cache.

    Tries defuddle (local, free) first; falls back to the `web_page` Apify chain
    (apify/rag-web-browser) for JS-heavy / blocked pages.  Returns
    (raw_text, title, cache_path) units for the distiller.  Stops loud if a URL
    produces no usable text after both paths — never writes empty atomics.
    """
    import hashlib

    source_id = src.get("author_slug") or "external"
    cache_dir = _YT_CAPTURE_DIR / source_id
    cache_dir.mkdir(parents=True, exist_ok=True)

    urls = _web_urls(src)
    if not urls:
        raise ValueError("web capture: no web_urls/web_url declared in manifest for source")
    titles = src.get("web_titles") or {}

    # Load Apify token lazily (only needed when defuddle falls through)
    _apify_token: list[str] = []  # 1-element box so the closure can assign it

    def _get_token() -> str:
        if not _apify_token:
            import apify_common as ac  # noqa: E402
            _apify_token.append(ac.load_token())
        return _apify_token[0]

    units: list[tuple[str, str, Path]] = []
    empty: list[str] = []

    for url in urls:
        sha = __import__("hashlib").sha1(url.encode()).hexdigest()[:10]
        md_cache  = cache_dir / f"{sha}.md"
        txt_cache = cache_dir / f"{sha}.txt"
        meta_path = cache_dir / f"{sha}.meta.json"
        title = titles.get(url, url.rsplit("/", 1)[-1])

        # ---- idempotent: reuse whichever cache file already exists ----
        for cached in (md_cache, txt_cache):
            if cached.exists():
                text = cached.read_text(errors="replace")
                via = json.loads(meta_path.read_text()).get("captured_via", "?") \
                      if meta_path.exists() else "cache"
                print(f"   [web] {title}: cached ({len(text)} chars, via={via})")
                if text.strip():
                    units.append((text, title, cached))
                break
        else:
            # ---- primary: defuddle (free, local) ----
            text = _defuddle_url(url)
            captured_via = "defuddle"
            if len(text) < _MIN_WEB_TEXT_CHARS:
                if text:
                    print(f"   [web] {title}: defuddle yielded only {len(text)} chars "
                          "-> trying Apify web_page chain")
                else:
                    print(f"   [web] {title}: defuddle returned empty -> trying Apify")

                # ---- fallback: Apify rag-web-browser ----
                try:
                    token = _get_token()
                    import apify_common as ac  # noqa: E402
                    text_apify, actor, _run_id, _segs = ac.run_chain_for_task(
                        token, "web_page", url)
                    if text_apify and len(text_apify) >= _MIN_WEB_TEXT_CHARS:
                        text = text_apify
                        captured_via = f"apify:{actor}"
                        print(f"   [web] {title}: Apify {actor} -> {len(text)} chars")
                    else:
                        print(f"   [web] {title}: Apify also returned "
                              f"{len(text_apify or '')} chars -> treating as empty",
                              file=sys.stderr)
                except Exception as e:  # noqa: BLE001
                    print(f"   [web] {title}: Apify error: {e}", file=sys.stderr)

            else:
                print(f"   [web] {title}: defuddle -> {len(text)} chars")

            if len(text) < _MIN_WEB_TEXT_CHARS:
                empty.append(url)
                continue

            # ---- write cache ----
            dest = md_cache if captured_via == "defuddle" else txt_cache
            dest.write_text(text)
            meta_path.write_text(json.dumps({
                "url": url, "title": title,
                "captured_via": captured_via,
                "char_count": len(text),
            }, ensure_ascii=False))
            units.append((text, title, dest))

    if not units:
        raise RuntimeError(
            "web capture produced no usable text. "
            + (f"Empty/blocked page(s): {empty}. " if empty else "")
            + "Check that the URLs are publicly accessible. "
              "STOP — do not write empty atomics.")
    if empty:
        print(f"   [web] NOTE: {len(empty)} page(s) returned no usable text and "
              f"were skipped: {empty}")
    print(f"   [web] usable units={len(units)} "
          f"({sum(len(u[0]) for u in units)} chars total)")
    return units


# ---- YouTube / Apify capture (Li Lu Columbia lectures) ----
# Reuses the PROVEN repo-native Apify path in apify_common.run_chain_for_task
# (the validated `supreme_coder/youtube-transcript-scraper` actor via the
# `youtube_caption` chain in data/config/apify-actor-registry.json), exactly as
# the jove-youtube-feed-pipeline skill prescribes — but capturing ONLY the
# explicit Li Lu video IDs declared in the manifest (NEVER enumerating a channel;
# capped at <=4 videos -> ~$0.002, negligible on the FREE plan).
#
# Idempotent: each video's transcript is cached under
# data/apify_runs/_external_captures/<source>/<video_id>.json; a re-run reuses
# the cache and never re-spends. If a lecture is captionless (the actor returns
# no transcript for it), we FALL BACK to the manifest's free TRANSCRIPT (PDF via
# pdftotext, or HTML via defuddle) so the lecture content is captured either way.

_YT_CAPTURE_DIR = REPO_ROOT / "data/apify_runs/_external_captures"


def _yt_video_ids(src: dict) -> list[str]:
    ids: list[str] = list(src.get("youtube_video_ids") or [])
    for u in src.get("youtube_urls") or []:
        m = re.search(r"(?:v=|youtu\.be/)([A-Za-z0-9_-]{11})", u)
        if m:
            ids.append(m.group(1))
    # de-dupe preserving order, hard-cap at 4 (this is a tiny, named-ID capture)
    seen, out = set(), []
    for v in ids:
        if v and v not in seen:
            seen.add(v)
            out.append(v)
    return out[:4]


def _fetch_transcript_fallback(url: str) -> str:
    """Captionless lecture -> pull the free text transcript instead.

    PDF (e.g. brianlangis.wordpress.com Li Lu 2010 PDF) -> pdftotext; HTML ->
    defuddle. Returns plain text (empty string on any failure)."""
    import tempfile
    import urllib.request
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            ctype = resp.headers.get("Content-Type", "")
            blob = resp.read()
    except Exception as e:  # noqa: BLE001
        print(f"   [fallback] fetch failed for {url}: {e}", file=sys.stderr)
        return ""
    is_pdf = url.lower().endswith(".pdf") or "application/pdf" in ctype
    with tempfile.NamedTemporaryFile(
            suffix=".pdf" if is_pdf else ".html", delete=False) as tf:
        tf.write(blob)
        tmp = tf.name
    try:
        if is_pdf:
            r = subprocess.run(["pdftotext", "-q", tmp, "-"],
                               capture_output=True, text=True, timeout=120)
        else:
            r = subprocess.run(["defuddle", "parse", tmp, "--md"],
                               capture_output=True, text=True, timeout=120)
        return (r.stdout or "").strip()
    except Exception as e:  # noqa: BLE001
        print(f"   [fallback] extract failed for {url}: {e}", file=sys.stderr)
        return ""
    finally:
        try:
            Path(tmp).unlink()
        except OSError:
            pass


def capture_youtube(src: dict) -> list[tuple[str, str, Path]]:
    """Capture transcripts for the manifest's explicit Li Lu video IDs.

    Apify per video (cached/idempotent) -> if captionless, fall back to the free
    text transcript URL. Returns (raw_text, title, cache_path) units to distill.
    """
    sys.path.insert(0, str(SCRIPT_DIR))
    import apify_common as ac  # noqa: E402

    source_id = src.get("author_slug") or "external"
    cache_dir = _YT_CAPTURE_DIR / source_id
    cache_dir.mkdir(parents=True, exist_ok=True)

    vids = _yt_video_ids(src)
    if not vids:
        raise ValueError("youtube capture: no youtube_video_ids/urls in manifest")
    titles = src.get("youtube_titles") or {}
    fallback_url = src.get("transcript_fallback_url")

    token = ac.load_token()  # reads APIFY_TOKEN; exits loud if missing
    units: list[tuple[str, str, Path]] = []
    captioned, fellback = [], []
    for vid in vids:
        cache = cache_dir / f"{vid}.json"
        title = titles.get(vid, f"Li Lu — Columbia lecture ({vid})")
        if cache.exists():  # idempotent: reuse, never re-spend
            d = json.loads(cache.read_text())
            text = d.get("text", "")
            print(f"   [youtube] {vid}: cached ({len(text)} chars, "
                  f"source={d.get('captured_via')})")
            if text.strip():
                units.append((text, d.get("title", title), cache))
            continue
        url = f"https://www.youtube.com/watch?v={vid}"
        text, actor, run_id, _segs = ac.run_chain_for_task(
            token, "youtube_caption", url)
        if text and text.strip():
            captioned.append(vid)
            cache.write_text(json.dumps(
                {"video_id": vid, "title": title, "url": url,
                 "captured_via": f"apify:{actor}", "apify_run_id": run_id,
                 "text": text}, ensure_ascii=False))
            print(f"   [youtube] {vid}: Apify {actor} -> {len(text)} chars")
            units.append((text, title, cache))
        else:
            print(f"   [youtube] {vid}: CAPTIONLESS (actor returned no transcript)")
            fellback.append(vid)

    # If NOTHING captioned came back and we have a free-transcript fallback, use it
    # once (captures the lecture content either way, per the plan).
    if not units and fallback_url:
        print(f"   [youtube] falling back to free transcript: {fallback_url}")
        text = _fetch_transcript_fallback(fallback_url)
        if text.strip():
            cache = cache_dir / "transcript-fallback.json"
            cache.write_text(json.dumps(
                {"url": fallback_url, "captured_via": "transcript-fallback",
                 "title": "Li Lu — Columbia lecture (free transcript)",
                 "text": text}, ensure_ascii=False))
            units.append((text, "Li Lu — Columbia lecture (free transcript)",
                          cache))
    print(f"   [youtube] captioned={captioned} captionless={fellback} "
          f"units={len(units)}")
    if not units:
        raise RuntimeError(
            "youtube capture produced no transcript (all captionless and no "
            "working transcript_fallback_url) — STOP, do not write empty atomics.")
    return units


# ---------------------------------------------------------------------------
# STAGE 2 — distill (Azure GPT-4.1)  [maker]
# ---------------------------------------------------------------------------

_DISTILL_WORKERS = 8  # concurrent Azure distill calls (I/O-bound; ~6-8x on big channels)


def distill_units(units, *, source_layer: str, source_origin: str,
                  author_display: str, analyst_role: str | None,
                  max_per_source: int) -> list[dict]:
    """Run distill_external_principle over each captured unit (PARALLEL Azure calls);
    flatten + cap.

    Distill calls are independent and network-bound (Azure), so we fan them out over a
    small thread pool — a ~6-8x speedup on large channels (hundreds of transcripts) vs
    the old serial loop. `ex.map` preserves input order so the downstream cap stays
    deterministic; a unit whose distill errors is skipped (logged) rather than crashing
    the channel. The per-call 300s timeout + retry/backoff in azure_llm.chat still
    applies to each call, and the maker!=checker + canary gates downstream are unchanged.
    """
    from concurrent.futures import ThreadPoolExecutor
    # ask for a generous batch per unit; the checker + cap trim it down.
    per_unit = max(4, (max_per_source + len(units) - 1) // max(1, len(units)))
    per_unit = min(per_unit, 12)

    def _distill_one(unit) -> list[dict]:
        raw_text, title, _path = unit
        try:
            items = distill_external_principle(
                raw_text,
                source_layer=source_layer,
                source_origin=source_origin,
                author=author_display,
                source_title=title,
                analyst_role=analyst_role,
                max_principles=per_unit,
                context=str(_path),
            )
        except Exception as e:  # noqa: BLE001 — one bad unit must not kill the channel
            print(f"   [distill] WARN: unit '{str(title)[:50]}' failed "
                  f"({str(e)[:80]}); skipped")
            return []
        for it in items:
            it["_source_title"] = title
        return items

    out: list[dict] = []
    workers = min(_DISTILL_WORKERS, max(1, len(units)))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for items in ex.map(_distill_one, units):  # map preserves input order
            out.extend(items)
    return out


# ---------------------------------------------------------------------------
# STAGE 3 — maker != checker (skeptical second Azure pass)
# ---------------------------------------------------------------------------

_REJECT_REASONS = (
    "fabricated-or-overlong-quote",  # quote not groundable / > fair-use
    "no-real-theme",                 # maps to no canonical theme
    "bare-buy-call",                 # a recommendation, not a principle
    "not-a-principle",               # vacuous / not a reusable reasoning pattern
)


def check_atomics(candidates: list[dict], *, author_display: str,
                  source_origin: str) -> tuple[list[dict], list[dict]]:
    """Independent skeptical verification of each distilled atomic.

    A DIFFERENT Azure pass (maker != checker) judges each candidate and returns,
    for each, accept|reject + reason. We reject when the checker says so AND
    enforce hard structural gates ourselves (theme must be canonical; quote must
    be short and present in nothing we can't verify -> we conservatively drop any
    quote the checker flags). Returns (accepted, rejected_with_reason).
    """
    # Hard pre-filter: a candidate with zero canonical themes can't be admitted
    # regardless of what the checker says (structural gate (b)).
    pre_ok, rejected = [], []
    for c in candidates:
        themes = [t for t in (c.get("themes") or []) if t in VAULT_THEMES]
        c["themes"] = themes
        if not themes:
            c["_reject_reason"] = "no-real-theme"
            rejected.append(c)
        else:
            pre_ok.append(c)
    if not pre_ok:
        return [], rejected

    # Build a compact judgement payload for the skeptical pass.
    payload = [
        {
            "i": i,
            "claim": c.get("claim", ""),
            "quote": c.get("quote", ""),
            "themes": c.get("themes", []),
            "label": c.get("label", "PERSPECTIVE"),
        }
        for i, c in enumerate(pre_ok)
    ]
    sys_prompt = (
        "You are a SKEPTICAL fidelity checker admitting notes into a binding "
        "Munger/Buffett investment knowledge base. You did NOT write these. Your "
        "job is to REJECT anything that does not belong. Be strict. JSON only.")
    rules = (
        "Reject a candidate (verdict 'reject') if ANY of:\n"
        " (a) the 'quote' looks fabricated, or is longer than a short fair-use "
        "fragment (>~25 words / a whole paragraph) — over-quoting copyrighted "
        "text. (If the quote is the only problem, prefer reason "
        "'fabricated-or-overlong-quote'.)\n"
        " (b) it maps to no real investing theme (the themes list is empty or "
        "nonsensical) -> 'no-real-theme'.\n"
        " (c) it is a BARE BUY CALL — a recommendation to buy/own a specific "
        "ticker, a price target, or 'this is a multibagger' — rather than a "
        "REUSABLE REASONING PRINCIPLE that could be applied to any company -> "
        "'bare-buy-call'.\n"
        " (d) it is vacuous, circular, or not actually a reasoning pattern -> "
        "'not-a-principle'.\n"
        "Otherwise verdict 'accept'. A good accept is a transferable lens (e.g. "
        "'prefer toll-booth businesses whose revenue is indispensable across the "
        "value chain even when the underlying commodity price falls') — NOT 'buy "
        "IGI'.")
    prompt = (
        f"Author/source of these distilled PERSPECTIVE notes: {author_display} "
        f"({source_origin}).\n\n{rules}\n\nReturn a JSON array, one object per "
        "candidate, EXACTLY: "
        '{"i": <int>, "verdict": "accept"|"reject", "reason": "<one of '
        'fabricated-or-overlong-quote|no-real-theme|bare-buy-call|not-a-principle '
        'or empty if accept>", "drop_quote": true|false}. Set drop_quote=true if '
        "the claim is fine to keep but its quote is unsafe (we will keep the claim "
        "and strip the quote rather than lose the principle).\n\nCandidates:\n"
        + json.dumps(payload, ensure_ascii=False))
    raw = chat(
        [{"role": "system", "content": sys_prompt},
         {"role": "user", "content": prompt}],
        temperature=0.0, max_tokens=8000, context="external-checker")
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    # Robust parse: a large candidate set can overflow max_tokens and truncate the
    # JSON array mid-stream (or the LLM can emit one malformed object). Don't let
    # that crash the whole channel — salvage every complete flat verdict object;
    # any candidate whose object got cut off falls through to the conservative
    # reject path below (verdicts.get(i) is None -> rejected).
    try:
        _parsed = json.loads(raw)
    except json.JSONDecodeError:
        _parsed = []
        for _m in re.finditer(r"\{[^{}]*\}", raw):
            try:
                _parsed.append(json.loads(_m.group(0)))
            except json.JSONDecodeError:
                continue
        print(f"   [checker] WARN: response not valid JSON; salvaged "
              f"{len(_parsed)} verdict object(s) from {len(raw)} chars")
    verdicts = {v["i"]: v for v in _parsed if isinstance(v, dict) and "i" in v}

    accepted: list[dict] = []
    for i, c in enumerate(pre_ok):
        v = verdicts.get(i)
        if v is None:
            # checker said nothing about it -> conservative reject.
            c["_reject_reason"] = "not-a-principle"
            rejected.append(c)
            continue
        if v.get("verdict") == "reject":
            reason = v.get("reason") or "not-a-principle"
            if reason not in _REJECT_REASONS:
                reason = "not-a-principle"
            c["_reject_reason"] = reason
            rejected.append(c)
            continue
        # accept; optionally strip an unsafe quote rather than lose the principle.
        if v.get("drop_quote"):
            c["quote"] = ""
            c["_quote_dropped"] = True
        accepted.append(c)
    return accepted, rejected


# ---------------------------------------------------------------------------
# STAGE 4 — write + tag accepted atomics (+ raw provenance stub)
# ---------------------------------------------------------------------------

def _slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", s.lower()).strip("-")[:80]


def write_raw_provenance(author_dir: Path, author_slug: str,
                         author_display: str, source_origin: str,
                         captured_inputs: list[str], layer_label: str) -> Path:
    """A single provenance stub per author in <author>/raw/ — documents where the
    distilled lens came from (the already-held captures), kept short (no copyright
    body reproduced). note_type: raw so the indexer treats it as a source."""
    raw_dir = author_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    out = raw_dir / f"{author_slug}-source.md"
    today = datetime.now(timezone.utc).date().isoformat()
    inputs = "\n".join(f"  - \"{p}\"" for p in captured_inputs)
    body = f"""---
note_type: raw
source_type: article
title: "{author_display} — captured reasoning-lens source"
source_layer: {layer_label}
source_origin: {json.dumps(source_origin)}
captured_at: {today}
status: draft
---

# {author_display} — captured reasoning-lens source (provenance)

Distilled atomics in `../atomic/` are a PERSPECTIVE layer (NON-BINDING,
down-weighted) extracted from already-held captures — no scraping, fair-use only:

captured_inputs:
{inputs}

The lens (how this author reasons about durable, mispriced franchises) was
distilled with Azure GPT-4.1 via `data/scripts/60_ingest_external.py` and verified
by an independent skeptical checker pass before admission. Buy calls and
copyrighted article bodies are NOT reproduced here.
"""
    out.write_text(body)
    return out


def write_accepted(accepted: list[dict], *, author_dir: Path, author_slug: str,
                   author_display: str, source_layer: str, source_origin: str,
                   canon_weight: float, analyst_role: str | None,
                   raw_stub: Path) -> list[Path]:
    """Stamp each accepted atomic via 15_distill_atomics_azure.write_atomic into
    <author>/atomic/, carrying the Phase-0 external-layer frontmatter fields."""
    atomic_dir = author_dir / "atomic"
    written: list[Path] = []
    seen_slugs: set[str] = set()
    for c in accepted:
        slug = _slugify(c.get("slug") or c.get("claim", "")[:60])
        if not slug or not c.get("claim"):
            continue
        if slug in seen_slugs:
            slug = f"{slug}-{len(seen_slugs)}"
        seen_slugs.add(slug)
        # themes -> wikilink strings (the indexer/scope reads them as terms).
        bare_themes = c.get("themes", [])
        theme_links = [f"[[{t}]]" for t in bare_themes]
        spec = {
            "slug": slug,
            "kind": c.get("kind", "principle"),
            "themes": theme_links,
            "claim": c.get("claim"),
            "quote": c.get("quote", ""),
            "source_layer": source_layer,
            "source_origin": source_origin,
            "analyst_role": analyst_role,
            "canon_weight": canon_weight,
        }
        # Canon METHOD atomics get scoped-retrieval columns so a model/step-
        # scoped consult (e.g. --model bank --step intrinsic-value) actually
        # surfaces them. Perspective lenses are intentionally broad -> untagged.
        if source_layer == "academic-canon":
            filt, models = _scope_columns(bare_themes, analyst_role)
            if filt:
                spec["applies_to_filter"] = filt
            if models:
                spec["applies_to_model"] = models
        # write_atomic targets atomic_dir; source_note back-points at the raw stub.
        p = write_atomic(author_slug, spec, raw_stub, atomic_dir=atomic_dir)
        written.append(p)
    return written


# ---------------------------------------------------------------------------
# STAGE 5 — snapshot -> reindex -> canary gate -> commit / revert
# ---------------------------------------------------------------------------

CANARY: list[tuple[str, str, str]] = [
    # (company, model, step) — each SHOULD return a binding Munger/Buffett (or
    # _synthesis) note as its top hit. If an external note displaces any of these,
    # the batch is reverted. Spread across models + steps for broad coverage.
    ("a wonderful business", "consumer-brand", "conviction"),
    ("a bank", "bank", "conviction"),
    ("any business", "general", "circle"),
    ("a compounder", "general", "intrinsic-value"),
    ("a cyclical", "commodity-cyclical", "margin-of-safety"),
    ("a platform", "platform", "verdict"),
    ("a capital-goods maker", "capital-goods", "inversion"),
    ("a new idea", "general", "opportunity-cost"),
    ("a wonderful business", "consumer-brand", "margin-of-safety"),
    ("a regulated utility", "utility-psu", "conviction"),
]

_BINDING_RE = re.compile(r"^vault/(mentors/[^/]+/(atomic|raw)/|_synthesis/)")


def snapshot_index(tag: str) -> Path:
    """Copy the LanceDB dir + sidecar to a sibling snapshot before reindex."""
    snap = LANCEDB_PATH.parent / f".lancedb.snapshot-{tag}"
    if snap.exists():
        shutil.rmtree(snap)
    shutil.copytree(LANCEDB_PATH, snap)
    return snap


def restore_index(snap: Path) -> None:
    if LANCEDB_PATH.exists():
        shutil.rmtree(LANCEDB_PATH)
    shutil.copytree(snap, LANCEDB_PATH)


def reindex() -> None:
    print("[reindex] running 26_build_lancedb_index.py ...", flush=True)
    r = subprocess.run(
        [sys.executable, str(INDEXER), "--vault", str(VAULT),
         "--db", str(LANCEDB_PATH), "--sidecar", str(SIDECAR)],
        cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=900)
    sys.stdout.write(r.stdout)
    if r.returncode != 0:
        sys.stderr.write(r.stderr)
        raise RuntimeError(f"reindex failed rc={r.returncode}")


def run_canary() -> tuple[bool, list[dict]]:
    """Re-load a FRESH consult module (so it reads the just-rebuilt index) and run
    the binding canary. Returns (passed, per_canary_rows). A canary FAILS if its
    top-1 binding hit is a non-binding (perspectives/canon) path."""
    cb = _load("consult_brain_canary", "32_consult_brain.py")
    rows: list[dict] = []
    passed = True
    for company, model, step in CANARY:
        r = cb.consult_brain(company, model, step, k=1, corpus="binding")
        top = r["principles"][0]["path"] if r["principles"] else None
        ok = bool(top) and bool(_BINDING_RE.match(top))
        if not ok:
            passed = False
        rows.append({"company": company, "model": model, "step": step,
                     "top": top, "binding": ok})
    return passed, rows


def prove_blended() -> dict:
    """Confirm --corpus blended now RETURNS Tambade atomics AND a binding note
    still ranks first on a relevant durable-franchise query."""
    cb = _load("consult_brain_blended", "32_consult_brain.py")
    r = cb.consult_brain(
        "a durable Indian franchise worth holding forever",
        "general", "conviction", k=8, corpus="blended")
    paths = [p["path"] for p in r["principles"]]
    persp = [p for p in paths if p.startswith("vault/perspectives/")]
    top_binding = bool(paths) and bool(_BINDING_RE.match(paths[0]))
    return {"top_is_binding": top_binding, "n_perspectives": len(persp),
            "perspectives_paths": persp, "top_path": paths[0] if paths else None,
            "all_paths": paths}


def git_commit(written: list[Path], raw_stub: Path, source_id: str,
               n_accept: int, n_reject: int) -> str:
    """Commit the new vault notes + index + sidecar + ingest log.

    The ingest log must already be written (run() writes it before calling this)
    so its path exists when we add it. We add explicit paths (NOT `git add -A`),
    since combining -A with explicit pathspecs makes git treat them as a filter
    and error on any not-yet-existing path. The orchestrator + manifest scripts
    are added too so the very first run self-registers the tooling. Missing paths
    (e.g. empty canon/) are skipped instead of failing the whole commit.
    """
    # NOTE: vault/.lancedb is a gitignored local BUILD ARTIFACT (regenerated by
    # 26_build_lancedb_index.py); it is never committed. We only commit the vault
    # .md notes (the source of truth) + the ingest log + manifest + this script.
    add = [str(p.relative_to(REPO_ROOT)) for p in written]
    add.append(str(raw_stub.relative_to(REPO_ROOT)))
    add += [
        "vault/perspectives", "vault/canon",
        str(INGEST_LOG.relative_to(REPO_ROOT)),
        str(MANIFEST.relative_to(REPO_ROOT)),
        str(Path(__file__).relative_to(REPO_ROOT)),
    ]
    add = [p for p in add if (REPO_ROOT / p).exists()]
    subprocess.run(["git", "add"] + add, cwd=str(REPO_ROOT), check=True)
    msg = (f"feat(canon): ingest external source '{source_id}' "
           f"({n_accept} atomics, {n_reject} rejected by checker)\n\n"
           "Phase 1 of the external-investor canon layer. Distilled the author's "
           "reasoning LENS (not buy calls) into vault/perspectives/ as NON-BINDING, "
           "down-weighted (0.7) PERSPECTIVE atomics. maker!=checker verified; "
           "binding canary gate passed (Munger/Buffett unaffected).\n\n"
           "Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>")
    subprocess.run(["git", "commit", "-m", msg], cwd=str(REPO_ROOT), check=True)
    out = subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                         cwd=str(REPO_ROOT), capture_output=True, text=True)
    return out.stdout.strip()


def archive_rejected_batch(written: list[Path], raw_stub: Path, tag: str) -> Path:
    """On canary failure: move the just-written notes out of the live tree into
    vault/_archive/rejected-external/<batch>/ (out of the graph + index)."""
    dest = ARCHIVE_ROOT / tag
    dest.mkdir(parents=True, exist_ok=True)
    for p in list(written) + [raw_stub]:
        if p.exists():
            shutil.move(str(p), str(dest / p.name))
    return dest


# ---------------------------------------------------------------------------
# Orchestration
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


def run(source_id: str, layer: str, author: str | None, role: str | None,
        max_per_source: int, dry_run: bool, no_commit: bool) -> int:
    manifest = json.loads(MANIFEST.read_text())
    sources = manifest.get("sources", {})
    if source_id not in sources:
        print(f"unknown source {source_id!r}; choose from {sorted(sources)}",
              file=sys.stderr)
        return 2
    src = sources[source_id]
    author_slug = author or src.get("author_slug") or source_id
    author_display = src.get("display_name", author_slug)
    source_layer = src.get("source_layer_frontmatter") or (
        "substack-author" if layer in ("perspectives", "substack-author")
        and src.get("layer") == "substack-author" else
        {"perspectives": "external-investor", "substack-author": "substack-author",
         "canon": "academic-canon"}[layer])
    # honor the manifest's declared frontmatter layer when present
    source_layer = src.get("layer") if src.get("layer") in (
        "external-investor", "academic-canon", "substack-author") else source_layer
    source_origin = src.get("source_origin", source_id)
    analyst_role = role or src.get("analyst_role")
    canon_weight = src.get("canon_weight", LAYER_CANON_WEIGHT.get(layer, 0.7))
    root = CANON_ROOT if layer == "canon" else PERSPECTIVES_ROOT
    author_dir = root / author_slug
    tag = f"{source_id}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}"

    print(f"=== ingest source={source_id} layer={layer} "
          f"source_layer={source_layer} author={author_slug} "
          f"role={analyst_role} canon_weight={canon_weight} dry_run={dry_run} ===")

    # STAGE 1 — capture
    units = capture_raw(src)
    print(f"[capture] {len(units)} unit(s) located "
          f"({sum(len(u[0]) for u in units)} chars total)")

    # STAGE 2 — distill (maker)
    candidates = distill_units(
        units, source_layer=source_layer, source_origin=source_origin,
        author_display=author_display, analyst_role=analyst_role,
        max_per_source=max_per_source)
    print(f"[distill] {len(candidates)} candidate atomics from Azure")

    # STAGE 3 — maker != checker
    accepted, rejected = check_atomics(
        candidates, author_display=author_display, source_origin=source_origin)
    if len(accepted) > max_per_source:
        # keep the cap; the surplus is logged as capped, not rejected.
        capped = accepted[max_per_source:]
        for c in capped:
            c["_reject_reason"] = "over-cap"
        rejected.extend(capped)
        accepted = accepted[:max_per_source]
    print(f"[checker] accepted={len(accepted)} rejected={len(rejected)}")
    for c in rejected:
        print(f"   REJECT [{c.get('_reject_reason')}]: "
              f"{(c.get('claim') or '')[:90]}")

    if dry_run:
        print("\n[dry-run] would WRITE these atomics (no vault/index/git writes):")
        for c in accepted:
            print(f"  + ({c.get('kind')}) themes={c.get('themes')}")
            print(f"    {c.get('claim')}")
            if c.get("quote"):
                print(f"    quote: {c.get('quote')!r}")
        return 0

    if not accepted:
        print("[abort] checker accepted 0 atomics — nothing to write.")
        return 1

    # STAGE 4 — write + tag
    raw_stub = write_raw_provenance(
        author_dir, author_slug, author_display, source_origin,
        src.get("captured_inputs", []), source_layer)
    written = write_accepted(
        accepted, author_dir=author_dir, author_slug=author_slug,
        author_display=author_display, source_layer=source_layer,
        source_origin=source_origin, canon_weight=canon_weight,
        analyst_role=analyst_role, raw_stub=raw_stub)
    print(f"[write] {len(written)} atomics -> {author_dir / 'atomic'}")

    # STAGE 5a — snapshot + reindex
    snap = snapshot_index(tag)
    print(f"[snapshot] {snap}")
    reindex()

    # STAGE 5b — canary gate
    passed, rows = run_canary()
    print("\n[canary] binding gate (top-1 must stay binding):")
    for r in rows:
        flag = "OK " if r["binding"] else "FAIL"
        print(f"  {flag} {r['model']:18s} {r['step']:16s} -> {r['top']}")

    base = {"source_id": source_id, "tag": tag,
            "n_accepted": len(accepted), "n_rejected": len(rejected),
            "rejected": [{"reason": c.get("_reject_reason"),
                          "claim": (c.get("claim") or "")[:140]} for c in rejected],
            "written": [str(p.relative_to(REPO_ROOT)) for p in written],
            "canary": rows, "at": datetime.now(timezone.utc).isoformat()}

    if not passed:
        print("\n[REVERT] a binding canary was displaced -> auto-reverting.")
        restore_index(snap)
        reindex()  # rebuild from the restored vault state (after archiving)
        dest = archive_rejected_batch(written, raw_stub, tag)
        # rebuild once more now that the notes are archived out of the tree
        reindex()
        shutil.rmtree(snap, ignore_errors=True)
        base["result"] = "reverted"
        base["archived_to"] = str(dest.relative_to(REPO_ROOT))
        log_ingest(base)
        print(f"[REVERT] archived batch -> {dest}; index restored. FAILURE.")
        return 3

    # STAGE 5c — blended proof
    blended = prove_blended()
    base["blended_proof"] = blended
    print(f"\n[blended] top_is_binding={blended['top_is_binding']} "
          f"n_perspectives_returned={blended['n_perspectives']}")

    # STAGE 5d — commit
    shutil.rmtree(snap, ignore_errors=True)
    if no_commit:
        base["result"] = "written-no-commit"
        log_ingest(base)
        print("\n[done] atomics written + indexed; --no-commit set (no git commit).")
        return 0
    # write the ingest log FIRST so its path exists when git_commit adds it.
    base["result"] = "committed"
    log_ingest(base)
    sha = git_commit(written, raw_stub, source_id, len(accepted), len(rejected))
    base["commit"] = sha
    log_ingest(base)  # re-write with the commit sha now known
    print(f"\n[done] committed {sha}: {len(accepted)} atomics, canary green.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True,
                    help="source id (key in data/manifests/external-sources.json)")
    ap.add_argument("--layer", required=True,
                    choices=["perspectives", "canon", "substack-author"])
    ap.add_argument("--author", default=None,
                    help="author slug override (default: manifest author_slug)")
    ap.add_argument("--role", default=None,
                    help="analyst_role override (canon layer)")
    ap.add_argument("--max-per-source", type=int, default=14,
                    help="cap on accepted atomics for this source (quality > volume)")
    ap.add_argument("--dry-run", action="store_true",
                    help="capture+distill+check only; print, do not write/index/commit")
    ap.add_argument("--no-commit", action="store_true",
                    help="write + index + canary-gate but do NOT git commit")
    args = ap.parse_args()
    return run(args.source, args.layer, args.author, args.role,
               args.max_per_source, args.dry_run, args.no_commit)


if __name__ == "__main__":
    raise SystemExit(main())
