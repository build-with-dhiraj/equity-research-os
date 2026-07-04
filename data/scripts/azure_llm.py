#!/usr/bin/env python3
"""Azure OpenAI chat helper for vault ingestion LLM tasks."""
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
import urllib.error
import urllib.request
from pathlib import Path

LOCAL_SECRETS = Path(str(REPO_ROOT / ".secrets" / "azure-openai.env"))
PROJECT_ENV = REPO_ROOT / ".env"


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        os.environ.setdefault(k.strip(), v.strip())


def ensure_azure_env() -> None:
    _load_env_file(LOCAL_SECRETS)
    _load_env_file(PROJECT_ENV)


def azure_config() -> tuple[str, str, str, str]:
    ensure_azure_env()
    endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT", "").rstrip("/")
    api_key = os.environ.get("AZURE_OPENAI_API_KEY", "").strip()
    api_version = os.environ.get("AZURE_OPENAI_API_VERSION", "2024-10-21").strip()
    deployment = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "gpt-4.1").strip()
    if not all([endpoint, api_key, deployment]):
        raise RuntimeError(
            "Azure OpenAI not configured. Set AZURE_OPENAI_* in "
            f"{REPO_ROOT}/.secrets/azure-openai.env (see "
            "tools/sheets-bridge/RESTORE-CREDENTIALS.md) or project .env"
        )
    return endpoint, api_key, api_version, deployment


