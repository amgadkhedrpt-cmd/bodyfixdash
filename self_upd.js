/* 🔄 الصفحة بتحدّث نفسها لما تترفع نسخة جديدة (قرار أمجد 24/12 — زي selfCheck في qboard.html)
   ⚡ كل 5 دقايق بتبص على data/ver.json (ملف صغير فيه بصمة كل صفحة — tools/mk_ver.py بيكتبه لوحده في ci_check.yml)
   بدل ما تحمّل الصفحة كلها. وكل ساعة (أو لو ver.json مش موجود) بتقارن نص الصفحة نفسه زي الأول — احتياطي.
   لو اتغيرت: بتستنى لحد ما الصفحة تبقى فاضية (bfUpdBusy() = false: مفيش خانة بتتكتب / قايمة مفتوحة / جرس) ← شريط صغير ← تحديث بعد 8 ثواني.
   كل صفحة بتعرّف window.bfUpdBusy لو عندها حالات زيادة. */
(function(){
  var V=null, VV=null, pend=false, url=location.pathname, page=(url.split('/').pop()||'index.html'), lastFull=0, noVer=false;
  var verUrl=url.replace(/[^\/]*$/,'')+'data/ver.json';
  function hash(t){ var h=0; for(var i=0;i<t.length;i++) h=(h*31+t.charCodeAt(i))|0; return t.length+':'+h; }
  function typing(){ var a=document.activeElement; return !!(a&&/^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName)&&document.visibilityState!=='hidden'); }
  function busy(){ try{ if(typing()) return true; if(typeof window.bfUpdBusy==='function'&&window.bfUpdBusy()) return true; }catch(e){} return false; }
  function bar(){ if(document.getElementById('bf-upd')) return; var b=document.createElement('div'); b.id='bf-upd';
    b.style.cssText='position:fixed;top:0;left:0;right:0;z-index:99999;background:#0ea5e9;color:#fff;font:700 14px Cairo,sans-serif;text-align:center;padding:7px';
    b.textContent='🔄 فيه تحديث جديد للصفحة — هتتحدث خلال ثواني'; document.body.appendChild(b); }
  /* window.bfUpdManual() = true (تابة التحصيل مفتوحة) → ما يتحدثش لوحده: شريط «دوس هنا» والتحديث بإيدك (قرار أمجد 26/12) */
  function manual(){ try{ return typeof window.bfUpdManual==='function'&&!!window.bfUpdManual(); }catch(e){ return false; } }
  function mbar(){ var b=document.getElementById('bf-upd'); if(b&&b.dataset.m) return; if(b) b.remove(); b=document.createElement('div'); b.id='bf-upd'; b.dataset.m='1';
    b.style.cssText='position:fixed;top:0;left:0;right:0;z-index:99999;background:#0ea5e9;color:#fff;font:700 14px Cairo,sans-serif;text-align:center;padding:7px;cursor:pointer';
    b.textContent='🔄 فيه تحديث جديد — دوس هنا لما تخلص'; b.onclick=function(){ location.reload(); }; document.body.appendChild(b); }
  function go(){ if(manual()){ mbar(); setTimeout(go,15000); return; }
    if(busy()){ var b=document.getElementById('bf-upd'); if(b) b.remove(); setTimeout(go,15000); return; } var b2=document.getElementById('bf-upd'); if(b2&&b2.dataset.m) b2.remove(); bar(); setTimeout(function(){ if(manual()||busy()){ go(); return; } location.reload(); },8000); }
  function full(){ lastFull=Date.now(); fetch(url+(url.indexOf('?')<0?'?':'&')+'selfupd=1',{cache:'no-cache'}).then(function(r){ return r.ok?r.text():null; }).then(function(t){
      if(!t||t.indexOf('self_upd.js')<0||pend) return; var h=hash(t); if(V===null){ V=h; return; } if(h!==V){ pend=true; go(); } }).catch(function(){}); }
  function check(){ if(pend) return;
    if(V===null||noVer||Date.now()-lastFull>60*60000) full();
    if(noVer) return;
    fetch(verUrl+'?t='+Date.now(),{cache:'no-store'}).then(function(r){ if(r.status===404){ noVer=true; return null; } return r.ok?r.json():null; }).then(function(j){
      var h=j&&j[page]; if(!h||pend) return; if(VV===null){ VV=h; return; } if(h!==VV){ pend=true; go(); } }).catch(function(){}); }
  if(navigator.webdriver) return;
  setTimeout(check,20000); setInterval(check,5*60000);
  document.addEventListener('visibilitychange',function(){ if(document.visibilityState==='visible') check(); });
})();
