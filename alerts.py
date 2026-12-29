"""
BODYFIX — حساب تنبيهات اللوحة الرئيسية
بيتنده من scraper.py على كل المواعيد اللي اتسحبت من Medicolize
وبيطلع alerts.json صغير بدل ما ننشر التاريخ كله.

1) dropped  : مرضى منتظمين انقطعوا
   - منتظم = حضر 4 أيام مختلفة أو أكتر في الـ 14 يوم اللي بتنتهي بآخر حضور له
             (يعني يومين في الأسبوع على الأقل)
   - منقطع = آخر حضور فعلي له من 4 لـ 7 أيام (DROP_DAYS+1 .. LOOKBACK_DAYS)
   - الحضور = Completed / Checked In / In Progress فقط
     (Canceled / No Show / Waiting List مش حضور)
   - لو عنده ميعاد محجوز جاي بيظهر في قسم لوحده (has_next)

2) day_counts : عدد المواعيد لكل دكتور ولكل فرع في النهارده ونفس اليوم الأسبوع اللي فات
   (من غير الملغي وقائمة الانتظار والملاحظات) — الصفحة بتحدد الفرع من شيت الدكاترة
"""
from datetime import datetime, timezone, timedelta, date
from collections import defaultdict, Counter
import re

try:
    from zoneinfo import ZoneInfo
    CAIRO = ZoneInfo("Africa/Cairo")
except Exception:  # احتياطي لو مفيش tzdata
    CAIRO = timezone(timedelta(hours=2))

DROP_DAYS      = 3    # منقطع لو عدى 4 أيام أو أكتر من غير حضور
REGULAR_WINDOW = 14   # أيام نافذة الانتظام
REGULAR_MIN    = 4    # أقل عدد أيام حضور في النافذة (= يومين في الأسبوع)
RECENT_DAYS    = 7    # القايمة الأساسية: آخر حضور من 4 لـ 7 أيام
LOOKBACK_DAYS  = 30   # قسم "أقدم" مقفول: من 8 لـ 30 يوم

# أنواع المواعيد بالأسامي الحقيقية من Medicolize (Enum5 = جلسة علاج طبيعي · Enum13 = على منطقتين)
PT_TYPES       = {"جلسة علاج طبيعي", "جلسة علاج طبيعي علي منطقتين", "جلسة علاج طبيعي على منطقتين",
                  "جلسة"}   # "جلسة" = الاسم القديم من الجدول الاحتياطي، احتياطي بس
EVAL_TYPES     = {"تقييم الجلسه الأخيره", "تقييم الجلسة الأخيرة", "اعادة تقييم", "إعادة تقييم"}
FINAL_EVAL_TYPES = {"تقييم الجلسه الأخيره", "تقييم الجلسة الأخيرة", "تقييم الجلسه الاخيره", "تقييم الجلسة الاخيرة"}
CYCLE          = 12   # عدد جلسات الدورة — بعد 12 العد يرجع 1
MILESTONES     = {3, 6, 9, 12}   # الجلسات اللي تظهر في قايمة النهارده
RENEW_AT       = {11, 12}        # جلسة النهارده دي = الباقة بتخلص — اعرض التجديد (بيظهر في أداة التحصيل)
FINISHED_DAYS  = 60              # "خلص باقة ومجددش": آخر جلسة (رقم 12) في آخر 60 يوم
COURSE_GAP     = 21   # انقطاع أكتر من 3 أسابيع = كورس جديد


def _is_pt(t):
    return (t or "").strip() in PT_TYPES


# ── الخدمات العلاجية (عشان نعرف المريض بيعمل أكتر من خدمة) ──
NOT_SERVICE = ("متابع", "تقييم", "كشف", "منقطع", "موعد محجوز", "الغاء", "إلغاء", "تقرير", "استرداد", "feedback",
               "شكو", "تصوير", "تغذ", "مونجارو", "اونلاين", "أونلاين", "منزلي", "gym")
def _svc_name(t):
    """اسم الخدمة الموحّد، أو "" لو مش خدمة علاجية."""
    t = (t or "").strip()
    tl = t.lower()
    if "متابع" in t and "تغذ" in t:
        return "متابعة تغذيه"                     # عادي أو أونلاين
    if not t or any(k in tl for k in NOT_SERVICE):
        return ""
    if "علاج طبيع" in t:
        return "علاج طبيعي"
    if "شوك" in t:
        return "شوك ويف"
    if tl.startswith("cryo"):
        return "Cryo"
    if "ريكفر" in t:
        return "ريكفري"
    if "حجام" in t:
        return "حجامه"
    return t


# نظام كل خدمة (لو مش متسجلة هنا: بنحسب من نظام المريض نفسه في آخر أسبوعين)
SVC_RULES = {
    "شوك ويف":      {"every": 2},                  # 3 مرات في الأسبوع → لو عدّى يومين من آخر مرة يبقى عليه
    "ماجنتك":       {"with_pt": True},             # مع كل جلسة علاج طبيعي
    "ليزر":         {"with_pt": True},             # مع كل جلسة علاج طبيعي
    "متابعة تغذيه": {"every": 7, "any_day": True}, # مرة في الأسبوع — مش لازم تكون في نفس يوم الجلسة
}

# ── المتابعات: متابعه ×3 ← متابعه انقطاع ×3 (يوم بعد يوم) ← منقطع نهائي ──
import re as _re
# أي جلسة علاجية (علاج طبيعي، تصريف ليمفاوي، ماجنتك، ليزر، شوك ويف، تيكار، منزلي...) — مش متابعة/تقييم/تغذية/إلغاء
def _is_tx(t):
    t = (t or "").strip()
    if _is_pt(t) or ("منزل" in t and "جلس" in t):
        return True
    return not any(x in t for x in NOT_SERVICE) and bool(_svc_name(t))

def _fu_kind(t):
    t = (t or "").strip()
    if "تغذ" in t:
        return ""
    if "منقطع" in t and "نهائ" in t:
        return "final"
    if "متابع" in t and "انقطاع" in t:
        return "inq"
    if t in ("متابعه", "متابعة") or t.startswith("متابعه ") or t.startswith("متابعة "):
        return "fu"
    return ""

_TIME_RE = _re.compile(r"(?<![\d])([01]?\d|2[0-3])\s*[:.٫]\s*([0-5]\d)(?![\d])")
_TIME_RE2 = _re.compile(r"(?:الساع[هة]\s*(\d{1,2}))|(?:(?<![\d:.])(\d{1,2})\s*(?:م|ص|pm|am|PM|AM)(?![؀-ۿ]))")
_UNREACH = _re.compile(r"مغلق|مقفول|قافل|لا ?يرد|لا ?ترد|مش ?بيرد|مش ?بترد|مش ?بتترد|مبتردش|ما ?بتردش|مردتش|ما ?ردتش|غير ?صحيح|رقم ?غلط|مش ?مجمع|مبيردش|ما ?بيردش|مردش|ما ?ردش|لم ?يرد|غير ?متاح|مش ?متاح|خارج ?نطاق|بر[هة] ?نطاق|بر[هة] ?الخدم|غير ?موجود|بيرن|رن ?كتير|جرس|مشغول|واتس|whats|لا ?يمكن|مفيش ?رد|بدون ?رد|no ?answer|busy|مقفل", _re.I)
_CALLBACK = _re.compile(r"(?:(?:نكلم|تكلم|نتصل|هيكلم|هتكلم|هيتصل|هتتصل|هيتواصل|هتتواصل|نتواصل|يكلمنا|تكلمنا|يتصل|نرن|هيرن|طلب)[^\n]{0,30}?(?:بعد|فتر[هة]|يوم|الاسبوع|الأسبوع|الشهر|بكر[هة]|السبت|الحد|الأحد|الاحد|الاتنين|الإثنين|الثلاث|التلات|الاربع|الأربع|الخميس|الجمع|\d))|(?:بعد\s*(?:اسبوع|أسبوع|اسبوعين|أسبوعين|شهر|يومين|العيد|\d+\s*(?:يوم|ايام|أيام)))|(?:(?:نستن[ىي]|يستن[ىي]|استن[ىي]|كمان|ممكن)[^\n]{0,20}?(?:شهر|اسبوع|أسبوع|اسبوعين|يومين|ايام|أيام|العيد))|(?:(?:فتر[هة]|اسبوع|أسبوع|شهر|يومين)[^\n]{0,20}?(?:نكلم|تكلم|نتصل|نتواصل|نرن))", _re.I)
_REACHED = _re.compile(r"\bرد\b|ردت|اتكلم|كلمت|تم ?التواصل|اتواصل|قال|قالت|جاي|جايه|هييجي|هيجي|هتيجي|هيحجز|حجز|محجوز|اتحجز|موعد|ميعاد|موافق|مسافر|تعبان|ظروف|مش ?عايز|مش ?عاوز|اعتذر|لغى|الغى|كنسل|هيجدد|نشوف|لما ?يروح|هيكمل|مكمل", _re.I)

_PERIOD_RE = _re.compile(r"\d+\s*(?:يوم|ايام|أيام|اسبوع|أسبوع|اسابيع|أسابيع|شهر|شهور|اشهر|أشهر)|يومين|اسبوعين|أسبوعين|شهرين|(?:بعد|كمان|لمد[هة])\s*(?:يوم|اسبوع|أسبوع|شهر)|"
                        r"السبت|الحد|الأحد|الاحد|الاتنين|الإثنين|الاثنين|التلات|الثلاث|الاربع|الأربع|الخميس|الجمع[هة]|بعد العيد|بعد الامتحان|بعد الامتحانات|بداي[هة] الشهر|اول الشهر|أول الشهر|آخر الشهر|اخر الشهر|\d{1,2}\s*/\s*\d{1,2}")
_FU_EXC_RE = _re.compile(r"مساف|سافر|سفر|بره مصر|برا مصر|منكلم|ما نكلم|منكلموش|ماتكلموش|متكلموش|مش عايز حد يكلم|مش عاوز حد يكلم|مش عايز يكمل|مش عاوز يكمل|مش هيكمل|مش هتكمل|رافض|مش هيجدد|مش هتجدد|مش عايز يجدد|مش عاوز يجدد|مش عايزة تجدد|هيوقف|هتوقف")


def _ph_dir(patients_all, today):
    out = {}
    lim = today - timedelta(days=365)
    for v in patients_all.values():
        for a, p in ((a, re.sub(r"\D", "", x or "")[-10:]) for a in v for x in {a.get("phone"), a.get("phone2")} if x):   # الرقم الأساسي + الرقم التاني
            if len(p) < 10 or a["start"].date() < lim:
                continue
            o = out.setdefault(p, [a.get("name") or "", "", "", []])
            if not o[0]:
                o[0] = a.get("name") or ""
            if a.get("pid") and a["pid"] not in o[3] and len(o[3]) < 4:
                o[3].append(a["pid"])   # رقم الملف — عشان نعرف أرقام نفس المريض التانية (اتكلمنا معاه من رقمه التاني = المكالمة الفايتة اتقفلت)
            if a["status"] in ATTENDED and "follow" not in (a.get("doctor") or "").lower():
                d = a["start"].date().isoformat()
                tm = a["start"].strftime("%H:%M")   # ساعة القاهرة — «جه العيادة» يتحسب بس لو الزيارة بعد المكالمة الفايتة
                if d > o[1] or (d == o[1] and tm > o[2]):
                    o[1], o[2] = d, tm
    return out

def _note_times(note):
    out = []
    for h, m in _TIME_RE.findall(note or ""):
        out.append(f"{int(h)}:{m}")
    for h1, h2 in _TIME_RE2.findall(note or ""):
        h = h1 or h2
        if h and 0 < int(h) <= 12:
            out.append(f"{int(h)}")
    seen, res = set(), []
    for t in out:
        if t not in seen:
            seen.add(t); res.append(t)
    return res

class _SD(date):
    """يوم جلسة + رقمها في اليوم — جلستين في يوم = مفتاحين (قرار أمجد 26/12: العد بالجلسات مش بالأيام).
    بيتقارن زي التاريخ العادي مع أي date، وبين بعض بالتاريخ ثم الترتيب."""
    def __new__(cls, d, k=0, *rest):
        # date بيعمل نسخ من النوع نفسه بـ (سنة, شهر, يوم) في العمليات (replace / + timedelta …) → نقبل الشكلين
        if isinstance(d, int):
            o = date.__new__(cls, d, k, rest[0] if rest else 1); o.k = 0; return o
        o = date.__new__(cls, d.year, d.month, d.day); o.k = k; return o
    def _t(self): return (self.toordinal(), self.k)
    def __hash__(self): return hash(self._t())
    def __eq__(self, o): return self._t() == o._t() if isinstance(o, _SD) else date.__eq__(self, o)
    def __ne__(self, o): r = self.__eq__(o); return r if r is NotImplemented else not r
    def __lt__(self, o): return self._t() < o._t() if isinstance(o, _SD) else date.__lt__(self, o)
    def __le__(self, o): return self._t() <= o._t() if isinstance(o, _SD) else date.__le__(self, o)
    def __gt__(self, o): return self._t() > o._t() if isinstance(o, _SD) else date.__gt__(self, o)
    def __ge__(self, o): return self._t() >= o._t() if isinstance(o, _SD) else date.__ge__(self, o)


def _by_session(att):
    """{يوم الجلسة (_SD): الموعد} — كل موعد حضره = جلسة."""
    out, n = {}, Counter()
    for a in sorted(att, key=lambda a: a["start"]):
        d = a["start"].date(); out[_SD(d, n[d])] = a; n[d] += 1
    return out


def _pt_counts(att):
    """(إجمالي جلسات PT، جلسات الكورس الحالي، أول جلسة في الكورس) — كل موعد = جلسة (جلستين في يوم = 2)."""
    days = sorted(a["start"].date() for a in att if _is_pt(a["type"]))
    if not days:
        return 0, 0, ""
    start = 0
    for i in range(1, len(days)):
        if (days[i] - days[i - 1]).days > COURSE_GAP:
            start = i
    return len(days), len(days) - start, days[start].isoformat()


MISS_WINDOW     = 14    # بييجي بانتظام: نبص على آخر أسبوعين
MISS_DAILY_MIN  = 6     # "بييجي يوميًا": 6 أيام حضور على الأقل في الأسبوعين
MISS_DAILY_RATIO = 0.7  # ... و70% من أيام شغل الفرع
SUDDEN_WINDOW   = 14    # اعتذار مفاجئ / No Show: آخر أسبوعين
SUDDEN_HOURS    = 3     # اعتذار قبل الميعاد بأقل من 3 ساعات = مفاجئ
FU_WINDOW       = 14    # المتابعات: آخر أسبوعين
KASHF_PEND_DAYS = 30    # جه كشف في آخر 30 يوم ولسه متثبتش
PERF_DAYS       = 90    # أداء الدكاترة في التحليلات: آخر 3 شهور (د. أمجد 2/12) — والمرتبات بالشهر (doc_perf_months)
RENEW_WAIT      = 14    # الباقة لازم تكون خلصت من أسبوعين على الأقل عشان نحكم جدد ولا لأ
DROP_WAIT       = 21    # الكورس لازم يكون بدأ من 3 أسابيع على الأقل
KASHF_WAIT      = 14    # الكشف لازم يكون من أسبوعين على الأقل
SVC_WINDOW      = 14    # الخدمات اللي عملها في آخر أسبوعين
SVC_SINGLE_WAIT = 7     # لو عملها مرة واحدة بس: ننبّه بعد أسبوع
SVC_SOON        = 3     # لو الخدمة الناقصة محجوزة في خلال 3 أيام → مش ناقصة
MISS_NEXT_MAX   = 2     # حاجز بكره (أو بعده لو بكره جمعة)
STREAK_MIN     = 2    # إلغاء / غياب ورا بعض
STREAK_RECENT  = 14   # آخر إلغاء لازم يكون في آخر 14 يوم
MISS_ONLY = {"canceled", "cancelled", "no show", "noshow"}   # Waiting List بيتجاهل

ATTENDED  = {"completed", "checked in", "checkedin", "in progress", "inprogress"}
BOOKED    = {"open", "confirmed", "checked in", "checkedin", "delayed"}
CONF_SP_DOCS  = {"dr. alaa harfoush", "alaa harfoush"}          # تأكيداتهم مهمة لوحدها
CONF_SP_TYPES = {"cavitation", "cryo", "cryo-blade", "cryo-air", "rf", "excilis", "العنايه بالبشره", "العناية بالبشرة",   # جلسات التخسيس
                 "متابعة تغذيه", "متابعة تغذيه اونلاين", "جلسة تغذيه", "كشف تغذيه", "متابعة تغذية", "كشف تغذية"}            # + قسم التغذية مع أي دكتور
MISSED    = {"canceled", "cancelled", "no show", "noshow", "waiting list", "waiting"}
NOT_COUNT ={"canceled", "cancelled", "waiting list", "waiting", "note"}
SKIP_DOCS = {"follow up"}  # طابور المتابعة مش جلسات فعلية


def _norm(a):
    """يقبل الشكل الخام من Medicolize أو الشكل المختصر بتاع analyze()."""
    doc = a.get("doctor")
    doc = (doc or {}).get("name") if isinstance(doc, dict) else doc
    br = a.get("branch")
    br = (br or {}).get("name") if isinstance(br, dict) else br
    pat = a.get("patient")
    if isinstance(pat, dict):
        name = f"{pat.get('firstName') or ''} {pat.get('lastName') or ''}".strip()
        phone = pat.get("phoneNumber") or ""
        phone2 = pat.get("phoneNumber2") or ""
        pid = pat.get("id") or ""
        bdate = pat.get("birthDate") or ""
        pnote = pat.get("pnote") or ""
        pupd = pat.get("pupd") or ""
        bad = bool(pat.get("bad"))
    else:
        bad = False
        phone2 = ""
        bdate = ""
        pnote = ""
        pupd = ""
        name, phone, pid = (pat or "").strip(), a.get("phone") or "", a.get("patient_id") or ""
    try:
        start = datetime.fromisoformat(str(a.get("start")).replace("Z", "+00:00")).astimezone(CAIRO)
    except Exception:
        return None
    return {
        "doctor": (doc or "").strip(), "branch": (br or "").strip(), "pid": str(pid or ""), "aid": str(a.get("id") or ""),
        "name": name, "phone": phone, "phone2": phone2, "start": start,
        "status": str(a.get("status") or "").strip().lower(),
        "type": str(a.get("type") or "").strip(), "bdate": str(bdate or "")[:10],
        "note": (a.get("note") or "").strip() if isinstance(a.get("note"), str) else "",
        "pnote": str(pnote or "").strip(),
        "pupd": _parse_dt(pupd),
        "cancel_at": _parse_dt(a.get("cancel_at")),
        "created": _parse_dt(a.get("createdAt") or a.get("created")),
        "by": str(a.get("by") or "").strip(),
        "ub": str(a.get("ub") or "").strip(),
        "upd": _parse_dt(a.get("upd")),
        "reason": str(a.get("reason") or "").strip(),
        "room": str(a.get("room") or "").strip(),
        "bad": bad, "end": _parse_dt(a.get("end")),
    }


def _parse_dt(v):
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(CAIRO) if v else None
    except Exception:
        return None


def _pkey(name, phone, pid=""):
    """رقم المريض في Medicolize لو موجود — وإلا التليفون + الاسم (عيلة ممكن تكون على نفس الرقم)."""
    if pid:
        return "id:" + pid
    digits = re.sub(r"\D", "", phone or "")
    nm = re.sub(r"\s+", " ", re.sub(r"[أإآ]", "ا", name or "").replace("ة", "ه").replace("ى", "ي")).strip()
    return (digits[-10:] if len(digits) >= 9 else "") + "|" + nm


def build_analysis(patients, today, window_days=28, weeks=8, daily_days=90):
    """بيانات تاب التحليل — جلسات علاج طبيعي بس (النوع "جلسة").
    cells[doctor]["dow-hour"] = [حضر، ما حضرش، ملغي، انتظار]   (dow: 0=الأحد .. 6=السبت)
    dates[doctor][dow] = عدد الأيام اللي الدكتور كان فيها شغال (أي ميعاد) — عشان الإجازات ما تحسبش طاقة."""
    w_to = today - timedelta(days=1)
    w_from = today - timedelta(days=window_days)
    cells = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, 0]))
    worked = defaultdict(lambda: defaultdict(set))
    week0 = today - timedelta(days=(today.weekday() - 5) % 7)          # بداية الأسبوع الحالي (السبت)
    wk_starts = [week0 - timedelta(days=7 * i) for i in range(weeks, 0, -1)]
    wk = {ws.isoformat(): defaultdict(lambda: [0, 0, 0, 0]) for ws in wk_starts}   # [حضر، ما حضرش، ملغي، مرضى جداد]
    first_seen = {}
    d_from = today - timedelta(days=daily_days)
    daily = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, 0]))   # [حضر PT، ما حضرش PT، ملغي PT، أي ميعاد]
    for appts in patients.values():
        first = min(appts, key=lambda a: a["start"])
        if first["status"] not in ("canceled", "cancelled"):
            first_seen[id(appts)] = first
        for a in appts:
            d = a["start"].date()
            doc = a["doctor"]
            st = a["status"]
            dow = (d.weekday() + 1) % 7
            if w_from <= d <= w_to:
                worked[doc][dow].add(d)
            if d_from <= d < today:
                daily[doc][d.isoformat()][3] = 1
                if a["type"].strip() in PT_TYPES:
                    k = 0 if st in ATTENDED else 1 if st in ("no show", "noshow") else 2 if st in ("canceled", "cancelled") else -1
                    if k >= 0:
                        daily[doc][d.isoformat()][k] += 1
            if a["type"].strip() not in PT_TYPES:
                continue
            slot = 0 if st in ATTENDED else 1 if st in ("no show", "noshow") else 2 if st in ("canceled", "cancelled") else 3 if st in ("waiting list", "waiting") else -1
            if slot < 0:
                continue
            if w_from <= d <= w_to:
                cells[doc][f"{dow}-{a['start'].hour}"][slot] += 1
            ws = (d - timedelta(days=(d.weekday() - 5) % 7)).isoformat()
            if ws in wk and slot < 3:
                wk[ws][doc][slot] += 1
    for f in first_seen.values():
        d = f["start"].date()
        ws = (d - timedelta(days=(d.weekday() - 5) % 7)).isoformat()
        if ws in wk:
            wk[ws][f["doctor"]][3] += 1
    return {
        "window_from": w_from.isoformat(), "window_to": w_to.isoformat(),
        "cells": {doc: dict(c) for doc, c in cells.items()},
        "dates": {doc: {str(k): len(v) for k, v in dd.items()} for doc, dd in worked.items()},
        "weeks": [{"start": k, "by_doc": {doc: v for doc, v in wk[k].items()}} for k in sorted(wk)],
        "daily_from": d_from.isoformat(),
        "daily": {doc: dict(v) for doc, v in daily.items()},
    }


def _noinv(today):
    """🧾 خدمة اتعملت من غير فاتورة — من data/audit.json (بيحسبها scraper.sync_steps).
    اللي كان ظاهر واختفى = الفاتورة اتعملت على Medicolize → يفضل 3 أيام بعلامة 🤖 (sys) عشان يتحسب.
    الحالة بتتحفظ في .session (كاش الـ Actions — مش بيترفع على الريبو)."""
    import os as _os, json as _json
    try:
        cur = _json.load(open("data/audit.json", encoding="utf-8")).get("noinv")
    except Exception:
        return []
    if cur is None:
        return []
    fn = _os.path.join(".session", "noinv_seen.json")
    try:
        seen = _json.load(open(fn, encoding="utf-8"))
    except Exception:
        seen = {}
    t = today.isoformat()
    now_ids = {x["id"] for x in cur}
    out = [dict(x) for x in cur]
    keep = {}
    for k, v in seen.items():
        if k in now_ids:
            continue
        v.setdefault("fixed", t)
        if (today - date.fromisoformat(v["fixed"])).days <= 3:
            keep[k] = v
            out.append(dict(v["x"], sys=1, fixed=v["fixed"]))
    for x in cur:
        keep[x["id"]] = {"x": x}
    try:
        _os.makedirs(".session", exist_ok=True)
        _json.dump(keep, open(fn, "w", encoding="utf-8"), ensure_ascii=False)
    except Exception:
        pass
    return out


