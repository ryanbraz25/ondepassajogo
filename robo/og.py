"""Imagens de compartilhamento (Open Graph, 1200x630).

Quando alguém manda o link de um jogo no WhatsApp, Instagram ou X, o card mostra esta imagem:
campeonato, os dois times, data e horário de Brasília e onde passa (ou o placar e onde passou).

As imagens são refeitas a cada rodada do robô em site/og/ e NÃO vão para o git (estão no .gitignore):
o workflow publica a pasta site inteira, então elas vão para o ar junto com as páginas.
Sem o Pillow instalado (ex.: rodando local sem a biblioteca), nada é gerado e as páginas usam a imagem padrão.
"""
import shutil
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # o site continua sendo gerado, só sem as imagens por jogo
    Image = None

RAIZ = Path(__file__).resolve().parent.parent
PASTA = RAIZ / "site" / "og"
FONTES = Path(__file__).resolve().parent / "fontes"
L, A = 1200, 630
VERDE, VERDE2, AMARELO, BRANCO = (11, 122, 59), (13, 132, 64), (255, 212, 0), (255, 255, 255)
SEMANA = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
_fontes = {}


def fonte(nome, tam):
    k = (nome, tam)
    if k not in _fontes:
        _fontes[k] = ImageFont.truetype(str(FONTES / nome), tam)
    return _fontes[k]


def caber(d, texto, nome, tam, largura, minimo=30):
    """Maior fonte (até tam) em que o texto cabe na largura; abaixo do mínimo, corta com reticências."""
    while tam > minimo and d.textlength(texto, font=fonte(nome, tam)) > largura:
        tam -= 2
    f = fonte(nome, tam)
    if d.textlength(texto, font=f) > largura:
        while texto and d.textlength(texto + "…", font=f) > largura:
            texto = texto[:-1]
        texto = texto.rstrip() + "…"
    return texto, f


def hex_rgb(h, padrao=AMARELO):
    try:
        h = h.lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except (ValueError, AttributeError, IndexError):
        return padrao


