#!/usr/bin/env python3
"""
Robô de atualização da Agenda do Futebol.

Roda sozinho (GitHub Actions, a cada 3 horas) e:
  1. busca jogos, horários e placares dos próximos dias na ESPN (sem chave);
  2. junta os canais que a pesquisa noturna do Claude grava em dados/canais.json;
  3. se houver chave da API do YouTube, procura as transmissões agendadas nos canais
     oficiais (CazéTV, ge tv, Canal GOAT...) e põe o link direto da live no jogo;
  4. aplica dados/verificados.json (correções feitas à mão), que sempre têm prioridade;
  5. acha o escudo de cada time (TheSportsDB) e a bandeira de cada seleção;
  6. grava dados/jogos.json e gera site/index.html.

Só usa a biblioteca padrão do Python. Variáveis de ambiente (todas opcionais):
  THESPORTSDB_KEY   chave da TheSportsDB (padrão: chave gratuita "123")
  YOUTUBE_API_KEY   chave da YouTube Data API v3
  AMAZON_TAG        sua tag de Associado Amazon (vai no link do Prime Video; também pode ficar em config.json → afiliados.amazon)

Uso:  python robo/atualizar.py            (normal: a cada 6 horas busca 15 dias; nas outras, ontem a amanhã)
      python robo/atualizar.py --completo (força a busca dos 15 dias)
      python robo/atualizar.py --offline  (não acessa a internet; só monta o site)
"""
import json, os, re, sys, unicodedata, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
EXTRAS = {}  # tabelas, histórico e escalações (não vão para a página inicial; só para as páginas e as abas)
BRT = timezone(timedelta(hours=-3))  # Brasília não tem horário de verão desde 2019
OFFLINE = "--offline" in sys.argv


def log(*a):
    print("[robô]", *a, flush=True)


