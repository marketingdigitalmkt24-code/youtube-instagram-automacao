#!/usr/bin/env python3
"""Revisão semanal de SEO (YouTube Agent Skill): aprende com o desempenho real do canal.

Lê os vídeos públicos do próprio canal (escopo youtube.readonly já autorizado),
calcula visualizações por dia, descobre quais termos e ganchos de título performam
melhor e grava:
  video-automation/seo/learnings-<canal>.json   (usado pelos geradores)
  video-automation/seo/RELATORIO-SEO-<canal>.md (leitura humana)

Uso: python video-automation/seo/seo_performance_review.py --channel shopee
"""
from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "affiliate"))
from youtube_agent_research import TITLE_VISIBLE, profile, terms  # noqa: E402
import schedule_plan  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

# Teste A/B das aberturas dos Shorts (mesmos prefixos de shorts_native.HOOK_STYLES).
HOOK_PREFIXES = (("alerta", "Atenção!"), ("segredo", "Pouca gente sabe disso!"))
HOOK_TEST_START = "2026-12-15"


def short_hook_style(title: str, description: str) -> str | None:
    """Estilo de abertura do Short pela 2ª linha da descrição (None se não for Short)."""
    if "#shorts" not in title.lower():
        return None
    lines = str(description).splitlines()
    second = lines[1].strip() if len(lines) > 1 else ""
    return next((style for style, prefix in HOOK_PREFIXES if second.startswith(prefix)), "pergunta")

SAO_PAULO = ZoneInfo("America/Sao_Paulo")
HOUR_MAX_AGE_DAYS = 30  # só vídeos recentes: o efeito do horário some com o tempo

API = "https://www.googleapis.com/youtube/v3"
MIN_AGE_DAYS = 1.0


def access_token(refresh_env: str) -> str:
    response = requests.post("https://oauth2.googleapis.com/token", data={
        # .strip(): secrets colados com quebra de linha davam 401 (o upload já fazia isso).
        "client_id": os.environ["YOUTUBE_CLIENT_ID"].strip(),
        "client_secret": os.environ["YOUTUBE_CLIENT_SECRET"].strip(),
        "refresh_token": os.environ[refresh_env].strip(),
        "grant_type": "refresh_token",
    }, timeout=20)
    response.raise_for_status()
    return response.json()["access_token"]


def fetch_videos(token: str, channel_id: str, limit: int = 200) -> list[dict]:
    headers = {"Authorization": f"Bearer {token}"}
    channel = requests.get(f"{API}/channels", params={"part": "contentDetails", "id": channel_id},
                           headers=headers, timeout=20)
    channel.raise_for_status()
    items = channel.json().get("items", [])
    if not items:
        raise RuntimeError(f"Canal {channel_id} não encontrado com esta credencial.")
    uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, page = [], None
    while len(ids) < limit:
        params = {"part": "contentDetails", "playlistId": uploads, "maxResults": 50}
        if page:
            params["pageToken"] = page
        response = requests.get(f"{API}/playlistItems", params=params, headers=headers, timeout=20)
        response.raise_for_status()
        data = response.json()
        ids += [i["contentDetails"]["videoId"] for i in data.get("items", [])]
        page = data.get("nextPageToken")
        if not page:
            break
    videos = []
    for start in range(0, len(ids), 50):
        response = requests.get(f"{API}/videos", params={
            "part": "snippet,statistics,status", "id": ",".join(ids[start:start + 50])},
            headers=headers, timeout=20)
        response.raise_for_status()
        videos += response.json().get("items", [])
    return videos


