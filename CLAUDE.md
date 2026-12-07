# Canal 1 — Agência MKT Instagram (youtube-instagram-automacao)

Instruções para o Claude Code neste repositório. **Este é o canal de referência**:
o que funciona aqui (post automático, thumbnails, SEO) é o modelo para os outros dois.

## O canal
- YouTube: "Agência MKT Instagram" (`UCvSLu2M778ex3WsBlGtGv3g`). **2 vídeos horizontais** (16:9, ~60–75 s) **+ 13 Shorts por dia** (vertical 1080×1920, **~10 s** desde 07/12/2026) desde 06/12/2026. Shorts trazem quase todo o alcance; os 2 vídeos são o destino clicável (link na descrição). Objetivo do canal: **vendas**.
- Objetivo: ser encontrado na busca e levar o espectador ao **link em destaque na 1ª linha da descrição** (pacotes de seguidores/visualizações/curtidas da Agência MKT).
- Horários (Brasília): **15 publicações por dia, dinâmicas** — `affiliate/schedule_plan.py` (`build_day()`) sorteia 15 horários diferentes a cada dia (07:30–22:45, ≥45 min entre publicações) puxados para as horas com mais views/dia; os **2 vídeos** ficam com o melhor horário de cada trecho do dia (slots 1–2) e os **13 Shorts** com os demais (slots 21–33; até 35). Quantidades: `INSTAGRAM_LONGS_PER_DAY` / `INSTAGRAM_SHORTS_PER_DAY`. Planos em `seo/schedule-instagram.json` (`{"videos": [...], "shorts": [...]}` por dia; um dia já planejado é respeitado mesmo se as quantidades mudarem — a nova proporção vale do dia seguinte; recalculado diariamente pelo `seo-review.yml`). **Slot 11 = teste de vídeo, slot 39 = teste de Short.**
- Não mexer nos repositórios dos outros canais a partir daqui.

