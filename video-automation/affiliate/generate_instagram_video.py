#!/usr/bin/env python3
"""Generate original Instagram education videos for the agency channel."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import unicodedata
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import edge_tts
from PIL import Image, ImageDraw

from video_common import (
    W, H, gradient_background, get_font, draw_wrapped, wrap_text, build_srt,
    render_video, make_thumbnail, used_content_ids,
)

OUT = Path("video-automation/output/affiliate/instagram")
TOPICS = Path("video-automation/affiliate/instagram_topics.json")
VOICE = os.getenv("AFFILIATE_TTS_VOICE", "pt-BR-FranciscaNeural")
SCHEDULE = [(8, 30), (10, 0), (11, 30), (13, 0), (14, 30), (16, 0), (17, 30), (19, 0), (20, 30), (22, 0)]
ANGLES = ["checklist", "erros comuns", "passo a passo", "mito ou verdade", "plano de ação"]


def current_slot() -> int:
    now = datetime.now(ZoneInfo("America/Sao_Paulo"))
    return min(
        range(len(SCHEDULE)),
        key=lambda index: abs((now.hour * 60 + now.minute) - (SCHEDULE[index][0] * 60 + SCHEDULE[index][1])),
    ) + 1


def select_topic(run_date: str, slot: int, topics: list[dict]) -> tuple[dict, int, str]:
    used = used_content_ids("instagram", run_date, "topic")
    sequence = (date.fromisoformat(run_date).toordinal() - date(2026, 1, 1).toordinal()) * 10 + slot - 1
    total = len(topics) * len(ANGLES)
    for offset in range(total):
        position = (sequence + offset) % total
        topic = topics[position % len(topics)]
        angle = (position // len(topics)) % len(ANGLES)
        content_id = f"{topic['id']}-angle{angle + 1}"
        if content_id not in used:
            return topic, angle, content_id
    raise RuntimeError("Todos os temas e formatos disponíveis já foram publicados neste mês.")


def make_scene(topic: dict, angle: int, output: Path):
    palettes = [
        ((18, 34, 62), (20, 80, 102), (72, 218, 174)),
        ((48, 20, 38), (100, 35, 65), (255, 112, 145)),
        ((20, 30, 60), (42, 66, 126), (118, 174, 255)),
        ((43, 32, 18), (105, 68, 24), (255, 198, 82)),
        ((20, 38, 43), (36, 77, 78), (122, 225, 190)),
    ]
    top, bottom, accent = palettes[angle]
    image = gradient_background(top, bottom)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((68, 65, 710, 148), radius=24, fill=accent)
    draw.text((102, 86), "AGÊNCIA MKT • INSTAGRAM", font=get_font(31, True), fill=(16, 20, 34))
    draw.text((78, 215), ANGLES[angle].upper(), font=get_font(30, True), fill=(225, 235, 255))
    y = draw_wrapped(draw, topic["search_keyword"], 76, 285, get_font(72, True), (255, 255, 255), 1640, 18, 3)

    panel_top = min(y + 28, 700)
    panel_bottom = min(panel_top + 250, 790)
    draw.rounded_rectangle((70, panel_top, 1845, panel_bottom), radius=34, fill=(9, 13, 32), outline=accent, width=4)
    draw_wrapped(draw, topic["tip"], 120, panel_top + 48, get_font(43, True), (245, 247, 255), 1660, 16, 5)

    labels = [
        ["CONFIRA A IDEIA", "ADAPTE AO PÚBLICO", "REVISE ANTES DE POSTAR"],
        ["EVITE COPIAR", "NÃO EXAGERE", "MEÇA O RESULTADO"],
        ["1 • OBSERVE", "2 • APLIQUE", "3 • COMPARE"],
        ["MITO: FÓRMULA MÁGICA", "REALIDADE: CONTEXTO", "TESTE COM DADOS"],
        ["DIA 1 • PLANEJE", "DIA 2 • PUBLIQUE", "DIA 3 • AJUSTE"],
    ][angle]
    card_y = 835
    card_width = 535
    for index, label in enumerate(labels):
        x = 78 + index * 590
        draw.rounded_rectangle((x, card_y, x + card_width, card_y + 100), radius=22, fill=accent)
        label_font = get_font(24, True)
        lines = wrap_text(draw, label, label_font, card_width - 42)
        text_y = card_y + (100 - len(lines) * 30) // 2
        for line in lines[:2]:
            draw.text((x + 22, text_y), line, font=label_font, fill=(14, 18, 30))
            text_y += 30
    draw.text((1450, 1000), "DICAS PRÁTICAS", font=get_font(27, True), fill=(220, 230, 255))
    image.save(output, "JPEG", quality=94, optimize=True)



def make_instagram_thumbnail(topic: dict, angle: int, output: Path):
    """Create a topic-specific 1280x720 thumbnail, independent from the video scene."""
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (1280, 720), (13, 18, 34))
    pixels = image.load()
    top, bottom = (18, 25, 47), (61, 24, 42)
    for y in range(720):
        t = y / 719
        color = tuple(round(top[i] * (1 - t) + bottom[i] * t) for i in range(3))
        for x in range(1280):
            pixels[x, y] = color
    draw = ImageDraw.Draw(image)
    # Strong orange shape creates contrast without relying on tiny text.
    draw.polygon([(0, 0), (830, 0), (650, 720), (0, 720)], fill=(24, 31, 53))
    draw.rounded_rectangle((48, 38, 390, 96), radius=16, fill=(255, 132, 35))
    draw.text((70, 50), "AGÊNCIA MKT  •  INSTAGRAM", font=get_font(24, True), fill=(20, 24, 36))
    draw.rounded_rectangle((48, 135, 480, 184), radius=14, fill=(255, 255, 255))
    draw.text((68, 145), "SOLUÇÃO PRÁTICA", font=get_font(23, True), fill=(25, 32, 48))

    hook = topic.get("thumbnail_hook") or topic.get("subject") or f"COMO MELHORAR {topic['keyword']}"
    hook = str(hook).upper()
    font = get_font(68, True)
    lines = wrap_text(draw, hook, font, 660)
    while len(lines) > 3 and font.size > 42:
        font = get_font(font.size - 4, True)
        lines = wrap_text(draw, hook, font, 660)
    y = 230
    for line in lines[:3]:
        draw.text((54, y), line, font=font, fill=(255, 255, 255),
                  stroke_width=3, stroke_fill=(5, 8, 18))
        y += font.size + 12
    draw.rounded_rectangle((50, 610, 630, 674), radius=18, fill=(255, 132, 35))
    draw.text((76, 625), "VEJA COMO RESOLVER", font=get_font(27, True), fill=(20, 24, 36))

    # Original smartphone/profile illustration; no stock-photo or watermark dependency.
    draw.rounded_rectangle((850, 72, 1218, 660), radius=54, fill=(4, 7, 15), outline=(255, 145, 60), width=8)
    draw.rounded_rectangle((875, 112, 1193, 620), radius=30, fill=(246, 247, 250))
    draw.rounded_rectangle((975, 88, 1090, 103), radius=8, fill=(80, 85, 98))
    draw.text((900, 130), "instagram", font=get_font(28, True), fill=(28, 31, 42))
    draw.ellipse((900, 184, 1000, 284), fill=(255, 145, 60))
    draw.ellipse((924, 204, 976, 256), fill=(255, 230, 210))
    draw.rounded_rectangle((1018, 190, 1165, 210), radius=8, fill=(50, 55, 70))
    draw.rounded_rectangle((1018, 224, 1140, 240), radius=7, fill=(145, 150, 160))
    draw.rounded_rectangle((1018, 251, 1165, 267), radius=7, fill=(145, 150, 160))
    draw.rounded_rectangle((900, 305, 1168, 355), radius=13, fill=(255, 132, 35))
    draw.text((924, 316), "PERFIL EM FOCO", font=get_font(22, True), fill=(20, 24, 36))
    tile_colors = [(255, 180, 105), (80, 110, 160), (40, 55, 80), (255, 205, 150), (120, 135, 160), (225, 115, 75)]
    for i, color in enumerate(tile_colors):
        row, col = divmod(i, 3)
        x, yy = 900 + col * 92, 378 + row * 100
        draw.rounded_rectangle((x, yy, x + 82, yy + 88), radius=10, fill=color)
    image.save(output, "JPEG", quality=95, optimize=True)


async def make_audio(text: str, path: Path):
    await edge_tts.Communicate(text, VOICE, rate="+2%").save(str(path))


def get_offer_for_topic(topic: dict) -> tuple[str, str, str]:
    """Choose the matching agency landing page from the video's actual subject."""
    explicit = str(topic.get("offer_category", "")).strip().lower()
    subject_text = " ".join(str(topic.get(key, "")) for key in (
        "id", "keyword", "subject", "search_keyword", "thumbnail_hook", "problem"
    )).lower()
    normalized = unicodedata.normalize("NFKD", subject_text).encode("ascii", "ignore").decode("ascii")
    normalized = re.sub(r"[^a-z0-9 ]+", " ", normalized)
    if explicit in {"views", "visualizacoes", "visualizações"} or re.search(
        r"\b(visualizacoes|views|reproducoes)\b",
        normalized,
    ):
        return (
            "views",
            "👉 CONHEÇA OS PACOTES DE VISUALIZAÇÕES: https://www.agenciamkt.top/visualizacoes-automaticas?ig=Youtube",
            "Se o seu objetivo é ampliar as visualizações, conheça os pacotes e detalhes no link da descrição."
        )
    if explicit in {"engagement", "engajamento", "curtidas"} or re.search(
        r"\b(curtidas|likes|engajamento|engagement|interacoes)\b",
        normalized,
    ):
        return (
            "engagement",
            "👉 CONHEÇA OS PACOTES DE CURTIDAS E ENGAJAMENTO: https://www.agenciamkt.top/curtidas?ig=Youtube",
            "Se você quer conhecer opções de curtidas e engajamento, confira os pacotes no link da descrição."
        )
    return (
        "followers",
        "👉 CONHEÇA OS PACOTES DE SEGUIDORES INSTAGRAM: https://www.agenciamkt.top/?ig=Youtube",
        "Se você está pensando em comprar seguidores no Instagram, confira os pacotes e detalhes no link da descrição."
    )


