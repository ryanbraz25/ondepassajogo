"""Arte de feed (1080x1350) no visual do site para os posts de zoeira: placar gigante, estatística sozinha,
"antes x depois". Uso:  python3 meme.py <nome> <arquivo-com-o-miolo.html>  ->  out/<nome>.jpg
O miolo é só o HTML do meio (o logo em cima e o endereço do site embaixo já vêm prontos).
Classes úteis no miolo: .lead (frase pequena), .num (número gigante), .num.w (branco), .sub (rótulo grande),
.punch (frase final, com <em> em amarelo), .row/.col (lado a lado), .tiny (detalhe).
Sem emoji dentro da arte: emojis só na legenda."""
import asyncio
import sys

from playwright.async_api import async_playwright

FONTES = open("/tmp/vid/fonts.css").read()
CSS = FONTES + """
*{box-sizing:border-box;margin:0}
body{width:1080px;height:1350px;overflow:hidden;font-family:Barlow,sans-serif;color:#fff;
 background:radial-gradient(120% 70% at 50% 40%,#13924c 0%,#0a6d35 45%,#06331b 100%)}
body::before{content:"";position:fixed;inset:0;background:repeating-linear-gradient(90deg,rgba(255,255,255,.035) 0 135px,transparent 135px 270px)}
.wrap{position:relative;height:100%;padding:72px 70px 64px;display:flex;flex-direction:column;align-items:center;text-align:center}
.top{display:flex;align-items:center;gap:14px;font:900 italic 46px 'Barlow Condensed'}
.top em{font-style:inherit;color:#ffd400}
.mid{flex:1;display:flex;flex-direction:column;justify-content:center;align-items:center;width:100%}
.lead{font:700 50px/1.15 Barlow}
.num{font:900 italic 400px/.9 'Barlow Condensed';color:#ffd400;letter-spacing:-.02em}
.num.w{color:#fff}
.sub{font:900 italic 110px/.95 'Barlow Condensed';text-transform:uppercase}
.punch{font:900 italic 104px/1 'Barlow Condensed'}
.punch em{font-style:inherit;color:#ffd400}
.tiny{font:600 38px/1.3 Barlow;color:#cfe9d9}
.row{display:flex;justify-content:center;align-items:center;gap:40px;width:100%}
.col{flex:1;display:flex;flex-direction:column;align-items:center}
.card{background:rgba(0,0,0,.22);border-radius:36px;padding:34px 40px;width:100%}
.url{background:#ffd400;color:#0a3d20;border-radius:999px;padding:16px 36px;font:800 40px Barlow}
"""


async def main(nome, miolo):
    html = (f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{CSS}</style></head><body><div class='wrap'>"
            "<div class='top'><img src='file:///tmp/vid/logo.svg' width='42' height='56'><span>ONDE PASSA <em>JOGO</em></span></div>"
            f"<div class='mid'>{miolo}</div><div class='url'>ondepassajogo.com.br</div></div></body></html>")
    open("/tmp/vid/_m.html", "w").write(html)
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--allow-file-access-from-files"])
        pg = await b.new_page(viewport={"width": 1080, "height": 1350})
        await pg.goto("file:///tmp/vid/_m.html")
        await pg.evaluate("document.fonts.ready")
        await pg.wait_for_timeout(400)
        await pg.screenshot(path=f"/tmp/vid/out/{nome}.jpg", type="jpeg", quality=92)
        await b.close()
    print(nome)


asyncio.run(main(sys.argv[1], open(sys.argv[2]).read()))
