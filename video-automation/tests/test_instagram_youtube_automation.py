from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "video-automation" / "affiliate"))

import generate_instagram_video as instagram
import upload_youtube


class InstagramYouTubeAutomationTests(unittest.TestCase):
    def test_topic_bank_is_large_and_unique(self):
        topics = json.loads((ROOT / "video-automation/affiliate/instagram_topics.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(topics), 60)
        ids = [item["id"] for item in topics]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(item.get("keyword") and item.get("tip") for item in topics))

    def test_ten_daily_slots_have_distinct_content(self):
        topics = json.loads((ROOT / "video-automation/affiliate/instagram_topics.json").read_text(encoding="utf-8"))
        with patch.object(instagram, "used_content_ids", return_value=set()):
            ids = [instagram.select_topic("2026-11-29", slot, topics)[2] for slot in range(1, 11)]
        self.assertEqual(len(ids), 10)
        self.assertEqual(len(ids), len(set(ids)))

    def test_seo_copy_highlights_packages_and_uses_follower_keywords(self):
        topic = {"id": "bio-clara", "keyword": "bio do Instagram", "tip": "Deixe sua proposta clara."}
        narration, title, description, tags = instagram.build_copy(topic, 0)
        self.assertTrue(description.startswith("👉 CONHEÇA OS PACOTES DE SEGUIDORES INSTAGRAM: https://www.agenciamkt.top/?ig=Youtube"))
        self.assertIn("Comprar Seguidores Instagram", title)
        self.assertIn("seguidores instagram", [tag.lower() for tag in tags])
        self.assertIn("credibilidade percebida", narration)
        self.assertIn("não garante engajamento, vendas ou resultados", narration)
        self.assertIn("curta o vídeo", narration)
        self.assertIn("inscreva-se no canal", narration)
        self.assertNotIn("desconfie de promessas de crescimento garantido", narration)
        self.assertNotIn("Dicas para Instagram", title)
        self.assertTrue(tags)

    def test_all_five_scene_styles_render_full_hd(self):
        from PIL import Image
        topic = {"id": "bio-clara", "keyword": "bio do Instagram", "tip": "Deixe sua proposta clara e fácil de entender."}
        with tempfile.TemporaryDirectory() as directory:
            for angle in range(5):
                output = Path(directory) / f"angle-{angle}.jpg"
                instagram.make_scene(topic, angle, output)
                with Image.open(output) as rendered:
                    self.assertEqual(rendered.size, (1920, 1080))
                self.assertGreater(output.stat().st_size, 20_000)


    def test_instagram_requires_its_own_refresh_token(self):
        # A generic/VivaLeve token must never be accepted as an Instagram credential.
        with patch.dict(os.environ, {
            "YOUTUBE_CLIENT_ID": "client-id",
            "YOUTUBE_CLIENT_SECRET": "client-secret",
            "YOUTUBE_REFRESH_TOKEN": "viva-leve-token",
        }, clear=True):
            with self.assertRaisesRegex(RuntimeError, "YOUTUBE_REFRESH_TOKEN_INSTAGRAM"):
                upload_youtube.youtube_client("instagram")

    def test_channel_mismatch_reports_channels_available_to_oauth(self):
        class Channels:
            def list(self, **kwargs):
                class Call:
                    def execute(self):
                        if kwargs.get("mine"):
                            return {"items": [{"id": "UC_WRONG", "snippet": {"title": "Canal autorizado"}}]}
                        return {"items": []}
                return Call()
        class YouTube:
            def channels(self):
                return Channels()
        with patch.dict(os.environ, {"YOUTUBE_CHANNEL_ID_INSTAGRAM": "UC_EXPECTED"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "Canal autorizado.*UC_WRONG"):
                upload_youtube.expected_channel_id(YouTube(), "instagram")

    def test_instagram_uses_only_its_dedicated_refresh_token(self):
        with patch.dict(os.environ, {
            "YOUTUBE_CLIENT_ID": "client-id",
            "YOUTUBE_CLIENT_SECRET": "client-secret",
            "YOUTUBE_REFRESH_TOKEN": "viva-leve-token",
            "YOUTUBE_REFRESH_TOKEN_INSTAGRAM": "instagram-only-token",
        }, clear=True), patch.object(upload_youtube, "Credentials") as credentials,  patch.object(upload_youtube, "Request"), patch.object(upload_youtube, "build"):
            upload_youtube.youtube_client("instagram")
            self.assertEqual(credentials.call_args.kwargs["refresh_token"], "instagram-only-token")

    def test_shopee_uses_only_its_dedicated_refresh_token(self):
        with patch.dict(os.environ, {
            "YOUTUBE_CLIENT_ID": "client-id",
            "YOUTUBE_CLIENT_SECRET": "client-secret",
            "YOUTUBE_REFRESH_TOKEN": "viva-leve-token",
            "YOUTUBE_REFRESH_TOKEN_SHOPEE": "shopee-only-token",
        }, clear=True), patch.object(upload_youtube, "Credentials") as credentials,  patch.object(upload_youtube, "Request"), patch.object(upload_youtube, "build"):
            upload_youtube.youtube_client("shopee")
            self.assertEqual(credentials.call_args.kwargs["refresh_token"], "shopee-only-token")


if __name__ == "__main__":
    unittest.main()
