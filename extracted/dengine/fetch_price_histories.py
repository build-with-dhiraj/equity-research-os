#!/usr/bin/env python
"""Fetch ~1y of daily auto-adjusted closes for the dengine stock list.

Writes:
  /Users/Dhiraj/dev/invest/extracted/dengine/price_histories.json
  /Users/Dhiraj/dev/invest/extracted/dengine/stock_params.json
Prints a per-ticker coverage report (JSON) to stdout.
"""
import json
import math
import sys

import yfinance as yf

OUT_DIR = "/Users/Dhiraj/dev/invest/extracted/dengine"

STOCKS = [
    {"ticker": "IGI", "yahoo": "IGIL.NS", "company": "International Gemological Institute", "verdict": "FOREVER", "conv": 4, "E": 300, "H": None, "G_expect": 356, "flags": []},
    {"ticker": "CAMS", "yahoo": "CAMS.NS", "company": "Computer Age Management Services", "verdict": "FOREVER", "conv": 3, "E": 620, "H": None, "G_expect": 728, "flags": ["split_1to5_dec2025_verify_adjusted"]},
    {"ticker": "PTC", "yahoo": "PTC.NS", "company": "PTC India", "verdict": "WATCH", "conv": 3, "E": 175, "H": 240, "G_expect": 183, "flags": []},
    {"ticker": "AJAX", "yahoo": "AJAXENGG.NS", "company": "Ajax Engineering", "verdict": "WATCH", "conv": 3, "E": 400, "H": 1400, "G_expect": 563, "flags": ["listed_feb2025"]},
    {"ticker": "MSTC", "yahoo": "MSTCLTD.NS", "company": "MSTC Limited", "verdict": "WATCH", "conv": 3, "E": 430, "H": 2200, "G_expect": 568, "flags": []},
    {"ticker": "IKS", "yahoo": "IKS.NS", "company": "Inventurus Knowledge Solutions", "verdict": "WATCH", "conv": 3, "E": 1380, "H": 2150, "G_expect": 1665, "flags": ["listed_dec2024"]},
    {"ticker": "HSCL", "yahoo": "HSCL.NS", "company": "Himadri Speciality Chemical", "verdict": "WATCH", "conv": 3, "E": 305, "H": 900, "G_expect": 701, "flags": []},
    {"ticker": "TINNA", "yahoo": "TINNARUBR.NS", "company": "Tinna Rubber & Infrastructure", "verdict": "WATCH", "conv": 2, "E": 500, "H": 1800, "G_expect": 871, "flags": []},
    {"ticker": "QPOWER", "yahoo": "QPOWER.NS", "company": "Quality Power Electrical", "verdict": "WATCH", "conv": 2, "E": 560, "H": 1560, "G_expect": 1160, "flags": ["listed_feb2025"]},
    {"ticker": "WAAREERTL", "yahoo": "WAAREERTL.NS", "company": "Waaree Renewable", "verdict": "WATCH", "conv": 2, "E": 550, "H": 1300, "G_expect": 933, "flags": []},
    {"ticker": "ATLANTAELE", "yahoo": "ATLANTAELE.NS", "company": "Atlanta Electricals", "verdict": "WATCH", "conv": 2, "E": 675, "H": 1300, "G_expect": 1879, "flags": ["listed_sep2025_SHORT_HISTORY", "H_below_G_negative_upside"]},
    {"ticker": "SHILCHAR", "yahoo": "SHILCTECH.NS", "company": "Shilchar Technologies", "verdict": "WATCH", "conv": 2, "E": 2750, "H": 5100, "G_expect": 3859, "flags": []},
    {"ticker": "SHARDA", "yahoo": "SHARDACROP.NS", "company": "Sharda Cropchem", "verdict": "WATCH", "conv": 2, "E": 800, "H": 1450, "G_expect": 886, "flags": []},
    {"ticker": "NORTHARC", "yahoo": "NORTHARC.NS", "company": "Northern Arc Capital", "verdict": "WATCH", "conv": 2, "E": 230, "H": 520, "G_expect": 284, "flags": ["listed_sep2024"]},
    {"ticker": "RADIANTCMS", "yahoo": "RADIANTCMS.NS", "company": "Radiant Cash Management", "verdict": "WATCH", "conv": 2, "E": 33, "H": 75, "G_expect": 39, "flags": []},
    {"ticker": "ECOS", "yahoo": "ECOSMOBLTY.NS", "company": "ECOS Mobility & Hospitality", "verdict": "WATCH", "conv": 2, "E": 112, "H": 230, "G_expect": 124, "flags": ["thin_liquidity_T2T"]},
    {"ticker": "ALTIUS", "yahoo": "543225.BO", "company": "Altius Telecom InvIT", "verdict": "WATCH", "conv": 2, "E": 120, "H": 190, "G_expect": 170, "flags": ["invit_income_carry_0.0605", "bse_only"]},
    {"ticker": "UJJIVANSFB", "yahoo": "UJJIVANSFB.NS", "company": "Ujjivan Small Finance Bank", "verdict": "WATCH", "conv": 2, "E": 35, "H": 68, "G_expect": 53, "flags": []},
    {"ticker": "GRAVITA", "yahoo": "GRAVITA.NS", "company": "Gravita India", "verdict": "AVOID", "conv": 2, "E": 680, "H": 1750, "G_expect": 1575, "flags": []},
    {"ticker": "HINDCOPPER", "yahoo": "HINDCOPPER.NS", "company": "Hindustan Copper", "verdict": "AVOID", "conv": 2, "E": 95, "H": 380, "G_expect": 505, "flags": ["H_below_G_negative_upside"]},
]


