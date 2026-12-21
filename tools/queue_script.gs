/* 🎫 نظام الدور — Apps Script (مخزن خاص للدور، مش في الريبو)
   الإعداد (مرة واحدة):
   1) script.google.com → New project → امسح اللي فيه والصق الملف ده كله → Save.
   2) Deploy → New deployment → Web app → Execute as: Me · Who has access: Anyone → Deploy → انسخ رابط /exec.
   الداتا:
   - push  (من queue_live.py على GitHub، بالمفتاح): الدور كله — رقم الدور + أول اسم + hash التليفون (أول 16 حرف من sha256 بالمفتاح، مش الرقم)
           + مواعيد النهارده اللي لسه ما وصلتش (st=pend) عشان السكان يقدر يسجّل وصولها.
   - arr   (من queue_live.py، بالمفتاح): تسجيلات الوصول بالسكان (مش على Medicolize — Medicolize قراءة بس).
   - rm    (من الداشبورد، بالمفتاح): «شيله من الدور» لواحد سجّل بالسكان ومش موجود.
   - call  (من الداشبورد، بالمفتاح): «📢 نادي» رقم في دور دكتور.
   - staff (من الداشبورد، بالمفتاح): الدور بالأسامي الأولى للسكرتيرة.
   - GET a=me (المريض، من غير مفتاح): بالتليفون → رقمه ودوره بس، من غير أسامي.
           arr=1&q=دكتور|فرع (السكان) → بيسجّل وصوله لو ميعاده النهارده ومش قبل ميعاده بأكتر من ساعة.
   - tvcode (من الداشبورد، بالمفتاح): كود ربط شاشة (6 أرقام، 10 دقايق) · tvoff: فك ربط كل الشاشات.
   - GET a=pair&pc=الكود (مش c — جوجل بيرفضها) (التلفزيون): بيبدّل الكود بتوكن الشاشة (بيتحفظ على التلفزيون).
   - GET a=board (شاشة الاستقبال): أرقام بس — ومعاها الاسم الثنائي (nm2) لو معاها توكن شاشة مربوطة (t=). */
var P = PropertiesService.getScriptProperties();
var VER = 3;   // نسخة الكود — بتظهر في رد الشاشة عشان نعرف المخزن اتحدث ولا لأ

function out_(o) { return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON); }
function key_() { return P.getProperty('KEY') || ''; }
/* المفتاح = نفس مفتاح المخزن الأساسي (SHEET_KEY). مش محتاج يتكتب بالإيد: أول طلب بمفتاح جديد بنتأكد منه
   من المخزن الأساسي نفسه (قراءة بس)، ولو اتقبل هناك بنحفظه هنا. */
var MAIN_STORE = 'https://script.google.com/macros/s/AKfycbzZGsDjI5dBNQi5YrD2nFQtlayUmhNmj0PO68nJeqPNL4qhYTqNk-YZJg5obR-gEAA/exec';
function auth_(k) {
  if (!k) return false;
  if (k === key_()) return true;
  var C = CacheService.getScriptCache(), bad = 'bad_' + Utilities.base64Encode(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, k)).slice(0, 20);
  if (C.get(bad)) return false;
  try {
    var r = UrlFetchApp.fetch(MAIN_STORE, { method: 'post', contentType: 'text/plain;charset=utf-8', muteHttpExceptions: true,
      payload: JSON.stringify({ action: 'get', path: 'config/queue_probe', key: k }) });
    var j = JSON.parse(r.getContentText());
    // المفتاح الغلط هناك بيرجع error = unauthorized؛ أي رد تاني (حتى «مش موجود») معناه إن المفتاح اتقبل
    if (j && !/unauth/i.test(String(j.error || j.err || ''))) { P.setProperty('KEY', k); return true; }
    P.setProperty('LAST_AUTH', 'main store said: ' + String(j && (j.error || j.err) || '').slice(0, 60));
  } catch (e) { P.setProperty('LAST_AUTH', 'check failed: ' + String(e).slice(0, 120)); }
  C.put(bad, '1', 600);
  return false;
}
function read_(k, d) { try { var v = P.getProperty(k); return v ? JSON.parse(v) : d; } catch (e) { return d; } }
/* الخاصية الواحدة أقصاها 9KB → الدور بيتقسم على Q0, Q1, … */
function readQ_() {
  try { var n = +(P.getProperty('QN') || 0), s = ''; for (var i = 0; i < n; i++) s += P.getProperty('Q' + i) || ''; return s ? JSON.parse(s) : null; }
  catch (e) { return null; }
}
function writeQ_(s) {
  var o = {}, n = Math.ceil(s.length / 8000);
  for (var i = 0; i < n; i++) o['Q' + i] = s.slice(i * 8000, (i + 1) * 8000);
  o.QN = String(n); P.setProperties(o);
}
function hash_(ph) {
  var d = String(ph || '').replace(/[^0-9٠-٩]/g, '').replace(/[٠-٩]/g, function (c) { return String(c.charCodeAt(0) - 1632); });
  if (d.length < 10) return '';
  d = d.slice(-10);
  var b = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, key_() + '|' + d, Utilities.Charset.UTF_8);
  return b.map(function (x) { return ('0' + (x & 255).toString(16)).slice(-2); }).join('').slice(0, 16);
}
function today_() { return Utilities.formatDate(new Date(), 'Africa/Cairo', 'yyyy-MM-dd'); }
function state_() {
  var q = readQ_();
  if (!q || q.date !== today_()) return { at: q && q.at, date: today_(), queues: {} };
  return q;
}
function arr_() { var a = read_('A', {}); return a.date === today_() ? a : { date: today_(), m: {} }; }
var EARLY_MIN = 60;   // السكان بيتقبل من ساعة قبل الميعاد
function calls_() { var c = read_('C', {}); return c.date === today_() ? c : { date: today_(), q: {} }; }

