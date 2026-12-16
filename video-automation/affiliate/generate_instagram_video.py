#!/usr/bin/env python3
"""Generate original Instagram education videos for the agency channel."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import tempfile
import unicodedata
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import edge_tts
from PIL import Image, ImageDraw, ImageOps
from youtube_agent_research import (build_tags, hashtags_line, load_learnings,
                                    log_seo, merge_search_phrase, relevant_suggestions,
                                    research_keyword, seo_audit)

from video_common import (
    INSTAGRAM_PROFILE_URL,
    W, H, gradient_background, get_font, draw_wrapped, wrap_text, build_srt,
    render_video, make_thumbnail, used_content_ids, content_history,
)

OUT = Path("video-automation/output/affiliate/instagram")
TOPICS = Path("video-automation/affiliate/instagram_topics.json")
VOICE = os.getenv("AFFILIATE_TTS_VOICE", "pt-BR-FranciscaNeural")
ANGLES = ["checklist", "erros comuns", "passo a passo", "mito ou verdade", "plano de ação"]


def current_slot() -> int:
    from schedule_plan import times_for
    now = datetime.now(ZoneInfo("America/Sao_Paulo"))
    schedule = times_for(now.date().isoformat())
    return min(
        range(len(schedule)),
        key=lambda index: abs((now.hour * 60 + now.minute) - (schedule[index][0] * 60 + schedule[index][1])),
    ) + 1


# A lesson family (e.g. "bio" in 10 niches) only returns after this many days,
# so the audience does not see the same lesson with a different niche every day.
FAMILY_COOLDOWN_DAYS = int(os.getenv("INSTAGRAM_FAMILY_COOLDOWN_DAYS", "4"))
# When every topic has aired, the oldest one returns with a NEW angle, never
# sooner than this (the catalog holds 40+ days of material, so this always fits).
RECYCLE_MIN_DAYS = int(os.getenv("INSTAGRAM_RECYCLE_MIN_DAYS", "30"))


def topic_family_id(content_id: str) -> str:
    """Group niche variants of the same lesson (e.g. seg-04-01 and seg-04-10)."""
    clean_id = re.sub(r"-angle[1-5]$", "", str(content_id))
    return re.sub(r"-\d{2}$", "", clean_id)


def _stable_angle(content_id: str, uses: int) -> int:
    import hashlib
    base = int(hashlib.sha256(content_id.encode("utf-8")).hexdigest()[:8], 16)
    return (base + uses) % len(ANGLES)


def viral_affinity(topic: dict, viral_terms: dict | None) -> int:
    """0–3: quanto o tema se parece com os vídeos do canal que passaram de 2× a mediana.

    Usa os termos de `viral_terms` (seo_performance_review.viral_detection) no
    título/problema do tema. Em faixas inteiras para a rotação continuar valendo
    entre temas parecidos (nunca repete tema: só muda a ordem dos inéditos).
    """
    if not viral_terms:
        return 0
    from youtube_agent_research import terms as _terms
    text = " ".join(str(topic.get(k, "")) for k in ("subject", "search_keyword", "keyword", "problem"))
    score = sum(float(viral_terms.get(t, 0)) for t in set(_terms(text)))
    return 3 if score >= 4 else 2 if score >= 2 else 1 if score >= 0.75 else 0


def select_topic(run_date: str, slot: int, topics: list[dict],
                 history: dict[str, list[str]] | None = None,
                 viral_terms: dict | None = None) -> tuple[dict, int, str]:
    """Pick a topic that is new to the channel and from a lesson family not aired recently.

    Order of preference:
      1. never-published topic whose family rested FAMILY_COOLDOWN_DAYS (least recently aired first);
      2. never-published topic from any family not aired today;
      3. recycle: the topic aired longest ago (>= RECYCLE_MIN_DAYS), with a new angle.
    Evergreen lessons come before approved trends at every level.
    """
    if history is None:
        history = content_history("instagram", "topic")
    by_id: dict[str, list[str]] = {}
    for key, dates in history.items():
        by_id.setdefault(re.sub(r"-angle[1-5]$", "", key), []).extend(
            d for d in dates if d <= run_date)
    family_last: dict[str, str] = {}
    for key, dates in by_id.items():
        if dates:
            fam = topic_family_id(key)
            family_last[fam] = max(family_last.get(fam, ""), max(dates))
    today = date.fromisoformat(run_date)

    def days_since(day: str | None) -> int:
        return 10_000 if not day else (today - date.fromisoformat(day)).days

    evergreen = [t for t in topics if t.get("campaign") == "followers_growth" and not t.get("trend_source")]
    trends = [t for t in reversed(topics) if t.get("campaign") == "followers_growth" and t.get("trend_source") and t.get("editorial_status") == "approved"]
    # Tiers: real problems people search on YouTube > curated lessons > news
    # trends > the 30 lessons repeated across 10 niches (seg-XX-NN).
    real = [t for t in evergreen if t.get("real_problem")]
    niche_copies = [t for t in evergreen if re.match(r"seg-\d{2}-\d{2}$", str(t.get("id", "")))]
    curated = [t for t in evergreen if t not in real and t not in niche_copies]
    valid: list[tuple[int, dict]] = []
    for rank, group in enumerate((real, curated, trends, niche_copies)):
        for topic in group:
            try:
                validate_topic(topic)
            except ValueError as exc:
                print(f"TOPIC_REJECTED_EDITORIAL: {topic.get('id')}: {exc}")
                continue
            valid.append((rank, topic))
    if not valid:
        raise RuntimeError("Nenhum tema aprovado no catálogo do Instagram.")

    import hashlib

    def rotation(topic: dict) -> str:
        # Deterministic shuffle per date+slot: lessons AND niches (loja, salão,
        # barbearia...) alternate instead of following the catalog order.
        return hashlib.sha256(f"{run_date}|{slot}|{topic['id']}".encode("utf-8")).hexdigest()

    def pick(candidates, key):
        if not candidates:
            return None
        rank, topic = min(candidates, key=key)
        uses = len(by_id.get(topic["id"], []))
        angle = _stable_angle(topic["id"], uses)
        if uses:
            print(f"TOPIC_RECYCLED: {topic['id']} (última vez {max(by_id[topic['id']])}, ângulo {ANGLES[angle]})")
        family = topic_family_id(topic["id"])
        print(f"TOPIC_SELECTED: {topic['id']} família={family} "
              f"família_ultima={family_last.get(family, 'nunca')}")
        return topic, angle, topic["id"]

    def choose(pool):
        fresh = [(r, t) for r, t in pool if not by_id.get(t["id"])]
        rested = [(r, t) for r, t in fresh
                  if days_since(family_last.get(topic_family_id(t["id"]))) >= FAMILY_COOLDOWN_DAYS]
        # Temas em alta (trending) saem antes dos outros inéditos; depois, os
        # parecidos com os virais do próprio canal (≥2× a mediana de views/dia).
        chosen = pick(rested, lambda rt: (rt[0], not rt[1].get("trending"),
                                          -viral_affinity(rt[1], viral_terms),
                                          family_last.get(topic_family_id(rt[1]["id"]), ""), rotation(rt[1])))
        if chosen:
            return chosen
        not_today = [(r, t) for r, t in fresh
                     if days_since(family_last.get(topic_family_id(t["id"]))) >= 1]
        chosen = pick(not_today, lambda rt: (family_last.get(topic_family_id(rt[1]["id"]), ""), rt[0], rotation(rt[1])))
        if chosen:
            return chosen
        recyclable = [(r, t) for r, t in pool
                      if days_since(max(by_id.get(t["id"], [""]) or [""]) or None) >= RECYCLE_MIN_DAYS
                      and days_since(family_last.get(topic_family_id(t["id"]))) >= 1]
        return pick(recyclable, lambda rt: (max(by_id.get(rt[1]["id"], [""]) or [""]), rt[0], rotation(rt[1])))

    # Only real problems: a new one, or a real one aired 30+ days ago with a new
    # angle. Generic lessons/trends are an emergency reserve, never the default.
    chosen = choose([(r, t) for r, t in valid if r == 0]) or choose(valid)
    if chosen:
        return chosen
    raise RuntimeError("Não há temas inéditos e aprovados de famílias diferentes para este dia. Publicação bloqueada para evitar vídeos repetitivos.")

def make_scene(topic: dict, angle: int, output: Path, scene_index: int = 0,
              photo_path: Path | None = None):
    """Prepare a clean photographic scene; narration captions are rendered separately."""
    if photo_path is None or not Path(photo_path).is_file():
        raise RuntimeError("Cena fotográfica licenciada ausente; cartões gráficos não são aceitos.")
    with Image.open(photo_path) as source:
        image = ImageOps.fit(
            source.convert("RGB"), (1920, 1080),
            method=Image.Resampling.LANCZOS, centering=(0.5, 0.48),
        ).convert("RGBA")
    # Subtle lower gradient preserves photographic detail while improving
    # contrast for the separately timed captions. No title cards or logos.
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    pixels = overlay.load()
    for y in range(650, 1080):
        alpha = int(150 * ((y - 650) / 430) ** 1.7)
        for x in range(1920):
            pixels[x, y] = (5, 8, 14, alpha)
    image = Image.alpha_composite(image, overlay).convert("RGB")
    image.save(output, "JPEG", quality=93, optimize=True)


def fetch_free_instagram_scene_photos(topic: dict, output_paths: list[Path]) -> list[dict]:
    """Download four distinct real CC0 photographs from a verified Wikimedia library."""
    import hashlib
    import time
    import requests

    if len(output_paths) != 4:
        raise RuntimeError("A produção exige quatro cenas fotográficas distintas.")

    # Direct original-file URLs were checked against each Commons file page and
    # its CC0 1.0 license. Avoid people whose faces are identifiable where possible.
    library = {
        "phone": [
            {
                "title": "Woman using an iPhone.jpg",
                "artist": "Kristin Hardwick",
                "url": "https://upload.wikimedia.org/wikipedia/commons/d/dc/Woman_using_an_iPhone.jpg",
                "page": "https://commons.wikimedia.org/wiki/File:Woman_using_an_iPhone.jpg",
            },
            {
                "title": "Phone camera loop.jpg",
                "artist": "FrancioT",
                "url": "https://upload.wikimedia.org/wikipedia/commons/1/1c/Phone_camera_loop.jpg",
                "page": "https://commons.wikimedia.org/wiki/File:Phone_camera_loop.jpg",
            },
        ],
        "creator": [
            {
                "title": "Video Camera & Microphone.jpg",
                "artist": "Panelxf",
                "url": "https://upload.wikimedia.org/wikipedia/commons/4/45/Video_Camera_%26_Microphone.jpg",
                "page": "https://commons.wikimedia.org/wiki/File:Video_Camera_%26_Microphone.jpg",
            },
            {
                "title": "Phone camera loop.jpg",
                "artist": "FrancioT",
                "url": "https://upload.wikimedia.org/wikipedia/commons/1/1c/Phone_camera_loop.jpg",
                "page": "https://commons.wikimedia.org/wiki/File:Phone_camera_loop.jpg",
            },
        ],
        "workspace": [
            {
                "title": "Woman working behind computer.jpg",
                "artist": "PxHere",
                "url": "https://upload.wikimedia.org/wikipedia/commons/d/d0/Woman_working_behind_computer.jpg",
                "page": "https://commons.wikimedia.org/wiki/File:Woman_working_behind_computer.jpg",
            },
            {
                "title": "Office with computer.jpg",
                "artist": "jons2",
                "url": "https://upload.wikimedia.org/wikipedia/commons/6/68/Office_with_computer.jpg",
                "page": "https://commons.wikimedia.org/wiki/File:Office_with_computer.jpg",
            },
            {
                "title": "A personal computer.jpg",
                "artist": "LarryBroom",
                "url": "https://upload.wikimedia.org/wikipedia/commons/3/3f/A_personal_computer.jpg",
                "page": "https://commons.wikimedia.org/wiki/File:A_personal_computer.jpg",
            },
        ],
    }
    scene_groups = ["phone", "phone", "creator", "workspace"]
    rotation = hashlib.sha256(
        str(topic.get("id") or topic.get("keyword") or "instagram").encode("utf-8")
    ).digest()[0] % 2
    groups = [
        library["phone"],
        library["phone"],
        library["creator"],
        library["workspace"],
    ]
    # Rotate the phone photos between videos to avoid an identical first two scenes.
    if rotation:
        groups[0], groups[1] = groups[1], groups[0]

    headers = {
        "User-Agent": "AgenciaMKTYouTube/1.0 (https://www.agenciamkt.top/)",
        "Referer": "https://commons.wikimedia.org/",
    }
    def download_asset(url: str):
        last_response = None
        for attempt in range(5):
            response = requests.get(url, headers=headers, timeout=35)
            if response.status_code == 429 or response.status_code >= 500:
                last_response = response
                retry_after = response.headers.get("Retry-After", "")
                try:
                    delay = min(30, max(3, int(retry_after)))
                except ValueError:
                    delay = min(30, 3 * (attempt + 1))
                time.sleep(delay)
                continue
            response.raise_for_status()
            return response
        if last_response is not None:
            last_response.raise_for_status()
        raise RuntimeError("Download de imagem falhou após várias tentativas.")

    used_titles: set[str] = set()
    attributions: list[dict] = []
    for index, (candidates, destination) in enumerate(zip(groups, output_paths)):
        last_error = None
        selected = None
        for asset in candidates:
            if asset["title"] in used_titles:
                continue
            try:
                response = download_asset(asset["url"])
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(response.content)
                with Image.open(destination) as photo:
                    photo.verify()
                selected = asset
                break
            except Exception as exc:
                last_error = exc
                destination.unlink(missing_ok=True)
        if selected is None:
            raise RuntimeError(
                f"Não foi possível baixar foto CC0 válida para a cena {index + 1}: {last_error}"
            )
        used_titles.add(selected["title"])
        attributions.append({
            "source": "Wikimedia Commons",
            "title": selected["title"],
            "artist": selected["artist"],
            "license": "CC0 1.0",
            "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
            "source_url": selected["page"],
            "search_query": "curated verified CC0 photo library",
        })
    return attributions



def generate_original_motion_graphics(topic: dict, output_paths: list[Path],
                                     durations: list[float] | None = None) -> list[dict]:
    """Render four original animated scenes built from this lesson's own text.

    Hook, problem, practical tip (as an animated checklist) and result/CTA are
    drawn frame by frame (see motion_scenes.py), so every chapter shows exactly
    what the narration is saying. No external footage, watermark or brand logo.
    """
    from motion_scenes import render_topic_scenes

    if len(output_paths) != 4:
        raise RuntimeError("A produção exige quatro cenas animadas.")
    durations = list(durations or [12.0] * 4)
    render_topic_scenes(topic, output_paths, durations)
    labels = ["Gancho", "O problema", "A solução", "Resultado"]
    print("INSTAGRAM_ORIGINAL_MOTION_GRAPHICS_READY: 4 topic-led animated scenes")
    return [{
        "source": "Gráficos animados originais",
        "title": f"{index + 1:02d} — {label}: {topic.get('subject', '')}",
        "artist": "Agência MKT — gerado automaticamente",
        "license": "Arte original gerada para este vídeo",
        "license_url": "",
        "source_url": "",
        "media_type": "original_motion_graphics",
    } for index, label in enumerate(labels)]


def fetch_free_instagram_scene_videos(topic: dict, output_paths: list[Path],
                                      durations: list[float] | None = None) -> list[dict]:
    """Find and download four distinct openly licensed moving clips from Wikimedia Commons.

    Only CC0, public-domain and commercial-use Creative Commons licenses are accepted.
    Non-commercial and no-derivatives licenses are rejected. If four valid clips cannot
    be found, generation fails closed rather than silently reverting to still photos.
    """
    import html
    import requests
    import subprocess

    if len(output_paths) != 4:
        raise RuntimeError("A produção exige quatro clipes de vídeo distintos.")

    api = "https://commons.wikimedia.org/w/api.php"
    headers = {
        "User-Agent": "AgenciaMKTYouTube/1.0 (https://www.agenciamkt.top/)",
        "Referer": "https://commons.wikimedia.org/",
    }
    # Use only context-neutral close-ups that visibly support Instagram tutorials.
    # Avoid arbitrary news footage, landscapes, public events and identifiable strangers.
    # Search the actual lesson first. Generic phone footage is not evidence that
    # the scene illustrates a topic such as bio, hashtags, analytics or Reels editing.
    topic_terms = []
    for field in ("search_keyword", "subject", "keyword", "problem", "tip"):
        value = str(topic.get(field) or "").strip()
        if value:
            topic_terms.append(value[:100])
    topic_terms.extend([
        f"{topic.get('search_keyword', '')} tutorial demonstration",
        f"{topic.get('subject', '')} example",
    ])
    topic_terms = list(dict.fromkeys(" ".join(term.split()) for term in topic_terms if term.strip()))
    # Commons metadata is inconsistent: some genuinely relevant close-ups are
    # titled simply "phone repair" or "mobile phone". Accept those descriptions,
    # while retaining a strict device-context requirement and the unrelated-scene
    # denylist below.
    required_visual_patterns = (
        ("smartphone", "hand"), ("smart phone", "hand"),
        ("mobile phone", "hand"), ("cell phone", "hand"),
        ("phone screen",), ("smartphone screen",), ("mobile screen",),
        ("video editing", "screen"), ("editing video", "phone"),
        ("typing", "phone"), ("touchscreen",), ("app interface",),
        ("mobile application", "screen"), ("iphone", "screen"),
        ("android phone", "screen"), ("computer screen", "editing"),
        ("phone repair",), ("mobile phone repair",), ("smartphone repair",),
        ("ultrasonic cleaning", "mobile phone"), ("mobile phone",),
        ("smartphone",), ("cell phone",), ("cellphone",), ("mobile device",),
    )
    reject_terms = (
        "landscape", "mountain", "beach", "forest", "waterfall", "sunset",
        "wildlife", "storm", "hurricane", "flood", "earthquake", "war",
        "military", "politic", "election", "president", "biden", "trump",
        "news report", "journalist", "protest", "riot", "disaster",
        "hunger", "death", "catastrophic", "new yorker", "nigeria",
        "southwest florida", "celtic knot", "football", "soccer",
        "travel", "tourist", "cityscape", "portrait", "closeup face",
        "woman speaking", "man speaking", "people talking",
    )
    candidates = []
    seen_titles = set()
    for term in topic_terms:
        term = " ".join(term.split()).strip()
        if not term:
            continue
        params = {
            "action": "query", "format": "json", "generator": "search",
            "gsrnamespace": 6, "gsrlimit": 30,
            "gsrsearch": f"{term} filetype:video",
            "prop": "imageinfo", "iiprop": "url|extmetadata|size|mime",
        }
        try:
            response = requests.get(api, params=params, headers=headers, timeout=25)
            response.raise_for_status()
            pages = response.json().get("query", {}).get("pages", {})
        except Exception as exc:
            print(f"COMMONS_VIDEO_SEARCH_RETRY: {term}: {type(exc).__name__}: {exc}")
            continue
        for page in pages.values():
            title = page.get("title", "")
            if title in seen_titles:
                continue
            info = (page.get("imageinfo") or [{}])[0]
            mime = str(info.get("mime") or "").lower()
            if not mime.startswith("video/") or int(info.get("size") or 0) > 100_000_000:
                continue
            meta = info.get("extmetadata") or {}
            plain_title = title.removeprefix("File:").casefold()
            plain_description = html.unescape(re.sub(
                r"<[^>]+>", " ", meta.get("ImageDescription", {}).get("value", "")
            )).casefold()
            searchable = f"{plain_title} {plain_description}"
            # Require meaningful overlap with this particular lesson, not just
            # a generic smartphone/device mention.
            topic_text = " ".join(str(topic.get(key, "")) for key in
                                  ("search_keyword", "subject", "keyword", "problem", "tip")).casefold()
            stop = {"para", "como", "sobre", "mais", "menos", "uma", "com", "sem", "seu",
                    "sua", "isso", "este", "esta", "voce", "pelo", "pela", "quando", "porque",
                    "instagram", "perfil", "conteudo", "publico"}
            topic_words = {word for word in re.findall(r"[a-z0-9]+", unicodedata.normalize(
                "NFKD", topic_text).encode("ascii", "ignore").decode("ascii"))
                if len(word) >= 4 and word not in stop}
            visual_words = {word for word in re.findall(r"[a-z0-9]+", unicodedata.normalize(
                "NFKD", searchable).encode("ascii", "ignore").decode("ascii")) if len(word) >= 4}
            if topic_words and len(topic_words & visual_words) < 1:
                print(f"COMMONS_VIDEO_REJECTED_TOPIC_MISMATCH: {title}")
                continue
            if any(term in searchable for term in reject_terms):
                print(f"COMMONS_VIDEO_REJECTED_IRRELEVANT: {title}")
                continue
            if not any(all(term in searchable for term in pattern) for pattern in required_visual_patterns):
                print(f"COMMONS_VIDEO_REJECTED_NO_DEVICE_CONTEXT: {title}")
                continue
            license_name = html.unescape(re.sub(
                r"<[^>]+>", "", meta.get("LicenseShortName", {}).get("value", "")
            )).strip()
            license_lower = license_name.lower()
            if not (
                "cc0" in license_lower or "public domain" in license_lower
                or license_lower.startswith("cc by")
            ):
                continue
            if "cc by-sa" in license_lower:
                continue
            if any(term in license_lower for term in (
                "noncommercial", "non-commercial", " nc", "-nc", "nd ", "-nd", "no derivatives"
            )):
                continue
            url = info.get("url")
            if not url:
                continue
            seen_titles.add(title)
            candidates.append({
                "title": title.removeprefix("File:"),
                "artist": html.unescape(re.sub(
                    r"<[^>]+>", "", meta.get("Artist", {}).get("value", "")
                )).strip(),
                "license": license_name,
                "license_url": meta.get("LicenseUrl", {}).get("value", ""),
                "source_url": info.get("descriptionurl", ""),
                "url": url,
            })
        if len(candidates) >= 16:
            break

    if len(candidates) < 4:
        print(
            f"COMMONS_INSUFFICIENT_RELEVANT_CLIPS: {len(candidates)} found; "
            "using four original animated scenes built from this lesson instead."
        )
        return generate_original_motion_graphics(topic, output_paths, durations)

    attributions = []
    selected_titles = set()
    for index, destination in enumerate(output_paths):
        downloaded = False
        for asset in candidates:
            if asset["title"] in selected_titles:
                continue
            try:
                response = requests.get(asset["url"], headers=headers, timeout=60, stream=True)
                response.raise_for_status()
                destination.parent.mkdir(parents=True, exist_ok=True)
                total = 0
                with destination.open("wb") as stream:
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        if not chunk:
                            continue
                        total += len(chunk)
                        if total > 100_000_000:
                            raise RuntimeError("Clipe excede o limite de 100 MB.")
                        stream.write(chunk)
                probe = subprocess.run(
                    ["ffprobe", "-v", "error", "-select_streams", "v:0",
                     "-show_entries", "stream=codec_type:format=duration",
                     "-of", "default=noprint_wrappers=1:nokey=1", str(destination)],
                    capture_output=True, text=True, check=True,
                )
                values = [line.strip() for line in probe.stdout.splitlines() if line.strip()]
                duration_values = [float(value) for value in values if re.fullmatch(r"\d+(?:\.\d+)?", value)]
                if not duration_values or max(duration_values) < 3:
                    raise RuntimeError("Clipe sem faixa de vídeo válida ou com menos de 3 segundos.")
                # Reject files that merely wrap a still image in a video container.
                with tempfile.TemporaryDirectory() as motion_dir:
                    frame_a = Path(motion_dir) / "a.jpg"
                    frame_b = Path(motion_dir) / "b.jpg"
                    for stamp, frame in (("1", frame_a), ("2", frame_b)):
                        subprocess.run(
                            ["ffmpeg", "-y", "-v", "error", "-ss", stamp, "-i",
                             str(destination), "-frames:v", "1", str(frame)],
                            capture_output=True, check=True,
                        )
                    from PIL import Image, ImageChops, ImageStat
                    with Image.open(frame_a).convert("RGB") as first, Image.open(frame_b).convert("RGB") as second:
                        motion = sum(ImageStat.Stat(ImageChops.difference(first, second)).mean) / 3
                    if motion < 1.5:
                        raise RuntimeError("Arquivo rejeitado: não foi detectado movimento real entre quadros.")
                selected_titles.add(asset["title"])
                attributions.append({
                    "source": "Wikimedia Commons",
                    "title": asset["title"],
                    "artist": asset["artist"] or "autor não informado",
                    "license": asset["license"],
                    "license_url": asset["license_url"],
                    "source_url": asset["source_url"],
                    "media_type": "video",
                })
                downloaded = True
                print(f"INSTAGRAM_MOVING_CLIP_OK: scene={index + 1} title={asset['title']} license={asset['license']}")
                break
            except Exception as exc:
                destination.unlink(missing_ok=True)
                print(f"COMMONS_VIDEO_REJECTED: {asset['title']}: {type(exc).__name__}: {exc}")
        if not downloaded:
            raise RuntimeError(
                f"Não foi possível obter quatro clipes licenciados distintos; falha na cena {index + 1}."
            )
    return attributions


def chapter_durations(narration: str, topic: dict, duration: float, minimum: float = 3.5) -> list[float]:
    """Split the narration time into hook / problem / tip / closing chapters.

    Uses the same word-proportional timing as the burned captions, so each
    animated chapter appears while its part of the lesson is being spoken.
    """
    words = narration.split()
    total = max(len(words), 1)

    def word_index(fragment: str) -> int | None:
        fragment = " ".join(str(fragment).split()[:6]).lower()
        # Case-insensitive: the spoken script capitalizes the problem sentence.
        pos = narration.lower().find(fragment) if fragment else -1
        return None if pos < 0 else len(narration[:pos].split())

    problem_at = word_index(topic.get("problem", ""))
    tip_at = word_index(topic.get("tip", ""))
    if problem_at is None or tip_at is None or tip_at <= problem_at:
        return [duration / 4] * 4
    tip_end = tip_at + len(str(topic.get("tip", "")).split())
    # Hook chapter covers the opening up to the problem (at least `minimum`).
    marks = [problem_at / total * duration, tip_at / total * duration, tip_end / total * duration]
    # Problem text is typed on screen and the tip is a ticking checklist, so
    # those chapters get a little more room; the checklist stays 2 s longer.
    marks[0] = max(marks[0], minimum)
    marks[1] = max(marks[1], marks[0] + minimum + 2.5)
    marks[2] = min(max(marks[2] + 2.0, marks[1] + minimum + 2.5), duration - minimum)
    if marks[2] <= marks[1]:
        return [duration / 4] * 4
    bounds = [0.0, *marks, duration]
    return [bounds[i + 1] - bounds[i] for i in range(4)]


def render_instagram_storyboard(clips: list[Path], audio: Path, subtitles: Path, output: Path,
                                segments: list[float] | None = None):
    """Render four real moving-footage chapters with synchronized Portuguese captions."""
    import subprocess
    if len(clips) != 4:
        raise RuntimeError("O vídeo Instagram precisa de quatro clipes reais em movimento.")
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(audio)],
        capture_output=True, text=True, check=True,
    )
    duration = float(probe.stdout.strip())
    if duration < 8:
        raise RuntimeError("Narração muito curta para um vídeo útil.")
    if not segments or len(segments) != len(clips):
        segments = [duration / len(clips)] * len(clips)
    segments = [value * duration / sum(segments) for value in segments]
    args = ["ffmpeg", "-y", "-v", "error"]
    for clip, clip_seconds in zip(clips, segments):
        # Cada entrada é limitada à duração do capítulo (+1 s). Sem esse limite, uma
        # imagem fixa com -stream_loop -1 nunca termina e o FFmpeg trava (timeout nos testes).
        limit = f"{clip_seconds + 1:.3f}"
        if clip.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
            args += ["-loop", "1", "-framerate", "30", "-t", limit, "-i", str(clip)]
        else:
            args += ["-stream_loop", "-1", "-t", limit, "-i", str(clip)]
    args += ["-i", str(audio)]
    scene_filters = []
    scene_labels = []
    for index in range(len(clips)):
        segment_duration = segments[index]
        scene_filters.append(
            f"[{index}:v]fps=30,scale=1920:1080:force_original_aspect_ratio=increase,"
            f"crop=1920:1080,setsar=1,setpts=PTS-STARTPTS,"
            f"trim=duration={segment_duration:.3f},setpts=PTS-STARTPTS[v{index}]"
        )
        scene_labels.append(f"[v{index}]")
    caption_text = subtitles.read_text(encoding="utf-8")
    cue_pattern = re.compile(
        r"\d+\s*\n(\d{2}:\d{2}:\d{2},\d{3}) --> "
        r"(\d{2}:\d{2}:\d{2},\d{3})\n(.*?)(?=\n\s*\n|$)",
        re.S,
    )
    def cue_seconds(stamp: str) -> float:
        hours, minutes, remainder = stamp.split(":")
        seconds, millis = remainder.split(",")
        return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000
    cues = [
        (cue_seconds(match.group(1)), cue_seconds(match.group(2)),
         " ".join(match.group(3).split()))
        for match in cue_pattern.finditer(caption_text)
    ]
    if not cues:
        raise RuntimeError("Nenhuma legenda válida encontrada para queimar no vídeo.")
    with tempfile.TemporaryDirectory() as caption_dir:
        draw_filters = []
        font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        for index, (start_time, end_time, text) in enumerate(cues):
            caption_file = Path(caption_dir) / f"caption-{index:03d}.txt"
            caption_file.write_text(text, encoding="utf-8")
            safe_path = str(caption_file).replace(":", "\\:")
            draw_filters.append(
                f"drawtext=textfile='{safe_path}':fontfile='{font_path}':"
                "fontsize=44:fontcolor=white:borderw=2:bordercolor=black:"
                "box=1:boxcolor=black@0.68:boxborderw=18:"
                "x=(w-text_w)/2:y=h-text_h-95:"
                f"enable='between(t{chr(92)},{start_time:.3f}{chr(92)},{end_time:.3f})'"
            )
        filters = (
            ";".join(scene_filters) + ";" + "".join(scene_labels)
            + "concat=n=4:v=1:a=0" + "," + ",".join(draw_filters)
            + ",format=yuv420p[v]"
        )
        args += [
            "-filter_complex", filters, "-map", "[v]", "-map", "4:a",
            "-r", "30", "-t", f"{duration:.3f}", "-shortest",
            "-c:v", "libx264", "-preset", "medium", "-crf", "21",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", str(output),
        ]
        subprocess.run(args, check=True)
    if not output.is_file() or output.stat().st_size < 150_000:
        raise RuntimeError("O MP4 Instagram está ausente ou abaixo do tamanho mínimo.")
    with tempfile.TemporaryDirectory() as sample_dir:
        samples = []
        for index in range(4):
            sample = Path(sample_dir) / f"chapter-{index}.jpg"
            timestamp = sum(segments[:index]) + segments[index] * 0.6
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-ss", f"{timestamp:.3f}",
                 "-i", str(output), "-frames:v", "1", str(sample)],
                check=True,
            )
            if not sample.is_file() or sample.stat().st_size < 5_000:
                raise RuntimeError(f"Falha ao extrair quadro de validação da cena {index + 1}.")
            samples.append(sample)
        from PIL import Image, ImageChops, ImageStat
        for index in range(1, len(samples)):
            with Image.open(samples[index - 1]).convert("RGB") as previous, Image.open(samples[index]).convert("RGB") as current:
                difference = ImageStat.Stat(ImageChops.difference(previous, current)).mean
                if sum(difference) / 3 < 8:
                    raise RuntimeError("Render inválido: cenas repetidas ou sem movimento visual detectável.")
    print("INSTAGRAM_ANIMATED_SCENES_VALIDATED: 4 distinct moving scenes; audio and captions synchronized")
    return duration


def build_dynamic_captions(text: str, duration: float, output: Path, words_per_caption: int = 8):
    """Split narration at sentence boundaries into short timed caption cards."""
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", text.strip()) if part.strip()]
    chunks = []
    for sentence in sentences or [text.strip()]:
        words = sentence.split()
        for offset in range(0, len(words), words_per_caption):
            chunks.append(" ".join(words[offset:offset + words_per_caption]))
    weights = [max(1, len(chunk.split())) for chunk in chunks]
    total, cursor, rows = sum(weights), 0.0, []
    def stamp(value):
        ms = int(round(value * 1000))
        h, ms = divmod(ms, 3_600_000)
        m, ms = divmod(ms, 60_000)
        sec, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{sec:02d},{ms:03d}"
    for index, (chunk, weight) in enumerate(zip(chunks, weights), start=1):
        start = cursor
        end = duration if index == len(chunks) else min(duration, cursor + duration * weight / total)
        rows.append(f"{index}\n{stamp(start)} --> {stamp(end)}\n{chunk}\n")
        cursor = end
    output.write_text("\n".join(rows), encoding="utf-8")


def fetch_free_instagram_photo() -> tuple[Path | None, dict]:
    """Fetch a freely licensed person-with-phone photo from Wikimedia Commons."""
    import requests

    api = "https://commons.wikimedia.org/w/api.php"
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": "woman using smartphone portrait", "gsrnamespace": 6,
        "gsrlimit": 12, "prop": "imageinfo", "iiprop": "url|extmetadata",
        "iiurlwidth": 760,
    }
    headers = {"User-Agent": "AgenciaMKTYouTubeThumbnails/1.0 (free thumbnail builder)"}
    try:
        response = requests.get(api, params=params, headers=headers, timeout=12)
        response.raise_for_status()
        pages = response.json().get("query", {}).get("pages", {})
        allowed = {"cc0", "public domain"}
        for page in pages.values():
            info = (page.get("imageinfo") or [{}])[0]
            meta = info.get("extmetadata") or {}
            license_name = re.sub(r"<[^>]+>", "", meta.get("LicenseShortName", {}).get("value", "")).strip()
            if license_name.lower() not in allowed:
                continue
            url = info.get("thumburl") or info.get("url")
            if not url:
                continue
            image_response = requests.get(url, headers=headers, timeout=15)
            image_response.raise_for_status()
            photo_path = OUT / "free_thumbnail_person.jpg"
            photo_path.parent.mkdir(parents=True, exist_ok=True)
            photo_path.write_bytes(image_response.content)
            with Image.open(photo_path) as photo:
                photo.verify()
            attribution = {
                "source": "Wikimedia Commons",
                "title": page.get("title", ""),
                "artist": re.sub(r"<[^>]+>", "", meta.get("Artist", {}).get("value", "")),
                "license": license_name,
                "license_url": meta.get("LicenseUrl", {}).get("value", ""),
                "source_url": info.get("descriptionurl", ""),
            }
            return photo_path, attribution
    except Exception as exc:
        print(f"FREE_THUMBNAIL_PHOTO_FALLBACK: {type(exc).__name__}: {exc}")
    return None, {}


def make_instagram_thumbnail(
    topic: dict, angle: int, output: Path,
    title: str | None = None, photo_path: Path | None = None,
):
    """Build a bold orange 1280x720 thumbnail using a free photo when available."""
    image = Image.new("RGB", (1280, 720), (255, 105, 0))
    pixels = image.load()
    for y in range(720):
        for x in range(1280):
            glow = max(0.0, 1.0 - (((x - 930) / 650) ** 2 + ((y - 350) / 620) ** 2) ** 0.5)
            pixels[x, y] = (255, int(82 + 82 * glow), int(0 + 28 * glow))
    draw = ImageDraw.Draw(image)

    # Photo occupies the left side like the supplied reference. The image is
    # fetched only from Commons under an explicit free license; no paid API.
    if photo_path and Path(photo_path).is_file():
        try:
            with Image.open(photo_path) as original:
                photo = original.convert("RGB")
                photo = ImageOps.fit(photo, (560, 720), method=Image.Resampling.LANCZOS, centering=(0.5, 0.45))
                image.paste(photo, (0, 0))
            draw = ImageDraw.Draw(image)
            draw.rectangle((520, 0, 590, 720), fill=(255, 112, 0))
        except (OSError, ValueError):
            photo_path = None

    # If Commons is unavailable, keep the workflow fully offline-capable with
    # a clean illustrated smartphone/profile instead of a broken thumbnail.
    if not photo_path:
        draw.ellipse((65, 105, 480, 520), fill=(255, 190, 105), outline=(255, 230, 180), width=10)
        draw.rounded_rectangle((180, 155, 430, 610), radius=42, fill=(22, 25, 38), outline=(255, 255, 255), width=8)
        draw.rounded_rectangle((200, 195, 410, 570), radius=24, fill=(250, 245, 238))
        draw.ellipse((260, 230, 350, 320), fill=(255, 128, 40))
        draw.rounded_rectangle((230, 345, 380, 365), radius=8, fill=(35, 40, 52))
        draw.rounded_rectangle((230, 385, 380, 405), radius=8, fill=(120, 125, 135))
        draw.rounded_rectangle((230, 440, 380, 505), radius=16, fill=(255, 30, 55))

    draw.rounded_rectangle((615, 38, 1218, 105), radius=20, fill=(255, 255, 255))
    draw.text((650, 55), "AGÊNCIA MKT  •  INSTAGRAM", font=get_font(28, True), fill=(20, 20, 20))

    # Use the actual YouTube title (benefit portion), not a generic slogan.
    headline = (title or topic.get("thumbnail_hook") or topic.get("subject") or topic["keyword"])
    headline = str(headline).split("|", 1)[0].strip().upper()
    font = get_font(64, True)
    lines = wrap_text(draw, headline, font, 610)
    while len(lines) > 4 and font.size > 39:
        font = get_font(font.size - 3, True)
        lines = wrap_text(draw, headline, font, 610)
    y = 150
    for index, line in enumerate(lines[:4]):
        panel_color = (232, 25, 30) if index % 2 == 0 else (255, 215, 0)
        text_color = (255, 255, 255) if index % 2 == 0 else (18, 18, 18)
        draw.rounded_rectangle((610, y - 4, 1230, y + font.size + 14), radius=15, fill=panel_color)
        draw.text((632, y), line, font=font, fill=text_color, stroke_width=1,
                  stroke_fill=(15, 15, 15) if index % 2 == 0 else (255, 255, 255))
        y += font.size + 23

    keyword = str(topic.get("search_keyword") or topic.get("keyword") or "INSTAGRAM").upper()
    draw.rounded_rectangle((645, 555, 1200, 625), radius=24, fill=(255, 215, 0), outline=(255,255,255), width=4)
    keyword_font = get_font(32, True)
    while draw.textbbox((0, 0), keyword, font=keyword_font)[2] > 510 and keyword_font.size > 20:
        keyword_font = get_font(keyword_font.size - 2, True)
    draw.text((670, 570), keyword, font=keyword_font, fill=(18, 18, 18))
    draw.rounded_rectangle((800, 642, 1195, 700), radius=22, fill=(232, 25, 30), outline=(255,255,255), width=3)
    draw.text((842, 655), "VEJA COMO FAZER", font=get_font(27, True), fill=(255,255,255))
    image.save(output, "JPEG", quality=94, optimize=True)




async def make_audio(text: str, path: Path) -> str:
    """Natural neural PT-BR voice first; Kokoro only as a last-resort fallback."""
    engine = os.getenv("AFFILIATE_TTS_ENGINE", "neural").strip().lower()
    if engine == "kokoro":
        from instagram_kokoro_tts import synthesize as kokoro
        return await asyncio.to_thread(kokoro, text, path)
    try:
        from human_voice import synthesize as neural
        return await asyncio.to_thread(neural, text, path)
    except Exception as exc:
        if os.getenv("AFFILIATE_TTS_FALLBACK", "kokoro").lower() != "kokoro":
            raise
        print(f"NEURAL_TTS_FAILED_FALLBACK_TO_KOKORO: {type(exc).__name__}: {exc}")
        from instagram_kokoro_tts import synthesize as kokoro
        return await asyncio.to_thread(kokoro, text, path)


def track_links(text: str, medium: str, content_id: str, run_date: str, slot: int) -> str:
    """UTM em cada link do site: mostra no painel do site qual vídeo/formato gerou a venda.

    utm_source=youtube · utm_medium=shorts|video · utm_campaign=<tema> · utm_content=<data>-s<slot>.
    O parâmetro ig=Youtube que o site já usa é mantido.
    """
    campaign = re.sub(r"[^A-Za-z0-9_-]", "-", content_id)[:80]

    def add(match):
        url = match.group(0)
        if "utm_source=" in url:
            return url
        sep = "&" if "?" in url else "?"
        return (f"{url}{sep}utm_source=youtube&utm_medium={medium}&utm_campaign={campaign}"
                f"&utm_content={run_date}-s{slot:02d}")
    return re.sub(r"https://www\.agenciamkt\.top/[^\s)\]]*", add, text)


def get_offer_for_topic(topic: dict) -> tuple[str, str, str]:
    """Choose the matching agency landing page from the video's actual subject."""
    explicit = str(topic.get("offer_category", "")).strip().lower()
    subject_text = " ".join(str(topic.get(key, "")) for key in (
        "id", "keyword", "subject", "search_keyword", "thumbnail_hook", "problem"
    )).lower()
    normalized = unicodedata.normalize("NFKD", subject_text).encode("ascii", "ignore").decode("ascii")
    normalized = re.sub(r"[^a-z0-9 ]+", " ", normalized)
    if explicit in {"views", "visualizacoes", "visualizações"} or re.search(
        r"\b(visualizacoes|views|reproducoes)\b",
        normalized,
    ):
        return (
            "views",
            "👉 CONHEÇA OS PACOTES DE VISUALIZAÇÕES: https://www.agenciamkt.top/visualizacoes-automaticas?ig=Youtube",
            "E se você quer um impulso pro seu perfil, a gente tem serviços de visualizações, curtidas e seguidores. O link tá aí na descrição."
        )
    if explicit in {"engagement", "engajamento", "curtidas"} or re.search(
        r"\b(curtidas|likes|engajamento|engagement|interacoes)\b",
        normalized,
    ):
        return (
            "engagement",
            "👉 CONHEÇA OS PACOTES DE CURTIDAS E ENGAJAMENTO: https://www.agenciamkt.top/curtidas?ig=Youtube",
            "E se você quer um impulso pro seu perfil, a gente tem serviços de curtidas, visualizações e seguidores. O link tá aí na descrição."
        )
    return (
        "followers",
        "👉 CONHEÇA OS PACOTES DE SEGUIDORES INSTAGRAM: https://www.agenciamkt.top/?ig=Youtube",
        "E se você quer um impulso pro seu perfil, a gente tem serviços de seguidores, curtidas e visualizações. O link tá aí na descrição."
    )


