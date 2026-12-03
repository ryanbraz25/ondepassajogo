"""Posts automáticos nas redes: "Jogos de hoje e onde passam".

Roda em cada passo do robô (GitHub Actions). Uma vez por dia, a partir das 8h de Brasília:
  - gera as artes do dia com os principais jogos de hoje: story (1080x1920) e feed (1080x1350);
  - posta no canal do Telegram, se os segredos TELEGRAM_TOKEN e TELEGRAM_CANAL existirem.
Com --instagram (passo que roda DEPOIS de o site ser publicado, porque o Instagram baixa a imagem
por um endereço público): posta o story e o post do feed no Instagram, se o segredo IG_TOKEN existir
(token do usuário do sistema "Robo Postagens", que não expira).
O estado (o que já foi postado em cada dia) fica em dados/social.json, para não repetir post.
Sem os segredos, só gera as artes e não posta nada.
"""
import json
import os
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import og  # noqa: E402  (fontes e fundo de gramado)

RAIZ = Path(__file__).resolve().parent.parent
BRT = timezone(timedelta(hours=-3))
ESTADO = RAIZ / "dados" / "social.json"
PASTA = RAIZ / "site" / "social"
URL = "https://ondepassajogo.com.br"
SEMANA = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]
GRATIS = {"TV aberta", "YouTube", "App"}
GRAPH = "https://graph.facebook.com/v21.0"
IG_PORTFOLIO = "1447054060365665"  # portfólio "Onde Passa Jogo | Jogos de hoje na TV" na Meta
HASHTAGS = "#futebol #jogosdehoje #ondeassistir #brasileirao #futebolaovivo"


def ler(p, padrao):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return padrao


def slug(t):
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return " ".join("".join(c if c.isalnum() else " " for c in t).split())


def jogos_de_hoje(dados, hoje):
    """Jogos de hoje que ainda não acabaram, do mais importante para o menos (para a arte)."""
    pop = (dados.get("popularidade") or {}).get("times", {})
    comps = dados["competicoes"]
    out = []
    for j in dados["jogos"]:
        t = datetime.fromisoformat(j["inicio"]).astimezone(BRT)
        if t.date() != hoje or "A definir" in (j["casa"], j["fora"]):
            continue
        peso = pop.get(slug(j["casa"]), 0) + pop.get(slug(j["fora"]), 0)
        peso += 1000 if (comps.get(j["comp"]) or {}).get("principal") else 0
        out.append((peso, t, j))
    return out


def nomes_canais(dados, j, curto=False):
    cs = []
    for c in j.get("canais", []):
        x = dados["canais"].get(c) or {}
        if x.get("tipo") == "Rádio":
            continue
        reg = (j.get("reg") or {}).get(c)
        gr = x.get("tipo") in GRATIS or "youtube.com" in ((j.get("links") or {}).get(c) or "")
        cs.append(x.get("nome", c) + (" (grátis)" if gr and not reg and not curto else ""))
    return cs


def hora(t):
    return f"{t.hour}h{t.minute:02d}" if t.minute else f"{t.hour}h"


