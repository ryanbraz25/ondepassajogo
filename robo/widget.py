"""Widget "Próximos jogos e onde passa" para outros sites (blogs, sites e páginas de torcida).

Quem quiser cola uma linha no site:
    <script src="https://ondepassajogo.com.br/widget.js" data-time="flamengo" async></script>
(ou data-campeonato="brasileirao-a"; opcionais data-tema="claro|escuro" e data-jogos="3").

Este módulo gera os dados leves que o site/widget.js lê:
    site/w/time/<slug>.json e site/w/campeonato/<slug>.json  (próximos 5 jogos de cada um)
e a página /widget/ com a explicação, a prévia e o código pronto para copiar.
Só times e campeonatos com jogo marcado ganham arquivo; os que sobraram de rodadas anteriores são apagados.
O GitHub Pages responde com Access-Control-Allow-Origin: *, então o widget lê esses JSON de qualquer site.
"""
import json
from datetime import timedelta
from html import escape as e
from pathlib import Path

PASTA = Path(__file__).resolve().parent.parent / "site" / "w"
MAX_JOGOS = 5


def _canais(cx, j):
    """[[nome, grátis(1/0)], ...]: grátis primeiro, rádio por último (mesma ordem das páginas)."""
    out = []
    for c in sorted(j.get("canais") or [], key=lambda c: (cx.radio(c), not cx.canal_info(j, c)[3])):
        nome, _, _, gratis = cx.canal_info(j, c)
        out.append([nome, 1 if gratis else 0])
    return out


def _jogo(cx, j):
    cp = cx.comps.get(j["comp"]) or {}
    g = {"i": j["_t"].isoformat(timespec="minutes"), "c": j["casa"], "f": j["fora"],
         "cp": cp.get("curto") or cp.get("nome") or j["comp"], "cor": cp.get("cor", "#0a6d35"),
         "ch": _canais(cx, j), "pg": j["_pg"]}
    if j.get("status") == "sem_transmissao" and not g["ch"]:
        g["st"] = "sem"
    elif j.get("status") == "a_confirmar" or not g["ch"]:
        g["st"] = "conf"
    return g


def _gravar(arq, dados):
    conteudo = json.dumps(dados, ensure_ascii=False, separators=(",", ":"))
    arq.parent.mkdir(parents=True, exist_ok=True)
    if not arq.exists() or arq.read_text(encoding="utf-8") != conteudo:
        arq.write_text(conteudo, encoding="utf-8")


def gerar(cx, slug, nl):
    """Grava os JSON do widget e devolve (times, campeonatos) com arquivo: [(slug, nome)], para a página /widget/."""
    corte = cx.agora - timedelta(hours=2)  # jogo que começou há pouco ainda aparece (pode estar rolando)
    prox = [j for j in cx.jogos if not j.get("placar") and j["_t"] >= corte and "A definir" not in (j["casa"], j["fora"])]
    por_time, por_comp = {}, {}
    for j in prox:
        for t in (j["casa"], j["fora"]):
            por_time.setdefault(t, []).append(j)
        por_comp.setdefault(j["comp"], []).append(j)
    feitos = set()
    times, comps = [], []
    for t, js in por_time.items():
        s = slug(t)
        _gravar(PASTA / "time" / f"{s}.json", {"nome": nl(t), "tit": f"Próximos jogos {'da' if nl(t).startswith('Seleção') else 'do'} {nl(t)}", "url": f"/time/{s}/",
                                               "jogos": [_jogo(cx, j) for j in js[:MAX_JOGOS]]})
        feitos.add(f"time/{s}.json")
        times.append((s, nl(t), cx.pop(t)))
    for k, js in por_comp.items():
        s = slug(k)
        _gravar(PASTA / "campeonato" / f"{s}.json", {"nome": cx.comp_nome(k), "tit": f"Próximos jogos: {cx.comp_nome(k)}",
                                                     "url": f"/campeonato/{s}/",
                                                     "jogos": [_jogo(cx, j) for j in js[:MAX_JOGOS]]})
        feitos.add(f"campeonato/{s}.json")
        comps.append((s, cx.comp_nome(k), 0 if (cx.comps.get(k) or {}).get("principal") else 1))
    for f in PASTA.glob("*/*.json"):
        if f"{f.parent.name}/{f.name}" not in feitos:
            f.unlink()
    times.sort(key=lambda x: (-x[2], x[1]))
    comps.sort(key=lambda x: (x[2], x[1]))
    return [(s, n) for s, n, _ in times], [(s, n) for s, n, _ in comps]


