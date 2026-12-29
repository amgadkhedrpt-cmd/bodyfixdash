/* 👥 الحضور — الشكل الجديد (قرار أمجد 29/12)
   - «مين مش موجود»: النهارده · بكره · بعد بكره · الأسبوع ده · الأسبوع الجاي — الهرم والدقي جنب بعض، وكل فرع:
     دكاترة رجالة · دكاترة ستات · مساعدين · سكرتارية (+ أوفر تايم).
   - «الشهر لكل موظف»: غياب مخطط/مفاجئ/نص يوم + الأذونات (مرات · ساعات) + الأوفر تايم بالساعات، ودوسة = التفاصيل.
   - «➕ سجّل»: نفس أكواد الشيت بالظبط (المرتبات زي ما هي) + الساعات في الملاحظة «⏱2س».
   - التصنيف (فرع + نوع) للمدير بس: بيتحفظ في شيت الطلبات «ATTROLE|اسم» — الدكاترة بيتخمّنوا من شيتات التثبيت.
   بيقرا ATT_DATA / ATT_NOTES / ATT_CODES / attUrlFor من index.html. */
(function(){
'use strict';
var W = window;
var DAY = ['الأحد','الاتنين','التلات','الأربع','الخميس','الجمعة','السبت'];
var MON = ['','يناير','فبراير','مارس','أبريل','مايو','يونيو','يوليو','أغسطس','سبتمبر','أكتوبر','نوفمبر','ديسمبر'];
var ROLES = [['md','دكاترة رجالة','#60a5fa','👨‍⚕️'],['fd','دكاترة ستات','#f472b6','👩‍⚕️'],['as','مساعدين','#a78bfa','🧑‍🔧'],['se','سكرتارية','#fbbf24','💁']];
var ROLE_OTHER = ['ot','تاني','#94a3b8','👤'];
var BRS = [['haram','الهرم — BODYFIX Center'],['dokki','الدقي — FIX ZONE']];
var SEC_SEED = {'dalia':'haram','nada abdel razik':'haram','engy mamdouh':'haram','bassant':'dokki','georgina farid':'dokki'};

function esc(s){ return String(s==null?'':s).replace(/[&<>"']/g,function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]; }); }
function ymd(d){ return d.getFullYear()+'-'+('0'+(d.getMonth()+1)).slice(-2)+'-'+('0'+d.getDate()).slice(-2); }
function pd(s){ var a=s.split('-'); return new Date(+a[0],+a[1]-1,+a[2],12); }
function dl(s){ var d=pd(s); return DAY[d.getDay()]+' '+d.getDate()+'/'+(d.getMonth()+1); }
function norm(s){ return (typeof _attNorm==='function')?_attNorm(s):String(s||'').toLowerCase().trim(); }
function fmtH(h){ if(h==null) return ''; var x=Math.round(h*2)/2; return (x===0.5?'نص ساعة':x===1?'ساعة':x===2?'ساعتين':(x+' س')); }
function fmtHs(h){ return (Math.round(h*2)/2)+' س'; }

/* ---------- الكود والملحوظة لموظف في يوم ---------- */
function codeOn(emp, d){ var q=Math.ceil((+d.slice(5,7))/3), Q=(W.ATT_DATA||{})[q]||{}; return String((Q[emp]||{})[d]||'').replace(/\s+/g,' ').trim(); }
function noteOn(emp, d){ return ((W.ATT_NOTES||{})[emp+'|'+d])||''; }
/* ساعات الإذن/الأوفر تايم من الملحوظة: «⏱2س» (الجديد) أو «من ٣ ل ٤» / «٨–١٠ م» / «ساعتين» (القديم) */
function hrs(note){
  if(!note) return null;
  var t=String(note).replace(/[٠-٩]/g,function(c){ return '٠١٢٣٤٥٦٧٨٩'.indexOf(c); });
  var m=t.match(/⏱\s*(\d+(?:\.\d+)?)/); if(m) return +m[1];
  if(/الحضور من|العمل من|حضور\s*\d+\s*و\s*انصراف|حضور \d+ وانصراف/.test(t)) return null;   // ده ميعاد الشغل مش مدة الإذن
  m=t.match(/(\d{1,2})(?::(\d{2}))?\s*(?:لـ|ل|الى|إلى|-|–|—|to)\s*(\d{1,2})(?::(\d{2}))?/);
  if(m){ var f=+m[1]+(+m[2]||0)/60, e=+m[3]+(+m[4]||0)/60; if(e<=f) e+=12; var h=e-f; if(h>0&&h<=8) return Math.round(h*2)/2; }
  if(/ساعتين/.test(t)) return 2;
  if(/نص\s*ساع/.test(t)) return 0.5;
  m=t.match(/(\d+(?:\.\d+)?)\s*(?:ساعات|ساعة|ساعه)/); if(m) return +m[1];
  if(/ساع[ةه]/.test(t)) return 1;
  return null;
}
function reason(note){
  return String(note||'').replace(/⏱\s*[\d.]+\s*س/g,'').replace(/\(?\s*(?:[–-]\s*)?(?:موافقة|بتعليمات|بقرار|من الداشبورد)[^)]*\)?/g,'')
    .replace(/[–—-]\s*$/,'').replace(/^\s*[أإا]جاز[ةه]\s*[–—-]?\s*/,'').replace(/\s+/g,' ').trim().slice(0,40);
}
/* نوع القيد */
function kind(c){ return c==='غ ط'?'abs':c==='غ ئ'?'sud':c==='غ ن'?'half':c==='ن'?'perm':/^ض/.test(c)?'ot':c==='ت'?'late':c==='خ'?'err':c?'unk':''; }
var KCLS = {abs:['#60a5fa','#3b82f6'],sud:['#f87171','#ef4444'],half:['#fb923c','#f97316'],perm:['#fbbf24','#f59e0b'],ot:['#34d399','#10b981'],late:['#f472b6','#ec4899'],err:['#94a3b8','#64748b'],unk:['#94a3b8','#64748b']};
function sudCount(emp, d){ var p=d.slice(0,7), q=Math.ceil((+d.slice(5,7))/3), E=((W.ATT_DATA||{})[q]||{})[emp]||{}, n=0; Object.keys(E).forEach(function(k){ if(k.slice(0,7)===p&&k<=d&&String(E[k]).replace(/\s+/g,' ').trim()==='غ ئ') n++; }); return n; }
function desc(emp, d, c, note){
  var k=kind(c), r=reason(note), h=hrs(note);
  if(k==='abs') return 'إجازة'+(r?' ('+r+')':'');
  if(k==='sud'){ var n=sudCount(emp,d); return 'غياب مفاجئ'+(n>=2?' ⚠️ مرة '+n+' الشهر ده':''); }
  if(k==='half') return 'نص يوم'+(r?' ('+r+')':'');
  if(k==='perm') return 'إذن'+(h?' '+fmtH(h):'')+(r?' — '+r:'');
  if(k==='ot') return 'أوفر تايم '+(c==='ض ي'?'يوم كامل':c==='ض ن'?'نص يوم':fmtH(h||1));
  if(k==='late') return 'تأخير';
  if(k==='err') return 'خطأ إدخال';
  return '❔ كود مش معروف «'+c+'»';
}
function chip(txt, k){ var c=KCLS[k]||KCLS.unk; return '<span style="display:inline-block;padding:3px 9px;border-radius:20px;margin:2px;font-size:.62rem;background:'+c[1]+'22;color:'+c[0]+';border:1px solid '+c[1]+'66">'+txt+'</span>'; }

/* ---------- التصنيف (فرع + نوع) ---------- */
W.ATT_ROLES = {};
try{ W.ATT_ROLES = JSON.parse(localStorage.getItem('attRoles')||'{}'); }catch(e){}
var GUESS = null;
function guessBuild(){
  GUESS = {};
  var add=function(list, br){ (list||[]).forEach(function(d){ var e=null; try{ e=(typeof attLinkFor==='function')?attLinkFor(d.name):null; }catch(x){} if(e&&!GUESS[e]) GUESS[e]={br:br, r:d.gender==='female'?'fd':'md'}; }); };
  add(W.DR_HARAM_STATIC,'haram'); add(W.DR_DOKKI_STATIC,'dokki');
  if(!(W.DR_HARAM_STATIC||[]).length && !(W.DR_DOKKI_STATIC||[]).length && (W.DR||[]).length) add(W.DR, W.CURRENT_BRANCH==='dokki'?'dokki':'haram');
  empList().forEach(function(e){ var b=SEC_SEED[norm(e)]; if(b&&!GUESS[e]) GUESS[e]={br:b, r:'se'}; });
}
function roleOf(emp){
  var v=W.ATT_ROLES[emp]; if(v){ var a=String(v).split('|'); return {br:a[0]||'', r:a[1]||'', saved:1}; }
  if(!GUESS) guessBuild();
  var g=GUESS[emp]; return g?{br:g.br, r:g.r, guess:1}:null;
}
function rolesLoad(){
  if(typeof reqAllShared!=='function'||typeof REQ_SCRIPT_URL==='undefined'||!REQ_SCRIPT_URL) return;
  var cb='_attroles_'+Date.now();
  W[cb]=function(data){ try{ delete W[cb]; }catch(e){}
    var r=(data&&data.reasons)||{}, any=0;
    Object.keys(r).forEach(function(k){ if(k.indexOf('ATTROLE|')===0){ var v=String(r[k]||'').trim(), e=k.slice(8); if(v) W.ATT_ROLES[e]=v; else delete W.ATT_ROLES[e]; any=1; } });
    try{ localStorage.setItem('attRoles', JSON.stringify(W.ATT_ROLES)); }catch(e){}
    if(any) renderAll();
  };
  reqAllShared(cb);
}
function roleSave(emp, br, r, st){
  var v=(br||r)?(br+'|'+r):'';
  if(v) W.ATT_ROLES[emp]=v; else delete W.ATT_ROLES[emp];
  try{ localStorage.setItem('attRoles', JSON.stringify(W.ATT_ROLES)); }catch(e){}
  renderAll(true);
  if(typeof REQ_SCRIPT_URL==='undefined'||!REQ_SCRIPT_URL){ if(st) st.textContent='⚠️ على الجهاز ده بس'; return; }
  if(st){ st.style.color='var(--am)'; st.textContent='⏳'; }
  var cb='_attrs_'+Date.now()+Math.floor(Math.random()*999), sc=document.createElement('script'), done=false;
  var t=setTimeout(function(){ if(done) return; done=true; try{document.head.removeChild(sc);}catch(e){} if(st) st.textContent='⚠️ ما اتحفظش'; },15000);
  W[cb]=function(res){ if(done) return; done=true; clearTimeout(t); try{document.head.removeChild(sc);}catch(e){} try{ delete W[cb]; }catch(e){}
    if(st){ if(res&&res.ok){ st.style.color='var(--g)'; st.textContent='✅'; } else { st.style.color='var(--r)'; st.textContent='⚠️'; } } };
  if(typeof reqAllStale==='function') reqAllStale();
  sc.src=REQ_SCRIPT_URL+'?action=saveAction&reqId='+encodeURIComponent('ATTROLE|'+emp)+'&decision=attrole&reason='+encodeURIComponent(v)+'&callback='+cb;
  document.head.appendChild(sc);
}
function isMgr(){ try{ if(typeof mkIsMgr==='function') return !!mkIsMgr(); if(typeof planRoleAdmin==='function') return !!planRoleAdmin(); }catch(e){} return false; }
function empList(){
  var out=[], seen={};
  try{ (typeof attEmpList==='function'?attEmpList():[]).forEach(function(e){ e=String(e||'').trim(); if(e&&!seen[e]){ seen[e]=1; out.push(e); } }); }catch(e){}
  return out;
}

/* ---------- الفترات ---------- */
function nextWork(d, n){ d=new Date(d.getTime()); while(n>0){ d.setDate(d.getDate()+1); if(d.getDay()!==5) n--; } return d; }
function weekOf(d){ d=new Date(d.getTime()); if(d.getDay()===5) d.setDate(d.getDate()+1); while(d.getDay()!==6) d.setDate(d.getDate()-1); var L=[]; for(var i=0;i<7;i++){ var x=new Date(d.getTime()); x.setDate(d.getDate()+i); if(x.getDay()!==5) L.push(ymd(x)); } return L; }
var PER = [['t','النهارده'],['n1','بكره'],['n2','بعد بكره'],['w','الأسبوع ده'],['w2','الأسبوع الجاي']];
function perDays(p){
  var now=new Date(); now.setHours(12,0,0,0);
  if(p==='t') return [ymd(now)];
  if(p==='n1') return [ymd(nextWork(now,1))];
  if(p==='n2') return [ymd(nextWork(now,2))];
  if(p==='w') return weekOf(now);
  var nx=new Date(now.getTime()); nx.setDate(nx.getDate()+7); if(now.getDay()===5) nx=new Date(now.getTime()+864e5*8);
  return weekOf(nx);
}
function perLabel(p){ var D=perDays(p); return D.length===1?dl(D[0]):(dl(D[0])+' ← '+dl(D[D.length-1])); }
/* الداتا محمّلة للأيام دي؟ */
function dataState(days){
  var need={}, miss=[];
  days.forEach(function(d){ need[d.slice(0,4)+'|'+Math.ceil((+d.slice(5,7))/3)]=1; });
  Object.keys(need).forEach(function(k){ var y=k.split('|')[0]; if(!(W.ATT_LOADED||{})[k]) miss.push(y); });
  if(!miss.length) return {ok:1};
  var noUrl=miss.filter(function(y){ return !attUrlFor(y); });
  return noUrl.length?{nourl:noUrl[0]}:{wait:1};
}

/* ---------- «مين مش موجود» ---------- */
var AWAY_P = 't'; try{ AWAY_P=localStorage.getItem('attAwayP')||'t'; }catch(e){}
function rowsFor(days){
  /* [{emp, d, c, note, k, br, r}] */
  var out=[], emps={};
  days.forEach(function(d){ var q=Math.ceil((+d.slice(5,7))/3), Q=(W.ATT_DATA||{})[q]||{};
    Object.keys(Q).forEach(function(emp){ var c=codeOn(emp,d); if(!c||c==='-') return; var ro=roleOf(emp); if(ro&&ro.r==='x') return;
      out.push({emp:emp, d:d, c:c, note:noteOn(emp,d), k:kind(c), br:ro?ro.br:'', r:ro?ro.r:''}); emps[emp]=1; }); });
  return out;
}
function roleMeta(r){ for(var i=0;i<ROLES.length;i++) if(ROLES[i][0]===r) return ROLES[i]; return ROLE_OTHER; }
function countIn(br, r){ var n=0; empList().forEach(function(e){ var ro=roleOf(e); if(ro&&ro.br===br&&ro.r===r) n++; }); return n; }
function awayHTML(){
  var p=AWAY_P, days=perDays(p), st=dataState(days);
  var h='<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px">'+PER.map(function(x){ var on=x[0]===p;
      return '<button onclick="attAwaySet(\''+x[0]+'\')" style="padding:6px 12px;border-radius:9px;border:1px solid '+(on?'#38bdf8':'var(--brd)')+';background:'+(on?'rgba(56,189,248,.12)':'transparent')+';color:'+(on?'#38bdf8':'var(--txt)')+';font-family:Cairo,sans-serif;font-size:.66rem;font-weight:'+(on?800:600)+';cursor:pointer">'+x[1]+(on?' <span style="opacity:.75;font-weight:600">('+perLabel(x[0])+')</span>':'')+'</button>'; }).join('')+'</div>';
  if(st.nourl) return h+'<div style="color:var(--am);font-size:.66rem;padding:8px 0">'+esc(attNoUrlMsg(st.nourl))+'</div>';
  if(st.wait) return h+'<div style="color:var(--mute);font-size:.66rem;padding:8px 0">⏳ بيحمّل الحضور…</div>';
  var R=rowsFor(days), single=days.length===1;
  if(single && pd(days[0]).getDay()===5) h+='<div style="color:var(--mute);font-size:.62rem;margin-bottom:6px">الجمعة إجازة</div>';
  h+='<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:10px">';
  BRS.forEach(function(b){
    var BR=R.filter(function(x){ return x.br===b[0]; }), away=BR.filter(function(x){ return x.k!=='ot'; });
    var nAway={}, nPerm=0; away.forEach(function(x){ if(x.k==='perm') nPerm++; else nAway[x.emp]=1; });
    h+='<div style="background:var(--card);border:1px solid var(--brd);border-radius:12px;padding:12px">'+
      '<div style="font-weight:800;font-size:.76rem;margin-bottom:8px">🏥 '+b[1]+' <span style="color:var(--mute);font-size:.6rem;font-weight:600">'+
      (single?(Object.keys(nAway).length+' مش موجود'+(nPerm?' · '+nPerm+' إذن':'')):(away.length+' قيد'))+'</span></div>';
    if(single){
      ROLES.forEach(function(ro){
        var L=away.filter(function(x){ return x.r===ro[0]; }), tot=countIn(b[0],ro[0]), out={}; L.forEach(function(x){ if(x.k!=='perm'&&x.k!=='late') out[x.emp]=1; });
        h+='<div style="background:var(--sur);border-radius:9px;padding:7px 9px;margin-bottom:6px;border-right:3px solid '+ro[2]+'">'+
          '<div style="display:flex;justify-content:space-between;font-weight:700;font-size:.64rem;margin-bottom:3px"><span>'+ro[3]+' '+ro[1]+'</span><span style="color:var(--mute);font-weight:600">'+Object.keys(out).length+(tot?' من '+tot:'')+'</span></div>'+
          (L.length?L.map(function(x){ return chip(esc(x.emp)+' — '+esc(desc(x.emp,x.d,x.c,x.note)), x.k); }).join(''):'<span style="color:var(--g);font-size:.6rem">✅ الكل موجود</span>')+'</div>';
      });
      var oth=away.filter(function(x){ return ROLES.every(function(r){ return r[0]!==x.r; }); });
      if(oth.length) h+='<div style="background:var(--sur);border-radius:9px;padding:7px 9px;margin-bottom:6px;border-right:3px solid #94a3b8"><div style="font-weight:700;font-size:.64rem;margin-bottom:3px">👤 تاني</div>'+oth.map(function(x){ return chip(esc(x.emp)+' — '+esc(desc(x.emp,x.d,x.c,x.note)), x.k); }).join('')+'</div>';
      var OT=BR.filter(function(x){ return x.k==='ot'; });
      if(OT.length) h+='<div style="background:var(--sur);border-radius:9px;padding:7px 9px;border-right:3px solid #34d399"><div style="display:flex;justify-content:space-between;font-weight:700;font-size:.64rem;margin-bottom:3px"><span>🟢 أوفر تايم</span><span style="color:var(--mute)">'+OT.length+'</span></div>'+OT.map(function(x){ return chip(esc(x.emp)+' — '+esc(desc(x.emp,x.d,x.c,x.note)), 'ot'); }).join('')+'</div>';
    } else {
      var byD={}; BR.forEach(function(x){ (byD[x.d]=byD[x.d]||[]).push(x); });
      var ds=Object.keys(byD).sort();
      if(!ds.length) h+='<div style="color:var(--g);font-size:.62rem">✅ مفيش غياب ولا أذونات الأسبوع ده</div>';
      ds.forEach(function(d){
        var L=byD[d].sort(function(a,b){ return ROLES.map(function(r){return r[0];}).indexOf(a.r)-ROLES.map(function(r){return r[0];}).indexOf(b.r); });
        h+='<div style="font-weight:800;color:#38bdf8;font-size:.64rem;margin:7px 0 2px">'+dl(d)+'</div>'+L.map(function(x){ return chip(roleMeta(x.r)[3]+' '+esc(x.emp)+' — '+esc(desc(x.emp,x.d,x.c,x.note)), x.k); }).join('');
      });
      var T={abs:0,half:0,perm:0,ph:0,ot:0}; BR.forEach(function(x){ if(x.k==='abs'||x.k==='sud') T.abs++; else if(x.k==='half') T.half++; else if(x.k==='perm'){ T.perm++; T.ph+=hrs(x.note)||0; } else if(x.k==='ot') T.ot++; });
      if(BR.length) h+='<div style="color:var(--mute);font-size:.6rem;margin-top:7px">الإجمالي: '+[T.abs?T.abs+' غياب':'',T.half?T.half+' نص يوم':'',T.perm?T.perm+' إذن'+(T.ph?' ('+fmtHs(T.ph)+')':''):'',T.ot?T.ot+' أوفر تايم':''].filter(Boolean).join(' · ')+'</div>';
    }
    h+='</div>';
  });
  h+='</div>';
  var un=R.filter(function(x){ return !x.br; });
  if(un.length){ var U={}; un.forEach(function(x){ U[x.emp]=1; });
    h+='<div style="margin-top:8px;background:rgba(148,163,184,.08);border:1px dashed var(--brd);border-radius:10px;padding:8px 10px;font-size:.62rem">❔ <b>مش متصنفين</b> (مش معروف فرعهم أو شغلتهم): '+
      un.map(function(x){ return chip(esc(x.emp)+(single?'':' · '+dl(x.d))+' — '+esc(desc(x.emp,x.d,x.c,x.note)), x.k); }).join('')+
      (isMgr()?' <button onclick="attRolesOpen()" style="margin-right:6px;background:transparent;border:1px solid var(--brd);border-radius:7px;color:var(--txt);font-family:Cairo,sans-serif;font-size:.58rem;padding:2px 8px;cursor:pointer">⚙️ صنّفهم</button>':'')+'</div>'; }
  return h;
}
W.attAwaySet = function(p){ AWAY_P=p; try{ localStorage.setItem('attAwayP',p); }catch(e){} attAwayRenderAll(); };
W.attAwayRenderAll = function(){
  ['att-away-ov','att-away-tab'].forEach(function(id){ var el=document.getElementById(id); if(!el) return; try{ el.innerHTML=awayHTML(); }catch(e){ el.innerHTML='<div style="color:var(--r);font-size:.62rem">⚠️ '+esc(e.message)+'</div>'; } });
};

/* ---------- «الشهر لكل موظف» ---------- */
var MS = {y:new Date().getFullYear(), m:new Date().getMonth()+1, all:false, open:null};
function monthDays(y,m){ var n=new Date(y,m,0).getDate(), L=[]; for(var d=1;d<=n;d++) L.push(y+'-'+('0'+m).slice(-2)+'-'+('0'+d).slice(-2)); return L; }
function yearsAvail(){ var Y={2026:1}; Object.keys(W.ATT_URLS||{}).forEach(function(y){ Y[y]=1; }); Y[new Date().getFullYear()]=1; return Object.keys(Y).map(Number).sort(); }
W.attMonthSet = function(k, v){
  if(k==='y'||k==='m'){ MS[k]=+v; MS.open=null; W.ATT_YEAR=MS.y; var q=Math.ceil(MS.m/3); if(!(W.ATT_LOADED||{})[MS.y+'|'+q] && attUrlFor(MS.y)) fetchAttData(q, MS.y); }
  else if(k==='all') MS.all=!MS.all;
  else if(k==='open') MS.open=(MS.open===v?null:v);
  attMonthRender();
};
W.attMonthRender = function(){
  var el=document.getElementById('att-month'); if(!el) return;
  var y=MS.y, m=MS.m, days=monthDays(y,m), st=dataState([days[0]]);
  var h='<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px"><b style="font-size:.76rem">📊 الشهر لكل موظف</b>'+
    '<select class="fsel" onchange="attMonthSet(\'m\',this.value)" style="width:auto">'+MON.slice(1).map(function(n,i){ return '<option value="'+(i+1)+'"'+(i+1===m?' selected':'')+'>'+n+'</option>'; }).join('')+'</select>'+
    '<select class="fsel" onchange="attMonthSet(\'y\',this.value)" style="width:auto">'+yearsAvail().map(function(v){ return '<option'+(v===y?' selected':'')+'>'+v+'</option>'; }).join('')+'</select>'+
    '<label style="font-size:.6rem;color:var(--mute);cursor:pointer"><input type="checkbox" onchange="attMonthSet(\'all\')"'+(MS.all?' checked':'')+'> كل الموظفين (حتى اللي مالهمش قيود)</label>'+
    '<span style="font-size:.58rem;color:var(--mute)">دوس على الاسم للتفاصيل</span></div>';
  if(st.nourl){ el.innerHTML=h+'<div style="color:var(--am);font-size:.66rem">'+esc(attNoUrlMsg(st.nourl))+'</div>'; return; }
  if(st.wait){ el.innerHTML=h+'<div style="color:var(--mute);font-size:.66rem">⏳ بيحمّل…</div>'; return; }
  var q=Math.ceil(m/3), Q=(W.ATT_DATA||{})[q]||{}, S={};
  Object.keys(Q).forEach(function(emp){ days.forEach(function(d){ var c=codeOn(emp,d); if(!c||c==='-') return; var s=S[emp]||(S[emp]={abs:0,sud:0,half:0,perm:0,ph:0,otd:0,oth:0,late:0,unk:0,L:[]}), k=kind(c), note=noteOn(emp,d), hh=hrs(note);
    if(k==='abs') s.abs++; else if(k==='sud') s.sud++; else if(k==='half') s.half++; else if(k==='perm'){ s.perm++; s.ph+=hh||0; }
    else if(k==='ot'){ if(c==='ض ي') s.otd+=1; else if(c==='ض ن') s.otd+=0.5; else s.oth+=hh||1; } else if(k==='late') s.late++; else if(k==='unk') s.unk++;
    s.L.push({d:d,c:c,note:note,k:k}); }); });
  var emps=Object.keys(S);
  if(MS.all) empList().forEach(function(e){ if(emps.indexOf(e)<0) emps.push(e); });
  emps=emps.filter(function(e){ var ro=roleOf(e); return !(ro&&ro.r==='x'); });
  var ordBr=function(e){ var ro=roleOf(e); return ro?(ro.br==='haram'?0:ro.br==='dokki'?1:2):2; };
  var ordR=function(e){ var ro=roleOf(e), i=ro?ROLES.map(function(r){return r[0];}).indexOf(ro.r):-1; return i<0?9:i; };
  emps.sort(function(a,b){ return ordBr(a)-ordBr(b)||ordR(a)-ordR(b)||a.localeCompare(b); });
  var td='padding:6px 5px;border-bottom:1px solid var(--brd);text-align:center;font-size:.64rem';
  var otTxt=function(s){ var p=[]; if(s.otd) p.push((s.otd===1?'يوم':s.otd===0.5?'نص يوم':s.otd+' يوم')); if(s.oth) p.push(fmtHs(s.oth)); return p.join(' + ')||'—'; };
  var T={abs:0,sud:0,half:0,perm:0,ph:0,otd:0,oth:0};
  var body='', lastBr=null;
  emps.forEach(function(e){
    var s=S[e]||{abs:0,sud:0,half:0,perm:0,ph:0,otd:0,oth:0,late:0,unk:0,L:[]}, ro=roleOf(e), br=ro?ro.br:'';
    if(br!==lastBr){ lastBr=br; body+='<tr><td colspan="6" style="'+td+';text-align:right;font-weight:800;color:#38bdf8;background:var(--sur)">'+(br==='haram'?'🏥 الهرم':br==='dokki'?'🏥 الدقي':'❔ مش متصنف')+'</td></tr>'; }
    ['abs','sud','half','perm','ph','otd','oth'].forEach(function(k){ T[k]+=s[k]; });
    var open=MS.open===e, rm=ro?roleMeta(ro.r):null;
    body+='<tr onclick="attMonthSet(\'open\','+esc(JSON.stringify(e)).replace(/&quot;/g,'&quot;')+')" style="cursor:pointer;'+(open?'background:rgba(56,189,248,.08)':'')+'">'+
      '<td style="'+td+';text-align:right">'+(open?'▾ ':'')+(rm?'<span title="'+rm[1]+'">'+rm[3]+'</span> ':'')+esc(e)+(s.unk?' <span style="color:var(--am)" title="فيه كود مش معروف">❔</span>':'')+'</td>'+
      '<td style="'+td+'">'+(s.abs||'—')+'</td>'+
      '<td style="'+td+(s.sud>=2?';color:#f87171;font-weight:800':'')+'">'+(s.sud?s.sud+(s.sud>=2?' ⚠️':''):'—')+'</td>'+
      '<td style="'+td+'">'+(s.half||'—')+'</td>'+
      '<td style="'+td+(s.perm?';color:#fbbf24;font-weight:700':'')+'">'+(s.perm?s.perm+(s.perm===1?' مرة':' مرات')+(s.ph?' · '+fmtHs(s.ph):''):'—')+'</td>'+
      '<td style="'+td+((s.otd||s.oth)?';color:#34d399;font-weight:700':'')+'">'+otTxt(s)+'</td></tr>';
    if(open) body+='<tr><td colspan="6" style="padding:6px 8px;background:var(--sur);text-align:right;font-size:.63rem;line-height:1.9">'+
      (s.L.length?s.L.map(function(x){ var c=KCLS[x.k]||KCLS.unk; return '<div><span style="color:'+c[0]+'">●</span> '+dl(x.d)+' — <b>'+esc(desc(e,x.d,x.c,x.note))+'</b>'+(x.note?' <span style="color:var(--mute)">'+esc(x.note)+'</span>':'')+'</div>'; }).join(''):'<span style="color:var(--mute)">مفيش قيود الشهر ده</span>')+'</td></tr>';
  });
  if(!emps.length) body='<tr><td colspan="6" style="'+td+';color:var(--g)">✅ مفيش قيود في '+MON[m]+' '+y+'</td></tr>';
  else body+='<tr style="color:var(--mute);font-weight:800"><td style="'+td+';text-align:right">الإجمالي</td><td style="'+td+'">'+T.abs+'</td><td style="'+td+'">'+T.sud+'</td><td style="'+td+'">'+T.half+'</td><td style="'+td+'">'+T.perm+(T.ph?' · '+fmtHs(T.ph):'')+'</td><td style="'+td+'">'+otTxt(T)+'</td></tr>';
  var th='padding:6px 5px;border-bottom:1px solid var(--brd);color:var(--mute);font-size:.6rem;font-weight:700';
  el.innerHTML=h+'<div style="overflow-x:auto"><table style="width:100%;border-collapse:collapse"><tr><th style="'+th+';text-align:right">الموظف</th><th style="'+th+'">غياب مخطط</th><th style="'+th+'">غياب مفاجئ</th><th style="'+th+'">نص يوم</th><th style="'+th+'">أذونات</th><th style="'+th+'">أوفر تايم</th></tr>'+body+'</table></div>'+
    '<div style="font-size:.56rem;color:var(--mute);margin-top:6px">ساعات الأذونات والأوفر تايم من الملحوظة («⏱2س» أو «من ٣ لـ ٤»). اللي ملحوظته من غير ساعات بيتعد مرة من غير ساعات. والأوفر تايم بالساعات في المرتب بيتحسب من البصمة.</div>';
};

/* ---------- «➕ سجّل» ---------- */
var F = {t:'abs', sub:'plan', emp:'', d:'', d2:'', f:'', to:'', h:'', why:'', msg:'', busy:false};
function fToday(){ return ymd(new Date()); }
function hm(s){ if(!s) return null; var a=s.split(':'); return +a[0]+(+a[1]||0)/60; }
function addH(s, h){ var x=hm(s)+h; var H=Math.floor(x)%24, M=Math.round((x-Math.floor(x))*60); return ('0'+H).slice(-2)+':'+('0'+M).slice(-2); }
function fHours(){ var a=hm(F.f), b=hm(F.to); if(a!=null&&b!=null){ var h=b-a; if(h<=0) h+=24; return Math.round(h*4)/4; } return F.h?+F.h:null; }
function fCode(){ if(F.t==='abs') return F.sub==='sud'?'غ ئ':'غ ط'; if(F.t==='half') return 'غ ن'; if(F.t==='perm') return 'ن'; return F.sub==='day'?'ض ي':F.sub==='halfd'?'ض ن':'ض س'; }
function fNeedH(){ return F.t==='perm'||(F.t==='ot'&&F.sub==='hrs'); }
function fNote(){
  var p=[], h=fHours(), rng=(F.f&&F.to)?(' من '+F.f+' لـ '+F.to):'';
  if(F.t==='perm') p.push((F.sub==='early'?'إذن انصراف بدري':'إذن حضور متأخر')+rng+(h?' ⏱'+h+'س':''));
  else if(F.t==='ot') p.push(F.sub==='hrs'?('أوفر تايم'+rng+(h?' ⏱'+h+'س':'')):F.sub==='halfd'?'أوفر تايم نص يوم':'أوفر تايم يوم كامل');
  else if(F.t==='half') p.push('نص يوم'+rng);
  if(F.why) p.push(F.why.trim());
  var me=''; try{ me=String(W.PLAN_ME||'').trim(); }catch(e){}
  return p.join(' — ')+(me?' (من الداشبورد: '+me+')':' (من الداشبورد)');
}
function fDays(){
  var L=[]; if(!F.d) return L;
  if(F.t!=='abs'||!F.d2||F.d2<=F.d) return [F.d];
  var d=pd(F.d), e=pd(F.d2); while(d<=e && L.length<40){ if(d.getDay()!==5) L.push(ymd(d)); d.setDate(d.getDate()+1); }
  return L;
}
function btn(on, color, label, js){ return '<button onclick="'+js+'" style="flex:1;min-width:84px;padding:9px 6px;border-radius:10px;border:2px solid '+(on?color:'var(--brd)')+';background:'+(on?color+'22':'transparent')+';color:'+(on?color:'var(--txt)')+';font-family:Cairo,sans-serif;font-size:.68rem;font-weight:800;cursor:pointer">'+label+'</button>'; }
W.attFormSet = function(k, v){
  if(k==='t'){ F.t=v; F.sub=v==='abs'?'plan':v==='perm'?'late':v==='ot'?'hrs':''; F.f=''; F.to=''; F.h=''; }
  else if(k==='qh'){ F.h=String(v); if(F.f) F.to=addH(F.f,+v); else F.to=''; }
  else F[k]=v;
  F.msg=''; attFormRender();
};
W.attFormField = function(el){ var k=el.getAttribute('data-af'); F[k]=el.value; if(k==='f'&&F.h&&!F.to) F.to=addH(F.f,+F.h); if(k==='f'||k==='to'){ F.h=''; var h=fHours(); var o=document.getElementById('af-h'); if(o) o.textContent=h?('= '+fmtH(h)):''; } if(k==='emp'||k==='d'){ var w=document.getElementById('af-warn'); if(w) w.innerHTML=fWarn(); } };
function fWarn(){ if(!F.emp||!F.d) return ''; var c=codeOn(F.emp, F.d); return c?'<div style="color:var(--am);font-size:.6rem;margin-top:3px">⚠️ عليه في اليوم ده «'+esc(c)+'» ('+esc(desc(F.emp,F.d,c,noteOn(F.emp,F.d)))+') — الحفظ هيكتب فوقه</div>':''; }
W.attFormToggle = function(force){ var el=document.getElementById('att-form'); if(!el) return; var show=force!=null?force:(el.style.display==='none'); el.style.display=show?'block':'none'; if(show){ if(!F.d) F.d=fToday(); attFormRender(); el.scrollIntoView({block:'nearest'}); } };
W.attFormRender = function(){
  var el=document.getElementById('att-form-in'); if(!el) return;
  var emps=empList().slice().sort();
  var h='<datalist id="af-emps">'+emps.map(function(e){ return '<option value="'+esc(e)+'">'; }).join('')+'</datalist>'+
    '<div style="font-size:.62rem;color:var(--mute);margin-bottom:3px">الموظف</div><input class="sbox" list="af-emps" data-af="emp" oninput="attFormField(this)" value="'+esc(F.emp)+'" placeholder="🔍 اكتب الاسم" style="width:100%;margin-bottom:9px">'+
    '<div style="font-size:.62rem;color:var(--mute);margin-bottom:3px">النوع</div><div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:7px">'+
      btn(F.t==='abs','#3b82f6','🔵 غياب',"attFormSet('t','abs')")+btn(F.t==='half','#f97316','🟠 نص يوم',"attFormSet('t','half')")+btn(F.t==='perm','#f59e0b','🟡 إذن',"attFormSet('t','perm')")+btn(F.t==='ot','#10b981','🟢 أوفر تايم',"attFormSet('t','ot')")+'</div>';
  if(F.t==='abs') h+='<div style="display:flex;gap:6px;margin-bottom:9px">'+btn(F.sub==='plan','#3b82f6','مخطط (إجازة) — غ ط',"attFormSet('sub','plan')")+btn(F.sub==='sud','#ef4444','مفاجئ — غ ئ',"attFormSet('sub','sud')")+'</div>';
  if(F.t==='perm') h+='<div style="display:flex;gap:6px;margin-bottom:9px">'+btn(F.sub==='late','#f59e0b','⬅️ حضور متأخر',"attFormSet('sub','late')")+btn(F.sub==='early','#f59e0b','انصراف بدري ➡️',"attFormSet('sub','early')")+'</div>';
  if(F.t==='ot') h+='<div style="display:flex;gap:6px;margin-bottom:9px">'+btn(F.sub==='hrs','#10b981','ساعات — ض س',"attFormSet('sub','hrs')")+btn(F.sub==='halfd','#10b981','نص يوم — ض ن',"attFormSet('sub','halfd')")+btn(F.sub==='day','#10b981','يوم كامل — ض ي',"attFormSet('sub','day')")+'</div>';
  h+='<div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:4px"><div style="flex:1;min-width:120px"><div style="font-size:.62rem;color:var(--mute);margin-bottom:3px">اليوم</div><input type="date" class="sbox" data-af="d" onchange="attFormField(this)" value="'+esc(F.d)+'" style="width:100%"></div>'+
    (F.t==='abs'?'<div style="flex:1;min-width:120px"><div style="font-size:.62rem;color:var(--mute);margin-bottom:3px">لحد يوم (لو أكتر من يوم)</div><input type="date" class="sbox" data-af="d2" onchange="attFormField(this)" value="'+esc(F.d2)+'" style="width:100%"></div>':'')+
    ((fNeedH()||F.t==='half')?'<div style="flex:1;min-width:90px"><div style="font-size:.62rem;color:var(--mute);margin-bottom:3px">من</div><input type="time" class="sbox" data-af="f" onchange="attFormField(this)" value="'+esc(F.f)+'" style="width:100%"></div><div style="flex:1;min-width:90px"><div style="font-size:.62rem;color:var(--mute);margin-bottom:3px">لحد</div><input type="time" class="sbox" data-af="to" onchange="attFormField(this)" value="'+esc(F.to)+'" style="width:100%"></div>':'')+'</div>';
  h+='<div id="af-warn">'+fWarn()+'</div>';
  if(fNeedH()){ var hh=fHours();
    h+='<div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin:6px 0 9px"><span style="font-size:.6rem;color:var(--mute)">بسرعة:</span>'+[0.5,1,2,3,4].map(function(n){ var on=hh===n; return '<button onclick="attFormSet(\'qh\','+n+')" style="padding:4px 10px;border-radius:8px;border:1px solid '+(on?'#fbbf24':'var(--brd)')+';background:'+(on?'rgba(245,158,11,.15)':'transparent')+';color:'+(on?'#fbbf24':'var(--txt)')+';font-family:Cairo,sans-serif;font-size:.62rem;cursor:pointer">'+fmtH(n)+'</button>'; }).join('')+
      '<b id="af-h" style="color:#fbbf24;font-size:.72rem;margin-right:6px">'+(hh?'= '+fmtH(hh):'')+'</b></div>'; }
  h+='<div style="font-size:.62rem;color:var(--mute);margin:4px 0 3px">السبب</div><input class="sbox" data-af="why" oninput="attFormField(this)" value="'+esc(F.why)+'" placeholder="'+(F.t==='abs'?'مثلاً: امتحانات / مرضي / ظرف':'اختياري')+'" style="width:100%;margin-bottom:10px">'+
    '<button onclick="attFormSave()" '+(F.busy?'disabled':'')+' style="width:100%;background:var(--g);color:#fff;border:0;border-radius:10px;padding:11px;font-family:Cairo,sans-serif;font-size:.8rem;font-weight:800;cursor:pointer;opacity:'+(F.busy?.6:1)+'">'+(F.busy?'⏳ بيتحفظ…':'💾 حفظ')+'</button>'+
    '<div style="font-size:.66rem;text-align:center;min-height:16px;margin-top:6px">'+(F.msg||'')+'</div>'+
    '<div style="font-size:.56rem;color:var(--mute);margin-top:4px">في الشيت بيتكتب نفس الكود ('+esc(fCode())+') في خانة اليوم — المرتبات زي ما هي — والساعات والسبب في الملحوظة.</div>';
  el.innerHTML=h;
};
function sendOne(emp, code, d, note, cb){
  var u=attUrlFor(d); if(!u){ cb({ok:false, error:attNoUrlMsg(d.slice(0,4))}); return; }
  var k='_attf_'+Date.now()+'_'+Math.floor(Math.random()*1e4), sc=document.createElement('script'), done=false;
  var t=setTimeout(function(){ if(done) return; done=true; try{document.head.removeChild(sc);}catch(e){} W[k]=function(){}; cb({ok:false, error:'الشيت ما ردّش (ممكن يكون اتحفظ — اعمل تحديث واتأكد)'}); },30000);
  W[k]=function(res){ if(done) return; done=true; clearTimeout(t); try{document.head.removeChild(sc);}catch(e){} try{ delete W[k]; }catch(e){} cb(res||{ok:false}); };
  sc.src=u+'?action=addAttendance&callback='+k+'&employee='+encodeURIComponent(emp)+'&code='+encodeURIComponent(code)+'&date='+encodeURIComponent(d)+'&notes='+encodeURIComponent(note);
  document.head.appendChild(sc);
}
W.attFormSave = function(){
  if(F.busy) return;
  var emp=String(F.emp||'').trim(), days=fDays(), code=fCode(), h=fHours();
  var bad=function(m){ F.msg='<span style="color:var(--r)">'+m+'</span>'; attFormRender(); };
  if(!emp) return bad('اختار الموظف');
  var known=empList(); if(known.length&&known.indexOf(emp)<0){ var hit=null; known.forEach(function(e){ if(!hit&&norm(e)===norm(emp)) hit=e; }); if(hit) emp=hit; else if(!confirm('«'+emp+'» مش موجود في شيت الحضور — تسجله برضه؟')) return; }
  if(!days.length) return bad('اختار اليوم');
  if(fNeedH()&&!h) return bad('اكتب من الساعة كام لحد كام (أو دوس على عدد الساعات)');
  if(F.t==='abs'&&!String(F.why||'').trim()) return bad('اكتب السبب');
  var note=fNote(); F.busy=true; F.msg='⏳ بيتحفظ…'; attFormRender();
  var ok=0, err=[], i=0;
  var next=function(){
    if(i>=days.length){ F.busy=false;
      F.msg=err.length?'<span style="color:var(--r)">❌ '+esc(err[0])+(ok?' — اتحفظ '+ok+' من '+days.length:'')+'</span>':'<span style="color:var(--g)">✅ اتسجل'+(days.length>1?' '+days.length+' يوم':'')+' — '+esc(emp)+' · '+esc(code)+'</span>';
      if(!err.length){ F.why=''; F.f=''; F.to=''; F.h=''; F.d2=''; }
      attFormRender(); renderAll(); try{ renderAttView(); buildAttSummary(); }catch(e){} return; }
    var d=days[i++];
    sendOne(emp, code, d, note, function(res){
      if(res&&res.ok){ ok++; var q=Math.ceil((+d.slice(5,7))/3); W.ATT_DATA[q]=W.ATT_DATA[q]||{}; W.ATT_DATA[q][emp]=W.ATT_DATA[q][emp]||{}; W.ATT_DATA[q][emp][d]=code; W.ATT_NOTES[emp+'|'+d]=note; try{ saveAttNotes(); }catch(e){} }
      else err.push((res&&res.error)||'خطأ');
      next(); });
  };
  next();
};

/* ---------- ⚙️ تصنيف الموظفين (للمدير) ---------- */
W.attRolesOpen = function(){ var el=document.getElementById('att-roles'); if(!el) return; el.style.display=el.style.display==='none'?'block':'none'; if(el.style.display==='block'){ GUESS=null; attRolesRender(); el.scrollIntoView({block:'nearest'}); } };
W.attRolesRender = function(){
  var el=document.getElementById('att-roles'); if(!el||el.style.display==='none') return;
  if(!isMgr()){ el.innerHTML='<div style="color:var(--mute);font-size:.64rem">التصنيف للمدير بس</div>'; return; }
  var emps=empList().slice().sort();
  var sel=function(e, k, cur, opts){ return '<select class="fsel" data-e="'+esc(e)+'" data-k="'+k+'" onchange="attRoleChange(this)" style="width:auto;font-size:.62rem;padding:3px 6px">'+opts.map(function(o){ return '<option value="'+o[0]+'"'+(o[0]===cur?' selected':'')+'>'+o[1]+'</option>'; }).join('')+'</select>'; };
  var BO=[['','— الفرع —'],['haram','الهرم'],['dokki','الدقي']], RO=[['','— النوع —']].concat(ROLES.map(function(r){ return [r[0],r[3]+' '+r[1]]; })).concat([['ot','👤 تاني'],['x','🚫 ساب / ما يتحسبش']]);
  var nUn=0;
  var rows=emps.map(function(e){ var ro=roleOf(e)||{}; if(!ro.saved) nUn++;
    return '<tr><td style="padding:4px 6px;border-bottom:1px solid var(--brd);font-size:.64rem">'+esc(e)+'</td><td style="padding:4px;border-bottom:1px solid var(--brd)">'+sel(e,'br',ro.br||'',BO)+'</td><td style="padding:4px;border-bottom:1px solid var(--brd)">'+sel(e,'r',ro.r||'',RO)+'</td>'+
      '<td style="padding:4px;border-bottom:1px solid var(--brd);font-size:.58rem;color:var(--mute)"><span class="ar-st">'+(ro.saved?'✅':ro.guess?'؟ تخمين — اختار عشان يتأكد':'❔')+'</span></td></tr>'; }).join('');
  el.innerHTML='<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px"><b style="font-size:.74rem">⚙️ تصنيف الموظفين</b><button onclick="attRolesOpen()" class="fbtn" style="font-size:.6rem">✕ قفل</button></div>'+
    '<div style="font-size:.6rem;color:var(--mute);margin-bottom:6px">لكل موظف الفرع والنوع مرة واحدة (بيتحفظ لكل الأجهزة). الدكاترة متخمّنين من شيتات التثبيت (؟) — اختار عشان يتأكدوا. «🚫 ساب» = ما يظهرش. لسه ما اتأكدش: '+nUn+'</div>'+
    '<div style="max-height:420px;overflow:auto"><table style="width:100%;border-collapse:collapse">'+rows+'</table></div>';
};
W.attRoleChange = function(s){
  var e=s.getAttribute('data-e'), tr=s.closest('tr'), br=tr.querySelector('[data-k="br"]').value, r=tr.querySelector('[data-k="r"]').value;
  if(r==='x'&&!br) br='-';
  roleSave(e, br, r, tr.querySelector('.ar-st'));
};

/* ---------- تشغيل ---------- */
function renderAll(skipRoles){ try{ attAwayRenderAll(); }catch(e){} try{ attMonthRender(); }catch(e){} if(!skipRoles){ try{ attRolesRender(); }catch(e){} } }
W.attUiRenderAll = renderAll;
function boot(){
  GUESS=null; renderAll();
  rolesLoad();
  var mg=document.getElementById('att-roles-btn'); if(mg) mg.style.display=isMgr()?'':'none';
  /* شيتات التثبيت (للتخمين) لو لسه ما اتحمّلتش */
  setTimeout(function(){ if(!(W.DR_HARAM_STATIC||[]).length && typeof fetchDRFromSheet==='function'){ try{ fetchDRFromSheet('haram',function(){ GUESS=null; renderAll(); }); fetchDRFromSheet('dokki',function(){ GUESS=null; renderAll(); }); }catch(e){} } }, 6000);
  /* اليوم بيتغير بالليل */
  setInterval(function(){ try{ attAwayRenderAll(); }catch(e){} }, 10*60*1000);
}
if(document.readyState==='loading') document.addEventListener('DOMContentLoaded', boot); else setTimeout(boot, 0);
})();
