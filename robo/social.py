"""Posts automáticos nas redes: "Jogos de hoje e onde passam".

Roda no fim de cada passo do robô (GitHub Actions). Uma vez por dia, a partir das 8h de Brasília:
  - gera a arte vertical do dia (1080x1920, formato de story) com os principais jogos de hoje;
  - posta no canal do Telegram, se os segredos TELEGRAM_TOKEN e TELEGRAM_CANAL existirem.
O estado (o que já foi postado em cada dia) fica em dados/social.json, para não repetir post.
Sem os segredos, só gera a arte e não posta nada.
"""
import json
import os
import sys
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
def arte_dia(dados, hoje, destino):
    if og.Image is None:
        return False
    from PIL import Image, ImageDraw
    L, A = 1080, 1920
    lista = sorted(jogos_de_hoje(dados, hoje), key=lambda x: -x[0])[:8]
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
    d.text((x0, 300), "ONDE PASSA ", font=f, fill=og.BRANCO, anchor="ls")
    d.text((x0 + w1, 300), "JOGO", font=f, fill=og.AMARELO, anchor="ls")
    d.text((L / 2, 400), "JOGOS DE HOJE", font=og.fonte("BarlowCondensed-ExtraBold.ttf", 120), fill=og.BRANCO, anchor="ms")
    d.text((L / 2, 460), f"{SEMANA[hoje.weekday()]}, {hoje.day} de {MESES[hoje.month - 1]}",
           font=og.fonte("Barlow-SemiBold.ttf", 40), fill=og.AMARELO, anchor="ms")
    # lista: uma faixa por jogo
    y, alto = 500, 118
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
def texto_dia(dados, hoje, limite=3500):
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
    linhas += ["", f"Todos os jogos, links oficiais e avisos: {URL}/jogos-de-hoje/?utm_source=telegram&utm_medium=social"]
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


def main():
    agora = datetime.now(BRT)
    hoje = agora.date()
    dados = ler(RAIZ / "dados" / "jogos.json", None)
    if not dados:
        print("[social] sem dados/jogos.json")
        return
    arte = PASTA / f"jogos-de-hoje-{hoje.isoformat()}.jpg"
    feito = arte_dia(dados, hoje, arte)
    estado = ler(ESTADO, {})
    if agora.hour < 8 or estado.get("telegram") == hoje.isoformat():
        print("[social] arte do dia:", "ok" if feito else "sem jogos")
        return
    if telegram(dados, hoje, arte if feito else None):
        estado["telegram"] = hoje.isoformat()
        ESTADO.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
        print("[social] Telegram: post do dia enviado")


if __name__ == "__main__":
    main()
