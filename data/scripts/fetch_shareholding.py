#!/usr/bin/env python3
"""fetch_shareholding.py — REAL quarterly shareholding-delta source for the col-N 📰 pipeline.

WHAT THIS IS
  The deferred "ownership-delta SOURCE" for the news-aware col-N pipeline. Phase 2 proved the
  live INDmoney MCP exposes only segments=["analyst","news"] — NO shareholding/FII/DII/MF data
  (`networth_holdings` is the USER's own portfolio, not market shareholding). So the ownership
  source was DEFERRED, never fabricated. This script fills that gap with a REAL, reachable,
  headless source: the screener.in quarterly shareholding-pattern table.

  It is the FETCH half of the fetch != process split (mirrors 70's docstring): it produces a
  JSON "ownership dump" in EXACTLY the shape `70_detect_material_events.py --ownership-dump`
  consumes. 70 then classifies + UPSERTs the rows (source="indmoney:ownership"), and
  coln_news_segment.py renders the latest one as a dated 📰 clause in col N.

  NB the source-tag stays "indmoney:ownership" (the contract 70/78/coln already key on). This
  script's titles carry a real screener.in URL + the filed quarter, so the provenance is honest
  even though the tag name predates this source.

SOURCE: screener.in shareholding-pattern table  (https://www.screener.in/company/<SLUG>/)
  * Server-rendered (no JS needed): the `#shareholding` section ships in the raw HTML, so a
    plain headless GET sees the full quarterly table (Promoters / FIIs / DIIs / Government /
    Public, ~12 quarters of filed %). Verified reachable headless 2026-06-25.
  * SLUG = the NSE symbol for ~95% of names. A small KNOWN_SLUG_ALIASES map fixes the handful
    that differ (e.g. dashboard IGI -> screener IGIL). A 404 / unknown slug is SKIPPED + logged,
    never guessed.
  * The numbers are the EXACT filed percentages copied from the table — never computed,
    never invented. The Q-o-Q DELTA is a subtraction of two filed numbers (cur - prev).

NO FABRICATION (Phase 2's whole point)
  * If a ticker's page 404s / times out / has no shareholding table / has < 2 quarters / a
    cell is unparseable -> the ticker is SKIPPED with a logged reason. NOTHING is invented.
  * A holding % only ever appears in a dump if it was literally parsed from the table.
  * The source URL in every emitted item is the real screener.in page actually fetched.

DUMP SHAPE (EXACTLY what 70 --ownership-dump expects; same shape as a news dump)
  {
    "_meta": { ...provenance: source, fetched_at, quarter, deltas counts... },
    "tickers": {
      "<TICKER>": {
        "slug": "<screener-slug>",
        "quarter": "YYYY-MM-DD",          # the LATEST filed quarter (informational)
        "news": [                          # 70 reads payload["news"]; items are SHP deltas
          {
            "title": "<Ticker> FII stake +2.2pp to 20.4% - DD Mon, YYYY",
            "description": "<full sentence with both filed numbers + source + quarter>",
            "url": "https://www.screener.in/company/<SLUG>/#shareholding",
            "sentiment": "neutral"        # ownership deltas are verdict-neutral reportage
          }, ...
        ]
      }, ...
    }
  }

  WHY the delta lives IN the title: coln_news_segment.event_to_clause()'s `_ok()` guard FORBIDS
  any digit in the rendered clause that is not present in the stored headline (the date-stripped
  title). Putting "+2.2pp to 20.4%" in the title lets the 📰 clause surface it VERBATIM without
  tripping the no-foreign-digit guard. The title is also worded so 70.classify() lands it as
  FILING / MATERIAL (ownership-change keywords: "FII stake", "DII stake", "MF stake",
  "promoter buys") — NOT RED (RED is reserved for pledge / promoter-SELL / SEBI / probe) and
  NOT RESULTS (we avoid "Qn FYnn" phrasing in the title that would pull in the RESULTS category).

DEDUP / IDEMPOTENCY (quarterly cadence)
  One item per (ticker, shareholder-class) per LATEST quarter. event_date = the filed quarter's
  month-end date (e.g. Mar 2026 -> 2026-03-31). dedup_key = the screener URL (carried in `url`),
  so 70's UNIQUE(ticker, event_date, dedup_key) makes re-runs WITHIN the same quarter add 0 new
  rows. (All classes of one ticker share the same URL+date; to keep them DISTINCT rows we fold
  the class into the url fragment, e.g. .../#shareholding-FIIs — see _item_url. The 📰 layer only
  ever shows the single most-recent, so multiple same-quarter classes coexist harmlessly.)
  When the next quarter is filed, the new event_date makes them fresh rows automatically.

CLI
  fetch_shareholding.py                         # sweep universe (held∪dashboard), write default dump
  fetch_shareholding.py --tickers BEL CAMS      # only these tickers
  fetch_shareholding.py --held-only             # only the held (~90) set
  fetch_shareholding.py --out PATH              # write the dump here (default below)
  fetch_shareholding.py --min-delta 0.5         # only emit a class whose |Qo Q delta| >= this pp
  fetch_shareholding.py --limit 20              # cap tickers this run (politeness / testing)
  fetch_shareholding.py --sleep 1.5             # seconds between requests (default 1.5; be polite)
  fetch_shareholding.py --test                  # offline self-test (fixture HTML; no network)
  # END-TO-END (manual / orchestrated):
  fetch_shareholding.py --tickers BEL --out /tmp/shp.json
  70_detect_material_events.py <primary.json> --ownership-dump /tmp/shp.json
  coln_news_segment.py --ticker BEL

ENV/VENV (repo pattern): run under the repo venv
  .venv/bin/python data/scripts/fetch_shareholding.py
  No creds needed (public page). STANDARD LIBRARY ONLY (urllib, json, re, html, argparse,
  datetime, time, pathlib) — no new deps, mirrors 70/44/coln_news_segment.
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

from nse_symbols import screener_slug  # noqa: E402
import argparse
import html as _html
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths (mirror 70_detect_material_events.py / coln_news_segment.py)
# ---------------------------------------------------------------------------
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_OUT = STATE_DIR / "shareholding_dump.json"

# The source-tag 70/78/coln already key ownership rows on. Kept stable on purpose.
OWNERSHIP_SOURCE = "indmoney:ownership"

# Shared sweep universe (FULL dashboard ∪ held). Degrade-safe inside held_universe.
sys.path.insert(0, str(SCRIPT_DIR))
from held_universe import sweep_tickers, held_tickers  # noqa: E402

SCREENER_URL = "https://www.screener.in/company/{slug}/"
_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

# Dashboard-ticker -> screener-slug overrides for the handful where the slug differs from the
# NSE symbol the dashboard uses. EXTEND as real mismatches are found; a missing/unknown slug is
# SKIPPED + logged, never guessed. (IGI confirmed: NSE symbol IGIL is the screener slug.)
# screener row-label (after tag-strip + +/- strip) -> canonical shareholder class we emit.
# We only surface the institutional / promoter classes that move IV-relevant ownership.
_CLASS_LABELS = {
    "promoters": "Promoters",
    "promoter": "Promoters",
    "fiis": "FIIs",
    "fii": "FIIs",
    "diis": "DIIs",
    "dii": "DIIs",
}

# How each class is phrased in the title. The phrasing is chosen so 70.classify() lands FILING
# (ownership keyword) — NOT RED, NOT RESULTS. "stake" wording matches the FILING keywords
# "fii stake" / "dii stake"; an UP promoter move uses "promoter buys" (a FILING keyword), a DOWN
# promoter move uses a neutral "promoter stake" (NEVER "promoter sell", which is GOVERNANCE/RED).
def _class_phrase(klass: str, delta_pp: float) -> str:
    if klass == "Promoters":
        return "promoter buys" if delta_pp > 0 else "promoter stake"
    if klass == "FIIs":
        return "FII stake"
    if klass == "DIIs":
        return "DII stake"
    return f"{klass} stake"


# Month-name -> number, for parsing screener's "Mon YYYY" quarter headers.
_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
# Last calendar day of each month (Mar->31, Jun->30, Sep->30, Dec->31), leap-safe for Feb.
def _month_end(year: int, month: int) -> date:
    if month == 12:
        return date(year, 12, 31)
    first_next = date(year + (month // 12), (month % 12) + 1, 1)
    return date.fromordinal(first_next.toordinal() - 1)


def _quarter_to_iso(qhdr: str) -> str | None:
    """'Mar 2026' -> '2026-03-31' (month-end). None if unparseable."""
    m = re.match(r"\s*([A-Za-z]{3,4})\.?\s*(\d{4})\s*$", qhdr or "")
    if not m:
        return None
    mon = _MONTHS.get(m.group(1).lower()) or _MONTHS.get(m.group(1).lower()[:3])
    if not mon:
        return None
    try:
        return _month_end(int(m.group(2)), mon).isoformat()
    except ValueError:
        return None


def _quarter_label(qhdr: str) -> str:
    """'Mar 2026' -> a clean 'Mon YYYY' label for the title's date suffix is NOT used here;
    the title date suffix is the FILED-quarter month-end in '- DD Mon, YYYY' form (70's parser).
    This helper just normalises whitespace for the description's quarter mention."""
    return re.sub(r"\s+", " ", (qhdr or "")).strip()


# ---------------------------------------------------------------------------
# Fetch (degrade-safe single GET)
# ---------------------------------------------------------------------------
def _fetch_html(slug: str, *, timeout: int = 20, min_interval: float = 1.5) -> tuple[str | None, str]:
    """GET the screener company page. Returns (html_or_None, status_note).

    Degrade-safe: any HTTP error / timeout / network error returns (None, reason) — NEVER raises.
    A 404 means the slug is wrong/unknown for screener; the caller skips + logs it.

    Shares the cross-script screener.in politeness budget with fetch_news.py (PW-12) via
    screener_polite.wait_turn / mark_request so stage-1c shareholding and stage-1d news do not
    double-hit the domain inside the minimum interval."""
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


# ---------------------------------------------------------------------------
# Parse the shareholding-pattern table out of the page HTML
# ---------------------------------------------------------------------------
def parse_shareholding(doc: str) -> dict | None:
    """Parse screener's quarterly shareholding-pattern table.

    Returns {"quarters": [iso,...], "quarter_headers": [str,...],
             "classes": {"FIIs":[float,...], "DIIs":[...], "Promoters":[...]}}
    aligned column-for-column, or None if the table / a usable shape is absent.

    PURE PARSE: copies the filed percentages verbatim; computes nothing here.
    """
    if not doc:
        return None
    i = doc.find('id="shareholding"')
    if i < 0:
        return None
    sect = doc[i:i + 14000]
    tm = re.search(r"<table[^>]*>(.*?)</table>", sect, re.S)
    if not tm:
        return None
    tbl = tm.group(1)

    headers = re.findall(r"<th[^>]*>\s*([A-Za-z]{3}\s*\d{4})\s*</th>", tbl)
    if len(headers) < 2:
        return None
    quarters = [_quarter_to_iso(h) for h in headers]
    # require every header to parse (alignment must be exact)
    if any(q is None for q in quarters):
        return None

    classes: dict[str, list[float]] = {}
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tbl, re.S):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if not cells:
            continue
        raw_label = re.sub(r"<[^>]+>", " ", cells[0])
        # strip the +/- expander glyphs screener injects, normalise
        label = _html.unescape(raw_label).replace("+", " ").replace("-", " ")
        label = re.sub(r"\s+", " ", label).strip().lower()
        klass = _CLASS_LABELS.get(label)
        if not klass:
            continue
        nums: list[float] = []
        for c in cells[1:]:
            txt = re.sub(r"<[^>]+>", "", c).replace("%", "").strip()
            if re.fullmatch(r"[\d.]+", txt):
                try:
                    nums.append(float(txt))
                except ValueError:
                    nums.append(float("nan"))
            else:
                nums.append(float("nan"))
        # keep only if the row has at least as many numeric cells as quarters (alignment)
        if len(nums) >= len(quarters):
            classes[klass] = nums[: len(quarters)]

    if not classes:
        return None
    return {"quarters": quarters, "quarter_headers": headers, "classes": classes}


