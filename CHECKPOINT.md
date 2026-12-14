# CHECKPOINT — Canal 1 (Agência MKT Instagram)

Ler junto com o `CLAUDE.md` no início de cada sessão. Atualizar ao final de cada tarefa.

## Objetivo
Crescimento orgânico (alcançar quem **não segue / não é inscrito**) no YouTube, Facebook e
Instagram, levando ao link da Agência MKT (seguidores, curtidas e visualizações). Ordem de
prioridade: alcance de gente nova → atenção → retenção → compartilhamento → seguidores/inscritos
→ visitas ao site → vendas.

## Estado atual (14/12/2026)
- **Funcionando em produção** (ver tabela do `CLAUDE.md`): 2 vídeos 16:9 + 9–13 Shorts/dia no
  YouTube, cópia para Facebook (Reel/vídeo) e Instagram (Reel + Stories alternados + 2 carrosséis/dia),
  site de dicas no GitHub Pages, temas de problemas reais (autocomplete do YouTube), referências
  virais do nicho (só metadados), A/B de aberturas dos Shorts, horários e volume diário aprendidos
  com dados reais, rastreio UTM, watchdog.
- **Números reais (relatório de 14/12/2026, 173 vídeos públicos)**: média 4,8 views/dia por vídeo,
  mediana 1,9. Melhores: Shorts de problema concreto ("Instagram não posta Stories", "duas contas
  no mesmo Instagram", "figurinhas no Direct"). Piores: vídeos horizontais genéricos (Muse,
  afiliado, "não consigo entrar"). 11 Shorts/dia rendeu mais que 13 (1 dia medido — pouco ainda).

## Feito nesta sessão (14/12/2026, branch `claude/wonderful-fermi-6m81y6`)
1. **Detecção viral** (`seo_performance_review.viral_detection`): vídeos ≥2× a mediana de views/dia
   (mínimo 20 views; ≥5× = forte) → `viral_videos` e `viral_terms` no `learnings-instagram.json` e
   seção "Candidatos a viral" no relatório.
2. **Temas puxados pelos virais**: `select_topic(..., viral_terms=)` + `viral_affinity()` em
   `generate_instagram_video.py` — entre temas reais inéditos e descansados, os parecidos com os
   virais do canal saem antes (depois dos `trending`). Não repete tema nem fura o descanso de família.
3. **Audiência nova** (`fetch_audience` / `audience_summary`): YouTube Analytics, últimos 28 dias,
   % de views de não inscritos (metas internas 70/80/90%, não garantia) + fontes de tráfego
   (Shorts, busca, sugeridos…). Seção "Audiência nova" no relatório. Falha → aviso, não quebra.
4. Testes: `test_youtube_seo_skill` (+2 testes) e teste de seleção de temas atualizado.

## Testes executados
- `python -m unittest test_youtube_seo_skill test_publication_monitor` → OK.
- Todos os testes de temas/Shorts/ganchos de `test_instagram_youtube_automation` (rodados da raiz
  do repositório, um a um) → OK.
- Pendente de confirmação em produção: primeira execução do `seo-review.yml` na `main` depois do
  merge (ver se aparece `SEO_AUDIENCE:` ou `SEO_AUDIENCE_SKIPPED` e `SEO_VIRAL:` no log).

## Métricas disponíveis × indisponíveis
- Disponíveis: views/likes/comentários por vídeo (Data API), views por inscrito/não inscrito e
  fonte de tráfego do canal (Analytics, token tem `yt-analytics.readonly`).
- Ainda não coletadas: retenção/tempo médio por vídeo (Analytics `averageViewPercentage`),
  CTR de impressões (não exposto pela API pública), métricas do Instagram/Facebook Insights
  (precisa `instagram_manage_insights` / `read_insights` no token), cliques/vendas no site (depende
  do painel do site com os UTMs).

## Próximas tarefas (em ordem)
1. Confirmar o primeiro `seo-review` pós-merge e o % de não inscritos real.
2. Retenção por vídeo (`averageViewPercentage`, `averageViewDuration` por `video`) no seo-review →
   comparar Shorts de ~10 s por estilo de abertura.
3. Insights do Instagram/Facebook (alcance de não seguidores, compartilhamentos, salvamentos) se o
   token tiver as permissões; senão, informar ao usuário qual permissão falta.
4. Vídeos horizontais estão bem abaixo da mediana: testar tema real "viral" também nos longos.

## Decisões e autorizações
- Publicação automática autorizada (workflows existentes). Não mudar identidade visual, horários
  ou quantidade sem dados/autorização. Regra comercial e "no Instagram nunca falar em comprar
  seguidores" continuam valendo (ver `CLAUDE.md`).
- Viral = sinal para **ordenar** temas novos, nunca para repetir vídeo/roteiro.