def validate_topic(topic: dict) -> None:
    required = ("id", "keyword", "subject", "search_keyword", "problem", "thumbnail_hook", "tip")
    missing = [field for field in required if not str(topic.get(field, "")).strip()]
    if missing:
        raise ValueError(f"Tema Instagram incompleto ({topic.get('id', 'sem-id')}): {', '.join(missing)}")
    # Include the actual search terms: several valid legacy lessons describe the
    # Instagram use case in their keyword fields rather than repeating the brand
    # name in every sentence.
    body = " ".join(str(topic.get(k, "")) for k in (
        "keyword", "search_keyword", "problem", "tip", "subject", "thumbnail_hook"
    )).lower()
    # News-derived topics are never eligible without an explicit editorial
    # approval. Match specific off-topic signals; avoid broad stems such as
    # "celebr", which incorrectly reject ordinary words like "celebra".
    if topic.get("trend_source") and topic.get("editorial_status") != "approved":
        raise ValueError("Novidade sem aprovação editorial")
    if re.search(r"zendaya|tom holland|mc livinho|fofoca|futebol|flamengo|pol[ií]tic[ao]|guerra", body):
        raise ValueError("Assunto de celebridade, notícia geral ou tema fora do foco")
    # Commercial rule: the agency sells followers, likes and views. Topics that
    # attack bought/"fake" followers or teach how to remove them are off-limits.
    if re.search(r"seguidores falsos|contas? falsas|perfis? falsos|seguidores (?:inativos|fantasmas?)|"
                 r"remov\w* seguidores|seguidores comprados|n[aã]o compre seguidores|trocas? de seguidores|"
                 r"comprar seguidores (?:[ée] |n[aã]o )", body):
        raise ValueError("Tema contrário aos serviços da agência (seguidores comprados/falsos)")
    # Keep a basic completeness floor here. Topic-bank quality is checked
    # separately; short legitimate objects are also used for copy routing.
    if len(str(topic["tip"]).strip()) < 10 or len(str(topic["problem"]).strip()) < 8:
        raise ValueError("Explicação prática ou problema do público insuficiente")
    # Campaign-tagged evergreen topics are curated for this channel; their
    # wording may omit the brand name (for example, "link na bio" or "chamada
    # para ação"). Standalone helper objects used by routing tests are not
    # editorial topics and should not be rejected for that reason.
    if topic.get("campaign") == "followers_growth" and not re.search(
        r"instagram|reels|stories|perfil|seguidores|bio|publica[cç][aã]o|conte[uú]do|chamada para a[cç][aã]o",
        body,
    ):
        raise ValueError("Tema sem relação direta com Instagram e crescimento do perfil")


