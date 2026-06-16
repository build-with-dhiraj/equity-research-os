#!/usr/bin/env python3
"""Azure OpenAI chat helper for vault ingestion LLM tasks."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

LOCAL_SECRETS = Path("/Users/pw/.cursor/local-secrets/azure-openai.env")
PROJECT_ENV = Path("/Users/pw/invest/.env")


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
            "~/.cursor/local-secrets/azure-openai.env or project .env"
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
