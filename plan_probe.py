# فحص مؤقت: الصفحة الحقيقية على github.io — نسبة الإنجاز وحالة تحميل المهام (أعداد بس)
import json, time
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page(viewport={'width':390,'height':844}); errs=[]
    pg.on('pageerror',lambda e:errs.append(str(e)[:150]))
    pg.on('console',lambda m: errs.append('console:'+m.text[:150]) if m.type=='error' else None)
    t0=time.time(); pg.goto("https://amgadkhedrpt-cmd.github.io/bodyfixdash/",wait_until="domcontentloaded",timeout=60000)
    pg.wait_for_timeout(3000); pg.evaluate("()=>{ try{ sw('plan', document.querySelector('.tab[onclick*=plan]')); }catch(e){} }")
    for i in range(40):
        st=pg.evaluate("""()=>({loaded:!!window.PLAN_LOADED, nst:Object.keys(window.PLAN_ST||{}).length, al:!!window.ALERTS_DATA, aud:(typeof AUD_DATA==='undefined')?'na':!!AUD_DATA,
          chip:[...document.querySelectorAll('#planBox span,#planBox div')].map(e=>e.textContent).filter(t=>/^Dalia\\s*\\d+%/.test(t.trim())).slice(0,1).join('')})""")
        if i%5==0 or st['loaded']: print(f"{time.time()-t0:5.1f}s", json.dumps(st,ensure_ascii=False))
        if st['loaded'] and i>3: break
        pg.wait_for_timeout(2000)
    pg.wait_for_timeout(5000)
    print('final', pg.evaluate("""()=>[...document.querySelectorAll('#planBox span')].map(e=>e.textContent.trim()).filter(t=>/^(Dalia|Engy|Nada|Mariam)\\s*\\d+%/.test(t)).join(' | ')"""))
    print('errs', errs[:8]); b.close()