def summarize(videos: list[dict], channel: str, now: datetime | None = None) -> dict:
    """Função pura (testável): transforma estatísticas em aprendizados."""
    now = now or datetime.now(timezone.utc)
    rows = []
    for video in videos:
        if video.get("status", {}).get("privacyStatus") != "public":
            continue
        snippet, stats = video.get("snippet", {}), video.get("statistics", {})
        try:
            published = datetime.fromisoformat(snippet["publishedAt"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            continue
        age = (now - published).total_seconds() / 86400
        if age < MIN_AGE_DAYS:
            continue
        views = int(stats.get("viewCount", 0) or 0)
        likes = int(stats.get("likeCount", 0) or 0)
        comments = int(stats.get("commentCount", 0) or 0)
        rows.append({
            "id": video.get("id"), "title": snippet.get("title", ""),
            "tags": snippet.get("tags", []) or [], "views": views,
            "views_per_day": round(views / max(age, 1.0), 3),
            "engagement": round((likes + comments) / max(views, 1), 4),
            "age_days": round(age, 1),
            "hour": published.astimezone(SAO_PAULO).hour,
            "hook_style": (short_hook_style(snippet.get("title", ""), snippet.get("description", ""))
                           if published.astimezone(SAO_PAULO).strftime("%Y-%m-%d") >= HOOK_TEST_START else None),
        })
    result = {"channel": channel, "generated_at": now.isoformat(timespec="seconds"),
              "videos_analyzed": len(rows), "boost_terms": {}, "weak_terms": {},
              "hook_scores": {}, "short_hook_styles": {}, "hour_scores": {}, "hour_stats": {},
              "top_videos": [], "low_videos": [], "recommendations": []}
    if not rows:
        result["recommendations"].append("Ainda não há vídeos públicos com mais de 1 dia para analisar.")
        return result

    vpd = [r["views_per_day"] for r in rows]
    baseline = max(statistics.mean(vpd), 0.01)
    result["median_views_per_day"] = round(statistics.median(vpd), 3)
    result["mean_views_per_day"] = round(baseline, 3)

    by_term: dict[str, list[float]] = {}
    for r in rows:
        for t in set(terms(r["title"] + " " + " ".join(r["tags"]))):
            by_term.setdefault(t, []).append(r["views_per_day"])
    min_videos = 2 if len(rows) < 20 else 3
    lifts = {}
    for t, values in by_term.items():
        if len(values) < min_videos or len(values) == len(rows):
            continue
        lift = math.log2(max(statistics.mean(values), 0.01) / baseline)
        # Peso conservador: amostras pequenas puxam o peso para zero.
        lifts[t] = round(max(-1.0, min(1.5, lift)) * min(1.0, len(values) / 6), 3)
    result["boost_terms"] = dict(sorted(((t, w) for t, w in lifts.items() if w >= 0.15),
                                        key=lambda kv: -kv[1])[:40])
    result["weak_terms"] = dict(sorted(((t, w) for t, w in lifts.items() if w <= -0.3),
                                       key=lambda kv: kv[1])[:20])

    for hook in profile(channel)["hooks"]:
        hits = [r["views_per_day"] for r in rows if hook.lower() in r["title"].lower()]
        if hits:
            result["hook_scores"][hook] = {"videos": len(hits),
                                           "views_per_day": round(statistics.mean(hits), 3)}

    styles: dict[str, list[float]] = {}
    for r in rows:
        if r.get("hook_style"):
            styles.setdefault(r["hook_style"], []).append(r["views_per_day"])
    result["short_hook_styles"] = {k: {"videos": len(v), "views_per_day": round(statistics.mean(v), 3)}
                                   for k, v in sorted(styles.items())}

    result["hour_scores"], result["hour_stats"] = hour_scores(rows)

    ordered = sorted(rows, key=lambda r: -r["views_per_day"])
    keep = ("id", "title", "views", "views_per_day", "engagement")
    result["top_videos"] = [{k: r[k] for k in keep} for r in ordered[:10]]
    result["low_videos"] = [{k: r[k] for k in keep} for r in ordered[-10:][::-1]]

    short = [r["views_per_day"] for r in rows if len(r["title"]) <= TITLE_VISIBLE]
    long_ = [r["views_per_day"] for r in rows if len(r["title"]) > TITLE_VISIBLE]
    recs = result["recommendations"]
    if short and long_ and len(short) >= 3 and len(long_) >= 3:
        better = "curtos (≤70)" if statistics.mean(short) >= statistics.mean(long_) else "longos (>70)"
        recs.append(f"Títulos {better} estão trazendo mais visualizações por dia.")
    if result["boost_terms"]:
        recs.append("Termos que puxam audiência (priorizados nas tags e na escolha de buscas): "
                    + ", ".join(list(result["boost_terms"])[:10]) + ".")
    if result["weak_terms"]:
        recs.append("Termos abaixo da média (perdem prioridade): "
                    + ", ".join(list(result["weak_terms"])[:8]) + ".")
    scored_hooks = {h: s for h, s in result["hook_scores"].items() if s["videos"] >= 3}
    if scored_hooks:
        best = max(scored_hooks, key=lambda h: scored_hooks[h]["views_per_day"])
        recs.append(f"Gancho de título com melhor resultado: “{best}”.")
    if result["short_hook_styles"]:
        recs.append("Aberturas dos Shorts (teste A/B, views/dia): " + ", ".join(
            f"{k} {v['views_per_day']} ({v['videos']})" for k, v in result["short_hook_styles"].items()) + ".")
    best_hours = sorted(result["hour_scores"].items(), key=lambda kv: -kv[1])
    best_hours = [h for h, lift in best_hours if lift > 0.1][:3]
    if best_hours:
        recs.append("Faixas de horário com mais visualizações/dia (recebem mais vídeos amanhã): "
                    + ", ".join(f"{int(h):02d}h" for h in best_hours) + ".")
    zero = sum(1 for r in rows if r["views"] == 0)
    if zero >= max(3, len(rows) // 3):
        recs.append(f"{zero} vídeos estão sem visualizações: revise se as palavras-chave têm busca "
                    "real e se as thumbnails estão chamativas.")
    return result


def update_volume_log(videos: list[dict], log: dict, now: datetime | None = None) -> dict:
    """Mede cada dia de publicação uma vez, quando ele tem 2–3 dias (função pura).

    Para o dia D grava quantos Shorts e vídeos saíram de verdade e quantas
    visualizações eles somaram até agora; todos os dias são medidos com a mesma
    idade, então dá para comparar qual quantidade de posts rende mais por dia.
    """
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(SAO_PAULO).date()
    by_day: dict[str, dict] = {}
    for video in videos:
        if video.get("status", {}).get("privacyStatus") != "public":
            continue
        snippet = video.get("snippet", {})
        try:
            published = datetime.fromisoformat(snippet["publishedAt"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            continue
        day = published.astimezone(SAO_PAULO).date()
        lo, hi = schedule_plan.VOLUME_AGE_DAYS
        if not lo <= (today - day).days <= hi:
            continue
        entry = by_day.setdefault(day.isoformat(), {"shorts": 0, "videos": 0, "views": 0})
        kind = "shorts" if "#shorts" in snippet.get("title", "").lower() else "videos"
        entry[kind] += 1
        entry["views"] += int(video.get("statistics", {}).get("viewCount", 0) or 0)
    log = dict(log or {})
    for day, entry in by_day.items():
        if day not in log:
            log[day] = {**entry, "posts": entry["shorts"] + entry["videos"],
                        "age_days": (today - datetime.fromisoformat(day).date()).days,
                        "measured_on": today.isoformat()}
    keep_from = (today.toordinal() - 120)
    return {d: log[d] for d in sorted(log) if datetime.fromisoformat(d).date().toordinal() >= keep_from}


def volume_markdown(log: dict, data: dict | None = None) -> list[str]:
    if not log:
        return []
    lines = ["", "## Quantidade de posts por dia × visualizações", "",
             "Cada dia é medido quando tem 2–3 dias. A quantidade de Shorts muda todo dia "
             "e a que rende mais visualizações passa a ser usada com mais frequência.", "",
             "| Dia | Shorts | Vídeos | Views em ~2 dias | Views por post |", "|---|---|---|---|---|"]
    for day, e in sorted(log.items())[-21:]:
        lines.append(f"| {day} | {e['shorts']} | {e['videos']} | {e['views']} | "
                     f"{round(e['views'] / max(e['posts'], 1), 1)} |")
    stats = schedule_plan.volume_stats({"volume_log": log})
    if stats:
        lines += ["", "| Shorts no dia | Dias medidos | Média de views do dia |", "|---|---|---|"]
        lines += [f"| {n} | {len(v)} | {round(sum(v) / len(v), 1)} |" for n, v in sorted(stats.items())]
        best = schedule_plan.best_volume({"volume_log": log})
        if best:
            lines += ["", f"Melhor até agora: **{best[0]} Shorts/dia** (média de {best[1]} views do dia)."]
    return lines


def hour_scores(rows: list[dict]) -> tuple[dict, dict]:
    """Lift (log2, encolhido para amostras pequenas) das visualizações/dia por hora de publicação."""
    recent = [r for r in rows if r.get("hour") is not None and r["age_days"] <= HOUR_MAX_AGE_DAYS]
    if len(recent) < 6:
        return {}, {}
    baseline = max(statistics.mean(r["views_per_day"] for r in recent), 0.01)
    by_hour: dict[int, list[float]] = {}
    for r in recent:
        by_hour.setdefault(r["hour"], []).append(r["views_per_day"])
    scores, stats = {}, {}
    for hour, values in sorted(by_hour.items()):
        lift = math.log2(max(statistics.mean(values), 0.01) / baseline)
        scores[str(hour)] = round(max(-1.0, min(1.0, lift)) * min(1.0, len(values) / 5), 3)
        stats[str(hour)] = {"videos": len(values), "views_per_day": round(statistics.mean(values), 3)}
    return scores, stats


def _plan_text(plan) -> str:
    if isinstance(plan, dict):
        return (f"vídeos {' '.join(plan.get('videos', []))} | "
                f"{len(plan.get('shorts', []))} Shorts {' '.join(plan.get('shorts', []))}")
    return " ".join(plan)


def report_markdown(data: dict) -> str:
    lines = [f"# Relatório de SEO — {data['channel']}", "",
             f"Gerado em {data['generated_at']} · {data['videos_analyzed']} vídeos públicos analisados", ""]
    if data.get("mean_views_per_day") is not None:
        lines += [f"- Média: {data['mean_views_per_day']} visualizações/dia por vídeo "
                  f"(mediana {data.get('median_views_per_day')})", ""]
    lines += ["## Recomendações aplicadas automaticamente", ""]
    lines += [f"- {r}" for r in data["recommendations"]] or ["- Nenhuma ainda."]
    for key, label in (("top_videos", "Melhores vídeos"), ("low_videos", "Vídeos com menor alcance")):
        lines += ["", f"## {label}", "", "| Vídeo | Views | Views/dia |", "|---|---|---|"]
        lines += [f"| [{v['title']}](https://youtu.be/{v['id']}) | {v['views']} | {v['views_per_day']} |"
                  for v in data[key]]
    plans = data.get("schedule_plans") or {}
    if plans:
        lines += ["", "## Horários de publicação (Brasília)", ""]
        lines += [f"- {day}: {_plan_text(times)}" for day, times in sorted(plans.items())[-3:]]
    if data.get("hour_stats"):
        lines += ["", "| Hora | Vídeos | Views/dia | Peso |", "|---|---|---|---|"]
        lines += [f"| {int(h):02d}h | {v['videos']} | {v['views_per_day']} | {data['hour_scores'].get(h, 0)} |"
                  for h, v in sorted(data["hour_stats"].items(), key=lambda kv: int(kv[0]))]
    lines += volume_markdown(data.get("volume_log") or {})
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel", required=True)
    parser.add_argument("--config", type=Path, default=ROOT / "monitor" / "channel.json")
    args = parser.parse_args(argv)
    config = json.loads(args.config.read_text(encoding="utf-8"))
    out = ROOT / "seo"
    out.mkdir(exist_ok=True)
    plan_path = out / f"schedule-{args.channel}.json"
    today = datetime.now(SAO_PAULO).date().isoformat()
    previous = schedule_plan.load(plan_path)
    try:
        token = access_token(config["refresh_token_env"])
        videos = fetch_videos(token, config["channel_id"])
        data = summarize(videos, args.channel)
        previous = dict(previous)
        previous["volume_log"] = update_volume_log(videos, previous.get("volume_log", {}))
    except Exception as exc:  # sem YouTube: horários seguem com o último aprendizado
        print(f"::warning::SEO_REVIEW_YOUTUBE_FAILED: {type(exc).__name__}: {exc}")
        previous_plan = dict(previous)
        previous_plan = schedule_plan.freeze_plans(previous_plan, today, previous.get("hour_scores", {}))
        previous_plan["updated_on"] = today
        plan_path.write_text(json.dumps(previous_plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for day, times in sorted(previous_plan["plans"].items()):
            if day >= today:
                print(f"SCHEDULE_PLAN: {day} {_plan_text(times)}")
        return 1
    schedule = schedule_plan.freeze_plans(previous, today, data["hour_scores"])
    schedule["updated_on"] = today
    schedule["videos_analyzed"] = data["videos_analyzed"]
    plan_path.write_text(json.dumps(schedule, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    data["schedule_plans"] = {d: t for d, t in schedule["plans"].items() if d >= today}
    data["volume_log"] = schedule.get("volume_log", {})
    for day, plan in sorted(data["schedule_plans"].items()):
        print(f"VOLUME_PLAN: {day} {len(plan.get('videos', []))} vídeos + {len(plan.get('shorts', []))} Shorts")
    best = schedule_plan.best_volume(schedule)
    if best:
        print(f"VOLUME_BEST: {best[0]} Shorts/dia (média {best[1]} views do dia)")
    for day, times in sorted(data["schedule_plans"].items()):
        print(f"SCHEDULE_PLAN: {day} {_plan_text(times)}")
    (out / f"learnings-{args.channel}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / f"RELATORIO-SEO-{args.channel}.md").write_text(report_markdown(data), encoding="utf-8")
    print(f"SEO_REVIEW_OK: {data['videos_analyzed']} vídeos | "
          f"boost={len(data['boost_terms'])} | weak={len(data['weak_terms'])}")
    for rec in data["recommendations"]:
        print(f"SEO_RECOMMENDATION: {rec}")
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(report_markdown(data))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
