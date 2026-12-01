#!/usr/bin/env python3
"""Pesquisa as dúvidas e problemas reais que as pessoas digitam no YouTube sobre Instagram.

Usa o autocomplete do YouTube (pt-BR) com sementes de problema ("instagram não...",
"reels não...", "como recuperar..."). O resultado orienta a curadoria do catálogo
``instagram_topics.json`` (campo ``real_problem``). Não publica nada.

Uso: python research_real_problems.py --output video-automation/output/pesquisa
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from youtube_agent_research import _autocomplete  # noqa: E402

SEEDS = [
    "instagram não", "instagram não está", "instagram não deixa", "instagram não aparece",
    "instagram travou", "instagram bloqueou", "instagram caiu", "instagram sumiu",
    "reels não", "reels com poucas", "reels sem", "stories não", "story não aparece",
    "como recuperar instagram", "como recuperar conta", "conta do instagram",
    "por que meu instagram", "por que meus reels", "por que o instagram",
    "como resolver instagram", "erro instagram", "instagram ação bloqueada",
    "como colocar no instagram", "como ativar instagram", "como mudar instagram",
    "como ganhar seguidores", "perdi seguidores", "seguidores caindo", "alcance instagram",
    "música instagram", "link na bio", "link no story", "conta profissional instagram",
    "agendar post instagram", "colab instagram", "hackearam meu instagram",
    "instagram shadowban", "instagram engajamento caiu", "instagram não entrega",
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="video-automation/output/pesquisa")
    args = parser.parse_args()
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    by_seed, counter = {}, collections.Counter()
    for seed in SEEDS:
        try:
            suggestions = _autocomplete(seed)
        except Exception as exc:  # um seed falhar não derruba a pesquisa
            suggestions = [f"ERRO: {type(exc).__name__}"]
        by_seed[seed] = suggestions
        counter.update(s for s in suggestions if not s.startswith("ERRO"))
        print(f"{seed}: {len(suggestions)}")
    (out / "problemas-reais.json").write_text(json.dumps(by_seed, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = [f"## {seed}\n" + "\n".join(f"- {s}" for s in items) for seed, items in by_seed.items()]
    (out / "problemas-reais.md").write_text("\n\n".join(lines) + "\n", encoding="utf-8")
    print(f"REAL_PROBLEM_RESEARCH_OK: {sum(len(v) for v in by_seed.values())} sugestões")


if __name__ == "__main__":
    main()
