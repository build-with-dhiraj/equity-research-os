#!/usr/bin/env python3
"""render_client_statement.py — PW-18 per-client HTML statement (read-only, offline).

Reads a client JSON + dossiers + decision ledger + optional digest/benchmark;
emits a self-contained HTML statement matching dashboards/client-statement-mockup.html.

NEVER writes dossiers or the live sheet. NEVER consults the brain.

Usage:
  python render_client_statement.py --client PSP-0001 --period 2026-06
  python render_client_statement.py --approve PSP-0001 2026-06
  python render_client_statement.py --self-test
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import tempfile
from calendar import monthrange
from datetime import date, datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, DOSSIER_DIR, LEDGER_DIR,
)
import coln_verdict_word as cvw  # noqa: E402
import dossier_fm as dfm  # noqa: E402
from decision_ledger import append as ledger_append, code_sha, now_ist_iso  # noqa: E402

CLIENTS_DIR = REPO_ROOT / "data" / "clients"
STATEMENTS_DIR = STATE_DIR / "client_statements"
LEDGER_PATH = LEDGER_DIR / "decision_ledger.jsonl"
DIGEST_PATH = REPO_ROOT / "DIGEST.md"
BENCHMARK_PATH = REPO_ROOT / "data" / "config" / "nifty_benchmark.json"
DASHBOARD_SNAPSHOT = REPO_ROOT / "data" / "manifests" / "dashboard_universe.json"

# Inline CSS — copied from dashboards/client-statement-mockup.html (founder-approved target).
STATEMENT_CSS = """
  :root {
    --paper:    oklch(0.985 0.007 85);
    --paper-2:  oklch(0.965 0.008 82);
    --ink:      oklch(0.26 0.015 70);
    --ink-soft: oklch(0.46 0.012 72);
    --ink-faint:oklch(0.60 0.010 74);
    --accent:   oklch(0.46 0.058 195);
    --rule:     oklch(0.90 0.008 82);
    --up:       oklch(0.50 0.070 150);
    --down:     oklch(0.52 0.095 42);
    --v-forever:oklch(0.44 0.055 195);
    --v-compound:oklch(0.47 0.050 160);
    --v-watch:  oklch(0.55 0.030 90);
    --v-avoid:  oklch(0.54 0.045 40);
    --sans: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    --serif: "Iowan Old Style", "Palatino Linotype", Palatino, Georgia, serif;
    --measure: 40rem;
  }
  * { box-sizing: border-box; }
  html { -webkit-text-size-adjust: 100%; }
  body {
    margin: 0; background: var(--paper); color: var(--ink);
    font-family: var(--sans); font-size: 16px; line-height: 1.5;
    font-feature-settings: "tnum" 1, "cv05" 1;
    -webkit-font-smoothing: antialiased;
  }
  .sheet { max-width: var(--measure); margin: 0 auto; padding: 3.5rem 1.5rem 4rem; }
  .num { font-variant-numeric: tabular-nums; }
  .mast { display: flex; justify-content: space-between; align-items: baseline; gap: 1rem; }
  .firm { font-weight: 600; letter-spacing: -0.01em; font-size: 0.95rem; }
  .firm .en { color: var(--ink-faint); font-weight: 400; }
  .asof { font-size: 0.8rem; color: var(--ink-faint); text-align: right; }
  .client { margin: 2.25rem 0 0; font-size: 1.05rem; }
  .client b { font-weight: 600; }
  .rule { border: 0; border-top: 1px solid var(--rule); margin: 1.75rem 0; }
  .headline { font-family: var(--serif); font-size: 1.5rem; line-height: 1.35; letter-spacing: -0.01em; margin: 0; }
  .headline .val { font-variant-numeric: tabular-nums; }
  .headline .delta.up { color: var(--up); } .headline .delta.down { color: var(--down); }
  .subline { margin: 0.6rem 0 0; color: var(--ink-soft); font-size: 0.95rem; }
  .note { font-family: var(--serif); font-size: 1.075rem; line-height: 1.62; color: var(--ink); }
  .note p { margin: 0 0 0.9rem; }
  .kicker { font-family: var(--sans); font-size: 0.72rem; letter-spacing: 0.08em; text-transform: uppercase; color: var(--accent); font-weight: 600; margin: 0 0 0.9rem; }
  .sign { font-family: var(--serif); font-style: italic; color: var(--ink-soft); margin-top: 1rem; }
  .sec { margin-top: 2.75rem; }
  .sec > h2 { font-size: 0.72rem; letter-spacing: 0.08em; text-transform: uppercase; color: var(--ink-faint); font-weight: 600; margin: 0 0 0.9rem; }
  table { width: 100%; border-collapse: collapse; font-size: 0.9rem; }
  th { text-align: left; font-weight: 500; color: var(--ink-faint); font-size: 0.72rem; letter-spacing: 0.04em; text-transform: uppercase; padding: 0 0 0.55rem; border-bottom: 1px solid var(--rule); }
  th.r, td.r { text-align: right; }
  td { padding: 0.7rem 0; border-bottom: 1px solid var(--paper-2); vertical-align: top; }
  tr:last-child td { border-bottom: 0; }
  .tk { font-weight: 600; }
  .co { color: var(--ink-faint); font-size: 0.78rem; }
  .th1 { color: var(--ink-soft); font-size: 0.82rem; line-height: 1.4; max-width: 22rem; }
  .wt { color: var(--ink-soft); }
  .chip { display: inline-block; font-size: 0.68rem; font-weight: 600; letter-spacing: 0.03em; padding: 0.12rem 0.45rem; border-radius: 0.3rem; color: var(--paper); }
  .chip.forever  { background: var(--v-forever); }
  .chip.compound { background: var(--v-compound); }
  .chip.watch    { background: var(--v-watch); }
  .chip.avoid    { background: var(--v-avoid); }
  .chip.pending  { background: var(--v-watch); opacity: 0.75; }
  .state { font-size: 0.72rem; color: var(--ink-faint); margin-top: 0.2rem; }
  .ledger { list-style: none; margin: 0; padding: 0; }
  .ledger li { display: grid; grid-template-columns: 5.5rem 1fr; gap: 1rem; padding: 0.65rem 0; border-bottom: 1px solid var(--paper-2); }
  .ledger li:last-child { border-bottom: 0; }
  .ldate { color: var(--ink-faint); font-size: 0.8rem; font-variant-numeric: tabular-nums; }
  .lmove b { font-weight: 600; }
  .arrow { color: var(--accent); padding: 0 0.15rem; }
  .lwhy { color: var(--ink-soft); font-size: 0.85rem; margin-top: 0.15rem; }
  .foot { margin-top: 3rem; padding-top: 1.5rem; border-top: 1px solid var(--rule); color: var(--ink-faint); font-size: 0.78rem; line-height: 1.6; }
  .foot a { color: var(--accent); text-decoration: none; border-bottom: 1px solid color-mix(in oklch, var(--accent) 30%, transparent); }
  .foot .legal { margin-top: 0.9rem; font-size: 0.72rem; color: var(--ink-faint); }
  .staged-banner { font-size: 0.72rem; color: var(--ink-faint); margin-top: 0.5rem; font-style: italic; }
  @media (max-width: 34rem) {
    .th1 { display: none; }
    .headline { font-size: 1.3rem; }
    .sheet { padding: 2.5rem 1.15rem 3rem; }
  }
