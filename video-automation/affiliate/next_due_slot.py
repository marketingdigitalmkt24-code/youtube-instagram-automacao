#!/usr/bin/env python3
"""Pick the Instagram slot to publish now (stdlib only; runs before pip install).

GitHub Actions often delays or drops scheduled runs. Instead of accepting only
the slot whose time was in the last 60 minutes, every scheduled run publishes
the OLDEST slot of today that is already due (within CATCHUP_MINUTES) and has
not been published yet. One slot per run, so the channel is never flooded.
Prints the slot number, or 0 when there is nothing to do.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schedule_plan import times_for  # noqa: E402  (horários do dia: dinâmicos, 10 por dia)
CATCHUP_MINUTES = int(os.getenv("INSTAGRAM_CATCHUP_MINUTES", "180"))


def api(url: str):
    request = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
        "Accept": "application/vnd.github+json",
    })
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def published_slots(date: str) -> set[int]:
    repo = os.environ["GITHUB_REPOSITORY"]
    tag = f"youtube-affiliate-instagram-{date[:7]}"
    slots: set[int] = set()
    page = 1
    while True:
        releases = api(f"https://api.github.com/repos/{repo}/releases?per_page=100&page={page}")
        for release in releases:
            if release.get("tag_name") != tag or not release.get("draft"):
                continue
            asset_page = 1
            while True:
                assets = api(f"https://api.github.com/repos/{repo}/releases/{release['id']}/assets"
                             f"?per_page=100&page={asset_page}")
                for asset in assets:
                    name = asset.get("name", "")
                    if name.startswith(f"{date}-slot-") and "-topic-" in name:
                        slots.add(int(name[len(date) + 6:len(date) + 8]))
                if len(assets) < 100:
                    break
                asset_page += 1
        if len(releases) < 100:
            break
        page += 1
    return slots


def main() -> int:
    now = datetime.now(ZoneInfo("America/Sao_Paulo"))
    date = now.date().isoformat()
    current = now.hour * 60 + now.minute
    times = times_for(date)
    due = [index + 1 for index, (hour, minute) in enumerate(times)
           if 0 <= current - (hour * 60 + minute) <= CATCHUP_MINUTES]
    done = published_slots(date) if due else set()
    pending = [slot for slot in due if slot not in done]
    slot = pending[0] if pending else 0
    plan = " ".join(f"{h:02d}:{m:02d}" for h, m in times)
    print(f"SCHEDULE_CHECK {now:%Y-%m-%d %H:%M} plano=[{plan}] due={due} published={sorted(done)} -> slot={slot}",
          file=sys.stderr)
    print(slot)
    return 0


if __name__ == "__main__":
    sys.exit(main())
