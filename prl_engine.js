// BODYFIX — محرك المرتبات: نفس معادلات «أداة المرتبات» بالحرف (منسوخ زي ما هو — ما يتعدلش هنا من غير ما يتعدل في الأداة).
// ملفوف في دالة عشان أساميه الداخلية ما تتلخبطش مع باقي صفحة الحسابات. بيطلع: PE · PEI · PP · PRL_PR · XW
(function(){
// BodyFix payroll engine — pure functions, runs in the browser and in node.
// Inputs are plain row objects read from Medicolize exports; all rules come from `cfg`.
(function (root) {
'use strict';
const pad = n => String(n).padStart(2, '0');
const r2 = x => Math.round((x + Number.EPSILON) * 100) / 100;
const DAYS = { 'حد': 0, 'الحد': 0, 'احد': 0, 'أحد': 0, 'الأحد': 0, 'الاحد': 0, 'اتنين': 1, 'الاتنين': 1, 'اثنين': 1, 'الاثنين': 1, 'تلات': 2, 'التلات': 2, 'ثلاثاء': 2, 'الثلاثاء': 2, 'أربع': 3, 'اربع': 3, 'الأربع': 3, 'الاربع': 3, 'اربعاء': 3, 'الأربعاء': 3, 'الاربعاء': 3, 'خميس': 4, 'الخميس': 4, 'جمعة': 5, 'جمعه': 5, 'الجمعة': 5, 'سبت': 6, 'السبت': 6 };
const DAY_AR = ['الأحد', 'الاتنين', 'التلات', 'الأربع', 'الخميس', 'الجمعة', 'السبت'];

// ---------- value helpers ----------
function toDate(v) {
  if (v == null || v === '') return null;
  if (v instanceof Date) return isNaN(v) ? null : v;
  if (typeof v === 'object' && v.$d) v = v.$d;
  if (typeof v === 'number') { // excel serial
    const ms = Math.round((v - 25569) * 864e5); const d = new Date(ms);
    return new Date(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate(), d.getUTCHours(), d.getUTCMinutes(), d.getUTCSeconds());
  }
  const s = String(v).trim(); const m = s.match(/^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{1,2}):(\d{2})(?::(\d{2}))?)?/);
  if (m) return new Date(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0), +(m[6] || 0));
  const dm = s.match(/^(\d{1,2})[\/.-](\d{1,2})[\/.-](\d{4})(?:[T ](\d{1,2}):(\d{2})(?::(\d{2}))?)?/); // day-first, as written in Egypt
  if (dm) return new Date(+dm[3], +dm[2] - 1, +dm[1], +(dm[4] || 0), +(dm[5] || 0), +(dm[6] || 0));
  const d = new Date(s); return isNaN(d) ? null : d;
}
const ds = d => d ? `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` : '';
const secOf = d => d.getHours() * 3600 + d.getMinutes() * 60 + d.getSeconds();
const hm = sec => sec == null ? '' : `${pad(Math.floor(sec / 3600) % 24)}:${pad(Math.floor(sec % 3600 / 60))}`;
const hms = sec => sec == null ? '' : `${hm(sec)}:${pad(Math.floor(sec % 60))}`;
const str = v => v == null ? '' : String(v).trim();
const num = (v, d = 0) => { const x = typeof v === 'number' ? v : parseFloat(String(v ?? '').replace(/,/g, '')); return isFinite(x) ? x : d; };
const normAr = s => str(s).replace(/[إأآ]/g, 'ا').replace(/ة/g, 'ه').replace(/ى/g, 'ي').replace(/چ/g, 'ج').replace(/\s+/g, ' ').trim();
const ymOf = s => s.slice(0, 7);
function monthDays(ym) { const [y, m] = ym.split('-').map(Number); const n = new Date(y, m, 0).getDate(); return Array.from({ length: n }, (_, i) => `${ym}-${pad(i + 1)}`); }
const wdOf = s => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d).getDay(); };
// "1:00م" / "11:00ص" / "15:00" → seconds since midnight
function parseClock(s) {
  const t = str(s); const m = t.match(/(\d{1,2})(?::(\d{2}))?\s*([صم]|am|pm)?/i); if (!m) return null;
  let h = +m[1]; const mi = +(m[2] || 0); const ap = (m[3] || '').toLowerCase();
  if ((ap === 'م' || ap === 'pm') && h < 12) h += 12; if ((ap === 'ص' || ap === 'am') && h === 12) h = 0;
  if (!ap && h >= 1 && h <= 7) h += 12; // clinic hours: bare 1–7 means afternoon
  return h * 3600 + mi * 60;
}
function parseDays(s) { const out = []; for (const p of str(s).split(/[\/،,\s]+/)) { const k = DAYS[p.trim()]; if (k != null && !out.includes(k)) out.push(k); } return out.sort(); }

// ---------- file reading ----------
// aoa = array of rows (arrays). Finds the header row by required column names.
function tableFrom(aoa, need) {
  for (let i = 0; i < Math.min(aoa.length, 8); i++) {
    const h = (aoa[i] || []).map(str);
    if (need.every(n => h.includes(n))) {
      const rows = []; for (let j = i + 1; j < aoa.length; j++) { const r = aoa[j]; if (!r || r.every(v => v == null || v === '')) continue; const o = {}; h.forEach((k, c) => { if (k) o[k] = r[c] }); rows.push(o) }
      return { headers: h, rows };
    }
  }
  return null;
}
// Identify a Medicolize export (or an errors snapshot / employee file) from its sheets
function identify(book) { // book: {name, sheets:{name:aoa}}
  const S = book.sheets, names = Object.keys(S);
  const data = S.data || S[names[0]];
  const t = (aoa, need) => aoa ? tableFrom(aoa, need) : null;
  let x;
  if (names.some(n => /^Quarter\d$/.test(n)) && names.includes('Annual Sum')) return { kind: 'tracker', book };
  if (S['التفاصيل'] && (x = t(S['التفاصيل'], ['التاريخ', 'اسم المريض', 'نوع الخطأ']))) return { kind: 'docerr', ...x };
  if (S['Data_Entry'] && !S['Attendance_Raw']) return { kind: 'employees', aoa: S['Data_Entry'] };
  if (S['Data_Entry'] && S['Attendance_Raw']) return { kind: 'payroll_output', book };
  if ((x = t(data, ['First Name', 'Referral', 'Created']))) return { kind: 'patients', ...x };
  if ((x = t(data, ['Created', 'Duration', 'User']))) return { kind: 'attendance', ...x };
  if ((x = t(data, ['Procedure', 'Doctor', 'Status'])) && !x.headers.includes('Type')) return { kind: 'operations', ...x };
  if ((x = t(data, ['Start', 'Status', 'Type', 'Doctor']))) return { kind: 'appointments', ...x };
  if ((x = t(data, ['Patient ID', 'Doctor', 'clinicalNotes']))) return { kind: 'encounters', ...x };
  if ((x = t(data, ['Details', 'Users', 'Created']))) return { kind: 'notes', ...x };
  if ((x = t(data, ['Amount', 'Expense Type', 'Expense Info']))) return { kind: 'loans', ...x };
  for (const n of names) if ((x = t(S[n], ['التاريخ', 'اسم المريض', 'نوع الخطأ']))) return { kind: 'docerr', ...x };
  // newer complete-errors report ("تقرير الاختلافات"): الملحوظة = نوع الخطأ, اسم الدكتور = الاسم في النظام
  for (const n of names) if ((x = t(S[n], ['التاريخ', 'اسم المريض', 'الملحوظة']))) { x.rows = x.rows.map(r => ({ ...r, 'نوع الخطأ': r['نوع الخطأ'] ?? r['الملحوظة'], 'الاسم في النظام': r['الاسم في النظام'] ?? r['اسم الدكتور'] })); return { kind: 'docerr', ...x } }
  return { kind: null };
}

// ---------- names ----------
function makeResolver(cfg) {
  const emps = cfg.employees.map(e => e.name);
  const byLow = {}; emps.forEach(n => byLow[n.toLowerCase()] = n);
  const alias = {}; for (const [k, v] of Object.entries(cfg.aliases || {})) alias[normAr(k).toLowerCase()] = v;
  return function resolve(raw) {
    const s = str(raw); if (!s) return null;
    const k = normAr(s).toLowerCase();
    if (k in alias) return alias[k] || null; // explicit '' = ignore on purpose
    if (byLow[s.toLowerCase()]) return byLow[s.toLowerCase()];
    const bare = s.replace(/^dr\.?\s*/i, '').trim().toLowerCase();
    if (byLow[bare]) return byLow[bare];
    return undefined; // unknown
  };
}

// ---------- schedule ----------
// emp.sched = {days:[0..6], start:sec, hours, perDay:{wd:{start,hours}}, dynamic:{starts:[sec..], cutoff:sec}}
// emp.schedChanges = [{from:'YYYY-MM-DD', ...same fields}] (latest applicable wins)
function schedFor(emp, date) {
  let s = emp.sched || {};
  for (const c of (emp.schedChanges || []).slice().sort((a, b) => a.from < b.from ? -1 : 1)) if (c.from <= date) s = { ...s, ...c };
  return s;
}
function dayPlan(emp, date, inSec) {
  const s = schedFor(emp, date), wd = wdOf(date);
  const pd = s.perDay && s.perDay[wd];
  const works = pd ? true : (s.days || []).includes(wd);
  let start = pd && pd.start != null ? pd.start : s.start, hours = pd && pd.hours != null ? pd.hours : s.hours;
  if (s.dynamic && s.dynamic.starts && s.dynamic.starts.length) {
    const [a, b] = s.dynamic.starts; start = inSec != null && inSec >= (s.dynamic.cutoff ?? 13 * 3600) && b != null ? b : a;
    if (inSec == null) start = null;
  }
  return { works, start: start ?? null, hours: hours ?? emp.shiftHours ?? 7 };
}

// ---------- attendance preparation (raw punches → day rows) ----------
const LBL = { half: '🟠 غياب نص يوم', absent: '🔴 غياب', err: '⚠️ خطأ بصمة', ot: '⭐ أوفر تايم يوم', conf: '✅ حضور مؤكد (بصمة معطلة)', leave: '🟢 إجازة مدفوعة', course: '📚 غياب مدفوع - كورس', sick: '🏥 غياب مرضي مدفوع', exam: '📝 غياب مدفوع - امتحانات', present: 'حضور' };
const PAID = ['leave', 'course', 'sick', 'exam'];
const isHome = t => /منزل/.test(String(t || ''));
function prepAttendance(cfg, raw, appts, ym, resolve) {
  const R = cfg.rules.att; const unknown = new Set(); const days = monthDays(ym);
  const punches = {}; // emp -> date -> [{in,out,branch,dur,err,note}]
  for (const r of raw) {
    const c = toDate(r.Created); if (!c || ymOf(ds(c)) !== ym) continue;
    const name = resolve(r.User); if (name === undefined) { unknown.add(str(r.User)); continue } if (!name) continue;
    const dur = num(r.Duration, 0), date = ds(c), inS = secOf(c);
    const outS = (inS + dur) % 86400;
    const err = dur < R.errMinMin * 60 || dur > R.errMaxHours * 3600;
    ((punches[name] = punches[name] || {})[date] = punches[name][date] || []).push({ in: inS, out: outS, dur, branch: str(r.Branch), err, note: str(r.Details) });
  }
  // completed appointments per doctor per day (for "confirmed" days with a broken fingerprint)
  const aptDays = {}, aptFirst = {}; // aptFirst: earliest completed session time per employee/day
  for (const a of appts) { if (str(a.Status) !== 'Completed' || isHome(a.Type)) continue; const d = toDate(a.Start); if (!d) continue; const n = resolve(a.Doctor); if (!n) continue; const k = ds(d); (aptDays[n] = aptDays[n] || new Map()).set(k, ((aptDays[n].get(k)) || 0) + 1);
    const sec = d.getHours() * 3600 + d.getMinutes() * 60; if (sec > 0) { const m = (aptFirst[n] = aptFirst[n] || new Map()); if (!m.has(k) || sec < m.get(k)) m.set(k, sec) } }
  const seenDays = new Set(); for (const r of raw) { const c = toDate(r.Created); if (c && ymOf(ds(c)) === ym) seenDays.add(ds(c)) }
  const workdays = days.filter(d => seenDays.has(d) && wdOf(d) !== 5);
  const leaves = cfg.leaves || []; // [{emp, from, to, paid}]
  const onLeave = (n, d) => leaves.find(l => l.emp === n && l.from <= d && d <= (l.to || l.from));
  const out = [];
  for (const emp of cfg.employees) {
    if (emp.active === false && !(emp.leftDate && emp.leftDate.slice(0, 7) >= ym)) continue;
    const P = punches[emp.name] || {};
    for (const d of days) {
      if (!workdays.includes(d) && !(P[d] || []).length) continue;
      const list = (P[d] || []).slice().sort((a, b) => a.in - b.in);
      const lv = onLeave(emp.name, d);
      const good = list.filter(p => !p.err);
      if (good.length) {
        // several punches the same day (branch move / duplicate) → first in, last out
        const first = good[0]; let last = good[0], lastV = -1;
        for (const p of good) { const v = p.out < first.in ? p.out + 86400 : p.out; if (v > lastV) { lastV = v; last = p } }
        const branches = [...new Set(good.map(p => p.branch))];
        const plan = dayPlan(emp, d, first.in);
        // punched in late but already had a session before the punch → fingerprint error, not lateness
        const fs0 = aptFirst[emp.name] && aptFirst[emp.name].get(d); // R = cfg.rules.att
        if (plan.works && fs0 != null && plan.start != null && first.in - plan.start > 10 * 60 && fs0 <= first.in - (R.punchErrMin != null ? R.punchErrMin : 45) * 60) { // a session that started 45+ min before the punch must have been done before it, so he was there
          out.push({ emp: emp.name, date: d, kind: 'err', punchLate: true, sessFirst: fs0, label: LBL.err, branch: branches.join(' + '), in: first.in, out: last.out, start: plan.start, hours: plan.hours, notes: list.map(p => p.note).filter(Boolean), note: `خطأ بصمة: أول جلسة الساعة ${hm(fs0)} قبل البصمة ${hm(first.in)}` });
          continue;
        }
        out.push({ emp: emp.name, date: d, kind: plan.works ? 'present' : 'ot', label: plan.works ? branches.join(' + ') : LBL.ot, branch: branches.join(' + '), in: first.in, out: last.out, start: plan.start, hours: plan.hours, notes: list.map(p => p.note).filter(Boolean), punches: list.length });
      } else if (list.length) {
        const p = list[0];
        out.push({ emp: emp.name, date: d, kind: 'err', label: LBL.err, branch: p.branch, in: p.in, out: p.out, start: null, hours: R.errHours, notes: list.map(p => p.note).filter(Boolean), punches: list.length });
      } else {
        const plan = dayPlan(emp, d, null);
        if (!plan.works) continue;
        if (lv) { out.push({ emp: emp.name, date: d, kind: lv.type || 'leave', label: LBL[lv.type || 'leave'], start: null, hours: plan.hours, paid: lv.paid !== false, note: lv.note || '' }); continue }
        if (aptDays[emp.name] && aptDays[emp.name].has(d)) { const s0 = dayPlan(emp, d, null); const ns = aptDays[emp.name].get(d); out.push({ emp: emp.name, date: d, kind: 'err', noPunch: true, sess: ns, label: LBL.err, note: `مفيش بصمة، بس اشتغل ${ns} ${ns > 2 && ns < 11 ? 'حالات' : 'حالة'}`, notes: [`مفيش بصمة، بس اشتغل ${ns} ${ns > 2 && ns < 11 ? 'حالات' : 'حالة'}`], start: s0.start ?? (schedFor(emp, d).dynamic ? schedFor(emp, d).dynamic.starts[0] : null), hours: plan.hours }); continue }
        if (emp.leftDate && d > emp.leftDate) { out.push({ emp: emp.name, date: d, kind: 'absent', label: 'بعد ترك العمل', prejoin: true }); continue }
        if (emp.joinDate && d < emp.joinDate) { out.push({ emp: emp.name, date: d, kind: 'absent', label: 'قبل التعيين', prejoin: true }); continue }
        out.push({ emp: emp.name, date: d, kind: 'absent', label: LBL.absent });
      }
    }
  }
  // manual day overrides: {emp,date,kind,label?,in?,out?,start?,hours?}
  for (const o of (cfg.dayOverrides || []).filter(o => o.date && ymOf(o.date) === ym)) {
    const i = out.findIndex(r => r.emp === o.emp && r.date === o.date); if (i < 0 && !o.kind) continue; const base = i >= 0 ? out[i] : { emp: o.emp, date: o.date };
    const row = { ...base, ...o, manual: !!o.kind || !!base.manual, label: o.label || LBL[o.kind] || base.label };
    if (i >= 0) out[i] = row; else out.push(row);
  }
  out.sort((a, b) => a.emp < b.emp ? -1 : a.emp > b.emp ? 1 : a.date < b.date ? -1 : 1);
  return { rows: out, unknown: [...unknown] };
}

// per-row minutes, same formulas as the old Attendance_Raw sheet
function rowCalc(row, isPT) {
  if (row.in == null || row.out == null) return { worked: null, delay: 0, extra: 0, net: 0, late: false, anomaly: false };
  const worked = (row.out < row.in ? row.out + 86400 - row.in : row.out - row.in) / 3600;
  const rawDelay = Math.max(0, (row.in - (row.start || 0)) / 60); // blank official time behaves like 00:00 (old sheet): such rows fall out as anomalies
  const diff = (worked - row.hours) * 60;
  const anomaly = rawDelay > 600 || Math.abs(diff) >= 600;
  const delay = (rawDelay > 600 || Math.max(0, diff) > 600) ? 0 : rawDelay;
  const extra = isPT || (rawDelay > 600 || Math.max(0, diff) > 600) ? 0 : Math.max(0, diff);
  const net = isPT || anomaly ? 0 : diff;
  return { worked, delay, extra, net, late: delay > 10, anomaly };
}


// ---------- tracker (متابعة الموظفين): QuarterN sheet, row 2 = day headers, names in F/G/E/H ----------
function readTracker(sheets, ym) {
  const q = Math.floor((+ym.slice(5, 7) - 1) / 3) + 1; const aoa = sheets['Quarter' + q]; if (!aoa) return null;
  const hdr = aoa[1] || []; const cols = [];
  hdr.forEach((v, i) => { const d = toDate(v); if (d && (v instanceof Date || (typeof v === 'object' && v && v.$d) || typeof v === 'number') && ds(d).slice(0, 7) === ym) cols.push([i, ds(d)]) });
  let nameCol = 5, best = -1;
  for (const c of [5, 6, 4, 7]) { let n = 0; for (let r = 3; r < Math.min(aoa.length, 60); r++) { const v = str((aoa[r] || [])[c]); if (v && /[A-Za-z؀-ۿ]/.test(v) && !/^[\d\s+]+$/.test(v)) n++ } if (n > best) { best = n; nameCol = c } }
  const out = [];
  for (let r = 3; r < aoa.length; r++) { const row = aoa[r] || []; const n = str(row[nameCol]); if (!n || /^https?:/.test(n)) continue; for (const [c, d] of cols) { const code = str(row[c]); if (code) out.push([n, d, code]) } }
  return out;
}

if (typeof module !== 'undefined') module.exports = { readTracker, PAID, toDate, ds, secOf, hm, hms, parseClock, parseDays, tableFrom, identify, makeResolver, schedFor, dayPlan, prepAttendance, rowCalc, monthDays, wdOf, normAr, num, str, r2, LBL, DAY_AR, pad };
root.PE = Object.assign(root.PE || {}, { readTracker, PAID, toDate, ds, secOf, hm, hms, parseClock, parseDays, tableFrom, identify, makeResolver, schedFor, dayPlan, prepAttendance, rowCalc, monthDays, wdOf, normAr, num, str, r2, LBL, DAY_AR, pad });
})(typeof window !== 'undefined' ? window : globalThis);

