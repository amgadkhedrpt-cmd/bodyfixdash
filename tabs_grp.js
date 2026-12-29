/* 🗂️ شريط التابات: 6 مجموعات فوق + صف صغير تحتها (قرار أمجد 29/12).
   التابات نفسها زي ما هي (نفس sw / swTab / الأزرار) — الملف ده بس بيوزّعها على مجموعات ويخفي اللي مش في المجموعة المفتوحة.
   🎯 مكتبي و⚙️ الربط بيتنقلوا لركن الشريط. كل جهاز بيفتكر آخر تابة (localStorage bfTab). */
(function(){
'use strict';
var GRPS = [
  ['today','🏠 النهارده',['overview','sum','plan','secretary']],
  ['docs','👨‍⚕️ الدكاترة والجدول',['doctors','full','avail','schedule','shifts','busy','mngdoc','training']],
  ['pts','🧑‍🤝‍🧑 المرضى',['patients','addpt','expiry','medicolize','audit']],
  ['staff','👥 الموظفين',['attendance','requests']],
  ['money','💰 الفلوس',['collect','payments','@fin']],
  ['an','📊 تحليل',['analysis','insights','reminders']]
];
var SIDE = ['mk','sync'];
var RENAME = {expiry:'⏳ باقات بتخلص', reminders:'🔔 الاستبقاء'};
var OF = {}; GRPS.forEach(function(g){ g[2].forEach(function(n){ OF[n]=g[0]; }); });
var CUR = 'today';
function nameOf(b){ if(b.tagName==='A') return '@fin'; var m=String(b.getAttribute('onclick')||'').match(/sw\('([^']+)'/); return m?m[1]:''; }
function setText(b, txt){ /* يغيّر النص من غير ما يمسح العدّاد اللي جوه الزرار */
  for(var i=0;i<b.childNodes.length;i++){ var n=b.childNodes[i]; if(n.nodeType===3&&n.nodeValue.trim()){ n.nodeValue=txt+' '; return; } }
}
function show(g){
  CUR=g;
  document.querySelectorAll('.tgbar .tg').forEach(function(x){ x.classList.toggle('on', x.getAttribute('data-g')===g); });
  document.querySelectorAll('.tabs > .tab').forEach(function(b){ var n=b.getAttribute('data-tn'); b.classList.toggle('tg-hide', !!n && OF[n]!==g); });
}
/* لما تابة تتفتح (من أي مكان — دوسة أو swTab من الكود) المجموعة بتاعتها تتفتح */
window.tgSync = function(name){
  if(OF[name]) show(OF[name]);
  document.querySelectorAll('.tgside .tab').forEach(function(b){ b.classList.toggle('active', b.getAttribute('data-tn')===name); });
  if(OF[name]||SIDE.indexOf(name)>=0){ try{ localStorage.setItem('bfTab', name); }catch(e){} }
};
window.tgOpen = function(g){
  var gr=null; GRPS.forEach(function(x){ if(x[0]===g) gr=x; }); if(!gr) return;
  var last=null; try{ last=localStorage.getItem('bfTabG_'+g); }catch(e){}
  var name=(last&&gr[2].indexOf(last)>=0)?last:gr[2][0];
  if(name==='@fin') name=gr[2][0];
  if(typeof swTab==='function') swTab(name);
};
function badges(){
  GRPS.forEach(function(g){
    var n=0;
    g[2].forEach(function(t){ var b=document.querySelector('.tabs > .tab[data-tn="'+t+'"]'); if(!b) return;
      b.querySelectorAll('#req-new-cnt').forEach(function(s){ if(s.style.display==='none') return;   /* الطلبات الجديدة بس — عدّاد خطة اليوم والباقات كبير وثابت فمش «جديد» */ var v=parseInt(String(s.textContent).replace(/[^\d]/g,''),10); if(v>0) n+=v; }); });
    var el=document.querySelector('.tgbar .tg[data-g="'+g[0]+'"] b'); if(el){ el.textContent=n>99?'99+':n; el.style.display=n?'':'none'; }
  });
}
function boot(){
  var tabs=document.querySelector('.tabs'); if(!tabs||document.querySelector('.tgbar')) return;
  var bar=document.createElement('div'); bar.className='tgbar';
  bar.innerHTML=GRPS.map(function(g){ return '<button class="tg" data-g="'+g[0]+'" onclick="tgOpen(\''+g[0]+'\')">'+g[1]+' <b style="display:none"></b></button>'; }).join('')+'<span class="tgside"></span>';
  tabs.parentNode.insertBefore(bar, tabs);
  var side=bar.querySelector('.tgside');
  Array.prototype.slice.call(tabs.children).forEach(function(b){
    var n=nameOf(b); if(!n) return; b.setAttribute('data-tn', n);
    if(RENAME[n]) setText(b, RENAME[n]);
    if(SIDE.indexOf(n)>=0) side.appendChild(b);
  });
  /* نفس ترتيب المجموعات جوه الصف الصغير */
  GRPS.forEach(function(g){ g[2].forEach(function(n){ var b=tabs.querySelector('.tab[data-tn="'+n+'"]'); if(b) tabs.appendChild(b); }); });
  var syncB=side.querySelector('[data-tn="sync"]'); if(syncB){ syncB.setAttribute('title','الربط'); setText(syncB,'⚙️'); }
  /* آخر تابة في كل مجموعة */
  var _sw=window.sw;
  if(typeof _sw==='function' && !_sw._tg){ window.sw=function(name,btn){ var r=_sw.apply(this,arguments); try{ tgSync(name); if(OF[name]) localStorage.setItem('bfTabG_'+OF[name], name); }catch(e){} return r; }; window.sw._tg=1; }
  var act=document.querySelector('.tc.active'); show(act&&OF[act.id.replace('tab-','')]||'today');
  badges(); setInterval(badges, 4000);
  /* افتح آخر تابة كانت مفتوحة على الجهاز ده */
  var last=null; try{ last=localStorage.getItem('bfTab'); }catch(e){}
  if(last && last!=='overview') setTimeout(function(){
    var b=document.querySelector('.tab[data-tn="'+last+'"]'); if(!b||b.style.display==='none'||!document.getElementById('tab-'+last)) return;
    if(typeof swTab==='function') swTab(last);
  }, 1200);
}
if(document.readyState==='loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
