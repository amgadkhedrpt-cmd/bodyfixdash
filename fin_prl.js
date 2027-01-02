// BODYFIX — «🧾 حساب المرتبات»: نفس معادلات أداة المرتبات (prl_engine.js) بس المدخلات بتيجي لوحدها من السحب المشفّر:
// البصمة، المواعيد + المساعد، خطوات العمليات (الملفات والتغذية)، الـ Encounters، الجزاءات من الملاحظات، السلف من المصروفات،
// شيت الغيابات وطلبات الإجازات (من نفس السكريبتات بتاعة الداشبورد)، وأخطاء الكومبليت (اللقطة الليلية أو ملفات بترفعها).
// الإعدادات والمرتبات بتتحفظ مشفّرة بنفس باسورد الصفحة في شيت التحصيل (مسار prl/…) — مش في شيت الطلبات عشان الداشبورد يفضل خفيف.
// قفل الشهر: بيثبّت الأرقام والقواعد وبروفايل كل موظف وقتها؛ أي تعديل بعد كده في Medicolize ما بيأثرش لحد ما تفتحه بإيدك.

// 🔑 أدوات التشفير بتاعة المرتبات جوه الملف ده نفسه — نفس اللي في fin_nut.js بالظبط (نفس الباسورد ونفس المفتاح)، علشان المرتبات تفتح حتى لو الملف التاني ما اتحمّلش
const PRL_REQ='https://script.google.com/macros/s/AKfycbzy1UbUmQmVOLnrgP69vALV_RH8VlejQ5Npo9a9xS1u9Hhz5oRiPKF7GIgSVYAxCp_m/exec';
const prlU8b64=u=>{let s='';for(let i=0;i<u.length;i+=8192)s+=String.fromCharCode(...u.subarray(i,i+8192));return btoa(s)};
async function prlKdf(pw,salt){const base=await crypto.subtle.importKey('raw',new TextEncoder().encode(pw),'PBKDF2',false,['deriveKey']);
  return crypto.subtle.deriveKey({name:'PBKDF2',hash:'SHA-256',salt:b64(salt),iterations:250000},base,{name:'AES-GCM',length:256},true,['encrypt','decrypt'])}
async function prlGz(str){const s=new Blob([new TextEncoder().encode(str)]).stream().pipeThrough(new CompressionStream('gzip'));return new Uint8Array(await new Response(s).arrayBuffer())}
async function prlUngz(u){const s=new Blob([u]).stream().pipeThrough(new DecompressionStream('gzip'));return await new Response(s).text()}
const prlToday=()=>new Date().toLocaleString('sv-SE',{timeZone:'Africa/Cairo'}).slice(0,10);

'use strict';
const PRL={st:'',busy:false,loaded:false,cfg:null,mons:{},ym:'',sub:'tool',P:null,Pym:'',dirty:false,emp:null,ext:{},pend:{},hist:null};
const PRL_FROM='2026-10';
const PRL_ST={COMPLETED:'Completed',CANCELED:'Canceled',CANCELLED:'Canceled',NOSHOW:'No Show',NO_SHOW:'No Show',WAITING:'Waiting',CONFIRMED:'Confirmed',OPEN:'Open',NOTE:'Note',PLANNED:'Planned',REJECTED:'Rejected',CHECKEDIN:'Checked In',INPROGRESS:'In Progress'};
const prlSt=s=>PRL_ST[String(s||'').toUpperCase().replace(/[\s_]/g,'')]||PRL_ST[String(s||'').toUpperCase()]||String(s||'');
const PRL_TZ={};
function prlLoc(v){if(v==null||v==='')return '';const s=String(v);let c=PRL_TZ[s];if(c===undefined){const d=new Date(s);c=PRL_TZ[s]=isNaN(d)?'':d.toLocaleString('sv-SE',{timeZone:'Africa/Cairo',hour12:false}).replace('T',' ').slice(0,19)}return c}
const prlYm=v=>prlLoc(v).slice(0,7);
const prlAddM=(k,n)=>shiftK(k,n);

// ---------------- storage: encrypted docs in the collection sheet ----------------
function prlSheet(){try{const c=JSON.parse(localStorage.getItem('bf_sheet_cfg')||'null');return c&&c.url&&c.key?c:null}catch(e){return null}}
// every call has a time limit (a hung request on a weak connection used to leave the tab on «بيحمّل» forever); reads retry
async function prlCall(body){const c=prlSheet();if(!c)throw new Error('nosheet');const tries=body.action==='get'?3:1;let last;
  for(let t=0;t<tries;t++){const ac=new AbortController(),tm=setTimeout(()=>ac.abort(),body.action==='get'?25000:60000);
    try{const r=await fetch(c.url,{method:'POST',headers:{'Content-Type':'text/plain;charset=utf-8'},body:JSON.stringify(Object.assign({},body,{key:c.key})),signal:ac.signal});const j=await r.json();
      if(j&&j.error)throw new Error(j.error);return j}
    catch(e){last=e.name==='AbortError'?new Error('الشيت ما ردّش (النت ضعيف؟)'):e;if(t<tries-1)await new Promise(r=>setTimeout(r,1000*(t+1)))}
    finally{clearTimeout(tm)}}
  throw last}
const prlDoc=j=>{let d=j&&j.doc;if(d&&d.data&&typeof d.data==='object'&&!('s' in d)&&!('n' in d))d=d.data;return d||null};
async function prlGet(name){const m=prlDoc(await prlCall({action:'get',path:'prl/m/'+name}));if(!m||!m.n)return null;
  const parts=await Promise.all(Array.from({length:m.n},(_,i)=>prlCall({action:'get',path:`prl/c/${name}/${m.slot}/${i}`}).then(j=>(prlDoc(j)||{}).s||'')));
  const ct=parts.join('');if(ct.length!==m.len)throw new Error('partial '+name);
  const pt=await crypto.subtle.decrypt({name:'AES-GCM',iv:b64(m.iv)},PRL.key,b64(ct));const js=await prlUngz(new Uint8Array(pt));(PRL.known=PRL.known||{})[name]=m.at;(PRL.fp=PRL.fp||{})[name]=prlFp(js);return Object.assign(JSON.parse(js),{_slot:m.slot,_at:m.at})}
function prlFp(t){let h=5381;for(let i=0;i<t.length;i++)h=((h<<5)+h+t.charCodeAt(i))|0;return t.length+':'+h}
// one save at a time: two overlapping saves of the same month once left the card from one and the pieces from the other (Nov, 1/12)
function prlPut(name,obj,say){const run=()=>prlPut0(name,obj,say);const p=(PRL.saveQ||Promise.resolve()).then(run,run);PRL.saveQ=p.catch(()=>{});return p}
async function prlPut0(name,obj,say){if(!PRL.keyOk)throw new Error('المفتاح مش متأكد منه — الحفظ موقوف');
  // a month that didn't load fully must never be saved: the page would write an almost-empty month over the real one
  if((PRL.badDocs||[]).includes(name)){alert('بيانات الشهر ده ما اتحمّلتش كاملة، فالحفظ اتمنع عشان ما يمسحش حاجة. اعمل تحديث للصفحة وجرّب تاني.');throw new Error('doc not loaded: '+name)}const cur=prlDoc(await prlCall({action:'get',path:'prl/m/'+name}));
  // saved from somewhere else (Claude, another tab or device) after this page read it → don't write over it
  const mine=(PRL.known||{})[name]!==undefined?PRL.known[name]:obj._at;if(cur&&cur.n&&cur.at!==mine){const myFp=(PRL.fp||{})[name];let same=false;try{const sv=await prlGet(name);if(sv){delete sv._slot;delete sv._at}same=!!myFp&&PRL.fp[name]===myFp}catch(e){}if(!same){PRL.badDocs=[...new Set([...(PRL.badDocs||[]),name])];const tt=v=>{try{return new Date(v).toLocaleTimeString('ar-EG',{hour:'numeric',minute:'2-digit',second:'2-digit'})}catch(e){return v}};alert('البيانات دي اتعدّلت من مكان تاني بعد ما فتحت الصفحة، فالحفظ اتمنع عشان ما يمسحش التعديل ده. اعمل تحديث للصفحة وبعدين عدّل.\n('+name+' · آخر حفظ على السيرفر '+tt(cur.at)+' · الصفحة كانت فاكرة '+tt(mine)+')');throw new Error('conflict: '+name)}PRL.known[name]=cur.at}
  const o=Object.assign({},obj);const slot=cur&&cur.slot==='A'?'B':'A';delete o._slot;delete o._at;
  const iv=crypto.getRandomValues(new Uint8Array(12));const s=prlU8b64(new Uint8Array(await crypto.subtle.encrypt({name:'AES-GCM',iv},PRL.key,await prlGz(JSON.stringify(o)))));
  const CH=40000,n=Math.max(1,Math.ceil(s.length/CH)),items=Array.from({length:n},(_,i)=>({path:`prl/c/${name}/${slot}/${i}`,data:{s:s.slice(i*CH,(i+1)*CH)}}));
  for(let i=0;i<items.length;i+=6){if(say)say(`بيحفظ… ${Math.min(i+6,items.length)}/${items.length}`);await prlCall({action:'batch',items:items.slice(i,i+6)})}
  const at=new Date().toISOString();await prlCall({action:'batch',items:[{path:'prl/m/'+name,data:{v:1,slot,n,len:s.length,iv:prlU8b64(iv),at}}]});
  // read it back: the card must be ours and the pieces must add up — otherwise say so now, not next time it's opened
  const chk=prlDoc(await prlCall({action:'get',path:'prl/m/'+name}))||{};const got=(await Promise.all(items.map(x=>prlCall({action:'get',path:x.path}).then(j=>((prlDoc(j)||{}).s||'').length)))).reduce((a,b)=>a+b,0);
  if(chk.at!==at||got!==s.length){PRL.badDocs=[...new Set([...(PRL.badDocs||[]),name])];alert('الحفظ ما اكتملش صح ('+name+'). ما تعدّلش حاجة تانية وكلّم Claude.');throw new Error('verify failed: '+name)}
  (PRL.known=PRL.known||{})[name]=at;(PRL.fp=PRL.fp||{})[name]=prlFp(JSON.stringify(o));obj._slot=slot;obj._at=at;return true}
// own key (PBKDF2 of the page password + a salt kept in the collection sheet) — doesn't wait for the requests store
// does this key open the stored data? (no data yet = any key is fine)
async function prlKeyOk(key){const m=prlDoc(await prlCall({action:'get',path:'prl/m/idx'}));if(!m||!m.n)return 'empty';
  try{const parts=await Promise.all(Array.from({length:m.n},(_,i)=>prlCall({action:'get',path:`prl/c/idx/${m.slot}/${i}`}).then(j=>(prlDoc(j)||{}).s||'')));
    await crypto.subtle.decrypt({name:'AES-GCM',iv:b64(m.iv)},key,b64(parts.join('')));return 'ok'}catch(e){return 'bad'}}
async function prlKeyInit(pw,saved){PRL.keyBusy=true;PRL.keySt='';PRL.keyOk=false;try{if(!prlSheet()){PRL.keySt='nosheet';return}
    let m=null;for(let t=0;t<3&&!m;t++){try{m=prlDoc(await prlCall({action:'get',path:'prl/m/salt'}))}catch(e){if(t===2)throw e}if(!m)await new Promise(r=>setTimeout(r,800))}
    let salt=m&&m.salt;const imp=k=>crypto.subtle.importKey('raw',b64(k),{name:'AES-GCM'},true,['encrypt','decrypt']);
    let ss={};try{ss=Object.assign({},saved||{},JSON.parse(sessionStorage.getItem('fin_k')||'null')||{})}catch(e){}
    if(!salt){   // never make a new salt while payroll data exists — that would lock it forever
      const im=prlDoc(await prlCall({action:'get',path:'prl/m/idx'}));
      if(im&&im.n){PRL.keySt='err:مفتاح المرتبات مش لاقيه في الشيت — ما تعدّلش حاجة وكلّم Claude';return}
      if(!pw){PRL.keySt='lock';return}salt=prlU8b64(crypto.getRandomValues(new Uint8Array(16)));await prlCall({action:'batch',items:[{path:'prl/m/salt',data:{salt,at:new Date().toISOString()}}]})}
    if(ss['prl:'+salt])PRL.key=await imp(ss['prl:'+salt]);else if(pw)PRL.key=await prlKdf(pw,salt);else{PRL.keySt='lock';return}
    let ok=await prlKeyOk(PRL.key);
    if(ok==='bad'){   // the salt in the sheet got replaced: try keys this browser still remembers, and put the right salt back
      for(const [k,v] of Object.entries(ss)){if(!k.startsWith('prl:')||k==='prl:'+salt)continue;try{const kk=await imp(v);if(await prlKeyOk(kk)==='ok'){
        await prlCall({action:'batch',items:[{path:'prl/m/salt',data:{salt:k.slice(4),at:new Date().toISOString(),restored:true}}]});salt=k.slice(4);PRL.key=kk;ok='ok';break}}catch(e){}}}
    if(ok==='bad'){PRL.key=null;PRL.keySt='err:مفتاح المرتبات مش بيفتح البيانات — ما تعدّلش حاجة وكلّم Claude';return}
    PRL.keyOk=true;
    try{const k=JSON.parse(sessionStorage.getItem('fin_k')||'null')||{};k['prl:'+salt]=prlU8b64(new Uint8Array(await crypto.subtle.exportKey('raw',PRL.key)));sessionStorage.setItem('fin_k',JSON.stringify(k))}catch(e){}
    try{const L=JSON.parse(localStorage.getItem('prl_kb')||'{}');L[salt]=1;localStorage.setItem('prl_kb',JSON.stringify(L))}catch(e){}}
  catch(e){PRL.keySt='err:'+(e.message||e)}finally{PRL.keyBusy=false;if(S.tab==='prl')render()}}