// One-time import of the old employee_data file (Data_Entry sheet) + the rules baked into the old Python script.
(function (root) {
'use strict';
const PE = root.PE || require('./engine.js');
const { str, num, parseClock, parseDays, DAY_AR } = PE;

// column header (in the old file) → field
const COLS = [
  [h => h === 'الاسم', 'name'], [h => h.includes('الوظيفة'), 'job'], [h => h.includes('الفرع'), 'level'],
  [h => h.includes('الراتب الأساسي'), 'basic'], [h => h.includes('استثنائ'), 'extraAddition'], [h => h.includes('الزيادة السنوية'), 'annual'],
  [h => h.includes('الشفتات'), 'shifts'], [h => h.includes('ساعات/شفت'), 'shiftHours'], [h => h.includes('ساعات إضافية'), 'extraHoursDaily'],
  [h => h.includes('سنة التخرج'), 'gradYear'], [h => h.includes('تاريخ الانضمام'), 'joinDate'], [h => h.includes('التقييم القادم'), 'nextAppraisal'],
  [h => h.includes('أيام الدوام'), 'sDays'], [h => h.includes('بداية الشيفت'), 'sStart'], [h => h.includes('عدد الساعات'), 'sHours'], [h => h.includes('ملاحظات الشيفت'), 'sNotes'],
  [h => h.includes('نظافة شخصية'), 'hygPC'], [h => h.includes('متابعة أجهزة'), 'eqPC'], [h => h.includes('نظافة غرف'), 'roomPC'],
  [h => h.includes('مبيعات (Asst)'), 'salesA'], [h => h.includes('مبيعات (Secr)'), 'salesS'],
  [h => h.includes('استجابة'), 'kpiResp'], [h => h.includes('موعد %'), 'kpiTime'], [h => h.includes('نتائج %'), 'kpiRes'], [h => h.includes('نمو إيرادات'), 'kpiRev'],
  [h => h.includes('ورشة'), 'workshop'], [h => h.includes('ملاح. مكافأة'), 'bonusNote'], [h => h.includes('ملاح. جزاء'), 'penNote'],
  [h => h.includes('بونص (أيام)'), 'bonusDays'], [h => h.includes('جزاء (أيام)'), 'penDays'], [h => h === '🟡 قرض', 'loanManual'], [h => h.includes('UT أيام'), 'utManual'],
];
const TGT = [['كشف تغذية', 'H1'], ['متابعة تغذية', 'H2'], ['جلسات تخسيس', 'H3'], ['كشف ع.ط (هرم)', 'H4'], ['جلسات ع.ط (هرم)', 'H5'], ['كشف ع.ط (دقي)', 'D1'], ['جلسات ع.ط (دقي)', 'D2'], ['حجامة+ريكفري', 'D3'], ['تيكار (دقي)', 'D4']];
const JOBS = { physicaltherapist: 'Physical therapist', physcialtherapist: 'Physical therapist', assistant: 'Assistant', secretary: 'Secretary', housekeeping: 'Housekeeping', nutritiondoctor: 'Nutrition doctor' };

function parseSched(daysTxt, startTxt, hoursV, shiftHours) {
  const days = parseDays(daysTxt), hours = num(hoursV, shiftHours || 7), st = str(startTxt);
  if (!days.length && !st) return null;
  const s = { days, hours, start: null };
  if (/حسب الحضور/.test(st)) { const t = st.split(/أو/).map(parseClock).filter(x => x != null); s.dynamic = { starts: t, cutoff: 13 * 3600 }; s.start = t[0]; return s }
  const parts = [...st.matchAll(/([\d:]+\s*[صم]?)\s*\(([^)]*)\)/g)];
  if (parts.length) { s.perDay = {}; for (const p of parts) { const t = parseClock(p[1]); for (const d of parseDays(p[2])) s.perDay[d] = { start: t, hours } } s.start = parseClock(parts[0][1]); return s }
  s.start = parseClock(st); return s;
}

function importEmployees(aoa) {
  let hi = aoa.findIndex(r => (r || []).some(v => str(v) === 'الاسم'));
  const H = aoa[hi].map(v => str(v).replace(/\n/g, ' '));
  const emps = [];
  for (let i = hi + 1; i < aoa.length; i++) {
    const r = aoa[i]; if (!r) continue; const o = {}; H.forEach((h, c) => { o[h] = r[c] });
    const name = str(o['الاسم']); if (!name) continue;
    const e = { name, targets: {} };
    for (const [test, f] of COLS) { const h = H.find(h => h && test(h)); if (h != null) e[f] = o[h] }
    for (const [lab, k] of TGT) for (const [suf, f] of [['تارجت الشهر', 'curr'], ['تارجت القادم', 'next']]) { const h = H.find(h => h.includes(lab) && h.includes(suf)); if (h) (e.targets[k] = e.targets[k] || {})[f] = num(o[h], 0) }
    const jn = str(e.job).toLowerCase().replace(/\s/g, ''); e.job = JOBS[jn] || 'Physical therapist';
    const lv = str(e.level); e.branch = ['الهرم', 'الدقي'].includes(lv) ? lv : ''; e.senior = lv === 'Senior'; delete e.level;
    for (const f of ['basic', 'annual', 'extraAddition', 'shifts', 'shiftHours', 'extraHoursDaily', 'bonusDays', 'penDays', 'loanManual', 'utManual', 'salesA', 'salesS', 'gradYear']) e[f] = num(e[f], 0);
    if (!e.shiftHours) e.shiftHours = 7;
    for (const [f, d] of [['hygPC', 1], ['eqPC', 1], ['roomPC', 1], ['kpiResp', 1], ['kpiTime', 1], ['kpiRes', 1], ['kpiRev', 0]]) e[f] = e[f] == null || e[f] === '' ? d : num(e[f], d);
    e.sched = parseSched(e.sDays, e.sStart, e.sHours, e.shiftHours) || { days: [], start: null, hours: e.shiftHours };
    e.schedNote = str(e.sNotes); delete e.sDays; delete e.sStart; delete e.sHours; delete e.sNotes;
    for (const f of ['joinDate', 'nextAppraisal']) { const d = PE.toDate(e[f]); e[f] = d ? PE.ds(d) : str(e[f]) }
    for (const f of ['workshop', 'bonusNote', 'penNote']) e[f] = str(e[f]) === 'nan' ? '' : str(e[f]);
    e.workshop = e.workshop.toUpperCase();
    emps.push(e);
  }
  return emps;
}

// All the name maps that lived inside the old script, merged into one table: name as written anywhere → employee
const ALIASES = {
  // Medicolize users / doctors
  'Dr. Adel Ashraf': 'Adel Ashraf Abdullah', 'Dr. Ahmed Ashraf': 'Ahmed Ashraf', 'Ibrahim': 'Ibrahim Mohamad', 'Dr. Ahmad': 'Ahmad Ibrahim', 'Dr. Ahmad Ibrahim': 'Ahmad Ibrahim',
  'Dr. Ahmad Mokhtar': 'Ahmad Mokhtar', 'Dr. Sara Hussein': 'Sarah Hussein', 'Sara Hussein': 'Sarah Hussein', 'Dr. Martina': 'Martina Monis', 'Dr. Yasmin Sakr': 'Yasmin Sakr',
  'Dr. Yasmin Mohamad': 'Yasmin Mohammad', 'Yasmin Mohamad': 'Yasmin Mohammad', 'Dr. Mohammad Reda': 'Mohamed Reda', 'Mohammad Reda': 'Mohamed Reda', 'Hisham': 'Hisham Goda',
  'Dr. Yasmin Ayman': 'Yasmin Ayman', 'Dr. Manar': 'Manar Magdy', 'Sarah Ahmad': 'Sara Ahmad', 'Dr. Sara Ahmad': 'Sara Ahmad', 'Dr. Abdelrahman Abdelbaset': 'Abdelrahman Abdelbaset',
  'Abeer': 'Abeer Osman', 'Dr. Mona Magdy': 'Mona Magdy', 'Anas Abdelwahab': 'Anas Abdel Wahab', 'Fatma Saeed': 'Fatma Saed', 'Rahma': 'Rahma Elsharkawy',
  'Dr. Alaa Harfoush': 'Alaa Harfoush', 'Georgina': 'Georgina Farid', 'Walaa': 'Walaa Ibrahim Semedah', 'Dr Amgad Khedr': '',
  // complete-errors file
  'Adel Ashraf': 'Adel Ashraf Abdullah', 'Yasmin Mohammad': 'Yasmin Mohammad',
  // penalties (Arabic short names)
  'مريم سعد': 'Mariam Saad', 'جورجينا': 'Georgina Farid', 'مريم عماد': 'Mariam Emad', 'بسنت': 'Bassant', 'ندى عبد الرازق': 'Nada Abdel Razik', 'داليا': 'Dalia', 'شروق': 'Shorouk', 'ملك عاشور': 'Malak Ashour',
  // loans
  'انجي': 'Engy Mamdouh', 'ولاء': 'Walaa Ibrahim Semedah', 'د عادل': 'Adel Ashraf Abdullah', 'مريم سكرتاريه': 'Mariam Saad', 'مريم': 'Mariam Saad', 'ملك': 'Malak Ashour', 'ندى': 'Nada Abdel Razik', 'د احمد ابراهيم': 'Ahmad Ibrahim',
};

// Rules that were constants in the old script. Every number here is editable in the tool.
function defaultRules() {
  return {
    att: { errMinMin: 15, punchErrMin: 45, punchErrFree: 2, punchErrDays: 0.25, errMaxHours: 14, errHours: 7, lateMin: 10, anomalyMin: 600, ptNoAutoOT: true, permMaxHours: 2, halfDayRatio: 0.5 },
    otMult: { 'Physical therapist': 1, 'Nutrition doctor': 1, 'Assistant': 1.5, 'Secretary': 1.5, 'Housekeeping': 1.5 },
    commit: { maxLate: 2, maxAbsent: 0, PT: 200, Assistant: 280, Secretary: 300, Housekeeping: 500 },
    pt: { physioFree: 40, physioT1: 70, physioR1: 20, physioR2: 30, seniorPhysio: 30, recovery: 50, hejama: 40, shock1: 20, shock2: 30, priv: 400, reass: 10, assess: 30, tecar: 50, tecarAsst: 10, lymph: 50 },
    asst: { cavit: 10, rf: 5, excilis: 10, cryo: 5, cryoAir: 10, blade: 5, do: 10, enaya: 10, hyg: 120, eq: 200, room: 200 },
    workshop: { YES: 150, INSTRUCTOR: 600, ASSISTANT: 400, TRAINING: 500 },
    secr: { tgt: { growth: 0.05, raiseAt: 1, lowerBelow: 0, lowerBy: 0.1 }, hit: 0.9, H: { H1: 200, H2: 300, H3: 300, H4: 200, H5: 200 }, D: { D1: 300, D2: 300, D3: 300, D4: 300 }, effPool: 300, effW: [0.4, 0.4, 0.2], review: 50, video: 50 },
    clean: { schedPool: 1200 },
    salesPct: 0.03,
    ret: { target: 12, ownShare: 0.4, lastN: 3, activeDays: 14, cohortMonths: 3, minPatients: 5, goodRate: 0.6 },
    perf: { ptSess: 35, ptFiles: 25, ptCommit: 25, ptRet: 15, asSess: 40, asKpi: 30, asCommit: 30, seTgt: 45, seKpi: 25, seCommit: 30 },
    // lateness deductions (circular of Sept 2026), applied from `from`; free = occurrences allowed before deduction starts
    late: { from: '2026-10', double: false, warnCount: 5, warnMonths: 3, freeTotal: 2, firstMinByJob: { Assistant: 10, Secretary: 10, Housekeeping: 10 }, buckets: [{ min: 20, max: 30, free: 2, hours: 1, days: 0 }, { min: 30, max: 60, free: 1, hours: 0, days: 0.25 }, { min: 60, max: 120, free: 1, hours: 0, days: 0.5 }, { min: 120, max: null, free: 0, hours: 0, days: 1, firstDays: 0.5 }] },
    docErr: { warn: 1, half: 5, full: 10 },
    nutrition: { pct: 0.1, exclude: ['ماجنتك', 'مجناتي', 'ليزر'] },
    svcSame: [['ليزر', 'ماجنتك'], ['العنايه بالبشره', 'هيدروفيشيال']],
    complete: { opsNumbers: [2, 5, 8, 11], opsSingle: ['جلسة علاج طبيعي'], apptTypes: ['اعادة تقييم', 'تقييم الجلسه الأخيره'], warnBelow: 0.5 },
    delayBuckets: [10, 30, 60, 120],
  };
}
// service type (Medicolize "Type") → session key
const APT_TYPES = {
  'جلسة علاج طبيعي': 'Physio', 'اعادة تقييم': 'Reass', 'تقييم الجلسه الأخيره': 'Reass', 'كشف علاج طبيعي': 'Assess', 'ج ريكفري': 'Recovery', 'جلسه تصريف ليمفاوي': 'Lymph', 'ج حجامه': 'Hejama', 'تيكار': 'Tecar', 'جلسه منزليه': 'Private',
  'RF': 'RF', 'Cavitation': 'Cavit', 'Cryo-blade': 'Blade', 'Excilis': 'Excilis', 'Cryo-Air': 'CryoAir', 'Cryo': 'Cryo', 'شوك ويف منطقه واحده': 'Shock1', 'شوك ويف علي منطقتين': 'Shock2', 'العنايه بالبشره': 'Enaya',
};

function buildConfig(empAoa) {
  const employees = importEmployees(empAoa);
  const E = n => employees.find(e => e.name === n);
  // schedule fixes that were patched inside the old script
  const fix = (n, f) => { const e = E(n); if (e) f(e) };
  fix('Rawan Wessam', e => { e.sched = { ...e.sched, start: 15 * 3600, hours: 7 }; e.schedNote = 'موعدها الحقيقي 3:00 م (البصمة كانت متسجلة 2:00)' });
  fix('Hisham Goda', e => { e.sched = { ...e.sched, start: 16 * 3600, hours: 7 }; e.schedNote = 'موعده الحقيقي 4:00 م' });
  fix('Mohamed Reda', e => { e.schedChanges = [{ from: '2026-09-17', days: [0, 2, 4], perDay: { 0: { start: 16 * 3600, hours: 6 }, 2: { start: 16 * 3600, hours: 6 }, 4: { start: 14 * 3600, hours: 8 } } }]; e.schedNote = 'بعد الرجوع من الإجازة (17/9): الأحد والتلات 4م-10م، الخميس 2م-10م' });
  fix('Fatma Mahmoud', e => { e.sched = { ...e.sched, days: [6, 1, 3], perDay: { 6: { start: 14 * 3600, hours: 8 }, 1: { start: 14 * 3600, hours: 8 }, 3: { start: 17 * 3600, hours: 5 } } }; e.schedNote = 'السبت والاتنين 2م-10م، الأربع 5م-10م' });
  for (const n of ['Ahmed Ashraf', 'Sara Ahmad', 'Yasmin Ayman', 'Abdelrahman Abdelbaset', 'Rahma Elsharkawy', 'Mahmoud Gomaa', 'Ola Mohammad']) fix(n, e => { e.sched = { ...e.sched, hours: 7 } });
  fix('Bassant', e => { e.sched = { ...e.sched, start: 11 * 3600, dynamic: { starts: [11 * 3600, 15 * 3600], cutoff: 13 * 3600 } }; e.schedNote = 'سكرتارية - 11ص أو 3م حسب الحضور' });
  fix('Georgina Farid', e => { e.special = { georgina: { cutoff: 15 * 3600, coverFor: 'Bassant', freeWeekday: 6 } }; e.schedNote = (e.schedNote ? e.schedNote + ' — ' : '') + 'الوقت قبل 3 العصر مش أوفر تايم، إلا السبت أو يوم غياب بسنت' });
  return { version: 1, employees, aliases: { ...ALIASES }, rules: defaultRules(), aptTypes: { ...APT_TYPES }, leaves: [], dayOverrides: [] };
}


// Read an old payroll output (BodyFix_Payroll_*.xlsx, Data_Entry sheet, cached values) into a month snapshot for comparisons
function colIdx(L) { let n = 0; for (const ch of L) n = n * 26 + ch.charCodeAt(0) - 64; return n - 1 }
function snapshotFromOld(deAoa, attAoa, rules) {
  // older layouts (July 2026) have an extra bonus-amount column after "بونص أيام": drop it so the column letters line up
  const hdr = (deAoa || [])[1] || [];
  if (!/جزاء/.test(str(hdr[19])) && /جزاء/.test(str(hdr[20]))) deAoa = deAoa.map(r => r ? [...r.slice(0, 19), ...r.slice(20)] : r);
  const g = (r, L) => num(r[colIdx(L)], 0);
  const GR = { 'Physical therapist': 'BB', 'Assistant': 'BV', 'Secretary': 'EB', 'Housekeeping': 'EI', 'Nutrition doctor': 'EO' };
  const J = { 'Physical therapist': { s: 'AX', c: 'AY', k: 'BA', sa: null }, 'Assistant': { s: 'BK', c: 'BO', k: 'BS', sa: 'BU' }, 'Secretary': { s: 'DQ', c: 'DX', k: 'DY', sa: 'EA' }, 'Housekeeping': { s: null, c: 'EC', k: 'EF', sa: 'EH' }, 'Nutrition doctor': { s: 'EL', c: null, k: null, sa: 'EN' } };
  let ym = ''; for (const r of attAoa || []) { const d = PE.toDate(r && r[1]); if (d && /^\d{4}-/.test(PE.ds(d))) { const y = PE.ds(d).slice(0, 7); if (y > ym) ym = y } }
  const emps = {}; let total = 0; const byJob = {};
  for (let i = 2; i < deAoa.length; i++) {
    const r = deAoa[i]; if (!r) continue; const name = str(r[1]); const job = str(r[2]); if (!name || !GR[job]) continue;
    const j = J[job], sc = g(r, 'J'), mult = (rules.otMult || {})[job] ?? 1, grand = g(r, GR[job]);
    const commit = j.c ? g(r, j.c) : 0;
    const parts = { base: g(r, 'E') + g(r, 'F') + g(r, 'FF'), dailyOT: g(r, 'P'), ot: g(r, 'Q') * sc * mult, bonusDays: g(r, 'S') * sc, absence: -g(r, 'R') * sc, penalties: -(g(r, 'T') * sc + g(r, 'FD')), loans: -g(r, 'U'),
      sessions: j.s ? g(r, j.s) : 0, commit, kpi: j.k ? g(r, j.k) - commit : 0, sales: j.sa ? g(r, j.sa) : 0, extra: job === 'Secretary' ? g(r, 'ER') : 0 };
    const sum = Object.values(parts).reduce((a, b) => a + b, 0); if (Math.abs(sum - grand) > 0.5) parts.other = grand - sum;
    const flags = {}; if (j.c) flags.commit = { label: 'بونص الالتزام', on: commit > 0, amount: commit };
    if (job === 'Physical therapist' && g(r, 'AZ')) flags.workshop = { label: 'بونص الورشة', on: true, amount: g(r, 'AZ') };
    if (g(r, 'S')) flags.bonusDays = { label: 'أيام بونص', on: true, amount: parts.bonusDays };
    if (g(r, 'Q') > 0.001) flags.ot = { label: 'أوفر تايم', on: true, amount: parts.ot };
    if (job === 'Secretary') { const T = { H1: 'CA', H2: 'CF', H3: 'CK', H4: 'CP', H5: 'CU', D1: 'DA', D2: 'DF', D3: 'DK', D4: 'DP' }; const br = str(r[3]) === 'الهرم' ? 'H' : str(r[3]) === 'الدقي' ? 'D' : null; for (const [k, L] of Object.entries(T)) if (br && k[0] === br) flags['t_' + k] = { label: 'تارجت ' + ({ H1: 'كشف التغذية', H2: 'متابعة التغذية', H3: 'جلسات التخسيس', H4: 'كشف ع.ط', H5: 'جلسات ع.ط', D1: 'كشف ع.ط', D2: 'جلسات ع.ط', D3: 'حجامة وريكفري', D4: 'تيكار' })[k], on: g(r, L) > 0, amount: g(r, L) } }
    if (parts.sales > 0) flags.sales = { label: 'بونص المبيعات', on: true, amount: parts.sales };
    emps[name] = { job, grand, parts, flags, attDays: g(r, 'L'), ut: g(r, 'R'), delays: g(r, 'M'), fileReq: g(r, 'Y'), fileDone: g(r, 'Z') };
    if (g(r, 'S')) { emps[name].bonusD = g(r, 'S'); emps[name].bonusNote = str(r[colIdx('EY')]) }
    // per-type session counts (and the PT per-type pay) so next month's analysis can compare type by type
    { const SK = job === 'Physical therapist' ? [['Tecar', 'AF', 'AO'], ['Assess', 'AG', 'AP'], ['Reass', 'AH', 'AQ'], ['Private', 'AI', 'AR'], ['Shock2', 'AJ', 'AS'], ['Shock1', 'AK', 'AT'], ['Hejama', 'AL', 'AU'], ['Recovery', 'AM', 'AV'], ['Physio', 'AN', 'AW']]
        : job === 'Assistant' ? [['Enaya', 'BC'], ['DO', 'BD'], ['Blade', 'BE'], ['CryoAir', 'BF'], ['Cryo', 'BG'], ['Excilis', 'BH'], ['RF', 'BI'], ['Cavit', 'BJ']] : [];
      const ss = {}, sb = {}; for (const [k, c, b] of SK) { const n = g(r, c); if (n) { ss[k] = n; if (b) sb[k] = g(r, b) } }
      if (Object.keys(ss).length) { emps[name].sessions = ss; if (Object.keys(sb).length) emps[name].sessB = sb } }
    // loan balance written in the notes ("... متبقي 5000", "تقسيط 2500 ج شهريًا"): the real carried balance, which the columns don't hold
    { const nt = (r || []).filter(c => typeof c === 'string' && /سلف/.test(c) && /متبقي|المتبقي/.test(c)).join(' ');
      if (nt) { const d = s => +String(s).replace(/[٠-٩]/g, ch => '٠١٢٣٤٥٦٧٨٩'.indexOf(ch)).replace(/,/g, '');
        const m = nt.match(/المتبقي|متبقي/) && nt.match(/(?:ال)?متبقي\s*:?\s*([\d٠-٩,.]+)/); const ins = nt.match(/تقسيط\s*([\d٠-٩,.]+)/); const pv = nt.match(/سلف[ةه]?\s*سابق[ةه]\s*:?\s*([\d٠-٩,.]+)/);
        if (m) emps[name].loanNote = { left: d(m[1]), inst: ins ? d(ins[1]) : 0, prev: pv ? d(pv[1]) : null } } }
    total += grand; byJob[job] = (byJob[job] || 0) + grand;
  }
  return { ym, total, byJob, emps, imported: true };
}


// stable employee fields live in settings; the rest are this month's inputs
const STABLE = ['name', 'job', 'branch', 'senior', 'basic', 'annual', 'annualNote', 'shifts', 'shiftHours', 'extraHoursDaily', 'gradYear', 'joinDate', 'nextAppraisal', 'sched', 'schedNote', 'schedChanges', 'special', 'instapay', 'active'];
const MONTHLY = { bonusDays: 'bonusDays', penDays: 'penDays', loanManual: 'loanManual', utManual: 'utManual', extraAddition: 'extraAddition', workshop: 'workshop', bonusNote: 'bonusNote', penNote: 'penNote', hygPC: 'hygPC', eqPC: 'eqPC', roomPC: 'roomPC', salesA: 'salesA', salesS: 'salesS', kpiResp: 'kpiResp', kpiTime: 'kpiTime', kpiRes: 'kpiRes', kpiRev: 'kpiRev' };
function splitConfig(cfg) {
  const inputs = {};
  cfg.employees = cfg.employees.map(e => {
    const I = {};
    for (const [k, f] of Object.entries(MONTHLY)) { const v = e[k]; if (v != null && v !== '' && !(typeof v === 'number' && v === 0 && !['kpiRev'].includes(k))) I[f] = v }
    for (const [k, t] of Object.entries(e.targets || {})) { if (t.curr) I['t_' + k] = t.curr; if (t.next) I['n_' + k] = t.next }
    if (Object.keys(I).length) inputs[e.name] = I;
    const o = {}; for (const k of STABLE) if (e[k] !== undefined) o[k] = e[k]; return o;
  });
  return { cfg, inputs };
}

const api = { splitConfig, STABLE, MONTHLY, snapshotFromOld, importEmployees, parseSched, buildConfig, defaultRules, ALIASES, APT_TYPES };
if (typeof module !== 'undefined') module.exports = api;
root.PEI = api;
})(typeof window !== 'undefined' ? window : globalThis);

