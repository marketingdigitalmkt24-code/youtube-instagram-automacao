#!/usr/bin/env python3
"""YouTube Shorts de dicas (vertical 1080x1920) para o canal Agência MKT Instagram.

* Slots 21..35 = Shorts de produção (horários em ``schedule_plan.short_times_for``);
  slot 39 = Short de teste (nunca publicado pelos agendadores).
* Narração curta e falada: gancho, problema, dica e convite para visitar o canal
  (onde está o link do site com os pacotes). O link continua na 1ª linha da descrição.
* Visual: as mesmas 4 cenas animadas do tema (``motion_scenes``), centralizadas
  sobre um fundo desfocado da própria cena, com título, legendas grandes e selo do canal.
"""
from __future__ import annotations

import re
import subprocess
import tempfile
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw

SHORT_SLOTS = tuple(range(21, 36))
SHORT_TEST_SLOT = 39
SW, SH = 1080, 1920
CHANNEL_NAME = "Agência MKT Instagram"
CHANNEL_URL = "https://www.youtube.com/channel/UCvSLu2M778ex3WsBlGtGv3g"
from video_common import INSTAGRAM_PROFILE_URL  # noqa: E402
FONT = Path(__file__).resolve().parent / "fonts" / "Poppins-Bold.ttf"


def is_short_slot(slot: int) -> bool:
    return slot in SHORT_SLOTS or slot == SHORT_TEST_SLOT


def build_short_copy(topic: dict, angle: int, long_title: str, long_tags: list[str],
                     offer_line: str, offer_name: str) -> tuple[str, str, str, list[str]]:
    """Narração (≈35–50 s), título, descrição e tags do Short."""
    subject = topic["subject"].strip()
    subj = subject[0].lower() + subject[1:]
    problem = topic["problem"].strip()
    prob = problem[0].upper() + problem[1:]
    tip = topic["tip"].strip()
    hooks = [
        f"Dica rápida sobre {subj}.",
        f"Para de errar nisso: {subj}.",
        f"Em poucos segundos: {subj}.",
        f"Anota essa dica: {subj}.",
        f"Você sabe fazer isso? {subject}.",
    ]
    cause = str(topic.get("cause") or "").strip()
    narration = (
        f"{hooks[angle % len(hooks)]} {prob} " + (f"{cause} " if cause else "")
        + f"Faz assim: {tip} "
        "Com isso resolvido, fica mais fácil conquistar mais seguidores no Instagram. "
        "Quer um impulso pro seu perfil? A gente tem serviços de seguidores, curtidas e visualizações. "
        f"Visita o nosso canal, a {CHANNEL_NAME}. "
        "Lá você encontra o link do nosso site. E o link também tá aqui na descrição. "
        "Só lembrando: os serviços não garantem resultados. Tudo depende do seu conteúdo."
    )
    suffix = " | Seguidores Instagram"
    core = long_title[: -len(suffix)] if long_title.endswith(suffix) else long_title
    # "#shorts" só quando cabe sem cortar o assunto; o formato vertical (<3 min)
    # já classifica como Short e a hashtag também vai na descrição.
    # Tenta versões completas do assunto (sem cortar no meio da frase) antes de desistir.
    without_niche = re.sub(r"\s+no perfil de .+$", "", subject, flags=re.I)
    title = long_title
    for candidate in (core, subject, without_niche):
        if len(f"{candidate} #shorts{suffix}") <= 100:
            title = f"{candidate} #shorts{suffix}"
            break
    offer_url = re.search(r"https?://\S+", offer_line).group(0)
    description = (
        f"{offer_line}\n"
        f"{core} — veja a dica e compare preços e quantidades dos {offer_name} pelo link no perfil do canal.\n\n"
        f"📺 VISITE O CANAL: {CHANNEL_URL}?sub_confirmation=1\n"
        f"📸 SIGA NO INSTAGRAM: {INSTAGRAM_PROFILE_URL}\n\n"
        f"DICA RÁPIDA\n{subject}\n\n{tip}\n\n"
        f"🔗 {offer_name.upper()}: {offer_url}\n\n"
        "IMPORTANTE\nOs serviços não garantem engajamento, vendas ou crescimento orgânico. "
        "Os resultados também dependem do conteúdo, público e estratégia do perfil.\n\n"
        "#shorts #SeguidoresInstagram #DicasInstagram #Instagram"
    )
    tags = list(dict.fromkeys(["shorts", *long_tags]))
    while sum(len(t) + 1 for t in tags) > 500:
        tags.pop()
    return narration, title, description, tags


ICON_EMOJI = {"reels": "🎬", "chat": "💬", "chart": "📈", "grid": "🧩", "profile": "📱"}


