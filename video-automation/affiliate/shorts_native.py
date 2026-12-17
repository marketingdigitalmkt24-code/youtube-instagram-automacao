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
            blocks.append(_text_block(seg["show"].upper(), 86, YELLOW, width=880, max_lines=4))
        elif seg["kind"] == "step":
            blocks.append(_text_block(seg["show"], 80, WHITE, width=880, max_lines=4, stroke=7))
        elif seg["kind"] == "steps":
            blocks.append(_text_block("FAZ ASSIM:", 84, YELLOW, max_lines=1))
        else:
            blocks.append(_text_block(seg["show"], 104, YELLOW, max_lines=2))
    tag = _text_block("AGÊNCIA MKT INSTAGRAM", 34, WHITE, stroke=0, max_lines=1)
    rows = {i: [_text_block(step, 82, WHITE, width=W - 300, stroke=7, max_lines=3) for step in seg["show"]]
            for i, seg in enumerate(segs) if seg["kind"] == "steps"}
    disclaimer = _text_block(DISCLAIMER, 34, WHITE, stroke=3, max_lines=1)
    fast = any(seg.get("note") or seg["kind"] == "steps" for seg in segs)
    actions = [s["show"] for s in segs if s["kind"]=="step"] or next((s["show"] for s in segs if s["kind"]=="steps"), ["Instagram"])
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
        if seg["kind"] in ("hook", "step", "steps"):
            from demo_scenes import board
            p = min(.999, tl / max(.01, durations[idx]))
            hook = seg["kind"] == "hook"
            n = max(0, idx-1)
            if seg["kind"] == "steps":
                pos = p * len(seg["show"])
                n, p = int(pos), pos-int(pos)
                shown = rows[idx][n]
            elif hook:
                n = 0 if "cancelar-envio" in str(topic.get("id")) else (len(actions)-1 if int(topic.get("visual_index") or 0)%2 else 0)
            label = (seg.get("badge") or "VEJA COMO") if hook else f"PASSO {n+1} DE {len(actions)}"

            # Alternate between demonstration-first and headline-first layouts.
            layout = int(topic.get("visual_index") or sum(str(topic.get("id","")).encode())) % 3
            if not hook and layout==1:
                label = ["PRIMEIRO","DEPOIS","POR ÚLTIMO"][min(n,2)]
            elif not hook and layout==2:
                label = f"{n+1:02} / {len(actions):02}"
            elif hook:
                label = [label,"NA PRÁTICA","SIMULAÇÃO"][layout]
            d.text((520,242),label,font=_font(48),anchor="mm",fill=WHITE,stroke_width=3,stroke_fill=DARK)
            top = [810,325,768][layout]
            center = [540,1250,520][layout]
            frame.alpha_composite(shown, ((1040-shown.width)//2, center-shown.height//2))
            panel = board(topic, actions[n], n, p)
            if layout==1:
                # Fill the upper stage with a close-up, then pull out to the full action.
                k=1+.13*max(0,1-p*3)
                panel=panel.resize((int(840*k),int(640*k)),Image.LANCZOS)
            if layout==2:
                panel=panel.resize((920,701),Image.LANCZOS)
            shift=int(95*max(0,1-p*6)**2)
            frame.alpha_composite(panel, ((1040-panel.width)//2+shift*(-1 if n%2 else 1),top))
            for j in range(len(actions)):
                x = 520 + (j-(len(actions)-1)/2)*130
                d.rounded_rectangle((x-52,1500,x+52,1518),9,YELLOW if j==n else WHITE)
        elif topic.get("referral"):
            frame.alpha_composite(shown, ((W - shown.width) // 2, 350))
            for line, size, y in (("agenciamkt.top/indique", 70, 780), ("1 recompensa por compra válida", 50, 1040),
                                  ("Perfil público • Sem autoindicação", 46, 1190), ("Confira as regras no site", 52, 1410)):
                card = _text_block(line, size, WHITE, stroke=5, max_lines=2)
                frame.alpha_composite(card, ((W - card.width) // 2, y))
        else:
            frame.alpha_composite(shown, ((W - shown.width) // 2, 300))
            if fast:
                frame.alpha_composite(disclaimer, ((W - disclaimer.width) // 2, 1450))
            variant=int(topic.get("visual_index") or 0)%3
            if variant:
                from demo_scenes import board
                recap=board(topic,actions[-1],len(actions)-1,.99).resize((630,480),Image.LANCZOS)
                frame.alpha_composite(recap,(207,570))
            else:
                for k,pill in enumerate(pills):
                    x=208+int(920*max(0,1-(tl-.11*k)*4)**2)
                    y=600+k*144
                    d.rounded_rectangle((x,y,x+638,y+112),radius=56,fill=WHITE)
                    frame.alpha_composite(pill,(x+(638-pill.width)//2,y+(112-pill.height)//2))
            frame.alpha_composite(link,((1040-link.width)//2,1100))
            frame.alpha_composite(channel,((1040-channel.width)//2,1260))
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


def timed_segments(topic, platform="youtube"):
    result = []
    for segment in segments_for(topic, platform):
        if segment["kind"] == "steps":
            for n, step in enumerate(segment["show"], 1):
                result.append(dict(kind="step", n=n, show=step, say=step.rstrip(".")+"."))
        else:
            result.append(segment)
    if not topic.get("referral") and result[-1].get("note"):
        variant=int(topic.get("visual_index") or 0)%3
        if variant:
            destination={"youtube":"no link do canal","instagram":"no link da bio","facebook":"no link da descrição"}[platform]
            phrase=["","Salve o passo a passo.","Teste no seu perfil."][variant]
            result[-1].update(show=phrase.upper(),say=f"{phrase} Veja os serviços da Agência MKT {destination}.")
    return result


def make_native_short(topic: dict, tts, audio: Path, subtitles: Path, video: Path,
                      facebook_video: Path | None = None, instagram_video: Path | None = None) -> dict:
    """Gera áudio, legenda e MP4 do Short nativo (YouTube) e, se pedido, a versão do
    Facebook, igual mas com o final "clica no link da descrição"."""
    cache: dict = {}
    fast = short_mode() == "fast" and not topic.get("referral")
    min_total = 8.6 if fast else 0.0
    previous_rate = os.environ.get("AFFILIATE_TTS_RATE")
    if fast:  # ritmo um pouco mais rápido para caber em ~10 s
        os.environ["AFFILIATE_TTS_RATE"] = os.getenv("SHORT_TTS_RATE", "+6%")
    segs = timed_segments(topic)
    engine, durations = make_audio(segs, audio, tts, cache, min_total)
    write_srt(segs, durations, subtitles)
    total = render(segs, durations, audio, video, topic)
    info = {"audio_engine": engine, "duration": total, "segments": segs,
            "narration": narration_text(segs), "hook": segs[0]["say"]}
    if facebook_video is not None:
        fb_segs = timed_segments(topic, "facebook")
        fb_audio = facebook_video.with_suffix(".mp3")
        _, fb_durations = make_audio(fb_segs, fb_audio, tts, cache, min_total)
        render(fb_segs, fb_durations, fb_audio, facebook_video, topic, platform="facebook")
        info["facebook_video"] = str(facebook_video)
        info["facebook_narration"] = narration_text(fb_segs)
    if instagram_video is not None:  # Reel do Instagram: final "toca no link da bio"
        ig_segs = timed_segments(topic, "instagram")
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
