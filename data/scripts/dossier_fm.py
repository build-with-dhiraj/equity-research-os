"""Shared dossier frontmatter parse/load utilities."""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

from thresholds import REQ_MOS_BY_CONV  # noqa: E402
import re
from pathlib import Path

VALID_VERDICTS = frozenset({"FOREVER", "COMPOUND", "WATCH", "AVOID", "TOO_HARD"})
MOS_MISSING = -9999.0


def parse_frontmatter(text: str) -> dict[str, str]:
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    if not m:
        return {}
    fm: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k = k.strip()
        v = v.strip().strip('"')
        if v.startswith("[") and v.endswith("]"):
            continue
        fm[k] = v
    return fm


def parse_float(v, default=None):
    if v is None or v == "" or str(v).lower() in ("null", "none"):
        return default
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace(",", "").replace("₹", "").strip()
    if not s or any(c.isalpha() for c in s.replace(".", "").replace("-", "").replace("e", "")):
        # allow pure numbers only
        try:
            return float(s)
        except ValueError:
            return default
    try:
        return float(s)
    except ValueError:
        return default


def load_all_dossiers() -> dict[str, tuple[Path, dict[str, str], str]]:
    """ticker -> (path, frontmatter, full_text). Indexed by frontmatter ticker."""
    out: dict[str, tuple[Path, dict[str, str], str]] = {}
    for fp in DOSSIER_DIR.glob("*.md"):
        text = fp.read_text(encoding="utf-8", errors="ignore")
        fm = parse_frontmatter(text)
        ticker = fm.get("ticker") or fp.stem
        out[ticker] = (fp, fm, text)
    return out


def get_verdict(fm: dict[str, str]) -> str | None:
    v = (fm.get("verdict") or fm.get("verdict_v2") or "").upper().strip()
    return v if v in VALID_VERDICTS else None


def get_conviction(fm: dict[str, str], default: int = 2) -> int:
    for key in ("conviction_level", "conviction_v2", "conviction"):
        if key in fm:
            n = parse_float(fm[key])
            if n is not None and 1 <= n <= 5:
                return int(n)
    return default


def get_mos(fm: dict[str, str]) -> float:
    v = parse_float(fm.get("margin_of_safety_pct"))
    return round(v, 1) if v is not None else MOS_MISSING


def required_mos(conv: int) -> int:
    return REQ_MOS_BY_CONV.get(conv, 25)


def _body_only(text: str) -> str:
    m = re.match(r"---\n.*?\n---\n", text, re.S)
    return text[m.end() :] if m else text


def _extract_iv_from_body(body: str) -> tuple[float, float, float]:
    body = _body_only(body)
    low = base = high = 0.0
    for pat in (
        r"IV_low\s*[≈~:=]\s*₹?\s*([\d,]+(?:\.\d+)?)",
        r"iv_low\s*[≈~:=]\s*₹?\s*([\d,]+(?:\.\d+)?)",
    ):
        m = re.search(pat, body, re.I)
        if m:
            low = parse_float(m.group(1), 0) or 0
            break
    for pat in (
        r"IV_base\s*[≈~:=]\s*₹?\s*([\d,]+(?:\.\d+)?)",
        r"iv_base\s*[≈~:=]\s*₹?\s*([\d,]+(?:\.\d+)?)",
        r"base IV\s*[≈~:=]?\s*₹?\s*([\d,]+(?:\.\d+)?)",
    ):
        m = re.search(pat, body, re.I)
        if m:
            base = parse_float(m.group(1), 0) or 0
            break
    for pat in (
        r"IV_high\s*[≈~:=]\s*₹?\s*([\d,]+(?:\.\d+)?)",
        r"iv_high\s*[≈~:=]\s*₹?\s*([\d,]+(?:\.\d+)?)",
        r"Sell\s*₹?\s*\([^)]*\)\s*=\s*₹?\s*([\d,]+(?:\.\d+)?)",
        r"fair-value target[^₹]*₹?\s*([\d,]+(?:\.\d+)?)",
    ):
        m = re.search(pat, body, re.I)
        if m:
            high = parse_float(m.group(1), 0) or 0
            break
    return low, base, high


