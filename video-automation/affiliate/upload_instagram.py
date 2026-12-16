#!/usr/bin/env python3
"""Publica o Short do horário como Reel no Instagram da Agência MKT (Graph API).

Fluxo oficial de publicação de conteúdo (Reels, upload resumível):
  1. POST /{ig-user}/media  media_type=REELS, upload_type=resumable, caption -> contêiner
  2. POST rupload.facebook.com/ig-api-upload/<versão>/<contêiner> com o arquivo
  3. espera o contêiner ficar FINISHED e publica com POST /{ig-user}/media_publish

Usa a versão própria do Instagram (``…-instagram.mp4``: final "toca no link da bio",
porque link na legenda do Instagram não é clicável). Só Shorts (vídeo vertical);
vídeos horizontais ficam no YouTube e no Facebook.

Token: INSTAGRAM_ACCESS_TOKEN (se existir) ou FACEBOOK_PAGE_TOKEN — token da Página
"Agencia MKT" com instagram_basic + instagram_content_publish e o Instagram
profissional vinculado à Página. Conta: INSTAGRAM_ACCOUNT_ID ou a
``instagram_business_account`` da Página. Token começando com "IG" (login do
Instagram) usa graph.instagram.com.
Sem permissão/conta: registra INSTAGRAM_SKIPPED e sai sem erro (não trava o resto).
Idempotência: marcador ``<data>-slot-NN-instagram-<id>.json`` no release do canal.

Uso: python upload_instagram.py --date 2026-12-13 --slot 21 [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from upload_facebook import find_video, is_short, page_token  # noqa: E402

VERSION = os.getenv("FACEBOOK_GRAPH_VERSION", "v23.0")


class Skip(Exception):
    """Configuração ausente (sem token, conta ou permissão): pula sem erro."""


def credentials() -> tuple[str, str]:
    token = (os.getenv("INSTAGRAM_ACCESS_TOKEN") or os.getenv("FACEBOOK_PAGE_TOKEN") or "").strip()
    if not token:
        raise Skip("sem INSTAGRAM_ACCESS_TOKEN/FACEBOOK_PAGE_TOKEN.")
    host = "https://graph.instagram.com" if token.startswith("IG") else "https://graph.facebook.com"
    return token, f"{host}/{VERSION}"


def account_id(graph: str, token: str) -> str:
    configured = os.getenv("INSTAGRAM_ACCOUNT_ID", "").strip()
    if configured:
        return configured
    if "graph.instagram.com" in graph:
        me = requests.get(f"{graph}/me", params={"fields": "user_id", "access_token": token}, timeout=30)
        if me.status_code == 200 and me.json().get("user_id"):
            return str(me.json()["user_id"])
        raise Skip(f"token do Instagram sem acesso à conta: {me.text[:200]}")
    page = os.getenv("FACEBOOK_PAGE_ID", "").strip()
    if not page:
        raise Skip("sem FACEBOOK_PAGE_ID para achar a conta do Instagram.")
    token = page_token(page, token)
    r = requests.get(f"{graph}/{page}", params={"fields": "instagram_business_account",
                                                 "access_token": token}, timeout=30)
    ig = (r.json().get("instagram_business_account") or {}).get("id") if r.status_code == 200 else None
    if not ig:
        raise Skip("a Página não mostra a conta do Instagram: vincule o Instagram profissional à Página "
                    "e gere o token da Página com instagram_basic e instagram_content_publish.")
    return ig


def _steps(meta: dict) -> list[str]:
    return re.findall(r"^\d\.\s+(.+)$", meta.get("description", ""), flags=re.M)[:3]


def instagram_caption(meta: dict) -> str:
    """Legenda do Reel com SEO (frase de busca na 1ª linha) e chamada para o link da bio.

    Link na legenda do Instagram não é clicável, então a chamada é para o link da bio.
    """
    if meta.get("offer_category") == "indique":
        from indique import daily, caption
        return caption(daily(meta["date"])) + "\n\nGere seu link em agenciamkt.top/indique"
    from instagram_seo import related_from_description, seo_caption
    keyword = meta.get("search_keyword") or re.sub(r"\s*#\w+", "", meta["title"]).split(" | ")[0]
    keyword = re.sub(r"[^\w\s?!.,'-]", "", str(keyword)).strip()
    return seo_caption(keyword, str(meta.get("spoken_keyword") or ""), _steps(meta),
                       related_from_description(meta.get("description", "")))


def _post(url: str, **kwargs) -> dict:
    r = requests.post(url, timeout=kwargs.pop("timeout", 60), **kwargs)
    try:
        body = r.json()
    except ValueError:
        body = {"raw": r.text[:300]}
    if r.status_code != 200:
        error = body.get("error", body)
        message = str(error.get("message", error) if isinstance(error, dict) else error)
        if r.status_code in (400, 403) and any(k in message.lower() for k in ("permission", "oauth", "access token")):
            raise Skip(f"sem permissão para publicar no Instagram: {message[:250]}")
        raise RuntimeError(f"Instagram recusou ({r.status_code}): {message[:300]}")
    return body


def trial_due(slot: int) -> bool:
    """Reel de teste (trial reel) nos Shorts pares (22, 24, 26...), Reel normal nos ímpares.

    O Reel de teste aparece primeiro só para quem NÃO segue o perfil (audiência nova);
    os ímpares continuam indo para os seguidores e recebem o Story.
    Desligar: INSTAGRAM_TRIAL_REELS=false.
    """
    if os.getenv("INSTAGRAM_TRIAL_REELS", "true").lower() == "false":
        return False
    every = max(1, int(os.getenv("INSTAGRAM_TRIAL_EVERY", "2")))
    return slot >= 22 and (slot - 22) % every == 0


def trial_params() -> str:
    """SS_PERFORMANCE: o Instagram mostra aos seguidores sozinho se o teste for bem; MANUAL: nunca."""
    strategy = os.getenv("INSTAGRAM_TRIAL_GRADUATION", "SS_PERFORMANCE").strip().upper() or "SS_PERFORMANCE"
    return json.dumps({"graduation_strategy": strategy})


def publish(video: Path, caption: str, ig: str, graph: str, token: str, story: bool = False,
            trial: bool = False) -> str:
    """Reel (com legenda, também no feed), Reel de teste (só não seguidores) ou Story (sem legenda)."""
    data = ({"media_type": "STORIES", "upload_type": "resumable", "access_token": token} if story else
            {"media_type": "REELS", "upload_type": "resumable", "caption": caption,
             "share_to_feed": "true", "access_token": token})
    if trial and not story:
        data["trial_params"] = trial_params()
    try:
        container = _post(f"{graph}/{ig}/media", data=data)
    except RuntimeError as error:
        if "trial_params" not in data:
            raise
        print(f"INSTAGRAM_TRIAL_UNSUPPORTED: {str(error)[:200]} -> publicando como Reel normal")
        data.pop("trial_params")
        container = _post(f"{graph}/{ig}/media", data=data)
        trial = False
    publish.last_trial = bool(trial and not story)
    cid = container["id"]
    upload_url = container.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{VERSION}/{cid}"
    data = video.read_bytes()
    sent = requests.post(upload_url, data=data, timeout=300, headers={
        "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(len(data))})
    if sent.status_code != 200:
        raise RuntimeError(f"Falha ao enviar o arquivo do vídeo: {sent.status_code} {sent.text[:300]}")
    deadline = time.time() + 10 * 60
    status = {}
    while time.time() < deadline:
        r = requests.get(f"{graph}/{cid}", params={"fields": "status_code,status", "access_token": token}, timeout=30)
        status = r.json() if r.status_code == 200 else {}
        if status.get("status_code") == "FINISHED":
            break
        if status.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram não processou o Reel: {status}")
        time.sleep(10)
    else:
        raise RuntimeError(f"Reel não ficou pronto em 10 min: {status}")
    published = _post(f"{graph}/{ig}/media_publish", data={"creation_id": cid, "access_token": token})
    return published["id"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", required=True)
    parser.add_argument("--slot", type=int, required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--test", action="store_true", help="publica sem gravar marcador (teste pedido pelo usuário)")
    parser.add_argument("--with-story", action="store_true", help="no teste, também publica o Story")
    parser.add_argument("--trial", action="store_true", help="publica como Reel de teste (só não seguidores)")
    args = parser.parse_args()
    if os.getenv("INSTAGRAM_REELS", "true").lower() == "false":
        print("INSTAGRAM_SKIPPED: desligado (INSTAGRAM_REELS=false).")
        return 0
    video, meta = find_video(args.date, args.slot)
    if not is_short(meta):
        print("INSTAGRAM_SKIPPED: vídeo horizontal (no Instagram só vão os Shorts como Reels).")
        return 0
    variant = Path(meta.get("instagram_video") or "")
    if not variant.is_file():
        print("INSTAGRAM_SKIPPED: versão do Instagram (…-instagram.mp4) não foi gerada.")
        return 0
    from instagram_seo import caption_experiment
    caption = caption_experiment(instagram_caption(meta), args.date, args.slot)
    print(f"INSTAGRAM_READY: {variant.name} | {caption.splitlines()[0]}")
    try:
        token, graph = credentials()
        ig = account_id(graph, token)
        if args.dry_run:
            limit = requests.get(f"{graph}/{ig}/content_publishing_limit",
                                 params={"fields": "quota_usage,config", "access_token": token}, timeout=30)
            if limit.status_code != 200:
                raise Skip(f"sem permissão instagram_content_publish: {limit.text[:250]}")
            print(f"INSTAGRAM_DRY_RUN_OK: conta {ig} com permissão de publicar | {limit.json().get('data')}")
            return 0
        from video_common import release_slot_published, upload_release_marker
        already = None if args.test else release_slot_published("instagram", args.date, args.slot, "instagram")
        if already:
            print(f"INSTAGRAM_SKIP_SLOT_ALREADY_PUBLISHED: {already}")
            return 0
        trial = args.trial or (not args.test and trial_due(args.slot))
        media_id = publish(variant, caption, ig, graph, token, trial=trial)
        trial = getattr(publish, "last_trial", False)
    except Skip as reason:
        print(f"INSTAGRAM_SKIPPED: {reason}")
        print(f"::notice title=Instagram não publicou::{str(reason)[:300]}")
        return 0
    link = ""
    try:
        r = requests.get(f"{graph}/{media_id}", params={"fields": "permalink", "access_token": token}, timeout=30)
        if r.status_code == 200:
            link = r.json().get("permalink", "")
    except (requests.RequestException, ValueError):
        print("Instagram publicou sem retornar o link. Registrando pelo ID.")
    print(f"INSTAGRAM_REEL_PUBLISHED: {link or media_id}" + (" (Reel de teste: só para não seguidores)" if trial else ""))
    if args.test:
        if args.with_story:
            print(f"INSTAGRAM_STORY_PUBLISHED: {publish(variant, '', ig, graph, token, story=True)}")
        return 0
    upload_release_marker("instagram", args.date, f"{args.date}-slot-{args.slot:02d}-instagram-{meta['content_id']}.json", {
        "channel": "instagram_profile", "ig_user_id": ig, "media_id": media_id, "date": args.date,
        "slot": args.slot, "content_id": meta["content_id"], "url": link, "trial": trial,
        "uploaded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "github_run": os.getenv("GITHUB_RUN_ID", "")})
    post_story(args.date, args.slot, meta, variant, ig, graph, token)
    return 0


def story_due(slot: int) -> bool:
    """Story em Shorts alternados (21, 23, 25...): ~5–7 Stories por dia, sem cansar quem segue."""
    if os.getenv("INSTAGRAM_STORIES", "true").lower() == "false":
        return False
    every = max(1, int(os.getenv("INSTAGRAM_STORY_EVERY", "2")))
    return slot >= 21 and (slot - 21) % every == 0


def post_story(date: str, slot: int, meta: dict, variant: Path, ig: str, graph: str, token: str) -> None:
    """Repete o vídeo do Reel como Story (final: "Conheça nossos serviços no link da bio").

    Falha no Story nunca derruba o Reel já publicado; marcador próprio evita repetir.
    """
    if not story_due(slot):
        return
    from video_common import release_slot_published, upload_release_marker
    try:
        if release_slot_published("instagram", date, slot, "story"):
            print("INSTAGRAM_STORY_SKIP_ALREADY_PUBLISHED")
            return
        story_id = publish(variant, "", ig, graph, token, story=True)
        print(f"INSTAGRAM_STORY_PUBLISHED: {story_id}")
        upload_release_marker("instagram", date, f"{date}-slot-{slot:02d}-story-{meta['content_id']}.json", {
            "channel": "instagram_profile", "format": "story", "ig_user_id": ig, "media_id": story_id,
            "date": date, "slot": slot, "content_id": meta["content_id"],
            "uploaded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "github_run": os.getenv("GITHUB_RUN_ID", "")})
    except Exception as error:  # noqa: BLE001
        print(f"INSTAGRAM_STORY_ERROR: {error}")
        print(f"::warning title=Story do Instagram não publicou::{str(error)[:300]}")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"INSTAGRAM_PUBLISH_ERROR: {error}", file=sys.stderr)
        print(f"::error title=Instagram não publicou::{str(error)[:300]}")
        raise SystemExit(1)
