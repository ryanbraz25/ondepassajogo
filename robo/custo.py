"""Página "Quanto custa assistir ao seu time?": /quanto-custa/ e uma por time (/quanto-custa/<time>/).

Usa os jogos reais do site (os últimos JANELA dias do arquivo de jogos passados e a agenda) e os canais de cada
jogo para responder: quantos jogos do time passaram (ou vão passar) de graça e qual o conjunto mais barato de
assinaturas para ver todos os outros. Os preços ficam em robo/config.json -> "precos" (com fonte e data); preço
não confirmado não entra na soma.

Regras:
- grátis = canal de TV aberta ou de YouTube (a mesma regra das páginas de jogo); canal que só passa em alguns
  estados (Globo regional, por exemplo) não conta como grátis para o Brasil todo;
- canal de TV fechada entra pelo streaming que tem esse canal (SporTV no Globoplay, ESPN no Disney+, TNT no HBO Max);
- narração de rádio não é transmissão de imagem; jogo sem canal informado fica de fora da conta.
"""
import itertools
import json
from datetime import datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
JANELA = 60      # dias para trás (o mesmo tempo que as páginas dos jogos ficam no ar)
MIN_JOGOS = 3    # time com menos jogos com canal informado não ganha página própria
CSS = "/custo.css?v=1"

ROTULO = {
    "gratis": ("g", "Grátis"),
    "pago": ("p", "Pago"),
    "regional": ("r", "Grátis só em alguns estados"),
    "sem_preco": ("s", "Preço não confirmado"),
    "sem_tv": ("n", "Sem transmissão no Brasil"),
}


def produtos():
    cfg = json.loads((RAIZ / "robo" / "config.json").read_text(encoding="utf-8"))
    return (cfg.get("precos") or {}).get("produtos") or {}


def brl(v):
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return "R$ " + s


def _jogos(cx, passados):
    """Jogos dos últimos JANELA dias até o fim da agenda, sem repetir (a agenda vale mais: é a versão mais nova)."""
    from paginas import BRT, caminho_jogo
    ini = cx.hoje - timedelta(days=JANELA)
    todos = {}
    for j in passados or []:
        if "A definir" in (j["casa"], j["fora"]):
            continue
        t = datetime.fromisoformat(j["inicio"]).astimezone(BRT)
        if t.date() >= ini:
            todos[caminho_jogo(j)] = {**j, "_t": t, "_pg": caminho_jogo(j)}
    for j in cx.jogos:
        if j["_t"].date() >= ini:
            todos[j["_pg"]] = j
    return sorted(todos.values(), key=lambda j: j["_t"])


def classificar(cx, j, por_canal):
    """(categoria, opções de assinatura) de um jogo. Categoria: gratis, pago, regional, sem_preco, sem_tv ou None
    (sem canal informado: fica de fora da conta)."""
    from paginas import sem_tx
    if j.get("sc"):
        return None, set()
    canais = [c for c in j.get("canais") or [] if not cx.radio(c)]
    if sem_tx(j):
        return "sem_tv", set()
    if not canais:
        return None, set()
    reg = j.get("reg") or {}
    livres = [c for c in canais if cx.canal_info(j, c)[3]]
    if any(not reg.get(c) or len(set(reg[c])) >= 27 for c in livres):
        return "gratis", set()
    pagos = [c for c in canais if not cx.canal_info(j, c)[3]]
    opcoes = {p for c in pagos for p in por_canal.get(c, ())}
    if opcoes:
        return "pago", opcoes
    if livres:
        return "regional", set()
    return ("sem_preco" if pagos else None), set()


def mais_barato(precisa, prods):
    """Conjunto de assinaturas de menor preço que cobre todos os jogos pagos (cada jogo: as opções que servem).
    São poucos serviços, então dá para testar todas as combinações. Empate: menos assinaturas."""
    cands = sorted({p for s in precisa for p in s})
    melhor = (0.0, ())
    if not precisa:
        return melhor
    melhor = None
    for r in range(1, len(cands) + 1):
        for comb in itertools.combinations(cands, r):
            esc = set(comb)
            if all(s & esc for s in precisa):
                custo = round(sum(prods[p]["valor"] for p in comb), 2)
                if melhor is None or (custo, len(comb)) < (melhor[0], len(melhor[1])):
                    melhor = (custo, comb)
    return melhor