async function prlLoad(force){
  if(PRL.busy||(PRL.loaded&&!force))return;
  if(!prlSheet()){PRL.st='nosheet';return}
  if(!PRL.key){PRL.st=PRL.keySt||'بيجهّز مفتاح التشفير…';if(!PRL.keySt||PRL.keyBusy)setTimeout(()=>{if(S.tab==='prl'&&!PRL.loaded)render()},1200);return}
  PRL.busy=true;PRL.st='بيحمّل إعدادات المرتبات…';
  const say=t=>{PRL.st='بيحمّل إعدادات المرتبات… '+t;const el=document.getElementById('prlLoadSt');if(el)el.textContent=PRL.st};
  try{say('(الفهرس)');const idx=await prlGet('idx');PRL.idx=idx||{mons:[],_slot:null};say('(الموظفين)');PRL.cfg=idx?await prlGet('cfg'):null;
    const ms=(PRL.idx.mons||[]);let dn=0;say(`(الشهور 0/${ms.length})`);
    const tryGet=async m=>{let last;for(let t=0;t<3;t++){try{return await prlGet('mon-'+m)}catch(e){last=e;await new Promise(r=>setTimeout(r,1500*(t+1)))}}return {_err:String(last&&last.message||last)}};   // a read during a save can come back partial: retry before giving up
    const docs=[];for(let i=0;i<ms.length;i+=2){const part=await Promise.all(ms.slice(i,i+2).map(tryGet));docs.push(...part);dn+=part.length;say(`(الشهور ${dn}/${ms.length})`)}
    PRL.badDocs=ms.filter((m,i)=>!docs[i]||docs[i]._err).map(m=>'mon-'+m);if(PRL.badDocs.length)setTimeout(()=>alert('شهر '+PRL.badDocs.map(x=>x.slice(4)).join('، ')+' ما اتحمّلش كامل. اعمل تحديث للصفحة قبل أي تعديل.'),50);
    PRL.mons={};ms.forEach((m,i)=>{if(docs[i]&&!docs[i]._err)PRL.mons[m]=docs[i]});
    try{say('(أداء الدكاترة)');const ac=new AbortController(),tm=setTimeout(()=>ac.abort(),20000);const aj=await (await fetch('alerts.json?t='+Date.now(),{cache:'no-store',signal:ac.signal})).json();clearTimeout(tm);window.PRL_DOCPERF=((aj||{}).doc_perf||{}).docs||null;window.PRL_DOCPERF_M=(aj||{}).doc_perf_months||{}}catch(e){console.warn('doc_perf',e)}
    PRL.loaded=true;PRL.st=PRL.cfg?'':'empty';setTimeout(prlAutoIn,500)}
  catch(e){PRL.st='ما قدرتش أحمّل إعدادات المرتبات ('+esc(e.message||e)+') — جرّب تاني.'}
  finally{PRL.busy=false;if(S.tab==='prl')render()}}
async function prlSaveMon(ym,btn,quiet){const M=PRL.mons[ym];if(!M)return;const old=btn?btn.textContent:'';if(btn)btn.disabled=true;
  try{await prlPut('mon-'+ym,M,t=>{if(btn)btn.textContent=t});if(!(PRL.idx.mons||[]).includes(ym)){PRL.idx.mons=[...(PRL.idx.mons||[]),ym].sort();await prlPut('idx',PRL.idx)}
    PRL.dirty=false;if(btn){btn.textContent='✓ اتحفظ';setTimeout(()=>{btn.disabled=false;btn.textContent=old},1400)}return true}
  catch(e){if(quiet)throw e;alert('ما اتحفظش: '+(e.message||e));if(btn){btn.disabled=false;btn.textContent=old}return false}}
async function prlSaveCfg(btn,quiet){const old=btn?btn.textContent:'';if(btn)btn.disabled=true;
  try{await prlPut('cfg',PRL.cfg,t=>{if(btn)btn.textContent=t});if(!PRL.idx._slot&&!(PRL.idx.mons||[]).length)await prlPut('idx',PRL.idx);if(btn){btn.textContent='✓ اتحفظ';setTimeout(()=>{btn.disabled=false;btn.textContent=old},1400)}return true}
  catch(e){if(quiet)throw e;alert('ما اتحفظش: '+(e.message||e));if(btn){btn.disabled=false;btn.textContent=old}return false}}

// ---------------- inputs from the synced data ----------------
const prlT=(kind,b,ym)=>{const t=((((RAW||{}).kinds||{})[kind]||{})[b]||{})[ym];return t&&t.rows?t:null};
const prlObj=t=>{const c=t.cols;return t.rows.map(r=>{const o={};for(let i=0;i<c.length;i++)o[c[i]]=r[i];return o})};
const PRL_BR=()=>Object.fromEntries(Object.entries((RAW&&RAW.branches)||{}).map(([k,v])=>[k,v.name||k]));
const PRL_FILE=/^ج\s*ع\s*ط\s*\d+$|^جلسه علاج طبيعي$/;
const prlN=s=>String(s||'').replace(/[إأآ]/g,'ا').replace(/ة/g,'ه').replace(/ى/g,'ي').replace(/\s+/g,' ').trim();
function prlData(ym,M){
  const BR=PRL_BR(),out={appointments:[],attendance:[],operations:[],encounters:[],notes:[],loans:[],nutpay:[],tracker:[],docerr:[]},T=RAW.types||(typeof TYPE_MAP!=='undefined'?TYPE_MAP:{}),info={};
  // closed month: ignore anything entered in Medicolize after the month was closed
  const AS=M&&M.asOf?M.asOf:null,ok=o=>!AS||!o.createdAt||String(o.createdAt)<=AS,okT=v=>!AS||!v||String(v)<=AS;
  // appointments (completed) + assistants
  for(const b of Object.keys(BR)){const t=prlT('apt',b,ym);if(!t)continue;const as={};const ta=prlT('pr_asst',b,ym);
    if(ta)for(const a of prlObj(ta))as[String(a.pid||'')+'|'+a.start]=a.assistants||'';
    for(const a of prlObj(t)){if(!ok(a)||prlSt(a.status)!=='Completed')continue;const st=prlLoc(a.start);if(st.slice(0,7)!==ym)continue;const pid=a['patient.referenceId']||'';
      out.appointments.push({Start:st,Status:'Completed',Type:T[a.type]||a.type||'',Doctor:a['doctor.name']||'',Branch:BR[b],'Patient ID':pid,Assistants:as[pid+'|'+a.start]||''})}}
  // fingerprint
  for(const b of Object.keys(((RAW.kinds||{}).att)||{})){const t=prlT('att',b,ym);if(!t)continue;
    for(const a of prlObj(t)){if(!ok(a))continue;const c=prlLoc(a.createdAt);if(c.slice(0,7)!==ym)continue;out.attendance.push({Created:c,Duration:a.duration,User:a['user.name']||'',Branch:a['branch.name']||'',Details:a.details||''})}}
  // operation steps: completed physio steps ended this month (files) · nutrition / slimming paid this month
  const po=((RAW.kinds||{}).pr_ops||{}).all||{};
  for(const t of Object.values(po))for(const o of prlObj(t)){const st=prlSt(o.status);
    if(st==='Completed'&&okT(o.end)&&PRL_FILE.test(prlN(o.name))&&prlYm(o.end)===ym)out.operations.push({Status:'Completed',Name:o.name,Doctor:o.doctor||'',End:prlLoc(o.end)});
    if(ym>=PRL_FROM&&o.paidAt&&okT(o.paidAt)&&prlYm(o.paidAt)===ym&&!PRL_FILE.test(prlN(o.name)))out.nutpay.push({Name:o.name,Doctor:o.doctor||'',Paid:o.paid,Total:o.total,Discount:o.discount,'Paid Date':prlLoc(o.paidAt),'Patient ID':o.pid||'',Branch:o.branch||'',Status:st})}
  info.opsMonths=Object.keys(po).length;
  // encounters (from a set month: only the ones the doctor wrote himself count)
  const self=(PRL.cfg&&PRL.cfg.rules&&PRL.cfg.rules.encSelfFrom)||'2026-11';let encOther=0;const encBy={};
  for(const b of Object.keys(BR)){const t=prlT('pr_enc',b,ym);if(!t)continue;for(const e of prlObj(t)){if(!ok(e))continue;if(ym>=self&&e.by&&e.doctor&&e.by!==e.doctor){encOther++;const q=encBy[e.doctor]=encBy[e.doctor]||{};q[e.by]=(q[e.by]||0)+1;if(!window.PRL_ENC_ALL)continue}out.encounters.push({Doctor:e.doctor||'','Created By':e.by||''})}}
  info.encOther=encOther;info.encBy=encBy;
  // penalty / bonus notes: this month and the next (a note written early next month about this month)
  const pn=((RAW.kinds||{}).pr_notes||{}).all||{};for(const k of [ym,prlAddM(ym,1)]){const t=pn[k];if(t&&t.rows)for(const n of prlObj(t))if(ok(n))out.notes.push({Details:n.details||'',Users:n.users||'',Created:prlLoc(n.createdAt)})}
  // loans: expense payments named «سلفه»
  for(const b of Object.keys(BR)){const t=prlT('exp',b,ym);if(!t)continue;for(const x of prlObj(t)){if(!ok(x))continue;const n=x['expense.name']||'';if(!/سلف/.test(n))continue;out.loans.push({Amount:x.amount,'Expense Info':n,Details:x.details||'',Refunded:x.refunded,Created:prlLoc(x.createdAt)})}}
  // absence sheet / leave requests / complete errors: saved with the month (auto-filled, or uploaded)
  out.tracker=((M&&M.trk&&M.trk.rows)||[]).map(r=>[r[0],r[1],r[2]]);
  if(M&&M.docerr&&M.docerr.files&&M.docerr.files.length)out.docerr=M.docerr.files;
  else{const t=(((RAW.kinds||{}).docerr||{}).all||{})[ym];if(t&&t.rows){const rows=prlObj(t).map(r=>Object.assign({},r,{'نوع الخطأ':r['الملحوظة']||r['نوع الخطأ']||''}));out.docerr=[{name:'اللقطة الليلية',rows}];info.docNightly=rows.length}}
  out._info=info;return out}

// ---------------- compute (same flow as the tool's compute()) ----------------
function prlCfgFor(ym){const M=PRL.mons[ym]||{};const base=M.status==='closed'&&M.cfgUsed?Object.assign({},PRL.cfg,M.cfgUsed):PRL.cfg;return Object.assign({},base,{leaves:M.leaves||[],dayOverrides:M.dayOverrides||[]})}
function prlPrevSnap(ym){const p=PRL.mons[prlAddM(ym,-1)];return p&&p.snap?p.snap:null}
function prlPrevNext(ym){const p=PRL.mons[prlAddM(ym,-1)];const M=PRL.mons[ym]||{};
  if(p&&p.snap&&p.snap.next)return p.snap.next;
  const o={};if(p&&p.inputs)for(const [n,I] of Object.entries(p.inputs)){const t={};for(const [k,v] of Object.entries(I))if(k.startsWith('n_'))t[k.slice(2)]=v;if(Object.keys(t).length)o[n]=t}
  return Object.keys(o).length?o:(M.prevNext||{})}
function prlCompute(ym){
  const M=PRL.mons[ym];if(!M)return null;const cfg=prlCfgFor(ym);const data=prlData(ym,M);
  const ps=prlPrevSnap(ym)||{};const pe=ps.emps||{};
  const prevLate=Object.fromEntries(Object.entries(pe).map(([n,e])=>[n,e.lateDays||0]));
  const prevLoans=M.prevLoans||Object.fromEntries(Object.entries(pe).filter(([,e])=>e.loanLeft).map(([n,e])=>[n,{left:e.loanLeft,inst:e.loanInst||0}]));
  const opts={ym,loanOff:M.loanOff||[],docErrFactor:M.docErrFactor,punchErrFactor:M.punchErrFactor,inputs:M.inputs||{},prevNext:prlPrevNext(ym),penaltyEdits:M.penaltyEdits||{},wsHeld:M.wsHeld,prevWs:PP.prevWsFind?PP.prevWsFind(ym,m=>{const Mm=PRL.mons[m];if(!Mm)return null;return {snap:Mm.snap||null,inputs:Mm.inputs||{},wsHeld:Mm.wsHeld}},cfg.employees):PP.prevWsMiss(prlAddM(ym,-1),prlPrevSnap(ym),(PRL.mons[prlAddM(ym,-1)]||{}).inputs,cfg.employees),prevLate,prevLoans};
  let P=PP.computePayroll(cfg,data,opts);const permInfo={};
  try{const R0=(M.req&&M.req.rows)||[];if(R0.length){const all=PRL_PR.suggest(P,R0,PE.makeResolver(cfg),cfg.rules).list;const sug=all.filter(s=>s.partial);let again=false;{const au=PRL_PR.autoPaid?PRL_PR.autoPaid(P,R0,PE.makeResolver(cfg),cfg.rules,M.dayOverrides||[]):[];if(au.length){cfg.dayOverrides=[...(cfg.dayOverrides||[]),...au];again=true}}
    if(sug.length){opts.reqExcuse=Object.fromEntries(sug.map(s=>[s.emp+'|'+s.date,({course:'كورس',exam:'امتحانات',sick:'مرضي'})[s.cat]+' (طلب إجازة)']));again=true}
    const maxH=(cfg.rules.att&&cfg.rules.att.permMaxHours)||2,PD=M.permDec||{},pex={},phr={},byE={};
    all.filter(s=>s.t==='P'&&!s.rej&&s.now!=='none'&&s.now!=='absent').forEach(s=>(byE[s.emp]=byE[s.emp]||[]).push(s));
    for(const [n,L] of Object.entries(byE)){const x=P.emps.find(e=>e.name===n);const lim=maxH*((x&&x.allow&&x.allow.f)||1);let used=0;
      for(const s of L.sort((a,b)=>a.date<b.date?-1:1)){const h=+s.req.h||0,k=n+'|'+s.date,dec=PD[k],within=used+h<=lim+1e-9,ok=dec==='ok'||(dec!=='no'&&within);used+=h;
        permInfo[k]={emp:n,date:s.date,h,pt:s.req.pt,ok,within,dec,lim,used};if((ok||dec==='hrs')&&s.req.pt==='in')pex[k]=h;if(dec==='hrs')phr[k]=h}}
    if(Object.keys(permInfo).length){opts.permExcuse=pex;opts.permInfo=permInfo;opts.permHrs=phr;again=true}
    if(again)P=PP.computePayroll(cfg,data,opts)}}catch(e){console.warn('prl req',e)}
  P.permInfo=permInfo;P.dataInfo=data._info;P.cfg=cfg;
  try{prlPayBr();P.fz=prlFz(P,cfg,data.appointments,M,ym)}catch(e){console.warn('prl fz',e);P.fz=null}
  try{P.perf=PP.performance(P,prlRet(cfg,ym),cfg.rules,{docs:(window.PRL_DOCPERF_M||{})[ym]||window.PRL_DOCPERF,docs3:window.PRL_DOCPERF,resolve:PE.makeResolver(cfg)})}catch(e){console.warn('prl perf',e);P.perf={}}
  return P}
// retention for the performance score: physio sessions history from the synced appointments (first visit ≈ registration)
function prlRet(cfg,ym){try{const hist=[],first={};const A=(D&&D.apt)||[];
    for(const a of A){if(a.st!=='Completed'||!/علاج طبيعي/.test(a.type||'')||/كشف/.test(a.type||'')||!a.pid)continue;hist.push({d:a.d,doc:a.doc,pid:a.pid});if(!first[a.pid]||a.d<first[a.pid])first[a.pid]=a.d}
    return PP.retention(cfg,hist,Object.entries(first).map(([id,c])=>({id,c})),ym,PE.makeResolver(cfg))}catch(e){return null}}
function prlGet1(ym){if(PRL.P&&PRL.Pym===ym&&!PRL.stale)return PRL.P;const M=PRL.mons[ym];
  if(M&&M.status==='closed'&&M.frozen){PRL.P=M.frozen;PRL.Pym=ym;PRL.stale=false;return PRL.P}
  PRL.P=prlCompute(ym);PRL.Pym=ym;PRL.stale=false;return PRL.P}

