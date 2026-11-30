#!/usr/bin/env python3
"""Discover actionable Instagram growth updates from free RSS feeds."""
from __future__ import annotations
import hashlib, json, os, re, xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote
import requests
ROOT = Path(__file__).resolve().parents[2]
TOPICS = ROOT / "video-automation/affiliate/instagram_topics.json"
HEADERS = {"User-Agent": "AgenciaMKTInstagramTopicResearch/2.0"}
FEEDS = [
 "https://about.fb.com/br/news/feed/",
 "https://news.google.com/rss/search?q="+quote('(Instagram OR Instagram Reels OR Instagram Stories) (como usar OR tutorial OR atualização OR novo recurso OR ferramenta)',safe="")+"&hl=pt-BR&gl=BR&ceid=BR:pt-419",
]
EXCLUDE = re.compile(r"celebr|fofoca|namor|separ|morte|acidente|crime|guerra|eleiç|polític|futebol|flamengo|corinthians|bbb|reality|mc livinho|zendaya|tom holland",re.I)
PLATFORM = re.compile(r"instagram|reels|stories|direct|meta business suite",re.I)
ACTION = re.compile(r"como (usar|fazer|criar|editar|ativar|configurar|publicar)|tutorial|passo a passo|recurso|ferramenta|atualizaç|função|editar|criar",re.I)
def clean(value):
 value=re.sub(r"<[^>]+>"," ",value or "")
 return re.sub(r"\s+"," ",value).strip()
def read_feed(url):
 response=requests.get(url,headers=HEADERS,timeout=20); response.raise_for_status()
 # Some publisher feeds contain illegal XML control characters. Decode and
 # remove only characters forbidden by XML 1.0 before parsing; keep all text.
 xml_text=response.content.decode("utf-8-sig",errors="replace")
 xml_text=re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F\uFFFE\uFFFF]","",xml_text)
 # Escape bare ampersands but preserve valid XML entities.
 xml_text=re.sub(r"&(?!#\d+;|#x[0-9a-fA-F]+;|amp;|lt;|gt;|quot;|apos;)","&amp;",xml_text)
 # Escape bare ampersands but preserve valid XML entities.
 xml_text=re.sub(r"&(?!#\\d+;|#x[0-9a-fA-F]+;|amp;|lt;|gt;|quot;|apos;)","&amp;",xml_text)
 root=ET.fromstring(xml_text); result=[]
 for node in root.findall(".//item"):
  title=clean(node.findtext("title","")); summary=clean(node.findtext("description","")); link=clean(node.findtext("link",""))
  if title and link: result.append({"title":title,"summary":summary[:900],"url":link,"published":clean(node.findtext("pubDate",""))})
 ns={"a":"http://www.w3.org/2005/Atom"}
 for node in root.findall(".//a:entry",ns):
  title=clean(node.findtext("a:title","",ns)); summary=clean(node.findtext("a:summary","",ns) or node.findtext("a:content","",ns))
  link_node=node.find("a:link",ns); link=link_node.attrib.get("href","") if link_node is not None else ""
  if title and link: result.append({"title":title,"summary":summary[:900],"url":link,"published":clean(node.findtext("a:updated","",ns))})
 return result
def is_actionable(item):
 # The headline itself must describe an Instagram-specific how-to or feature.
 return bool(PLATFORM.search(item["title"]) and ACTION.search(item["title"]) and not EXCLUDE.search(item["title"]+" "+item["summary"]))
def make_topic(item):
 digest=hashlib.sha256(item["url"].encode()).hexdigest()[:12]
 return {
  "id":f"trend-{digest}","keyword":"Seguidores Instagram",
  "subject":f"Como usar a novidade do Instagram: {item['title']}"[:90],
  "search_keyword":"Seguidores Instagram","thumbnail_hook":"NOVIDADE DO INSTAGRAM",
  "problem":"Você viu uma novidade do Instagram, mas ainda não sabe onde encontrar a função e como testar na sua conta.",
  "tip":f"A notícia informa: {item['summary'][:350]}. Para conferir, abra o Instagram, entre na área indicada pela notícia e veja se a função aparece na sua conta. Se estiver disponível, teste primeiro em um conteúdo simples. Compare o resultado com uma publicação anterior e só mantenha a mudança se ela ajudar seu público a entender, encontrar ou acompanhar seu perfil. A liberação pode variar entre contas.",
  "campaign":"followers_growth","trend_kind":"news_update","trend_source":item["url"],
  "trend_published":item["published"],"trend_headline":item["title"],"editorial_status":"pending_review"
 }
def main():
 existing=json.loads(TOPICS.read_text(encoding="utf-8"))
 known_urls={x.get("trend_source") for x in existing if x.get("trend_source")}; known_ids={x["id"] for x in existing}; found=[]
 for feed in FEEDS:
  try:
   items=read_feed(feed); print(f"TREND_FEED_OK: {feed} items={len(items)}")
  except Exception as exc:
   print(f"TREND_FEED_WARNING: {feed} {type(exc).__name__}: {exc}"); continue
  for item in items:
   if item["url"] in known_urls: continue
   if not is_actionable(item):
    if EXCLUDE.search(item["title"]+" "+item["summary"]): print(f"TREND_REJECTED_IRRELEVANT: {item['title']}")
    continue
   topic=make_topic(item)
   if topic["id"] not in known_ids: found.append(topic); known_ids.add(topic["id"]); known_urls.add(item["url"])
 if found:
  existing.extend(found)
  # Validate before an atomic replacement so concurrent readers never see a
  # partially written topic bank.
  payload=json.dumps(existing,ensure_ascii=False,indent=2)+"\n"
  json.loads(payload)
  temporary=TOPICS.with_suffix(TOPICS.suffix+".tmp")
  temporary.write_text(payload,encoding="utf-8")
  json.loads(temporary.read_text(encoding="utf-8"))
  os.replace(temporary,TOPICS)
 print(f"INSTAGRAM_NEW_TREND_TOPICS: {len(found)}")
 for topic in found[:15]: print(f"DISCOVERED_TOPIC: {topic['subject']} | source={topic['trend_source']}")
 return 0
if __name__=="__main__": raise SystemExit(main())
