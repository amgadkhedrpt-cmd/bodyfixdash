/* 🔒 قراية ملفات بيانات المرضى المتشفرة (المرحلة 1 — قرار أمجد 23/12)
   أي fetch لـ alerts.json / appointments.json / summary.json / packages.json / data/audit.json / data/audit_range.json
   بيتحوّل لوحده للنسخة المتشفرة data/pt/<اسم>.enc ← تتفك بمفتاح الجهاز المربوط (bf_sheet_cfg.key = SHEET_KEY)
   ← وترجع للصفحة Response عادي بنفس الـ JSON (فباقي الكود ما اتغيرش).
   المرحلة 1: لو الجهاز مش مربوط / الملف المتشفر لسه ما اترفعش / الفك فشل → بيرجع للملف العادي زي الأول.
   PT_ST = حالة كل ملف على الجهاز ده (enc / plain + السبب) — للمتابعة قبل ما نقفل الملفات العادية. */
(function(){
  if(!window.fetch||window.__ptOpen) return; window.__ptOpen=1;
  var MAP=[[/(^|\/)data\/audit_range\.json$/,'audit_range'],[/(^|\/)data\/audit\.json$/,'audit'],
           [/(^|\/)(data\/)?alerts\.json$/,'alerts'],[/(^|\/)(data\/)?appointments\.json$/,'appointments'],
           [/(^|\/)(data\/)?summary\.json$/,'summary'],[/(^|\/)packages\.json$/,'packages']];
  var of=window.fetch.bind(window), KEYS={};
  window.PT_ST={};
  function pw(){ try{ var c=JSON.parse(localStorage.getItem('bf_sheet_cfg')||'null'); return c&&c.key||''; }catch(e){ return ''; } }
  function b64(s){ var b=atob(s), u=new Uint8Array(b.length); for(var i=0;i<b.length;i++) u[i]=b.charCodeAt(i); return u; }
  function key(p,salt,iter){ var id=salt+'|'+iter; if(KEYS[id]) return KEYS[id];
    KEYS[id]=crypto.subtle.importKey('raw',new TextEncoder().encode(p),'PBKDF2',false,['deriveKey']).then(function(base){
      return crypto.subtle.deriveKey({name:'PBKDF2',hash:'SHA-256',salt:b64(salt),iterations:iter},base,{name:'AES-GCM',length:256},false,['decrypt']); });
    KEYS[id].catch(function(){ delete KEYS[id]; }); return KEYS[id]; }
  function open(j,p){ return key(p,j.salt,j.iter||100000).then(function(k){ return crypto.subtle.decrypt({name:'AES-GCM',iv:b64(j.iv)},k,b64(j.data)); })
    .then(function(pt){ return new Response(new Blob([pt]).stream().pipeThrough(new DecompressionStream('gzip'))).text(); }); }
  function mark(n,m,e){ window.PT_ST[n]={m:m, e:e||'', at:Date.now()}; }
  window.fetch=function(input,init){
    var url=typeof input==='string'?input:(input&&input.url)||'';
    if(!url||(init&&init.method&&init.method!=='GET')) return of(input,init);
    var q=url.indexOf('?'), path=q<0?url:url.slice(0,q), qs=q<0?'':url.slice(q), name='', re=null;
    for(var i=0;i<MAP.length;i++) if(MAP[i][0].test(path)){ re=MAP[i][0]; name=MAP[i][1]; break; }
    if(!name) return of(input,init);
    var p=pw();
    if(!p){ mark(name,'plain','مش مربوط'); return of(input,init); }
    if(typeof DecompressionStream==='undefined'||!window.crypto||!crypto.subtle){ mark(name,'plain','المتصفح قديم'); return of(input,init); }
    var encUrl=path.replace(re,function(m,a){ return (a||'')+'data/pt/'+name+'.enc'; })+qs;
    return of(encUrl,init).then(function(r){ if(!r.ok) throw new Error('enc '+r.status); return r.json(); })
      .then(function(j){ return open(j,p); })
      .then(function(txt){ mark(name,'enc'); return new Response(txt,{status:200,headers:{'Content-Type':'application/json; charset=utf-8'}}); })
      .catch(function(e){ mark(name,'plain',String(e&&e.message||e||'').slice(0,40)); return of(input,init); });
  };
})();