function doPost(e) {
  var b = {};
  try { b = JSON.parse(e.postData.contents); } catch (x) { return out_({ ok: false, err: 'bad json' }); }
  if (!auth_(b.key)) return out_({ ok: false, err: 'unauthorized' });
  var L = LockService.getScriptLock(); L.waitLock(10000);
  try {
    if (b.action === 'push') {
      var s = JSON.stringify(b.data || {});
      if (s.length > 200000) return out_({ ok: false, err: 'too big' });
      writeQ_(s);
      return out_({ ok: true });
    }
    if (b.action === 'call') {
      var c = calls_(), cur = c.q[b.q] || { n: 0, t: 0, k: 0 };
      c.q[b.q] = { n: +b.n, t: Date.now(), k: (cur.k || 0) + 1, by: String(b.by || '').slice(0, 20) };
      P.setProperty('C', JSON.stringify(c));
      return out_({ ok: true, call: c.q[b.q] });
    }
    if (b.action === 'arr') return out_({ ok: true, a: arr_().m });
    if (b.action === 'rm') {
      var a = arr_(); a.m[b.id] = Object.assign(a.m[b.id] || { t: 0 }, { x: Date.now() });
      P.setProperty('A', JSON.stringify(a));
      return out_({ ok: true });
    }
    if (b.action === 'tvcode') {
      var code = String(100000 + Math.floor(Math.random() * 900000));
      var TVC = read_('TVC', {}), tn = Date.now();
      Object.keys(TVC).forEach(function (k) { if (TVC[k] < tn) delete TVC[k]; });
      TVC[code] = tn + 600000; P.setProperty('TVC', JSON.stringify(TVC));
      return out_({ ok: true, code: code });
    }
    if (b.action === 'tvoff') { P.deleteProperty('TV'); return out_({ ok: true }); }
    if (b.action === 'staff') return out_({ ok: true, q: state_(), calls: calls_().q, now: Date.now() });
    return out_({ ok: false, err: 'unknown action' });
  } finally { L.releaseLock(); }
}

