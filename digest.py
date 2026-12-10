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
        html = link_patients(html, alerts)
    except Exception as e:
        print(f"digest links: {e}")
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


if __name__ == "__main__":
    main()
