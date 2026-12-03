/* Onde Passa Jogo: widget de próximos jogos (ver /widget/ e robo/widget.py) */
(function () {
var TZ = 'America/Sao_Paulo';
var CSS = ':host{all:initial;display:block;max-width:100%}' +
'.w{--i:#0d1a12;--b:#fff;--l:#e2e8e4;--m:#5b6b61;--g:#0a7a3a;--gb:#effaf3;--gl:#b9dfc7;--n:#8a6d00;--nb:#fffbe8;--nl:#f0e2a8;--a:#0a6d35;font:15px/1.35 system-ui,sans-serif;color:var(--i);background:var(--b);border:1px solid var(--l);border-radius:14px;overflow:hidden;min-width:220px}' +
'.e{--i:#eaf3ec;--b:#0d1f15;--l:#1d3326;--m:#9db3a5;--g:#58c98a;--gb:none;--gl:#1f5a37;--n:#e8c95a;--nb:none;--nl:#5a4c12;--a:#58c98a}' +
'.h{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:10px 14px;background:#0a6d35;color:#fff}' +
'.h a{color:#fff;font-size:13px;text-decoration:none;white-space:nowrap}ol{list-style:none;margin:0;padding:0}li+li{border-top:1px solid var(--l)}' +
'li a{display:block;padding:10px 14px;color:inherit;text-decoration:none}li a:hover,li a:focus-visible{background:rgba(10,109,53,.08);outline:0}' +
'.q{display:flex;justify-content:space-between;gap:8px;font-size:13px;color:var(--m)}' +
'.q i{font-style:normal;display:inline-flex;align-items:center;gap:5px;overflow:hidden;white-space:nowrap}.q i:before{content:"";width:8px;height:8px;border-radius:50%;background:var(--c);flex:none}' +
'.q time{font-weight:700;color:var(--i);white-space:nowrap}.t{font-weight:700;font-size:16px;margin:3px 0 5px}.c{display:flex;flex-wrap:wrap;gap:4px}' +
'.c span{font-size:12px;font-weight:600;border:1px solid var(--l);border-radius:6px;padding:2px 7px}' +
'.c .g{color:var(--g);border-color:var(--gl);background:var(--gb)}.c .n{color:var(--n);border-color:var(--nl);background:var(--nb)}' +
'.v{padding:14px;color:var(--m)}.v a{color:var(--a)}.p{display:block;padding:8px 14px;font-size:12px;text-align:right;color:var(--m);text-decoration:none;border-top:1px solid var(--l)}.p b{color:var(--a)}';
var dia = function (d) { return new Intl.DateTimeFormat('en-CA', { timeZone: TZ }).format(d); };
function quando(iso) {
var d = new Date(iso), h = new Intl.DateTimeFormat('pt-BR', { timeZone: TZ, hour: '2-digit', minute: '2-digit' }).format(d).replace(':', 'h');
var hoje = new Date(), am = new Date(+hoje + 864e5);
if (dia(d) === dia(hoje)) return 'Hoje, ' + h;
if (dia(d) === dia(am)) return 'Amanhã, ' + h;
var f = new Intl.DateTimeFormat('pt-BR', { timeZone: TZ, weekday: 'short', day: '2-digit', month: '2-digit' }).format(d);
return f.replace('.', '').replace(',', '') + ', ' + h;
}
function el(tag, cls, txt) { var x = document.createElement(tag); if (cls) x.className = cls; if (txt != null) x.textContent = txt; return x; }
function iniciar(s) {
if (s.getAttribute('data-opj')) return;
s.setAttribute('data-opj', '1');
var time = s.getAttribute('data-time'), comp = s.getAttribute('data-campeonato');
var chave = (time || comp || '').toLowerCase().replace(/[^a-z0-9-]/g, '');
if (!chave) return;
var base = (s.getAttribute('data-base') || (s.src ? new URL(s.src).origin : 'https://ondepassajogo.com.br')).replace(/\/$/, '');
var n = Math.min(5, Math.max(1, parseInt(s.getAttribute('data-jogos'), 10) || 3));
var escuro = s.getAttribute('data-tema') === 'escuro';
var utm = 'utm_source=widget&utm_medium=embed&utm_campaign=' + encodeURIComponent(location.hostname || 'local');
var caixa = document.createElement('div');
s.parentNode.insertBefore(caixa, s.nextSibling);
var raiz = caixa.attachShadow ? caixa.attachShadow({ mode: 'open' }) : caixa;
var st = el('style'); st.textContent = CSS; raiz.appendChild(st);
var w = el('section', 'w' + (escuro ? ' e' : '')); raiz.appendChild(w);
var url = base + '/w/' + (time ? 'time' : 'campeonato') + '/' + chave + '.json';
var pg = base + '/' + (time ? 'time' : 'campeonato') + '/' + chave + '/';
function rodape() {
var a = el('a', 'p'); a.href = base + '/?' + utm; a.target = '_blank';
a.appendChild(document.createTextNode('por ')); a.appendChild(el('b', '', 'Onde Passa Jogo'));
w.appendChild(a);
}
function cabeca(tit) {
var h = el('div', 'h'); h.appendChild(el('b', '', tit || 'Próximos jogos'));
var a = el('a', '', 'Ver todos ›'); a.href = pg + '?' + utm; a.target = '_blank'; h.appendChild(a);
w.appendChild(h);
}
w.setAttribute('aria-label', 'Próximos jogos e onde passa');
fetch(url).then(function (r) { if (!r.ok) throw r.status; return r.json(); }).then(function (d) {
cabeca(d.tit);
var js = (d.jogos || []).filter(function (j) { return new Date(j.i).getTime() > Date.now() - 2.5 * 36e5; }).slice(0, n);
if (!js.length) { w.appendChild(el('p', 'v', 'Sem jogos marcados nos próximos dias.')); rodape(); return; }
var ol = el('ol');
js.forEach(function (j) {
var li = el('li'), a = el('a'); a.href = base + j.pg + '?' + utm; a.target = '_blank';
var q = el('div', 'q'), cp = el('i', '', j.cp); cp.style.setProperty('--c', j.cor || '#0a6d35');
var t = el('time', '', quando(j.i)); t.setAttribute('datetime', j.i);
q.appendChild(cp); q.appendChild(t); a.appendChild(q);
a.appendChild(el('div', 't', j.c + ' x ' + j.f));
var c = el('div', 'c');
(j.ch || []).forEach(function (x) { var sp = el('span', x[1] ? 'g' : '', x[0] + (x[1] ? ' · grátis' : '')); c.appendChild(sp); });
if (!(j.ch || []).length) c.appendChild(el('span', 'n', j.st === 'sem' ? 'Sem transmissão no Brasil' : 'Transmissão a confirmar'));
else if (j.st === 'conf') c.appendChild(el('span', 'n', 'a confirmar'));
a.appendChild(c); li.appendChild(a); ol.appendChild(li);
});
w.appendChild(ol); rodape();
}).catch(function () {
cabeca('');
var p = el('p', 'v'), a = el('a', '', 'Veja os próximos jogos e onde passa'); a.href = pg + '?' + utm; a.target = '_blank';
p.appendChild(a); w.appendChild(p); rodape();
});
}
var atual = document.currentScript;
if (atual) iniciar(atual);
var todos = document.querySelectorAll('script[src*="widget.js"][data-time],script[src*="widget.js"][data-campeonato]');
for (var i = 0; i < todos.length; i++) iniciar(todos[i]);
})();
