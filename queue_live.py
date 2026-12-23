# 🎫 نظام الدور (د. أمجد + د. آلاء، الفرعين): بيقرا مواعيد النهارده من Medicolize كل ~40 ثانية (قراءة بس)
# وبيحسب الدور ويبعته لمخزن الدور الخاص (Apps Script في data/queue_cfg.json) — مش للريبو.
# الوصول = Check In على Medicolize (خانة checked) أو سكان المريض للـ QR (بيتسجل في المخزن الخاص، مش على Medicolize) — الأبدر فيهم.
#   اللي وصل بالسكان من غير Check In بيظهر للسكرتيرة «🟡 اعمليله Check In»، وبعد 15 دقيقة «🔴 اتأكدي إنه موجود» + «شيله من الدور».
# الدخول = started / In Progress.
# الترتيب: بميعاد الحجز بين اللي وصلوا؛ اللي وصل متأخر أكتر من 15 دقيقة عن ميعاده بيدخل بعد اللي كانوا موجودين ساعة وصوله.
# رقم الدور = ترتيب الـ Check In في اليوم (لكل دكتور في كل فرع).
# التليفون بيتبعت hash بس (أول 16 حرف من sha256 بالمفتاح) · اللوج العام أرقام بس من غير أسامي.
import os, sys, json, time, hashlib
import urllib.request as U
from datetime import datetime, timedelta, timezone
os.environ.setdefault("SHEET_URL", ""); os.environ.setdefault("SHEET_KEY", "")
os.environ.setdefault("MZ_STATE", ".session/state.json")
import collect_sync as cs
from playwright.sync_api import sync_playwright

LATE_MIN = 15          # التأخير اللي بعده المريض يفقد أولويته
EVERY = 40             # كل كام ثانية يقرا Medicolize
MAX_RUN = 5 * 3600 + 45 * 60   # GitHub بيقفل الـ job بعد 6 ساعات
KEY = os.environ.get("QKEY", "")
Q = ("query Q($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!,$filters:Filter)"
     "{createdAppointments(orderBy:$orderBy skip:$skip take:$take rangeDate:$rangeDate filters:$filters)"
     "{id start end status type checked started ended doctor{name} branch{name} patient{id firstName lastName phoneNumber phoneNumber2}}}")
# أنواع المواعيد اللي بتدخل الدور
AMGAD_T = {"Enum1", "Enum40", "Enum12"}        # كشف علاج طبيعي · تقييم الجلسه الأخيره · اعادة تقييم
ALAA_T = {"Enum2", "Enum3", "Enum6"}           # كشف تغذيه · متابعة تغذيه · جلسة تغذيه
BR = {"BODYFIX Center": "haram", "FIX ZONE": "dokki"}
DOC = {"amgad": "د. أمجد خضر", "alaa": "د. آلاء حرفوش"}
SKIP_ST = {"CANCELED", "CANCELLED", "NOSHOW", "NOTE"}


def which_doc(n):
    n = (n or "").lower()
    if "amgad" in n or "khedr" in n or "أمجد" in n: return "amgad"
    if "alaa" in n or "harfoush" in n or "آلاء" in n or "الاء" in n: return "alaa"
    return ""


def ph_hash(ph):
    d = "".join(ch for ch in str(ph or "") if ch.isdigit())
    if len(d) < 10: return ""
    return hashlib.sha256((KEY + "|" + d[-10:]).encode()).hexdigest()[:16]


def nm2(p):
    """الاسم الثنائي لشاشة الاستقبال (بتعرضه بس للشاشة المربوطة بكود — المخزن الخاص بس، مش الريبو)"""
    w = " ".join(str(p.get(k) or "").strip() for k in ("firstName", "lastName")).split()
    return " ".join(w[:2])[:30]


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


ARRIVED_ST = {"CHECKEDIN", "INPROGRESS", "COMPLETED"}


def chk_at(x):
    """وقت الـ Check In — بس لو حالة الموعد نفسها Checked In / In Progress / Completed وفي نفس يوم الموعد.
    Medicolize بيسيب خانة checked قديمة لما الموعد يتنقل ليوم تاني أو الحالة ترجع Confirmed (حصل 23/12) → تتجاهل."""
    c, s = ts(x.get("checked")), ts(x.get("start"))
    if not c or x.get("status") not in ARRIVED_ST: return None
    if s and c.astimezone(cs.TZ).date() != s.astimezone(cs.TZ).date(): return None
    return c


def hm(d):
    return d.astimezone(cs.TZ).strftime("%H:%M") if d else ""