def native_short_copy(topic: dict, hook: str, steps: list[str], long_title: str, long_tags: list[str],
                      offer_line: str, offer_name: str) -> tuple[str, str, list[str]]:
    """Título curto de gancho (formato que viraliza em Shorts), descrição com link na 1ª linha e tags."""
    from thumbnails import hook_for
    emoji = ICON_EMOJI.get(hook_for(topic)[1], "📱")
    # SEO: o título é a frase que as pessoas buscam (o assunto do tema, tirado de
    # buscas reais), não só o gancho. Shorts aparecem na busca do YouTube e do Google
    # pelo título; o gancho continua na tela e abre a descrição.
    subject = " ".join(str(topic.get("subject", "")).split()).rstrip(" .")
    title = ""
    for candidate in (f"{subject} {emoji} #instagram #shorts", f"{subject} {emoji} #shorts"):
        if subject and len(candidate) <= 100:
            title = candidate
            break
    if not title:
        query = " ".join(str(topic.get("search_keyword") or "").split())
        if query and len(query) <= 78:
            title = f"{query[:1].upper() + query[1:]} {emoji} #shorts"
    if not title:
        title = f"{hook.rstrip()} {emoji} #instagram #shorts"
        if len(title) > 100:
            title = title[:100].rsplit(" ", 1)[0]
    suffix = " | Seguidores Instagram"
    core = long_title[: -len(suffix)] if long_title.endswith(suffix) else long_title
    offer_url = re.search(r"https?://\S+", offer_line).group(0)
    passos = "\n".join(f"{i}. {step}" for i, step in enumerate(steps, start=1))
    search = " ".join(str(topic.get("search_keyword") or "").split())
    also = [t for t in dict.fromkeys([search, *long_tags])
            if t and len(t.split()) >= 3 and t.lower() != core.lower()][:4]
    description = (
        f"{offer_line}\n"
        f"{core.rstrip('?.!')} — passo a passo no Instagram. {hook.rstrip()}\n"
        f"Compare preços e quantidades dos {offer_name} pelo link no perfil do canal.\n\n"
        f"PASSO A PASSO\n{passos}\n\n"
        + ("TAMBÉM PESQUISADO\n" + "\n".join(f"• {a}" for a in also) + "\n\n" if also else "")
        + f"📺 MAIS DICAS NO CANAL: {CHANNEL_URL}?sub_confirmation=1\n"
        f"📸 SIGA NO INSTAGRAM: {INSTAGRAM_PROFILE_URL}\n\n"
        f"🔗 SEGUIDORES, CURTIDAS E VISUALIZAÇÕES: {offer_url}\n\n"
        "IMPORTANTE\nOs serviços não garantem engajamento, vendas ou crescimento orgânico. "
        "Os resultados também dependem do conteúdo, público e estratégia do perfil.\n\n"
        "#shorts #Instagram #DicasInstagram #SeguidoresInstagram"
    )
    tags = list(dict.fromkeys(["shorts", *long_tags]))
    while sum(len(t) + 1 for t in tags) > 500:
        tags.pop()
    return title, description, tags


def _font(size: int):
    from PIL import ImageFont
    return ImageFont.truetype(str(FONT), size=size)


def _wrap(draw, text, fnt, width):
    lines, line = [], ""
    for word in text.split():
        cand = (line + " " + word).strip()
        if draw.textbbox((0, 0), cand, font=fnt)[2] <= width:
            line = cand
        else:
            if line:
                lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def make_overlays(topic: dict, base_png: Path, cta_png: Path) -> None:
    """Camadas transparentes: título/nicho/selo (sempre) e convite ao canal (final)."""
    from thumbnails import hook_for, niche_for
    hook, _icon = hook_for(topic)
    niche = niche_for(topic)
    img = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = 150
    if niche:
        f = _font(40)
        w = d.textbbox((0, 0), niche, font=f)[2]
        d.rounded_rectangle(((SW - w) / 2 - 30, y - 12, (SW + w) / 2 + 30, y + 62), radius=34, fill=(255, 255, 255, 235))
        d.text(((SW - w) / 2, y), niche, font=f, fill=(25, 20, 40))
        y += 110
    f = _font(96)
    for line in _wrap(d, hook, f, SW - 120)[:3]:
        w = d.textbbox((0, 0), line, font=f)[2]
        d.text(((SW - w) / 2, y), line, font=f, fill=(255, 221, 0), stroke_width=8, stroke_fill=(15, 10, 25))
        y += 112
    f = _font(38)
    label = "AGÊNCIA MKT INSTAGRAM"
    w = d.textbbox((0, 0), label, font=f)[2]
    d.rounded_rectangle(((SW - w) / 2 - 28, 1760, (SW + w) / 2 + 28, 1830), radius=35, fill=(232, 25, 60, 230))
    d.text(((SW - w) / 2, 1768), label, font=f, fill=(255, 255, 255))
    img.save(base_png)

    cta = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    d = ImageDraw.Draw(cta)
    f = _font(52)
    lines = ["VISITE NOSSO CANAL", "link na descrição"]
    d.rounded_rectangle((90, 1540, SW - 90, 1720), radius=40, fill=(255, 221, 0, 245), outline=(255, 255, 255), width=5)
    for index, line in enumerate(lines):
        fnt = f if index == 0 else _font(42)
        w = d.textbbox((0, 0), line, font=fnt)[2]
        x = (SW - w) / 2 + (26 if index == 0 else 0)
        if index == 0:  # ícone "play" desenhado (a fonte não tem o glifo ▶)
            d.polygon([(x - 62, 1572), (x - 62, 1620), (x - 20, 1596)], fill=(232, 25, 60))
        d.text((x, 1562 + index * 78), line, font=fnt, fill=(20, 15, 30))
    cta.save(cta_png)