# ---------------------------------------------------------------------------
# Build dump items (REAL deltas only; no fabrication)
# ---------------------------------------------------------------------------
def _fmt_pp(v: float) -> str:
    """Signed percentage-point string with the sign always shown: +2.20 -> '+2.2pp'."""
    s = f"{v:+.1f}".rstrip("0").rstrip(".")
    # ensure a sign survived (e.g. '+2' not '2'); f"{:+}" guarantees it, but be safe
    if not s.startswith(("+", "-")):
        s = "+" + s
    return f"{s}pp"


def _fmt_pct(v: float) -> str:
    """Filed percentage as shown: 20.40 -> '20.4%'."""
    return f"{round(v, 2):g}%"


def _item_url(slug: str, klass: str) -> str:
    """Per-class URL so all classes of one ticker stay DISTINCT dedup rows in 70 (the dedup_key
    is the url). The fragment names the class; the page is the same real screener.in page."""
    return SCREENER_URL.format(slug=slug) + f"#shareholding-{klass}"


def _title_date_suffix(quarter_iso: str) -> str:
    """'2026-03-31' -> '- 31 Mar, 2026' (the exact trailing form 70.parse_event_date expects)."""
    d = date.fromisoformat(quarter_iso)
    return f"- {d.day} {d.strftime('%b')}, {d.year}"


