#!/usr/bin/env python3
"""fetch_news.py — REAL, dated, cited corporate-announcement SOURCE for the news loop (Tier-0).

WHAT THIS IS
  The headless "FETCH" half the News & Results Refresh Loop was missing. 70_detect_material_events.py
  only PROCESSES a news dump; it never FETCHES one, so an unattended cron re-read a STALE dump and
  reported "nothing material" whether or not anything happened. This script is the "make it real"
  fix: a pure-stdlib, degrade-safe headless fetcher that pulls REAL dated corporate announcements
  from the NSE `corporate-announcements` API and writes them in the EXACT primary news-dump shape
  that 70 already consumes. It mirrors fetch_shareholding.py's structure, discipline, and idioms
  verbatim (the proven Tier-0 pattern, verified headless from a launchd context on the same class
  of source).

  fetch != process (mirrors 70's docstring):
    fetch   = THIS script -> a JSON news dump of per-ticker material announcements.
    process = 70_detect_material_events.py -> classifies + UPSERTs into the SQLite event-index.

  This is PHASE 1 of the "make it real" plan (vault/research/make-it-real-news-input-plan.md):
  the input-only artifact + its tests. Wiring it into 73_refresh_cycle.sh, disarming RERANK_AUTO,
  the freshness gate, and the heartbeat are Phases 2-4 and are OUT OF SCOPE here. This script does
  NOT touch the live loop, the plists, or the LOCKED dashboard.

SOURCE: NSE corporate-announcements API (spike-confirmed reachable headless, 2026-07-01)
  https://www.nseindia.com/api/corporate-announcements?index=equities&symbol=<NSE_SYMBOL>
  * Returns a JSON LIST of ~1,000 rolling rows (the full recent announcement history per symbol).
    Each row carries: an_dt ("01-Jul-2026 10:34:16"), desc (the SUBJECT — a controlled vocabulary
    of ~200 phrases), attchmntText (fuller text), attchmntFile (the real filing PDF URL, e.g.
    https://nsearchives.nseindia.com/corporate/...pdf), plus symbol fields.
  * NSE is bot-hostile. We cookie-PRIME first with a GET to https://www.nseindia.com/ (carrying
    cookies via http.cookiejar + build_opener(HTTPCookieProcessor)), then call the API with a
    browser UA, Referer=corporate-filings-announcements, Accept: application/json. In the spike the
    homepage prime 403'd but the API still served 200 — so we are degrade-safe on 403/timeout
    regardless (a source down = skip that ticker, keep the last good dump, cron continues).
  * NSE_SYMBOL = the dashboard ticker for ~all names; a small KNOWN_SYMBOL_ALIASES map fixes the
    handful that differ (mirrors fetch_shareholding's KNOWN_SLUG_ALIASES). Unknown/404 -> SKIP + log,
    NEVER guessed.

TWO MANDATORY FILTERS (both empirically confirmed in the spike)
  1. WINDOWING — the feed is ~1,000 rolling rows; without a window every run re-emits history.
     We keep only rows whose an_dt is within the last N hours (--since-hours, default 48). A row
     with no parseable an_dt is SKIPPED + logged (never fabricated, never dated to "now").
  2. MATERIALITY — NSE subjects are terse and mostly NOISE ("Trading Window", "General Updates",
     "Change in Director(s)"); the material RESULTS/DEAL/GOVERNANCE ones are a minority. We
     canonicalize the subject (fix whitespace twins) and apply a curated SUBJECT MAP:
       * NOISE subjects are DROPPED here (Trading Window, General Updates, Investor Presentation,
         Newspaper Advertisements, routine Change-in-Director, book-closure/dividend-date admin...).
       * Everything else is CLASSIFIED BY 70.classify(subject, "") — the SUBJECT ONLY. The spike
         proved feeding the body (attchmntText) into classify() causes keyword-bleed FALSE
         POSITIVES ("General updates"->DEAL, "Press Release"->DEAL, "Analysts Meet"->RESULTS,
         routine "Change in Directorship"->RED). So we NEVER pass body text to the classifier, and
         the emitted `description` is a short, keyword-bleed-FREE factual line (NOT attchmntText).
       * A row 70.classify() lands as INFO (severity INFO) is DROPPED here (immaterial), UNLESS the
         canonical subject is in KEEP_INFO_SUBJECTS (a tiny allow-list of material containers 70
         cannot bucket on the subject alone even after the taxonomy bump — currently empty because
         the taxonomy v1.5.0 additive bump catches the real container misses upstream).

  CLASSIFICATION AUTHORITY (design decision D1): 70 stays the SINGLE classification authority.
  Terse-subject MISSES that are genuinely material for ANY source (Outcome of Board Meeting, Board
  Meeting Intimation, Financial Result Updates, Demerger/Amalgamation, Buyback, Open Offer, ...)
  were fixed by a small ADDITIVE, TESTED taxonomy bump (event_taxonomy v1.5.0), NOT by duplicating
  classification logic in this fetcher. The fetcher owns only SOURCE-shaping concerns: NOISE
  dropping + whitespace-twin canonicalization. See event_taxonomy.json changelog 1.5.0 and 70 --test.

DUMP SHAPE (EXACTLY what 70 ingests as its PRIMARY positional dump; same shape as a news dump)
  {
    "_meta": { artifact, source:"nseindia", source_tag, fetched_at, since_hours, tickers_* , skipped, ... },
    "tickers": {
      "<TICKER>": {
        "symbol": "<NSE symbol>",
        "news": [
          {
            "title": "<canonical subject> - DD Mon, YYYY",   # date = the REAL an_dt (so 70.parse_event_date lands it)
            "description": "<short, keyword-bleed-FREE factual line>",  # NOT attchmntText
            "url": "https://nsearchives.nseindia.com/corporate/...pdf", # the REAL attchmntFile citation
            "sentiment": "neutral"                            # filings are verdict-neutral reportage
          }, ...
        ]
      }, ...
    }
  }

  WHY the date lives IN the title: 70.parse_event_date() requires the filed date at the END of the
  title as "- DD Mon, YYYY" (mirroring fetch_shareholding._title_date_suffix). A NULL event_date is
  silently excluded from 72's materiality stop-condition, so the date-suffix is part of the
  never-fabricate discipline: it is the REAL an_dt filed date, never the fetch date.

  WHY the description is minimal (NOT the body): the col-N 📰 renderer (coln_news_segment.py) forbids
  any digit in the rendered clause that is not present in the stored headline, and 70.classify()
  reads title+description — so a rich body would (a) trip classify() false positives and (b) risk
  foreign digits. We keep the description to a neutral one-liner naming the subject; the citation is
  the URL (the PDF), which is the honest provenance.

NO FABRICATION (the whole discipline, mirrored from fetch_shareholding.py)
  * Only rows LITERALLY returned by the API are emitted. A row missing an_dt / desc / attchmntFile is
    SKIPPED with a logged reason. Nothing is invented — no date, no number, no citation.
  * A 404 / timeout / 403 / parse-fail / empty feed is SKIPPED + logged, NEVER invented. A source
    down contributes 0 rows = SUCCESS (degrade-safe; a quiet day is not an error).
  * The URL in every emitted item is the real attchmntFile the API returned.

DEDUP / IDEMPOTENCY (70 dedups on url via UNIQUE(ticker,event_date,dedup_key))
  Each emitted item carries its real attchmntFile as `url`; 70's dedup_key = COALESCE(url, headline).
  Re-running within the window re-emits the SAME rows with the SAME urls -> 70 adds 0 new rows.
  If two distinct subjects share ONE PDF (rare), they stay DISTINCT rows the way the template does:
  we fold the canonical subject into the url fragment (#<slug>) so identical-PDF different-subject
  rows keep distinct dedup_keys. (The common case — each announcement has its own PDF — needs no
  fragment; we only add one when a PDF is reused within a ticker this run.)

CLI
  fetch_news.py                          # sweep universe (dashboard ∪ held), write default dump
  fetch_news.py --tickers BEL CAMS       # only these tickers
  fetch_news.py --held-only              # only the held (~90) set
  fetch_news.py --out PATH               # write the dump here (default: data/state/news_dump_auto.json)
  fetch_news.py --since-hours 48         # keep only rows filed in the last N hours (default 48)
  fetch_news.py --limit 20               # cap tickers this run (politeness / testing)
  fetch_news.py --sleep 1.5              # seconds between requests (default 1.5; be polite to NSE)
  fetch_news.py --test                   # offline self-test (fixture NSE JSON; NO network)
  # END-TO-END (manual / orchestrated — Phase 2 wires this into 73):
  fetch_news.py --tickers BEL --out /tmp/news.json
  70_detect_material_events.py /tmp/news.json

ENV/VENV (repo pattern): run under the repo venv
  .venv/bin/python data/scripts/fetch_news.py
  No creds needed (public API). STANDARD LIBRARY ONLY (urllib, http.cookiejar, json, re, argparse,
  datetime, time, pathlib) — no new deps, mirrors 70/44/fetch_shareholding/coln_news_segment.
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

from nse_symbols import nse_symbol, screener_slug  # noqa: E402
import argparse
import http.cookiejar
import importlib.util
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths (mirror fetch_shareholding.py / 70_detect_material_events.py)
# ---------------------------------------------------------------------------
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_OUT = STATE_DIR / "news_dump_auto.json"

# Source tag carried in _meta (honest provenance: this dump IS from nseindia, unlike the
# shareholding fetcher which kept the legacy "indmoney:ownership" tag for contract reasons).
NEWS_SOURCE = "nseindia"

# Exit code for a TRUE TOTAL FETCH FAILURE (every requested ticker skipped for a NETWORK/fetch
# reason: 403/404/timeout/urlerror/parse). DISTINCT from exit 0 (a normal run, incl. a legit quiet
# day where the fetch SUCCEEDED but found 0 material). 73 stage 1d keys on this exact code to NOT
# promote the blind dump; the time-based freshness gate (72) then correctly ages out the last-good.
EXIT_TOTAL_FETCH_FAILURE = 4

# The status notes fetch_announcements() returns as the second tuple element on a FETCH FAILURE
# (rows is None). Any skip carrying one of these reasons is a NETWORK/fetch failure for that ticker
# — NOT a "fetched fine but 0 material" quiet skip (which uses the 'no_material_in_window' reason).
# Used to distinguish a TOTAL outage (all requested skipped for a fetch reason) from a quiet day.
FETCH_FAILURE_REASON_PREFIXES = (
    "http_",        # HTTP 4xx/5xx incl. 403/404 (fetch_announcements: f"http_{e.code}")
    "urlerror:",    # URLError (DNS / connection refused / TLS)
    "neterror:",    # TimeoutError / OSError at the socket layer
    "empty_body",   # 200 but empty body (source served nothing usable)
    "non_json",     # 200 but body isn't JSON (block/interstitial page)
    "unexpected_shape",  # 200, JSON, but not the list/{"data":[...]} contract
)


def is_fetch_failure_reason(reason: str) -> bool:
    """True if a skip `reason` denotes a NETWORK/fetch failure (rows came back None), as opposed to
    a successful fetch that simply had 0 material in-window ('no_material_in_window ...').

    This is the load-bearing discriminator for TOTAL-FETCH-FAILURE detection: a fetched-fine quiet
    day must NEVER be misread as an outage (it stays exit 0 / fresh)."""
    r = (reason or "").strip()
    return any(r.startswith(p) for p in FETCH_FAILURE_REASON_PREFIXES)


# Shared sweep universe (FULL dashboard ∪ held). Degrade-safe inside held_universe.
sys.path.insert(0, str(SCRIPT_DIR))
from held_universe import sweep_tickers, held_tickers  # noqa: E402

NSE_HOME = "https://www.nseindia.com/"
NSE_ANN_API = "https://www.nseindia.com/api/corporate-announcements?index=equities&symbol={symbol}"
NSE_ANN_REFERER = "https://www.nseindia.com/companies-listing/corporate-filings-announcements"
_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

# Dashboard-ticker -> NSE symbol overrides for the handful where the exchange symbol differs from
# the dashboard ticker. EXTEND as real mismatches are found; a missing/unknown symbol 404s and is
# SKIPPED + logged, never guessed. (IGI confirmed: the dashboard uses IGI, NSE lists it as IGIL.)
# Screener.in second source (PW-12): per-company announcements HTML on the company page.
# Slug aliases mirror fetch_shareholding.KNOWN_SLUG_ALIASES (dashboard ticker -> screener slug).
SCREENER_SOURCE = "screener.in"
SCREENER_URL = "https://www.screener.in/company/{slug}/"
# Parse screener announcement list items (company page or /announcements/recent/<id>/ fragment).
_SCREENER_ANN_LI_RE = re.compile(
    r'<li class="overflow-wrap-anywhere">\s*'
    r'<a href="([^"]+)"[^>]*>\s*'
    r'([^<]+)'
    r'(?:\s*<div class="ink-600 smaller">([^<]*?)</div>)?',
    re.S,
)
# Screener date line prefix inside the smaller div: "1 Jul - description..."
_SCREENER_DATE_PREFIX_RE = re.compile(
    r"^\s*(\d{1,2})\s+([A-Za-z]{3})\s*-\s*",
    re.I,
)

# Month-name -> number, for parsing NSE's an_dt "DD-Mon-YYYY HH:MM:SS".
_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
_MONTH_ABBR = {v: k.capitalize() for k, v in _MONTHS.items() if len(k) == 3}

# NSE an_dt looks like "01-Jul-2026 10:34:16" (time optional). Parse defensively.
_AN_DT_RE = re.compile(
    r"^\s*(\d{1,2})[-\s]([A-Za-z]{3,4})[-\s](\d{4})(?:[ T]+(\d{1,2}):(\d{2})(?::(\d{2}))?)?\s*$"
)


# ---------------------------------------------------------------------------
# Curated NSE-subject materiality map (SOURCE-shaping only; 70 stays the classifier)
# ---------------------------------------------------------------------------
def canonicalize_subject(subject: str) -> str:
    """Normalize an NSE `desc` subject so whitespace twins collapse to ONE canonical form.

    The spike found NSE ships whitespace/punctuation twins that classify() treats differently
    ("Amalgamation / Merger" vs "Amalgamation/Merger", "Change in  Managing Director" with a
    double space). We lower-case, collapse internal whitespace, and normalize spaces around '/'
    so the map + the taxonomy see ONE key. This does NOT alter the human-facing title (which keeps
    the ORIGINAL subject) — it is only the lookup key.
    """
    s = _collapse_ws(subject).lower()
    # normalize " / " and "/ " and " /" to a bare "/" so slash-twins collapse
    s = re.sub(r"\s*/\s*", "/", s)
    return s


def _collapse_ws(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


# Canonical (post-canonicalize_subject) subjects that are pure NOISE — administrative, procedural,
# or price/PR chatter with no bearing on intrinsic value. DROPPED at the fetcher so they never
# reach 70 (keeps the dump small and the event-index clean). Built from the 378-subject confusion
# scan: these all classify INFO on the subject anyway, but dropping them here is explicit + cheap
# and documents intent. Matching is EXACT on the canonical subject OR via NOISE_SUBSTRINGS below.
NOISE_SUBJECTS = frozenset({
    # trading-window / surveillance / volume
    "trading window", "closure of trading window", "spurt in volume", "suspension of trading",
    # generic updates / PR / media / clarification chatter
    "general updates", "updates", "others", "miscellaneous", "media release", "press release",
    "press release (revised)", "press release revised", "press release/others",
    "news clarification", "news verification", "news release", "clarification",
    "clarification of news", "release", "addendum", "corrigendum", "notice",
    "copy of newspaper publication", "newspaper advertisements",
    # investor/analyst meet admin (the meeting itself is not the material event; the outcome is)
    "investor presentation", "analysts meet", "analysts/institutional investor meet/con.",
    "schedule of analysts/institutional investo", "recording of analysts/institutional invest",
    "transcript of analysts/institutional inves", "analysts/institutional investor meet/con",
    # routine board/committee/KMP churn (a RESIGNATION is caught by the taxonomy; routine
    # appointment/change/cessation of a director is administrative)
    "change in director(s)", "change in directors", "change in directorship",
    "change in board of directors", "change in management", "change in  managing director",
    "change in managing director", "change in company secretary",
    "change in company secretary/compliance off", "cessation", "cessation of directorship",
    "reconstitution of committees", "reconstitution of the board of directors",
    "committee meeting updates", "meeting updates", "outcome of committee meeting",
    "outcome of meeting", "board meeting adjourned",
    "appointment", "appointment of chairman", "appointment of chief executive officer",
    "appointment of chief financial officer", "appointment of company secretary",
    "appointment of company secretary/complianc", "appointment of compliance officer",
    "appointment of director", "appointment of directors", "appointment of auditors",
    "appointment of chairman and managing direc", "appointment/others", "appointment of registrar and transfer agen",
    "re-appointment", "reappointment", "retirement", "retirement of director",
    "demise", "demise of director", "cessation of director",
    # registrar / address / name admin
    "address change", "shifting of corporate office", "company name change",
    "change in company name/symbol", "change in registrar & share transfer agent",
    "change of address of registrar & share tra", "registrar & share transfer agent update",
    "amendment to aoa/moa", "increase in authorised capital", "incorporation",
    # dividend / book-closure / record-date ADMIN (the dividend DECLARATION rides in "Outcome of
    # Board Meeting" which we KEEP; these are the downstream payment/record-date mechanics)
    "book closure", "book closure updates", "record date", "revised record date",
    "date of payment of dividend", "payment of dividend", "dividend record date",
    "e-mail id for investor complaints",
    # ESOP / share-admin plumbing
    "loss of share certificates", "loss of share certificate", "issue of duplicate share certificate",
    "forfeiture", "extinguishment",
})

# Canonical-subject SUBSTRINGS that mark NOISE even when the exact string varies (NSE truncates and
# suffixes subjects heavily). Kept SMALL and SPECIFIC to avoid dropping a material subject. Each is
# checked as a substring of the canonical subject. NOTE: ordering does not matter (any hit -> noise).
NOISE_SUBSTRINGS = (
    "trading window",
    "book closure",
    "newspaper",
    "postal ballot",            # procedural voting admin (the RESULT of a ballot is a separate subj)
    "esop", "esps", "esos", "sbeb", "stock option", "grant of options", "grant of stock options",
    "duplicate share",
    "investor complaint",
    "analysts/institutional investor",
    "schedule of analyst",
    "recording of analyst",
    "transcript of analyst",
    "change in director",
    "change in company secretary",
    "appointment of",
    "cessation",
    "reconstitution",
    "record date",
    "payment of dividend",
    "date of payment",
)

# A tiny allow-list of canonical subjects that are MATERIAL but that 70.classify(subject,"") still
# lands as INFO even after the v1.5.x taxonomy bump (i.e. keep them despite an INFO verdict). Kept
# EMPTY on purpose: the taxonomy bump was the chosen home (D1) for the real container misses, so
# there is currently nothing that must be force-kept here. Left as an explicit, documented seam for
# a future subject that is material but that we deliberately do NOT want to widen the taxonomy for.
KEEP_INFO_SUBJECTS = frozenset()


def is_noise_exact(canonical_subject: str) -> bool:
    """True if the canonical subject is an EXACT-match entry in the curated NOISE_SUBJECTS set.

    An exact-match noise entry is a deliberate, hand-verified 'this precise subject is always
    administrative' decision, so it may drop a subject EVEN IF classify() would rate it material
    (in practice these all classify INFO anyway; the exact set is the strong veto)."""
    return canonical_subject in NOISE_SUBJECTS


def is_noise_substring(canonical_subject: str) -> bool:
    """True if a NOISE_SUBSTRINGS fragment occurs in the canonical subject.

    A substring match is a WEAKER, fuzzier signal (NSE truncates/suffixes subjects heavily), so it
    must NEVER override a genuinely-material classify() verdict — it may only drop INFO subjects.
    The caller (classify_subject) enforces that ordering; see the MUST-FIX note there."""
    return any(sub in canonical_subject for sub in NOISE_SUBSTRINGS)


def is_noise_subject(canonical_subject: str) -> bool:
    """Back-compat convenience: True if EITHER an exact OR a substring noise rule matches.

    Retained for callers/tests that just want 'is this administrative-looking at all'. The
    materiality DECISION is made in classify_subject with the correct precedence (an exact-match
    veto is absolute; a substring match yields to a material classify() verdict), NOT here."""
    return is_noise_exact(canonical_subject) or is_noise_substring(canonical_subject)


# ---------------------------------------------------------------------------
# 70 classifier (imported live so the fetcher + detector share ONE classification authority)
# ---------------------------------------------------------------------------
def _load_classifier():
    """Import 70_detect_material_events as a module (its filename starts with a digit, so it
    can't be a normal import). Returns (classify_fn, taxonomy) or (None, None) degrade-safe —
    if the detector/taxonomy can't load, we fall back to keeping only NON-noise subjects (see
    classify_subject). This must NEVER raise: the fetcher stays degrade-safe even here."""
    try:
        spec = importlib.util.spec_from_file_location(
            "m70_for_news", str(SCRIPT_DIR / "70_detect_material_events.py"))
        m70 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m70)
        taxonomy = m70.load_taxonomy()
        return m70.classify, taxonomy
    except Exception as exc:  # noqa: BLE001 — degrade-safe: any import/taxonomy failure
        print(f"[news][warn] could not load 70.classify() ({exc}); "
              f"falling back to noise-drop only", file=sys.stderr)
        return None, None


def classify_subject(canonical_subject: str, original_subject: str,
                     classify_fn, taxonomy) -> tuple[str, str] | None:
    """Decide whether an announcement SUBJECT is material and, if so, its (event_type, severity).

    Returns (event_type, severity) to KEEP the row, or None to DROP it. Classification is on the
    SUBJECT ONLY (never the body) — the spike proved body text trips classify() false positives.

    NOISE-vs-CLASSIFY PRECEDENCE (MUST-FIX: a substring must never silently kill a material verdict):
      1. EXACT-match noise (is_noise_exact) -> DROP. An exact curated entry is a hand-verified,
         absolute 'always administrative' veto and may drop even a material subject (in practice
         these classify INFO anyway).
      2. Else, if 70.classify() is available: classify(original_subject, "") — the SUBJECT as title,
         EMPTY description (no body keyword-bleed). Then:
           * NON-INFO verdict -> KEEP. A weaker SUBSTRING noise match does NOT override it. This is
             the fix: e.g. 'Results of Postal Ballot' matches the 'postal ballot' noise substring
             but classify() rates it RESULTS/MATERIAL (a ballot RESULT approves mergers/RPTs/capital
             raises), so it MUST survive.
           * INFO verdict -> DROP if it is a substring-noise subject OR not in KEEP_INFO_SUBJECTS.
             (An INFO subject is dropped as immaterial regardless; the substring set just documents
             the common administrative INFO shapes.)
      3. If 70.classify() is unavailable (degraded import): fall back to the noise heuristic — DROP
         if EITHER exact or substring noise matches; else KEEP as (FILING, MATERIAL) and let 70
         re-classify authoritatively at ingest. (Degraded mode has no material verdict to protect,
         so the substring veto is acceptable there.)

    NB we pass the ORIGINAL subject (not the canonicalized/lower-cased one) to classify() because
    classify() is case-insensitive and its keywords assume natural spacing; the canonical form is
    only our noise-map lookup key.
    """
    # (1) Exact-match noise is an absolute veto (strong, hand-curated).
    if is_noise_exact(canonical_subject):
        return None

    # (3) Degraded classifier: no material verdict to protect -> substring veto is fine.
    if classify_fn is None or taxonomy is None:
        if is_noise_substring(canonical_subject):
            return None
        return ("FILING", "MATERIAL")

    # (2) Classify on the subject; a material verdict beats a weaker substring-noise match.
    event_type, severity, _matched = classify_fn(original_subject, "", taxonomy)
    if severity != "INFO":
        return (event_type, severity)  # material -> KEEP even if a substring said "noise"
    # INFO: immaterial -> drop (unless explicitly force-kept). The substring set just describes the
    # common administrative INFO shapes; an INFO verdict is dropped either way.
    if canonical_subject in KEEP_INFO_SUBJECTS:
        return (event_type, severity)
    return None


# ---------------------------------------------------------------------------
# an_dt parsing + windowing (never fabricate a date)
# ---------------------------------------------------------------------------
def parse_an_dt(an_dt: str) -> datetime | None:
    """Parse NSE's an_dt 'DD-Mon-YYYY HH:MM:SS' (time optional) -> naive datetime, or None.

    Degrade-safe: an unparseable / empty an_dt returns None and the caller SKIPS the row (we never
    fabricate a filed date). Returns a NAIVE datetime.

    TIMEZONE ASSUMPTION (documented, deliberately not corrected — reviewer-endorsed): NSE an_dt times
    are IST-local, and we compare them against a naive `now` (also host-local). This repo's cron host
    is IST, so wall-clock == IST and the N-hour window is correct. If this ever runs on a non-IST
    host, the window would shift by the host↔IST offset — at which point parse_an_dt should localize
    an_dt to Asia/Kolkata and compare against an aware `now`. Not needed today; noted for portability.
    """
    m = _AN_DT_RE.match(an_dt or "")
    if not m:
        return None
    day, mon_raw, year = int(m.group(1)), m.group(2).lower(), int(m.group(3))
    mon = _MONTHS.get(mon_raw) or _MONTHS.get(mon_raw[:3])
    if not mon:
        return None
    hh = int(m.group(4)) if m.group(4) else 0
    mm = int(m.group(5)) if m.group(5) else 0
    ss = int(m.group(6)) if m.group(6) else 0
    try:
        return datetime(year, mon, day, hh, mm, ss)
    except ValueError:
        return None


def _title_date_suffix(dt: datetime) -> str:
    """A datetime -> '- DD Mon, YYYY' (the exact trailing form 70.parse_event_date expects).

    Uses the FILED date (from an_dt), never the fetch date. Mirrors
    fetch_shareholding._title_date_suffix."""
    return f"- {dt.day} {_MONTH_ABBR[dt.month]}, {dt.year}"


# ---------------------------------------------------------------------------
# Fetch (degrade-safe, cookie-primed single GET) — mirrors fetch_shareholding._fetch_html
# ---------------------------------------------------------------------------
def _build_primed_opener(*, timeout: int = 15) -> urllib.request.OpenerDirector:
    """Build a urllib opener with a cookie jar and PRIME it with a GET to the NSE homepage so the
    API call carries session cookies (NSE is bot-hostile). Degrade-safe: a 403/timeout on the prime
    is swallowed (the spike showed the API can still serve 200 without a successful prime)."""
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    req = urllib.request.Request(NSE_HOME, headers={"User-Agent": _UA,
                                                    "Accept-Language": "en-US,en;q=0.9"})
    try:
        with opener.open(req, timeout=timeout):
            pass
    except Exception:  # noqa: BLE001 — prime failure is non-fatal; API may still serve
        pass
    return opener


def fetch_announcements(symbol: str, *, opener: urllib.request.OpenerDirector | None = None,
                        timeout: int = 25) -> tuple[list | None, str]:
    """GET the NSE corporate-announcements API for one NSE symbol.

    Returns (rows_list_or_None, status_note). Degrade-safe: any HTTP error / timeout / network
    error / non-JSON / non-list body returns (None, reason) — NEVER raises. A 404/403 means the
    symbol is wrong/blocked; the caller skips + logs it. The response is a JSON LIST (spike-confirmed)
    — if NSE ever wraps it as {"data":[...]} we accept that shape too, defensively."""
    if opener is None:
        opener = _build_primed_opener()
    url = NSE_ANN_API.format(symbol=urllib.request.quote(symbol))
    req = urllib.request.Request(url, headers={
        "User-Agent": _UA,
        "Referer": NSE_ANN_REFERER,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
    })
    try:
        with opener.open(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return None, f"http_{e.code}"
    except urllib.error.URLError as e:
        return None, f"urlerror:{getattr(e, 'reason', e)}"
    except (TimeoutError, OSError) as e:
        return None, f"neterror:{type(e).__name__}"
    body = (body or "").strip()
    if not body:
        return None, "empty_body"
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return None, "non_json"
    if isinstance(data, list):
        return data, "ok"
    if isinstance(data, dict) and isinstance(data.get("data"), list):
        return data["data"], "ok"
    return None, "unexpected_shape"


# ---------------------------------------------------------------------------
# Build dump items for a ticker (REAL rows only; windowed; classified on the subject)
# ---------------------------------------------------------------------------
def _clean_subject(desc: str) -> str:
    """The human-facing subject for the title: original casing, whitespace collapsed, no trailing
    junk. NOT lower-cased (that is only the noise-map lookup key). Empty -> ''."""
    return _collapse_ws(desc)


def _description_for(subject: str, event_type: str) -> str:
    """A short, keyword-bleed-FREE, verdict-neutral factual line for the dump `description`.

    Deliberately does NOT include attchmntText/body (which trips classify() false positives and
    risks foreign digits in the col-N clause). It just names the subject + that it is a filed NSE
    corporate announcement. No numbers, no adjectives, no direction words. The citation is the URL."""
    subj = _collapse_ws(subject)
    return f"NSE corporate announcement: {subj}. Filed disclosure; see linked exchange PDF."


def _description_for_screener(subject: str) -> str:
    """Neutral one-liner for screener-sourced items (no body text; citation is the PDF url)."""
    subj = _collapse_ws(subject)
    return f"Screener.in corporate announcement: {subj}. Filed disclosure; see linked PDF."


def build_items_for_ticker(ticker: str, symbol: str, rows: list, *,
                           since_hours: int, now: datetime,
                           classify_fn, taxonomy,
                           future_slack_hours: int = 24) -> tuple[list[dict], dict]:
    """Window + classify + shape one ticker's announcement rows into dump items.

    Returns (items, stats) where stats counts what happened (windowed_out, future_dropped,
    noise_dropped, info_dropped, no_date, no_attach, kept) for transparent per-ticker logging.
    REAL rows only:
      * no an_dt / unparseable -> skipped (no_date)              (never fabricate a filed date)
      * an_dt older than since_hours -> skipped (windowed_out)   (feed is ~1000 rolling rows)
      * an_dt in the FUTURE beyond now+future_slack_hours -> skipped (future_dropped)
        (clock skew / post-dated filing; a filing 'filed tomorrow' is not a real fresh event)
      * no desc -> skipped (no_subject)
      * no attchmntFile -> skipped (no_attach)                   (never emit without a real citation)
      * exact-match noise subject -> dropped (noise_dropped)
      * classify()=INFO (and not KEEP_INFO) -> dropped (info_dropped; may be a substring-noise shape)

    DEDUP within this ticker/run (ORDER-INDEPENDENT): if two DISTINCT canonical subjects share ONE
    attchmntFile PDF, EVERY row in that collision group gets a deterministic `#<slug(canonical)>`
    fragment so 70's dedup_key (= url) stays stable regardless of feed order. A PDF used by only one
    canonical subject keeps its bare URL. (A true duplicate — same canonical subject + same PDF +
    same date — collapses to one dedup row, which is correct.) This is a two-pass build: pass 1
    collects kept candidates + counts distinct canonical subjects per PDF; pass 2 assigns URLs.
    """
    cutoff = now - timedelta(hours=since_hours)
    future_cutoff = now + timedelta(hours=future_slack_hours)
    stats = {"rows": len(rows), "no_date": 0, "windowed_out": 0, "future_dropped": 0,
             "no_subject": 0, "no_attach": 0, "noise_dropped": 0, "info_dropped": 0, "kept": 0}

    # ---- Pass 1: filter + classify into kept candidates; tally distinct subjects per PDF ----
    candidates: list[dict] = []            # {subject, canonical, attach, dt, an_dt, event_type}
    pdf_subjects: dict[str, set] = {}       # attach -> set of distinct canonical subjects kept
    for row in rows:
        if not isinstance(row, dict):
            continue
        an_dt = (row.get("an_dt") or "").strip()
        dt = parse_an_dt(an_dt)
        if dt is None:
            stats["no_date"] += 1
            continue
        if dt < cutoff:
            stats["windowed_out"] += 1
            continue
        if dt > future_cutoff:
            # Future-dated beyond slack: skip (never surface a filing dated after 'now'+slack).
            stats["future_dropped"] += 1
            continue
        subject = _clean_subject(row.get("desc") or "")
        if not subject:
            stats["no_subject"] += 1
            continue
        attach = (row.get("attchmntFile") or "").strip()
        if not attach:
            # No real citation -> never emit (a filing without its PDF is unciteable here).
            stats["no_attach"] += 1
            continue
        canonical = canonicalize_subject(subject)
        verdict = classify_subject(canonical, subject, classify_fn, taxonomy)
        if verdict is None:
            if is_noise_exact(canonical):
                stats["noise_dropped"] += 1
            else:
                # Dropped on an INFO verdict (may also match a noise substring, but the drop reason
                # is 'immaterial'); count as info_dropped for honest attribution.
                stats["info_dropped"] += 1
            continue
        event_type, _severity = verdict
        candidates.append({"subject": subject, "canonical": canonical, "attach": attach,
                           "dt": dt, "an_dt": an_dt, "event_type": event_type})
        pdf_subjects.setdefault(attach, set()).add(canonical)

    # ---- Pass 2: assign URLs (order-independent same-PDF fragmenting) + shape items ----
    items: list[dict] = []
    for c in candidates:
        attach = c["attach"]
        # A PDF shared by >1 DISTINCT canonical subject -> fragment EVERY such row deterministically.
        if len(pdf_subjects.get(attach, ())) > 1:
            url = f"{attach}#{_slug(c['canonical'])}"
        else:
            url = attach
        title = f"{c['subject']} {_title_date_suffix(c['dt'])}"
        items.append({
            "title": title,
            "description": _description_for(c["subject"], c["event_type"]),
            "url": url,
            "sentiment": "neutral",
            # extra provenance 70 ignores but humans/audits can read:
            "_subject": c["subject"],
            "_an_dt": c["an_dt"],
            "_event_type_hint": c["event_type"],
        })
        stats["kept"] += 1

    return items, stats


def _slug(s: str) -> str:
    """A short url-fragment-safe slug for same-PDF disambiguation (letters/digits/dashes only)."""
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:40] or "item"


def resolve_slug(ticker: str) -> str:
    """Dashboard ticker -> screener.in company slug (mirrors fetch_shareholding.resolve_slug)."""
    return screener_slug(ticker)


def parse_screener_smaller_date(detail: str, *, now: datetime) -> datetime | None:
    """Parse the leading 'DD Mon -' prefix from a screener announcement detail line.

    Screener omits the year on recent announcements; infer it from `now` (host-local, IST cron).
    If the inferred date lands implausibly far in the future, roll back one year."""
    line = (detail or "").strip().split("\n")[0]
    m = _SCREENER_DATE_PREFIX_RE.match(line)
    if not m:
        return None
    day, mon_raw = int(m.group(1)), m.group(2).lower()
    mon = _MONTHS.get(mon_raw) or _MONTHS.get(mon_raw[:3])
    if not mon:
        return None
    year = now.year
    try:
        dt = datetime(year, mon, day)
    except ValueError:
        return None
    if dt > now + timedelta(hours=24) and mon > now.month:
        try:
            dt = datetime(year - 1, mon, day)
        except ValueError:
            return None
    return dt


def parse_screener_announcements(html: str) -> list[dict]:
    """Extract announcement rows from screener company-page HTML (pure parse; no network)."""
    rows: list[dict] = []
    if not html:
        return rows
    for m in _SCREENER_ANN_LI_RE.finditer(html):
        url = (m.group(1) or "").strip()
        subject = _clean_subject(m.group(2) or "")
        detail = (m.group(3) or "").strip()
        if url and subject:
            rows.append({"url": url, "subject": subject, "detail": detail})
    return rows


def fetch_screener_page(slug: str, *, timeout: int = 20, min_interval: float = 1.5) -> tuple[str | None, str]:
    """GET screener.in company page for announcements. Degrade-safe; shares screener_polite budget."""
    from screener_polite import mark_request, wait_turn

    wait_turn(min_interval=min_interval)
    url = SCREENER_URL.format(slug=slug)
    req = urllib.request.Request(url, headers={"User-Agent": _UA,
                                               "Accept-Language": "en-US,en;q=0.9"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            doc = r.read().decode("utf-8", "ignore")
        mark_request()
        return doc, "ok"
    except urllib.error.HTTPError as e:
        return None, f"http_{e.code}"
    except urllib.error.URLError as e:
        return None, f"urlerror:{getattr(e, 'reason', e)}"
    except (TimeoutError, OSError) as e:
        return None, f"neterror:{type(e).__name__}"


def build_screener_items_for_ticker(ticker: str, slug: str, rows: list[dict], *,
                                    since_hours: int, now: datetime,
                                    classify_fn, taxonomy,
                                    future_slack_hours: int = 24) -> tuple[list[dict], dict]:
    """Window + classify + shape screener announcement rows into dump items."""
    cutoff = now - timedelta(hours=since_hours)
    future_cutoff = now + timedelta(hours=future_slack_hours)
    stats = {"rows": len(rows), "no_date": 0, "windowed_out": 0, "future_dropped": 0,
             "no_subject": 0, "no_attach": 0, "noise_dropped": 0, "info_dropped": 0, "kept": 0}

    candidates: list[dict] = []
    pdf_subjects: dict[str, set] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        subject = _clean_subject(row.get("subject") or "")
        if not subject:
            stats["no_subject"] += 1
            continue
        attach = (row.get("url") or "").strip()
        if not attach:
            stats["no_attach"] += 1
            continue
        dt = parse_screener_smaller_date(row.get("detail") or "", now=now)
        if dt is None:
            stats["no_date"] += 1
            continue
        if dt < cutoff:
            stats["windowed_out"] += 1
            continue
        if dt > future_cutoff:
            stats["future_dropped"] += 1
            continue
        canonical = canonicalize_subject(subject)
        verdict = classify_subject(canonical, subject, classify_fn, taxonomy)
        if verdict is None:
            if is_noise_exact(canonical):
                stats["noise_dropped"] += 1
            else:
                stats["info_dropped"] += 1
            continue
        event_type, _severity = verdict
        candidates.append({"subject": subject, "canonical": canonical, "attach": attach,
                           "dt": dt, "event_type": event_type})
        pdf_subjects.setdefault(attach, set()).add(canonical)

    items: list[dict] = []
    for c in candidates:
        attach = c["attach"]
        if len(pdf_subjects.get(attach, ())) > 1:
            url = f"{attach}#{_slug(c['canonical'])}"
        else:
            url = attach
        title = f"{c['subject']} {_title_date_suffix(c['dt'])}"
        items.append({
            "title": title,
            "description": _description_for_screener(c["subject"]),
            "url": url,
            "sentiment": "neutral",
            "_subject": c["subject"],
            "_event_type_hint": c["event_type"],
            "_source_provider": SCREENER_SOURCE,
        })
        stats["kept"] += 1
    return items, stats


def _merge_news_items(primary: list[dict], secondary: list[dict]) -> list[dict]:
    """Merge two item lists, deduping on url (primary wins on collision)."""
    seen = {it.get("url") for it in primary if it.get("url")}
    merged = list(primary)
    for it in secondary:
        url = it.get("url")
        if url and url not in seen:
            merged.append(it)
            seen.add(url)
    return merged


# ---------------------------------------------------------------------------
# Orchestrate the sweep (degrade-safe, rate-limited) — mirrors fetch_shareholding.fetch_universe
# ---------------------------------------------------------------------------
def resolve_symbol(ticker: str) -> str:
    return nse_symbol(ticker)


def fetch_universe(tickers: list[str], *, since_hours: int, sleep_s: float,
                   limit: int | None = None,
                   fetch_fn=None,
                   screener_fetch_fn=None,
                   screener_enabled: bool = True,
                   now: datetime | None = None,
                   classify_fn=None, taxonomy=None) -> dict:
    """Fetch + window + classify + shape items for each ticker. Returns the full dump dict.

    DEGRADE-SAFE per ticker: a fetch failure / empty feed / no material row is recorded in
    `_meta.skipped` with a reason and the ticker is omitted from `tickers` — NEVER fabricated.
    `fetch_fn(symbol)` is injectable so --test drives it with fixture JSON (no network); the default
    builds ONE cookie-primed opener and reuses it across the sweep. `screener_fetch_fn(slug)` is
    similarly injectable for offline screener tests. `now` is injectable for deterministic windowing
    in tests. `classify_fn`/`taxonomy` default to the live 70 classifier.
    """
    if now is None:
        now = datetime.now()
    if classify_fn is None and taxonomy is None:
        classify_fn, taxonomy = _load_classifier()

    # Real network path: build one primed opener and bind fetch_fn to it. Tests pass their own.
    opener = None
    if fetch_fn is None:
        opener = _build_primed_opener()

        def fetch_fn(symbol):  # noqa: E306 — local binding on purpose
            return fetch_announcements(symbol, opener=opener)

    if screener_enabled and screener_fetch_fn is None:
        def screener_fetch_fn(slug):  # noqa: E306
            return fetch_screener_page(slug, min_interval=sleep_s)

    out_tickers: dict[str, dict] = {}
    skipped: list[dict] = []
    fetched = 0
    fetch_failures = 0        # requested tickers whose NSE FETCH returned None
    screener_fetch_failures = 0
    screener_items_total = 0
    nse_items_total = 0
    # Seed the aggregate counter from a fresh (empty-input) stats dict so its keys ALWAYS match
    # build_items_for_ticker's output shape (adding a new stat there can never silently drop it here).
    _, _empty_stats = build_items_for_ticker(
        "", "", [], since_hours=since_hours, now=now, classify_fn=classify_fn, taxonomy=taxonomy)
    agg = {k: 0 for k in _empty_stats}
    work = tickers[:limit] if limit else tickers

    for idx, ticker in enumerate(work):
        symbol = resolve_symbol(ticker)
        slug = resolve_slug(ticker)
        rows, note = fetch_fn(symbol)
        fetched += 1
        nse_items: list[dict] = []
        if rows is None:
            fetch_failures += 1
            print(f"[news][skip] {ticker} (symbol={symbol}): NSE fetch {note}", file=sys.stderr)
        else:
            nse_items, stats = build_items_for_ticker(
                ticker, symbol, rows, since_hours=since_hours, now=now,
                classify_fn=classify_fn, taxonomy=taxonomy)
            for k in agg:
                agg[k] += stats.get(k, 0)
        nse_items_total += len(nse_items)

        screener_items: list[dict] = []
        html: str | None = None
        s_note = ""
        if screener_enabled and screener_fetch_fn is not None:
            html, s_note = screener_fetch_fn(slug)
            if html is None:
                screener_fetch_failures += 1
                print(f"[news][screener-skip] {ticker} (slug={slug}): fetch {s_note}",
                      file=sys.stderr)
            else:
                scr_rows = parse_screener_announcements(html)
                screener_items, _scr_stats = build_screener_items_for_ticker(
                    ticker, slug, scr_rows, since_hours=since_hours, now=now,
                    classify_fn=classify_fn, taxonomy=taxonomy)
                screener_items_total += len(screener_items)

        items = _merge_news_items(nse_items, screener_items)
        if not items:
            reason_parts = []
            if rows is None:
                reason_parts.append(f"nse_fetch={note}")
            elif not nse_items:
                reason_parts.append("nse_no_material_in_window")
            if screener_enabled and screener_fetch_fn is not None:
                if html is None:
                    reason_parts.append(f"screener_fetch={s_note}")
                elif not screener_items:
                    reason_parts.append("screener_no_material_in_window")
            skipped.append({"ticker": ticker, "symbol": symbol, "slug": slug,
                            "reason": "; ".join(reason_parts) or "no_material_in_window"})
            print(f"[news][skip] {ticker}: 0 material in last {since_hours}h "
                  f"(nse={len(nse_items)}, screener={len(screener_items)})")
        else:
            out_tickers[ticker] = {"symbol": symbol, "slug": slug, "news": items}
            subjects = ", ".join(sorted({it["_event_type_hint"] for it in items}))
            print(f"[news][ok]   {ticker}: {len(items)} material announcement(s) "
                  f"in last {since_hours}h [{subjects}]")
        # politeness: sleep BETWEEN tickers (NSE spacing; screener.in spacing is cross-script)
        if sleep_s > 0 and idx < len(work) - 1:
            time.sleep(sleep_s)

    total_items = sum(len(v["news"]) for v in out_tickers.values())
    total_fetch_failure = bool(work) and fetch_failures >= len(work)
    dump = {
        "_meta": {
            "artifact": "news_dump_auto",
            "source": NEWS_SOURCE,
            "source_tag": NEWS_SOURCE,
            "description": ("Headless Tier-0 corporate-announcement dump from NSE + screener.in. "
                            "REAL dated+cited filings only; windowed to the last N hours; classified "
                            "on the SUBJECT via 70.classify(); NOISE subjects dropped. Primary news "
                            "dump for 70_detect_material_events. Never fabricates a date, number, or "
                            "citation."),
            "fetched_at": now.astimezone().isoformat(timespec="seconds"),
            "fetched_by": "fetch_news.py",
            "since_hours": since_hours,
            "taxonomy_version": (taxonomy or {}).get("version", "?") if isinstance(taxonomy, dict) else "?",
            "tickers_requested": len(work),
            "tickers_fetched": fetched,
            "tickers_with_news": len(out_tickers),
            "tickers_skipped": len(skipped),
            "fetch_failures": fetch_failures,
            "total_fetch_failure": total_fetch_failure,
            "total_items": total_items,
            "row_stats": agg,
            "skipped": skipped,
            "provenance": {
                "nse": {"source": NEWS_SOURCE, "items": nse_items_total},
                "screener": {
                    "source": SCREENER_SOURCE,
                    "items": screener_items_total,
                    "fetch_failures": screener_fetch_failures,
                    "enabled": screener_enabled,
                },
            },
            "item_shape": ("{title, description, url, sentiment} — date embedded at end of title "
                           "as '- DD Mon, YYYY' (the REAL filed date); url = the real PDF; "
                           "description is keyword-bleed-free (NOT body text)"),
        },
        "tickers": out_tickers,
    }
    return dump


# ---------------------------------------------------------------------------
# Self-test (fixture NSE JSON; NO network) — mirrors fetch_shareholding._test rigor
# ---------------------------------------------------------------------------
# A fixed "now" so windowing is deterministic. All fixture an_dt are relative to this.
_TEST_NOW = datetime(2026, 7, 1, 12, 0, 0)


def _an(dt: datetime) -> str:
    """datetime -> an_dt string 'DD-Mon-YYYY HH:MM:SS' (the NSE format)."""
    return f"{dt.day:02d}-{_MONTH_ABBR[dt.month]}-{dt.year} {dt.hour:02d}:{dt.minute:02d}:{dt.second:02d}"


def _fixture_rows() -> list:
    """A hand-built NSE announcement list covering every branch we must prove."""
    fresh = _TEST_NOW - timedelta(hours=3)        # inside a 48h window
    fresh2 = _TEST_NOW - timedelta(hours=10)      # inside
    old = _TEST_NOW - timedelta(hours=200)        # OUTSIDE a 48h window (must be dropped)
    return [
        # MATERIAL, fresh, real PDF -> KEEP (RESULTS)
        {"an_dt": _an(fresh), "desc": "Audited quarterly results",
         "attchmntText": "The Board approved the audited results; net profit rose 20%.",
         "attchmntFile": "https://nsearchives.nseindia.com/corporate/RESULT_0001.pdf"},
        # MATERIAL, fresh, real PDF -> KEEP (DEAL)
        {"an_dt": _an(fresh2), "desc": "Awarding of order(s)/contract(s)",
         "attchmntText": "Company bagged an order worth Rs 500 crore.",
         "attchmntFile": "https://nsearchives.nseindia.com/corporate/ORDER_0002.pdf"},
        # A TERSE MISS the taxonomy v1.5.0 bump must rescue -> KEEP (RESULTS via 'outcome of board meeting')
        {"an_dt": _an(fresh), "desc": "Outcome of Board Meeting",
         "attchmntText": "Board declared a dividend and approved results.",
         "attchmntFile": "https://nsearchives.nseindia.com/corporate/OBM_0003.pdf"},
        # NOISE subject -> DROP (trading window)
        {"an_dt": _an(fresh), "desc": "Trading Window",
         "attchmntText": "Closure of trading window ahead of results.",
         "attchmntFile": "https://nsearchives.nseindia.com/corporate/TW_0004.pdf"},
        # NOISE via substring -> DROP (routine change in directorship)
        {"an_dt": _an(fresh), "desc": "Change in Director(s)",
         "attchmntText": "Mr X ceased to be a director.",
         "attchmntFile": "https://nsearchives.nseindia.com/corporate/DIR_0005.pdf"},
        # INFO subject (not noise, but classify()=INFO) -> DROP (e.g. bare 'Allotment of shares')
        {"an_dt": _an(fresh), "desc": "Allotment of shares",
         "attchmntText": "Allotted shares under ESOP.",
         "attchmntFile": "https://nsearchives.nseindia.com/corporate/ALLOT_0006.pdf"},
        # MATERIAL but OUTSIDE the window -> DROP (windowed_out)
        {"an_dt": _an(old), "desc": "Audited quarterly results",
         "attchmntText": "Old results.",
         "attchmntFile": "https://nsearchives.nseindia.com/corporate/OLDRESULT_0007.pdf"},
        # MATERIAL, fresh, but NO an_dt -> DROP (no_date; never fabricate)
        {"an_dt": "", "desc": "Audited quarterly results",
         "attchmntText": "No date.",
         "attchmntFile": "https://nsearchives.nseindia.com/corporate/NODATE_0008.pdf"},
        # MATERIAL, fresh, but NO attachment -> DROP (no_attach; never emit without a citation)
        {"an_dt": _an(fresh), "desc": "Awarding of order(s)/contract(s)",
         "attchmntText": "Order win but no PDF.",
         "attchmntFile": ""},
        # GOVERNANCE/RED, fresh, real PDF -> KEEP (resignation)
        {"an_dt": _an(fresh), "desc": "Resignation of Director",
         "attchmntText": "The CFO has resigned with immediate effect.",
         "attchmntFile": "https://nsearchives.nseindia.com/corporate/RESIGN_0009.pdf"},
    ]


def _fixture_whitespace_twins() -> list:
    """Two whitespace/slash twins of the SAME material subject — must both canonicalize to one key
    and both be KEPT (proves canonicalize_subject doesn't drop a twin)."""
    fresh = _TEST_NOW - timedelta(hours=1)
    return [
        {"an_dt": _an(fresh), "desc": "Amalgamation / Merger",
         "attchmntText": "Scheme of amalgamation.",
         "attchmntFile": "https://nsearchives.nseindia.com/corporate/AMAL_A.pdf"},
        {"an_dt": _an(fresh), "desc": "Amalgamation/Merger",
         "attchmntText": "Scheme of amalgamation twin.",
         "attchmntFile": "https://nsearchives.nseindia.com/corporate/AMAL_B.pdf"},
    ]


def _fixture_same_pdf() -> list:
    """Two DISTINCT material subjects that (contrived) share ONE attchmntFile PDF — must stay
    DISTINCT dedup rows via the url-fragment fold."""
    fresh = _TEST_NOW - timedelta(hours=1)
    shared = "https://nsearchives.nseindia.com/corporate/SHARED_ONE.pdf"
    return [
        {"an_dt": _an(fresh), "desc": "Audited quarterly results",
         "attchmntText": "results", "attchmntFile": shared},
        {"an_dt": _an(fresh), "desc": "Awarding of order(s)/contract(s)",
         "attchmntText": "order", "attchmntFile": shared},
    ]


def _fixture_postal_ballot() -> list:
    """MUST-FIX #1: 'Results of Postal Ballot' matches the 'postal ballot' NOISE SUBSTRING but
    classify() rates it RESULTS/MATERIAL — it MUST survive (a substring never kills a material
    verdict). The plain/notice postal-ballot subjects (INFO) must still drop."""
    fresh = _TEST_NOW - timedelta(hours=2)
    return [
        {"an_dt": _an(fresh), "desc": "Results of Postal Ballot",
         "attchmntText": "shareholders approved the scheme via postal ballot",
         "attchmntFile": "https://nsearchives.nseindia.com/corporate/PB_RESULT.pdf"},
        {"an_dt": _an(fresh), "desc": "Notice of Postal Ballot",
         "attchmntText": "notice convening a postal ballot",
         "attchmntFile": "https://nsearchives.nseindia.com/corporate/PB_NOTICE.pdf"},
        {"an_dt": _an(fresh), "desc": "Postal Ballot",
         "attchmntText": "postal ballot admin",
         "attchmntFile": "https://nsearchives.nseindia.com/corporate/PB_PLAIN.pdf"},
    ]


def _fixture_future_dated() -> list:
    """CHEAP-HARDENING #2: a future-dated an_dt beyond now+slack must be dropped (clock skew /
    post-dated filing). A row exactly inside the slack window is kept."""
    within_slack = _TEST_NOW + timedelta(hours=6)     # inside +24h slack -> KEEP
    far_future = _TEST_NOW + timedelta(hours=72)       # beyond +24h slack -> DROP
    return [
        {"an_dt": _an(within_slack), "desc": "Audited quarterly results",
         "attchmntText": "results filed with a slightly-ahead timestamp",
         "attchmntFile": "https://nsearchives.nseindia.com/corporate/FUT_OK.pdf"},
        {"an_dt": _an(far_future), "desc": "Audited quarterly results",
         "attchmntText": "impossibly future-dated",
         "attchmntFile": "https://nsearchives.nseindia.com/corporate/FUT_BAD.pdf"},
    ]


def _test() -> int:
    import tempfile
    import shutil

    print("=" * 70)
    print("fetch_news.py --test (offline; fixture NSE JSON, NO network)")
    print("=" * 70)
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    classify_fn, taxonomy = _load_classifier()
    check("70.classify() + taxonomy loaded for the test", classify_fn is not None and taxonomy is not None)
    if taxonomy:
        print(f"      taxonomy version = {taxonomy.get('version')}")

    # ---- an_dt parsing ----
    check("parse_an_dt('01-Jul-2026 10:34:16')",
          parse_an_dt("01-Jul-2026 10:34:16") == datetime(2026, 7, 1, 10, 34, 16))
    check("parse_an_dt time-optional ('05-Jun-2026')",
          parse_an_dt("05-Jun-2026") == datetime(2026, 6, 5, 0, 0, 0))
    check("parse_an_dt garbage -> None", parse_an_dt("not a date") is None)
    check("parse_an_dt empty -> None", parse_an_dt("") is None)

    # ---- title date suffix (the exact form 70.parse_event_date expects) ----
    check("_title_date_suffix -> '- 1 Jul, 2026'",
          _title_date_suffix(datetime(2026, 7, 1, 10, 0)) == "- 1 Jul, 2026")

    # ---- canonicalize whitespace/slash twins to ONE key ----
    check("canonicalize slash-twin A == B",
          canonicalize_subject("Amalgamation / Merger") == canonicalize_subject("Amalgamation/Merger"))
    check("canonicalize double-space collapses",
          canonicalize_subject("Change in  Managing Director") == "change in managing director")

    # ---- noise detection ----
    check("noise: 'Trading Window'", is_noise_subject(canonicalize_subject("Trading Window")))
    check("noise: 'General Updates'", is_noise_subject(canonicalize_subject("General Updates")))
    check("noise: routine 'Change in Director(s)'",
          is_noise_subject(canonicalize_subject("Change in Director(s)")))
    check("noise: 'Newspaper Advertisements'",
          is_noise_subject(canonicalize_subject("Newspaper Advertisements")))
    check("NOT noise: 'Audited quarterly results'",
          not is_noise_subject(canonicalize_subject("Audited quarterly results")))
    check("NOT noise: 'Awarding of order(s)/contract(s)'",
          not is_noise_subject(canonicalize_subject("Awarding of order(s)/contract(s)")))
    check("NOT noise: 'Outcome of Board Meeting'",
          not is_noise_subject(canonicalize_subject("Outcome of Board Meeting")))

    # ---- classify_subject: material kept, noise/info dropped (SUBJECT only) ----
    def cs(subject):
        return classify_subject(canonicalize_subject(subject), subject, classify_fn, taxonomy)
    check("keep RESULTS ('Audited quarterly results')",
          cs("Audited quarterly results") == ("RESULTS", "MATERIAL"))
    check("keep DEAL ('Awarding of order(s)/contract(s)')",
          cs("Awarding of order(s)/contract(s)") == ("DEAL", "MATERIAL"))
    check("keep GOVERNANCE/RED ('Resignation of Director')",
          cs("Resignation of Director") == ("GOVERNANCE", "RED"))
    check("drop NOISE ('Trading Window') -> None", cs("Trading Window") is None)
    check("drop INFO ('Allotment of shares') -> None", cs("Allotment of shares") is None)
    # The v1.5.0 taxonomy-bump rescues (these were terse INFO misses before the bump):
    check("RESCUED by taxonomy: 'Outcome of Board Meeting' kept material",
          cs("Outcome of Board Meeting") is not None and cs("Outcome of Board Meeting")[1] != "INFO")
    check("RESCUED by taxonomy: 'Board Meeting Intimation' kept material",
          cs("Board Meeting Intimation") is not None and cs("Board Meeting Intimation")[1] != "INFO")
    check("RESCUED by taxonomy: 'Financial Result Updates' kept material",
          cs("Financial Result Updates") is not None and cs("Financial Result Updates")[1] != "INFO")

    # ---- build_items_for_ticker: window + classify + shape ----
    items, stats = build_items_for_ticker(
        "FIXT", "FIXT", _fixture_rows(), since_hours=48, now=_TEST_NOW,
        classify_fn=classify_fn, taxonomy=taxonomy)
    kept_subjects = {it["_subject"] for it in items}
    print(f"      fixture stats: {stats}")
    print(f"      kept subjects: {sorted(kept_subjects)}")
    check("kept exactly the 4 material-in-window rows",
          len(items) == 4)
    check("kept 'Audited quarterly results'", "Audited quarterly results" in kept_subjects)
    check("kept 'Awarding of order(s)/contract(s)'",
          "Awarding of order(s)/contract(s)" in kept_subjects)
    check("kept 'Outcome of Board Meeting' (taxonomy rescue)",
          "Outcome of Board Meeting" in kept_subjects)
    check("kept 'Resignation of Director' (RED)", "Resignation of Director" in kept_subjects)
    check("dropped 'Trading Window' (noise)", "Trading Window" not in kept_subjects)
    check("dropped 'Change in Director(s)' (noise)", "Change in Director(s)" not in kept_subjects)
    check("dropped 'Allotment of shares' (info)", "Allotment of shares" not in kept_subjects)
    check("windowed_out counted the 200h-old row", stats["windowed_out"] == 1)
    check("no_date counted the empty-an_dt row", stats["no_date"] == 1)
    check("no_attach counted the empty-PDF row", stats["no_attach"] == 1)

    # ---- title format + real citation + minimal description (never fabricate) ----
    res_item = next(it for it in items if it["_subject"] == "Audited quarterly results")
    check("title ends with the REAL filed date suffix",
          res_item["title"].endswith("- 1 Jul, 2026"))
    check("title = '<subject> - DD Mon, YYYY'",
          res_item["title"] == "Audited quarterly results - 1 Jul, 2026")
    check("url is the REAL attchmntFile PDF",
          res_item["url"] == "https://nsearchives.nseindia.com/corporate/RESULT_0001.pdf")
    check("description carries NO attchmntText body (no keyword bleed)",
          "net profit rose 20%" not in res_item["description"]
          and "20%" not in res_item["description"])
    check("description is the neutral factual line",
          res_item["description"].startswith("NSE corporate announcement:"))

    # 70.parse_event_date must land the title we built (contract with the detector).
    check("70.parse_event_date lands our title",
          classify_fn is not None
          and _detector_parses(res_item["title"]) == "2026-07-01")

    # ---- whitespace twins: both kept, both canonicalize to one key ----
    tw_items, _ = build_items_for_ticker(
        "TWIN", "TWIN", _fixture_whitespace_twins(), since_hours=48, now=_TEST_NOW,
        classify_fn=classify_fn, taxonomy=taxonomy)
    check("both amalgamation twins kept (canonicalization doesn't drop a twin)",
          len(tw_items) == 2)

    # ---- same-PDF fold keeps distinct subjects distinct (dedup on url) ----
    sp_items, _ = build_items_for_ticker(
        "SAMEPDF", "SAMEPDF", _fixture_same_pdf(), since_hours=48, now=_TEST_NOW,
        classify_fn=classify_fn, taxonomy=taxonomy)
    check("two subjects sharing one PDF -> 2 items", len(sp_items) == 2)
    check("same-PDF items have DISTINCT urls (fragment fold)",
          sp_items[0]["url"] != sp_items[1]["url"])

    # ---- MUST-FIX #1: a NOISE SUBSTRING must NOT override a material classify() verdict ----
    # classify_subject unit-level:
    check("#1 'Results of Postal Ballot' SURVIVES (substring 'postal ballot' does not kill "
          "the RESULTS verdict)",
          cs("Results of Postal Ballot") is not None and cs("Results of Postal Ballot")[1] != "INFO"
          and cs("Results of Postal Ballot")[0] == "RESULTS")
    check("#1 plain 'Postal Ballot' still DROPS (INFO)", cs("Postal Ballot") is None)
    check("#1 'Notice of Postal Ballot' still DROPS (INFO)", cs("Notice of Postal Ballot") is None)
    # And prove an EXACT-match noise entry still vetoes even if (hypothetically) material: 'Trading
    # Window' is an exact-noise entry and must always drop.
    check("#1 exact-noise 'Trading Window' always drops (exact veto intact)",
          cs("Trading Window") is None and is_noise_exact(canonicalize_subject("Trading Window")))
    pb_items, pb_stats = build_items_for_ticker(
        "PBALLOT", "PBALLOT", _fixture_postal_ballot(), since_hours=48, now=_TEST_NOW,
        classify_fn=classify_fn, taxonomy=taxonomy)
    pb_kept = {it["_subject"] for it in pb_items}
    check("#1 end-to-end: only 'Results of Postal Ballot' kept from the 3 ballot rows",
          pb_kept == {"Results of Postal Ballot"})

    # ---- MUST-FIX #1 (review-round taxonomy rescues): the v1.5.1 additions land material ----
    for subj, exp_type in [("Rights Issue", "DEAL"),
                           ("Qualified Institutional Placement", "DEAL"),
                           ("Preferential Issue", "DEAL"),
                           ("Offer for sale", "DEAL"),
                           ("Sale or disposal", "DEAL"),
                           ("Defaults on Payment of Interest/Principal", "GOVERNANCE")]:
        v = cs(subj)
        check(f"#4 taxonomy rescue: '{subj}' -> {exp_type} (material)",
              v is not None and v[1] != "INFO" and v[0] == exp_type)
    check("#4 'Defaults on Payment...' is RED (debt default = credit-integrity RED)",
          cs("Defaults on Payment of Interest/Principal") == ("GOVERNANCE", "RED"))
    check("#4 guard: routine 'Sale of Shares' still DROPS (not elevated by 'sale or disposal')",
          cs("Sale of Shares") is None)

    # ---- CHEAP-HARDENING #2: future-dated beyond +24h slack is dropped; within-slack kept ----
    fut_items, fut_stats = build_items_for_ticker(
        "FUTX", "FUTX", _fixture_future_dated(), since_hours=48, now=_TEST_NOW,
        classify_fn=classify_fn, taxonomy=taxonomy)
    fut_urls = {it["url"] for it in fut_items}
    check("#2 within-slack (+6h) future row KEPT",
          "https://nsearchives.nseindia.com/corporate/FUT_OK.pdf" in fut_urls)
    check("#2 far-future (+72h) row DROPPED",
          "https://nsearchives.nseindia.com/corporate/FUT_BAD.pdf" not in fut_urls)
    check("#2 future_dropped stat counted the far-future row", fut_stats["future_dropped"] == 1)
    check("#2 future_dropped surfaces in the aggregate row_stats",
          "future_dropped" in fetch_universe(
              ["FUTX"], since_hours=48, sleep_s=0,
              fetch_fn=lambda s: (_fixture_future_dated(), "ok"), now=_TEST_NOW,
              classify_fn=classify_fn, taxonomy=taxonomy, screener_enabled=False)["_meta"]["row_stats"])

    # ---- CHEAP-HARDENING #3: same-PDF fragment fold is ORDER-INDEPENDENT ----
    # Build the dedup keys (urls) for the collision group in feed order AND reversed; the
    # per-subject url MUST be identical regardless of order (stable dedup_key across a feed reorder).
    base_rows = _fixture_same_pdf()
    fwd_items, _ = build_items_for_ticker("O1", "O1", base_rows, since_hours=48, now=_TEST_NOW,
                                          classify_fn=classify_fn, taxonomy=taxonomy)
    rev_items, _ = build_items_for_ticker("O2", "O2", list(reversed(base_rows)), since_hours=48,
                                          now=_TEST_NOW, classify_fn=classify_fn, taxonomy=taxonomy)
    fwd_map = {it["_subject"]: it["url"] for it in fwd_items}
    rev_map = {it["_subject"]: it["url"] for it in rev_items}
    check("#3 same-PDF url is order-INDEPENDENT (subject->url identical fwd vs reversed)",
          fwd_map == rev_map and len(fwd_map) == 2)
    check("#3 both collision rows are fragmented (neither keeps the bare shared PDF)",
          all("#" in u for u in fwd_map.values()))
    # A PDF used by only ONE subject keeps its bare url (no needless fragment).
    solo_items, _ = build_items_for_ticker(
        "SOLO", "SOLO",
        [{"an_dt": _an(_TEST_NOW - timedelta(hours=1)), "desc": "Audited quarterly results",
          "attchmntText": "x", "attchmntFile": "https://nsearchives.nseindia.com/corporate/SOLO.pdf"}],
        since_hours=48, now=_TEST_NOW, classify_fn=classify_fn, taxonomy=taxonomy)
    check("#3 single-subject PDF keeps its BARE url (no needless fragment)",
          solo_items and solo_items[0]["url"] == "https://nsearchives.nseindia.com/corporate/SOLO.pdf")

    # ---- fetch_universe with an injected fixture fetcher (NO network) ----
    def fake_fetch(symbol):
        if symbol == "GOODX":
            return _fixture_rows(), "ok"
        if symbol == "EMPTYX":
            return [], "ok"                       # reachable but nothing (quiet name)
        if symbol == "GONE":
            return None, "http_404"               # 404 -> skip, never invent
        return None, "neterror:Timeout"           # FLAKY -> skip
    dump = fetch_universe(["GOODX", "EMPTYX", "GONE", "FLAKY"],
                          since_hours=48, sleep_s=0, fetch_fn=fake_fetch, now=_TEST_NOW,
                          classify_fn=classify_fn, taxonomy=taxonomy, screener_enabled=False)
    check("only GOODX has news", list(dump["tickers"].keys()) == ["GOODX"])
    check("GOODX has 4 material items", len(dump["tickers"]["GOODX"]["news"]) == 4)
    check("3 tickers skipped (empty/404/neterror)", dump["_meta"]["tickers_skipped"] == 3)
    skip_reasons = {s["ticker"]: s["reason"] for s in dump["_meta"]["skipped"]}
    check("404 ticker skipped with http_404", "http_404" in skip_reasons.get("GONE", ""))
    check("net-error ticker skipped (no fabrication)",
          "neterror" in skip_reasons.get("FLAKY", ""))
    check("empty-feed ticker skipped (no_material_in_window)",
          "nse_no_material_in_window" in skip_reasons.get("EMPTYX", ""))
    check("_meta.source is nseindia", dump["_meta"]["source"] == NEWS_SOURCE)
    check("_meta.fetched_at present", bool(dump["_meta"]["fetched_at"]))
    check("_meta.since_hours recorded", dump["_meta"]["since_hours"] == 48)
    # MUST-FIX 2: the MIXED run above (GOODX fetched fine) is NOT a total fetch failure.
    check("mixed run (some fetched) -> _meta.total_fetch_failure False",
          dump["_meta"]["total_fetch_failure"] is False)
    check("mixed run -> _meta.fetch_failures counts only the network-failed tickers (GONE+FLAKY=2)",
          dump["_meta"]["fetch_failures"] == 2)

    # =======================================================================
    # MUST-FIX 2 — TOTAL FETCH FAILURE (blind NSE outage) vs a legit QUIET DAY.
    #   * all tickers fail to fetch (403/404/timeout)  -> total_fetch_failure True, main() exit 4
    #   * all tickers fetch OK but 0 material (quiet)   -> total_fetch_failure False, main() exit 0
    # The distinction is the whole point: a quiet day must NEVER be misread as an outage.
    # =======================================================================
    print("\n" + "-" * 66)
    print("  MUST-FIX 2 — total-fetch-failure (blind outage) vs quiet-day discrimination")
    print("-" * 66)

    # is_fetch_failure_reason unit-level: network reasons True, quiet-skip reason False.
    check("is_fetch_failure_reason('http_403') True", is_fetch_failure_reason("http_403"))
    check("is_fetch_failure_reason('http_404') True", is_fetch_failure_reason("http_404"))
    check("is_fetch_failure_reason('neterror:Timeout') True",
          is_fetch_failure_reason("neterror:Timeout"))
    check("is_fetch_failure_reason('urlerror:...') True",
          is_fetch_failure_reason("urlerror:[Errno 8] nodename"))
    check("is_fetch_failure_reason('no_material_in_window ...') False (quiet skip, NOT a failure)",
          is_fetch_failure_reason("no_material_in_window (rows=0, ...)") is False)

    # (A) TOTAL OUTAGE: every requested ticker 403s -> total_fetch_failure True.
    def all_fail_403(symbol):
        return None, "http_403"
    outage = fetch_universe(["A", "B", "C"], since_hours=48, sleep_s=0, fetch_fn=all_fail_403,
                            now=_TEST_NOW, classify_fn=classify_fn, taxonomy=taxonomy, screener_enabled=False)
    check("(A) all-403 outage -> _meta.total_fetch_failure True",
          outage["_meta"]["total_fetch_failure"] is True)
    check("(A) all-403 outage -> fetch_failures == tickers_requested (3)",
          outage["_meta"]["fetch_failures"] == 3 and outage["_meta"]["tickers_requested"] == 3)
    check("(A) all-403 outage -> still writes a FRESH fetched_at (fresh-but-blind)",
          bool(outage["_meta"]["fetched_at"]))

    # (B) QUIET DAY: every ticker fetches OK ([] rows) but 0 material -> NOT a total fetch failure.
    def all_quiet(symbol):
        return [], "ok"
    quiet = fetch_universe(["A", "B", "C"], since_hours=48, sleep_s=0, fetch_fn=all_quiet,
                           now=_TEST_NOW, classify_fn=classify_fn, taxonomy=taxonomy, screener_enabled=False)
    check("(B) quiet day (all fetch OK, 0 material) -> _meta.total_fetch_failure False",
          quiet["_meta"]["total_fetch_failure"] is False)
    check("(B) quiet day -> fetch_failures == 0 (nothing failed to fetch)",
          quiet["_meta"]["fetch_failures"] == 0)
    check("(B) quiet day -> tickers_with_news 0 but that is NOT an outage",
          quiet["_meta"]["tickers_with_news"] == 0)

    # (C) EMPTY UNIVERSE: nothing requested -> not spuriously flagged as an outage.
    empty = fetch_universe([], since_hours=48, sleep_s=0, fetch_fn=all_fail_403,
                           now=_TEST_NOW, classify_fn=classify_fn, taxonomy=taxonomy, screener_enabled=False)
    check("(C) empty universe -> total_fetch_failure False (guarded by len(work)>0)",
          empty["_meta"]["total_fetch_failure"] is False)

    # (D) main() EXIT CODES via a monkeypatched fetch_universe (no network). A total outage returns
    #     EXIT_TOTAL_FETCH_FAILURE (4); a quiet day returns 0. This is the exact signal 73 stage 1d
    #     keys on to NOT promote the blind tmp dump.
    _saved_fu = globals()["fetch_universe"]
    main_tmp = Path(tempfile.mkdtemp(prefix="news_main_exit_"))
    try:
        globals()["fetch_universe"] = lambda *a, **k: outage
        rc_outage = main(["--tickers", "A", "B", "C", "--out", str(main_tmp / "o.json"), "--sleep", "0"])
        globals()["fetch_universe"] = lambda *a, **k: quiet
        rc_quiet = main(["--tickers", "A", "B", "C", "--out", str(main_tmp / "q.json"), "--sleep", "0"])
    finally:
        globals()["fetch_universe"] = _saved_fu
        shutil.rmtree(main_tmp, ignore_errors=True)
    check(f"(D) main() on a total outage -> exit {EXIT_TOTAL_FETCH_FAILURE} [got {rc_outage}]",
          rc_outage == EXIT_TOTAL_FETCH_FAILURE)
    check(f"(D) main() on a quiet day -> exit 0 [got {rc_quiet}]", rc_quiet == 0)

    # ---- windowing knob: since_hours=6 keeps only the <6h rows ----
    dump6 = fetch_universe(["GOODX"], since_hours=6, sleep_s=0, fetch_fn=fake_fetch,
                           now=_TEST_NOW, classify_fn=classify_fn, taxonomy=taxonomy, screener_enabled=False)
    # In _fixture_rows, the fresh (3h) rows survive 6h; the 10h DEAL is now windowed out.
    kept6 = {it["_subject"] for it in dump6["tickers"].get("GOODX", {}).get("news", [])}
    check("since_hours=6 drops the 10h-old order (tighter window)",
          "Awarding of order(s)/contract(s)" not in kept6)
    check("since_hours=6 keeps the 3h-old results",
          "Audited quarterly results" in kept6)

    # ---- END-TO-END through the REAL 70 (no network): material subjects land MATERIAL,
    #      noise lands absent/INFO, dedup on url, re-ingest adds 0 new rows ----------------
    tmp = Path(tempfile.mkdtemp(prefix="news_test_"))
    dump_path = tmp / "news.json"
    dump_path.write_text(json.dumps(dump), encoding="utf-8")

    spec = importlib.util.spec_from_file_location(
        "m70_e2e", str(SCRIPT_DIR / "70_detect_material_events.py"))
    m70 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m70)

    db = tmp / "event_index.sqlite"
    rc = m70.main(["--db", str(db), str(dump_path)])
    check("70 ingest of our dump succeeds (rc 0)", rc == 0)

    con = m70.connect(db)
    rows = con.execute(
        "SELECT event_date, event_type, severity, source, url, headline "
        "FROM events WHERE ticker='GOODX' ORDER BY headline").fetchall()
    con.close()
    print("      70 ingested GOODX rows:")
    for r in rows:
        print(f"        {r['event_date']} | {r['event_type']:<10} | {r['severity']:<8} | "
              f"src={r['source']:<8} | {r['headline']}")
    check("70 ingested exactly the 4 material rows", len(rows) == 4)
    # Phase-2 WIRED (make-it-real): 70 now resolves the PRIMARY dump's row-source from the dump's
    # OWN _meta.source (USE_DUMP_META_SOURCE), so a plain `70 <dump>` on a fetch_news.py dump tags
    # these rows 'nseindia' (their true origin) — NOT the legacy hardcoded 'indmoney'. Our dump's
    # _meta.source is NEWS_SOURCE='nseindia' (asserted above), so the ingested rows carry 'nseindia'.
    check("70 tags the primary dump's rows with the dump's _meta.source ('nseindia', Phase-2)",
          all(r["source"] == NEWS_SOURCE for r in rows))
    check("all 4 GOODX rows MATERIAL/RED (none INFO)",
          all(r["severity"] in ("MATERIAL", "RED") for r in rows))
    check("all 4 GOODX rows dated to the filed date (2026-07-01)",
          all(r["event_date"] == "2026-07-01" for r in rows))
    check("results row landed RESULTS",
          any(r["event_type"] == "RESULTS" for r in rows))
    check("order row landed DEAL", any(r["event_type"] == "DEAL" for r in rows))
    check("resignation row landed GOVERNANCE/RED",
          any(r["event_type"] == "GOVERNANCE" and r["severity"] == "RED" for r in rows))
    check("outcome-of-board-meeting row landed material (taxonomy rescue, end-to-end)",
          any("Outcome of Board Meeting" in r["headline"] and r["severity"] != "INFO" for r in rows))
    check("no noise/info subject leaked into the index",
          not any("Trading Window" in r["headline"] or "Allotment of shares" in r["headline"]
                  or "Change in Director" in r["headline"] for r in rows))

    # re-ingest -> 0 new rows (dedup on url)
    con = m70.connect(db)
    before = con.execute("SELECT count(*) FROM events WHERE ticker='GOODX'").fetchone()[0]
    con.close()
    m70.main(["--db", str(db), str(dump_path)])
    con = m70.connect(db)
    after = con.execute("SELECT count(*) FROM events WHERE ticker='GOODX'").fetchone()[0]
    con.close()
    check("re-ingest same dump adds 0 new rows (dedup on url)", before == after)

    # material query surfaces them (proves they are in the material set)
    con = m70.connect(db)
    mat = m70.query_material(con, "GOODX", "2026-06-01")
    con.close()
    check("70 --query surfaces the material rows", len(mat) == 4)

    # ---- MUST-FIX #1 END-TO-END: 'Results of Postal Ballot' survives through the REAL 70 ----
    pb_dump = fetch_universe(
        ["PBALLOT"], since_hours=48, sleep_s=0,
        fetch_fn=lambda s: (_fixture_postal_ballot(), "ok"), now=_TEST_NOW,
        classify_fn=classify_fn, taxonomy=taxonomy, screener_enabled=False)
    pb_path = tmp / "pb.json"
    pb_path.write_text(json.dumps(pb_dump), encoding="utf-8")
    pb_db = tmp / "pb.sqlite"
    m70.main(["--db", str(pb_db), str(pb_path)])
    con = m70.connect(pb_db)
    pb_rows = con.execute(
        "SELECT event_type, severity, headline FROM events WHERE ticker='PBALLOT'").fetchall()
    con.close()
    pb_heads = {r["headline"]: (r["event_type"], r["severity"]) for r in pb_rows}
    print(f"      70 ingested PBALLOT rows: {pb_heads}")
    check("#1 e2e: 'Results of Postal Ballot' landed RESULTS/MATERIAL in the REAL 70 index",
          pb_heads.get("Results of Postal Ballot") == ("RESULTS", "MATERIAL"))
    check("#1 e2e: the noise/notice postal-ballot rows did NOT reach the index",
          "Notice of Postal Ballot" not in pb_heads and "Postal Ballot" not in pb_heads)

    # ---- PW-12: screener.in second provider (offline fixture; degrade-safe) ----
    def _fixture_screener_html() -> str:
        return '''
        <ul class="list-links">
          <li class="overflow-wrap-anywhere">
            <a href="https://www.bseindia.com/stockinfo/AnnPdfOpen.aspx?Pname=scr_obm.pdf"
               target="_blank" rel="noopener noreferrer">
              Outcome of Board Meeting
              <div class="ink-600 smaller">30 Jun - Board approved unaudited Q1 results.</div>
            </a>
          </li>
          <li class="overflow-wrap-anywhere">
            <a href="https://www.bseindia.com/stockinfo/AnnPdfOpen.aspx?Pname=scr_tw.pdf"
               target="_blank" rel="noopener noreferrer">
              Closure of Trading Window
              <div class="ink-600 smaller">28 Jun - Trading window closed until results.</div>
            </a>
          </li>
        </ul>'''

    scr_rows = parse_screener_announcements(_fixture_screener_html())
    check("screener parse finds 2 announcement rows", len(scr_rows) == 2)
    scr_items, scr_stats = build_screener_items_for_ticker(
        "SCRX", "SCRX", scr_rows, since_hours=48, now=_TEST_NOW,
        classify_fn=classify_fn, taxonomy=taxonomy)
    check("screener keeps material Outcome of Board Meeting", len(scr_items) == 1)
    check("screener drops Trading Window noise",
          scr_items and "Outcome of Board Meeting" in scr_items[0]["title"])
    check("screener item cites real PDF url",
          scr_items[0]["url"].startswith("https://www.bseindia.com/stockinfo/"))
    check("screener description is neutral (no body bleed)",
          "Q1 results" not in scr_items[0]["description"])

    def fake_screener_only(slug):
        if slug == "SCONLY":
            return _fixture_screener_html(), "ok"
        return None, "http_404"

    scr_dump = fetch_universe(
        ["SCONLY"], since_hours=48, sleep_s=0,
        fetch_fn=lambda s: ([], "ok"),
        screener_fetch_fn=fake_screener_only, screener_enabled=True,
        now=_TEST_NOW, classify_fn=classify_fn, taxonomy=taxonomy)
    check("screener-only ticker surfaces via 2nd provider",
          "SCONLY" in scr_dump["tickers"] and len(scr_dump["tickers"]["SCONLY"]["news"]) == 1)
    check("_meta.provenance.screener items recorded",
          scr_dump["_meta"]["provenance"]["screener"]["items"] == 1)
    check("_meta.provenance.nse items recorded (0 here)",
          scr_dump["_meta"]["provenance"]["nse"]["items"] == 0)

    shutil.rmtree(tmp, ignore_errors=True)

    print("=" * 70)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 70)
    return 0 if ok else 1