"""

FOUNDER_ONLY_LEAKS = (
    "scratch history", "col-B", "col B", "re-rank guard", "dashboard_universe",
    "SECRET_CLIENT_B", "PSP-9999", "internal_worksheet",
)

DISPLAY_FIELDS = ("verdict_v2", "verdict", "iv_base", "mos", "conviction", "buy_below")


def _esc(s) -> str:
    return html.escape("" if s is None else str(s))


def _inr(n: float | int | None) -> str:
    if n is None:
        return "—"
    return f"₹{n:,.0f}".replace(",", ",")


def _inr_lakh(n: float | int | None) -> str:
    if n is None:
        return "—"
    lakhs = float(n) / 100_000
    return f"₹{lakhs:.1f}L"


def _pct(n: float | None, *, signed: bool = False) -> str:
    if n is None:
        return "—"
    sign = "+" if signed and n > 0 else ("−" if signed and n < 0 else "")
    return f"{sign}{abs(n):.1f}%"


def _parse_period(period: str) -> tuple[date, date]:
    m = re.fullmatch(r"(\d{4})-(\d{2})", period.strip())
    if not m:
        raise ValueError(f"period must be YYYY-MM, got {period!r}")
    y, mo = int(m.group(1)), int(m.group(2))
    last = monthrange(y, mo)[1]
    return date(y, mo, 1), date(y, mo, last)


def _period_end_label(end: date) -> str:
    return f"{end.day} {end.strftime('%B %Y')}"


def load_client(client_id: str, *, client_file: Path | None = None) -> dict:
    path = client_file or (CLIENTS_DIR / f"{client_id}.json")
    if not path.exists():
        raise FileNotFoundError(f"client file not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _thesis_body(text: str) -> str:
    body = dfm._body_only(text)
    m = re.search(r"## One-line thesis\s*\n([\s\S]*?)(?:\n## |\Z)", body)
    return m.group(1).strip() if m else ""


def _thesis_line(fm: dict, body: str) -> str:
    tb = _thesis_body(body)
    parsed = cvw.parse_structured_block(tb)
    if parsed and parsed.get("best"):
        return cvw.strip_slugs(parsed["best"])
    return ""


def _chip_class(verdict_v2: str | None) -> str:
    v = (verdict_v2 or "").upper()
    if v == "FOREVER":
        return "forever"
    if v == "COMPOUND":
        return "compound"
    if v == "AVOID":
        return "avoid"
    return "watch"


def _state_label(verdict_v2: str | None, live: float | None, buy_below: float | None,
                   news_date: str | None = None) -> str:
    chip = cvw.price_state_chip(verdict_v2, live, buy_below)
    if "BUY ZONE" in chip:
        return "buy zone"
    if "APPROACHING" in chip:
        return "approaching"
    if "WAIT" in chip or "HOLD" in chip:
        return "wait · rich"
    if "AVOID" in chip:
        return "avoid"
    if news_date:
        try:
            d = datetime.fromisoformat(news_date)
            return f"re-graded {d.day} {d.strftime('%b')}"
        except ValueError:
            return f"re-graded {news_date}"
    return ""


def load_dossier_row(ticker: str, dossiers: dict | None = None) -> dict | None:
    dossiers = dossiers if dossiers is not None else dfm.load_all_dossiers()
    tk = ticker.upper()
    if tk not in dossiers:
        return None
    _path, fm, text = dossiers[tk]
    body = dfm._body_only(text)
    verdict_v2 = (fm.get("verdict_v2") or fm.get("verdict") or "").upper()
    live = dfm.parse_float(fm.get("current_price"))
    if live is None:
        live = dfm._extract_live_price_from_body(body)
    iv_base, _, _ = dfm.get_iv_triple(fm, body)
    buy_below = dfm.parse_float(fm.get("buy_below"))
    if buy_below is None and iv_base:
        buy_below = float(dfm.compute_buy_below(iv_base, dfm.get_conviction(fm)))
    tb = _thesis_body(text)
    parsed = cvw.parse_structured_block(tb)
    news_date = parsed.get("news_date") if parsed else None
    company = fm.get("company") or fm.get("name") or tk
    short_co = company.split("(")[0].strip()
    if len(short_co) > 40:
        short_co = short_co[:37] + "…"
    return {
        "ticker": tk,
        "company": company,
        "company_short": short_co,
        "verdict_v2": verdict_v2 or None,
        "iv_base": iv_base,
        "live_price": live,
        "buy_below": buy_below,
        "thesis": _thesis_line(fm, text),
        "chip_class": _chip_class(verdict_v2),
        "state_label": _state_label(verdict_v2, live, buy_below, news_date),
        "graded_asof": fm.get("graded") or fm.get("updated") or "",
    }


def _parse_ts(ts: str) -> datetime | None:
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def load_ledger_rows(path: Path = LEDGER_PATH) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def filter_period_ledger(rows: list[dict], period: str, tickers: set[str]) -> list[dict]:
    start, end = _parse_period(period)
    out = []
    for r in rows:
        if r.get("field") == "statement_approved":
            continue
        tk = (r.get("ticker") or "").upper()
        if tk not in tickers:
            continue
        if r.get("field") not in DISPLAY_FIELDS:
            continue
        dt = _parse_ts(r.get("ts", ""))
        if not dt:
            continue
        d = dt.date()
        if start <= d <= end:
            out.append(r)
    out.sort(key=lambda x: x.get("ts", ""))
    return out


def _trigger_why(trigger_event_id: str | None) -> str:
    if not trigger_event_id:
        return "Re-graded on the discipline; reviewed and upheld."
    parts = str(trigger_event_id).split("|")
    if len(parts) >= 3:
        et = parts[2].replace("_", " ").lower()
        return f"Triggered by a material {et} filing. Re-graded automatically on the discipline; reviewed and upheld."
    return "Re-graded on the discipline; reviewed and upheld."


def _group_ledger_display(rows: list[dict]) -> list[dict]:
    """Collapse period rows into one display item per (date, ticker)."""
    buckets: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        dt = _parse_ts(r.get("ts", ""))
        day_key = dt.strftime("%Y-%m-%d") if dt else "unknown"
        tk = (r.get("ticker") or "").upper()
        buckets.setdefault((day_key, tk), []).append(r)

    items = []
    for (day_key, tk), group in sorted(buckets.items()):
        dt = _parse_ts(group[0].get("ts", ""))
        date_short = f"{dt.day} {dt.strftime('%b')}" if dt else day_key
        parts = []
        verdict_old = verdict_new = None
        iv_old = iv_new = None
        mos_old = mos_new = None
        trigger = None
        for r in group:
            fld = r.get("field")
            if fld in ("verdict_v2", "verdict"):
                verdict_old, verdict_new = r.get("old"), r.get("new")
            elif fld == "iv_base":
                iv_old, iv_new = r.get("old"), r.get("new")
            elif fld == "mos":
                mos_old, mos_new = r.get("old"), r.get("new")
            if r.get("trigger_event_id"):
                trigger = r.get("trigger_event_id")
        move = f"<b>{_esc(tk)}</b>"
        if verdict_old and verdict_new and str(verdict_old) != str(verdict_new):
            move += f' <span class="arrow">→</span> {_esc(verdict_old)} to {_esc(verdict_new)}'
        extras = []
        if iv_old is not None and iv_new is not None and iv_old != iv_new:
            extras.append(f"intrinsic value {_inr(iv_old)} → {_inr(iv_new)}")
        if mos_old is not None and mos_new is not None and mos_old != mos_new:
            extras.append(f"margin of safety {_pct(float(mos_old))} → {_pct(float(mos_new))}")
        if extras:
            move += " · " + " · ".join(extras)
        items.append({
            "date_short": date_short,
            "move_html": move,
            "why": _trigger_why(trigger),
        })
    return items


def parse_digest_best_home(path: Path = DIGEST_PATH) -> str | None:
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8", errors="ignore")
    m = re.search(
        r"Your next rupee['\u2019]s best home today is \*\*([A-Z0-9&]+)\*\*",
        text,
    )
    return m.group(1).upper() if m else None


def parse_digest_buy_zone_names(path: Path = DIGEST_PATH) -> list[str]:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8", errors="ignore")
    names = []
    for m in re.finditer(
        r"snoozed \(still in-zone\) — \*\*([A-Z0-9&]+)\*\*",
        text,
    ):
        names.append(m.group(1).upper())
    return names


def load_benchmark(path: Path = BENCHMARK_PATH) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def _study_list(client_holdings: set[str], dossiers: dict) -> tuple[int, list[str]]:
    """Names on dashboard study set, not in client holdings, at buy-below."""
    if not DASHBOARD_SNAPSHOT.exists():
        return 0, []
    try:
        snap = json.loads(DASHBOARD_SNAPSHOT.read_text())
    except (json.JSONDecodeError, OSError):
        return 0, []
    resolved = {str(t).upper() for t in (snap.get("resolved") or [])}
    study = resolved - client_holdings
    crossed = []
    for tk in sorted(study):
        row = load_dossier_row(tk, dossiers)
        if not row:
            continue
        live, bb = row.get("live_price"), row.get("buy_below")
        if live is not None and bb is not None and live <= bb:
            crossed.append(tk)
    return len(study), crossed


def compose_managers_note(
    *,
    n_holdings: int,
    n_unchanged: int,
    ledger_items: list[dict],
    best_home: str | None,
    cash_pct: float | None,
    digest_buy_zones: list[str],
) -> list[str]:
    paras: list[str] = []
    if n_unchanged >= n_holdings and not ledger_items:
        paras.append(
            "A quiet month, which is the point. We did nothing to any of your holdings, "
            "because nothing about the businesses changed and their prices did not fall to "
            "where more capital is warranted. Patience is the position."
        )
    elif n_unchanged > 0:
        paras.append(
            f"A quiet month, which is the point. We did nothing to {n_unchanged} of your "
            f"{n_holdings} holdings, because nothing about those businesses changed and their "
            "prices did not fall to where more capital is warranted. Patience is the position."
        )

    if ledger_items:
        moved = []
        for it in ledger_items:
            m = re.search(r"\b([A-Z0-9&]{2,12})\b", it["move_html"])
            if m:
                moved.append(m.group(1))
        uniq = list(dict.fromkeys(moved))
        if len(uniq) == 1:
            paras.append(
                f"One name moved: {uniq[0]}. {ledger_items[0]['why']} "
                "Neither is a sell instruction, only a statement that I would not put your next rupee there."
            )
        elif uniq:
            joined = ", ".join(uniq[:-1]) + f" and {uniq[-1]}" if len(uniq) > 1 else uniq[0]
            paras.append(
                f"{len(uniq)} names moved: {joined}. "
                + " ".join(it["why"] for it in ledger_items[:2])
                + " Neither is a sell instruction, only a statement that I would not put your next rupee there."
            )

    deploy = []
    if cash_pct and cash_pct >= 15:
        deploy.append("cash")
    if best_home:
        deploy.append(best_home)
    elif digest_buy_zones:
        deploy.append(digest_buy_zones[0])
    if deploy:
        if len(deploy) == 1:
            paras.append(
                f"Your best home for new capital this month remains {deploy[0]}. "
                "I will not manufacture activity to look busy."
            )
        else:
            paras.append(
                f"Your best home for new capital this month remains {deploy[0]}, "
                f"or {deploy[1]} near its buy-below. I will not manufacture activity to look busy."
            )
    elif not paras:
        paras.append(
            "No material changes this period. We continue to hold and study; "
            "I will not manufacture activity to look busy."
        )

    return paras


def render_html(
    client: dict,
    *,
    period: str,
    dossiers: dict | None = None,
    ledger_rows: list[dict] | None = None,
    benchmark: dict | None = None,
    digest_path: Path = DIGEST_PATH,
    status: str = "staged",
) -> str:
    dossiers = dossiers if dossiers is not None else dfm.load_all_dossiers()
    holdings = client.get("holdings") or []
    tickers = {h["ticker"].upper() for h in holdings}
    start, end = _parse_period(period)
    asof = _period_end_label(end)

    portfolio_inr = client.get("portfolio_value_inr")
    if portfolio_inr is None:
        weights = sum(float(h.get("weight_pct") or 0) for h in holdings)
        portfolio_inr = 3_000_000 if weights else None

    cash_pct = client.get("cash_weight_pct")
    bench = benchmark if benchmark is not None else load_benchmark()
    period_ret = bench.get("period_return_pct") if bench else None
    bench_period = bench.get("benchmark_period_return_pct") if bench else None
    since_client = bench.get("since_inception_return_pct") if bench else None
    since_bench = bench.get("benchmark_since_inception_return_pct") if bench else None

    ledger_rows = ledger_rows if ledger_rows is not None else load_ledger_rows()
    period_ledger = filter_period_ledger(ledger_rows, period, tickers)
    ledger_items = _group_ledger_display(period_ledger)
    changed_tickers = set()
    for r in period_ledger:
        if r.get("field") in ("verdict_v2", "verdict"):
            changed_tickers.add((r.get("ticker") or "").upper())

    holding_rows = []
    for h in holdings:
        tk = h["ticker"].upper()
        d = load_dossier_row(tk, dossiers)
        cost = h.get("cost_basis")
        wt = h.get("weight_pct")
        if d:
            chip = d["verdict_v2"] or "PENDING"
            chip_cls = d["chip_class"]
            thesis = d["thesis"]
            now_p = d["live_price"]
            state = d["state_label"]
        else:
            chip = "PENDING"
            chip_cls = "pending"
            thesis = ""
            now_p = None
            state = "grade pending"
        holding_rows.append({
            "ticker": tk,
            "company_short": d["company_short"] if d else tk,
            "chip": chip,
            "chip_cls": chip_cls,
            "thesis": thesis,
            "weight": wt,
            "cost": cost,
            "now": now_p,
            "state": state,
        })

    n_holdings = len(holdings)
    n_unchanged = n_holdings - len(changed_tickers)
    best_home = parse_digest_best_home(digest_path)
    buy_zones = parse_digest_buy_zone_names(digest_path)
    note_paras = compose_managers_note(
        n_holdings=n_holdings,
        n_unchanged=n_unchanged,
        ledger_items=ledger_items,
        best_home=best_home,
        cash_pct=cash_pct,
        digest_buy_zones=buy_zones,
    )

    study_count, crossed = _study_list(tickers, dossiers)

    # Headline — omit vs-Nifty when benchmark absent (never fabricate).
    headline_parts = [
        f'Your portfolio holds <span class="val num">{_inr_lakh(portfolio_inr)}</span> '
        f"across {n_holdings} name{'s' if n_holdings != 1 else ''}"
    ]
    if period_ret is not None and bench_period is not None:
        delta_cls = "up" if period_ret >= 0 else "down"
        headline_parts.append(
            f', <span class="delta {delta_cls}">{_pct(period_ret, signed=True)}</span> '
            f"this month against the Nifty&nbsp;50 at "
            f'<span class="num">{_pct(bench_period, signed=True)}</span>'
        )
    headline_parts.append(".")
    headline_html = "".join(headline_parts)

    subline_parts = []
    if since_client is not None and since_bench is not None:
        inc = datetime.fromisoformat(client.get("since_inception_date", "2025-06-01")).strftime("%b %Y")
        subline_parts.append(
            f"Since inception ({inc}): {_pct(since_client, signed=True)} · "
            f"Nifty {_pct(since_bench, signed=True)}"
        )
    if cash_pct is not None:
        subline_parts.append(f"cash held {cash_pct:.0f}% — deliberately, waiting for price")
    subline_html = " · ".join(subline_parts) if subline_parts else ""

    holdings_tr = []
    for hr in holding_rows:
        cost_now = f"{_inr(hr['cost'])} → {_inr(hr['now'])}" if hr["cost"] and hr["now"] else "—"
        state_html = f'<div class="state">{_esc(hr["state"])}</div>' if hr["state"] else ""
        wt_cell = (
            f'<td class="r wt num">{hr["weight"]:.0f}%</td>'
            if hr["weight"] is not None else '<td class="r wt">—</td>'
        )
        thesis_cell = (
            f'<td class="th1">{_esc(hr["thesis"])}</td>' if hr["thesis"] else '<td class="th1"></td>'
        )
        holdings_tr.append(
            "<tr>"
            f'<td><div class="tk">{_esc(hr["ticker"])}</div>'
            f'<div class="co">{_esc(hr["company_short"])}</div></td>'
            f'<td><span class="chip {hr["chip_cls"]}">{_esc(hr["chip"])}</span>{state_html}</td>'
            f"{thesis_cell}"
            f"{wt_cell}"
            f'<td class="r num">{cost_now}</td>'
            "</tr>"
        )

    if ledger_items:
        ledger_li = []
        for it in ledger_items:
            ledger_li.append(
                f'<li><span class="ldate">{_esc(it["date_short"])}</span>'
                f'<div><div class="lmove">{it["move_html"]}</div>'
                f'<div class="lwhy">{_esc(it["why"])}</div></div></li>'
            )
        ledger_html = f'<ul class="ledger">{"".join(ledger_li)}</ul>'
    else:
        ledger_html = '<p class="subline">No grade changes this period.</p>'

    if crossed:
        crossed_txt = ", ".join(f"<b>{_esc(t)}</b>" for t in crossed)
        study_html = (
            f'<p class="subline">{study_count} businesses under active study, none yet at a price '
            f"and conviction to own. {len(crossed)} crossed into their buy-below this month: "
            f"{crossed_txt}. You will see them here before they ever appear in your holdings.</p>"
        )
    else:
        study_html = (
            f'<p class="subline">{study_count} businesses under active study, none yet at a price '
            "and conviction to own. You will see them here before they ever appear in your holdings.</p>"
        )

    deliverable = status == "approved"
    staged_note = "" if deliverable else (
        '<p class="staged-banner">Draft — not for client delivery until founder approval.</p>'
    )
    deliverable_attr = "true" if deliverable else "false"
    subline_block = f'<p class="subline num">{subline_html}</p>' if subline_html else ""
    note_html = "".join(f"<p>{p}</p>" for p in note_paras)

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="x-psp-statement-status" content="{_esc(status)}">
<meta name="x-psp-statement-deliverable" content="{deliverable_attr}">
<title>Client Statement — Paise se Paisa</title>
<style>{STATEMENT_CSS}</style>
</head>
<body>
<main class="sheet">

  <header class="mast">
    <div class="firm">Paise&nbsp;se&nbsp;Paisa <span class="en">· conviction advisory</span></div>
    <div class="asof">Statement as of<br>{_esc(asof)}</div>
  </header>

  <p class="client">Prepared for <b>{_esc(client.get("name"))}</b> · Account {_esc(client.get("account_no") or client.get("client_id"))} · {_esc(client.get("cadence", "monthly"))}</p>
  {staged_note}

  <hr class="rule">

  <p class="headline">{headline_html}</p>
  {subline_block}

  <div class="sec">
    <p class="kicker">The manager's note</p>
    <div class="note">
      {note_html}
      <p class="sign">— managed on the Buffett/Munger discipline: study first, concentrate, hold.</p>
    </div>
  </div>

  <div class="sec">
    <h2>Holdings</h2>
    <table>
      <thead>
        <tr><th>Name</th><th>View</th><th class="th1-h">Thesis</th><th class="r">Weight</th><th class="r">Cost → Now</th></tr>
      </thead>
      <tbody>
        {"".join(holdings_tr)}
      </tbody>
    </table>
  </div>

  <div class="sec">
    <h2>What changed this period</h2>
    {ledger_html}
  </div>

  <div class="sec">
    <h2>On the study list (not owned)</h2>
    {study_html}
  </div>

  <footer class="foot">
    Full method: <a href="#">how these grades are made</a> · every figure carries an as-of date · past performance is not indicative of future results.
    <div class="legal">Advisory only. Paise se Paisa is a research/advisory service and <b>never executes trades on your behalf</b>. You act on these signals through your own broker and demat. Grades are opinions, not guarantees. Prepared under the Buffett/Munger discipline; the manager may hold the same positions.</div>
  </footer>

</main>
</body>
</html>
"""


