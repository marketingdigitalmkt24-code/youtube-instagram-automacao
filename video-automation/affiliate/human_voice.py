#!/usr/bin/env python3
"""Narração com voz neural natural (Microsoft Edge TTS, PT-BR) + masterização.

Por que não Kokoro: o Kokoro PT-BR fala a partir de fonemas do espeak, por isso
soa robótico. As vozes neurais da Microsoft têm entonação de pessoa real e são
gratuitas via edge-tts. A voz e o ritmo vêm do ambiente:

  AFFILIATE_TTS_VOICE  (padrão pt-BR-ThalitaMultilingualNeural)
  AFFILIATE_TTS_RATE   (padrão +4%: ritmo de conversa, sem pressa)
  AFFILIATE_TTS_PITCH  (padrão +0Hz)

Se a voz principal falhar, tenta pt-BR-FranciscaNeural; o chamador ainda pode
cair no Kokoro como último recurso.
"""
from __future__ import annotations

import asyncio
import os
import re
import tempfile
from pathlib import Path

DEFAULT_VOICE = "pt-BR-ThalitaMultilingualNeural"
BACKUP_VOICE = "pt-BR-FranciscaNeural"

# Pronúncia: só o que a voz neural costuma errar em PT-BR.
SPOKEN = {
    "Reels": "Ríls",
    "Stories": "Stóris",
    "Direct": "Dáirect",
    "CTA": "chamada para ação",
    "SEO": "ésse é ó",
}


def spoken_text(text: str) -> str:
    for source, spoken in SPOKEN.items():
        text = re.sub(rf"(?<!\w){re.escape(source)}(?!\w)", spoken, text)
    # Dois-pontos viram pausa curta natural; reticências e travessões ficam como estão.
    text = re.sub(r"\s*:\s+", ", ", text)
    return re.sub(r"\s+", " ", text).strip()


async def _edge(text: str, voice: str, rate: str, pitch: str, output: Path) -> None:
    import edge_tts
    await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(str(output))


def synthesize(text: str, output_mp3: Path, voice: str | None = None) -> str:
    from instagram_kokoro_tts import master_to_mp3

    rate = os.getenv("AFFILIATE_TTS_RATE", "+4%")
    pitch = os.getenv("AFFILIATE_TTS_PITCH", "+0Hz")
    voices = [voice or os.getenv("AFFILIATE_TTS_VOICE", "").strip() or DEFAULT_VOICE]
    if BACKUP_VOICE not in voices:
        voices.append(BACKUP_VOICE)
    spoken = spoken_text(text)
    errors = []
    for name in voices:
        with tempfile.TemporaryDirectory() as temp_dir:
            raw = Path(temp_dir) / "edge-raw.mp3"
            for attempt in range(3):
                try:
                    asyncio.run(_edge(spoken, name, rate, pitch, raw))
                    if raw.is_file() and raw.stat().st_size > 5_000:
                        master_to_mp3(raw, output_mp3)
                        return f"edge-neural:{name}; rate={rate}; loudnorm=-16LUFS; de-esser; EQ; compressor"
                except Exception as exc:  # rede/serviço instável: tenta de novo
                    errors.append(f"{name}#{attempt + 1}: {type(exc).__name__}: {exc}")
    raise RuntimeError("Voz neural indisponível: " + " | ".join(errors[-3:]))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--text", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--voice")
    args = parser.parse_args()
    print(synthesize(args.text, Path(args.output), args.voice))