def render_short(clips: list[Path], audio: Path, subtitles: Path, output: Path,
                 segments: list[float], topic: dict) -> float:
    """Short vertical 1080x1920 com as cenas do tema, legendas grandes e CTA final."""
    duration = float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(audio)],
        capture_output=True, text=True, check=True).stdout.strip())
    if duration < 8 or duration > 179:
        raise RuntimeError(f"Duração do Short fora do limite (8–179 s): {duration:.1f}s")
    segments = [value * duration / sum(segments) for value in segments]
    cue_pattern = re.compile(r"\d+\s*\n(\d{2}:\d{2}:\d{2},\d{3}) --> (\d{2}:\d{2}:\d{2},\d{3})\n(.*?)(?=\n\s*\n|$)", re.S)

    def secs(stamp: str) -> float:
        h, m, rest = stamp.split(":")
        s, ms = rest.split(",")
        return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000

    cues = [(secs(a), secs(b), " ".join(t.split())) for a, b, t in cue_pattern.findall(subtitles.read_text(encoding="utf-8"))]
    if not cues:
        raise RuntimeError("Legendas do Short vazias.")
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        base_png, cta_png = tmpdir / "base.png", tmpdir / "cta.png"
        make_overlays(topic, base_png, cta_png)
        args = ["ffmpeg", "-y", "-v", "error"]
        for clip, seconds in zip(clips, segments):
            args += ["-stream_loop", "-1", "-t", f"{seconds + 1:.3f}", "-i", str(clip)]
        args += ["-i", str(audio), "-loop", "1", "-i", str(base_png), "-loop", "1", "-i", str(cta_png)]
        n = len(clips)
        parts = [
            f"[{i}:v]fps=30,scale=1920:1080,setsar=1,trim=duration={segments[i]:.3f},setpts=PTS-STARTPTS[s{i}]"
            for i in range(n)
        ]
        parts.append("".join(f"[s{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,split[a][b]")
        parts.append("[a]scale=-2:1920,crop=1080:1920,boxblur=24:2,eq=brightness=-0.22:saturation=1.2[bg]")
        parts.append("[b]scale=1080:-2[fg]")
        parts.append("[bg][fg]overlay=0:620[v0]")
        parts.append(f"[v0][{n + 1}:v]overlay=0:0:shortest=1[v1]")
        cta_start = duration - segments[-1]
        parts.append(f"[v1][{n + 2}:v]overlay=0:0:shortest=1:enable='gte(t,{cta_start:.3f})'[v2]")
        draws = []
        for index, (start, end, text) in enumerate(cues):
            path = tmpdir / f"cap-{index:03d}.txt"
            path.write_text("\n".join(textwrap.wrap(text, 22)), encoding="utf-8")
            safe = str(path).replace(":", "\\:")
            draws.append(
                f"drawtext=textfile='{safe}':fontfile='{FONT}':fontsize=62:fontcolor=white:"
                "borderw=6:bordercolor=black:line_spacing=14:x=(w-text_w)/2:y=1290-text_h/2:"
                f"enable='between(t,{start:.3f},{end:.3f})'"
            )
        parts.append("[v2]" + ",".join(draws) + ",format=yuv420p[v]")
        args += ["-filter_complex", ";".join(parts), "-map", "[v]", "-map", f"{n}:a",
                 "-r", "30", "-t", f"{duration:.3f}", "-c:v", "libx264", "-preset", "medium",
                 "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                 "-movflags", "+faststart", str(output)]
        subprocess.run(args, check=True)
    if not output.is_file() or output.stat().st_size < 150_000:
        raise RuntimeError("MP4 do Short ausente ou pequeno demais.")
    print(f"INSTAGRAM_SHORT_RENDERED: {output.name} {SW}x{SH} {duration:.1f}s")
    return duration
