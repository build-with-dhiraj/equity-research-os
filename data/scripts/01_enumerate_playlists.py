#!/usr/bin/env python3
"""Phase 1 — enumerate 22 Munger/Buffett YouTube playlists."""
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
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone

API_KEY = os.environ.get("YOUTUBE_API_KEY", "").strip()
if not API_KEY:
    print("ERROR: YOUTUBE_API_KEY not set", file=sys.stderr)
    sys.exit(1)

PLAYLISTS = [
    ("PLx28zU8ctIRpnsike3uYw7m53fnhjeumr", "shared", "Best of WB+CM+BRK"),
    ("PLyeG_Tr8eXZmN2pp1LVVd3EawBfNwprC3", "munger", "M1"),
    ("PLI84Sf0aDgazRojpYTLTXFE6Iaf5bkYr_", "munger", "M2"),
    ("PL3JIwaA9fHXuZeby3fhbx1EDT1KMXFC6D", "munger", "M3"),
    ("PLsjC6kDbUo251sb3_tDkY1dk0WuiABKgV", "munger", "M4"),
    ("PL3JIwaA9fHXuVZV496vyg-Sr7oAWlm57J", "munger", "M5"),
    ("PLUVmaYMIIrPgD7J4M48nqAT-GBvH6Jr1J", "munger", "M6"),
    ("PLqF2L9XShvIMsC-UgIcMeLThVEvAfZW_o", "munger", "M7"),
    ("PLMAymlegdfgODhZlMHXzNdabvCVElbaNu", "munger", "M8"),
    ("PLqFREfF3edKiaW8FCGf7oRu9TzDbesQ9n", "munger", "M9"),
    ("PLcDzFonToUoZllBsYahZL8n2R-Zp6hbbv", "munger", "M10"),
    ("PLkwMVdUuLmnhPF5gKd2OFfy-beZp4zWzn", "munger", "M11"),
    ("PLk1CSXINEY6PJt46A8PcppM0BzNwFFn8r", "munger", "M12"),
    ("PLECECA66C0CE68B1E", "buffett", "B1"),
    ("PLD3EB06EC4A19BFB8", "buffett", "B2"),
    ("PLsJrbQrdqmnzgPyboulJK9HQWxHHj-GdT", "buffett", "B3"),
    ("PL1tElHf1h-MZLRho7b8TQ78zUGQv5XhOT", "buffett", "B4"),
    ("PLq-w-W7JoGRI_hc1PKJaNAm1kyxB69iq8", "buffett", "B5"),
    ("PL7aFD7bbigjgjUt0L2LWk3yr6YO9G3M5o", "buffett", "B6"),
    ("PLq-w-W7JoGRI8QsV3Zr4qwFdK1FD9bTPf", "buffett", "B7"),
    ("PLq-w-W7JoGRKdTsUYql1Bjv5Dv8D4YxrN", "buffett", "B8"),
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


def get_playlist_meta(pl_id):
    data = yt_get("playlists", {"part": "snippet,contentDetails", "id": pl_id, "maxResults": 1})
    if not data.get("items"):
        return None
    item = data["items"][0]
    return {
        "playlist_id": pl_id,
        "title": item["snippet"]["title"],
        "channel_title": item["snippet"]["channelTitle"],
        "channel_id": item["snippet"]["channelId"],
        "item_count": item["contentDetails"]["itemCount"],
    }


def enumerate_playlist(pl_id):
    videos = []
    page_token = None
    while True:
        params = {"part": "snippet,contentDetails", "playlistId": pl_id, "maxResults": 50}
        if page_token:
            params["pageToken"] = page_token
        data = yt_get("playlistItems", params)
        for item in data.get("items", []):
            sn = item.get("snippet", {})
            cd = item.get("contentDetails", {})
            vid = cd.get("videoId") or sn.get("resourceId", {}).get("videoId")
            if not vid:
                continue
            videos.append({
                "video_id": vid,
                "title": sn.get("title", "").strip(),
                "channel_id": sn.get("videoOwnerChannelId") or sn.get("channelId", ""),
                "channel_title": sn.get("videoOwnerChannelTitle") or sn.get("channelTitle", ""),
                "published_at": sn.get("publishedAt", ""),
            })
        page_token = data.get("nextPageToken")
        if not page_token:
            break
    return videos


def main():
    videos_by_id = {}
    playlists_meta = {}
    skipped = []

    for i, (pl_id, mentor_bucket, label) in enumerate(PLAYLISTS, 1):
        print(f"[{i}/{len(PLAYLISTS)}] {mentor_bucket} {label}", flush=True)
        try:
            meta = get_playlist_meta(pl_id)
            if not meta:
                skipped.append({"playlist_id": pl_id, "reason": "not_found"})
                continue
            playlists_meta[pl_id] = {**meta, "mentor_bucket": mentor_bucket, "label": label}
            items = enumerate_playlist(pl_id)
            new = 0
            for v in items:
                vid = v["video_id"]
                parent = {"playlist_id": pl_id, "mentor_bucket": mentor_bucket}
                if vid in videos_by_id:
                    videos_by_id[vid]["parent_playlists"].append(parent)
                else:
                    videos_by_id[vid] = {**v, "parent_playlists": [parent]}
                    new += 1
            print(f"  {len(items)} items ({new} new)", flush=True)
        except Exception as e:
            skipped.append({"playlist_id": pl_id, "reason": str(e)})

    for v in videos_by_id.values():
        buckets = [p["mentor_bucket"] for p in v["parent_playlists"]]
        counts = Counter(buckets)
        top = counts.most_common(2)
        if len(top) > 1 and top[0][1] == top[1][1]:
            v["mentor_bucket"] = "shared"
        else:
            v["mentor_bucket"] = top[0][0]

    out = {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "quota_used": quota_used,
        "playlists": playlists_meta,
        "skipped": skipped,
        "videos": videos_by_id,
        "stats": {
            "playlists_attempted": len(PLAYLISTS),
            "playlists_resolved": len(playlists_meta),
            "unique_videos_after_layer_1_dedup": len(videos_by_id),
            "videos_in_multiple_playlists": sum(1 for v in videos_by_id.values() if len(v["parent_playlists"]) > 1),
        },
    }
    out_path = str(MANIFESTS_DIR / "youtube-playlists-enumerated.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(out, f, indent=2)
    print(json.dumps(out["stats"], indent=2))
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