def chat(
    messages: list[dict],
    *,
    temperature: float = 0.2,
    max_tokens: int = 8000,
    timeout: int = 300,
    context: str = "",
) -> str:
    """Call Azure OpenAI with 3-attempt exponential-backoff retry.

    ``context`` is an optional free-form string (e.g. source file path) that is
    appended to any error message so callers can tell which file caused the failure.
    """
    import time

    endpoint, api_key, api_version, deployment = azure_config()
    url = f"{endpoint}/openai/deployments/{deployment}/chat/completions?api-version={api_version}"
    body = {
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    req_data = json.dumps(body).encode()
    ctx_suffix = f" [context: {context}]" if context else ""

    last_exc: Exception | None = None
    for attempt in range(1, 4):  # attempts 1, 2, 3
        req = urllib.request.Request(
            url,
            data=req_data,
            headers={"api-key": api_key, "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode())
            choices = data.get("choices") or []
            if not choices:
                raise RuntimeError(f"Azure OpenAI empty response: {data}{ctx_suffix}")
            return (choices[0].get("message") or {}).get("content") or ""
        except urllib.error.HTTPError as e:
            err = e.read().decode()[:800]
            last_exc = RuntimeError(f"Azure OpenAI HTTP {e.code}: {err}{ctx_suffix}")
            # 4xx errors are client errors — retrying won't help, EXCEPT 429
            # (rate-limit / Too Many Requests), which is transient and should
            # back off and retry like a 5xx/timeout.
            if e.code < 500 and e.code != 429:
                raise last_exc from e
        except Exception as e:  # noqa: BLE001
            last_exc = RuntimeError(f"Azure OpenAI attempt {attempt} failed: {e}{ctx_suffix}")
        if attempt < 3:
            backoff = 2 ** attempt  # 2s, 4s
            print(f"azure_llm: retry {attempt}/3 after {backoff}s ({last_exc})", flush=True)
            time.sleep(backoff)
    raise last_exc  # type: ignore[misc]


def chat_stream(
    messages: list[dict],
    *,
    temperature: float = 0.2,
    max_tokens: int = 8000,
    timeout: int = 300,
):
    """Streaming twin of chat(): POST with "stream": true and yield text deltas
    as they arrive over Azure's SSE response.

    ADDITIVE — does NOT alter chat(). Yields str chunks (the incremental
    `choices[0].delta.content`); the caller concatenates them. Parses SSE lines
    of the form `data: {json}`, ignores keep-alive blanks and the terminal
    `data: [DONE]` sentinel. Any well-formed-but-empty delta (e.g. the initial
    role-only delta, or the final finish_reason delta) is skipped.
    """
    endpoint, api_key, api_version, deployment = azure_config()
    url = f"{endpoint}/openai/deployments/{deployment}/chat/completions?api-version={api_version}"
    body = {
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": True,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"api-key": api_key, "Content-Type": "application/json",
                 "Accept": "text/event-stream"},
        method="POST",
    )
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        err = e.read().decode()[:800]
        raise RuntimeError(f"Azure OpenAI HTTP {e.code}: {err}") from e
    try:
        for raw in resp:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line or not line.startswith("data:"):
                continue
            payload = line[len("data:"):].strip()
            if payload == "[DONE]":
                break
            try:
                obj = json.loads(payload)
            except json.JSONDecodeError:
                continue
            choices = obj.get("choices") or []
            if not choices:
                continue
            delta = (choices[0].get("delta") or {}).get("content")
            if delta:
                yield delta
    finally:
        resp.close()


def extract_transcript_from_markdown(raw_md: str, *, title: str, year: int | None = None) -> str:
    """Pull shareholder-meeting Q&A transcript from noisy crawled markdown."""
    year_hint = f" for the {year} Berkshire Hathaway annual meeting" if year else ""
    prompt = f"""You are extracting a clean verbatim-style transcript{year_hint} from noisy web-scrape markdown.

Title: {title}

Return ONLY the transcript body:
- Keep Buffett and Munger (and questioners) dialogue
- Remove navigation, ads, sign-in links, related articles, cookie banners
- Use paragraph breaks between speaker turns or Q&A blocks
- Do not summarize; preserve substantive quotes and answers
- If no real meeting transcript is present, return exactly: NO_TRANSCRIPT_FOUND

Noisy input:
---
{raw_md[:120000]}
"""
    out = chat([
        {"role": "system", "content": "You extract investment meeting transcripts faithfully."},
        {"role": "user", "content": prompt},
    ])
    if "NO_TRANSCRIPT_FOUND" in out:
        return ""
    return out.strip()


def split_partnership_letters(full_text: str) -> dict[int, str]:
    """Split a combined partnership-letter PDF dump into per-year letters."""
    prompt = f"""Split this Buffett Partnership letter archive into individual letters by year (1957-1969).

Return valid JSON only: an object mapping year strings to letter body text.
Example: {{"1957": "letter text...", "1958": "..."}}
Include only years you can clearly identify. Skip preamble/index pages.

Full text (truncated if needed):
---
{full_text[:100000]}
"""
    raw = chat([
        {"role": "system", "content": "You structure historical financial documents. Output JSON only."},
        {"role": "user", "content": prompt},
    ], max_tokens=16000)
    # Strip markdown fences if present
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1]
        raw = raw.rsplit("```", 1)[0]
    data = json.loads(raw.strip())
    return {int(k): str(v).strip() for k, v in data.items() if str(v).strip()}


def distill_atomic_from_raw(raw_text: str, *, mentor: str, source_title: str, max_principles: int = 3,
                            context: str = "") -> list[dict]:
    """Extract atomic investment principles from a raw source excerpt."""
    prompt = f"""From this primary source excerpt by {mentor}, extract up to {max_principles} atomic investment principles.

Source: {source_title}

Return JSON array only. Each item:
{{"slug": "kebab-case-id", "kind": "principle|heuristic|mental-model", "themes": ["theme-from-vault"], "claim": "one precise sentence", "quote": "short verbatim quote if available"}}

Use themes from: circle-of-competence, margin-of-safety, moats, mental-models, inversion, temperament-and-patience, owner-earnings, intrinsic-value, quality-vs-price, lollapalooza-effects, capital-allocation.

Excerpt:
---
{raw_text[:60000]}
"""
    raw = chat([
        {"role": "system", "content": "You distill Munger/Buffett teachings into citation-ready atomic principles. JSON only."},
        {"role": "user", "content": prompt},
    ], max_tokens=4000, context=context)
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0]
    return json.loads(raw.strip())


# The canonical 11 theme MOCs (vault/CLAUDE.md §9). External atomics must map
# their themes to these slugs only — no new themes.
VAULT_THEMES = (
    "circle-of-competence", "margin-of-safety", "moats", "mental-models",
    "inversion", "temperament-and-patience", "owner-earnings",
    "intrinsic-value", "quality-vs-price", "lollapalooza-effects",
    "capital-allocation",
)

# Valid analyst_role values for the academic-canon layer (the Pulak desk roles).
ANALYST_ROLES = (
    "forensic", "valuation", "moat", "capital-allocation",
    "behavioral", "banks",
)


