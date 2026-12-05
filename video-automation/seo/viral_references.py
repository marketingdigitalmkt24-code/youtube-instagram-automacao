#!/usr/bin/env python3
"""Referências virais: os Shorts mais vistos dos últimos dias sobre o nicho (só leitura).

Busca no YouTube (search.list, região BR, português, vídeos curtos, ordem por
visualizações, publicados nos últimos N dias) para buscas do nicho Instagram,
lê as estatísticas (videos.list) e calcula visualizações por hora. Grava:
  video-automation/seo/viral-references-instagram.json  (top vídeos + padrões)
  video-automation/output/pesquisa/REFERENCIAS-VIRAIS.md (leitura humana)

Só metadados públicos (título, duração, números). Nada de baixar ou copiar
vídeos de outros canais: os padrões orientam temas, ganchos e duração.
Custo de cota: ~100 unidades por busca (+1 por lote de 50 vídeos).
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "seo"))
from seo_performance_review import API, access_token  # noqa: E402

QUERIES = [
    "dica de instagram", "instagram dicas", "como ganhar seguidores no instagram",
    "como crescer no instagram", "engajamento instagram", "reels dicas instagram",
    "truque instagram", "instagram atualização", "instagram não", "como viralizar no instagram",
]
# Só vídeos do nicho (falam de Instagram/redes) e em português.
NICHE = re.compile(r"instagram|\binsta\b|\breels?\b|stories|\bstory\b|seguidor|engajamento|curtida|"
                   r"algoritmo|viraliz|alcance|\bbio\b|\bdirect\b|hashtag", re.I)
# Título com cara de dica/solução (o formato do canal), não entretenimento ou notícia política.
HELP = re.compile(r"\bcomo\b|dica|truque|erro|problema|resolv|aprend|cresc|ganh|viraliz|segredo|"
                  r"novidade|nova função|atualiza|não aparece|nao aparece|passo a passo|tutorial|faça|faca|evite|pare de", re.I)
OFF = re.compile(r"bolsonaro|lula|política|politica|vaquejada|gta|minecraft|free fire|funk|remix|clipe", re.I)
SPANISH = re.compile(r"[ñ¿¡]|\b(el|los|las|tu|cómo|como hacer que|seguidores en|para que|truco|consejos|mi|una)\b", re.I)
PORTUGUESE = re.compile(r"ção|ções|ões|ã|õ|\b(você|voce|não|nao|seu|sua|pra|dica|dicas|truque|como ganhar|meu|minha)\b", re.I)
OUT = ROOT / "seo" / "viral-references-instagram.json"
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")


def iso_seconds(value: str) -> int:
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value or "")
    if not m:
        return 0
    h, mi, s = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + s


def search(token: str, query: str, since: str, limit: int) -> list[str]:
    import time
    for attempt in range(4):
        r = requests.get(f"{API}/search", params={
            "part": "id", "type": "video", "q": query, "order": "viewCount", "videoDuration": "short",
            "publishedAfter": since, "regionCode": "BR", "relevanceLanguage": "pt", "maxResults": limit,
        }, headers={"Authorization": f"Bearer {token}"}, timeout=20)
        if r.status_code != 429:
            break
        time.sleep(5 * (attempt + 1))  # limite por minuto: espera e tenta de novo
    time.sleep(2)  # espaça as buscas para não estourar o limite
    r.raise_for_status()
    return [i["id"]["videoId"] for i in r.json().get("items", []) if i.get("id", {}).get("videoId")]


def details(token: str, ids: list[str]) -> list[dict]:
    out = []
    for i in range(0, len(ids), 50):
        r = requests.get(f"{API}/videos", params={
            "part": "snippet,statistics,contentDetails", "id": ",".join(ids[i:i + 50])},
            headers={"Authorization": f"Bearer {token}"}, timeout=20)
        r.raise_for_status()
        out += r.json().get("items", [])
    return out


def patterns(rows: list[dict]) -> dict:
    if not rows:
        return {}
    titles = [r["title"] for r in rows]
    first = Counter(" ".join(t.lower().split()[:2]) for t in titles)
    words = Counter(w for t in titles for w in re.findall(r"[a-zà-ú]{4,}", t.lower())
                    if w not in {"instagram", "shorts", "short", "para", "como", "você", "voce", "isso", "esse", "essa",
                                 "reels", "viral", "shortvideo", "dicas"})
    return {
        "videos": len(rows),
        "median_seconds": statistics.median(r["seconds"] for r in rows),
        "share_under_30s": round(sum(r["seconds"] <= 30 for r in rows) / len(rows), 2),
        "share_question_title": round(sum("?" in t for t in titles) / len(titles), 2),
        "share_emoji_title": round(sum(bool(EMOJI.search(t)) for t in titles) / len(titles), 2),
        "median_title_chars": statistics.median(len(t) for t in titles),
        "common_openings": [w for w, _ in first.most_common(10)],
        "common_words": [w for w, _ in words.most_common(25)],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--per-query", type=int, default=25)
    parser.add_argument("--output", default=str(ROOT / "output" / "pesquisa"))
    parser.add_argument("--save", action="store_true", help="grava seo/viral-references-instagram.json")
    args = parser.parse_args()
    config = json.loads((ROOT / "monitor" / "channel.json").read_text(encoding="utf-8"))
    token = access_token(config["refresh_token_env"])
    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=args.days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids, by_query = [], {}
    for q in QUERIES:
        try:
            found = search(token, q, since, args.per_query)
        except requests.HTTPError as exc:
            print(f"VIRAL_SEARCH_WARNING: {q}: {exc}")
            continue
        by_query[q] = found
        ids += [i for i in found if i not in ids]
    rows = []
    for v in details(token, ids):
        sn, st, cd = v["snippet"], v.get("statistics", {}), v.get("contentDetails", {})
        if sn.get("channelId") == config["channel_id"]:
            continue
        text = f"{sn.get('title', '')} {sn.get('description', '')[:300]}"
        lang = (sn.get("defaultAudioLanguage") or sn.get("defaultLanguage") or "").lower()
        title = sn.get("title", "")
        if not NICHE.search(title) or not HELP.search(title) or OFF.search(text):
            continue
        if lang and not lang.startswith("pt"):
            continue
        if not lang and (SPANISH.search(sn.get("title", "")) or not PORTUGUESE.search(text)):
            continue
        secs = iso_seconds(cd.get("duration", ""))
        if not secs or secs > 180:
            continue
        published = datetime.fromisoformat(sn["publishedAt"].replace("Z", "+00:00"))
        hours = max((now - published).total_seconds() / 3600, 1)
        views = int(st.get("viewCount", 0) or 0)
        rows.append({"id": v["id"], "url": f"https://youtube.com/shorts/{v['id']}", "title": sn.get("title", ""),
                     "channel": sn.get("channelTitle", ""), "published": sn["publishedAt"], "seconds": secs,
                     "views": views, "views_per_hour": round(views / hours, 1),
                     "likes": int(st.get("likeCount", 0) or 0), "comments": int(st.get("commentCount", 0) or 0)})
    rows.sort(key=lambda r: -r["views_per_hour"])
    top = rows[:40]
    data = {"updated_on": now.date().isoformat(), "window_days": args.days, "queries": QUERIES,
            "patterns": patterns(top), "top": top,
            "rule": "Referência de tema, gancho e duração; nunca copiar vídeo, roteiro ou arte de outro canal."}
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    (out / "referencias-virais.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    p = data["patterns"]
    md = [f"# Referências virais — Shorts sobre Instagram (últimos {args.days} dias)", ""]
    if p:
        md += [f"- Duração mediana: {p['median_seconds']} s · até 30 s: {int(p['share_under_30s'] * 100)}%",
               f"- Títulos com pergunta: {int(p['share_question_title'] * 100)}% · com emoji: {int(p['share_emoji_title'] * 100)}%"
               f" · tamanho mediano: {p['median_title_chars']} caracteres",
               f"- Aberturas comuns: {', '.join(p['common_openings'])}",
               f"- Palavras frequentes: {', '.join(p['common_words'])}", ""]
    md += ["| Views/h | Views | Dur. | Título | Canal |", "|---|---|---|---|---|"]
    md += [f"| {r['views_per_hour']} | {r['views']} | {r['seconds']}s | [{r['title'][:70]}]({r['url']}) | {r['channel'][:30]} |"
           for r in top]
    (out / "REFERENCIAS-VIRAIS.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    if args.save:
        OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"VIRAL_REFERENCES_OK: {len(rows)} Shorts analisados, top {len(top)}")
    print(json.dumps(p, ensure_ascii=False))
    for r in top[:25]:
        print(f"VIRAL: {r['views_per_hour']:>8}/h | {r['views']:>8} | {r['seconds']:>3}s | {r['title'][:80]} | {r['channel'][:25]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
