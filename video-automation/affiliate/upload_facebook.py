#!/usr/bin/env python3
"""Publica o Short do horário como Reel na Página do Facebook (Graph API).

Fluxo oficial de Reels da Página: upload_phase=start -> envio do arquivo para
rupload.facebook.com -> upload_phase=finish com video_state=PUBLISHED.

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

GRAPH = f"https://graph.facebook.com/{os.getenv('FACEBOOK_GRAPH_VERSION', 'v23.0')}"


def find_short(date: str, slot: int) -> tuple[Path, dict]:
    root = Path(f"video-automation/output/affiliate/instagram/{date}")
    for sidecar in root.glob(f"{slot:02d}-short-*.json"):
        meta = json.loads(sidecar.read_text(encoding="utf-8"))
        if int(meta.get("slot", 0)) == slot and meta.get("content_type") == "instagram_short":
            return Path(meta["video"]), meta
    raise RuntimeError(f"Nenhum Short gerado para {date} slot {slot}.")


def facebook_caption(meta: dict) -> str:
    """Legenda do Reel: gancho + passo a passo + link (com UTM de Facebook) + aviso."""
    title = re.sub(r"\s*#shorts\b", "", meta["title"]).strip()
    desc = meta["description"].replace("utm_source=youtube", "utm_source=facebook")
    desc = desc.replace("utm_medium=shorts", "utm_medium=reels")
    desc = re.sub(r"\n*📺 MAIS DICAS NO CANAL:.*?\n", "\n", desc)  # link do YouTube não serve no Facebook
    desc = desc.replace("#shorts ", "").replace(" #shorts", "")
    return f"{title}\n\n{desc}"[:2200]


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
    video, meta = find_short(args.date, args.slot)
    caption = facebook_caption(meta)
    content_id = meta["content_id"]
    marker = f"{args.date}-slot-{args.slot:02d}-facebook-{content_id}.json"
    print(f"FACEBOOK_READY: {video.name} | {caption.splitlines()[0]}")
    if args.dry_run:
        check = requests.get(f"{GRAPH}/{page_id}", params={"fields": "name", "access_token": token}, timeout=30)
        if check.status_code != 200:
            raise RuntimeError(f"Token/Página do Facebook inválidos: {check.status_code} {check.text[:300]}")
        print(f"FACEBOOK_DRY_RUN_OK: Página '{check.json().get('name')}' acessível; nada publicado.")
        return 0
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if not args.test:
        from video_common import release_slot_published
        already = release_slot_published("instagram", args.date, args.slot, "facebook")
        if already:
            print(f"FACEBOOK_SKIP_SLOT_ALREADY_PUBLISHED: {already}")
            return 0
    video_id = publish(video, caption, page_id, token)
    status = wait_status(video_id, token)
    link = status.get("permalink_url") or f"https://www.facebook.com/reel/{video_id}"
    if link.startswith("/"):
        link = "https://www.facebook.com" + link
    print(f"FACEBOOK_REEL_PUBLISHED: {link} | status={json.dumps(status.get('status', {}), ensure_ascii=False)}")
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
        raise SystemExit(1)
