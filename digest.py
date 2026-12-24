# -*- coding: utf-8 -*-
"""ملخص آخر اليوم بالإيميل — بيشتغل بعد السحب وأداة التحصيل، مرة واحدة في اليوم بعد الساعة 9 بالليل.
المصادر: alerts.json (من السحب) · .session/digest_ctx.json (المواعيد + فواتير اليوم) · .session/paid.json (المدفوعات من التحصيل)
         · شيت التثبيتات (الشيفتات والمرضى المتثبتين) · شيت الغيابات."""
import json, os, re, smtplib, subprocess, urllib.request, urllib.parse
from collections import defaultdict, Counter
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

CAIRO = timezone(timedelta(hours=2))
DIGEST_HOUR = 23
DASH_URL = "https://amgadkhedrpt-cmd.github.io/bodyfixdash/"
SHEETS = {
    "BODYFIX Center": "https://script.google.com/macros/s/AKfycbx2zEjS2Bk3IT9NAQgounmv_YRNGCNvbgqt5sxkyVjkIlGbprO69rA3CmSdoqu_V3j_/exec",
    "FIX ZONE": "https://script.google.com/macros/s/AKfycbyAW7vO8RLqdUccJwn_7Pz1rXSwYwqt5D-dTezRuNBEll28CdqXKUuXxQzkrHgAa3De/exec",
}
ATT_URL = "https://script.google.com/macros/s/AKfycbz1IT5SQheUyc1OHYJW-MyA5ALGukul3guWqYSsNOcwjhZhVOFPng1fdfkkCE_yZYoy/exec"
BR_AR = {"BODYFIX Center": "الهرم", "FIX ZONE": "الدقي"}
PAY_KEY = {"BODYFIX Center": "haram", "FIX ZONE": "dokki"}
ATT_NAME_MAP = {'Abeer': 'Abeer Osman', 'Dr. Adel Ashraf': 'Adel Ashraf Abdullah', 'Dr. Ahmad Ibrahim': 'Ahmad Ibrahim', 'Dr. Ahmad': 'Ahmad Ibrahim',
                'Dr. Ahmad Mokhtar': 'Ahmad Mokhtar', 'Dr. Ahmed Ashraf': 'Ahmed Ashraf', 'Dr. Alaa Harfoush': 'Alaa Harfoush',
                'Dr. Mohammad Reda': 'Mohamed Reda', 'Dr. Sara Hussein': 'Sarah Hussein', 'Dr. Yasmin Ayman': 'Yasmin Ayman',
                'Dr. Yasmin Mohamad': 'Yasmin Mohammad', 'Dr. Yasmin Sakr': 'Yasmin Sakr', 'Gomaa Mohammad': 'Gomaa Mohammad', 'Hisham': 'Hisham',
                'Mahmoud El Kashef': 'Mahmoud El Kashef', 'Mahmoud Gomaa': 'Mahmoud Gomaa', 'Malak Ashour': 'Malak Ashour', 'Malak': 'Malak Mohammad',
                'Mohammad Alaa': 'Mohammad Alaa', 'Roba': 'Roba', 'Sarah Ahmad': 'Sara Ahmad', 'Shorouk': 'Sherouk', 'Basmala': 'Basmala',
                'Ola Mohammad': 'Ola Mohammad', 'Ahmad Abdelaal': 'Ahmad Abdelaal', 'Dr. Abdelrahman Abdelbaset': 'Abdelrahman Abdelbaset',
                'Georgina': 'Georgina Farid', 'Dr. Mona Magdy': 'Mona Magdy', 'Dr. Martina': 'Martina Monis', 'Dr. Manar': 'Manar Magdy',
                'Nayera Mahmoud': 'Nayera'}
ATTENDED = {"completed", "checked in", "checkedin", "in progress", "inprogress"}
ACTIVE = ATTENDED | {"confirmed", "open", "delayed", "note"}            # بيشغل ساعة في جدول الدكتور
DAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]          # datetime.weekday()
SLIM_SESS = {"Cavitation": "Cavitation", "RF": "RF", "Cryo-blade": "Cryo-blade", "Cryo-Air": "Cryo-Air", "Cryo": "Cryo",
             "Excilis": "Excilis", "جلسه تصريف ليمفاوي": "تصريف ليمفاوي", "أجهزه": "أجهزه"}

