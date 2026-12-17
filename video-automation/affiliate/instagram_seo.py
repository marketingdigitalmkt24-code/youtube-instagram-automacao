"""SEO das legendas do Instagram (Reels e carrosséis de fotos).

A busca do Instagram (e o Google, que indexa posts públicos de contas profissionais)
lê a legenda, o texto na tela e o texto alternativo. Por isso:

* 1ª linha = a frase de busca real do tema (palavra-chave), sem hashtag;
* depois o problema em pergunta, o passo a passo e "também pesquisado" (variações reais);
* chamada: "Quer aumentar seus seguidores ou curtidas? Conheça nossos serviços no link da bio";
* nunca fala em comprar/vender seguidores (pedido do usuário em 13/12/2026);
* 5 hashtags no máximo (recomendação atual do Instagram): a do recurso + 4 do nicho.
"""
from __future__ import annotations

import os
import re

CTA_QUESTION = "🚀 Quer aumentar seus seguidores ou curtidas?"
# @ do perfil: na legenda vira link clicável para o perfil (onde fica o link da bio).
HANDLE = os.getenv("INSTAGRAM_HANDLE", "agenciamkt_oficial").strip().lstrip("@")
CTA_LINK = f"👉 Conheça nossos serviços no link da bio: @{HANDLE}" if HANDLE else "👉 Conheça nossos serviços no link da bio"
SAVE_LINE = "💾 Salva pra não esquecer e manda pra quem precisa!"
DISCLAIMER = ("⚠️ Os serviços não garantem engajamento, vendas ou crescimento orgânico. "
              "Os resultados também dependem do conteúdo, público e estratégia do perfil.")
NICHE_TAGS = ["#dicasdeinstagram", "#instagram", "#marketingdigital", "#crescernoinstagram"]
FEATURE_TAGS = (
    ("muse", "#museinstagram"), ("reels", "#reelsinstagram"), ("stories", "#storiesinstagram"),
    ("story", "#storiesinstagram"), ("direct", "#directinstagram"), ("live", "#liveinstagram"),
    ("bio", "#bioinstagram"), ("hack", "#contahackeada"), ("invadid", "#contahackeada"),
    ("threads", "#threads"), ("loja", "#lojanoinstagram"), ("algoritmo", "#algoritmoinstagram"),
    ("engajamento", "#engajamentoinstagram"), ("curtida", "#curtidasinstagram"),
    ("visualiza", "#visualizacoesinstagram"), ("seguidor", "#seguidoresinstagram"),
)
SELLING = re.compile(r"\b(compr|vend)\w*\s+(de\s+)?(seguidores|curtidas|visualiza)", re.I)


def no_selling(text: str) -> str:
    """Garante que a legenda não fala em comprar/vender seguidores, curtidas ou views."""
    if SELLING.search(text):
        raise ValueError("Legenda do Instagram fala em comprar/vender seguidores.")
    return text


def hashtags(text: str) -> list[str]:
    low = text.lower()
    features = list(dict.fromkeys(tag for needle, tag in FEATURE_TAGS if needle in low))
    return list(dict.fromkeys([*(features[:2] or ["#instagramdicas"]), *NICHE_TAGS]))[:5]


def keyword_line(keyword: str) -> str:
    keyword = " ".join(str(keyword).split()).strip(" ?.!")
    return keyword[:1].upper() + keyword[1:]


def seo_caption(keyword: str, hook: str, steps: list[str], related: list[str] | None = None,
                problem: str = "", lead: str = "📌 Passo a passo:") -> str:
    """Legenda pensada para a busca do Instagram/Google (≤2.200 caracteres)."""
    title = keyword_line(keyword)
    if title and "instagram" not in title.casefold() and len(title) < 85:
        title += " | Instagram"
    lines = [f"{title} ✅", ""]
    hook = " ".join(str(hook).split())
    if hook and hook.lower().strip("?") not in title.lower():
        lines.append(hook)
    if problem:
        lines.append(" ".join(problem.split()))
    if lines[-1]:
        lines.append("")
    numbers = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣"]
    if steps:
        lines.append(lead)
        lines += [f"{numbers[i]} {step.strip().rstrip('.')}" for i, step in enumerate(steps[:5])]
        lines.append("")
    subject = title.casefold()
    if re.search(r"\b(reels?|vídeos?|visualizações)\b", subject):
        question = "Quer comparar os pacotes de visualizações para Reels?"
    elif re.search(r"\b(curtidas?|engajamento)\b", subject):
        question = "Quer ver as opções de curtidas para seus posts?"
    else:
        question = CTA_QUESTION
    lines += [question, CTA_LINK, "Confira os preços e escolha a quantidade para o seu perfil.", "", SAVE_LINE, ""]
    seen = {title.lower(), keyword_line(keyword).lower()}
    extra = []
    for item in related or []:
        item = " ".join(str(item).split()).strip(" •-")
        if item and item.lower() not in seen and not SELLING.search(item):
            seen.add(item.lower())
            extra.append(item)
    if extra:
        lines += ["🔎 Também pesquisado: " + " • ".join(extra[:4]), ""]
    lines += [DISCLAIMER, "", " ".join(hashtags(f"{keyword} {' '.join(steps)}"))]
    return no_selling("\n".join(lines))[:2200]


def related_from_description(description: str) -> list[str]:
    """Linhas "• ..." da seção TAMBÉM PESQUISADO da descrição do YouTube."""
    match = re.search(r"TAMBÉM PESQUISADO\n((?:•[^\n]*\n?)+)", description or "")
    if not match:
        return []
    return [line.lstrip("• ").strip() for line in match.group(1).splitlines() if line.strip()]


def caption_experiment(text, day, slot):
    """Alterna pares de horários para incluir testes e Reels normais nos dois grupos."""
    import re
    from datetime import date
    without = (date.fromisoformat(str(day)).toordinal() + (int(slot) - 1) // 2) % 2 == 0
    if without:
        text = re.sub(r"(?<!\S)#[\w]+", "", text).strip()
    print("IG_CAPTION_GROUP:", "com_hashtags" if re.search(r"(?<!\S)#\w+", text) else "sem_hashtags")
    return text
