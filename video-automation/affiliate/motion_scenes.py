#!/usr/bin/env python3
"""Original, topic-driven animated scenes for the Instagram tips videos.

Every scene is drawn frame by frame from the selected lesson itself (hook,
problem, practical tip and subject), so the visuals always talk about the same
thing the narration is saying. No stock footage, logos or third-party art.

Each chapter uses a worked example from the lesson.
"""
from __future__ import annotations

import html
import math
import random
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from video_common import get_font

W, H, FPS = 1920, 1080, 30
# Burned-in captions live at the bottom of the final render; keep it clear.
SAFE_BOTTOM = 820

BG_TOP = (14, 10, 9)  # cores da marca: preto + laranja #FD3F02
BG_BOTTOM = (40, 16, 8)
ORANGE = (253, 63, 2)
TEAL = (255, 140, 80)  # laranja claro (marca)
RED = (255, 72, 40)
GREEN = (253, 63, 2)  # checklist na cor da logo
WHITE = (246, 248, 252)
MUTED = (200, 186, 178)
CARD = (32, 22, 18)
CARD_LINE = (92, 52, 36)


# --------------------------------------------------------------------------- helpers
def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def ease_out(t: float) -> float:
    t = clamp(t)
    return 1 - (1 - t) ** 3


def ease_back(t: float) -> float:
    t = clamp(t)
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2


def phase(t: float, start: float, length: float) -> float:
    return clamp((t - start) / max(length, 1e-6))


def mix(a, b, k):
    return tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))


def fit_lines(draw, text: str, max_width: int, max_lines: int, start: int, minimum: int, bold=True):
    """Largest font size whose wrapped text fits in max_lines lines."""
    size = start
    while size >= minimum:
        font = get_font(size, bold)
        lines, line = [], ""
        for word in text.split():
            cand = (line + " " + word).strip()
            if draw.textbbox((0, 0), cand, font=font)[2] <= max_width:
                line = cand
            else:
                if line:
                    lines.append(line)
                line = word
        if line:
            lines.append(line)
        if len(lines) <= max_lines:
            return font, lines
        size -= 2
    font = get_font(minimum, bold)
    # Hard truncate as last resort (never overflow the frame).
    lines = fit_lines(draw, text, max_width, 99, minimum, minimum, bold)[1][:max_lines]
    lines[-1] = lines[-1].rstrip(" ,.;:") + "…"
    return font, lines


def split_tip(tip: str, limit: int = 4) -> list[str]:
    """Turn the practical tip into short checklist actions.

    Sentences become items; a long sentence is only split at commas when every
    piece is a real clause (long enough), so lists like "público, benefício e
    frequência" stay together.
    """
    tip = " ".join(html.unescape(tip).replace("\xa0", " ").split())
    parts = []
    for sentence in re.split(r"(?<=[.!?;])\s+", tip):
        sentence = sentence.strip().rstrip(".;!")
        if not sentence:
            continue
        pieces = [p.strip() for p in re.split(r",\s+", sentence) if p.strip()]
        is_list = ":" in sentence  # "Use três linhas: público, benefício e ..."
        if len(sentence) > 90 and len(pieces) > 1 and not is_list and all(len(p) >= 14 for p in pieces):
            parts.extend(pieces)
        else:
            parts.append(sentence)
    parts = [p[0].upper() + p[1:] for p in parts if len(p) > 3]
    while len(parts) > limit:
        # merge the two shortest neighbours to keep the list readable
        i = min(range(len(parts) - 1), key=lambda k: len(parts[k]) + len(parts[k + 1]))
        parts[i:i + 2] = [parts[i] + "; " + parts[i + 1][0].lower() + parts[i + 1][1:]]
    return parts or [tip.strip()]


# ------------------------------------------------------------------- background
def make_background(top=BG_TOP, bottom=BG_BOTTOM) -> Image.Image:
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        d.line((0, y, W, y), fill=mix(top, bottom, y / H))
    grid = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    g = ImageDraw.Draw(grid)
    for x in range(0, W, 80):
        g.line((x, 0, x, H), fill=(255, 255, 255, 9))
    for y in range(0, H, 80):
        g.line((0, y, W, y), fill=(255, 255, 255, 9))
    return Image.alpha_composite(img.convert("RGBA"), grid).convert("RGB")


class Glow:
    """Soft moving colour blobs, pre-blurred once for speed."""

    def __init__(self, color, radius):
        size = radius * 2
        blob = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        ImageDraw.Draw(blob).ellipse((radius * 0.3, radius * 0.3, size - radius * 0.3, size - radius * 0.3),
                                     fill=color + (70,))
        self.img = blob.filter(ImageFilter.GaussianBlur(radius * 0.25))
        self.r = radius

    def paste(self, frame: Image.Image, cx: float, cy: float):
        frame.paste(self.img, (int(cx - self.r), int(cy - self.r)), self.img)