def validate_topic(topic: dict) -> None:
    required = ("id", "keyword", "subject", "search_keyword", "problem", "thumbnail_hook", "tip")
    missing = [field for field in required if not str(topic.get(field, "")).strip()]
    if missing:
        raise ValueError(f"Tema Instagram incompleto ({topic.get('id', 'sem-id')}): {', '.join(missing)}")
    if len(str(topic["tip"]).strip()) < 12:
        raise ValueError(f"Dica muito curta para o tema Instagram: {topic['id']}")


def build_copy(topic: dict, angle: int, title_variant: int | None = None):
    validate_topic(topic)
    keyword = topic["keyword"]
    tip = topic["tip"].strip()
    subject = topic["subject"].strip()
    search_keyword = topic["search_keyword"].strip()
    problem = topic["problem"].strip()
    if angle == 0:
        opening = f"Você está com este problema: {problem}. Vamos a uma ação simples: "
        middle = "Aplique esta etapa hoje e observe a diferença nos Insights do seu perfil."
    elif angle == 1:
        opening = f"Se você está tentando resolver isto: {problem}, evite complicar. "
        middle = "Faça um teste simples, mantenha o que funcionar e ajuste com base nas respostas do seu público."
    elif angle == 2:
        opening = f"Como resolver: {problem}. Primeiro, identifique o ponto que está atrapalhando. "
        middle = "Depois, aplique esta dica em uma publicação e compare os resultados."
    elif angle == 3:
        opening = f"Está passando por isso? {problem.capitalize()}. Veja uma forma prática de melhorar. "
        middle = "O importante é testar com consistência e avaliar os sinais reais do seu público."
    else:
        opening = f"Uma solução simples para quem enfrenta isto: {problem}. "
        middle = "Anote o que mudou, compare a resposta do público e mantenha o que fizer sentido para seu objetivo."
    offer_category, offer_line, offer_cta = get_offer_for_topic(topic)
    narration = (
        f"Neste vídeo, vamos falar sobre {search_keyword}. " + opening + tip + " " + middle
        + " Os pacotes de serviços são uma opção para ampliar a presença e a visibilidade do perfil, mas não garantem engajamento, vendas ou resultados. "
        + offer_cta + " "
        + "Se esta dica foi útil, curta o vídeo e inscreva-se no canal para receber mais conteúdos."
    )
    # Keep the human-readable subject first and the search phrase after it on every upload.
    suffix = f" | {search_keyword}"
    if len(suffix) >= 100:
        suffix = f" | {search_keyword[:95]}"
    subject_limit = 100 - len(suffix)
    title = f"{subject[:subject_limit].rstrip()}{suffix}"
    title_format = "assunto_primeiro"
    description = (
        f"Aprenda uma solução prática: {subject.lower()}. Neste vídeo, o tema é {search_keyword.lower()}, com uma dica simples para aplicar no seu perfil.\n\n"
        f"{offer_line}\n\n"
        + {
            "views": "Confira os pacotes de visualizações e as condições no link acima.",
            "engagement": "Confira os pacotes de curtidas e engajamento e as condições no link acima.",
            "followers": "Se procura comprar seguidores Instagram, confira os pacotes, condições e detalhes diretamente no site."
        }[offer_category]
        + "\n\n"
        "Os serviços não garantem engajamento, vendas ou crescimento orgânico. Os resultados também dependem do conteúdo, público e estratégia do perfil.\n\n"
        "#Instagram #MarketingDigital #DicasInstagram #Reels"
    )
    tags = list(dict.fromkeys([
        search_keyword.lower(), keyword.lower(), "instagram", "como melhorar instagram",
        "dicas instagram", "marketing digital", subject.lower(),
        *re.findall(r"[A-Za-zÀ-ÿ0-9]+", search_keyword.lower()),
    ]))[:20]
    return narration, title, description, tags


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat())
    parser.add_argument("--slot", type=int, choices=range(1, 11), default=None)
    args = parser.parse_args()
    slot = args.slot or current_slot()
    topics = json.loads(TOPICS.read_text(encoding="utf-8"))
    for candidate in topics:
        validate_topic(candidate)
    topic, angle, content_id = select_topic(args.date, slot, topics)
    narration, title, description, tags = build_copy(topic, angle)
    offer_category = get_offer_for_topic(topic)[0]

    day = OUT / args.date
    day.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_-]", "-", content_id)
    scene = day / f"{slot:02d}-topic-{safe}-scene.jpg"
    audio = day / f"{slot:02d}-topic-{safe}.mp3"
    subtitles = day / f"{slot:02d}-topic-{safe}.srt"
    video = day / f"{slot:02d}-topic-{safe}.mp4"
    thumbnail = day / f"{slot:02d}-topic-{safe}.jpg"

    make_scene(topic, angle, scene)
    asyncio.run(make_audio(narration, audio))
    import subprocess
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(audio)],
        capture_output=True, text=True, check=True,
    )
    duration = float(probe.stdout.strip())
    build_srt(narration, duration, subtitles)
    render_video(scene, audio, subtitles, video)
    make_instagram_thumbnail(topic, angle, thumbnail)

    metadata = {
        "channel": "instagram", "date": args.date, "slot": slot,
        "content_id": content_id, "content_type": "instagram_education",
        "topic": topic["keyword"], "angle": ANGLES[angle],
        "search_keyword": topic.get("search_keyword", topic["keyword"]),
        "primary_keyword": topic["search_keyword"], "spoken_keyword": topic["search_keyword"],
        "title_format": "assunto_primeiro",
        "thumbnail_hook": topic.get("thumbnail_hook", topic.get("subject", topic["keyword"])),
        "title": title, "description": description, "tags": tags, "offer_category": offer_category,
        "video": str(video), "thumbnail": str(thumbnail), "subtitles": str(subtitles),
        "video_format": "landscape_16_9", "video_width": 1920, "video_height": 1080,
    }
    video.with_suffix(".json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"INSTAGRAM_VIDEO_READY: {video}")
    print(f"SEO_TITLE: {title}")
    print(f"CONTENT_ID: {content_id} | slot={slot}")


if __name__ == "__main__":
    main()
