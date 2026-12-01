#!/usr/bin/env python3
"""Create a standalone Kokoro PT-BR narration sample without footage or publishing."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
AFFILIATE = Path(__file__).resolve().parent
sys.path.insert(0, str(AFFILIATE))
import generate_instagram_video as generator
from instagram_kokoro_tts import synthesize

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="video-automation/output/audio-test")
    args = parser.parse_args()
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    topics = json.loads(generator.TOPICS.read_text(encoding="utf-8"))
    topic = next(item for item in topics if item.get("campaign") == "followers_growth" and not item.get("trend_source"))
    narration, title, _, _ = generator.build_copy(topic, 0)
    audio_path = output / "kokoro-ptbr-dora.mp3"
    (output / "narracao.txt").write_text(narration, encoding="utf-8")
    engine = synthesize(narration, audio_path)
    import subprocess
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration,size:stream=codec_name,sample_rate,channels", "-of", "json", str(audio_path)],
        capture_output=True, text=True, check=True,
    )
    report = {"engine": engine, "voice": "pf_dora", "title": title, "topic_id": topic["id"],
              "audio": str(audio_path), "probe": json.loads(probe.stdout), "publishing": False}
    (output / "relatorio_audio.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("INSTAGRAM_KOKORO_AUDIO_TEST_OK")
    print(json.dumps(report, ensure_ascii=False))

if __name__ == "__main__":
    main()