def _detector_parses(title: str) -> str | None:
    """Helper for the test: run the REAL 70.parse_event_date on a title we built."""
    spec = importlib.util.spec_from_file_location(
        "m70_parse", str(SCRIPT_DIR / "70_detect_material_events.py"))
    m70 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m70)
    return m70.parse_event_date(title)


# ---------------------------------------------------------------------------
# Entry point — mirrors fetch_shareholding.main
# ---------------------------------------------------------------------------
def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Fetch REAL dated+cited corporate announcements (NSE corporate-announcements API) "
                    "into the primary news dump 70 consumes. Windowed + classified on the subject; "
                    "NOISE dropped; degrade-safe; never fabricates a date/number/citation.")
    ap.add_argument("--tickers", nargs="+", metavar="T",
                    help="Only these tickers (default: the full sweep universe).")
    ap.add_argument("--held-only", action="store_true",
                    help="Use the held (~90) universe instead of the full sweep set.")
    ap.add_argument("--out", default=str(DEFAULT_OUT),
                    help=f"Write the news dump here (default: {DEFAULT_OUT}).")
    ap.add_argument("--since-hours", type=int, default=48, metavar="H",
                    help="Keep only announcements filed in the last H hours (default 48; the feed "
                         "is ~1000 rolling rows so windowing is mandatory).")
    ap.add_argument("--limit", type=int, default=None,
                    help="Cap the number of tickers this run (politeness / testing).")
    ap.add_argument("--sleep", type=float, default=1.5, metavar="SEC",
                    help="Seconds to sleep between requests (default 1.5; be polite to NSE).")
    ap.add_argument("--test", action="store_true",
                    help="Run the offline self-test (fixture NSE JSON, NO network).")
    args = ap.parse_args(argv)

    if args.test:
        return _test()

    if args.tickers:
        universe = [t.upper() for t in args.tickers]
        src = "explicit --tickers"
    elif args.held_only:
        universe = sorted(held_tickers())
        src = "held universe"
    else:
        universe = sorted(sweep_tickers())
        src = "sweep universe (dashboard ∪ held)"

    print(f"[news] source=NSE corporate-announcements  universe={len(universe)} ({src})  "
          f"since_hours={args.since_hours}  sleep={args.sleep}s"
          + (f"  limit={args.limit}" if args.limit else ""))

    dump = fetch_universe(universe, since_hours=args.since_hours, sleep_s=args.sleep,
                          limit=args.limit)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dump, indent=2, ensure_ascii=False), encoding="utf-8")

    m = dump["_meta"]
    print("=" * 70)
    print(f"[news] wrote {out}")
    print(f"[news] tickers_with_news={m['tickers_with_news']}  total_items={m['total_items']}  "
          f"skipped={m['tickers_skipped']}  fetch_failures={m['fetch_failures']}  "
          f"(taxonomy v{m['taxonomy_version']})")
    print(f"[news] row_stats={m['row_stats']}")
    # TOTAL FETCH FAILURE -> DISTINCT non-zero exit (4). Every requested ticker failed to fetch for
    # a network/parse reason (a total NSE outage/block): the dump is fresh-but-BLIND. 73 stage 1d
    # keys on exit 4 to NOT promote this blind tmp dump (keep the last-good), so the time-based
    # freshness gate correctly ages the last-good past its ceiling -> stale-input + alert, never a
    # silent "nothing material". A QUIET DAY (fetch ok, 0 material) is NOT this case -> exit 0/fresh.
    if m.get("total_fetch_failure"):
        print(f"[news] TOTAL FETCH FAILURE: all {m['tickers_requested']} requested ticker(s) failed "
              f"to fetch (network/parse) — returning exit {EXIT_TOTAL_FETCH_FAILURE} (BLIND dump; "
              f"73 will NOT promote it).")
        print("=" * 70)
        return EXIT_TOTAL_FETCH_FAILURE
    print(f"[news] NEXT: 70_detect_material_events.py {out}")
    print("=" * 70)
    # Success even if 0 news (degrade-safe: a quiet day / a source down is not an error, as long as
    # SOME ticker fetched). Only the dump write failing, or a TOTAL fetch failure (handled above), is
    # a non-zero exit.
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