ESTILO = """<style>
.wg{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,340px);gap:24px;align-items:start;margin:18px 0}
.wg-f{display:grid;gap:14px}
.wg-f fieldset{border:1px solid var(--line);border-radius:12px;padding:10px 14px;margin:0;display:flex;flex-wrap:wrap;gap:6px 18px}
.wg-f legend{font-weight:700;padding:0 4px}
.wg-f label{display:flex;align-items:center;gap:6px;cursor:pointer}
.wg-l{display:grid!important;gap:4px;font-weight:700}
.wg-l[hidden]{display:none!important}
.wg-l select{font:inherit;font-weight:400;padding:9px 10px;border-radius:10px;border:1px solid var(--line);background:var(--bg);color:var(--ink)}
.wg-p h2{margin-top:0}
.wg-prev{border:1px dashed var(--line);border-radius:14px;padding:14px;background:#fff}
.wg-prev.esc{background:#0b1510}
.wg-cod{position:relative;border:1px solid var(--line);border-radius:12px;background:var(--card);padding:14px 14px 56px}
.wg-cod pre{margin:0;white-space:pre-wrap;word-break:break-all;font-size:14px}
.wg-cp{position:absolute;right:12px;bottom:12px;border:0;border-radius:999px;background:var(--pitch);color:#fff;font:700 14px Barlow,sans-serif;padding:9px 16px;cursor:pointer}
.wg-cp:hover{filter:brightness(1.1)}
@media(max-width:760px){.wg{grid-template-columns:1fr}}
</style>
"""


