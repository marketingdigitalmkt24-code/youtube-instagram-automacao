"""Explicação diária da página /indique. A data local determina todas as versões."""
from datetime import date

URL = "https://www.agenciamkt.top/indique"
TOPICS = [
    ("Como funciona o Indique e Ganhe", "Como indicar alguém?", "Gere seu link no painel", "Comece na página Indique e Ganhe. Gere o seu link pessoal e envie a quem pediu a indicação."),
    ("Quando a indicação é confirmada", "Basta enviar o link?", "Aguarde a aprovação", "Só enviar o link não libera nada. É a aprovação do pagamento da compra indicada que conta."),
    ("Como escolher sua recompensa", "Qual opção escolher?", "Compare antes de resgatar", "Se você publica com frequência, veja a opção de visualizações. Se preferir seguidores, escolha o outro pacote."),
    ("Visualizações nos posts novos", "Vale para posts antigos?", "Só posts novos", "As visualizações valem para cada publicação nova nos trinta dias a partir do resgate. Não entram posts antigos."),
    ("Como resgatar pelo painel", "A recompensa apareceu?", "Confira o arroba", "Abra o painel, escolha uma opção e confira o arroba do perfil público que vai receber o pacote."),
    ("Quem pode receber a recompensa", "Perfil privado funciona?", "O perfil deve ser público", "Antes de confirmar, verifique se o perfil de destino está público. Se estiver fechado, resolva isso primeiro."),
    ("Recompensa ou saldo de revenda", "A indicação paga em dinheiro?", "Recompensa não vira saldo", "A indicação dá direito a um pacote. A revenda com saldo é outra modalidade e exige adicionar saldo separadamente."),
    ("Como evitar erros na indicação", "Minha compra conta?", "Indique outra pessoa", "Compras para o seu próprio perfil ou e-mail não contam. Compartilhe o link com outra pessoa interessada."),
    ("Quantos resgates por compra", "Posso escolher os dois?", "Uma opção por compra", "Cada compra válida libera uma escolha. Você não recebe as duas opções pela mesma compra."),
    ("Como acessar o painel de indicação", "Mudou de celular?", "Entre com e-mail e senha", "Você pode acessar seu painel em outro aparelho com o mesmo e-mail e senha. Nunca compartilhe sua senha."),
    ("Qual pacote vale para a indicação", "Qualquer pacote conta?", "Confira o pacote indicado", "O programa tem uma compra específica. Confira o pacote na página antes de compartilhar seu link."),
    ("Quando começam os 30 dias", "Quando começa o prazo?", "Conte a partir do resgate", "Na opção de visualizações, o prazo começa no resgate. Planeje as publicações antes de fazer a escolha."),
    ("Como compartilhar o link de indicação", "Que link devo enviar?", "Use seu link pessoal", "A página do programa explica as regras. Para a compra contar, envie o link que você gerou no painel."),
    ("Como planejar os próximos Reels", "Vai postar uma série?", "Planeje os próximos posts", "Se escolher visualizações, organize seu calendário. A opção cobre os novos posts durante trinta dias, sem garantia de vendas."),
]
LEADS = ("", "Uma dúvida comum. ", "Antes de indicar, pense nisso. ", "Confira este detalhe. ", "Vamos a um exemplo. ")
CASES = ("uma amiga", "um colega", "uma cliente", "um criador de conteúdo", "uma lojista", "um conhecido", "uma parceira")
CONDITION = "A pessoa indicada precisa comprar o pacote de 1.000 seguidores pelo seu link e ter o pagamento aprovado."
REWARD = "Escolha 100 seguidores brasileiros ou 1.000 visualizações em cada post novo por 30 dias."
RULES = "Uma recompensa por compra válida. Perfil de destino público. Compras para seu próprio perfil ou e-mail não contam. Sem garantia de vendas ou engajamento."

def daily(day):
    offset = (date.fromisoformat(day) - date(2026, 12, 16)).days
    cycle, index = divmod(offset, len(TOPICS))
    title, hook, label, advice = TOPICS[index]
    who = CASES[(cycle + index) % len(CASES)]
    lead = LEADS[cycle % len(LEADS)]
    if cycle % 3 == 1:
        title = hook.rstrip("?") + "? Guia de indicação"
        hook = label + ". Como funciona?"
    elif cycle % 3 == 2:
        title = "Indicação no Instagram: " + label
        hook = "Você sabia? " + hook
    return dict(id="indique-" + day, keyword="Indique e Ganhe Agência MKT",
                search_keyword=title, subject=title, problem=hook, tip=advice,
                thumbnail_hook=hook, visual_index=offset, referral=True,
                lead=lead, who=who, label=label, hook_style="indique")

def segments(topic, platform):
    close = {"youtube": "Acesse agência eme cá tê ponto top, barra indique. Veja as regras e gere seu link.",
             "instagram": "Entre em agência eme cá tê ponto top, barra indique, para ver as regras e gerar seu link.",
             "facebook": "Toque no link da descrição, confira as regras e gere seu link."}[platform]
    return [
        dict(kind="hook", badge="INDIQUE E GANHE", say=topic["lead"] + topic["problem"], show=topic["problem"]),
        dict(kind="step", n=1, say=topic["tip"], show=topic["label"]),
        dict(kind="step", n=2, say=f"Imagine que {topic['who']} compra o pacote de mil seguidores pelo seu link. O pagamento precisa ser aprovado.", show="Pelo seu link: mil seguidores e pagamento aprovado"),
        dict(kind="step", n=3, say="No painel, escolha cem seguidores brasileiros ou mil visualizações em cada post novo por trinta dias. O perfil deve ser público.", show="100 seguidores brasileiros OU 1.000 visualizações por post novo por 30 dias"),
        dict(kind="cta", say=close, show="GERE SEU LINK"),
    ]

def caption(topic):
    return "\n\n".join([topic["subject"] + " | Agência MKT", topic["tip"], CONDITION, REWARD, RULES])

def package(day):
    topic = daily(day)
    title = topic["subject"] + " | Indique e Ganhe • Agência MKT"
    if topic["subject"].endswith("Indique e Ganhe"):
        title = topic["subject"] + " | Agência MKT"
    if len(title) > 98:
        title = topic["subject"] + " | Agência MKT"
    description = f"Participe: {URL}?ig=Youtube\n\n" + caption(topic) + "\n\nConfira as condições no site. Inscreva-se para acompanhar as próximas dicas."
    tags = [topic["subject"].lower(), "indique e ganhe", "agência mkt", "programa de indicação", "recompensas instagram", "visualizações reels", "seguidores instagram"]
    return topic, title, description, tags
