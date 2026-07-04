#!/usr/bin/env python3
"""Phase 2 — fetch video metadata and apply pre-flight gate."""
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
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API_KEY = os.environ.get("YOUTUBE_API_KEY", "").strip()
ENUM_PATH = str(MANIFESTS_DIR / "youtube-playlists-enumerated.json")
OUT_PATH = str(MANIFESTS_DIR / "youtube-videos-gated.json")

MIN_DURATION_SEC = 300      # 5 min — drop shorts/fluff
MAX_DURATION_SEC = 28800    # 8 hr — keep full Berkshire meetings

LOW_SIGNAL_CHANNEL_PATTERNS = [
    r"wisdom vault",
    r"investor sage",
    r"financial hub",
    r"motivation",
    r"mindset",
    r"stock market tips",
    r"get rich",
    r"crypto",
    r"forex",
    r"trading signals",
]

WHITELIST_CHANNEL_PATTERNS = [
    r"berkshire",
    r"warren buffett",
    r"charlie munger",
    r"cnbc",
    r"daily journal",
    r"acquired",
    r"tilson",
    r"columbia",
    r"harvard",
    r"usc",
    r"notre dame",
    r"nebraska",
    r"georgia",
    r"yahoo finance",
    r"bloomberg",
    r"financial times",
    r"valuewalk",
    r"csinvesting",
]

API_BASE = "https://www.googleapis.com/youtube/v3"
quota_used = 0


def yt_get(endpoint, params):
    global quota_used
    params = {**params, "key": API_KEY}
    url = f"{API_BASE}/{endpoint}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": "invest-vault/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        quota_used += 1
        return json.loads(resp.read().decode())


def parse_duration(iso: str) -> int:
    # PT1H2M3S
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    h, mi, s = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + s


def matches_any(text: str, patterns: list[str]) -> bool:
    t = (text or "").lower()
    return any(re.search(p, t) for p in patterns)


def fetch_video_details(video_ids: list[str]) -> dict:
    out = {}
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i : i + 50]
        data = yt_get("videos", {"part": "snippet,contentDetails,statistics", "id": ",".join(batch), "maxResults": 50})
        for item in data.get("items", []):
            vid = item["id"]
            sn = item.get("snippet", {})
            cd = item.get("contentDetails", {})
            st = item.get("statistics", {})
            out[vid] = {
                "duration_sec": parse_duration(cd.get("duration", "")),
                "description": sn.get("description", ""),
                "tags": sn.get("tags", []),
                "view_count": int(st.get("viewCount", 0) or 0),
                "like_count": int(st.get("likeCount", 0) or 0),
                "channel_title": sn.get("channelTitle", ""),
                "channel_id": sn.get("channelId", ""),
                "title": sn.get("title", ""),
                "published_at": sn.get("publishedAt", ""),
            }
    return out


def gate_video(v: dict, details: dict) -> tuple[bool, str]:
    d = details.get(v["video_id"], {})
    title = d.get("title") or v.get("title", "")
    channel = d.get("channel_title") or v.get("channel_title", "")
    duration = d.get("duration_sec", 0)

    if duration and duration < MIN_DURATION_SEC:
        return False, "too_short"
    if duration and duration > MAX_DURATION_SEC:
        return False, "too_long"
    if matches_any(channel, LOW_SIGNAL_CHANNEL_PATTERNS) and not matches_any(channel, WHITELIST_CHANNEL_PATTERNS):
        return False, "low_signal_channel"
    if re.search(r"#shorts|shorts\b", title, re.I):
        return False, "shorts_title"
    return True, "passed"


def main():
    if not API_KEY:
        print("ERROR: YOUTUBE_API_KEY not set", file=sys.stderr)
        sys.exit(1)
    enum = json.load(open(ENUM_PATH))
    videos = list(enum["videos"].values())
    details = fetch_video_details([v["video_id"] for v in videos])

    passed, dropped = [], []
    for v in videos:
        merged = {**v, **details.get(v["video_id"], {})}
        ok, reason = gate_video(v, details)
        merged["gate_reason"] = reason
        if ok:
            passed.append(merged)
        else:
            dropped.append(merged)

    out = {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "quota_used": quota_used,
        "gate_config": {
            "min_duration_sec": MIN_DURATION_SEC,
            "max_duration_sec": MAX_DURATION_SEC,
        },
        "stats": {
            "input_unique": len(videos),
            "passed": len(passed),
            "dropped": len(dropped),
            "passed_munger": sum(1 for x in passed if x.get("mentor_bucket") == "munger"),
            "passed_buffett": sum(1 for x in passed if x.get("mentor_bucket") == "buffett"),
            "passed_shared": sum(1 for x in passed if x.get("mentor_bucket") == "shared"),
        },
        "passed": passed,
        "dropped": dropped,
    }
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w") as f:
        json.dump(out, f, indent=2)
    print(json.dumps(out["stats"], indent=2))
    print(f"Wrote {OUT_PATH}")


if __name__ == "__main__":
    main()
