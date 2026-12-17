#!/usr/bin/env python3
"""Site de dicas no GitHub Pages: uma página por tema publicado, com o vídeo, o passo a
passo escrito e o botão para o site da Agência MKT (vendas).

Por que ajuda: o Google indexa páginas de texto com vídeo (VideoObject) muito melhor
que só o YouTube; cada página responde uma busca real ("como fazer X no Instagram")
e leva a pessoa ao site com rastreio ``utm_source=github_pages``.

Dados:
* arquivo do canal (releases ``youtube-affiliate-instagram-AAAA-MM``): marcadores
  ``…-slot-NN-topic|short-<id>.json`` com o ``video_id`` (só lê os novos; o resto
  vem do cache ``videos.json``);
* catálogo ``affiliate/instagram_topics.json`` (assunto, problema, causa, passos).

Uso: python build_site.py --out _site [--cache videos.json] [--offline]
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOPICS = ROOT / "affiliate" / "instagram_topics.json"
SITE_URL = (os.getenv("SITE_URL") or "https://marketingdigitalmkt24-code.github.io/youtube-instagram-automacao").rstrip("/")
SHOP_URL = "https://www.agenciamkt.top/"
CHANNEL_URL = "https://www.youtube.com/channel/UCvSLu2M778ex3WsBlGtGv3g"
BRAND = "Agência MKT"
MARKER = re.compile(r"^(\d{4}-\d{2}-\d{2})-slot-(\d+)-(topic|short)-(.+)\.json$")
DISCLAIMER = ("Os serviços não garantem engajamento, vendas ou crescimento orgânico. Os resultados "
              "também dependem do conteúdo, público e estratégia do perfil.")


def shop_link(campaign: str, content: str = "pagina") -> str:
    return (f"{SHOP_URL}?ig=Site&utm_source=github_pages&utm_medium=site"
            f"&utm_campaign={campaign}&utm_content={content}")


# ----------------------------------------------------------------------------- dados

def load_topics() -> dict[str, dict]:
    data = json.loads(TOPICS.read_text(encoding="utf-8"))
    items = data["topics"] if isinstance(data, dict) else data
    return {t["id"]: t for t in items if t.get("id")}


def fetch_markers(cache: dict) -> dict:
    """Acrescenta ao cache os marcadores novos do arquivo do canal (GitHub releases)."""
    sys.path.insert(0, str(ROOT / "affiliate"))
    from video_common import API, github_session, list_release_assets
    repository, session = github_session()
    releases, page = [], 1
    while True:
        response = session.get(f"{API}/repos/{repository}/releases", params={"per_page": 100, "page": page}, timeout=30)
        response.raise_for_status()
        batch = response.json()
        releases += [r for r in batch if str(r.get("tag_name", "")).startswith("youtube-affiliate-instagram-")]
        if len(batch) < 100:
            break
        page += 1
    added = 0
    for release in releases:
        for asset in list_release_assets(session, repository, release):
            name = asset.get("name", "")
            if not MARKER.match(name) or name in cache:
                continue
            response = session.get(asset["url"], headers={"Accept": "application/octet-stream"}, timeout=30)
            if response.status_code != 200:
                continue
            try:
                marker = response.json()
            except ValueError:
                continue
            if marker.get("video_id"):
                cache[name] = {k: marker.get(k) for k in ("video_id", "title", "content_id", "date", "slot")}
                added += 1
    print(f"SITE_MARKERS: {len(cache)} vídeos ({added} novos)")
    return cache


def pages_from(cache: dict, topics: dict) -> list[dict]:
    """Uma página por tema: vídeo horizontal se houver, senão o Short mais recente."""
    by_topic: dict[str, dict] = {}
    for name, marker in cache.items():
        match = MARKER.match(name)
        if not match:
            continue
        day, _slot, kind, content_id = match.groups()
        topic = topics.get(marker.get("content_id") or content_id)
        if content_id.startswith("indique-"):
            topic = dict(id="indique-e-ganhe", subject="Como funciona o Indique e Ganhe da Agência MKT",
                         tip="Gere seu link pessoal e compartilhe com quem tem interesse. A pessoa indicada deve comprar o pacote de 1.000 seguidores pelo link e ter o pagamento aprovado. Escolha no painel 100 seguidores brasileiros ou 1.000 visualizações em cada post novo por 30 dias. O perfil de destino precisa ser público. Compras para o próprio e-mail ou perfil não contam.")
        if not topic or not marker.get("video_id"):
            continue
        page = by_topic.setdefault(topic["id"], {"topic": topic, "videos": [], "first": day, "last": day})
        page["videos"].append({"id": marker["video_id"], "kind": kind, "date": day,
                               "title": marker.get("title") or topic.get("subject", "")})
        page["first"], page["last"] = min(page["first"], day), max(page["last"], day)
    pages = []
    for page in by_topic.values():
        page["videos"].sort(key=lambda v: (v["kind"] != "topic", v["date"]), reverse=False)
        longs = [v for v in page["videos"] if v["kind"] == "topic"]
        page["main"] = (sorted(longs, key=lambda v: v["date"])[-1] if longs
                        else sorted(page["videos"], key=lambda v: v["date"])[-1])
        page["slug"] = re.sub(r"[^a-z0-9-]+", "-", re.sub(r"^real-", "", page["topic"]["id"].lower())).strip("-")
        pages.append(page)
    return sorted(pages, key=lambda p: (p["last"], p["slug"]), reverse=True)


# ----------------------------------------------------------------------------- html

def e(text) -> str:
    return html.escape(str(text or ""), quote=True)


def steps_of(tip: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", str(tip or "").strip()) if p.strip()]
    return parts or [str(tip or "").strip()]


def sentence(text: str) -> str:
    text = " ".join(str(text or "").split())
    return (text[:1].upper() + text[1:]) if text else ""


CSS = """
:root{--bg:#fff;--fg:#1d1a29;--muted:#5d5870;--card:#f6f4fb;--accent:#e8193c;--accent2:#ffdd00;--line:#e7e3f0}
@media (prefers-color-scheme:dark){:root{--bg:#121019;--fg:#f2f0f7;--muted:#b3adc4;--card:#1d1a29;--line:#2d293b}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:17px/1.6 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
a{color:inherit}.wrap{max-width:860px;margin:0 auto;padding:0 16px}
header{border-bottom:1px solid var(--line)}header .wrap{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 16px}
.logo{font-weight:800;text-decoration:none}.logo span{color:var(--accent)}
.btn{display:inline-block;background:var(--accent);color:#fff;text-decoration:none;font-weight:700;padding:12px 18px;border-radius:999px}
.btn.small{padding:8px 14px;font-size:15px;white-space:nowrap}.hero{padding:36px 0 16px}.hero h1{font-size:clamp(26px,5vw,38px);line-height:1.2;margin:0 0 12px}
.muted{color:var(--muted)}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:14px;padding:12px 0 32px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;overflow:hidden;text-decoration:none;display:flex;flex-direction:column}
.card img{width:100%;aspect-ratio:16/9;object-fit:cover;display:block}.card b{display:block;padding:10px 12px 14px;line-height:1.35}
.video{position:relative;aspect-ratio:16/9;background:#000;border-radius:14px;overflow:hidden;margin:16px 0}
.video.vertical{aspect-ratio:9/16;max-width:360px;margin-inline:auto}
.video img,.video iframe{position:absolute;inset:0;width:100%;height:100%;border:0;object-fit:cover}
.video button{position:absolute;inset:0;margin:auto;width:76px;height:54px;border:0;border-radius:14px;background:var(--accent);color:#fff;font-size:26px;cursor:pointer}
.cta{background:var(--accent2);color:#1d1a29;border-radius:16px;padding:18px;margin:24px 0}.cta h2{margin:0 0 6px;font-size:22px}
.cta .btn{margin-top:8px}.small-print{font-size:13px;color:var(--muted)}ol li{margin:6px 0}
input[type=search]{width:100%;padding:12px 14px;border-radius:12px;border:1px solid var(--line);background:var(--card);color:var(--fg);font-size:16px}
footer{border-top:1px solid var(--line);padding:20px 0 40px;margin-top:24px}
"""

LITE_JS = """
document.querySelectorAll('.video[data-id]').forEach(function(box){box.querySelector('button').onclick=function(){
var f=document.createElement('iframe');f.src='https://www.youtube-nocookie.com/embed/'+box.dataset.id+'?autoplay=1&rel=0';
f.allow='autoplay; encrypted-media; picture-in-picture';f.allowFullscreen=true;f.title=box.dataset.title;box.innerHTML='';box.appendChild(f);};});
"""


def verification_meta() -> str:
    code = os.getenv("GOOGLE_SITE_VERIFICATION", "").strip()
    return f'\n<meta name="google-site-verification" content="{e(code)}">' if code else ""


def layout(title: str, description: str, canonical: str, body: str, extra_head: str = "") -> str:
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(description[:160])}">
<meta name="robots" content="max-image-preview:large,max-video-preview:-1,max-snippet:-1">
<link rel="canonical" href="{e(canonical)}">{verification_meta()}
<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(description[:200])}">
<meta property="og:url" content="{e(canonical)}"><meta property="og:type" content="website"><meta property="og:locale" content="pt_BR">
{extra_head}<style>{CSS}</style></head><body>
<header><div class="wrap"><a class="logo" href="{SITE_URL}/">Dicas de Instagram · <span>{BRAND}</span></a>
<a class="btn small" href="{e(shop_link('topo'))}" rel="noopener">Ver pacotes</a></div></header>
<main class="wrap">{body}</main>
<footer><div class="wrap small-print">
<p>Dicas gratuitas da {BRAND}. Vídeos novos todo dia no <a href="{CHANNEL_URL}?sub_confirmation=1" rel="noopener">canal do YouTube</a>.</p>
<p>{e(DISCLAIMER)} Instagram é marca da Meta; este site não tem vínculo com a Meta.</p></div></footer>
<script>{LITE_JS}</script></body></html>
"""


def video_box(video: dict, title: str) -> str:
    vertical = " vertical" if video["kind"] == "short" else ""
    return (f'<div class="video{vertical}"><iframe src="https://www.youtube-nocookie.com/embed/{e(video["id"])}" '
            f'title="{e(title)}" allowfullscreen allow="encrypted-media; picture-in-picture"></iframe></div>')


def topic_page(page: dict, related: list[dict]) -> str:
    t, main = page["topic"], page["main"]
    subject = " ".join(str(t.get("subject", "")).split()).rstrip(" .")
    url = f"{SITE_URL}/dicas/{page['slug']}/"
    problem, cause = sentence(t.get("problem")), sentence(t.get("cause"))
    steps = steps_of(t.get("tip"))
    description = f"{subject}. {steps[0] if steps and steps[0] else problem} Veja o passo a passo em vídeo."
    video_ld = {
        "@context": "https://schema.org", "@type": "VideoObject", "name": main["title"][:100] or subject,
        "description": description[:300], "thumbnailUrl": [f"https://i.ytimg.com/vi/{main['id']}/hqdefault.jpg"],
        "uploadDate": f"{main['date']}T12:00:00-03:00", "embedUrl": f"https://www.youtube.com/embed/{main['id']}",
        "url": url, "inLanguage": "pt-BR",
    }
    steps_html = "".join(f"<li>{e(s)}</li>" for s in steps)
    others = "".join(
        f'<a class="card" href="{SITE_URL}/dicas/{r["slug"]}/"><img src="https://i.ytimg.com/vi/{r["main"]["id"]}/mqdefault.jpg" '
        f'alt="" loading="lazy"><b>{e(r["topic"].get("subject"))}</b></a>' for r in related)
    shorts = [v for v in page["videos"] if v["kind"] == "short" and v["id"] != main["id"]]
    short_link = (f'<p class="muted">Versão rápida: <a href="https://www.youtube.com/shorts/{e(shorts[-1]["id"])}" '
                  f'rel="noopener">assista ao Short</a>.</p>') if shorts else ""
    body = f"""<article class="hero"><h1>{e(subject)}</h1>
<p class="muted">Passo a passo em vídeo e por escrito · atualizado em {e(page['last'])}</p>
{video_box(main, subject)}{short_link}
{f'<h2>O problema</h2><p>Sabe quando {e(t.get("problem"))}</p>' if problem else ''}
{f'<h2>Por que acontece</h2><p>{e(cause)}</p>' if cause else ''}
<h2>Como resolver</h2><ol>{steps_html}</ol>
<div class="cta"><h2>Quer um impulso pro seu perfil?</h2>
<p>A {BRAND} tem pacotes de seguidores, curtidas e visualizações para Instagram.</p>
<a class="btn" href="{e(shop_link(page['slug']))}" rel="noopener">Conhecer os pacotes</a>
<p class="small-print">{e(DISCLAIMER)}</p></div>
<h2>Outras dicas</h2><div class="grid">{others}</div></article>"""
    if t.get("id") == "indique-e-ganhe":
        body = body.replace("Como resolver", "Como participar").replace("Versão rápida", "Outra explicação")
        body = body.replace("Quer um impulso pro seu perfil?", "Uma recompensa por compra válida")
        body = body.replace("Conhecer os pacotes", "Gerar meu link de indicação")
        body = body.replace(f"{SHOP_URL}?ig=Site", f"{SHOP_URL}indique?ig=Site")
    head = f'<script type="application/ld+json">{json.dumps(video_ld, ensure_ascii=False)}</script>\n'
    head += f'<meta property="og:image" content="https://i.ytimg.com/vi/{e(main["id"])}/hqdefault.jpg">'
    return layout(f"{subject} (passo a passo)", description, url, body, head)


def index_page(pages: list[dict]) -> str:
    cards = "".join(
        f'<a class="card" href="{SITE_URL}/dicas/{p["slug"]}/" data-q="{e(p["topic"].get("subject", "").lower())}">'
        f'<img src="https://i.ytimg.com/vi/{p["main"]["id"]}/mqdefault.jpg" alt="" loading="lazy">'
        f'<b>{e(p["topic"].get("subject"))}</b></a>' for p in pages)
    body = f"""<section class="hero"><h1>Dicas de Instagram que resolvem problemas reais</h1>
<p class="muted">Reels sem visualização, conta bloqueada, Stories, Direct, bio, Muse e mais: {len(pages)} soluções em vídeo e por escrito.</p>
<p><a class="btn" href="{e(shop_link('home'))}" rel="noopener">Pacotes de seguidores, curtidas e visualizações</a></p>
<p class="small-print">{e(DISCLAIMER)}</p>
<input type="search" placeholder="Procure seu problema (ex.: reels, stories, conta)" oninput="var q=this.value.toLowerCase();document.querySelectorAll('.card').forEach(function(c){{c.style.display=c.dataset.q.indexOf(q)<0?'none':''}})" aria-label="Procurar dica">
</section><div class="grid">{cards}</div>"""
    return layout("Dicas de Instagram: soluções em vídeo | Agência MKT",
                  "Soluções passo a passo para problemas reais do Instagram: Reels, Stories, Direct, conta, bio e crescimento.",
                  f"{SITE_URL}/", body)


def video_xml(vid, title, description):
    from html import escape
    return ("<video:video><video:thumbnail_loc>https://i.ytimg.com/vi/" + escape(vid) +
            "/hqdefault.jpg</video:thumbnail_loc><video:title>" + escape(title[:100]) +
            "</video:title><video:description>" + escape(description[:2048]) +
            "</video:description><video:player_loc>https://www.youtube.com/embed/" +
            escape(vid) + "</video:player_loc></video:video>")


def build(out: Path, cache: dict, topics: dict) -> int:
    pages = pages_from(cache, topics)
    out.mkdir(parents=True, exist_ok=True)
    (out / ".nojekyll").write_text("", encoding="utf-8")
    cname = os.getenv("SITE_CNAME", "").strip()
    if cname:  # domínio próprio (ex.: dicas.agenciamkt.top) — o GitHub Pages lê este arquivo
        (out / "CNAME").write_text(cname + "\n", encoding="utf-8")
    (out / "index.html").write_text(index_page(pages), encoding="utf-8")
    media = {}
    for i, page in enumerate(pages):
        v, t = page["main"], page["topic"]
        media[f"{SITE_URL}/dicas/{page['slug']}/"] = video_xml(v["id"], v["title"] or t["subject"], t["subject"] + ". " + str(t.get("tip") or t.get("problem") or ""))
        related = [p for p in pages if p is not page][:]
        related = (related[i:] + related[:i])[:6]
        folder = out / "dicas" / page["slug"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "index.html").write_text(topic_page(page, related), encoding="utf-8")
    urls = [(f"{SITE_URL}/", max([p["last"] for p in pages], default=datetime.now(timezone.utc).date().isoformat()))]
    urls += [(f"{SITE_URL}/dicas/{p['slug']}/", p["last"]) for p in pages]
    (out / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:video="http://www.google.com/schemas/sitemap-video/1.1">\n'
        + "".join(f"<url><loc>{e(u)}</loc><lastmod>{d}</lastmod>{media.get(u, '')}</url>\n" for u, d in urls) + "</urlset>\n",
        encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n", encoding="utf-8")
    (out / "404.html").write_text(layout("Página não encontrada", "Página não encontrada.", f"{SITE_URL}/",
                                         f'<section class="hero"><h1>Página não encontrada</h1><p><a href="{SITE_URL}/">Ver todas as dicas</a></p></section>'),
                                  encoding="utf-8")
    print(f"SITE_BUILT: {len(pages)} páginas de dicas em {out}")
    return len(pages)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("_site"))
    parser.add_argument("--cache", type=Path, default=Path("videos.json"))
    parser.add_argument("--offline", action="store_true", help="usa só o cache, sem ler o GitHub")
    args = parser.parse_args(argv)
    try:
        cache = json.loads(args.cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    if not args.offline:
        cache = fetch_markers(cache)
        args.cache.write_text(json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return 0 if build(args.out, cache, load_topics()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