H = lambda x: str(x if x is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
money = lambda v: f"{int(round(v or 0)):,}"



def link_patients(html, alerts):
    """🔗 أسامي المرضى في الإيميل تبقى لينك لملفهم على Medicolize — الاسم بيتعرف من بيانات التنبيهات (لو الاسم متكرر لمريضين مش بيتحول)."""
    import html as _h
    M = {}
    def put(n, pid):
        n = (n or "").strip()
        if len(n.split()) < 2 or not re.fullmatch(r"[0-9a-f-]{36}", str(pid or "")):
            return
        M[n] = pid if M.get(n, pid) == pid else "x"
    def walk(v, d=0):
        if d > 5 or v is None:
            return
        if isinstance(v, list):
            for x in v: walk(x, d + 1)
        elif isinstance(v, dict):
            if v.get("pid"): put(v.get("name") or v.get("p") or v.get("pn"), v["pid"])
            for x in v.values():
                if isinstance(x, (list, dict)): walk(x, d + 1)
    walk(alerts)
    for r in (alerts or {}).get("pt_index") or []:
        if len(r) > 15 and r[15]: put(r[0], r[15])
    names = sorted((n for n, p in M.items() if p != "x"), key=len, reverse=True)
    if not names:
        return html
    esc = {_h.escape(n, quote=False): M[n] for n in names}
    rx = re.compile("|".join(re.escape(k) for k in sorted(esc, key=len, reverse=True)))
    out, pos = [], 0
    for m in re.finditer(r"<a\b.*?</a>|<[^>]+>", html, re.S):   # منغيّرش جوه التاجز ولا جوه لينك موجود
        seg = html[pos:m.start()]
        out.append(rx.sub(lambda z: f'<a href="https://my.medicolize.com/patient/{esc[z.group(0)]}" style="color:inherit">{z.group(0)}</a>', seg))
        out.append(m.group(0)); pos = m.end()
    out.append(rx.sub(lambda z: f'<a href="https://my.medicolize.com/patient/{esc[z.group(0)]}" style="color:inherit">{z.group(0)}</a>', html[pos:]))
    return "".join(out)

def strip_patients(html, alerts):
    """🔒 الإيميل من غير أسامي مرضى (قرار أمجد 24/12): أي لستة (<ul>) فيها اسم مريض بتتحول لعدد + «الأسامي في الداشبورد»،
       وأي اسم فاضل في النص بيتشال. الأسامي بتتعرف من كل بيانات التنبيهات + المواعيد."""
    import html as _h
    N = set()
    def put(n):
        n = re.sub(r"\s+", " ", str(n or "")).strip()
        if len(n.split()) >= 2 and len(n) >= 6:
            N.add(n)
    def walk(v, d=0):
        if d > 6 or v is None:
            return
        if isinstance(v, list):
            for x in v: walk(x, d + 1)
        elif isinstance(v, dict):
            for k in ("name", "pn", "patient", "n"):
                if isinstance(v.get(k), str) and (v.get("pid") or v.get("phone") or v.get("id") or k in ("name", "pn")):
                    put(v.get(k))
            for x in v.values():
                if isinstance(x, (list, dict)): walk(x, d + 1)
    walk(alerts)
    for r in (alerts or {}).get("pt_index") or []:
        if r: put(r[0])
    for f in ("summary.json", "appointments.json"):
        try:
            for a in (load(f, {}) or {}).get("appointments") or []:
                pt = a.get("patient") or {}
                put(f"{pt.get('firstName') or ''} {pt.get('lastName') or ''}")
                put(a.get("name") or a.get("patient_name"))
        except Exception:
            pass
    staff = {"Mariam", "Engy", "Nada", "Dalia", "Bassant", "Georgina"}
    names = sorted({_h.escape(n, quote=False) for n in N if n not in staff}, key=len, reverse=True)
    if not names:
        return html
    rx = re.compile("|".join(re.escape(k) for k in names))
    def has(t):
        return bool(rx.search(re.sub(r"<[^>]+>", " ", t)) or rx.search(t))
    def ul(m):
        body = m.group(0)
        if not has(body):
            return body
        n = len(re.findall(r"<li\b(?![^>]*list-style:none)", body))
        more = sum(int(x) for x in re.findall(r"\+\s*(\d+)\s*كمان", body))
        return f'<div style="font-size:13px;margin:2px 0 4px;padding-inline-start:6px"><b>{n + more}</b> <span style="color:#64748b;font-size:12px">— الأسامي في الداشبورد</span></div>'
    prev = None
    while prev != html:   # اللستات المتداخلة: من جوه لبرّه
        prev = html
        html = re.sub(r"<ul\b(?:(?!<ul\b).)*?</ul>", ul, html, flags=re.S)
    html = re.sub(r"<a\b[^>]*medicolize\.com/patient/[^>]*>(.*?)</a>", r"\1", html, flags=re.S)
    # «+ N كمان» اللي بره اللستة → يتجمع على العدد
    html = re.sub(r'<b>(\d+)</b>( <span style="color:#64748b;font-size:12px">— الأسامي في الداشبورد</span></div>)\s*<div[^>]*>\+\s*(\d+) كمان[^<]*</div>',
                  lambda m: f"<b>{int(m.group(1)) + int(m.group(3))}</b>{m.group(2)}", html)
    out, pos = [], 0
    for m in re.finditer(r"<[^>]+>", html):
        out.append(rx.sub("مريض", html[pos:m.start()])); out.append(m.group(0)); pos = m.end()
    out.append(rx.sub("مريض", html[pos:]))
    return "".join(out)


def norm(s):
    s = str(s or "").strip()
    s = re.sub("[أإآٱ]", "ا", s).replace("ى", "ي").replace("ة", "ه").replace("ـ", "")
    s = re.sub(r"[ً-ٟ]", "", s)
    s = re.sub(r"^(dr\.?|د\.?)\s*", "", s, flags=re.I)
    s = re.sub(r"[.\-_,()/\\0-9]", " ", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def get_json(url, timeout=40):
    req = urllib.request.Request(url + ("&" if "?" in url else "?") + "callback=cb", headers={"User-Agent": "bodyfix-digest"})
    txt = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "replace").strip()
    m = re.match(r"^[\w$.]+\((.*)\)\s*;?\s*$", txt, re.S)
    return json.loads(m.group(1) if m else txt)


def parse_shift(t):
    if not t:
        return None
    p = str(t).replace(" ", "").split("-")
    try:
        f, to = int(p[0].split(":")[0]), int(p[1].split(":")[0])
    except Exception:
        return None
    if f < 12: f += 12
    if to < 12: to += 12
    return (f, to) if to > f else None


def ceil_hour(dt):
    return (dt.hour + (1 if dt.minute > 0 else 0)) % 24


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def main():
    now = datetime.now(CAIRO)
    force = os.environ.get("DIGEST_FORCE") == "1"
    day_env = (os.environ.get("DIGEST_DAY") or "").strip()      # إعادة إرسال ملخص يوم معين (من زرار Run workflow)
    if day_env:
        try:
            now = datetime.fromisoformat(day_env).replace(hour=23, minute=59, tzinfo=CAIRO); force = True
            print("digest: إعادة إرسال ملخص يوم", day_env)
        except Exception as e:
            print(f"digest: DIGEST_DAY غلط ({day_env}): {e}")
    if now.hour < 5 and not force:
        # جدولة GitHub بتتأخر ساعة وأكتر أحيانًا: لو التشغيل جه بعد نص الليل → ملخص امبارح (لو لسه ما اتبعتش)
        now = (now - timedelta(days=1)).replace(hour=23, minute=59)
        print("digest: تشغيل متأخر — ملخص يوم", now.strftime("%Y-%m-%d"))
    elif now.hour < DIGEST_HOUR and not force:
        print("digest: لسه بدري"); return
    if now.weekday() == 4 and not force:   # الجمعة إجازة — مفيش شغل يتلخص (كارت الخميس بيغطي السبت)
        print("digest: الجمعة إجازة"); return
    today_s = now.strftime("%Y-%m-%d")
    pk = load("packages.json", {"inv": {}})
    if (pk.get("_digest") or {}).get("date") == today_s and not force:
        print("digest: اتبعت النهارده"); return
    if digest_sent_on(today_s) and not force:
        print("digest: اتبعت النهارده (data/digest_sent.json)"); return
    alerts = load("alerts.json", {})
    ctx = load(".session/digest_ctx.json", {})
    paid = load(".session/paid.json", {})
    if paid.get("date") != today_s:
        paid = {}
    try:
        import digest_fin, digest_plan
        res, _ = plan_data(today_s)
        digest_fin.PLAN = digest_plan.plan_by_pid(res) if res else None
        digest_fin.PLAN_ALL = (res or {}).get("tasks") or None
        digest_plan.AMG_OVR = (_ or {}).get("PLANCFG|amgday")
    except Exception as e:
        print(f"digest plan data: {e}")
    html = build(now, alerts, ctx, paid)
    try:
        import digest_fin, digest_plan
        res, _ = plan_data(today_s)
        res, reasons = plan_data(today_s)
        debts = {}
        for r in json.load(open("data/audit.json", encoding="utf-8")).get("debts") or []:
            debts[str(r.get("pid"))] = debts.get(str(r.get("pid")), 0) + float(r.get("rem") or 0)
        debts = {k: v for k, v in debts.items() if v >= 20}
        rv_html, prev = digest_plan.card_review(today_s, reasons, res, digest_fin.LAST_P, alerts, debts)
        html = html.replace("<!--CARDS-->", rv_html + digest_plan.cards(today_s, res, digest_fin.LAST_P, alerts, prev))
        if not os.environ.get("DIGEST_PREVIEW"):
            card_save(today_s, digest_plan.CARDS_OUT)
            for name, (dn, tt, *_c) in (prev or {}).items():   # نتيجة كارت امبارح — للتقرير الأسبوعي
                save_kv(f"CARDREV|{today_s}|{name}", f"{dn}/{tt}", "card")
    except Exception as e:
        print(f"digest cards: {e}")
    html = html.replace("<!--CARDS-->", "")
    try:
        html = html.replace("<!--PLAN-->", plan_section(today_s))
    except Exception as e:
        print(f"digest plan: {e}")
    try:
        html = strip_patients(html, alerts)
    except Exception as e:
        print(f"digest strip: {type(e).__name__}")
    user, pw = os.environ.get("GMAIL_USER", ""), os.environ.get("GMAIL_APP_PASS", "")
    to = os.environ.get("DIGEST_TO", "").strip() or user
    if os.environ.get("DIGEST_PREVIEW"):
        open(os.environ["DIGEST_PREVIEW"], "w", encoding="utf-8").write(html); print("preview written")
        try:
            weekly(now, today_s, user, pw, to)
        except Exception as e:
            print(f"weekly: {e}")
        try:
            monthly_kpi(now, today_s, user, pw, to)
        except Exception as e:
            print(f"kpi monthly: {e}")
        return
    if not (user and pw):
        print("digest: مفيش GMAIL_USER / GMAIL_APP_PASS"); return
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"📋 ملخص BODYFIX — {today_s}"
    msg["From"], msg["To"] = user, to
    msg.attach(MIMEText(html, "html", "utf-8"))
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as sm:
        sm.login(user, pw)
        sm.sendmail(user, [to], msg.as_string())
    pk["_digest"] = {"date": today_s, "at": now.isoformat()}
    with open("packages.json", "w", encoding="utf-8") as f:
        json.dump(pk, f, ensure_ascii=False, separators=(",", ":"))
    print("📧 الملخص اتبعت")
    digest_mark_sent(today_s, now)
    try:
        weekly(now, today_s, user, pw, to)
    except Exception as e:
        print(f"weekly: {e}")
    try:
        monthly_kpi(now, today_s, user, pw, to)
    except Exception as e:
        print(f"kpi monthly: {e}")
    try:
        plan_cleanup(30)
    except Exception as e:
        print(f"plan cleanup: {e}")



REQ_SCRIPT_URL = "https://script.google.com/macros/s/AKfycbzy1UbUmQmVOLnrgP69vALV_RH8VlejQ5Npo9a9xS1u9Hhz5oRiPKF7GIgSVYAxCp_m/exec"
BR_AR = {"BODYFIX Center": "الهرم", "FIX ZONE": "الدقي"}


_PLAN = {}


def plan_data(today_s):
    """خطة اليوم من الصفحة + سطور شيت الطلبات — مرة واحدة لكل تشغيل"""
    if "res" in _PLAN:
        return _PLAN["res"], _PLAN["reasons"]
    reasons = {}
    try:
        raw = urllib.request.urlopen(REQ_SCRIPT_URL + "?action=getAll&callback=cb", timeout=40).read().decode("utf-8")
        m = re.search(r"cb\((.*)\)\s*;?\s*$", raw, re.S)
        reasons = json.loads(m.group(1) if m else raw).get("reasons") or {}
    except Exception as e:
        print(f"plan reasons: {e}")
    res = plan_from_page()
    if res and res.get("perf"):
        try:
            perf_save(today_s, res["perf"])
        except Exception as e:
            print(f"perf save: {e}")
    _PLAN["res"], _PLAN["reasons"] = res, reasons
    return res, reasons


def plan_section(today_s):
    """📋 مراجعة خطة اليوم + تقييم السكرتارية من أول الشهر"""
    res, reasons = plan_data(today_s)
    if not res:
        return plan_section_old(today_s)
    import digest_plan
    debts = {}
    try:
        for r in json.load(open("data/audit.json", encoding="utf-8")).get("debts") or []:
            debts[str(r.get("pid"))] = debts.get(str(r.get("pid")), 0) + float(r.get("rem") or 0)
    except Exception as e:
        print(f"plan audit: {e}")
    debts = {k: v for k, v in debts.items() if v >= 20}
    return digest_plan.review(today_s, res, reasons, debts) or plan_section_old(today_s)


def plan_section_old(today_s):
    """✅ خطة اليوم: نسبة الإنجاز لكل فرع ولكل سكرتيرة + اللي اتعمل بالظبط مع كل مريض (من شيت الطلبات)."""
    raw = urllib.request.urlopen(REQ_SCRIPT_URL + "?action=getAll&callback=cb", timeout=40).read().decode("utf-8")
    m = re.search(r"cb\((.*)\)\s*;?\s*$", raw, re.S)
    data = json.loads(m.group(1) if m else raw)
    reasons = data.get("reasons") or {}
    summ, items = None, []
    for k, v in reasons.items():
        try:
            o = json.loads(v) if isinstance(v, str) and v.strip().startswith("{") else None
        except Exception:
            o = None
        if not o:
            continue
        if k == f"PLANSUM|{today_s}":
            summ = o
        elif k.startswith("PLAN|") and o.get("d") == today_s and o.get("s") in ("done", "auto", "nr") and o.get("name"):
            items.append(o)
    pg = _PLAN.get("res")
    if pg:
        summ, items = pg.get("sum") or summ, pg.get("items") or items
    if not summ and not items:
        return '<h3 style="margin:16px 0 6px">✅ خطة اليوم</h3><div style="color:#64748b;font-size:13px">محدش فتح «خطة اليوم» النهارده</div>'
    H = lambda t: (str(t or "")).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    pc = lambda a, b: f"{round(a * 100 / b)}%" if b else "—"
    out = ['<h3 style="margin:16px 0 6px">✅ خطة اليوم — اتعمل إيه</h3>']
    if summ:
        rows = "".join(f'<tr><td style="padding:4px 8px">{H(BR_AR.get(b, b))}</td><td style="padding:4px 8px;text-align:center"><b>{pc(x["done"], x["tot"])}</b></td>'
                       f'<td style="padding:4px 8px;text-align:center">{x["done"]} من {x["tot"]}</td></tr>' for b, x in (summ.get("br") or {}).items() if x.get("tot"))
        out.append(f'<table style="border-collapse:collapse;font-size:13px;margin-bottom:6px"><tr style="color:#64748b;font-size:12px"><th style="text-align:right;padding:4px 8px">الفرع</th><th>الإنجاز</th><th></th></tr>{rows}</table>')
        sec = summ.get("sec") or {}
        if sec:
            rows = "".join(f'<tr><td style="padding:4px 8px"><b>{H(n)}</b></td><td style="padding:4px 8px;text-align:center"><b>{pc(x["done"], x["tot"])}</b></td>'
                           f'<td style="padding:4px 8px;text-align:center">{x["done"]} من {x["tot"]}</td><td style="padding:4px 8px;text-align:center">{x.get("hand", 0)}</td></tr>'
                           for n, x in sorted(sec.items(), key=lambda kv: -(kv[1]["done"] / kv[1]["tot"] if kv[1]["tot"] else 0)))
            out.append(f'<table style="border-collapse:collapse;font-size:13px;margin-bottom:6px"><tr style="color:#64748b;font-size:12px"><th style="text-align:right;padding:4px 8px">السكرتيرة</th><th>الإنجاز</th><th>مهامها</th><th>بإيدها</th></tr>{rows}</table>')
        # المهام اللي فاضلة لكل نوع
        left = []
        for b, x in (summ.get("br") or {}).items():
            for g, y in (x.get("groups") or {}).items():
                if y["tot"] - y["done"] > 0:
                    left.append(f'{H(g)} ({H(BR_AR.get(b, b))}): {y["tot"] - y["done"]}')
        if left:
            out.append(f'<div style="font-size:12px;color:#b91c1c;margin:4px 0 8px">⏳ لسه ما اتعملش — {" · ".join(left[:12])}</div>')
    groups = {}
    for o in items:
        groups.setdefault(o.get("kind") or "أخرى", []).append(o)
    for g, L in groups.items():
        L.sort(key=lambda o: o.get("s") != "done")
        lis = "".join(
            f'<li style="margin:2px 0">{H(o["name"])} <span style="color:#64748b">— {H(BR_AR.get(o.get("br"), o.get("br", "")))}'
            f' · {"📞 ما ردش" if o.get("s") == "nr" else ("✅ " + H(o.get("by")) if o.get("s") == "done" else "🤖 على السيستم")} {H(o.get("at", ""))}</span>'
            + (f'<div style="font-size:12px;color:#0f766e">📌 {H(o.get("what") or o.get("note"))}</div>' if (o.get("what") or o.get("note")) else "")
            + "</li>" for o in L[:12])
        more = f'<div style="color:#64748b;font-size:12px">+ {len(L) - 12} كمان</div>' if len(L) > 12 else ""
        out.append(f'<div style="border-inline-start:3px solid #16a34a;padding:4px 10px;margin:8px 0"><div style="font-size:13px;font-weight:700">{H(g)}: {len(L)}</div>'
                   f'<ul style="margin:2px 0;padding-inline-start:18px;font-size:13px">{lis}</ul>{more}</div>')
    return "".join(out)



def perf_save(today_s, perf):
    """📈 أرقام التقييم الشهري: سطر لكل سكرتيرة كل يوم في شيت الطلبات (PERF|اليوم|الاسم) — مش بيتمسح مع تنضيف الـ 30 يوم."""
    n = 0
    for name, o in perf.items():
        val = json.dumps(dict(o, d=today_s), ensure_ascii=False, separators=(",", ":"))
        url = (REQ_SCRIPT_URL + "?action=saveAction&reqId=" + urllib.parse.quote(f"PERF|{today_s}|{name}")
               + "&decision=perf&reason=" + urllib.parse.quote(val) + "&callback=cb")
        try:
            urllib.request.urlopen(url, timeout=25).read(); n += 1
        except Exception as e:
            print(f"perf {name}: {str(e)[:80]}")
    print(f"📈 اتحفظ تقييم النهارده لـ {n} سكرتيرة")


def save_kv(key, val, decision="plan"):
    try:
        urllib.request.urlopen(REQ_SCRIPT_URL + "?action=saveAction&reqId=" + urllib.parse.quote(key) + "&decision=" + decision
                               + "&reason=" + urllib.parse.quote(val) + "&callback=cb", timeout=25).read()
    except Exception as e:
        print(f"save {key}: {str(e)[:80]}")


def weekly(now, today_s, user, pw, to):
    """📈 تقرير الأسبوع — الخميس بالليل (أو DIGEST_WEEKLY=1)"""
    if now.weekday() != 3 and os.environ.get("DIGEST_WEEKLY") != "1":
        return
    pk = load("packages.json", {"inv": {}})
    if (pk.get("_weekly") or {}).get("date") == today_s and os.environ.get("DIGEST_WEEKLY") != "1":
        return
    import digest_week
    _, reasons = plan_data(today_s)
    html = digest_week.build(today_s, reasons)
    if not html:
        print("weekly: مفيش بيانات"); return
    if os.environ.get("DIGEST_PREVIEW"):
        open(os.environ["DIGEST_PREVIEW"] + ".week.html", "w", encoding="utf-8").write(html); print("weekly preview written"); return
    if not (user and pw):
        return
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"📈 تقرير الأسبوع BODYFIX — {today_s}"
    msg["From"], msg["To"] = user, to
    msg.attach(MIMEText(html, "html", "utf-8"))
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as sm:
        sm.login(user, pw)
        sm.sendmail(user, [to], msg.as_string())
    pk["_weekly"] = {"date": today_s}
    with open("packages.json", "w", encoding="utf-8") as f:
        json.dump(pk, f, ensure_ascii=False, separators=(",", ":"))
    print("📧 تقرير الأسبوع اتبعت")


def monthly_kpi(now, today_s, user, pw, to):
    """🎯 المتابعة الشهرية — يوم 1 في الشهر (أو DIGEST_KPI=1): مؤشرات الشهر اللي خلص للفرعين، ليك إنت بس"""
    force = os.environ.get("DIGEST_KPI") == "1"
    if int(today_s[8:10]) > 3 and not force:      # أول الشهر، ولو اتأخر تشغيل يوم 1 بيتبعت في يوم 2 أو 3
        return
    pk = load("packages.json", {"inv": {}})
    if (pk.get("_kpi_month") or {}).get("month") == today_s[:7] and not force:
        return
    import digest_kpi
    _, reasons = plan_data(today_s)
    res = digest_kpi.build(today_s, reasons)
    if not res:
        print("kpi monthly: مفيش بيانات"); return
    subj, html = res
    if os.environ.get("DIGEST_PREVIEW"):
        open(os.environ["DIGEST_PREVIEW"] + ".kpi.html", "w", encoding="utf-8").write(html); print("kpi preview written"); return
    if not (user and pw):
        return
    dest = os.environ.get("KPI_TO", "").strip() or to
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subj
    msg["From"], msg["To"] = user, dest
    msg.attach(MIMEText(html, "html", "utf-8"))
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as sm:
        sm.login(user, pw)
        sm.sendmail(user, [dest], msg.as_string())
    pk = load("packages.json", {"inv": {}})
    pk["_kpi_month"] = {"month": today_s[:7], "at": now.isoformat()}
    with open("packages.json", "w", encoding="utf-8") as f:
        json.dump(pk, f, ensure_ascii=False, separators=(",", ":"))
    print("📧 المتابعة الشهرية اتبعتت")


def card_save(today_s, cards):
    """كارت كل سكرتيرة في شيت الطلبات: بيظهر لها popup لما تفتح خطة اليوم + بكره بيتراجع اتعمل منه كام"""
    n = 0
    for name, rec in (cards or {}).items():
        raw = json.dumps(rec, ensure_ascii=False, separators=(",", ":"))
        chunks = [raw[i:i + 700] for i in range(0, len(raw), 700)]
        for i, ch in enumerate(chunks + [""] * 4):   # سطور فاضية تمسح أي بواقي من تشغيل قبله
            url = (REQ_SCRIPT_URL + "?action=saveAction&reqId=" + urllib.parse.quote(f"CARD|{today_s}|{name}|{i}")
                   + "&decision=card&reason=" + urllib.parse.quote(ch) + "&callback=cb")
            try:
                urllib.request.urlopen(url, timeout=25).read()
            except Exception as e:
                print(f"card {name} {i}: {str(e)[:80]}")
        n += 1
    print(f"📌 اتحفظ كارت {n} سكرتيرة")


def plan_from_page():
    """بيفتح index.html في Chromium (اللي متثبت للمزامنة) ويحسب «خطة اليوم» بنفس كود الصفحة — ببيانات المزامنة الجديدة."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return None
    root = os.path.abspath(".")
    try:
        with sync_playwright() as p:
            try:
                b = p.chromium.launch(channel="chrome")
            except Exception:
                b = p.chromium.launch()
            pg = b.new_page()
            # شيت التحصيلات (مين على الخزنة + ملحوظات الفواتير) — نفس الإعداد اللي الصفحة بتاخده من الجهاز
            if os.environ.get("SHEET_URL") and os.environ.get("SHEET_KEY"):
                cfg = json.dumps({"url": os.environ["SHEET_URL"], "key": os.environ["SHEET_KEY"]})
                pg.add_init_script("try{localStorage.setItem('bf_sheet_cfg', %s)}catch(e){}" % json.dumps(cfg))

            def route(r):
                u = r.request.url
                if "raw.githubusercontent.com" in u and "alerts.json" in u and os.path.exists("alerts.json"):
                    return r.fulfill(path=os.path.join(root, "alerts.json"), content_type="application/json")
                if "raw.githubusercontent.com" in u and "audit.json" in u and os.path.exists("data/audit.json"):
                    return r.fulfill(path=os.path.join(root, "data", "audit.json"), content_type="application/json")
                return r.continue_()
            pg.route("**/*", route)
            pg.goto("file://" + os.path.join(root, "index.html"), wait_until="domcontentloaded", timeout=60000)
            pg.wait_for_timeout(6000)
            pg.evaluate("()=>{ try{ sw('plan', document.querySelector('.tab[onclick*=plan]')); }catch(e){ try{ planOpen(); }catch(_){} } }")
            for _ in range(30):   # لحد ما حالة المهام من الشيت + شيتات التثبيت يحمّلوا
                ok = pg.evaluate("()=> !!(window.PLAN_LOADED && window.ALERTS_DATA && (typeof AUD_DATA==='undefined' || AUD_DATA))")
                if ok:
                    break
                pg.wait_for_timeout(2000)
            pg.wait_for_timeout(8000)
            res = pg.evaluate("()=> (typeof planSummaryObj==='function') ? planSummaryObj() : null")
            pg.evaluate("()=>{ try{ planRender(); }catch(e){} }")   # بيحفظ اللي اتعمل على السيستم في الشيت كمان
            pg.wait_for_timeout(5000)
            b.close()
            print(f"🗂️ خطة اليوم من الصفحة: {len((res or {}).get('items') or [])} مهمة اتعملت")
            return res
    except Exception as e:
        print(f"digest plan page: {str(e)[:200]}")
        return None


# ✉️ علامة «الملخص اتبعت» في ملف لوحده (data/digest_sent.json) — السحب ما بيلمسوش، فما بيتكتبش فوقه زي packages.json
#    (السحب اللي بيستنى في الطابور كان بيرفع نسخة قديمة من packages.json فوق العلامة → الإيميل اتبعت 4 مرات في ليلة).
#    قبل الإرسال: بنقرا العلامة من آخر نسخة على main · بعد الإرسال: بنرفعها على طول (قبل أي خطوة ممكن تتأخر أو تتقفل)
SENT_FILE = "data/digest_sent.json"


def _git(*a, timeout=60):
    return subprocess.run(["git", *a], capture_output=True, text=True, timeout=timeout)


def digest_sent_on(day):
    try:
        if (load(SENT_FILE, {}) or {}).get("date") == day:
            return True
    except Exception:
        pass
    try:
        _git("fetch", "-q", "origin", "main")
        r = _git("show", "origin/main:" + SENT_FILE)
        if r.returncode == 0 and (json.loads(r.stdout or "{}") or {}).get("date") == day:
            return True
    except Exception as e:
        print(f"digest: ما قدرتش أقرا العلامة من main ({type(e).__name__})")
    return False


def digest_mark_sent(day, now):
    try:
        os.makedirs("data", exist_ok=True)
        with open(SENT_FILE, "w", encoding="utf-8") as f:
            json.dump({"date": day, "at": now.isoformat()}, f)
        _git("add", SENT_FILE)
        _git("commit", "-q", "-m", "✉️ digest sent " + day)
        for i in range(4):
            if _git("pull", "-q", "--no-rebase", "--autostash", "-X", "ours", "origin", "main", timeout=90).returncode == 0 and \
               _git("push", "-q", "origin", "HEAD:main", timeout=90).returncode == 0:
                print("digest: علامة «اتبعت» اترفعت"); return
        print("digest: علامة «اتبعت» ما اترفعتش — هتترفع مع باقي الداتا")
    except Exception as e:
        print(f"digest: علامة «اتبعت»: {type(e).__name__}")


KEEP_G = {"recur", "streak", "sudden"}


def plan_cleanup(days=30, done_days=15, budget=300):
    """بيمسح سطور «خطة اليوم» القديمة من شيت الطلبات (طلبات الموظفين والربط مش بيتلمسوا):
       · أي سطر أقدم من 30 يوم
       · 🪶 مهمة يوم اتقفلت (اتعملت / السيستم) من غير ملحوظة وعدّى عليها 15 يوم — الشيت كان كبر (10 ميجا) والحفظ بقى بيفشل بالليل.
         ما بيتلمسش: أي حاجة فيها ملحوظة أو سبب رفض (تاريخ المريض) · نتيجة تقييم الجلسة الأخيرة (evout — لحد 3 أسابيع)
         · زيارات الدقي (visit — 4 أسابيع) · بيلغي ورا بعض / إلغاء مفاجئ (recur / streak / sudden — بيتراجعوا من آخر إلغاء).
       أقصى وقت 5 دقايق في الليلة (الباقي في الليالي اللي بعدها)، الأقدم الأول."""
    import time as _t
    from concurrent.futures import ThreadPoolExecutor
    t0 = _t.time()
    raw = urllib.request.urlopen(REQ_SCRIPT_URL + "?action=getAll&callback=cb", timeout=60).read().decode("utf-8")
    m = re.search(r"cb\((.*)\)\s*;?\s*$", raw, re.S)
    reasons = (json.loads(m.group(1) if m else raw).get("reasons") or {})
    now_c = datetime.now(CAIRO)
    cut = (now_c - timedelta(days=days)).strftime("%Y-%m-%d")
    cut_done = (now_c - timedelta(days=done_days)).strftime("%Y-%m-%d")
    old, n_done = [], 0
    for k, v in reasons.items():
        if not (k.startswith("PLAN|") or k.startswith("PLANSUM|") or k.startswith("CARD|")) or not str(v or "").strip():
            continue
        d, o = None, {}
        try:
            o = json.loads(v) if str(v).strip().startswith("{") else {}
            d = o.get("d")
        except Exception:
            pass
        if not d:
            mm = re.search(r"\d{4}-\d{2}-\d{2}", k)
            d = mm.group(0) if mm else None
        if d and d < cut:
            old.append((d, k)); continue
        kd = k[5:15] if k.startswith("PLAN|") else ""
        g = k.split("|")[2] if k.count("|") >= 2 else ""
        if re.match(r"\d{4}-\d{2}-\d{2}$", kd) and kd < cut_done and "|evout|" not in k and g not in KEEP_G \
                and isinstance(o, dict) and o.get("s") in ("done", "auto") and not str(o.get("note") or o.get("reason") or "").strip():
            old.append((kd, k)); n_done += 1
    old.sort()

    def _del(k):
        if _t.time() - t0 > budget:
            return 0
        try:
            urllib.request.urlopen(REQ_SCRIPT_URL + "?action=saveAction&reqId=" + urllib.parse.quote(k) + "&decision=plan&reason=&callback=cb", timeout=20).read()
            return 1
        except Exception:
            return 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        n = sum(ex.map(_del, [k for _, k in old]))
    print(f"🧹 اتمسح {n} من {len(old)} سطر قديم من خطة اليوم (أقدم من {days} يوم · أو اتقفل وعدّى عليه {done_days} يوم: {n_done}) في {int(_t.time() - t0)} ثانية")


def build(now, alerts, ctx, paid):
    today = now.date()
    today_s = today.isoformat()
    svc = lambda t: bool(re.search(r"جلسة?\s*علاج\s*طبيع|ريكفر|حجام", t or "")) and not re.search(r"منزل|اونلاين|أونلاين|online", t or "", re.I)
    A = []
    for r in ctx.get("appts") or []:
        try:
            A.append({**r, "dt": datetime.fromisoformat(r["start"]).astimezone(CAIRO)})
        except Exception:
            pass
    inv_stats = ctx.get("inv_stats") or {}

    # ── شيت التثبيتات + الغيابات ──
    sheets, sheet_err = {}, []
    for br, url in SHEETS.items():
        try:
            d = get_json(url + "?action=getData")
            sheets[br] = d.get("doctors") or [] if isinstance(d, dict) else []
        except Exception as e:
            sheets[br] = []; sheet_err.append(f"{BR_AR[br]}: {str(e)[:60]}")
    att = {}
    try:
        q = (today.month - 1) // 3 + 1
        d = get_json(ATT_URL + f"?action=getAttendance&quarter={q}")
        att = ((d or {}).get("attendance") or {}).get(str(q)) or {}
    except Exception as e:
        sheet_err.append(f"الغيابات: {str(e)[:60]}")
    att_norm = {norm(k): v for k, v in att.items()}
    doc_map = load("doc_map.json", {})

    def att_code(doc_name, day):
        emp = ATT_NAME_MAP.get(doc_name) or doc_name
        rec = att.get(emp) or att_norm.get(norm(emp)) or att_norm.get(norm(doc_name)) or {}
        return re.sub(r"\s+", "", str(rec.get(day) or ""))

    def appts_of(doc_name, br, day):
        nd = norm(doc_name)
        out = []
        for a in A:
            if a["branch"] != br or a["dt"].date() != day:
                continue
            en = a["doctor"] or ""
            if en == doc_name or norm(en) == nd or norm(doc_map.get(en) or "") == nd or (len(nd) > 3 and (nd in norm(en) or norm(en) in nd) and len(norm(en)) > 3):
                out.append(a)
        return out

    def capacity(br, day):
        """ساعات الشيفت والساعات المحجوزة والفاضية لكل نوع (♂/♀) — الغايبين مش محسوبين."""
        key = DAY_KEYS[day.weekday()]
        res = {"male": [0, 0, 0], "female": [0, 0, 0]}          # [ساعات شيفت, محجوز, فاضي]
        for d in sheets.get(br) or []:
            name = d.get("name") or ""
            if norm(name) in ("امجد خضر",) or "amgad" in name.lower():
                continue
            sh = parse_shift((d.get("days") or {}).get(key))
            if not sh:
                continue
            code = att_code(name, day.isoformat())
            if code in ("غط", "غئ"):
                continue
            hours = list(range(sh[0], sh[1]))
            booked = {ceil_hour(a["dt"]) for a in appts_of(name, br, day) if a["status"] in ACTIVE}
            g = "female" if (d.get("gender") or "").startswith("f") else "male"
            res[g][0] += len(hours)
            res[g][1] += sum(1 for h in hours if h in booked)
            res[g][2] += sum(1 for h in hours if h not in booked)
        return res

    def fixed_index(br):
        idx = []
        for d in sheets.get(br) or []:
            for sl in (d.get("slots") or {}).values():
                p = (sl or {}).get("patient")
                if p and p not in ("-", "—"):
                    idx.append(norm(p))
        return idx

    def is_fixed(name, idx):
        n = norm(name)
        if not n:
            return False
        for f in idx:
            if f == n or (len(f.split()) >= 2 and (n + " ").startswith(f + " ")) or (len(n.split()) >= 2 and (f + " ").startswith(n + " ")):
                return True
        return False

    def day_stats(br, day):
        L = [a for a in A if a["branch"] == br and a["dt"].date() == day and svc(a["type"])]
        return {"L": L, "all": len(L), "att": sum(1 for a in L if a["status"] in ATTENDED),
                "loss": sum(1 for a in L if a["status"] in ("no show", "noshow", "canceled", "cancelled")),
                "cx": sum(1 for a in L if a["status"] in ("canceled", "cancelled")),
                "open": sum(1 for a in L if a["status"] == "open"), "wait": sum(1 for a in L if "wait" in a["status"])}

    def delta(a, b):
        if not b:
            return ""
        d = round((a - b) * 100 / b)
        return f'<span style="color:{"#16a34a" if d >= 0 else "#dc2626"};font-size:11px"> {"▲" if d >= 0 else "▼"}{abs(d)}%</span>'

    pct = lambda a, b: f"{round(a * 100 / b)}%" if b else "—"
    sub = lambda t: f'<span style="color:#64748b;font-size:11px">{t}</span>'
    week0 = today - timedelta(days=(today.weekday() - 5) % 7)
    fu = alerts.get("followups") or {}
    kind_ar = {"fu": "متابعه", "inq": "متابعه انقطاع"}
    verdict_ar = {"few_calls": "ما ردش ومكتوب أقل من 3 أوقات اتصال", "no_note": "مفيش ملحوظة خالص",
                  "unclear": "مش واضح رد ولا لأ", "callback_unbooked": "طلب نكلمه ومتحجزلوش متابعة"}

    cols, slim, acts = {}, {}, []
    pt_idx = {norm(r[0]): r for r in (alerts.get("pt_index") or []) if isinstance(r, list) and len(r) > 11}
    NOT_BILL = re.compile(r"متابعه$|متابعة$|متابعه انقطاع|منقطع|تقييم|موعد محجوز|الغاء|إلغاء|اعتذار|تقرير|استرداد|feedback|شكو|تصوير", re.I)
    BILLABLE = lambda t: bool(t) and not NOT_BILL.search(t.strip())
    for br, br_ar in BR_AR.items():
        inb = lambda x, br=br: (x.get("branch") or "") == br
        T, W, TM = day_stats(br, today), day_stats(br, today - timedelta(days=7)), day_stats(br, today + timedelta(days=1))
        wk = sum(day_stats(br, week0 + timedelta(days=i))["att"] for i in range((today - week0).days + 1))
        lwk = sum(day_stats(br, week0 - timedelta(days=7) + timedelta(days=i))["att"] for i in range((today - week0).days + 1))
        capT, capTM = capacity(br, today), capacity(br, today + timedelta(days=1))
        occ = lambda c, g=None: pct(sum(c[x][1] for x in ([g] if g else ("male", "female"))), sum(c[x][0] for x in ([g] if g else ("male", "female"))))
        ps = (paid.get("branches") or {}).get(PAY_KEY[br]) or {}
        ist = inv_stats.get(br) or {}
        pkgs = ist.get("pkgs") or {}
        fidx = fixed_index(br)
        kp = [x for x in alerts.get("kashf_pending") or [] if inb(x) and x.get("days_since") == 0]
        # كشوفات النهارده كلها (حتى اللي اتثبتوا): من المواعيد
        kashf_today = [a for a in A if a["branch"] == br and a["dt"].date() == today and "كشف" in a["type"] and "تغذ" not in a["type"]
                       and a["status"] not in ("canceled", "cancelled", "no show", "noshow")]
        k_names = {a["name"] for a in kashf_today}
        k_fixed = [n for n in k_names if is_fixed(n, fidx)]
        kp_map = {x["name"]: x for x in alerts.get("kashf_pending") or [] if inb(x)}
        k_booked = [n for n in k_names if n in k_fixed or (kp_map.get(n) or {}).get("next_pt") or (kp_map.get(n) or {}).get("sessions_after")]
        fin = [x for x in alerts.get("finished_packages") or [] if inb(x) and (x.get("days_since") or 99) <= 7]
        calls = [x for x in fu.get("calls") or [] if inb(x) and x.get("is_today")]
        came = [x for x in fu.get("returned") or [] if inb(x) and x.get("state") == "came" and str(x.get("ret_date", ""))[:10] == today_s]
        sd_rep = [x for x in alerts.get("sudden") or [] if inb(x) and str(x.get("date", ""))[:10] == today_s and (x.get("prior_sudden") or x.get("prior_noshow"))]
        mt = [x for x in alerts.get("missing_today") or [] if inb(x)]
        nn = [x for x in alerts.get("today_no_next") or [] if inb(x)]
        paid_today = ps.get("today") if ps else None
        cols[br_ar] = [
            f'<b>{T["att"]}</b>{delta(T["att"], W["att"])}',
            f'{T["loss"]} {sub("(" + pct(T["loss"], T["all"]) + ")")}',
            f'<b>{wk}</b>{delta(wk, lwk)}',
            f'<b>{occ(capT)}</b><br>{sub("♂ " + occ(capT, "male") + " · ♀ " + occ(capT, "female"))}',
            (f'<b>{money(paid_today)}</b>' + (f'<br>{sub(str(ps.get("today_n", 0)) + " دفعة")}' if ps.get("today_n") else "")) if paid_today is not None
            else (f'{money((ist.get("today") or {}).get("paid"))}<br>{sub("من الفواتير")}' if ist.get("today") else "—"),
            (money(ps["month"]) if ps.get("month") is not None else "—"),
            (" · ".join(f"باقة {k}: {v}" for k, v in sorted(pkgs.items(), key=lambda x: -int(x[0]))) or "0") if ist else "—",
            f'<b>{len(k_names)}</b><br>{sub("حجز " + str(len(k_booked)) + " · اتثبت " + str(len(k_fixed)))}',
            f'{len(came)}',
            f'<b>{TM["all"] - TM["cx"]}</b><br>{sub("Open " + str(TM["open"]) + " · Waiting " + str(TM["wait"]))}',
            f'{sub("♂")} {capT["male"][2]} · {sub("♀")} {capT["female"][2]}',
            f'{sub("♂")} {capTM["male"][2]} · {sub("♀")} {capTM["female"][2]}',
        ]
        # التخسيس
        D = [a for a in A if a["branch"] == br and a["dt"].date() == today]
        done = lambda a: a["status"] in ATTENDED
        cnt = lambda pred: (sum(1 for a in D if pred(a) and done(a)), sum(1 for a in D if pred(a) and a["status"] not in ("canceled", "cancelled")))
        sess = Counter(SLIM_SESS[a["type"]] for a in D if a["type"] in SLIM_SESS and done(a))
        inj = Counter(a["type"] for a in D if "حقن" in a["type"] and done(a))
        slim[br_ar] = {"kashf": cnt(lambda a: "كشف" in a["type"] and "تغذ" in a["type"]),
                       "fu": cnt(lambda a: "متابع" in a["type"] and "تغذ" in a["type"]),
                       "sess": sess, "inj": inj}
        # محتاج أكشن
        if not os.environ.get("FIN_PASS"):   # من غير البيانات المتشفرة: القايمة القديمة
            for n in sorted(k_names - set(k_booked)):
                acts.append(("🩺", "كشف النهارده وما حجزش جلسة", "#7c3aed", br_ar, n, ""))
        for n in sorted(set(k_booked) - set(k_fixed)):
            acts.append(("📌", "كشف وحجز بس لسه متثبتش في الشيت", "#9333ea", br_ar, n, ""))
        for x in fin:
            acts.append(("❌", "خلص باقته ومجددش (آخر أسبوع)", "#dc2626", br_ar, x["name"],
                         f'باقة {x.get("size") or 12} · ' + {"done": "دخل التقييم", "booked": "حاجز تقييم", "none": "ما دخلش التقييم"}.get(x.get("eval"), "")))
        for x in calls:
            if x.get("verdict") in verdict_ar:
                det = f'{kind_ar.get(x.get("kind"), "")} {x.get("step", "")} · {verdict_ar[x["verdict"]]}'
                if x.get("verdict") == "few_calls":
                    det += f' ({len(x.get("times") or [])} من 3)'
                if x.get("note"):
                    det += f' · «{str(x["note"])[:60]}»'
                acts.append(("📞", "متابعات النهارده — موقف كل واحد", "#ca8a04", br_ar, x["name"], det))
        for x in sd_rep:
            acts.append(("⚡", "اعتذار مفاجئ / No Show — ومتكرر", "#ea580c", br_ar, x["name"], "No Show" if x.get("kind") == "noshow" else "اعتذار مفاجئ"))
        for x in mt:
            acts.append(("🙋", "بييجي بانتظام ومالوش ميعاد النهارده", "#e11d48", br_ar, x["name"], ""))
        for x in [x for x in alerts.get("eval_due") or [] if inb(x) and x.get("day") == "tomorrow"]:
            acts.append(("🩺", "يوم الشغل الجاي جلسته السادسة أو أكتر من غير تقييم — احجزله تقييم", "#db2777", br_ar, x["name"], f'جلسة {x.get("n")}'))
        acts.append(("📅", "حضروا النهارده ومالهمش ميعاد جاي", "#0284c7", br_ar, None, len(nn)))

    labels = ["✅ حضروا النهارده", "❌ إلغاء + No Show", "📆 من أول الأسبوع", "📊 الإشغال النهارده", "💰 المدفوع النهارده",
              "💰 المدفوع من أول الشهر", "🛒 باقات اتباعت", "🩺 كشوفات النهارده", "🔁 رجعوا من المتابعة", "📅 بكره محجوز",
              "🔓 ساعات فاضية النهارده", "🔓 ساعات فاضية بكره"]
    brs = list(cols)
    td = lambda v: f'<td style="padding:6px;border-top:1px solid #e2e8f0;text-align:center;font-size:13px">{v}</td>'
    table = (f'<table style="width:100%;border-collapse:collapse;border:1px solid #e2e8f0"><tr><th></th>'
             + "".join(f'<th style="padding:6px;background:#eff6ff;color:#1d4ed8">{b}</th>' for b in brs) + "</tr>"
             + "".join(f'<tr><td style="padding:6px;border-top:1px solid #e2e8f0;font-size:13px">{l}</td>' + "".join(td(cols[b][k]) for b in brs) + "</tr>"
                       for k, l in enumerate(labels)) + "</table>")
    # جدول التخسيس
    def slim_cell(b):
        s = slim[b]
        lines = [f'كشف تغذيه: <b>{s["kashf"][0]}</b>{sub(" من " + str(s["kashf"][1]))}',
                 f'متابعة تغذيه: <b>{s["fu"][0]}</b>{sub(" من " + str(s["fu"][1]))}']
        lines.append("جلسات: " + (" · ".join(f"{k} <b>{v}</b>" for k, v in s["sess"].most_common()) or "0"))
        lines.append("حقن: " + (" · ".join(f"{H(k.replace('حقن ', ''))} <b>{v}</b>" for k, v in s["inj"].most_common()) or "0"))
        return "<br>".join(lines)
    slim_tbl = (f'<table style="width:100%;border-collapse:collapse;border:1px solid #e2e8f0"><tr>'
                + "".join(f'<th style="padding:6px;background:#fdf2f8;color:#be185d">{b}</th>' for b in brs) + "</tr><tr>"
                + "".join(f'<td style="padding:8px;border-top:1px solid #e2e8f0;font-size:13px;vertical-align:top;line-height:1.8">{slim_cell(b)}</td>' for b in brs)
                + "</tr></table>")
    try:
        import digest_fin
        perf, probs = digest_fin.section(today_s)
    except Exception as e:
        print(f"digest_fin: {e}")
        perf, probs = "", ""
    out = [f'<div dir="rtl" style="font-family:Tahoma,Arial,sans-serif;color:#0f172a;max-width:620px;margin:auto">'
           f'<h2 style="margin:0">📋 تقرير يوم {today_s}</h2>', "<!--CARDS-->",
           '<h2 style="margin:22px 0 0;padding-top:10px;border-top:3px solid #0f172a">👔 ليك إنت</h2>']
    if perf:
        out += ['<h3 style="margin:14px 0 6px">📈 أداء النهارده</h3>', perf]
    try:
        import digest_fin as _df
        out.append(_df.exams_today(today_s, alerts, DASH_URL))
        import digest_plan as _dp
        out.append(_dp.dokki_visit(today_s, alerts))
    except Exception as e:
        print(f"exams today: {e}")
    try:
        import digest_review
        _roles = None
        try:
            _r = (plan_data(today_s)[1] or {}).get("PLANCFG|roles")
            _roles = json.loads(_r) if isinstance(_r, str) else _r
        except Exception:
            pass
        out.append(digest_review.section(today_s, _roles))
    except Exception as e:
        print(f"digest_review: {e}")
    out.append("<!--PLAN-->")
    if probs:
        out += ['<h3 style="margin:18px 0 6px">🔴 مشاكل لسه مفتوحة</h3>',
                '<div style="color:#64748b;font-size:11px">بتتقفل لوحدها أول ما تتحل · مترتبة: الفلوس الأول بعدين القيمة</div>', probs]
    out += ['<h3 style="margin:18px 0 6px">📋 تفاصيل اليوم</h3>',
            f'<div style="color:#64748b;font-size:12px;margin:2px 0 8px">▲▼ مقارنة بنفس اليوم الأسبوع اللي فات · الجلسات = علاج طبيعي + ريكفري + حجامه · '
            f'الإشغال = الساعات المحجوزة ÷ ساعات شيفت الدكاترة الحاضرين</div>', table,
            '<h3 style="margin:16px 0 6px">💗 التخسيس والتغذية (اللي حضر النهارده)</h3>', slim_tbl,
            '<h3 style="margin:16px 0 6px">📞 متابعات ومهام يوم الشغل الجاي</h3>']
    groups = {}
    for ic, title, col, b, name, det in acts:
        groups.setdefault((ic, title, col), []).append((b, name, det))
    shown = 0
    for (ic, title, col), items in groups.items():
        named = [it for it in items if it[1]]
        counts = [it for it in items if it[1] is None]
        if counts:
            tot = sum(int(c[2] or 0) for c in counts)
            if tot:
                shown += 1
                out.append(f'<div style="border-inline-start:3px solid {col};padding:4px 10px;margin:6px 0;font-size:13px">{ic} {title}: <b>{tot}</b> '
                           f'{sub("(" + " · ".join(f"{c[0]} {c[2]}" for c in counts if c[2]) + ")")} — الأسامي في الداشبورد</div>')
            continue
        if not named:
            continue
        shown += 1
        cap = 15 if ic == "📞" else 8
        lis = "".join(f'<li style="margin:2px 0">{H(n)} {sub("— " + b + ((" · " + H(d)) if d else ""))}</li>' for b, n, d in named[:cap])
        more = f'<div style="color:#64748b;font-size:12px">+ {len(named) - cap} كمان في الداشبورد</div>' if len(named) > cap else ""
        out.append(f'<div style="border-inline-start:3px solid {col};padding:4px 10px;margin:8px 0"><div style="font-size:13px;font-weight:700">{ic} {title}: {len(named)}</div>'
                   f'<ul style="margin:2px 0;padding-inline-start:18px;font-size:13px">{lis}</ul>{more}</div>')
    if not shown:
        out.append('<div style="color:#16a34a;font-size:13px">✅ مفيش حاجة محتاجة أكشن</div>')
    notes = []
    if not paid:
        notes.append("المدفوع جاي من الفواتير (أداة التحصيل ما بعتتش أرقام النهارده)")
    if sheet_err:
        notes.append("ما قدرتش أقرا: " + "، ".join(sheet_err))
    out.append(f'<div style="margin-top:14px"><a href="{DASH_URL}fin.html" style="background:#0f766e;color:#fff;padding:8px 16px;border-radius:8px;text-decoration:none;font-size:13px;margin-inline-end:6px">🔒 التحليلات المالية</a> <a href="{DASH_URL}" style="background:#2563eb;color:#fff;padding:8px 16px;border-radius:8px;text-decoration:none;font-size:13px">افتح الداشبورد للتفاصيل ←</a></div>'
               + (f'<div style="color:#94a3b8;font-size:11px;margin-top:10px">{" · ".join(H(n) for n in notes)}</div>' if notes else "") + '</div>')
    return "".join(out)


if __name__ == "__main__":
    main()