// ---------------- FIX ZONE split (the tool's fzCalc) ----------------
// patient → [[payment date, 'haram'|'dokki'], …] sorted — for home visits (their cost goes where the package money came in)
function prlPayBr(){try{if(typeof D==='undefined'||!D||!D.pay)return;if(window.PRL_PAYBR&&window._prlPayD===D)return;const M={};for(const p of D.pay){if(!p.pid||p.bal||!(p.amt>0))continue;(M[p.pid]=M[p.pid]||[]).push([p.d,p.b])}for(const k in M)M[k].sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0);window.PRL_PAYBR=M;window._prlPayD=D}catch(e){console.warn('prl paybr',e)}}
{const ds=PE.ds,FZ_RE=/FIX ZONE/i,HR_RE=/BODYFIX Center/i;const fmt=(x,d=0)=>x==null||isNaN(x)?'—':(x<0?'−':'')+Math.abs(x).toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d});
 const fm2=x=>fmt(x,x!=null&&Math.abs(x%1)>0.004?2:0);const pct=x=>x==null||!isFinite(x)?'—':Math.round(x*100)+'%';
function prlFz(P, cfg, apts, M, ym) {
  const resolve = PE.makeResolver(cfg); M = (M && M.fz) || {}; const ABS = M.abs || {};
  // 🏠 home visits go to the branch the patient's package money came into (د. أمجد 2/12): the patient's last payment on/before the visit (else the first after) · no payment found → Haram
  const PAYB = (window.PRL_PAYBR || (window.parent && window.parent !== window && window.parent.PRL_PAYBR)) || {}, isHome = a => /منزل/.test(String(a.Type || ''));
  const day = v => { const d = PE.toDate(v); return d ? ds(d) : '' }, AB = {}, ABH = {}, HH = {};
  const homeB = a => { const L = PAYB[String(a['Patient ID'] || '')]; if (!L || !L.length) return 'h'; const d = day(a.Start); let b = null; for (const [pd, pb] of L) { if (pd <= d) b = pb; else { if (!b) b = pb; break } } return b === 'dokki' ? 'f' : 'h' };
  const sb = PP.sessionsBy(apts.filter(a => isHome(a) ? homeB(a) === 'f' : FZ_RE.test(String(a.Branch || ''))), cfg, resolve), fzS = sb.S;
  const vacD = (M.vac && M.vac[0] && M.vac[1]) ? PE.monthDays(ym).filter(d => d >= M.vac[0] && d <= M.vac[1]) : [];
  const WORK = new Set(['present', 'conf', 'err']), warn = [];
  if (sb.unknownDoc.length) warn.push(['خطأ', `دكاترة في مواعيد الدقي مش متعرفين (جلساتهم مش محسوبة): ${sb.unknownDoc.join('، ')}`]);
  // which branch each person actually worked in each day, from their completed clinic sessions · a day with home visits only → the branch their packages were paid in
  for (const a of apts) { if (String(a.Status || '') !== 'Completed') continue; const n = resolve(a.Doctor), d = day(a.Start); if (!n || !d) continue; const hm = isHome(a); const b = hm ? homeB(a) : FZ_RE.test(String(a.Branch || '')) ? 'f' : HR_RE.test(String(a.Branch || '')) ? 'h' : null; if (!b) continue; if (hm && b === 'h') HH[n] = (HH[n] || 0) + 1; const T = hm ? ABH : AB; const o = ((T[n] = T[n] || {})[d] = T[n][d] || { f: 0, h: 0 }); o[b]++ }
  for (const n in ABH) for (const d in ABH[n]) { const o = (AB[n] = AB[n] || {})[d]; if (!o || !(o.f + o.h)) AB[n][d] = ABH[n][d] }
  const out = [], fixes = [];
  for (const x of P.emps) {
    const att = x.att || [];
    let fz = 0, hr = 0; const fzW = new Set(), hrW = new Set(), WC = {}, wk = d => new Date(d + 'T00:00:00Z').getUTCDay();
    const fx = [], fzD = [];
    for (const r of att) { if (!WORK.has(r.kind)) continue; const pf = FZ_RE.test(r.branch || ''), ph = HR_RE.test(r.branch || ''); let f = pf && ph ? .5 : pf ? 1 : 0, h = pf && ph ? .5 : ph ? 1 : 0;
      const a = (AB[x.name] || {})[r.date]; if (a && a.f + a.h) { const sf = a.f / (a.f + a.h); if (Math.abs(sf - f) > 0.01) fx.push({ date: r.date, punch: pf && ph ? 'الفرعين' : pf ? 'الدقي' : ph ? 'الهرم' : 'مش معروف', ses: a.f && a.h ? `الفرعين (${a.f} دقي / ${a.h} هرم)` : a.f ? `الدقي (${a.f} جلسة)` : `الهرم (${a.h} جلسة)` }); f = sf; h = 1 - sf }
      { const o = (WC[wk(r.date)] = WC[wk(r.date)] || { f: 0, h: 0 }); o.f += f; o.h += h }
      fz += f; hr += h; if (f) { fzW.add(wk(r.date)); fzD.push(f < 1 ? r.date.slice(8) + '½' : r.date.slice(8)) } if (h) hrW.add(wk(r.date)) }
    const ses = fzS[x.name] || {}, nSes = Object.values(ses).reduce((s, n) => s + n, 0);
    if (!fz && !nSes) continue;
    const tot = fz + hr, ratio = tot ? fz / tot : 0, sc = x.shiftCost || 0, bd = PP.breakdown(x), pre = x.grand + x.loan;
    const netAll0 = att.reduce((s, r) => s + Math.max(0, r.net || 0), 0), netFz0 = att.filter(r => FZ_RE.test(r.branch || '')).reduce((s, r) => s + Math.max(0, r.net || 0), 0);
    const raw = { sec01: x.sec01 || 0, shifts: x.shifts || 0, sec02: x.sec02 || 0, sec03: x.sec03 || 0, ot: (bd.ot || 0) + (bd.dailyOT || 0), otSh: netAll0 > 0 ? netFz0 / netAll0 : ratio, pen: (bd.penalties || 0) + (bd.late || 0), short: x.schedShortAmt || 0, oth: (bd.sales || 0) + (bd.extra || 0), sesAll: Object.fromEntries(Object.entries(x.D.sessions || {}).filter(([, v]) => v && v.n).map(([k, v]) => [k, { label: v.label, n: v.n, bonus: v.bonus }])) };
    const full = ratio >= 0.95, near = !full && ratio >= 0.75 && hr <= 3;
    if (fx.length) fixes.push({ name: x.name, fx });
    const e = { name: x.name, fx, fzD, raw, job: x.job, senior: x.senior, fz, hr, tot, ratio, sc, pre, loan: x.loan, mode: full ? 'full' : near ? 'near' : 'split', ses, lines: [] };
    // absence days and which branch they belong to
    e.abs = att.filter(r => r.kind === 'absent' || r.kind === 'half').map(r => { const k = x.name + '|' + r.date, w = r.kind === 'half' ? .5 : 1, ov = ABS[k];
      const o = WC[wk(r.date)] || { f: 0, h: 0 }, auto = fz < 2 ? 'hr' : o.f > o.h ? 'fz' : o.h > o.f ? 'hr' : o.f ? 'half' : (fz >= hr ? 'fz' : 'hr');
      const b = ov || auto; return { k, date: r.date, w, b, ov: !!ov, amt: (b === 'fz' ? w : b === 'half' ? w / 2 : 0) * sc } });
    const bonAmt = (bd.bonusDays || 0) + (bd.bonus || 0), bc = (M.bon || {})[x.name];
    const bonFz = bc === 'fz' ? bonAmt : bc === 'hr' ? 0 : typeof bc === 'number' ? Math.min(bonAmt, bc * sc) : bonAmt * ratio;
    e.bon = { amt: bonAmt, days: x.bonusDays || 0, note: (x.notes && x.notes.bonus) || '', c: bc == null ? 'ratio' : typeof bc === 'number' ? 'days' : bc, d: typeof bc === 'number' ? bc : '', fz: bonFz };
    const absBack = e.abs.reduce((s, a) => s + a.w * sc - a.amt, 0); // the part of the absence deduction that belongs to Haram
    const hN = HH[x.name] || 0, hS = (x.D && x.D.sessions && x.D.sessions.Private) || null, hv = hN && hS && hS.n ? hS.bonus * Math.min(hN, hS.n) / hS.n : 0;   // home visits whose package was paid in Haram
    if (hv && (full || near)) { e.s2L = [['زيارات منزلية باقتها اتدفعت في الهرم', hN, -hv, 'على الهرم']]; e.hv = hv }
    // 🗂️ a secretary's targets and KPIs belong to her own branch (د. أمجد 2/12) — the other branch only pays her days there (basic + overtime); bonus days stay split by days
    const SB = x.job === 'Secretary' && (x.branch === 'الهرم' || x.branch === 'الدقي') ? (x.branch === 'الدقي' ? 1 : 0) : null;
    if (SB === 0 && (full || near)) e.hv = (e.hv || 0) + (x.sec02 || 0) + (x.sec03 || 0);
    if (full) { e.s1 = x.sec01; e.s2 = x.sec02 - (e.hv || 0); e.s3 = x.sec03; e.total = pre + absBack - (e.hv || 0); e.s4 = e.total - x.sec01 - x.sec02 - x.sec03; if (absBack) e.s4L = [['غياب على الهرم (يرجع للدقي)', absBack, '']]; e.lines.push(['كامل في الدقي', pre, `${fmt(fz)} من ${fmt(tot)} يوم`]) }
    else if (near) { e.s1 = x.sec01; e.s2 = x.sec02 - (e.hv || 0); e.s3 = x.sec03; e.total = pre - hr * sc - bonAmt + bonFz + absBack - (e.hv || 0); e.s4 = e.total - e.s1 - e.s2 - e.s3; e.s4L = [['ناقص أيام الهرم', -hr * sc, `${fmt(hr)} يوم × ${fmt(sc)}`]]; if (absBack) e.s4L.push(['غياب على الهرم (يرجع للدقي)', absBack, '']); if (bonAmt) e.s4L.push(['البونص: نصيب الدقي', bonFz, `من ${fmt(bonAmt)}`]) }
    else {
      const wd = new Set(att.filter(r => WORK.has(r.kind)).map(r => wk(r.date))), vac = Math.round(vacD.filter(d => wd.has(wk(d))).length * ratio);
      e.vac = vac; raw.vac = vac; e.s1 = x.shifts ? x.sec01 / x.shifts * (fz + vac) : 0;
      if (x.job === 'Physical therapist' || x.job === 'Assistant') { e.s2 = 0; e.s2L = []; for (const [k, n] of Object.entries(ses)) { const s = (x.D.sessions || {})[k]; const v = s && s.n ? s.bonus * Math.min(n, s.n) / s.n : 0; e.s2 += v; e.s2L.push([s ? s.label : k, n, v, s ? `من ${s.n} جلسة في كل الفروع` : 'النوع ده مش محسوب في مرتبه']) } }
      else e.s2 = x.sec02 * (SB ?? ratio);
      e.s3 = x.sec03 * (SB ?? ratio); if (SB != null) e.secOwn = SB ? 'الدقي' : 'الهرم';
      const netAll = att.reduce((s, r) => s + Math.max(0, r.net || 0), 0), netFz = att.filter(r => FZ_RE.test(r.branch || '')).reduce((s, r) => s + Math.max(0, r.net || 0), 0);
      const otSh = netAll > 0 ? netFz / netAll : ratio, ot = ((bd.ot || 0) + (bd.dailyOT || 0)) * otSh;
      const bon = bonFz, pen = ((bd.penalties || 0) + (bd.late || 0)) * ratio, ab = e.abs.reduce((s, a) => s + a.amt, 0), short = (x.schedShortAmt || 0) * ratio, oth = ((bd.sales || 0) + (bd.extra || 0)) * ratio;
      e.s4 = ot + bon + pen - ab - short + oth; e.total = e.s1 + e.s2 + e.s3 + e.s4;
      e.s4L = [['أوفر تايم الدقي', ot, `${Math.round(otSh * 100)}% من الأوفر تايم`], ['أيام بونص', bon, e.bon.c === 'ratio' ? `× ${pct(ratio)}` : e.bon.c === 'fz' ? 'كله على الدقي' : e.bon.c === 'hr' ? 'كله على الهرم' : `${fm2(e.bon.d)} يوم للدقي`], ['جزاءات وتأخير', pen, `× ${pct(ratio)}`], ['غياب في الدقي', -ab, `${fmt(e.abs.filter(a => a.amt).reduce((s, a) => s + a.amt / sc, 0))} يوم`], ['نقص ساعات الجدول', -short, ''], ['مبيعات وتقييمات', oth, '']].filter(l => Math.abs(l[1]) >= 0.5);
      if ((x.job === 'Physical therapist' || x.job === 'Assistant') && fz >= 3 && !nSes) warn.push(['تنبيه', `${x.name}: ${fmt(fz)} يوم في الدقي ومفيش ولا جلسة متسجلة هناك`]);
    }
    const lc = (M.loan || {})[x.name], L = x.loan || 0;
    // loans come out of the branch whose cash paid them; by default that's Haram (the loans file has no branch), so nothing is taken from Dokki unless chosen
    e.loanC = lc == null ? 'hr' : typeof lc === 'number' ? 'amt' : lc;
    e.loanFz = !L ? 0 : lc === 'fz' ? L : lc === 'ratio' ? L * ratio : typeof lc === 'number' ? Math.min(L, lc) : 0; e.loanA = typeof lc === 'number' ? lc : '';
    e.net = e.total - e.loanFz; e.hrShare = pre - e.total;
    out.push(e);
  }
  out.sort((a, b) => (a.mode === 'split') - (b.mode === 'split') || b.total - a.total);
  return { emps: out, fixes, warn, total: out.reduce((s, e) => s + e.total, 0), loans: out.reduce((s, e) => s + e.loanFz, 0), net: out.reduce((s, e) => s + e.net, 0), vac: M.vac || [] };
}
 window.prlFz=prlFz}

// ---------------- monthly helpers ----------------
const PRL_TPL={exc:'بونص تميّز {d} — تقديرًا للأداء المتميز والالتزام الكامل خلال الشهر',enc:'بونص تشجيعي {d} — تقديرًا للالتزام الكامل والمجهود خلال الشهر',quick:'بونص تشجيعي {d} — تقديرًا للمجهود والالتزام'};
const prlDays=d=>d===0.25?'ربع يوم':d===0.5?'نص يوم':d===0.75?'تلت أرباع يوم':d===1?'يوم':d===1.5?'يوم ونص':d===2?'يومين':d+' أيام';
function prlAddBonus(ym,emp,o){const M=PRL.mons[ym];if(!M||M.status==='closed')return;M.inputs=M.inputs||{};const I=M.inputs[emp]=M.inputs[emp]||{};
  let txt;if(o.days){I.bonusDays=Math.round(((+I.bonusDays||0)+o.days)*100)/100;txt=(PRL_TPL[o.kind]||PRL_TPL.quick).replace('{d}',prlDays(o.days))}
  else if(o.amt){I.bonusCash=Math.round(((+I.bonusCash||0)+o.amt)*100)/100;txt=(PRL_TPL[o.kind]||PRL_TPL.quick).replace('{d}',fm(o.amt)+' ج').replace('بونص تشجيعي','مكافأة تشجيعية').replace('بونص تميّز','مكافأة تميّز')}
  if(o.note!=null)txt=o.note;I.bonusNote=I.bonusNote?I.bonusNote+'\n'+txt:txt;
  const ent={id:'b'+Date.now().toString(36)+Math.random().toString(36).slice(2,6),emp,days:o.days||0,amt:o.amt||0,kind:o.kind||'quick',note:txt,at:new Date().toISOString()};if(o.sug)ent.sug=o.sug;if(o.src)ent.src=o.src;
  (M.bonusLog=M.bonusLog||[]).push(ent);PRL.stale=true;PRL.P=null;PRL.dirty=true;return ent}
