"""Telas do site local (/tmp/t) para os vídeos. Uso: python3 shots.py [AAAA-MM-DD] [slug-da-pagina-do-jogo]
Sem argumentos: dia de hoje (Brasília) e o jogo da página indicada em JOGO."""
import asyncio, sys
from datetime import datetime, timedelta, timezone
from playwright.async_api import async_playwright
DIA = sys.argv[1] if len(sys.argv) > 1 else datetime.now(timezone(timedelta(hours=-3))).date().isoformat()
JOGO = sys.argv[2] if len(sys.argv) > 2 else None
FONT="file:///tmp/t/site/fonts-local.css"
async def prep(pg):
    await pg.evaluate("""f=>{const l=document.createElement('link');l.rel='stylesheet';l.href=f;document.head.appendChild(l);
      document.querySelectorAll('link[href^="/"]').forEach(x=>x.href='file:///tmp/t/site'+x.getAttribute('href'));
      document.querySelectorAll('img[src^="/"]').forEach(i=>i.src='file:///tmp/t/site'+i.getAttribute('src'));}""",FONT)
    await pg.evaluate("document.fonts.ready")
    await pg.wait_for_timeout(700)
async def main():
  async with async_playwright() as p:
    b=await p.chromium.launch(executable_path='/usr/bin/google-chrome')
    ctx=await b.new_context(viewport={'width':390,'height':844},device_scale_factor=2,is_mobile=True,has_touch=True)
    pg=await ctx.new_page()
    await pg.route('**/*',lambda r:r.abort() if not r.request.url.startswith('file:') else r.continue_())
    await pg.add_init_script("localStorage.setItem('perguntouTime','1');localStorage.setItem('favs','[\"Flamengo\"]')")
    await pg.goto('file:///tmp/t/site/index.html');await prep(pg)
    if await pg.locator(f'#days .day[data-k="{DIA}"]').count():
        await pg.click(f'#days .day[data-k="{DIA}"]');await pg.wait_for_timeout(400)
    await pg.screenshot(path='/tmp/vid/s_home.jpg',full_page=True,type='jpeg',quality=92)
    if await pg.locator('#chips .chip[data-c="brasileirao-a"]').count():
        await pg.click('#chips .chip[data-c="brasileirao-a"]');await pg.wait_for_timeout(400)
    await pg.evaluate("window.scrollTo(0,0)")
    await pg.screenshot(path='/tmp/vid/s_bra.jpg',full_page=True,type='jpeg',quality=92)
    await pg.click('label:has-text("grátis")');await pg.wait_for_timeout(400)
    await pg.evaluate("window.scrollTo(0,0)")
    await pg.screenshot(path='/tmp/vid/s_gratis.jpg',full_page=True,type='jpeg',quality=92)
    if not JOGO:
        await b.close();return
    await pg.goto(f'file:///tmp/t/site/jogo/{JOGO}/index.html');await prep(pg)
    await pg.evaluate("""()=>document.querySelectorAll('img.cr').forEach(i=>{const t=(i.closest('.tm')||i.parentElement).textContent.trim();const s=document.createElement('span');s.className='cr ini';s.textContent=t.split(/\\s+/).slice(0,2).map(w=>w[0]).join('').toUpperCase().slice(0,2);if(i.closest('.lt'))s.style.cssText='width:22px;height:22px;font-size:10px';i.replaceWith(s)})""")
    await pg.screenshot(path='/tmp/vid/s_jogo.jpg',full_page=True,type='jpeg',quality=92)
    await b.close()
asyncio.run(main())