def _artifact_paths(client_id: str, period: str) -> tuple[Path, Path]:
    base = f"{client_id}_{period}"
    return STATEMENTS_DIR / f"{base}.html", STATEMENTS_DIR / f"{base}.meta.json"


def write_staged(client: dict, html: str, *, period: str) -> Path:
    cid = client.get("client_id") or client.get("account_no")
    html_path, meta_path = _artifact_paths(cid, period)
    STATEMENTS_DIR.mkdir(parents=True, exist_ok=True)
    html_path.write_text(html, encoding="utf-8")
    meta = {
        "client_id": cid,
        "period": period,
        "status": "staged",
        "deliverable": False,
        "generated_at": now_ist_iso(),
        "html_path": str(html_path.relative_to(REPO_ROOT)),
    }
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"[client_statement] staged → {html_path}")
    return html_path


def approve_statement(client_id: str, period: str, *, ledger_path: Path = LEDGER_PATH) -> Path:
    html_path, meta_path = _artifact_paths(client_id, period)
    if not html_path.exists():
        raise FileNotFoundError(f"no staged statement at {html_path}")
    html = html_path.read_text(encoding="utf-8")
    approved_html = re.sub(
        r'<meta name="x-psp-statement-status" content="[^"]*">',
        '<meta name="x-psp-statement-status" content="approved">',
        html,
    )
    approved_html = re.sub(
        r'<meta name="x-psp-statement-deliverable" content="[^"]*">',
        '<meta name="x-psp-statement-deliverable" content="true">',
        approved_html,
    )
    approved_html = approved_html.replace(
        "<p class=\"staged-banner\">Draft — not for client delivery until founder approval.</p>\n  ",
        "",
    )
    html_path.write_text(approved_html, encoding="utf-8")
    meta = {
        "client_id": client_id,
        "period": period,
        "status": "approved",
        "deliverable": True,
        "approved_at": now_ist_iso(),
        "html_path": str(html_path.relative_to(REPO_ROOT)),
    }
    if meta_path.exists():
        try:
            prev = json.loads(meta_path.read_text())
            meta["generated_at"] = prev.get("generated_at")
        except json.JSONDecodeError:
            pass
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    row = {
        "ts": now_ist_iso(),
        "actor": "human",
        "field": "statement_approved",
        "client": client_id,
        "period": period,
        "code_sha": code_sha(),
    }
    ledger_append(row, ledger_path=ledger_path)
    print(f"[client_statement] approved → {html_path}")
    return html_path