// undo exactly one approved bonus: take back its days/amount and its line in the payslip note; anything else typed by hand stays
function prlUndoBonus(ym,id){const M=PRL.mons[ym];if(!M||M.status==='closed')return false;const L=M.bonusLog||[],i=L.findIndex(b=>b.id===id);if(i<0)return false;const b=L[i],I=(M.inputs||{})[b.emp];
  if(I){const r2=v=>Math.round(v*100)/100;if(b.days){const v=r2((+I.bonusDays||0)-b.days);if(v>0)I.bonusDays=v;else delete I.bonusDays}
    if(b.amt){const v=r2((+I.bonusCash||0)-b.amt);if(v>0)I.bonusCash=v;else delete I.bonusCash}
    if(I.bonusNote){const ls=String(I.bonusNote).split('\n'),j=ls.indexOf(b.note);if(j>=0)ls.splice(j,1);const t=ls.join('\n').trim();if(t)I.bonusNote=t;else delete I.bonusNote}}
  L.splice(i,1);PRL.stale=true;PRL.P=null;PRL.dirty=true;return true}
const prlSugDone=(ym,k)=>((PRL.mons[ym]||{}).bonusLog||[]).find(b=>b.sug===k);
// bonus actions save on their own (no need to press 💾)
async function prlAutoSave(ym){try{await prlSaveMon(ym)}catch(e){alert('ما اتحفظش: '+(e.message||e)+' — دوس 💾 احفظ')}render()}
const prlPre=x=>x.grand+(x.loan||0);
function prlSnapOf(P){const sn=PP.snapshot(P,P.perf);const next={};
  for(const x of P.emps){const t=x.D&&x.D.targets;if(t&&Object.keys(t).length)next[x.name]=Object.fromEntries(Object.entries(t).map(([k,v])=>[k,v.next]))}
  sn.next=next;if(P.fz)sn.fz=Object.fromEntries(P.fz.emps.map(e=>[e.name,{mode:e.mode,fz:e.fz,hr:e.hr,total:Math.round(e.total*100)/100,net:Math.round(e.net*100)/100}]));return sn}

// ---------------- review radar ----------------
const PRL_PROF=['basic','annual','shifts','shiftHours','job','senior','branch','extraHoursDaily','extraAddition'];
function prlRadar(ym,P){const ps=prlPrevSnap(ym);if(!ps)return {rows:[],prev:null};const prev=PP.preLoan(ps),cur=PP.preLoan(PP.snapshot(P,P.perf));
  const pM=PRL.mons[prlAddM(ym,-1)]||{},pEmp=Object.fromEntries(((pM.cfgUsed||{}).employees||[]).map(e=>[e.name,e])),nEmp=Object.fromEntries((P.cfg.employees||[]).map(e=>[e.name,e]));
  const rows=[],Mo=PRL.mons[ym]||{},hide=new Set(Mo.radarHide||[]),BL=(Mo.bonusLog||[]).filter(b=>b.src==='radar'),kept=new Set(BL.map(b=>b.emp));
  for(const [n,c] of Object.entries(cur.emps)){const p=prev.emps[n];if(!p||hide.has(n))continue;const x=P.emps.find(e=>e.name===n);const why=[];let drop=p.grand>0?(p.grand-c.grand)/p.grand:0;
    const lost=Object.entries(p.flags||{}).filter(([k,f])=>f.on&&!(c.flags[k]&&c.flags[k].on)&&k!=='bonusDays'&&k!=='ot').map(([k,f])=>({k,label:f.label,amount:f.amount}));
    const pe=pEmp[n],ne=nEmp[n],chg=[];if(pe&&ne){for(const f of PRL_PROF)if(String(pe[f]??'')!==String(ne[f]??''))chg.push(f);if(JSON.stringify(pe.sched||{})!==JSON.stringify(ne.sched||{}))chg.push('sched')}
    // a row stays after a bonus is added from here (Amgad 2/1) — it leaves only when he removes it (✕)
    if(drop<=0.10&&!lost.length&&!chg.length&&!kept.has(n))continue;
    // reasons: biggest drops by part + session counts by branch + absence
    const dp=Object.keys(Object.assign({},p.parts,c.parts)).map(k=>[k,(c.parts[k]||0)-(p.parts[k]||0)]).filter(([,v])=>v<-1).sort((a,b)=>a[1]-b[1]);
    const sc=o=>Object.values(o.sessions||{}).reduce((s,v)=>s+(+v||0),0);const s0=sc(p),s1=sc(c);
    if(s1<s0){let br='';const f=P.fz&&P.fz.emps.find(e=>e.name===n);if(f&&f.ses){const nd=Object.values(f.ses).reduce((s,v)=>s+v,0);br=` (دقي ${nd} / هرم ${s1-nd})`}why.push(`الجلسات ${s0}→${s1}${br}`)}
    if((c.ut||0)>(p.ut||0))why.push(`غياب ${p.ut||0}→${c.ut} يوم`);
    for(const [k,v] of dp.slice(0,2)){if(k==='sessions'&&why.length&&/الجلسات/.test(why[0]))continue;if(k==='absence'&&why.some(w=>/غياب/.test(w)))continue;why.push(`${PP.PART_AR[k]||k} ${fm(v)}`)}
    if(lost.length)why.push('ضاع: '+lost.map(l=>l.label).join('، '));
    if(chg.length)why.push('اتغيّر في بروفايله: '+chg.map(f=>({basic:'الأساسي',annual:'الزيادة',shifts:'عدد الشيفتات',shiftHours:'ساعات الشيفت',job:'الوظيفة',senior:'Senior',branch:'الفرع',extraHoursDaily:'الساعات الإضافية',extraAddition:'إضافة ثابتة',sched:'الجدول'})[f]||f).join('، '));
    if(ne&&ne.leftDate&&ne.leftDate.slice(0,7)===ym)why.unshift('ساب الشغل '+ne.leftDate);const add=BL.filter(b=>b.emp===n);rows.push({n,job:c.job,prev:p.grand,cur:c.grand,drop,lost,chg,why,x,addD:add.reduce((s,b)=>s+(+b.days||0),0),addA:add.reduce((s,b)=>s+(+b.amt||0),0)})}
  rows.sort((a,b)=>(b.drop>0.10)-(a.drop>0.10)||b.drop-a.drop||b.lost.length-a.lost.length);return {rows,prev}}

// ---------------- smart bonus suggestions (with a historical cap) ----------------
function prlRev(ym){try{return withB('both',()=>calcMonth(ym).net)}catch(e){return 0}}
function prlHist(ym){const out=[];for(let i=1;i<=6;i++){const k=prlAddM(ym,-i),M=PRL.mons[k],sn=M&&M.snap;if(!sn)continue;
    let b=0;for(const e of Object.values(sn.emps||{}))b+=((e.parts||{}).bonusDays||0)+((e.parts||{}).bonus||0);const rev=prlRev(k);out.push({k,b,rev,r:rev?b/rev:null})}
  const L=out.slice(0,6).filter(h=>h.r!=null);const avgR=L.length?L.reduce((s,h)=>s+h.r,0)/L.length:null,avgB=out.length?out.reduce((s,h)=>s+h.b,0)/out.length:null;
  const rev=prlRev(ym);return {out,avgR,avgB,rev,cap:avgR!=null&&rev?avgR*rev:avgB}}
function prlCommitted(x){const pens=(x.penalties||[]).filter(p=>!p.off).length;return (x.ut||0)===0&&!pens&&!((x.docErrors||[]).length)&&!(x.lateDays>0)}
function prlSuggest(ym,P){const sug=[];const sc=P.perf||{};
  const sorted=P.emps.filter(x=>x.attDays>0&&sc[x.name]&&sc[x.name].score!=null&&!sc[x.name].isNew&&prlCommitted(x)).sort((a,b)=>sc[b.name].score-sc[a.name].score);
  sorted.slice(0,3).forEach(x=>sug.push({emp:x.name,kind:'exc',days:x.shifts>=20?1:0.5,why:`أعلى أداء (${Math.round(sc[x.name].score)}) مع التزام كامل: صفر غياب ومخالفات وأخطاء كومبليت`}));
  const ps=prlPrevSnap(ym);if(ps){const prev=PP.preLoan(ps);
    for(const x of P.emps){if(sug.some(s=>s.emp===x.name))continue;const p=prev.emps[x.name];if(!p||!p.grand)continue;const g=prlPre(x),drop=(p.grand-g)/p.grand;
      const near=Object.values((x.D&&x.D.targets)||{}).find(t=>t.curr&&t.pct>=0.8&&t.pct<(P.cfg.rules.secr||{}).hit);
      const files=x.job==='Physical therapist'?(x.fileReq?x.fileDone/x.fileReq:1):1;
      if((drop>0.10||near)&&prlCommitted(x)&&files>=0.7)sug.push({emp:x.name,kind:'enc',days:0.5,why:drop>0.10?`مرتبه قل ${Math.round(drop*100)}% عن الشهر اللي فات وهو ملتزم تمامًا`:`فاته التارجت بفرق بسيط (${Math.round(near.pct*100)}%) وهو ملتزم تمامًا`})}}
  return sug}
function prlStreak(ym,emp){let n=0;for(let i=1;i<=2;i++){const M=PRL.mons[prlAddM(ym,-i)],e=M&&M.snap&&M.snap.emps[emp];if(e&&(((e.parts||{}).bonusDays||0)+((e.parts||{}).bonus||0))>0)n++;else break}return n}

// ---------------- view ----------------
function prlMonths(){const c=curK();const ms=new Set(Object.keys(PRL.mons));for(let k=PRL_FROM;k<=c;k=prlAddM(k,1))ms.add(k);return [...ms].sort()}
function prlDefYm(){const open=Object.keys(PRL.mons).filter(m=>PRL.mons[m].status!=='closed').sort();if(open.length)return open[0];const c=curK(),d=+prlToday().slice(8,10);const k=d<=12?prlAddM(c,-1):c;return k<PRL_FROM?PRL_FROM:k}
function vPrl(){
  if(!PRL.loaded){prlLoad();const s=PRL.st;
    if(s==='lock')return `<div class="card"><h3>🧾 حساب المرتبات</h3><div class="note">محتاج الباسورد مرة واحدة: دوس 🔒 فوق (يقفل الصفحة) وافتحها تاني بالباسورد.</div></div>`;
    if(String(s).startsWith('err:'))return `<div class="card"><h3>🧾 حساب المرتبات</h3><div class="note">ما قدرتش أوصل لشيت التحصيل (${esc(s.slice(4))}). اعمل Refresh وجرّب تاني.</div></div>`;
    if(s==='nosheet')return `<div class="card"><h3>🧾 حساب المرتبات</h3><div class="note">التاب ده بيحفظ إعدادات المرتبات مشفّرة في شيت التحصيل، والجهاز ده لسه مش متوصّل بيه. افتح «أداة التحصيل» مرة على نفس الجهاز (أو لينك الربط بتاعها) وارجع هنا.</div></div>`;
    return `<div class="card"><h3>🧾 حساب المرتبات</h3><div class="note" id="prlLoadSt">${esc(s||'بيحمّل…')}</div>${/ما قدرتش/.test(s||'')?'<button class="pri" onclick="PRL.loaded=false;PRL.busy=false;render()">↻ جرّب تاني</button>':''}</div>`}
  if(PRL.st==='empty'||!PRL.cfg)return vPrlImport(true);
  const ms=prlMonths();const ym=PRL.ym&&ms.includes(PRL.ym)?PRL.ym:prlDefYm();PRL.ym=ym;
  const M=PRL.mons[ym];const closed=M&&M.status==='closed';
  const subs=[['tool','📋 المرتبات (كل التابات)'],['rad','🎯 المراجعة والبونص'],['in','📥 الغيابات والطلبات'],['imp','⇄ نقل من الأداة']];
  if(!subs.some(x=>x[0]===PRL.sub))PRL.sub='tool';
  if(PRL.sub==='tool')return `<div class="card" style="padding:8px 12px"><div class="bar" style="gap:8px;flex-wrap:nowrap;overflow-x:auto;white-space:nowrap;margin-bottom:4px"><b>🧾 حساب المرتبات</b>${subs.map(([k,t])=>`<button data-psub="${k}" class="${PRL.sub===k?'pri':''}">${t}</button>`).join('')}<span class="sub">الملفات بتيجي أوتوماتيك من السحب · الحفظ مشفّر</span><span class="sub" id="prlAiSt" style="display:block;width:100%">${prlAiStHTML()}</span></div></div>
   <iframe id="prlFrame" src="prl_tool.html?v=${window.FIN_PRL_V||Date.now()}" title="حساب المرتبات" style="width:100%;height:calc(100vh - 150px);min-height:620px;border:1px solid var(--brd);border-radius:12px;background:#fff;margin-top:8px"></iframe>`;
  let h=`<div class="card"><div class="bar" style="gap:8px;flex-wrap:wrap"><b>🧾 حساب المرتبات</b>
   <select id="prM">${ms.slice().reverse().map(m=>`<option value="${m}"${m===ym?' selected':''}>${ml(m)}${PRL.mons[m]&&PRL.mons[m].status==='closed'?' 🔒':''}</option>`).join('')}</select>
   ${subs.map(([k,t])=>`<button data-psub="${k}" class="${PRL.sub===k?'pri':''}">${t}</button>`).join('')}
   <span style="flex:1"></span>${M?(closed?`<span class="sub">🔒 مقفول ${M.closedAt?new Date(M.closedAt).toLocaleDateString('ar-EG'):''}</span><button id="prOpen">افتح الشهر</button>`:`<span class="sub" id="prlAsSt">${prlAsTxt()}</span><button id="prSave" class="${PRL.dirty?'pri':''}" title="الحفظ بقى تلقائي — الزرار ده احتياطي">💾 احفظ</button><button id="prClose">🔒 اقفل الشهر</button>`):''}</div></div>`;
  if(!M)return h+`<div class="card"><div class="note">شهر ${ml(ym)} لسه ما اتبدأش هنا.</div><button class="pri" id="prNew">ابدأ ${ml(ym)}</button></div>`;
  if(PRL.sub==='imp')return h+vPrlImport(false);
  if(PRL.sub==='emp')return h+vPrlEmps();
  let P;try{P=prlGet1(ym)}catch(e){console.error(e);return h+`<div class="card">حصل خطأ في الحساب: ${esc(e.message)}</div>`}
  if(PRL.sub==='in')return h+vPrlInputs(ym,M,P);
  if(PRL.sub==='rad')return h+vPrlRadar(ym,M,P);
  return h+vPrlMain(ym,M,P)}
