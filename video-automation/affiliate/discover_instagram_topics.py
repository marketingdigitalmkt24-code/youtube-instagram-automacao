#!/usr/bin/env python3
"""Discover fresh Instagram topics from free public RSS feeds; no paid API keys."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote

import requests

ROOT = Path(__file__).resolve().parents[2]
TOPICS = ROOT / "video-automation/affiliate/instagram_topics.json"
USER_AGENT = "AgenciaMKTInstagramTopicResearch/1.0 (public RSS reader)"
FEEDS = [
    "https://about.fb.com/br/news/feed/",
    "https://news.google.com/rss/search?q=" + quote(
        '(Instagram OR Reels OR Stories OR Edits) (novidade OR atualização OR recurso OR mudança OR dica)',
        safe="",
    ) + "&hl=pt-BR&gl=BR&ceid=BR:pt-419",
    "https://trends.google.com/trending/rss?geo=BR",
]
RELEVANT = re.compile(r"instagram|reels|stories|edits|criador|criadores|perfil|seguidores|meta ai", re.I)
EXCLUDE = re.compile(r"eleiç|polític|crime|guerra|futebol|celebridade|fofoca", re.I)


def clean(value: str) -> str:
    value = re.sub(r"<[^>]+>", " ", value or "")
    value = re.sub(r"&(?:nbsp|amp|quot|#\d+);", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def read_feed(url: str) -> list[dict]:
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=20)
    response.raise_for_status()
    root = ET.fromstring(response.content)
    items = []
    for node in root.findall(".//item"):
        title = clean(node.findtext("title", ""))
        description = clean(node.findtext("description", ""))
        link = clean(node.findtext("link", ""))
        published = clean(node.findtext("pubDate", ""))
        if title and link:
            items.append({"title": title, "summary": description[:900], "url": link, "published": published})
    # Atom support
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for node in root.findall(".//a:entry", ns):
        title = clean(node.findtext("a:title", "", ns))
        summary = clean(node.findtext("a:summary", "", ns) or node.findtext("a:content", "", ns))
        link_node = node.find("a:link", ns)
        link = link_node.attrib.get("href", "") if link_node is not None else ""
        published = clean(node.findtext("a:updated", "", ns))
        if title and link:
            items.append({"title": title, "summary": summary[:900], "url": link, "published": published})
    return items


def make_topic(item: dict) -> dict:
    title = item["title"]
    summary = item["summary"] or "A publicação apresenta uma novidade ou orientação relacionada ao Instagram."
    digest = hashlib.sha256(item["url"].encode("utf-8")).hexdigest()[:12]
    subject = f"Instagram: como aproveitar {title}"
    subject = subject[:76].rstrip(" .,:;!?")
    problem = (
        f"muita gente vê a novidade “{title}”, mas não sabe o que mudou nem como isso pode ajudar no perfil"
    )
    tip = (
        f"A informação publicada é: {summary[:430]}. Primeiro, abra o Instagram e confira se o recurso "
        f"já aparece na sua conta. Depois, teste a função em uma publicação real e observe se ela facilita "
        f"a criação, a descoberta do perfil ou a conversa com seu público. A disponibilidade pode variar "
        f"por conta e região; não trate um teste como lançamento geral."
    )
    return {
        "id": f"trend-{digest}",
        "keyword": "Seguidores Instagram",
        "subject": subject,
        "search_keyword": "Seguidores Instagram",
        "thumbnail_hook": "NOVIDADE NO INSTAGRAM",
        "problem": problem,
        "tip": tip,
        "campaign": "followers_growth",
        "trend_kind": "news_update",
        "trend_source": item["url"],
        "trend_published": item["published"],
        "trend_headline": title,
    }


def main() -> int:
    existing = json.loads(TOPICS.read_text(encoding="utf-8"))
    known_urls = {item.get("trend_source") for item in existing if item.get("trend_source")}
    known_ids = {item["id"] for item in existing}
    found = []
    for feed in FEEDS:
        try:
            items = read_feed(feed)
            print(f"TREND_FEED_OK: {feed} items={len(items)}")
        except Exception as exc:
            print(f"TREND_FEED_WARNING: {feed} {type(exc).__name__}: {exc}")
            continue
        for item in items:
            text = f"{item['title']} {item['summary']}"
            if not RELEVANT.search(text) or EXCLUDE.search(text):
                continue
            if item["url"] in known_urls:
                continue
            topic = make_topic(item)
            if topic["id"] not in known_ids:
                found.append(topic)
                known_ids.add(topic["id"])
                known_urls.add(item["url"])
    # Keep the evergreen bank plus every discovered source item for future deduplication.
    if found:
        existing.extend(found)
        TOPICS.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"INSTAGRAM_NEW_TREND_TOPICS: {len(found)}")
        for topic in found[:20]:
            print(f"DISCOVERED_TOPIC: {topic['subject']} | source={topic['trend_source']}")
    else:
        print("INSTAGRAM_NEW_TREND_TOPICS: 0 (using unused curated topics)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
