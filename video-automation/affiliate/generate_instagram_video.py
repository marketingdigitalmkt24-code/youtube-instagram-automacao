#!/usr/bin/env python3
"""Generate original Instagram education videos for the agency channel."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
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
    y = draw_wrapped(draw, topic["keyword"], 76, 285, get_font(72, True), (255, 255, 255), 1640, 18, 3)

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


async def make_audio(text: str, path: Path):
    await edge_tts.Communicate(text, VOICE, rate="+2%").save(str(path))


def build_copy(topic: dict, angle: int):
    keyword = topic["keyword"]
    tip = topic["tip"]
    if angle == 0:
        opening = f"Checklist rápido sobre {keyword}. Antes de publicar, confira este ponto: "
        middle = "Faça a revisão no próprio celular e veja se a informação está fácil de entender."
    elif angle == 1:
        opening = f"Um erro comum ao trabalhar {keyword} é ignorar o contexto do público. "
        middle = "Evite copiar fórmulas prontas: adapte a ideia ao assunto e às dúvidas de quem acompanha seu perfil."
    elif angle == 2:
        opening = f"Passo a passo para melhorar {keyword}. Primeiro, observe como seu perfil apresenta esse assunto. "
        middle = "Depois, aplique a dica em uma publicação e compare os resultados nos Insights."
    elif angle == 3:
        opening = f"Mito ou verdade sobre {keyword}? Não existe ajuste isolado que garanta alcance. "
        middle = "O melhor caminho é testar com consistência e avaliar os sinais reais do seu público."
    else:
        opening = f"Plano de ação para {keyword}. Escolha uma publicação desta semana e faça um pequeno teste. "
        middle = "Anote o que mudou, compare a resposta do público e mantenha o que fizer sentido para seu objetivo."
    narration = (
        opening + tip + " " + middle
        + " Se você está pensando em comprar seguidores no Instagram, lembre-se: esse serviço é voltado a ampliar a visibilidade e reforçar a credibilidade percebida do perfil, mas não garante engajamento, vendas ou resultados. "
        + "Para conhecer os pacotes de seguidores disponíveis, acesse o link que está na descrição. "
        + "Se esta dica foi útil, curta o vídeo e inscreva-se no canal para receber mais conteúdos."
    )
    angle_label = {
        0: "como funciona",
        1: "o que avaliar",
        2: "dica prática",
        3: "vale a pena",
        4: "como escolher",
    }[angle]
    title = f"Comprar Seguidores Instagram: {keyword} | {angle_label}"
    description = (
        f"👉 CONHEÇA OS PACOTES DE SEGUIDORES INSTAGRAM: https://www.agenciamkt.top/?ig=Youtube\\n\\n"
        f"Veja uma dica prática sobre {keyword.lower()} e entenda como apresentar melhor seu perfil. "
        "Se procura comprar seguidores Instagram, confira os pacotes, condições e detalhes diretamente no site.\\n\\n"
        "Comprar seguidores não garante engajamento, vendas ou crescimento orgânico. O serviço é voltado à visibilidade e à credibilidade percebida do perfil; resultados dependem também do conteúdo, público e estratégia.\\n\\n"
        "#ComprarSeguidoresInstagram #SeguidoresInstagram #Instagram #MarketingDigital #PacotesDeSeguidores"
    )
    tags = list(dict.fromkeys([
        "comprar seguidores instagram", "seguidores instagram", "comprar seguidores",
        "pacotes de seguidores", "seguidores para instagram", "visibilidade instagram",
        "credibilidade instagram", "marketing digital", "instagram",
        *re.findall(r"[A-Za-zÀ-ÿ0-9]+", keyword.lower()),
    ]))[:20]
    return narration, title[:100], description, tags


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat())
    parser.add_argument("--slot", type=int, choices=range(1, 11), default=None)
    args = parser.parse_args()
    slot = args.slot or current_slot()
    topics = json.loads(TOPICS.read_text(encoding="utf-8"))
    topic, angle, content_id = select_topic(args.date, slot, topics)
    narration, title, description, tags = build_copy(topic, angle)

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
    make_thumbnail(scene, topic["keyword"], thumbnail, "AGÊNCIA MKT", (130, 110, 255))

    metadata = {
        "channel": "instagram", "date": args.date, "slot": slot,
        "content_id": content_id, "content_type": "instagram_education",
        "topic": topic["keyword"], "angle": ANGLES[angle],
        "title": title, "description": description, "tags": tags,
        "video": str(video), "thumbnail": str(thumbnail), "subtitles": str(subtitles),
        "video_format": "landscape_16_9", "video_width": 1920, "video_height": 1080,
    }
    video.with_suffix(".json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"INSTAGRAM_VIDEO_READY: {video}")
    print(f"SEO_TITLE: {title}")
    print(f"CONTENT_ID: {content_id} | slot={slot}")


if __name__ == "__main__":
    main()
