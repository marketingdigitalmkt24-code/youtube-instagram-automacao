#!/usr/bin/env python3
"""Short no formato nativo do YouTube (tela cheia 1080x1920, ~15-25 s).

Estrutura (igual aos Shorts que viralizam): gancho em pergunta no primeiro
segundo, 3 passos curtos com texto grande sincronizado com a voz, fechamento
rápido com o impulso (seguidores, curtidas, visualizações), convite ao canal e o
aviso de que os serviços não garantem resultados. Arte 100% própria (sem logo
ou interface oficial do Instagram).

Cada trecho é narrado separadamente, então o texto aparece exatamente quando é
falado. Os quadros são desenhados com PIL/numpy e enviados ao FFmpeg.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30
FONT = Path(__file__).resolve().parent / "fonts" / "Poppins-Bold.ttf"
# Cores da marca (logo da Agência MKT, 14/12/2026): laranja #FD3F02, branco e preto.
# Texto branco com contorno preto (como o "MKT" da logo); destaques em preto.
BRAND = (253, 63, 2)
YELLOW, WHITE, DARK = (255, 255, 255), (255, 255, 255), (12, 10, 10)  # YELLOW = cor de destaque
PINK, ORANGE, GREEN = DARK, (30, 22, 20), DARK
PALETTES = [((253, 63, 2), (196, 36, 0)), ((255, 96, 28), (214, 44, 0)),
            ((236, 52, 0), (122, 24, 0)), ((253, 63, 2), (48, 20, 12))]
LOGO = Path(__file__).resolve().parent / "brand" / "logo-agencia-mkt.png"
LOOP_TAIL = 0.45  # s: o final volta suavemente para a 1ª imagem (o vídeo emenda no começo)
GAP = 0.18  # pausa entre trechos (s)


def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), size=size)


def _wrap(draw: ImageDraw.ImageDraw, text: str, fnt, width: int) -> list[str]:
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


def _text_block(text: str, size: int, color, width: int = W - 140, stroke: int = 8,
                max_lines: int = 4) -> Image.Image:
    """Bloco de texto centralizado (RGBA), reduzindo a fonte até caber."""
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    while True:
        fnt = _font(size)
        lines = _wrap(probe, text, fnt, width)
        if len(lines) <= max_lines or size <= 40:
            break
        size -= 6
    line_h = int(size * 1.18)
    img = Image.new("RGBA", (width + 40, line_h * len(lines) + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        w = d.textbbox((0, 0), line, font=fnt)[2]
        d.text(((img.width - w) / 2, 20 + i * line_h), line, font=fnt, fill=color,
               stroke_width=stroke, stroke_fill=DARK)
    return img


# ----------------------------------------------------------------------------- roteiro

def script_for(topic: dict) -> tuple[str, list[str]]:
    """(gancho, [passo1, passo2, passo3]) do roteiro curto do tema."""
    from short_scripts import SHORT_SCRIPTS
    key = str(topic.get("id", "")).removeprefix("real-")
    if key in SHORT_SCRIPTS:
        hook, *steps = SHORT_SCRIPTS[key]
        return hook, steps
    # Sem roteiro curto: usa o assunto como gancho e as frases da solução.
    subject = str(topic.get("subject", "")).strip().rstrip("?.")
    hook = re.split(r":\s*", subject)[0] + "?"
    steps = [s.strip().rstrip(".") for s in re.split(r"(?<=[.!?])\s+", str(topic.get("tip", ""))) if s.strip()]
    return hook, steps[:3]


# Estilos de abertura (teste A/B para viralizar; o título de SEO não muda). O prefixo é
# falado e aparece num selo acima do gancho; a 2ª linha da descrição também começa com
# ele, e é por ela que o seo-review mede qual estilo traz mais views/dia.
HOOK_STYLES = {
    "pergunta": "",
    "alerta": "Atenção!",
    "segredo": "Pouca gente sabe disso!",
}
HOOK_EXPLORE = float(os.getenv("INSTAGRAM_HOOK_EXPLORE", "0.3"))
HOOK_MIN_VIDEOS = 5


def choose_hook_style(seed: str, stats: dict | None = None) -> str:
    """Estilo de abertura do Short: testa todos e depois favorece o que traz mais views/dia."""
    forced = os.getenv("INSTAGRAM_HOOK_STYLE", "").strip().lower()
    if forced in HOOK_STYLES:
        return forced
    import random
    rng = random.Random(f"hook-{seed}")
    stats = stats or {}
    styles = list(HOOK_STYLES)
    untested = [s for s in styles if int((stats.get(s) or {}).get("videos", 0)) < HOOK_MIN_VIDEOS]
    if untested or rng.random() < HOOK_EXPLORE:
        return rng.choice(untested or styles)
    return max(styles, key=lambda s: float(stats[s].get("views_per_day", 0)))


def styled_hook(topic: dict, hook: str) -> str:
    prefix = HOOK_STYLES.get(str(topic.get("hook_style", "pergunta")), "")
    return f"{prefix} {hook}".strip()


def hook_style_of(text: str) -> str:
    """Estilo a partir da frase de abertura (usado na análise das descrições)."""
    text = str(text).strip()
    for style, prefix in HOOK_STYLES.items():
        if prefix and text.startswith(prefix):
            return style
    return "pergunta"


CTA_SAY = {
    # YouTube: link em Short não é clicável -> visitar o canal e acessar o link do site.
    "youtube": ("Quer um impulso pra conquistar mais seguidores no Instagram? "
                "Visita o nosso canal e acessa o link do site: tem seguidores, curtidas "
                "e visualizações. Os serviços não garantem resultados."),
    # Facebook: o link da legenda é clicável -> clicar no link da descrição.
    "facebook": ("Quer um impulso pra conquistar mais seguidores no Instagram? "
                 "Clica no link da descrição: tem seguidores, curtidas e visualizações. "
                 "Os serviços não garantem resultados."),
    # Instagram: link na legenda não é clicável -> link na bio do perfil.
    # Sem falar em comprar seguidores (pedido do usuário em 13/12/2026).
    "instagram": ("Quer aumentar seus seguidores ou curtidas? "
                  "Conheça nossos serviços no link da bio. "
                  "Os serviços não garantem resultados."),
}


# Formato rápido (padrão, ~10 s): problema em pergunta + os 3 passos numa frase só
# (aparecem um a um na tela) + fechamento curto. O aviso de que os serviços não
# garantem resultados fica escrito na tela do fechamento e na descrição.
FAST_CTA_SAY = {
    "youtube": "Quer mais seguidores? Visita o canal: link no topo.",
    "facebook": "Quer mais seguidores? Clica no link da descrição.",
    "instagram": "Quer aumentar seus seguidores? Conheça nossos serviços no link da bio.",
}
CTA_SHOW = {"instagram": "QUER AUMENTAR SEUS SEGUIDORES?"}
DISCLAIMER = "*Os serviços não garantem resultados"


def short_mode() -> str:
    return os.getenv("INSTAGRAM_SHORT_LENGTH", "fast").strip().lower()


def segments_for(topic: dict, platform: str = "youtube", mode: str | None = None) -> list[dict]:
    """Trechos falados + o que aparece na tela em cada um."""
    if topic.get("referral"):
        from indique import segments
        return segments(topic, platform)
    hook, steps = script_for(topic)
    if (mode or short_mode()) == "fast":
        joined = ", ".join(steps[:-1]) + (" e " if len(steps) > 1 else "") + steps[-1]
        badge = HOOK_STYLES.get(str(topic.get("hook_style", "pergunta")), "")
        return [
            {"kind": "hook", "say": styled_hook(topic, hook), "show": hook, "badge": badge},
            {"kind": "steps", "say": f"{joined}.", "show": steps},  # "FAZ ASSIM" só na tela
            {"kind": "cta", "say": FAST_CTA_SAY[platform], "show": CTA_SHOW.get(platform, "QUER MAIS SEGUIDORES?"),
             "note": DISCLAIMER},
        ]
    ordinals = ["Primeiro", "Depois", "E por último"]
    segs = [{"kind": "hook", "say": hook, "show": hook}]
    for i, step in enumerate(steps):
        segs.append({"kind": "step", "n": i + 1, "say": f"{ordinals[i]}: {step}.", "show": step})
    segs.append({
        "kind": "cta",
        # Link em Short não é clicável: o fechamento manda visitar o canal e acessar
        # o link do site que fica lá (a descrição continua com o link também).
        "say": CTA_SAY[platform],
        "show": "QUER UM IMPULSO?",
    })
    return segs


def narration_text(segs: list[dict]) -> str:
    return " ".join(s["say"] for s in segs)


# ----------------------------------------------------------------------------- áudio

def _duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def make_audio(segs: list[dict], output: Path, tts, cache: dict | None = None,
               min_total: float = 0.0) -> tuple[str, list[float]]:
    """Narra cada trecho (``tts`` = make_audio do gerador) e junta com pausas curtas.

    ``cache`` (texto -> (wav, motor)) reaproveita a narração de trechos iguais entre
    a versão do YouTube e a do Facebook.
    """
    import shutil
    cache = {} if cache is None else cache
    engines, durations = [], []
    with tempfile.TemporaryDirectory() as tmp:
        parts = []
        silence = Path(tmp) / "gap.wav"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                        "anullsrc=r=24000:cl=mono", "-t", f"{0.08 if short_mode() == 'fast' else GAP}",
                        str(silence)], check=True)
        for i, seg in enumerate(segs):
            wav = Path(tmp) / f"seg-{i}.wav"
            if seg["say"] in cache and Path(cache[seg["say"]][0]).is_file():
                shutil.copy(cache[seg["say"]][0], wav)
                engines.append(cache[seg["say"]][1])
            else:
                part = Path(tmp) / f"seg-{i}.mp3"
                engines.append(asyncio.run(tts(seg["say"], part)))
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(part), "-ar", "24000", "-ac", "1", str(wav)], check=True)
                keep = Path(tempfile.gettempdir()) / f"short-seg-{abs(hash(seg['say']))}.wav"
                shutil.copy(wav, keep)
                cache[seg["say"]] = (str(keep), engines[-1])
            gap = 0.08 if short_mode() == "fast" else GAP
            durations.append(_duration(wav) + (gap if i < len(segs) - 1 else 0.35))
            parts += [wav] + ([silence] if i < len(segs) - 1 else [])
        extra = max(0.0, min_total - sum(durations))  # o YouTube aceita Short a partir de ~8 s
        durations[-1] += extra
        listing = Path(tmp) / "list.txt"
        listing.write_text("".join(f"file '{p}'\n" for p in parts), encoding="utf-8")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                        "-af", f"apad=pad_dur={0.35 + extra:.2f}", "-ar", "24000", "-ac", "1", "-c:a", "libmp3lame",
                        "-b:a", "192k", str(output)], check=True)
    return engines[0], durations


def write_srt(segs: list[dict], durations: list[float], path: Path) -> None:
    def stamp(t: float) -> str:
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    t, cues = 0.0, []
    for i, (seg, dur) in enumerate(zip(segs, durations), start=1):
        cues.append(f"{i}\n{stamp(t)} --> {stamp(t + dur - 0.05)}\n{seg['say']}\n")
        t += dur
    path.write_text("\n".join(cues), encoding="utf-8")


# ----------------------------------------------------------------------------- arte

def _background(t: float, palette) -> np.ndarray:
    top, bottom = np.array(palette[0], float), np.array(palette[1], float)
    y = np.linspace(0, 1, H)[:, None]
    shift = 0.12 * math.sin(t * 0.9)
    mix = np.clip(y + shift, 0, 1)
    col = top[None, :] * (1 - mix) + bottom[None, :] * mix          # (H, 3)
    img = np.repeat(col[:, None, :], W, axis=1)
    # Faixa de luz diagonal se movendo (dá vida ao fundo sem distrair).
    xs = np.arange(W)[None, :]
    ys = np.arange(H)[:, None]
    band = np.exp(-(((xs + ys * 0.5) - (t * 260 % (W + H)) ) / 140.0) ** 2) * 38
    img = np.clip(img + band[:, :, None], 0, 255)
    return img.astype(np.uint8)


def _phone(highlight: float, step: int, accent) -> Image.Image:
    """Celular ilustrado genérico (sem interface oficial) com o passo em destaque."""
    pw, ph = 520, 900
    img = Image.new("RGBA", (pw + 40, ph + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((20, 20, pw + 20, ph + 20), radius=70, fill=(20, 18, 32), outline=WHITE, width=10)
    d.rounded_rectangle((50, 60, pw - 10, ph - 10), radius=46, fill=(246, 244, 250))
    d.rounded_rectangle((pw // 2 - 50, 34, pw // 2 + 90, 50), radius=8, fill=(60, 60, 70))
    d.ellipse((90, 110, 190, 210), fill=accent)
    for i, w in enumerate((230, 170, 200)):
        d.rounded_rectangle((215, 120 + i * 32, 215 + w, 138 + i * 32), radius=9, fill=(200, 200, 210))
    for row in range(3):
        y = 280 + row * 175
        active = row == (step - 1) % 3
        fill = accent if active else (225, 225, 232)
        grow = int(10 * highlight) if active else 0
        d.rounded_rectangle((80 - grow, y - grow, pw - 40 + grow, y + 135 + grow), radius=26, fill=fill)
        d.ellipse((105, y + 35, 170, y + 100), fill=WHITE if active else (200, 200, 210))
        d.rounded_rectangle((195, y + 45, pw - 80, y + 65), radius=10, fill=WHITE if active else (200, 200, 210))
        d.rounded_rectangle((195, y + 80, pw - 160, y + 96), radius=8, fill=WHITE if active else (210, 210, 218))
    return img


def _check(d: ImageDraw.ImageDraw, x: int, y: int, size: int, color) -> None:
    d.ellipse((x, y, x + size, y + size), fill=color)
    d.line([(x + size * .25, y + size * .52), (x + size * .44, y + size * .7), (x + size * .76, y + size * .3)],
           fill=WHITE, width=max(4, size // 9))


def _pop(t_local: float, dur: float = 0.28) -> float:
    """Escala de entrada com leve 'salto' (0.8 -> 1.06 -> 1)."""
    if t_local >= dur:
        return 1.0
    x = t_local / dur
    return 0.8 + 0.26 * math.sin(x * math.pi * 0.75) / math.sin(math.pi * 0.75) * (1 - 0.2 * x)


def render(segs: list[dict], durations: list[float], audio: Path, output: Path, topic: dict,
           platform: str = "youtube") -> float:
    total = sum(durations)
    from thumbnails import video_theme
    dark, vivid, light = video_theme(topic)
    palette = (vivid, dark)
    accent = DARK
    logo = Image.open(LOGO).convert("RGBA").resize((112, 112), Image.LANCZOS) if LOGO.is_file() else None
    starts = [sum(durations[:i]) for i in range(len(durations))]
    blocks = []
    for seg in segs:
        if seg["kind"] == "hook":
            blocks.append(_text_block(seg["show"].upper(), 112, YELLOW, max_lines=5))
        elif seg["kind"] == "step":
            blocks.append(_text_block(seg["show"], 88, WHITE, max_lines=4, stroke=7))
        elif seg["kind"] == "steps":
            blocks.append(_text_block("FAZ ASSIM:", 84, YELLOW, max_lines=1))
        else:
            blocks.append(_text_block(seg["show"], 104, YELLOW, max_lines=2))
    tag = _text_block("AGÊNCIA MKT INSTAGRAM", 34, WHITE, stroke=0, max_lines=1)
    rows = {i: [_text_block(step, 82, WHITE, width=W - 300, stroke=7, max_lines=3) for step in seg["show"]]
            for i, seg in enumerate(segs) if seg["kind"] == "steps"}
    disclaimer = _text_block(DISCLAIMER, 34, WHITE, stroke=3, max_lines=1)
    fast = any(seg["kind"] == "steps" for seg in segs)
    pills = [_text_block(x, 50, DARK, width=560, stroke=0, max_lines=1) for x in ("SEGUIDORES", "CURTIDAS", "VISUALIZAÇÕES")]
    if platform == "facebook":
        link = _text_block("CLIQUE NO LINK", 80, WHITE, max_lines=1, stroke=7)
        channel = _text_block("DA DESCRIÇÃO", 64, YELLOW, stroke=6, max_lines=1)
        button = "SIGA A PÁGINA"
    elif platform == "instagram":
        link = _text_block("LINK NA BIO", 88, WHITE, max_lines=1, stroke=7)
        channel = _text_block("CONHEÇA NOSSOS SERVIÇOS", 52, YELLOW, stroke=5, max_lines=2)
        button = "SIGA O PERFIL"
    else:
        link = _text_block("VISITE NOSSO CANAL", 72, WHITE, max_lines=1, stroke=7)
        channel = _text_block("E ACESSE O LINK DO SITE", 52, YELLOW, stroke=5, max_lines=2)
        button = "INSCREVA-SE"

    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-i", str(audio), "-map", "0:v", "-map", "1:a",
           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-af", "apad", "-t", f"{total + LOOP_TAIL:.3f}",
           "-movflags", "+faststart", str(output)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    frames = int(math.ceil(total * FPS))
    for f in range(frames):
        t = f / FPS
        idx = max(i for i, s in enumerate(starts) if s <= t + 1e-6)
        seg, tl = segs[idx], t - starts[idx]
        frame = Image.fromarray(_background(t, palette)).convert("RGBA")
        d = ImageDraw.Draw(frame)
        # Barra de progresso + selo do canal (topo).
        d.rounded_rectangle((60, 70, W - 60, 86), radius=8, fill=(255, 255, 255, 70))
        d.rounded_rectangle((60, 70, 60 + int((W - 120) * min(1, t / total)), 86), radius=8, fill=YELLOW)
        frame.alpha_composite(tag, ((W - tag.width) // 2, 105))
        block = blocks[idx]
        scale = _pop(tl)
        shown = block.resize((max(1, int(block.width * scale)), max(1, int(block.height * scale))))
        if seg["kind"] == "hook":
            wobble = int(10 * math.sin(t * 7)) if tl > 0.3 else 0
            frame.alpha_composite(shown, ((W - shown.width) // 2, 330 - (shown.height - block.height) // 2))
            if seg.get("badge"):  # selo do estilo de abertura (ATENÇÃO! / POUCA GENTE SABE DISSO!)
                bf = _font(50)
                label = seg["badge"].upper()
                bw = d.textbbox((0, 0), label, font=bf)[2]
                d.rounded_rectangle(((W - bw) // 2 - 36, 200, (W + bw) // 2 + 36, 290), radius=45, fill=accent)
                d.text(((W - bw) / 2, 212), label, font=bf, fill=WHITE)
            ph = _phone(0.0, 1, vivid).rotate(-6 + wobble * 0.3, expand=True, resample=Image.BICUBIC)
            ph = ph.resize((int(ph.width * 0.82), int(ph.height * 0.82)))
            frame.alpha_composite(ph, ((W - ph.width) // 2, 330 + block.height + 40))
        elif seg["kind"] == "step":
            n = seg["n"]
            # Número grande do passo.
            r = int(95 * scale)
            cx, cy = W // 2, 300
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=accent, outline=WHITE, width=8)
            num = _font(int(120 * scale))
            nw = d.textbbox((0, 0), str(n), font=num)
            d.text((cx - (nw[2] - nw[0]) / 2 - nw[0], cy - (nw[3] - nw[1]) / 2 - nw[1]), str(n), font=num, fill=WHITE)
            frame.alpha_composite(shown, ((W - shown.width) // 2, 430))
            pulse = 0.5 + 0.5 * math.sin(t * 6)
            ph = _phone(pulse, n, vivid)
            ph = ph.resize((int(ph.width * 0.86), int(ph.height * 0.86)))
            slide = int(max(0.0, 1 - tl / 0.35) * 500)
            frame.alpha_composite(ph, ((W - ph.width) // 2, 470 + block.height + slide))
            # Passos concluídos.
            for k in range(1, 4):
                x = W // 2 - 150 + (k - 1) * 110
                if k < n or (k == n and tl > 0.6):
                    _check(d, x, H - 210, 80, GREEN)
                else:
                    d.ellipse((x, H - 210, x + 80, H - 130), outline=WHITE, width=6)
        elif seg["kind"] == "steps":
            frame.alpha_composite(shown, ((W - shown.width) // 2, 300))
            seg_dur = durations[idx]
            stack = sum(r.height + 60 for r in rows[idx])
            y = max(300 + block.height + 60, (H - stack) // 2 + 120)  # lista centralizada na tela
            for k, row in enumerate(rows[idx]):
                appear = tl - (seg_dur * 0.82) * k / len(rows[idx])  # entra quando é falado
                if appear < 0:
                    break
                sc = _pop(appear)
                rr = row.resize((max(1, int(row.width * sc)), max(1, int(row.height * sc))))
                _check(d, 60, y + row.height // 2 - 50, 100, GREEN)
                frame.alpha_composite(rr, (180, y))
                y += row.height + 60
        elif topic.get("referral"):
            frame.alpha_composite(shown, ((W - shown.width) // 2, 350))
            for line, size, y in (("agenciamkt.top/indique", 70, 780), ("1 recompensa por compra válida", 50, 1040),
                                  ("Perfil público • Sem autoindicação", 46, 1190), ("Confira as regras no site", 52, 1410)):
                card = _text_block(line, size, WHITE, stroke=5, max_lines=2)
                frame.alpha_composite(card, ((W - card.width) // 2, y))
        else:
            frame.alpha_composite(shown, ((W - shown.width) // 2, 300))
            if fast:
                frame.alpha_composite(disclaimer, ((W - disclaimer.width) // 2, 1800))
            for k, pill in enumerate(pills):
                appear = tl - (0.1 + k * 0.12 if fast else 0.25 + k * 0.18)
                if appear <= 0:
                    continue
                s = _pop(appear)
                bw, bh = int(640 * s), int(120 * s)
                x0, y0 = (W - bw) // 2, 300 + block.height + 60 + k * 165
                d.rounded_rectangle((x0, y0, x0 + bw, y0 + bh), radius=60, fill=(255, 255, 255), outline=DARK, width=6)
                d.text((x0 + 40, y0 + bh // 2 - 34), "+", font=_font(int(64 * s)), fill=BRAND)
                p = pill.resize((max(1, int(pill.width * s)), max(1, int(pill.height * s))))
                frame.alpha_composite(p, (x0 + (bw - p.width) // 2 + 20, y0 + (bh - p.height) // 2))
            if tl > (0.5 if fast else 1.0):
                bounce = int(18 * abs(math.sin(t * 5)))
                frame.alpha_composite(link, ((W - link.width) // 2, 1110))
                ax, ay = W // 2, 1260 + bounce
                d.polygon([(ax - 70, ay), (ax + 70, ay), (ax, ay + 90)], fill=YELLOW)
            if tl > (0.9 if fast else 1.6):
                frame.alpha_composite(channel, ((W - channel.width) // 2, 1480))
                d.rounded_rectangle((W // 2 - 300, 1620, W // 2 + 300, 1720), radius=50, fill=DARK)
                sub = _font(52)
                sw = d.textbbox((0, 0), button, font=sub)[2]
                d.text(((W - sw) / 2, 1638), button, font=sub, fill=WHITE)
        if logo is not None:  # logo da marca no canto superior direito
            frame.alpha_composite(logo, (W - logo.width - 46, 92))
        last = frame.convert("RGB")
        if f == 0:
            first = last.copy()
        proc.stdin.write(last.tobytes())
    # Final emendado no começo: funde a última imagem com a primeira (loop sem corte).
    tail = int(round(LOOP_TAIL * FPS))
    for k in range(tail):
        proc.stdin.write(Image.blend(last, first, (k + 1) / tail).tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("FFmpeg falhou ao montar o Short nativo.")
    if not output.is_file() or output.stat().st_size < 150_000:
        raise RuntimeError("MP4 do Short nativo ausente ou pequeno demais.")
    print(f"INSTAGRAM_NATIVE_SHORT_RENDERED: {output.name} {W}x{H} {total:.1f}s {len(segs)} trechos")
    return total + LOOP_TAIL


def make_native_short(topic: dict, tts, audio: Path, subtitles: Path, video: Path,
                      facebook_video: Path | None = None, instagram_video: Path | None = None) -> dict:
    """Gera áudio, legenda e MP4 do Short nativo (YouTube) e, se pedido, a versão do
    Facebook, igual mas com o final "clica no link da descrição"."""
    cache: dict = {}
    fast = short_mode() == "fast" and not topic.get("referral")
    min_total = 8.6 if fast else 0.0
    previous_rate = os.environ.get("AFFILIATE_TTS_RATE")
    if fast:  # ritmo um pouco mais rápido para caber em ~10 s
        os.environ["AFFILIATE_TTS_RATE"] = os.getenv("SHORT_TTS_RATE", "+18%")
    segs = segments_for(topic)
    engine, durations = make_audio(segs, audio, tts, cache, min_total)
    write_srt(segs, durations, subtitles)
    total = render(segs, durations, audio, video, topic)
    info = {"audio_engine": engine, "duration": total, "segments": segs,
            "narration": narration_text(segs), "hook": segs[0]["say"]}
    if facebook_video is not None:
        fb_segs = segments_for(topic, "facebook")
        fb_audio = facebook_video.with_suffix(".mp3")
        _, fb_durations = make_audio(fb_segs, fb_audio, tts, cache, min_total)
        render(fb_segs, fb_durations, fb_audio, facebook_video, topic, platform="facebook")
        info["facebook_video"] = str(facebook_video)
        info["facebook_narration"] = narration_text(fb_segs)
    if instagram_video is not None:  # Reel do Instagram: final "toca no link da bio"
        ig_segs = segments_for(topic, "instagram")
        ig_audio = instagram_video.with_suffix(".mp3")
        _, ig_durations = make_audio(ig_segs, ig_audio, tts, cache, min_total)
        render(ig_segs, ig_durations, ig_audio, instagram_video, topic, platform="instagram")
        info["instagram_video"] = str(instagram_video)
        info["instagram_narration"] = narration_text(ig_segs)
    if fast:
        if previous_rate is None:
            os.environ.pop("AFFILIATE_TTS_RATE", None)
        else:
            os.environ["AFFILIATE_TTS_RATE"] = previous_rate
    return info


if __name__ == "__main__":  # prévia local: python shorts_native.py <id-do-tema>
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    topics = json.loads((Path(__file__).resolve().parent / "instagram_topics.json").read_text(encoding="utf-8"))
    topic = next(t for t in topics if t["id"] == sys.argv[1])
    print(json.dumps(segments_for(topic), ensure_ascii=False, indent=1))
