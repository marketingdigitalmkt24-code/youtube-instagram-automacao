#!/usr/bin/env python3
"""Horários diários dinâmicos do canal (somente biblioteca padrão).

Cada dia recebe horários próprios (2 vídeos + uma quantidade de Shorts que muda
a cada dia, ver ``shorts_count_for``), intercalados com os dos outros dias e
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
# 2 vídeos horizontais + 13 Shorts por dia (configurável). Os Shorts trazem quase
# todo o alcance; os 2 vídeos ficam nos melhores horários e servem de destino
# clicável (link na descrição) para quem chega pelos Shorts.
SLOTS = max(1, int(os.getenv("INSTAGRAM_LONGS_PER_DAY", "2")))
SHORT_SLOTS = tuple(range(21, 36))
SHORTS_PER_DAY = max(0, min(len(SHORT_SLOTS), int(os.getenv("INSTAGRAM_SHORTS_PER_DAY", "13"))))
# Quantidade de Shorts variável por dia (padrão): cada dia publica um número diferente
# entre SHORTS_MIN e SHORTS_MAX (nunca igual ao dia anterior) e a revisão diária mede
# quantas visualizações os vídeos de cada dia somaram em ~2 dias (``volume_log``).
# Com os dados, a quantidade que rende mais visualizações no dia ganha mais vezes,
# mas as outras continuam sendo testadas. INSTAGRAM_VOLUME_MODE=fixed volta para
# SHORTS_PER_DAY todos os dias.
VOLUME_MODE = os.getenv("INSTAGRAM_VOLUME_MODE", "auto").strip().lower()
SHORTS_MIN = max(0, min(len(SHORT_SLOTS), int(os.getenv("INSTAGRAM_SHORTS_MIN", "9"))))
SHORTS_MAX = max(SHORTS_MIN, min(len(SHORT_SLOTS), int(os.getenv("INSTAGRAM_SHORTS_MAX", "13"))))
# Máximo 13: em 12/12/2026 a cota diária da API do YouTube acabou com 15 Shorts
# planejados (+ legendas). Subir só depois de ampliar a cota no Google Cloud.
VOLUME_EXPLORE = 0.3         # chance de testar outra quantidade mesmo com uma campeã
VOLUME_AGE_DAYS = (2, 3)     # mede o dia D quando ele tem 2–3 dias (mesma idade para todos)
FIRST_MINUTE = 7 * 60 + 30   # 07:30
LAST_MINUTE = 22 * 60 + 45   # 22:45
STEP = 15
MIN_GAP = 45                 # minutos entre duas publicações quaisquer do dia
EXPLORE = 3                  # horários de exploração por dia (faixas pouco testadas)
# Prior para o público brasileiro antes de haver dados do canal
# (almoço e noite rendem mais; madrugada/início da manhã menos).
PRIOR = {7: 0.55, 8: 0.7, 9: 0.8, 10: 0.9, 11: 1.0, 12: 1.2, 13: 1.15, 14: 0.95,
         15: 0.95, 16: 1.0, 17: 1.1, 18: 1.3, 19: 1.45, 20: 1.5, 21: 1.4, 22: 1.15}
FALLBACK = [(8, 30), (12, 0), (15, 0), (19, 0), (21, 0)]


def load(path: Path = PLAN_FILE) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def hour_weight(hour: int, hour_scores: dict) -> float:
    lift = float(hour_scores.get(str(hour), 0.0) or 0.0)
    return PRIOR.get(hour, 0.5) * (2 ** max(-1.5, min(1.5, lift)))


LONG_GAP = 180  # minutos mínimos entre os vídeos longos do dia


def build_day(day: str, hour_scores: dict | None = None,
              shorts: int | None = None) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """(vídeos, shorts) do dia, em ordem; determinístico por (dia, hour_scores).

    Sorteia SLOTS + SHORTS_PER_DAY horários puxados para as melhores horas (com
    exploração) e entrega aos vídeos longos os horários de melhor peso, um em cada
    trecho do dia; os demais são Shorts.
    """
    hour_scores = hour_scores or {}
    shorts_count = SHORTS_PER_DAY if shorts is None else max(0, min(len(SHORT_SLOTS), int(shorts)))
    total = SLOTS + shorts_count
    rng = random.Random(f"agencia-mkt-instagram-{day}")
    candidates = list(range(FIRST_MINUTE, LAST_MINUTE + 1, STEP))
    chosen: list[int] = []
    for gap in (MIN_GAP, 40, 30, 15):
        chosen = []
        for index in range(total):
            free = [m for m in candidates if all(abs(m - c) >= gap for c in chosen)]
            if not free:
                break
            weights = ([hour_weight(m // 60, hour_scores) ** 2 for m in free]
                       if index < total - EXPLORE else [1.0] * len(free))
            chosen.append(rng.choices(free, weights=weights, k=1)[0])
        if len(chosen) == total:
            break
    if len(chosen) != total:
        return list(FALLBACK)[:SLOTS], []
    chosen.sort()
    # Um vídeo longo por trecho do dia: o horário de maior peso de cada trecho.
    longs = []
    for part in range(SLOTS):
        block = chosen[part * total // SLOTS:(part + 1) * total // SLOTS]
        if longs:
            # Pelo menos 3 h depois do vídeo anterior (o sorteio pode concentrar horários).
            later = [m for m in chosen if m - longs[-1] >= LONG_GAP]
            block = [m for m in block if m in later] or later or block
        longs.append(max(block, key=lambda m: (hour_weight(m // 60, hour_scores), -m)))
    shorts = [m for m in chosen if m not in longs]
    return [(m // 60, m % 60) for m in longs], [(m // 60, m % 60) for m in shorts]


def volume_stats(data: dict) -> dict[int, list[float]]:
    """Visualizações (em ~2 dias) somadas pelos vídeos de cada dia, por quantidade de Shorts."""
    stats: dict[int, list[float]] = {}
    for entry in (data.get("volume_log") or {}).values():
        try:
            stats.setdefault(int(entry["shorts"]), []).append(float(entry["views"]))
        except (KeyError, TypeError, ValueError):
            continue
    return stats


def _planned_shorts(data: dict, day: str) -> int | None:
    plan = _frozen(data, day)
    return len(plan["shorts"]) if plan else None


def shorts_count_for(day: str, data: dict | None = None, _depth: int = 3) -> int:
    """Quantos Shorts o dia publica (determinístico por dia + dados)."""
    if VOLUME_MODE == "fixed" or SHORTS_MAX == 0:
        return SHORTS_PER_DAY
    data = data or {}
    frozen = _planned_shorts(data, day)
    if frozen is not None:
        return frozen
    options = list(range(SHORTS_MIN, SHORTS_MAX + 1))
    yesterday = (Date.fromisoformat(day) - timedelta(days=1)).isoformat()
    previous = _planned_shorts(data, yesterday)
    if previous is None and _depth > 0:
        previous = shorts_count_for(yesterday, data, _depth - 1)
    candidates = [o for o in options if o != previous] or options
    stats = volume_stats(data)
    rng = random.Random(f"agencia-mkt-volume-{day}")
    untested = [o for o in candidates if o not in stats]
    if untested and (rng.random() < 0.6 or len(stats) < 3):
        return rng.choice(untested)
    tested = [o for o in candidates if o in stats]
    if not tested or rng.random() < VOLUME_EXPLORE:
        return rng.choice(candidates)
    every = [v for values in stats.values() for v in values]
    prior = sum(every) / len(every)
    # Média encolhida para a média geral: 1 dia de sorte não decide sozinho.
    score = {o: (sum(stats[o]) + prior) / (len(stats[o]) + 1) for o in tested}
    return max(tested, key=lambda o: (score[o], -abs(o - SHORTS_PER_DAY)))


def best_volume(data: dict) -> tuple[int, float] | None:
    stats = volume_stats(data)
    if not stats:
        return None
    every = [v for values in stats.values() for v in values]
    prior = sum(every) / len(every)
    best = max(stats, key=lambda o: (sum(stats[o]) + prior) / (len(stats[o]) + 1))
    return best, round(sum(stats[best]) / len(stats[best]), 1)


def build_plan(day: str, hour_scores: dict | None = None) -> list[tuple[int, int]]:
    return build_day(day, hour_scores)[0]


def _frozen(data: dict, day: str) -> dict | None:
    plan = data.get("plans", {}).get(day)
    # Formato atual: {"videos": [...], "shorts": [...]}. Um dia já planejado é respeitado
    # mesmo se as quantidades mudarem depois (a nova proporção vale do dia seguinte em
    # diante); listas antigas (formato de 10 vídeos) são ignoradas.
    if isinstance(plan, dict) and plan.get("videos") is not None and plan.get("shorts") is not None:
        return plan
    return None


def _parse(values: list[str]) -> list[tuple[int, int]]:
    return [tuple(int(x) for x in hhmm.split(":")) for hhmm in values]


def times_for(day: str, path: Path = PLAN_FILE) -> list[tuple[int, int]]:
    data = load(path)
    frozen = _frozen(data, day)
    return _parse(frozen["videos"]) if frozen else build_day(
        day, data.get("hour_scores", {}), shorts_count_for(day, data))[0]


def short_times_for(day: str, path: Path = PLAN_FILE) -> list[tuple[int, int, int]]:
    """Shorts do dia: (slot, hora, minuto), slots 21.. em ordem cronológica."""
    data = load(path)
    frozen = _frozen(data, day)
    shorts = _parse(frozen["shorts"]) if frozen else build_day(
        day, data.get("hour_scores", {}), shorts_count_for(day, data))[1]
    return [(SHORT_SLOTS[i], h, m) for i, (h, m) in enumerate(shorts)]


def _as_json(plan: tuple[list, list]) -> dict:
    videos, shorts = plan
    return {"videos": [f"{h:02d}:{m:02d}" for h, m in videos],
            "shorts": [f"{h:02d}:{m:02d}" for h, m in shorts]}


def freeze_plans(data: dict, today: str, new_scores: dict) -> dict:
    """Congela ontem/hoje com os dados antigos e calcula amanhã com os novos."""
    old_scores = data.get("hour_scores", {})
    plans = dict(data.get("plans", {}))
    base = Date.fromisoformat(today)
    for offset in (-1, 0):
        day = (base + timedelta(days=offset)).isoformat()
        if not _frozen({"plans": plans}, day):  # só congela; nunca muda um dia já planejado
            count = shorts_count_for(day, {**data, "plans": plans})
            plans[day] = _as_json(build_day(day, old_scores, count))
    for offset in (1, 2):
        day = (base + timedelta(days=offset)).isoformat()
        plans.pop(day, None)  # amanhã/depois são recalculados com os dados novos
        count = shorts_count_for(day, {**data, "plans": plans})
        plans[day] = _as_json(build_day(day, new_scores, count))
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