## Pipeline (o que já funciona)
| Etapa | Arquivo |
|---|---|
| Temas (catálogo + descoberta) | `video-automation/affiliate/instagram_topics.json`, `discover_instagram_topics.py`; **prioridade: `real_problem` (problemas reais buscados no YouTube, `real_problem_topics.py`, com sintoma → causa → passos) > aulas curadas > tendências aprovadas > `seg-XX-NN` (30 aulas × 10 nichos)**; pesquisa de buscas reais: `research_real_problems.py` (workflow `research-real-problems.yml` → branch `preview-pesquisa`); `select_topic()` nunca repete tema, a mesma lição (família, ex.: bio em 10 nichos) descansa ≥4 dias, nichos alternam; catálogo esgotado → recicla o tema mais antigo (≥30 dias) com ângulo novo |
| Roteiro, narração e SEO | `generate_instagram_video.py` → `build_copy()`, `chapter_durations()`, `youtube_chapters()` |
| Pesquisa de busca (YouTube Agent Skill) | `youtube_agent_research.py` (autocomplete `client=firefox`, pt-BR; perfil do canal em `CHANNEL_PROFILES`) |
| Voz | `human_voice.py`: voz neural Microsoft (edge-tts) `pt-BR-ThalitaMultilingualNeural`, +4%, masterização (`master_to_mp3` em `instagram_kokoro_tts.py`); reserva Francisca → Kokoro. Roteiro em tom de conversa (frases curtas, "faz assim", "pra") |
| Shorts | **Formato nativo** (`shorts_native.py`, padrão `INSTAGRAM_SHORT_FORMAT=native`): tela cheia 1080×1920, **~10 s** (`INSTAGRAM_SHORT_LENGTH=fast`, padrão): pergunta do problema + os 3 passos falados numa frase e aparecendo um a um na tela (✅) + fechamento curto "Quer mais seguidores?" (YouTube: "visita o canal: link no topo"; Facebook: "clica no link da descrição"), voz `SHORT_TTS_RATE=+18%`, mínimo 8,6 s; `full` = formato antigo de ~20 s com gancho + 3 passos separados + impulso/canal/aviso (link em Short **não é clicável**: o fechamento manda visitar o nosso canal e acessar o link do site; sem "vídeo relacionado"); roteiros curtos em `short_scripts.py` (todo tema real precisa ter); título curto de gancho com emoji `… #instagram #shorts` (sem o sufixo de venda), link na 1ª linha da descrição (`shorts.native_short_copy`). Formato antigo (`legacy`) em `shorts.py`. Marcador `…-slot-2X-short-<id>.json` |
| Cenas animadas originais | `motion_scenes.py` — 4 capítulos: gancho, problema, solução (checklist), resultado/CTA; sincronizados com a narração |
| Thumbnail | `thumbnails.py` → `make_click_thumbnail()` (gancho curto por família de tema, celular + "+ SEGUIDORES", nicho) |
| Upload | `upload_youtube.py` (pt-BR, notifica inscritos, thumbnail, marcador no release) |
| Facebook | `upload_facebook.py`: depois do YouTube, **todo vídeo do horário** vai para a Página do Facebook "Agencia MKT" (Short → Reel pelo fluxo start→upload→finish, usando a **versão própria do Facebook** `…-facebook.mp4` gerada junto com o Short: mesmo vídeo, mas o final diz **"clica no link da descrição"** — no YouTube o final continua "visita o nosso canal e acessa o link do site"; horizontal → vídeo da Página em graph-video, mesmo arquivo do YouTube, que já termina com "link na descrição"). Secrets `FACEBOOK_PAGE_ID` + `FACEBOOK_PAGE_TOKEN` (token de Página que não expira). Legenda com link `ig=Facebook&utm_source=facebook&utm_medium=reels|video` (sem capítulos do YouTube) e conferência da legenda gravada (`FACEBOOK_CAPTION_CHECK`); marcador `…-slot-NN-facebook-<id>.json` (nunca repete); passo opcional (`continue-on-error`). Teste: `facebook-reels-test.yml` (posta 1 Reel + 1 vídeo de verdade na Página) |
| Rastreio de vendas | `track_links()` (`generate_instagram_video.py`): todo link do site recebe `utm_source=youtube&utm_medium=shorts|video&utm_campaign=<tema>&utm_content=<data>-s<slot>` (mantém `ig=Youtube`) |
| Agenda | `.github/workflows/youtube-instagram.yml` (cron a cada 30 min) + `next_due_slot.py` (publica o horário mais antigo pendente, janela 3 h) |
| Monitor | `instagram-publication-watchdog.yml` + `video-automation/monitor/` (`channel.json`), redispara sem duplicar |
| SEO contínuo + horários | `seo-review.yml` (diário; o heartbeat também dispara) + `video-automation/seo/seo_performance_review.py` → `video-automation/seo/` (inclui `hour_scores` e planos de horário) |

### Regras que não podem quebrar
1. **Um vídeo por data+horário.** Idempotência em `release_slot_published()` (`video_common.py`) e `YOUTUBE_SKIP_SLOT_ALREADY_PUBLISHED`. Nunca trocar para checagem por tema (já gerou o horário 1 publicado 5×).
2. **Visual sempre relacionado ao tema**: padrão `INSTAGRAM_VISUAL_MODE=animated`. `footage` (Wikimedia Commons) só como opção; se faltar clipe, cai nas animações — nunca bloqueia nem usa vídeo de outro assunto.
3. **SEO** (vídeos horizontais; Shorts usam título de gancho, ver tabela): título `<assunto> | Seguidores Instagram` (corte em palavra inteira, ≤100); descrição com link na 1ª linha, palavra-chave na 2ª, capítulos quando todos ≥10 s, link repetido no fim, hashtags; tags do autocomplete filtradas (sem anos antigos), ≤500 caracteres.
4. Narração do vídeo horizontal cita "conquistar mais seguidores no Instagram" e o aviso de que os serviços **não garantem** resultados. No Short de ~10 s (aprovado pelo usuário em 07/12/2026) a fala é "Quer mais seguidores?" e o aviso de que **não garantem** resultados fica **escrito na tela do fechamento** e na descrição. Shorts convidam a visitar o canal (YouTube) ou clicar no link da descrição (Facebook) e mantêm o link na descrição.
5. Thumbnail 1280×720, <2 MB, arte própria (sem foto de banco/logo de terceiros), canto inferior direito livre (duração do YouTube).
6. Fontes em `affiliate/fonts/` são OFL — manter os arquivos de licença.
7. **Regra comercial**: a agência vende seguidores (mundiais), curtidas e visualizações. Nenhum tema pode falar mal de seguidores comprados/"falsos", ensinar a removê-los ou tratar perda/limpeza de seguidores como problema (`validate_topic()` rejeita). Fechamento padrão: "quer um impulso pro seu perfil? a gente tem serviços de seguidores, curtidas e visualizações" + link na descrição + aviso de que não garantem resultados.