def build(rows, now, arr=None):
    arr = arr or {}
    groups, pend = {}, {}
    for x in rows:
        doc = which_doc((x.get("doctor") or {}).get("name"))
        br = BR.get((x.get("branch") or {}).get("name", ""))
        if not doc or not br or x.get("status") in SKIP_ST: continue
        if x.get("type") not in (AMGAD_T if doc == "amgad" else ALAA_T): continue
        qk = doc + "|" + br
        a = arr.get(str(x["id"])) or {}
        scan = datetime.fromtimestamp(a["t"] / 1000, timezone.utc) if a.get("t") and not a.get("x") else None
        med = chk_at(x)
        arrival = min([d for d in (med, scan) if d], default=None)
        if not arrival:
            if x.get("status") not in ("COMPLETED", "INPROGRESS"):
                p = x.get("patient") or {}
                h = [h for h in {ph_hash(p.get("phoneNumber")), ph_hash(p.get("phoneNumber2"))} if h]
                if h: pend.setdefault(qk, []).append({"id": str(x["id"]), "st": "pend", "h": h, "appt": hm(ts(x["start"])),
                                                      "nm": (p.get("firstName") or "").split(" ")[0][:20],
                                                      "ts": int(ts(x["start"]).timestamp() * 1000)})
            continue
        x = dict(x, _arr=arrival, _med=med, _scan=scan)
        groups.setdefault(qk, []).append(x)
    queues = {}
    for qk, L in groups.items():
        doc, br = qk.split("|")
        L.sort(key=lambda x: (x["_arr"], str(x["id"])))
        items, wait, inside = [], [], []
        for i, x in enumerate(L, 1):
            st, chk, start, end = x.get("status"), x["_arr"], ts(x["start"]), ts(x["end"])
            dur = max(10, min(60, ((end - start).total_seconds() / 60) if (start and end) else 20))
            p = x.get("patient") or {}
            o = {"n": i, "nm": (p.get("firstName") or "").split(" ")[0][:20], "nm2": nm2(p), "appt": hm(start), "chk": hm(chk),
                 "wm": max(0, int((now - chk).total_seconds() // 60)),
                 "h": [h for h in {ph_hash(p.get("phoneNumber")), ph_hash(p.get("phoneNumber2"))} if h],
                 "id": str(x["id"]), "_s": start, "_c": chk, "_d": dur, "_st": ts(x.get("started"))}
            if not x["_med"]:      # وصل بالسكان ولسه ما اتعملوش Check In على Medicolize
                o["via"] = "scan"; o["sw"] = max(0, int((now - x["_scan"]).total_seconds() // 60))
            # الحالة الحالية على Medicolize هي اللي بتحكم (ساعة الدخول بتفضل متسجلة لو الحالة اترجعت Checked In)
            if st == "COMPLETED": continue
            if st == "INPROGRESS": o["st"] = "in"; inside.append(o)
            else: o["st"] = "wait"; wait.append(o)
        # الترتيب: اللي في ميعاده (وصل قبل ميعاده + 15 دقيقة) بميعاده؛ المتأخر بعد كل اللي كانوا موجودين في ميعادهم ساعة وصوله
        on_time = lambda o: o["_s"] is None or o["_c"] <= o["_s"] + timedelta(minutes=LATE_MIN)
        for o in wait:
            if on_time(o): o["_k"] = (o["_s"] or o["_c"], 0, o["_c"])
            else:
                before = [w["_s"] for w in wait + inside if w is not o and on_time(w) and w["_c"] < o["_c"] and w["_s"]]
                o["_k"] = (max([o["_c"]] + before), 1, o["_c"])
        wait.sort(key=lambda o: o["_k"])
        # الوقت التقريبي: باقي اللي جوه + مدد اللي قدامه — ولو جه بدري عن ميعاده مش قبل ميعاده
        rem = 0
        for o in inside:
            if o["_st"]: rem = max(rem, (o["_st"] + timedelta(minutes=o["_d"]) - now).total_seconds() / 60)
            else: rem = max(rem, o["_d"] / 2)
        acc = max(0, rem)
        for pos, o in enumerate(wait, 1):
            o["pos"], o["ahead"] = pos, pos - 1
            eta = acc
            if on_time(o) and o["_s"]: eta = max(eta, (o["_s"] - now).total_seconds() / 60)
            o["eta"] = int(round(eta))
            acc += o["_d"]
        items = [{k: v for k, v in o.items() if not k.startswith("_")} for o in inside + wait]
        queues[qk] = {"doc": DOC[doc], "br": br, "items": items}
    for qk, L in pend.items():
        doc, br = qk.split("|")
        queues.setdefault(qk, {"doc": DOC[doc], "br": br, "items": []})["pend"] = L
    return queues



def devlist(rows, now):
    """🛏️ الأجهزة: لكل فرع، المرضى اللي ممكن يتركّبلهم جهاز دلوقتي — عشان المساعد يختار من موبايل الأجهزة (dev.html).
    الجهاز بيتركّب قبل الجلسة (المريض بييجي بدري لحد ساعة) أو بعدها: جلسته تبدأ في خلال ساعة وربع، أو شغالة،
    أو خلصت من ساعة ونص أو أقل. اللي وصل (Check In) / جوه / خلّص الأول، وبعدين الأقرب لدلوقتي. الاسم الثنائي في المخزن الخاص بس."""
    out = {}
    for x in rows:
        br = BR.get((x.get("branch") or {}).get("name", ""))
        if not br or x.get("status") in SKIP_ST or x.get("type") in ALAA_T: continue
        s, e = ts(x.get("start")), ts(x.get("end"))
        if not s or not e: continue
        if s > now + timedelta(minutes=75) or e < now - timedelta(minutes=90): continue
        p = x.get("patient") or {}
        nm = nm2(p)
        if not nm: continue
        st = x.get("status")
        k = ("done" if st == "COMPLETED" or x.get("ended") else "in" if st == "INPROGRESS" else
             "here" if chk_at(x) else "done" if e <= now else "")
        d = " ".join(str((x.get("doctor") or {}).get("name") or "").split()[:2])[:24]
        out.setdefault(br, []).append({"nm": nm, "d": d, "s": hm(s), "e": hm(e), "id": str(x["id"]), "k": k,
                                       "_o": (0 if k else 1, abs((s - now).total_seconds()))})
    for br, L in out.items():
        L.sort(key=lambda o: o["_o"])
        seen, keep = set(), []
        for o in L:
            if o["nm"] in seen: continue
            seen.add(o["nm"]); o.pop("_o"); keep.append(o)
        out[br] = keep[:25]
    return out


def main():
    T0 = time.time()
    cfg = {}
    try: cfg = json.load(open("data/queue_cfg.json", encoding="utf-8"))
    except Exception: pass
    url = (cfg.get("url") or "").strip()
    if not url or not KEY:
        print("RESULT: skipped — queue store not configured yet"); return
    if not os.path.exists(os.environ["MZ_STATE"]):
        print("RESULT: skipped — no saved session"); return
    n_push, n_read, last_sent, last_t = 0, 0, None, 0
    with sync_playwright() as p:
        try: br = p.chromium.launch(channel="chrome")
        except Exception: br = p.chromium.launch()
        ctx = br.new_context(storage_state=os.environ["MZ_STATE"]); pg = ctx.new_page(); SEEN = {}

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
        pg.close(); fails = 0
        while time.time() - T0 < MAX_RUN:
            t1 = time.time(); now = datetime.now(timezone.utc); cai = now.astimezone(cs.TZ)
            if 1 <= cai.hour < 9 and time.time() - T0 > 60: break      # اليوم بيقفل
            day = cai.strftime("%Y-%m-%d")
            if cai.hour < 1: day = (cai - timedelta(days=1)).strftime("%Y-%m-%d")
            a = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=cs.TZ).astimezone(timezone.utc)
            rng = [a.strftime("%Y-%m-%dT%H:%M:%S.000Z"), (a + timedelta(days=1) - timedelta(milliseconds=1)).strftime("%Y-%m-%dT%H:%M:%S.999Z")]
            try:
                rows = []
                for skip in range(0, 2000, 500):
                    r = ctx.request.post(SEEN["url"], data={"query": Q, "variables": {"orderBy": "start-asc", "skip": skip, "take": 500,
                                         "rangeDate": rng, "filters": {"rangeDateKey": "start"}}}, headers=SEEN["h"], timeout=60000)
                    j = r.json()
                    if isinstance(j, dict) and j.get("errors"): raise RuntimeError("graphql error")
                    part = cs.dec(j.get("data") if isinstance(j, dict) else j, "createdAppointments") or []
                    rows += part
                    if len(part) < 500: break
                n_read += 1
                req = U.Request(url, data=json.dumps({"action": "arr", "key": KEY}).encode(), headers={"Content-Type": "text/plain;charset=utf-8"})
                ja = json.loads(U.urlopen(req, timeout=60).read())
                if not ja.get("ok"): raise RuntimeError("store rejected arr: " + str(ja.get("err") or "")[:60])
                data = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "date": day, "queues": build(rows, now, ja.get("a") or {}),
                        "dv": devlist(rows, now)}
                body = json.dumps([data["queues"], data["dv"]], ensure_ascii=False, sort_keys=True)
                if body != last_sent or time.time() - last_t > 120:      # نبض كل دقيقتين حتى لو مفيش جديد
                    req = U.Request(url, data=json.dumps({"action": "push", "key": KEY, "data": data}, ensure_ascii=False).encode(),
                                    headers={"Content-Type": "text/plain;charset=utf-8"})
                    try: ok = json.loads(U.urlopen(req, timeout=60).read()).get("ok")
                    except Exception: ok = False
                    if not ok: raise RuntimeError("store rejected push")
                    last_sent, last_t, n_push = body, time.time(), n_push + 1
                fails = 0
            except Exception as e:
                fails += 1
                print(f"read/push failed ({type(e).__name__}: {str(e)[:80] if isinstance(e, RuntimeError) else ''}) #{fails}")
                if fails >= 5: break
            if os.environ.get("QONCE") == "1": break          # تشغيلة اختبار: لفة واحدة بس
            time.sleep(max(5, EVERY - (time.time() - t1)))
        br.close()
    print(f"RESULT: ok — {n_read} reads, {n_push} pushes, {time.time() - T0:.0f}s")
    if n_read and not n_push: sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("RESULT: failed —", type(e).__name__); sys.exit(1)