# ---------------------------------------------------------------- arte do dia (1080x1920)
def arte_dia(dados, hoje, destino, feed=False):
    """Story 1080x1920 (deixa livres os 220 px de cima e os 380 de baixo) ou feed 1080x1350 (4:5)."""
    if og.Image is None:
        return False
    from PIL import Image, ImageDraw
    L, A = (1080, 1350) if feed else (1080, 1920)
    topo = 110 if feed else 300
    lista = sorted(jogos_de_hoje(dados, hoje), key=lambda x: -x[0])[:7 if feed else 8]
    if not lista:
        return False
    lista.sort(key=lambda x: (x[1], x[2]["casa"]))
    im = Image.new("RGB", (L, A), og.VERDE)
    d = ImageDraw.Draw(im)
    for x in range(0, L, 180):
        d.rectangle([x + 90, 0, x + 179, A], fill=og.VERDE2)
    # topo (abaixo dos 220 px que o Instagram cobre com a barra do story)
    f = og.fonte("BarlowCondensed-ExtraBoldItalic.ttf", 64)
    w1 = d.textlength("ONDE PASSA ", font=f)
    x0 = (L - w1 - d.textlength("JOGO", font=f)) / 2
    d.text((x0, topo), "ONDE PASSA ", font=f, fill=og.BRANCO, anchor="ls")
    d.text((x0 + w1, topo), "JOGO", font=f, fill=og.AMARELO, anchor="ls")
    d.text((L / 2, topo + 100), "JOGOS DE HOJE", font=og.fonte("BarlowCondensed-ExtraBold.ttf", 120), fill=og.BRANCO,
           anchor="ms")
    d.text((L / 2, topo + 160), f"{SEMANA[hoje.weekday()]}, {hoje.day} de {MESES[hoje.month - 1]}",
           font=og.fonte("Barlow-SemiBold.ttf", 40), fill=og.AMARELO, anchor="ms")
    # lista: uma faixa por jogo
    y, alto = topo + 200, 118
    for _, t, j in lista:
        caixa = Image.new("RGBA", (L - 96, alto - 14), (4, 30, 15, 175))
        im.paste(caixa, (48, y), caixa)
        d = ImageDraw.Draw(im)
        d.text((84, y + 52), hora(t), font=og.fonte("BarlowCondensed-ExtraBold.ttf", 62), fill=og.AMARELO, anchor="lm")
        txt, fj = og.caber(d, f"{j['casa']} x {j['fora']}", "BarlowCondensed-ExtraBold.ttf", 52, L - 260 - 84, minimo=34)
        d.text((260, y + 36), txt, font=fj, fill=og.BRANCO, anchor="lm")
        cs = nomes_canais(dados, j, curto=True)
        can = ", ".join(cs) if cs else ("Sem transmissão no Brasil" if j.get("status") == "sem_transmissao" else "a confirmar")
        txt, fc = og.caber(d, can, "Barlow-SemiBold.ttf", 30, L - 260 - 84, minimo=24)
        d.text((260, y + 80), txt, font=fc, fill=(205, 236, 214), anchor="lm")
        y += alto
    # pé (acima dos 380 px de baixo, onde fica a caixa de resposta do story)
    total = len(jogos_de_hoje(dados, hoje))
    d.text((L / 2, y + 60), f"Todos os {total} jogos de hoje e onde passam:" if total > len(lista) else "Horário de Brasília",
           font=og.fonte("Barlow-SemiBold.ttf", 34), fill=og.BRANCO, anchor="ms")
    d.text((L / 2, y + 120), "ondepassajogo.com.br", font=og.fonte("BarlowCondensed-ExtraBold.ttf", 64),
           fill=og.AMARELO, anchor="ms")
    destino.parent.mkdir(parents=True, exist_ok=True)
    im.save(destino, "JPEG", quality=90, optimize=True)
    return True


# ---------------------------------------------------------------- texto do post
def texto_dia(dados, hoje, limite=3500, origem="telegram"):
    lista = sorted(jogos_de_hoje(dados, hoje), key=lambda x: (x[1], x[2]["casa"]))
    linhas = [f"⚽ JOGOS DE HOJE ({SEMANA[hoje.weekday()]}, {hoje:%d/%m}) e onde passam", "Horário de Brasília", ""]
    for _, t, j in lista:
        comp = (dados["competicoes"].get(j["comp"]) or {}).get("curto") or j["comp"]
        cs = nomes_canais(dados, j)
        can = ", ".join(cs) if cs else ("sem transmissão no Brasil" if j.get("status") == "sem_transmissao" else "a confirmar")
        linha = f"{hora(t)} · {j['casa']} x {j['fora']} ({comp}) · 📺 {can}"
        if sum(len(x) + 1 for x in linhas) + len(linha) > limite:
            linhas.append("…")
            break
        linhas.append(linha)
    if origem == "instagram":  # no Instagram link na legenda não é clicável
        linhas += ["", "Todos os jogos de hoje, com os links oficiais e aviso antes de começar: link na bio "
                   "(ondepassajogo.com.br)", "", HASHTAGS]
    else:
        linhas += ["", f"Todos os jogos, links oficiais e avisos: {URL}/jogos-de-hoje/?utm_source={origem}&utm_medium=social"]
    return "\n".join(linhas)


# ---------------------------------------------------------------- Telegram
def telegram(dados, hoje, arte):
    token, canal = os.environ.get("TELEGRAM_TOKEN", ""), os.environ.get("TELEGRAM_CANAL", "")
    if not token or not canal:
        return False
    base = f"https://api.telegram.org/bot{token}"
    texto = texto_dia(dados, hoje)
    if arte and arte.exists():
        with open(arte, "rb") as f:
            r = requests.post(f"{base}/sendPhoto", data={"chat_id": canal}, files={"photo": f}, timeout=60)
        if not r.ok:
            print("[social] Telegram: arte não foi:", r.status_code, r.text[:200])
    r = requests.post(f"{base}/sendMessage", data={"chat_id": canal, "text": texto, "disable_web_page_preview": "true"},
                      timeout=60)
    if not r.ok:
        print("[social] Telegram: texto não foi:", r.status_code, r.text[:200])
        return False
    return True