def validate_narration_relevance(topic: dict, narration: str) -> None:
    """Ensure a useful, topic-specific script without forcing a repeated template."""
    normalized = unicodedata.normalize("NFKD", narration.lower()).encode("ascii", "ignore").decode("ascii")
    subject = unicodedata.normalize("NFKD", str(topic.get("subject", "")).lower()).encode("ascii", "ignore").decode("ascii")
    problem = unicodedata.normalize("NFKD", str(topic.get("problem", "")).lower()).encode("ascii", "ignore").decode("ascii")
    tip = unicodedata.normalize("NFKD", str(topic.get("tip", "")).lower()).encode("ascii", "ignore").decode("ascii")
    def meaningful_terms(value):
        return {word for word in re.findall(r"[a-z0-9]+", value) if len(word) > 3}
    script_terms = meaningful_terms(normalized)
    for label, phrase in (("assunto", subject), ("problema", problem), ("orientação", tip)):
        terms = meaningful_terms(phrase)
        if terms and len(terms & script_terms) / len(terms) < 0.55:
            raise RuntimeError(f"Roteiro reprovado: baixa aderência ao {label} selecionado.")
    if len(narration.split()) < 65:
        raise RuntimeError("Roteiro reprovado: conteúdo educativo curto demais.")
    if len(set(re.findall(r"[^.!?]+", narration.lower()))) < 5:
        raise RuntimeError("Roteiro reprovado: pouca variedade de conteúdo.")


