#!/usr/bin/env python3
"""Tier-0 ingest of buffett.cnbc.com AGM session transcripts (professional, speaker-labeled).

The session video pages (template longFormVideoTranscript) server-render the full
chaptered transcript JSON. No Apify needed. Rewrites/creates
vault/mentors/warren-buffett/raw/berkshire-cnbc-meeting-<year>.md with real text.

Resumable: data/state/cnbc_agm_ingest_progress.json  {year: {status, chars, sessions}}
Inventory: data/cnbc_archive/agm_sessions_inventory.json (from recon)
"""
from __future__ import annotations
import hashlib, json, re, sys, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/Users/Dhiraj/dev/invest")
RAW_DIR = ROOT / "vault/mentors/warren-buffett/raw"
INV = ROOT / "data/cnbc_archive/agm_sessions_inventory.json"
LEDGER = ROOT / "data/state/cnbc_agm_ingest_progress.json"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
MIN_CHARS = 50000

def fetch(url: str) -> str:
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90).read().decode("utf-8")

def extract_chapters(html: str):
    """Return the biggest chapters array carrying transcript text."""
    dec = json.JSONDecoder()
    best, best_total = None, 0
    for m in re.finditer(r'"chapters":\[', html):
        try:
            arr, _ = dec.raw_decode(html, m.end() - 1)
        except Exception:
            continue
        if not (isinstance(arr, list) and arr and isinstance(arr[0], dict) and "transcript" in arr[0]):
            continue
        total = sum(len(" ".join(p.get("title", "") for p in (c.get("transcript") or []))) for c in arr)
        if total > best_total:
            best, best_total = arr, total
    return best, best_total

def session_label(url: str) -> str:
    low = url.lower()
    for lab in ("morning", "afternoon", "evening"):
        if lab in low:
            return lab.capitalize() + " Session"
    return "Session"

def build_body(sessions: list[tuple[str, str, list]]) -> str:
    out, pn = [], 0
    for label, url, chapters in sessions:
        out.append(f"## {label}")
        out.append("")
        out.append(f"Source: {url}")
        out.append("")
        for c in chapters:
            title = (c.get("title") or "").strip()
            out.append(f"### {c.get('chapter', '?')}. {title}")
            out.append("")
            for p in c.get("transcript") or []:
                t = (p.get("title") or "").strip()
                if not t:
                    continue
                pn += 1
                out.append(t + f" ^p-{pn}")
                out.append("")
    return "\n".join(out)

def rewrite_note(year: int, body: str, hub: str) -> Path:
    out = RAW_DIR / f"berkshire-cnbc-meeting-{year}.md"
    today = datetime.now(timezone.utc).date().isoformat()
    h = hashlib.sha256(body.encode()).hexdigest()[:16]
    fm_extra = ""
    if out.exists():
        txt = out.read_text()
        if txt.startswith("---"):
            end = txt.find("\n---", 3)
            block = txt[3:end]
            # preserve topics/entities blocks verbatim
            mt = re.search(r"(?ms)^topics:\n(?:- .*\n)+", block)
            me = re.search(r"(?m)^entities: .*$", block)
            if mt: fm_extra += mt.group(0)
            if me: fm_extra += me.group(0) + "\n"
    fm = f"""---
note_type: raw
mentor: joint
source_type: meeting_transcript
title: "Berkshire Hathaway Annual Meeting {year} (CNBC full transcript)"
source_url: "{hub}"
published: {year}-05-01
captured_at: {today}
status: draft
canonical_source: true
content_hash: "{h}"
apify_actor: ""
ingestion_path: tier0-ssr-json
also_seen_in: []
{fm_extra}---

# Berkshire Hathaway Annual Meeting {year} (CNBC full transcript)

Source: {hub}

"""
    out.write_text(fm + body)
    return out

def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", required=True, help="comma-separated years")
    args = ap.parse_args()
    years = [int(y) for y in args.years.split(",")]
    inv = json.loads(INV.read_text())
    ledger = json.loads(LEDGER.read_text()) if LEDGER.exists() else {}
    for year in years:
        if ledger.get(str(year), {}).get("status") == "ok":
            print(f"{year}: already done, skip", flush=True)
            continue
        ent = inv.get(str(year)) or {}
        sess_urls = ent.get("sessions") or []
        if not sess_urls:
            ledger[str(year)] = {"status": "no_sessions"}
            print(f"{year}: no session pages in inventory", flush=True)
            continue
        # order morning -> afternoon -> evening
        order = {"morning": 0, "afternoon": 1, "evening": 2}
        sess_urls = sorted(sess_urls, key=lambda u: order.get(next((k for k in order if k in u.lower()), ""), 9))
        sessions, errs = [], []
        for u in sess_urls:
            try:
                html = fetch(u)
                ch, total = extract_chapters(html)
                if ch and total > 10000:
                    sessions.append((session_label(u), u, ch))
                    print(f"  {year} {session_label(u)}: {len(ch)} chapters, {total} chars", flush=True)
                else:
                    errs.append(f"{u}: no transcript ({total} chars)")
            except Exception as e:
                errs.append(f"{u}: {e}")
            time.sleep(1.0)
        body = build_body(sessions) if sessions else ""
        if len(body) >= MIN_CHARS:
            p = rewrite_note(year, body, ent["hub"])
            ledger[str(year)] = {"status": "ok", "chars": len(body),
                                 "sessions": [s[1] for s in sessions], "errors": errs,
                                 "note": str(p)}
            print(f"{year}: WROTE {len(body)} chars -> {p.name}", flush=True)
        else:
            ledger[str(year)] = {"status": "failed", "chars": len(body), "errors": errs}
            print(f"{year}: FAILED ({len(body)} chars) errors={errs}", flush=True)
        LEDGER.write_text(json.dumps(ledger, indent=1))
    done = sum(1 for v in ledger.values() if v.get("status") == "ok")
    print(f"ledger: {done} years ok / {len(ledger)} tracked", flush=True)

if __name__ == "__main__":
    main()