def ler(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def norm(s):
    s = unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(fc|ec|sc|cf|afc|club|clube|de|futebol)\b", " ", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def get_json(url, headers=None, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "agenda-futebol/1.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def chave(j):
    return j["inicio"][:10] + "|" + norm(j["casa"]) + "|" + norm(j["fora"])


# ---------------------------------------------------------------- TheSportsDB
def thesportsdb(cfg, dias):
    key = os.environ.get("THESPORTSDB_KEY", "123")
    ligas = {v["thesportsdb"]: k for k, v in cfg["competicoes"].items() if v.get("thesportsdb")}
    jogos = []
    for d in dias:
        url = f"https://www.thesportsdb.com/api/v1/json/{key}/eventsday.php?d={d}&s=Soccer"
        try:
            dados = get_json(url).get("events") or []
        except Exception as e:
            log("TheSportsDB falhou em", d, e)
            continue
        for ev in dados:
            comp = ligas.get(ev.get("strLeague"))
            if not comp or not ev.get("strTime"):
                continue
            utc = datetime.fromisoformat(f'{ev["dateEvent"]}T{ev["strTime"][:8]}+00:00')
            jogos.append({
                "inicio": utc.astimezone(BRT).isoformat(),
                "comp": comp,
                "casa": ev.get("strHomeTeam", ""),
                "fora": ev.get("strAwayTeam", ""),
                "local": ev.get("strVenue") or "",
                "rodada": f'{ev["intRound"]}ª rodada' if ev.get("intRound") else "",
                "canais": [],
                "status": "a_confirmar",
                "_id": ev.get("idEvent"),
            })
    log(f"TheSportsDB: {len(jogos)} jogos das ligas escolhidas")
    return jogos


def thesportsdb_tv(cfg, dias, jogos):
    """Canais de TV do Brasil. Só funciona com chave premium (API v2)."""
    key = os.environ.get("THESPORTSDB_KEY")
    if not key or key == "123":
        return
    apel = cfg["apelidos_canais"]
    por_id = {j.get("_id"): j for j in jogos if j.get("_id")}
    n = 0
    for d in dias:
        try:
            tv = get_json(f"https://www.thesportsdb.com/api/v2/json/filter/tv/day/{d}",
                          headers={"X-API-KEY": key}).get("filter") or []
        except Exception as e:
            log("TV TheSportsDB falhou em", d, e)
            continue
        for t in tv:
            if (t.get("strCountry") or "").lower() not in ("brazil", "brasil"):
                continue
            j = por_id.get(t.get("idEvent"))
            canal = apel.get((t.get("strChannel") or "").strip().lower())
            if j and canal and canal not in j["canais"]:
                j["canais"].append(canal)
                n += 1
    log(f"TheSportsDB TV: {n} canais brasileiros encontrados")


# ---------------------------------------------------------------- ESPN (jogos, horários e placares)
ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer/{}/scoreboard?dates={}"
CACHE = RAIZ / "dados" / "agenda_api.json"


def acentua(cfg, txt):
    """A ESPN manda estádios e cidades sem acento ("Estadio do Maracana, Rio de Janeiro"). Corrige as palavras conhecidas."""
    trocas = cfg.get("acentos", {})
    return re.sub(r"[A-Za-zÀ-ÿ]+", lambda m: trocas.get(m.group(0), m.group(0)), txt)


def nome(cfg, t, comp=None):
    """Nome do time como o site usa (português, igual ao das tarefas de canais).

    nomes_por_liga separa times homônimos de países diferentes (ex.: Santos do México = Santos Laguna)."""
    if comp:
        t = cfg.get("nomes_por_liga", {}).get(comp, {}).get(t, t)
    return cfg.get("nomes", {}).get(t, t)


LOGO_LIGA = {}


def extras_lances(cp, times):
    import extras
    return extras.lances(cp, times)


def espn(cfg, completo):
    """Busca os jogos de cada campeonato na ESPN, um dia por vez.

    completo=True busca de ontem até dias_a_frente; senão só ontem, hoje e amanhã
    (o resto vem do cache dados/agenda_api.json, gravado na última busca completa)."""
    import time
    hoje = datetime.now(BRT).date()
    n_dias = cfg["site"]["dias_a_frente"] + 1 if completo else 3
    datas = [(hoje + timedelta(days=i - 1)).strftime("%Y%m%d") for i in range(n_dias)]
    cache = ler(CACHE) if CACHE.exists() else {}
    destaque = set(cfg.get("selecoes_destaque", []))
    ok = falhas = 0
    pares = []
    for comp, c in cfg["competicoes"].items():
        ligas = c.get("espn") or []
        for liga in ([ligas] if isinstance(ligas, str) else ligas):
            pares.append((comp, c, liga))
    for comp, c, liga in pares:
        for d in datas:
            try:
                r = get_json(ESPN.format(liga, d))
                evs = r.get("events") or []
                for lg in r.get("leagues") or []:
                    for lo in lg.get("logos") or []:
                        if lo.get("href") and "dark" not in (lo.get("rel") or []):
                            LOGO_LIGA.setdefault(comp, lo["href"])
                            break
            except Exception as e:
                falhas += 1
                log("ESPN falhou:", liga, d, e)
                continue
            ok += 1
            for k in [k for k, v in cache.items() if v.get("_liga") == liga and v.get("_d") == d]:
                del cache[k]
            for ev in evs:
                try:
                    cp = ev["competitions"][0]
                    times = {x["homeAway"]: x for x in cp["competitors"]}
                    casa = nome(cfg, times["home"]["team"]["displayName"], comp)
                    fora = nome(cfg, times["away"]["team"]["displayName"], comp)
                except (KeyError, IndexError):
                    continue
                if c.get("so_destaque") and not ({casa, fora} & destaque):
                    continue
                st = ev.get("status", {}).get("type", {})
                ini = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(BRT)
                v = cp.get("venue") or ev.get("venue") or {}
                local = ", ".join(x for x in (v.get("fullName"), (v.get("address") or {}).get("city")) if x)
                j = {"inicio": ini.isoformat(), "comp": comp, "casa": casa, "fora": fora, "local": local,
                     "canais": list(c.get("canais_padrao", [])), "status": "a_confirmar",
                     "_liga": liga, "_d": d, "eid": str(ev.get("id", "")), "lg": liga, "ed": d,
                     "fase": (ev.get("season") or {}).get("slug") or "",
                     "_logos": {casa: times["home"]["team"].get("logo", ""), fora: times["away"]["team"].get("logo", "")}}
                nm = st.get("name", "")
                lances = extras_lances(cp, times)
                if lances:
                    j["lances"] = lances
                if st.get("completed") and "CANCEL" not in nm and "POSTPON" not in nm:
                    try:
                        j["placar"] = {"casa": int(times["home"]["score"]), "fora": int(times["away"]["score"])}
                    except (KeyError, ValueError, TypeError):
                        pass
                    pen = [times[x].get("shootoutScore") for x in ("home", "away")]
                    if all(p is not None for p in pen):
                        j["nota"] = f"Pênaltis: {int(pen[0])} x {int(pen[1])}"
                elif "POSTPON" in nm:
                    j["nota"] = "Adiado"
                elif "CANCEL" in nm:
                    j["nota"] = "Cancelado"
                cache["espn:" + str(ev.get("id"))] = j
            time.sleep(0.25)
    ontem = (hoje - timedelta(days=1)).isoformat()
    cache = {k: v for k, v in cache.items() if v["inicio"][:10] >= ontem}
    if ok:
        CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    log(f"ESPN: {ok} consultas certas, {falhas} falhas, {len(cache)} jogos no cache")
    return [dict(v) for v in cache.values()]


def aplicar_canais(cfg, jogos):
    """Junta os canais pesquisados pelo Claude (dados/canais.json) aos jogos da ESPN.

    Casa por dia + mandante + visitante (aceita 1 dia de diferença, para jogo remarcado
    perto da meia-noite). Entrada com "inicio" e "comp" que não achar jogo vira jogo novo."""
    arq = RAIZ / "dados" / "canais.json"
    if not arq.exists():
        return jogos
    entradas = ler(arq).get("jogos", [])
    idx = {}
    for j in jogos:
        idx.setdefault((norm(j["casa"]), norm(j["fora"])), []).append(j)
    usados = n = 0
    for e in entradas:
        dia = (e.get("data") or e.get("inicio", ""))[:10]
        alvo = None
        for j in idx.get((norm(nome(cfg, e["casa"])), norm(nome(cfg, e["fora"]))), []):
            dif = abs((datetime.fromisoformat(j["inicio"]).date() - datetime.fromisoformat(dia).date()).days) if dia else 0
            if dif <= 1:
                alvo = j
                break
        if alvo is None:
            if e.get("inicio") and e.get("comp"):
                novo = {k: v for k, v in e.items() if k not in ("data", "regioes")}
                novo.setdefault("canais", [])
                novo.setdefault("status", "a_confirmar")
                aplicar_regioes(cfg, novo, e)
                jogos.append(novo)
                n += 1
            continue
        usados += 1
        if e.get("canais"):
            alvo["canais"] = [c for c in e["canais"] if c in cfg["canais"]]
        for k in ("status", "rodada", "nota"):
            if e.get(k) and not (k == "nota" and alvo.get("nota") in ("Adiado", "Cancelado")):
                alvo[k] = e[k]
        if e.get("links"):
            alvo["links"] = {**alvo.get("links", {}), **e["links"]}
        aplicar_regioes(cfg, alvo, e)
    log(f"Canais: {usados} jogos com canais pesquisados, {n} jogos acrescentados só pela pesquisa")
    return jogos


UFS = {"AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI",
       "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"}


def aplicar_regioes(cfg, jogo, entrada):
    """Canal que só passa em alguns estados (ex.: Globo) e jogo sem transmissão no Brasil.

    Em canais.json: "regioes": {"globo": ["MG", "RS"]} vira "reg" no jogo (só canais do jogo e siglas
    de UF válidas); "status": "sem_transmissao" deixa o jogo sem TV nem streaming (só rádio, se houver),
    para o site dizer isso claramente."""
    reg = {}
    for c, ufs in (entrada.get("regioes") or {}).items():
        ufs = sorted({str(u).strip().upper() for u in (ufs or [])} & UFS)
        if c in cfg["canais"] and c in jogo.get("canais", []) and ufs and len(ufs) < len(UFS):
            reg[c] = ufs
    if reg:
        jogo["reg"] = reg
    elif "regioes" in entrada:  # a pesquisa nova tirou a restrição
        jogo.pop("reg", None)
    if jogo.get("status") == "sem_transmissao":
        # sem imagem no Brasil: só fica a narração de rádio (se a pesquisa achou), nunca TV ou streaming
        radios = [c for c in jogo.get("canais", []) if (cfg["canais"].get(c) or {}).get("tipo") == "Rádio"]
        jogo["canais"] = radios
        jogo.pop("reg", None)
        if radios:
            jogo["links"] = {c: u for c, u in (jogo.get("links") or {}).items() if c in radios}
        else:
            jogo.pop("links", None)


# ---------------------------------------------------------------- YouTube
def youtube(cfg, jogos):
    key = os.environ.get("YOUTUBE_API_KEY")
    if not key:
        log("YouTube: sem YOUTUBE_API_KEY, pulando")
        return
    base = "https://www.googleapis.com/youtube/v3/"
    n = 0
    for canal, handle in cfg["youtube"]["canais"].items():
        try:
            ch = get_json(base + "channels?" + urllib.parse.urlencode({"part": "id", "forHandle": handle, "key": key}))
            cid = ch["items"][0]["id"]
            busca = get_json(base + "search?" + urllib.parse.urlencode({
                "part": "snippet", "channelId": cid, "eventType": "upcoming",
                "type": "video", "maxResults": 25, "key": key}))
            ids = [i["id"]["videoId"] for i in busca.get("items", [])]
            if not ids:
                continue
            vids = get_json(base + "videos?" + urllib.parse.urlencode({
                "part": "snippet,liveStreamingDetails", "id": ",".join(ids), "key": key}))
        except Exception as e:
            log("YouTube falhou em", handle, e)
            continue
        for v in vids.get("items", []):
            titulo = norm(v["snippet"]["title"])
            ini = v.get("liveStreamingDetails", {}).get("scheduledStartTime")
            if not ini:
                continue
            ini = datetime.fromisoformat(ini.replace("Z", "+00:00"))
            for j in jogos:
                t = datetime.fromisoformat(j["inicio"])
                casa, fora = norm(j["casa"]), norm(j["fora"])
                if casa and fora and casa in titulo and fora in titulo and abs((t - ini).total_seconds()) < 3 * 3600:
                    if canal not in j["canais"]:
                        j["canais"].append(canal)
                    j.setdefault("links", {})[canal] = f'https://www.youtube.com/watch?v={v["id"]}'
                    n += 1
    log(f"YouTube: {n} transmissões ligadas a jogos")


# ---------------------------------------------------------------- montagem
def juntar(api, verificados):
    final = {chave(j): j for j in api}
    for v in verificados:
        k = chave(v)
        base = final.get(k, {})
        links = {**base.get("links", {}), **v.get("links", {})}
        final[k] = {**base, **v}
        if links:
            final[k]["links"] = links
    agora = datetime.now(BRT)
    ontem = (agora - timedelta(days=1)).date().isoformat()
    jogos = [j for j in final.values() if j["inicio"][:10] >= ontem]
    for j in jogos:
        j.pop("_id", None)
    return sorted(jogos, key=lambda j: (j["inicio"], j["casa"]))


def aplicar_afiliado(cfg):
    tag = os.environ.get("AMAZON_TAG") or (cfg.get("afiliados") or {}).get("amazon")
    if not tag:
        return
    for c in cfg["canais"].values():
        if c.get("afiliado") == "amazon":
            sep = "&" if "?" in c["url"] else "?"
            c["url"] = f'{c["url"]}{sep}tag={urllib.parse.quote(tag)}'
            c["patrocinado"] = True  # link de afiliado: vai com rel="sponsored" (regra do Google)


# ---------------------------------------------------------------- Escudos e bandeiras
BADGE = "https://r2.thesportsdb.com/images/media/team/badge/"
FLAG = "https://flagcdn.com/w80/{}.png"


def espn_logo(u):
    """Escudo da ESPN já reduzido (80 px), para carregar rápido."""
    if not u:
        return ""
    m = re.match(r"https://a\.espncdn\.com(/i/.+)$", u)
    return f"https://a.espncdn.com/combiner/i?img={m.group(1)}&h=80&w=80" if m else u


def escudos(cfg, jogos, logos=None):
    """Escudo de cada time (TheSportsDB, grátis) e bandeira de cada seleção (flagcdn).

    dados/escudos.json guarda o que já foi achado: nome do time -> arquivo do escudo
    (ou "" quando a busca não achou). A cada rodada, busca no máximo 8 times novos,
    devagar, para respeitar o limite da chave gratuita."""
    arq = RAIZ / "dados" / "escudos.json"
    salvos = ler(arq) if arq.exists() else {}
    band = cfg.get("bandeiras", {})
    busca = cfg.get("escudos_busca", {})
    times = []
    for j in jogos:
        for t in (j["casa"], j["fora"]):
            if t not in times:
                times.append(t)
    logos = logos or {}
    faltam = [t for t in times if t not in band and t not in salvos and not logos.get(t)]
    if faltam and not OFFLINE:
        import time
        key = os.environ.get("THESPORTSDB_KEY", "123")
        for t in faltam[:8]:
            termo = busca.get(t) or unicodedata.normalize("NFD", t).encode("ascii", "ignore").decode()
            try:
                r = get_json(f"https://www.thesportsdb.com/api/v1/json/{key}/searchteams.php?t={urllib.parse.quote(termo)}")
                ts = [x for x in (r.get("teams") or []) if x.get("strSport") == "Soccer" and x.get("strBadge")]
                ts.sort(key=lambda x: x.get("strCountry") != "Brazil")
                salvos[t] = ts[0]["strBadge"].split("/badge/")[-1] if ts else ""
                log(f"Escudo de {t}: {salvos[t] or 'não achado'}")
            except Exception as e:
                log(f"Escudo de {t}: falhou ({e})")
                if "404" in str(e):  # time que a TheSportsDB não tem: não tenta de novo a cada hora
                    salvos[t] = ""
            time.sleep(7)
        arq.write_text(json.dumps(salvos, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    out = {}
    for t in times:
        if t in band:
            out[t] = FLAG.format(band[t])
        elif salvos.get(t):
            v = salvos[t]
            out[t] = v if v.startswith("http") else BADGE + v
        elif logos.get(t):
            out[t] = espn_logo(logos[t])
    return out


def logos_ligas(cfg):
    """Logo de cada campeonato (vem da ESPN com os jogos), guardado em dados/logos_ligas.json.
    Para tirar o logo de uma liga, ponha "" no lugar do endereço nesse arquivo."""
    arq = RAIZ / "dados" / "logos_ligas.json"
    salvos = ler(arq) if arq.exists() else {}
    novos = {k: v for k, v in LOGO_LIGA.items() if k not in salvos}
    if novos:
        salvos.update(novos)
        arq.write_text(json.dumps(salvos, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    return {k: espn_logo(v) for k, v in salvos.items() if v and k in cfg["competicoes"]}


def links_seo(dados):
    """Links fixos no rodapé da página inicial (para o Google achar as páginas de jogo, time e campeonato)."""
    import paginas
    from html import escape
    pop = dados.get("popularidade", {}).get("times", {})
    times = {}
    for j in dados["jogos"]:
        for t in (j["casa"], j["fora"]):
            if t != "A definir":
                times[t] = pop.get(" ".join(paginas.slug(t).split("-")), 0)
    top = sorted(times, key=lambda t: -times[t])[:40]
    comps = [k for k in dados["competicoes"] if any(j["comp"] == k for j in dados["jogos"])]
    hoje = datetime.now(BRT).date().isoformat()
    jh = sorted([j for j in dados["jogos"] if j["inicio"][:10] == hoje],
                key=lambda j: -(pop.get(" ".join(paginas.slug(j["casa"]).split("-")), 0) + pop.get(" ".join(paginas.slug(j["fora"]).split("-")), 0)))[:12]
    a = lambda href, txt: f'<a href="{escape(href)}">{escape(txt)}</a>'
    out = ['<nav class="seo" aria-label="Mais páginas">',
           '<p><b>Agenda:</b> ' + a("/jogos-de-hoje/", "Jogos de hoje") + " · " + a("/jogos-de-amanha/", "Jogos de amanhã")
           + " · " + a("/onde-passa/", "Onde passa cada campeonato") + "</p>"]
    if jh:
        out.append("<p><b>Hoje:</b> " + " · ".join(a(j["pg"], f"{j['casa']} x {j['fora']}") for j in jh) + "</p>")
    out.append("<p><b>Campeonatos:</b> " + " · ".join(a(f"/campeonato/{paginas.slug(k)}/", dados["competicoes"][k]["nome"]) for k in comps) + "</p>")
    out.append("<p><b>Times:</b> " + " · ".join(a(f"/time/{paginas.slug(t)}/", paginas.nl(t)) for t in top) + "</p>")
    out.append("</nav>")
    return "\n".join(out)


def lista_estatica(dados, extras):
    """Jogos de hoje em HTML puro dentro do #list da página inicial.

    Serve para quem lê a página sem rodar JavaScript (buscadores e assistentes de IA) e para a primeira
    pintura: quando o script roda, ele troca este conteúdo pela lista completa (mesmas classes dos cards).
    Textos de canal saem das mesmas regras das páginas dos jogos (robo/paginas.py)."""
    import paginas
    e = paginas.e
    cx = paginas.Ctx(dados, "", "", "", extras)
    hoje = cx.hoje
    js = [j for j in cx.jogos if j["_t"].date() == hoje and "A definir" not in (j["casa"], j["fora"])]
    if not js:
        return ""

    def canais(j):
        if not j.get("canais"):
            if paginas.sem_tx(j):
                return '<div class="tbc semtx">Sem transmissão no Brasil</div>'
            return '<div class="tbc">Transmissão a confirmar</div>'
        h = '<div class="tbc semtx">Sem imagem no Brasil</div>' if paginas.sem_tx(j) else ""
        for c in sorted(j["canais"], key=lambda c: (cx.radio(c), not cx.canal_info(j, c)[3])):
            nome, tipo, link, gratis = cx.canal_info(j, c)
            if tipo == "Grátis no YouTube":  # o selo "Grátis" já vai na frente, como na lista do site
                tipo = "no YouTube"
            pequeno = (f'<span class="gr">Grátis</span><span class="tp"> · {e(tipo)}</span>' if gratis
                       else f'<span class="tp">{e(tipo)}</span>')
            cls = "ch" + (" radio" if cx.radio(c) else "") + (" free" if gratis else "")
            h += (f'<a class="{cls}" href="{e(link)}" target="_blank" rel="{paginas.rel_canal(cx, c, link)}">'
                  f'{e(nome)}<small>{pequeno}</small></a>' if link else f'<span class="{cls}">{e(nome)}<small>{pequeno}</small></span>')
        return h

    def time(t):
        return f'<a class="tl" href="/time/{paginas.slug(t)}/">{e(t)}</a>'

    def card(j):
        comp = cx.comps.get(j["comp"]) or {}
        pl = j.get("placar")
        meio = f'<b class="pl">{e(pl["casa"])} x {e(pl["fora"])}</b>' if pl else "<span>x</span>"
        info = " · ".join(x for x in (j.get("rodada"), j.get("local")) if x)
        tag = ' <span class="tag">a confirmar</span>' if j.get("status") == "a_confirmar" and not pl else ""
        return (f'<article class="g{" done" if pl else ""}"><div>'
                f'<div class="teams"><span class="tn">{time(j["casa"])}</span> {meio} <span class="tn">{time(j["fora"])}</span></div>'
                f'<div class="meta"><a class="pill" href="/campeonato/{paginas.slug(j["comp"])}/#tabela">'
                f'<i style="background:{e(comp.get("cor", "#999"))}"></i>{e(comp.get("curto") or comp.get("nome") or j["comp"])}</a>'
                f'{" · " + e(info) if info else ""}{tag}</div></div>'
                f'<div class="chans">{canais(j)}</div>'
                f'<span class="gacts"><a class="gpage" href="{e(j["_pg"])}">Detalhes do jogo</a></span></article>')

    def slots(lista, modo=""):
        por = []
        for j in lista:
            h = f'{j["_t"].hour:02d}h{j["_t"].minute:02d}'  # igual ao hhmm() do template
            if por and por[-1][0] == h:
                por[-1][1].append(j)
            else:
                por.append((h, [j]))
        out = ""
        for h, gs in por:
            gs.sort(key=lambda j: -max(cx.pop(j["casa"]), cx.pop(j["fora"])))
            rot = "<small>Encerrado</small>" if modo == "done" else (f"<small>{len(gs)} jogos</small>" if len(gs) > 1 else "")
            out += (f'<div class="slot {modo}"><div class="time"><time datetime="{gs[0]["_t"].isoformat()}">{h}</time>{rot}</div>'
                    f'<div>{"".join(card(j) for j in gs)}</div></div>')
        return out

    plural = lambda n: f"{n} jogo" + ("" if n == 1 else "s")
    fim = [j for j in js if j.get("placar")]
    resto = [j for j in js if not j.get("placar")]
    dia = f"{paginas.SEMANA[hoje.weekday()]}, {hoje.day} de {paginas.MESES[hoje.month - 1]}"
    h = f'<h2 class="dh"><span class="dnv"><span>{e(dia)}</span></span><small>{plural(len(js))}</small></h2>'
    if resto:
        h += f'<section class="sec"><h3>Jogos de hoje<small>{plural(len(resto))}</small></h3>{slots(resto)}</section>'
    if fim:
        h += f'<section class="sec done"><h3>Encerrados hoje<small>{plural(len(fim))}</small></h3>{slots(fim, "done")}</section>'
    return h


def gerar_site(dados):
    pub = (dados.get("anuncios") or {}).get("adsense_client", "").replace("ca-pub-", "pub-")
    ads = RAIZ / "site" / "ads.txt"
    if pub:
        ads.write_text(f"google.com, {pub}, DIRECT, f08c47fec0942fa0\n", encoding="utf-8")
    elif ads.exists():
        ads.unlink()
    tpl = (RAIZ / "site" / "template.html").read_text(encoding="utf-8")
    cli = (dados.get("anuncios") or {}).get("adsense_client", "")
    head = (f'<meta name="google-adsense-account" content="{cli}">\n'
            f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={cli}" crossorigin="anonymous"></script>') if cli else ""
    ga = (dados.get("anuncios") or {}).get("google_analytics", "")
    if ga.startswith("GTM-"):  # tag do Google no formato novo (como o Analytics entrega hoje)
        head += (f'\n<script async src="https://www.googletagmanager.com/gtm.js?id={ga}"></script>\n'
                 "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments)}gtag('js',new Date());</script>")
    elif ga:
        head += (f'\n<script async src="https://www.googletagmanager.com/gtag/js?id={ga}"></script>\n'
                 f"<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments)}}gtag('js',new Date());gtag('config','{ga}');</script>")
    cl = (dados.get("anuncios") or {}).get("clarity", "")
    if re.fullmatch(r"[a-z0-9]{6,20}", cl or ""):  # Microsoft Clarity (mapa de cliques), id do projeto
        head += ("\n<script>(function(c,l,a,r,i,t,y){c[a]=c[a]||function(){(c[a].q=c[a].q||[]).push(arguments)};"
                 "t=l.createElement(r);t.async=1;t.src='https://www.clarity.ms/tag/'+i;"
                 "y=l.getElementsByTagName(r)[0];y.parentNode.insertBefore(t,y);})"
                 f"(window,document,'clarity','script','{cl}');</script>")
    tpl = tpl.replace("__ADSENSE_HEAD__", head)
    import paginas
    pin = re.search(r'<svg aria-hidden="true" class="pin".*?</svg>', tpl, re.S)
    if pin:
        (RAIZ / "site" / "logo.svg").write_text(
            pin.group(0).replace('<svg aria-hidden="true" class="pin" width="64" height="84"',
                                 '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="84"'), encoding="utf-8")
    mudou = paginas.gerar(dados, head, '<link rel="icon" type="image/svg+xml" href="/favicon.svg">\n<link rel="icon" type="image/png" sizes="48x48" href="/favicon-48.png">\n<link rel="icon" href="/favicon.ico" sizes="any">',
                          '<img class="pin" src="/logo.svg" width="34" height="45" alt="">', EXTRAS)
    paginas.guardar_para_avisar(mudou)
    tpl = tpl.replace("__LINKS_SEO__", links_seo(dados))
    tpl = (tpl.replace("__BOTAO_MENU__", paginas.botao_menu(rotulo=False))
              .replace("__BOTAO_MENU_MINI__", paginas.botao_menu("ms", rotulo=False).replace("<button ", '<button tabindex="-1" ', 1))
              .replace("__MENU__", paginas.menu_html(dados["competicoes"], EXTRAS.get("tabelas") or {})))
    # a página inicial não usa os lances (gols e expulsões): ficam só nas páginas dos jogos
    leve = {**dados, "jogos": [{k: v for k, v in j.items() if k != "lances"} for j in dados["jogos"]]}
    bloco = json.dumps(leve, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    tpl = tpl.replace('<div id="list"></div>', f'<div id="list">{lista_estatica(dados, EXTRAS)}</div>', 1)
    (RAIZ / "site" / "index.html").write_text(tpl.replace("__DADOS__", bloco), encoding="utf-8")


def main():
    cfg = ler(RAIZ / "robo" / "config.json")
    verif = ler(RAIZ / "dados" / "verificados.json")["jogos"]
    hoje = datetime.now(BRT).date()
    dias = [(hoje + timedelta(days=i)).isoformat() for i in range(cfg["site"]["dias_a_frente"])]

    agora = datetime.now(BRT)
    completo = False
    if OFFLINE:
        api = [dict(v) for v in ler(CACHE).values()] if CACHE.exists() else []
    else:
        completo = "--completo" in sys.argv or not CACHE.exists() or agora.hour % 6 == 0
        api = espn(cfg, completo)
        if cfg["site"].get("usar_thesportsdb"):
            api += thesportsdb(cfg, dias)
            thesportsdb_tv(cfg, dias, api)
    api = aplicar_canais(cfg, api)
    if not OFFLINE:
        youtube(cfg, api + verif)
    logos = {}
    for j in api:
        j.pop("_liga", None)
        j.pop("_d", None)
        logos.update({k: v for k, v in (j.pop("_logos", None) or {}).items() if v})

    jogos = juntar(api, verif)
    anterior = RAIZ / "dados" / "jogos.json"
    if not jogos and anterior.exists():
        log("Nenhum jogo obtido; mantendo a agenda anterior para não apagar o site.")
        jogos = ler(anterior)["jogos"]

    import extras
    hist = extras.historico(cfg, nome, get_json, jogos, OFFLINE)
    for x in hist["jogos"].values():  # a ESPN manda os estádios sem acento
        if x.get("local"):
            x["local"] = acentua(cfg, x["local"])
        for lado in ("casa", "fora"):  # nome traduzido depois que o jogo entrou no histórico
            x[lado] = nome(cfg, x[lado], x.get("comp"))
    if OFFLINE:
        tabs = extras.ler(extras.TABELAS, {})
    else:
        conhecidos = {t for j in jogos for t in (j["casa"], j["fora"])} | {t for x in hist["jogos"].values() for t in (x["casa"], x["fora"])}
        tabs = extras.tabelas(cfg, nome, get_json, espn_logo, conhecidos)
    esc_ = extras.escalacoes(cfg, get_json, jogos, OFFLINE)
    ativos = extras.ativos(jogos, hist)
    tabs_ativas = {k: v for k, v in tabs.items() if k in ativos}
    EXTRAS.update({"tabelas": tabs_ativas, "historico": hist, "escalacoes": esc_})
    import artilharia
    import estatisticas
    import paginas
    import passados
    for j in jogos:  # a ESPN manda os estádios sem acento
        if j.get("local"):
            j["local"] = acentua(cfg, j["local"])
    arq_p = passados.atualizar(jogos, hist, hoje, paginas.caminho_jogo)
    EXTRAS["passados"] = passados.com_resultado(arq_p)
    vistos = {j.get("eid") for j in jogos}
    EXTRAS["estatisticas"] = estatisticas.buscar(get_json, jogos + [j for j in EXTRAS["passados"] if j.get("eid") not in vistos], OFFLINE)
    EXTRAS["artilharia"] = artilharia.buscar(cfg, get_json, tabs, nome, ativos, OFFLINE)
    EXTRAS["guia"] = {k: v for k, v in (cfg.get("guia") or {}).items() if k != "comentario"}

    for j in jogos:
        if "A definir" not in (j["casa"], j["fora"]):
            j["pg"] = paginas.caminho_jogo(j)
        else:
            j.pop("pg", None)
    import rodadas
    rcache = rodadas.buscar(cfg, get_json, jogos, completo, OFFLINE)
    EXTRAS["rodadas"] = rodadas.montar(cfg, rcache, jogos, hist, tabs, norm, lambda t: acentua(cfg, t))
    rodadas.gravar(rcache)
    for j in jogos:
        j.pop("fase", None)  # só serve para montar as rodadas; não vai para a página inicial
    aplicar_afiliado(cfg)
    dados = {
        "atualizado": datetime.now(BRT).isoformat(timespec="seconds"),
        "canais": cfg["canais"],
        "competicoes": {k: {x: v[x] for x in ("nome", "curto", "cor", "principal")} for k, v in cfg["competicoes"].items()},
        "jogos": jogos,
        "popularidade": {k: v for k, v in cfg.get("popularidade", {}).items() if k != "comentario"},
        "escudos": escudos(cfg, jogos, logos),
        "logos_ligas": logos_ligas(cfg),
        "anuncios": {k: v for k, v in cfg.get("anuncios", {}).items() if k != "comentario"},
    }
    dados["abas"] = extras.arquivos_site(list(cfg["competicoes"]), tabs_ativas, hist, rodadas=EXTRAS["rodadas"])
    # "a" = aba Artilharia na página inicial (arquivo art-<comp>.json, com o escudo de cada time)
    esc_art = {l["time"]: l["esc"] for t in tabs.values() for g in t.get("grupos", []) for l in g["linhas"] if l.get("esc")}
    esc_art.update(dados["escudos"])
    artilharia.arquivos_site(EXTRAS["artilharia"], esc_art)
    for c in EXTRAS["artilharia"]:
        dados["abas"][c] = dados["abas"].get(c, "") + "a"
    # dias anteriores: arquivo dos jogos passados (páginas dos jogos antigos + resultados na página inicial)
    dias_p = passados.dias_home(arq_p, hist, hoje)
    esc_p = escudos(cfg, [j for js in dias_p.values() for j in js], logos)
    dados["passados"] = passados.arquivos_site(
        dias_p, lambda js: {t: esc_p[t] for j in js for t in (j["casa"], j["fora"]) if t in esc_p},
        lambda j: "" if j.get("sc") else paginas.caminho_jogo(j))
    nt = cfg.get("notificacoes") or {}
    if (nt.get("firebase") or {}).get("apiKey"):
        dados["push"] = {"cfg": nt["firebase"], "vapid": nt.get("vapid", "")}
        # as páginas de jogo leem daqui para gravar o lembrete "avisar 1 hora antes" (lembretes.js)
        (RAIZ / "site" / "dados").mkdir(parents=True, exist_ok=True)
        (RAIZ / "site" / "dados" / "push.json").write_text(json.dumps(dados["push"], ensure_ascii=False), encoding="utf-8")
    anterior.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    gerar_site(dados)
    log(f"Pronto: {len(jogos)} jogos, site/index.html gerado.")


if __name__ == "__main__":
    main()
