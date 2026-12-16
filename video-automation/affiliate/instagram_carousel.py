"""Carrossel de fotos no Instagram (post do feed) com SEO, a partir dos temas reais.

Cada post = um problema real buscado no YouTube (frase de busca = 1ª linha da legenda):
capa com a busca -> "sabe quando..." + causa -> um passo por foto -> chamada final
"Quer aumentar seus seguidores ou curtidas? Conheça nossos serviços no link da bio".
Arte própria (gradiente + texto, fonte OFL), 1080×1350 (4:5, o maior espaço no feed).

Publicação: as imagens vão para o branch ``instagram-media`` (repositório público ->
URL raw que o Instagram baixa), cada foto vira um item do carrossel com texto
alternativo (SEO/acessibilidade) e o carrossel é publicado com a legenda de SEO.
Marcador ``<data>-slot-4X-carousel-<tema>.json`` no arquivo do canal: nunca repete o
horário nem o tema (o tema só volta depois que todos os temas reais tiverem saído).

Uso: python instagram_carousel.py --date 2026-12-13 --slot 41 [--dry-run]
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import random
import re
import sys
import time
import unicodedata
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))

from instagram_seo import keyword_line, no_selling, seo_caption  # noqa: E402

W, H = 1080, 1350
FONT = Path(__file__).resolve().parent / "fonts" / "Poppins-Bold.ttf"
# Cores da marca (logo da Agência MKT): laranja #FD3F02, branco e preto.
BRAND = (253, 63, 2)
YELLOW, WHITE, DARK = (255, 255, 255), (255, 255, 255), (12, 10, 10)
GREEN, PINK = DARK, DARK
LOGO = Path(__file__).resolve().parent / "brand" / "logo-agencia-mkt.png"
PALETTES = [((253, 63, 2), (196, 36, 0)), ((255, 96, 28), (214, 44, 0)),
            ((236, 52, 0), (122, 24, 0)), ((253, 63, 2), (48, 20, 12))]
SLOTS = (41, 42)
SLOT_TIMES = {41: (12, 17), 42: (19, 43)}  # horário de Brasília de cada carrossel
MEDIA_BRANCH = os.getenv("INSTAGRAM_MEDIA_BRANCH", "instagram-media")
LEARNINGS = Path(__file__).resolve().parents[1] / "seo" / "learnings-instagram.json"


# ----------------------------------------------------------------------------- tema
def _words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z]{3,}", plain)


def tip_steps(topic: dict, limit: int = 4) -> list[str]:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", str(topic.get("tip", ""))) if s.strip()]
    return sentences[:limit]


def pick_topic(topics: list[dict], history: dict[str, list[str]], date: str, slot: int,
               boost: dict[str, float] | None = None) -> dict:
    """Tema real que ainda não virou carrossel, puxado para os termos que mais trazem views.

    Quando todos já saíram, volta o que saiu há mais tempo.
    """
    boost = boost or {}
    fresh = [t for t in topics if t["id"] not in history]
    if not fresh:
        return min(topics, key=lambda t: (max(history.get(t["id"], [""])), t["id"]))
    rng = random.Random(f"carousel-{date}-{slot}")

    def score(topic: dict) -> float:
        return sum(boost.get(w, 0.0) for w in set(_words(topic.get("search_keyword", "")))) + rng.random() * 0.8

    return max(fresh, key=score)


# ----------------------------------------------------------------------------- arte
def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), size=size)


def _wrap(draw, text: str, fnt, width: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        cand = (line + " " + word).strip()
        if draw.textbbox((0, 0), cand, font=fnt)[2] <= width or not line:
            line = cand
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def _text(draw, text: str, y: int, size: int, color, max_lines: int = 5, width: int = W - 160,
          stroke: int = 6, align: str = "center", x0: int = 80) -> int:
    """Escreve o texto (reduzindo a fonte até caber) e devolve o y final."""
    while True:
        fnt = _font(size)
        lines = _wrap(draw, text, fnt, width)
        if len(lines) <= max_lines or size <= 34:
            break
        size -= 4
    for line in lines:
        w = draw.textbbox((0, 0), line, font=fnt)[2]
        x = (W - w) / 2 if align == "center" else x0
        draw.text((x, y), line, font=fnt, fill=color, stroke_width=stroke, stroke_fill=DARK)
        y += int(size * 1.2)
    return y


def _base(palette, page: int, total: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    top, bottom = palette
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        k = y / (H - 1)
        d.line([(0, y), (W, y)], fill=tuple(int(top[i] + (bottom[i] - top[i]) * k) for i in range(3)))
    # Formas próprias (sem foto de banco nem logo de terceiros).
    d.ellipse((W - 330, -170, W + 170, 330), outline=(255, 255, 255), width=10)
    d.ellipse((-160, H - 300, 220, H + 80), outline=YELLOW, width=10)
    if LOGO.is_file():
        img.paste(Image.open(LOGO).convert("RGBA").resize((96, 96), Image.LANCZOS), (70, 34),
                  Image.open(LOGO).convert("RGBA").resize((96, 96), Image.LANCZOS))
        d.text((182, 60), "AGÊNCIA MKT INSTAGRAM", font=_font(30), fill=WHITE)
    else:
        d.text((80, 60), "AGÊNCIA MKT INSTAGRAM", font=_font(30), fill=WHITE)
    tag = f"{page}/{total}"
    tw = d.textbbox((0, 0), tag, font=_font(32))[2]
    d.rounded_rectangle((W - tw - 130, 50, W - 70, 106), radius=28, fill=DARK)
    d.text((W - tw - 100, 56), tag, font=_font(32), fill=WHITE)
    return img, d


def render_slides(topic: dict, out_dir: Path) -> tuple[list[Path], list[str]]:
    """Fotos do carrossel e o texto alternativo de cada uma."""
    out_dir.mkdir(parents=True, exist_ok=True)
    palette = PALETTES[int(hashlib.md5(topic["id"].encode()).hexdigest(), 16) % len(PALETTES)]
    steps = tip_steps(topic)
    keyword = keyword_line(topic.get("search_keyword") or topic["subject"])
    total = 3 + len(steps)
    slides: list[tuple[Image.Image, str]] = []

    img, d = _base(palette, 1, total)  # capa: a frase de busca
    d.rounded_rectangle((80, 200, 80 + 22 + d.textbbox((0, 0), topic.get("thumbnail_hook", "DICA"), font=_font(40))[2] + 22, 270),
                        radius=20, fill=YELLOW)
    d.text((102, 208), topic.get("thumbnail_hook", "DICA"), font=_font(40), fill=DARK)
    y = _text(d, keyword.upper(), 330, 92, WHITE, max_lines=5, align="left")
    _text(d, f"Resolva em {len(steps)} passos", y + 40, 52, YELLOW, max_lines=1, align="left")
    d.rounded_rectangle((W // 2 - 300, H - 230, W // 2 + 300, H - 130), radius=50, fill=PINK)
    _text(d, "ARRASTA PRO LADO >>", H - 215, 46, WHITE, max_lines=1, stroke=0)
    slides.append((img, f"{keyword}: passo a passo em {len(steps)} passos."))

    img, d = _base(palette, 2, total)  # problema + causa
    y = _text(d, "SABE QUANDO...", 210, 70, YELLOW, max_lines=1, align="left")
    y = _text(d, str(topic.get("problem", "")).capitalize(), y + 30, 58, WHITE, max_lines=6, align="left")
    d.line([(80, y + 40), (W - 80, y + 40)], fill=YELLOW, width=6)
    y = _text(d, "POR QUE ACONTECE", y + 80, 54, YELLOW, max_lines=1, align="left")
    _text(d, str(topic.get("cause", "")), y + 20, 48, WHITE, max_lines=7, align="left", stroke=4)
    slides.append((img, f"Sabe quando {topic.get('problem', '')} {topic.get('cause', '')}"))

    for n, step in enumerate(steps, 1):  # um passo por foto
        img, d = _base(palette, 2 + n, total)
        r = 110
        d.ellipse((W // 2 - r, 230 - r + 60, W // 2 + r, 230 + r + 60), fill=YELLOW, outline=WHITE, width=8)
        num = str(n)
        bb = d.textbbox((0, 0), num, font=_font(130))
        d.text((W // 2 - (bb[2] - bb[0]) / 2 - bb[0], 290 - (bb[3] - bb[1]) / 2 - bb[1]), num, font=_font(130), fill=DARK)
        _text(d, f"PASSO {n}", 470, 56, YELLOW, max_lines=1)
        _text(d, step.rstrip("."), 580, 74, WHITE, max_lines=6)
        for k in range(1, len(steps) + 1):  # progresso
            x = W // 2 - len(steps) * 55 + (k - 1) * 110 + 15
            if k <= n:
                d.ellipse((x, H - 200, x + 80, H - 120), fill=GREEN)
                d.line([(x + 18, H - 160), (x + 36, H - 140), (x + 64, H - 182)], fill=WHITE, width=10)
            else:
                d.ellipse((x, H - 200, x + 80, H - 120), outline=WHITE, width=6)
        slides.append((img, f"Passo {n}: {step}"))

    img, d = _base(palette, total, total)  # chamada final (sem falar em comprar)
    y = _text(d, "QUER AUMENTAR SEUS SEGUIDORES OU CURTIDAS?", 190, 78, YELLOW, max_lines=3)
    for k, label in enumerate(("SEGUIDORES", "CURTIDAS", "VISUALIZAÇÕES")):
        y0 = y + 40 + k * 130
        d.rounded_rectangle((W // 2 - 300, y0, W // 2 + 300, y0 + 105), radius=52, fill=WHITE, outline=DARK, width=6)
        d.text((W // 2 - 260, y0 + 14), "+", font=_font(60), fill=BRAND)
        lw = d.textbbox((0, 0), label, font=_font(48))[2]
        d.text(((W - lw) / 2 + 20, y0 + 22), label, font=_font(48), fill=DARK)
    y = _text(d, "CONHEÇA NOSSOS SERVIÇOS", y + 450, 62, WHITE, max_lines=2)
    y = _text(d, "LINK NA BIO", y + 10, 80, YELLOW, max_lines=1)
    _text(d, "Salve este post e siga o perfil", y + 30, 40, WHITE, max_lines=1, stroke=3)
    _text(d, "*Os serviços não garantem resultados", H - 90, 32, WHITE, max_lines=1, stroke=2)
    slides.append((img, "Quer aumentar seus seguidores ou curtidas? Conheça nossos serviços no link da bio."))

    paths, alts = [], []
    for i, (image, alt) in enumerate(slides, 1):
        path = out_dir / f"{topic['id']}-{i:02d}.jpg"
        image.save(path, "JPEG", quality=92, optimize=True)
        paths.append(path)
        alts.append(no_selling(" ".join(alt.split()))[:1000])
    return paths, alts


def related_searches(topic: dict) -> list[str]:
    """Variações reais da busca (autocomplete do YouTube, pt-BR) para "Também pesquisado"."""
    try:
        from youtube_agent_research import _autocomplete
        found = _autocomplete(topic.get("search_keyword") or topic["subject"])
    except Exception as error:  # pesquisa é bônus: sem rede, segue sem ela
        print(f"INSTAGRAM_CAROUSEL_AUTOCOMPLETE_SKIPPED: {error}")
        found = []
    return [s for s in found if "instagram" in s.lower() or "reels" in s.lower() or "story" in s.lower()][:4]


def carousel_caption(topic: dict, related: list[str] | None = None) -> str:
    related = [topic.get("keyword", "")] + list(related or [])
    return seo_caption(topic.get("search_keyword") or topic["subject"], "",
                       tip_steps(topic), related, problem=f"Sabe quando {topic.get('problem', '')}",
                       lead="📌 Passo a passo (arrasta pro lado):")


# ----------------------------------------------------------------------------- hospedagem
def host_images(paths: list[Path], folder: str) -> list[str]:
    """Envia as fotos ao branch público ``instagram-media`` e devolve as URLs raw."""
    from video_common import API, github_session
    repository, session = github_session()
    ref = session.get(f"{API}/repos/{repository}/git/ref/heads/{MEDIA_BRANCH}", timeout=30)
    if ref.status_code == 404:  # branch órfão só com as fotos
        blob = session.post(f"{API}/repos/{repository}/git/blobs", json={
            "content": "Fotos dos carrosséis do Instagram (geradas automaticamente).\n", "encoding": "utf-8"}, timeout=30)
        blob.raise_for_status()
        tree = session.post(f"{API}/repos/{repository}/git/trees", json={"tree": [
            {"path": "README.md", "mode": "100644", "type": "blob", "sha": blob.json()["sha"]}]}, timeout=30)
        tree.raise_for_status()
        commit = session.post(f"{API}/repos/{repository}/git/commits", json={
            "message": "Fotos do Instagram", "tree": tree.json()["sha"], "parents": []}, timeout=30)
        commit.raise_for_status()
        session.post(f"{API}/repos/{repository}/git/refs", json={
            "ref": f"refs/heads/{MEDIA_BRANCH}", "sha": commit.json()["sha"]}, timeout=30).raise_for_status()
    else:
        ref.raise_for_status()
    urls = []
    for path in paths:
        target = f"{folder}/{path.name}"
        existing = session.get(f"{API}/repos/{repository}/contents/{target}", params={"ref": MEDIA_BRANCH}, timeout=30)
        body = {"message": f"Instagram: {target}", "branch": MEDIA_BRANCH,
                "content": base64.b64encode(path.read_bytes()).decode()}
        if existing.status_code == 200:
            body["sha"] = existing.json()["sha"]
        put = None
        for attempt in range(4):
            put = session.put(f"{API}/repos/{repository}/contents/{target}", json=body, timeout=60)
            if put.status_code in (200, 201):
                break
            time.sleep(3 * (attempt + 1))
        put.raise_for_status()
        sha = put.json()["commit"]["sha"]
        urls.append(f"https://raw.githubusercontent.com/{repository}/{sha}/{target}")
    for url in urls:  # o Instagram precisa conseguir baixar a foto
        r = requests.head(url, timeout=30, allow_redirects=True)
        if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
            raise RuntimeError(f"Foto não ficou pública: {url} ({r.status_code} {r.headers.get('content-type')})")
    return urls


# ----------------------------------------------------------------------------- Instagram
def _wait(graph: str, cid: str, token: str, minutes: int = 5) -> None:
    deadline = time.time() + minutes * 60
    status = {}
    while time.time() < deadline:
        r = requests.get(f"{graph}/{cid}", params={"fields": "status_code,status", "access_token": token}, timeout=30)
        status = r.json() if r.status_code == 200 else {}
        if status.get("status_code") == "FINISHED":
            return
        if status.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram não processou a foto: {status}")
        time.sleep(5)
    raise RuntimeError(f"Carrossel não ficou pronto em {minutes} min: {status}")


def create_containers(urls: list[str], alts: list[str], ig: str, graph: str, token: str) -> list[str]:
    from upload_instagram import _post
    children = []
    for url, alt in zip(urls, alts):
        data = {"image_url": url, "is_carousel_item": "true", "alt_text": alt, "access_token": token}
        try:
            item = _post(f"{graph}/{ig}/media", data=data)
        except RuntimeError as error:  # versão da API sem alt_text: publica sem ele
            if "alt_text" not in str(error):
                raise
            data.pop("alt_text")
            item = _post(f"{graph}/{ig}/media", data=data)
        children.append(item["id"])
    for cid in children:
        _wait(graph, cid, token)
    return children


def publish_carousel(children: list[str], caption: str, ig: str, graph: str, token: str) -> str:
    from upload_instagram import _post
    parent = _post(f"{graph}/{ig}/media", data={
        "media_type": "CAROUSEL", "children": ",".join(children), "caption": caption, "access_token": token})
    _wait(graph, parent["id"], token)
    return _post(f"{graph}/{ig}/media_publish", data={"creation_id": parent["id"], "access_token": token})["id"]


def due_slot(hour: int, minute: int) -> int | None:
    """Carrossel cujo horário (Brasília) já chegou; o mais recente. Antes das 12:17, nenhum.

    O agendamento do GitHub atrasa ou adianta: o workflow roda a cada 30 min e o
    horário é decidido aqui (um carrossel atrasado sai assim que der; nunca antes da hora).
    """
    now = hour * 60 + minute
    passed = [slot for slot, (h, m) in SLOT_TIMES.items() if now >= h * 60 + m]
    return max(passed) if passed else None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default="")
    parser.add_argument("--slot", default="auto", help="41, 42 ou auto (o que já está na hora)")
    parser.add_argument("--dry-run", action="store_true",
                        help="gera as fotos, hospeda e cria os itens no Instagram, mas não publica")
    parser.add_argument("--out", default="instagram-carousel")
    args = parser.parse_args()
    from datetime import datetime
    from zoneinfo import ZoneInfo
    now = datetime.now(ZoneInfo("America/Sao_Paulo"))
    args.date = args.date or now.strftime("%Y-%m-%d")
    if args.slot == "auto":
        slot = due_slot(now.hour, now.minute)
        if slot is None:
            print(f"INSTAGRAM_CAROUSEL_NOT_DUE: {now:%H:%M} (primeiro carrossel às 12:17)")
            return 0
        args.slot = slot
    args.slot = int(args.slot)
    if args.slot not in SLOTS:
        raise SystemExit(f"slot inválido: {args.slot}")
    if os.getenv("INSTAGRAM_CAROUSEL", "true").lower() == "false":
        print("INSTAGRAM_CAROUSEL_SKIPPED: desligado (INSTAGRAM_CAROUSEL=false).")
        return 0
    from real_problem_topics import build_topics
    from upload_instagram import Skip, account_id, credentials
    from video_common import content_history, release_slot_published, upload_release_marker

    if not args.dry_run:
        already = release_slot_published("instagram", args.date, args.slot, "carousel")
        if already:
            print(f"INSTAGRAM_CAROUSEL_SKIP_SLOT_ALREADY_PUBLISHED: {already}")
            return 0
    boost = {}
    if LEARNINGS.is_file():
        boost = json.loads(LEARNINGS.read_text(encoding="utf-8")).get("boost_terms", {}) or {}
    topic = pick_topic(build_topics(), content_history("instagram", "carousel"), args.date, args.slot, boost)
    paths, alts = render_slides(topic, Path(args.out))
    from instagram_seo import caption_experiment
    caption = caption_experiment(carousel_caption(topic, related_searches(topic)), args.date, args.slot)
    (Path(args.out) / "caption.txt").write_text(caption, encoding="utf-8")
    print(f"INSTAGRAM_CAROUSEL_READY: {topic['id']} | {len(paths)} fotos | {caption.splitlines()[0]}")
    try:
        token, graph = credentials()
        ig = account_id(graph, token)
        folder = f"{'preview' if args.dry_run else args.date}/slot-{args.slot}"
        urls = host_images(paths, folder)
        print("INSTAGRAM_CAROUSEL_HOSTED: " + " ".join(urls))
        children = create_containers(urls, alts, ig, graph, token)
        if args.dry_run:
            print(f"INSTAGRAM_CAROUSEL_DRY_RUN_OK: {len(children)} fotos aceitas pelo Instagram (não publicado).")
            return 0
        media_id = publish_carousel(children, caption, ig, graph, token)
    except Skip as reason:
        print(f"INSTAGRAM_CAROUSEL_SKIPPED: {reason}")
        print(f"::notice title=Carrossel do Instagram não publicou::{str(reason)[:300]}")
        return 0
    r = requests.get(f"{graph}/{media_id}", params={"fields": "permalink", "access_token": token}, timeout=30)
    link = r.json().get("permalink", "") if r.status_code == 200 else ""
    print(f"INSTAGRAM_CAROUSEL_PUBLISHED: {link or media_id}")
    upload_release_marker("instagram", args.date, f"{args.date}-slot-{args.slot:02d}-carousel-{topic['id']}.json", {
        "channel": "instagram_profile", "format": "carousel", "ig_user_id": ig, "media_id": media_id,
        "date": args.date, "slot": args.slot, "content_id": topic["id"], "url": link, "images": urls,
        "uploaded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "github_run": os.getenv("GITHUB_RUN_ID", "")})
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"INSTAGRAM_CAROUSEL_ERROR: {error}", file=sys.stderr)
        print(f"::error title=Carrossel do Instagram não publicou::{str(error)[:300]}")
        raise SystemExit(1)