def _trim_words(text: str, limit: int) -> str:
    """Cut at a word boundary (never "restaur")."""
    text = " ".join(str(text).split()).rstrip(" .,:;!?")
    if len(text) <= limit:
        return text
    cut = text[:limit + 1].rsplit(" ", 1)[0].rstrip(" ,.;:-–")
    for weak in (" de", " da", " do", " no", " na", " para", " e", " com", " em", " o", " a"):
        if cut.endswith(weak):
            cut = cut[: -len(weak)]
    return cut


def _hashtag(text: str) -> str:
    plain = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode("ascii")
    return "#" + "".join(part.capitalize() for part in re.findall(r"[A-Za-z0-9]+", plain))[:40]


# Hashtag curta do recurso (as 3 primeiras aparecem acima do título e viram página de
# busca do YouTube); hashtag gigante tirada do assunto inteiro ninguém pesquisa.
FEATURE_HASHTAGS = (
    ("muse", "#MuseMeta"), ("reels", "#ReelsInstagram"), ("stories", "#StoriesInstagram"),
    ("story", "#StoriesInstagram"), ("direct", "#DirectInstagram"), ("live", "#LiveInstagram"),
    ("bio", "#BioInstagram"), ("hack", "#ContaHackeada"), ("invadid", "#ContaHackeada"),
    ("threads", "#Threads"), ("loja", "#LojaNoInstagram"), ("vend", "#VenderNoInstagram"),
    ("algoritmo", "#AlgoritmoInstagram"), ("engajamento", "#EngajamentoInstagram"),
    ("curtida", "#CurtidasInstagram"), ("visualiza", "#VisualizacoesInstagram"),
)


