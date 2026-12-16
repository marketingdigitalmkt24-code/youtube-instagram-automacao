#!/usr/bin/env python3
"""Publish validated affiliate videos publicly to the explicitly selected YouTube channel."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from video_common import release_marker_exists, release_slot_published, upload_release_marker

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]


def verify_uploaded_video(youtube, video_id: str, expected_channel_id: str, expected_privacy: str = "public") -> None:
    """Confirm YouTube persisted the upload on the intended channel with the requested visibility."""
    for attempt in range(5):
        response = youtube.videos().list(part="snippet,status", id=video_id).execute()
        items = response.get("items", [])
        if items:
            item = items[0]
            actual_channel = item.get("snippet", {}).get("channelId", "")
            actual_privacy = item.get("status", {}).get("privacyStatus", "")
            if actual_channel != expected_channel_id:
                raise RuntimeError(f"Upload verification failed: video {video_id} belongs to channel {actual_channel}, expected {expected_channel_id}.")
            if actual_privacy != expected_privacy:
                raise RuntimeError(f"Upload verification failed: video {video_id} privacy is {actual_privacy}, expected {expected_privacy}.")
            print(f"YOUTUBE_UPLOAD_VERIFIED: https://www.youtube.com/watch?v={video_id} | channel={actual_channel} | privacy={actual_privacy}", flush=True)
            return
        if attempt < 4:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"YouTube upload {video_id} was accepted but could not be read back for verification.")


def validate_spoken_keyword(subtitles: Path, metadata: dict) -> None:
    keyword = str(metadata.get("primary_keyword") or "").strip()
    spoken = str(metadata.get("spoken_keyword") or "").strip()
    if not keyword or not spoken:
        raise RuntimeError("Palavra-chave principal e expressão falada precisam estar configuradas.")
    raw_subtitles = subtitles.read_text(encoding="utf-8")
    # SRT cues split narration into timed cards. Remove cue numbers/timecodes
    # and join caption text before matching so a phrase crossing a cue boundary
    # is still validated as spoken, without weakening the content check.
    caption_lines = []
    for line in raw_subtitles.splitlines():
        stripped = line.strip()
        if not stripped or stripped.isdigit() or "-->" in stripped:
            continue
        caption_lines.append(stripped)
    subtitle_text = re.sub(r"\\s+", " ", " ".join(caption_lines)).casefold()
    normalized_spoken = re.sub(r"\\s+", " ", spoken.casefold()).strip()
    if normalized_spoken not in subtitle_text:
        raise RuntimeError(f"A expressão natural planejada não aparece na legenda/narração: {spoken}")


def validate_video(video: Path, metadata: dict):
    thumbnail = Path(metadata["thumbnail"])
    subtitles = Path(metadata["subtitles"])
    if not video.is_file() or video.stat().st_size < 100_000:
        raise RuntimeError("MP4 ausente ou abaixo do tamanho mínimo.")
    if not thumbnail.is_file() or thumbnail.stat().st_size < 10_000:
        raise RuntimeError("Thumbnail ausente ou inválida.")
    if not subtitles.is_file() or subtitles.stat().st_size < 20:
        raise RuntimeError("Legendas SRT ausentes ou vazias.")
    validate_spoken_keyword(subtitles, metadata)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,codec_name,width,height",
         "-of", "json", str(video)],
        capture_output=True, text=True, check=True,
    )
    data = json.loads(probe.stdout)
    streams = data.get("streams", [])
    image = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float(data.get("format", {}).get("duration", 0))
    vertical = metadata.get("video_format") == "vertical_9_16"
    size = (1080, 1920) if vertical else (1920, 1080)
    if not image or image.get("codec_name") != "h264" or (image.get("width"), image.get("height")) != size:
        raise RuntimeError("Vídeo precisa estar em H.264, " + ("1080x1920 vertical (Short)." if vertical
                           else "1920x1080 e horizontal 16:9."))
    if vertical and duration > 179:
        raise RuntimeError(f"Short acima de 3 minutos não é classificado como Short: {duration:.1f}s.")
    if not audio or audio.get("codec_name") != "aac":
        raise RuntimeError("Trilha de narração AAC ausente.")
    if duration < 8 or duration > 180:
        raise RuntimeError(f"Duração fora do intervalo permitido: {duration:.1f}s.")
    if not metadata.get("title") or not metadata.get("description") or not metadata.get("tags"):
        raise RuntimeError("Metadados SEO incompletos.")
    if metadata.get("channel") == "shopee":
        if not str(metadata.get("affiliate_url", "")).startswith("https://"):
            raise RuntimeError("Link oficial de afiliado ausente.")
        if metadata.get("source") != "Shopee Affiliate API productOfferV2":
            raise RuntimeError("Origem do produto não validada.")
    if metadata.get("channel") == "instagram":
        if "https://www.agenciamkt.top/" not in metadata["description"]:
            raise RuntimeError("Link de destino da Agência MKT ausente na descrição.")
    return duration


def youtube_client(channel: str):
    client_id = os.getenv("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.getenv("YOUTUBE_CLIENT_SECRET", "").strip()
    refresh_name = "YOUTUBE_REFRESH_TOKEN_SHOPEE" if channel == "shopee" else "YOUTUBE_REFRESH_TOKEN_INSTAGRAM"
    # Each channel must use its own OAuth refresh token; never fall back to VivaLeve.
    refresh_token = os.getenv(refresh_name, "").strip()
    if not all((client_id, client_secret, refresh_token)):
        raise RuntimeError(f"Configure YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET e o token exclusivo {refresh_name}.")
    credentials = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=SCOPES,
    )
    credentials.refresh(Request())
    return build("youtube", "v3", credentials=credentials, cache_discovery=False)


CAPTION_SCOPES = ("/auth/youtube.force-ssl", "/auth/youtubepartner", "/auth/youtube")


def upload_captions(channel: str, video_id: str, srt_path: str) -> bool:
    """Envia a legenda falada (.srt pt-BR) quando o token permitir; nunca derruba o upload.

    captions.insert exige o escopo youtube.force-ssl. O token é renovado sem pedir
    escopos (o Google devolve todos os já autorizados): se ele não tiver a permissão,
    só registra o aviso e o YouTube continua usando a legenda automática.
    Desligar: YOUTUBE_UPLOAD_CAPTIONS=false.
    """
    if os.getenv("YOUTUBE_UPLOAD_CAPTIONS", "true").strip().lower() == "false":
        return False
    path = Path(srt_path or "")
    if not path.is_file() or path.stat().st_size < 20:
        print("YOUTUBE_CAPTIONS_SKIPPED: legenda .srt não encontrada.", flush=True)
        return False
    refresh_name = "YOUTUBE_REFRESH_TOKEN_SHOPEE" if channel == "shopee" else "YOUTUBE_REFRESH_TOKEN_INSTAGRAM"
    try:
        credentials = Credentials(
            token=None, refresh_token=os.getenv(refresh_name, "").strip(),
            token_uri="https://oauth2.googleapis.com/token",
            client_id=os.getenv("YOUTUBE_CLIENT_ID", "").strip(),
            client_secret=os.getenv("YOUTUBE_CLIENT_SECRET", "").strip(),
        )
        credentials.refresh(Request())
        granted = list(getattr(credentials, "granted_scopes", None) or [])
        if granted and not any(g.endswith(s) for g in granted for s in CAPTION_SCOPES):
            print("YOUTUBE_CAPTIONS_SKIPPED: o token não tem o escopo youtube.force-ssl "
                  "(o YouTube usa a legenda automática; o texto falado já está na descrição).", flush=True)
            return False
        youtube = build("youtube", "v3", credentials=credentials, cache_discovery=False)
        youtube.captions().insert(
            part="snippet",
            body={"snippet": {"videoId": video_id, "language": "pt-BR", "name": "Português", "isDraft": False}},
            media_body=MediaFileUpload(str(path), mimetype="application/octet-stream", resumable=False),
        ).execute()
        print(f"YOUTUBE_CAPTIONS_OK: legenda pt-BR enviada para {video_id}", flush=True)
        return True
    except Exception as error:
        print(f"YOUTUBE_CAPTIONS_SKIPPED: {type(error).__name__}: {str(error)[:200]}", flush=True)
        return False


def expected_channel_id(youtube, channel: str) -> str:
    mine = youtube.channels().list(part="id,snippet", mine=True, maxResults=50).execute()
    mine_ids = {item.get("id") for item in mine.get("items", [])}
    if channel == "shopee":
        handle = os.getenv("YOUTUBE_CHANNEL_HANDLE_SHOPEE", "Achadinhos_na_internet-k7l").strip().lstrip("@")
        result = youtube.channels().list(part="id,snippet", forHandle=handle).execute()
        matches = result.get("items", [])
        if len(matches) != 1:
            raise RuntimeError(f"Não foi possível resolver o canal Shopee pelo identificador @{handle}.")
        expected = matches[0]["id"]
    else:
        expected = os.getenv("YOUTUBE_CHANNEL_ID_INSTAGRAM", "UCvSLu2M778ex3WsBlGtGv3g").strip()
    if not expected or expected not in mine_ids:
        available = []
        for item in mine.get("items", []):
            snippet = item.get("snippet") or {}
            available.append(f"{snippet.get('title', 'Canal sem título')} [{item.get('id', 'sem ID')}]")
        available_text = "; ".join(available) if available else "nenhum canal retornado pela conta OAuth"
        raise RuntimeError(
            f"O OAuth conectado não tem acesso ao canal configurado ({expected}). "
            f"Canais acessíveis por este token: {available_text}. "
            "Autorize novamente com a conta Google proprietária/gerenciadora do canal correto. "
            "Nenhum vídeo foi enviado."
        )
    print(f"YOUTUBE_TARGET_CHANNEL_OK: {expected} ({channel})", flush=True)
    return expected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel", choices=("shopee", "instagram"), required=True)
    parser.add_argument("--date", required=True)
    # 1-2 vídeos longos (até 10 se configurado), 11 teste; 21-35 Shorts, 39 teste de Short.
    parser.add_argument("--slot", type=int, choices=[*range(1, 12), *range(21, 37), 39], required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--check-channel", action="store_true", help="Validate OAuth and expected YouTube channel without uploading")
    args = parser.parse_args()
    if args.check_channel:
        youtube = youtube_client(args.channel)
        expected_channel_id(youtube, args.channel)
        print("OAUTH_CHANNEL_VALIDATION_OK: nenhum vídeo foi publicado.", flush=True)
        return 0

    root = Path(f"video-automation/output/affiliate/{args.channel}/{args.date}")
    candidates = []
    for sidecar in root.glob("*.json"):
        try:
            metadata = json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if metadata.get("channel") == args.channel and str(metadata.get("date")) == args.date and int(metadata.get("slot", 0)) == args.slot:
            candidates.append((sidecar, metadata))
    if len(candidates) != 1:
        raise RuntimeError(f"Esperado exatamente um vídeo para {args.channel} {args.date} slot {args.slot}; encontrados {len(candidates)}.")
    sidecar, metadata = candidates[0]
    video = Path(metadata["video"])
    duration = validate_video(video, metadata)
    content_id = str(metadata.get("content_id", "")).strip()
    if not content_id:
        raise RuntimeError("Identificador editorial ausente.")
    prefix = ("product" if args.channel == "shopee"
              else "short" if metadata.get("content_type") == "instagram_short" else "topic")
    marker_name = f"{args.date}-slot-{args.slot:02d}-{prefix}-{content_id}.json"
    print(f"READY: {video.name} | {metadata['title']} | duration={duration:.1f}s", flush=True)

    if args.dry_run:
        print("DRY_RUN_OK: vídeo, SEO, thumbnail e legendas validados; nenhum upload executado.")
        return 0
    if os.getenv("YOUTUBE_PUBLIC_PUBLISH_APPROVED", "").lower() != "true":
        raise RuntimeError("Publicação pública não foi autorizada pela configuração deste workflow.")

    if release_marker_exists(args.channel, args.date, marker_name):
        print(f"YOUTUBE_SKIP_DUPLICATE: {marker_name}", flush=True)
        return 0
    already = release_slot_published(args.channel, args.date, args.slot, prefix)
    if already and not os.getenv("ALLOW_REPUBLISH_SLOT"):
        print(f"YOUTUBE_SKIP_SLOT_ALREADY_PUBLISHED: {already}", flush=True)
        return 0

    youtube = youtube_client(args.channel)
    channel_id = expected_channel_id(youtube, args.channel)
    category_id = "26" if args.channel == "shopee" else "22"
    request = youtube.videos().insert(
        part="snippet,status",
        body={
            "snippet": {
                "title": metadata["title"][:100],
                "description": metadata["description"][:5000],
                "categoryId": category_id,
                "tags": metadata["tags"][:30],
                "defaultLanguage": "pt-BR",
                "defaultAudioLanguage": "pt-BR",
            },
            "status": {
                "privacyStatus": "public",
                "selfDeclaredMadeForKids": False,
            },
        },
        media_body=MediaFileUpload(str(video), mimetype="video/mp4", resumable=True),
        notifySubscribers=True,
    )
    response = request.execute()
    video_id = response.get("id")
    if not video_id:
        raise RuntimeError("O YouTube não retornou o ID do vídeo enviado.")
    try:
        youtube.thumbnails().set(
            videoId=video_id,
            media_body=MediaFileUpload(str(metadata["thumbnail"]), mimetype="image/jpeg"),
        ).execute()
    except Exception as error:
        # Antes a recusa da thumbnail abortava sem ledger e o próximo disparo duplicava o vídeo.
        print(f"YOUTUBE_THUMBNAIL_WARNING: vídeo {video_id} publicado sem thumbnail personalizada: {error}", flush=True)
    marker = {
        "channel": args.channel,
        "channel_id": channel_id,
        "video_id": video_id,
        "date": args.date,
        "slot": args.slot,
        "content_id": content_id,
        "title": metadata["title"],
        "privacy_status": "public",
        "marker_name": marker_name,
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "uploaded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "github_run": os.getenv("GITHUB_RUN_ID", ""),
    }
    for attempt in range(3):
        try:
            upload_release_marker(args.channel, args.date, marker_name, marker)
            break
        except Exception as error:
            if attempt == 2:
                print(f"YOUTUBE_LEDGER_WRITE_FAILED: vídeo {video_id} publicado mas não registrado. {error}", flush=True)
                raise
            time.sleep(5 * (attempt + 1))
    # Registrado antes da verificação: se ela falhar, um novo disparo não reenvia o vídeo.
    try:
        verify_uploaded_video(youtube, video_id, channel_id, "public")
    except Exception as error:
        # O vídeo já foi enviado e registrado; se a conferência só falhou por falta de
        # cota, não derruba o job (antes isso pulava o Facebook do mesmo horário).
        if "quota" not in str(error).lower():
            raise
        print(f"YOUTUBE_VERIFY_SKIPPED_QUOTA: {video_id} enviado; conferência adiada (cota do dia acabou).", flush=True)
    # Legenda enviada custa 400 unidades de cota: só nos vídeos horizontais (os que o
    # Google indexa e que levam ao link). Shorts ficam com a legenda automática do
    # YouTube + o texto falado na descrição (em 12/12 a cota acabou com legenda em tudo).
    if prefix != "short" or os.getenv("YOUTUBE_CAPTIONS_SHORTS", "").lower() == "true":
        upload_captions(args.channel, video_id, str(metadata.get("subtitles", "")))
    print(f"YOUTUBE_PUBLIC_UPLOAD_OK: https://www.youtube.com/watch?v={video_id}", flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"YOUTUBE_PUBLISH_ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