_HOLI_CACHE = None
def _holidays():
    """أيام القفل من شيت الطلبات (PLANCFG|holidays) — لو الشيت ما ردش: مفيش أيام (زي الأول)."""
    global _HOLI_CACHE
    if _HOLI_CACHE is not None:
        return _HOLI_CACHE
    _HOLI_CACHE = set()
    try:
        import urllib.request, json as _json
        url = "https://script.google.com/macros/s/AKfycbzy1UbUmQmVOLnrgP69vALV_RH8VlejQ5Npo9a9xS1u9Hhz5oRiPKF7GIgSVYAxCp_m/exec?action=getAll&callback=cb"
        raw = urllib.request.urlopen(url, timeout=40).read().decode("utf-8")
        m = _re.search(r"cb\((.*)\)\s*;?\s*$", raw, _re.S)
        v = (_json.loads(m.group(1) if m else raw).get("reasons") or {}).get("PLANCFG|holidays") or "[]"
        _HOLI_CACHE = {str(d)[:10] for d in (_json.loads(v) or [])}
        print(f"🗓️ أيام القفل: {len(_HOLI_CACHE)}")
    except Exception as e:
        print(f"holidays: {str(e)[:120]}")
    return _HOLI_CACHE

DAY_CUTOFF_H = 2   # قبل الساعة دي بعد نص الليل = لسه نفس يوم الشغل