function doGet(e) {
  var p = (e && e.parameter) || {}, s = state_(), c = calls_().q, now = Date.now();
  if (p.a === 'me') {
    /* أكتر من مريض على نفس الموبايل: السكان بيسأل مين وصل (بالاسم الأول) — ids = المواعيد اللي اتعلّم عليها.
       الرد فيه كل خانات الدور ما عدا hash التليفون، عشان أي تعديل في الصفحة ما يحتاجش تحديث هنا. */
    var h = hash_(p.ph); if (!h) return out_({ ok: false, why: 'phone' });
    var hits = [], A = null, L = null, ids = p.ids ? String(p.ids).split(',') : null;
    var lock = function () { if (!A) { L = LockService.getScriptLock(); L.waitLock(10000); A = arr_(); } };
    var Qs = s.queues || {};
    // كام ميعاد لسه ما سجّلش وصوله على الرقم ده عند الدكتور ده (في الوقت المسموح)
    var open = 0;
    if (p.arr === '1' && Qs[p.q]) {
      lock();
      (Qs[p.q].pend || []).forEach(function (it) {
        if ((it.h || []).indexOf(h) < 0 || A.m[it.id]) return;
        if (!(it.ts && now < it.ts - EARLY_MIN * 60000)) open++;
      });
    }
    Object.keys(Qs).forEach(function (qk) {
      var Q = Qs[qk];
      (Q.items || []).concat(Q.pend || []).forEach(function (it) {
        if ((it.h || []).indexOf(h) < 0) return;
        var cl = c[qk], st = it.st;
        if (st === 'pend') {
          lock();
          var r = A.m[it.id];
          if (r && r.x) st = 'removed';
          else if (r) st = 'reg';
          else if (p.arr === '1' && p.q === qk) {
            if (it.ts && now < it.ts - EARLY_MIN * 60000) st = 'early';
            else if (ids ? ids.indexOf(String(it.id)) >= 0 : open <= 1) { A.m[it.id] = { t: now, q: qk }; A.dirty = 1; st = 'reg'; }
            else if (!ids) st = 'choose';
          }
        }
        var o = {};
        Object.keys(it).forEach(function (k) { if (k !== 'h' && k !== 'nm2') o[k] = it[k]; });
        o.q = qk; o.doc = Q.doc; o.br = Q.br; o.n = it.n || 0; o.st = st;
        o.called = !!(it.n && cl && cl.n === it.n && st === 'wait');
        o.callT = it.n && cl && cl.n === it.n ? cl.t : 0; o.callK = it.n && cl && cl.n === it.n ? cl.k : 0;
        hits.push(o);
      });
    });
    if (A) { if (A.dirty) { delete A.dirty; P.setProperty('A', JSON.stringify(A)); } L.releaseLock(); }
    return out_({ ok: hits.length > 0, why: hits.length ? '' : 'notfound', at: s.at, now: now, hits: hits });
  }
  if (p.a === 'pair') {
    var C = CacheService.getScriptCache(), tries = +(C.get('tvc_tries') || 0);
    if (tries > 30) return out_({ ok: false, why: 'wait' });
    var code = String(p.pc || p.c || '').replace(/[^0-9]/g, '');
    var TVC = read_('TVC', {});
    if (!code || !(TVC[code] > now)) { C.put('tvc_tries', String(tries + 1), 600); return out_({ ok: false, why: 'code', v: VER }); }
    delete TVC[code]; P.setProperty('TVC', JSON.stringify(TVC));
    var TV = read_('TV', {}), tok = Utilities.getUuid().replace(/-/g, '');
    TV[tok] = { t: now, b: String(p.b || '').slice(0, 10) };
    var ks = Object.keys(TV).sort(function (a, b) { return TV[b].t - TV[a].t; });
    ks.slice(20).forEach(function (k) { delete TV[k]; });
    P.setProperty('TV', JSON.stringify(TV));
    return out_({ ok: true, t: tok });
  }
  if (p.a === 'board') {
    var res = [], tvOk = !!(p.t && read_('TV', {})[p.t]);
    Object.keys(s.queues || {}).forEach(function (qk) {
      var Q = s.queues[qk]; if (p.b && Q.br !== p.b) return;
      var cl = c[qk];
      res.push({ q: qk, doc: Q.doc, br: Q.br,
                 wait: (Q.items || []).filter(function (i) { return i.st === 'wait'; }).map(function (i) { return i.n; }),
                 inside: (Q.items || []).filter(function (i) { return i.st === 'in'; }).map(function (i) { return i.n; }),
                 call: cl && now - cl.t < 15 * 60000 ? { n: cl.n, t: cl.t, k: cl.k } : null });
      if (tvOk) { var nm = {}; (Q.items || []).forEach(function (i) { if (i.n) nm[i.n] = i.nm2 || i.nm || ''; }); res[res.length - 1].nm = nm; }
    });
    return out_({ ok: true, at: s.at, now: now, queues: res, v: VER, tv: !p.t ? '' : (tvOk ? 'ok' : 'off') });
  }
  return out_({ ok: true, at: s.at, auth: P.getProperty('LAST_AUTH') || '' });
}
