#!/usr/bin/env python3
"""Original, topic-driven animated scenes for the Instagram tips videos.

Every scene is drawn frame by frame from the selected lesson itself (hook,
problem, practical tip and subject), so the visuals always talk about the same
thing the narration is saying. No stock footage, logos or third-party art.

Scenes (one per narration chapter):
    1. GANCHO     - hook words pop in + animated phone with Reels counters
    2. O PROBLEMA - problem text typed on screen + falling chart with alert
    3. A SOLUÇÃO  - the tip becomes a checklist that ticks itself item by item
    4. RESULTADO  - growing bars, counting percentage and a pulsing CTA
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
def scene_hook(frame, d, t, dur, topic):
    hook = str(topic.get("thumbnail_hook") or topic.get("subject")).strip().upper()
    subject = str(topic.get("subject", "")).strip()
    font, lines = fit_lines(d, hook, 1000, 3, 118, 64)
    lh = int(font.size * 1.12)
    y0 = 200
    words_total = sum(len(l.split()) for l in lines)
    idx = 0
    for li, line in enumerate(lines):
        x = 110
        for word in line.split():
            k = ease_back(phase(t, 0.35 + idx * 0.18, 0.45))
            idx += 1
            if k <= 0:
                x += d.textbbox((0, 0), word + " ", font=font)[2]
                continue
            dy = int((1 - k) * 60)
            color = ORANGE if idx == words_total else WHITE
            d.text((x, y0 + li * lh + dy), word, font=font, fill=mix(BG_TOP, color, clamp(k)))
            x += d.textbbox((0, 0), word + " ", font=font)[2]
    sk = ease_out(phase(t, 0.6 + words_total * 0.18, 0.8))
    if sk > 0:
        sf, sl = fit_lines(d, subject, 980, 2, 46, 32, bold=False)
        yy = y0 + len(lines) * lh + 40
        d.rectangle((110, yy - 6, 110 + int(120 * sk), yy - 1), fill=ORANGE)
        for i, l in enumerate(sl):
            d.text((110, yy + 18 + i * int(sf.size * 1.25)), l, font=sf, fill=mix(BG_TOP, MUTED, sk))
    # phone mock sliding up with live counters
    pk = ease_out(phase(t, 0.2, 1.0))
    px, py = 1320, int(170 + (1 - pk) * 700)
    d.rounded_rectangle((px, py, px + 380, py + 640), radius=52, fill=(8, 6, 5), outline=ORANGE, width=6)
    d.rounded_rectangle((px + 20, py + 26, px + 360, py + 614), radius=36, fill=(38, 24, 18))
    d.rounded_rectangle((px + 150, py + 40, px + 230, py + 52), radius=6, fill=(14, 10, 8))
    pulse = 1 + 0.08 * math.sin(t * 5)
    cx, cy, r = px + 190, py + 290, 62 * pulse
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=ORANGE)
    d.polygon([(cx - 20, cy - 30), (cx - 20, cy + 30), (cx + 32, cy)], fill=WHITE)
    views = int(1200 * ease_out(phase(t, 1.0, max(dur - 2.0, 1))))
    likes = int(180 * ease_out(phase(t, 1.4, max(dur - 2.5, 1))))
    cf = get_font(30, True)
    d.text((px + 50, py + 450), f"▶  {views:,}".replace(",", "."), font=cf, fill=WHITE)
    d.text((px + 50, py + 500), f"♥  {likes}", font=cf, fill=(255, 255, 255))
    bar = clamp((t % 4) / 4)
    d.rounded_rectangle((px + 50, py + 570, px + 330, py + 580), radius=5, fill=(96, 56, 38))
    d.rounded_rectangle((px + 50, py + 570, px + 50 + int(280 * bar), py + 580), radius=5, fill=WHITE)


def scene_problem(frame, d, t, dur, topic):
    problem = str(topic.get("problem", "")).strip()
    problem = problem[0].upper() + problem[1:] if problem else problem
    tk = ease_out(phase(t, 0.2, 0.6))
    tf = get_font(64, True)
    d.text((110, 190 - int((1 - tk) * 30)), "O PROBLEMA", font=tf, fill=mix(BG_TOP, RED, tk))
    font, lines = fit_lines(d, problem, 960, 5, 60, 36)
    chars = sum(len(l) for l in lines)
    shown = int(chars * phase(t, 0.7, max(dur * 0.45, 1.5)))
    y = 300
    for line in lines:
        part = line[:max(0, shown)]
        shown -= len(line)
        d.text((110, y), part, font=font, fill=WHITE)
        if 0 < len(part) < len(line) and int(t * 3) % 2 == 0:
            cw = d.textbbox((0, 0), part, font=font)[2]
            d.rectangle((112 + cw, y + 6, 118 + cw, y + font.size), fill=ORANGE)
        y += int(font.size * 1.25)
    # falling chart card
    ck = ease_out(phase(t, 0.3, 0.8))
    cx0 = int(1180 + (1 - ck) * 700)
    d.rounded_rectangle((cx0, 200, cx0 + 640, 700), radius=30, fill=CARD, outline=CARD_LINE, width=3)
    d.text((cx0 + 40, 230), "ALCANCE", font=get_font(28, True), fill=MUTED)
    pts = [(0, 0.15), (1, 0.28), (2, 0.22), (3, 0.45), (4, 0.62), (5, 0.58), (6, 0.82)]
    draw_k = phase(t, 0.9, max(dur * 0.5, 2))
    seg = draw_k * (len(pts) - 1)
    poly = []
    for i, (xi, yi) in enumerate(pts):
        if i > seg + 1:
            break
        if i > seg:
            a = pts[i - 1]
            f = seg - (i - 1)
            xi, yi = a[0] + (xi - a[0]) * f, a[1] + (yi - a[1]) * f
        poly.append((cx0 + 60 + xi * 85, 320 + yi * 330))
    if len(poly) > 1:
        d.line(poly, fill=RED, width=9, joint="curve")
        ex, ey = poly[-1]
        d.ellipse((ex - 12, ey - 12, ex + 12, ey + 12), fill=RED)
    if draw_k >= 1:
        p = 1 + 0.12 * math.sin(t * 6)
        ax, ay, s = cx0 + 520, 270, 46 * p
        d.polygon([(ax, ay - s), (ax - s, ay + s * 0.8), (ax + s, ay + s * 0.8)], fill=(255, 196, 64))
        d.text((ax - 7, ay - 22), "!", font=get_font(int(48 * p), True), fill=(20, 20, 20))


def scene_solution(frame, d, t, dur, topic):
    items = split_tip(str(topic.get("tip", "")))
    hk = ease_out(phase(t, 0.15, 0.6))
    d.text((110, 160 - int((1 - hk) * 30)), "COMO RESOLVER", font=get_font(64, True), fill=mix(BG_TOP, GREEN, hk))
    n = len(items)
    avail = SAFE_BOTTOM - 260
    slot = avail // n
    max_lines = 2 if slot < 170 else 3
    step = max((dur - 1.5) / n, 0.8)
    for i, item in enumerate(items):
        start = 0.7 + i * step
        k = ease_out(phase(t, start, 0.6))
        if k <= 0:
            continue
        y = 260 + i * slot
        x = int(110 + (1 - k) * -200)
        font, lines = fit_lines(d, item, 1500, max_lines, 46, 30, bold=False)
        box_h = max(slot - 22, int(len(lines) * font.size * 1.25) + 30)
        active = start <= t < start + step
        fill = (70, 30, 14) if active else CARD
        d.rounded_rectangle((x, y, x + 1700, y + box_h), radius=22, fill=fill,
                            outline=GREEN if active else CARD_LINE, width=3)
        bx, by = x + 30, y + box_h // 2 - 28
        d.rounded_rectangle((bx, by, bx + 56, by + 56), radius=14, outline=GREEN, width=5)
        ck = phase(t, start + 0.5, 0.5)
        if ck > 0:
            p1, p2, p3 = (bx + 12, by + 30), (bx + 24, by + 43), (bx + 46, by + 14)
            if ck < 0.4:
                f = ck / 0.4
                d.line([p1, (p1[0] + (p2[0] - p1[0]) * f, p1[1] + (p2[1] - p1[1]) * f)], fill=GREEN, width=8)
            else:
                f = (ck - 0.4) / 0.6
                d.line([p1, p2, (p2[0] + (p3[0] - p2[0]) * f, p2[1] + (p3[1] - p2[1]) * f)], fill=GREEN, width=8)
        ty = y + (box_h - len(lines) * int(font.size * 1.25)) // 2
        for li, line in enumerate(lines):
            d.text((x + 120, ty + li * int(font.size * 1.25)), line, font=font, fill=mix(BG_TOP, WHITE, k))


def scene_result(frame, d, t, dur, topic):
    subject = str(topic.get("subject", "")).strip()
    hk = ease_out(phase(t, 0.15, 0.6))
    d.text((110, 170 - int((1 - hk) * 30)), "TESTE, MEÇA E AJUSTE", font=get_font(60, True),
           fill=mix(BG_TOP, TEAL, hk))
    sf, sl = fit_lines(d, subject, 820, 3, 52, 34)
    for i, l in enumerate(sl):
        d.text((110, 270 + i * int(sf.size * 1.2)), l, font=sf, fill=mix(BG_TOP, WHITE, ease_out(phase(t, 0.5, 0.8))))
    cx0, cy0 = 1060, 210
    switch = dur * 0.5 if dur >= 12 else dur + 1  # long closings get a recap panel
    sw = ease_out(phase(t, switch, 0.7))
    ck = ease_out(phase(t, 0.3, 0.7))
    shift = int(sw * 900)
    if sw < 1:
        # bar chart growing, then breathing gently so it never looks frozen
        x0 = cx0 + shift
        d.rounded_rectangle((x0, cy0, x0 + 760, cy0 + 520), radius=30, fill=CARD, outline=CARD_LINE, width=3)
        bars = [0.22, 0.30, 0.28, 0.45, 0.58, 0.74, 0.92]
        for i, b in enumerate(bars):
            g = ease_back(phase(t, 0.8 + i * 0.25, 0.8)) * ck
            h = int(380 * b * g * (1 + 0.035 * math.sin(t * 2.2 + i)))
            x = x0 + 60 + i * 95
            if h > 4:
                d.rounded_rectangle((x, cy0 + 460 - h, x + 62, cy0 + 460), radius=10,
                                    fill=mix(TEAL, ORANGE, i / (len(bars) - 1)))
        d.line((x0 + 40, cy0 + 462, x0 + 720, cy0 + 462), fill=MUTED, width=3)
        d.text((x0 + 50, cy0 + 30), "ACOMPANHE NOS INSIGHTS", font=get_font(34, True),
               fill=mix(CARD, GREEN, ease_out(phase(t, 1.0, 0.8))))
    if sw > 0:
        # recap of the lesson's own actions
        items = split_tip(str(topic.get("tip", "")), limit=3)
        x0 = cx0 + 900 - shift
        d.rounded_rectangle((x0, cy0, x0 + 760, cy0 + 560), radius=30, fill=CARD, outline=TEAL, width=3)
        d.text((x0 + 50, cy0 + 30), "RESUMO DA DICA", font=get_font(34, True), fill=TEAL)
        y = cy0 + 100
        for i, item in enumerate(items):
            k = ease_out(phase(t, switch + 0.6 + i * 0.7, 0.5))
            if k <= 0:
                continue
            font, lines = fit_lines(d, item, 600, 3, 32, 22, bold=False)
            d.ellipse((x0 + 40, y + 2, x0 + 84, y + 46), fill=ORANGE)
            d.text((x0 + 54, y + 6), str(i + 1), font=get_font(28, True), fill=(14, 18, 30))
            for li, line in enumerate(lines):
                d.text((x0 + 104, y + li * int(font.size * 1.25)), line, font=font, fill=mix(CARD, WHITE, k))
            y += max(80, len(lines) * int(font.size * 1.25) + 34)
    # publish -> measure -> adjust loop, revealed step by step
    steps = ["1  PUBLIQUE", "2  MEÇA", "3  AJUSTE"]
    yy = 300 + len(sl) * int(sf.size * 1.2)
    for i, label in enumerate(steps):
        k = ease_back(phase(t, 1.2 + i * max(dur * 0.12, 0.6), 0.5))
        if k <= 0:
            continue
        x = 110 + i * 300
        active = int(t / 1.4) % 3 == i and t > 1.2 + 3 * max(dur * 0.12, 0.6)
        if 270 * k < 40:
            continue
        d.rounded_rectangle((x, yy, x + int(270 * k), yy + 70), radius=18,
                            fill=(70, 30, 14) if active else CARD, outline=TEAL, width=3)
        if k > 0.8:
            d.text((x + 26, yy + 18), label, font=get_font(30, True), fill=WHITE)
    # CTA pill
    ak = ease_back(phase(t, max(dur * 0.55, 2.0), 0.7))
    if ak > 0:
        p = 1 + 0.04 * math.sin(t * 5)
        w, h = int(620 * ak * p), int(92 * ak * p)
        x, y = 110, 610
        if w < 60 or h < 30:
            return
        d.rounded_rectangle((x, y, x + w, y + h), radius=46, fill=ORANGE)
        if ak > 0.8:
            d.text((x + 50, y + 22), "SALVE  ·  CURTA  ·  SIGA", font=get_font(40, True), fill=(14, 18, 30))


SCENES = [
    ("GANCHO", ORANGE, scene_hook),
    ("O PROBLEMA", RED, scene_problem),
    ("A SOLUÇÃO", GREEN, scene_solution),
    ("RESULTADO", TEAL, scene_result),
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