function prlChip(t,c){return `<span style="display:inline-block;padding:1px 7px;border-radius:9px;font-size:.78em;background:var(--${c||'brd'});color:#fff;margin-inline-start:4px">${t}</span>`}
function vPrlMain(ym,M,P){const closed=M.status==='closed';const tot=P.emps.reduce((s,x)=>s+prlPre(x),0),loans=P.emps.reduce((s,x)=>s+(x.loan||0),0);
  const F=P.fz;const I=P.dataInfo||{};
  const warn=[];const U=P.unknown||{};for(const [k,v] of Object.entries(U))if(v&&v.length)warn.push(`أسامي مش متعرفة في ${({attendance:'البصمة',doctors:'المواعيد',notes:'الملاحظات',loans:'السلف',docerr:'أخطاء الكومبليت',tracker:'شيت الغيابات'})[k]||k}: ${v.slice(0,8).map(esc).join('، ')}`);
  if(!closed){if(!(M.trk&&M.trk.rows))warn.push('شيت الغيابات لسه ما اتسحبش للشهر ده — من «📥 المدخلات».');if(!(M.req&&M.req.rows))warn.push('طلبات الإجازات والإذونات لسه ما اتسحبتش — من «📥 المدخلات».');
    if(!(M.docerr&&M.docerr.files&&M.docerr.files.length))warn.push(I.docNightly!=null?`أخطاء الكومبليت من اللقطة الليلية (${I.docNightly} خطأ) — لو عندك ملفات DOC ارفعها من «📥 المدخلات».`:'مفيش أخطاء كومبليت للشهر ده لسه (لا لقطة ليلية ولا ملفات).')}
  let h=`<div class="grid g4">${kpi('إجمالي المرتبات قبل السلف',fm(tot,0),fm(P.emps.length)+' موظف')}${kpi('السلف المخصومة',fm(loans,0))}${kpi('الصافي',fm(tot-loans,0))}${F?kpi('تكلفة الدقي (FIX ZONE)',fm(F.total,0),fm(F.emps.length)+' موظف في الدقي'):''}</div>`;
  if(warn.length)h+=`<div class="card" style="margin-top:10px">${warn.map(w=>`<div class="note">⚠️ ${w}</div>`).join('')}</div>`;
  const rows=P.emps.slice().sort((a,b)=>prlPre(b)-prlPre(a)).map(x=>{const bd=PP.breakdown(x);const f=F&&F.emps.find(e=>e.name===x.name);
    return [`<a href="#" data-slip="${esc(x.name)}">${esc(x.name)}</a>`,esc(PP.JOB_AR?PP.JOB_AR[x.job]||x.job:x.job),x.attDays,x.ut,bd.base,bd.sessions,bd.commit+bd.kpi,bd.ot+bd.dailyOT,bd.bonusDays+bd.bonus,bd.absence+bd.late+bd.penalties,prlPre(x),x.loan||0,x.grand,f?`${({full:'كامل',near:'شبه كامل',split:'مقسوم'})[f.mode]} ${fm(f.total,0)}`:'']});
  h+=`<div class="card" style="margin-top:10px"><h3>كل الموظفين<small>${closed?'أرقام الشهر وقت القفل':'بتتحسب لحظيًا من آخر سحب'} · اضغط على الاسم للقسيمة</small></h3>
   ${tableHTML(['الموظف','الوظيفة',{t:'حضور',n:1},{t:'غياب',n:1},{t:'الأساسي',n:1},{t:'جلسات/تارجت',n:1},{t:'KPIs',n:1},{t:'أوفر تايم',n:1},{t:'بونص',n:1},{t:'خصومات',n:1},{t:'قبل السلف',n:1},{t:'سلف',n:1},{t:'الصافي',n:1},'الدقي'],rows,{h:560})}
   <div class="bar" style="margin-top:8px"><button id="prX">📥 نزّل ملف المرتبات (Excel)</button>${closed?'':`<button id="prToPay" title="بيبعت النتيجة لتاب «💼 المرتبات» (تكلفة كل دكتور والتغذية)">↪ ابعت النتيجة لتاب المرتبات</button>`}</div></div>`;
  return h+prlSlipHTML(ym,P)}
function vPrlRadar(ym,M,P){const closed=M.status==='closed';const R=prlRadar(ym,P),H=prlHist(ym),SG=closed?[]:prlSuggest(ym,P);
  const curB=P.emps.reduce((s,x)=>{const b=PP.breakdown(x);return s+b.bonusDays+b.bonus},0);
  const pendAmt=Object.values(PRL.pend).reduce((s,p)=>s+(p.on?(p.val||0):0),0);
  const capW=H.cap!=null&&(curB+pendAmt)>H.cap*1.15;
  let h=prlEncReport(ym,P);
  if(!closed){h+=`<div class="card" style="margin-top:10px"><h3>💡 ترشيحات البونص<small>ولا جنيه بيتضاف من غير ما تعتمد · المعدل الطبيعي من آخر ${H.out.length} شهور مقفولة${H.avgR!=null?` = ${pc(H.avgR)} من الإيراد`:''}</small></h3>
    <div class="grid g4">${kpi('البونصات الحالية للشهر',fm(curB,0))}${kpi('السقف المتوقع',H.cap!=null?fm(H.cap,0):'—',H.rev&&H.avgR!=null?'نسبة البونص التاريخية × إيراد الشهر '+fm(H.rev,0):H.out.length?'متوسط البونصات في الشهور اللي فاتت':'محتاج شهور مقفولة')}${kpi('بعد المختار',fm(curB+pendAmt,0),capW?'⚠️ أعلى من السقف بأكتر من 15%':'')}</div>`;
    if(capW)h+=`<div class="note" style="color:var(--r)">⚠️ إجمالي البونصات (${fm(curB+pendAmt,0)}) أعلى من المعدل التاريخي المعدّل بالإيراد (${fm(H.cap,0)}) بـ ${pc((curB+pendAmt)/H.cap-1)}.</div>`;
    h+=SG.length?tableHTML(['','الموظف','النوع','المقدار','السبب',''],SG.map((s,i)=>{const x=P.emps.find(e=>e.name===s.emp);const k=s.emp+'|'+s.kind;PRL.pend[k]=PRL.pend[k]||{on:false,d:s.days};const pd=PRL.pend[k];
      const done=prlSugDone(ym,k);if(done&&!pd.edit){pd.d=done.days||pd.d;pd.amt=done.amt?done.amt:null}
      const amt=pd.amt!=null?pd.amt:pd.d*(x?x.shiftCost:0);pd.val=done&&!pd.edit?0:amt;const st=prlStreak(ym,s.emp);
      const opts=[0.25,0.5,1,1.5,2,3].map(d=>`<option value="${d}"${pd.amt==null&&pd.d===d?' selected':''}>${prlDays(d)} (${fm(d*(x?x.shiftCost:0),0)})</option>`).join('')+`<option value="amt"${pd.amt!=null?' selected':''}>${pd.amt!=null?'مبلغ '+fm(pd.amt,0)+' ج':'مبلغ محدد…'}</option>`;
      const sel=done&&!pd.edit?`<b style="color:var(--g)">✓ اتعتمد: ${done.amt?fm(done.amt,0)+' ج':prlDays(done.days)+' ('+fm(done.days*(x?x.shiftCost:0),0)+' ج)'}</b>`:`<select data-pd="${esc(k)}">${opts}</select>`;
      const act=!done?`<button data-ok="${i}" class="pri">✓ اعتمد</button>`:pd.edit?`<span style="white-space:nowrap"><button data-ok="${i}" class="pri">💾 احفظ التعديل</button> <button data-ecx="${esc(k)}">رجوع</button></span>`:`<span style="white-space:nowrap"><button data-ed="${esc(k)}">✏️ عدّل</button> <button data-un="${esc(done.id)}">↩️ إلغاء</button></span>`;
      return [done?'':`<input type="checkbox" data-pk="${esc(k)}"${pd.on?' checked':''}>`,`<a href="#" data-slip="${esc(s.emp)}">${esc(s.emp)}</a>`,s.kind==='exc'?'⭐ تميّز':'🤝 تشجيعي',sel,esc(s.why)+(st>=2?' <b style="color:var(--r)">· ⚠️ تالت شهر ورا بعض</b>':'')+`<div class="sub">📝 ${esc(pd.amt!=null?PRL_TPL[s.kind].replace('{d}',fm(pd.amt)+' ج').replace('بونص تشجيعي','مكافأة تشجيعية').replace('بونص تميّز','مكافأة تميّز'):PRL_TPL[s.kind].replace('{d}',prlDays(pd.d)))}</div>`,act]}),{h:340}):'<div class="note">مفيش ترشيحات الشهر ده (محدش مستوفي الشروط).</div>';
    h+='</div>';PRL._sg=SG}
  h+=`<div class="card" style="margin-top:10px"><h3>🎯 رادار المراجعة السريعة<small>${R.prev?'مقارنة بـ '+ml(prlAddM(ym,-1))+' (قبل السلف)':'محتاج الشهر اللي فات يكون مقفول هنا'}</small></h3>`;
  if(!R.rows.length)h+=`<div class="note">${R.prev?'مفيش حد محتاج قرار: محدش قل مرتبه أكتر من 10% ولا ضاع منه بونص ولا اتغيّر بروفايله.':'—'}</div>`;
  else h+=tableHTML(['الموظف',{t:'الشهر اللي فات',n:1},{t:'دلوقتي',n:1},{t:'الفرق',n:1},'السبب',''],R.rows.map(r=>[`<a href="#" data-slip="${esc(r.n)}">${esc(r.n)}</a>`,r.prev,r.cur,r.drop>0?`<b style="color:${r.drop>0.1?'var(--r)':'inherit'}">−${Math.round(r.drop*100)}%</b>`:'+'+Math.round(-r.drop*100)+'%',esc(r.why.join(' · '))+(r.addD||r.addA?`<div class="sub" style="color:var(--g)">✓ اتضاف من هنا: ${[r.addD?prlDays(Math.round(r.addD*100)/100):'',r.addA?fm(r.addA,0)+' ج':''].filter(Boolean).join(' + ')}</div>`:''),
    closed?'':`<span style="white-space:nowrap">${[0.25,0.5,1].map(d=>`<button data-qb="${esc(r.n)}" data-d="${d}" title="${prlDays(d)}">+${d===0.25?'¼':d===0.5?'½':'1'}</button>`).join('')}<button data-qdn="${esc(r.n)}" title="اكتب عدد الأيام">+أيام…</button><button data-qa="${esc(r.n)}">+ج</button><button data-rhide="${esc(r.n)}" title="شيله من الرادار">✕</button></span>`]),{h:420});
  {const hd=(PRL.mons[ym]||{}).radarHide||[];if(hd.length&&!closed)h+=`<div class="sub" style="margin-top:6px">مخفيين من الرادار: ${hd.map(esc).join('، ')} <button data-rshow="1">↩️ رجّعهم</button></div>`}
  return h+'</div>'+prlSlipHTML(ym,P)}
function vPrlInputs(ym,M,P){const closed=M.status==='closed';const I=P.dataInfo||{};const n=k=>((M[k]||{}).rows||[]).length;
  const dfiles=(M.docerr&&M.docerr.files)||[];
  return `<div class="card" style="margin-top:10px"><h3>📥 مدخلات ${ml(ym)}</h3>
   <div class="grid g2">
    <div class="card"><h3>🗓️ شيت الغيابات</h3><div class="note">${n('trk')?`${n('trk')} تسجيل · ${esc((M.trk||{}).src||'')} ${(M.trk||{}).at?new Date(M.trk.at).toLocaleString('ar-EG'):''}`:'لسه ما اتسحبش'}</div>${closed?'':`<button id="prTrk">↻ اسحب من شيت الغيابات</button> <label class="prl-drop">📂 أو ارفع ملف المتابعة<input type="file" id="prTrkF" accept=".xlsx" hidden></label>`}</div>
    <div class="card"><h3>📝 طلبات الإجازات والإذونات</h3><div class="note">${n('req')?`${n('req')} طلب · ${esc((M.req||{}).src||'')}`:'لسه ما اتسحبتش'}</div>${closed?'':`<button id="prReq">↻ اسحب من الطلبات</button> <label class="prl-drop">📂 أو ارفع ملف الردود<input type="file" id="prReqF" accept=".xlsx" hidden></label>`}</div>
    <div class="card"><h3>⚠️ أخطاء الكومبليت</h3><div class="note">${dfiles.length?`${dfiles.length} ملف (${dfiles.reduce((s,f)=>s+f.rows.length,0)} سطر) — ${dfiles.map(f=>esc(f.name)).join('، ')}`:I.docNightly!=null?`من اللقطة الليلية: ${I.docNightly} خطأ`:'مفيش'}</div>
     ${closed?'':`<label class="prl-drop">📂 ارفع ملفات DOC<input type="file" id="prDocF" accept=".xlsx" hidden multiple></label>${dfiles.length?' <button id="prDocX">امسح الملفات (ارجع للقطة الليلية)</button>':''}`}
     <div class="sub" style="margin-top:6px">نسبة الخصم على أخطاء الكومبليت الشهر ده: <select id="prDocF2"${closed?' disabled':''}>${[[1,'كامل'],[0.5,'نص'],[0,'لفت نظر بس']].map(([v,t])=>`<option value="${v}"${(M.docErrFactor??1)==v?' selected':''}>${t}</option>`).join('')}</select></div></div>
    <div class="card"><h3>🔄 من السحب الأوتوماتيك</h3><div class="note">بصمة ${P.att?'':''}${fm((P.att&&P.att.rows||[]).length)} يوم · Encounters ${fm(Object.values((P.comp||{}).done||{}).reduce((s,v)=>s+v,0))}${I.encOther?` (اتشال ${I.encOther} كتبهم حد غير الدكتور)`:''} · سلف ${fm(((P.loans||{}).list||[]).length)} · جزاءات من الملاحظات ${fm(((P.notes||{}).list||[]).length)}</div>
     <div class="sub">الـ Encounter بيتحسب للدكتور بس لو هو اللي كاتبه بنفسه من: <input type="month" id="prSelf" value="${esc((PRL.cfg.rules||{}).encSelfFrom||'2026-11')}"${closed?' disabled':''}></div></div>
   </div></div>`+prlSlipHTML(ym,P)}
function prlUnknown(){const ym=PRL.ym,M=PRL.mons[ym];if(!M||M.status==='closed')return [];let P;try{P=prlGet1(ym)}catch(e){return []}const U=P.unknown||{};const out=new Set();
  for(const k of ['attendance','doctors','notes','loans','docerr','tracker'])for(const n of (U[k]||[]))if(n&&!(n in (PRL.cfg.aliases||{})))out.add(n);return [...out]}