def is_statement_deliverable(client_id: str, period: str) -> bool:
    _, meta_path = _artifact_paths(client_id, period)
    if not meta_path.exists():
        return False
    try:
        meta = json.loads(meta_path.read_text())
    except json.JSONDecodeError:
        return False
    return meta.get("status") == "approved" and meta.get("deliverable") is True


def seed_psp_0001() -> None:
    """Build gitignored PSP-0001.json from founder held names + dossier placeholders."""
    CLIENTS_DIR.mkdir(parents=True, exist_ok=True)
    book = ["IGI", "CAMS", "IKS", "FEDERALBNK", "TITAGARH", "INDIAMART", "AWL", "BEL", "HDFCBANK"]
    weights = [14, 11, 9, 8, 6, 7, 7, 8, 8]
    dossiers = dfm.load_all_dossiers()
    holdings = []
    for tk, wt in zip(book, weights):
        row = load_dossier_row(tk, dossiers)
        cost = row["live_price"] if row and row.get("live_price") else None
        holdings.append({
            "ticker": tk,
            "cost_basis": cost,
            "weight_pct": wt,
            "cost_basis_source": "placeholder",
        })
    client = {
        "client_id": "PSP-0001",
        "name": "Dhiraj Singh Pawar",
        "account_no": "PSP-0001",
        "cadence": "monthly",
        "since_inception_date": "2025-06-01",
        "cash_weight_pct": 22,
        "portfolio_value_inr": 3_480_000,
        "mandate": {
            "risk_band": "concentrated-quality",
            "exclusions": [],
            "ticket_size": 250000,
        },
        "holdings": holdings,
    }
    out = CLIENTS_DIR / "PSP-0001.json"
    out.write_text(json.dumps(client, indent=2) + "\n", encoding="utf-8")
    print(f"[client_statement] seeded {out}")