def topic_hashtag(topic: dict, seo_phrase: str) -> str:
    own = _hashtag(seo_phrase)
    if 3 < len(own) <= 24:
        return own
    text = " ".join(str(topic.get(k, "")) for k in ("search_keyword", "keyword", "subject")).lower()
    for needle, tag in FEATURE_HASHTAGS:
        if needle in text:
            return tag
    return "#InstagramDicas"


def add_transcript(description: str, narration: str, limit: int = 5000) -> str:
    """Põe o texto falado na descrição (YouTube e Google indexam a descrição).

    É a alternativa às legendas enviadas (captions.insert exige o escopo
    youtube.force-ssl, que o token atual não tem). Entra antes do aviso
    IMPORTANTE e é cortado em frase inteira para não passar de 5.000 caracteres.
    """
    text = " ".join(str(narration).split())
    if not text:
        return description
    marker = "\n\nIMPORTANTE"
    room = limit - len(description) - len("\n\nO QUE FALAMOS NO VÍDEO\n") - 50
    if room < 120:
        return description
    if len(text) > room:
        text = text[:room].rsplit(". ", 1)[0].rstrip(".") + "."
    section = f"\n\nO QUE FALAMOS NO VÍDEO\n{text}"
    if marker in description:
        return description.replace(marker, section + marker, 1)
    return description + section