function vPrlUnknown(){const U=prlUnknown();if(!U.length)return '';const E=(PRL.cfg.employees||[]).map(e=>e.name).sort();
  return `<div class="card" style="margin-top:10px"><h3>❓ أسامي في Medicolize مش مربوطة بموظف<small>${ml(PRL.ym)} — اربط كل اسم بالموظف بتاعه، أو «مش موظف» لو حساب تجربة / دكتور من بره</small></h3>
   ${tableHTML(['الاسم في Medicolize','ده مين؟'],U.map(n=>[esc(n),`<select data-al="${esc(n)}"><option value="">— اختار —</option><option value="__none">مش موظف (تجاهله)</option>${E.map(e=>`<option>${esc(e)}</option>`).join('')}</select>`]))}
   <div class="note">لو ده موظف جديد ضيفه الأول من تحت «➕ موظف جديد» وبعدين اربطه.</div></div>`}
function vPrlNew(){const J=(PP.JOBS||['Physical therapist','Assistant','Secretary','Housekeeping','Nutrition doctor']);const DN=['الحد','الاتنين','التلات','الأربع','الخميس','الجمعة','السبت'];
  return `<div class="card" style="margin-top:10px"><h3>➕ موظف جديد</h3><div class="bar" style="flex-wrap:wrap;gap:6px">
   <input id="pnN" placeholder="الاسم (زي Medicolize)" style="width:180px"><select id="pnJ">${J.map(j=>`<option value="${esc(j)}">${esc((PP.JOB_AR||{})[j]||j)}</option>`).join('')}</select>
   <input id="pnB" type="number" placeholder="الأساسي" style="width:90px"><input id="pnS" type="number" placeholder="شيفتات/شهر" value="13" style="width:90px"><input id="pnH" type="number" placeholder="ساعات الشيفت" value="8" style="width:90px">
   <input id="pnT" type="time" value="14:00" title="ميعاد البداية"><input id="pnBr" placeholder="الفرع (لو سكرتارية)" style="width:120px"><input id="pnD" type="date" title="تاريخ الانضمام"></div>
   <div class="bar" style="gap:8px">${DN.map((d,i)=>`<label><input type="checkbox" data-pnd="${i}"${[0,2,4].includes(i)?' checked':''}> ${d}</label>`).join('')}<button class="pri" id="pnOk">ضيف</button></div></div>`}
function vPrlEmps(){const E=PRL.cfg.employees||[];const F=['basic','annual','shifts','shiftHours','job','branch','senior','extraHoursDaily'];
  const log=(PRL.cfg.log||[]).slice(-30).reverse();
  return `<div class="card" style="margin-top:10px"><h3>👥 بروفايل كل موظف<small>بيتثبّت مع كل شهر بيتقفل — أي تغيير هنا بيتسجل وبيظهر في الرادار</small></h3>
   ${tableHTML(['الموظف','الأساسي','الزيادة','الشيفتات','ساعات الشيفت','الوظيفة','الفرع','Senior','ساعات يومية زيادة','نشط'],E.map((e,i)=>[esc(e.name),...F.map(f=>f==='senior'?`<input type="checkbox" data-ef="${i}|${f}"${e[f]?' checked':''}>`:f==='job'?esc(e[f]||''):`<input data-ef="${i}|${f}" value="${esc(e[f]??'')}" style="width:${f==='branch'?70:64}px">`),`<input type="checkbox" data-ef="${i}|active"${e.active===false?'':' checked'}>`]),{h:520})}
   <div class="bar" style="margin-top:8px"><button class="pri" id="prCfgSave">💾 احفظ البروفايلات</button></div>${vPrlUnknown()}${vPrlNew()}
   ${log.length?`<div class="card" style="margin-top:10px"><h3>آخر التعديلات</h3>${tableHTML(['التاريخ','الموظف','الخانة','قبل','بعد'],log.map(l=>[new Date(l.at).toLocaleDateString('ar-EG'),esc(l.emp),esc(l.f),esc(l.old),esc(l.v)]))}</div>`:''}</div>`}
function vPrlImport(first){return `<div class="card" style="margin-top:10px"><h3>⇄ نقل البيانات من أداة المرتبات القديمة</h3>
   <div class="note">ارفع ملف النقل (prl_import.json) — فيه الموظفين وبروفايلاتهم، أرصدة السلف المرحّلة (المتبقي والقسط)، تارجت السكرتارية، والشهور المقفولة اللي فاتت (للمقارنة ومعدل البونص)، ومدخلات أكتوبر.
   بيتشفّر بالباسورد ويتحفظ — والملف نفسه امسحه من جهازك بعد كده.</div>${first?'<div class="note">لسه مفيش إعدادات مرتبات محفوظة هنا.</div>':''}
   <div class="bar" style="margin-top:8px;gap:6px"><b>من غير ملف:</b><input id="prImpP" placeholder="الباسورد المؤقت اللي في الشات" style="width:230px" autocomplete="off"><button class="pri" id="prImpS">📥 انقل</button></div>
   <div class="bar" style="gap:6px"><span class="sub">أو</span><label class="prl-drop">📂 ارفع ملف النقل<input type="file" id="prImpF" accept=".json,.txt,application/json,text/plain" hidden></label></div><span id="prImpSt" class="sub"></span></div>`}
// ---------------- payslip ----------------
function prlSlipHTML(ym,P){const n=PRL.emp;if(!n)return '';const x=P.emps.find(e=>e.name===n);if(!x)return '';const bd=PP.breakdown(x),fl=PP.bonusFlags(x),M=PRL.mons[ym],closed=M.status==='closed',I=(M.inputs||{})[n]||{};
  const f=P.fz&&P.fz.emps.find(e=>e.name===n);const sc=(P.perf||{})[n];
  const parts=Object.entries(bd).filter(([,v])=>Math.abs(v)>=0.5).map(([k,v])=>[esc(PP.PART_AR[k]||k),v]);
  const ses=Object.values((x.D&&x.D.sessions)||{}).filter(s=>s.n).map(s=>[esc(s.label),s.n,s.bonus,esc(s.rate||'')]);
  const tg=Object.entries((x.D&&x.D.targets)||{}).map(([k,t])=>[esc(PP.TGT_AR[k]||k),t.curr,t.ach,Math.round(t.pct*100)+'%',t.bonus,t.next]);
  const pens=(x.penalties||[]).filter(p=>!p.off).map(p=>[esc(p.date),esc(p.violation||''),esc(p.penalty||''),p.days||'',p.cash||'']);
  return `<div class="card" id="prSlip" style="margin-top:12px;border:2px solid var(--acc)"><div class="bar"><h3 style="margin:0">🧾 ${esc(n)}<small>${esc(PP.JOB_AR?PP.JOB_AR[x.job]||x.job:x.job)} · ${ml(ym)}${sc&&sc.score!=null?' · الأداء '+Math.round(sc.score):''}</small></h3><span style="flex:1"></span><button id="prPrint">🖨️ اطبع</button><button id="prSlipX">✕</button></div>
   <div class="grid g4">${kpi('قبل السلف',fm(prlPre(x),2))}${kpi('السلف',fm(x.loan||0,2),x.loanLeft?'المتبقي '+fm(x.loanLeft,0):'')}${kpi('الصافي',fm(x.grand,2))}${f?kpi('على الدقي',fm(f.total,2),({full:'كامل',near:'شبه كامل',split:'مقسوم'})[f.mode]+` · ${f.fz} من ${f.tot} يوم`):kpi('أيام الحضور',x.attDays,`غياب ${x.ut} · تأخير ${x.delays}`)}</div>
   <div class="grid g2" style="margin-top:10px"><div>${tableHTML(['البند',{t:'المبلغ',n:1}],parts)}</div><div>${ses.length?tableHTML(['الجلسة',{t:'العدد',n:1},{t:'المبلغ',n:1},'السعر'],ses):''}${tg.length?tableHTML(['التارجت',{t:'المطلوب',n:1},{t:'المحقق',n:1},'%',{t:'البونص',n:1},{t:'الشهر الجاي',n:1}],tg):''}</div></div>
   <div class="sub" style="margin-top:6px">${Object.values(fl).map(v=>`${v.on?'✅':'❌'} ${esc(v.label)}${v.on?'':v.why?' ('+esc(v.why)+')':''}`).join(' · ')}</div>
   ${pens.length?tableHTML(['التاريخ','المخالفة','الجزاء','أيام','مبلغ'],pens):''}
   ${x.docErrors&&x.docErrors.length?`<div class="sub">أخطاء الكومبليت: ${x.docErrors.length}${x.fileReq?` · الملفات ${x.fileDone} من ${x.fileReq}`:''}</div>`:x.fileReq?`<div class="sub">الملفات ${x.fileDone} من ${x.fileReq}</div>`:''}
   <div style="margin-top:10px"><b>سبب المكافأة (بيظهر في القسيمة)</b><textarea id="prNote" rows="2" style="width:100%"${closed?' disabled':''}>${esc(I.bonusNote||'')}</textarea>
   ${closed?'':`<div class="bar"><span class="sub">أيام بونص</span><input id="prBD" type="number" step="0.25" value="${esc(I.bonusDays??'')}" style="width:70px"><span class="sub">مكافأة بالجنيه</span><input id="prBC" type="number" value="${esc(I.bonusCash??'')}" style="width:90px"><button id="prSlipOk" class="pri">تمام</button></div>`}</div></div>`}
// ---------------- excel ----------------
async function prlExcel(ym,P){if(!window.XLSX&&!(await loadLib('XLSX'))){alert('مكتبة Excel ما اتحملتش');return}const wb=XLSX.utils.book_new();
  const head=['الموظف','الوظيفة','الفرع','حضور','غياب','إجمالي الثابت','جلسات/تارجت','KPIs','أوفر تايم','بونص','خصومات','قبل السلف','سلف','الصافي'];
  const rows=P.emps.map(x=>{const b=PP.breakdown(x);const f=P.fz&&P.fz.emps.find(e=>e.name===x.name);return [x.name,x.job,f?(f.mode==='full'?'الدقي':'الهرم/الدقي'):'الهرم',x.attDays,x.ut,b.base,b.sessions,b.commit+b.kpi,b.ot+b.dailyOT,b.bonusDays+b.bonus,b.absence+b.late+b.penalties,prlPre(x),x.loan||0,x.grand]});
  XLSX.utils.book_append_sheet(wb,XLSX.utils.aoa_to_sheet([head,...rows]),'كل البنود');
  if(P.fz)XLSX.utils.book_append_sheet(wb,XLSX.utils.aoa_to_sheet([['الموظف','التقسيم','أيام الدقي','أيام الهرم','قبل السلف','تكلفة الدقي','سلف الدقي','الصافي من الدقي'],...P.fz.emps.map(e=>[e.name,({full:'كامل',near:'شبه كامل',split:'مقسوم'})[e.mode],e.fz,e.hr,e.pre,e.total,e.loanFz,e.net])]),'FIX ZONE');
  XLSX.writeFile(wb,`مرتبات BodyFix ${ml(ym)}.xlsx`)}
// ---------------- actions ----------------
function prlNewMonth(ym){const p=PRL.mons[prlAddM(ym,-1)];PRL.mons[ym]={inputs:{},dayOverrides:[],leaves:[],docErrFactor:1,punchErrFactor:0,fz:{},penaltyEdits:{},permDec:{},status:'open',created:new Date().toISOString()};
  if(p&&p.inputs){const keep=['loanMonths','fileBonusQty','fileBonusQlt','kpiRes','kpiResp','kpiTime','kpiRev','hygPC','eqPC','roomPC','cleanSched','autoOT'];
    for(const [n,I] of Object.entries(p.inputs)){const o={};for(const k of keep)if(I[k]!=null&&I[k]!=='')o[k]=I[k];if(Object.keys(o).length)PRL.mons[ym].inputs[n]=o}}PRL.dirty=true;PRL.stale=true}
async function prlFetchTrk(ym){const url=(()=>{try{return localStorage.getItem('attScriptUrl')}catch(e){return ''}})()||'https://script.google.com/macros/s/AKfycbz1IT5SQheUyc1OHYJW-MyA5ALGukul3guWqYSsNOcwjhZhVOFPng1fdfkkCE_yZYoy/exec';
  const q=Math.ceil(+ym.slice(5,7)/3);const d=await prlGetJ(url,{action:'getAttendance',quarter:q});
  const A=(d&&d.attendance&&(d.attendance[q]||d.attendance[String(q)]))||{};const rows=[];
  for(const [emp,days] of Object.entries(A))for(const [day,c] of Object.entries(days||{})){const code=String(c||'').replace(/\s+/g,' ').trim();if(code&&day.slice(0,7)===ym)rows.push([emp,day,code])}
  return rows}
// 💳 salary-transfer requests («تحويل راتب») → the employee's transfer details + «بيقبض إنستاباي» (د. أمجد 2/12)
// matched by the payroll name resolver, current employees only, latest request wins; a request from long before they joined is someone else with a similar name
async function prlSyncPayTo(R){const cfg=PRL.cfg;if(!cfg||!cfg.employees)return;const res=PE.makeResolver(cfg),last={};
  const K=(r,re)=>{const k=Object.keys(r).find(k=>k[0]!=='_'&&re.test(k));return k?r[k]:''};
  for(const r of R){if(!/تحويل/.test(String(r._type||'')))continue;let emp=null;try{emp=res(String(K(r,/اسم/)||'').trim())}catch(e){}if(!emp)continue;
    const e=cfg.employees.find(x=>x.name===emp);if(!e||e.active===false)continue;const d=PE.toDate(K(r,/تاريخ\s*تقديم/))||PE.toDate(r.Timestamp);const date=d?PE.ds(d):'';
    if(e.joinDate&&date&&date<prlAddM(e.joinDate.slice(0,7),-2))continue;
    const acct=String(K(r,/الرقم|الاكونت|الحساب/)??'').replace(/[\u200e\u200f\u202a-\u202e]/g,'').trim().replace(/^\+?20\s*/,'0').replace(/^(1\d{9})(\.0)?$/,'0$1').replace(/\s+(?=\d)/g,'');if(!acct)continue;
    const m=String(K(r,/طريق/)||'').trim().replace(/محفظه/,'محفظة')||'تحويل';if(!last[emp]||date>=last[emp].date)last[emp]={method:m,acct,date}}
  const ch=[];for(const [emp,t] of Object.entries(last)){const e=cfg.employees.find(x=>x.name===emp),o=e.payTo||{};if(o.date&&t.date&&t.date<o.date)continue;
    if(o.acct===t.acct&&o.method===t.method&&e.instapay)continue;   // anyone with a transfer request is paid by transfer (د. أمجد 2/12)
    e.payTo={method:t.method,acct:t.acct,date:t.date,note:'من طلب تحويل الراتب'};e.instapay=true;ch.push(emp);
    (cfg.log=cfg.log||[]).push({at:new Date().toISOString(),emp,f:'تحويل الراتب',old:o.acct?(o.method+' …'+String(o.acct).slice(-3)):'',v:t.method+' …'+t.acct.slice(-3)})}
  if(ch.length){PRL.stale=true;await prlSaveCfg();try{toast&&toast('💳 طلبات تحويل الراتب اتسجلت: '+ch.join('، '))}catch(e){}}
  return ch}
