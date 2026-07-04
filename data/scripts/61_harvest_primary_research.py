#!/usr/bin/env python3
"""61_harvest_primary_research.py — the channel-checker / primary-research harvester.

Finance-desk role #4 (the "weakest leg"): LIVE per-stock due-diligence & sentiment.
This is the THIN, SCRIPTABLE half of the role — the parts an agent can't do as
cheaply (paginated forum scrape, transcript-PDF discovery + text extraction). The
Reddit pull and the final synthesis are left to the ONBOARDING AGENT, which has the
Reddit MCP (`mcp__reddit-search__*`) and the judgment to weight community noise. A
standalone script has no MCP, so it CANNOT do the Reddit step — see the skill
`primary-research-sentiment` for the agent's half.

WHAT IT IS / ISN'T
  * Output is LIVE DD CONTEXT, written to extracted/research/source_captures/<TICKER>_primary_research.md
    — exactly like the existing dossier/source captures. It is NOT vault atomics.
  * It NEVER writes to vault/canon or vault/perspectives, NEVER touches the brain index.
  * It informs the Stage-1 dossier + the forensic screen as CORROBORATION /
    DISCONFIRMATION. It never sets verdict/conviction/MoS — the Munger/Buffett vault
    (the binding CIO) remains the sole arbiter. Community quality varies; this is the
    weakest leg by design (no free Bloomberg/Refinitiv equivalent), so a human/agent
    must weight it.

CAPTURE PATHS (all free; Apify spend ~$0)
  1. ValuePickr forum thread  — Discourse `.json` API (free, structured, paginated).
       defuddle/capture_web return 0 chars on Discourse topic pages (JS-rendered), so
       the JSON API is BOTH cheaper and richer. This is the part capture_web can't do.
  2. screener.in earnings-call transcripts — capture the company page (concall summary
       text) AND discover the transcript-PDF links it lists; fetch+`pdftotext` each
       reachable PDF (free). Unreachable hosts are recorded as links for the agent /
       the capture_web Apify fallback — never silently dropped.
  3. Generic web URL fallback — REUSES capture_web() from 60_ingest_external.py
       (defuddle -> Apify rag-web-browser). Do NOT rebuild; we import it.

IDEMPOTENT: raw captures cache under data/apify_runs/_primary_research/<TICKER>/; the
output .md is regenerated from cache on a re-run (use --force to re-fetch).

CLI:
    61_harvest_primary_research.py --ticker INDIAMART \
        [--valuepickr-url https://forum.valuepickr.com/t/<slug>/<id>] \
        [--screener-url  https://www.screener.in/company/INDIAMART/consolidated/] \
        [--web-url <any other public DD url, routed through capture_web>] \
        [--max-vp-pages N] [--max-transcripts N] [--force] [--dry-run]

If --valuepickr-url is omitted, the script tries the screener page (always derivable
from --ticker) and prints the agent's next steps. At least one source URL should be
supplied for a meaningful capture; with none, it still writes the stub skeleton +
the Reddit-MCP / synthesis TODOs so the agent can finish by hand.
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
import html
import importlib.util
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
CAPTURES_DIR = REPO_ROOT / "extracted/research/source_captures"
RAW_CACHE_ROOT = REPO_ROOT / "data/apify_runs/_primary_research"

_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36")
_HTTP_TIMEOUT = 45


# ---------------------------------------------------------------------------
# Reuse capture_web() from the proven 60_ingest_external.py (do NOT rebuild)
# ---------------------------------------------------------------------------
def _load_capture_web():
    """Import capture_web() from the digit-prefixed 60_ingest_external.py.

    Returns the function, or None if the module can't be loaded (the script then
    degrades gracefully — the generic --web-url path is simply skipped)."""
    sys.path.insert(0, str(SCRIPT_DIR))
    path = SCRIPT_DIR / "60_ingest_external.py"
    try:
        spec = importlib.util.spec_from_file_location("ingest_external_60", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.capture_web
    except Exception as e:  # noqa: BLE001
        print(f"   [web] could not load capture_web from 60_ingest_external.py: {e}",
              file=sys.stderr)
        return None


# ---------------------------------------------------------------------------
# Small free HTTP helpers (stdlib only — no new deps)
# ---------------------------------------------------------------------------
def _http_get(url: str, *, binary: bool = False):
    """GET a URL with a browser UA. Returns (status:int, body) or (0, b'') on error.

    body is bytes when binary=True, else str. Network failures (DNS/TLS/blocked
    hosts) return status 0 so callers degrade instead of crashing."""
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    try:
        with urllib.request.urlopen(req, timeout=_HTTP_TIMEOUT) as r:  # noqa: S310
            data = r.read()
            return r.status, (data if binary else data.decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return e.code, (b"" if binary else "")
    except Exception as e:  # noqa: BLE001  (DNS/TLS/timeout/blocked host)
        print(f"   [http] {url}: {e}", file=sys.stderr)
        return 0, (b"" if binary else "")


def _strip_html(cooked: str) -> str:
    """Discourse `cooked` post HTML -> plain text (free, no deps)."""
    txt = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", cooked,
                 flags=re.S | re.I)
    txt = re.sub(r"<br\s*/?>", "\n", txt, flags=re.I)
    txt = re.sub(r"</p>", "\n\n", txt, flags=re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = html.unescape(txt)
    txt = re.sub(r"[ \t]+", " ", txt)
    txt = re.sub(r"\n{3,}", "\n\n", txt)
    return txt.strip()


# ---------------------------------------------------------------------------
# 1. ValuePickr — Discourse .json API (free, structured, paginated)
# ---------------------------------------------------------------------------
def capture_valuepickr(url: str, cache_dir: Path, *, max_pages: int = 3,
                       force: bool = False) -> dict | None:
    """Capture a ValuePickr (Discourse) thread via its .json API.

    Returns {title, posts_count, captured_posts, recent_posts:[{n,user,date,text}],
    url, cache} or None on hard failure. The .json API beats defuddle/capture_web,
    which return 0 chars on JS-rendered Discourse topic pages."""
    m = re.search(r"/t/[^/]+/(\d+)", url)
    if not m:
        print(f"   [vp] not a ValuePickr/Discourse topic URL: {url}", file=sys.stderr)
        return None
    topic_id = m.group(1)
    base = url.split("/t/")[0]
    cache = cache_dir / "valuepickr.json"

    if cache.exists() and not force:
        print(f"   [vp] cached: {cache.name}")
        return json.loads(cache.read_text())

    first_url = f"{base}/t/-/{topic_id}.json"
    status, body = _http_get(first_url)
    if status != 200 or not body:
        print(f"   [vp] topic .json fetch failed (HTTP {status}) for {first_url}",
              file=sys.stderr)
        return None
    data = json.loads(body)
    title = data.get("title", "")
    posts_count = data.get("posts_count", 0)
    stream = data.get("post_stream", {}) or {}
    posts = list(stream.get("posts", []))

    # Paginate over the *most recent* posts (the freshest sentiment) using the
    # post-id stream — Discourse returns 20 posts/page. We want the latest pages.
    all_ids = stream.get("stream", []) or [p["id"] for p in posts]
    want_ids = all_ids[-(max_pages * 20):] if all_ids else []
    have_ids = {p["id"] for p in posts}
    missing = [i for i in want_ids if i not in have_ids]
    # Discourse posts.json takes up to ~20 ids per call: post_ids[]=..&post_ids[]=..
    for i in range(0, len(missing), 20):
        chunk = missing[i:i + 20]
        q = "&".join(f"post_ids[]={pid}" for pid in chunk)
        purl = f"{base}/t/{topic_id}/posts.json?{q}"
        st, bd = _http_get(purl)
        if st == 200 and bd:
            try:
                more = json.loads(bd).get("post_stream", {}).get("posts", [])
                posts.extend(more)
            except Exception:  # noqa: BLE001
                pass

    # De-dup + keep the latest N by post_number (recent sentiment is what matters)
    by_num = {p.get("post_number", p["id"]): p for p in posts}
    ordered = [by_num[k] for k in sorted(by_num)]
    recent = ordered[-(max_pages * 20):]
    recent_posts = [{
        "n": p.get("post_number"),
        "user": p.get("username", "?"),
        "date": (p.get("created_at", "") or "")[:10],
        "text": _strip_html(p.get("cooked", ""))[:1500],
    } for p in recent if _strip_html(p.get("cooked", "")).strip()]

    result = {
        "title": title,
        "url": url,
        "posts_count": posts_count,
        "captured_posts": len(recent_posts),
        "recent_posts": recent_posts,
    }
    cache.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"   [vp] '{title}' — {posts_count} total posts, "
          f"captured latest {len(recent_posts)} (free, Discourse .json)")
    return result


# ---------------------------------------------------------------------------
# 2. screener.in — concall summary page + transcript-PDF discovery & extraction
# ---------------------------------------------------------------------------
_TRANSCRIPT_RE = re.compile(
    r'href="(https://[^"]*(?:[Tt]ranscript|[Cc]oncall|[Ee]arnings[^"]*[Cc]all)[^"]*\.pdf)"')


def capture_screener(url: str, cache_dir: Path, *, max_transcripts: int = 2,
                     force: bool = False) -> dict | None:
    """Capture the screener.in company page + the transcript PDFs it links.

    screener defeats defuddle (0 chars), but the raw HTML lists the concall
    transcript PDF URLs. We discover them, fetch+`pdftotext` the reachable ones
    (free), and record any blocked host as a link for the agent / capture_web's
    Apify fallback. Returns {url, transcript_links, transcripts:[{url,chars,text}]}
    or None on hard failure."""
    cache = cache_dir / "screener.json"
    if cache.exists() and not force:
        print(f"   [scr] cached: {cache.name}")
        return json.loads(cache.read_text())

    status, html_body = _http_get(url)
    if status != 200 or not html_body:
        print(f"   [scr] screener page fetch failed (HTTP {status}) for {url}",
              file=sys.stderr)
        return None

    links = sorted(set(_TRANSCRIPT_RE.findall(html_body)))
    print(f"   [scr] page captured; {len(links)} transcript-PDF link(s) discovered")

    transcripts: list[dict] = []
    blocked: list[str] = []
    for link in links[:max_transcripts]:
        st, pdf = _http_get(link, binary=True)
        if st != 200 or not pdf or not pdf.startswith(b"%PDF"):
            blocked.append(link)
            print(f"   [scr] transcript not reachable (HTTP {st}) — recording link "
                  f"for agent/Apify fallback: {link}", file=sys.stderr)
            continue
        pdf_path = cache_dir / (re.sub(r"[^A-Za-z0-9._-]", "_", link.rsplit("/", 1)[-1]))
        pdf_path.write_bytes(pdf)
        try:
            r = subprocess.run(["pdftotext", str(pdf_path), "-"],
                               capture_output=True, text=True, timeout=120)
            text = (r.stdout or "").strip()
        except FileNotFoundError:
            print("   [scr] pdftotext not installed — cannot extract transcript text",
                  file=sys.stderr)
            text = ""
        if text:
            transcripts.append({"url": link, "chars": len(text), "text": text})
            print(f"   [scr] transcript extracted: {len(text)} chars — "
                  f"{link.rsplit('/', 1)[-1]}")
        else:
            blocked.append(link)

    result = {
        "url": url,
        "transcript_links": links,
        "transcripts": transcripts,
        "blocked_links": blocked,
    }
    cache.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    return result


def _screener_url_for(ticker: str) -> str:
    return f"https://www.screener.in/company/{ticker.upper()}/consolidated/"


# ---------------------------------------------------------------------------
# 3. Generic web URL — REUSE capture_web() from 60_ingest_external.py
# ---------------------------------------------------------------------------
def capture_generic_web(web_url: str, ticker: str) -> dict | None:
    capture_web = _load_capture_web()
    if capture_web is None:
        return None
    src = {
        "author_slug": f"_pr_{ticker.lower()}",   # caches under the _external_captures tree
        "web_urls": [web_url],
        "web_titles": {web_url: f"{ticker} — primary-research web capture"},
    }
    try:
        units = capture_web(src)  # [(text, title, cache_path)]
    except Exception as e:  # noqa: BLE001
        print(f"   [web] capture_web failed for {web_url}: {e}", file=sys.stderr)
        return None
    if not units:
        return None
    text, title, path = units[0]
    print(f"   [web] capture_web -> {len(text)} chars ({title})")
    return {"url": web_url, "title": title, "chars": len(text),
            "text": text[:4000], "cache": str(path)}


# ---------------------------------------------------------------------------
# Render the per-stock source-capture stub (mirrors the existing dossier captures)
# ---------------------------------------------------------------------------
def render_stub(ticker: str, vp: dict | None, scr: dict | None,
                web: dict | None, screener_url: str, vp_url: str | None) -> str:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    L: list[str] = []
    L.append(f"# {ticker} — Primary-Research / Channel-Check Capture\n")
    L.append(f"**Ticker:** {ticker} · **Role:** primary-research / channel-checker "
             "(finance-desk #4, the *weakest leg*)")
    L.append(f"**Capture date:** {today} · **Capture tool:** "
             "`data/scripts/61_harvest_primary_research.py`")
    L.append("**Status of this file:** LIVE DD CONTEXT — corroboration / disconfirmation only. "
             "NOT vault atomics, NOT a thesis. The Munger/Buffett vault (binding CIO) sets "
             "verdict/conviction/MoS; this only informs the dossier + the forensic screen.\n")
    L.append("> **Weakest-leg caveat (read first).** Indian retail community quality varies "
             "wildly; there is no free Bloomberg/Refinitiv equivalent. ValuePickr & Reddit are "
             "self-selected, often talk-their-book, and mix genuine channel checks with noise. "
             "Weight every signal below with human judgment — treat it as *questions to verify*, "
             "never as fact. Down-weight it hard against the binding CIO.\n")
    L.append("---\n")

    # --- ValuePickr ---
    L.append("## 1. ValuePickr forum — bull / bear DD\n")
    if vp and vp.get("captured_posts"):
        L.append(f"**Thread:** [{vp.get('title','')}]({vp.get('url','')}) — "
                 f"{vp.get('posts_count','?')} total posts; captured the latest "
                 f"{vp['captured_posts']} (free Discourse `.json` API).\n")
        L.append("**TODO (agent):** read the captured posts in "
                 "`data/apify_runs/_primary_research/" + ticker + "/valuepickr.json` and "
                 "summarise into BULL points / BEAR points / open questions. Quote sparingly; "
                 "attribute by username. Below are the most recent posts as raw signal:\n")
        for p in vp["recent_posts"][-6:]:
            snippet = " ".join(p["text"].split())[:280]
            L.append(f"- **#{p['n']} · @{p['user']} · {p['date']}** — {snippet}…")
        L.append("")
    elif vp_url:
        L.append(f"**Thread URL provided** ({vp_url}) but capture returned nothing "
                 "(host blocked or not a Discourse topic). **TODO (agent):** open the thread, "
                 "or re-run with `--force`, or let `capture_web`'s Apify fallback handle it.\n")
    else:
        L.append("**No ValuePickr URL provided.** **TODO (agent):** find the thread "
                 "(`forum.valuepickr.com` search for the company), then re-run with "
                 "`--valuepickr-url`. Summarise bull/bear once captured.\n")

    # --- Reddit (agent-only, MCP) ---
    L.append("## 2. Reddit sentiment — r/IndiaInvestments + stock-specific subs\n")
    L.append("**This step is AGENT-ONLY — a standalone script has no MCP.** The onboarding "
             "agent runs the **Reddit MCP** (`mcp__reddit-search__*`) directly:\n")
    L.append(f"- `mcp__reddit-search__search_reddit(query=\"{ticker}\", subreddit=\"IndiaInvestments\")`")
    L.append(f"- `mcp__reddit-search__search_reddit(query=\"{ticker} stock\")`  (all-of-Reddit, then filter to India subs: r/IndianStockMarket, r/DalalStreetTalks)")
    L.append("- For the top hits: `mcp__reddit-search__get_post_comments(...)` to read the DD/sentiment threads.")
    L.append("\n**TODO (agent):** capture a 3–5 bullet *sentiment gist* (net bullish/bearish, "
             "recurring concerns, any channel checks / on-ground signals). Respect the Reddit "
             "Responsible-Builder policy: corroboration only, no de-anonymising, no training use.\n")

    # --- screener concall ---
    L.append("## 3. Management commentary — screener.in earnings-call transcripts\n")
    if scr and scr.get("transcripts"):
        L.append(f"**Company page:** [{ticker} on screener.in]({scr.get('url', screener_url)}) — "
                 f"{len(scr.get('transcript_links', []))} transcript link(s) found; "
                 f"{len(scr['transcripts'])} extracted to text (free `pdftotext`).\n")
        L.append("**TODO (agent):** read the extracted transcript(s) in "
                 "`data/apify_runs/_primary_research/" + ticker + "/` and pull "
                 "**RED flags** (guidance cuts, evasive answers, churn/pricing pressure, "
                 "promoter-pledge / related-party mentions) and **GREEN flags** (durable "
                 "pricing power, capital discipline, candid management). Captured transcripts:\n")
        for t in scr["transcripts"]:
            L.append(f"- {t['url'].rsplit('/', 1)[-1]} — {t['chars']} chars extracted.")
        if scr.get("blocked_links"):
            L.append("\n**Blocked transcript hosts (records for the agent / Apify fallback):**")
            for b in scr["blocked_links"]:
                L.append(f"- {b}")
        L.append("")
    elif scr is not None:
        links = scr.get("transcript_links", [])
        L.append(f"**Company page captured** ([screener.in]({scr.get('url', screener_url)})) — "
                 f"{len(links)} transcript link(s) discovered but none reachable from this host "
                 "(blocked). **TODO (agent):** fetch these directly (browser / `capture_web` "
                 "Apify fallback) and extract red/green flags:\n")
        for b in links[:6]:
            L.append(f"- {b}")
        L.append("")
    else:
        L.append(f"**Screener page not captured.** **TODO (agent):** open "
                 f"[{screener_url}]({screener_url}) (Documents → Concalls), read the latest 1–2 "
                 "transcripts, pull red/green flags.\n")

    # --- employee sentiment ---
    L.append("## 4. Employee sentiment — AmbitionBox / Glassdoor (optional, execution proxy)\n")
    L.append("**Optional, agent-driven (low weight).** A rough execution-quality / attrition "
             "proxy, not a thesis input. **TODO (agent):** check "
             f"`ambitionbox.com` and `glassdoor.co.in` for **{ticker}** — note the overall "
             "rating, any attrition / leadership-churn / culture red flags. Treat as a weak "
             "signal; weight near zero unless it corroborates a transcript/forum concern.\n")

    if web:
        L.append("## 5. Extra web DD (via `capture_web`)\n")
        L.append(f"- [{web.get('title','')}]({web.get('url','')}) — {web.get('chars','?')} "
                 f"chars (cached: `{web.get('cache','')}`).\n")

    # --- synthesis ---
    L.append("---\n")
    L.append("## Synthesis for the dossier (AGENT writes this)\n")
    L.append("Combine §1–§4 into a short, honestly-hedged note for the Stage-1 dossier and the "
             "forensic screen. **Do NOT let it move verdict/conviction/MoS** — those are the "
             "vault's. Suggested shape:")
    L.append("- **ValuePickr bull/bear:** … (open questions: …)")
    L.append("- **Reddit gist:** net …; recurring concern …")
    L.append("- **Mgmt-call red/green flags:** red — …; green — …")
    L.append("- **Employee-sentiment note:** … (weak signal)")
    L.append("- **Net read (hedged):** corroborates / disconfirms the dossier thesis because …, "
             "BUT this is the weakest leg — verify independently; the binding CIO decides.\n")
    return "\n".join(L)


# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ticker", required=True, help="dashboard ticker, e.g. INDIAMART")
    ap.add_argument("--valuepickr-url", help="ValuePickr (Discourse) thread URL")
    ap.add_argument("--screener-url",
                    help="screener.in company URL (default: derived from --ticker)")
    ap.add_argument("--web-url", help="any other public DD URL (routed via capture_web)")
    ap.add_argument("--max-vp-pages", type=int, default=3,
                    help="ValuePickr: how many 20-post pages of the LATEST posts to capture")
    ap.add_argument("--max-transcripts", type=int, default=2,
                    help="screener: max transcript PDFs to fetch+extract")
    ap.add_argument("--force", action="store_true", help="ignore caches, re-fetch")
    ap.add_argument("--dry-run", action="store_true",
                    help="capture + print the stub to stdout, do NOT write the .md")
    args = ap.parse_args()

    ticker = args.ticker.strip().upper()
    cache_dir = RAW_CACHE_ROOT / ticker
    cache_dir.mkdir(parents=True, exist_ok=True)
    screener_url = args.screener_url or _screener_url_for(ticker)

    print(f"== primary-research harvest: {ticker} ==")
    vp = scr = web = None

    if args.valuepickr_url:
        print("-- ValuePickr (Discourse .json) --")
        vp = capture_valuepickr(args.valuepickr_url, cache_dir,
                                max_pages=args.max_vp_pages, force=args.force)
    else:
        print("-- ValuePickr: no --valuepickr-url given (agent must locate the thread) --")

    print("-- screener.in (concall transcripts) --")
    scr = capture_screener(screener_url, cache_dir,
                           max_transcripts=args.max_transcripts, force=args.force)

    if args.web_url:
        print("-- generic web (capture_web reuse) --")
        web = capture_generic_web(args.web_url, ticker)

    stub = render_stub(ticker, vp, scr, web, screener_url, args.valuepickr_url)

    if args.dry_run:
        print("\n----- DRY RUN: stub (not written) -----\n")
        print(stub)
        return 0

    CAPTURES_DIR.mkdir(parents=True, exist_ok=True)
    out = CAPTURES_DIR / f"{ticker}_primary_research.md"
    out.write_text(stub)
    print(f"\n[ok] wrote {out.relative_to(REPO_ROOT)} ({len(stub)} chars)")
    print("[next] AGENT: add Reddit sentiment via the Reddit MCP (§2), then write the "
          "synthesis. This file is LIVE DD CONTEXT, never binding.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