def distill_external_principle(
    raw_text: str,
    *,
    source_layer: str,
    source_origin: str,
    author: str,
    source_title: str,
    analyst_role: str | None = None,
    max_principles: int = 3,
    context: str = "",
) -> list[dict]:
    """Distill atomic principles/methods from an EXTERNAL (non-binding) source.

    Mirrors ``distill_atomic_from_raw``'s JSON contract exactly, plus the Phase-0
    external-layer tags, and is layer-aware:

      * ``external-investor`` / ``substack-author`` -> distill each claim as a
        labeled PERSPECTIVE (an investor's reusable reasoning pattern / lens),
        NOT a buy call. These talk their own book; we keep the *method*, label it
        as opinion, and never present it as binding.
      * ``academic-canon`` -> distill the reusable METHOD (how to value a bank,
        how to size a position, an earnings-quality red-flag pattern), tagged with
        an ``analyst_role``. A technique, not a voice.

    Fair-use: never reproduce more than a SHORT verbatim quote; prefer paraphrase.
    Themes are constrained to the canonical 11 MOCs.

    Returns a list[dict]; each item carries the same keys
    ``distill_atomic_from_raw`` returns (slug, kind, themes, claim, quote) PLUS
    ``source_layer``, ``source_origin``, ``analyst_role`` (or null), and a
    ``label`` ("PERSPECTIVE" | "METHOD") — ready for ``15_distill_atomics_azure.
    write_atomic``'s optional external fields. ``canon_weight`` is NOT decided by
    the model (it is a per-layer constant the caller stamps).

    NOTE: defined for Phase 1+; NOT called in Phase 0 scaffolding.
    """
    if source_layer not in ("external-investor", "academic-canon", "substack-author"):
        raise ValueError(
            f"unknown source_layer {source_layer!r}; choose from "
            "external-investor | academic-canon | substack-author")

    is_canon = source_layer == "academic-canon"
    label = "METHOD" if is_canon else "PERSPECTIVE"
    themes_line = ", ".join(VAULT_THEMES)

    if is_canon:
        role_hint = (
            f"\nAnalyst role: {analyst_role}. Frame each method for this role's job "
            "(e.g. forensic = earnings-quality red flags; valuation = IV/DCF or "
            "financial-firm valuation technique; banks = deposit/credit/underwriting "
            "metrics; capital-allocation = reinvestment-quality tests; moat = "
            "competitive-advantage diagnostics; behavioral = base-rate / decision "
            "discipline)." if analyst_role else "")
        guidance = (
            "Distill each item as a reusable, mechanical METHOD a PhD/MBA-grade "
            "analyst would apply — the technique or test, not an opinion and not a "
            "verbatim reproduction. State it so it can be run on any company."
            + role_hint)
        sys_prompt = ("You distill academic / technical finance canon into "
                      "citation-ready, reusable METHODS (techniques, tests, "
                      "checklists). A method is a tool, never a buy call. JSON only.")
    else:
        guidance = (
            f"Distill each item as a labeled PERSPECTIVE — the repeatable REASONING "
            f"PATTERN / LENS this investor ({author}) uses to judge durable "
            "franchises, NOT a stock recommendation and NOT their book. Capture how "
            "they think (what they look for, what disqualifies a business), so it "
            "augments — never overrides — the binding Munger/Buffett CIO.")
        sys_prompt = ("You distill external concentrated-quality investors' writing "
                      "into citation-ready, labeled PERSPECTIVES (reusable reasoning "
                      "patterns). These are opinions that talk their own book; keep "
                      "the method, label it as perspective, never as binding. "
                      "JSON only.")

    prompt = f"""From this excerpt ({label} layer: {source_layer}; author/source: {author}; origin: {source_origin}), extract up to {max_principles} atomic items.

Source title: {source_title}

{guidance}

Return a JSON array only. Each item:
{{"slug": "kebab-case-id", "kind": "principle|heuristic|mental-model|method|technical", "themes": ["theme-from-vault"], "claim": "one precise sentence", "quote": "SHORT verbatim quote only if essential (<=25 words); else empty", "label": "{label}"}}

Constrain "themes" to ONLY these canonical slugs (no new themes): {themes_line}.

Fair-use: do NOT reproduce more than a short verbatim quote. Prefer paraphrase. No fabricated quotes — if you cannot ground a quote in the excerpt, leave "quote" empty.

Excerpt:
---
{raw_text[:60000]}
"""
    raw = chat([
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": prompt},
    ], max_tokens=4000, context=context)
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0]
    items = json.loads(raw.strip())

    role = analyst_role if (is_canon and analyst_role in ANALYST_ROLES) else None
    out: list[dict] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        # Constrain themes to the canonical 11; drop anything invented.
        it["themes"] = [t for t in (it.get("themes") or [])
                        if t in VAULT_THEMES]
        it.setdefault("label", label)
        it["source_layer"] = source_layer
        it["source_origin"] = source_origin
        it["analyst_role"] = role
        out.append(it)
    return out
