# 🔍 قراءة فقط: بيفتح صفحة المرتبات (fin.html) في متصفح من غير شاشة، ويحسب شهر بنفس كود الصفحة، ويرجّع النتيجة متشفّرة لجلسة Claude.
# الأمر بييجي متشفّر في data/prl_view.enc (نفس مفتاح قناة prl_cmd). أي طلب كتابة للشيت بيتقفل — الصفحة ما تقدرش تعدّل حاجة.
import json, os, sys
os.environ.setdefault("SHEET_URL", ""); os.environ.setdefault("SHEET_KEY", "")
from prl_cmd import open_box, seal_to, PASS, URL, KEY
from playwright.sync_api import sync_playwright

def main():
    cmd = open_box(json.load(open("data/prl_view.enc"))); ym = cmd["ym"]
    root = os.path.abspath("."); blocked = [0]
    with sync_playwright() as p:
        try: b = p.chromium.launch(channel="chrome")
        except Exception: b = p.chromium.launch()
        pg = b.new_page(timezone_id="Africa/Cairo")   # same clock as the office browsers
        pg.add_init_script("try{localStorage.setItem('bf_sheet_cfg', %s)}catch(e){}" % json.dumps(json.dumps({"url": URL, "key": KEY})))
        def route(r):
            u = r.request.url
            if u.startswith(URL) and r.request.method == "POST":
                try: act = json.loads(r.request.post_data or "{}").get("action")
                except Exception: act = None
                if act != "get": blocked[0] += 1; return r.abort()
            if "alerts.json" in u and os.path.exists(os.path.join(root, "alerts.json")):
                return r.fulfill(path=os.path.join(root, "alerts.json"), content_type="application/json")
            if "raw.githubusercontent.com" in u and "/data/" in u:
                f = os.path.join(root, "data", u.split("/data/")[-1].split("?")[0])
                if os.path.exists(f): return r.fulfill(path=f, content_type="application/json")
            return r.continue_()
        pg.route("**/*", route)
        pg.goto("file://" + os.path.join(root, "fin.html"), wait_until="domcontentloaded", timeout=60000)
        pg.fill("#pw", PASS); pg.click("#unlockBtn")
        pg.wait_for_function("()=>typeof RAW!=='undefined'&&RAW", timeout=180000)
        pg.evaluate("pw=>prlKeyInit(pw)", PASS)
        pg.wait_for_function("()=>PRL.keyOk||String(PRL.keySt||'').startsWith('err')", timeout=120000)
        pg.evaluate("()=>{S.tab='prl';return prlLoad(true)}")
        pg.wait_for_function("()=>PRL.loaded&&PRL.cfg", timeout=240000)
        res = pg.evaluate("""ym=>{const P=prlCompute(ym);const pv=PRL.mons[prlAddM(ym,-1)]||{};
          return {ym, emps:P.emps.map(x=>({name:x.name,job:x.job,grand:Math.round(x.grand),parts:Object.fromEntries(Object.entries(PP.breakdown(x)).map(([k,v])=>[k,Math.round(v)])),
            bonusDays:x.bonusDays||0,bonusCash:x.bonusCash||0,bonusNote:(x.notes&&x.notes.bonus)||'',attDays:x.attDays,ut:x.ut,lateDays:x.lateDays||0,penDays:x.penDays||0,loan:x.loan||0,lateDbl:!!(x.lateList&&x.lateList.doubled),punch:x.punch||null,shiftCost:Math.round(x.shiftCost||0),sess:Object.fromEntries(Object.entries((x.D&&x.D.sessions)||{}).map(([k,v])=>[k,v.n])),fileReq:x.fileReq||0,fileDone:x.fileDone||0,docErr:(x.docErrors||[]).length,delays:x.delays||0,autoPen:(x.notes&&x.notes.autoPen)||'',ded:(x.notes&&x.notes.ded)||'',commitOk:!!(x.D&&x.D.kpi&&x.D.kpi.commit),penalties:(x.penalties||[]).filter(p=>!p.off).map(p=>[p.violation,p.penalty,p.days||0,p.cash||0]),basic:x.basic,annual:x.annual,perf:(P.perf&&P.perf[x.name])||null,kd:x.job==='Secretary'&&x.D?{k:Object.fromEntries(['commit','eff','rev','revB','planPct','planB','planFlat','resp','time','res'].map(k=>[k,x.D.kpi&&x.D.kpi[k]])),t:Object.fromEntries(Object.entries(x.D.targets||{}).map(([k,t])=>[k,[t.curr,t.ach,Math.round(t.pct*100),t.bonus]]))}:null,lateLog:(x.lateLog||[]).map(l=>({d:l.date,m:l.min,a:l.act,days:Math.round((l.days||0)*1000)/1000,lab:PP.lateAct(l)}))})),
            prev:(pv.snap&&pv.snap.emps)||null,fz:P.fz?{total:Math.round(P.fz.total||P.fz.emps.reduce((a,e)=>a+(e.total||0),0)),loanFz:Math.round(P.fz.emps.reduce((a,e)=>a+(e.loanFz||0),0)),emps:P.fz.emps.map(e=>({name:e.name,mode:e.mode,fz:e.fz,hr:e.hr,total:Math.round(e.total||0),loanFz:Math.round(e.loanFz||0),hv:Math.round(e.hv||0),s2:Math.round(e.s2||0)}))}:null}}""", ym)
        if cmd.get("emp"):
            res["detail"] = pg.evaluate("""([ym,n])=>{const P=prlCompute(ym);const x=P.emps.find(e=>e.name===n);const M=PRL.mons[ym]||{};
              return {trk:(x.trk&&x.trk.codes)||{},att:x.att.map(r=>({d:r.date,k:r.kind,l:r.label,in:r.in,out:r.out,w:r.worked,h:r.hours,np:!!r.noPunch,s:r.sess,paid:r.paid,note:r.note})),
                ov:(M.dayOverrides||[]).filter(o=>o.emp===n),req:((M.req&&M.req.rows)||[]).filter(r=>JSON.stringify(r).includes(n.split(' ')[0])||JSON.stringify(r).includes('مريم')).slice(0,40),
                notes:x.notes||{}}}""", [ym, cmd["emp"]])
        if cmd.get("payto"):   # salary-transfer requests from the HR requests app (read only): who asked, how, when — the account is cut to its last 3 digits
            res["payto"] = pg.evaluate("""async()=>{let d=await prlGetJ(REQ_URL,{action:'getAll'});if(!(d&&d.requests&&d.requests.length))d=await prlGetJ(REQ_URL,{action:'getData'});const R=(d&&d.requests)||[];
              const types={};R.forEach(r=>{const t=String(r._type||'');types[t]=(types[t]||0)+1});
              const T=R.filter(r=>/تحويل/.test(String(r._type||'')));const res=PE.makeResolver(PRL.cfg);
              return {types,rows:T.map(r=>{const o={};for(const [k,v] of Object.entries(r)){if(k[0]==='_')continue;const sv=String(v??'');o[k]=/الرقم|الاكونت|الحساب|رقم/.test(k)?'…'+sv.replace(/\D/g,'').slice(-3):sv.slice(0,60)}let emp=null;try{emp=res(o[Object.keys(o).find(k=>/اسم/.test(k))]||'')}catch(e){}return {emp,...o}})}}""")
        if cmd.get("tool"):   # the payroll tool tab (its own copy of the calculation) — same month, per employee
            try:
                pg.evaluate("ym=>{PRL.ym=ym;PRL.sub='tool';S.tab='prl';render()}", ym)
                fr = None
                for _ in range(120):
                    fr = next((f for f in pg.frames if "prl_tool.html" in f.url), None)
                    if fr:
                        try:
                            if fr.evaluate("()=>!!(typeof S!=='undefined'&&S.ym&&S.mon&&S.mon[S.ym]&&Object.keys(S.src||{}).length)"): break
                        except Exception: pass
                    pg.wait_for_timeout(1000)
                res["tool"] = fr.evaluate("""ym=>{if(S.ym!==ym){S.ym=ym;S.P=null;subSrc()}S.P=null;const P=compute();return {ym:S.ym,emps:P.emps.map(x=>({name:x.name,grand:Math.round(x.grand*100)/100,loan:x.loan||0,parts:Object.fromEntries(Object.entries(PP.breakdown(x)).map(([k,v])=>[k,Math.round(v)]))}))}}""", ym)
            except Exception as e:
                res["tool"] = {"error": str(e)[:300]}
        b.close()
    res["blockedWrites"] = blocked[0]
    print("RESULT: ok,", len(res["emps"]), "employees, blocked writes:", blocked[0])
    print("REPLY:" + json.dumps(seal_to(cmd["reply"], res)))

try:
    main()
except Exception as e:
    print("RESULT: failed —", type(e).__name__, str(e)[:160]); sys.exit(1)