def tip_steps(tip: str) -> list[str]:
    """Orientação em passos numerados (Google e YouTube leem melhor listas)."""
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", str(tip).strip()) if p.strip()]
    return parts if len(parts) >= 2 else [str(tip).strip()]


MONEY_KEYWORD = "Seguidores Instagram"
# Um gancho por estrutura de narração (mesma ordem de `variants` em build_copy).
INSTAGRAM_TITLE_HOOKS = ["(o que fazer)", "(erro comum)", "(passo a passo)", "(o que importa)", "(teste rápido)"]

def seo_title_core(topic: dict) -> tuple[str, str]:
    """(início do título, busca principal) com a frase que as pessoas digitam primeiro.

    - Temas de nicho ("... no perfil de barbearia") viram "Instagram para Barbearia: ..."
      (busca real de quem tem negócio local);
    - temas com busca específica recebem o complemento que falta ("... nos Reels");
    - temas genéricos ganham "no Instagram" quando a palavra não aparece.
    """
    subject = " ".join(str(topic.get("subject", "")).split()).rstrip(" .:;")
    search_keyword = " ".join(str(topic.get("search_keyword") or topic.get("keyword", "")).split())
    news = re.match(r"(?i)como usar a novidade do instagram:\s*(.+)$", subject)
    if news:
        # Manchete de notícia: o nome do recurso é o que as pessoas buscam.
        headline = news.group(1).strip()
        if len(subject) >= 85:  # manchete cortada no catálogo: descarta a palavra partida
            headline = headline.rsplit(" ", 1)[0]
        headline = re.split(r"\s+[-–|]\s+[^-–|]*$", headline)[0]
        headline = re.sub(r"[\"“”]", "", headline)
        headline = re.sub(r"[;:,.\s]+(veja|saiba)\b.*$", "", headline, flags=re.IGNORECASE)
        headline = _trim_words(headline, 72).rstrip(" ;:,-")
        weak = r"(?:de|da|do|no|na|nos|nas|em|para|com|e|o|a|os|as|um|uma|novo|nova)"
        headline = re.sub(rf"(?:\s+{weak})+$", "", headline, flags=re.IGNORECASE)
        core = headline if "instagram" in _norm_kw(headline) else f"Instagram: {headline}"
        return core, core
    if topic.get("real_problem"):
        # Curated from real YouTube searches: the subject IS the title people search.
        # The title phrase is also the primary keyword (the raw query, e.g.
        # "hackearam meu instagram como recuperar", stays in tags via search_keyword).
        return subject.rstrip("?"), subject.rstrip("?")
    niche = re.search(r"\s+no perfil de (.+)$", subject, flags=re.IGNORECASE)
    if niche and len(niche.group(1)) <= 30:
        name = niche.group(1).strip()
        action = subject[:niche.start()].strip()
        phrase = f"Instagram para {name}"
        return f"Instagram para {name[:1].upper() + name[1:]}: {action[:1].lower() + action[1:]}", phrase
    if _norm_kw(search_keyword) == _norm_kw(MONEY_KEYWORD):
        if "instagram" in _norm_kw(subject):
            return subject, subject
        return f"{subject} no Instagram", f"{subject} no Instagram"
    return merge_search_phrase(subject, search_keyword), search_keyword


def _norm_kw(text: str) -> str:
    plain = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", plain.lower()).strip()



