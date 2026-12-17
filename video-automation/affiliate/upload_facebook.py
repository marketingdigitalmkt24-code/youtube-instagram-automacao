#!/usr/bin/env python3
"""Publica o vídeo do horário na Página do Facebook (Graph API).

* Short (vertical) -> Reel da Página: upload_phase=start -> envio do arquivo para
  rupload.facebook.com -> upload_phase=finish com video_state=PUBLISHED.
* Vídeo horizontal -> vídeo da Página (POST /{page}/videos em graph-video).
Depois de publicar, lê de volta a legenda gravada e confirma que o link com o
código de rastreio chegou.

Secrets: FACEBOOK_PAGE_ID e FACEBOOK_PAGE_TOKEN (token da Página que não expira,
com pages_manage_posts, pages_read_engagement e publish_video).
Idempotência: marcador ``<data>-slot-NN-facebook-<id>.json`` no mesmo release do
YouTube; o mesmo Short nunca é postado duas vezes na Página.

Uso: python upload_facebook.py --date 2026-12-06 --slot 21 [--dry-run] [--test]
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

INSTAGRAM_PROFILE_URL = os.getenv("INSTAGRAM_PROFILE_URL", "https://www.instagram.com/agenciamkt_oficial/").strip()
GRAPH = f"https://graph.facebook.com/{os.getenv('FACEBOOK_GRAPH_VERSION', 'v23.0')}"


def find_video(date: str, slot: int) -> tuple[Path, dict]:
    root = Path(f"video-automation/output/affiliate/instagram/{date}")
    for sidecar in sorted(root.glob(f"{slot:02d}-*.json")):
        meta = json.loads(sidecar.read_text(encoding="utf-8"))
        if int(meta.get("slot", 0)) == slot and meta.get("video"):
            return Path(meta["video"]), meta
    raise RuntimeError(f"Nenhum vídeo gerado para {date} slot {slot}.")


def is_short(meta: dict) -> bool:
    return meta.get("content_type") == "instagram_short"


OFFER_LABEL = {
    "followers": "👥 MAIS SEGUIDORES",
    "engagement": "❤️ MAIS CURTIDAS",
    "views": "👀 MAIS VISUALIZAÇÕES",
}


def _facebook_url(meta: dict) -> str:
    """Link do site com o rastreio do Facebook (primeira linha da descrição do YouTube)."""
    first = meta["description"].splitlines()[0]
    url = re.search(r"https://www\.agenciamkt\.top/\S+", first).group(0)
    medium = "reels" if meta.get("content_type") == "instagram_short" else "video"
    url = url.replace("?ig=Youtube", "?ig=Facebook").replace("utm_source=youtube", "utm_source=facebook")
    return re.sub(r"utm_medium=\w+", f"utm_medium={medium}", url)


def _steps(meta: dict) -> list[str]:
    """Passos curtos do Short (PASSO A PASSO) ou as frases da solução do vídeo horizontal."""
    found = re.findall(r"^\d\.\s+(.+)$", meta.get("description", ""), flags=re.M)
    if found:
        return found[:3]
    tip = str(meta.get("script_tip", ""))
    return [x.strip().rstrip(".") for x in re.split(r"(?<=[.!?])\s+", tip) if x.strip()][:4]


def facebook_caption(meta: dict) -> str:
    """Legenda do Facebook: blocos curtos com quebras de linha, emojis e o link em
    destaque logo no começo (o Facebook mostra só as primeiras linhas antes do "Ver mais")."""
    title = re.sub(r"\s*#\w+", "", meta["title"]).replace(" | Seguidores Instagram", "").strip()
    url = _facebook_url(meta)
    if meta.get("offer_category") == "indique":
        from indique import daily, caption
        return f"Gere seu link de indicação: {url}\n\n" + caption(daily(meta["date"]))
    query = " ".join(str(meta.get("search_keyword") or "").split())
    if query and "instagram" in query.lower() and "instagram" not in title.lower():
        title = query[:1].upper() + query[1:]
    steps = "\n".join(f"✅ {step}" for step in _steps(meta))
    product = {"views": "visualizações para Reels", "engagement": "curtidas", "followers": "seguidores"}.get(
        meta.get("offer_category"), "serviços para Instagram")
    lines = [
        title,
        "",
        f"Compare preços e quantidades dos pacotes de {product} 👇",
        f"🔗 {url}",
        "",
        "📌 Passo a passo no Instagram",
        steps,
        "",
        f"👉 Veja os pacotes de {product}: {url}",
        "",
        "💬 Ficou com dúvida? Comenta aqui que a gente responde!",
        "🔔 Siga a página para mais dicas de Instagram.",
        f"📸 Siga no Instagram: {INSTAGRAM_PROFILE_URL}",
        "",
        "⚠️ Os serviços não garantem engajamento, vendas ou crescimento orgânico. "
        "Os resultados também dependem do conteúdo, público e estratégia do perfil.",
        "",
        "#Instagram #DicasDeInstagram #SeguidoresInstagram #MarketingDigital #Reels",
    ]
    return "\n".join(lines)[:2200]


def publish(video: Path, caption: str, page_id: str, token: str) -> str:
    start = requests.post(f"{GRAPH}/{page_id}/video_reels",
                          data={"upload_phase": "start", "access_token": token}, timeout=60)
    if start.status_code != 200:
        raise RuntimeError(f"Facebook recusou o início do upload: {start.status_code} {start.text[:300]}")
    video_id = start.json()["video_id"]
    upload_url = start.json().get("upload_url") or f"https://rupload.facebook.com/video-upload/{GRAPH.rsplit('/', 1)[1]}/{video_id}"
    data = video.read_bytes()
    sent = requests.post(upload_url, data=data, timeout=300, headers={
        "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(len(data))})
    if sent.status_code != 200 or not sent.json().get("success"):
        raise RuntimeError(f"Falha ao enviar o arquivo do Reel: {sent.status_code} {sent.text[:300]}")
    finish = requests.post(f"{GRAPH}/{page_id}/video_reels", data={
        "upload_phase": "finish", "video_id": video_id, "video_state": "PUBLISHED",
        "description": caption, "access_token": token}, timeout=60)
    if finish.status_code != 200 or not finish.json().get("success"):
        raise RuntimeError(f"Facebook recusou a publicação: {finish.status_code} {finish.text[:300]}")
    return video_id


def publish_video(video: Path, title: str, caption: str, page_id: str, token: str) -> str:
    """Vídeo horizontal como vídeo normal da Página."""
    version = GRAPH.rsplit("/", 1)[1]
    with video.open("rb") as handle:
        r = requests.post(f"https://graph-video.facebook.com/{version}/{page_id}/videos",
                          data={"title": title[:255], "description": caption, "published": "true",
                                "access_token": token},
                          files={"source": (video.name, handle, "video/mp4")}, timeout=600)
    if r.status_code != 200 or not r.json().get("id"):
        raise RuntimeError(f"Facebook recusou o vídeo: {r.status_code} {r.text[:300]}")
    return r.json()["id"]


def read_back(video_id: str, token: str) -> str:
    r = requests.get(f"{GRAPH}/{video_id}", params={"fields": "description", "access_token": token}, timeout=30)
    return r.json().get("description", "") if r.status_code == 200 else ""


def wait_status(video_id: str, token: str, minutes: int = 8) -> dict:
    status = {}
    for _ in range(minutes * 6):
        r = requests.get(f"{GRAPH}/{video_id}", params={"fields": "status,permalink_url", "access_token": token}, timeout=30)
        if r.status_code == 200:
            status = r.json()
            st = status.get("status", {})
            if st.get("video_status") in ("ready", "error") or st.get("publishing_phase", {}).get("status") in ("complete", "error"):
                break
        time.sleep(10)
    return status


def page_token(page_id: str, token: str) -> str:
    """Se o secret for um token de usuário, troca pelo token da Página (que publica como Página).

    Um token de Página já serve como está; qualquer falha devolve o token original.
    """
    try:
        r = requests.get(f"{GRAPH}/{page_id}", params={"fields": "access_token", "access_token": token}, timeout=30)
        exchanged = r.json().get("access_token") if r.status_code == 200 else None
    except (requests.RequestException, ValueError):
        exchanged = None
    if exchanged and exchanged != token:
        print("FACEBOOK_TOKEN: token de usuário trocado pelo token da Página.")
        return exchanged
    return token


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", required=True)
    parser.add_argument("--slot", type=int, required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--test", action="store_true", help="publica sem gravar marcador (teste pedido pelo usuário)")
    args = parser.parse_args()
    page_id = os.getenv("FACEBOOK_PAGE_ID", "").strip()
    token = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
    if not page_id or not token:
        print("FACEBOOK_SKIPPED: secrets FACEBOOK_PAGE_ID/FACEBOOK_PAGE_TOKEN não configurados.")
        return 0
    token = page_token(page_id, token)
    video, meta = find_video(args.date, args.slot)
    caption = facebook_caption(meta)
    if "utm_source=facebook" not in caption:
        raise RuntimeError("Legenda sem o link com rastreio do Facebook.")
    content_id = meta["content_id"]
    marker = f"{args.date}-slot-{args.slot:02d}-facebook-{content_id}.json"
    print(f"FACEBOOK_READY: {video.name} | {caption.splitlines()[0]}")
    if args.dry_run:
        check = requests.get(f"{GRAPH}/{page_id}", params={"fields": "name", "access_token": token}, timeout=30)
        if check.status_code != 200:
            raise RuntimeError(f"Token/Página do Facebook inválidos: {check.status_code} {check.text[:300]}")
        # Ler os vídeos da Página exige as mesmas permissões da publicação (pages_read_engagement).
        perms = requests.get(f"{GRAPH}/{page_id}/videos", params={"limit": 1, "access_token": token}, timeout=30)
        if perms.status_code != 200:
            raise RuntimeError(f"Token sem permissão para publicar na Página: {perms.status_code} {perms.text[:300]}")
        print(f"FACEBOOK_DRY_RUN_OK: Página '{check.json().get('name')}' acessível e com permissão; nada publicado.")
        return 0
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if not args.test:
        from video_common import release_slot_published
        already = release_slot_published("instagram", args.date, args.slot, "facebook")
        if already:
            print(f"FACEBOOK_SKIP_SLOT_ALREADY_PUBLISHED: {already}")
            return 0
    short = is_short(meta)
    fb_variant = Path(meta.get("facebook_video") or "")
    if short and fb_variant.is_file():
        video = fb_variant  # final "clica no link da descrição", feito para o Facebook
        print(f"FACEBOOK_VARIANT: {video.name}")
    if short:
        video_id = publish(video, caption, page_id, token)
    else:
        title = meta["title"].replace(" | Seguidores Instagram", "")
        video_id = publish_video(video, title, caption, page_id, token)
    status = wait_status(video_id, token)
    link = status.get("permalink_url") or (f"https://www.facebook.com/reel/{video_id}" if short
                                           else f"https://www.facebook.com/{page_id}/videos/{video_id}")
    if link.startswith("/"):
        link = "https://www.facebook.com" + link
    kind = "REEL" if short else "VIDEO"
    print(f"FACEBOOK_{kind}_PUBLISHED: {link} | status={json.dumps(status.get('status', {}), ensure_ascii=False)}")
    saved = read_back(video_id, token)
    tracked = re.findall(r"https://www\.agenciamkt\.top/\S+", saved)
    print(f"FACEBOOK_CAPTION_CHECK: link com rastreio gravado={bool(tracked and 'utm_source=facebook' in tracked[0])} | "
          f"{tracked[0] if tracked else 'NENHUM LINK NA LEGENDA'}")
    if not args.test:
        from video_common import upload_release_marker
        upload_release_marker("instagram", args.date, marker, {
            "channel": "facebook_page", "page_id": page_id, "video_id": video_id, "date": args.date,
            "slot": args.slot, "content_id": content_id, "url": link,
            "uploaded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "github_run": os.getenv("GITHUB_RUN_ID", "")})
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"FACEBOOK_PUBLISH_ERROR: {error}", file=sys.stderr)
        # Aviso visível no resumo da execução (o passo é continue-on-error para não travar o YouTube).
        hint = (" Gere um novo token da Página (pages_show_list, pages_read_engagement, pages_manage_posts,"
                " publish_video) e atualize o secret FACEBOOK_PAGE_TOKEN.") if "OAuthException" in str(error) else ""
        print(f"::error title=Facebook não publicou::{str(error)[:300]}{hint}")
        summary = os.getenv("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as handle:
                handle.write(f"### ⚠️ Facebook não publicou\n\n{str(error)[:500]}\n\n{hint}\n")
        raise SystemExit(1)
