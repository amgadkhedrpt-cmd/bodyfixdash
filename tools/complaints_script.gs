// شكاوي واقتراحات المرضى — مشروع Apps Script مستقل (script.google.com > New project)، بيكتب في شيت "شكاوي واقتراحات المرضى"
// بيتعمل Deploy كـ Web app (Execute as: Me · Who has access: Anyone). الرابط بيتحط في data/complaints_cfg.json
var MAX = 1000;
var BR = { haram: 'الهرم', dokki: 'الدقي' };
var DR = { amgad: 'د. أمجد خضر', alaa: 'د. آلاء حرفوش' };

function out_(o) { return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON); }
function clean_(v, l) {
  v = String(v == null ? '' : v).replace(/[\u0000-\u0008\u000b-\u001f]/g, '').slice(0, l || MAX);
  return /^[=+\-@]/.test(v) ? "'" + v : v;
}

function doPost(e) {
  try {
    var b = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    var t = String(b.text || '').trim();
    if (!t) return out_({ ok: false, err: 'empty' });
    var c = CacheService.getScriptCache(), n = Number(c.get('n') || 0);
    if (n >= 30) return out_({ ok: false, err: 'busy' });
    c.put('n', String(n + 1), 60);
    var L = LockService.getScriptLock(); L.waitLock(10000);
    try {
      SpreadsheetApp.openById('1W8X5x-xit72NbSIoxI4FTWIJ6X0mhi0RhVzIr5LgT_0').getSheets()[0].appendRow([
        new Date(), BR[b.b] || '', DR[b.d] || '', clean_(b.n, 6),
        b.k === 's' ? 'اقتراح' : 'شكوى', clean_(t, MAX), clean_(String(b.ph || '').replace(/\D/g, ''), 14)
      ]);
    } finally { L.releaseLock(); }
    return out_({ ok: true });
  } catch (err) { return out_({ ok: false, err: 'fail' }); }
}

function doGet() { return out_({ ok: true, app: 'complaints' }); }
