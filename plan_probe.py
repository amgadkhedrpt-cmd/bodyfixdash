# فحص مؤقت: نظرة عامة على الصفحة الحقيقية — أرقام المهام بعد ما الحالة توصل (أعداد بس)
import json, time
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={'width':390,'height':844})
    t0=time.time(); pg.goto("https://amgadkhedrpt-cmd.github.io/bodyfixdash/?x="+str(int(t0)),wait_until="domcontentloaded",timeout=60000)
    for i in range(30):
        st=pg.evaluate("""()=>({loaded:!!window.PLAN_LOADED, stale:(document.getElementById('alerts-panel')||{innerText:''}).innerText.indexOf('بتتحدث')>=0,
          head:((document.getElementById('alerts-panel')||{innerText:''}).innerText.match(/\\d+ من \\d+ اتعملوا[^\\n]*\\n?[^\\n]*/)||[''])[0].replace(/\\n/g,' ')})""")
        if i%4==0 or st['loaded']: print(f"{time.time()-t0:5.1f}s", json.dumps(st,ensure_ascii=False))
        if st['loaded'] and not st['stale']: break
        pg.wait_for_timeout(2000)
    pg.wait_for_timeout(3000)
    print('final', pg.evaluate("""()=>[...document.querySelectorAll('#alerts-panel span')].map(e=>e.textContent.trim()).filter(t=>/^(Dalia|Engy|Nada|Mariam) \\d+%/.test(t)).join(' | ')"""))
    pg.evaluate("()=>{ sw('plan', document.querySelector('.tab[onclick*=plan]')); }"); pg.wait_for_timeout(3000)
    print('plan', pg.evaluate("""()=>[...document.querySelectorAll('#planBox span')].map(e=>e.textContent.trim()).filter(t=>/^(Dalia|Engy|Nada|Mariam)\\s*\\d+%/.test(t)).join(' | ')"""))
    b.close()