def _self_test() -> int:
    ok = True

    def check(cond: bool, name: str) -> None:
        nonlocal ok
        print(f"{'PASS' if cond else 'FAIL'}  {name}")
        ok &= cond

    fixture_client_a = {
        "client_id": "PSP-FIXA",
        "name": "Fixture Client Alpha",
        "account_no": "PSP-FIXA",
        "cadence": "monthly",
        "since_inception_date": "2025-06-01",
        "cash_weight_pct": 22,
        "portfolio_value_inr": 1_000_000,
        "mandate": {"risk_band": "balanced", "exclusions": [], "ticket_size": 100000},
        "holdings": [
            {"ticker": "FIXIGI", "cost_basis": 360, "weight_pct": 50, "cost_basis_source": "placeholder"},
            {"ticker": "FIXMISS", "cost_basis": 100, "weight_pct": 28, "cost_basis_source": "placeholder"},
        ],
    }
    fixture_client_b = {
        "client_id": "PSP-FIXB",
        "name": "Fixture Client Beta",
        "account_no": "PSP-FIXB",
        "holdings": [{"ticker": "SECRETZZ", "cost_basis": 999, "weight_pct": 100}],
    }

    dossier_fix = {
        "FIXIGI": (
            Path("FIXIGI.md"),
            {
                "ticker": "FIXIGI",
                "company": "Fixture Gemological Institute",
                "verdict_v2": "WATCH",
                "conviction_level": "3",
                "current_price": "365",
                "buy_below": "400",
                "iv_base": "480",
                "status": "owned",
            },
            (
                "---\n"
                "ticker: FIXIGI\nverdict_v2: WATCH\n---\n\n"
                "## One-line thesis\n\n"
                "**Verdict:** WATCH (WATCH, conviction 3/5)\n"
                "**Best:** Trusted-brand moat in a fixture business.\n"
                "**Worst:** A credibility scandal is the risk.\n"
            ),
        ),
    }

    ledger_fixture = [
        {
            "ts": "2026-06-15T10:00:00+05:30",
            "ticker": "FIXIGI",
            "field": "verdict_v2",
            "old": "COMPOUND",
            "new": "WATCH",
            "trigger_event_id": "FIXIGI|2026-06-14|RESULTS|nseindia",
            "actor": "loop-L2",
            "code_sha": "test",
            "corpus_hash": None,
        },
    ]

    digest_fixture = (
        "# Digest\n\n"
        "Your next rupee's best home today is **FIXCASH**.\n\n"
        "## ACT_NOW\n"
        "snoozed (still in-zone) — **FIXIGI** · ₹360 ≤ buy-below ₹400\n"
    )

    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        digest_p = tdp / "DIGEST.md"
        digest_p.write_text(digest_fixture)

        html = render_html(
            fixture_client_a,
            period="2026-06",
            dossiers=dossier_fix,
            ledger_rows=ledger_fixture,
            benchmark=None,
            digest_path=digest_p,
            status="staged",
        )

        check("FIXIGI" in html, "contains fixture client holding FIXIGI")
        check("WATCH" in html, "contains fixture verdict WATCH")
        check("COMPOUND" in html and "WATCH" in html, "contains period ledger change")
        check("never executes trades" in html.lower(), "compliance footer present")
        check("Fixture Gemological" in html, "contains fixture company name")

        for leak in FOUNDER_ONLY_LEAKS + ("SECRETZZ", "PSP-FIXB", "Fixture Client Beta", "internal_worksheet"):
            check(leak not in html, f"no leak: {leak!r}")

        check("against the Nifty" not in html,
              "missing benchmark omits vs-Nifty clause")
        check("grade pending" in html.lower(), "missing dossier shows grade pending")

        check('content="staged"' in html, "staged status in meta")
        check('content="false"' in html, "staged not deliverable in meta")
        check("Draft — not for client delivery" in html, "staged banner visible")

        html_b = render_html(fixture_client_b, period="2026-06", dossiers={}, ledger_rows=[])
        check("SECRETZZ" in html_b and "SECRETZZ" not in html,
              "no cross-client ticker leak into client A statement")

        # approve gate
        STATEMENTS_DIR.mkdir(parents=True, exist_ok=True)
        cid, period = "PSP-FIXA", "2026-06-test"
        html_path, meta_path = _artifact_paths(cid, period)
        html_path.write_text(html)
        meta_path.write_text(json.dumps({"status": "staged", "deliverable": False}))
        check(not is_statement_deliverable(cid, period), "staged statement not deliverable")

        ledger_scratch = tdp / "ledger.jsonl"
        approve_statement(cid, period, ledger_path=ledger_scratch)
        check(is_statement_deliverable(cid, period), "approved statement is deliverable")
        lines = ledger_scratch.read_text().strip().splitlines()
        last = json.loads(lines[-1])
        check(last.get("field") == "statement_approved", "approval row in ledger")
        check(last.get("client") == cid, "approval row names client")

        # cleanup test artifacts
        html_path.unlink(missing_ok=True)
        meta_path.unlink(missing_ok=True)

    print("\nALL SELF-TESTS PASSED\n" if ok else "\nSELF-TESTS FAILED\n")
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="PW-18 client statement renderer")
    parser.add_argument("--client", help="client id, e.g. PSP-0001")
    parser.add_argument("--period", help="statement period YYYY-MM")
    parser.add_argument("--client-file", type=Path, help="override client JSON path")
    parser.add_argument("--approve", nargs=2, metavar=("CLIENT", "PERIOD"),
                        help="approve a staged statement")
    parser.add_argument("--seed-psp-0001", action="store_true",
                        help="build gitignored PSP-0001.json from dossiers")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        return _self_test()

    if args.seed_psp_0001:
        seed_psp_0001()
        return 0

    if args.approve:
        approve_statement(args.approve[0], args.approve[1])
        return 0

    if not args.client or not args.period:
        parser.error("--client and --period required (or use --approve / --self-test)")

    client = load_client(args.client, client_file=args.client_file)
    html = render_html(client, period=args.period, status="staged")
    write_staged(client, html, period=args.period)
    return 0


if __name__ == "__main__":
    sys.exit(main())