async function prlFetchReq(ym){let d=await prlGetJ(PRL_REQ,{action:'getAll'});if(!(d&&d.requests&&d.requests.length))d=await prlGetJ(PRL_REQ,{action:'getData'});const R=(d&&d.requests)||[];if(!R.length)throw new Error('مفيش طلبات');
  try{await prlSyncPayTo(R)}catch(e){console.warn('prl payTo',e)}
  const sheets={};const by={};for(const r of R){const ty=String(r._type||'');if(/تحويل/.test(ty))continue;const nm=/اذن|إذن/.test(ty)?'طلب إذن':/ترك/.test(ty)?'طلب ترك عمل':'طلب أجازة';(by[nm]=by[nm]||[]).push(r)}
  for(const [nm,L] of Object.entries(by)){const keys=[...new Set(L.flatMap(r=>Object.keys(r).filter(k=>k[0]!=='_')))];sheets[nm]=[keys,...L.map(r=>keys.map(k=>r[k]??''))]}
  return PRL_PR.read(sheets,ym)}
async function prlReadBook(file){if(!window.XLSX&&!(await loadLib('XLSX')))throw new Error('مكتبة Excel ما اتحملتش');const wb=XLSX.read(await file.arrayBuffer(),{type:'array',cellDates:true});
  const sheets={};for(const n of wb.SheetNames)sheets[n]=XLSX.utils.sheet_to_json(wb.Sheets[n],{header:1,defval:'',raw:true});return {name:file.name,sheets}}
function prlCloseMonth(ym){const M=PRL.mons[ym];const P=prlCompute(ym);
  M.cfgUsed={employees:JSON.parse(JSON.stringify(PRL.cfg.employees)),rules:JSON.parse(JSON.stringify(PRL.cfg.rules)),aliases:Object.assign({},PRL.cfg.aliases),aptTypes:Object.assign({},PRL.cfg.aptTypes)};
  M.snap=prlSnapOf(P);const fr=Object.assign({},P);delete fr.cfg;M.frozen=JSON.parse(JSON.stringify(fr));M.frozen.cfg=Object.assign({},PRL.cfg,M.cfgUsed);
  M.status='closed';M.closedAt=M.asOf=new Date().toISOString();PRL.P=null;PRL.dirty=true}
async function prlImportJ(getJ){const st=$('#prImpSt');try{st.textContent=' بيقرا…';const J=await getJ();if(J&&J.patch&&J.mons){if(!PRL.cfg)throw new Error('انقل البيانات الأساسية الأول');st.textContent=' بيحدّث…';
      for(const [m,doc] of Object.entries(J.mons)){PRL.mons[m]=Object.assign(PRL.mons[m]||{},doc);await prlPut('mon-'+m,PRL.mons[m],t=>st.textContent=` ${ml(m)}: ${t}`)}
      PRL.idx.mons=[...new Set([...(PRL.idx.mons||[]),...Object.keys(J.mons)])].sort();await prlPut('idx',PRL.idx);PRL.P=null;PRL.stale=true;st.textContent=' ✓ اتحدّث';PRL.sub='tool';render();return}
    if(!J||!J.cfg||!J.cfg.employees)throw new Error('ده مش ملف نقل المرتبات');
    if(PRL.cfg&&!confirm('فيه إعدادات محفوظة هنا بالفعل — النقل هيكتب فوقها. كمّل؟')){st.textContent='';return}st.textContent=' بيشفّر ويحفظ…';
    PRL.cfg=Object.assign({log:[]},J.cfg,{_at:(PRL.cfg||{})._at,_slot:(PRL.cfg||{})._slot});PRL.idx=PRL.idx||{mons:[]};await prlPut('cfg',PRL.cfg,t=>st.textContent=' '+t);
    for(const [m,doc] of Object.entries(J.mons||{})){const old=PRL.mons[m]||{};PRL.mons[m]=Object.assign(doc,{_at:old._at,_slot:old._slot});await prlPut('mon-'+m,doc,t=>st.textContent=` ${ml(m)}: ${t}`)}
    PRL.idx.mons=[...new Set([...(PRL.idx.mons||[]),...Object.keys(J.mons||{})])].sort();await prlPut('idx',PRL.idx);PRL.st='';PRL.loaded=true;PRL.P=null;PRL.sub='tool';st.textContent=' ✓ اتنقل';render()}catch(er){st.textContent=' ⚠️ '+(er.message||er)}}
function cPrl(){const s=$('#prM');if(s)s.onchange=async()=>{const v=s.value;await prlAsFlush();PRL.ym=v;PRL.emp=null;PRL.P=null;render()};
  document.querySelectorAll('[data-psub]').forEach(b=>b.onclick=()=>{PRL.sub=b.dataset.psub;render()});
  const ym=PRL.ym,M=PRL.mons[ym];
  const nb=$('#prNew');if(nb)nb.onclick=()=>{prlNewMonth(ym);render()};
  const sv=$('#prSave');if(sv)sv.onclick=e=>prlSaveMon(ym,e.currentTarget).then(()=>render());
  const cl=$('#prClose');if(cl)cl.onclick=async e=>{const NE=prlNewEmps(ym);if(NE.length){alert(`مينفعش يتقفل: فيه ${NE.length} موظف جديد مش متسجل (${NE.join('، ')}) — حلّهم من تاب «الشهر والملفات».`);return}if(!confirm(`قفل ${ml(ym)}؟ الأرقام والقواعد وبروفايل كل موظف هيتثبتوا، وأي تعديل في Medicolize بعد كده مش هيغيّرهم لحد ما تفتح الشهر بإيدك.`))return;prlCloseMonth(ym);await prlSaveMon(ym,e.currentTarget);render()};
  const op=$('#prOpen');if(op)op.onclick=async e=>{if(!confirm(`فتح ${ml(ym)} تاني؟ الأرقام هتتحسب من جديد من آخر سحب وبالقواعد الحالية.`))return;delete M.frozen;M.status='open';M.reopenedAt=new Date().toISOString();PRL.P=null;await prlSaveMon(ym,e.currentTarget);render()};
  document.querySelectorAll('[data-slip]').forEach(a=>a.onclick=ev=>{ev.preventDefault();PRL.emp=a.dataset.slip;render();setTimeout(()=>{const el=$('#prSlip');if(el)el.scrollIntoView({behavior:'smooth',block:'start'})},30)});
  const sx=$('#prSlipX');if(sx)sx.onclick=()=>{PRL.emp=null;render()};
  const pp=$('#prPrint');if(pp)pp.onclick=()=>{const el=$('#prSlip');const w=window.open('','_blank');if(!w)return;w.document.write(`<html dir="rtl"><head><meta charset="utf-8"><title>${esc(PRL.emp)}</title><style>body{font-family:system-ui,Arial;padding:16px}table{border-collapse:collapse;width:100%;margin:6px 0}td,th{border:1px solid #ccc;padding:4px 6px;font-size:13px}button,input,textarea,select{display:none}.kpi{display:inline-block;margin:4px 12px}</style></head><body>${el.innerHTML}<script>print()<\/script></body></html>`);w.document.close()};
  const so=$('#prSlipOk');if(so)so.onclick=()=>{const I=(M.inputs=M.inputs||{})[PRL.emp]=M.inputs[PRL.emp]||{};const bd=$('#prBD').value,bc=$('#prBC').value;I.bonusNote=$('#prNote').value;
    if(bd==='')delete I.bonusDays;else I.bonusDays=+bd;if(bc==='')delete I.bonusCash;else I.bonusCash=+bc;PRL.stale=true;PRL.dirty=true;render()};
  document.querySelectorAll('[data-qb]').forEach(b=>b.onclick=()=>{prlAddBonus(ym,b.dataset.qb,{days:+b.dataset.d,kind:'quick',src:'radar'});PRL.emp=b.dataset.qb;prlAutoSave(ym)});
  document.querySelectorAll('[data-qa]').forEach(b=>b.onclick=()=>{const v=prompt('مبلغ المكافأة بالجنيه');if(!v||!(+v>0))return;prlAddBonus(ym,b.dataset.qa,{amt:+v,kind:'quick',src:'radar'});PRL.emp=b.dataset.qa;prlAutoSave(ym)});
  document.querySelectorAll('[data-qdn]').forEach(b=>b.onclick=()=>{const v=prompt('عدد الأيام (مثلاً 1.5 أو 2 أو 3)');if(v==null)return;const d=Math.round(parseFloat(String(v).replace(/[٠-٩]/g,c=>'٠١٢٣٤٥٦٧٨٩'.indexOf(c)).replace(/[٫،,]/,'.'))*100)/100;if(!(d>0)||d>31){alert('اكتب رقم أيام صحيح');return}prlAddBonus(ym,b.dataset.qdn,{days:d,kind:'quick',src:'radar'});PRL.emp=b.dataset.qdn;prlAutoSave(ym)});
  document.querySelectorAll('[data-rhide]').forEach(b=>b.onclick=()=>{const M2=PRL.mons[ym];if(!M2||M2.status==='closed')return;M2.radarHide=[...new Set([...(M2.radarHide||[]),b.dataset.rhide])];PRL.dirty=true;render()});
  document.querySelectorAll('[data-rshow]').forEach(b=>b.onclick=()=>{const M2=PRL.mons[ym];if(!M2)return;delete M2.radarHide;PRL.dirty=true;render()});
  document.querySelectorAll('[data-pk]').forEach(c=>c.onchange=()=>{PRL.pend[c.dataset.pk].on=c.checked;render()});
  document.querySelectorAll('[data-pd]').forEach(sl=>sl.onchange=()=>{const pd=PRL.pend[sl.dataset.pd];if(!pd)return;if(sl.value==='amt'){const v=prompt('مبلغ المكافأة بالجنيه',pd.amt||'');if(v&&+v>0){pd.amt=+v}}else{pd.amt=null;pd.d=+sl.value}render()});
  document.querySelectorAll('[data-ok]').forEach(b=>b.onclick=()=>{const s=(PRL._sg||[])[+b.dataset.ok];if(!s)return;const k=s.emp+'|'+s.kind,pd=PRL.pend[k]||{d:s.days};
    const old=prlSugDone(ym,k);if(old)prlUndoBonus(ym,old.id);   // تعديل = يشيل القديم ويحط الجديد مكانه
    prlAddBonus(ym,s.emp,pd.amt!=null?{amt:pd.amt,kind:s.kind,sug:k}:{days:pd.d,kind:s.kind,sug:k});delete PRL.pend[k];PRL.emp=s.emp;prlAutoSave(ym)});
  document.querySelectorAll('[data-ed]').forEach(b=>b.onclick=()=>{const k=b.dataset.ed,pd=PRL.pend[k]=PRL.pend[k]||{};pd.edit=true;render()});
  document.querySelectorAll('[data-ecx]').forEach(b=>b.onclick=()=>{delete PRL.pend[b.dataset.ecx];render()});
  document.querySelectorAll('[data-un]').forEach(b=>b.onclick=()=>{if(!confirm('إلغاء البونص ده؟ هيتشال من المرتب ومن سبب المكافأة.'))return;if(prlUndoBonus(ym,b.dataset.un))prlAutoSave(ym)});
  const x=$('#prX');if(x)x.onclick=()=>prlExcel(ym,prlGet1(ym));
  const tp=$('#prToPay');if(tp)tp.onclick=async e=>{const P=prlGet1(ym);const C=NUT.cfg;const rows=P.emps.map(x=>{const b=PP.breakdown(x);const f=P.fz&&P.fz.emps.find(z=>z.name===x.name);return {n:x.name,job:x.job,br:f?(f.mode==='full'?'الدقي':''):'الهرم',net:x.grand,loan:x.loan||0,fixed:b.base,sess:b.sessions,kpi:b.commit+b.kpi}});
    if(!confirm(`ابعت مرتبات ${ml(ym)} (${rows.length} موظف) لتاب «💼 المرتبات»؟ لو فيه ملف مرفوع للشهر ده هيتبدّل.`))return;
    C.payout=C.payout||{};C.payout[ym]={at:new Date().toISOString(),rows,src:'prl'};C.payroll=C.payroll||{};C.payroll[ym]=Object.fromEntries(rows.map(r=>[r.n,Math.round((r.net+r.loan)*100)/100]));NUT.data=null;await nutCfgSave(e.currentTarget)};
  const tr=$('#prTrk');if(tr)tr.onclick=async e=>{const b=e.currentTarget;b.disabled=true;b.textContent='بيسحب…';try{const rows=await prlFetchTrk(ym);M.trk={rows,src:'شيت الغيابات',at:new Date().toISOString()};PRL.stale=true;PRL.dirty=true;render()}catch(er){alert('ما قدرتش أوصل لشيت الغيابات: '+er.message);b.disabled=false;b.textContent='↻ اسحب من شيت الغيابات'}};
  const rq=$('#prReq');if(rq)rq.onclick=async e=>{const b=e.currentTarget;b.disabled=true;b.textContent='بيسحب…';try{const rows=await prlFetchReq(ym);M.req={rows,src:'الطلبات',at:new Date().toISOString()};PRL.stale=true;PRL.dirty=true;render()}catch(er){alert('ما قدرتش أسحب الطلبات: '+er.message);b.disabled=false;b.textContent='↻ اسحب من الطلبات'}};
  const tf=$('#prTrkF');if(tf)tf.onchange=async e=>{const f=e.target.files[0];if(!f)return;try{const bk=await prlReadBook(f);const t=PE.readTracker(bk.sheets,ym);if(!t)throw new Error('مفيش شيت الربع بتاع الشهر ده');M.trk={rows:t,src:f.name,at:new Date().toISOString()};PRL.stale=true;PRL.dirty=true;render()}catch(er){alert(er.message)}};
  const rf=$('#prReqF');if(rf)rf.onchange=async e=>{const f=e.target.files[0];if(!f)return;try{const bk=await prlReadBook(f);M.req={rows:PRL_PR.read(bk.sheets,ym),src:f.name,at:new Date().toISOString()};PRL.stale=true;PRL.dirty=true;render()}catch(er){alert(er.message)}};
  const df=$('#prDocF');if(df)df.onchange=async e=>{const fs=[...e.target.files];if(!fs.length)return;try{const files=(M.docerr&&M.docerr.files)||[];for(const f of fs){const bk=await prlReadBook(f);const id=PE.identify(bk);const rows=id.rows||[];if(!rows.length)throw new Error(f.name+': مش ملف أخطاء كومبليت');files.push({name:f.name,rows:rows.map(r=>({'التاريخ':r['التاريخ'],'اسم المريض':r['اسم المريض'],'نوع الخطأ':r['نوع الخطأ'],'الخدمة':r['الخدمة'],'الاسم في النظام':r['الاسم في النظام'],'المسؤول':r['المسؤول'],'عدد المواعيد':r['عدد المواعيد'],'عدد العمليات':r['عدد العمليات']}))})}M.docerr={files};PRL.stale=true;PRL.dirty=true;render()}catch(er){alert(er.message)}};
  const dx=$('#prDocX');if(dx)dx.onclick=()=>{delete M.docerr;PRL.stale=true;PRL.dirty=true;render()};
  const d2=$('#prDocF2');if(d2)d2.onchange=()=>{M.docErrFactor=+d2.value;PRL.stale=true;PRL.dirty=true;render()};
  const sf=$('#prSelf');if(sf)sf.onchange=()=>{PRL.cfg.rules.encSelfFrom=sf.value;PRL.stale=true;prlSaveCfg().then(()=>render())};
  document.querySelectorAll('[data-ef]').forEach(inp=>inp.onchange=()=>{const [i,f]=inp.dataset.ef.split('|');const e=PRL.cfg.employees[+i];const old=e[f];let v=inp.type==='checkbox'?inp.checked:inp.value;
    if(f==='active')v=inp.checked?true:false;else if(['basic','annual','shifts','shiftHours','extraHoursDaily'].includes(f))v=+v||0;if(String(old??'')===String(v))return;e[f]=v;(PRL.cfg.log=PRL.cfg.log||[]).push({at:new Date().toISOString(),emp:e.name,f,old:old??'',v});PRL.stale=true;PRL.cfgDirty=true});
  document.querySelectorAll('[data-al]').forEach(sl=>sl.onchange=()=>{if(!sl.value)return;const n=sl.dataset.al,v=sl.value==='__none'?'':sl.value;PRL.cfg.aliases=PRL.cfg.aliases||{};PRL.cfg.aliases[n]=v;(PRL.cfg.log=PRL.cfg.log||[]).push({at:new Date().toISOString(),emp:v||'—',f:'ربط اسم',old:n,v:v||'مش موظف'});PRL.stale=true;prlSaveCfg().then(()=>render())});
  const pn=$('#pnOk');if(pn)pn.onclick=()=>{const name=$('#pnN').value.trim();if(!name)return alert('اكتب الاسم');if((PRL.cfg.employees||[]).some(e=>e.name===name))return alert('الاسم ده موجود');
    const [hh,mm]=($('#pnT').value||'14:00').split(':').map(Number);const days=[...document.querySelectorAll('[data-pnd]')].filter(c=>c.checked).map(c=>+c.dataset.pnd);const H=+$('#pnH').value||8;
    const e={active:true,name,job:$('#pnJ').value,basic:+$('#pnB').value||0,annual:0,shifts:+$('#pnS').value||13,shiftHours:H,extraHoursDaily:0,senior:false,branch:$('#pnBr').value.trim(),gradYear:0,joinDate:$('#pnD').value||prlToday(),sched:{days,hours:H,start:hh*3600+mm*60}};
    if($('#pnJ').value==='Secretary')e.sched.dynamic={cutoff:46800,starts:[39600,54000]};
    PRL.cfg.employees.push(e);(PRL.cfg.log=PRL.cfg.log||[]).push({at:new Date().toISOString(),emp:name,f:'موظف جديد',old:'',v:e.job+' · '+e.basic});PRL.stale=true;prlSaveCfg().then(()=>render())};
  const cs=$('#prCfgSave');if(cs)cs.onclick=e=>prlSaveCfg(e.currentTarget).then(()=>{PRL.cfgDirty=false;render()});
  const imf=$('#prImpF');if(imf)imf.onchange=async e=>{const f=e.target.files[0];if(!f)return;prlImportJ(()=>f.text().then(JSON.parse))};
  const ims=$('#prImpS');if(ims)ims.onclick=()=>{const pw=($('#prImpP').value||'').trim().toLowerCase();if(!pw)return alert('اكتب الباسورد المؤقت');
    prlImportJ(async()=>{const r=await fetch('data/prl_import.enc?'+Date.now(),{cache:'no-store'});if(!r.ok)throw new Error('ملف النقل مش موجود على السيرفر');const E=await r.json();
      const km=await crypto.subtle.importKey('raw',new TextEncoder().encode(pw),'PBKDF2',false,['deriveKey']);
      const k=await crypto.subtle.deriveKey({name:'PBKDF2',salt:b64(E.salt),iterations:250000,hash:'SHA-256'},km,{name:'AES-GCM',length:256},false,['decrypt']);
      let pt;try{pt=await crypto.subtle.decrypt({name:'AES-GCM',iv:b64(E.iv)},k,b64(E.d))}catch(e){throw new Error('الباسورد المؤقت غلط')}
      return JSON.parse(await prlUngz(new Uint8Array(pt)))})};
}
// 💾 auto-save (Amgad 2/1): any change in the payroll tabs is saved by itself ~2s after leaving the field — no need to press «احفظ»
// (the «📋 كل التابات» tool already saves by itself). Failed save → retry every 30s; a conflict / half-loaded month stops and asks for a refresh.
const PRL_AS_MS=2000,PRL_AS_RETRY=30000;
function prlAsTxt(){const a=PRL._as||{};if(a.stop)return '⚠️ ما اتحفظش — '+esc(a.stop)+' · اعمل تحديث للصفحة';if(a.busy)return '💾 بيتحفظ…';if(a.err)return '⚠️ ما اتحفظش — بيحاول تاني';if(PRL.dirty||PRL.cfgDirty)return '✏️ هيتحفظ لوحده';return a.at?'✓ اتحفظ تلقائي':''}
function prlAsShow(){const el=document.getElementById('prlAsSt');if(el)el.innerHTML=prlAsTxt();const b=document.getElementById('prSave');if(b&&!b.disabled)b.className=PRL.dirty?'pri':''}
function prlAsTyping(){const a=document.activeElement;return !!a&&/^(INPUT|TEXTAREA)$/.test(a.tagName)&&!/^(button|checkbox|radio|file|submit)$/i.test(a.type||'')}
async function prlAsRun(force){const A=PRL._as=PRL._as||{};if(A.busy||A.stop||!PRL.loaded||!PRL.keyOk)return;
  const need=PRL.dirty||PRL.cfgDirty;if(!need){A.dYm=null;return}
  if(PRL.dirty&&!A.dYm)A.dYm=PRL.ym;
  if(!force){if(prlAsTyping()||Date.now()-(A.last||0)<PRL_AS_MS||(A.err&&Date.now()-A.err<PRL_AS_RETRY))return}
  A.busy=true;prlAsShow();
  try{if(PRL.cfgDirty){await prlSaveCfg(null,true);PRL.cfgDirty=false}
    if(PRL.dirty){const ym=A.dYm||PRL.ym;if(PRL.mons[ym]){const isNew=!(PRL.idx.mons||[]).includes(ym);await prlSaveMon(ym,null,true);if(isNew)setTimeout(prlAutoIn,300)}else PRL.dirty=false}
    A.dYm=null;A.err=0;A.at=Date.now()}
  catch(e){const m=String(e&&e.message||e);if(/doc not loaded|verify failed|المفتاح/.test(m)||(PRL.badDocs||[]).length)A.stop=/المفتاح/.test(m)?'المفتاح مش متأكد منه':'الشهر اتعدّل من مكان تاني أو ما اتحمّلش كامل';else A.err=Date.now();console.warn('autosave',e)}
  finally{A.busy=false;prlAsShow()}}
