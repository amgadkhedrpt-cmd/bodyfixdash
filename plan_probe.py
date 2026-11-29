# فحص مؤقت: مهام داليا يوم 28/11 حسب النوع (أعداد بس — من غير أسامي مرضى)
import os, json
from playwright.sync_api import sync_playwright
root=os.path.abspath(".")
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page()
    def route(r):
        u=r.request.url
        if "raw.githubusercontent.com" in u and "alerts.json" in u: return r.fulfill(path=os.path.join(root,"alerts.json"),content_type="application/json")
        if "raw.githubusercontent.com" in u and "audit.json" in u: return r.fulfill(path=os.path.join(root,"data","audit.json"),content_type="application/json")
        return r.continue_()
    pg.route("**/*",route)
    pg.goto("file://"+os.path.join(root,"index.html"),wait_until="domcontentloaded",timeout=60000); pg.wait_for_timeout(6000)
    pg.evaluate("()=>{ try{ sw('plan', document.querySelector('.tab[onclick*=plan]')); }catch(e){} }")
    for _ in range(30):
        if pg.evaluate("()=>!!(window.PLAN_LOADED&&window.ALERTS_DATA&&(typeof AUD_DATA==='undefined'||AUD_DATA))"): break
        pg.wait_for_timeout(2000)
    pg.wait_for_timeout(8000)
    r=pg.evaluate("""()=>{ var T=planTasks(true), out={}, tot={}, who='Dalia';
      ['mgr','morning','rec','office','evening'].forEach(function(sec){ T[sec].forEach(function(t){ var g=(t.grp&&t.grp[0])||'other', st=planState(t); if(st==='snz') return; var o=planPerfOwner(t,g);
        var x=tot[o]||(tot[o]={tot:0,done:0}); x.tot++; if(st==='done') x.done++;
        if(o!==who) return; var k=g+' | '+(PLAN_GT[g]||['',''])[1].slice(0,55), q=out[k]||(out[k]={tot:0,sys:0,man:0,open:0});
        q.tot++; if(st==='done'){ if(planHow(t)==='sys') q.sys++; else q.man++; } else q.open++; }); });
      return {today:ALERTS_DATA.today, tot:tot, dalia:out, sum:(PLAN_SUMS[ALERTS_DATA.today]||{}).sec||null}; }""")
    print("DAY", r["today"]); print("ALL", json.dumps(r["tot"],ensure_ascii=False)); print("PLANSUM", json.dumps(r["sum"],ensure_ascii=False))
    for k,v in sorted(r["dalia"].items(), key=lambda x:-x[1]["open"]): print(f"{v['open']:4} open | {v['tot']:4} tot | sys {v['sys']:3} man {v['man']:3} | {k}")
    b.close()
