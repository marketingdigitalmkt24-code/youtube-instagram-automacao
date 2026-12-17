"""Animated worked examples. No network access or account actions."""
import re
import unicodedata
from functools import lru_cache
from PIL import Image, ImageDraw
from thumbnails import font, video_theme

face = lru_cache(96)(font)
INK, PALE, WHITE = '#16192f', '#e8ecf6', '#ffffff'


def plain(s):
    return unicodedata.normalize('NFKD', s.lower()).encode('ascii','ignore').decode().replace('-', ' ')


def board(topic, step, n, progress):
    """Three beats per shot: locate, select, reveal."""
    key = plain(str(topic.get('id','')))
    action = plain(step)
    n = min(2, max(n, 0))
    dark, vivid, light = video_theme(topic)
    p = min(1, max(0, progress))
    u = min(1, max(0, (p-.32)*2))
    hit = p >= .35
    im = Image.new('RGBA', (840,640))
    d = ImageDraw.Draw(im)

    def box(x,y,w,h,c,r=28):
        d.rounded_rectangle((x,y,x+w,y+h),r,c)

    def label(x,y,s,size=40,c=INK,w=690):
        while size > 18 and d.textlength(s,font=face(size)) > w:
            size -= 2
        while len(s)>2 and d.textlength(s,font=face(size)) > w:
            s = s[:-2]+'…'
        d.text((x,y),s,font=face(size),fill=c,anchor='mm')

    def row(y,s,selected=False):
        box(54,y,732,108,dark if selected else PALE)
        label(420,y+54,s,42,WHITE if selected else INK)

    def typed(s):
        return s[:int(len(s)*u)] + ('|' if u<1 else '')

    box(0,0,839,639,WHITE,48)
    box(566,34,236,60,INK)
    label(684,64,'EXEMPLO',29,WHITE)
    x,y = 706,480
    if topic.get('referral'):
        title = 'Indique e ganhe'
        for i,s in enumerate(['Gere seu link','Compra válida do indicado','Escolha a recompensa']):
            row(146+i*148,s,i==n and hit)
        y = 200+n*148
    elif 'esconder story' in key:
        title='Stories'
        if n==0:
            row(147,'Privacidade')
            row(292,'Ocultar story e live',hit)
            if hit:
                label(420,510,'Escolher pessoas',47)
            y=343
        else:
            label(420,151,'Ocultar de',43)
            for i,name in enumerate(['Ana','Bia','Caio']):
                b=255+i*122
                color=[vivid,light,PALE][i]
                d.ellipse((68,b-45,158,b+45),color)
                label(113,b,name[0],38)
                label(294,b,name,42)
                d.ellipse((662,b-33,728,b+33),outline=INK,width=5)
                if i==1 and (n==2 or hit):
                    d.ellipse((662,b-33,728,b+33),dark)
                    d.line([(676,b),(691,b+14),(716,b-13)],WHITE,7)
            if n==2:
                box(175,540,490,76,dark)
                label(420,578,'Sem aviso para Bia',34,WHITE)
            x,y=696,377
    elif 'quiz sumiu' in key or 'atualize o instagram' in action or 'reinicie o celular' in action:
        if 'atualize' in action:
            title='Loja de apps'
            box(74,167,155,155,vivid,42)
            label(151,244,'IG',56)
            label(470,230,'Instagram',60)
            row(390,'Atualizar' if not hit else ('Abrir' if u==1 else 'Atualizando…'),hit)
            if hit:
                box(74,546,690,19,PALE,9)
                box(74,546,1+int(u*690),19,dark,9)
            x,y=640,440
        elif 'reinicie' in action:
            title='Reiniciar'
            d.arc((295,145,545,395),-90,-89+int(359*p),dark,26)
            d.line((420,196,420,301),vivid,26)
            row(462,'Reiniciar' if not hit else 'Reiniciando…',hit)
            x,y=705,518
        else:
            title='Figurinhas'
            row(151,'Buscar' if not hit else typed('quiz'),hit)
            for i,s in enumerate(['Enquete','Link','Perguntas']):
                left=53+250*i
                box(left,321,230,132,PALE)
                label(left+115,387,s,36,INK,213)
            if u==1:
                label(420,538,'Veja se o quiz aparece',44)
            x,y=666,207
    elif 'cancelar envio' in key:
        title='Direct'
        box(58,124,482,94,PALE)
        label(299,171,'A reunião é quando?',37)
        if n!=1 or not hit:
            box(242,254,543,104,dark)
            label(513,306,typed('Quinta, às 15h') if n==2 else 'Quarta, às 15h',43,WHITE)
        if n==1 and hit:
            label(420,331,'Mensagem removida',46,dark)
        elif n or hit:
            row(422,'Editar' if n==2 else 'Cancelar envio',hit and n>0)
        x,y=695,304 if n==0 else 475
    elif 'restringir perfil' in key or 'silenciar perfil' in key:
        title='Perfil'
        mute='silenciar' in key
        d.ellipse((59,123,201,265),light)
        label(130,193,'R',64)
        label(416,186,'@rafa',52)
        label(703,172,'•••',54)
        row(292,'Seguindo',mute and n==1 and hit)
        if n==2 or (n==1 and hit):
            row(444,'Silenciar' if mute else 'Restringir',n==2 and hit)
        x,y=[(180,210),(705,349 if mute else 178),(679,498)][n]
    elif 'programar mensagem' in key or 'traduzir direct' in key:
        title='Conversa'
        schedule='programar' in key
        box(58,140,716,133,dark)
        message='Te vejo amanhã!' if schedule else 'See you tomorrow!'
        label(416,207,typed(message) if n==0 and schedule else message,44,WHITE)
        if n>=1:
            row(312,'Agendar envio' if schedule else 'Traduzir',hit)
        if n==2 and hit:
            label(420,516,'Amanhã, 09h' if schedule else 'Até amanhã!',58)
        x,y=704,203 if n==0 else 353
    elif 'editar mensagem' in key:
        title = 'Direct'
        box(46,132,475,100,PALE)
        label(284,182,'Qual é o horário?',40)
        box(230,270,560,112,dark if n or hit else INK)
        label(508,326,'Às '+(typed('15h') if n==2 else '14h'),55,WHITE)
        if n or hit:
            row(450,('Editar' if n<2 else ('Editada' if u==1 else 'Salvar alteração')),n>0 and hit)
        y = 505 if n else 322
    elif 'link na bio' in key or 'link no story' in key:
        story = 'story' in key
        title = 'Stories' if story else 'Perfil'
        if n==0:
            if story:
                for i,s in enumerate(['Localização','Figurinhas','Texto','Música']):
                    a,b=48+i%2*382,155+i//2*192
                    box(a,b,360,170,dark if hit and i==1 else PALE)
                    label(a+180,b+85,s,37,WHITE if hit and i==1 else INK,325)
                x,y=735,238
            else:
                d.ellipse((62,120,200,258),vivid)
                label(131,189,'A',64)
                label(460,188,'Ateliê da Ana',50)
                row(292,'Editar perfil',not hit)
                row(436,'Links',hit)
        else:
            row(134,('Link' if story else 'Adicionar link externo') if n==1 else 'Texto do link')
            row(286,typed('atelie.example' if n==1 else 'Ver catálogo'),True)
            if n==2 and u==1:
                label(420,512,'Ver catálogo',58,dark)
                d.line([(639,510),(703,510)],dark,8)
                d.polygon([(703,490),(729,510),(703,530)],dark)
            y=338
    elif 'historico pesquisa' in key:
        title='Sua atividade'
        row(140,'Pesquisas recentes',n==0 and hit)
        if n==2 and hit:
            label(420,380,'Sem buscas recentes',52)
        else:
            row(290,'@atelie     •     bolsas',n==1 and hit)
            row(442,'Limpar tudo')
        y=195+n*150
    elif re.search('enquete|caixinha|pergunta',action):
        title='Stories'
        box(54,138,732,444,dark)
        label(420,246,'Qual você prefere?',54,WHITE)
        if 'enquete' in action:
            for i,s in enumerate(['Azul','Verde']):
                a=92+i*337
                box(a,360,318,120,light if i and hit else WHITE)
                label(a+159,420,s,48)
        else:
            row(378,typed('Escreva sua pergunta'))
        y=428
    elif re.search('insight|metrica|estatistica|alcance|reten[cç]ao',action+' '+key):
        title='Comparação'
        for i,h in enumerate([158,262,194,340]):
            a=82+i*180
            b=int(h*(.18+.82*min(1,p*2.2/(1+i*.18))))
            box(a,505-b,124,b,dark if i!=n else vivid,13)
            label(a+62,556,'Post '+str(i+1),30)
        x,y=155+n*180,440
    elif re.search('agendar|programar|calendario',action+' '+key) and (n==2 or 'hora' in action):
        title='Programação'
        for i,s in enumerate(['SEG','TER','QUA','QUI','SEX']):
            a=52+i*150
            box(a,150,132,138,dark if i==2 else PALE)
            label(a+66,220,s,34,WHITE if i==2 else INK)
        label(420,410,'%02d:00'%(12+int(u*7)),106)
        box(100,538,640,12,PALE)
        x,y=100+int(u*480),544
        d.ellipse((x-24,y-24,x+24,y+24),vivid)
    elif re.search('configur|status da conta|revisao|conteste|privacidade|notificac|autenticacao|ative |desative ',action):
        title='Ajustes'
        row(138,'Status da conta' if 'status' in action else 'Configurações e atividade')
        row(304,step,hit)
        if re.search(r'\b(desative|ative)\b',action):
            box(320,468,200,94,PALE,47)
            x,y=367+int(106*(1-u if 'desative' in action else u)),515
            d.ellipse((x-39,y-39,x+39,y+39),dark)
        else:
            y=360
    elif 'bio que converte' in key or 'bio organizada' in key:
        title='Editar bio'
        label(420,160,'@ateliedaana',46)
        for i,s in enumerate(['Bolsas feitas à mão','Escolha a cor e o tamanho','Veja os modelos no link']):
            if i<=n:
                row(224+i*128,typed(s) if i==n else s,i==n)
        x,y=738,280+n*128
    elif 'agendar post' in key and n==0:
        title='Nova publicação'
        box(56,130,728,300,light)
        a=300-int(70*u)
        d.arc((338,a-90,502,a+105),180,360,dark,18)
        box(272,a,296,120,dark,19)
        row(472,typed('Chegaram as bolsas!'))
        x,y=705,504
    elif 'assunto na tela' in action:
        title='Texto no vídeo'
        box(54,146,732,412,dark)
        d.ellipse((300,176,540,416),vivid)
        box(86,382,668,134,WHITE)
        label(420,449,typed('Como editar Reels'),53)
        x,y=718,466
    elif 'boa luz' in action:
        title='Iluminação'
        box(55,140,730,440,tuple(int(55+u*k) for k in (194,162,126)))
        d.ellipse((323,196,517,390),tuple(int(48+u*k) for k in (183,122,88)))
        d.ellipse((364,282,384,302),INK)
        d.ellipse((456,282,476,302),INK)
        d.arc((390,296,450,352),15,165,INK,6)
        box(248,409,344,150,dark,72)
        d.ellipse((94,169,204,279),'#ffe155')
        x,y=175,253
    elif re.search('wi fi|rede|conexao',action):
        title='Conexão'
        for i in range(4):
            a=182+i*122
            box(a,464-i*75,92,80+i*75,dark if 4*p>i else PALE,16)
        x,y=632,344
    elif re.search('rascunho|rolo da camera|tres pontinhos|restaurar|excluidos recentemente|sua atividade|ferramentas|conta profissional|criador ou empresa',action):
        title='Menu'
        choice=re.sub(r'^(?:toque em |entre em |abra |ou salve no |mude para |escolha )','',step,flags=re.I)
        row(132,'•••')
        row(286,choice[0].upper()+choice[1:],hit)
        if hit:
            box(373,452,96,96,dark,48)
            d.line([(393,498),(413,518),(448,479)],WHITE,10)
        y=335
    elif re.search('corte|pausa|audio|musica|legenda|segundo|video|grave|reel',action):
        title='Edição de vídeo'
        cut=bool(re.search('corte|pausa|inicio|come[cç]o',action))
        box(48,123,744,258,dark)
        a=200+int(404*p)
        d.ellipse((a-55,145,a+55,255),light)
        label(420,317,'Antes' if not hit else 'Resultado',48,WHITE)
        left=68+(int(154*u) if cut else 0)
        box(68,412,704,148,PALE)
        for j in range(34):
            a=82+j*20
            h=9+(j*37)%54
            if a>=left:
                box(a,486-h,12,2*h,vivid,5)
        x,y=left if cut else 78+int(676*p),538
        d.line((x,393,x,578),INK,9)
    elif re.search('fixar|fixe |arquiv|grade|feed|postagem|carrossel',action+' '+key):
        title='Publicações'
        for i in range(6):
            a,b=52+i%3*248,135+i//3*225
            selected=i==n+3
            if selected and hit and 'arquiv' in action:
                continue
            box(a,b,232,206,dark if selected and hit else PALE)
            label(a+116,b+103,'Fixado' if selected and hit and 'fix' in action else str(i+1),46,
                  WHITE if selected and hit else INK)
        x,y=214+n*248,482
    elif 'direct vendas' in key or 'automacao direct' in key:
        title='Conversa'
        for i,s in enumerate(['Quanto custa?', 'Qual tamanho procura?', 'Veja o catálogo aqui']):
            a=48 if not i else 230
            box(a,150+i*142,550,108,PALE if not i else dark)
            label(a+275,204+i*142,typed(s) if i==n else s,42,INK if not i else WHITE,510)
        y=206+n*142
    else:
        title=['Em foco','Próxima ação','Para finalizar'][n]
        # Keep unknown instructions literal rather than inventing app controls.
        from shorts_native import script_for
        _,plan=script_for(topic)
        if len(plan)==3 and max(map(len,plan))<=48:
            # Build the sequence progressively, without showing future answers.
            for j,item in enumerate(plan[:n+1]):
                row(136+148*j,item,n==j and hit)
            x,y=739,186+n*148
            words=[]
        else:
            words=step.split()
        from textwrap import wrap
        lines=wrap(' '.join(words),26)[:5]
        for i,line in enumerate(lines):
            b=333+(i-(len(lines)-1)/2)*74
            if i==min(len(lines)-1,int(p*len(lines))):
                box(52,b-34,736,68,light)
            label(420,b,line,52)
        if words:
            x,y=100+int(630*p),563
            box(78,556,x-78,15,dark)
    label(286,66,title,46,INK,480)
    x+=int(85*max(0,1-p/.35)**2)
    y+=int(88*max(0,1-p/.35)**2)
    if .35<=p<.65:
        r=int(22+150*(p-.35))
        d.ellipse((x-r,y-r,x+r,y+r),outline=vivid,width=8)
    pts=[(x,y),(x+9,y+64),(x+24,y+48),(x+42,y+76),(x+58,y+65),(x+40,y+39),(x+64,y+36),(x,y)]
    d.polygon(pts,INK)
    d.line(pts,WHITE,5)
    return im