def variants(sym):
    out = [sym]
    if sym.endswith(".NS"):
        out.append(sym[:-3] + ".BO")
    elif sym.endswith(".BO"):
        out.append(sym[:-3] + ".NS")
    return out


def fetch(sym):
    t = yf.Ticker(sym)
    df = t.history(period="1y", auto_adjust=True)
    if df is None or df.empty:
        return None
    df = df.dropna(subset=["Close"])
    if df.empty:
        return None
    return df


def main():
    histories = {}
    report = []
    for s in STOCKS:
        used = None
        df = None
        err_notes = []
        for sym in variants(s["yahoo"]):
            try:
                df = fetch(sym)
            except Exception as e:  # noqa: BLE001
                err_notes.append(f"{sym}: {type(e).__name__}: {e}")
                df = None
            if df is not None:
                used = sym
                break
            else:
                err_notes.append(f"{sym}: empty/no data")
        if df is None:
            report.append({"ticker": s["ticker"], "ok": False, "notes": "; ".join(err_notes)})
            continue

        closes = [round(float(c), 4) for c in df["Close"].tolist()]
        dates = [d.strftime("%Y-%m-%d") for d in df.index]
        last_close = closes[-1]
        n = len(closes)

        # split / bad-adjustment check: max single-day |log return|
        max_abs_lr = 0.0
        max_lr_date = None
        for i in range(1, n):
            if closes[i - 1] > 0 and closes[i] > 0:
                lr = abs(math.log(closes[i] / closes[i - 1]))
                if lr > max_abs_lr:
                    max_abs_lr = lr
                    max_lr_date = dates[i]
        split_ok = max_abs_lr <= 0.30

        g = s["G_expect"]
        dev = (last_close / g) - 1.0
        matches = abs(dev) <= 0.05

        histories[s["ticker"]] = {
            "yahoo_symbol": used,
            "dates": dates,
            "closes": closes,
            "n": n,
            "first_date": dates[0],
            "last_date": dates[-1],
            "last_close": last_close,
        }
        report.append({
            "ticker": s["ticker"],
            "ok": True,
            "yahoo_symbol": used,
            "n": n,
            "first_date": dates[0],
            "last_date": dates[-1],
            "last_close": last_close,
            "G_expect": g,
            "dev_vs_expect_pct": round(dev * 100, 2),
            "matches_expected": matches,
            "max_abs_daily_log_return": round(max_abs_lr, 4),
            "max_lr_date": max_lr_date,
            "split_check_ok": split_ok,
            "fallback_notes": "; ".join(err_notes) if err_notes else "",
        })

    with open(f"{OUT_DIR}/price_histories.json", "w") as f:
        json.dump(histories, f)
    with open(f"{OUT_DIR}/stock_params.json", "w") as f:
        json.dump(STOCKS, f, indent=2)

    json.dump(report, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
