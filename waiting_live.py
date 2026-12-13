# 🔔 تنبيه «ويتنج + دكاترة فاضيين» شبه لحظي: كل 10 دقايق بيقرا مواعيد النهارده بس من Medicolize (قراءة بس)
# وبيكتب data/waiting_live.json — من غير أسامي مرضى ولا تليفونات: دكتور · فرع · وقت · حالة · نوع، ونوع المريض (راجل/ست) للويتنج بس.
# + "p" = أول 12 حرف من sha256 لرقم المريض (مش الرقم نفسه) → كارت «⭐ مهم تشوفهم النهارده» بيطابق بيه الحالة اللحظية.
# الصفحة بتحسب الفاضي بنفس حسبة كارت «مواعيد فاضية» (شيت التثبيتات + الحضور).
# بيستخدم الجلسة المحفوظة بس — لو محتاجة دخول من جديد بيقف (الـ sync الكبير هو اللي بيعمل الدخول وكود الإيميل).
import os, sys, json, re, time, hashlib
from datetime import datetime, timedelta, timezone
os.environ.setdefault("SHEET_URL", ""); os.environ.setdefault("SHEET_KEY", "")
os.environ.setdefault("MZ_STATE", ".session/state.json")
import collect_sync as cs
from playwright.sync_api import sync_playwright

OUT = "data/waiting_live.json"
Q = ("query Q($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!,$filters:Filter)"
     "{createdAppointments(orderBy:$orderBy skip:$skip take:$take rangeDate:$rangeDate filters:$filters)"
     "{id start end status type doctor{name} branch{name} patient{id firstName}}}")
ST = {"CHECKEDIN": "Checked In", "INPROGRESS": "In Progress", "COMPLETED": "Completed", "CONFIRMED": "Confirmed",
      "DELAYED": "Delayed", "OPEN": "Open", "WAITING": "Waiting List", "CANCELED": "Canceled", "CANCELLED": "Canceled",
      "NOSHOW": "No Show", "NOTE": "Note"}


def appt_types():
    src = open("scraper.py", encoding="utf-8").read()
    m = re.search(r"APPOINTMENT_TYPES = (\{.*?\n\})", src, re.S)
    return eval(m.group(1)) if m else {}


# ── نوع المريض من الاسم الأول (Medicolize ما بيسجلوش) ──
def _n(s):
    s = re.sub(r"[ًٌٍَُِّْـ]", "", (s or "").strip())
    return s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")

FEMALE = set(map(_n, """
هند نورهان نور نوران اقبال فاطمه فاطمة هبه شيرين بركه اماني أماني ورده وفاء ريم نهى بسنت حنان منال ميرال رحاب ملك
مريم زينب سارة ساره ياسمين ياسمينا منى مني منار هدى سلمى ليلى ليلي سماح سمر سميرة سهام سهير سعاد سناء صفاء رشا رانيا
رنا رنيم روان رحمه رحمة رضوى رقية رقيه رغدة ريهام ريناد رهف رزان داليا دعاء دينا ديما جيهان جميلة جنى جنا جومانا جودي
هالة هاله هايدي هيام هيا هناء هدير هاجر غادة غاده نادية ناديه نجلاء نجوى نسرين نسمة نسمه نهال نيرة نيره نيفين نشوى
ايمان ايه اية آية اسماء أسماء اسراء إسراء امل أمل امنية أمنية اميرة أميرة انجي إنجي ابتسام الاء آلاء اروى اريج
عبير عزة عزه عفاف علا عليا عائشة عايدة عبلة عيشة عفت عواطف فايزة فرح فريدة فدوى فيروز كريمة كوثر لبنى لمياء لينا
لميس ليلى ماجدة مايسة مها مي ميار ميرنا مارينا مارتينا ماري مرفت ميرفت مروة مروه منة منه منيرة مديحة مديحه نعمة نعمه
هويدا وداد ولاء وئام يسرا يسرى يمنى شروق شيماء شهد شادية شاهيناز شريهان صابرين صباح صفية ضحى طيبة عزيزة تغريد تهاني
تسنيم تقى حبيبة حلا حياة حسناء حورية خديجة خلود خيرية دلال ذكرى رباب رجاء رحاب زهرة زهراء زيزي سوزان سوسن سيدة شرين
كاميليا كارمن كريستين مادونا ماجي نانسي نرمين نيرمين هبة إيمان إيناس ايناس بسمة بسمه بثينة بشرى بوسي تامي جيلان
""".split()))
MALE = set(map(_n, """
حمزه حمزة طلحه اسامه أسامة اسامة عبده طه مصطفى مصطفي يحيى يحي يحى موسى موسي عيسى عيسي مرتضى علاء بهاء ضياء زكريا
معاويه عطيه عطية حذيفه حذيفة عكرمه سلامه سلامة جمعه جمعة ربيع رضا
""".split()))


