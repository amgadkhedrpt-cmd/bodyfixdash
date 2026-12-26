"""تفاصيل مهام «📵 فايتة» المفتوحة (رقم + محاولات الرجوع) — الرد متشفّر لمفتاح جلسة Claude بس (السجل العام: أعداد بس)."""
import os, json, asyncio
from playwright.async_api import async_playwright
from prl_cmd import open_box, seal_to
CFG = json.dumps({"url": os.environ["SHEET_URL"], "key": os.environ["SHEET_KEY"]})
CMD = open_box(json.loads(os.environ["MQ_BOX"]))
async def main():
    async with async_playwright() as pw:
        try: b = await pw.chromium.launch(channel="chrome", args=["--no-sandbox"])
        except Exception: b = await pw.chromium.launch(args=["--no-sandbox"])
        p = await b.new_page()
        await p.add_init_script(f"localStorage.setItem('bf_sheet_cfg', {json.dumps(CFG)}); localStorage.setItem('bf_branch','haram');")
        await p.goto("https://amgadkhedrpt-cmd.github.io/bodyfixdash/?probe=" + str(os.getpid()), wait_until="domcontentloaded")
        await p.wait_for_timeout(8000)
        await p.evaluate("()=>{const bt=[...document.querySelectorAll('button.tab')].find(x=>x.textContent.includes('خطة اليوم')); if(bt) sw('plan',bt)}")
        for i in range(12):
            await p.wait_for_timeout(5000)
            if await p.evaluate("()=>!!(typeof MC!=='undefined'&&MC.calls&&MC.calls.length)"): break
        if CMD.get("mode") == "lines":   # 📊 تحليل عام لكل خط: أعداد بس (وارد/اترد/فايت/صادر) لكل يوم وساعة — الرد متشفّر
            r = await p.evaluate("""(A)=>{ const S={}, seen={};
              (MC.calls||[]).forEach(c=>{ const d=cfDay(c.t); if(d<A.from||d>A.to) return; const h=new Date(c.t).getUTCHours(), ln=c.ln||'?';
                const L=S[ln]=S[ln]||{days:{},hrs:{},durIn:0,nIn:0,durOut:0,nOutA:0,ph:{}}, D=L.days[d]=L.days[d]||[0,0,0,0,0,0], H=L.hrs[h]=L.hrs[h]||[0,0,0,0];
                const talk=(c.dur||0)>0;
                if(c.ty==='out'){ D[3]++; H[2]++; if(talk){ D[4]++; L.durOut+=c.dur; L.nOutA++; } }
                else { D[0]++; H[0]++; if(c.ty==='miss'||!talk){ D[2]++; H[1]++; } else { D[1]++; H[3]++; L.durIn+=c.dur; L.nIn++; }
                  const k=ln+'|'+d+'|'+c.ph; if(!seen[k]){ seen[k]=1; D[5]++; } L.ph[c.ph]=(L.ph[c.ph]||0)+1; } });
              Object.keys(S).forEach(ln=>{ const L=S[ln], P=Object.keys(L.ph); L.uniq=P.length; L.uniqPt=P.filter(p=>!!mcName(p)).length; delete L.ph; });
              return {today:ALERTS_DATA.today, S, lines:MC.lines}; }""", {"from": CMD.get("from", ""), "to": CMD.get("to", "9999")})
            await b.close()
            print("RESULT: ok — lines")
            print("REPLY:" + json.dumps(seal_to(CMD["reply"], r)))
            return
        if CMD.get("mode") == "audit":   # 🔍 audit المكالمات الفايتة لفترة: كل مكالمة فايتة + رجعنالها إمتى ومين (الرد متشفّر)
            r = await p.evaluate("""(A)=>{ mcEp(); const out=[], iso=t=>t==null?null:new Date(t).toISOString().slice(0,16), td=ALERTS_DATA.today;
              const own=(ln,h,old)=>{ const L=(MC.lines||{})[ln]||{}, br=L.br||'BODYFIX Center'; let rk=''; try{ rk=CS.roleAt(L,br,h,old); }catch(e){} return [br, rk, planNormName((PLAN_ROLES[br]||{})[rk]||'')]; };
              (MC.ep||[]).forEach(e=>{ if(e.s!=='miss'||String(e.ph).length<9) return; const d=cfDay(e.t0); if(d<A.from||d>A.to) return;
                const h=new Date(e.t0).getUTCHours(), o=own(e.ln,h,d<td), pt=mcPt(e.ph), bk=mcBooked(e), came=mcCame(pt,e.t0)?pt.last:'';
                const outs=(MC.calls||[]).filter(c=>c.ph===e.ph&&c.ty==='out'&&c.t>=e.t0&&(e.tC==null||c.t<=e.tC)).sort((a,b)=>a.t-b.t)
                  .map(c=>{ const oo=own(c.ln,new Date(c.t).getUTCHours(),cfDay(c.t)<td); return [iso(c.t),c.ln,Math.round(c.dur||0),oo[2]]; });
                const ins=(MC.calls||[]).filter(c=>c.ph===e.ph&&c.ty!=='out'&&c.t>e.t0&&(e.tC==null||c.t<=e.tC)).map(c=>[iso(c.t),c.ty,Math.round(c.dur||0)]);
                let tr={}; try{ tr=mcTries(e,td); }catch(x){}
                out.push({d, t0:iso(e.t0), h, ln:e.ln, br:o[0], role:o[1], owner:o[2], pt:!!mcName(e.ph), tC:iso(e.tC), how:e.how||'', alt:!!e._alt,
                  bk:bk?bk.d:'', came, outs, ins, tr:{n:tr.n, nd:tr.nd, end:!!tr.end, gone:!!tr.gone}, np:!!PLAN_ST['mcnp|'+e.ph]}); });
              return {today:td, n:out.length, rows:out, lines:Object.keys(MC.lines||{})}; }""", {"from": CMD.get("from", ""), "to": CMD.get("to", "9999")})
            await b.close()
            print(f"RESULT: ok — {r.get('n')} rows")
            print("REPLY:" + json.dumps(seal_to(CMD["reply"], r)))
            return
        r = await p.evaluate("""()=>{ try{ planRender(); }catch(e){}
          const T=planTasks(true), out=[], iso=t=>t==null?null:new Date(t).toISOString().slice(0,16);
          mcEp();
          for(const s in T) T[s].forEach(t=>{ const g=(t.grp||[])[0]; if(g!=='mcall') return;
            const K=String(t.key).split('|'), d=K[3], P=K[2], e=(MC.ep||[]).find(x=>x.s==='miss'&&x.ph===P&&x.ln===K[1]&&cfDay(x.t0)===d)||{};
            const after=(MC.calls||[]).filter(c=>c.ph===P&&e.t0!=null&&c.t>=e.t0).sort((a,b)=>a.t-b.t).map(c=>[iso(c.t),c.ty,Math.round(c.dur||0),c.ln]);
            const before=(MC.calls||[]).filter(c=>c.ph===P&&e.t0!=null&&c.t<e.t0).length;
            const pt=mcPt(P), tr=e.t0!=null?mcTries(e,ALERTS_DATA.today):{};
            out.push({ph:t.phone,name:mcName(P)||'',ep:!!e.t0,tC:iso(e.tC),br:t.br,ln:t.line,owner:planOwner(t,g),state:planState(t),sys:t.sys||'',day:d,t0:iso(e.t0),after,before,last:pt.last||'',tries:{n:tr.n,nd:tr.nd,full:(tr.full||[]).length},st:(PLAN_ST[t.key]||{})}); });
          return {today:ALERTS_DATA&&ALERTS_DATA.today, n:out.length, rows:out}; }""")
        await b.close()
    print(f"RESULT: ok — {r.get('n')} rows")
    print("REPLY:" + json.dumps(seal_to(CMD["reply"], r)))
asyncio.run(main())
