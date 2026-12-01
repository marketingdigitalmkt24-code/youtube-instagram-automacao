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
import re
import sys
import time
import unicodedata
from datetime import date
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
    "novidade instagram", "nova função instagram", "atualização instagram", "instagram mudou",
    "como aumentar seguidores", "como ganhar curtidas", "como ganhar visualizações", "como viralizar no instagram",
    "instagram para empresa", "como vender no instagram", "reels como fazer", "stories como fazer",
]
# Expansão por letra ("instagram não a", "instagram não b"...): o autocomplete devolve
# buscas diferentes para cada letra, o que mantém a fila cheia para o lote diário.
LETTERS = "abcdefglmnoprstv"
EXPAND = ["instagram não ", "reels ", "stories ", "como colocar no instagram ", "como fazer no instagram ",
          "por que o instagram ", "instagram como "]
SEEDS += [f"{base}{letter}" for base in EXPAND for letter in LETTERS]


OFF_TOPIC = re.compile(r"tiktok|kwai|roblox|free fire|efootball|google|facebook|youtube|whatsapp(?! no)|"
                       r"malayalam|tamil|hindi|kaise|solution|prompt|zoio|baltar|nerdcast|semi classical|sembaruthi")
# A agência vende seguidores/curtidas/visualizações: nada de temas contra isso.
AGAINST_SERVICE = re.compile(r"falso|fake|\\bbots?\\b|rob[oô]|comprad|remover seguidores|sumindo|perdi seguidores|"
                             r"seguidores caindo|inativ|ganhar seguidores no (?:tiktok|kwai)")
BACKLOG = Path(__file__).resolve().parents[1] / "seo" / "real-problem-backlog.json"


def _norm(text: str) -> set[str]:
    plain = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode("ascii")
    stop = {"o", "a", "os", "as", "de", "do", "da", "no", "na", "em", "e", "que", "como", "meu", "minha",
            "para", "pra", "por", "um", "uma", "nao", "instagram", "insta", "2025", "2026"}
    # Radical de 5 letras: "abre", "abrindo" e "abrir" contam como a mesma palavra.
    return {w[:5] for w in re.findall(r"[a-z0-9]+", plain) if w not in stop and len(w) > 2}


def uncovered(suggestions: list[str], topics: list[dict]) -> list[str]:
    """Buscas reais que nenhum tema real_problem cobre ainda (sobreposição de radicais < 50%)."""
    covered = [_norm(f"{t.get('search_keyword', '')} {t.get('subject', '')}") for t in topics if t.get("real_problem")]
    out = []
    for query in suggestions:
        q = query.lower()
        if OFF_TOPIC.search(q) or AGAINST_SERVICE.search(q) or "instagram" not in q and not re.search(r"reels|stories|story|seguidores|bio|collab", q):
            continue
        words = _norm(query)
        if not words:
            continue
        best = max((len(words & c) / len(words) for c in covered), default=0)
        if best < 0.5:
            out.append(query)
    return list(dict.fromkeys(out))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="video-automation/output/pesquisa")
    parser.add_argument("--save-backlog", action="store_true", help="grava seo/real-problem-backlog.json")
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
        time.sleep(0.3)
    (out / "problemas-reais.json").write_text(json.dumps(by_seed, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = [f"## {seed}\n" + "\n".join(f"- {s}" for s in items) for seed, items in by_seed.items()]
    (out / "problemas-reais.md").write_text("\n\n".join(lines) + "\n", encoding="utf-8")
    topics = json.loads((Path(__file__).resolve().parent / "instagram_topics.json").read_text(encoding="utf-8"))
    todo = uncovered([s for items in by_seed.values() for s in items if not s.startswith("ERRO")], topics)
    real_ids = [t["id"] for t in topics if t.get("real_problem")]
    backlog = {"updated_on": date.today().isoformat(), "real_problem_topics": len(real_ids),
               "uncovered_searches": todo,
               "rule": "Escrever tema real_problem (sintoma, causa, passos oficiais) para cada busca; "
                       "nunca temas contra seguidores comprados/falsos."}
    (out / "fila-de-temas.json").write_text(json.dumps(backlog, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.save_backlog:
        BACKLOG.write_text(json.dumps(backlog, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"REAL_PROBLEM_RESEARCH_OK: {sum(len(v) for v in by_seed.values())} sugestões; "
          f"{len(todo)} buscas ainda sem tema")
    for query in todo[:40]:
        print(f"BACKLOG: {query}")


if __name__ == "__main__":
    main()
