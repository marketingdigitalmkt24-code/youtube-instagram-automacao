# Canal 1 — Agência MKT Instagram (youtube-instagram-automacao)

Instruções para o Claude Code neste repositório. **Este é o canal de referência**:
o que funciona aqui (post automático, thumbnails, SEO) é o modelo para os outros dois.

## O canal
- YouTube: "Agência MKT Instagram" (`UCvSLu2M778ex3WsBlGtGv3g`). Vídeos de dicas de Instagram, 16:9, ~45–60 s.
- Objetivo: ser encontrado na busca e levar o espectador ao **link em destaque na 1ª linha da descrição** (pacotes de seguidores/visualizações/curtidas da Agência MKT).
- Horários (Brasília): **10 por dia, dinâmicos** — `affiliate/schedule_plan.py` sorteia horários diferentes a cada dia (07:30–22:45, ≥70 min entre vídeos) puxados para as horas com mais views/dia (`seo/schedule-instagram.json`, recalculado diariamente pelo `seo-review.yml`; planos de ontem/hoje ficam congelados). Slots 1–10 = ordem cronológica do dia. **Slot 11 = só testes.**
- Não mexer nos repositórios dos outros canais a partir daqui.

## Pipeline (o que já funciona)
| Etapa | Arquivo |
|---|---|
| Temas (catálogo + descoberta) | `video-automation/affiliate/instagram_topics.json`, `discover_instagram_topics.py`; `select_topic()` nunca repete tema, a mesma lição (família, ex.: bio em 10 nichos) descansa ≥4 dias, nichos alternam; catálogo esgotado → recicla o tema mais antigo (≥30 dias) com ângulo novo |
| Roteiro, narração e SEO | `generate_instagram_video.py` → `build_copy()`, `chapter_durations()`, `youtube_chapters()` |
| Pesquisa de busca (YouTube Agent Skill) | `youtube_agent_research.py` (autocomplete `client=firefox`, pt-BR; perfil do canal em `CHANNEL_PROFILES`) |
| Voz | `instagram_kokoro_tts.py` (Kokoro PT-BR; fallback edge-tts) |
| Cenas animadas originais | `motion_scenes.py` — 4 capítulos: gancho, problema, solução (checklist), resultado/CTA; sincronizados com a narração |
| Thumbnail | `thumbnails.py` → `make_click_thumbnail()` (gancho curto por família de tema, celular + "+ SEGUIDORES", nicho) |
| Upload | `upload_youtube.py` (pt-BR, notifica inscritos, thumbnail, marcador no release) |
| Agenda | `.github/workflows/youtube-instagram.yml` (cron a cada 30 min) + `next_due_slot.py` (publica o horário mais antigo pendente, janela 3 h) |
| Monitor | `instagram-publication-watchdog.yml` + `video-automation/monitor/` (`channel.json`), redispara sem duplicar |
| SEO contínuo + horários | `seo-review.yml` (diário; o heartbeat também dispara) + `video-automation/seo/seo_performance_review.py` → `video-automation/seo/` (inclui `hour_scores` e planos de horário) |

### Regras que não podem quebrar
1. **Um vídeo por data+horário.** Idempotência em `release_slot_published()` (`video_common.py`) e `YOUTUBE_SKIP_SLOT_ALREADY_PUBLISHED`. Nunca trocar para checagem por tema (já gerou o horário 1 publicado 5×).
2. **Visual sempre relacionado ao tema**: padrão `INSTAGRAM_VISUAL_MODE=animated`. `footage` (Wikimedia Commons) só como opção; se faltar clipe, cai nas animações — nunca bloqueia nem usa vídeo de outro assunto.
3. **SEO**: título `<assunto> | Seguidores Instagram` (corte em palavra inteira, ≤100); descrição com link na 1ª linha, palavra-chave na 2ª, capítulos quando todos ≥10 s, link repetido no fim, hashtags; tags do autocomplete filtradas (sem anos antigos), ≤500 caracteres.
4. Narração cita "conquistar mais seguidores no Instagram" e o aviso de que os serviços **não garantem** resultados.
5. Thumbnail 1280×720, <2 MB, arte própria (sem foto de banco/logo de terceiros), canto inferior direito livre (duração do YouTube).
6. Fontes em `affiliate/fonts/` são OFL — manter os arquivos de licença.

## Como testar (nunca publicar em teste)
- Rápido: `cd video-automation/tests && python -m unittest test_instagram_youtube_automation test_youtube_seo_skill`
- Vídeo real sem publicar: `gh workflow run test-instagram-video-generation.yml --ref <branch>` → o MP4/JPG/JSON vão para o branch `preview-video-teste` (baixar com `git clone -b preview-video-teste --depth 1`).
- Pipeline de produção sem publicar: `gh workflow run youtube-instagram.yml -f slot=11 -f publish_public=false`.

## Fluxo de trabalho
- Criar branch → commit → testar com os workflows acima → PR → merge (squash) no `main`. Push direto no `main` é bloqueado nesta sessão; merge via PR funciona.
- Outras sessões do Claude também commitam aqui: sempre `git fetch` + rebase antes do PR.
- Secrets usados: `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN_INSTAGRAM` (escopo só de upload — legendas .srt exigiriam reautorizar com `youtube.force-ssl`).

## Pendências conhecidas
- Bateria `test_instagram_youtube_automation` inteira é lenta (teste de storyboard) e estoura tempo no CI.
