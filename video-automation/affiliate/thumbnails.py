#!/usr/bin/env python3
"""Click-oriented YouTube thumbnails (1280x720) for the Instagram tips channel.

Rules applied (what usually wins clicks on small screens):
  * 2-4 word hook, huge, white with a thick dark outline, last word in yellow;
  * each lesson family has its own hook and icon (300 topics used to share the
    same "MAIS SEGUIDORES NO INSTAGRAM" text, so every thumbnail looked equal);
  * one strong visual on the right: tilted phone + "+ seguidores" bubble +
    rising arrow, in Instagram-like colours;
  * niche badge ("PERFIL DE BARBEARIA") so the right audience recognises itself;
  * nothing important in the bottom-right corner (YouTube draws the duration there).
Everything is drawn here: no stock photos, logos or third-party artwork.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

TW, TH = 1280, 720
HERE = Path(__file__).resolve().parent
POPPINS = HERE / "fonts" / "Poppins-Bold.ttf"
FALLBACK = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

YELLOW = (255, 222, 0)
WHITE = (255, 255, 255)
INK = (12, 10, 24)

# Family -> (hook, icon). Hooks are short, curiosity/benefit driven.
FAMILY_HOOKS = {
    "seg-01": ("SUA BIO ESTÁ ERRADA?", "profile"),
    "seg-02": ("FOTO QUE SE DESTACA", "profile"),
    "seg-03": ("NOME FÁCIL DE ACHAR", "search"),
    "seg-04": ("3 POSTS PARA FIXAR", "grid"),
    "seg-05": ("DÚVIDAS VIRAM REELS", "reels"),
    "seg-06": ("COMECE COM PERGUNTA", "reels"),
    "seg-07": ("RESULTADO PRIMEIRO!", "reels"),
    "seg-08": ("SÉRIE QUE PRENDE", "reels"),
    "seg-09": ("PEÇA PARA SEGUIR", "profile"),
    "seg-10": ("PARA QUEM É?", "chat"),
    "seg-11": ("CAPA QUE EXPLICA", "grid"),
    "seg-12": ("DESTAQUES QUE ATRAEM", "profile"),
    "seg-13": ("MOSTRE O REAL", "grid"),
    "seg-14": ("COMENTÁRIO VIRA POST", "chat"),
    "seg-15": ("STORIES QUE APRESENTAM", "reels"),
    "seg-16": ("CARROSSEL SALVÁVEL", "grid"),
    "seg-17": ("BASTIDORES COM FOCO", "reels"),
    "seg-18": ("O PÚBLICO PEDIU", "chat"),
    "seg-19": ("PRIMEIRA FRASE FORTE", "chat"),
    "seg-20": ("CONTEÚDO QUE ESPALHA", "chart"),
    "seg-21": ("DICA RÁPIDA E COMPLETA", "reels"),
    "seg-22": ("PERFIL INCONFUNDÍVEL", "grid"),
    "seg-23": ("POR QUE TE SEGUIR?", "profile"),
    "seg-24": ("REPITA O QUE DEU CERTO", "chart"),
    "seg-25": ("DE ONDE VÊM SEGUIDORES?", "chart"),
    "seg-26": ("FALE SIMPLES", "chat"),
    "seg-27": ("BOAS-VINDAS QUE CONVERTEM", "profile"),
    "seg-28": ("SEMANA PLANEJADA", "grid"),
    "seg-29": ("SEQUÊNCIA QUE PRENDE", "reels"),
    "seg-30": ("GRADE QUE ATRAI", "grid"),
}
GENERIC_HOOKS = {"MAIS SEGUIDORES NO INSTAGRAM", ""}


def font(size: int) -> ImageFont.FreeTypeFont:
    path = POPPINS if POPPINS.exists() else FALLBACK
    return ImageFont.truetype(str(path), size=size)


def hook_for(topic: dict) -> tuple[str, str]:
    family = re.sub(r"-\d{2}$", "", re.sub(r"-angle[1-5]$", "", str(topic.get("id", ""))))
    if family in FAMILY_HOOKS:
        return FAMILY_HOOKS[family]
    hook = str(topic.get("thumbnail_hook") or "").strip().upper()
    if hook in GENERIC_HOOKS or len(hook.split()) > 5:
        words = re.sub(r"^(como|o que|por que)\s+", "", str(topic.get("subject", "")), flags=re.I).split()
        hook = " ".join(words[:3]).upper().rstrip(",.:;")
    text = " ".join(str(topic.get(k, "")) for k in ("subject", "keyword", "search_keyword")).lower()
    icon = ("reels" if re.search(r"reel|vídeo|video|stories|story", text) else
            "chat" if re.search(r"direct|mensage|coment|legenda", text) else
            "chart" if re.search(r"visualiza|alcance|insight|métric|engaj|curtid", text) else
            "grid" if re.search(r"grade|carrossel|feed|post|publica", text) else "profile")
    return hook, icon


def niche_for(topic: dict) -> str:
    match = re.search(r"no perfil de (.+)$", str(topic.get("subject", "")), flags=re.I)
    return f"PERFIL DE {match.group(1).upper()}" if match else ""


def wrap(draw, text, fnt, width):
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


VIDEO_THEMES = (
    ((103, 33, 10), (223, 64, 10), (255, 169, 47)),
    ((14, 40, 111), (30, 93, 218), (64, 202, 255)),
    ((81, 17, 107), (153, 46, 190), (244, 114, 238)),
    ((4, 71, 69), (0, 136, 115), (49, 225, 166)),
    ((103, 10, 50), (203, 33, 86), (255, 126, 138)),
    ((34, 32, 101), (87, 72, 201), (151, 165, 255)),
)


def video_theme(topic):
    fallback = sum(map(ord, str(topic.get("id", ""))))
    return VIDEO_THEMES[topic.get("visual_index", fallback) % len(VIDEO_THEMES)]


def background(colors) -> Image.Image:
    img = Image.new("RGB", (TW, TH))
    px = img.load()
    c1, c2, c3 = colors
    for y in range(TH):
        for x in range(TW):
            t = (x / TW) * 0.75 + (y / TH) * 0.25
            if t < 0.5:
                k = t / 0.5
                c = tuple(int(c1[i] + (c2[i] - c1[i]) * k) for i in range(3))
            else:
                k = (t - 0.5) / 0.5
                c = tuple(int(c2[i] + (c3[i] - c2[i]) * k) for i in range(3))
            px[x, y] = c
    # dark vignette behind the text for contrast
    shade = Image.new("L", (TW, TH), 0)
    ImageDraw.Draw(shade).ellipse((-420, -260, 860, 980), fill=150)
    shade = shade.filter(ImageFilter.GaussianBlur(120))
    img = Image.composite(Image.new("RGB", (TW, TH), INK), img, shade)
    # light rays behind the phone
    rays = Image.new("L", (TW, TH), 0)
    rd = ImageDraw.Draw(rays)
    cx, cy = 1000, 360
    for i in range(14):
        a = i * math.pi * 2 / 14
        rd.polygon([(cx, cy), (cx + 1200 * math.cos(a), cy + 1200 * math.sin(a)),
                    (cx + 1200 * math.cos(a + 0.12), cy + 1200 * math.sin(a + 0.12))], fill=40)
    rays = rays.filter(ImageFilter.GaussianBlur(6))
    return Image.composite(Image.new("RGB", (TW, TH), WHITE), img, rays)


def draw_icon(d, kind, cx, cy, s, color):
    if kind == "reels":
        d.rounded_rectangle((cx - s, cy - s * 0.75, cx + s, cy + s * 0.75), radius=s * 0.3, outline=color, width=10)
        d.polygon([(cx - s * 0.3, cy - s * 0.4), (cx - s * 0.3, cy + s * 0.4), (cx + s * 0.45, cy)], fill=color)
    elif kind == "chat":
        d.rounded_rectangle((cx - s, cy - s * 0.7, cx + s, cy + s * 0.5), radius=s * 0.35, fill=color)
        d.polygon([(cx - s * 0.5, cy + s * 0.4), (cx - s * 0.7, cy + s * 0.95), (cx - s * 0.05, cy + s * 0.45)], fill=color)
        for i in (-1, 0, 1):
            d.ellipse((cx + i * s * 0.5 - 12, cy - 22, cx + i * s * 0.5 + 12, cy + 2), fill=WHITE)
    elif kind == "chart":
        heights = [0.35, 0.6, 0.85, 1.2]
        for i, h in enumerate(heights):
            x = cx - s + i * s * 0.55
            d.rounded_rectangle((x, cy + s * 0.7 - s * h, x + s * 0.38, cy + s * 0.7), radius=8, fill=color)
    elif kind == "grid":
        g = s * 0.62
        for r in range(3):
            for c in range(3):
                x, y = cx - s + c * (g + 8), cy - s + r * (g + 8)
                d.rounded_rectangle((x, y, x + g, y + g), radius=10, fill=color if (r + c) % 2 == 0 else (255, 196, 120))
    elif kind == "search":
        d.ellipse((cx - s * 0.8, cy - s * 0.8, cx + s * 0.4, cy + s * 0.4), outline=color, width=16)
        d.line((cx + s * 0.25, cy + s * 0.25, cx + s * 0.95, cy + s * 0.95), fill=color, width=22)
    else:  # profile
        d.ellipse((cx - s * 0.55, cy - s, cx + s * 0.55, cy + s * 0.1), fill=color)
        d.rounded_rectangle((cx - s, cy + s * 0.25, cx + s, cy + s * 1.0), radius=s * 0.4, fill=color)


def phone_layer(icon: str, accent) -> Image.Image:
    w, h = 400, 700
    layer = Image.new("RGBA", (w + 80, h + 80), (0, 0, 0, 0))
    shadow = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((50, 60, w + 50, h + 60), radius=60, fill=(0, 0, 0, 150))
    layer = Image.alpha_composite(layer, shadow.filter(ImageFilter.GaussianBlur(18)))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle((40, 40, w + 40, h + 40), radius=60, fill=(16, 16, 24), outline=WHITE, width=8)
    d.rounded_rectangle((62, 66, w + 18, h + 14), radius=42, fill=(250, 248, 252))
    d.rounded_rectangle((180, 78, 300, 96), radius=9, fill=(16, 16, 24))
    # profile header
    d.ellipse((90, 120, 190, 220), fill=accent)
    for i, x in enumerate((220, 300, 380)):
        d.rounded_rectangle((x - 10, 140, x + 50, 160), radius=8, fill=(40, 40, 56))
        d.rounded_rectangle((x - 10, 172, x + 50, 186), radius=7, fill=(170, 170, 185))
    d.rounded_rectangle((90, 240, 400, 290), radius=16, fill=accent)
    d.text((170, 246), "SEGUIR", font=font(30), fill=WHITE)
    draw_icon(d, icon, 245, 500, 120, accent)
    return layer


def make_click_thumbnail(topic: dict, offer_category: str, output: Path) -> None:
    colors = video_theme(topic)
    img = background(colors)
    hook, icon = hook_for(topic)

    # phone, tilted, on the right
    phone = phone_layer(icon, colors[1]).rotate(-8, resample=Image.Resampling.BICUBIC, expand=True)
    img.paste(phone, (800, -10), phone)
    d = ImageDraw.Draw(img)

    # "+ seguidores" bubble and rising arrow
    label = {"views": "+ VIEWS", "engagement": "+ CURTIDAS"}.get(offer_category, "+ SEGUIDORES")
    bf = font(40)
    bw = d.textbbox((0, 0), label, font=bf)[2] + 70
    bx, by = 790, 560
    d.rounded_rectangle((bx + 6, by + 8, bx + bw + 6, by + 88), radius=40, fill=(0, 0, 0))
    d.rounded_rectangle((bx, by, bx + bw, by + 80), radius=40, fill=(255, 48, 64), outline=WHITE, width=5)
    d.text((bx + 35, by + 10), label, font=bf, fill=WHITE)
    ax, ay = 1190, 540
    d.polygon([(ax - 40, ay), (ax + 40, ay), (ax + 40, ay - 150), (ax + 80, ay - 150), (ax, ay - 250),
               (ax - 80, ay - 150), (ax - 40, ay - 150)], fill=(40, 220, 120), outline=INK)

    # niche badge (top-left)
    niche = niche_for(topic)
    y_text = 70
    if niche:
        nf = font(30)
        nw = d.textbbox((0, 0), niche, font=nf)[2]
        d.rounded_rectangle((48, 40, 48 + nw + 44, 96), radius=28, fill=WHITE)
        d.text((70, 47), niche, font=nf, fill=INK)
        y_text = 130

    # giant hook
    max_w = 660  # keeps the hook clear of the phone and the bubble
    size = 150
    while size > 60:
        hf = font(size)
        lines = wrap(d, hook, hf, max_w)
        widest = max(d.textbbox((0, 0), line, font=hf, stroke_width=max(6, size // 14))[2] for line in lines)
        if len(lines) <= 3 and widest <= max_w + 20 and y_text + len(lines) * size * 1.02 <= 610:
            break
        size -= 6
    hf = font(size)
    lines = wrap(d, hook, hf, max_w)
    lh = int(size * 1.02)
    total_h = len(lines) * lh
    y = y_text + max(0, (560 - y_text - total_h) // 2)
    for i, line in enumerate(lines):
        color = YELLOW if i == len(lines) - 1 else WHITE
        d.text((52, y + 8), line, font=hf, fill=(0, 0, 0), stroke_width=max(6, size // 14), stroke_fill=(0, 0, 0))
        d.text((48, y), line, font=hf, fill=color, stroke_width=max(6, size // 14), stroke_fill=INK)
        y += lh

    # money keyword strip (bottom-left; bottom-right stays free for the duration badge)
    kf = font(34)
    kw = "SEGUIDORES INSTAGRAM"
    kwid = d.textbbox((0, 0), kw, font=kf)[2]
    d.rounded_rectangle((48, 628, 48 + kwid + 50, 690), radius=14, fill=YELLOW)
    d.text((73, 634), kw, font=kf, fill=INK)
    img.save(output, "JPEG", quality=92, optimize=True)
    if output.stat().st_size > 2_000_000:  # YouTube limit
        img.save(output, "JPEG", quality=80, optimize=True)
