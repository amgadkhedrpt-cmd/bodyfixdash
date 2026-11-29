# فحص مؤقت: مقارنة القديم بالجديد على البيانات الحقيقية (أعداد بس — من غير أسامي)
import os, json, collections as C
from playwright.sync_api import sync_playwright
root=os.path.abspath(".")
def run(b, fn):
    pg=b.new_page(); errs=[]; pg.on('pageerror',lambda e:errs.append(str(e)[:150]))
    def route(r):
        u=r.request.url
        if "raw.githubusercontent.com" in u and "alerts.json" in u: return r.fulfill(path=os.path.join(root,"alerts.json"),content_type="application/json")
        if "raw.githubusercontent.com" in u and "audit.json" in u: return r.fulfill(path=os.path.join(root,"data","audit.json"),content_type="application/json")
        return r.continue_()
    pg.route("**/*",route)
    pg.goto("file://"+os.path.join(root,fn),wait_until="domcontentloaded",timeout=60000); pg.wait_for_timeout(6000)
    pg.evaluate("()=>{ try{ sw('plan', document.querySelector('.tab[onclick*=plan]')); }catch(e){} }")
    for _ in range(30):
        if pg.evaluate("()=>!!(window.PLAN_LOADED&&window.ALERTS_DATA&&(typeof AUD_DATA==='undefined'||AUD_DATA))"): break
        pg.wait_for_timeout(2000)
    pg.wait_for_timeout(6000)
    r=pg.evaluate("""()=>{ var T=planTasks(true),o={}; ['mgr','morning','rec','office','evening'].forEach(s=>T[s].forEach(t=>{ var g=t.grp[0]; o[t.key]=[g,planOwner(t,g)||'',planState(t),t.br||''] })); return o; }""")
    chips=pg.evaluate("()=>[...document.querySelectorAll('#planBox span')].map(e=>e.textContent.trim()).filter(t=>/^(Dalia|Engy|Nada|Mariam|Bassant|Georgina)\\s*\\d+%/.test(t)).join(' | ')")
    pg.evaluate("()=>{ sw('overview', document.querySelector('.tab[onclick*=overview]')); }"); pg.wait_for_timeout(1500)
    ov=pg.evaluate("()=>[...document.querySelectorAll('#alerts-panel span')].map(e=>e.textContent.trim()).filter(t=>/^(Dalia|Engy|Nada|Mariam|Bassant|Georgina) \\d+%/.test(t)).join(' | ')")
    pg.close(); return r, chips, ov, errs
with sync_playwright() as p:
    b=p.chromium.launch()
    A=run(b,"index_old.html"); B=run(b,"index_new.html")
    a,n=A[0],B[0]
    print("TOTAL old",len(a),"new",len(n))
    print("GONE",dict(C.Counter((a[k][0],a[k][3]) for k in a if k not in n)))
    print("NEW",dict(C.Counter((n[k][0],n[k][3]) for k in n if k not in a)))
    print("OWNER/STATE CHANGED",dict(C.Counter((a[k][0],a[k][1]+'>'+n[k][1],a[k][2]+'>'+n[k][2]) for k in a if k in n and a[k][1:3]!=n[k][1:3])))
    print("BRANCH CHANGED",dict(C.Counter((a[k][0],a[k][3]+'>'+n[k][3]) for k in a if k in n and a[k][3]!=n[k][3])))
    print("PLAN old:",A[1]); print("PLAN new:",B[1]); print("OVERVIEW old:",A[2]); print("OVERVIEW new:",B[2])
    print("ERRS",A[3][:3],B[3][:3]); b.close()
