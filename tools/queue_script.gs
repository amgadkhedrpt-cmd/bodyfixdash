/* 🎫 نظام الدور — Apps Script (مخزن خاص للدور، مش في الريبو)
   الإعداد (مرة واحدة):
   1) script.google.com → New project → امسح اللي فيه والصق الملف ده كله → Save.
   2) ⚙️ Project Settings → Script Properties → Add: KEY = نفس قيمة SHEET_KEY (نفس مفتاح الأجهزة المربوطة) → Save.
   3) Deploy → New deployment → Web app → Execute as: Me · Who has access: Anyone → Deploy → انسخ رابط /exec.
   الداتا:
   - push  (من queue_live.py على GitHub، بالمفتاح): الدور كله — رقم الدور + أول اسم + hash التليفون (أول 16 حرف من sha256 بالمفتاح، مش الرقم).
   - call  (من الداشبورد، بالمفتاح): «📢 نادي» رقم في دور دكتور.
   - staff (من الداشبورد، بالمفتاح): الدور بالأسامي الأولى للسكرتيرة.
   - GET a=me (المريض، من غير مفتاح): بالتليفون → رقمه ودوره بس، من غير أسامي.
   - GET a=board (شاشة الاستقبال، من غير مفتاح): أرقام بس. */
var P = PropertiesService.getScriptProperties();

function out_(o) { return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON); }
function key_() { return P.getProperty('KEY') || ''; }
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
function calls_() { var c = read_('C', {}); return c.date === today_() ? c : { date: today_(), q: {} }; }

function doPost(e) {
  var b = {};
  try { b = JSON.parse(e.postData.contents); } catch (x) { return out_({ ok: false, err: 'bad json' }); }
  if (!key_() || b.key !== key_()) return out_({ ok: false, err: 'unauthorized' });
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
    if (b.action === 'staff') return out_({ ok: true, q: state_(), calls: calls_().q, now: Date.now() });
    return out_({ ok: false, err: 'unknown action' });
  } finally { L.releaseLock(); }
}

function doGet(e) {
  var p = (e && e.parameter) || {}, s = state_(), c = calls_().q, now = Date.now();
  if (p.a === 'me') {
    var h = hash_(p.ph); if (!h) return out_({ ok: false, why: 'phone' });
    var hits = [];
    Object.keys(s.queues || {}).forEach(function (qk) {
      var Q = s.queues[qk];
      (Q.items || []).forEach(function (it) {
        if ((it.h || []).indexOf(h) < 0) return;
        var cl = c[qk];
        hits.push({ q: qk, doc: Q.doc, br: Q.br, n: it.n, st: it.st, pos: it.pos, ahead: it.ahead, eta: it.eta,
                    appt: it.appt, chk: it.chk, called: !!(cl && cl.n === it.n && it.st === 'wait'),
                    callT: cl && cl.n === it.n ? cl.t : 0, callK: cl && cl.n === it.n ? cl.k : 0 });
      });
    });
    return out_({ ok: hits.length > 0, why: hits.length ? '' : 'notfound', at: s.at, now: now, hits: hits });
  }
  if (p.a === 'board') {
    var res = [];
    Object.keys(s.queues || {}).forEach(function (qk) {
      var Q = s.queues[qk]; if (p.b && Q.br !== p.b) return;
      var cl = c[qk];
      res.push({ q: qk, doc: Q.doc, br: Q.br,
                 wait: (Q.items || []).filter(function (i) { return i.st === 'wait'; }).map(function (i) { return i.n; }),
                 inside: (Q.items || []).filter(function (i) { return i.st === 'in'; }).map(function (i) { return i.n; }),
                 call: cl && now - cl.t < 15 * 60000 ? { n: cl.n, t: cl.t, k: cl.k } : null });
    });
    return out_({ ok: true, at: s.at, now: now, queues: res });
  }
  return out_({ ok: true, at: s.at });
}