def analisar(cx, passados):
    """{time: resumo} para todos os times dos jogos da janela."""
    prods = produtos()
    por_canal = {}
    for k, p in prods.items():
        if p.get("valor") is not None:
            for c in p.get("cobre") or []:
                por_canal.setdefault(c, []).append(k)
    por_time = {}
    for j in _jogos(cx, passados):
        cat, opc = classificar(cx, j, por_canal)
        for t in (j["casa"], j["fora"]):
            por_time.setdefault(t, []).append((j, cat, opc))
    out = {}
    for t, xs in por_time.items():
        conhecidos = [x for x in xs if x[1]]
        conta = {c: sum(1 for x in conhecidos if x[1] == c) for c in ROTULO}
        custo, escolha = mais_barato([x[2] for x in conhecidos if x[1] == "pago"], prods)
        out[t] = {"time": t, "jogos": xs, "n": len(conhecidos), "conta": conta, "custo": custo, "escolha": escolha,
                  "ini": xs[0][0]["_t"], "fim": xs[-1][0]["_t"], "serie_a": any(x[0]["comp"] == "brasileirao-a" for x in xs)}
    return out, prods


# ---------------------------------------------------------------- HTML
def _link_produto(cx, prods, k):
    from paginas import e, rel_canal
    p = prods[k]
    c = p.get("link") or ""
    url = (cx.canais.get(c) or {}).get("url", "")
    nome = e(p["nome"])
    return f'<a href="{e(url)}" target="_blank" rel="{rel_canal(cx, c, url)}">{nome}</a>' if url else nome


def _frase_assinaturas(prods, escolha):
    nomes = [prods[k]["nome"] for k in escolha]
    return ", ".join(nomes[:-1]) + (" e " if len(nomes) > 1 else "") + nomes[-1] if nomes else ""


def _periodo(r):
    from paginas import data_curta
    return f"entre {data_curta(r['ini'])} e {data_curta(r['fim'])}"


def _destaque(cx, r, prods):
    from paginas import e, nl
    nome = nl(r["time"])
    c = r["conta"]
    gr = c["gratis"]
    if r["escolha"]:
        frase = (f'<b class="qc-v">{brl(r["custo"])}</b><span class="qc-m">por mês</span>'
                 f'<p>é o jeito mais barato de ver todos os jogos pagos do {e(nome)} {_periodo(r)}, com '
                 + " + ".join(_link_produto(cx, prods, k) for k in r["escolha"]) + ".</p>")
    else:
        frase = (f'<b class="qc-v">R$ 0</b><span class="qc-m">por mês</span>'
                 f'<p>Todos os jogos do {e(nome)} com canal informado {_periodo(r)} passaram (ou vão passar) de graça.</p>')
    extra = []
    if c["regional"]:
        extra.append(f'{c["regional"]} {"jogo" if c["regional"] == 1 else "jogos"} de graça só em alguns estados')
    if c["sem_preco"]:
        extra.append(f'{c["sem_preco"]} em serviço com preço não confirmado (fora da soma)')
    if c["sem_tv"]:
        extra.append(f'{c["sem_tv"]} sem transmissão no Brasil')
    verbo = "foi ou será" if gr == 1 else "foram ou serão"
    return (f'<div class="qc-dest">{frase}<p class="qc-gr"><b>{gr} de {r["n"]}</b> jogos {verbo} de graça, na TV aberta ou no YouTube.</p>'
            + (f'<p class="qc-ex">{e("; ".join(extra))}.</p>' if extra else "") + "</div>")


def _linha(cx, r, j, cat, opc, prods):
    from paginas import data_curta, e, hora
    t = j["_t"]
    pl = j.get("placar")
    meio = f'<b>{pl["casa"]} x {pl["fora"]}</b>' if pl else '<span class="x">x</span>'
    can = ", ".join(cx.canal_info(j, c)[0] for c in j.get("canais") or [] if not cx.radio(c)) or "canal não informado"
    if cat == "pago":
        usa = [k for k in r["escolha"] if k in opc] or sorted(opc)
        sel = f'<span class="qc-t p">{e(prods[usa[0]]["nome"])}</span>'
    elif cat:
        cls, rot = ROTULO[cat]
        sel = f'<span class="qc-t {cls}">{e(rot)}</span>'
    else:
        sel = '<span class="qc-t i">Canal não informado</span>'
    return (f'<li><a href="{e(j["_pg"])}"><span class="qc-d">{e(data_curta(t))}<small>{hora(t)}</small></span>'
            f'<span class="qc-j"><b>{e(j["casa"])} {meio} {e(j["fora"])}</b><small>{e(cx.comp_nome(j["comp"]))} · {e(can)}</small></span>'
            f'{sel}</a></li>')