def build_items_for_ticker(ticker: str, slug: str, parsed: dict,
                           *, min_delta: float) -> list[dict]:
    """Compute the LATEST-quarter Q-o-Q delta for each tracked class and emit dump items.

    REAL numbers only: prev and cur are filed percentages from the table; the delta is cur-prev.
    A class is SKIPPED (no item) when: < 2 quarters, a NaN in the last two cells, or
    |delta| < min_delta (an immaterial wiggle). Returns [] if nothing material moved."""
    quarters = parsed["quarters"]
    if len(quarters) < 2:
        return []
    cur_iso = quarters[-1]
    cur_hdr = _quarter_label(parsed["quarter_headers"][-1])
    prev_hdr = _quarter_label(parsed["quarter_headers"][-2])
    date_suffix = _title_date_suffix(cur_iso)

    items: list[dict] = []
    # Stable, readable order: Promoters, FIIs, DIIs (only those present).
    for klass in ("Promoters", "FIIs", "DIIs"):
        series = parsed["classes"].get(klass)
        if not series or len(series) < 2:
            continue
        prev, cur = series[-2], series[-1]
        if prev != prev or cur != cur:  # NaN check
            continue
        delta = round(cur - prev, 2)
        if abs(delta) < min_delta:
            continue
        phrase = _class_phrase(klass, delta)
        # Title carries the delta + new level VERBATIM so the 📰 clause can surface them and the
        # FILING classifier fires. Worded to avoid RESULTS keywords (no 'Qn FYnn').
        title = f"{ticker} {phrase} {_fmt_pp(delta)} to {_fmt_pct(cur)} {date_suffix}"
        direction = "rose" if delta > 0 else "fell"
        # NB wording avoids RESULTS-category keywords ("quarterly", "Qn FYnn", "net profit")
        # so 70.classify() lands FILING (the ownership keyword), not RESULTS. The shareholder
        # class + both filed levels + the delta are all stated, all copied from the table.
        description = (
            f"{klass} holding {direction} from {_fmt_pct(prev)} (as of {prev_hdr}) to "
            f"{_fmt_pct(cur)} (as of {cur_hdr}), a {_fmt_pp(delta)} change, per the "
            f"screener.in shareholding pattern. Ownership change only; verdict-neutral."
        )
        items.append({
            "title": title,
            "description": description,
            "url": _item_url(slug, klass),
            "sentiment": "neutral",
            # extra provenance fields 70 ignores but humans/audits can read:
            "_class": klass,
            "_prev_pct": prev,
            "_cur_pct": cur,
            "_delta_pp": delta,
            "_quarter": cur_iso,
        })
    return items


