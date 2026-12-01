#!/usr/bin/env python3
"""Amostras de narração para comparar vozes (sem vídeo e sem publicar).

Gera o mesmo roteiro com as vozes neurais PT-BR candidatas e com o Kokoro antigo,
para ouvir lado a lado. Falha se a voz neural principal não funcionar.
"""
from __future__ import annotations
import argparse, json, subprocess, sys
from pathlib import Path
AFFILIATE = Path(__file__).resolve().parent
sys.path.insert(0, str(AFFILIATE))
import generate_instagram_video as generator
import human_voice

VOICES = ["pt-BR-ThalitaMultilingualNeural", "pt-BR-FranciscaNeural", "pt-BR-AntonioNeural"]


def probe(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration,size:stream=codec_name,sample_rate,channels",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="video-automation/output/audio-test")
    args = parser.parse_args()
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    topics = json.loads(generator.TOPICS.read_text(encoding="utf-8"))
    topic = next(item for item in topics if item.get("campaign") == "followers_growth" and not item.get("trend_source"))
    narration, title, _, _ = generator.build_copy(topic, 0)
    (output / "narracao.txt").write_text(narration, encoding="utf-8")
    report = {"title": title, "topic_id": topic["id"], "samples": [], "publishing": False}
    for index, voice in enumerate(VOICES, start=1):
        path = output / f"{index}-{voice}.mp3"
        engine = human_voice.synthesize(narration, path, voice=voice)
        if not engine.startswith(f"edge-neural:{voice}"):
            raise RuntimeError(f"Voz {voice} não foi usada: {engine}")
        report["samples"].append({"voice": voice, "engine": engine, "audio": str(path), "probe": probe(path)})
    try:
        from instagram_kokoro_tts import synthesize as kokoro
        path = output / "9-kokoro-antiga.mp3"
        report["samples"].append({"voice": "kokoro pf_dora (antiga)", "engine": kokoro(narration, path), "audio": str(path)})
    except Exception as exc:  # comparação apenas; não bloqueia o teste
        report["kokoro_error"] = f"{type(exc).__name__}: {exc}"
    (output / "relatorio_audio.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("INSTAGRAM_VOICE_SAMPLES_OK")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