def pagina(cx, pagina_base, times, comps):
    """Corpo e moldura da página /widget/ (pagina_base = paginas.pagina)."""
    op_t = "".join(f'<option value="{e(s)}"{" selected" if i == 0 else ""}>{e(n)}</option>' for i, (s, n) in enumerate(times))
    op_c = "".join(f'<option value="{e(s)}">{e(n)}</option>' for s, n in comps)
    t0 = times[0] if times else ("flamengo", "Flamengo")
    corpo = ESTILO + f"""<h1>Widget grátis: próximos jogos e onde passa</h1>
<p class="dest">Tem um site, blog ou página de torcida? Mostre os próximos jogos do seu time (ou de um campeonato) com horário de Brasília e onde passa, atualizado sozinho a cada hora. É grátis e é só colar uma linha.</p>
<div class="wg">
 <form class="wg-f" id="wg-f" onsubmit="return false">
  <fieldset><legend>O que mostrar</legend>
   <label><input type="radio" name="tipo" value="time" checked> Um time</label>
   <label><input type="radio" name="tipo" value="campeonato"> Um campeonato</label>
  </fieldset>
  <label class="wg-l" id="wg-lt">Time
   <select id="wg-time">{op_t}</select></label>
  <label class="wg-l" id="wg-lc" hidden>Campeonato
   <select id="wg-comp">{op_c}</select></label>
  <label class="wg-l">Quantos jogos
   <select id="wg-n"><option>1</option><option>2</option><option selected>3</option><option>4</option><option>5</option></select></label>
  <fieldset><legend>Tema</legend>
   <label><input type="radio" name="tema" value="claro" checked> Claro</label>
   <label><input type="radio" name="tema" value="escuro"> Escuro</label>
  </fieldset>
 </form>
 <div class="wg-p">
  <h2>Prévia</h2>
  <div id="wg-prev" class="wg-prev"></div>
 </div>
</div>
<h2>Código para colar no seu site</h2>
<p>Cole onde o widget deve aparecer (na barra lateral, no meio de um texto ou no rodapé). Funciona em WordPress (bloco "HTML personalizado"), Blogger, Wix, sites próprios e qualquer lugar que aceite HTML.</p>
<div class="wg-cod"><pre><code id="wg-cod"></code></pre><button type="button" class="wg-cp" id="wg-cp">Copiar código</button></div>
<p class="leg2" id="wg-ok" role="status" aria-live="polite"></p>
<h2>Página de torcida no Instagram ou no TikTok?</h2>
<p>Ponha no link da bio a página do seu time: quem toca vê na hora o próximo jogo, o horário e onde passa, sempre atualizado. Exemplo:</p>
<div class="wg-cod"><pre><code id="wg-bio">https://ondepassajogo.com.br/time/{e(t0[0])}/</code></pre><button type="button" class="wg-cp" id="wg-cpb">Copiar link</button></div>
<h2>Perguntas frequentes</h2>
<h3>Quanto custa?</h3><p>Nada. O widget é grátis e não mostra anúncio.</p>
<h3>Ele se atualiza sozinho?</h3><p>Sim. Os jogos e os canais são atualizados a cada hora; não precisa mexer no código de novo.</p>
<h3>Vai bagunçar o visual do meu site?</h3><p>Não. O widget fica isolado do resto da página, se ajusta à largura do espaço (cabe numa barra lateral de 300 px) e tem tema claro e escuro.</p>
<script>
(function(){{
 var $=function(i){{return document.getElementById(i)}}, f=$('wg-f');
 function val(n){{var x=f.querySelector('input[name='+n+']:checked');return x?x.value:''}}
 function montar(){{
  var tipo=val('tipo'), tema=val('tema'), n=$('wg-n').value, s=tipo==='time'?$('wg-time').value:$('wg-comp').value;
  $('wg-lt').hidden=tipo!=='time'; $('wg-lc').hidden=tipo==='time';
  var attrs='data-'+tipo+'="'+s+'"'+(tema==='escuro'?' data-tema="escuro"':'')+(n!=='3'?' data-jogos="'+n+'"':'');
  $('wg-cod').textContent='<scr'+'ipt src="https://ondepassajogo.com.br/widget.js" '+attrs+' async></scr'+'ipt>';
  if(tipo==='time') $('wg-bio').textContent='https://ondepassajogo.com.br/time/'+s+'/';
  var p=$('wg-prev'); p.textContent=''; p.className='wg-prev'+(tema==='escuro'?' esc':'');
  var sc=document.createElement('script'); sc.src='/widget.js'; sc.async=true; sc.setAttribute('data-'+tipo,s);
  sc.setAttribute('data-tema',tema); sc.setAttribute('data-jogos',n); sc.setAttribute('data-base',location.origin); p.appendChild(sc);
 }}
 function copiar(id,msg){{var t=$(id).textContent;(navigator.clipboard?navigator.clipboard.writeText(t):Promise.reject()).then(function(){{$('wg-ok').textContent=msg}},function(){{var r=document.createRange();r.selectNodeContents($(id));var sl=getSelection();sl.removeAllRanges();sl.addRange(r);$('wg-ok').textContent='Selecionado: aperte Ctrl+C para copiar.'}})}}
 f.addEventListener('change',montar);
 $('wg-cp').addEventListener('click',function(){{copiar('wg-cod','Código copiado! Agora é só colar no seu site.')}});
 $('wg-cpb').addEventListener('click',function(){{copiar('wg-bio','Link copiado! Cole no link da bio.')}});
 montar();
}})();
</script>"""
    titulo = "Widget grátis de jogos de futebol: próximos jogos e onde passa para o seu site"
    desc = ("Coloque no seu site, blog ou página de torcida os próximos jogos do seu time ou campeonato, com horário de "
            "Brasília e onde passa. Grátis, atualizado a cada hora, uma linha de código.")
    return pagina_base(cx, "/widget/", titulo, desc, corpo, None, [("Início", "/"), ("Widget para o seu site", "/widget/")])