# ---------------------------------------------------------------------------
# Orchestrate the sweep (degrade-safe, rate-limited)
# ---------------------------------------------------------------------------
def resolve_slug(ticker: str) -> str:
    return screener_slug(ticker)


def fetch_universe(tickers: list[str], *, min_delta: float, sleep_s: float,
                   limit: int | None = None,
                   fetch_fn=_fetch_html) -> dict:
    """Fetch + parse + build items for each ticker. Returns the full dump dict.

    DEGRADE-SAFE per ticker: a fetch failure / missing table / no material delta is recorded in
    `_meta.skipped` with a reason and the ticker is omitted from `tickers` — NEVER fabricated.
    `fetch_fn` is injectable so --test drives it with fixture HTML (no network).
    """
    out_tickers: dict[str, dict] = {}
    skipped: list[dict] = []
    fetched = 0
    work = tickers[:limit] if limit else tickers

    for idx, ticker in enumerate(work):
        slug = resolve_slug(ticker)
        doc, note = fetch_fn(slug)
        fetched += 1
        if doc is None:
            skipped.append({"ticker": ticker, "slug": slug, "reason": note})
            print(f"[shp][skip] {ticker} (slug={slug}): fetch {note}", file=sys.stderr)
        else:
            parsed = parse_shareholding(doc)
            if parsed is None:
                skipped.append({"ticker": ticker, "slug": slug, "reason": "no_shareholding_table"})
                print(f"[shp][skip] {ticker} (slug={slug}): no shareholding table parsed",
                      file=sys.stderr)
            else:
                items = build_items_for_ticker(ticker, slug, parsed, min_delta=min_delta)
                if not items:
                    skipped.append({"ticker": ticker, "slug": slug,
                                    "reason": "no_material_delta"})
                    print(f"[shp][skip] {ticker}: no class moved >= {min_delta}pp Q-o-Q")
                else:
                    out_tickers[ticker] = {
                        "slug": slug,
                        "quarter": parsed["quarters"][-1],
                        "news": items,
                    }
                    deltas = ", ".join(
                        f"{it['_class']} {_fmt_pp(it['_delta_pp'])}" for it in items)
                    print(f"[shp][ok]   {ticker}: {len(items)} delta(s) [{deltas}]  "
                          f"quarter={parsed['quarters'][-1]}")
        # politeness: sleep BETWEEN requests, not after the last one
        if sleep_s > 0 and idx < len(work) - 1:
            time.sleep(sleep_s)

    total_items = sum(len(v["news"]) for v in out_tickers.values())
    dump = {
        "_meta": {
            "artifact": "shareholding_dump",
            "source": "screener.in",
            "source_tag": OWNERSHIP_SOURCE,
            "description": ("Quarterly FII/DII/promoter shareholding-DELTA events parsed from "
                            "the screener.in shareholding-pattern table. REAL filed numbers; "
                            "deltas = cur-prev of two filed quarters. For 70 --ownership-dump."),
            "fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "fetched_by": "fetch_shareholding.py",
            "min_delta_pp": min_delta,
            "tickers_requested": len(work),
            "tickers_fetched": fetched,
            "tickers_with_deltas": len(out_tickers),
            "tickers_skipped": len(skipped),
            "total_items": total_items,
            "skipped": skipped,
            "item_shape": ("{title, description, url, sentiment} — date embedded at end of "
                           "title as '- DD Mon, YYYY' (the filed quarter month-end)"),
        },
        "tickers": out_tickers,
    }
    return dump