def fundo():
    """Gramado listrado com as linhas do campo bem suaves, como o topo do site."""
    im = Image.new("RGB", (L, A), VERDE)
    d = ImageDraw.Draw(im)
    for x in range(0, L, 160):
        d.rectangle([x + 80, 0, x + 159, A], fill=VERDE2)
    linhas = Image.new("RGBA", (L, A), (0, 0, 0, 0))
    dl = ImageDraw.Draw(linhas)
    cor = (255, 255, 255, 34)
    dl.rectangle([24, 24, L - 25, A - 25], outline=cor, width=3)
    dl.line([L // 2, 24, L // 2, A - 25], fill=cor, width=3)
    dl.ellipse([L // 2 - 110, A // 2 - 110, L // 2 + 110, A // 2 + 110], outline=cor, width=3)
    im.paste(linhas, (0, 0), linhas)
    return im


def logo(d, x, y, tam=46):
    f = fonte("BarlowCondensed-ExtraBoldItalic.ttf", tam)
    d.text((x, y), "ONDE PASSA ", font=f, fill=BRANCO)
    d.text((x + d.textlength("ONDE PASSA ", font=f), y), "JOGO", font=f, fill=AMARELO)


def faixa_baixo(im, y):
    """Faixa escura no pé da imagem, onde vai o "onde passa"."""
    sombra = Image.new("RGBA", (L, A - y), (4, 30, 15, 205))
    im.paste(sombra, (0, y), sombra)


def imagem_jogo(cx, j, destino):
    t = j["_t"]
    comp = cx.comps.get(j["comp"]) or {}
    placar = j.get("placar")
    im = fundo()
    d = ImageDraw.Draw(im)
    logo(d, 64, 46)

    # campeonato: pílula branca com a cor da competição, no canto direito
    nome_c, fc = caber(d, comp.get("curto") or comp.get("nome") or j["comp"], "Barlow-Bold.ttf", 30, 420)
    lc = d.textlength(nome_c, font=fc)
    x1 = L - 64 - lc - 64
    d.rounded_rectangle([x1, 44, L - 64, 100], radius=28, fill=BRANCO)
    d.ellipse([x1 + 22, 63, x1 + 40, 81], fill=hex_rgb(comp.get("cor")))
    d.text((x1 + 52, 72), nome_c, font=fc, fill=(13, 26, 18), anchor="lm")

    # times em duas linhas; à direita, o horário (jogo por vir) ou o placar (encerrado)
    larg_nome = 760 if not placar else 900
    for i, time in enumerate((j["casa"], j["fora"])):
        y = 200 + i * 120
        txt, f = caber(d, time, "BarlowCondensed-ExtraBold.ttf", 104, larg_nome, minimo=56)
        d.text((64, y), txt, font=f, fill=BRANCO, anchor="lm")
        if placar:
            gol = str(placar["casa"] if i == 0 else placar["fora"])
            d.text((L - 64, y), gol, font=fonte("BarlowCondensed-ExtraBold.ttf", 112), fill=AMARELO, anchor="rm")
    if not placar:
        d.text((L - 64, 214), f"{t.hour}h{t.minute:02d}" if t.minute else f"{t.hour}h",
               font=fonte("BarlowCondensed-ExtraBold.ttf", 120), fill=AMARELO, anchor="rm")
        d.text((L - 66, 300), f"{SEMANA[t.weekday()]}, {t:%d/%m}", font=fonte("Barlow-SemiBold.ttf", 40),
               fill=BRANCO, anchor="rm")
    else:
        d.text((L - 66, 386), f"Encerrado · {SEMANA[t.weekday()]}, {t:%d/%m}", font=fonte("Barlow-SemiBold.ttf", 28),
               fill=(220, 238, 226), anchor="rm")

    # pé: onde passa / onde passou
    faixa_baixo(im, 438)
    d = ImageDraw.Draw(im)
    canais = [cx.canal_info(j, c, com_regiao=False)[0] for c in sorted(j.get("canais", []), key=cx.radio)]
    rotulo = "ONDE PASSOU" if placar else "ONDE PASSA"
    if canais:
        texto = ", ".join(canais)
    elif j.get("status") == "sem_transmissao":
        texto = "Sem transmissão no Brasil"
    else:
        texto = "Transmissão a confirmar"
    d.text((64, 474), rotulo, font=fonte("Barlow-Bold.ttf", 26), fill=AMARELO)
    # muitos canais: mostra os que cabem e "+N"
    f_can = "BarlowCondensed-ExtraBold.ttf"
    larg = L - 128
    if canais and d.textlength(texto, font=fonte(f_can, 60)) > larg:
        for n in range(len(canais) - 1, 0, -1):
            cand = ", ".join(canais[:n]) + f" +{len(canais) - n}"
            if d.textlength(cand, font=fonte(f_can, 52)) <= larg:
                texto = cand
                break
    txt, f = caber(d, texto, f_can, 60, larg, minimo=44)
    d.text((64, 512), txt, font=f, fill=BRANCO)
    d.text((L - 64, A - 30), "ondepassajogo.com.br", font=fonte("Barlow-SemiBold.ttf", 24),
           fill=(190, 222, 202), anchor="rs")
    im.save(destino, "PNG")


def imagem_padrao(destino):
    """Imagem do site (página inicial e demais páginas)."""
    im = fundo()
    d = ImageDraw.Draw(im)
    f = fonte("BarlowCondensed-ExtraBoldItalic.ttf", 150)
    w1 = d.textlength("ONDE PASSA ", font=f)
    w2 = d.textlength("JOGO", font=f)
    x = (L - w1 - w2) / 2
    d.text((x, 250), "ONDE PASSA ", font=f, fill=BRANCO, anchor="ls")
    d.text((x + w1, 250), "JOGO", font=f, fill=AMARELO, anchor="ls")
    faixa_baixo(im, 330)
    d = ImageDraw.Draw(im)
    d.text((L / 2, 420), "Jogos de hoje, horário e onde passa", font=fonte("BarlowCondensed-ExtraBold.ttf", 64),
           fill=BRANCO, anchor="mm")
    d.text((L / 2, 500), "TV aberta, fechada, streaming e YouTube · horário de Brasília",
           font=fonte("Barlow-SemiBold.ttf", 32), fill=(220, 238, 226), anchor="mm")
    d.text((L / 2, A - 48), "ondepassajogo.com.br", font=fonte("Barlow-Bold.ttf", 30), fill=AMARELO, anchor="mm")
    im.save(destino, "PNG", optimize=True)


def gerar(cx, jogos, slug_de):
    """Refaz site/og/ com uma imagem por jogo; devolve o conjunto de slugs que têm imagem."""
    if Image is None:
        print("[og] Pillow não instalado: sem imagens por jogo")
        return set()
    if PASTA.exists():
        shutil.rmtree(PASTA)
    PASTA.mkdir(parents=True)
    feitos = set()
    for j in jogos:
        s = slug_de(j)
        try:
            imagem_jogo(cx, j, PASTA / f"{s}.png")
            feitos.add(s)
        except Exception as ex:  # uma imagem com problema não derruba o site
            print(f"[og] {s}: {ex}")
    print(f"[og] {len(feitos)} imagens de compartilhamento")
    return feitos
