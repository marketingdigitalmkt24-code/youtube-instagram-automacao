#!/usr/bin/env python3
"""Horários diários dinâmicos do canal (somente biblioteca padrão).

Cada dia recebe 10 horários próprios, intercalados com os dos outros dias e
puxados para as faixas que mais rendem visualizações no canal:

* a revisão de desempenho (``seo/seo_performance_review.py``) mede as
  visualizações/dia por hora de publicação e grava ``seo/schedule-instagram.json``
  com ``hour_scores`` e os planos já congelados de ontem, hoje e amanhã;
* ``times_for(data)`` devolve o plano congelado do dia ou, se ainda não existe,
  calcula o mesmo plano de forma determinística (mesmos dados -> mesmos horários),
  então o publicador, o monitor e o relógio sempre concordam;
* 2 dos 10 horários são de exploração (faixas pouco testadas), para o
  aprendizado continuar e o canal não ficar preso a uma única faixa.

A idempotência continua por data+número do horário (slot 1..10, em ordem
crescente de hora), então mudar o horário nunca publica dois vídeos no mesmo slot.

Uso: python schedule_plan.py [AAAA-MM-DD]   (mostra o plano do dia)
"""
from __future__ import annotations

import json
import os
import random
import sys
from datetime import date as Date, timedelta
from pathlib import Path

PLAN_FILE = Path(__file__).resolve().parents[1] / "seo" / "schedule-instagram.json"
SLOTS = 10
FIRST_MINUTE = 7 * 60 + 30   # 07:30
LAST_MINUTE = 22 * 60 + 45   # 22:45
STEP = 15
MIN_GAP = 70                 # minutos entre dois vídeos do mesmo dia
EXPLORE = 2                  # horários de exploração por dia
# Prior para o público brasileiro antes de haver dados do canal
# (almoço e noite rendem mais; madrugada/início da manhã menos).
PRIOR = {7: 0.55, 8: 0.7, 9: 0.8, 10: 0.9, 11: 1.0, 12: 1.2, 13: 1.15, 14: 0.95,
         15: 0.95, 16: 1.0, 17: 1.1, 18: 1.3, 19: 1.45, 20: 1.5, 21: 1.4, 22: 1.15}
FALLBACK = [(8, 30), (10, 0), (11, 30), (13, 0), (14, 30), (16, 0), (17, 30), (19, 0), (20, 30), (22, 0)]


def load(path: Path = PLAN_FILE) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def hour_weight(hour: int, hour_scores: dict) -> float:
    lift = float(hour_scores.get(str(hour), 0.0) or 0.0)
    return PRIOR.get(hour, 0.5) * (2 ** max(-1.5, min(1.5, lift)))


def build_plan(day: str, hour_scores: dict | None = None) -> list[tuple[int, int]]:
    """10 horários crescentes para o dia; determinístico por (dia, hour_scores)."""
    hour_scores = hour_scores or {}
    rng = random.Random(f"agencia-mkt-instagram-{day}")
    candidates = list(range(FIRST_MINUTE, LAST_MINUTE + 1, STEP))
    for gap in (MIN_GAP, 60, 45, 30):
        chosen: list[int] = []
        for index in range(SLOTS):
            free = [m for m in candidates if all(abs(m - c) >= gap for c in chosen)]
            if not free:
                break
            if index < SLOTS - EXPLORE:
                weights = [hour_weight(m // 60, hour_scores) ** 2 for m in free]
            else:
                weights = [1.0] * len(free)   # exploração: qualquer faixa livre
            chosen.append(rng.choices(free, weights=weights, k=1)[0])
        if len(chosen) == SLOTS:
            return [(m // 60, m % 60) for m in sorted(chosen)]
    return list(FALLBACK)


def times_for(day: str, path: Path = PLAN_FILE) -> list[tuple[int, int]]:
    data = load(path)
    frozen = data.get("plans", {}).get(day)
    if frozen and len(frozen) == SLOTS:
        return [tuple(int(x) for x in hhmm.split(":")) for hhmm in frozen]
    return build_plan(day, data.get("hour_scores", {}))


SHORT_SLOTS = (21, 22, 23)
SHORTS_PER_DAY = max(0, min(len(SHORT_SLOTS), int(os.getenv("INSTAGRAM_SHORTS_PER_DAY", "3"))))


def short_times_for(day: str, path: Path = PLAN_FILE) -> list[tuple[int, int, int]]:
    """Shorts no meio das maiores pausas entre os vídeos longos do dia: (slot, hora, minuto).

    Derivado do plano congelado do dia, então é estável; slots 21.. em ordem cronológica.
    """
    if SHORTS_PER_DAY == 0:
        return []
    minutes = [h * 60 + m for h, m in times_for(day, path)]
    gaps = sorted(((b - a, a, b) for a, b in zip(minutes, minutes[1:]) if b - a >= 50), reverse=True)
    picks = sorted(5 * round(((a + b) / 2) / 5) for _gap, a, b in gaps[:SHORTS_PER_DAY])
    return [(SHORT_SLOTS[i], m // 60, m % 60) for i, m in enumerate(picks)]


def freeze_plans(data: dict, today: str, new_scores: dict) -> dict:
    """Congela ontem/hoje com os dados antigos e calcula amanhã com os novos."""
    old_scores = data.get("hour_scores", {})
    plans = dict(data.get("plans", {}))
    base = Date.fromisoformat(today)
    for offset in (-1, 0):
        day = (base + timedelta(days=offset)).isoformat()
        plans.setdefault(day, [f"{h:02d}:{m:02d}" for h, m in build_plan(day, old_scores)])
    for offset in (1, 2):
        day = (base + timedelta(days=offset)).isoformat()
        plans[day] = [f"{h:02d}:{m:02d}" for h, m in build_plan(day, new_scores)]
    keep_from = (base - timedelta(days=14)).isoformat()
    data = dict(data)
    data["plans"] = {d: plans[d] for d in sorted(plans) if d >= keep_from}
    data["hour_scores"] = new_scores
    return data


if __name__ == "__main__":
    from datetime import datetime
    from zoneinfo import ZoneInfo
    day = sys.argv[1] if len(sys.argv) > 1 else datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()
    print(day, "vídeos:", " ".join(f"{h:02d}:{m:02d}" for h, m in times_for(day)),
          "| shorts:", " ".join(f"{h:02d}:{m:02d}" for _s, h, m in short_times_for(day)))