# ---------------------------------------------------------------------------
# Self-test (fixture HTML; NO network)
# ---------------------------------------------------------------------------
_FIXTURE_HTML = """
<html><body>
<section id="shareholding">
<div class="responsive-holder">
<table class="data-table">
<thead><tr>
  <th></th>
  <th>Dec 2025</th>
  <th>Mar 2026</th>
</tr></thead>
<tbody>
<tr><td class="text"><button>Promoters <i>+</i></button></td><td>50.00%</td><td>52.50%</td></tr>
<tr><td class="text"><button>FIIs <i>+</i></button></td><td>18.20%</td><td>20.40%</td></tr>
<tr><td class="text"><button>DIIs <i>+</i></button></td><td>12.00%</td><td>11.85%</td></tr>
<tr><td class="text"><button>Government <i>+</i></button></td><td>0.17%</td><td>0.17%</td></tr>
<tr><td class="text"><button>Public <i>+</i></button></td><td>19.63%</td><td>15.08%</td></tr>
<tr><td class="text">No. of Shareholders</td><td>1,00,000</td><td>1,10,000</td></tr>
</tbody>
</table>
</div>
</section>
</body></html>
"""

# A page with NO shareholding section (degrade path).
_FIXTURE_NO_TABLE = "<html><body><section id='profit-loss'>nothing here</section></body></html>"