def chrome(frame, d, t, dur, chapter: int, label: str, accent, keyword: str):
    """Shared animated header: chapter tag sliding in + global progress bar."""
    k = ease_out(phase(t, 0.0, 0.6))
    x = int(-520 + 600 * k)
    f = get_font(30, True)
    text = f"{chapter:02d}  ·  {label}"
    tw = d.textbbox((0, 0), text, font=f)[2]
    d.rounded_rectangle((x, 56, x + tw + 64, 116), radius=30, fill=accent)
    d.text((x + 32, 70), text, font=f, fill=(12, 16, 28))
    kf = get_font(26, True)
    kw = keyword.upper()[:40]
    kww = d.textbbox((0, 0), kw, font=kf)[2]
    alpha = phase(t, 0.3, 0.6)
    d.text((W - 80 - kww, 74), kw, font=kf, fill=mix(BG_TOP, MUTED, alpha))
    # progress across the whole video (4 chapters)
    total = (chapter - 1 + clamp(t / dur)) / 4
    d.rectangle((0, 0, W, 8), fill=(40, 22, 14))
    d.rectangle((0, 0, int(W * total), 8), fill=accent)


def particles(d, t, seed):
    rnd = random.Random(seed)
    for _ in range(26):
        x0, y0 = rnd.uniform(0, W), rnd.uniform(0, SAFE_BOTTOM)
        sp = rnd.uniform(12, 40)
        r = rnd.uniform(2, 5)
        y = (y0 - sp * t) % SAFE_BOTTOM
        x = x0 + 18 * math.sin(t * 0.8 + x0)
        d.ellipse((x - r, y - r, x + r, y + r), fill=(150, 90, 60))


# ----------------------------------------------------------------------- scenes
def chapter(index):
    def paint(frame, d, t, dur, topic):
        from demo_scenes import board
        from shorts_native import script_for
        hook, actions = script_for(topic)
        actions = actions or split_tip(topic.get("tip","Instagram"))
        p = min(.999, t/max(.01,dur))
        pos = p*len(actions)
        n = [0,0,int(pos),len(actions)-1][index]
        copy = [hook, topic.get("cause") or topic.get("problem") or hook,
                actions[n], actions[-1]][index]
        if index==3 and len(actions)>1:
            copy="  •  ".join(actions)
        stage = ["NA PRÁTICA","ENTENDA",f"PASSO {n+1} DE {len(actions)}","PARA CONCLUIR"][index]
        if index==3:
            stage="RESUMO"
        reverse = (int(topic.get("visual_index") or sum(str(topic.get("id","")).encode()))+index)%2
        left = 1020 if reverse else 110
        d.text((left,225),stage,font=get_font(42,True),fill=(255,222,93))
        f,lines = fit_lines(d,copy,785,6,84,40)
        for j,line in enumerate(lines):
            d.text((left,315+j*int(f.size*1.16)),line,font=f,fill="white")
        q = pos-n if index==2 else p
        panel = board(topic,actions[n],n,q)
        frame.paste(panel,((85 if reverse else 965)+int(75*max(0,1-q*6)**2),170),panel)
    return paint


SCENES = [
    ("GANCHO", ORANGE, chapter(0)),
    ("O PROBLEMA", RED, chapter(1)),
    ("A SOLUÇÃO", GREEN, chapter(2)),
    ("RESULTADO", TEAL, chapter(3)),
]


def render_scene(index: int, topic: dict, duration: float, output: Path) -> None:
    label, accent, painter = SCENES[index]
    keyword = str(topic.get("search_keyword") or topic.get("keyword") or "Instagram")
    from thumbnails import video_theme
    dark, vivid, accent = video_theme(topic)
    bg = make_background(mix(dark, (0, 0, 0), 0.65), dark)
    glows = [Glow(accent, 420), Glow(vivid, 360)]
    frames = max(int(round(duration * FPS)), FPS * 2)
    output.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-an", "-pix_fmt", "yuv420p"]
    if output.suffix.lower() == ".webm":
        cmd += ["-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8",
                "-row-mt", "1", "-b:v", "0", "-crf", "30"]
    else:
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"]
    proc = subprocess.Popen(cmd + [str(output)], stdin=subprocess.PIPE)
    try:
        for n in range(frames):
            t = n / FPS
            frame = bg.copy()
            glows[0].paste(frame, 1500 + 160 * math.sin(t * 0.35), 220 + 90 * math.cos(t * 0.3))
            glows[1].paste(frame, 300 + 140 * math.cos(t * 0.27), 760 + 70 * math.sin(t * 0.4))
            d = ImageDraw.Draw(frame)
            particles(d, t, index)
            painter(frame, d, t, duration, topic)
            chrome(frame, d, t, duration, index + 1, label, accent, keyword)
            # fade in / out to smooth chapter cuts
            edge = min(t / 0.25, (duration - t) / 0.25, 1)
            if edge < 1:
                frame = Image.blend(Image.new("RGB", (W, H), BG_TOP), frame, clamp(edge))
            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError(f"Falha ao codificar a cena animada {index + 1}.")


def render_topic_scenes(topic: dict, output_paths: list[Path], durations: list[float]) -> None:
    if len(output_paths) != 4 or len(durations) != 4:
        raise RuntimeError("A produção exige quatro cenas animadas.")
    for index, (path, dur) in enumerate(zip(output_paths, durations)):
        render_scene(index, topic, dur, path)