# ---------------------------------------------------------------- Instagram (API oficial da Meta)
def _graph(metodo, caminho, token, **params):
    r = requests.request(metodo, f"{GRAPH}/{caminho}", params={**params, "access_token": token}, timeout=60)
    try:
        corpo = r.json()
    except ValueError:
        corpo = {}
    if not r.ok or "error" in corpo:
        erro = (corpo.get("error") or {}).get("message") or r.text[:200]
        raise RuntimeError(f"{caminho}: {r.status_code} {erro}")
    return corpo


def ig_conta(token, estado):
    """ID da conta do Instagram: IG_USER_ID, ou o que já foi descoberto, ou pergunta à Meta pelo portfólio."""
    if os.environ.get("IG_USER_ID"):
        return os.environ["IG_USER_ID"]
    if estado.get("ig_user_id"):
        return estado["ig_user_id"]
    for borda in ("owned_instagram_accounts", "instagram_accounts"):
        try:
            contas = _graph("GET", f"{IG_PORTFOLIO}/{borda}", token, fields="id,username").get("data") or []
        except RuntimeError as e:
            print("[social] Instagram:", e)
            continue
        if contas:
            estado["ig_user_id"] = contas[0]["id"]
            print("[social] Instagram: conta", contas[0].get("username"), contas[0]["id"])
            return contas[0]["id"]
    return None


def no_ar(url, tentativas=6):
    """Espera a imagem estar publicada no site (o GitHub Pages leva alguns segundos depois do deploy)."""
    for i in range(tentativas):
        try:
            if requests.head(url, timeout=20, allow_redirects=True).status_code == 200:
                return True
        except requests.RequestException:
            pass
        time.sleep(20)
    return False


def ig_publicar(token, conta, **campos):
    cont = _graph("POST", f"{conta}/media", token, **campos)["id"]
    for _ in range(12):  # imagem costuma ficar pronta na hora; vídeo demora mais
        st = _graph("GET", cont, token, fields="status_code").get("status_code")
        if st == "FINISHED":
            break
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"container {cont}: {st}")
        time.sleep(10)
    return _graph("POST", f"{conta}/media_publish", token, creation_id=cont)["id"]


def instagram(dados, hoje, estado):
    token = os.environ.get("IG_TOKEN", "")
    if not token:
        print("[social] Instagram: sem IG_TOKEN")
        return
    dia = hoje.isoformat()
    conta = ig_conta(token, estado)
    if not conta:
        print("[social] Instagram: conta não encontrada no portfólio")
        return
    v = datetime.now(timezone.utc).strftime("%H%M")  # evita cache antigo do CDN
    pedidos = [("ig_story", f"{URL}/social/jogos-de-hoje-{dia}.jpg?v={v}", {"media_type": "STORIES"}),
               ("ig_feed", f"{URL}/social/feed-jogos-de-hoje-{dia}.jpg?v={v}",
                {"caption": texto_dia(dados, hoje, limite=2000, origem="instagram")})]
    for chave, url, extra in pedidos:
        if estado.get(chave) == dia:
            continue
        if not no_ar(url):
            print(f"[social] Instagram: imagem ainda não está no ar ({url})")
            continue
        try:
            mid = ig_publicar(token, conta, image_url=url, **extra)
        except RuntimeError as e:
            print(f"[social] Instagram ({chave}): {e}")
            continue
        estado[chave] = dia
        print(f"[social] Instagram: {chave} publicado ({mid})")


def main():
    agora = datetime.now(BRT)
    hoje = agora.date()
    dados = ler(RAIZ / "dados" / "jogos.json", None)
    if not dados:
        print("[social] sem dados/jogos.json")
        return
    estado = ler(ESTADO, {})
    if "--instagram" in sys.argv:
        if agora.hour >= 8 and jogos_de_hoje(dados, hoje):
            instagram(dados, hoje, estado)
            ESTADO.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
        return
    arte = PASTA / f"jogos-de-hoje-{hoje.isoformat()}.jpg"
    feito = arte_dia(dados, hoje, arte)
    arte_dia(dados, hoje, PASTA / f"feed-jogos-de-hoje-{hoje.isoformat()}.jpg", feed=True)
    if agora.hour < 8 or estado.get("telegram") == hoje.isoformat():
        print("[social] arte do dia:", "ok" if feito else "sem jogos")
        return
    if telegram(dados, hoje, arte if feito else None):
        estado["telegram"] = hoje.isoformat()
        ESTADO.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
        print("[social] Telegram: post do dia enviado")


if __name__ == "__main__":
    main()