def _test() -> int:
    import tempfile
    import importlib.util

    print("=" * 66)
    print("fetch_shareholding.py --test (offline; fixture HTML, NO network)")
    print("=" * 66)
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}")

    # ---- quarter-header parsing ----
    check("'Mar 2026' -> 2026-03-31", _quarter_to_iso("Mar 2026") == "2026-03-31")
    check("'Jun 2025' -> 2025-06-30", _quarter_to_iso("Jun 2025") == "2025-06-30")
    check("'Dec 2024' -> 2024-12-31", _quarter_to_iso("Dec 2024") == "2024-12-31")
    check("garbage header -> None", _quarter_to_iso("Q4 FY26") is None)

    # ---- formatting helpers ----
    check("_fmt_pp(+2.2) -> '+2.2pp'", _fmt_pp(2.2) == "+2.2pp")
    check("_fmt_pp(-0.42) -> '-0.4pp'", _fmt_pp(-0.42) == "-0.4pp")
    check("_fmt_pct(20.40) -> '20.4%'", _fmt_pct(20.40) == "20.4%")
    check("_title_date_suffix -> '- 31 Mar, 2026'",
          _title_date_suffix("2026-03-31") == "- 31 Mar, 2026")

    # ---- parse the fixture table ----
    parsed = parse_shareholding(_FIXTURE_HTML)
    check("fixture parses", parsed is not None)
    check("fixture quarters aligned", parsed["quarters"] == ["2025-12-31", "2026-03-31"])
    check("fixture FIIs series", parsed["classes"]["FIIs"] == [18.20, 20.40])
    check("fixture Promoters series", parsed["classes"]["Promoters"] == [50.00, 52.50])
    check("fixture DIIs series", parsed["classes"]["DIIs"] == [12.00, 11.85])

    # ---- no-table page -> None (degrade) ----
    check("no-shareholding page -> None", parse_shareholding(_FIXTURE_NO_TABLE) is None)
    check("empty doc -> None", parse_shareholding("") is None)

    # ---- build items: REAL deltas, FILING-wording, delta in title ----
    items = build_items_for_ticker("FIXT", "FIXT", parsed, min_delta=0.5)
    by_class = {it["_class"]: it for it in items}
    # FII +2.2, Promoter +2.5 are material; DII -0.15 is below 0.5pp -> dropped
    check("FII delta emitted (+2.2pp)", "FIIs" in by_class
          and by_class["FIIs"]["_delta_pp"] == 2.20)
    check("Promoter delta emitted (+2.5pp)", "Promoters" in by_class
          and by_class["Promoters"]["_delta_pp"] == 2.50)
    check("DII immaterial delta DROPPED (|-0.15| < 0.5)", "DIIs" not in by_class)
    fii = by_class["FIIs"]
    check("FII title carries the delta verbatim ('+2.2pp')", "+2.2pp" in fii["title"])
    check("FII title carries the new level verbatim ('20.4%')", "20.4%" in fii["title"])
    check("FII title has the filed-quarter date suffix", "- 31 Mar, 2026" in fii["title"])
    check("FII title uses FILING wording 'FII stake'", "FII stake" in fii["title"])
    prom = by_class["Promoters"]
    check("UP promoter uses 'promoter buys' (FILING)", "promoter buys" in prom["title"])
    check("item url is a real screener.in URL", fii["url"].startswith(
        "https://www.screener.in/company/FIXT/"))

    # A DOWN promoter move must NEVER say 'promoter sell' (that is GOVERNANCE/RED).
    down_parsed = {"quarters": ["2025-12-31", "2026-03-31"],
                   "quarter_headers": ["Dec 2025", "Mar 2026"],
                   "classes": {"Promoters": [55.0, 52.0]}}
    down_items = build_items_for_ticker("DOWNX", "DOWNX", down_parsed, min_delta=0.5)
    check("DOWN promoter avoids 'promoter sell' (not RED-triggering)",
          down_items and "promoter sell" not in down_items[0]["title"].lower())
    check("DOWN promoter uses neutral 'promoter stake'",
          down_items and "promoter stake" in down_items[0]["title"])

    # ---- min_delta filter: nothing material -> no items ----
    flat_parsed = {"quarters": ["2025-12-31", "2026-03-31"],
                   "quarter_headers": ["Dec 2025", "Mar 2026"],
                   "classes": {"FIIs": [20.00, 20.05]}}
    check("flat (<min) -> no items", build_items_for_ticker(
        "FLAT", "FLAT", flat_parsed, min_delta=0.5) == [])

    # ---- < 2 quarters -> no items (never invent a delta from one number) ----
    one_q = {"quarters": ["2026-03-31"], "quarter_headers": ["Mar 2026"],
             "classes": {"FIIs": [20.0]}}
    check("single quarter -> no items", build_items_for_ticker(
        "ONEQ", "ONEQ", one_q, min_delta=0.5) == [])

    # ---- fetch_universe with injected fixture fetcher (NO network) ----
    def fake_fetch(slug):
        if slug == "GOODX":
            return _FIXTURE_HTML, "ok"
        if slug == "NOTABLEX":
            return _FIXTURE_NO_TABLE, "ok"
        if slug == "GONE":
            return None, "http_404"           # 404 -> skip, never invent
        return None, "neterror:Timeout"
    dump = fetch_universe(["GOODX", "NOTABLEX", "GONE", "FLAKY"],
                          min_delta=0.5, sleep_s=0, fetch_fn=fake_fetch)
    check("only GOODX has items", list(dump["tickers"].keys()) == ["GOODX"])
    check("3 tickers skipped (no-table/404/neterror)", dump["_meta"]["tickers_skipped"] == 3)
    skip_reasons = {s["ticker"]: s["reason"] for s in dump["_meta"]["skipped"]}
    check("404 ticker skipped with http_404", skip_reasons.get("GONE") == "http_404")
    check("no-table ticker skipped with no_shareholding_table",
          skip_reasons.get("NOTABLEX") == "no_shareholding_table")
    check("net-error ticker skipped (no fabrication)",
          skip_reasons.get("FLAKY", "").startswith("neterror"))

    # ---- END-TO-END through the REAL 70 + coln_news_segment (no network) ----------
    # Write the fixture dump, run 70 --ownership-dump on it, and confirm:
    #   (a) rows land tagged source="indmoney:ownership" with MATERIAL severity (not RED),
    #   (b) coln_news_segment renders a dated 📰 clause surfacing the delta verbatim.
    tmp = Path(tempfile.mkdtemp(prefix="shp_test_"))
    dump_path = tmp / "shp.json"
    dump_path.write_text(json.dumps(dump), encoding="utf-8")

    spec = importlib.util.spec_from_file_location(
        "m70", str(SCRIPT_DIR / "70_detect_material_events.py"))
    m70 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m70)
    import coln_news_segment as cns

    db = tmp / "event_index.sqlite"
    # missing primary degrades because --ownership-dump is present (70's contract)
    rc = m70.main(["--db", str(db), str(tmp / "no_primary.json"),
                   "--ownership-dump", str(dump_path)])
    check("70 --ownership-dump run succeeds (rc 0)", rc == 0)

    con = m70.connect(db)
    rows = con.execute(
        "SELECT ticker, event_date, event_type, severity, source, headline, url "
        "FROM events WHERE ticker='GOODX' ORDER BY headline").fetchall()
    con.close()
    check("GOODX rows ingested", len(rows) >= 2)
    check("every GOODX row tagged source=indmoney:ownership",
          all(r["source"] == OWNERSHIP_SOURCE for r in rows))
    check("every GOODX row MATERIAL (not RED)",
          all(r["severity"] == "MATERIAL" for r in rows))
    check("every GOODX row classified FILING (ownership filing, not RESULTS/GOVERNANCE)",
          all(r["event_type"] == "FILING" for r in rows))
    check("GOODX rows dated to the filed quarter (2026-03-31)",
          all(r["event_date"] == "2026-03-31" for r in rows))

    # idempotent re-ingest within the same quarter -> 0 new rows (dedup on url)
    con = m70.connect(db)
    before = con.execute("SELECT count(*) FROM events WHERE ticker='GOODX'").fetchone()[0]
    con.close()
    m70.main(["--db", str(db), str(tmp / "no_primary.json"),
              "--ownership-dump", str(dump_path)])
    con = m70.connect(db)
    after = con.execute("SELECT count(*) FROM events WHERE ticker='GOODX'").fetchone()[0]
    con.close()
    check("re-ingest same quarter adds 0 new rows (dedup)", before == after)

    # render the 📰 clause and confirm the delta is surfaced verbatim
    seg = cns.news_segment("GOODX", db_path=db)
    check("coln_news_segment renders a 📰 segment for GOODX", seg is not None)
    if seg:
        date_iso, clause, meta = seg
        print(f"      RENDERED 📰 {date_iso}: {clause}")
        check("rendered clause carries a real filed figure (pp or %)",
              ("pp" in clause) or ("%" in clause))
        check("rendered segment source is indmoney:ownership",
              meta["source"] == OWNERSHIP_SOURCE)
        check("rendered date = filed quarter (2026-03-31)", date_iso == "2026-03-31")
        # no-fabrication: every digit in the clause must exist in the stored headline
        src_digits = set(re.findall(r"\d+", meta["headline"]))
        cl_digits = set(re.findall(r"\d+", clause))
        check("clause introduces NO digit absent from the headline (no fabrication)",
              cl_digits.issubset(src_digits))

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print("=" * 66)
    print("ALL TESTS PASSED" if ok else "TESTS FAILED")
    print("=" * 66)
    return 0 if ok else 1


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Fetch quarterly FII/DII/promoter shareholding DELTAS (screener.in) into a "
                    "70 --ownership-dump. REAL numbers only; degrade-safe; never fabricates.")
    ap.add_argument("--tickers", nargs="+", metavar="T",
                    help="Only these tickers (default: the full sweep universe).")
    ap.add_argument("--held-only", action="store_true",
                    help="Use the held (~90) universe instead of the full sweep set.")
    ap.add_argument("--out", default=str(DEFAULT_OUT),
                    help=f"Write the ownership dump here (default: {DEFAULT_OUT}).")
    ap.add_argument("--min-delta", type=float, default=0.5, metavar="PP",
                    help="Only emit a class whose |Q-o-Q delta| >= this many pp (default 0.5).")
    ap.add_argument("--limit", type=int, default=None,
                    help="Cap the number of tickers this run (politeness / testing).")
    ap.add_argument("--sleep", type=float, default=1.5, metavar="SEC",
                    help="Seconds to sleep between requests (default 1.5; be polite).")
    ap.add_argument("--test", action="store_true",
                    help="Run the offline self-test (fixture HTML, NO network).")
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

    print(f"[shp] source=screener.in  universe={len(universe)} ({src})  "
          f"min_delta={args.min_delta}pp  sleep={args.sleep}s"
          + (f"  limit={args.limit}" if args.limit else ""))

    dump = fetch_universe(universe, min_delta=args.min_delta, sleep_s=args.sleep,
                          limit=args.limit)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dump, indent=2, ensure_ascii=False), encoding="utf-8")

    m = dump["_meta"]
    print("=" * 66)
    print(f"[shp] wrote {out}")
    print(f"[shp] tickers_with_deltas={m['tickers_with_deltas']}  "
          f"total_items={m['total_items']}  skipped={m['tickers_skipped']}")
    print(f"[shp] NEXT: 70_detect_material_events.py <primary.json> --ownership-dump {out}")
    print("=" * 66)
    # Success even if 0 deltas (degrade-safe: a quiet quarter is not an error). Only the dump
    # write itself failing would be a problem, and that raises above.
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