def _extract_live_price_from_body(body: str) -> float | None:
    body = _body_only(body)
    for pat in (
        r"Live price\s*₹?\s*([\d,]+(?:\.\d+)?)",
        r"live price\s*₹?\s*([\d,]+(?:\.\d+)?)",
        r"Live\s*₹?\s*([\d,]+(?:\.\d+)?)",
    ):
        m = re.search(pat, body[:12000], re.I)
        if m:
            return parse_float(m.group(1))
    return None


def _extract_mos_from_body(body: str) -> float | None:
    body = _body_only(body)
    m = re.search(r"MoS\s*(?:at IV_base\s*)?=\s*[*]*([−\-+]?\d+(?:\.\d+)?)\s*[*]*\s*%", body, re.I)
    if m:
        return round(float(m.group(1).replace("−", "-")), 1)
    return None


LEGACY_IV_FM_KEYS = ("intrinsic_value_low", "intrinsic_value_high", "sell")
V2_IV_FM_KEYS = ("iv_low", "iv_base", "iv_high", "sell_target")


def has_complete_v2_iv_set(fm: dict[str, str]) -> bool:
    return all(parse_float(fm.get(k)) for k in V2_IV_FM_KEYS)


def has_legacy_iv_extras(fm: dict[str, str]) -> bool:
    return any(str(fm.get(k, "")).strip() for k in LEGACY_IV_FM_KEYS)


def _iv_int(fm: dict[str, str], key: str) -> int | None:
    v = parse_float(fm.get(key))
    return int(v) if v is not None else None


def legacy_iv_disagrees_with_v2(fm: dict[str, str]) -> tuple[bool, list[str]]:
    """True when both v2 and legacy IV keys are present and any pair disagrees."""
    if not has_complete_v2_iv_set(fm) or not has_legacy_iv_extras(fm):
        return False, []
    reasons: list[str] = []
    for v2k, legk in (("iv_low", "intrinsic_value_low"),
                      ("iv_high", "intrinsic_value_high"),
                      ("sell_target", "sell")):
        leg, v2 = _iv_int(fm, legk), _iv_int(fm, v2k)
        if leg is not None and v2 is not None and leg != v2:
            reasons.append(f"{legk}={leg} vs {v2k}={v2}")
    return bool(reasons), reasons


def get_iv_triple(fm: dict[str, str], body: str = "") -> tuple[float, float, float]:
    base = parse_float(fm.get("iv_base") or fm.get("intrinsic_value_estimate"), 0) or 0
    low = parse_float(fm.get("iv_low") or fm.get("intrinsic_value_low"), 0) or 0
    high = parse_float(
        fm.get("iv_high") or fm.get("intrinsic_value_high") or fm.get("sell_target") or fm.get("sell"),
        0,
    ) or 0
    if body and (not base or not low or not high):
        bl, bb, bh = _extract_iv_from_body(body)
        low = low or bl
        base = base or bb
        high = high or bh
    if base and not low:
        low = round(base * 0.75)
    if base and not high:
        high = round(base * 1.35)
    if not base and high:
        base = high * 0.75
    return low or base, base, high or base


def compute_buy_below(iv_base: float, conv: int) -> int:
    if not iv_base:
        return 0
    req = required_mos(conv)
    return int(round(iv_base * (1 - req / 100)))


def normalize_brain_model(fm: dict[str, str], body: str = "") -> str:
    raw = fm.get("brain_model") or fm.get("model") or ""
    raw = raw.split("(")[0].strip().lower()
    valid = {
        "bank",
        "insurance",
        "consumer-brand",
        "commodity-cyclical",
        "utility-psu",
        "capital-goods",
        "platform",
        "general",
    }
    if raw in valid:
        return raw
    sector = (fm.get("sector") or "").lower()
    blob = sector + " " + body[:2000].lower()
    if "bank" in blob or "nbfc" in blob:
        return "bank"
    if "insurance" in blob:
        return "insurance"
    if "platform" in blob or "marketplace" in blob or "exchange" in blob:
        return "platform"
    if "psu" in blob or "utility" in blob or "navratna" in blob:
        return "utility-psu"
    if "commodity" in blob or "cyclical" in blob or "mining" in blob or "coal" in blob:
        return "commodity-cyclical"
    if "capital goods" in blob or "oem" in blob or "industrial" in blob:
        return "capital-goods"
    if "fmcg" in blob or "consumer" in blob or "brand" in blob:
        return "consumer-brand"
    return "general"