async function prlAsFlush(){for(let i=0;i<40&&PRL._as&&PRL._as.busy;i++)await new Promise(r=>setTimeout(r,250));if(PRL.dirty||PRL.cfgDirty)await prlAsRun(true)}
['input','change'].forEach(ev=>document.addEventListener(ev,()=>{(PRL._as=PRL._as||{}).last=Date.now()},true));
document.addEventListener('focusout',()=>{(PRL._as=PRL._as||{}).last=Date.now()},true);
setInterval(()=>{const A=PRL._as=PRL._as||{},was=!!A.dirtySeen,now=!!(PRL.dirty||PRL.cfgDirty);A.dirtySeen=now;if(now&&!was){A.last=Math.max(A.last||0,Date.now()-PRL_AS_MS+800);if(PRL.dirty&&!A.dYm)A.dYm=PRL.ym}prlAsShow();prlAsRun()},1000);
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='hidden')prlAsRun(true)});
window.addEventListener('beforeunload',e=>{if(PRL.dirty||PRL.cfgDirty){e.preventDefault();e.returnValue=''}});
{const st=document.createElement('style');st.textContent='.prl-drop{display:inline-block;padding:5px 12px;border:1px dashed var(--brd);border-radius:8px;cursor:pointer;margin:4px 0}';document.head.appendChild(st)}
window.PRL=PRL;window.prlD=()=>D;window.prlTypeName=t=>{const T=(typeof RAW!=="undefined"&&RAW&&RAW.types)||(typeof TYPE_MAP!=="undefined"?TYPE_MAP:{});return T[t]||t};window.prlData=prlData;window.prlPut=prlPut;window.prlCompute=prlCompute;
VIEWS.prl=[vPrl,cPrl];
// Encounters written by someone else (rule from cfg.rules.encSelfFrom): who lost how many, and file completion under the new vs old rule
function prlEncReport(ym,P){const B=(P.dataInfo||{}).encBy||{};if(!Object.keys(B).length)return '';
  let P2=null;try{window.PRL_ENC_ALL=true;P2=prlCompute(ym)}catch(e){console.warn(e)}finally{window.PRL_ENC_ALL=false}
  const res=PE.makeResolver(prlCfgFor(ym));const pct=(d,r)=>r?Math.round(d/r*100)+'%':'—';
  const rows=Object.entries(B).map(([doc,by])=>{const n=res(doc)||doc,x=P.emps.find(e=>e.name===n),y=P2&&P2.emps.find(e=>e.name===n);const lost=Object.values(by).reduce((s,v)=>s+v,0);
    return {n,lost,by:Object.entries(by).sort((a,b)=>b[1]-a[1]).map(([w,c])=>`${esc(w)} (${c})`).join('، '),now:x?`${x.fileDone} من ${x.fileReq} · ${pct(x.fileDone,x.fileReq)}`:'—',old:y?`${y.fileDone} من ${y.fileReq} · ${pct(y.fileDone,y.fileReq)}`:'—'}}).sort((a,b)=>b.lost-a.lost);
  return `<div class="card"><h3>📝 Encounters اتكتبت بإيد حد تاني<small>من ${ml((PRL.cfg.rules||{}).encSelfFrom||'2026-11')}: الـ Encounter بيتحسب للدكتور بس لو هو اللي كتبه · ده بيأثر على نسبة استكمال الملفات</small></h3>
   ${tableHTML(['الدكتور',{t:'اتشال له',n:1},'كتبهم مين','الملفات بالقاعدة الجديدة','لو اتحسبوا (القديمة)'],rows.map(r=>[esc(r.n),r.lost,r.by,r.now,r.old]),{h:320})}</div>`}

function prlNewEmps(ym){let P;try{P=prlGet1(ym)}catch(e){return []}if(!P)return [];const U=P.unknown||{},al=(PRL.cfg&&PRL.cfg.aliases)||{},o=new Set();
  for(const k of ['attendance','doctors','tracker','notes','loans','docerr'])for(const n of (U[k]||[]))if(n&&!(n in al))o.add(n);return [...o]}

// tracker sheet + leave/permission requests come in on their own (no «ارفع»): fetched when a month doesn't have them yet,
// and refreshed for the latest open month if older than 3 hours. Closed months are never touched.
async function prlAutoIn(){PRL._ai=PRL._ai||{};const open=Object.keys(PRL.mons||{}).filter(m=>m>=PRL_FROM&&PRL.mons[m]&&PRL.mons[m].status!=='closed').sort(),last=open[open.length-1];
  const old=t=>!t||!t.at||Date.now()-Date.parse(t.at)>3*3600e3;
  for(const ym of open){if(PRL._ai[ym])continue;PRL._ai[ym]=1;const M=PRL.mons[ym];let ch=false;
    if(!M.trk||(ym===last&&old(M.trk)))try{const rows=await prlFetchTrk(ym);if(rows&&(rows.length||!M.trk)){M.trk={rows,src:'شيت الغيابات',at:new Date().toISOString()};ch=true}prlAiSt(ym,'trk','✓ '+rows.length+' سطر')}catch(e){console.warn('trk',ym,e);prlAiSt(ym,'trk','⚠️ '+(e.message||e))}
    if(!M.req||(ym===last&&old(M.req)))try{const rows=await prlFetchReq(ym);if(rows&&(rows.length||!M.req)){M.req={rows,src:'الطلبات',at:new Date().toISOString()};ch=true}prlAiSt(ym,'req','✓ '+rows.length+' طلب')}catch(e){console.warn('req',ym,e);prlAiSt(ym,'req','⚠️ '+(e.message||e))}
    if(ch){PRL.stale=true;PRL.P=null;try{await prlSaveMon(ym)}catch(e){console.warn(e)}try{window.prlToolRefresh&&window.prlToolRefresh()}catch(e){}if(S.tab==='prl'&&PRL.sub!=='tool')render()}}}
function prlAiSt(ym,k,t){(PRL._aiSt=PRL._aiSt||{})[ym]=Object.assign((PRL._aiSt||{})[ym]||{},{[k]:t});const el=document.getElementById('prlAiSt');if(el)el.innerHTML=prlAiStHTML()}
function prlAiStHTML(){const S2=PRL._aiSt||{};const t=Object.entries(S2).map(([ym,o])=>`${ml(ym)}: التريكر ${esc(o.trk||'…')} · الطلبات ${esc(o.req||'…')}`).join(' — ');return t+(/⚠️/.test(t)?' <button onclick="prlAiRetry()">↻ اسحب تاني</button>':'')}
// read a Google Apps Script web app: plain GET first (CORS), then JSONP, a couple of tries — weak mobile connections drop one or the other
async function prlGetJ(url,params,timeout){const qs=o=>Object.entries(o).map(([k,v])=>k+'='+encodeURIComponent(v)).join('&');let last;
  for(let t=0;t<3;t++){
    try{const ac=new AbortController(),tm=setTimeout(()=>ac.abort(),timeout||45000);try{const r=await fetch(url+'?'+qs(Object.assign({},params,{t:Date.now()})),{signal:ac.signal});const x=(await r.text()).trim();
      const j=JSON.parse(x.replace(/^[\w$.]+\(([\s\S]*)\);?$/,'$1'));if(j&&typeof j==='object')return j}finally{clearTimeout(tm)}}catch(e){last=e}
    try{return await new Promise((res,rej)=>{const cb='_prj'+Date.now()+Math.floor(Math.random()*1e6),sc=document.createElement('script');const tm=setTimeout(()=>{delete window[cb];rej(new Error('timeout'))},timeout||45000);
      window[cb]=x=>{clearTimeout(tm);delete window[cb];try{sc.remove()}catch(e){}res(x)};sc.onerror=()=>{clearTimeout(tm);rej(new Error('net'))};sc.src=url+'?'+qs(Object.assign({},params,{callback:cb}));document.head.appendChild(sc)})}catch(e){last=e}
    await new Promise(r=>setTimeout(r,1500*(t+1)))}
  throw new Error(last&&last.name==='AbortError'?'timeout':((last&&last.message)||'net'))}
// retry button for the auto-fetch line
function prlAiRetry(){PRL._ai={};PRL._aiSt={};const el=document.getElementById('prlAiSt');if(el)el.textContent='بيسحب…';prlAutoIn()}