def _como(prods, conferido):
    from paginas import e
    linhas = []
    for k, p in prods.items():
        fontes = " ".join(f'<a href="{e(u)}" rel="noopener nofollow" target="_blank">fonte {i + 1}</a>' for i, u in enumerate(p.get("fonte") or []))
        valor = brl(p["valor"]) if p.get("valor") is not None else "preço não confirmado"
        linhas.append(f'<tr><th scope="row">{e(p["nome"])}</th><td>{valor}</td><td>{e(p.get("plano", ""))}</td><td>{fontes}</td></tr>')
    return (f'<h2 id="como">Como a conta é feita</h2>'
            "<p>Entram os jogos do site dos últimos dois meses e os já marcados na agenda, com os canais de cada jogo. "
            "Jogo que passou em TV aberta ou de graça no YouTube conta como grátis. Canal que só passa em alguns estados "
            "(como a Globo regional) não conta como grátis para o Brasil todo. Canal de TV fechada entra pelo streaming "
            "que tem esse canal: SporTV no Globoplay, ESPN no Disney+ e TNT no HBO Max. Assinar a TV a cabo também dá acesso, "
            "mas o preço muda de operadora para operadora. Narração no rádio não conta, e jogo sem canal informado fica de fora.</p>"
            "<p>A soma usa o plano mensal mais barato de cada serviço que libera o canal (o plano anual costuma sair mais em conta). "
            f"Preços de referência conferidos em {e(conferido)}; eles podem mudar, então confira no site de cada serviço antes de assinar.</p>"
            '<div class="qc-tw"><table class="qc-tab"><thead><tr><th scope="col">Serviço</th><th scope="col">Por mês</th>'
            '<th scope="col">Plano</th><th scope="col">De onde vem o preço</th></tr></thead><tbody>'
            + "".join(linhas) + "</tbody></table></div>")


def _conferido(prods):
    from paginas import MESES
    ds = sorted({p.get("conferido", "") for p in prods.values() if p.get("conferido")})
    if not ds:
        return "data não informada"
    a, m, d = ds[-1].split("-")
    return f"{int(d)} de {MESES[int(m) - 1]} de {a}"


def pagina_time(cx, r, prods):
    from paginas import URL, botao_zap, e, escudo, nl, pagina, slug
    t = r["time"]
    nome = nl(t)
    cam = f"/quanto-custa/{slug(t)}/"
    ano = cx.hoje.year
    c = r["conta"]
    if r["escolha"]:
        resumo = f"{brl(r['custo'])} por mês com {_frase_assinaturas(prods, r['escolha'])}"
    else:
        resumo = "R$ 0: todos os jogos com canal informado foram de graça"
    texto_zap = (f"📺 Quanto custa ver todos os jogos do {nome}? {resumo}. "
                 f"{c['gratis']} de {r['n']} jogos foram ou serão de graça.\n\n"
                 f"Veja a conta do seu time: {URL}{cam}?utm_source=compartilhar&utm_medium=social")
    jogos = sorted(r["jogos"], key=lambda x: x[0]["_t"], reverse=True)
    corpo = (f'<link rel="stylesheet" href="{CSS}">'
             f'<h1>{escudo(cx, t, 44)} Quanto custa assistir aos jogos do {e(nome)}?</h1>'
             + _destaque(cx, r, prods)
             + f'<p class="qc-acoes">{botao_zap(texto_zap, "Compartilhar a conta do " + nome, "custo")}'
               f'<span>Compartilhar</span> · <a href="/time/{slug(t)}/">Próximos jogos do {e(nome)}</a> · <a href="/quanto-custa/">Ver outros times</a></p>'
             + f'<h2>Os jogos da conta ({r["n"]} com canal informado)</h2>'
             + '<ul class="qc-ls">' + "".join(_linha(cx, r, j, cat, opc, prods) for j, cat, opc in jogos) + "</ul>"
             + _como(prods, _conferido(prods)))
    titulo = f"Quanto custa assistir ao {nome} em {ano}: assinaturas e jogos grátis"
    desc = (f"Para ver todos os jogos do {nome} {_periodo(r)}: {resumo}. {c['gratis']} de {r['n']} jogos foram de graça. "
            "Conta feita com os canais reais de cada jogo.")
    faq = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": f"Quanto custa assistir aos jogos do {nome}?",
         "acceptedAnswer": {"@type": "Answer", "text": f"{resumo}, considerando os jogos {_periodo(r)}. "
                                                      f"{c['gratis']} de {r['n']} jogos passaram de graça na TV aberta ou no YouTube."}}]}
    return pagina(cx, cam, titulo, desc, corpo, [faq],
                  [("Início", "/"), ("Quanto custa ver seu time", "/quanto-custa/"), (nome, cam)])


