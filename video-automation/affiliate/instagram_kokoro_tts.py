#!/usr/bin/env python3
"""Brazilian Portuguese Kokoro-ONNX narration with broadcast-style mastering.

Model: hexgrad/Kokoro-82M (Apache-2.0); runtime: kokoro-onnx (MIT).
The Edge TTS engine remains available as a controlled fallback.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import tempfile
import urllib.request
from pathlib import Path

import numpy as np

MODEL_DIR = Path(os.getenv("KOKORO_MODEL_DIR", str(Path.home() / ".cache" / "instagram-kokoro"))).expanduser()
MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = {
    "kokoro-v1.0.onnx": (
        "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
    ),
    "voices-v1.0.bin": (
        "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
    ),
}
VOICE = os.getenv("AFFILIATE_KOKORO_VOICE", "pf_dora")
SPEEDS = (0.98, 1.0, 0.97, 1.01, 0.99)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_models() -> tuple[Path, Path]:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, (expected_hash,) in FILES.items():
        target = MODEL_DIR / filename
        if not target.exists() or _sha256(target) != expected_hash:
            partial = target.with_suffix(target.suffix + ".part")
            url = MODEL_URL + filename
            print(f"KOKORO_MODEL_DOWNLOAD: {url}")
            urllib.request.urlretrieve(url, partial)
            actual = _sha256(partial)
            if actual != expected_hash:
                partial.unlink(missing_ok=True)
                raise RuntimeError(f"Hash inválido no modelo Kokoro {filename}: {actual}")
            partial.replace(target)
        paths.append(target)
    return paths[0], paths[1]


def _normalize(text: str) -> str:
    # Speak common channel terms naturally in Brazilian Portuguese.
    replacements = {
        "Instagram": "Instagram",
        "Reels": "Ríls",
        "Stories": "Stóries",
        "SEO": "ésse é ó",
        "CTA": "cê tê á",
        "YouTube": "Iú Tubi",
        "Kokoro": "Cocôro",
    }
    for source, spoken in replacements.items():
        text = re.sub(rf"(?<!\w){re.escape(source)}(?!\w)", spoken, text, flags=re.I)
    # Expand percentages and simple standalone integers; leave IDs/URLs untouched.
    def number(match):
        value = int(match.group(1))
        if value == 0:
            return "zero"
        if value < 20:
            words = ["zero", "um", "dois", "três", "quatro", "cinco", "seis", "sete",
                     "oito", "nove", "dez", "onze", "doze", "treze", "catorze",
                     "quinze", "dezesseis", "dezessete", "dezoito", "dezenove"]
            return words[value]
        try:
            from num2words import num2words
            return num2words(value, lang="pt_BR")
        except Exception:
            return match.group(0)
    text = re.sub(r"(?<![\w/])([0-9]{1,3})\s*%", lambda m: number(m) + " por cento", text)
    text = re.sub(r"(?<![\w/])([0-9]{1,3})(?![\w/])", number, text)
    return re.sub(r"\s+", " ", text).strip()


MASTER_CHAIN = (
    "highpass=f=75,deesser=i=0.25:m=0.35:f=0.5,"
    "equalizer=f=250:t=q:w=1:g=-1.5,equalizer=f=2800:t=q:w=1:g=1.5,"
    "acompressor=threshold=-20dB:ratio=2.5:attack=8:release=120:makeup=2"
)


def master_to_mp3(source: Path, output_mp3: Path, sample_rate: int = 24000) -> None:
    """Voice mastering shared by every TTS engine: EQ, de-esser, gentle compression
    and two-pass loudness normalization to -16 LUFS (spoken-word YouTube level)."""
    import json
    measure = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(source), "-af",
         MASTER_CHAIN + ",loudnorm=I=-16:TP=-1.5:LRA=9:print_format=json",
         "-f", "null", "-"], capture_output=True, text=True, check=True,
    ).stderr
    stats = json.loads(re.findall(r"\{[^{}]*\}", measure)[-1])
    filt = (
        MASTER_CHAIN + ",loudnorm=I=-16:TP=-1.5:LRA=9:linear=true:"
        f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
        f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
        f"offset={stats['target_offset']}"
    )
    output_mp3.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(source),
         "-af", filt, "-ar", str(sample_rate), "-ac", "1", "-c:a", "libmp3lame",
         "-b:a", "192k", str(output_mp3)], check=True,
    )


def synthesize(text: str, output_mp3: Path) -> str:
    from kokoro_onnx import Kokoro

    model_path, voices_path = ensure_models()
    engine = Kokoro(str(model_path), str(voices_path))
    voice_style = engine.get_voice_style(VOICE)
    normalized = _normalize(text)
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", normalized) if part.strip()]
    if not sentences:
        raise RuntimeError("Texto vazio para narração Kokoro.")
    chunks = []
    sample_rate = 24000
    for index, sentence in enumerate(sentences):
        phonemes = engine.tokenizer.phonemize(sentence, "pt-br")
        audio, sample_rate = engine.create(
            phonemes,
            voice=voice_style,
            speed=SPEEDS[index % len(SPEEDS)],
            lang="pt-br",
            is_phonemes=True,
            sentence_pause=0,
            clause_pause=0.12,
        )
        chunks.append(np.asarray(audio, dtype=np.float32))
        if index != len(sentences) - 1:
            chunks.append(np.zeros(int(sample_rate * (0.38 if sentence.endswith((".", "!", "?")) else 0.22)), dtype=np.float32))
    waveform = np.concatenate(chunks)
    output_mp3.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp_dir:
        raw = Path(temp_dir) / "kokoro-raw.wav"
        import soundfile as sf
        sf.write(raw, np.clip(waveform, -1.0, 1.0), sample_rate)
        master_to_mp3(raw, output_mp3)
    return f"kokoro-onnx:{VOICE}; loudnorm=-16LUFS; de-esser; EQ; frase-a-frase"


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--text", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    print(synthesize(args.text, Path(args.output)))
