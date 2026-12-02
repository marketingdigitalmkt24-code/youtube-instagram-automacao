#!/usr/bin/env python3
"""Compara o desempenho dos vídeos do canal com vídeos de referência (só leitura).

Uso: python compare_videos.py --ref 6St5-UPN6C4 [--ref ...] --output pasta
Lê título, descrição, tags, duração, idade, views/curtidas/comentários dos vídeos de
referência e dos uploads recentes do canal (videos.list / playlistItems.list).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "seo"))
from seo_performance_review import API, access_token, fetch_videos  # noqa: E402


def details(token: str, ids: list[str]) -> list[dict]:
    response = requests.get(f"{API}/videos", params={
        "part": "snippet,statistics,contentDetails,status", "id": ",".join(ids)},
        headers={"Authorization": f"Bearer {token}"}, timeout=20)
    response.raise_for_status()
    return response.json().get("items", [])


def channel(token: str, cid: str) -> dict:
    response = requests.get(f"{API}/channels", params={"part": "snippet,statistics", "id": cid},
                            headers={"Authorization": f"Bearer {token}"}, timeout=20)
    response.raise_for_status()
    items = response.json().get("items", [])
    return items[0] if items else {}


def row(video: dict, now: datetime) -> dict:
    sn, st, cd = video.get("snippet", {}), video.get("statistics", {}), video.get("contentDetails", {})
    published = datetime.fromisoformat(sn["publishedAt"].replace("Z", "+00:00"))
    hours = max((now - published).total_seconds() / 3600, 1)
    views = int(st.get("viewCount", 0) or 0)
    return {"id": video["id"], "title": sn.get("title"), "channel": sn.get("channelTitle"),
            "channel_id": sn.get("channelId"), "published": sn.get("publishedAt"),
            "duration": cd.get("duration"), "views": views, "views_per_hour": round(views / hours, 2),
            "likes": st.get("likeCount"), "comments": st.get("commentCount"),
            "tags": sn.get("tags", [])[:15], "category": sn.get("categoryId"),
            "language": sn.get("defaultAudioLanguage"), "description_start": sn.get("description", "")[:300]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ref", action="append", default=[])
    parser.add_argument("--output", default="video-automation/output/analise")
    args = parser.parse_args()
    config = json.loads((ROOT / "monitor" / "channel.json").read_text(encoding="utf-8"))
    token = access_token(config["refresh_token_env"])
    now = datetime.now(timezone.utc)
    refs = [row(v, now) for v in details(token, args.ref)] if args.ref else []
    ref_channels = {r["channel_id"]: channel(token, r["channel_id"]).get("statistics", {}) for r in refs}
    ours = [row(v, now) for v in details(token, [v["id"] for v in fetch_videos(token, config["channel_id"], 60)][:50])]
    own_channel = channel(token, config["channel_id"]).get("statistics", {})
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    data = {"generated_at": now.isoformat(timespec="seconds"), "references": refs,
            "reference_channels": ref_channels, "own_channel": own_channel, "own_videos": ours}
    (out / "comparacao.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"references": refs, "reference_channels": ref_channels, "own_channel": own_channel},
                     ensure_ascii=False, indent=1))
    for r in sorted(ours, key=lambda r: -r["views"])[:25]:
        print(f"OWN: {r['views']:>6} views | {r['views_per_hour']:>6}/h | {r['duration']:>8} | {r['published'][:16]} | {r['title'][:80]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
