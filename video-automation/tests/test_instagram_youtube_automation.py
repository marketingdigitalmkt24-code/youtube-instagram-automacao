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

    def test_feed_parser_ignores_forbidden_xml_control_characters(self):
        import discover_instagram_topics as discovery

        class Response:
            content = b'<?xml version="1.0"?><rss><channel><item><title>Instagram tutorial & dicas\x0b de Reels</title><link>https://example.com/a</link><description>Como criar um Reel</description></item></channel></rss>'
            def raise_for_status(self):
                pass

        with patch.object(discovery.requests, "get", return_value=Response()):
            items = discovery.read_feed("https://example.com/feed.xml")
        self.assertEqual(len(items), 1)
        self.assertIn("Instagram tutorial", items[0]["title"])

    def test_discovered_trends_require_editorial_review(self):
        import discover_instagram_topics as discovery
        topic = discovery.make_topic({
            "url": "https://example.com/instagram-update",
            "title": "Instagram lança uma nova ferramenta",
            "summary": "A ferramenta permite editar vídeos.",
            "published": "2026-11-30",
        })
        self.assertEqual(topic["editorial_status"], "pending_review")
        with self.assertRaises(ValueError):
            instagram.validate_topic(topic)

    def test_upload_requires_primary_keyword_in_spoken_subtitles(self):
        with tempfile.TemporaryDirectory() as directory:
            subtitles = Path(directory) / "voice.srt"
            subtitles.write_text("1\n00:00:00,000 --> 00:00:03,000\nNeste vídeo, vamos falar sobre visualizações nos Reels.\n", encoding="utf-8")
            keyword = "visualizações nos Reels"
            upload_youtube.validate_spoken_keyword(subtitles, {"primary_keyword": keyword, "spoken_keyword": keyword})
            subtitles.write_text(
                "1\n00:00:00,000 --> 00:00:01,500\nVocê pode conquistar mais\n\n"
                "2\n00:00:01,500 --> 00:00:03,000\nseguidores no Instagram com conteúdo útil.\n",
                encoding="utf-8",
            )
            upload_youtube.validate_spoken_keyword(subtitles, {"primary_keyword": "Seguidores Instagram", "spoken_keyword": "conquistar mais seguidores no Instagram"})
            with self.assertRaisesRegex(RuntimeError, "não aparece na legenda"):
                upload_youtube.validate_spoken_keyword(subtitles, {"primary_keyword": "keyword ausente", "spoken_keyword": "keyword ausente"})

    def test_topic_bank_is_large_and_unique(self):
        topics = json.loads((ROOT / "video-automation/affiliate/instagram_topics.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(sum(item.get("campaign") == "followers_growth" for item in topics), 300)
        ids = [item["id"] for item in topics]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(item.get("keyword") and item.get("tip") for item in topics))

    def test_eleven_daily_slots_have_distinct_content_families(self):
        topics = json.loads((ROOT / "video-automation/affiliate/instagram_topics.json").read_text(encoding="utf-8"))
        history = {}
        selected = []
        for slot in range(1, 12):
            topic, _, content_id = instagram.select_topic("2026-11-29", slot, topics, history=history)
            selected.append((topic, content_id))
            history.setdefault(content_id, []).append("2026-11-29")

        ids = [content_id for _, content_id in selected]
        families = [instagram.topic_family_id(content_id) for content_id in ids]
        self.assertEqual(len(ids), 11)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(families), len(set(families)))

    def test_description_has_real_paragraph_breaks_and_offer_link_first(self):
        topic = {
            "id": "description-format",
            "keyword": "Instagram para lojas",
            "subject": "Como apresentar seus produtos",
            "search_keyword": "conteúdo para lojas no Instagram",
            "thumbnail_hook": "MOSTRE SEUS PRODUTOS",
            "problem": "o público não entende o que a loja oferece",
            "tip": "Mostre um produto, explique seu benefício e informe como encontrar os detalhes."
        }
        _, _, description, _ = instagram.build_copy(topic, 0)
        self.assertTrue(description.startswith("👉 CONHEÇA OS PACOTES DE SEGUIDORES INSTAGRAM:"))
        self.assertIn("\n\n", description)
        self.assertNotIn("\\n", description)
        self.assertIn("APRENDA NESTE VÍDEO", description)
        self.assertIn("IMPORTANTE\n", description)

    def test_seo_copy_highlights_packages_and_uses_follower_keywords(self):
        topic = {"id": "views-reels-baixas", "keyword": "visualizações nos Reels", "subject": "Como aumentar as visualizações", "search_keyword": "visualizações nos Reels", "thumbnail_hook": "REELS SEM VIEWS?", "problem": "seus Reels recebem poucas visualizações", "tip": "Comece com a solução."}
        narration, title, description, tags = instagram.build_copy(topic, 0)
        # A busca exata aparece logo na 2ª linha (visível antes de "mais").
        self.assertIn("visualizações nos reels", description.lower().splitlines()[1])
        self.assertTrue(title.startswith("Como aumentar as visualizações nos Reels"))
        self.assertIn("👉 CONHEÇA OS PACOTES DE VISUALIZAÇÕES: https://www.agenciamkt.top/visualizacoes-automaticas?ig=Youtube", description)
        self.assertTrue(title.startswith("Como aumentar as visualizações"))
        self.assertTrue(title.endswith(" | Seguidores Instagram"))
        _, next_title, _, _ = instagram.build_copy(topic, 1)
        self.assertTrue(next_title.endswith(" | Seguidores Instagram"))
        self.assertLessEqual(len(next_title), 100)
        self.assertIn("seguidores instagram", [tag.lower() for tag in tags])
        self.assertIn("não garantem engajamento, vendas ou resultados", narration)
        self.assertIn("deixa o like", narration)
        self.assertIn("se inscreve no canal", narration)
        self.assertNotIn("desconfie de promessas de crescimento garantido", narration)
        self.assertNotIn("Dicas para Instagram", title)
        self.assertIn("conquistar mais seguidores no Instagram", narration)
        self.assertFalse(narration.lower().startswith("seguidores instagram"))
        self.assertIn("poucas visualizações", narration)
        self.assertIn("solução", narration.lower())
        self.assertTrue(tags)



    def test_description_routes_to_matching_service_page(self):
        cases = [
            (
                {"keyword": "poucas visualizações nos Reels", "subject": "Como aumentar visualizações", "problem": "Reels com poucas visualizações", "tip": "Comece pelo resultado."},
                "https://www.agenciamkt.top/visualizacoes-automaticas?ig=Youtube",
                "views",
            ),
            (
                {"keyword": "como aumentar curtidas e engajamento", "subject": "Como melhorar engajamento", "problem": "poucas curtidas e interações", "tip": "Faça uma pergunta específica."},
                "https://www.agenciamkt.top/curtidas?ig=Youtube",
                "engagement",
            ),
            (
                {"keyword": "comprar seguidores Instagram", "subject": "Como escolher seguidores", "problem": "quer comprar seguidores", "tip": "Avalie as opções."},
                "https://www.agenciamkt.top/?ig=Youtube",
                "followers",
            ),
        ]
        for index, (topic, expected_url, expected_category) in enumerate(cases):
            topic.setdefault("id", f"routing-case-{index}")
            topic.setdefault("search_keyword", topic["keyword"])
            topic.setdefault("thumbnail_hook", topic["subject"].upper())
            _, _, description, _ = instagram.build_copy(topic, 0)
            self.assertIn(expected_url, description)
            self.assertEqual(instagram.get_offer_for_topic(topic)[0], expected_category)

    def test_all_topics_have_complete_editorial_fields_and_fixed_seo_title_order(self):
        topics = json.loads((ROOT / "video-automation/affiliate/instagram_topics.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(topics), 80)
        self.assertTrue(all("Você tem dificuldade para aplicar" not in item["problem"] for item in topics))
        generation_topics = [
            item for item in topics
            if item.get("campaign") == "followers_growth"
            and not item.get("trend_source")
        ]
        self.assertEqual(
            len({item["problem"].strip().casefold() for item in generation_topics}),
            len(generation_topics),
            "Curated evergreen topics eligible for generation must have distinct problems",
        )
        for topic in topics:
            # Historical entries and discovered news remain archived for
            # deduplication/audit, but only curated evergreen topics and
            # explicitly approved trends are generation candidates.
            if topic.get("campaign") != "followers_growth":
                continue
            if topic.get("trend_source") and topic.get("editorial_status") != "approved":
                with self.assertRaises(ValueError):
                    instagram.validate_topic(topic)
                continue
            instagram.validate_topic(topic)
            for angle in range(5):
                narration, title, description, tags = instagram.build_copy(topic, angle)
                self.assertTrue(title.endswith(" | Seguidores Instagram"))
                self.assertLessEqual(len(title), 100)
                self.assertIn("conquistar mais seguidores no instagram", narration.casefold())
                self.assertFalse(narration.casefold().startswith("seguidores instagram"))
                # Real-problem scripts turn the symptom into a question ("Sabe quando ...?").
                self.assertIn(topic["problem"].casefold().rstrip(" ."), narration.casefold())
                if topic.get("cause"):
                    self.assertIn(topic["cause"].casefold(), narration.casefold())
                self.assertIn(topic["tip"].casefold(), narration.casefold())
                self.assertTrue(description)
                self.assertTrue(tags)

    def test_active_topics_are_unique_and_all_titles_use_follower_keyword(self):
        topics = json.loads((ROOT / "video-automation/affiliate/instagram_topics.json").read_text(encoding="utf-8"))
        active = [item for item in topics if item.get("campaign") == "followers_growth" and not item.get("trend_source")]
        self.assertGreaterEqual(len(active), 300)
        self.assertEqual(len({item["id"] for item in active}), len(active))
        self.assertEqual(len({item["subject"] for item in active}), len(active))
        for topic in active:
            _, title, _, _ = instagram.build_copy(topic, 0)
            self.assertTrue(title.endswith(" | Seguidores Instagram"))
            self.assertLessEqual(len(title), 100)

    def test_real_problem_topics_come_first_with_symptom_cause_and_steps(self):
        topics = json.loads((ROOT / "video-automation/affiliate/instagram_topics.json").read_text(encoding="utf-8"))
        real = [t for t in topics if t.get("real_problem")]
        self.assertGreaterEqual(len(real), 50)
        for topic in real:
            self.assertTrue(topic["cause"].strip())
            self.assertGreaterEqual(len([s for s in topic["tip"].split(". ") if s.strip()]), 3, topic["id"])
            self.assertNotIn(topic["tip"][:40].casefold(), topic["problem"].casefold())
            _, title, _, _ = instagram.build_copy(topic, 0)
            self.assertTrue(title.startswith(topic["subject"].rstrip("?")), title)
        selected, _, _ = instagram.select_topic("2026-12-01", 1, topics, history={})
        self.assertTrue(selected.get("real_problem"))
        # Termos dos vídeos virais do canal puxam um tema real parecido para a frente.
        stories = next(t for t in real if "stories" in t["subject"].lower())
        viral_terms = {"stories": 6.0}
        self.assertEqual(instagram.viral_affinity(stories, viral_terms), 3)
        self.assertEqual(instagram.viral_affinity(stories, None), 0)
        # Temas em alta continuam na frente; entre os demais, o parecido com o viral sai antes.
        calm = [t for t in topics if not t.get("trending")]
        plain, _, _ = instagram.select_topic("2026-12-01", 1, calm, history={})
        boosted, _, _ = instagram.select_topic("2026-12-01", 1, calm, history={}, viral_terms=viral_terms)
        self.assertTrue(boosted.get("real_problem"))
        self.assertGreater(instagram.viral_affinity(boosted, viral_terms), 0)
        seg = next(t for t in topics if t["id"] == "seg-01-04")
        self.assertNotIn("Para um perfil de", seg["tip"])
        self.assertEqual(seg["problem"].count(". "), 0, "problema de nicho não pode trazer a solução junto")

    def test_topics_against_follower_services_are_rejected_and_cta_offers_boost(self):
        base = {"id": "x", "campaign": "followers_growth", "keyword": "seguidores", "search_keyword": "seguidores",
                "thumbnail_hook": "X", "subject": "Como remover seguidores falsos do Instagram",
                "problem": "seu perfil tem seguidores falsos", "tip": "Remova os seguidores falsos aos poucos."}
        with self.assertRaisesRegex(ValueError, "contrário aos serviços"):
            instagram.validate_topic(base)
        topics = json.loads((ROOT / "video-automation/affiliate/instagram_topics.json").read_text(encoding="utf-8"))
        ids = {t["id"] for t in topics}
        self.assertNotIn("real-remover-seguidores-falsos", ids)
        self.assertNotIn("real-seguidores-sumindo", ids)
        topic = next(t for t in topics if t["id"] == "real-acao-bloqueada")
        narration = instagram.build_copy(topic, 0)[0]
        self.assertIn("quer um impulso pro seu perfil", narration)
        self.assertIn("seguidores, curtidas e visualizações", narration)
        self.assertIn("não garantem", narration)
        import shorts
        title, tags = instagram.build_copy(topic, 0)[1], instagram.build_copy(topic, 0)[3]
        short = shorts.build_short_copy(topic, 0, title, tags, instagram.get_offer_for_topic(topic)[1], "pacotes")[0]
        self.assertIn("Quer um impulso pro seu perfil?", short)
        self.assertIn("Visita o nosso canal", short)

    def test_old_real_problem_is_reused_before_generic_lessons(self):
        topics = json.loads((ROOT / "video-automation/affiliate/instagram_topics.json").read_text(encoding="utf-8"))
        real = [t for t in topics if t.get("real_problem")]
        history = {t["id"]: ["2026-10-01"] for t in real}  # todos reais já publicados há 60+ dias
        selected, angle, content_id = instagram.select_topic("2026-12-01", 1, topics, history=history)
        self.assertTrue(selected.get("real_problem"), content_id)
        recent = {t["id"]: ["2026-11-25"] for t in real}  # publicados há 6 dias: reserva genérica
        selected, _, _ = instagram.select_topic("2026-12-01", 1, topics, history=recent)
        self.assertFalse(selected.get("real_problem"))

    def test_native_short_is_short_hook_first_and_keeps_rules(self):
        import shorts
        import shorts_native
        from short_scripts import SHORT_SCRIPTS
        topics = json.loads((ROOT / "video-automation/affiliate/instagram_topics.json").read_text(encoding="utf-8"))
        real = [t for t in topics if t.get("real_problem")]
        for topic in real:
            self.assertIn(topic["id"].removeprefix("real-"), SHORT_SCRIPTS, "todo tema real precisa de roteiro curto")
            # Formato rápido (padrão, ~10 s): problema + 3 passos numa frase + fechamento curto.
            segs = shorts_native.segments_for(topic, mode="fast")
            self.assertEqual([s["kind"] for s in segs], ["hook", "steps", "cta"])
            self.assertTrue(segs[0]["say"].endswith("?"), "gancho em forma de pergunta")
            narration = shorts_native.narration_text(segs)
            self.assertLessEqual(len(narration.split()), 36, "Short rápido precisa ter ~10 s")
            for phrase in ("mais seguidores", "visita o canal", "link no topo"):
                self.assertIn(phrase.casefold(), narration.casefold())
            self.assertIn("não garantem resultados", segs[-1]["note"], "aviso fica escrito na tela")
            self.assertEqual(len(segs[1]["show"]), 3, "problema + solução completa (3 passos)")
            for step in segs[1]["show"]:
                self.assertLessEqual(len(step.split()), 8, step)
            # Formato completo continua disponível (INSTAGRAM_SHORT_LENGTH=full).
            full = shorts_native.narration_text(shorts_native.segments_for(topic, mode="full"))
            for phrase in ("conquistar mais seguidores no Instagram", "não garantem resultados", "visita o nosso canal"):
                self.assertIn(phrase.casefold(), full.casefold())
            hook, steps = shorts_native.script_for(topic)
            _, title, _, tags = instagram.build_copy(topic, 0)
            line = instagram.get_offer_for_topic(topic)[1]
            s_title, desc, s_tags = shorts.native_short_copy(topic, hook, steps, title, tags, line, "pacotes")
            self.assertLessEqual(len(s_title), 100)
            self.assertTrue(s_title.startswith(topic["subject"].rstrip(" .")), s_title)
            self.assertIn(hook.rstrip(), desc.splitlines()[1])
            self.assertNotIn("| Seguidores Instagram", s_title)
            self.assertTrue(desc.splitlines()[0].startswith("👉"))
            self.assertIn("https://www.agenciamkt.top/", desc.splitlines()[0])
            self.assertIn("não garantem", desc)

    def test_spoken_text_goes_into_description_before_disclaimer(self):
        desc = "👉 LINK: https://www.agenciamkt.top/?ig=Youtube\nAssunto\n\nIMPORTANTE\nNão garantem.\n\n#Instagram"
        out = instagram.add_transcript(desc, "Sabe quando o Reels não entrega?  Faz assim: poste no horário certo.")
        self.assertTrue(out.startswith("👉 LINK"))
        self.assertLess(out.index("O QUE FALAMOS NO VÍDEO"), out.index("IMPORTANTE"))
        self.assertIn("Faz assim: poste no horário certo.", out)
        long_out = instagram.add_transcript(desc + "x" * 4600, "Frase longa. " * 200)
        self.assertLessEqual(len(long_out), 5000)

    def test_user_token_is_exchanged_for_page_token(self):
        import upload_facebook
        from unittest import mock

        class Resp:
            def __init__(self, code, data):
                self.status_code, self._data = code, data

            def json(self):
                return self._data

        with mock.patch.object(upload_facebook.requests, "get", return_value=Resp(200, {"access_token": "PAGE", "id": "1"})):
            self.assertEqual(upload_facebook.page_token("1", "USER"), "PAGE")
        with mock.patch.object(upload_facebook.requests, "get", return_value=Resp(400, {"error": {}})):
            self.assertEqual(upload_facebook.page_token("1", "PAGE"), "PAGE")

    def test_instagram_carousel_has_seo_cover_steps_and_bio_call(self):
        import tempfile
        import instagram_carousel as carousel
        from real_problem_topics import build_topics
        topics = build_topics()
        first = carousel.pick_topic(topics, {}, "2026-12-13", 41, {"seguir": 2.0})
        again = carousel.pick_topic(topics, {first["id"]: ["2026-12-13"]}, "2026-12-13", 42, {"seguir": 2.0})
        self.assertNotEqual(first["id"], again["id"])  # nunca repete tema
        everything = {t["id"]: ["2026-12-20"] for t in topics}
        everything[topics[5]["id"]] = ["2026-12-01"]
        self.assertEqual(carousel.pick_topic(topics, everything, "2026-12-21", 41)["id"], topics[5]["id"])
        with tempfile.TemporaryDirectory() as tmp:
            paths, alts = carousel.render_slides(first, Path(tmp))
            from PIL import Image
            self.assertTrue(4 <= len(paths) <= 10)
            self.assertEqual(len(paths), len(alts))
            for path in paths:
                self.assertEqual(Image.open(path).size, (1080, 1350))
                self.assertLess(path.stat().st_size, 8_000_000)
        caption = carousel.carousel_caption(first, ["instagram nao deixa seguir ninguem 2026"])
        self.assertTrue(caption.startswith(first["search_keyword"][:1].upper()))
        self.assertIn("Conheça nossos serviços no link da bio", caption)
        self.assertIn("não garantem", caption)
        self.assertNotRegex(caption.lower(), r"compr\w*|vend\w* (de )?seguidores")

    def test_instagram_story_goes_on_alternate_shorts_only(self):
        import upload_instagram
        self.assertEqual([s for s in range(21, 36) if upload_instagram.story_due(s)], [21, 23, 25, 27, 29, 31, 33, 35])
        self.assertFalse(upload_instagram.story_due(1))
        self.assertFalse(upload_instagram.story_due(2))

    def test_instagram_trial_reels_alternate_with_normal_reels(self):
        import json as _json
        from unittest import mock
        import upload_instagram
        trials = [s for s in range(21, 36) if upload_instagram.trial_due(s)]
        self.assertEqual(trials, [22, 24, 26, 28, 30, 32, 34])
        self.assertFalse(any(upload_instagram.story_due(s) for s in trials))  # Story fica com o Reel normal
        self.assertFalse(upload_instagram.trial_due(1))
        self.assertEqual(_json.loads(upload_instagram.trial_params()), {"graduation_strategy": "SS_PERFORMANCE"})
        with mock.patch.dict("os.environ", {"INSTAGRAM_TRIAL_REELS": "false"}):
            self.assertFalse(upload_instagram.trial_due(22))

    def test_instagram_profile_link_in_youtube_and_facebook_texts(self):
        import shorts
        import upload_facebook
        url = "https://www.instagram.com/agenciamkt_oficial/"
        topic = {"id": "real-link-na-bio", "keyword": "link na bio", "subject": "Como colocar link na bio do Instagram",
                 "search_keyword": "como colocar link na bio do instagram", "tip": "Abra o perfil. Toque em editar. Salve.",
                 "thumbnail_hook": "LINK NA BIO"}
        _, desc, _ = shorts.native_short_copy(
            topic, "Como coloca link na bio?", ["Abra o perfil", "Toque em editar", "Salve"],
            "Como colocar link na bio do Instagram | Seguidores Instagram", [],
            "👉 SEGUIDORES: https://www.agenciamkt.top/?ig=Youtube", "pacotes de seguidores")
        self.assertIn(url, desc)
        caption = upload_facebook.facebook_caption({
            "title": "Como colocar link na bio | Seguidores Instagram", "content_id": "real-link-na-bio",
            "date": "2026-12-14", "slot": 21, "video_format": "short",
            "description": "👉 x: https://www.agenciamkt.top/?ig=Youtube\n\nPASSO A PASSO\n1. Abra\n2. Toque\n3. Salve\n"})
        self.assertIn(url, caption)

    def test_carousel_only_posts_after_its_time(self):
        import instagram_carousel as carousel
        self.assertIsNone(carousel.due_slot(7, 13))
        self.assertIsNone(carousel.due_slot(12, 16))
        self.assertEqual(carousel.due_slot(12, 17), 41)
        self.assertEqual(carousel.due_slot(19, 42), 41)
        self.assertEqual(carousel.due_slot(19, 43), 42)
        self.assertEqual(carousel.due_slot(23, 50), 42)

    def test_short_hook_styles_are_tested_then_best_wins(self):
        import os
        import shorts_native as sn
        os.environ.pop("INSTAGRAM_HOOK_STYLE", None)
        picks = {sn.choose_hook_style(f"2026-12-15-{i}") for i in range(40)}
        self.assertEqual(picks, set(sn.HOOK_STYLES))  # sem dados: testa todos
        stats = {"pergunta": {"videos": 9, "views_per_day": 2.0}, "alerta": {"videos": 9, "views_per_day": 6.0},
                 "segredo": {"videos": 9, "views_per_day": 3.0}}
        picks = [sn.choose_hook_style(f"2026-12-20-{i}", stats) for i in range(100)]
        self.assertGreater(picks.count("alerta"), 60)  # o melhor ganha a maioria
        topic = {"id": "real-acao-bloqueada", "hook_style": "alerta"}
        segs = sn.segments_for(topic, "youtube", "fast")
        self.assertTrue(segs[0]["say"].startswith("Atenção! "))
        self.assertEqual(segs[0]["badge"], "Atenção!")
        self.assertNotIn("Atenção", segs[0]["show"])
        # O seo-review reconhece o estilo pela 2ª linha da descrição (mesmos prefixos).
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "seo"))
        import seo_performance_review as review
        self.assertEqual(dict(review.HOOK_PREFIXES), {k: v for k, v in sn.HOOK_STYLES.items() if v})
        self.assertEqual(review.short_hook_style("x #shorts", "link\nAtenção! Seu Reels travou?"), "alerta")
        self.assertEqual(review.short_hook_style("x #shorts", "link\nSeu Reels travou?"), "pergunta")
        self.assertIsNone(review.short_hook_style("x | Seguidores Instagram", "link\nAtenção!"))

    def test_instagram_reel_caption_points_to_bio_and_keeps_disclaimer(self):
        import upload_instagram
        meta = {
            "title": "como fixar comentario no reels 📌 #instagram #shorts",
            "search_keyword": "como fixar comentario no reels",
            "spoken_keyword": "Seu comentário some no meio?",
            "description": ("link\n\nPASSO A PASSO\n1. Abra o Reels\n2. Segure o comentário\n3. Toque em fixar\n\n"
                            "TAMBÉM PESQUISADO\n• como fixar comentario no reels\n• fixar comentário no instagram\n\nfim"),
        }
        caption = upload_instagram.instagram_caption(meta)
        first = caption.splitlines()[0]
        self.assertTrue(first.startswith("Como fixar comentario no reels"))
        self.assertNotIn("#", first)
        self.assertIn("1️⃣ Abra o Reels", caption)
        self.assertIn("Conheça nossos serviços no link da bio", caption)
        self.assertIn("Também pesquisado: fixar comentário no instagram", caption)
        self.assertIn("link da bio: @agenciamkt_oficial", caption)
        self.assertIn("não garantem", caption)
        self.assertNotRegex(caption.lower(), r"compr\w*|vend\w* (de )?seguidores")
        self.assertLessEqual(len(caption.split("#")) - 1, 5)
        self.assertLessEqual(len(caption), 2200)

    def test_instagram_reel_ending_does_not_talk_about_buying(self):
        import shorts_native
        segs = shorts_native.segments_for({"id": "real-reels-sem-views", "search_keyword": "x"}, "instagram", "fast")
        self.assertIn("Conheça nossos serviços no link da bio", segs[-1]["say"])
        self.assertNotIn("compr", segs[-1]["say"].lower())

    def test_captions_upload_is_skipped_without_force_ssl_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            srt = Path(tmp) / "a.srt"
            srt.write_text("1\n00:00:00,000 --> 00:00:02,000\nOlá\n", encoding="utf-8")
            class Creds:
                def __init__(self, **kwargs):
                    self.granted_scopes = ["https://www.googleapis.com/auth/youtube.upload",
                                           "https://www.googleapis.com/auth/youtube.readonly"]
                def refresh(self, request):
                    pass
            with patch.object(upload_youtube, "Credentials", Creds), \
                 patch.object(upload_youtube, "build") as build:
                self.assertFalse(upload_youtube.upload_captions("instagram", "VID", str(srt)))
                build.assert_not_called()
            Creds.__init__ = lambda self, **kw: setattr(self, "granted_scopes",
                                                        ["https://www.googleapis.com/auth/youtube.force-ssl"])
            with patch.object(upload_youtube, "Credentials", Creds), \
                 patch.object(upload_youtube, "build") as build:
                self.assertTrue(upload_youtube.upload_captions("instagram", "VID", str(srt)))
                body = build.return_value.captions.return_value.insert.call_args.kwargs["body"]
                self.assertEqual(body["snippet"]["language"], "pt-BR")

    def test_quota_error_in_verification_does_not_fail_finished_upload(self):
        source = (Path(upload_youtube.__file__)).read_text(encoding="utf-8")
        self.assertIn("YOUTUBE_VERIFY_SKIPPED_QUOTA", source)
        self.assertIn('if prefix != "short"', source, "legenda enviada só nos vídeos horizontais")

    def test_offer_links_get_utm_per_video_and_format(self):
        text = ("👉 X: https://www.agenciamkt.top/?ig=Youtube\n"
                "🔗 Y: https://www.agenciamkt.top/curtidas?ig=Youtube\n"
                "Canal: https://www.youtube.com/channel/UCvSLu2M778ex3WsBlGtGv3g")
        out = instagram.track_links(text, "shorts", "real-acao-bloqueada", "2026-12-06", 21)
        self.assertIn("https://www.agenciamkt.top/?ig=Youtube&utm_source=youtube&utm_medium=shorts"
                      "&utm_campaign=real-acao-bloqueada&utm_content=2026-12-06-s21", out)
        self.assertIn("curtidas?ig=Youtube&utm_source=youtube", out)
        self.assertNotIn("youtube.com/channel/UCvSLu2M778ex3WsBlGtGv3g&", out)
        self.assertEqual(instagram.track_links(out, "video", "x", "2026-12-06", 1), out, "não duplica UTM")

    def test_facebook_short_variant_points_to_description_link(self):
        import shorts_native
        topics = json.loads((ROOT / "video-automation/affiliate/instagram_topics.json").read_text(encoding="utf-8"))
        topic = next(t for t in topics if t.get("real_problem"))
        for mode in ("fast", "full"):
            yt = shorts_native.segments_for(topic, mode=mode)
            fb = shorts_native.segments_for(topic, "facebook", mode=mode)
            self.assertEqual([s["say"] for s in yt[:-1]], [s["say"] for s in fb[:-1]], "só o final muda")
            self.assertIn("isita o", yt[-1]["say"])
            self.assertNotIn("descrição", yt[-1]["say"])
            self.assertIn("Clica no link da descrição", fb[-1]["say"])

    def test_evergreen_topics_are_selected_before_fresh_trends(self):
        base = {
            "campaign": "followers_growth",
            "keyword": "Instagram para pequenos negócios",
            "search_keyword": "perfil do Instagram",
            "problem": "o perfil não deixa claro o que a empresa oferece",
            "thumbnail_hook": "PERFIL CONFUSO?",
            "tip": "Explique o serviço na bio e fixe três publicações úteis.",
        }
        topics = [
            {**base, "id": "evergreen-first", "subject": "Como deixar o perfil mais claro"},
            {**base, "id": "fresh-trend", "subject": "Como testar uma novidade do Instagram",
             "trend_source": "https://example.com/news", "editorial_status": "approved"},
        ]
        selected, _, content_id = instagram.select_topic("2026-11-30", 1, topics, history={})
        self.assertEqual(selected["id"], "evergreen-first")
        self.assertEqual(content_id, "evergreen-first")

    def test_approved_trend_is_fallback_when_no_evergreen_is_available(self):
        trend = {
            "id": "fresh-trend", "campaign": "followers_growth",
            "keyword": "recurso do Instagram", "search_keyword": "Instagram",
            "subject": "Como testar um recurso do Instagram",
            "problem": "você não sabe como aplicar o recurso no perfil",
            "thumbnail_hook": "TESTE O RECURSO",
            "tip": "Abra a ferramenta, teste em um conteúdo simples e compare o resultado.",
            "trend_source": "https://example.com/news", "editorial_status": "approved",
        }
        selected, _, content_id = instagram.select_topic("2026-11-30", 1, [trend], history={})
        self.assertEqual(selected["id"], "fresh-trend")
        self.assertEqual(content_id, "fresh-trend")

    def test_topic_is_not_reused_after_it_was_published(self):
        topics = json.loads((ROOT / "video-automation/affiliate/instagram_topics.json").read_text(encoding="utf-8"))
        history = {"seg-01-01": ["2026-11-20"], "seg-01-02": ["2026-11-21"]}
        selected, _, content_id = instagram.select_topic("2026-11-30", 1, topics, history=history)
        self.assertNotIn(content_id, {"seg-01-01", "seg-01-02"})
        self.assertEqual(content_id, selected["id"])

    def test_lesson_family_rests_several_days_before_returning(self):
        """Simula 5 dias x 10 horários: nenhuma lição (família) volta antes do descanso."""
        topics = json.loads((ROOT / "video-automation/affiliate/instagram_topics.json").read_text(encoding="utf-8"))
        history, last_day = {}, {}
        for day in range(1, 6):
            run_date = f"2026-12-{day:02d}"
            for slot in range(1, 11):
                _, _, content_id = instagram.select_topic(run_date, slot, topics, history=history)
                self.assertNotIn(content_id, history, "tema repetido")
                family = instagram.topic_family_id(content_id)
                if family in last_day:
                    self.assertGreaterEqual(day - last_day[family], instagram.FAMILY_COOLDOWN_DAYS, family)
                last_day[family] = day
                history[content_id] = [run_date]

    def test_exhausted_catalog_recycles_oldest_topic_with_new_angle(self):
        base = {"campaign": "followers_growth", "keyword": "Instagram", "search_keyword": "Instagram",
                "problem": "o perfil não deixa claro o que oferece", "thumbnail_hook": "PERFIL",
                "tip": "Explique o serviço na bio e fixe três publicações úteis."}
        topics = [{**base, "id": "aula-a", "subject": "Bio clara"},
                  {**base, "id": "aula-b", "subject": "Destaques"}]
        history = {"aula-a": ["2026-10-01"], "aula-b": ["2026-10-20"]}
        selected, angle, content_id = instagram.select_topic("2026-12-01", 1, topics, history=history)
        self.assertEqual(content_id, "aula-a")
        self.assertNotEqual(angle, instagram._stable_angle("aula-a", 0))
        with self.assertRaises(RuntimeError):
            instagram.select_topic("2026-10-25", 1, topics,
                                   history={"aula-a": ["2026-10-10"], "aula-b": ["2026-10-20"]})

    def test_short_copy_invites_to_channel_and_keeps_link_in_description(self):
        import shorts
        topics = json.loads((ROOT / "video-automation/affiliate/instagram_topics.json").read_text(encoding="utf-8"))
        for topic in topics[:40]:
            if topic.get("campaign") != "followers_growth" or topic.get("trend_source"):
                continue
            title, tags = instagram.build_copy(topic, 1)[1], instagram.build_copy(topic, 1)[3]
            _, line, _ = instagram.get_offer_for_topic(topic)
            narration, s_title, desc, s_tags = shorts.build_short_copy(topic, 1, title, tags, line, "pacotes")
            self.assertIn("Visita o nosso canal", narration)
            self.assertIn("link também tá aqui na descrição", narration)
            self.assertIn("não garantem resultados", narration)
            self.assertIn("conquistar mais seguidores no Instagram", narration)
            self.assertLess(len(narration.split()), 170, "Short precisa caber em ~1 minuto")
            self.assertTrue(desc.splitlines()[0].startswith("👉") and "https://www.agenciamkt.top/" in desc.splitlines()[0])
            self.assertIn("#shorts", desc)
            self.assertIn("youtube.com/channel/UCvSLu2M778ex3WsBlGtGv3g", desc)
            self.assertLessEqual(len(s_title), 100)
            self.assertTrue(s_title.endswith(" | Seguidores Instagram"))
            self.assertNotIn(" seu #shorts", s_title)
            self.assertLessEqual(sum(len(t) + 1 for t in s_tags), 500)

    def test_thirteen_daily_shorts_sit_between_two_long_videos(self):
        import schedule_plan
        for day in range(10, 24):
            date = f"2026-12-{day:02d}"
            longs = [h * 60 + m for h, m in schedule_plan.times_for(date)]
            shorts = schedule_plan.short_times_for(date)
            self.assertEqual(len(longs), 2)
            # Dias já congelados no plano podem ter a quantidade antiga (até 15).
            self.assertIn(len(shorts), range(schedule_plan.SHORTS_MIN, len(schedule_plan.SHORT_SLOTS) + 1))
            self.assertEqual([s for s, _, _ in shorts], list(range(21, 21 + len(shorts))))
            for _, h, m in shorts:
                self.assertGreaterEqual(min(abs(h * 60 + m - t) for t in longs), 30)
            # Vídeos longos espalhados: um em cada trecho do dia.
            self.assertGreaterEqual(longs[-1] - longs[0], 3 * 60)

    def test_daily_short_count_changes_and_learns_best_volume(self):
        import schedule_plan
        data, counts = {"plans": {}}, []
        for day in range(1, 29):
            data = schedule_plan.freeze_plans(data, f"2026-12-{day:02d}", {})
            counts.append(len(data["plans"][f"2026-12-{day:02d}"]["shorts"]))
        self.assertTrue(all(a != b for a, b in zip(counts, counts[1:])), counts)
        self.assertGreaterEqual(len(set(counts)), 5, counts)
        # Com dados: a quantidade que rendeu mais views no dia é a mais escolhida.
        log = {f"2026-11-{d:02d}": {"shorts": n, "videos": 2, "views": 1000 if n == 12 else 300, "posts": n + 2}
               for d, n in enumerate([9, 10, 11, 12, 13, 14, 15, 12, 10, 12, 14, 12], start=1)}
        self.assertEqual(schedule_plan.best_volume({"volume_log": log})[0], 12)
        picks = [schedule_plan.shorts_count_for(f"2027-01-{d:02d}", {"volume_log": log, "plans": {}}, 0)
                 for d in range(1, 31)]
        self.assertGreater(picks.count(12), max(picks.count(n) for n in set(picks) - {12}), picks)

    def test_volume_log_measures_each_day_once_at_same_age(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "seo"))
        import seo_performance_review as review
        from datetime import datetime, timezone
        def video(day, hour, title, views):
            return {"status": {"privacyStatus": "public"}, "statistics": {"viewCount": str(views)},
                    "snippet": {"publishedAt": f"2026-12-{day:02d}T{hour:02d}:00:00Z", "title": title}}
        videos = [video(10, 15, "A #instagram #shorts", 100), video(10, 18, "B #shorts", 50),
                  video(10, 20, "C | Seguidores Instagram", 30), video(12, 15, "D #shorts", 999)]
        now = datetime(2026, 12, 12, 23, 0, tzinfo=timezone.utc)
        log = review.update_volume_log(videos, {}, now)
        self.assertEqual(log, {"2026-12-10": {"shorts": 2, "videos": 1, "views": 180, "posts": 3,
                                             "age_days": 2, "measured_on": "2026-12-12"}})
        videos[0]["statistics"]["viewCount"] = "5000"
        self.assertEqual(review.update_volume_log(videos, log, now)["2026-12-10"]["views"], 180)

    def test_daily_schedule_alternates_and_is_frozen(self):
        import schedule_plan
        plans = {d: schedule_plan.build_plan(f"2026-12-{d:02d}") for d in range(1, 8)}
        self.assertGreater(len({tuple(p) for p in plans.values()}), 5)
        for plan in plans.values():
            self.assertEqual(len(plan), 2)
            self.assertEqual(plan, sorted(plan))
        self.assertEqual(schedule_plan.build_plan("2026-12-03"), plans[3])
        boosted = schedule_plan.build_plan("2026-12-03", {"20": 1.0, "21": 1.0, "8": -1.0})
        self.assertEqual(len(boosted), 2)
        today = {"videos": ["12:00", "19:00"],
                 "shorts": [f"{h:02d}:30" for h in range(8, 21)]}
        data = schedule_plan.freeze_plans({"plans": {"2026-12-03": today}}, "2026-12-03", {"20": 1.0})
        self.assertEqual(data["plans"]["2026-12-03"], today, "plano de hoje não muda no meio do dia")
        self.assertIn("2026-12-04", data["plans"])
        self.assertEqual(schedule_plan.times_for("2026-12-03"), schedule_plan.times_for("2026-12-03"))

    def test_incomplete_topic_is_rejected_before_video_generation(self):
        with self.assertRaisesRegex(ValueError, "Tema Instagram incompleto"):
            instagram.build_copy({"id": "broken", "keyword": "Instagram", "tip": "Uma dica suficientemente longa para passar no tamanho."}, 0)

    def test_funil_topic_explains_a_concrete_visitor_journey(self):
        topics = json.loads((ROOT / "video-automation/affiliate/instagram_topics.json").read_text(encoding="utf-8"))
        topic = next(item for item in topics if item["id"] == "funil")
        narration, title, _, _ = instagram.build_copy(topic, 2)
        self.assertIn("descobrem seu perfil", narration)
        self.assertIn("conhecer seu trabalho", narration)
        self.assertIn("Como transformar visitas em próximos passos", title)

    def test_custom_thumbnail_is_distinct_full_hd_youtube_format(self):
        from PIL import Image
        topic = {"keyword": "visualizações nos Reels", "subject": "Como aumentar visualizações", "thumbnail_hook": "REELS SEM VIEWS?"}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "thumbnail.jpg"
            instagram.make_instagram_thumbnail(topic, 0, output)
            with Image.open(output) as rendered:
                self.assertEqual(rendered.size, (1280, 720))
            self.assertGreater(output.stat().st_size, 20_000)

    def test_all_five_scene_styles_render_full_hd(self):
        from PIL import Image
        topic = {"id": "bio-clara", "keyword": "bio do Instagram", "search_keyword": "bio clara para Instagram", "tip": "Deixe sua proposta clara e fácil de entender."}
        with tempfile.TemporaryDirectory() as directory:
            photo = Path(directory) / "source-photo.jpg"
            Image.new("RGB", (1200, 800), (80, 130, 170)).save(photo)
            for angle in range(5):
                output = Path(directory) / f"angle-{angle}.jpg"
                instagram.make_scene(topic, angle, output, photo_path=photo)
                with Image.open(output) as rendered:
                    self.assertEqual(rendered.size, (1920, 1080))
                self.assertGreater(output.stat().st_size, 20_000)
            with self.assertRaisesRegex(RuntimeError, "Cena fotográfica licenciada ausente"):
                instagram.make_scene(topic, 0, Path(directory) / "no-photo.jpg")


    def test_storyboard_render_keeps_four_distinct_scenes_and_burned_captions(self):
        import subprocess
        from PIL import Image
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            topic = {
                "id": "render-check", "keyword": "Instagram",
                "subject": "Organize seu perfil", "problem": "Seu perfil não explica sua oferta.",
                "tip": "Escreva uma descrição objetiva e inclua uma chamada para ação.",
            }
            scenes = []
            for index in range(4):
                source_photo = root / f"source-{index}.jpg"
                Image.new("RGB", (1200, 800), (45 + index * 35, 90 + index * 20, 130)).save(source_photo)
                scene = root / f"scene-{index}.jpg"
                instagram.make_scene(topic, index, scene, photo_path=source_photo)
                scenes.append(scene)
            audio = root / "voice.mp3"
            subprocess.run([
                "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                "sine=frequency=440:duration=12", "-c:a", "libmp3lame", str(audio)
            ], check=True)
            subtitles = root / "captions.srt"
            instagram.build_dynamic_captions(
                "Organize seu perfil. Explique sua oferta com clareza. Teste uma chamada para ação.",
                12.0, subtitles,
            )
            video = root / "render.mp4"
            instagram.render_instagram_storyboard(scenes, audio, subtitles, video)
            self.assertGreater(video.stat().st_size, 150_000)
            self.assertIn("Explique sua oferta com clareza", subtitles.read_text(encoding="utf-8"))
            frame = root / "caption-frame.jpg"
            subprocess.run([
                "ffmpeg", "-y", "-v", "error", "-ss", "1.0", "-i", str(video),
                "-frames:v", "1", str(frame)
            ], check=True)
            with Image.open(frame).convert("RGB") as rendered:
                caption_area = rendered.crop((0, 760, 1920, 1080))
                bright_caption_pixels = sum(
                    1 for red, green, blue in caption_area.getdata()
                    if red > 190 and green > 190 and blue > 190
                )
                self.assertGreater(
                    bright_caption_pixels, 80,
                    "A legenda branca sincronizada não apareceu na área inferior do vídeo.",
                )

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


    def test_dynamic_captions_split_narration_into_changing_phrases(self):
        narration = (
            "Primeiro observe seu perfil. Depois escolha uma dúvida real. "
            "Grave um exemplo simples e publique para comparar os resultados."
        )
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "captions.srt"
            instagram.build_dynamic_captions(narration, 12.0, output)
            content = output.read_text(encoding="utf-8")
        self.assertGreaterEqual(content.count("-->"), 3)
        self.assertIn("Primeiro observe seu perfil.", content)
        self.assertIn("Depois escolha uma dúvida real.", content)

    def test_new_instagram_topic_bank_contains_distinct_practical_topics(self):
        topics = json.loads(instagram.TOPICS.read_text(encoding="utf-8"))
        added = [topic for topic in topics if topic["id"].startswith("ig-variedade-")]
        self.assertGreaterEqual(len(added), 30)
        self.assertEqual(len({topic["subject"] for topic in added}), len(added))
        for topic in added:
            instagram.validate_topic(topic)


if __name__ == "__main__":
    unittest.main()

# Retry generation with direct, verified CC0 scene-photo URLs.