// Payroll calculation — same rules as the old Python script, but every constant comes from cfg.rules.
(function (root) {
'use strict';
const PE = root.PE || require('./engine.js');
const { toDate, ds, str, num, r2, normAr, rowCalc, secOf } = PE;

const JOBS = ['Physical therapist', 'Assistant', 'Secretary', 'Housekeeping', 'Nutrition doctor'];
const JOB_AR = { 'Physical therapist': 'أخصائي علاج طبيعي', 'Assistant': 'مساعد', 'Secretary': 'سكرتارية', 'Housekeeping': 'نظافة', 'Nutrition doctor': 'تغذية' };

// ---------- penalties from Medicolize Notes ----------
function parsePenalty(t) {
  t = str(t); let days = 0, cash = 0; const mc = t.match(/مبلغ\s*(\d+(?:\.\d+)?)\s*جنيه/); if (mc) cash = +mc[1];
  if (/لفت\s*نظر/.test(t) && !/خصم/.test(t)) days = 0;
  else if (/ربع\s*يوم/.test(t)) days = 0.25; else if (/(نص|نصف)\s*يوم/.test(t)) days = 0.5; else if (/يومين/.test(t)) days = 2;
  else if (!mc) { const m = t.match(/(\d+)\s*(?:أيام|يوم)/); if (m) days = +m[1]; else if (/خصم\s*[(\[«"]?\s*يوم/.test(t)) days = 1 }
  return { days, cash };
}
function readNotes(rows, ym, resolve) {
  const out = [], unknown = new Set();
  for (const r of rows) {
    const t = str(r.Details); if (!/مخالف|جزاء/.test(t)) continue;
    // the incident date written in the note ("بتاريخ 31 / 10 / 2026") decides the month; otherwise the day it was written
    const md = t.match(/بتاريخ\s*(\d{1,2})\s*[\/\-.]\s*(\d{1,2})\s*[\/\-.]\s*(\d{4})/); const c = md ? new Date(Date.UTC(+md[3], +md[2] - 1, +md[1], 12)) : toDate(r.Created); if (c && ds(c).slice(0, 7) !== ym) continue;
    let body = t.replace(/^نموذج\s*مخالف[هة]\s*/, ''); let viol = body, pen = '';
    const i = body.search(/الجزاء/); if (i >= 0) { viol = body.slice(0, i); pen = body.slice(i + 6) }
    viol = viol.replace(/^المخالف[هة]\s*/, '').trim(); pen = pen.trim();
    const p = parsePenalty(pen);
    for (const u of str(r.Users).split(/[,،\/]+/).map(s => s.trim()).filter(Boolean)) {
      const n = resolve(u); if (n === undefined) { unknown.add(u); continue } if (!n) continue;
      out.push({ id: `${ds(c)}|${u}|${viol.slice(0, 40)}`, emp: n, date: c ? ds(c) : '', violation: viol, penalty: pen, days: p.days, cash: p.cash });
    }
  }
  return { list: out, unknown: [...unknown] };
}
// bonus / reward notes ("مكافأة" / "بونص" / "حافز"): suggestions for the bonus column, never applied on their own
function readBonusNotes(rows, ym, resolve) {
  const out = [];
  for (const r of rows) {
    const t = str(r.Details); if (!/مكاف[أاآ]?[ةه]|بونص|حافز/.test(t) || /مخالف/.test(t)) continue;
    const md = t.match(/بتاريخ\s*(\d{1,2})\s*[\/\-.]\s*(\d{1,2})\s*[\/\-.]\s*(\d{4})/); const c = md ? new Date(Date.UTC(+md[3], +md[2] - 1, +md[1], 12)) : toDate(r.Created); if (c && ds(c).slice(0, 7) !== ym) continue;
    let days = 0; if (/ربع\s*يوم/.test(t)) days = 0.25; else if (/(نص|نصف)\s*يوم/.test(t)) days = 0.5; else if (/يومين/.test(t)) days = 2; else { const m = t.match(/(\d+(?:\.\d+)?)\s*(?:أيام|ايام|يوم)/); if (m) days = +m[1]; else if (/(ب)?يوم/.test(t)) days = 1 }
    for (const u of str(r.Users).split(/[,،\/]+/).map(s => s.trim()).filter(Boolean)) { const n = resolve(u); if (n) out.push({ emp: n, date: c ? ds(c) : '', days, text: t.replace(/\s+/g, ' ').slice(0, 220) }) }
  }
  return out;
}
// ---------- loans from Expense Payments ----------
function readLoans(rows, ym, resolve) {
  const out = [], unknown = new Set();
  for (const r of rows) {
    const info = str(r['Expense Info']); if (!/سلف/.test(info) && !/سلف/.test(str(r.Details))) continue;
    if (str(r.Refunded).toLowerCase() === 'true' || r.Refunded === true) continue;
    const c = toDate(r.Created); if (c && ds(c).slice(0, 7) !== ym) continue;
    const nm = info.replace(/سلف[ةه]/g, '').replace(/\s+/g, ' ').trim();
    const n = resolve(nm); if (n === undefined) { unknown.add(nm); continue } if (!n) continue;
    out.push({ emp: n, date: c ? ds(c) : '', amount: num(r.Amount), raw: info, id: n + '|' + str(r.Created) + '|' + num(r.Amount) });
  }
  return { list: out, unknown: [...unknown] };
}
// ---------- complete errors: several snapshot files merged, duplicates dropped ----------
function mergeDocErrors(files, resolve, groups) {
  const seen = new Map(), dups = [], unknown = new Set(), similar = [];
  for (const f of files) for (const r of f.rows) {
    const d = toDate(r['التاريخ']); const who = str(r['الاسم في النظام']) || str(r['المسؤول']) || str(r['اسم الموظف']) || str(r['اسم الدكتور']);
    if (!d || !who) continue;
    const mm = who.match(/المواعيد:\s*([^/)]+)/); const n = resolve(mm ? mm[1].trim() : who); if (n === undefined) unknown.add(who);
    const e = { date: ds(d), patient: str(r['اسم المريض']), type: str(r['نوع الخطأ']), service: str(r['الخدمة']), who, emp: n || null, file: f.name, apts: r['عدد المواعيد'], ops: r['عدد العمليات'] };
    if (/اختلاف في الخدمة/.test(e.type) && sameService(e.service, groups)) { similar.push(e); continue }
    const k = [e.date, normAr(e.type), normAr(e.patient), normAr(who)].join('|');
    if (seen.has(k)) dups.push(e); else seen.set(k, e);
  }
  return { list: [...seen.values()], dups, unknown: [...unknown], similar };
}
// "(المواعيد: كرايو اير / العمليات: جلسة كرايو اير)" → same service written differently (one name contains the other)
const SVC_SAME = [['ليزر', 'ماجنتك'], ['العنايه بالبشره', 'هيدروفيشيال']];
// nutrition pay items: which service group a line belongs to (null = not counted: magnetic, laser, physio...)
function nutItem(name, NR) {
  const n = normAr(String(name || '')); const ex = ((NR && NR.exclude) || ['ماجنتك', 'مجناتي', 'ليزر']).map(normAr);
  if (!n || ex.some(x => n.includes(x))) return null;
  if (/حقن/.test(n)) return 'حقن';
  if (/كشف التغذ/.test(n)) return 'كشف تغذية';
  if (/^(م تغذيه|متابعه التغذيه|متابعه تغذيه|م ت |متابعه ت )/.test(n + ' ') || /تغذيه/.test(n)) return 'متابعة تغذية';
  if (/(كافيت|كرايو|كر ايو|راديو|فريكونس|rf|اكسيليس|excilis|هيدروفيشيال|العنايه بالبشره|بشره|تخسيس|تيارات)/i.test(n)) return 'أجهزة تخسيس وبشرة';
  return null;
}
function sameService(txt, groups) {
  const m = String(txt || '').match(/المواعيد:\s*(.*?)\s*\/\s*العمليات:\s*(.*?)\)?\s*$/); if (!m) return false;
  const cl = t => normAr(String(t).replace(/\(.*?\)/g, ' ')).replace(/(^|\s)(جلسه|جلسة|ج|حقنه|حقنة|اونلاين|أونلاين|online)(?=\s|$)/gi, ' ').replace(/\s+/g, ' ').trim();
  const a = cl(m[1]), b = cl(m[2]); if (!a || !b) return false; if (a.includes(b) || b.includes(a)) return true;
  // services the clinic treats as the same thing (rules.svcSame groups)
  return (groups || SVC_SAME).some(g => { const G = g.map(cl); return G.some(x => a.includes(x)) && G.some(x => b.includes(x)) });
}
// ---------- sessions & file completion ----------
function sessionsBy(appts, cfg, resolve) {
  const S = {}, unknownDoc = new Set(), unknownType = {};
  for (const a of appts) {
    if (str(a.Status) !== 'Completed') continue;
    const n = resolve(a.Doctor); const t = str(a.Type); const k = cfg.aptTypes[t];
    if (n === undefined) { unknownDoc.add(str(a.Doctor)); continue } if (!n) continue;
    if (!k) { unknownType[t] = (unknownType[t] || 0) + 1; continue }
    (S[n] = S[n] || {})[k] = (S[n][k] || 0) + 1;
  }
  return { S, unknownDoc: [...unknownDoc], unknownType };
}
function completion(cfg, ops, appts, enc, resolve) {
  const C = cfg.rules.complete, req = {}, done = {};
  const numRe = new RegExp(`^ج\\s*ع\\s*ط\\s*(${C.opsNumbers.join('|')})$`);
  const single = new Set(C.opsSingle.map(normAr));
  const day = v => { const d = toDate(v); return d ? ds(d) : '' };
  const R0 = n => (req[n] = req[n] || { ops: 0, apt: 0, asst: 0, moved: 0 });
  // a senior put on the appointment as assistant owns that patient's file for the session
  const asstOf = {}; for (const a of appts) { const as = str(a.Assistants); if (!as || str(a.Status) !== 'Completed') continue; const k = str(a['Patient ID']) + '|' + day(a.Start); if (k.length > 2) asstOf[k] = as.split(/[,،]/)[0].trim() }
  const helper = (doc, pid, d) => { const as = pid && d ? asstOf[str(pid) + '|' + d] : null; if (!as) return null; const a = resolve(as); return a && a !== resolve(doc) ? a : null };
  for (const o of ops) {
    if (str(o.Status) !== 'Completed') continue; const nm = normAr(o.Name);
    if (!(numRe.test(nm) || single.has(nm))) continue;
    const n = resolve(o.Doctor); if (n) R0(n).ops++;
  }
  const at = new Set(C.apptTypes.map(normAr));
  for (const a of appts) { if (str(a.Status) !== 'Completed' || !at.has(normAr(a.Type))) continue; const d = resolve(a.Doctor); if (d) R0(d).apt++ }
  // a senior put on any completed appointment as assistant owes a file for it, whatever the session number
  for (const a of appts) { if (str(a.Status) !== 'Completed' || !str(a.Assistants)) continue; const d = resolve(a.Doctor); for (const nm of str(a.Assistants).split(/[,،]/).map(s => s.trim()).filter(Boolean)) { const as = resolve(nm); if (as && as !== d) R0(as).asst++ } }
  for (const e of enc) { const n = resolve(e.Doctor || e['Created By']); if (!n) continue; done[n] = (done[n] || 0) + 1 }
  return { req, done };
}
// secretary achieved targets per branch
function secrAchieved(appts, cfg) {
  const B = { 'BODYFIX Center': 'H', 'FIX ZONE': 'D' }, out = { H: { H1: 0, H2: 0, H3: 0, H4: 0, H5: 0 }, D: { D1: 0, D2: 0, D3: 0, D4: 0 } };
  const TK = ['Cavitation', 'RF', 'Excilis', 'Cryo', 'Cryo-Air', 'Cryo-blade', 'العنايه بالبشره'];
  for (const a of appts) {
    if (str(a.Status) !== 'Completed') continue; const b = B[str(a.Branch)], t = str(a.Type); if (!b) continue;
    if (b === 'H') { if (t === 'كشف تغذيه') out.H.H1++; else if (t === 'متابعة تغذيه' || (cfg.rules.secrOnlineFollowup && t === 'متابعة تغذيه اونلاين')) out.H.H2++; else if (TK.includes(t)) out.H.H3++; else if (t === 'كشف علاج طبيعي') out.H.H4++; else if (t === 'جلسة علاج طبيعي') out.H.H5++ }
    else { if (t === 'كشف علاج طبيعي') out.D.D1++; else if (t === 'جلسة علاج طبيعي') out.D.D2++; else if (t === 'ج حجامه' || t === 'ج ريكفري') out.D.D3++; else if (t === 'تيكار') out.D.D4++ }
  }
  return out;
}

// Georgina-type rule: time before a cutoff isn't overtime, except on a free weekday or a day the covered colleague is absent
function applyEarlyCutoff(rows, emp, allRows) {
  const g = emp.special && emp.special.georgina; if (!g) return rows;
  const cover = new Set(allRows.filter(r => r.emp === g.coverFor && r.kind === 'absent').map(r => r.date));
  return rows.map(r => {
    if (r.in == null || r.out == null || r.start == null) return r;
    if (PE.wdOf(r.date) === g.freeWeekday || cover.has(r.date) || r.start < g.cutoff) return r;
    const worked = (r.out < r.in ? r.out + 86400 - r.in : r.out - r.in) / 60, extra = worked - r.hours * 60;
    const cut = Math.min(Math.max(0, (g.cutoff - r.in) / 60), Math.max(0, extra));
    return cut > 0 ? { ...r, hours: r.hours + cut / 60, earlyCut: cut } : r;
  });
}

function delayBuckets(calcs, edges) { const [a, b, c, d] = edges; let t1 = 0, t2 = 0, t3 = 0; for (const x of calcs) { if (x.anomaly || x.raw == null || ['half', 'ot', 'leave', 'course', 'sick', 'exam'].includes(x.kind)) continue; const m = x.rawDelay; if (m > a && m < b) t1++; else if (m >= b && m < c) t2++; else if (m >= c && m < d) t3++ } return [t1, t2, t3] }

// ---------- main ----------
// month = {ym, inputs:{empName:{...manual fields}}, prevNext:{empName:{H1..}}, penaltyEdits:{id:{days,cash,off}}, reqEdits:{empName:number}}
function computePayroll(cfg, data, month) {
  const resolve = PE.makeResolver(cfg), ym = month.ym, R = cfg.rules;
  const appts = data.appointments || [];
  const att = PE.prepAttendance(cfg, data.attendance || [], appts, ym, resolve);
  const ses = sessionsBy(appts, cfg, resolve);
  const comp = completion(cfg, data.operations || [], appts, data.encounters || [], resolve);
  const notes = readNotes(data.notes || [], ym, resolve);
  const loans = readLoans(data.loans || [], ym, resolve);
  const docs = mergeDocErrors(data.docerr || [], resolve, R.svcSame);
  const ach = secrAchieved(appts, cfg);
  const trk = {}; const trkUnknown = new Set(); for (const [n0, d, c] of (data.tracker || [])) { const n = resolve(n0); if (n === undefined) { trkUnknown.add(n0); continue } if (!n) continue; (trk[n] = trk[n] || {})[d] = c }
  const inputs = month.inputs || {}, warnings = [];
  const unknown = { attendance: att.unknown, doctors: ses.unknownDoc, notes: notes.unknown, loans: loans.unknown, docerr: docs.unknown, tracker: [...trkUnknown] };
  const emps = [];
  // was there a workshop this month? = at least one PT marked as attending it (or month.wsHeld set by hand) — no workshop → nobody gets a workshop warning (Amgad 2/1)
  const wsHeld = month.wsHeld != null ? !!month.wsHeld : (cfg.employees || []).some(e => e.job === 'Physical therapist' && WS_OK.test(String(((inputs[e.name] || {}).workshop) || e.workshop || '').toUpperCase()));
  for (const e of cfg.employees) {
    if (e.active === false && !(e.leftDate && e.leftDate.slice(0, 7) >= ym)) continue;
    const I = { ...(inputs[e.name] || {}) }; const v = (k, d) => I[k] != null && I[k] !== '' ? I[k] : (e[k] != null && e[k] !== '' ? e[k] : d);
    // allowances grow with the number of shifts (full time 26 = x2 of part time 13), never below the base rule
    const allowF = R.scaleAllow === false ? 1 : Math.max(1, num(v('shifts', 0)) / (num(R.scaleBase) || 13));
    const AL = { f: allowF, docHalf: Math.round(R.docErr.half * allowF), docFull: Math.round(R.docErr.full * allowF), commitLate: Math.round(R.commit.maxLate * allowF), lateFree: null };
    const extraHrsOf = () => num(v('extraHoursDaily', 0));
    const ov = (k, val) => I['ov_' + k] != null && I['ov_' + k] !== '' ? num(I['ov_' + k]) : val;
    const job = e.job, isPT = job === 'Physical therapist', mult = R.otMult[job] ?? 1;
    // attendance
    let rows = att.rows.filter(r => r.emp === e.name); rows = applyEarlyCutoff(rows, e, att.rows);
    const ptOT = isPT && (e.autoOT || /^y/i.test(str(I.autoOT || ''))); // a doctor whose extra punch hours count as overtime (set per person)
    const T0h = ym >= '2026-11' ? (trk[e.name] || {}) : {};   // from Nov 2026: tracker half day + punch up to 60% of the shift → half day on its own
    const calcs = rows.map(r => { let c = rowCalc(r, isPT && !ptOT);
      if (T0h[r.date] === 'غ ن' && r.kind === 'present' && !r.manual && !r.trkOk && !r.trkIgnore && r.in != null && c.worked != null && r.hours && c.worked <= r.hours * 0.6) { r = { ...r, kind: 'half', autoHalf: true, label: '🟠 غياب نص يوم' }; c = rowCalc(r, isPT && !ptOT) }
      const rawDelay = r.in == null ? null : Math.max(0, (r.in - (r.start || 0)) / 60); return { ...r, ...c, rawDelay, raw: r.in } });
    const attDays = ov('attDays', calcs.filter(r => r.kind !== 'absent').length);
    const absent = calcs.filter(r => r.kind === 'absent').length + 0.5 * calcs.filter(r => r.kind === 'half' && !r.paidHalf).length; // a paid half day isn't deducted
    const delays = ov('delays', calcs.filter(r => r.late && !['half', 'ot', 'leave', 'course', 'sick', 'exam', 'conf'].includes(r.kind) && !(month.reqExcuse || {})[e.name + '|' + r.date] && !(((month.permExcuse || {})[e.name + '|' + r.date] || 0) * 60 >= r.rawDelay - 10)).length); // a half day is charged as half an absence, not as lateness
    const netMin = calcs.reduce((s, r) => s + (r.net || 0), 0);
    const shiftHrs = num(v('shiftHours', 7), 7) || 7;
    const otAuto = isPT && R.att.ptNoAutoOT && !ptOT ? 0 : Math.max(0, netMin) / 60 / shiftHrs; // late minutes reduce overtime (as decided)
    const T = trk[e.name] || {};
    const otDayCount = calcs.reduce((s, r) => { if (r.kind === 'ot' && r.otHalf) return s + 0.5; const t = r.trkIgnore ? null : T[r.date]; if (t === 'ض ن') return s + 0.5; if (t === 'ض ي' || r.kind === 'ot') return s + 1; return s }, 0);
    const trkAbs = Object.entries(T).filter(([, c]) => c === 'غ ط' || c === 'غ ئ').map(([d]) => d), trkHalf = Object.entries(T).filter(([, c]) => c === 'غ ن').map(([d]) => d);
    const sysAbs = calcs.filter(r => r.kind === 'absent').map(r => r.date);
    const otDays = ov('otDays', otAuto + otDayCount + num(I.otExtra, 0));
    const ut = ov('ut', absent + num(v('utManual', 0), 0));
    // deductions
    const myDocs = docs.list.filter(d => d.emp === e.name), docN = myDocs.length;
    // month-level factor for complete errors: 1 = full, 0.5 = lighter, 0 = warning only
    const dFac = month.docErrFactor != null && month.docErrFactor !== '' ? num(month.docErrFactor) : 1;
    const docDaysFull = docN >= AL.docFull ? 1 : docN >= AL.docHalf ? 0.5 : 0;
    const noPen = e.job === 'Nutrition doctor';   // the nutrition doctor has no penalties (owner's rule, Dec 2026)
    const docDays = noPen ? 0 : I.docErrDays != null && I.docErrDays !== '' ? num(I.docErrDays) : docDaysFull * dFac;
    const pens = notes.list.filter(p => p.emp === e.name).map(p => { const ed = (month.penaltyEdits || {})[p.id]; return ed ? { ...p, ...ed } : p });
    const penDaysNotes = noPen ? 0 : pens.filter(p => !p.off).reduce((s, p) => s + num(p.days), 0); let penCash = noPen ? 0 : pens.filter(p => !p.off).reduce((s, p) => s + num(p.cash), 0);
    // workshop (PTs, from Nov 2026): missed → warning; missed two months in a row (from Dec 2026) → half a day, unless you cancel it (wsDedOff)
    const wsMiss = job === 'Physical therapist' && ym >= '2026-11' && wsHeld && attDays > 0 && !/YES|INSTRUCTOR|ASSISTANT|TRAINING/.test(str(v('workshop', '')).toUpperCase());
    const wsRep = wsMiss && ym >= '2026-12' && !!(month.prevWs || {})[e.name], wsOff = wsRep && !!I.wsDedOff, wsDays = wsRep && !wsOff ? 0.5 : 0;
    const penDays = ov('penDays', num(v('penDays', 0)) + penDaysNotes + docDays + wsDays);
    // when the total was overridden below the automatic deductions, the slip says warning only (no deduction) for complete errors
    const docDaysEff = I.ov_penDays != null && I.ov_penDays !== '' && num(I.ov_penDays) < docDays + penDaysNotes ? 0 : docDays;
    const notesOff = I.ov_penDays != null && I.ov_penDays !== '' && num(I.ov_penDays) < penDaysNotes + docDays;
    const LOFF = new Set(month.loanOff || []);
    const myLoansAll = loans.list.filter(l => l.emp === e.name).map(l => ({ ...l, off: LOFF.has(l.id) })), myLoans = myLoansAll.filter(l => !l.off);
    // loan ledger: balance carried from last month + this month's loans; deduct the installment, carry the rest
    const PL = (month.prevLoans || {})[e.name] || {};
    const loanNew = r2(num(v('loanManual', 0)) + myLoans.reduce((s, l) => s + l.amount, 0));
    let loanPrev = r2(ov('loanPrev', num(PL.left, 0)));
    // a deduction typed above what is on record means an older balance the tool doesn't know: count the difference as previous loans
    if ((I.ov_loanPrev == null || I.ov_loanPrev === '') && I.ov_loan != null && I.ov_loan !== '' && num(I.ov_loan) > loanPrev + loanNew) loanPrev = r2(num(I.ov_loan) - loanNew);
    const loanTotal = r2(loanPrev + loanNew);
    const lm = num(I.loanMonths, 0), carriedInst = num(PL.inst, 0);
    let loanInst = lm > 0 ? Math.ceil(loanTotal / lm) : carriedInst;
    const autoLoan = lm > 0 ? Math.min(loanTotal, loanInst) : carriedInst > 0 ? Math.min(loanPrev, carriedInst) + loanNew : loanTotal;
    const loan = r2(Math.min(loanTotal, Math.max(0, ov('loan', autoLoan))));
    const loanLeft = r2(loanTotal - loan);
    if (lm <= 0 && I.ov_loan != null && I.ov_loan !== '' && loanLeft > 0) loanInst = loan;
    if (loanLeft <= 0) loanInst = 0;
    const loanLeftMonths = loanLeft > 0 && loanInst > 0 ? Math.ceil(loanLeft / loanInst - 1e-9) : 0;
    penCash = ov('penCash', penCash);
    // fixed pay
    const basic = num(v('basic', 0)), annual = num(v('annual', 0)), extraAdd = num(v('extraAddition', 0)), extraHrs = num(v('extraHoursDaily', 0));
    const otMonthly = shiftHrs ? (basic + annual + extraAdd) / shiftHrs * extraHrs * mult : 0;
    const newBasic = basic + annual + otMonthly + extraAdd; let sec01 = newBasic;
    const shifts = num(v('shifts', 0)); const shiftCost = shifts ? sec01 / shifts : 0;
    const hourCost = shiftCost / (shiftHrs + extraHrs);
    const bonusDays = num(v('bonusDays', 0));
    // lateness deduction: per delay bucket, after the free occurrences; days marked as permission (ن) in the tracker don't count
    const LR = R.late, lateOn = LR && ym >= (LR.from || '0000');
    const lateList = [], lateLog = []; let lateDaysCalc = 0;
    if (lateOn) {
      // per-day log: every late day (> lateMin) with what was done; per-day edits in inputs.lateEdits {date: 'skip' | days}
      const perm = new Set(Object.entries(T).filter(([, c]) => c === 'ن').map(([d]) => d)), LE = I.lateEdits || {}, hourD = 1 / ((shiftHrs + extraHrsOf()) || 7);
      const BK = LR.buckets.map(b => ({ b, unit: (b.days || 0) + (b.hours || 0) * hourD, hits: [], used: 0, charged: 0, d: 0 }));
      const lateMin = num((R.att || {}).lateMin, 10);
      // one free allowance for the whole month (freeTotal) shared by every bucket that allows free times; buckets with free: 0 never use it
      // first bucket can start earlier for some jobs (e.g. assistants / secretaries from 10 min)
      const fj = (LR.firstMinByJob || {})[job]; const firstMin = fj != null && fj !== '' ? num(fj) : (LR.buckets[0] || {}).min;
      const FT = LR.freeTotal != null && LR.freeTotal !== '' ? Math.round(num(LR.freeTotal) * allowF) : null; let freeUsed = 0; AL.lateFree = FT;
      for (const r of calcs.filter(r => r.in != null && !r.anomaly && r.rawDelay > lateMin && !['half', 'ot', 'leave', 'course', 'sick', 'exam', 'conf'].includes(r.kind)).sort((a, b) => a.date < b.date ? -1 : 1)) {
        const L = { date: r.date, min: Math.round(r.rawDelay) };
        if (r.kind === 'err') continue;
        if (perm.has(r.date) || r.perm) { lateLog.push({ ...L, act: 'perm', days: 0 }); continue }
        const rx = (month.reqExcuse || {})[e.name + '|' + r.date]; if (rx) { lateLog.push({ ...L, act: 'req', days: 0, why: rx }); continue }
        // an approved entry permission (inside the monthly limit) excuses as many minutes as it covers; anything beyond is still lateness
        const ph = (month.permExcuse || {})[e.name + '|' + r.date]; let dl = r.rawDelay;
        if (ph) { dl = r.rawDelay - ph * 60; L.permH = ph; if (dl <= lateMin) { lateLog.push({ ...L, act: 'perm', days: 0 }); continue } L.after = Math.round(dl) }
        const k = BK.find((k, i) => dl > (i === 0 ? firstMin : k.b.min) && (k.b.max == null || dl < k.b.max));
        if (!k) { lateLog.push({ ...L, act: 'under', days: 0, edit: LE[r.date] }); continue }
        k.hits.push(r.date); const ed = LE[r.date];
        if (ed === 'skip') { lateLog.push({ ...L, act: 'skip', days: 0, bucket: k.b }); continue }
        k.used++; let auto;
        if (FT != null) { if ((k.b.free || 0) > 0 && freeUsed < FT) { freeUsed++; auto = 0 } else auto = k.b.firstDays != null && k.b.firstDays !== '' && k.used === 1 ? num(k.b.firstDays) : k.unit }
        else auto = k.used > (k.b.free || 0) ? (k.b.firstDays != null && k.b.firstDays !== '' && k.used === (k.b.free || 0) + 1 ? num(k.b.firstDays) : k.unit) : 0;
        const custom = ed != null && ed !== '', mins = ed === 'mins';
        const days = mins ? (dl / 60) * hourD : custom ? num(ed) : auto;
        lateLog.push({ ...L, act: custom ? 'custom' : auto ? 'charged' : 'free', mins, days, auto, n: k.used, free: k.b.free || 0, bucket: k.b, hourD });
        if (days) k.charged++; k.d += days;
      }
      for (const k of BK) if (k.hits.length) { lateList.push({ b: k.b, n: k.hits.length, charged: k.charged, days: k.d, dates: k.hits }); lateDaysCalc += k.d }
      // doubling: automatic (rule on + deducted last month), or forced on/off per employee (inputs.lateDouble = 'on' | 'off')
      const dm = str(I.lateDouble || ''); lateList.dblAuto = !!(LR.double && num(((month.prevLate || {})[e.name]) || 0) > 0); lateList.dblMode = dm;
      if (lateDaysCalc > 0 && (dm === 'on' || (dm !== 'off' && lateList.dblAuto))) { lateDaysCalc *= 2; lateList.doubled = true }
    }
    const lateDays = ov('lateDays', lateDaysCalc);
    // temporary shorter schedule: the month's net shortfall against the contract shift hours is deducted at the hourly rate
    const SH = num(v('shiftHours', 0)); let schedShortCalc = 0, schedShortOn = false;
    { let net = 0; for (const r of calcs) { if (r.kind === 'absent' || r.kind === 'ot' || r.prejoin || r.kind === 'half') continue; const sc0 = PE.schedFor(e, r.date); if (!sc0.deductShort) continue; schedShortOn = true; net += num(r.hours) - SH } if (net < 0) schedShortCalc = -net }
    const schedShortH = ov('schedShort', schedShortCalc), schedShortAmt = SH ? schedShortH * shiftCost / SH : 0;
    const bonusCash = num(I.bonusCash, 0);
    // fingerprint errors: the first N are a warning, each one after that costs a quarter day (days with no punch at all but confirmed sessions are listed, not counted)
    const pErr = calcs.filter(r => r.kind === 'err' && !r.noPunch).map(r => r.date).sort(), pNo = calcs.filter(r => r.kind === 'err' && r.noPunch).map(r => r.date).sort();
    const pFree = R.att.punchErrFree != null ? num(R.att.punchErrFree) : 2, pPer = R.att.punchErrDays != null ? num(R.att.punchErrDays) : 0.25;
    const pFac = ym < (R.att.punchErrFrom || '2026-10') ? 0 : month.punchErrFactor != null && month.punchErrFactor !== '' ? num(month.punchErrFactor) : 1; // rule starts Oct 2026
    const punchDaysFull = Math.max(0, pErr.length - pFree) * pPer;
    const punchDays = noPen ? 0 : I.punchErrDays != null && I.punchErrDays !== '' ? num(I.punchErrDays) : punchDaysFull * pFac;
    // permissions over the monthly limit that you chose to charge by the hour (mon.permDec = 'hrs'): hours × (daily rate ÷ shift hours)
    const permDedList = Object.entries(month.permHrs || {}).filter(([k]) => k.split('|')[0] === e.name).map(([k, h]) => ({ date: k.split('|')[1], h: num(h) })).filter(p => p.h > 0).sort((a, b) => a.date < b.date ? -1 : 1);
    const permDedH = permDedList.reduce((s, p) => s + p.h, 0), permDedAmt = permDedH * shiftCost / ((shiftHrs + extraHrsOf()) || 7);
    const sec04 = bonusCash + otDays * shiftCost * mult + bonusDays * shiftCost - ut * shiftCost - penDays * shiftCost - punchDays * shiftCost - lateDays * shiftCost - penCash - loan - schedShortAmt - permDedAmt;
    const preN = calcs.filter(r => r.kind === 'absent' && r.prejoin).length, paidAbs = calcs.some(r => ['leave', 'course', 'sick', 'exam'].includes(r.kind) || (r.kind === 'half' && r.paidHalf));
    const commitOk = str(I.commitOverride).toUpperCase() === 'N' ? false : str(I.commitOverride).toUpperCase() === 'Y' || (!paidAbs && ut - preN <= R.commit.maxAbsent && delays + (ym >= '2026-11' ? pNo.length : 0) <= AL.commitLate); // from Nov 2026 a day with no punch at all counts like a delay
    // files
    const rq = comp.req[e.name] || { ops: 0, apt: 0, asst: 0, moved: 0 };
    const fileReq = I.fileReq != null && I.fileReq !== '' ? num(I.fileReq) : rq.ops + rq.apt + (rq.asst || 0);
    const fileDone = I.fileDone != null && I.fileDone !== '' ? num(I.fileDone) : (comp.done[e.name] || 0);
    // sessions
    const s = ses.S[e.name] || {}; const sv = k => num(I['s_' + k] != null && I['s_' + k] !== '' ? I['s_' + k] : s[k] || 0);
    const P = R.pt, lines = [];
    let sec02 = 0, sec03 = 0, sales = 0, extra = 0;
    const D = { sessions: {}, kpi: {} };

    if (isPT) {
      const ph = sv('Physio');
      const physioB = e.senior ? ph * P.seniorPhysio : ph <= P.physioFree ? 0 : ph <= P.physioT1 ? (ph - P.physioFree) * P.physioR1 : (P.physioT1 - P.physioFree) * P.physioR1 + (ph - P.physioT1) * P.physioR2;
      const items = [['Physio', 'ج.ع.ط', ph, physioB, e.senior ? `${P.seniorPhysio} ج/جلسة (Senior)` : `أول ${P.physioFree}=0 | ${P.physioFree + 1}-${P.physioT1}=×${P.physioR1} | ${P.physioT1 + 1}+=×${P.physioR2}`],
        ['Recovery', 'ريكفري', sv('Recovery'), sv('Recovery') * P.recovery, `${P.recovery} ج/جلسة`], ['Hejama', 'حجامة', sv('Hejama'), sv('Hejama') * P.hejama, `${P.hejama} ج/جلسة`],
        ['Shock1', 'شوك ويف 1', sv('Shock1'), sv('Shock1') * P.shock1, `${P.shock1} ج/جلسة`], ['Shock2', 'شوك ويف 2', sv('Shock2'), sv('Shock2') * P.shock2, `${P.shock2} ج/جلسة`],
        ['Private', 'برايفت', sv('Private'), sv('Private') * (num(e.privRate) > 0 ? num(e.privRate) : P.priv), `${num(e.privRate) > 0 ? num(e.privRate) : P.priv} ج/جلسة${num(e.privRate) > 0 ? ' (سعره الخاص)' : ''}`], ['Reass', 'إعادة تقييم', sv('Reass'), sv('Reass') * P.reass, `${P.reass} ج/جلسة`],
        ['Assess', 'تقييم', sv('Assess'), sv('Assess') * P.assess, `${P.assess} ج/جلسة`], ['Tecar', 'تيكار', sv('Tecar'), sv('Tecar') * P.tecar, `${P.tecar} ج/جلسة`], ['Lymph', 'تصريف ليمفاوي', sv('Lymph'), sv('Lymph') * (P.lymph ?? 50), `${P.lymph ?? 50} ج/جلسة`]];
      for (const [k, l, n, b, rate] of items) { D.sessions[k] = { label: l, n, bonus: b, rate }; sec02 += b }
      const commitB = commitOk ? R.commit.PT : 0;
      const ws = str(v('workshop', '')).toUpperCase(); const workshopB = Object.entries(R.workshop).reduce((t, [k, val]) => t + (ws.includes(k) && !(k === 'ASSISTANT' && false) ? val : 0), 0);
      const fileB = e.senior ? num(I.fileBonusQty) + num(I.fileBonusQlt) : 0;
      D.kpi = { commit: commitB, workshop: workshopB, fileQty: e.senior ? num(I.fileBonusQty) : null, fileQlt: e.senior ? num(I.fileBonusQlt) : null };
      sec03 = commitB + workshopB + fileB;
    } else if (job === 'Assistant') {
      const A = R.asst; const items = [['Cavit', 'Cavitation', A.cavit], ['RF', 'Radiofrequency', A.rf], ['Excilis', 'Excilis', A.excilis], ['Cryo', 'Cryo', A.cryo], ['CryoAir', 'Cryo Air', A.cryoAir], ['Blade', 'Cryoblade', A.blade], ['DO', 'DO', A.do], ['Enaya', 'العناية بالبشرة', A.enaya]];
      for (const [k, l, rate] of items) { const n = sv(k); D.sessions[k] = { label: l, n, bonus: n * rate, rate: `${rate} ج/جلسة` }; sec02 += n * rate }
      const t = sv('Tecar'); D.sessions.Tecar = { label: 'تيكار', n: t, bonus: t * P.tecarAsst, rate: `${P.tecarAsst} ج/جلسة` }; sec02 += t * P.tecarAsst;
      const hyg = num(v('hygPC', 1), 1), eq = num(v('eqPC', 1), 1), room = num(v('roomPC', 1), 1);
      D.kpi = { commit: commitOk ? R.commit.Assistant : 0, hyg: hyg * A.hyg, eq: eq * A.eq, room: room * A.room, hygPC: hyg, eqPC: eq, roomPC: room };
      sec03 = D.kpi.commit + D.kpi.hyg + D.kpi.eq + D.kpi.room; sales = num(v('salesA', 0)) * R.salesPct; D.salesAmt = num(v('salesA', 0));
    } else if (job === 'Secretary') {
      const br = e.branch === 'الهرم' ? 'H' : e.branch === 'الدقي' ? 'D' : null, tg = {};
      if (br) for (const [k, bon] of Object.entries(R.secr[br])) {
        const prev = (month.prevNext || {})[e.name] || {}; const T = (e.targets || {})[k] || {};
        const curr = I['t_' + k] != null && I['t_' + k] !== '' ? num(I['t_' + k]) : (T.curr || prev[k] || 0);
        const a = I['a_' + k] != null && I['a_' + k] !== '' ? num(I['a_' + k]) : ach[br][k];
        const pct = curr ? a / curr : 0, force = !!num(I['tgOk_' + k], 0); const b = pct >= R.secr.hit || force ? bon : 0;   // tgOk_: you chose to count it although it was missed
        // next month's target: raised when this month's was beaten, otherwise kept
        const TG = R.secr.tgt || {}; const grow = num(TG.growth, 0.05), raiseAt = num(TG.raiseAt, 1), lowerBelow = num(TG.lowerBelow, 0), lowerBy = num(TG.lowerBy, 0.1);
        const step = v => v < 50 ? 5 : v < 500 ? 10 : 50; const up = v => Math.ceil(v / step(v)) * step(v), down = v => Math.max(step(v), Math.floor(v / step(v)) * step(v));
        let sugNext = curr, why = 'زي ما هو';
        if (!curr) { sugNext = a ? up(a) : 0; why = 'مفيش تارجت: على المحقق' }
        else if (pct >= raiseAt) { sugNext = Math.max(curr, up(a * (1 + grow))); why = `اتحقق ${Math.round(pct * 100)}%: المحقق + ${Math.round(grow * 100)}%` }
        else if (lowerBelow && pct < lowerBelow) { sugNext = down(curr * (1 - lowerBy)); why = `اتحقق ${Math.round(pct * 100)}% بس: يقل ${Math.round(lowerBy * 100)}%` }
        else why = pct >= R.secr.hit ? `اتحقق ${Math.round(pct * 100)}%: البونص اتاخد ومش محتاج يزيد` : `ما اتحققش (${Math.round(pct * 100)}%): يفضل زي ما هو`;
        const typed = I['n_' + k] != null && I['n_' + k] !== '';
        const next = typed ? num(I['n_' + k]) : (T.next || sugNext);
        tg[k] = { curr, next, ach: a, pct, bonus: b, max: bon, sugNext, sugWhy: why, typed, force: force && pct < R.secr.hit }; sec02 += b;
      }
      const [w1, w2, w3] = R.secr.effW; const resp = num(v('kpiResp', 1), 1), time = num(v('kpiTime', 1), 1), res = num(v('kpiRes', 1), 1), rev = num(v('kpiRev', 0), 0);
      const eff = (resp * w1 + time * w2 + res * w3) * R.secr.effPool, revB = rev * (basic + annual), commitB = commitOk ? R.commit.Secretary : 0;
      const reviews = num(I.reviews), videos = num(I.videos);
      // بونص خطة اليوم: نسبة الالتزام (planPct) بالشرايح — planEx = استثناء (ياخد أول شريحة)
      const PT = (R.secr.plan || [[0.7, 300], [0.8, 500], [0.9, 700]]).slice().sort((x, y) => y[0] - x[0]), planRaw = I.planPct, planPct = planRaw == null || planRaw === '' ? null : num(planRaw), planEx = !!num(I.planEx, 0);
      let planB = 0; if (planPct != null) { const t = PT.find(([m]) => planPct >= m - 1e-9); planB = t ? t[1] : planEx ? PT[PT.length - 1][1] : 0 }
      const planFlat = num(I.planFlat, 0); if (planFlat) planB = planFlat;   // fixed plan bonus (no % measured) — e.g. Nov 2026 launch bonus
      D.targets = tg; D.branchKey = br; D.kpi = { commit: commitB, eff, resp, time, res, rev, revB, reviews, videos, reviewsB: reviews * R.secr.review + videos * R.secr.video, offers: str(I.offers || ''), planPct, planB, planEx, planFlat, planTiers: PT };
      sec03 = commitB + eff + revB + planB; extra = D.kpi.reviewsB; sales = num(v('salesS', 0)) * R.salesPct; D.salesAmt = num(v('salesS', 0));
    } else if (job === 'Housekeeping') {
      const cs = num(I.cleanSched != null && I.cleanSched !== '' ? I.cleanSched : 1, 1);
      D.kpi = { commit: commitOk ? R.commit.Housekeeping : 0, cleanSched: cs, cleanB: cs * R.clean.schedPool };
      sec03 = D.kpi.commit + D.kpi.cleanB; sales = num(I.salesC) * R.salesPct; D.salesAmt = num(I.salesC);
    } else if (job === 'Nutrition doctor') {
      // pay = a percentage of what was actually paid this month (by payment date) for nutrition, injections and slimming
      const NR = R.nutrition || {}, pctN = num(NR.pct != null ? NR.pct : 0.1);
      // paid this month (by payment date): completed and planned (prepaid package) sessions; rejected (cancelled) steps don't count
      const skipSt = (NR.skipStatus || ['Rejected']).map(x => String(x).toLowerCase());
      const pays = (data.nutpay || []).filter(r => nutItem(r.Name, NR) && !skipSt.includes(str(r.Status).toLowerCase()) && (!r['Paid Date'] || ds(toDate(r['Paid Date'])).slice(0, 7) === ym));
      D.nutSt = {}; for (const r of pays) { const st = str(r.Status) || '—'; const T = (D.nutSt[st] = D.nutSt[st] || { n: 0, paid: 0 }); T.n++; T.paid += num(r.Paid) }
      const groups = {}; for (const r of pays) { const g = nutItem(r.Name, NR); const G = (groups[g] = groups[g] || { n: 0, total: 0, paid: 0 }); G.n++; G.total += num(r.Total); G.paid += num(r.Paid) }
      const paidAll = Object.values(groups).reduce((s, g) => s + g.paid, 0);
      const ovP = I.nutrPaid != null && I.nutrPaid !== '' ? num(I.nutrPaid) : null;
      const base = ovP != null ? ovP : paidAll;
      D.kpi = { groups, paid: paidAll, base, pct: pctN, bonus: base * pctN, rows: pays.length, hasFile: (data.nutpay || []).length > 0, profit: base };
      if (D.kpi.hasFile || ovP != null) { sec01 = 0; sec02 = base * pctN } else sec02 = 0;
      sales = num(I.salesN) * R.salesPct; D.salesAmt = num(I.salesN);
    }
    const grand = sec01 + sec02 + sec03 + sec04 + sales + extra;
    const fixzoneDays = isPT ? calcs.filter(r => /FIX ZONE/i.test(r.branch || '')).length : 0;
    const [b1, b2, b3] = delayBuckets(calcs, R.delayBuckets);
    const sum = f => calcs.reduce((s, r) => s + (r[f] || 0), 0);
    const delayMin = calcs.filter(r => !r.anomaly).reduce((s, r) => s + (r.rawDelay || 0), 0);
    const posMin = calcs.filter(r => !r.anomaly && r.in != null).reduce((s, r) => { const w = (r.out < r.in ? r.out + 86400 - r.in : r.out - r.in) / 60 - r.hours * 60; return s + Math.max(0, w) }, 0);
    const netAll = calcs.filter(r => !r.anomaly && r.in != null).reduce((s, r) => s + ((r.out < r.in ? r.out + 86400 - r.in : r.out - r.in) / 60 - r.hours * 60), 0);
    emps.push({
      name: e.name, job, branch: e.branch, senior: !!e.senior, joinDate: e.joinDate || '', nextAppraisal: e.nextAppraisal || '', instapay: !!e.instapay,
      basic, annual, annualNote: str(v('annualNote', '') || ''), extraAdd, extraAddNote: str(I.extraAddNote || ''), extraHrs, otMonthly, newBasic, sec01, shifts, shiftHrs, shiftCost, hourCost,
      ym0: ym, wsMiss, wsRep, wsOff, wsDays, allow: AL, bonusCash, punch: { errs: pErr, noPunch: pNo, free: pFree, per: pPer, fac: pFac, full: punchDaysFull, days: punchDays }, docDaysFull, docFac: dFac, attDays, absent, delays, docDaysEff, notesOff, lateDays, lateList, lateLog, lateOv: I.ov_lateDays != null && I.ov_lateDays !== '', otAuto, otDayCount, otDays, ut, bonusDays, penDays, penDaysNotes, docDays, penCash, schedShortH, schedShortAmt, schedShortOn, permDedList, permDedH, permDedAmt, loan, loanPrev, loanNew, loanTotal, loanLeft, loanInst, loanLeftMonths, mult, sec04, commitOk,
      fileReq, fileDone, fileReqAuto: rq.ops + rq.apt + (rq.asst || 0), fileReqParts: rq, fileDoneAuto: comp.done[e.name] || 0,
      sec02, sec03, sales, extra, grand, D, fixzoneDays,
      trk: { codes: T, abs: trkAbs, half: trkHalf, sysAbs, your: trkAbs.length + 0.5 * trkHalf.length },
      att: calcs, docErrors: myDocs, penalties: pens, loans: myLoansAll, delayBuckets: [b1, b2, b3],
      attSummary: { absent, late: b1 + b2 + b3, delayMin, extraMin: posMin, shortMin: posMin - netAll, netMin: netAll },
      notes: { bonus: str(v('bonusNote', '')), penManual: str(I.penNote || ''), general: str(I.genNote || ''), autoPenOverride: str(I.autoPenOverride || '') },
    });
  }
  // auto penalty / delay notes
  for (const x of emps) {
    const msgs = [];
    if (x.fileReq > 0 && x.fileDone / x.fileReq < R.complete.warnBelow) msgs.push('⚠️ استكمال الملفات: عدد الملفات المنجزة أقل من الحد الأدنى المطلوب — لفت نظر، ويتم تطبيق اللائحة في حالة التكرار.');
    const n = x.job === 'Nutrition doctor' ? 0 : x.docErrors.length;
    const dayAr = d => ({ 1: 'يوم كامل', 0.5: 'نص يوم', 0.25: 'ربع يوم' })[d] || d + ' يوم';
    if (x.docFac !== 1 && x.docDaysFull) msgs.push(`⚠️ أخطاء الكومبليت: عدد الأخطاء = ${n} — ${x.docDaysEff ? `خصم مخفف الشهر ده: ${dayAr(x.docDaysEff)} بدل ${dayAr(x.docDaysFull)}.` : 'لفت نظر الشهر ده من غير خصم.'} من الشهر الجاي الخصم الكامل (${dayAr(x.docDaysFull)}) على أي خطأ ما يتصلّحش في نفس يوم الجلسة.`);
    else if (n >= x.allow.docFull) msgs.push(`⚠️ أخطاء الكومبليت: عدد الأخطاء = ${n} — ${x.docDaysEff ? 'خصم يوم كامل من الراتب.' : 'لفت نظر، ويتم تطبيق اللائحة في حالة التكرار.'}`);
    else if (n >= x.allow.docHalf) msgs.push(`⚠️ أخطاء الكومبليت: عدد الأخطاء = ${n} — ${x.docDaysEff ? 'خصم نصف يوم من الراتب.' : 'لفت نظر، ويتم تطبيق اللائحة في حالة التكرار.'}`);
    else if (n > 0) msgs.push(`⚠️ أخطاء الكومبليت: عدد الأخطاء = ${n} — لفت نظر، ويتم تطبيق اللائحة في حالة التكرار.`);
    { const pu = x.punch, dl = a => a.map(d => +d.slice(8) + '/' + +d.slice(5, 7)).join('، ');
      if (pu && pu.errs.length && x.ym0 >= '2026-10') msgs.push(`⚠️ أخطاء البصمة: ${pu.errs.length} (${dl(pu.errs)}) — ${pu.days ? `خصم ${pu.days === 0.25 ? 'ربع يوم' : pu.days === 0.5 ? 'نص يوم' : pu.days + ' يوم'}.` : pu.fac !== 1 && pu.full ? 'لفت نظر الشهر ده من غير خصم.' : 'لفت نظر.'}${pu.fac !== 1 || !pu.days ? ` من الشهر الجاي: أول ${pu.free === 2 ? 'خطأين' : pu.free + ' أخطاء'} لفت نظر، وبعد كده كل خطأ بصمة خصم ربع يوم.` : ''}`);
      if (pu && pu.noPunch.length && x.ym0 >= '2026-10') msgs.push(`⚠️ أيام من غير بصمة خالص (${dl(pu.noPunch)}): اتحسبت حضور من الجلسات، لازم البصمة كل يوم.`) }
    if (x.wsMiss) msgs.push(x.wsRep && !x.wsOff ? '⚠️ لم يتم حضور الورشة للمرة الثانية على التوالي — خصم نصف يوم من الراتب.' : '⚠️ لم يتم حضور الورشة — لفت نظر، ويتم خصم نصف يوم من الراتب في حالة التكرار.');
    const pv = x.penalties.filter(p => !p.off).map(p => `${p.violation} ← ${x.notesOff ? 'لفت نظر' : p.penalty}`); if (pv.length) msgs.push('⚖️ ' + pv.join(' | '));
    x.notes.autoPen = msgs.join(' / ');
    // thanks: no complete errors / all files done / commitment kept
    { const th = [], clinical = x.fileReqAuto > 0 || x.fileReq > 0;
      if (clinical && (docs.list.length || docs.similar.length) && x.docErrors.length === 0) th.push('مفيش ولا خطأ كومبليت');
      if (x.fileReq > 0 && x.fileDone >= x.fileReq) th.push('استكمال الملفات كامل');
      if (x.D.kpi && x.D.kpi.commit > 0) th.push('حققت شرط الالتزام');
      x.notes.thanks = th.length ? 'شكراً على مجهودك: ' + th.join(' · ') : '' }
    // short deduction reasons: dates of absence / half days / lateness
    { const dm = d => +d.slice(8) + '/' + +d.slice(5, 7), parts = [];
      const abs = x.att.filter(r => r.kind === 'absent' && !r.prejoin).map(r => dm(r.date)), half = x.att.filter(r => r.kind === 'half' && !r.paidHalf).map(r => dm(r.date));
      const pre = x.att.filter(r => r.kind === 'absent' && r.prejoin).length;
      if (x.ut && abs.length) parts.push('غياب: ' + abs.join('، '));
      if (x.ut && half.length) parts.push('نص يوم: ' + half.join('، '));
      if (x.ut && pre) parts.push(`${pre} يوم قبل التعيين/بعد ترك العمل`);

      if (x.schedShortAmt) parts.push(`ساعات ناقصة عن العقد: ${Math.round(x.schedShortH * 10) / 10} س`);
      if (x.permDedAmt) parts.push(`خصم أذونات بالساعة: ${x.permDedList.map(p => `${+p.date.slice(8)}/${+p.date.slice(5, 7)} (${Math.round(p.h * 10) / 10} س)`).join('، ')}`);
      x.notes.ded = parts.join(' · ');
      // paid days off (leave / course / sick / exam / paid half day) and lateness excused by a request
      const WHY = { course: 'لحضور كورس تعليمي', exam: 'لحضور امتحان', sick: 'لظروف مرضية بشهادة' };
      const PD = { leave: 'يوم إجازة مدفوعة الأجر', course: 'يوم غياب مدفوع الأجر ' + WHY.course, sick: 'يوم غياب مدفوع الأجر ' + WHY.sick, exam: 'يوم غياب مدفوع الأجر ' + WHY.exam };
      const paid = x.att.filter(r => r.excuse || (PD[r.kind] && !r.swap) || (r.kind === 'half' && r.paidHalf)).map(r => r.excuse ? `${dm(r.date)}: اتلغى الغياب (${String(r.excuse).slice(0, 80)})` : `${dm(r.date)}: ${r.kind === 'half' ? 'نصف يوم غياب مدفوع الأجر' : PD[r.kind]}${r.dayNote ? ' (' + String(r.dayNote).replace(/^(كورس|مرضي|امتحانات?|إجازة|اجازة)[^:]{0,20}:\s*/, '') + ')' : ''}`);
      const RC = { 'كورس': 'course', 'امتحانات': 'exam', 'مرضي': 'sick' };
      const exc = (x.lateLog || []).filter(l => l.act === 'req').map(l => `${dm(l.date)}: نصف يوم غياب مدفوع الأجر ${WHY[RC[l.why.replace(' (طلب إجازة)', '')]] || ''}`.trim());
      x.notes.paidDays = [...paid, ...exc].join(' · ');
      x.notes.swaps = x.att.filter(r => r.swap && r.dayNote).map(r => `${dm(r.date)}: ${r.dayNote}`).join(' · ');
      const PI = Object.values(month.permInfo || {}).filter(p => p.emp === x.name).sort((a, b) => a.date < b.date ? -1 : 1);
      const exc2 = PI.filter(p => p.ok && !p.within);
      if (exc2.length) x.notes.autoPen = [x.notes.autoPen, `⚠️ ${exc2.map(p => `إذن ${dm(p.date)} (${fmH(p.h)})`).join('، ')} اتحسب استثناءً رغم تجاوز حد الأذونات الشهري (${fmH(exc2[0].lim)}). في الحالات دي بيتم الخصم، والإذن لازم يكون بإخطار مسبق قبل فترة كافية.`].filter(Boolean).join(' / ');
      x.notes.perms = PI.map(p => `${dm(p.date)}: إذن ${p.pt === 'in' ? 'دخول متأخر' : 'انصراف بدري'} ${fmH(p.h)}${p.ok ? '' : ' (مش محسوب: عدّى الحد الشهري)'}`).join(' · ') }
    const [a, b, c] = x.delayBuckets;
    x.notes.delay = a || b || c ? `ملاحظات التأخير:\nتأخير أكتر من 10 دقايق وأقل من نص ساعة: ${a} يوم\nتأخير أكتر من نص ساعة وأقل من ساعة: ${b} يوم\nتأخير أكتر من ساعة وأقل من ساعتين: ${c} يوم` : '';
  }
  const total = emps.reduce((s, x) => s + x.grand, 0);
  const byJob = {}; for (const j of JOBS) byJob[j] = emps.filter(x => x.job === j).reduce((s, x) => s + x.grand, 0);
  return { wsHeld,  ym, emps, total, byJob, att, unknown, ses, comp, docs, notes, loans, ach, unknownTypes: ses.unknownType, warnings };
}


// late-day action text
const fmH = h => { const m = Math.round(h * 60); if (m % 60 === 0) return m === 60 ? 'ساعة' : m === 120 ? 'ساعتين' : m / 60 + ' ساعات'; if (m < 60) return m + ' د'; return Math.floor(m / 60) + ':' + String(m % 60).padStart(2, '0') + ' س' };
function lateAct(L) {
  const dd = d => { if (!d) return 'بدون خصم'; const h = L.hourD ? d / L.hourD : 0; if (L.hourD && d < 0.25 - 1e-6 && Math.abs(h - Math.round(h)) < 0.01) return `خصم ${Math.round(h) === 1 ? 'ساعة' : Math.round(h) === 2 ? 'ساعتين' : Math.round(h) + ' ساعات'}`; return 'خصم ' + ({ 0.25: 'ربع يوم', 0.5: 'نص يوم', 0.75: 'تلت أرباع يوم', 1: 'يوم' }[Math.round(d * 100) / 100] || (Math.round(d * 100) / 100) + ' يوم') };
  if (L.act === 'perm') return L.permH ? `إذن ${fmH(L.permH)}، بدون خصم` : 'إذن، بدون خصم';
  if (L.permH && L.after && L.act !== 'skip') return `إذن ${fmH(L.permH)} + تأخير ${L.after} د: ` + lateAct({ ...L, permH: null, after: null, min: L.after });
  if (L.act === 'req') return 'نصف يوم مدفوع الأجر (' + ({ 'كورس (طلب إجازة)': 'كورس تعليمي', 'امتحانات (طلب إجازة)': 'امتحان', 'مرضي (طلب إجازة)': 'مرضي بشهادة' }[L.why] || L.why) + ')';
  if (L.act === 'under') return 'لفت نظر';
  if (L.act === 'skip') return 'متسامح فيه';
  if (L.act === 'free') return 'لفت نظر';
  if (L.act === 'custom' && L.mins) { const m = Math.round(L.min); return `خصم وقت التأخير (${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')} س)` }
  if (L.act === 'custom') return dd(L.days) + ' (متعدّل)';
  return dd(L.days);
}

// ---------- analytics ----------
// One employee's pay split into named parts that add up to the grand total.
function breakdown(x) {
  const sc = x.shiftCost || 0, k = x.D.kpi || {};
  const commit = num(k.commit);
  const p = {
    base: x.job === 'Nutrition doctor' && !x.sec01 ? 0 : x.basic + x.annual + x.extraAdd, dailyOT: x.otMonthly, ot: x.otDays * sc * x.mult, bonusDays: x.bonusDays * sc, bonus: x.bonusCash || 0,
    absence: -x.ut * sc - (x.schedShortAmt || 0), late: -(x.lateDays || 0) * sc - (x.permDedAmt || 0), penalties: -(x.penDays * sc + x.penCash + ((x.punch && x.punch.days) || 0) * sc), loans: -x.loan,
    sessions: x.sec02, commit, kpi: x.sec03 - commit, sales: x.sales, extra: x.extra,
  };
  return p;
}
const PART_AR = { bonus: 'مكافأة', base: 'الأساسي والزيادات', dailyOT: 'ساعات إضافية يومية', ot: 'أوفر تايم', bonusDays: 'أيام بونص', absence: 'غياب', late: 'خصم التأخير', penalties: 'جزاءات', loans: 'سلف', sessions: 'جلسات وتارجت', commit: 'بونص الالتزام', kpi: 'KPIs وورشة وبونص ملفات', sales: 'مبيعات', extra: 'تقييمات وفيديوهات' };
// bonuses that are either earned or not this month
function bonusFlags(x) {
  const f = {}, k = x.D.kpi || {};
  if (k.commit != null) f.commit = { label: 'بونص الالتزام', on: k.commit > 0, amount: k.commit, why: k.commit > 0 ? '' : `غياب ${x.ut} يوم، تأخير أكتر من 10 دقايق ${x.delays} مرة` };
  if (k.workshop) f.workshop = { label: 'بونص الورشة', on: true, amount: k.workshop };
  if (x.bonusDays) f.bonusDays = { label: 'أيام بونص', on: true, amount: x.bonusDays * x.shiftCost };
  if (x.otDays > 0.001) f.ot = { label: 'أوفر تايم', on: true, amount: x.otDays * x.shiftCost * x.mult };
  for (const [kk, t] of Object.entries(x.D.targets || {})) f['t_' + kk] = { label: 'تارجت ' + (TGT_AR[kk] || kk), on: t.bonus > 0, amount: t.bonus, why: t.bonus > 0 ? '' : `المحقق ${t.ach} من ${t.curr} (${Math.round(t.pct * 100)}%)` };
  if (x.sales > 0) f.sales = { label: 'بونص المبيعات', on: true, amount: x.sales };
  if (x.extra > 0) f.extra = { label: 'بونص التقييمات والفيديوهات', on: true, amount: x.extra };
  if (k.fileQty || k.fileQlt) f.files = { label: 'بونص الملفات (Senior)', on: true, amount: num(k.fileQty) + num(k.fileQlt) };
  return f;
}
const TGT_AR = { H1: 'كشف التغذية', H2: 'متابعة التغذية', H3: 'جلسات التخسيس', H4: 'كشف ع.ط', H5: 'جلسات ع.ط', D1: 'كشف ع.ط', D2: 'جلسات ع.ط', D3: 'حجامة وريكفري', D4: 'تيكار' };
// compact record kept per closed month, used for comparisons later
function snapshot(P, perf) {
  const emps = {};
  for (const x of P.emps) emps[x.name] = { job: x.job, grand: r2(x.grand), parts: Object.fromEntries(Object.entries(breakdown(x)).map(([k, v]) => [k, r2(v)])), flags: Object.fromEntries(Object.entries(bonusFlags(x)).map(([k, v]) => [k, { label: v.label, on: v.on, amount: r2(v.amount) }])), attDays: x.attDays, wsMiss: !!x.wsMiss, ut: x.ut, delays: x.delays, lateDays: r2(x.lateDays || 0), bonusD: x.bonusDays || 0, bonusNote: (x.notes && x.notes.bonus) || '', sessions: Object.fromEntries(Object.entries(x.D.sessions || {}).map(([k, v]) => [k, v.n])), sessB: Object.fromEntries(Object.entries(x.D.sessions || {}).map(([k, v]) => [k, r2(v.bonus || 0)])), fileReq: x.fileReq, fileDone: x.fileDone, docErr: x.docErrors.length, loanPrev: x.loanPrev, loanNew: x.loanNew, loanDed: x.loan, loanLeft: x.loanLeft, loanInst: x.loanInst, score: perf && perf[x.name] ? perf[x.name].score : null };
  return { ym: P.ym, wsNone: P.wsHeld === false ? true : undefined, total: r2(P.total), byJob: Object.fromEntries(Object.entries(P.byJob).map(([k, v]) => [k, r2(v)])), emps };
}
// comparisons always use pay before loan deductions, so a loan never looks like a pay cut
function preLoan(sn) {
  if (!sn || sn.preLoan) return sn;
  const emps = {}, byJob = {}; let total = 0;
  for (const [n, e] of Object.entries(sn.emps || {})) { const l = (e.parts && e.parts.loans) || 0; const g = (e.grand || 0) - l; const parts = { ...(e.parts || {}) }; delete parts.loans; emps[n] = { ...e, grand: g, net: e.grand, parts }; total += g; byJob[e.job] = (byJob[e.job] || 0) + g }
  return { ...sn, emps, total, byJob, preLoan: true };
}
// compare a month snapshot with the previous one and with the average of the last three
function compare(cur, history) {
  cur = preLoan(cur); history = history.map(preLoan);
  const prev = history.filter(h => h.ym < cur.ym).sort((a, b) => a.ym < b.ym ? 1 : -1);
  const P = prev[0] || null, L3 = prev.slice(0, 3);
  const avg = (f) => L3.length ? L3.reduce((s, h) => s + f(h), 0) / L3.length : null;
  const rows = [];
  for (const [n, c] of Object.entries(cur.emps)) {
    const p = P && P.emps[n];
    const a3 = L3.filter(h => h.emps[n]); const avg3 = a3.length ? a3.reduce((s, h) => s + h.emps[n].grand, 0) / a3.length : null;
    const reasons = [];
    if (p) for (const k of Object.keys(PART_AR)) { const d = (c.parts[k] || 0) - ((p.parts || {})[k] || 0); if (Math.abs(d) >= 1) reasons.push({ key: k, label: PART_AR[k], diff: d }) }
    reasons.sort((a, b) => Math.abs(b.diff) - Math.abs(a.diff));
    const lost = [], gained = [];
    if (p && p.flags) { for (const [k, f] of Object.entries(p.flags)) { const g = c.flags[k]; if (f.on && !(g && g.on)) lost.push({ label: f.label, amount: f.amount, why: (g && g.why) || '' }) } for (const [k, f] of Object.entries(c.flags)) { const g = p.flags[k]; if (f.on && !(g && g.on)) gained.push({ label: f.label, amount: f.amount }) } }
    rows.push({ name: n, job: c.job, grand: c.grand, prev: p ? p.grand : null, avg3, diff: p ? c.grand - p.grand : null, diffAvg: avg3 != null ? c.grand - avg3 : null, reasons, lost, gained, isNew: !!P && !p });
  }
  const left = P ? Object.keys(P.emps).filter(n => !cur.emps[n]).map(n => ({ name: n, grand: P.emps[n].grand, job: P.emps[n].job })) : [];
  const totals = { cur: cur.total, prev: P ? P.total : null, avg3: avg(h => h.total) };
  const jobs = {}; for (const j of Object.keys(cur.byJob)) jobs[j] = { cur: cur.byJob[j], prev: P ? P.byJob[j] || 0 : null, avg3: avg(h => h.byJob[j] || 0) };
  const partsTot = {}; for (const k of Object.keys(PART_AR)) { const t = h => Object.values(h.emps).reduce((s, e) => s + ((e.parts || {})[k] || 0), 0); partsTot[k] = { cur: t(cur), prev: P ? t(P) : null, avg3: avg(t) } }
  return { prevYm: P ? P.ym : null, avgYms: L3.map(h => h.ym), rows, left, totals, jobs, partsTot };
}

// ---------- patient retention (physio sessions) ----------
// hist: [{d:'YYYY-MM-DD', doc, pid}] completed physio sessions; patients: [{c:'YYYY-MM-DD...', id:'#123'}]
function retention(cfg, hist, patients, ym, resolve) {
  const R = cfg.rules.ret || {}; const end = PE.monthDays(ym).slice(-1)[0];
  const months = []; for (let i = (R.cohortMonths || 3) - 1; i >= 0; i--) { let [y, m] = ym.split('-').map(Number); m -= i; while (m < 1) { m += 12; y-- } months.push(y + '-' + String(m).padStart(2, '0')) }
  const V = {};
  for (const r of hist) { const d = str(r.d).slice(0, 10); if (!d || d > end) continue; const n = resolve(r.doc); (V[r.pid] = V[r.pid] || []).push([d, n || null]) }
  const actCut = (() => { const t = new Date(end); t.setDate(t.getDate() - (R.activeDays || 14)); return ds(t) })();
  const per = {}, pats = [];
  for (const p of patients) {
    const reg = str(p.c).slice(0, 10); if (!months.includes(reg.slice(0, 7))) continue;
    const seq = (V[p.id] || []).filter(x => x[0] >= reg).sort((a, b) => a[0] < b[0] ? -1 : 1); const sess = seq.length; if (!sess) continue;
    const last = seq[sess - 1][0]; const pend = sess < (R.target || 12) && last > actCut;
    const c = {}; seq.forEach(x => { if (x[1]) c[x[1]] = (c[x[1]] || 0) + 1 }); const lastN = seq.slice(-(R.lastN || 3)).map(x => x[1]);
    const owners = Object.keys(c).filter(t => c[t] / sess >= (R.ownShare || 0.4) && lastN.includes(t));
    pats.push({ id: p.id, reg, sess, last, pend, owners });
    for (const t of owners) { const o = per[t] = per[t] || { n: 0, pend: 0, counted: 0, hit: 0, early: 0, sum: 0 }; o.n++; if (pend) { o.pend++; continue } o.counted++; o.sum += sess; if (sess >= (R.target || 12)) o.hit++; if (sess <= 5) o.early++ }
  }
  for (const o of Object.values(per)) { o.r12 = o.counted ? o.hit / o.counted : null; o.early_r = o.counted ? o.early / o.counted : null; o.avg = o.counted ? o.sum / o.counted : null }
  const all = Object.values(per); const tot = all.reduce((a, o) => ({ c: a.c + o.counted, h: a.h + o.hit }), { c: 0, h: 0 });
  return { months, per, pats, avg: tot.c ? tot.h / tot.c : null, hasData: hist.length > 0 && patients.length > 0 };
}
// ---------- top performers: a 0-100 score inside each job ----------
function performance(P, ret, rules, pat) {
  const W = rules.perf || {}; const out = {};
  // patients' outcome per doctor (dashboard «doc_perf», last 6 months): Medicolize doctor names → payroll names
  const PT = {}; if (pat && pat.docs && pat.resolve) for (const [dn, v] of Object.entries(pat.docs)) { let n; try { n = pat.resolve(dn) } catch (e) { n = null } if (!n) continue;
    const o = PT[n] = PT[n] || { cp: [0, 0], rn: [0, 0], dr: [0, 0], mt: [0, 0], ex: [0, 0], ev: [0, 0] }; const g = (k, i) => num(((v[k] || [])[i]) || 0);
    o.cp[0] += g('cp', 0); o.cp[1] += g('cp', 1); o.rn[0] += g('renew', 1); o.rn[1] += g('renew', 0); o.dr[0] += g('drop', 0) - g('drop', 1); o.dr[1] += g('drop', 0); o.mt[0] += g('mt', 0); o.mt[1] += g('mt', 0) + g('mt', 1); o.ex[0] += g('ex', 2) + 0.5 * g('ex', 3); o.ex[1] += g('ex', 0); o.ev[0] += g('ev', 1); o.ev[1] += g('ev', 0) }
  const ptAvg = k => { let a = 0, b = 0; for (const o of Object.values(PT)) { a += o[k][0]; b += o[k][1] } return b ? a / b : null };
  const AV = { cp: ptAvg('cp'), rn: ptAvg('rn'), dr: ptAvg('dr'), mt: ptAvg('mt'), ex: ptAvg('ex'), ev: ptAvg('ev') }, hasPat = Object.keys(PT).length > 0;
  const MINN = { cp: 5, rn: 5, dr: 5, mt: 20, ex: 5, ev: 5 };   // fewer cases than this → the item isn't scored this time (its weight goes to the rest)
  const shr = (o, k) => { const [s, n] = o ? o[k] : [0, 0]; return n >= (MINN[k] || 5) ? s / n : null };
  const preOf = x => x.att.filter(r => r.kind === 'absent' && r.prejoin).length;
  const sessT = x => Object.entries(x.D.sessions || {}).filter(([k]) => k !== 'Assess' && k !== 'Reass').reduce((s, [, v]) => s + num(v.n), 0);
  const PT3 = {}; if (pat && pat.docs3 && pat.resolve) for (const [dn, v] of Object.entries(pat.docs3)) { let n; try { n = pat.resolve(dn) } catch (e) { n = null } if (!n) continue; const o = PT3[n] = PT3[n] || { ex: 0, ev: 0 }; o.ex += num(((v.ex || [])[0]) || 0); o.ev += num(((v.ev || [])[0]) || 0) }
  const effSen = y => !!y.senior && (pat && pat.docs3 ? !!PT3[y.name] && PT3[y.name].ex + PT3[y.name].ev >= 15 : !!PT[y.name] && PT[y.name].ex[1] + PT[y.name].ev[1] >= 15);   // a senior whose work is really check-ups + final-session evaluations (15+ in the last 3 months); otherwise scored as a junior   // a senior whose work is really check-ups + final-session evaluations (30+ in 6 months); otherwise scored as a junior   // a senior with few check-ups / evaluations is treated as a junior
  const ptDay = L => Math.max(0.0001, ...L.filter(y => y.job === 'Physical therapist' && !effSen(y)).map(y => sessT(y) / Math.max(1, y.attDays)));
  const sessCount = x => Object.values(x.D.sessions || {}).reduce((s, v) => s + num(v.n), 0);
  const commitScore = x => { const pts = Math.max(0, x.ut - preOf(x)) * 3 + x.delays * 1 + x.att.filter(r => r.kind === 'err').length * 0.5 + x.penalties.filter(p => !p.off).length * 3 + (x.lateDays || 0) * 2; return Math.max(0, 1 - pts / 20) };
  for (const job of JOBS) {
    const L = P.emps.filter(x => x.job === job && x.attDays > 0); if (!L.length) continue;
    const perDay = L.map(x => sessCount(x) / Math.max(1, x.attDays)); const mx = Math.max(0.0001, ...perDay);
    L.forEach((x, i) => {
      const parts = []; const push = (key, label, w, val, note) => { if (w && val != null) parts.push({ key, label, w, val: Math.max(0, Math.min(1, val)), note }) };
      const cm = commitScore(x);
      if (job === 'Physical therapist') {
        const fr = x.fileReq ? Math.min(1, x.fileDone / x.fileReq) : null; const de = 1 - Math.min(1, x.docErrors.length / 10);
        const rt = ret && ret.per[x.name] && ret.per[x.name].counted >= ((rules.ret || {}).minPatients || 5) ? ret.per[x.name] : null;
        // doctors (agreed Dec 2026). Juniors: patients 50% · work 30% · commitment 20%. Seniors (like the analytics doctors table): their own patients and work 60% + check-up → package 20% + evaluation → renewal 20%
        const po = PT[x.name] || null, f = a => a && a[1] ? `${Math.round(a[0])} من ${Math.round(a[1])}` + (a[1] < 5 ? ' — عدد قليل' : '') : 'مفيش حالات لسه', sen = effSen(x), k = sen ? 0.75 : 1;   // seniors: patients 50 + files 10 + commitment 20 = 80 → 60% of the score
        if (hasPat) {
          push('cp', 'استكمال الباقات', (W.pdCp ?? 20) * k, shr(po, 'cp'), `${f(po && po.cp)} باقة كمّلت`);
          push('rn', 'التجديد', (W.pdRn ?? 15) * k, shr(po, 'rn'), `${f(po && po.rn)} جددوا`);
          push('dr', 'ما وقفوش بدري', (W.pdDr ?? 5) * k, shr(po, 'dr'), `${f(po && po.dr)} كمّلوا بعد جلسة 3`);
          push('mt', 'التزام مرضاه', (W.pdMt ?? 5) * k, shr(po, 'mt'), `${f(po && po.mt)} جلسة حضروها`);
        }
        if (ret && ret.hasData) push('ret', 'الجداد وصلوا 12', (W.pdRet ?? 5) * k, rt ? rt.r12 / Math.max(0.0001, (rules.ret || {}).goodRate || 0.6) : (ret.avg != null ? ret.avg / Math.max(0.0001, (rules.ret || {}).goodRate || 0.6) : null), rt ? `${pct(rt.r12)} (${rt.hit} من ${rt.counted})` : 'عدد قليل: متوسط الفريق');
        if (!sen) push('sess', 'جلسات العلاج', W.pdSess ?? 20, sessT(x) / Math.max(1, x.attDays) / ptDay(L), `${sessT(x)} جلسة علاج في ${x.attDays} يوم (من غير الكشوفات والتقييمات)`);
        push('files', 'الملفات والكومبليت', (W.pdFiles ?? 10) * k, fr == null ? de : 0.6 * fr + 0.4 * de, `${x.fileReq ? pct(x.fileDone / x.fileReq) + ' ملفات' : 'مفيش ملفات مطلوبة'}، ${x.docErrors.length} خطأ كومبليت`);
        push('commit', 'الالتزام', (W.pdCommit ?? 20) * k, cm, `غياب ${Math.max(0, x.ut - preOf(x))}، تأخير ${x.delays}`);
        if (sen && hasPat) {
          push('ex', 'الكشف ← باقة', W.pdEx ?? 20, shr(po, 'ex'), po && po.ex[1] ? `${po.ex[1]} كشف، ${Math.round(po.ex[0])} بدأوا باقة` : 'مفيش كشوفات');
          push('ev', 'تقييم الجلسة الأخيرة ← تجديد', W.pdEv ?? 20, shr(po, 'ev'), po && po.ev[1] ? `${po.ev[1]} تقييم جلسة أخيرة، ${po.ev[0]} جددوا` : 'مفيش تقييمات');
        }
      } else if (job === 'Assistant') {
        const k = x.D.kpi || {}; push('sess', 'الجلسات', W.asSess ?? 40, perDay[i] / mx, `${sessCount(x)} جلسة`);
        push('kpi', 'النظافة والأجهزة والغرف', W.asKpi ?? 30, ((k.hygPC ?? 1) + (k.eqPC ?? 1) + (k.roomPC ?? 1)) / 3, `${pct(k.hygPC)} / ${pct(k.eqPC)} / ${pct(k.roomPC)}`);
        push('commit', 'الالتزام', W.asCommit ?? 30, cm, `غياب ${x.ut}، تأخير ${x.delays}`);
      } else if (job === 'Secretary') {
        const T = Object.values(x.D.targets || {}).filter(t => t.curr); const tp = T.length ? T.reduce((s, t) => s + Math.min(1.2, t.pct), 0) / T.length : null; const k = x.D.kpi || {};
        push('tgt', 'التارجت', W.seTgt ?? 45, tp, tp == null ? 'مفيش تارجت' : `متوسط التحقيق ${pct(tp)}`);
        push('kpi', 'الكفاءة والتقييمات', W.seKpi ?? 25, ((k.resp ?? 1) * 0.4 + (k.time ?? 1) * 0.4 + (k.res ?? 1) * 0.2) * 0.8 + Math.min(1, (num(k.reviews) + num(k.videos)) / 10) * 0.2, `${num(k.reviews)} تقييم، ${num(k.videos)} فيديو`);
        push('commit', 'الالتزام', W.seCommit ?? 30, cm, `غياب ${x.ut}، تأخير ${x.delays}`);
      } else {
        push('commit', 'الالتزام', 60, cm, `غياب ${x.ut}، تأخير ${x.delays}`);
        if (job === 'Housekeeping') push('kpi', 'جدول التنظيف', 40, x.D.kpi?.cleanSched ?? 1, pct(x.D.kpi?.cleanSched ?? 1));
      }
      const tw = parts.reduce((s, p) => s + p.w, 0) || 1;
      const isNew = job === 'Physical therapist' && hasPat && !parts.some(p => ['cp', 'rn', 'dr', 'ex', 'ev'].includes(p.key));   // a senior judged on his check-ups / evaluations is ranked
      out[x.name] = { job, sen: job === 'Physical therapist' && effSen(x), isNew, score: Math.round(parts.reduce((s, p) => s + p.w * p.val, 0) / tw * 100), parts: parts.map(p => ({ ...p, share: p.w / tw })) };
    });
  }
  return out;
}
const pct = x => x == null || !isFinite(x) ? '—' : Math.round(x * 100) + '%';

// who missed the workshop in month pym: from its snapshot when closed, else from its inputs (PTs only, counted from Nov 2026)
const WS_OK = /YES|INSTRUCTOR|ASSISTANT|TRAINING/;
function prevWsMiss(pym, snap, inputs, employees) {
  const o = {}; if (!pym || pym < '2026-11') return o;
  const ok = w => WS_OK.test(String(w || '').toUpperCase());
  const se = (snap && snap.emps) || {};
  for (const e of employees || []) { if (e.job !== 'Physical therapist') continue; const s0 = se[e.name];
    if (s0 && s0.wsMiss != null) { if (s0.wsMiss) o[e.name] = true; continue }
    if (s0 && !(s0.attDays > 0)) continue; if (!snap && !(inputs || {})[e.name]) continue;
    if (!ok(((inputs || {})[e.name] || {}).workshop)) o[e.name] = true }
  return o;
}
// the last month BEFORE ym that had a workshop (months with no workshop are skipped — Amgad 2/1): get(m) → {snap, inputs, wsHeld} or null
function wsHeldIn(g, employees) {
  if (!g) return null; if (g.wsHeld != null) return !!g.wsHeld; const s = g.snap;
  if (s && s.wsNone) return false;
  if (s && s.emps) return (employees || []).some(e => e.job === 'Physical therapist' && s.emps[e.name] && s.emps[e.name].wsMiss === false && s.emps[e.name].attDays > 0);
  return (employees || []).some(e => e.job === 'Physical therapist' && WS_OK.test(String(((g.inputs || {})[e.name] || {}).workshop || '').toUpperCase()));
}
function prevWsFind(ym, get, employees) {
  const am = m => { const [y, n] = m.split('-').map(Number); const d = new Date(y, n - 2, 1); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') };
  for (let m = am(ym), i = 0; m >= '2026-11' && i < 24; m = am(m), i++) { const g = get(m); const h = wsHeldIn(g, employees); if (h == null) return {}; if (h) return prevWsMiss(m, g.snap, g.inputs, employees) }
  return {};
}
const api = { prevWsMiss, prevWsFind, wsHeldIn, readBonusNotes, nutItem, lateAct, preLoan, retention, performance, breakdown, bonusFlags, snapshot, compare, PART_AR, TGT_AR, computePayroll, parsePenalty, readNotes, readLoans, mergeDocErrors, sessionsBy, completion, secrAchieved, JOBS, JOB_AR };
if (typeof module !== 'undefined') module.exports = api;
root.PP = api;
})(typeof window !== 'undefined' ? window : globalThis);

// ---------- leave & permission requests (Google Form responses workbook) ----------
const PR = (() => {
  const { toDate, ds, str } = PE;
  const pad2 = n => String(n).padStart(2, '0');
  const MON = { Jan: 1, Feb: 2, Mar: 3, Apr: 4, May: 5, Jun: 6, Jul: 7, Aug: 8, Sep: 9, Oct: 10, Nov: 11, Dec: 12 };
  const tsKey = d => d ? `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}` : '';
  const normName = s => str(s).replace(/\s+/g, ' ').trim();
  const isReq = names => names.some(n => /أجاز|اجاز/.test(n)) && names.some(n => /اذن|إذن/.test(n));
  function hdr(aoa, need) {
    for (let i = 0; i < Math.min(5, aoa.length); i++) { const h = (aoa[i] || []).map(v => str(v)); if (need.every(n => h.some(x => x.includes(n)))) return { i, h } }
    return null;
  }
  const at = (h, ...ns) => { for (const n of ns) { const i = h.findIndex(x => x.includes(n)); if (i >= 0) return i } return -1 };
  function hours(v) {
    if (v == null || v === '') return null;
    if (v instanceof Date) return v.getHours() + v.getMinutes() / 60;
    if (typeof v === 'number') return v < 1 ? v * 24 : v;
    const m = str(v).match(/(\d+):(\d+)/); if (m) return +m[1] + +m[2] / 60;
    const n = parseFloat(str(v).replace(/[٠-٩]/g, c => '٠١٢٣٤٥٦٧٨٩'.indexOf(c))); return isNaN(n) ? null : n;
  }
  const clock = v => { if (v instanceof Date) return `${pad2(v.getHours())}:${pad2(v.getMinutes())}`; const m = str(v).match(/(\d+):(\d+)/); return m ? `${pad2(+m[1])}:${m[2]}` : '' };
  function decisionFromText(t) {
    t = str(t); if (!t) return '';
    if (/غير موافق|رفض|مرفوض|لا يمكن|مش موافق/.test(t)) return 'rejected';
    if (/موافق|لا مانع|تمام|ok/i.test(t)) return 'approved';
    return '';
  }
  function actions(aoa) { // RequestActions: reqId = req__name__إجازة|إذن__<Date.toString()>__email
    const map = {}; if (!aoa) return map;
    for (const r of aoa.slice(1)) {
      const id = str(r && r[0]); if (!id.startsWith('req__')) continue;
      const p = id.split('__'); const type = /إذن|اذن/.test(p[2]) ? 'P' : /إجازة|اجازة/.test(p[2]) ? 'L' : null; if (!type) continue;
      const m = str(p[3]).match(/(\w{3}) (\d+) (\d{4}) (\d\d):(\d\d)/); if (!m || !MON[m[1]]) continue;
      const k = `${type}|${str(p[4]).toLowerCase()}|${m[3]}-${pad2(MON[m[1]])}-${pad2(+m[2])} ${m[4]}:${m[5]}`;
      map[k] = { dec: str(r[1]), dn: str(r[2]) };
    }
    return map;
  }
  // rows touching month ym, as flat objects ready for storage
  function read(sheets, ym) {
    const names = Object.keys(sheets); const A = actions(sheets.RequestActions);
    const first = ym + '-01', last = PE.monthDays(ym).slice(-1)[0];
    const out = [];
    const lvName = names.find(n => /أجاز|اجاز/.test(n) && /طلب/.test(n)), pmName = names.find(n => /اذن|إذن/.test(n) && /طلب/.test(n));
    const lv = lvName && hdr(sheets[lvName], ['Timestamp', 'اسم الموظف']);
    if (lv) {
      const h = lv.h, iT = at(h, 'Timestamp'), iE = at(h, 'Email'), iN = at(h, 'اسم الموظف'), iD = at(h, 'تاريخ الاجازه', 'تاريخ الإجازة'), iF = at(h, 'من يوم'), iTo = at(h, 'الي يوم', 'إلى يوم'), iR = at(h, 'سبب'), iA = at(h, 'مرفقات'), iRe = at(h, 'الرد'), iC = at(h, 'عدد');
      for (const r of sheets[lvName].slice(lv.i + 1)) {
        if (!r || !str(r[iN])) continue;
        const f = toDate(r[iF]) || toDate(r[iD]); if (!f) continue; const t = toDate(r[iTo]) || f;
        const from = ds(f), to = ds(t) < from ? from : ds(t); if (to < first || from > last) continue;
        const ts = r[iT] instanceof Date ? r[iT] : toDate(r[iT]); const email = str(r[iE]).toLowerCase();
        const act = A[`L|${email}|${tsKey(ts)}`] || {};
        out.push({ t: 'L', n: str(r[iN]), e: email, ts: tsKey(ts), f: from, to, h: str(r[iC]), pt: '', r: str(r[iR]), a: iA >= 0 && str(r[iA]) ? 1 : 0, dec: act.dec || decisionFromText(r[iRe]), dn: act.dn || str(r[iRe]), ft: '', tt: '' });
      }
    }
    const pm = pmName && hdr(sheets[pmName], ['Timestamp', 'اسم الموظف']);
    if (pm) {
      const h = pm.h, iT = at(h, 'Timestamp'), iE = at(h, 'Email'), iN = at(h, 'اسم الموظف'), iK = at(h, 'نوع الاذن', 'نوع الإذن'), iD = at(h, 'تاريخ'), iH = at(h, 'عدد ساعات'), iF = at(h, 'من الساعه', 'من الساعة'), iTo = at(h, 'الي الساعه', 'إلى الساعة'), iR = at(h, 'سبب'), iRe = at(h, 'الرد');
      for (const r of sheets[pmName].slice(pm.i + 1)) {
        if (!r || !str(r[iN])) continue;
        const d = toDate(r[iD]); if (!d) continue; const date = ds(d); if (date < first || date > last) continue;
        const ts = r[iT] instanceof Date ? r[iT] : toDate(r[iT]); const email = str(r[iE]).toLowerCase();
        const act = A[`P|${email}|${tsKey(ts)}`] || {};
        out.push({ t: 'P', n: str(r[iN]), e: email, ts: tsKey(ts), f: date, to: date, h: hours(r[iH]), pt: /انصراف/.test(str(r[iK])) ? 'out' : 'in', r: str(r[iR]), a: 0, dec: act.dec || decisionFromText(r[iRe]), dn: act.dn || str(r[iRe]), ft: clock(r[iF]), tt: clock(r[iTo]) });
      }
    }
    // resignation requests (ترك عمل): leaving date near this month
    const qName = names.find(n => /ترك/.test(n) && /عمل/.test(n)); const q = qName && hdr(sheets[qName], ['اسم الموظف']);
    if (q) {
      const h = q.h, iT = at(h, 'Timestamp'), iE = at(h, 'Email'), iN = at(h, 'اسم الموظف'), iNo = at(h, 'تاريخ الاخطار', 'تاريخ الإخطار'), iL = at(h, 'تاريخ ترك العمل'), iR = at(h, 'اسباب', 'أسباب'), iRe = at(h, 'الرد');
      const lo = PE.monthDays(ym)[0]; const hiD = new Date(last + 'T12:00:00'); hiD.setDate(hiD.getDate() + 45); const hi = ds(hiD);
      for (const r of sheets[qName].slice(q.i + 1)) {
        if (!r || !str(r[iN])) continue; const d = toDate(r[iL]) || toDate(r[iNo]); if (!d) continue; const leave = ds(d);
        const loD = new Date(lo + 'T12:00:00'); loD.setDate(loD.getDate() - 31); if (leave < ds(loD) || leave > hi) continue;
        const ts = r[iT] instanceof Date ? r[iT] : toDate(r[iT]); const nd = toDate(r[iNo]);
        out.push({ t: 'Q', n: str(r[iN]), e: str(r[iE]).toLowerCase(), ts: tsKey(ts), f: leave, to: nd ? ds(nd) : '', h: null, pt: '', r: str(r[iR]), a: 0, dec: decisionFromText(r[iRe]), dn: str(r[iRe]), ft: '', tt: '' });
      }
    }
    return out;
  }
  // what kind of leave the reason describes
  const SELF_SICK = /تعبان|تعبانه|تعبانة|عيان|عيانه|مريض|مريضه|سخن|حرار|برد|انفلونزا|نزلة|نزله|دكتور|عملية|عمليه/;
  const OTHERS = /مع |بابا|ماما|مامت|ابويا|ابوي|أبويا|امي|أمي|والد|جوز|زوج|ابني|بنتي|اختي|أختي|اخويا|أخويا|اخي|أخي|اهلي|أهلي|حماتي|جدت|جدي|عمي|خالت/;
  function classify(reason) {
    const s = str(reason);
    if (/امتحان|exam/i.test(s)) return 'exam';
    if (/كورس|course|ورك ?شوب|workshop|مؤتمر|conference|تدريب/i.test(s)) return 'course';
    if (SELF_SICK.test(s) && !OTHERS.test(s)) return 'sick';
    return 'regular';
  }
  // suggestions for the month: one per absent day covered by a request, plus permission days
  function suggest(P, reqRows, resolve, rules) {
    const out = [], unknown = {};
    // the typed name decides (secretaries often submit for colleagues from their own e-mail)
    const who = r => { const b = resolve(r.n); if (b) return b; if (b === undefined) unknown[normName(r.n)] = r.n; return null };
    const byEmp = {}; for (const x of P.emps) byEmp[x.name] = x;
    const leaves = reqRows.filter(r => r.t === 'L'), perms = reqRows.filter(r => r.t === 'P');
    const lvBy = {}; for (const r of leaves) { const n = who(r); if (n) (lvBy[n] = lvBy[n] || []).push(r) }
    for (const [n, L] of Object.entries(lvBy)) {
      const x = byEmp[n]; if (!x) continue;
      for (const d of x.att) {
        const cover = L.filter(r => r.f <= d.date && d.date <= r.to).sort((a, b) => a.ts < b.ts ? 1 : -1)[0];
        if (!cover) continue;
        const already = ['leave', 'course', 'sick', 'exam'].includes(d.kind);
        const cat = classify(cover.r); const rej = cover.dec === 'rejected';
        // came in on a paid-request day (course / exam / sick with a certificate) and was late: the request excuses the lateness
        const paidCat = !rej && (cat === 'course' || cat === 'exam' || (cat === 'sick' && cover.a));
        if (d.kind !== 'absent' && !already) {
          if (paidCat && d.in != null && d.rawDelay > 10 && d.kind !== 'half') out.push({ t: 'L', emp: n, date: d.date, now: d.kind, nowLabel: d.label, req: cover, cat, kind: cat, paid: true, partial: true, label: `${({ course: 'كورس', exam: 'امتحانات', sick: 'مرضي' })[cat]}: جه متأخر بسبب الطلب، من غير خصم تأخير`, rej, done: true });
          continue;
        }
        let kind = null, label, paid = false;
        if (rej) label = 'غياب: الطلب اترفض';
        else if (cat === 'sick' && cover.a) { kind = 'sick'; paid = true; label = 'مرضي مدفوع (في مرفق)' }
        else if (cat === 'sick') { kind = 'sick'; label = 'مرضي من غير شهادة: مدفوع لو جاب شهادة، غير كده غياب' }
        else if (cat === 'course') { kind = 'course'; paid = true; label = 'كورس مدفوع' }
        else if (cat === 'exam') { kind = 'exam'; paid = true; label = 'امتحانات مدفوعة' }
        else label = 'غياب بطلب (بيأثر على الالتزام)';
        out.push({ t: 'L', emp: n, date: d.date, now: d.kind, nowLabel: d.label, req: cover, cat, kind, paid, label, rej, done: already || !!d.dayNote });
      }
    }
    const pmBy = {}; for (const r of perms) { const n = who(r); if (n) (pmBy[n] = pmBy[n] || []).push(r) }
    const maxH = (rules && rules.att && rules.att.permMaxHours) || 2;
    for (const [n, L] of Object.entries(pmBy)) {
      const x = byEmp[n]; if (!x) continue;
      const approved = L.filter(r => r.dec !== 'rejected'); const tot = approved.reduce((s, r) => s + (r.h || 0), 0);
      for (const r of L) {
        const d = x.att.find(a => a.date === r.f);
        const rej = r.dec === 'rejected'; const over = !rej && tot > maxH;
        let label;
        if (!d || d.kind === 'absent') label = 'الإذن على يوم مفيهوش حضور';
        else if (rej) label = 'الإذن اترفض: التأخير يتحسب';
        else if (r.pt === 'in') label = d.late || (d.delay || 0) > 0 ? `يعفي تأخير ${Math.round(d.rawDelay || d.delay || 0)} د من الخصم` : 'مفيش تأخير اليوم ده';
        else label = 'إذن انصراف: يتسجل في القسيمة';
        out.push({ t: 'P', emp: n, date: r.f, now: d ? d.kind : 'none', nowLabel: d ? d.label : '—', req: r, rej, over, totH: tot, label, perm: !!d && d.kind !== 'absent' && !rej && (r.pt === 'out' || (d.rawDelay || d.delay || 0) > 0), done: !!(d && d.perm) });
      }
    }
    out.sort((a, b) => a.emp < b.emp ? -1 : a.emp > b.emp ? 1 : a.date < b.date ? -1 : 1);
    return { list: out, unknown };
  }
  // exam / course requests are paid on their own (no decision needed): absent all day → paid day; came for half the shift or less → paid half day
  function autoPaid(P, reqRows, resolve, rules, ov) {
    const HR = Number((rules && rules.att || {}).halfDayRatio) || 0.5, has = new Set((ov || []).map(o => o.emp + '|' + o.date)), out = [];
    for (const r of reqRows || []) {
      if (r.dec === 'rejected') continue; const cat = classify(r.r); if (cat !== 'exam' && cat !== 'course') continue;
      const n = resolve(r.n); if (!n) continue; const x = (P.emps || []).find(e => e.name === n); if (!x) continue;
      const why = (cat === 'exam' ? 'امتحان' : 'كورس') + ' (طلب): ' + str(r.r).slice(0, 60);
      for (const d of x.att || []) {
        if (!(r.f <= d.date && d.date <= (r.to || r.f))) continue; const k = n + '|' + d.date; if (has.has(k)) continue;
        if (d.kind === 'absent') { out.push({ emp: n, date: d.date, kind: cat, label: cat === 'exam' ? '📝 غياب مدفوع - امتحانات' : '📚 غياب مدفوع - كورس', in: null, out: null, dayNote: why, auto: 1 }); has.add(k); continue }
        if (d.kind === 'present' && d.in != null && d.out != null && d.hours) { const w = ((d.out < d.in ? d.out + 86400 : d.out) - d.in) / 3600;
          if (w <= d.hours * HR) { out.push({ emp: n, date: d.date, kind: 'half', paidHalf: true, label: '🟢 نص يوم مدفوع', dayNote: why, auto: 1 }); has.add(k) } }
      }
    }
    return out;
  }
  return { isReq, read, suggest, classify, autoPaid };
})();
window.PR = PR;

// ---------- job offer (BodyFix offer letter PDF) → new employee ----------
const PO = (() => {
  const MON = { january: 1, february: 2, march: 3, april: 4, may: 5, june: 6, july: 7, august: 8, september: 9, october: 10, november: 11, december: 12 };
  const DAY = { sunday: 0, monday: 1, tuesday: 2, wednesday: 3, thursday: 4, friday: 5, saturday: 6 };
  const pad2 = n => String(n).padStart(2, '0');
  const num = s => +String(s).replace(/,/g, '');
  const dateAfter = (t, label) => {
    const m = t.match(new RegExp(label + '\\s*:?\\s*(?:[A-Za-z]+,\\s*)?(\\d{1,2})\\s+([A-Za-z]+)\\s+(\\d{4})', 'i'));
    if (!m || !MON[m[2].toLowerCase()]) return '';
    return `${m[3]}-${pad2(MON[m[2].toLowerCase()])}-${pad2(+m[1])}`;
  };
  const clock = (h, mi, ap) => { h = +h % 12; if (/pm/i.test(ap)) h += 12; return h * 3600 + +mi * 60 };
  function parse(raw) {
    const t = String(raw).replace(/ /g, ' ').replace(/[ \t]+/g, ' ');
    const flat = t.replace(/\s+/g, ' ');
    const o = { warnings: [] };
    let m = flat.match(/Welcome,?\s*(?:Dr\.?\s*)?([A-Za-z][A-Za-z .'-]+?)\s*,/i); o.name = m ? m[1].trim() : '';
    m = flat.match(/Position Title\s+(.+?)\s+(?:\(Class of (\d{4})\)\s+)?Shift Duration/i);
    o.title = m ? m[1].trim() : ''; const cls = flat.match(/Class of (\d{4})/i); o.gradYear = cls ? +cls[1] : 0;
    const ti = (o.title || flat).toLowerCase();
    o.job = /secretar|reception/.test(ti) ? 'Secretary' : /assistant/.test(ti) ? 'Assistant' : /housekeep|clean/.test(ti) ? 'Housekeeping' : /nutrition|dietit/.test(ti) ? 'Nutrition doctor' : 'Physical therapist';
    o.senior = /senior/i.test(o.title);
    // selected option: [X] 8-Hr Part-Time / [X] 7-Hr Full-Time
    const opts = [['7', 'part'], ['8', 'part'], ['7', 'full']];
    m = flat.match(/\[\s*[xX✓✔]\s*\]\s*(\d+)\s*-?\s*Hr\s*(Part|Full)/i);
    o.option = m ? opts.findIndex(([h, k]) => h === m[1] && k === m[2].toLowerCase()) : -1;
    if (o.option < 0) { o.option = 0; o.warnings.push('ما لقيتش الاختيار المتعلّم عليه [X] في العرض: اتاخد أول اختيار، راجعه') }
    o.shiftHours = +opts[o.option][0];
    // salaries: three columns (7h PT, 8h PT, 7h FT)
    const row = label => { const i = flat.search(new RegExp(label, 'i')); if (i < 0) return null; const seg = flat.slice(i, i + 220); const v = [...seg.matchAll(/(?<!\+\s?)EGP\s*([\d,]+)/g)].map(x => num(x[1])); return v.length >= 3 ? v.slice(0, 3) : null };
    const b0 = row('Start Base Salary'), b1 = row('Guaranteed Base \\(Post');
    o.basic = b0 ? b0[o.option] : 0; o.basicAfter = b1 ? b1[o.option] : 0;
    o.choices = opts.map(([h, k], i) => ({ hours: +h, week: k === 'full' ? 6 : 3, label: `${h} ساعات ${k === 'full' ? 'دوام كامل (6 أيام)' : 'دوام جزئي (3 أيام)'}`, basic: b0 ? b0[i] : 0, after: b1 ? b1[i] : 0 })).filter(c => c.basic);
    if (!b0) o.warnings.push('ما لقيتش المرتب الأساسي');
    // working days & hours
    m = flat.match(/Working Days\s+(.+?)\s+Working Hours/i);
    o.days = m ? [...m[1].toLowerCase().matchAll(/(sunday|monday|tuesday|wednesday|thursday|friday|saturday)/g)].map(x => DAY[x[1]]) : [];
    if (!o.days.length) o.warnings.push('ما لقيتش أيام الشغل');
    if (o.option === 2 && o.days.length && o.days.length < 6) o.warnings.push(`الاختيار دوام كامل (6 أيام) بس أيام الشغل المكتوبة ${o.days.length}: راجع الأيام`);
    m = flat.match(/Working Hours\s+(\d{1,2}):(\d{2})\s*(AM|PM)\s*to\s*(\d{1,2}):(\d{2})\s*(AM|PM)/i);
    o.start = m ? clock(m[1], m[2], m[3]) : null;
    if (m) { let e = clock(m[4], m[5], m[6]); if (e <= o.start) e += 86400; const h = (e - o.start) / 3600; if (Math.abs(h - o.shiftHours) > 0.01) o.warnings.push(`مواعيد الشغل ${h} ساعات بس الشفت المختار ${o.shiftHours} ساعات`) }
    const perWeek = o.option === 2 ? 6 : (o.days.length || 3);
    o.shiftsWeek = perWeek; o.shifts = Math.round(perWeek * 52 / 12);
    o.startDate = dateAfter(flat, 'Start Date'); o.appraisal = dateAfter(flat, 'Date of Next Appraisal');
    m = flat.match(/until\s+(?:[A-Za-z]+,\s*)?(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})/i); o.probationEnd = m && MON[m[2].toLowerCase()] ? `${m[3]}-${pad2(MON[m[2].toLowerCase()])}-${pad2(+m[1])}` : '';
    m = flat.match(/(\d+)\s*(?:extra|overtime|additional)\s*hours?\s*(?:\/|per)?\s*month/i) || flat.match(/(?:extra|overtime|additional)\s*hours?[^\d]{0,30}(\d+)\s*(?:hours?)?\s*(?:\/|per)\s*month/i); o.extraMonthly = m ? +m[1] : 0;
    m = flat.match(/Branch \(During Probation\)\s+(Haram|Dokki)/i); o.branchProbation = m ? m[1] : '';
    if (!o.startDate) o.warnings.push('ما لقيتش تاريخ البدء');
    if (!o.name) o.warnings.push('ما لقيتش اسم الموظف');
    return o;
  }
  return { parse };
})();
window.PO = PO;

// ===== minimal styled xlsx writer (no dependencies) =====
const XW=(()=>{
  const CRC=(()=>{const t=new Uint32Array(256);for(let n=0;n<256;n++){let c=n;for(let k=0;k<8;k++)c=c&1?0xEDB88320^(c>>>1):c>>>1;t[n]=c>>>0}return t})();
  function crc32(b){let c=0xFFFFFFFF;for(let i=0;i<b.length;i++)c=CRC[(c^b[i])&0xFF]^(c>>>8);return (c^0xFFFFFFFF)>>>0}
  const enc=s=>new TextEncoder().encode(s);
  function zip(files){ // files: [{name, data:Uint8Array}]
    const parts=[],cen=[];let off=0;
    for(const f of files){const nm=enc(f.name),d=f.data,crc=crc32(d);
      const h=new DataView(new ArrayBuffer(30));h.setUint32(0,0x04034b50,true);h.setUint16(4,20,true);h.setUint16(6,0x0800,true);h.setUint16(8,0,true);
      h.setUint32(14,crc,true);h.setUint32(18,d.length,true);h.setUint32(22,d.length,true);h.setUint16(26,nm.length,true);
      parts.push(new Uint8Array(h.buffer),nm,d);
      const c=new DataView(new ArrayBuffer(46));c.setUint32(0,0x02014b50,true);c.setUint16(4,20,true);c.setUint16(6,20,true);c.setUint16(8,0x0800,true);
      c.setUint32(16,crc,true);c.setUint32(20,d.length,true);c.setUint32(24,d.length,true);c.setUint16(28,nm.length,true);c.setUint32(42,off,true);
      cen.push(new Uint8Array(c.buffer),nm);off+=30+nm.length+d.length}
    const cs=cen.reduce((s,x)=>s+x.length,0);const e=new DataView(new ArrayBuffer(22));e.setUint32(0,0x06054b50,true);e.setUint16(8,files.length,true);e.setUint16(10,files.length,true);e.setUint32(12,cs,true);e.setUint32(16,off,true);
    const all=[...parts,...cen,new Uint8Array(e.buffer)];const out=new Uint8Array(all.reduce((s,x)=>s+x.length,0));let p=0;for(const x of all){out.set(x,p);p+=x.length}return out}
  const x=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g,'');
  const col=i=>{let s='';i++;while(i){const m=(i-1)%26;s=String.fromCharCode(65+m)+s;i=Math.floor((i-1)/26)}return s};
  // style registry
  function Styles(){
    const fonts=['<font><sz val="11"/><name val="Calibri"/><family val="2"/></font>'],fills=['<fill><patternFill patternType="none"/></fill>','<fill><patternFill patternType="gray125"/></fill>'],
      borders=['<border><left/><right/><top/><bottom/><diagonal/></border>','<border><left style="thin"><color rgb="FFB7C3C0"/></left><right style="thin"><color rgb="FFB7C3C0"/></right><top style="thin"><color rgb="FFB7C3C0"/></top><bottom style="thin"><color rgb="FFB7C3C0"/></bottom><diagonal/></border>'],
      numFmts=[],xfs=['<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'],map={};
    const idx=(arr,v)=>{let i=arr.indexOf(v);if(i<0){arr.push(v);i=arr.length-1}return i};
    function get(s){if(!s)return 0;const k=JSON.stringify(s);if(map[k]!=null)return map[k];
      const fn=`<font>${s.b?'<b/>':''}${s.i?'<i/>':''}<sz val="${s.sz||11}"/>${s.color?`<color rgb="FF${s.color}"/>`:''}<name val="Calibri"/><family val="2"/></font>`;
      const fi=s.fill?idx(fills,`<fill><patternFill patternType="solid"><fgColor rgb="FF${s.fill}"/><bgColor indexed="64"/></patternFill></fill>`):0;
      let nf=0;if(s.fmt){const builtin={'0':1,'0.00':2,'#,##0':3,'#,##0.00':4,'0%':9,'0.00%':10};if(builtin[s.fmt]!=null)nf=builtin[s.fmt];else{let j=numFmts.indexOf(s.fmt);if(j<0){numFmts.push(s.fmt);j=numFmts.length-1}nf=164+j}}
      const al=(s.al||s.wrap)?`<alignment${s.al?` horizontal="${s.al}"`:''} vertical="center"${s.wrap?' wrapText="1"':''}/>`:'';
      const xf=`<xf numFmtId="${nf}" fontId="${idx(fonts,fn)}" fillId="${fi}" borderId="${s.border===false?0:1}" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1"${al?' applyAlignment="1">'+al+'</xf>':'/>'}`;
      map[k]=idx(xfs,xf);return map[k]}
    function xml(){return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">`+
      (numFmts.length?`<numFmts count="${numFmts.length}">${numFmts.map((f,i)=>`<numFmt numFmtId="${164+i}" formatCode="${x(f)}"/>`).join('')}</numFmts>`:'')+
      `<fonts count="${fonts.length}">${fonts.join('')}</fonts><fills count="${fills.length}">${fills.join('')}</fills><borders count="${borders.length}">${borders.join('')}</borders>`+
      `<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="${xfs.length}">${xfs.join('')}</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>`}
    return {get,xml}}
  function sheetXml(sh,st){
    const rows=sh.rows.map((r,ri)=>{if(!r)return '';const h=sh.heights&&sh.heights[ri];
      const cells=r.map((c,ci)=>{if(c==null)return '';if(typeof c!=='object'||c instanceof Date)c={v:c};const ref=col(ci)+(ri+1);const s=st.get(c.s);const sa=s?` s="${s}"`:'';
        let v=c.v;if(v instanceof Date)v=(Date.UTC(v.getFullYear(),v.getMonth(),v.getDate())-Date.UTC(1899,11,30))/864e5;
        if(c.f){const f=`<f>${x(c.f.replace(/^=/,''))}</f>`;if(typeof v==='number'&&isFinite(v))return `<c r="${ref}"${sa}>${f}<v>${v}</v></c>`;if(v!=null&&v!=='')return `<c r="${ref}"${sa} t="str">${f}<v>${x(v)}</v></c>`;return `<c r="${ref}"${sa}>${f}</c>`}
        if(v==null||v==='')return s?`<c r="${ref}"${sa}/>`:'';
        if(typeof v==='number')return isFinite(v)?`<c r="${ref}"${sa}><v>${v}</v></c>`:'';
        if(typeof v==='boolean')return `<c r="${ref}"${sa} t="b"><v>${v?1:0}</v></c>`;
        return `<c r="${ref}"${sa} t="inlineStr"><is><t xml:space="preserve">${x(v)}</t></is></c>`}).join('');
      return `<row r="${ri+1}"${h?` ht="${h}" customHeight="1"`:''}>${cells}</row>`}).join('');
    const fr=sh.freeze?`<pane ${sh.freeze.c?`xSplit="${sh.freeze.c}" `:''}ySplit="${sh.freeze.r}" topLeftCell="${col(sh.freeze.c||0)}${sh.freeze.r+1}" activePane="bottomLeft" state="frozen"/>`:'';
    return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">`+
      (sh.fitWidth?'<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>':'')+`<sheetViews><sheetView workbookViewId="0" rightToLeft="1">${fr}</sheetView></sheetViews><sheetFormatPr defaultRowHeight="15"/>`+
      (sh.cols?`<cols>${sh.cols.map((w,i)=>`<col min="${i+1}" max="${i+1}" width="${w}" customWidth="1"/>`).join('')}</cols>`:'')+
      `<sheetData>${rows}</sheetData>`+(sh.merges&&sh.merges.length?`<mergeCells count="${sh.merges.length}">${sh.merges.map(m=>`<mergeCell ref="${m}"/>`).join('')}</mergeCells>`:'')+
      (sh.fitWidth?'<printOptions horizontalCentered="1"/>':'')+`<pageMargins left="0.5" right="0.5" top="0.6" bottom="0.6" header="0.3" footer="0.3"/>`+(sh.fitWidth?'<pageSetup paperSize="9" orientation="portrait" fitToWidth="1" fitToHeight="0"/>':'')+(sh.breaks&&sh.breaks.length?`<rowBreaks count="${sh.breaks.length}" manualBreakCount="${sh.breaks.length}">${sh.breaks.map(b=>`<brk id="${b}" max="16383" man="1"/>`).join('')}</rowBreaks>`:'')+(sh.images&&sh.images.length?'<drawing r:id="rIdD1"/>':'')+`</worksheet>`}
  // pictures (PNG charts) anchored to a cell, one drawing part per sheet
  function drawParts(wb){const out=[];let img=0;
    wb.sheets.forEach((sh,si)=>{if(!sh.images||!sh.images.length)return;const n=si+1;
      out.push({name:`xl/worksheets/_rels/sheet${n}.xml.rels`,data:enc(`<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rIdD1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing" Target="../drawings/drawing${n}.xml"/></Relationships>`)});
      let anc='',rels='';
      sh.images.forEach((im,j)=>{img++;const cx=Math.round(im.w*9525),cy=Math.round(im.h*9525);
        anc+=`<xdr:oneCellAnchor><xdr:from><xdr:col>${im.col}</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>${im.row}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from><xdr:ext cx="${cx}" cy="${cy}"/><xdr:pic><xdr:nvPicPr><xdr:cNvPr id="${j+2}" name="Chart ${j+1}"/><xdr:cNvPicPr><a:picLocks noChangeAspect="1"/></xdr:cNvPicPr></xdr:nvPicPr><xdr:blipFill><a:blip r:embed="rIdI${j+1}"/><a:stretch><a:fillRect/></a:stretch></xdr:blipFill><xdr:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="${cx}" cy="${cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr></xdr:pic><xdr:clientData/></xdr:oneCellAnchor>`;
        rels+=`<Relationship Id="rIdI${j+1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/image${img}.png"/>`;
        out.push({name:`xl/media/image${img}.png`,data:im.data})});
      out.push({name:`xl/drawings/drawing${n}.xml`,data:enc(`<?xml version="1.0" encoding="UTF-8" standalone="yes"?><xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">${anc}</xdr:wsDr>`)});
      out.push({name:`xl/drawings/_rels/drawing${n}.xml.rels`,data:enc(`<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">${rels}</Relationships>`)});
    });return out}
  function build(wb){
    const st=Styles();const sheets=wb.sheets.map(s=>sheetXml(s,st));const n=wb.sheets.length;
    const files=[
      {name:'[Content_Types].xml',data:enc(`<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>${wb.sheets.map((_,i)=>`<Override PartName="/xl/worksheets/sheet${i+1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>`).join('')}${wb.sheets.map((s,i)=>s.images&&s.images.length?`<Override PartName="/xl/drawings/drawing${i+1}.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/>`:'').join('')}</Types>`)},
      {name:'_rels/.rels',data:enc(`<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>`)},
      {name:'xl/workbook.xml',data:enc(`<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><bookViews><workbookView/></bookViews><sheets>${wb.sheets.map((s,i)=>`<sheet name="${x(s.name)}" sheetId="${i+1}" r:id="rId${i+1}"/>`).join('')}</sheets><calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>`)},
      {name:'xl/_rels/workbook.xml.rels',data:enc(`<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">${wb.sheets.map((_,i)=>`<Relationship Id="rId${i+1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet${i+1}.xml"/>`).join('')}<Relationship Id="rId${n+1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>`)},
      ...sheets.map((s,i)=>({name:`xl/worksheets/sheet${i+1}.xml`,data:enc(s)})),...drawParts(wb),
      {name:'xl/styles.xml',data:enc(st.xml())}];
    return zip(files)}
  return {build,col,zip}
})();

window.XW=XW;


;window.PRL_PR=PR;
})();