def build_copy(topic: dict, angle: int, title_variant: int | None = None,
               research: dict | None = None):
    """Narration + YouTube SEO package.

    Strategy (searchable + converts): the lesson keyword brings the click,
    the title always ends with the money keyword "Seguidores Instagram", the
    offer link is the first line of the description (visible above "mais"),
    repeated at the end, and YouTube autocomplete suggestions feed the tags.
    """
    validate_topic(topic)
    keyword = topic["keyword"].strip()
    tip = topic["tip"].strip()
    subject = topic["subject"].strip()
    search_keyword = topic["search_keyword"].strip()
    problem = topic["problem"].strip()

    # Conversational structures (spoken Brazilian Portuguese, short sentences):
    # written-style text made any TTS sound robotic. Problem, tip and subject stay
    # verbatim for relevance validation and chapter timing.
    subj = subject[0].lower() + subject[1:]
    # Real-problem topics explain the likely cause right after the symptom,
    # so the viewer understands WHY before the step-by-step fix.
    cause = str(topic.get("cause") or "").strip()
    prob = problem[0].upper() + problem[1:]
    variants = [
        (
            f"Hoje o assunto é {subj}. Sabe quando {problem} "
            "Isso é mais comum do que parece. E dá pra resolver. "
            f"Faz assim: {tip} "
            "Depois, olha o seu perfil como se fosse a primeira vez. "
            "Se a ideia não ficou clara em poucos segundos, simplifica e testa de novo."
        ),
        (
            f"Olha só um erro que atrapalha muito quando o assunto é {subj}. {prob} "
            f"Em vez de improvisar, tenta isso aqui: {tip} "
            "Aí repara se ficou mais fácil pra quem te acompanha dar o próximo passo. "
            "E compara em mais de uma postagem antes de decidir se funcionou."
        ),
        (
            f"Bora ver na prática: {subj}. Primeiro, repara se isso acontece com você. {prob} "
            f"Agora, coloca em prática: {tip} "
            "Por último, revê o que ficou confuso e tira o que não precisa. "
            "A ideia é deixar tudo mais simples pra quem chega no seu perfil."
        ),
        (
            f"Tem muita gente errando em {subj}. E o motivo é esse. {prob} "
            f"O que eu recomendo é bem prático: {tip} "
            "Faz isso como um teste. Acompanha os sinais do seu perfil e mantém só o que fizer sentido pro seu público."
        ),
        (
            f"Faz comigo um diagnóstico rápido sobre {subj}. Pensa aí. {prob} "
            f"Se isso acontece no seu perfil, experimenta o seguinte: {tip} "
            "Depois, pede pra alguém que não conhece sua página achar a informação principal. "
            "Esse teste simples mostra se a mudança ficou clara de verdade."
        ),
    ]
    if topic.get("real_problem"):
        symptom = problem.rstrip(" .")
        Subj = subject[0].upper() + subject[1:]
        variants = [
            (
                f"Hoje o assunto é: {Subj}. Sabe quando {symptom}? {cause} "
                f"Calma, que tem solução. Faz assim: {tip}"
            ),
            (
                f"{Subj}. Esse é um dos problemas que mais aparecem nas buscas. "
                f"Acontece assim: {symptom}. {cause} O passo a passo é esse: {tip}"
            ),
            (
                f"Se {symptom}, esse vídeo é pra você. {Subj}. "
                f"Primeiro, entende o motivo. {cause} Agora, a solução: {tip}"
            ),
            (
                f"Você já passou por isso? {prob} {cause} "
                f"Então anota. {Subj}: o passo a passo é assim. {tip}"
            ),
            (
                f"Vamos resolver de vez. {Subj}. O sintoma é este: {symptom}. "
                f"A causa mais comum: {cause} E o que fazer: {tip}"
            ),
        ]
        endings = [
            "Se ainda não resolveu, conta nos comentários o que aparece na sua tela.",
            "Salva esse vídeo pra ter o passo a passo na mão quando precisar.",
            "Manda esse vídeo pra alguém que está com o mesmo problema.",
            "Faz um passo de cada vez e testa antes de ir para o próximo.",
            "Se funcionou pra você, comenta resolvido pra ajudar outras pessoas.",
        ]
    lesson = variants[angle % len(variants)]
    offer_category, offer_line, offer_cta = get_offer_for_topic(topic)
    endings = endings if topic.get("real_problem") else [
        "Testa a mudança em uma postagem e vê o resultado antes de repetir.",
        "Salva esse vídeo pra consultar quando for planejar o próximo conteúdo.",
        "O segredo é adaptar a ideia pro seu público e medir a resposta. Sem promessa milagrosa.",
        "Muda uma coisa por vez. Assim você descobre o que realmente ajudou.",
        "Se essa dica te ajudou, manda pra alguém que também cuida de um perfil.",
    ]
    growth = (" Com o perfil funcionando direitinho, fica bem mais fácil conquistar mais seguidores no Instagram. "
              if topic.get("real_problem") else
              " Com constância, esse cuidado ajuda a conquistar mais seguidores no Instagram, gente que realmente se interessa pelo seu conteúdo. ")
    narration = (
        lesson
        + growth
        + endings[angle % len(endings)]
        + " " + offer_cta
        + " Só lembrando: os serviços não garantem engajamento, vendas ou resultados. Tudo também depende do seu conteúdo."
        + " Se curtiu, deixa o like e se inscreve no canal pra ver mais dicas assim."
    )
    validate_narration_relevance(topic, narration)

    # Título: assunto + o termo que as pessoas digitam na busca (ex.: "nos Reels"),
    # gancho coerente com a estrutura da narração e, no fim, a palavra-chave de venda.
    suffix = f" | {MONEY_KEYWORD}"
    learnings = load_learnings("instagram")
    core, seo_phrase = seo_title_core(topic)
    if len(core) + len(suffix) > 100 and not core.startswith("Instagram para "):
        core = subject
    hook = INSTAGRAM_TITLE_HOOKS[angle % len(INSTAGRAM_TITLE_HOOKS)]
    title = f"{_trim_words(core, 100 - len(suffix))}{suffix}"
    if len(f"{core} {hook}{suffix}") <= 75 and not topic.get("real_problem"):
        title = f"{core} {hook}{suffix}"

    offer_url = re.search(r"https?://\S+", offer_line).group(0)
    offer_name = {
        "views": "pacotes de visualizações para Reels",
        "engagement": "pacotes de curtidas e engajamento",
        "followers": "pacotes de seguidores para Instagram",
    }[offer_category]
    hashtags = hashtags_line([
        topic_hashtag(topic, seo_phrase), "#SeguidoresInstagram", "#DicasInstagram",
        "#Instagram", "#MarketingDigital",
    ], limit=5).split()
    # Buscas reais do autocomplete do YouTube, filtradas pelo assunto da aula e
    # ordenadas pelo que já performa no canal (aprendizado semanal).
    suggestions = relevant_suggestions(research, seo_phrase, "instagram", learnings)
    # Variações que as pessoas digitam (YouTube e Google leem a descrição): a busca
    # real do tema primeiro, depois o autocomplete, sem repetir o título.
    also_searched = []
    for phrase in [search_keyword, *suggestions]:
        phrase = " ".join(str(phrase).split()).strip()
        if (phrase and phrase.lower() not in {a.lower() for a in also_searched}
                and phrase.lower() != core.lower() and len(also_searched) < 5):
            also_searched.append(phrase)
    steps_text = "\n".join(f"{i}. {step}" for i, step in enumerate(tip_steps(tip), start=1))
    description = (
        f"{offer_line}\n"
        f"{core} — veja o passo a passo neste vídeo.\n"
        f"Compare preços e quantidades dos {offer_name} no link acima.\n\n"
        "APRENDA NESTE VÍDEO\n"
        f"{subject}\n\n"
        f"Problema abordado: {problem}\n\n"
        f"PASSO A PASSO\n{steps_text}\n\n"
        + endings[angle % len(endings)] + "\n\n"
        f"🔗 {offer_name.upper()}: {offer_url}\n"
        + {
            "views": "Confira os pacotes de visualizações e as condições no link.",
            "engagement": "Confira os pacotes de curtidas e engajamento e as condições no link.",
            "followers": "Confira os pacotes de seguidores, condições e detalhes diretamente no site.",
        }[offer_category]
        + f"\n\n📸 SIGA NO INSTAGRAM: {INSTAGRAM_PROFILE_URL}"
        + f"\n\nSOBRE ESTE VÍDEO\nDica prática sobre {seo_phrase} para quem quer crescer o perfil "
        "e conquistar seguidores no Instagram que se interessam de verdade pelo seu conteúdo. "
        "Inscreva-se no canal para receber novas dicas de Instagram toda semana."
        + ("\n\nVOCÊ TAMBÉM PODE TER PESQUISADO\n" + "\n".join(f"• {a}" for a in also_searched)
           if also_searched else "")
        + "\n\nIMPORTANTE\nOs serviços não garantem engajamento, vendas ou crescimento orgânico. "
        "Os resultados também dependem do conteúdo, público e estratégia do perfil.\n\n"
        + " ".join(hashtags)
    )

    tags = build_tags([
        seo_phrase.lower(), search_keyword.lower(), core.lower(), keyword.lower(), MONEY_KEYWORD.lower(),
        *suggestions[:10], subject.lower(),
        "como ganhar seguidores no instagram", "seguidores no instagram",
        "dicas instagram", "instagram", "crescer no instagram", "marketing digital",
    ], channel="instagram")
    return narration, title, description, tags