def pagina_inicio(cx, res, prods, com_pagina):
    from paginas import e, escudo, nl, pagina, slug
    ano = cx.hoje.year
    # do mais caro ao mais barato; no empate, quem teve menos jogos de graça vem antes
    serie_a = sorted([r for r in res.values() if r["serie_a"] and r["time"] in com_pagina],
                     key=lambda r: (-r["custo"], r["conta"]["gratis"] / max(r["n"], 1), nl(r["time"])))

    def linha(r):
        nome = nl(r["time"])
        ass = " + ".join(e(prods[k]["nome"]) for k in r["escolha"]) or "só canais grátis"
        return (f'<tr><th scope="row"><a href="/quanto-custa/{slug(r["time"])}/">{escudo(cx, r["time"], 22)}{e(nome)}</a></th>'
                f'<td class="qc-n">{brl(r["custo"])}</td><td>{ass}</td><td class="qc-n">{r["conta"]["gratis"]}/{r["n"]}</td></tr>')

    tabela = ""
    if serie_a:
        def caixa(rotulo, v):
            iguais = [r for r in serie_a if r["custo"] == v]
            quem = e(nl(iguais[0]["time"])) if len(iguais) == 1 else f"{len(iguais)} clubes empatados"
            return f'<div><small>{rotulo}</small><b>{quem}</b><span>{brl(v)} por mês</span></div>'
        destaque = ""
        if serie_a[0]["custo"] != serie_a[-1]["custo"]:
            destaque = ('<div class="qc-duo">' + caixa("Mais caro de acompanhar", serie_a[0]["custo"])
                        + caixa("Mais barato de acompanhar", serie_a[-1]["custo"]) + "</div>")
        tabela = (f'<h2>Ranking dos clubes do Brasileirão Série A</h2>{destaque}'
                  '<div class="qc-tw"><table class="qc-tab qc-rk"><thead><tr><th scope="col">Clube</th><th scope="col">Por mês</th>'
                  '<th scope="col">Assinaturas</th><th scope="col">Jogos grátis</th></tr></thead><tbody>'
                  + "".join(linha(r) for r in serie_a) + "</tbody></table></div>"
                  '<p class="qc-ex">Do mais caro ao mais barato. "Jogos grátis" = quantos dos jogos com canal informado passaram '
                  "ou vão passar na TV aberta ou no YouTube.</p>")
    times = sorted(com_pagina, key=lambda t: nl(t).lower())
    lista = "".join(f'<li data-n="{e(nl(t).lower())}"><a href="/quanto-custa/{slug(t)}/">{escudo(cx, t, 22)}{e(nl(t))}</a></li>' for t in times)
    busca = ('<label class="qc-busca"><span>Procure o seu time</span>'
             '<input type="search" id="qc-q" placeholder="Ex.: Flamengo, Corinthians, Real Madrid" autocomplete="off"></label>'
             f'<ul class="qc-times" id="qc-l">{lista}</ul>'
             '<p class="qc-vazio" id="qc-v" hidden>Nenhum time com esse nome nos jogos dos últimos dois meses.</p>'
             "<script>(function(){var q=document.getElementById('qc-q'),l=document.getElementById('qc-l'),v=document.getElementById('qc-v');"
             "if(!q)return;var tira=function(s){return s.normalize('NFD').replace(/[\\u0300-\\u036f]/g,'').toLowerCase()};"
             "q.addEventListener('input',function(){var t=tira(q.value.trim()),n=0;l.querySelectorAll('li').forEach(function(li){"
             "var ok=!t||tira(li.dataset.n).indexOf(t)>=0;li.hidden=!ok;if(ok)n++});v.hidden=n>0})})();</script>")
    corpo = (f'<link rel="stylesheet" href="{CSS}">'
             f"<h1>Quanto custa assistir ao seu time em {ano}?</h1>"
             "<p class=\"qc-lead\">Escolha o time e veja quantos jogos passaram de graça e qual é a combinação mais barata de "
             "assinaturas para ver todos os outros. A conta usa os canais reais de cada jogo dos últimos dois meses e da agenda.</p>"
             + busca + tabela + _como(prods, _conferido(prods)))
    titulo = f"Quanto custa assistir ao seu time em {ano}? Assinaturas, preços e jogos grátis"
    desc = ("Veja quanto custa por mês ver todos os jogos do seu time: a combinação mais barata de streaming e quantos "
            "jogos passam de graça na TV aberta e no YouTube. Ranking dos clubes da Série A.")
    return pagina(cx, "/quanto-custa/", titulo, desc, corpo, None,
                  [("Início", "/"), ("Quanto custa ver seu time", "/quanto-custa/")])


def paginas(cx, passados):
    """{caminho: (html, "")} da página geral e das páginas dos times."""
    from paginas import slug
    res, prods = analisar(cx, passados)
    com_pagina = {t for t, r in res.items() if r["n"] >= MIN_JOGOS}
    out = {"/quanto-custa/": (pagina_inicio(cx, res, prods, com_pagina), "")}
    for t in com_pagina:
        out[f"/quanto-custa/{slug(t)}/"] = (pagina_time(cx, res[t], prods), "")
    return out