## Atualização contínua de temas
- `research-real-problems.yml` (todo dia, 06:29) pesquisa o autocomplete do YouTube e grava `video-automation/seo/real-problem-backlog.json` com as buscas reais **ainda sem tema**.
- O mesmo workflow grava `video-automation/seo/viral-references-instagram.json` (`seo/viral_references.py`): os Shorts **mais vistos por hora** dos últimos 14 dias no nicho (título com Instagram/Reels/seguidores **e** cara de dica; português; só metadados, nunca copiar vídeo/roteiro/arte) + padrões (duração, ganchos, palavras). Custa ~100 unidades de cota por busca (10 buscas/dia).
- Uma tarefa agendada do Claude (todo dia, 19:47) lê essa fila **e as referências virais (priorizar temas parecidos com os que mais crescem, ex.: novidades/funções novas do Instagram)** e acrescenta um lote de 12–15 temas em `affiliate/real_problem_topics.py` (`REAL_PROBLEMS += [...]`): tema = problema real com sintoma (`problem`, lido após "Sabe quando"), causa (`cause`) e 3–4 passos oficiais e seguros (`tip`), título = busca real. Sem duplicar temas existentes (mesmo sentido), sem apps de terceiros com senha, sem temas contra a regra comercial. Para cada tema novo, acrescentar também o roteiro curto em `affiliate/short_scripts.py` (gancho em pergunta + 3 passos de até ~7 palavras). Depois roda `python video-automation/affiliate/real_problem_topics.py`, os testes, o teste de vídeo, PR e merge.
- **Só temas reais**: `select_topic()` usa um tema real inédito ou um tema real publicado há 30+ dias (ângulo novo). Aulas genéricas, tendências e `seg-XX-NN` são só reserva de emergência. O canal usa ~14 temas por semana nos vídeos longos e ~91 nos Shorts (histórico separado); o lote diário (84–105/semana) mantém sobra.

## Como testar (nunca publicar em teste)
- Rápido: `cd video-automation/tests && python -m unittest test_instagram_youtube_automation test_youtube_seo_skill`
- Vídeo real sem publicar: `test-instagram-video-generation.yml --ref <branch>` (padrão gera slot 11 + Short 39) → MP4/JPG/JSON/MP3 no branch `preview-video-teste` (`git clone -b preview-video-teste --depth 1`).
- Comparar vozes: `test-instagram-audio.yml` → amostras no branch `preview-audio-teste`.
- Disparar workflows daqui: `gh api -X POST repos/<repo>/actions/workflows/<arquivo>/dispatches -f ref=<branch> -f "inputs[slot]=11"` (`gh workflow run` é bloqueado nesta sessão).
- Pipeline de produção sem publicar: `gh workflow run youtube-instagram.yml -f slot=11 -f publish_public=false`.

## Fluxo de trabalho
- Criar branch → commit → testar com os workflows acima → PR → merge (squash) no `main`. Push direto no `main` é bloqueado nesta sessão; merge via PR funciona.
- Outras sessões do Claude também commitam aqui: sempre `git fetch` + rebase antes do PR.
- Secrets usados: `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN_INSTAGRAM` (escopo só de upload — legendas .srt exigiriam reautorizar com `youtube.force-ssl`).

## Pendências conhecidas
- Cota da API do YouTube: cada upload custa ~1.600 unidades (cota padrão 10.000/dia). 2 vídeos + 13 Shorts (15 uploads) por dia passam disso se a cota do projeto não tiver sido ampliada. Se aparecer `quotaExceeded`, reduzir `INSTAGRAM_SHORTS_PER_DAY` ou pedir aumento de cota no Google Cloud.
- Bateria `test_instagram_youtube_automation` inteira é lenta (teste de storyboard) e estoura tempo no CI.