def build_alerts(appointments, now=None, packages=None):
    now = (now or datetime.now(timezone.utc)).astimezone(CAIRO)
    today = (now - timedelta(hours=DAY_CUTOFF_H)).date()   # 🌙 يوم الشغل بيخلص الساعة 2 الفجر (السكرتارية بتشتغل لحد 1 ص)
    last_week = today - timedelta(days=7)

    patients = defaultdict(list)
    patients_all = defaultdict(list)
    day_counts = {today.isoformat(): defaultdict(lambda: defaultdict(int)),
                  last_week.isoformat(): defaultdict(lambda: defaultdict(int))}

    LS_D0 = today - timedelta(days=35)
    LS = {"days": {}, "doc": {}, "hr": {}, "wd": {}}
    for raw in appointments:
        if not isinstance(raw, dict):
            continue
        a = _norm(raw)
        if not a:
            continue
        d = a["start"].date()
        if d.isoformat() in day_counts and a["status"] not in NOT_COUNT:
            day_counts[d.isoformat()][a["doctor"] or "غير محدد"][a["branch"] or "غير محدد"] += 1
        # 🚫 جلسات ضاعت (قرار أمجد 29/12): جلسات العلاج الطبيعي = اتعملت · Cancel · No show + «الغاء مفاجئ» (موعد لوحده) — آخر 35 يوم من غير الجمعة
        if LS_D0 <= d < today and d.weekday() != 4 and a["doctor"].lower() not in SKIP_DOCS and a["doctor"].lower() not in CONF_SP_DOCS and a["branch"]:   # د. آلاء = تغذية مش علاج طبيعي
            ls_i = (0 if a["status"] in ATTENDED else 1 if a["status"] in ("canceled", "cancelled") else 2 if a["status"] in ("no show", "noshow") else -1) \
                if _is_pt(a["type"]) else (3 if (a["type"] or "").strip() in ("الغاء مفاجئ", "إلغاء مفاجئ") else -1)
            if ls_i >= 0:
                br_, ds_ = a["branch"], d.isoformat()
                LS["days"].setdefault(ds_, {}).setdefault(br_, [0, 0, 0, 0])[ls_i] += 1
                if d >= today - timedelta(days=28):
                    hh_ = a["start"].hour
                    for kk_, vv_ in (("doc", a["doctor"] or "غير محدد"), ("hr", "a" if hh_ < 15 else "b" if hh_ < 21 else "c"), ("wd", str(d.weekday()))):
                        LS[kk_].setdefault(br_, {}).setdefault(vv_, [0, 0, 0, 0])[ls_i] += 1
        if not (a["name"] or a["phone"]):
            continue
        k = _pkey(a["name"], a["phone"], a["pid"])
        patients_all[k].append(a)                      # فيها مواعيد طابور المتابعة (دكتور "Follow up")
        if a["doctor"].lower() in SKIP_DOCS:
            continue
        patients[k].append(a)

    # ⏱ وقت الإلغاء الحقيقي: Medicolize بيدينا «آخر تعديل» بس — لو حد كتب ملحوظة بعد الإلغاء الوقت بيتأخر ويبان «مفاجئ» غلط.
    #    فبنسجل أول مزامنة شفنا فيها الميعاد Canceled (المزامنة كل نص ساعة) وناخد الأبدر من الاتنين.
    try:
        import os as _os, json as _json
        fn_c = _os.path.join(".session", "cancel_seen.json")
        try:
            cseen = _json.load(open(fn_c, encoding="utf-8"))
        except Exception:
            cseen = {}
        keep_c, nowi = {}, now.isoformat()
        for v in patients_all.values():
            for a in v:
                if a["status"] not in ("canceled", "cancelled") or not a.get("aid"):
                    continue
                if a["start"].date() < today - timedelta(days=20):
                    continue
                first = cseen.get(a["aid"]) or nowi
                keep_c[a["aid"]] = first
                if a["aid"] in cseen:                          # اتشاف ملغي في مزامنة قبل كده → اتلغى قبلها
                    f_ = _parse_dt(first)
                    if f_ and (not a.get("cancel_at") or f_ < a["cancel_at"]):
                        a["cancel_at"] = f_
        _os.makedirs(".session", exist_ok=True)
        _json.dump(keep_c, open(fn_c, "w", encoding="utf-8"))
    except Exception as e:
        print(f"⚠️ cancel seen: {e}")

    # ── الباقات (من الفواتير) + جهة التحويل + السن ──
    LIVE_TODAY = {"open", "confirmed", "checked in", "checkedin", "in progress", "inprogress", "completed", "delayed"}
    hist_start = min((a["start"].date() for v in patients.values() for a in v), default=today)
    pk_by_pid, ref_by_pid = defaultdict(list), {}
    paid_pk = defaultdict(list)   # 💳 فواتير باقة (فيها جلسات) ودفع فيها مبلغ → يوم الفاتورة (التجديد بيتحسب بيها حتى لو لسه ما حضرش)
    open_pk = defaultdict(list)   # 💳 فاتورة باقة اتفتحت ولسه ما اتدفعش فيها حاجة (pd=0) → يوم الفاتورة (للكارت: «الباقة اتفتحت ولسه ما دفعش»)
    for iid, v in ((packages or {}).get("inv") or {}).items():
        pid = v.get("p")
        if not pid:
            continue
        if v.get("s"):
            try:
                st = datetime.fromisoformat(v["a"].replace("Z", "+00:00")).astimezone(CAIRO).date() if v.get("a") else date.fromisoformat(v["d"])
            except Exception:
                continue
            pk_by_pid[pid].append((st, int(v["s"])))
            if v.get("pd") and v.get("d"):
                try:
                    paid_pk[pid].append(date.fromisoformat(v["d"]))
                except Exception:
                    pass
            elif v.get("pd") == 0 and v.get("d"):
                try:
                    open_pk[pid].append(date.fromisoformat(v["d"]))
                except Exception:
                    pass
        if v.get("r") and (pid not in ref_by_pid or v.get("d", "") > ref_by_pid[pid][0]):
            ref_by_pid[pid] = (v.get("d", ""), v["r"])
    for pid in pk_by_pid:
        pk_by_pid[pid].sort()

    # 🧭 جهة التحويل: المرضى الجداد (أول حضور ليهم) الشهر ده واللي فات — عدد بس لكل فرع ومصدر + كام منهم اشترى باقة (من غير أسامي)
    ref_stats, ref_pts = {}, {}   # ref_pts: أسامي المرضى الجداد لكل جهة (للمدير في مكتبي)
    try:
        m0 = today.replace(day=1)
        pm0 = (m0 - timedelta(days=1)).replace(day=1)
        if hist_start < pm0:
            for appts in patients.values():
                att = [a for a in appts if a["status"] in ATTENDED]
                if not att:
                    continue
                f = min(att, key=lambda a: a["start"])
                fd = f["start"].date()
                if fd < pm0 or min(a["start"].date() for a in appts) < pm0:
                    continue
                src = (ref_by_pid.get(f["pid"]) or ("", ""))[1] or "مش مسجل"
                pk = 1 if any(st >= fd for st, _ in pk_by_pid.get(f["pid"], [])) else 0
                z = ref_stats.setdefault(f["branch"] or "?", {}).setdefault(fd.strftime("%Y-%m"), {}).setdefault(src, [0, 0])
                z[0] += 1
                z[1] += pk
                ref_pts.setdefault(f["branch"] or "?", {}).setdefault(fd.strftime("%Y-%m"), {}).setdefault(src, []).append(
                    [f["pid"], f["name"], fd.isoformat(), pk, f["doctor"]])
    except Exception as e:
        print(f"⚠️ ref_stats: {e}")

    def info(appts):
        pid = appts[0]["pid"]
        bd = next((a["bdate"] for a in appts if a.get("bdate")), "")
        age = None
        try:
            if bd:
                b0 = date.fromisoformat(bd)
                age = today.year - b0.year - ((today.month, today.day) < (b0.month, b0.day))
                if age < 0 or age > 110:
                    age = None
        except Exception:
            age = None
        return {"referral": (ref_by_pid.get(pid) or ("", ""))[1], "age": age}

    dropped = []
    for appts in patients.values():
        att = [a for a in appts if a["status"] in ATTENDED and a["start"].date() <= today]
        if not att:
            continue
        last = max(a["start"] for a in att)
        gap = (today - last.date()).days
        if gap <= DROP_DAYS or gap > LOOKBACK_DAYS:
            continue
        win_start = last.date() - timedelta(days=REGULAR_WINDOW - 1)
        win = [a for a in att if a["start"].date() >= win_start]
        att_days = len({a["start"].date() for a in win})
        if att_days < REGULAR_MIN:
            continue
        # آخر حالة بعد آخر حضور (إلغاء / غياب / انتظار)
        after = sorted([a for a in appts if last.date() < a["start"].date() and a["start"] <= now and a["status"] in MISSED],
                       key=lambda a: a["start"])
        nxt = sorted([a for a in appts if a["start"] > now and a["status"] in BOOKED],
                     key=lambda a: a["start"])
        ref = max(att, key=lambda a: a["start"])
        doctor = Counter(a["doctor"] for a in win).most_common(1)[0][0]
        pt_total, pt_course, course_from = _pt_counts(att)
        dropped.append({
            "name": ref["name"], "phone": ref["phone"], "pid": ref["pid"],
            "doctor": doctor, "branch": ref["branch"],
            "last_attended": last.date().isoformat(), "days_since": gap,
            "attended_days_2w": att_days,
            "pt_total": pt_total, "pt_course": pt_course, "course_from": course_from,
            "last_status": after[-1]["status"].title() if after else "",
            "last_status_date": after[-1]["start"].date().isoformat() if after else "",
            "next_appt": nxt[0]["start"].isoformat() if nxt else "",
            "next_doctor": nxt[0]["doctor"] if nxt else "",
            "next_status": nxt[0]["status"].title() if nxt else "",
            **info(appts),
        })
    dropped.sort(key=lambda x: (x["next_appt"] != "", x["days_since"]))   # الأحدث انقطاعًا فوق

    # ── عندهم ميعاد النهارده (أي حالة) ومالهمش أي ميعاد بعد النهارده بأي حالة ──
    NOT_FUTURE = {"canceled", "cancelled", "no show", "noshow", "note"}
    no_next = []
    stale_final = []   # 🧹 رجع للعلاج وكان مكتوب عنده «منقطع» في التفاصيل (كلمة قديمة) → داليا تمسحها
    for pk_, appts in patients.items():
        allp = patients_all.get(pk_, appts)
        att_all = sorted([a for a in appts if a["status"] in ATTENDED and a["start"].date() <= today], key=lambda a: a["start"])
        last_att = att_all[-1]["start"] if att_all else None
        # «منقطع نهائي» بيتحسب بس لو موعده بعد آخر جلسة حضرها (الموعد هو المرجع مش الكلمة اللي في التفاصيل)
        fin_after = [a for a in allp if _fu_kind(a["type"]) == "final" and a["status"] not in ("canceled", "cancelled")
                     and (last_att is None or a["start"] > last_att)]
        fin_before = [a for a in allp if _fu_kind(a["type"]) == "final" and last_att is not None and a["start"] < last_att]
        pnote_ = next((a.get("pnote") for a in appts if "منقطع" in (a.get("pnote") or "")), "")
        upd = max((a["pupd"] for a in appts if a.get("pupd")), default=None)
        stale_ = bool(fin_before) or (bool(pnote_) and last_att is not None and (upd is None or upd < last_att))
        # 🧹 حضر جلسة النهارده أو آخر 7 أيام وعنده «منقطع» في التفاصيل اتكتب قبل الجلسة دي → الكلمة قديمة
        if pnote_ and last_att is not None and last_att.date() >= today - timedelta(days=7) and (upd is None or upd < last_att) and not fin_after:
            stale_final.append({"pid": appts[0]["pid"], "name": att_all[-1]["name"], "phone": att_all[-1]["phone"], "branch": att_all[-1]["branch"],
                                "doctor": att_all[-1]["doctor"], "last_att": last_att.date().isoformat(), "note": pnote_[:160],
                                "fin_date": fin_before[-1]["start"].date().isoformat() if fin_before else ""})
        today_att = [a for a in appts if a["start"].date() == today]
        if not today_att:
            continue
        # أي خطوة جاية محجوزة (ميعاد / «متابعه» / «منقطع نهائي») — الملغي والـ No Show مش بيتحسبوا
        future = [a for a in allp if a["start"].date() > today and a["status"] not in ("canceled", "cancelled", "no show", "noshow")]
        if future or fin_after:
            continue
        last = max(today_att, key=lambda a: a["start"])
        no_next.append({
            "name": last["name"], "phone": last["phone"], "pid": last["pid"],
            "doctor": last["doctor"], "branch": last["branch"],
            "time": last["start"].isoformat(), "type": last["type"], "status": last["status"].title(),
            "room": next((a["room"] for a in sorted(today_att, key=lambda a: a["start"]) if a.get("room")), ""),
            "stale_final": (fin_before[-1]["start"].date().isoformat() if fin_before else ("في التفاصيل" if stale_ else "")),
            **info(appts),
        })
    no_next.sort(key=lambda x: x["time"], reverse=True)

    # ── بييجي بانتظام ومالوش ميعاد النهارده، بس حاجز بكره/بعده (غالبًا السكرتارية نسيت تحجزله) ──
    WD_AR = ["الاتنين", "التلات", "الأربع", "الخميس", "الجمعة", "السبت", "الحد"]
    def _svc(t):
        t = t or ""
        return _is_pt(t) or "ريكفر" in t or "حجام" in t
    win_from = today - timedelta(days=MISS_WINDOW)
    br_days = defaultdict(lambda: defaultdict(int))      # فرع → يوم → عدد الحضور (عشان نعرف أيام الشغل)
    br_today = defaultdict(int)                          # فرع → مواعيد النهارده
    for v in patients.values():
        for a in v:
            d = a["start"].date()
            if win_from <= d < today and a["status"] in ATTENDED:
                br_days[a["branch"]][d] += 1
            if d == today and a["status"] not in NOT_FUTURE:
                br_today[a["branch"]] += 1
    missing_today = []
    for appts in patients.values():
        if any(a["start"].date() == today for a in appts):
            continue                                     # عنده أي ميعاد النهارده (حتى لو ملغي/Waiting) → مش منسي
        fut = sorted([a for a in appts if today < a["start"].date() <= today + timedelta(days=MISS_NEXT_MAX)
                      and a["status"] not in NOT_FUTURE], key=lambda a: a["start"])
        if not fut:
            continue
        att = [a for a in appts if win_from <= a["start"].date() < today and a["status"] in ATTENDED and _svc(a["type"])]
        if not att:
            continue
        br = Counter(a["branch"] for a in att).most_common(1)[0][0]
        if br_today.get(br, 0) < 5:
            continue                                     # الفرع مش شغال النهارده (إجازة/جمعة)
        work = {d for d, n in br_days[br].items() if n >= 5}
        days = {a["start"].date() for a in att}
        last = max(days)
        if (today - last).days > 4:
            continue
        n_work = len(work) or 1
        daily = len(days) >= MISS_DAILY_MIN and len(days) >= MISS_DAILY_RATIO * n_work
        weekly = (today - timedelta(days=7)) in days and (today - timedelta(days=14)) in days
        # يومين شغل ورا بعض (الخميس ← السبت يتحسبوا ورا بعض لو الجمعة إجازة)
        wl = sorted(work | days)
        runs, cur = [], 0                                 # أطوال فترات الحضور ورا بعض
        for d in wl:
            if d in days:
                cur += 1
            else:
                if cur: runs.append(cur)
                cur = 0
        if cur: runs.append(cur)
        pairs = sum(r - 1 for r in runs if r >= 2)        # عدد مرات "يومين ورا بعض"
        max_run = max(runs or [0])
        runs2 = sum(1 for r in runs if r >= 2)            # كام مرة جه يومين أو أكتر ورا بعض
        consec = max_run >= 3 or runs2 >= 2               # 3 أيام ورا بعض، أو يومين ورا بعض مرتين
        if not (daily or consec):
            continue
        doc = Counter(a["doctor"] for a in att).most_common(1)[0][0]
        hr = Counter(a["start"].hour for a in att).most_common(1)[0][0]
        ref = max(att, key=lambda a: a["start"])
        nx = fut[0]
        missing_today.append({
            "name": ref["name"], "phone": ref["phone"], "pid": ref["pid"],
            "doctor": doc, "branch": br,
            "why": "daily" if daily else "consec" if consec else "weekly",
            "consec_pairs": pairs, "max_run": max_run, "runs2": runs2, "weekly_too": weekly,
            "att_days": len(days), "work_days": len(work), "weekday": WD_AR[today.weekday()],
            "usual_hour": hr, "last_attended": last.isoformat(),
            "next_appt": nx["start"].isoformat(), "next_doctor": nx["doctor"],
            "next_status": nx["status"].title(), "next_type": nx["type"],
            **info(appts),
        })

    # ── محجوز النهارده خدمة، وناقصه خدمة تانية بيعملها معاها (مثلاً علاج طبيعي من غير شوك ويف) ──
    svc_gap = []
    sg_from = today - timedelta(days=SVC_WINDOW)
    for appts in patients.values():
        tday = [a for a in appts if a["start"].date() == today and a["status"] not in NOT_FUTURE and _svc_name(a["type"])]
        if not tday:
            continue
        today_svcs = {_svc_name(a["type"]) for a in tday}
        hist = defaultdict(set)                                     # يوم → الخدمات اللي اتعملت
        for a in appts:
            d = a["start"].date()
            if sg_from <= d < today and a["status"] in ATTENDED and _svc_name(a["type"]):
                hist[d].add(_svc_name(a["type"]))
        if not hist:
            continue
        soon = {_svc_name(a["type"]) for a in appts
                if today < a["start"].date() <= today + timedelta(days=SVC_SOON) and a["status"] not in NOT_FUTURE}
        missing = []
        cands = {x for svs in hist.values() for x in svs} - today_svcs - soon
        for b in sorted(cands):
            rule = SVC_RULES.get(b, {})
            together = [d for d, svs in hist.items() if b in svs and svs & today_svcs]
            if rule.get("with_pt"):
                if "علاج طبيعي" not in today_svcs:
                    continue
                together = [d for d, svs in hist.items() if b in svs and "علاج طبيعي" in svs]
            if not together and not rule.get("any_day"):
                continue                                            # عمرها ما اتعملت مع خدمة النهارده
            bdays = sorted(d for d, svs in hist.items() if b in svs)
            since = (today - bdays[-1]).days
            if rule.get("with_pt"):
                every, why = 0, "with_pt"                           # المفروض مع كل جلسة علاج طبيعي
            elif rule.get("every"):
                every, why = rule["every"], "rule"
                if since < every:
                    continue
            else:
                gaps = [(bdays[i] - bdays[i - 1]).days for i in range(1, len(bdays))]
                every, why = (sorted(gaps)[len(gaps) // 2] if gaps else 0), "pattern"   # بيعملها كل كام يوم (الوسيط)
                if every and since < every:
                    continue                                        # لسه مش ميعادها
                if not every and since < SVC_SINGLE_WAIT:
                    continue                                        # عملها مرة واحدة بس من قريب — مش عارفين نظامها
            missing.append({"svc": b, "times": len(bdays), "together": len(together), "why": why,
                            "last": bdays[-1].isoformat(), "every": every, "days_since": since})
        if not missing:
            continue
        first = min(tday, key=lambda a: a["start"])
        svc_gap.append({
            "name": first["name"], "phone": first["phone"], "pid": first["pid"],
            "doctor": first["doctor"], "branch": first["branch"],
            "time": first["start"].isoformat(), "status": first["status"].title(),
            "today_svcs": sorted(today_svcs), "missing": missing,
            **info(appts),
        })
    svc_gap.sort(key=lambda x: x["time"])

    # ── جه كشف علاج طبيعي في آخر 30 يوم (الداشبورد بيفلتر اللي مش في شيت التثبيتات) ──
    kashf_pending = []
    kp_from = today - timedelta(days=KASHF_PEND_DAYS)
    for appts in patients_all.values():
        ks = [a for a in appts if "كشف" in a["type"] and "تغذ" not in a["type"] and kp_from <= a["start"].date() <= today
              and (a["status"] in ATTENDED or (a["start"].date() == today and a["status"] not in NOT_FUTURE))]
        if not ks:
            continue
        k = max(ks, key=lambda a: a["start"])
        kd = k["start"].date()
        pid = k["pid"]
        after = sorted({a["start"].date() for a in appts if _is_tx(a["type"]) and a["status"] in ATTENDED and kd <= a["start"].date() < today})
        fut = sorted([a for a in appts if _is_tx(a["type"]) and a["start"].date() >= today and a["status"] not in NOT_FUTURE
                      and a["start"] > k["start"]], key=lambda a: a["start"])
        pkg = [p for p in pk_by_pid.get(pid, []) if kd - timedelta(days=3) <= p[0]]
        nx = fut[0] if fut else None
        kashf_pending.append({
            "name": k["name"], "phone": k["phone"], "pid": pid, "doctor": k["doctor"], "branch": k["branch"],
            "kashf_date": k["start"].isoformat(), "days_since": (today - kd).days, "kashf_status": k["status"].title(),
            "sessions_after": len(after), "last_session": after[-1].isoformat() if after else None,
            "next_pt": nx["start"].isoformat() if nx else None, "next_doctor": nx["doctor"] if nx else None,
            "next_status": nx["status"].title() if nx else None,
            "pkg_size": pkg[0][1] if pkg else 0,
            # كل مواعيده (من أسبوع قبل الكشف لحد أي ميعاد جاي) بملحوظاتها
            "appts": [{"start": a["start"].isoformat(), "type": a["type"], "status": a["status"].title(),
                       "doctor": a["doctor"], "note": a.get("note") or ""}
                      for a in sorted(appts, key=lambda a: a["start"], reverse=True)
                      if a["start"].date() >= kd - timedelta(days=7)][:25],
            **info(appts),
        })
    kashf_pending.sort(key=lambda x: x["kashf_date"], reverse=True)

    # ── 🆕 مريض جديد بيضيع: كشف (اتعمل) في آخر 30 يوم وما حضرش ولا جلسة بعده — تنبيه للمدير + مهمة لمسئولة المتابعات ──
    #   nofu  = عدّى أكتر من 3 أيام ومفيش متابعة ولا ميعاد جاي
    #   final = اتقفل «منقطع نهائي» قبل 3 متابعات ومن غير سبب مكتوب
    #   far   = أقرب حاجة محجوزة (متابعة أو جلسة) بعد أكتر من 7 أيام
    _NOISE = _re.compile(r"مش\s*بي?ت?رد|مبيردش|ما\s*بيردش|مش\s*بترد|مغلق|مقفول|منقطع\s*نهائ[يى]|متابع[هة]|[\d:/.\-_،,()]+|ص|م|am|pm", _re.I)
    def _has_reason(n):
        return len(_re.sub(r"\s+", "", _NOISE.sub(" ", n or ""))) >= 4
    kashf_risk = []
    by_pid = {}
    for appts in patients_all.values():
        if appts:
            by_pid[appts[0]["pid"]] = appts
    for x in kashf_pending:
        if x["kashf_status"] != "Completed" or x["sessions_after"] or not (1 <= x["days_since"] <= 30):
            continue
        appts = by_pid.get(x["pid"]) or []
        k0 = x["kashf_date"]
        aft = sorted([a for a in appts if a["start"].isoformat() > k0 and a["status"] not in ("canceled", "cancelled", "note")], key=lambda a: a["start"])
        fus = [a for a in aft if _fu_kind(a["type"])]
        fut = [a for a in aft if a["start"].date() >= today and a["status"] not in NOT_FUTURE
               and (_fu_kind(a["type"]) in ("fu", "inq") or _is_tx(a["type"]))]
        finals = [a for a in fus if _fu_kind(a["type"]) == "final" and a["start"].date() <= today]
        why, det = "", ""
        if finals:
            f0 = finals[0]
            nfu = sum(1 for a in fus if _fu_kind(a["type"]) in ("fu", "inq") and a["start"] < f0["start"] and a["start"].date() <= today)
            if nfu < 3 and not fut and not any(_has_reason(a.get("note")) for a in fus if a["start"] <= f0["start"]):
                why, det = "final", f"اتقفل منقطع نهائي يوم {f0['start'].strftime('%d/%m')} بعد {nfu} متابعه بس ومن غير سبب"
        elif not fut and not fus and x["days_since"] > 3:
            why, det = "nofu", f"عدّى {x['days_since']} يوم ومحدش تابعه — لا متابعة ولا ميعاد"
        elif fut and (fut[0]["start"].date() - today).days > 7:
            n0 = fut[0]
            why, det = "far", f"أقرب حاجة محجوزة «{n0['type']}» يوم {n0['start'].strftime('%d/%m')} (بعد {(n0['start'].date() - today).days} يوم)" + (f" — 📝 {(n0.get('note') or '')[:60]}" if (n0.get("note") or "").strip() else "")
        if why:
            kashf_risk.append({"name": x["name"], "phone": x["phone"], "pid": x["pid"], "doctor": x["doctor"], "branch": x["branch"],
                               "kashf_date": k0, "days_since": x["days_since"], "pkg_size": x.get("pkg_size") or 0, "why": why, "detail": det})

    # ── المتابعات ──
    fu_from = today - timedelta(days=FU_WINDOW)
    fu_return, fu_calls, fu_order, fu_pool = [], [], [], []
    fu_next = {}       # pid → [أقرب متابعة جاية، حالتها]
    calls_today = []   # كل متابعات النهارده (للخطة): الحالة + الملحوظة + أوقات الاتصال
    fu_last = {}       # آخر متابعة (اتعملت أو محجوزة) لكل مريض — مهمة مكالمة قديمة تتقفل لو بعدها متابعة
    calls_hist = []    # متابعات آخر 7 أيام قبل النهارده (للمطابقة مع سجل المكالمات لما تختار يوم قديم في الملخص)
    fu_patients = 0
    for appts in patients_all.values():
        srt = sorted(appts, key=lambda a: a["start"])
        fus = [a for a in srt if _fu_kind(a["type"]) and a["status"] not in ("canceled", "cancelled")]
        svc = lambda a: _is_pt(a["type"]) or "ريكفر" in a["type"] or "حجام" in a["type"]
        att_pt = [a for a in srt if svc(a) and a["status"] in ATTENDED]
        if fus and fus[-1]["start"].date() >= today - timedelta(days=8):
            fu_last[fus[-1]["pid"]] = fus[-1]["start"].date().isoformat()
        # ⚠️ متابعة محجوزة في يوم جاي (للتحذير على كارت «مش داخل نظام المتابعة» لو مفيش متابعة النهارده — قرار أمجد 26/12)
        nfu_ = [x for x in fus if x["start"].date() > today and _fu_kind(x["type"]) in ("fu", "inq") and x.get("pid")]
        if nfu_:
            fu_next[nfu_[0]["pid"]] = [nfu_[0]["start"].date().isoformat(), nfu_[0]["status"]]
        win = [a for a in fus if fu_from <= a["start"].date() <= today and _fu_kind(a["type"]) in ("fu", "inq")]
        # الخطوة: كام متابعه / متابعه انقطاع من بعد آخر جلسة حضرها قبلها
        def step(a):
            last = max([x["start"] for x in att_pt if x["start"] < a["start"]], default=None)
            k = _fu_kind(a["type"])
            return sum(1 for x in fus if _fu_kind(x["type"]) == k and x["start"] <= a["start"] and (last is None or x["start"] > last))
        base = lambda a, extra: {"name": a["name"], "phone": a["phone"], "pid": a["pid"], "doctor": a["doctor"],
                                  "branch": a["branch"], **extra, **info(appts)}
        # البيانات الأساسية للمريض: الفرع والدكتور من آخر جلسة حضرها
        ref = att_pt[-1] if att_pt else (srt[-1] if srt else None)
        def who(a):
            r = ref or a
            return {"doctor": r["doctor"], "branch": r["branch"]}
        if win:
            fu_patients += 1
            last_fu = win[-1]
            fu_pool.append({"pid": last_fu["pid"], **who(last_fu), "first": win[0]["start"].isoformat(),
                            "last": last_fu["start"].isoformat(), "kinds": sorted({_fu_kind(x["type"]) for x in win})})
            came = [a for a in att_pt if a["start"] > win[0]["start"]]
            booked = [a for a in srt if svc(a) and a["start"] > last_fu["start"] and a["status"] not in NOT_FUTURE
                      and a["status"] not in ATTENDED and a["start"].date() >= today]
            if came or booked:
                fr = win[0] if came else last_fu
                rec = base(fr, {"fu_date": fr["start"].isoformat(), "fu_kind": _fu_kind(fr["type"]), "fu_step": step(fr),
                                "fu_type": fr["type"], "fu_count": len(win),
                                "state": "came" if came else "booked",
                                "ret_date": (came[0] if came else booked[0])["start"].isoformat(),
                                "ret_doctor": (came[0] if came else booked[0])["doctor"],
                                "ret_status": (came[0] if came else booked[0])["status"].title(),
                                "ret_by": (came[0] if came else booked[0]).get("by") or "",
                                "fu_by": fr.get("by") or "",
                                "fu_note": (fr.get("note") or "")[:200]})
                rec.update(who(fr))
                fu_return.append(rec)
        # الاتصالات: كل متابعة في الفترة
        for a in win:
            note = a.get("note") or ""
            times = _note_times(note)
            cb = bool(_CALLBACK.search(note))
            unr = bool(_UNREACH.search(note))
            reached = bool(_REACHED.search(note))
            if not note.strip():
                verdict = "no_note"
            elif cb:
                later = [x for x in srt if x["start"] > a["start"] and x["status"] not in ("canceled", "cancelled")]
                verdict = "callback_ok" if later else "callback_unbooked"
            elif unr and len(times) < 3:
                verdict = "few_calls"
            elif not unr and not reached and len(times) < 3:
                verdict = "unclear"
            else:
                verdict = "ok"
            if today - timedelta(days=7) <= a["start"].date() < today and a["status"] not in ("canceled", "cancelled"):
                calls_hist.append({"d": a["start"].date().isoformat(), "pid": a["pid"], "name": a["name"], "phone": a["phone"], "branch": a["branch"],
                                   "time": a["start"].isoformat(), "type": a["type"], "note": note[:300], "by": a.get("by") or ""})
            if a["start"].date() == today:
                # اللي اتعمل مع المريض على السيستم: رجع / حجز ميعاد بعد المتابعة؟
                nb = sorted([x for x in srt if x["start"] > a["start"] and x["doctor"].lower() not in SKIP_DOCS
                             and x["status"] not in ("canceled", "cancelled", "no show", "noshow", "note", "waiting list", "waiting")
                             and not _fu_kind(x["type"])], key=lambda x: x["start"])
                # «منقطع نهائي» في نفس اليوم بيتحسب حتى لو ساعته قبل ساعة المتابعة (بيتحجز في أي خانة فاضية)
                nf = sorted([x for x in srt if x is not a and (x["start"] > a["start"] or (_fu_kind(x["type"]) == "final" and x["start"].date() >= a["start"].date()))
                             and x["status"] not in ("canceled", "cancelled", "no show", "noshow")],
                            key=lambda x: x["start"])   # أي خطوة جاية محجوزة (متابعة تانية / منقطع نهائي / ميعاد)
                # مكتوب إنه طلب نكلمه بعد فترة («نكلمه بعد فترة / بعد شهر ...») → مقبول يتحجز بعد كده · غير كده ما ردش = خلال يومين شغل
                # مكتوب إنه مأجّل لفترة («مشغولين فترة» / «موقف شوية» / «بعد أسبوعين» ...) = طلب تأجيل مقبول
                later_ok = bool(_re.search(r"فتر[هة]|شوي[هة]|مد[هة]", note)) or bool(_PERIOD_RE.search(note))
                unreach_ = (unr or len(times) >= 2) and not reached and not cb and not later_ok
                # بعد يومين شغل (الجمعة إجازة): سبت/اتنين/أربع أو حد/تلات/خميس — الخميس → الحد · الأربع → السبت
                lim_, wd_ = today, 0
                while wd_ < 2:
                    lim_ += timedelta(days=1)
                    if lim_.weekday() != 4:
                        wd_ += 1
                fu_ok_date = bool(nf) and nf[0]["start"].date() <= lim_
                # تأجيل المتابعة الجاية لبعد يومين شغل مقبول بس لو الفترة المطلوبة مكتوبة («بعد أسبوعين» / «الخميس» / «بعد العيد» / تاريخ ...) أو سفر / مش عايز نكلمه
                # ⏸ اتأجلت لفترة: المتابعة الجاية بعد أكتر من يومين شغل (المريض طلب كده) — بتتحسب اتعملت بس في مجموعة لوحدها
                postp = bool(nf) and not fu_ok_date and not nb
                # 🔢 ترتيب المتابعة: 3 متابعه ← 3 متابعه انقطاع (يوم بعد يوم) ← منقطع نهائي — الاستثناء: سفر / مش عايز نكلمه
                exc_ = bool(_FU_EXC_RE.search(note))
                k_, st_ = _fu_kind(a["type"]), step(a)
                lbl_ = {"fu": "متابعه", "inq": "متابعه انقطاع", "final": "منقطع نهائي"}
                seq_ = []
                if st_ > 3:
                    seq_.append(f"دي {lbl_.get(k_, '')} رقم {st_} (المفروض 3 بس)")
                last_att = max([x["start"] for x in att_pt if x["start"] < a["start"]], default=None)
                if k_ == "inq" and st_ == 1:
                    nfu_ = sum(1 for x in fus if _fu_kind(x["type"]) == "fu" and x["start"] < a["start"] and (last_att is None or x["start"] > last_att))
                    if nfu_ < 3 and not exc_:
                        seq_.append(f"دخل متابعه انقطاع بعد {nfu_} متابعه بس (المفروض 3)")
                if k_ == "inq" and st_ > 1:
                    pv_ = [x for x in fus if _fu_kind(x["type"]) == "inq" and x["start"] < a["start"]]
                    if pv_:
                        d0_, d1_ = pv_[-1]["start"].date(), a["start"].date(); g_ = (d1_ - d0_).days
                        fri_ = any((d0_ + timedelta(days=j)).weekday() == 4 for j in range(1, g_))
                        pn_ = pv_[-1].get("note") or ""
                        if g_ > 2 and not (fri_ and g_ == 3) and not _CALLBACK.search(pn_) and not _re.search(r"فتر[هة]|شوي[هة]|مد[هة]", pn_) and not _PERIOD_RE.search(pn_):
                            seq_.append(f"متابعه انقطاع {st_} بعد {g_} أيام من اللي قبلها (المفروض يوم بعد يوم)")
                exp_ = ("fu" if st_ < 3 else "inq") if k_ == "fu" else ("inq" if st_ < 3 else "final")
                if nf and not nb and not exc_:
                    nk_ = _fu_kind(nf[0]["type"])
                    if nk_ and nk_ != exp_:
                        seq_.append(f"الخطوة الجاية اتحجزت «{nf[0]['type']}» والمفروض «{lbl_[exp_]}»")
                if k_ == "inq" and st_ >= 3 and not nf and not nb and not exc_:
                    seq_.append("خلص 3 متابعه انقطاع — لازم يتحجز «منقطع نهائي»")
                res = ("حجز: " + nb[0]["type"] + " يوم " + nb[0]["start"].strftime("%d/%m") + " " + nb[0]["start"].strftime("%H:%M")
                       + " مع " + nb[0]["doctor"] + " (" + nb[0]["status"].title() + ")") if nb else ""
                calls_today.append({"pid": a["pid"], "name": a["name"], "phone": a["phone"], "doctor": a["doctor"], "branch": a["branch"],
                                    "time": a["start"].isoformat(), "type": a["type"], "step": step(a), "status": a["status"].title(),
                                    "note": note[:300], "times": times, "verdict": verdict, "reached": reached or cb, "result": res,
                                    "next_fu": (nf[0]["type"] + " يوم " + nf[0]["start"].strftime("%d/%m")) if nf else "",
                                    "next_late": bool(nf) and unreach_ and not fu_ok_date,
                                    "postp": postp, "seq": seq_,
                                    # تمت: (1) المريض حجز ميعاد بعد المتابعة، أو (2) ملحوظة باللي حصل (أو اتصالين بوقتهم) + الخطوة الجاية محجوزة
                                    #       (متابعة تانية / منقطع نهائي) — «هيتوقف شوية» مش عذر، لازم يتحجز ميعاد نتابعه فيه
                                    #       ما ردش / مش عارفين نوصله → المتابعة الجاية لازم تبقى خلال يومين (بعد بكره، ولو جمعة اليوم اللي بعده)
                                    "done": bool(nb) or ((a["status"] in ATTENDED and bool(note.strip()) or len(times) >= 2) and (bool(nf) or exc_) and (not unreach_ or fu_ok_date or exc_) and not seq_)})   # سفر / مش عايز نكلمه = تتقفل من غير خطوة جاية
            if verdict in ("ok", "callback_ok"):
                continue
            rec = base(a, {"date": a["start"].isoformat(), "kind": _fu_kind(a["type"]), "step": step(a), "type": a["type"],
                           "status": a["status"].title(), "note": note, "times": times, "verdict": verdict,
                           "is_today": a["start"].date() == today})
            rec.update(who(a))
            fu_calls.append(rec)
        # الترتيب
        # (أ) 3 متابعه انقطاع وخلاص — ومفيش منقطع نهائي ولا رجوع
        inqs = [a for a in fus if _fu_kind(a["type"]) == "inq"]
        if inqs:
            li = inqs[-1]
            if step(li) >= 3 and fu_from <= li["start"].date() < today:
                after = [x for x in srt if x["start"] > li["start"] and x["status"] not in ("canceled", "cancelled")]
                if not after:
                    rec = base(li, {"date": li["start"].isoformat(), "issue": "no_final", "kind": "inq", "step": step(li),
                                    "detail": "خلص 3 متابعه انقطاع ومتحجزلوش منقطع نهائي"})
                    rec.update(who(li)); fu_order.append(rec)
        # (ب) متابعه انقطاع مش يوم بعد يوم
        seq = [a for a in fus if _fu_kind(a["type"]) == "inq" and fu_from <= a["start"].date() <= today]
        for i in range(1, len(seq)):
            if step(seq[i]) <= 1:
                continue
            d0, d1 = seq[i - 1]["start"].date(), seq[i]["start"].date()
            gap = (d1 - d0).days
            fri = any((d0 + timedelta(days=k)).weekday() == 4 for k in range(1, gap))
            if gap != 2 and not (fri and gap == 3):
                rec = base(seq[i], {"date": seq[i]["start"].isoformat(), "issue": "gap", "kind": "inq", "step": step(seq[i]),
                                    "detail": f"متابعه انقطاع {step(seq[i])} بعد {gap} {'يوم' if gap in (1,) or gap >= 11 else 'أيام'} من اللي قبلها (المفروض يوم بعد يوم)"})
                rec.update(who(seq[i])); fu_order.append(rec)
        # (ج) أكتر من 3 متابعه أو 3 متابعه انقطاع
        for k, lbl in (("fu", "متابعه"), ("inq", "متابعه انقطاع")):
            ks = [a for a in fus if _fu_kind(a["type"]) == k and fu_from <= a["start"].date() <= today]
            if ks and step(ks[-1]) > 3:
                rec = base(ks[-1], {"date": ks[-1]["start"].isoformat(), "issue": "too_many", "kind": k, "step": step(ks[-1]),
                                    "detail": f"اتحجزله {lbl} رقم {step(ks[-1])} (المفروض 3 بس)"})
                rec.update(who(ks[-1])); fu_order.append(rec)
        # (د) متابعه انقطاع من غير ما يخلص 3 متابعه
        if inqs:
            first_inq = [a for a in inqs if step(a) == 1 and fu_from <= a["start"].date() <= today]
            for a in first_inq:
                last = max([x["start"] for x in att_pt if x["start"] < a["start"]], default=None)
                nfu = sum(1 for x in fus if _fu_kind(x["type"]) == "fu" and x["start"] < a["start"] and (last is None or x["start"] > last))
                if nfu < 3:
                    rec = base(a, {"date": a["start"].isoformat(), "issue": "early_inq", "kind": "inq", "step": 1,
                                   "detail": f"اتحجز متابعه انقطاع بعد {nfu} متابعه بس (المفروض 3)"})
                    rec.update(who(a)); fu_order.append(rec)
        # (هـ) ما جاش ومتحجزلوش متابعة
        ns = [a for a in srt if svc(a) and a["status"] in ("no show", "noshow") and fu_from <= a["start"].date() < today]
        if ns:
            n0 = ns[-1]
            after = [x for x in srt if x["start"] > n0["start"] and x["status"] not in ("canceled", "cancelled")]
            if not after and (today - n0["start"].date()).days >= 1:
                rec = base(n0, {"date": n0["start"].isoformat(), "issue": "no_followup", "kind": "", "step": 0,
                                "detail": "ما جاش ومتحجزلوش متابعه ولا أي ميعاد بعدها"})
                fu_order.append(rec)
    fu_calls.sort(key=lambda x: x["date"], reverse=True)
    fu_order.sort(key=lambda x: x["date"], reverse=True)
    fu_return.sort(key=lambda x: x["ret_date"], reverse=True)
    followups = {"window": FU_WINDOW, "patients": fu_patients, "returned": fu_return, "calls": fu_calls, "order": fu_order, "pool": fu_pool, "next": fu_next}

    # ── اعتذار مفاجئ (أقل من 3 ساعات قبل الميعاد) / No Show — وعمل كده قبل كده ولا لأ ──
    SUDDEN = lambda t: bool(_re.search(r"(?:الغاء|إلغاء|اعتذار)\s*مفاجئ", t or ""))
    sudden = []
    sd_from = today - timedelta(days=SUDDEN_WINDOW)
    for appts in patients_all.values():
        srt = sorted(appts, key=lambda a: a["start"])
        marks = [a for a in srt if SUDDEN(a["type"])]
        events = []
        for a in srt:
            d = a["start"].date()
            if not (sd_from <= d <= today) or not (_svc_name(a["type"]) or SUDDEN(a["type"])):
                continue
            if SUDDEN(a["type"]):
                continue                                   # ده التسجيل نفسه — بنربطه بالحدث تحت
            st = a["status"]
            if st in ("no show", "noshow"):
                events.append((a, "noshow", None))
            elif st in ("canceled", "cancelled") and a.get("cancel_at"):
                hrs = (a["start"] - a["cancel_at"]).total_seconds() / 3600
                # وقت الإلغاء جاي من "آخر تعديل" على الميعاد — لو بعد الميعاد يبقى غالبًا تعديل تاني (زي ملحوظة اتصال) مش الإلغاء
                if 0 <= hrs < SUDDEN_HOURS:
                    events.append((a, "late", round(hrs, 1)))
        # ميعاد نوعه "الغاء مفاجئ" من غير ما نلاقي الإلغاء نفسه (لو خانة وقت الإلغاء مش موجودة)
        for mk in marks:
            d = mk["start"].date()
            if sd_from <= d <= today and not any(e[0]["start"].date() == d for e in events):
                events.append((mk, "late", None))
        for a, kind, hrs in events:
            d = a["start"].date()
            prior = [m for m in marks if m["start"].date() < d]
            prior_ns = [x for x in srt if x["start"] < a["start"] and x["status"] in ("no show", "noshow")
                        and x["start"].date() >= d - timedelta(days=180) and _svc_name(x["type"])]
            recorded = any(m["start"].date() == d for m in marks)
            sudden.append({
                "name": a["name"], "phone": a["phone"], "pid": a["pid"], "doctor": a["doctor"], "branch": a["branch"],
                "date": a["start"].isoformat(), "type": a["type"], "kind": kind, "hours_before": hrs,
                "cancel_at": a["cancel_at"].isoformat() if a.get("cancel_at") else None,
                "note": " · ".join(t for t in ((a.get("reason") and "سبب الإلغاء: " + a["reason"]), a.get("note")) if t),
                "prior_sudden": [m["start"].date().isoformat() for m in prior][-10:],
                "prior_noshow": len(prior_ns),
                "recorded": recorded,
                # الإجراء: الموعد اتسمّى "الغاء مفاجئ" (بأي حالة: Canceled / No Show / Completed)
                "converted": recorded,
                **info(appts),
            })
    sudden.sort(key=lambda x: x["date"], reverse=True)
    missing_today.sort(key=lambda x: (-x["consec_pairs"], x["usual_hour"], x["name"]))   # الأقوى (يومين ورا بعض أكتر) فوق

    try:   # 🔢 حالة الباقة من خطوات Medicolize (scraper.sync_steps → audit.json «pkst»)
        import json as _jp
        PKST = (_jp.load(open("data/audit.json", encoding="utf-8")).get("pkst") or {})
    except Exception:
        PKST = {}
    PKG_MISM = {}   # ⚠️ عدد الكومبليت (خطوات الباقة) مش مطابق لعدد مواعيد العلاج الطبيعي اللي حضرها (أي فرق) → «أخطاء الكومبليت»
    def pkg_state(appts, upto_incl=False):
        """حالة الباقة الحالية: حجمها، رقمها، اتحضر منها كام، وبدأت إمتى. upto_incl = نحسب حضور النهارده كمان.
        🔢 (قرار د. أمجد 17/12، واتعدل 26/12) رقم الجلسة = الحضور الفعلي = عدد مواعيد «جلسة علاج طبيعي» اللي حضرها
        (جلستين في يوم = 2، مش عدد الأيام — حفيظة 24/12) من يوم فاتورة الباقة —
        مش من خطوات الكومبليت (بيبقى فيها أخطاء: خطوات بتتقفل من غير حضور / بتتأخر / خطوة النهارده كانت بتتعد مرتين).
        الخطوات بتتستخدم بس لما الحضور ما يقدرش يحسب: مفيش فاتورة باقة، أو الفاتورة أقدم من الداتا اللي عندنا."""
        days = sorted(a["start"].date() for a in appts            # كل موعد حضره = جلسة (مش set بالأيام)
                      if (a["start"].date() <= today if upto_incl else a["start"].date() < today)
                      and _is_pt(a["type"]) and a["status"] in ATTENDED)
        pid = appts[0]["pid"]
        ks = PKST.get(pid)
        ks_ok = bool(ks and ks[5] and ks[0] >= 2 and ks[1] >= 1 and ks[2])
        def steps_state():
            last_ = date.fromisoformat(ks[2])
            done_ = min(ks[0], ks[1] + sum(1 for d in days if d > last_))
            return {"src": "steps", "size": ks[0], "pkg_no": ks[4], "done": done_, "start": ks[3] or (days[0].isoformat() if days else today.isoformat()),
                    "total": len(days), "first": days[0].isoformat() if days else (ks[3] or today.isoformat()),
                    "approx": False, "last": days[-1] if days else None}
        pks = [p for p in pk_by_pid.get(pid, []) if p[0] <= today]
        if pks:
            st, size = pks[-1]
            done = sum(1 for d in days if d >= st)
            old = st < hist_start + timedelta(days=3)   # الفاتورة أقدم من الداتا → الحضور ناقص
            if old and ks_ok:
                try:
                    return steps_state()
                except Exception:
                    pass
            # الباقة اللي خطواتها خلصت (مقفولة) بتتراجع برضه لو آخر خطوة آخر 14 يوم ونفس الباقة (أول خطوة قريبة من يوم الفاتورة) — حفيظة 24/12
            ks_end = bool(ks and not ks[5] and ks[0] >= 2 and ks[1] >= 1 and ks[2] and ks[3]
                          and ks[2] >= (today - timedelta(days=14)).isoformat()
                          and abs((date.fromisoformat(ks[3]) - st).days) <= 3)
            if (ks_ok or ks_end) and not upto_incl and pid not in PKG_MISM:
                try:
                    # 🔍 أي فرق (ولو جلسة واحدة) بين عدد الكومبليت (خطوات Completed) وعدد مواعيد العلاج الطبيعي اللي حضرها — قرار أمجد 26/12
                    #   مواعيد النهارده: الكومبليت ممكن يكون لسه ما اتعملش أو اتعمل → أي رقم بين الحضور قبل النهارده وبعد النهارده = مظبوط
                    sd = ks[1]
                    done_t = done + sum(1 for a in appts if a["start"].date() == today and _is_pt(a["type"]) and a["status"] in ATTENDED)
                    if not (done <= sd <= done_t):
                        PKG_MISM[pid] = {"name": appts[0].get("name", ""), "branch": appts[0].get("branch", ""), "steps": sd, "size_s": ks[0],
                                         "att": done, "size": size, "inv": st.isoformat(), "last_step": ks[2]}
                except Exception:
                    pass
            return {"src": "inv", "size": size, "pkg_no": len(pks), "done": done, "start": st.isoformat(),
                    "total": len(days), "first": days[0].isoformat() if days else st.isoformat(),
                    "approx": old, "last": days[-1] if days else None}
        if ks_ok:
            try:
                return steps_state()
            except Exception:
                pass
        total = len(days)
        return {"src": "est", "size": CYCLE, "pkg_no": total // CYCLE + 1, "done": total % CYCLE,
                "start": "", "total": total, "first": days[0].isoformat() if days else today.isoformat(),
                "approx": bool(days) and days[0] <= hist_start + timedelta(days=7), "last": days[-1] if days else None,
                "est_full": total > 0 and total % CYCLE == 0}

    # ── أداء الدكاترة: التجديد · الوقوف بدري (أول 3 جلسات) · الكشف ← باقة ──
    RENEW_GAPS = []
    PKG_END = []   # 🔁 كل باقة خلصت آخر 90 يوم: اتحجز تقييم الجلسة الأخيرة؟ حضره؟ جدد فعلاً (حضر جلسة بعدها)؟
    def doc_perf(rule='share', month=None):   # «نصيب كل دكتور» (د. أمجد 2/12): المريض بيتقسم على كل اللي اشتغلوا معاه على قد جلساتهم — التجديد/الوقوف على آخر 3 جلسات
        P_FROM = today - timedelta(days=PERF_DAYS)
        # 🗓️ month=(أول الشهر، آخره): الاستكمال والوقوف بدري والتزام المرضى في الشهر ده · التجديد والكشف والتقييم للي حصل الشهر اللي قبله (عشان ياخد وقته)
        RW0, RW1, MT0, MT1, EX0, EX1, DR0, DR1 = P_FROM, today - timedelta(days=RENEW_WAIT), P_FROM, today, P_FROM, today - timedelta(days=30), P_FROM, today - timedelta(days=DROP_WAIT)
        if month:   # فترة (من، لحد): الاستكمال والتزام المرضى فيها · التجديد والوقوف بدري والكشف والتقييم للي لحق ياخد وقته
            _m0, _m1 = month
            RW0, RW1, MT0, MT1 = _m0, min(_m1, today - timedelta(days=RENEW_WAIT)), _m0, _m1 + timedelta(days=1)
            EX0, EX1, DR0, DR1 = _m0, min(_m1, today - timedelta(days=30)), _m0, min(_m1, today - timedelta(days=DROP_WAIT))
        out = defaultdict(lambda: {"branch": Counter(), "renew": [0, 0], "drop": [0, 0, 0, 0, 0], "kashf": [0, 0], "rl": [], "dl": [],
                                   "cp": [0.0, 0.0], "mt": [0, 0], "ex": [0, 0, 0, 0], "ev": [0, 0, 0], "xl": [], "vl": [], "cl": [], "ml": [],
                                   "bb": defaultdict(lambda: {"renew": [0, 0], "drop": [0, 0], "kashf": [0, 0]})})   # bb = لكل فرع (دكتور بيشتغل في الفرعين)
        DOC_MIN = 0.40   # المريض يتحسب كامل لأي دكتور عمل 40% أو أكتر من جلساته في الباقة/الكورس — أقل من كده ما يتحسبش عليه

        # 🧪 قاعدة تانية للمقارنة (د. أمجد 2/12): المريض بتاع الدكتور لو في أيام شغل الدكتور، 80% أو أكتر من جلساته كانت معاه (3 جلسات على الأقل في أيامه)
        WD = {}
        if rule == 'days80':
            wk = defaultdict(Counter)
            for _pk, _ap in patients.items():
                for _a in _ap:
                    if _a["status"] in ATTENDED and _is_pt(_a["type"]) and P_FROM <= _a["start"].date() < today:
                        wk[_a["doctor"]][_a["start"].weekday()] += 1
            for _d, _c in wk.items():
                _mx = max(_c.values())
                WD[_d] = {w for w, n in _c.items() if n >= max(3, 0.3 * _mx)}   # أيام الأسبوع اللي بيشتغل فيها فعلاً

        def docs40(day_list, byday, last3=None):
            if rule == 'share':
                base = list(last3) if last3 else list(day_list)
                cnt_ = Counter(byday[d]["doctor"] for d in base)
                return [(d_, k_, len(base)) for d_, k_ in cnt_.items() if k_]
            if rule == 'days80':
                end_docs = {byday[d]["doctor"] for d in last3} if last3 else None
                out_ = []
                for d_ in {byday[d]["doctor"] for d in day_list}:
                    on = [d for d in day_list if d.weekday() in WD.get(d_, set())]
                    k_ = sum(1 for d in on if byday[d]["doctor"] == d_)
                    if len(on) >= 3 and k_ / len(on) >= 0.8 and (end_docs is None or d_ in end_docs):
                        out_.append((d_, k_, len(on)))
                return out_
            """[(الدكتور، جلساته، من كام)] لكل دكتور عمل ≥40% من الجلسات دي
            last3: لو اتبعتت → لازم كمان يكون عمل جلسة على الأقل من آخر 3 (اللي معاه في الآخر هو اللي بيأثر في قرار التجديد / الوقوف)"""
            cnt = Counter(byday[d]["doctor"] for d in day_list)
            n = sum(cnt.values())
            end_docs = {byday[d]["doctor"] for d in last3} if last3 else None
            return [(d_, k_, n) for d_, k_ in cnt.items() if n and k_ / n >= DOC_MIN and (end_docs is None or d_ in end_docs)]

        for pk_k_, appts in patients.items():
            att = sorted([a for a in appts if a["status"] in ATTENDED and a["start"].date() < today and _is_pt(a["type"])],
                         key=lambda a: a["start"])
            byday = _by_session(att)   # كل موعد = جلسة (جلستين في يوم = 2)
            days = sorted(byday)
            pid = appts[0]["pid"]
            future = any(a["start"].date() >= today and a["status"] not in NOT_FUTURE for a in appts)
            nx_a = min((a for a in appts if a["start"].date() >= today and a["status"] not in NOT_FUTURE), key=lambda a: a["start"], default=None)
            # تفاصيل المريض للقوايم: [جلسات حضرها كلها، آخر جلسة، مع مين، الميعاد الجاي، مع مين، نوعه]
            pinfo = [len(days), days[-1].isoformat() if days else "", byday[days[-1]]["doctor"] if days else "",
                     nx_a["start"].isoformat()[:16] if nx_a else "", nx_a["doctor"] if nx_a else "", nx_a["type"] if nx_a else ""]
            # 1) التجديد: كل باقة خلصت (من الفاتورة أو كل 12) — جدد لو حضر جلسة بعدها في خلال 60 يوم
            pks = sorted(p for p in pk_by_pid.get(pid, []) if p[0] < today)
            segs = []
            if pks:
                for i, (st, size) in enumerate(pks):
                    nxt = pks[i + 1][0] if i + 1 < len(pks) else None
                    segs.append((size, [d for d in days if d >= st and (nxt is None or d < nxt)], st < hist_start + timedelta(days=3)))
            else:
                for i in range(0, len(days), CYCLE):
                    segs.append((CYCLE, days[i:i + CYCLE], i == 0 and days[0] <= hist_start + timedelta(days=7)))
            for size, sd, approx in segs:
                if approx or len(sd) < size:
                    continue
                end = sd[size - 1]
                if not (RW0 <= end <= RW1):
                    continue
                nx = [d for d in days if d > end]
                RENEW_GAPS.append((nx[0] - end).days if nx else None)
                g3 = sd[max(0, size - 3)]
                rn_ = any(end < d <= end + timedelta(days=60) for d in days) or (future and not any(d > end for d in days)) \
                      or any(g3 <= d <= end + timedelta(days=60) for d in paid_pk.get(pid, []))   # أو اتفتحتله باقة جديدة ودفع فيها
                for doc, k_, n_ in docs40(sd[:size], byday, last3=sd[max(0, size - 3):size]):
                    o = out[doc]; o["branch"][byday[sd[0]]["branch"]] += 1
                    wt_ = (k_ / n_ if rule == 'share' else 1)
                    o["renew"][0] += wt_
                    if rn_:
                        o["renew"][1] += wt_
                    bb_ = o["bb"][byday[sd[0]]["branch"]]["renew"]; bb_[0] += wt_; bb_[1] += wt_ if rn_ else 0
                    o["rl"].append([pid, byday[sd[0]]["name"], end.isoformat(), size, 1 if rn_ else 0] + pinfo + [byday[sd[0]]["branch"], f"{k_} من {n_}"])   # مين خلّص باقة معاه — وجدد ولا لأ
            # 1أ+) للملخص: باقة خلصت آخر 90 يوم → تقييم الجلسة الأخيرة + التجديد الفعلي (في الحسبة الأساسية بس — مش حسبة كل شهر، وإلا بتتكرر 3 مرات)
            for size, sd, approx in ([] if month else segs):
                if approx or len(sd) < size:
                    continue
                end = sd[size - 1]
                if not (today - timedelta(days=90) <= end <= today):
                    continue
                evs = sorted([a for a in appts if (a["type"] or "").strip() in EVAL_TYPES and end - timedelta(days=7) <= a["start"].date() <= end + timedelta(days=45)
                              and a["status"] not in ("canceled", "cancelled")], key=lambda a: a["start"])
                ev_att = [a for a in evs if a["status"] in ATTENDED]
                nxd = [d for d in days if d > end]
                g3_ = sd[max(0, size - 3)]
                pp_ = sorted(d for d in paid_pk.get(pid, []) if g3_ <= d <= end + timedelta(days=60))   # باقة جديدة مدفوعة (اتفتحت من آخر 3 جلسات أو بعدها)
                rnd_ = min([x for x in ([nxd[0]] if nxd and (nxd[0] - end).days <= 60 else []) + pp_[:1]], default=None)
                PKG_END.append([pid, byday[sd[0]]["name"], byday[sd[size - 1]]["branch"], end.isoformat(), size, byday[sd[size - 1]]["doctor"],
                                evs[0]["start"].date().isoformat() if evs else "", ev_att[0]["start"].date().isoformat() if ev_att else "",
                                rnd_.isoformat() if rnd_ else "",
                                nx_a["start"].isoformat()[:16] if nx_a else "",
                                (sd[size - 2] if size >= 2 else sd[0]).isoformat(),
                                1 if (pp_ and rnd_ == pp_[0]) else 0,
                                next((a["start"].isoformat()[:16] for a in sorted(patients_all.get(pk_k_, appts), key=lambda a: a["start"])
                                      if "متابع" in (a["type"] or "") and "انقطاع" not in (a["type"] or "") and "تغذ" not in (a["type"] or "") and a["start"].date() > end - timedelta(days=3)
                                      and a["start"].date() <= end + timedelta(days=45) and a["status"] not in ("canceled", "cancelled")), ""),
                                next((a["start"].isoformat()[:16] for a in evs if a["start"].date() >= today and a["status"] not in NOT_FUTURE), "")])   # [13] تقييم محجوز جاي   # [12] أول «متابعه» بعد الباقة (لـ «هيفكر»)   # [11] جدد بفاتورة باقة مدفوعة (مش بحضور)   # [10] يوم الجلسة قبل الأخيرة — التقييم «في وقته» من اليوم ده
            # 1ب) استكمال الباقة: بدأت مع الدكتور ده ووصلت لآخرها؟ (كمّل = 1 · وقف بعد جلسة 3 = ½ · وقف في أول 3 = 0) · باقة 12 وزنها ضعف الـ6
            for size, sd, approx in segs:
                if approx or not sd:
                    continue
                st0 = sd[0]
                if not month and not (P_FROM <= st0 <= today - timedelta(days=int(size * 3.5))):
                    continue
                done_ = len(sd) >= size
                live_ = not done_ and (future or (today - sd[-1]).days < 14) and not any(d > sd[-1] and d not in sd for d in days)
                if live_:
                    continue                                    # لسه مكمّل — ما يتحسبش
                if month and not (month[0] <= (sd[size - 1] if done_ else sd[-1]) <= month[1]):
                    continue                                    # الشهر: الباقات اللي خلصت / وقفت فيه
                sc_ = 1.0 if done_ else (0.0 if len(sd) <= 3 else 0.5)
                w_ = 2.0 if size >= 12 else 1.0
                # كمّل → كل اللي عمل ≥40% ياخد حقه · وقف → على اللي عمل ≥40% وكان معاه في آخر 3 جلسات قبل ما يقف
                for doc, k_, n_ in (docs40(sd[:size], byday) if done_ else docs40(sd, byday, last3=sd[-3:])):
                    wt_ = (k_ / n_ if rule == 'share' else 1)
                    oc = out[doc]; oc["cp"][0] += sc_ * w_ * wt_; oc["cp"][1] += w_ * wt_
                    oc["cl"].append([pid, byday[st0]["name"], st0.isoformat(), size, len(sd), sc_] + pinfo + [byday[st0]["branch"], f"{k_} من {n_}"])   # مين اتعالج معاه في الباقة — كمّل ولا وقف
                    bc_ = oc["bb"][byday[st0]["branch"]]; bc_.setdefault("cp", [0.0, 0.0]); bc_["cp"][0] += sc_ * w_; bc_["cp"][1] += w_
            # 1ج) التزام المرضى: مواعيد جلسات الدكتور اللي فاتت — حضر ولا No Show / إلغاء مفاجئ
            for a in appts:
                d_ = a["start"].date()
                if not (MT0 <= d_ < MT1) or not _is_pt(a["type"]) and "مفاجئ" not in (a["type"] or ""):
                    continue
                om = out[a["doctor"]]["mt"]
                if a["status"] in ATTENDED:
                    om[0] += 1
                elif a["status"] in ("no show", "noshow") or "مفاجئ" in (a["type"] or ""):
                    om[1] += 1
                    out[a["doctor"]]["ml"].append([pid, a["name"], d_.isoformat(), "مفاجئ" if "مفاجئ" in (a["type"] or "") else "No Show", a["branch"]])
            # 1د) بعد الكشف / بعد التقييم (للدكاترة اللي بيكشفوا ويقيّموا): المريض حضر كام جلسة بعدها · بدأ باقة كام · جدد
            for a in appts:
                if a["status"] not in ATTENDED:
                    continue
                d_ = a["start"].date(); ty = a["type"] or ""
                if "كشف" in ty and "تغذ" not in ty and EX0 <= d_ <= EX1:
                    aft = [x for x in days if d_ < x <= d_ + timedelta(days=120)]
                    pk_ = [sz for st, sz in pk_by_pid.get(pid, []) if d_ - timedelta(days=3) <= st <= d_ + timedelta(days=30)]
                    oe = out[a["doctor"]]["ex"]; oe[0] += 1; oe[1] += len(aft)
                    if pk_ and max(pk_) >= 12: oe[2] += 1
                    elif pk_: oe[3] += 1
                    out[a["doctor"]]["xl"].append([pid, a["name"], d_.isoformat(), len(aft), max(pk_) if pk_ else 0] + pinfo)
                elif ty.strip() in FINAL_EVAL_TYPES and EX0 <= d_ <= EX1:   # تقييم الجلسة الأخيرة بس — إعادة التقييم في نص الكورس مش قرار تجديد (د. أمجد 2/12)
                    aft = [x for x in days if d_ < x <= d_ + timedelta(days=60)]
                    rn2 = bool(aft) or (future and not any(x > d_ for x in days))
                    ov = out[a["doctor"]]["ev"]; ov[0] += 1; ov[1] += 1 if rn2 else 0; ov[2] += len(aft)
                    out[a["doctor"]]["vl"].append([pid, a["name"], d_.isoformat(), len(aft), 1 if rn2 else 0] + pinfo)
            # 2) الوقوف بدري: كورس جديد (أول جلسة أو بعد انقطاع 3 أسابيع) وقف عند جلسة 3 أو أقل
            courses, cur = [], []
            for d in days:
                if cur and (d - cur[-1]).days > COURSE_GAP:
                    courses.append(cur); cur = []
                cur.append(d)
            if cur:
                courses.append(cur)
            for ci, c in enumerate(courses):
                if not (DR0 <= c[0] <= DR1):
                    continue
                if ci == 0 and c[0] <= hist_start + timedelta(days=COURSE_GAP):
                    continue                                    # بدأ قبل أول البيانات — مش عارفين أوله
                last_course = ci == len(courses) - 1
                stop_ = len(c) <= 3 and last_course and not future and (today - c[-1]).days >= 14
                for doc, k_, n_ in docs40(c[:3] if stop_ else c, byday):   # اللي وقف بدري: على مين عمل ≥40% من جلساته (1-3)
                    o = out[doc]; o["branch"][byday[c[0]]["branch"]] += 1
                    wt_ = (k_ / n_ if rule == 'share' else 1)
                    o["drop"][0] += wt_
                    bd_ = o["bb"][byday[c[0]]["branch"]]["drop"]; bd_[0] += wt_
                    if stop_:
                        o["drop"][1] += wt_
                        bd_[1] += wt_
                        o["drop"][1 + len(c)] += wt_                  # وقف عند جلسة 1 / 2 / 3
                        o["dl"].append([pid, byday[c[0]]["name"], c[0].isoformat(), c[-1].isoformat(), len(c)] + pinfo + [byday[c[0]]["branch"], f"{k_} من {n_}"])   # مين وقف بدري معاه
            # 3) الكشف ← باقة: كشف علاج طبيعي حضره، وبعده جلسة علاج طبيعي في خلال 30 يوم
            for a in appts:
                if "كشف" not in a["type"] or "تغذ" in a["type"] or a["status"] not in ATTENDED:
                    continue
                d = a["start"].date()
                if not (P_FROM <= d <= today - timedelta(days=KASHF_WAIT)):
                    continue
                o = out[a["doctor"]]; o["branch"][a["branch"]] += 1
                o["kashf"][0] += 1
                bk_ = o["bb"][a["branch"]]["kashf"]; bk_[0] += 1
                if any(d <= x <= d + timedelta(days=30) for x in days) or \
                   any(d - timedelta(days=3) <= st <= d + timedelta(days=30) for st, _ in pk_by_pid.get(pid, [])):
                    o["kashf"][1] += 1; bk_[1] += 1
        res = {}
        for doc, o in out.items():
            if doc.lower() in SKIP_DOCS or not doc:
                continue
            res[doc] = {"branch": o["branch"].most_common(1)[0][0] if o["branch"] else "",
                        "renew": [round(x, 1) for x in o["renew"]], "drop": [round(x, 1) for x in o["drop"]], "kashf": o["kashf"],
                        "rl": sorted(o["rl"], key=lambda r: r[2], reverse=True), "dl": sorted(o["dl"], key=lambda r: r[3], reverse=True),
                        "bb": {b: {kk: [round(x, 1) for x in vv] for kk, vv in v.items()} for b, v in o["bb"].items() if b},
                        "cp": [round(o["cp"][0], 1), round(o["cp"][1], 1)], "mt": o["mt"], "ex": o["ex"], "ev": o["ev"],
                        "xl": sorted(o["xl"], key=lambda r: r[2], reverse=True)[:60],
                        "cl": sorted(o["cl"], key=lambda r: r[2], reverse=True)[:80], "ml": sorted(o["ml"], key=lambda r: r[2], reverse=True)[:60], "vl": sorted(o["vl"], key=lambda r: r[2], reverse=True)[:60]}
        g = RENEW_GAPS; n = len(g); b = Counter()
        for x in g:
            k = "لم يرجع" if x is None else "≤3" if x <= 3 else "4-7" if x <= 7 else "8-10" if x <= 10 else "11-14" if x <= 14 else "15-21" if x <= 21 else "22-30" if x <= 30 else "31-60" if x <= 60 else ">60"
            b[k] += 1
        print("📊 فرق الأيام بين آخر جلسة في الباقة وأول جلسة بعدها:", n, "باقة ·",
              " · ".join(f"{k}: {b[k]}" for k in ["≤3", "4-7", "8-10", "11-14", "15-21", "22-30", "31-60", ">60", "لم يرجع"]))
        return {"from": P_FROM.isoformat(), "to": today.isoformat(), "days": PERF_DAYS, "docs": res,
                "rules": {"renew_wait": RENEW_WAIT, "drop_wait": DROP_WAIT, "kashf_wait": KASHF_WAIT}}
    try:
        perf = doc_perf()
    except Exception as e:
        perf = {"error": str(e)[:200]}
    perf_month = {}   # 🗓️ لتقييم الأداء في المرتبات: نتيجة المرضى لكل شهر = آخر 3 شهور لحد آخره (الشهر اللي فات + الشهر ده لحد النهارده)
    for _ms in ((today.replace(day=1) - timedelta(days=1)).replace(day=1), today.replace(day=1)):
        try:
            _m1 = (_ms.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
            _m0 = (_ms - timedelta(days=1)).replace(day=1); _m0 = (_m0 - timedelta(days=1)).replace(day=1)   # أول الشهر من شهرين
            _pm = doc_perf('share', (_m0, min(_m1, today)))
            perf_month[_ms.isoformat()[:7]] = {k: {f: v.get(f) for f in ("renew", "drop", "cp", "mt", "ex", "ev")} for k, v in (_pm.get("docs") or {}).items()}
        except Exception as e:
            perf_month["error_" + _ms.isoformat()[:7]] = str(e)[:200]

    # ── 📞 أداء متابعة الانقطاع (آخر 90 يوم) — للملخص اليومي وتنبيهات المدير ──
    # ⚠️ «خلص جلساته / اتحسن» مش سبب — لازم نكلمه · المقبول: سفر · رفض / مش عايز يكمل · هيوقف · الدكتور قال نكتفي / يوقف · هيكلمنا هو
    FU_OK_RE = re.compile(r"مساف|سافر|سفر|بره مصر|برا مصر|مش عايز|مش عاوز|مش حاب|مش هيكمل|مش هتكمل|رافض|رفض|مش هيرجع|مش هترجع"
                          r"|ها?يوقف|ها?توقف|ها?وقف|ها?نوقف|مش هايكمل|مش هاتكمل|مش هايجدد|مش هاتجدد|مش هايرجع|مش هاترجع"
                          r"|(?:ال)?رقم (?:غلط|غير صحيح|مش صح|مش صحيح|خطأ|خطا)|مش رقمه|مش رقمها|الرقم مش بتاعه|الرقم مش بتاعها"   # قرار أمجد 26/12
                          r"|وقف الجلسات|يوقف الجلسات|مش هيجدد|مش هتجدد|مش هيعمل|مش هتعمل|مش محتاج|مش ناوي|مش ناويه"
                          r"|نكتفي|يكتفي|تكتفي|اكتفى|مكتفي|كفاي[هة] جلسات|الدكتور قال (?:ي|ن|ت)?وقف|الدكتور (?:وقف|طلب يوقف|طلب توقف)"
                          r"|ماينفع|ما ينفع|مينفعش|منفعش"
                          r"|هيكلمنا|هتكلمنا|هيتواصل معانا|هتتواصل معانا|لما يحب|لما تحب|لو حب|لو حبت|هيبقى يكلمنا|هتبقى تكلمنا|هيبقي يكلمنا")
    FU_NOIMP_RE = re.compile(r"(محس|ماحس|ما حس|محسيت|مش حاس|مش حاسه|محستش|ما حسيتش|محسوش)\S*\s*(ب|ب\s)?\s*(اي\s*)?(تحسن|فرق|نتيجه|نتيجة)|مفيش\s*(اي\s*)?(تحسن|فرق|نتيجه|نتيجة)|ما\s*اتحسنش|ماتحسنش|متحسنش|بدون تحسن|من غير تحسن|مش شايف تحسن|الالم زي ما هو|الألم زي ما هو|زي ما هو مفيش|ماينفع\S*\s*العلاج|مينفع\S*\s*العلاج|العلاج مش نافع|ما نفعش|منفعش معاه|منفعش معاها")
    def fu_stats():
        F0 = today - timedelta(days=90)
        is_fu = lambda a: "follow" in (a["doctor"] or "").lower() or bool(_fu_kind(a["type"]))
        elig, inq_l, fin_l, noimp = [], [], [], []
        for appts in patients_all.values():
            ap = sorted(appts, key=lambda a: a["start"])
            pid = ap[0].get("pid") or ""; nm = ap[0]["name"]; br = Counter(a["branch"] for a in ap if not is_fu(a)).most_common(1)
            br = br[0][0] if br else ap[0]["branch"]
            sess = [a for a in ap if not is_fu(a) and a["status"] in ATTENDED and _is_pt(a["type"]) and a["start"].date() < today]
            fus = [a for a in ap if is_fu(a) and a["status"] not in ("canceled", "cancelled")]
            # 1) دخل المتابعة؟ آخر جلسة + 14 يوم من غير جلسات = محتاج متابعة → اتحجزله Follow up خلال 28 يوم من آخر جلسة؟
            if sess:
                L = sess[-1]["start"].date()
                if F0 <= L <= today - timedelta(days=14) and not any(a["start"].date() > L and not is_fu(a) and a["status"] not in NOT_FUTURE for a in ap):
                    f1 = [a for a in fus if L < a["start"].date() <= L + timedelta(days=28)]
                    elig.append([pid, nm, br, L.isoformat(), 1 if f1 else 0, f1[0]["start"].date().isoformat() if f1 else ""])
            # 2) مكالمات الانقطاع + رجع؟
            q = [a for a in fus if _fu_kind(a["type"]) == "inq" and F0 <= a["start"].date() <= today]
            if q:
                f = q[0]["start"].date()
                back = [a for a in ap if not is_fu(a) and a["status"] in ATTENDED and a["start"].date() >= f]
                k = sum(1 for a in q if back and a["start"].date() <= back[0]["start"].date())
                inq_l.append([pid, nm, br, f.isoformat(), len(q), back[0]["start"].date().isoformat() if back else "", k if back else 0])
            # 3) منقطع نهائي: اتعمله 3 مكالمات انقطاع قبلها؟ ولا فيه سبب مكتوب (مسافر / مش عايز يكمل)؟
            for a in fus:
                if _fu_kind(a["type"]) != "final" or not (F0 <= a["start"].date() <= today):
                    continue
                before = [x for x in fus if _fu_kind(x["type"]) == "inq" and x["start"] < a["start"] and x["start"] >= a["start"] - timedelta(days=45)]
                # السبب ممكن يتكتب في أي مكالمة قبلها (متابعه عادية أو انقطاع) — المريض ممكن يقول من أول مكالمة «مش هكمل» (قرار أمجد 26/12)
                prior = [x for x in fus if x is not a and x["start"] <= a["start"] and x["start"] >= a["start"] - timedelta(days=45)]
                notes = " ".join(filter(None, [a.get("note") or ""] + [x.get("note") or "" for x in prior]))
                ok = len(before) >= 3 or bool(FU_OK_RE.search(notes))
                fin_l.append([pid, nm, br, a["start"].date().isoformat(), len(before), 1 if ok else 0, (a.get("note") or "")[:160], a.get("by") or "",
                              [[x["start"].date().isoformat(), (x.get("note") or "")[:160], x.get("by") or ""] for x in before][-6:]])   # [8] مكالمات الانقطاع قبله (للمطابقة مع سجل المكالمات)
            # 4) «ما حسش بتحسن» في أي ملحوظة (مواعيد أو متابعة) آخر 30 يوم → للمدير
            for a in ap:
                n_ = a.get("note") or ""
                if n_ and today - timedelta(days=30) <= a["start"].date() <= today and FU_NOIMP_RE.search(n_):
                    noimp.append([pid, nm, br, a["start"].date().isoformat(), n_[:200], a["doctor"], a["type"]])
        last_fin = {}
        for r in sorted(fin_l, key=lambda r: r[3]):
            prev = last_fin.get(r[0])
            if prev and prev[5] and not r[5]:
                r = r[:5] + [1, prev[6]] + r[7:]          # سبب مكتوب في «منقطع نهائي» قبلها لنفس المريض
            last_fin[r[0]] = r
        fin_l = sorted(last_fin.values(), key=lambda r: r[3], reverse=True)   # مريض واحد = آخر «منقطع نهائي» بتاعه بس
        return {"from": F0.isoformat(), "elig": elig, "inq": inq_l, "fin": fin_l, "noimp": noimp}
    # ── 🏖️ تأثير الغياب: جلسات العلاج الطبيعي من أسبوع فات لحد 30 يوم جايين (حضر / محجوز / No Show) ──
    pt_sched_ = []
    try:
        s0_, s1_ = today - timedelta(days=7), today + timedelta(days=30)
        for appts in patients.values():
            for a in appts:
                d_ = a["start"].date()
                if not (s0_ <= d_ <= s1_) or not _is_pt(a["type"]) or a["status"] in ("canceled", "cancelled", "note"):
                    continue
                st_ = "a" if a["status"] in ATTENDED else "n" if a["status"] in ("no show", "noshow") else "w" if "wait" in a["status"] else "b"
                pt_sched_.append([a.get("pid") or "", a["name"], a["branch"], a["start"].isoformat()[:16], a["doctor"], st_])
        pt_sched_.sort(key=lambda r: r[3])
    except Exception as e:
        pt_sched_ = [["", "error " + str(e)[:80], "", "", "", ""]]
    try:
        fus_ = fu_stats()
    except Exception as e:
        fus_ = {"error": str(e)[:200]}

    # ── جلسة النهارده رقم كام في الباقة (3 / 6 / 9 / 12) ──
    milestones_all = []
    for appts in patients.values():
        today_pt = [a for a in appts if a["start"].date() == today and _is_pt(a["type"]) and a["status"] in LIVE_TODAY]
        if not today_pt:
            continue
        ps = pkg_state(appts)
        t = min(today_pt, key=lambda a: a["start"])
        m = {
            "name": t["name"], "phone": t["phone"], "pid": t["pid"],
            "doctor": t["doctor"], "branch": t["branch"],
            "time": t["start"].isoformat(), "status": t["status"].title(),
            "session_no": ps["done"] + 1, "size": ps["size"], "pkg_no": ps["pkg_no"], "pkg_src": ps["src"],
            "pkg_start": ps["start"], "total": ps["total"] + 1,
            "cycles_done": ps["pkg_no"] - 1, "first_session": ps["first"], "approx": ps["approx"],
        }
        m.update(info(appts))
        # اتحجزله «تقييم الجلسه الأخيره» (النهارده أو بعد كده) → مهمة «اعرض التجديد» تتحسب اتعملت
        ev_ = sorted([a for a in appts if a["start"].date() >= today and a["type"].strip() in EVAL_TYPES
                      and a["status"] not in ("canceled", "cancelled", "no show", "noshow", "note")], key=lambda a: a["start"])
        if ev_:
            m["eval_booked"] = ev_[0]["start"].isoformat()
        if any(a.get("bad") for a in appts):
            m["bad"] = True   # «مش متحسن» على ملف المريض → علامة خطر لإعادة التقييم مع د. أمجد
        milestones_all.append(m)
    milestones_all.sort(key=lambda x: x["time"])
    milestones = [m for m in milestones_all if m["session_no"] in MILESTONES]

    # ── فهرس كل المرضى للبحث ──
    # كل صف: [الاسم, التليفون, جلسات حضرها قبل النهارده, أول جلسة, آخر جلسة, ميعاد النهارده أو الجاي, دكتوره, حالته,
    #          حجم الباقة, اتحضر من الباقة, رقم الباقة, مصدر الباقة (inv/est), جهة التحويل, السن, بداية الباقة]
    pt_index = []
    for appts in patients.values():
        upcoming = sorted([a for a in appts if a["start"].date() >= today and _is_pt(a["type"]) and a["status"] in LIVE_TODAY],
                          key=lambda a: a["start"])
        ps = pkg_state(appts)
        if not ps["total"] and not upcoming:
            continue
        ref = upcoming[0] if upcoming else max(appts, key=lambda a: a["start"])
        inf = info(appts)
        pt_index.append([
            ref["name"], (ref["phone"] or "").replace("+2_", "").replace("_", ""), ps["total"],
            ps["first"] if ps["total"] else "", ps["last"].isoformat() if ps["last"] else "",
            upcoming[0]["start"].isoformat() if upcoming else "", upcoming[0]["doctor"] if upcoming else ref["doctor"],
            upcoming[0]["status"].title() if upcoming else "",
            ps["size"], ps["done"], ps["pkg_no"], ps["src"], inf["referral"], inf["age"], ps["start"],
            ref.get("pid") or "",   # [15] رقم المريض على Medicolize — لينك ملفه
        ])
    pt_index.sort(key=lambda r: r[0])

    # ── تجديد الباقة: (1) جلسته النهارده آخر جلستين في باقته  (2) خلص باقته ومالوش ميعاد جاي ──
    renew_today = [m for m in milestones_all if m["session_no"] >= m["size"] - 1]
    # ── 📞 آخر جلسة في الباقة يوم الشغل الجاي → «تقييم الجلسة الأخيرة» يتحجز من النهارده (قبلها بيوم) ──
    nwd = today + timedelta(days=1)
    if nwd.weekday() == 4:
        nwd += timedelta(days=1)                         # الجمعة إجازة
    renew_next = []
    for appts in patients.values():
        nxt_ = sorted([a for a in appts if a["start"].date() == nwd and _is_pt(a["type"]) and a["status"] in LIVE_TODAY], key=lambda a: a["start"])
        if not nxt_:
            continue
        ps = pkg_state(appts, upto_incl=True)
        pend_ = any(a["start"].date() == today and _is_pt(a["type"]) and a["status"] in LIVE_TODAY and a["status"] not in ATTENDED for a in appts)
        sn_ = ps["done"] + (1 if pend_ else 0) + 1
        size_ = ps["size"] or CYCLE
        if sn_ < size_:
            continue
        ev_ = sorted([a for a in appts if today <= a["start"].date() <= nwd + timedelta(days=7) and (a["type"] or "").strip() in EVAL_TYPES
                      and a["status"] not in ("canceled", "cancelled", "no show", "noshow", "note")], key=lambda a: a["start"])
        t_ = nxt_[0]
        renew_next.append({"name": t_["name"], "phone": t_["phone"], "pid": t_["pid"], "doctor": t_["doctor"], "branch": t_["branch"],
                           "time": t_["start"].isoformat(), "session_no": sn_, "size": size_, "pkg_src": ps["src"],
                           "eval_booked": ev_[0]["start"].isoformat() if ev_ else ""})
    # ── 🔄 إعادة تقييم بكره: جلسة يوم الشغل الجاي رقم 3/6/9/12 (مش آخر جلسة) → داليا تحجزها من النهارده (قرار أمجد 28/12) ──
    reeval_next = []
    for appts in patients.values():
        nxt_ = sorted([a for a in appts if a["start"].date() == nwd and _is_pt(a["type"]) and a["status"] in LIVE_TODAY], key=lambda a: a["start"])
        if not nxt_:
            continue
        ps = pkg_state(appts, upto_incl=True)
        pend_ = any(a["start"].date() == today and _is_pt(a["type"]) and a["status"] in LIVE_TODAY and a["status"] not in ATTENDED for a in appts)
        sn_ = ps["done"] + (1 if pend_ else 0) + 1
        size_ = ps["size"] or CYCLE
        if sn_ >= size_ or sn_ not in MILESTONES:
            continue
        ev_ = sorted([a for a in appts if a["start"].date() == nwd and re.search(r"تقي?يم|كشف", a["type"] or "")
                      and a["status"] not in ("canceled", "cancelled", "no show", "noshow", "note", "waiting list")], key=lambda a: a["start"])
        t_ = nxt_[0]
        reeval_next.append({"name": t_["name"], "phone": t_["phone"], "pid": t_["pid"], "doctor": t_["doctor"], "branch": t_["branch"],
                            "time": t_["start"].isoformat(), "session_no": sn_, "size": size_,
                            "bad": any(a.get("bad") for a in appts),
                            "eval_booked": ev_[0]["start"].isoformat() if ev_ else "", "eval_type": (ev_[0]["type"] or "").strip() if ev_ else ""})
    finished = []
    for appts in patients.values():
        ps = pkg_state(appts, upto_incl=True)
        if not ps["last"]:
            continue
        full = (ps["done"] >= ps["size"]) if ps["src"] == "inv" else ps.get("est_full")
        if not full:
            continue
        last = ps["last"]
        gap = (today - last).days
        if gap > FINISHED_DAYS or gap == 0:            # اللي خلص النهارده بيظهر في تنبيه التجديد في أداة التحصيل
            continue
        if any(a["start"] > now and a["status"] in LIVE_TODAY for a in appts):
            continue                                   # حاجز ميعاد جاي = جدد أو راجع
        ref = max((a for a in appts if a["start"].date() == last and _is_pt(a["type"])), key=lambda a: a["start"])
        ev = sorted([a for a in appts if a["type"] in EVAL_TYPES and a["start"].date() >= last - timedelta(days=3)],
                    key=lambda a: a["start"])
        ev_done = [a for a in ev if a["status"] in ATTENDED]
        ev_book = [a for a in ev if a["start"] > now and a["status"] in LIVE_TODAY]
        f = {
            "name": ref["name"], "phone": ref["phone"], "pid": ref["pid"],
            "doctor": ref["doctor"], "branch": ref["branch"],
            "last_session": last.isoformat(), "days_since": gap,
            "total": ps["total"], "packages": ps["pkg_no"] if ps["src"] == "inv" else ps["total"] // CYCLE,
            "size": ps["size"], "pkg_src": ps["src"], "done_in_pkg": ps["done"],
            "approx": ps["approx"],
            "eval": "done" if ev_done else "booked" if ev_book else "none",
            "eval_date": (ev_done or ev_book)[-1]["start"].date().isoformat() if (ev_done or ev_book) else "",
            "eval_type": (ev_done or ev_book)[-1]["type"] if (ev_done or ev_book) else "",
            "eval_doctor": (ev_done or ev_book)[-1]["doctor"] if (ev_done or ev_book) else "",
            "eval_note": ((ev_done or ev_book)[-1].get("note") or "")[:300] if (ev_done or ev_book) else "",
            # مواعيد تقييم اتحجزت وما اتعملتش (اتلغت / ما جاش)
            "eval_missed": [{"date": a["start"].date().isoformat(), "type": a["type"], "doctor": a["doctor"],
                             "status": a["status"].title(), "note": (a.get("note") or "")[:300]}
                            for a in ev if a["start"] <= now and a["status"] not in ATTENDED][-2:],
        }
        f.update(info(appts))
        finished.append(f)
    finished.sort(key=lambda x: x["days_since"])

    # ── التقييم والتجديد: كل باقة خلصت آخر 6 شهور — دخل تقييم (الجلسه الأخيره / اعادة تقييم) ولا لأ، وجدد خلال 10 أيام ولا لأ ──
    EVR_WIN_BEFORE, EVR_WIN_AFTER, EVR_RENEW = 3, 10, 10
    eval_renew = []
    try:
        E_FROM = today - timedelta(days=PERF_DAYS)
        for appts in patients.values():
            att = sorted([a for a in appts if a["status"] in ATTENDED and a["start"].date() <= today and _is_pt(a["type"])],
                         key=lambda a: a["start"])
            byday = _by_session(att)   # كل موعد = جلسة (جلستين في يوم = 2)
            days = sorted(byday)
            if not days:
                continue
            pid = appts[0]["pid"]
            evs = sorted([a for a in appts if a["type"] in EVAL_TYPES and a["status"] in ATTENDED], key=lambda a: a["start"])
            pks = sorted(p for p in pk_by_pid.get(pid, []) if p[0] <= today)
            segs = []
            if pks:
                for i, (st, size) in enumerate(pks):
                    nxt = pks[i + 1][0] if i + 1 < len(pks) else None
                    segs.append((size, [d for d in days if d >= st and (nxt is None or d < nxt)], st < hist_start + timedelta(days=3)))
            else:
                for i in range(0, len(days), CYCLE):
                    segs.append((CYCLE, days[i:i + CYCLE], i == 0 and days[0] <= hist_start + timedelta(days=7)))
            for size, sd, approx in segs:
                if approx or len(sd) < size:
                    continue
                end = sd[size - 1]
                if not (E_FROM <= end <= today):
                    continue
                main_doc = Counter(byday[d]["doctor"] for d in sd[:size]).most_common(1)[0][0]
                ev = [a for a in evs if end - timedelta(days=EVR_WIN_BEFORE) <= a["start"].date() <= end + timedelta(days=EVR_WIN_AFTER)]
                ev = ev[-1] if ev else None
                nx = [d for d in days if end < d <= end + timedelta(days=EVR_RENEW)]
                if nx:
                    st_, rdoc, rdate = "renewed", byday[nx[0]]["doctor"], nx[0].isoformat()
                elif (today - end).days < EVR_RENEW:
                    st_, rdoc, rdate = "pending", "", ""
                else:
                    st_, rdoc, rdate = "no", "", ""
                ref = byday[end]
                eval_renew.append({
                    "name": ref["name"], "phone": ref["phone"], "pid": pid, "branch": ref["branch"], "doctor": main_doc,
                    "end": end.isoformat(), "size": size, "status": st_, "renew_doc": rdoc, "renew_date": rdate,
                    "eval": ({"type": ev["type"], "date": ev["start"].date().isoformat(), "doctor": ev["doctor"],
                              "note": (ev.get("note") or "")[:200]} if ev else None),
                })
        eval_renew.sort(key=lambda x: x["end"], reverse=True)
    except Exception as e:
        print(f"⚠️ eval_renew: {e}")

    # أول يوم شغل بعد النهارده (الجمعة مثلاً مقفول) = أقرب يوم فيه 5 مواعيد أو أكتر
    _dc = Counter(a["start"].date() for v in patients.values() for a in v
                  if a["start"].date() > today and a["status"] in LIVE_TODAY)
    # 🗓️ أيام القفل اللي المدير اختارها من الداشبورد (أجازة رسمية / قفل فرع) — بنعدّيها · الجمعة قفل دايمًا
    HOLI = _holidays()
    _cands = [d for d, c in _dc.items() if c >= 5 and d.isoformat() not in HOLI]
    next_work = min(_cands) if _cands else None
    if next_work is None:
        next_work = today + timedelta(days=1)
        while next_work.weekday() == 4 or next_work.isoformat() in HOLI:
            next_work += timedelta(days=1)

    # ── تنبيه: 6 جلسات علاج طبيعي من غير أي تقييم (الجلسه الأخيره / اعادة تقييم) — على جلسة النهارده أو بكره ──
    EVAL_DUE_N = 6
    eval_due = []
    try:
        tomorrow = next_work
        for appts in patients.values():
            nxt = sorted([a for a in appts if _is_pt(a["type"]) and a["start"].date() in (today, tomorrow)
                          and a["status"] in LIVE_TODAY], key=lambda a: a["start"])
            if not nxt:
                continue
            ses = nxt[0]; sday = ses["start"].date()
            if any(a["type"] in EVAL_TYPES and a["start"].date() >= today and a["status"] in LIVE_TODAY for a in appts):
                continue                                         # حاجز تقييم خلاص
            pdays = sorted(a["start"].date() for a in appts if _is_pt(a["type"]) and a["status"] in ATTENDED and a["start"].date() < sday)
            cstart = None                                         # بداية الكورس الحالي (بعد انقطاع 3 أسابيع)
            for i, d in enumerate(pdays):
                if i == 0 or (d - pdays[i - 1]).days > COURSE_GAP:
                    cstart = d
            if pdays and (sday - pdays[-1]).days > COURSE_GAP:
                cstart = sday
            last_ev = max((a for a in appts if a["type"] in EVAL_TYPES and a["status"] in ATTENDED and a["start"].date() < sday),
                          key=lambda a: a["start"], default=None)
            frm = max([d for d in (cstart, last_ev["start"].date() if last_ev else None) if d] or [sday])
            n = sum(1 for d in pdays if d >= frm and not (last_ev and d == last_ev["start"].date())) + 1
            if n < EVAL_DUE_N or n > EVAL_DUE_N + 2:      # اللي عدّى 8 جلسات = تراكم قديم: في قايمة «محتاجين تقييم» بس، مش مهمة يومية
                continue
            eval_due.append({
                "name": ses["name"], "phone": ses["phone"], "pid": ses["pid"], "branch": ses["branch"],
                "doctor": ses["doctor"], "session": ses["start"].isoformat(), "day": "today" if sday == today else "tomorrow",
                "n": n, "note": (ses.get("note") or "")[:200],
                "last_eval": ({"type": last_ev["type"], "date": last_ev["start"].date().isoformat(), "doctor": last_ev["doctor"]}
                              if last_ev else None),
                **info(appts),
            })
    except Exception as e:
        print(f"⚠️ eval_due: {e}")
    # ── كشف مع دكتور غير د. أمجد → إعادة تقييم مع د. أمجد: الهرم أول مرة ييجي بعدها · الدقي يتحجز يوم زيارة د. أمجد ──
    #    بيفضل ظاهر على جلسة النهارده/يوم الشغل الجاي لحد ما يحضر تقييم مع د. أمجد أو يتحجزله واحد
    try:
        is_amg = lambda a: "amgad" in (a["doctor"] or "").lower() or "أمجد" in (a["doctor"] or "")
        is_ex = lambda a: "كشف علاج" in (a["type"] or "")
        by_pid = {x["pid"]: x for x in eval_due}
        for appts in patients.values():
            nxt = sorted([a for a in appts if a["start"].date() in (today, next_work) and a["status"] in LIVE_TODAY
                          and not is_ex(a) and a["type"] not in EVAL_TYPES], key=lambda a: a["start"])
            if not nxt:
                continue
            ses = nxt[0]; sday = ses["start"].date()
            ex = max((a for a in appts if is_ex(a) and a["status"] in ATTENDED and a["branch"] == ses["branch"]
                      and (today - timedelta(days=21)) <= a["start"].date() < sday), key=lambda a: a["start"], default=None)   # أقدم من 3 أسابيع = تراكم: في القايمة بس
            if not ex or is_amg(ex):
                continue
            ed = ex["start"].date()
            if any(a["type"] in EVAL_TYPES and a["start"].date() > ed and
                   (a["status"] in ATTENDED or (a["start"].date() >= today and a["status"] in LIVE_TODAY)) for a in appts):
                continue                                         # اتعمله أو محجوزله تقييم / إعادة تقييم (مع أي دكتور)
            after = len({a["start"].date() for a in appts if a["status"] in ATTENDED and ed < a["start"].date() < sday})
            kx = {"date": ed.isoformat(), "doctor": ex["doctor"], "after": after}
            if ses["pid"] in by_pid:
                by_pid[ses["pid"]]["kashf_other"] = kx
                continue
            x = {"name": ses["name"], "phone": ses["phone"], "pid": ses["pid"], "branch": ses["branch"],
                 "doctor": ses["doctor"], "session": ses["start"].isoformat(), "day": "today" if sday == today else "tomorrow",
                 "n": after + 1, "note": (ses.get("note") or "")[:200], "last_eval": None, "kashf_other": kx, **info(appts)}
            eval_due.append(x); by_pid[x["pid"]] = x
    except Exception as e:
        print(f"⚠️ eval kashf_other: {e}")
    eval_due.sort(key=lambda x: (x["day"] != "today", not x.get("kashf_other"), -x["n"], x["session"]))
    # ── الدقي: كل اللي كشفوا مع دكتور غير د. أمجد (آخر 60 يوم) ومستنيين إعادة تقييم معاه — يتحجزوا يوم زيارته ──
    amgad_eval, amgad_dokki_next, amgad_dokki_usual = [], None, None
    try:
        nd = sorted({a["start"].date() for v in patients.values() for a in v
                     if a["branch"] == "FIX ZONE" and is_amg(a) and a["start"].date() >= today and a["status"] in LIVE_TODAY})
        # مواعيد د. أمجد في الدقي بتتحط قبلها بيوم → اليوم المعتاد من آخر 4 شهور (أكتر يوم في الأسبوع كان فيه مواعيد معاه هناك)
        past = Counter(d for d in {a["start"].date() for v in patients.values() for a in v
                                   if a["branch"] == "FIX ZONE" and is_amg(a) and today - timedelta(days=120) <= a["start"].date() < today
                                   and a["status"] not in ("canceled", "cancelled", "note", "waiting list", "waiting")})
        wdc = Counter(d.weekday() for d in past)
        amgad_dokki_usual = wdc.most_common(1)[0][0] if wdc and wdc.most_common(1)[0][1] >= 3 else None
        cand = list(nd)
        if amgad_dokki_usual is not None:
            d = today + timedelta(days=1)
            while d.weekday() != amgad_dokki_usual:
                d += timedelta(days=1)
            cand.append(d)
        amgad_dokki_next = min(cand).isoformat() if cand else None
        # اليوم اللي د. أمجد اختاره من الداشبورد (خطة اليوم — «يوم زيارتي للدقي»: الاتنين=0) بيغلب التلقائي
        try:
            import urllib.request as _ur, json as _js
            _raw = _ur.urlopen("https://script.google.com/macros/s/AKfycbzy1UbUmQmVOLnrgP69vALV_RH8VlejQ5Npo9a9xS1u9Hhz5oRiPKF7GIgSVYAxCp_m/exec?action=getAll&callback=cb", timeout=40).read().decode("utf-8")
            _w = str(((_js.loads(_raw[_raw.index("(") + 1:_raw.rindex(")")]) or {}).get("reasons") or {}).get("PLANCFG|amgday") or "").strip()
            if _w.isdigit():
                d = today
                while d.weekday() != int(_w):
                    d += timedelta(days=1)
                amgad_dokki_next = d.isoformat()
        except Exception as _e:
            print(f"⚠️ amgday: {_e}")
        for appts in patients.values():
            ex = max((a for a in appts if is_ex(a) and a["status"] in ATTENDED and a["branch"] == "FIX ZONE"
                      and (today - timedelta(days=60)) <= a["start"].date() <= today), key=lambda a: a["start"], default=None)
            if not ex or is_amg(ex):
                continue
            ed = ex["start"].date()
            if any(a["type"] in EVAL_TYPES and is_amg(a) and a["start"].date() > ed and
                   (a["status"] in ATTENDED or (a["start"].date() >= today and a["status"] in LIVE_TODAY)) for a in appts):
                continue
            nx = min((a for a in appts if a["start"].date() >= today and a["status"] in LIVE_TODAY), key=lambda a: a["start"], default=None)
            if nx and nx["branch"] != "FIX ZONE":
                continue   # كشف في الدقي بس بيكمّل في الهرم → تقييمه في الهرم (بيظهر في eval_pending على فرع الهرم) مش في زيارة الدقي
            amgad_eval.append({"name": ex["name"], "phone": ex["phone"], "pid": ex["pid"], "branch": "FIX ZONE",
                               "kashf": {"date": ed.isoformat(), "doctor": ex["doctor"]},
                               "after": len({a["start"].date() for a in appts if a["status"] in ATTENDED and ed < a["start"].date() <= today}),
                               "next": ({"time": nx["start"].isoformat(), "type": nx["type"], "doctor": nx["doctor"]} if nx else None)})
        amgad_eval.sort(key=lambda x: x["kashf"]["date"])
    except Exception as e:
        print(f"⚠️ amgad_eval: {e}")
    # ── القايمة الكاملة: كل اللي محتاج تقييم ولسه ما اتحجزلوش/ما حضرهوش — ليه ميعاد ولا لأ ──
    #    (المريض بيخرج منها بس لما التقييم يتحجز أو يتعمل — مش لأن ميعاده بعيد)
    eval_pending = []
    try:
        lim60, lim_act = today - timedelta(days=60), today - timedelta(days=COURSE_GAP)
        for appts in patients.values():
            live_next = sorted([a for a in appts if a["start"].date() >= today and a["status"] in LIVE_TODAY and a["type"] not in EVAL_TYPES and not is_ex(a)],
                               key=lambda a: a["start"])
            nx = live_next[0] if live_next else None
            item = {}
            # 1) كشف مع دكتور غير د. أمجد → إعادة تقييم مع د. أمجد
            ex = max((a for a in appts if is_ex(a) and a["status"] in ATTENDED and lim60 <= a["start"].date() <= today), key=lambda a: a["start"], default=None)
            if ex and not is_amg(ex):
                ed = ex["start"].date()
                if not any(a["type"] in EVAL_TYPES and is_amg(a) and a["start"].date() > ed and
                           (a["status"] in ATTENDED or (a["start"].date() >= today and a["status"] in LIVE_TODAY)) for a in appts):
                    item["kashf_other"] = {"date": ed.isoformat(), "doctor": ex["doctor"], "branch": ex["branch"],
                                           "after": len({a["start"].date() for a in appts if a["status"] in ATTENDED and ed < a["start"].date() <= today})}
            # 2) 6 جلسات من غير تقييم (الكورس الحالي)
            pdays = sorted(a["start"].date() for a in appts if _is_pt(a["type"]) and a["status"] in ATTENDED and a["start"].date() <= today)
            if pdays and pdays[-1] >= lim_act and not any(a["type"] in EVAL_TYPES and a["start"].date() >= today and a["status"] in LIVE_TODAY for a in appts):
                cstart = None
                for i, d in enumerate(pdays):
                    if i == 0 or (d - pdays[i - 1]).days > COURSE_GAP:
                        cstart = d
                last_ev = max((a for a in appts if a["type"] in EVAL_TYPES and a["status"] in ATTENDED and a["start"].date() <= today),
                              key=lambda a: a["start"], default=None)
                frm = max([d for d in (cstart, last_ev["start"].date() if last_ev else None) if d])
                n = sum(1 for d in pdays if d >= frm and not (last_ev and d == last_ev["start"].date()))
                if n + (1 if nx and _is_pt(nx["type"]) else 0) >= EVAL_DUE_N:
                    item["n6"] = n
            if not item:
                continue
            # الفرع = فرع ميعاده الجاي، وإلا آخر جلسة حضرها — مش فرع الكشف (اللي كشف في فرع وبيكمّل في التاني كان بيروح لسكرتيرة الفرع الغلط)
            last_att = max((a for a in appts if a["status"] in ATTENDED and a["start"].date() <= today), key=lambda a: a["start"], default=None)
            item["branch"] = (nx or last_att or max((a for a in appts if a["start"].date() <= today), key=lambda a: a["start"], default=None) or ex or appts[0])["branch"]
            ref = ex if item.get("kashf_other") else max((a for a in appts if a["start"].date() <= today), key=lambda a: a["start"])
            item["last"] = max((a["start"].date() for a in appts if a["status"] in ATTENDED and a["start"].date() <= today), default=today).isoformat()   # آخر حضور — عشان العدد الفعلي (اللي لسه بييجي)
            item.update({"name": ref["name"], "phone": ref["phone"], "pid": ref["pid"], "bad": any(a.get("bad") for a in appts),
                         "next": ({"time": nx["start"].isoformat(), "type": nx["type"], "doctor": nx["doctor"],
                                   "end": (nx["end"].astimezone(CAIRO).isoformat() if nx.get("end") else None)} if nx else None)})
            eval_pending.append(item)
        eval_pending.sort(key=lambda x: (x["next"] is None, x["next"]["time"] if x["next"] else "", not x.get("kashf_other")))
    except Exception as e:
        print(f"⚠️ eval_pending: {e}")

    # ── خطة اليوم: مواعيد النهارده (للاستقبال) · تأكيد بكره · مواعيد Open قديمة · وقفوا بدري ──
    plan = {"today": [], "tomorrow_confirm": [], "confirm_special": [], "stale_open": [], "early_drop": []}
    try:
        CLOSED_BAD = {"canceled", "cancelled", "no show", "noshow", "note", "waiting list", "waiting"}
        tomorrow_ = next_work
        # قسم التغذية / التخسيس → مهمة تأكيد لوحدها ليوم الشغل الجاي
        _dep = lambda a: ("nut" if (a["doctor"].strip().lower() in CONF_SP_DOCS or "تغذ" in a["type"]) else
                          "slim" if a["type"].strip().lower() in CONF_SP_TYPES else "")
        _isp = lambda a: bool(_dep(a))
        _spc = Counter((_dep(a), a["start"].date()) for v in patients.values() for a in v
                       if _isp(a) and a["start"].date() > today and a["status"] in LIVE_TODAY)
        sp_days = {"nut": tomorrow_, "slim": tomorrow_}   # نفس يوم الشغل الجاي للعيادة (لو مفيش مواعيد تغذية فيه الصفحة بتكتب كده)
        plan["confirm_special_day"] = tomorrow_.isoformat()
        R_FROM = today - timedelta(days=90)
        for pk2_, appts in patients.items():
            risk = sum(1 for a in appts if R_FROM <= a["start"].date() < today and
                       (a["status"] in ("no show", "noshow") or
                        (a["status"] in ("canceled", "cancelled") and a.get("cancel_at") and
                         0 <= (a["start"] - a["cancel_at"]).total_seconds() / 3600 < 3)))
            tod = sorted([a for a in appts if a["start"].date() == today and a["status"] not in CLOSED_BAD], key=lambda a: a["start"])
            if tod:
                a0 = tod[0]
                plan["today"].append({"pid": a0["pid"], "name": a0["name"], "phone": a0["phone"], "time": a0["start"].isoformat(),
                                      "doctor": a0["doctor"], "branch": a0["branch"], "type": a0["type"], "status": a0["status"].title(),
                                      "types": sorted({a["type"] for a in tod}), "risk": risk, "note": (a0.get("note") or "")[:200],
                                      "room": next((a["room"] for a in sorted(tod, key=lambda a: a["start"]) if a.get("room")), "")})
            tmr = sorted([a for a in appts if a["start"].date() == tomorrow_ and (a["status"] in LIVE_TODAY or a["status"] in ("canceled", "cancelled"))
                          and not _isp(a)],
                         key=lambda a: (a["status"] in ("canceled", "cancelled"), a["start"]))
            spl = sorted([a for a in appts if _isp(a) and a["start"].date() == sp_days[_dep(a)] and (a["status"] in LIVE_TODAY or a["status"] in ("canceled", "cancelled"))],
                         key=lambda a: (a["status"] in ("canceled", "cancelled"), a["start"]))
            if spl:   # 💜 تأكيد قسم التغذية + جلسات التخسيس (يوم الشغل الجاي بتاعهم)
                b0 = spl[0]
                live_s = [a for a in spl if a["status"] not in ("canceled", "cancelled")]
                done_s = all(a["status"] == "confirmed" for a in live_s) if live_s else True
                why_s = [f"عنده {risk} غياب/اعتذار مفاجئ آخر 3 شهور"] if risk >= 2 else []
                plan["confirm_special"].append({"pid": b0["pid"], "name": b0["name"], "phone": b0["phone"], "time": b0["start"].isoformat(),
                                                "doctor": b0["doctor"], "branch": b0["branch"], "type": b0["type"], "why": why_s, "risk": bool(why_s),
                                                "sp": sorted({("تغذية: " + a["type"] if (a["doctor"].strip().lower() in CONF_SP_DOCS or "تغذ" in a["type"]) else "تخسيس: " + a["type"]) for a in spl}),
                                                "status": ("Confirmed" if live_s and done_s else ("Canceled" if not live_s else b0["status"].title())), "auto": done_s})
            if tmr:
                a0 = tmr[0]
                pt_before = [a for a in appts if _is_pt(a["type"]) and a["status"] in ATTENDED and a["start"].date() <= today]
                kashf = [a for a in appts if "كشف" in a["type"] and a["status"] in ATTENDED and a["start"].date() >= today - timedelta(days=30)]
                why = []
                if risk >= 2: why.append(f"عنده {risk} غياب/اعتذار مفاجئ آخر 3 شهور")
                if kashf and not pt_before and _is_pt(a0["type"]): why.append("أول جلسة بعد الكشف")
                # كل اللي عنده ميعاد يوم الشغل الجاي = مهمة تأكيد · «ضروري» لو بيغيب كتير أو أول جلسة بعد الكشف
                live_ = [a for a in tmr if a["status"] not in ("canceled", "cancelled")]
                done_ = all(a["status"] == "confirmed" for a in live_) if live_ else True
                plan["tomorrow_confirm"].append({"pid": a0["pid"], "name": a0["name"], "phone": a0["phone"], "time": a0["start"].isoformat(),
                                                 "doctor": a0["doctor"], "branch": a0["branch"], "type": a0["type"], "why": why, "risk": bool(why),
                                                 "status": ("Confirmed" if live_ and done_ else ("Canceled" if not live_ else a0["status"].title())),
                                                 "auto": done_})
            def _wait_noans(nt):
                last = [x.strip() for x in re.split(r"[/\n،,]+", nt) if x.strip()]
                last = last[-1] if last else ""
                return bool(re.search(r"(بي|بت)ر[دض]|ردش|مغلق|مقفول|مشغول|غير متاح|خارج التغطي|رسال|واتس", last))
            for a in appts:   # ⏳ مواعيد على الويتنج ليست النهارده / يوم الشغل الجاي
                if a["status"] in ("waiting list", "waiting") and a["start"].date() in (today, tomorrow_):
                    nt = (a.get("note") or "").strip()
                    upd = a.get("cancel_at")   # = آخر تعديل على الميعاد
                    plan.setdefault("waiting", []).append({
                        "pid": a["pid"], "name": a["name"], "phone": a["phone"], "doctor": a["doctor"], "branch": a["branch"],
                        "time": a["start"].isoformat(), "type": a["type"], "note": nt[:300],
                        "day": "today" if a["start"].date() == today else "next",
                        # «مش بيرد / تم الإرسال واتساب» = لسه محاولة، مش حل → ما تقفلش المهمة (آخر جزء في الملحوظة هو اللي بيتحسب)
                        "note_today": bool(nt) and bool(upd) and upd.date() == today and not _wait_noans(nt),
                        "tried": bool(nt) and bool(upd) and upd.date() == today and _wait_noans(nt)})   # 📞 حاولنا وما ردش
            for a in appts:   # مواعيد عدت وما اتقفلتش (لسه Open / Confirmed / Delayed) — آخر 14 يوم
                if today - timedelta(days=14) <= a["start"].date() < today and a["status"] in ("open", "confirmed", "delayed"):
                    plan["stale_open"].append({"pid": a["pid"], "name": a["name"], "time": a["start"].isoformat(), "doctor": a["doctor"],
                                               "branch": a["branch"], "type": a["type"], "status": a["status"].title()})
            # وقفوا بدري: كورس جديد حضر فيه 1-2 جلسة، آخرها من 3 لـ 10 أيام، ومالوش ميعاد جاي
            pdays = sorted({a["start"].date() for a in appts if _is_pt(a["type"]) and a["status"] in ATTENDED and a["start"].date() < today})
            if pdays:
                cs = 0
                for i in range(1, len(pdays)):
                    if (pdays[i] - pdays[i - 1]).days > COURSE_GAP: cs = i
                course = pdays[cs:]
                gap = (today - course[-1]).days
                fut = any(a["start"].date() >= today and a["status"] not in NOT_FUTURE for a in appts)
                # «منقطع نهائي» اتحجز بعد آخر جلسة (بالسبب) = المهمة اتقفلت — السبب بيتكتب فيه على Medicolize
                fin_ = any(_fu_kind(a["type"]) == "final" and a["status"] not in ("canceled", "cancelled") and a["start"].date() >= course[-1]
                           for a in patients_all.get(pk2_, appts))
                if len(course) <= 2 and 3 <= gap <= 10 and not fut and not fin_:
                    ref = max((a for a in appts if a["start"].date() == course[-1] and _is_pt(a["type"])), key=lambda a: a["start"])
                    plan["early_drop"].append({"pid": ref["pid"], "name": ref["name"], "phone": ref["phone"], "doctor": ref["doctor"],
                                               "branch": ref["branch"], "sessions": len(course), "last": course[-1].isoformat(), "days": gap})
        # 👔 ملحوظات محتاجة المدير: شكوى / فلوس / الدكتور / الألم زاد … في ملحوظة الموعد أو سبب الإلغاء (آخر 3 أيام)
        MGR = _re.compile(r"شكو[يى]|بيشتكي|اشتك|زعلان|زعلانه|متضايق|متضايقه|مستاء|مش ?راضي|مش ?راضيه|غير ?راض|"
                          r"المدير|الادار[هة]|الإدار[هة]|د\.? ?امجد|دكتور ?امجد|"
                          r"استرداد|يسترد|ترجع ?(?:له|لها)? ?فلوس|فلوسه|فلوسها|رجوع ?الفلوس|يرجع ?الفلوس|"
                          r"غلط ?في ?(?:الحساب|الفاتور)|اتخصم ?غلط|زياد[هة] ?في ?السعر|غالي|السعر|خصم|"
                          r"يغير ?الدكتور|تغيير ?الدكتور|مش ?مرتاح|مش ?مرتاحه|معامل[هة]|اسلوب|أسلوب|وحش|سيئ|"
                          r"اتأخر ?عليه|اتاخر ?عليه|استنى ?كتير|استنت ?كتير|التأخير|"
                          r"الوجع ?زاد|الألم ?زاد|الالم ?زاد|تعب ?بعد ?الجلس|اتعور|اصاب[هة]|إصاب[هة]|حرق|كدمه|التهاب|"
                          r"(?<!خطوة )(?<!خطوه )(?<!خطوات )عملي[هةات]|جراح[هةي]", _re.I)
        SURG = _re.compile(r"(?<!خطوة )(?<!خطوه )(?<!خطوات )عملي[هةات]|جراح[هةي]", _re.I)
        mgr = []
        for appts in patients_all.values():
            for a in appts:
                n = (a.get("note") or "").strip()
                if not n or not (today - timedelta(days=3) <= a["start"].date() <= today):
                    continue
                # «الشبكة وحشه / النت وحش / الصوت وحش» = مشكلة اتصال مش شكوى → ما تتحسبش ملحوظة للمدير
                n_ = _re.sub(r"(?:ال)?(?:شبك[هة]|نت|انترنت|إنترنت|صوت|خط|ارسال|إرسال)\s*(?:كان[ت]?\s*)?(?:وحش[هة]?|سيئ[هة]?|ضعيف[هة]?)", " ", n)
                # «تم خصم الجلسة» (اتخصمت من الباقة بسبب إلغاء مفاجئ / غياب) = إجراء عادي مش خصم فلوس
                n_ = _re.sub(r"(?:اتخصم|تم ?خصم|خصم|خصمنا|يتخصم)\s*(?:ال)?جلس[هةت]", " ", n_)
                m = MGR.search(n_)
                if not m:
                    continue
                nx = min((x for x in appts if x["start"] > now and x["status"] not in NOT_FUTURE and x["doctor"].lower() not in SKIP_DOCS),
                         key=lambda x: x["start"], default=None)
                surg = bool(SURG.search(n))
                # عملية: الموضوع ما بيخلصش غير لما يتحجز له متابعة مع د. أمجد بعدها
                amg = min((x for x in appts if x["start"] > a["start"] and "amgad" in x["doctor"].lower()
                           and x["status"] not in ("canceled", "cancelled", "no show", "noshow")), key=lambda x: x["start"], default=None) if surg else None
                mgr.append({"pid": a["pid"], "name": a["name"], "phone": a["phone"], "doctor": a["doctor"], "branch": a["branch"],
                            "time": a["start"].isoformat(), "type": a["type"], "status": a["status"].title(), "note": n[:400], "hit": m.group(0),
                            "surgery": surg, "amgad_fu": ({"time": amg["start"].isoformat(), "type": amg["type"], "status": amg["status"].title()} if amg else None),
                            "next": ({"time": nx["start"].isoformat(), "type": nx["type"], "status": nx["status"].title(), "doctor": nx["doctor"]} if nx else None)})
        mgr.sort(key=lambda x: x["time"], reverse=True)
        plan["manager"] = mgr
        plan["today"].sort(key=lambda x: x["time"])
        # المهام اللي ظهرت النهارده واختفت = اتعملت على السيستم (حجز / تقييم / قفل الموعد …) → تتحسب في الإنجاز
        def _debts_today():
            """مرضى جايين النهارده وعليهم خدمات اتعملت ومتدفعتش (من data/audit.json) — لما يدفعوا بيختفوا = اتحصّلت"""
            try:
                import json as _j
                A = _j.load(open("data/audit.json", encoding="utf-8"))
                comes = {x["pid"]: x for x in plan["today"]}
                out = {}
                for r in A.get("debts") or []:
                    p_ = str(r.get("pid"))
                    if p_ in comes:
                        o = out.setdefault(p_, dict(comes[p_], rem=0))
                        o["rem"] += float(r.get("rem") or 0)
                return {k: v for k, v in out.items() if v["rem"] >= 1}
            except Exception:
                return {}
        def _amg_ev(x):   # كشف وما حجزش: اتحجزله «إعادة تقييم / تقييم» مع د. أمجد بعد الكشف = اتعملت
            kd = str(x.get("kashf_date") or "")
            return any(("تقييم" in str(a.get("type") or "") or "تقيم" in str(a.get("type") or "")) and "amgad" in str(a.get("doctor") or "").lower()
                       and str(a.get("start") or "") > kd and str(a.get("status") or "").lower() not in ("canceled", "cancelled", "no show")
                       for a in (x.get("appts") or []))
        try:
            import os as _os, json as _json
            act = {
                "miss":   {x["pid"]: x for x in missing_today},
                "kashf":  {x["pid"]: x for x in kashf_pending if 1 <= (x.get("days_since") or 0) <= 3 and not x.get("next_pt") and not x.get("sessions_after") and not _amg_ev(x)},
                "kashf0": {x["pid"]: x for x in kashf_pending if (x.get("days_since") or 0) == 0 and not x.get("next_pt") and not x.get("sessions_after") and not _amg_ev(x)
                           and str(x.get("kashf_status") or "").lower() in ATTENDED},
                "drop":   {x["pid"]: x for x in plan["early_drop"]},
                "nonext": {x["pid"]: x for x in no_next},
                "eval":   {x["pid"]: x for x in eval_due if x.get("day") == "today"},
                "svc":    {x["pid"]: x for x in svc_gap},       # ناقصه خدمة → اتحجزت = اتعملت على السيستم
                "debt":   _debts_today(),                      # جاي النهارده وعليه فلوس → اتدفعت = اتعملت على السيستم
                "stale":  {x["pid"] + "|" + x["time"]: x for x in plan["stale_open"]},
                "waittoday": {x["pid"] + "|" + x["time"]: x for x in plan.get("waiting", []) if x["day"] == "today" and not x["note_today"]},
                "waitnext":  {x["pid"] + "|" + x["time"]: x for x in plan.get("waiting", []) if x["day"] == "next" and not x["note_today"]},
                "stalefin":  {x["pid"]: x for x in stale_final},   # 🧹 «منقطع» اتمسحت من التفاصيل → تفضل ظاهرة «اتعملت» بدل ما تختفي
            }
            fn = _os.path.join(".session", "plan_seen.json")
            seen = {}
            if _os.path.exists(fn):
                try:
                    seen = _json.load(open(fn, encoding="utf-8"))
                except Exception:
                    seen = {}
            if seen.get("date") != today.isoformat():
                seen = {"date": today.isoformat(), "items": {}}
            items = seen.setdefault("items", {})
            # ⏱️ أوقات المهام (لتقييم السرعة آخر الشهر): أول مرة المهمة ظهرت + أول مرة اتقفلت على السيستم
            times = seen.setdefault("times", {})
            hm = now.strftime("%H:%M")
            resolved = []
            for typ, cur in act.items():
                old_ = items.setdefault(typ, {})
                for k, x in cur.items():
                    old_[k] = {f: x.get(f) for f in ("pid", "name", "phone", "doctor", "branch", "time", "type", "status", "last_att") if x.get(f) is not None}
                    t_ = times.setdefault(typ + "|" + k, [hm, ""])
                    t_[1] = ""                       # رجعت تاني → لسه مفتوحة
                for k, x in old_.items():
                    if k not in cur:
                        resolved.append(dict(x, kind=typ, key=k))
                        t_ = times.setdefault(typ + "|" + k, [hm, ""])
                        if not t_[1]:
                            t_[1] = hm
            # مهام بتتقفل بعلامة من غير ما تختفي: المكالمات (اتعملت واتكتبت) + تأكيد بكره (Confirmed/Cancelled) + الويتنج بملحوظة النهارده
            flagged = [("call", x["pid"], bool(x.get("done"))) for x in calls_today if x.get("is_today", True)]
            flagged += [("conf", x["pid"], bool(x.get("auto"))) for x in plan.get("tomorrow_confirm", [])]
            flagged += [("confsp", x["pid"], bool(x.get("auto"))) for x in plan.get("confirm_special", [])]
            flagged += [("wait" + x["day"], x["pid"] + "|" + x["time"], bool(x.get("note_today"))) for x in plan.get("waiting", [])]
            for typ, k, done_ in flagged:
                t_ = times.setdefault(typ + "|" + k, [hm, ""])
                if done_ and not t_[1]:
                    t_[1] = hm
                if not done_:
                    t_[1] = ""
            plan["times"] = times
            # 📞 مشاكل المتابعة (اتصالات ناقصة / من غير ملحوظة / طلب نكلمه ومش محجوز / الترتيب): أول ما تظهر النهارده بتتسجل،
            #    ولو اتصلحت على Medicolize بتفضل ظاهرة تحت «✅ اتعمل النهارده» ومعاها إيه اللي اتغير ومين
            VCAT = {"few_calls": "calls", "unclear": "calls", "no_note": "nonote", "callback_unbooked": "cbun"}
            cur_fu = {}
            for r in fu_calls:
                c = VCAT.get(r.get("verdict"))
                if c:
                    cur_fu[c + "|" + r["pid"] + "|" + r["date"]] = dict(r, cat=c)
            for r in fu_order:
                cur_fu["order|" + r["pid"] + "|" + r["date"] + "|" + str(r.get("issue", ""))] = dict(r, cat="order")
            snap_f = seen.setdefault("fu_issues", {})
            for k, r in cur_fu.items():
                if k in snap_f:
                    snap_f[k].pop("fixed_at", None)          # رجعت تاني → لسه
                if k not in snap_f:
                    snap_f[k] = {f: r.get(f) for f in ("cat", "pid", "name", "phone", "doctor", "branch", "date", "kind", "step", "type",
                                                       "note", "verdict", "detail", "issue", "is_today", "referral", "age") if r.get(f) is not None}
                    snap_f[k]["seen"] = hm
            by_pid_f = defaultdict(list)
            for v in patients_all.values():
                for a in v:
                    by_pid_f[a["pid"]].append(a)
            fu_resolved = []
            for k, x in snap_f.items():
                if k in cur_fu:
                    continue
                ap = sorted(by_pid_f.get(x.get("pid"), []), key=lambda a: a["start"])
                try:
                    d0 = datetime.fromisoformat(x.get("date"))
                except Exception:
                    d0 = None
                same = next((a for a in ap if d0 and a["start"] == d0), None)
                nxt = next((a for a in ap if d0 and a["start"] > d0 and a["status"] not in ("canceled", "cancelled")), None)
                parts, by_ = [], ""
                if same and (same.get("note") or "").strip() and (same.get("note") or "").strip() != (x.get("note") or "").strip():
                    parts.append("الملحوظة اتحدّثت: " + (same.get("note") or "").strip()[:160])
                if nxt:
                    parts.append("اتحجز " + nxt["type"] + " يوم " + nxt["start"].strftime("%d/%m"))
                    by_ = nxt.get("by") or ""
                if same and not parts:
                    parts.append("الموعد اتعدّل: " + same["type"] + " · " + same["status"].title())
                if not same and not parts:
                    parts.append("الموعد اتشال / اتعدّل")
                if not x.get("fixed_at"):
                    x["fixed_at"] = hm
                fu_resolved.append(dict(x, key=k, what=" · ".join(parts), by=by_, at=x["fixed_at"]))
            followups["resolved"] = fu_resolved
            # 📞 مواعيد النهارده لسه Open (مش Confirmed) → تأكيد على مسئولة الشيفت الصباحي · بتتقفل لما الحالة تتغير
            tod_open = {}
            for v in patients_all.values():
                for a in v:
                    if a["start"].date() == today and a["doctor"].lower() not in SKIP_DOCS and a["status"] not in ("waiting list", "waiting", "note"):
                        k = a["pid"] + "|" + a["start"].isoformat()
                        tod_open[k] = a
            snap_o = seen.setdefault("today_open", {})
            for k, a in tod_open.items():
                if a["status"] == "open" and k not in snap_o:
                    snap_o[k] = {"pid": a["pid"], "name": a["name"], "phone": a["phone"], "doctor": a["doctor"], "branch": a["branch"],
                                 "time": a["start"].isoformat(), "type": a["type"]}
            plan["today_open"] = [dict(x, status=(tod_open[k]["status"].title() if k in tod_open else "Deleted"),
                                       done=(k not in tod_open or tod_open[k]["status"] != "open")) for k, x in snap_o.items()]
            # ⏰ اتأخر ربع ساعة ولسه ما عملش Check In (بيتسجل وقت ما المزامنة شافته) → تقييم: اتكتبت ملحوظة بالمتابعة ولا لأ
            snap_l = seen.setdefault("late", {})
            for k, a in tod_open.items():
                if a["status"] in ("open", "confirmed", "delayed") and now >= a["start"] + timedelta(minutes=15) and k not in snap_l:
                    snap_l[k] = {"pid": a["pid"], "name": a["name"], "phone": a["phone"], "doctor": a["doctor"], "branch": a["branch"],
                                 "time": a["start"].isoformat(), "type": a["type"], "seen": hm, "note0": (a.get("note") or "").strip()[:300]}
            late_ = []
            for k, x in snap_l.items():
                a = tod_open.get(k)
                nt = ((a or {}).get("note") or "").strip()
                rs = ((a or {}).get("reason") or "").strip()
                late_.append(dict({f: v for f, v in x.items() if f != "note0"}, status=(a["status"].title() if a else "Deleted"),
                                  note=nt[:300], reason=rs[:200],
                                  done=bool((nt and nt[:300] != x.get("note0", "")) or rs)))
            plan["late"] = late_
            # اللي اتعمل بالظبط: الميعاد اللي اتحجز / الحالة الجديدة
            by_pid = defaultdict(list)
            for v in patients_all.values():
                for a in v:
                    by_pid[a["pid"]].append(a)
            fmt = lambda a: f'{a["type"]} يوم {a["start"].strftime("%d/%m")} الساعة {a["start"].strftime("%H:%M")} مع {a["doctor"]}'
            for r in resolved:
                ap = sorted(by_pid.get(r.get("pid"), []), key=lambda a: a["start"])
                k = r["kind"]
                if k in ("waittoday", "waitnext"):
                    try:
                        d0 = datetime.fromisoformat(r.get("time")).date()
                    except Exception:
                        d0 = None
                    same = [a for a in ap if d0 and a["start"].date() == d0 and a["status"] not in ("waiting list", "waiting")]
                    if same:
                        a = same[-1]
                        r["what"] = (f'اتلغى' if a["status"] in ("canceled", "cancelled") else f'اتنقل من الويتنج: {a["status"].title()} الساعة {a["start"].strftime("%H:%M")} مع {a["doctor"]}')
                    else:
                        r["what"] = "اتشال من الويتنج"
                    continue
                if k == "stale":
                    cur = next((a for a in ap if a["start"].isoformat() == r.get("time")), None)
                    r["what"] = f'الموعد اتقفل: {cur["status"].title()}' if cur else "الموعد اتقفل / اتمسح"
                    continue
                if k == "miss" and any(a["start"].date() == today and a["status"] in LIVE_TODAY for a in ap):
                    r["what"] = "اتحجزله النهارده / جه النهارده"; continue
                fut = [a for a in ap if a["start"] > now and a["status"] not in NOT_FUTURE and a["doctor"].lower() not in SKIP_DOCS]
                if k == "eval":
                    fut = [a for a in fut if a["type"] in EVAL_TYPES] or fut
                if k in ("kashf", "kashf0"):
                    fut = [a for a in fut if _is_pt(a["type"]) or (a["type"] in EVAL_TYPES and "amgad" in (a["doctor"] or "").lower())] or fut
                if k == "debt":
                    r["what"] = "اتدفع الباقي على Medicolize"; continue
                if k == "stalefin":
                    r["what"] = "كلمة «منقطع» اتمسحت من التفاصيل"; continue
                if k == "svc":
                    r["what"] = "الخدمة الناقصة اتحجزت"; continue
                if k == "drop":
                    fa_ = [a for a in ap if _fu_kind(a["type"]) == "final" and a["status"] not in ("canceled", "cancelled")]
                    if fa_ and not fut:
                        r["what"] = "اتعمل منقطع نهائي" + (": " + (fa_[-1].get("note") or "").strip()[:120] if (fa_[-1].get("note") or "").strip() else " (من غير سبب مكتوب)"); continue
                r["what"] = ("اتحجز " + fmt(fut[0])) if fut else "اتحلّت على السيستم"
            plan["resolved"] = resolved
            _os.makedirs(".session", exist_ok=True)
            _json.dump(seen, open(fn, "w", encoding="utf-8"), ensure_ascii=False)
        except Exception as e:
            print(f"⚠️ plan resolved: {e}")
        plan["stale_open"].sort(key=lambda x: x["time"], reverse=True)
    except Exception as e:
        print(f"⚠️ plan: {e}")

    # ── إلغاء / غياب ورا بعض (الصفحة بتطابقهم مع شيت التثبيتات بالاسم) ──
    streaks = []
    for appts in patients.values():
        past = sorted([a for a in appts if a["start"] <= now], key=lambda a: a["start"], reverse=True)
        # نحسب باليوم: أي يوم فيه حضور = يوم حضور (حتى لو فيه ميعاد تاني اتلغى نفس اليوم)
        by_day = defaultdict(list)
        for a in past:
            by_day[a["start"].date()].append(a)
        misses = []
        for day in sorted(by_day, reverse=True):
            day_appts = by_day[day]
            if any(a["status"] in ATTENDED for a in day_appts):
                break                      # أول يوم حضور يقفل العداد
            day_miss = [a for a in day_appts if a["status"] in MISS_ONLY]
            if day_miss:
                misses.append(day_miss[-1])  # Waiting / Open / Note بيتجاهلوا
        if len(misses) < STREAK_MIN:
            continue
        if (today - misses[0]["start"].date()).days > STREAK_RECENT:
            continue
        att = [a for a in past if a["status"] in ATTENDED]
        nxt = sorted([a for a in appts if a["start"] > now and a["status"] in BOOKED], key=lambda a: a["start"])
        streaks.append({
            "name": misses[0]["name"], "phone": misses[0]["phone"], "pid": misses[0]["pid"],
            "doctor": misses[0]["doctor"], "branch": misses[0]["branch"],
            "streak": len(misses),
            "misses": [{"date": m["start"].date().isoformat(), "status": m["status"].title(),
                        "doctor": m["doctor"]} for m in misses[:6]],
            "last_attended": att[0]["start"].date().isoformat() if att else "",
            "next_appt": nxt[0]["start"].isoformat() if nxt else "",
            "next_status": nxt[0]["status"].title() if nxt else "",
            **info(appts),
        })
    streaks.sort(key=lambda x: (x["misses"][0]["date"], x["streak"]), reverse=True)   # آخر إلغاء الأحدث فوق

    # 🔁 لغى أو ما جاش مرتين أو أكتر ورا بعض (باليوم) وما جاش من ساعتها، وقدامه موعدين محجوزين أو أكتر
    recur_cancel = []
    for appts in patients.values():
        real = [a for a in appts if not _fu_kind(a["type"]) and a["status"] not in ("note", "waiting list", "waiting")]
        by_day = defaultdict(list)
        for a in real:
            if a["start"] <= now:
                by_day[a["start"].date()].append(a)
        misses, last_att = [], None
        for day in sorted(by_day, reverse=True):
            if any(a["status"] in ATTENDED for a in by_day[day]):
                last_att = day
                break                      # أول يوم حضور يقفل العداد
            dm = [a for a in by_day[day] if a["status"] in MISS_ONLY]
            if dm:
                misses.append(dm[-1])
        fut = sorted([a for a in real if a["start"] > now and a["status"] in BOOKED], key=lambda a: a["start"])
        if len(misses) < 2 or len(fut) < 2 or (today - misses[0]["start"].date()).days > 60:
            continue
        f0 = fut[0]
        recur_cancel.append({
            "name": f0["name"], "phone": f0["phone"], "pid": f0["pid"], "doctor": f0["doctor"], "branch": f0["branch"],
            "lost": len(misses), "cancels": sum(1 for a in misses if a["status"] in ("canceled", "cancelled")),
            "noshows": sum(1 for a in misses if a["status"] in ("no show", "noshow")),
            "last_attended": last_att.isoformat() if last_att else "",
            "misses": [{"date": a["start"].date().isoformat(), "status": a["status"].title(), "doctor": a["doctor"]} for a in misses[:6]],
            "future": [{"time": a["start"].isoformat(), "type": a["type"], "doctor": a["doctor"], "status": a["status"].title(), "aid": a.get("aid") or ""} for a in fut[:8]],
            "future_n": len(fut), "all_confirmed": all(a["status"] == "confirmed" for a in fut[:3]),
            **info(appts),
        })
    recur_cancel.sort(key=lambda x: (-x["lost"], x["future"][0]["time"]))

    # 📋 نتيجة تقييم الجلسة الأخيرة: كل مريض حضر «تقييم الجلسة الأخيرة» النهارده → Dalia (الهرم) / Bassant (الدقي) تختار هيجدد / هيفكر / هيوقف
    #    pkg = اتفتحتله فاتورة باقة ودفع فيها النهارده · fu = اتحجزله «متابعه» خلال أسبوع (للي هيفكر / قال هيجدد وما فتحش)
    eval_out = []
    try:
        days_ = [today]                                 # النهارده + آخر 7 أيام شغل (الجمعة إجازة): 1 = امبارح (مراجعة) · 2+ = الأيام اللي فاتت (مراجعة مستقلة)
        d_ = today
        while len(days_) < 22:                          # 8+ (لحد 3 أسابيع) = بس لمتابعة «قال هيجدد» (الصفحة بتتجاهل الباقي)
            d_ -= timedelta(days=1)
            if d_.weekday() != 4:
                days_.append(d_)
        for v in patients_all.values():
            for y_, day_ in enumerate(days_):
                ev = [a for a in v if a["start"].date() == day_ and "تقييم الجلس" in (a["type"] or "").replace("ة", "ه")
                      and a["status"] in ATTENDED]
                if not ev:
                    continue
                a0 = ev[0]; pid_ = a0.get("pid") or ""
                fu = [a for a in v if day_ < a["start"].date() <= day_ + timedelta(days=8) and _fu_kind(a["type"]) and a["status"] not in NOT_FUTURE]
                nx = min((a for a in v if a["start"].date() > today and _is_pt(a["type"]) and a["status"] not in NOT_FUTURE), key=lambda a: a["start"], default=None)
                # كمّل فعلاً: حضر جلسة علاج طبيعي بعد يوم التقييم (باقة جديدة أو جلسات منفردة)
                at_ = min((a for a in v if day_ < a["start"].date() <= today and _is_pt(a["type"]) and a["status"] in ATTENDED), key=lambda a: a["start"], default=None)
                # 📅 جلسة محجوزة بعد التقييم (النهارده أو بعده) · ❌ آخر جلسة كانت محجوزة بعد التقييم وما جاش
                bk_ = min((a for a in v if a["start"].date() > day_ and a["start"].date() >= today and _is_pt(a["type"])
                           and a["status"] not in NOT_FUTURE and a["status"] not in ATTENDED), key=lambda a: a["start"], default=None)
                ms_ = max((a for a in v if day_ < a["start"].date() <= today and _is_pt(a["type"]) and a["status"] != "note"
                           and (a["status"] in MISS_ONLY or (a["start"].date() < today and a["status"] not in ATTENDED))), key=lambda a: a["start"], default=None)
                eval_out.append({"pid": pid_, "name": a0["name"], "phone": a0["phone"], "doctor": a0["doctor"], "branch": a0["branch"],
                                 "time": a0["start"].isoformat(), "d": day_.isoformat(), "y": y_,
                                 "pkg": 1 if any(day_ <= d <= today for d in paid_pk.get(pid_, [])) else 0,
                                 "pko": 1 if any(day_ <= d <= today for d in open_pk.get(pid_, [])) else 0,
                                 "fu": fu[0]["start"].date().isoformat() if fu else "", "next": nx["start"].isoformat()[:16] if nx else "",
                                 "att": at_["start"].date().isoformat() if at_ else "",
                                 "bk": bk_["start"].isoformat()[:16] if bk_ else "", "ms": ms_["start"].date().isoformat() if ms_ else ""})
    except Exception as e:
        print(f"⚠️ eval_out: {e}")

    # 🛑 مكتوب في ملحوظة أي ميعاد النهارده إنه هيوقف / مسافر / مش هيكمل → لو لسه محجوزله مواعيد جاية (أو مثبت — الصفحة بتشوف الشيت)
    #    المهمة: الغي مواعيده الجاية + شيله من شيت التثبيت. had_future = كان ليه مواعيد جاية النهارده (عشان لما تتلغى تتحسب 🤖)
    STOP_RE = re.compile(r"وقف(?!ل)|موقف|مش (?:هي|هت|ه)?كمل|مش هيكمل|مش هتكمل|سافر|مسافر|هيسافر|هتسافر|هايسافر")
    RENEW_NOTE_RE = re.compile(r"تجديد|جدد|يجدد|هيجدد|هتجدد|جددت|باق[ةه] جديد|حجز باق|حجزت باق|فتح باق|فتحت باق")
    stop_notes = []
    try:
        import os as _os, json as _json
        fn_ = _os.path.join(".session", "stop_seen.json")
        try:
            sseen = _json.load(open(fn_, encoding="utf-8"))
        except Exception:
            sseen = {}
        if sseen.get("date") != today.isoformat():
            sseen = {"date": today.isoformat(), "had": {}}
        for v in patients_all.values():
            tod = [a for a in v if a["start"].date() == today and STOP_RE.search((a.get("note") or ""))]
            if not tod:
                continue
            if any(RENEW_NOTE_RE.search(a.get("note") or "") for a in v if a["start"].date() == today):
                continue   # «تجديد جلستين وهيسافر» = جدد → مواعيده الجاية صح، مش هيوقف
            a0 = sorted(tod, key=lambda a: a["start"])[-1]
            fut = sorted([a for a in v if a["start"] > now and a["status"] in BOOKED and not _fu_kind(a["type"])], key=lambda a: a["start"])
            pid_ = a0.get("pid") or ""
            if fut:
                sseen["had"][pid_] = 1
            ref = fut[0] if fut else next((a for a in sorted(v, key=lambda a: a["start"], reverse=True) if not _fu_kind(a["type"])), a0)
            stop_notes.append({"pid": pid_, "name": a0["name"], "phone": a0["phone"], "doctor": ref["doctor"], "branch": ref["branch"],
                               "note": (a0.get("note") or "").strip()[:200], "by": a0.get("by") or "", "ntype": a0["type"],
                               "future": [{"time": a["start"].isoformat(), "type": a["type"], "doctor": a["doctor"], "status": a["status"].title()} for a in fut[:6]],
                               "future_n": len(fut), "had_future": bool(sseen["had"].get(pid_))})
        _os.makedirs(".session", exist_ok=True)
        _json.dump(sseen, open(fn_, "w", encoding="utf-8"), ensure_ascii=False)
    except Exception as e:
        print(f"⚠️ stop notes: {e}")

    # 💸 ملحوظات الدفع المكتوبة على المريض في Medicolize (ملحوظة الموعد آخر 45 يوم + تفاصيل المريض) → بتظهر في مهام التحصيل وأداة التحصيل
    PAY_RE = re.compile(r"دفع|هيدفع|يدفع|دافع|فلوس|باقي|متبقي|تحصيل|حصل|فاتور|انستا|insta|فودافون|كاش|تحويل|خصم|رصيد|مبلغ|جنيه")
    pay_notes, soon, fu_notes, appt_notes = {}, [], {}, {}
    note_today = {}   # 📝 ملحوظة اتكتبت/اتعدّلت النهارده على أي موعد للمريض في Medicolize → المهام اللي بتتقفل بملحوظة تتقفل بيها
    for v in patients_all.values():
        pid_ = next((a["pid"] for a in v if a.get("pid")), "")
        if not pid_:
            continue
        L = []
        for a in sorted(v, key=lambda a: a["start"], reverse=True):
            if a["start"].date() < today - timedelta(days=45) or a["start"].date() > today + timedelta(days=30):
                continue
            nt = (a.get("note") or "").strip()
            if nt and PAY_RE.search(nt) and not any(x["note"] == nt[:200] for x in L):
                L.append({"d": a["start"].date().isoformat(), "note": nt[:200], "by": a.get("by") or ""})
        pn = next(((a.get("pnote") or "").strip() for a in v if (a.get("pnote") or "").strip()), "")
        if pn and PAY_RE.search(pn):
            L.append({"d": "", "note": pn[:200], "by": "تفاصيل المريض"})
        if L:
            pay_notes[pid_] = L[:3]
        for x in v:
            nt_ = (x.get("note") or "").strip()
            up_ = x.get("upd")
            if nt_ and up_ and up_.astimezone(CAIRO).date() == today and (pid_ not in note_today or up_.isoformat() > note_today[pid_][2]):
                note_today[pid_] = [nt_[:200], x.get("ub") or "", up_.isoformat()]
        # 📝 ملحوظة كل موعد (آخر 3 أسابيع → أسبوعين قدام) — بتظهر في سهم «مواعيده آخر أسبوعين»
        for x in v:
            nt_ = (x.get("note") or "").strip()
            if nt_ and x.get("aid") and today - timedelta(days=21) <= x["start"].date() <= today + timedelta(days=14):
                appt_notes[x["aid"]] = nt_[:160]
        if any(today < a["start"].date() <= today + timedelta(days=7) and a["status"] in LIVE_TODAY for a in v):
            soon.append(pid_)
        # 📝 آخر ملحوظة على موعد متابعة (آخر 60 يوم) — بتظهر في كارت المثبتين (وبتفضل بعد ما يتشالوا من التثبيت)
        fu_ = [x for x in v if _fu_kind(x["type"]) and (x.get("note") or "").strip() and today - timedelta(days=60) <= x["start"].date() <= today]
        if fu_:
            lf = max(fu_, key=lambda x: x["start"])
            ph9 = "".join(ch for ch in (lf.get("phone") or "") if ch.isdigit())[-9:]
            if len(ph9) >= 8:
                fu_notes[ph9] = {"d": lf["start"].date().isoformat(), "type": lf["type"], "note": (lf.get("note") or "").strip()[:250], "by": lf.get("by") or ""}

    # ── 📋 زيارة د. أمجد للدقي: قايمة ثابتة لليوم ده (بتتجمع من كل sync — اللي يتحجز معاه يفضل باين ✅) ──
    dokki_visit = None
    try:
        vd = amgad_dokki_next
        if vd:
            byp = defaultdict(list)
            for v in patients.values():
                for a in v:
                    if a.get("pid"):
                        byp[a["pid"]].append(a)
            prev = {}
            try:
                old = _json.load(open("alerts.json", encoding="utf-8")).get("dokki_visit") or {}
                if old.get("date") == vd:
                    prev = {x["pid"]: x for x in old.get("items") or []}
            except Exception:
                pass
            it = {}
            def put(pid, name, phone, sec, info):
                x = it.get(pid) or prev.get(pid) or {"pid": pid, "name": name, "phone": phone, "sec": [], "info": {}}
                x = dict(x, sec=list(x.get("sec") or []), info=dict(x.get("info") or {}))
                if sec not in x["sec"]:
                    x["sec"].append(sec)
                x["info"][sec] = info
                it[pid] = x
            for x in amgad_eval:
                if not x["after"] and not x.get("next"):   # كشف بس وما جاش ولا جلسة ومالوش ميعاد → محتاج يبدأ علاج، مش تقييم
                    put(x["pid"], x["name"], x["phone"], "kashf", {"dr": x["kashf"]["doctor"], "since": (today - date.fromisoformat(x["kashf"]["date"])).days})
                    it[x["pid"]]["sec"] = [z for z in it[x["pid"]]["sec"] if z != "eval"]
                    it[x["pid"]]["info"].pop("eval", None)
                    continue
                put(x["pid"], x["name"], x["phone"], "eval", {"kd": x["kashf"]["date"], "kdr": x["kashf"]["doctor"], "after": x["after"]})
            for x in finished:
                if x.get("branch") == "FIX ZONE" and not x.get("next"):
                    put(x["pid"], x["name"], x["phone"], "fin", {"dr": x.get("doctor"), "since": x.get("days_since")})
            for x in dropped:
                if x.get("branch") == "FIX ZONE" and not x.get("next_appt"):
                    put(x["pid"], x["name"], x["phone"], "drop", {"dr": x.get("doctor"), "since": x.get("days_since")})
            for x in kashf_pending:
                if x.get("branch") == "FIX ZONE" and not x.get("next_pt") and not x.get("sessions_after"):
                    put(x["pid"], x["name"], x["phone"], "kashf", {"dr": x.get("doctor"), "since": x.get("days_since")})
            # 🔚 آخر الباقة في الدقي: فاضله جلسة أو اتنين في باقته وبييجي (ليه ميعاد جاي) ومحدش حجزله مع د. أمجد → قيّمه قبل ما يخلّص عشان يجدد
            for v in patients.values():
                try:
                    ap0 = [a for a in v if a.get("pid")]
                    if not ap0:
                        continue
                    last = max(ap0, key=lambda a: a["start"])
                    if last["branch"] != "FIX ZONE":
                        continue
                    ps = pkg_state(ap0, upto_incl=True)
                    size, done = ps.get("size") or 0, ps.get("done") or 0
                    if size < 6 or not (size - 2 <= done < size):
                        continue
                    # كلهم يظهروا (حتى اللي مالوش ميعاد جاي، واللي اتحجز معاك بيظهر ✅) — آخر جلسة واللي قبلها لازم يتشافوا
                    lpt = max((a for a in ap0 if a["status"] in ATTENDED and (a["doctor"] or "").strip().lower() != "follow up"), key=lambda a: a["start"], default=last)
                    put(ap0[0]["pid"], lpt["name"], lpt["phone"], "end", {"done": done, "size": size, "dr": lpt["doctor"]})
                except Exception:
                    pass
            for pid, x in prev.items():
                if pid not in it:
                    it[pid] = x
            items = []
            for pid, x in it.items():
                ap = byp.get(pid) or []
                live = [a for a in ap if a["start"].date() >= today and a["status"] in LIVE_TODAY and a["branch"] == "FIX ZONE"]
                amg = min((a for a in live if is_amg(a)), key=lambda a: a["start"], default=None)
                come = min((a for a in live if a["start"].date().isoformat() == vd), key=lambda a: a["start"], default=None)
                nxa = min((a for a in live if a["start"].date() > today), key=lambda a: a["start"], default=None)
                lst = max((a["start"] for a in ap if a["status"] in ATTENDED and a["start"].date() <= today), default=None)
                x = dict(x, amg=(amg["start"].isoformat() if amg else (x.get("amg") if x.get("amg") and x["amg"][:10] < today.isoformat() else None)),
                         amgt=(amg["type"] if amg else (x.get("amgt") if x.get("amg") and x["amg"][:10] < today.isoformat() else None)),
                         come=({"t": come["start"].isoformat(), "dr": come["doctor"]} if come else None),
                         nx=({"t": nxa["start"].isoformat(), "dr": nxa["doctor"]} if nxa else None),
                         up=[[a["start"].isoformat(), a["doctor"]] for a in sorted((a for a in live if a["start"].date() > today), key=lambda a: a["start"])[:6]],
                         last=(lst.date().isoformat() if lst else None),
                         days=sorted({a["start"].weekday() for a in ap if a["status"] in ATTENDED and a["branch"] == "FIX ZONE"
                                      and today - timedelta(days=35) <= a["start"].date() <= today}))   # أيامه المعتادة (الاتنين=0)
                items.append(x)
            dokki_visit = {"date": vd, "items": items}
    except Exception as e:
        print(f"⚠️ dokki_visit: {e}")
    # ── 📋 زيارة د. أمجد للهرم (يوم الشغل الجاي): ساعاته من مواعيده هناك (ولو عنده دقي نفس اليوم: بعد آخر ميعاد هناك بنص ساعة)
    #    + المرضى المستنيين تقييم منه (كشف مع دكتور تاني / 6 جلسات) وجايين اليوم ده — المشرفة تحجزلهم قبلها بيوم ──
    haram_visit = None
    try:
        vd = nwd
        isA = lambda a: "amgad" in (a["doctor"] or "").lower() or "أمجد" in (a["doctor"] or "")
        DEAD = ("canceled", "cancelled", "note", "no show", "noshow")
        mm = lambda a: a["start"].hour * 60 + a["start"].minute
        hs, ds, byp2 = [], [], defaultdict(list)
        for v in patients_all.values():
            for a in v:
                if a["start"].date() != vd or a["status"] in DEAD:
                    continue
                if a.get("pid"):
                    byp2[a["pid"]].append(a)
                if isA(a):
                    (hs if a["branch"] == "BODYFIX Center" else ds if a["branch"] == "FIX ZONE" else []).append(a)
        if hs:
            w0, w1 = min(mm(a) for a in hs), max(mm(a) + 15 for a in hs)
            if ds:
                d0, d1 = min(mm(a) for a in ds), max(mm(a) + 15 for a in ds)
                if d1 <= w0 + 60:
                    w0 = d1 + 30                       # جاي من الدقي
                elif d0 >= w1:
                    w1 = d0 - 30                       # رايح الدقي بعدها
            its = []
            for x in eval_pending:
                if x.get("branch") != "BODYFIX Center":
                    continue
                ap = byp2.get(x["pid"]) or []
                come = min((a for a in ap if not isA(a) and a["type"] not in EVAL_TYPES and (a["doctor"] or "").strip().lower() != "follow up"), key=lambda a: a["start"], default=None)
                amg = min((a for a in ap if isA(a)), key=lambda a: a["start"], default=None)
                its.append({"pid": x["pid"], "name": x["name"], "phone": x["phone"], "why": "kashf" if x.get("kashf_other") else "n6",
                            "kdr": (x.get("kashf_other") or {}).get("doctor"), "n6": x.get("n6"),
                            "come": ({"t": come["start"].isoformat(), "dr": come["doctor"]} if come else None),
                            "amg": (amg["start"].isoformat() if amg else None)})
            haram_visit = {"date": vd.isoformat(), "win": [w0, w1],
                           "slots": [[a["start"].isoformat(), a["type"], a["status"], a["name"]] for a in sorted(hs, key=lambda a: a["start"])],
                           "items": its}
    except Exception as e:
        print(f"⚠️ haram_visit: {e}")

    # ── 🔍 ملفات مريض مكررة على Medicolize: نفس رقم التليفون (أو نفس الاسم بالظبط) على أكتر من ملف ──
    dup_pts = []
    try:
        byp2 = defaultdict(list)
        for v in patients_all.values() if patients_all else patients.values():
            for a in v:
                if a.get("pid"):
                    byp2[a["pid"]].append(a)
        info2 = {}
        for pid, ap in byp2.items():
            last = max(ap, key=lambda a: a["start"])
            att = [a for a in ap if a["status"] in ATTENDED]
            info2[pid] = {"pid": pid, "name": last["name"], "phone": (last["phone"] or "").replace("+2_", "").replace("_", ""),
                          "n": len(att), "last": (max(a["start"] for a in att).date().isoformat() if att else ""),
                          "br": last["branch"], "recent": any(a["start"].date() >= today - timedelta(days=120) for a in ap)}
        nm = lambda n: _re.sub(r"\s+", " ", (n or "").replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")).strip()
        # الاسم لازم يبقى قريب: نفس الاسم، أو أول اسمين زي بعض وواحد منهم بداية التاني / فيهم 3 أسامي مشتركة
        #   نفس الرقم + الاسم قريب (أول اسم زي بعض و2 مشتركين) = يطلع · نفس الرقم + أسامي بعيدة (أسرة واحدة بتستخدم رقم واحد) = ما يطلعش
        def _tok(n):   # «عبد الله» / «ابو بكر» = اسم واحد
            out, w = [], nm(n).split()
            i = 0
            while i < len(w):
                if w[i] in ("عبد", "ابو", "أبو", "بن", "ابن", "ال") and i + 1 < len(w):
                    out.append(w[i] + " " + w[i + 1]); i += 2
                else:
                    out.append(w[i]); i += 1
            return out
        tk = {pid: _tok(x["name"]) for pid, x in info2.items()}
        phk = {pid: "".join(ch for ch in x["phone"] if ch.isdigit())[-9:] for pid, x in info2.items()}
        def similar(a, b):
            A, B = tk[a], tk[b]
            if len(A) < 2 or len(B) < 2:
                return False
            same_ph = len(phk[a]) >= 8 and phk[a] == phk[b]
            if A == B:
                return same_ph or len(A) >= 3          # اسم من كلمتين بس متكرر بأرقام مختلفة = غالباً ناس مختلفين
            # اسم بداية التاني بالترتيب (زي «سارة احمد» و«سارة احمد علي») — 3 أسامي على الأقل لو الأرقام مختلفة
            pre = A[:len(B)] == B or B[:len(A)] == A
            if pre and (same_ph or min(len(A), len(B)) >= 3):
                return True
            # نفس الرقم + أول اسمين زي بعض (غلطة كتابة في الباقي، زي «جبرنا/جبران»)
            return same_ph and A[:2] == B[:2]
        cand = defaultdict(set)
        for pid in info2:
            if len(phk[pid]) >= 8:
                cand[("p", phk[pid])].add(pid)
            if len(tk[pid]) >= 2:
                cand[("n", " ".join(tk[pid][:2]))].add(pid)
        par = {}
        def f(x):
            while par.get(x, x) != x:
                x = par[x]
            return x
        linked = set()
        for (k, _), pids in cand.items():
            L = list(pids)
            for i1 in range(len(L)):
                for i2 in range(i1 + 1, len(L)):
                    a, b = L[i1], L[i2]
                    if similar(a, b):
                        ra, rb = f(a), f(b)
                        if ra != rb:
                            par[ra] = rb
                        linked.update((a, b))
        cl = defaultdict(list)
        for pid in linked:
            cl[f(pid)].append(pid)
        for root, pids in cl.items():
            if len(pids) < 2 or not any(info2[p]["recent"] for p in pids):
                continue
            same = len({phk[p] for p in pids}) == 1 and len(phk[pids[0]]) >= 8
            dup_pts.append({"kind": "phone" if same else "name", "pts": sorted((info2[p] for p in pids), key=lambda x: x["last"], reverse=True)})
        dup_pts.sort(key=lambda g: (g["kind"] != "phone", -max(x["n"] for x in g["pts"])))
        print(f"🔍 ملفات مكررة: {len(dup_pts)}")
    except Exception as e:
        print(f"⚠️ dup_pts: {e}")

    # ── ℹ️ ملخص المريض: سجل المتابعات (آخر 6) + الغياب/الاعتذار آخر 90 يوم — للي ليهم باقة/ميعاد بس ──
    pt_extra = {}
    try:
        want = {r[15] for r in pt_index if len(r) > 15 and r[15]}
        for v in patients.values():
            if not v or v[0].get("pid") not in want:
                continue
            pid = v[0]["pid"]
            fu = sorted((a for a in v if _fu_kind(a["type"]) and a["start"].date() <= today + timedelta(days=30)), key=lambda a: a["start"])[-6:]
            r90 = [a for a in v if today - timedelta(days=90) <= a["start"].date() <= today]
            ns = sum(1 for a in r90 if "no" in a["status"] and "show" in a["status"])
            ca = sum(1 for a in r90 if "cancel" in a["status"])
            # آخر 4 مواعيد + أقرب 2 جايين (غير المتابعة) · بيشتغل مع مين = أكتر أخصائي حضر معاه آخر 30 يوم
            real = [a for a in v if not _fu_kind(a["type"]) and (a["doctor"] or "").strip().lower() != "follow up"]
            past = sorted((a for a in real if a["start"].date() <= today), key=lambda a: a["start"])[-4:]
            nxt = sorted((a for a in real if a["start"].date() > today and a["status"] in LIVE_TODAY), key=lambda a: a["start"])[:2]
            w30 = Counter(a["doctor"] for a in real if a["status"] in ATTENDED and today - timedelta(days=30) <= a["start"].date() <= today and a["doctor"])
            ap = lambda a: [a["start"].isoformat()[:16], a["type"], a["doctor"], a["status"]]
            pt_extra[pid] = {"fu": [[a["start"].date().isoformat(), _fu_kind(a["type"]), (a.get("note") or "")[:200], a.get("by") or "", a["status"]] for a in fu],
                             "ns": ns, "ca": ca, "ap": [ap(a) for a in reversed(past)], "nx": [ap(a) for a in nxt],
                             "wk": [[d, n] for d, n in w30.most_common(2)]}
    except Exception as e:
        print(f"⚠️ pt_extra: {e}")

    starts = [a["start"].date() for v in patients.values() for a in v]
    # 📊 لقطة آخر اليوم لكل فرع (بتتحدث مع كل سحب — آخر سحب في اليوم = اللي فضل): تأكيد مواعيد بكره + تقييم الجلسة الأخيرة لبكره
    #    عشان كارت المدير «المسائي أسبوع بأسبوع» (مين كان على الشيفت بيتقري من خطة اليوم)
    staff_kpi = {}
    try:
        import json as _jsk
        try:
            staff_kpi = (_jsk.load(open("alerts.json", encoding="utf-8")).get("staff_kpi") or {})
        except Exception:
            staff_kpi = {}
        snap = {}
        for b in ("BODYFIX Center", "FIX ZONE"):
            tc = [x for x in plan.get("tomorrow_confirm", []) if x.get("branch") == b]
            rn = [x for x in renew_next if x.get("branch") == b]
            snap[b] = {"cn": len(tc), "cok": sum(1 for x in tc if str(x.get("status", "")).lower() == "confirmed"),
                       "cx": sum(1 for x in tc if str(x.get("status", "")).lower().startswith("cancel")),
                       "rn": len(rn), "rok": sum(1 for x in rn if x.get("eval_booked")),
                       "at": now.strftime("%H:%M")}
        staff_kpi[today.isoformat()] = snap
        for k in sorted(staff_kpi)[:-60]:
            staff_kpi.pop(k, None)
    except Exception as e:
        print(f"⚠️ staff_kpi: {e}")
    return {
        "generated_at": now.isoformat(),
        "history_from": min(starts).isoformat() if starts else "",
        "today": today.isoformat(),
        "last_week": last_week.isoformat(),
        "rules": {"drop_days": DROP_DAYS, "regular_window": REGULAR_WINDOW,
                  "regular_min_days": REGULAR_MIN, "recent_days": RECENT_DAYS,
                  "streak_min": STREAK_MIN, "streak_recent_days": STREAK_RECENT,
                  "lookback_days": LOOKBACK_DAYS},
        "dropped": dropped,
        "streaks": streaks,
        "recur_cancel": recur_cancel,
        "stop_notes": stop_notes,
        "eval_out": eval_out,
        "today_no_next": no_next,
        "stale_final": stale_final,
        "missing_today": missing_today,
        "svc_gap": svc_gap,
        "noinv": _noinv(today),
        "kashf_pending": kashf_pending,
        "kashf_risk": kashf_risk,
        "followups": followups,
        "sudden": sudden,
        "milestones": milestones,
        "pt_index": pt_index,
        "ref_stats": ref_stats,
        "ref_pts": ref_pts,
        # 📵 دليل الأرقام لكل مرضى Medicolize (آخر سنة): آخر 10 أرقام → [الاسم، آخر يوم جه العيادة لأي خدمة] — المكالمة الفايتة تتقفل لو جه بعدها
        "ph_dir": _ph_dir(patients_all, today),
        # 📵 مواعيد اتحجزت آخر 62 يوم (نفس مدة سجل المكالمات) بالرقم (آخر 10 أرقام) → مهمة «مكالمة فايتة» تتقفل لو اتحجزله ميعاد بعد المكالمة
        "booked_ph": sorted({(re.sub(r"\D", "", ph or "")[-10:], int(a["created"].timestamp() * 1000), a["start"].strftime("%Y-%m-%dT%H:%M"))
                             for v in patients_all.values() for a in v for ph in {a["phone"], a.get("phone2")}
                             if a.get("created") and a["created"].astimezone(CAIRO).date() >= today - timedelta(days=62)
                             and len(re.sub(r"\D", "", ph or "")) >= 10 and a["status"] not in ("canceled", "cancelled")}),
        "renew_today": renew_today,
        "renew_next": renew_next,
        "reeval_next": reeval_next,
        "finished_packages": finished,
        "eval_renew": eval_renew,
        "eval_due": eval_due,
        "amgad_eval": amgad_eval, "amgad_dokki_next": amgad_dokki_next, "dokki_visit": dokki_visit, "haram_visit": haram_visit, "dup_pts": dup_pts, "pt_extra": pt_extra, "amgad_dokki_usual": amgad_dokki_usual, "eval_pending": eval_pending,
        "plan": dict(plan, calls_today=calls_today, calls_hist=calls_hist, fu_last=fu_last, pay_notes=pay_notes, soon=soon, fu_notes=fu_notes, appt_notes=appt_notes, note_today=note_today),
        "cycle": CYCLE,
        "analysis": build_analysis(patients, today),
        "doc_perf": perf,
        "doc_perf_months": perf_month,
        "fu_stats": fus_,
        "pkg_end": sorted(PKG_END, key=lambda r: r[3], reverse=True),
        "pt_sched": pt_sched_,
        "day_counts": {k: {doc: dict(br) for doc, br in v.items()} for k, v in day_counts.items()},
        "staff_kpi": staff_kpi,
        "lost_stats": LS,
        "pkg_mism": sorted(PKG_MISM.values(), key=lambda x: (x["branch"], -abs(x["steps"] - x["att"]))),
    }