def gender(first):
    w = _n((first or "").split()[0] if (first or "").split() else "")
    if not w: return "?"
    if w in MALE: return "M"
    if w in FEMALE: return "F"
    if w.startswith("عبد") or w.startswith("ابو"): return "M"
    if w.endswith("ه") or w.endswith("اء"): return "F"
    return "M"


def main():
    T0 = time.time(); types = appt_types()
    cai = datetime.now(cs.TZ); day = cai.strftime("%Y-%m-%d")
    a = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=cs.TZ).astimezone(timezone.utc)
    rng = [a.strftime("%Y-%m-%dT%H:%M:%S.000Z"), (a + timedelta(days=1) - timedelta(milliseconds=1)).strftime("%Y-%m-%dT%H:%M:%S.999Z")]
    with sync_playwright() as p:
        try: br = p.chromium.launch(channel="chrome")
        except Exception: br = p.chromium.launch()
        st = os.environ["MZ_STATE"]
        if not os.path.exists(st):
            print("RESULT: skipped — no saved session"); return
        ctx = br.new_context(storage_state=st); pg = ctx.new_page(); SEEN = {}

        def on_req(r):
            try: b = r.post_data_json
            except Exception: return
            if isinstance(b, dict) and "query" in b and "url" not in SEEN:
                SEEN["url"] = r.url
                SEEN["h"] = {k: v for k, v in r.headers.items() if k[:2] == "x-" or k in ("content-type", "authorization")}
        pg.on("request", on_req)
        pg.goto(cs.SITE + "/calendar", wait_until="domcontentloaded", timeout=90000)
        for _ in range(60):
            if "url" in SEEN or "/auth/login" in pg.url: break
            pg.wait_for_timeout(500)
        if "url" not in SEEN:
            print("RESULT: skipped — saved session expired (the main sync logs in again)"); return
        rows = []
        for skip in range(0, 2000, 500):
            r = ctx.request.post(SEEN["url"], data={"query": Q, "variables": {"orderBy": "start-asc", "skip": skip, "take": 500,
                                 "rangeDate": rng, "filters": {"rangeDateKey": "start"}}}, headers=SEEN["h"], timeout=90000)
            j = r.json()
            if isinstance(j, dict) and j.get("errors"): raise RuntimeError("graphql error")
            part = cs.dec(j.get("data") if isinstance(j, dict) else j, "createdAppointments") or []
            rows += part
            if len(part) < 500: break
        br.close()
    out = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "date": day, "appts": []}
    for x in rows:
        o = {"id": x["id"], "start": x["start"], "end": x["end"], "status": ST.get(x.get("status"), x.get("status")),
             "type": types.get(x.get("type"), x.get("type")), "doctor": (x.get("doctor") or {}).get("name", ""),
             "branch": (x.get("branch") or {}).get("name", "")}
        pid = (x.get("patient") or {}).get("id")
        if pid: o["p"] = hashlib.sha256(str(pid).encode()).hexdigest()[:12]
        if o["status"] == "Waiting List":
            o["g"] = gender((x.get("patient") or {}).get("firstName"))
        out["appts"].append(o)
    os.makedirs("data", exist_ok=True)
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    w = sum(1 for o in out["appts"] if o["status"] == "Waiting List")
    print(f"RESULT: ok — {len(out['appts'])} appointments, {w} waiting, {time.time() - T0:.0f}s")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("RESULT: failed —", type(e).__name__); sys.exit(1)