def youtube_chapters(segments: list[float]) -> str:
    """YouTube chapters (0:00 first, >= 3 chapters, each >= 10 s) or ""."""
    names = ["O problema", "Como resolver", "Resumo e próximos passos"]
    merged = [segments[0] + segments[1], segments[2], segments[3]]
    if len(merged) < 3 or min(merged) < 10:
        return ""
    lines, start = [], 0.0
    for name, length in zip(names, merged):
        lines.append(f"{int(start // 60)}:{int(start % 60):02d} {name}")
        start += length
    return "CAPÍTULOS\n" + "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat())
    parser.add_argument("--slot", type=int, choices=[*range(1, 12), *range(21, 37), 39], default=None)
    args = parser.parse_args()
    from shorts import build_short_copy, is_short_slot, render_short
    slot = args.slot or current_slot()
    if slot == 36:
        from indique import package
        topic, title, description, tags = package(args.date)
        content_id, kind, offer_category = topic["id"], "short", "indique"
        short, native, angle = True, True, 2
        research = research_keyword(topic["search_keyword"], "instagram")
    else:
        short = is_short_slot(slot)
        kind = "short" if short else "topic"
        topics = json.loads(TOPICS.read_text(encoding="utf-8"))
        # Shorts têm histórico próprio: o mesmo tema pode virar um vídeo longo e um Short.
        history = content_history("instagram", kind)
        viral_terms = (load_learnings("instagram") or {}).get("viral_terms") or {}
        topic, angle, content_id = select_topic(args.date, slot, topics, history=history,
                                                viral_terms=viral_terms)
        topic = dict(topic, visual_index=date.fromisoformat(args.date).toordinal() + slot)
        if viral_affinity(topic, viral_terms):
            print(f"TOPIC_VIRAL_AFFINITY: {viral_affinity(topic, viral_terms)} (parecido com vídeos virais do canal)")
        research = research_keyword(seo_title_core(topic)[1], "instagram")
        narration, title, description, tags = build_copy(topic, angle, research=research)
        offer_category, offer_line, _ = get_offer_for_topic(topic)
        native = short and os.getenv("INSTAGRAM_SHORT_FORMAT", "native").strip().lower() == "native"
        if short:
            offer_name = {"views": "pacotes de visualizações para Reels",
                          "engagement": "pacotes de curtidas e engajamento",
                          "followers": "pacotes de seguidores para Instagram"}[offer_category]
            if native:
                from shorts import native_short_copy
                from shorts_native import choose_hook_style, narration_text, script_for, segments_for, styled_hook
                stats = (load_learnings("instagram") or {}).get("short_hook_styles") or {}
                topic = dict(topic, hook_style=choose_hook_style(f"{args.date}-{slot}", stats))
                print(f"INSTAGRAM_HOOK_STYLE: {topic['hook_style']}")
                hook, steps = script_for(topic)
                hook = styled_hook(topic, hook)
                narration = narration_text(segments_for(topic))
                title, description, tags = native_short_copy(topic, hook, steps, title, tags, offer_line, offer_name)
            else:
                narration, title, description, tags = build_short_copy(
                    topic, angle, title, tags, offer_line, offer_name)

    day = OUT / args.date
    day.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_-]", "-", content_id)
    scenes = [day / f"{slot:02d}-{kind}-{safe}-scene-{index + 1}.webm" for index in range(4)]
    audio = day / f"{slot:02d}-{kind}-{safe}.mp3"
    subtitles = day / f"{slot:02d}-{kind}-{safe}.srt"
    video = day / f"{slot:02d}-{kind}-{safe}.mp4"
    thumbnail = day / f"{slot:02d}-{kind}-{safe}.jpg"

    if native:
        # Formato nativo de Short: tela cheia, gancho + 3 passos + impulso, ~15-25 s.
        from shorts_native import make_native_short
        from thumbnails import make_click_thumbnail
        # Versão do Facebook: mesmo Short, final "clica no link da descrição".
        fb_video = video.with_name(video.stem + "-facebook.mp4")
        # Versão do Instagram (Reel): mesmo Short, final "toca no link da bio".
        ig_video = (video.with_name(video.stem + "-instagram.mp4")
                    if os.getenv("INSTAGRAM_REELS", "true").lower() != "false" else None)
        info = make_native_short(topic, make_audio, audio, subtitles, video, facebook_video=fb_video,
                                 instagram_video=ig_video)
        make_click_thumbnail(topic, offer_category, thumbnail)
        description = add_transcript(description, info["narration"])
        description = track_links(description, "shorts", content_id, args.date, slot)
        offer_url = re.search(r"https?://\S+", description.splitlines()[0]).group(0)
        audit = seo_audit(title, description, tags, topic["search_keyword"] if slot == 36 else seo_title_core(topic)[1],
                          link=offer_url, channel="instagram")
        log_seo(audit, research)
        metadata = {
            "seo_audit": audit, "channel": "instagram", "date": args.date, "slot": slot,
            "content_id": content_id, "content_type": "instagram_short",
            "topic": topic["keyword"], "angle": ANGLES[angle],
            "search_keyword": topic.get("search_keyword") or topic["keyword"],
            "primary_keyword": topic.get("search_keyword") or topic["keyword"],
            "spoken_keyword": info["hook"], "hook_style": topic.get("hook_style", "pergunta"),
            "script_topic": topic["subject"],
            "script_problem": topic["problem"], "script_tip": topic["tip"],
            "script_relevance_validated": True, "title_format": "gancho_short",
            "thumbnail_hook": topic.get("thumbnail_hook", topic["subject"]),
            "scene_video_attributions": [], "audio_engine": info["audio_engine"],
            "narration": info["narration"],
            "facebook_video": info.get("facebook_video", ""),
            "facebook_narration": info.get("facebook_narration", ""),
            "instagram_video": info.get("instagram_video", ""),
            "instagram_narration": info.get("instagram_narration", ""),
            "title": title, "description": description, "tags": tags, "offer_category": offer_category,
            "youtube_agent_research": research,
            "video": str(video), "thumbnail": str(thumbnail), "subtitles": str(subtitles),
            "visual_scenes": [], "visual_source": "native_vertical_short_original_animation",
            "video_format": "vertical_9_16", "video_width": 1080, "video_height": 1920,
        }
        video.with_suffix(".json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"INSTAGRAM_VIDEO_READY: {video}")
        print(f"SEO_TITLE: {title}")
        print(f"CONTENT_ID: {content_id} | slot={slot} | short nativo {info['duration']:.1f}s")
        return

    audio_engine = asyncio.run(make_audio(narration, audio))
    import subprocess
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(audio)],
        capture_output=True, text=True, check=True,
    )
    duration = float(probe.stdout.strip())
    # Each animated chapter lasts exactly one quarter of the narration, so the
    # animation never loops or gets cut in the middle.
    segments = chapter_durations(narration, topic, duration)
    durations = [value + 0.1 for value in segments]
    chapters = "" if short else youtube_chapters(segments)
    if chapters:
        description = description.replace("\n\nAPRENDA NESTE VÍDEO", f"\n\n{chapters}\n\nAPRENDA NESTE VÍDEO", 1)
    if os.getenv("INSTAGRAM_VISUAL_MODE", "animated").strip().lower() == "footage":
        scene_attributions = fetch_free_instagram_scene_videos(topic, scenes, durations)
    else:
        scene_attributions = generate_original_motion_graphics(topic, scenes, durations)
    if short:
        build_dynamic_captions(narration, duration, subtitles, words_per_caption=5)
        render_short(scenes, audio, subtitles, video, segments, topic)
    else:
        build_dynamic_captions(narration, duration, subtitles)
        render_instagram_storyboard(scenes, audio, subtitles, video, segments)
    # Click-oriented illustrated thumbnail (own art; no stock photo needed).
    from thumbnails import make_click_thumbnail
    photo_attribution = {}
    make_click_thumbnail(topic, offer_category, thumbnail)
    # CC BY photographs require attribution in the published description.
    credit_items = [item for item in scene_attributions if item.get('media_type') != 'original_motion_graphics']
    if photo_attribution:
        credit_items.append(photo_attribution)
    if credit_items:
        description += "\n\nCRÉDITOS DO MATERIAL VISUAL (clipes licenciados; trechos editados para o vídeo)\n" + "\n".join(
            f"- {item.get('title', 'Imagem')} — {item.get('artist') or 'autor não informado'} — "
            f"{item.get('license', 'licença aberta')} — {item.get('source_url', '')} — {item.get('license_url', '')}"
            for item in credit_items
        )

    description = add_transcript(description, narration)
    description = track_links(description, "shorts" if short else "video", content_id, args.date, slot)
    offer_url = re.search(r"https?://\S+", description.splitlines()[0]).group(0)
    audit = seo_audit(title, description, tags, seo_title_core(topic)[1],
                      link=offer_url, channel="instagram", suffix=f" | {MONEY_KEYWORD}")
    log_seo(audit, research)
    metadata = {
        "seo_audit": audit,
        "channel": "instagram", "date": args.date, "slot": slot,
        "content_id": content_id, "content_type": "instagram_short" if short else "instagram_education",
        "topic": topic["keyword"], "angle": ANGLES[angle],
        "search_keyword": topic.get("search_keyword") or topic["keyword"],
        "primary_keyword": topic.get("search_keyword") or topic["keyword"],
        "spoken_keyword": topic["subject"], "script_topic": topic["subject"],
        "script_problem": topic["problem"], "script_tip": topic["tip"],
        "script_relevance_validated": True,
        "title_format": "assunto_primeiro",
        "thumbnail_hook": topic.get("thumbnail_hook", topic.get("subject", topic["keyword"])),
        "thumbnail_photo_attribution": photo_attribution,
        "scene_video_attributions": scene_attributions,
        "audio_engine": audio_engine,
        "title": title, "description": description, "tags": tags, "offer_category": offer_category,
        "youtube_agent_research": research,
        "video": str(video), "thumbnail": str(thumbnail), "subtitles": str(subtitles),
        "visual_scenes": [str(path) for path in scenes],
        "visual_source": ("four_original_topic_led_animated_scenes" if scene_attributions and scene_attributions[0].get("media_type") == "original_motion_graphics" else "four_distinct_openly_licensed_moving_video_clips"),
        "video_format": "vertical_9_16" if short else "landscape_16_9",
        "video_width": 1080 if short else 1920, "video_height": 1920 if short else 1080,
    }
    video.with_suffix(".json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"INSTAGRAM_VIDEO_READY: {video}")
    print(f"SEO_TITLE: {title}")
    print(f"CONTENT_ID: {content_id} | slot={slot}")


if __name__ == "__main__":
    main()
