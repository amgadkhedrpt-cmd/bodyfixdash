# 📋 مهام Medicolize (Tasks) — قراءة بس، كل 10 دقايق مع «ويتنج لحظي».
# بيقرا المهام اللي د. أمجد بيبعتها للسكرتارية (taskInstances) + المهام المتكررة (tasks) → بيصنّفها:
#   open = لسه مفتوحة · ok = اتقفلت بنتيجة · nores = اتقفلت من غير نتيجة مكتوبة (🔴 للمدير)
#   مهام الحجز (فيسبوك/كشف): لو اتحجز للرقم المكتوب فيها «كشف» بعد ما المهمة اتعملت → ok (اتعملت فعلاً، حتى لو لسه مفتوحة على Medicolize).
# بيتحفظ في المخزن الخاص (config/mz_tasks — مفتاحه على أجهزة الفريق بس) — مش في الريبو. التليفونات بتتشال من النص.
# اللوج العام: أعداد بس.
import os, sys, json, re, time
from datetime import datetime, timedelta, timezone
os.environ.setdefault("MZ_STATE", ".session/state.json")
import collect_sync as cs
from playwright.sync_api import sync_playwright

DAYS = 35
TI_Q = ("query Q($r:[DateTime!]!){taskInstances(orderBy:\"date-desc\",skip:0,take:500,rangeDate:$r)"
        "{id name details priority createdAt due completedAt completedBy{name} users{name} branch{name} "
        "patient{id firstName lastName} task{id}}}")
T_Q = ("query Q($r:[DateTime!]!){tasks(orderBy:\"createdAt-desc\",skip:0,take:200,rangeDate:$r)"
       "{id name type days users{name} branch{name}}}")
AP_Q = ("query Q($skip:Int!,$r:[DateTime!]!){createdAppointments(orderBy:\"start-asc\",skip:$skip,take:500,rangeDate:$r,"
        "filters:{rangeDateKey:\"createdAt\"}){id start status type createdAt branch{name} patient{id phoneNumber}}}")
KASHF = {"Enum1", "Enum2"}
PH = re.compile(r"\+?\d[\d\s\-‪‬‏]{8,}\d")
BOOK = re.compile(r"فيسبوك|فيس بوك|facebook|حجز|كشف|موعد", re.I)
OK_RE = re.compile(r"تم (?!الارسال|الإرسال)|اتحجز|حجزت|اتثبت|اتفق|وافق|هيكمل|هيجي|done|تم$|متاح|هيتواصل|اتبعت|وصل|اتكلم|اتصلت ب|قال|اتظبط|خلص", re.I)
FAIL_RE = re.compile(r"مش بيرد|مبيردش|ما ردش|لا يرد|مغلق|مقفول|غير متاح|مش مجمع|واتس|whatsapp", re.I)


def norm_ph(s):
    d = re.sub(r"\D", "", s or "")
    return d[-10:] if len(d) >= 10 else ""


def mask(s):
    return PH.sub("📞", s or "")


def gql(ctx, seen, q, v, key):
    r = ctx.request.post(seen["url"], data={"query": q, "variables": v}, headers=seen["h"], timeout=90000)
    j = r.json()
    if isinstance(j, dict) and j.get("errors"):
        raise RuntimeError("graphql error in " + key)
    return cs.dec(j.get("data") if isinstance(j, dict) else j, key) or []


def classify(x, bk):
    det = (x.get("details") or "").strip()
    if bk and bk.get("type") in KASHF:
        return "ok", ""
    if not x.get("completedAt"):
        return "open", ""
    if not det:
        return "nores", "اتقفلت ومفيش حاجة مكتوبة عن اللي اتعمل"
    last = re.split(r"\n|//|/", det)
    tail = " ".join([p for p in last if p.strip()][-2:])
    if OK_RE.search(det) and not (FAIL_RE.search(tail) and not OK_RE.search(tail)):
        return "ok", ""
    if FAIL_RE.search(tail):
        return "nores", "آخر حاجة مكتوبة: ما ردش / مغلق / واتساب — من غير نتيجة"
    return "ok", ""


def main():
    T0 = time.time()
    now = datetime.now(timezone.utc)
    rng = [(now - timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%S.000Z"), (now + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S.999Z")]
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
        TI = gql(ctx, SEEN, TI_Q, {"r": rng}, "taskInstances")
        TT = gql(ctx, SEEN, T_Q, {"r": ["2020-01-01T00:00:00.000Z", rng[1]]}, "tasks")
        # مواعيد اتعملت من أول أقدم مهمة حجز → مطابقة بالتليفون
        bt = [x for x in TI if BOOK.search(x.get("name") or "") and PH.search((x.get("name") or "") + " " + (x.get("details") or ""))]
        AP = []
        if bt:
            r0 = min(x["createdAt"] for x in bt)
            for skip in range(0, 3000, 500):
                part = gql(ctx, SEEN, AP_Q, {"skip": skip, "r": [r0, rng[1]]}, "createdAppointments")
                AP += part
                if len(part) < 500: break
        br.close()
    doc = build(TI, TT, AP, now)
    cs.sheet({"action": "batch", "items": [{"path": "config/mz_tasks", "data": doc}]})
    items, rec = doc["items"], doc["rec"]
    c = {k: sum(1 for i in items if i["st"] == k) for k in ("open", "ok", "nores")}
    print(f"RESULT: ok — {len(items)} tasks (open {c['open']}, ok {c['ok']}, no-result {c['nores']}), "
          f"{sum(1 for i in items if i['bk'])} matched bookings, {len(rec)} recurring, {time.time() - T0:.0f}s")


def build(TI, TT, AP, now):
    byph = {}
    for a in AP:
        if a.get("status") in ("CANCELED", "CANCELLED", "NOTE"): continue
        ph = norm_ph((a.get("patient") or {}).get("phoneNumber"))
        if ph: byph.setdefault(ph, []).append(a)
    items = []
    for x in TI:
        if x.get("task"): continue   # نسخة من مهمة متكررة — بتتحسب تحت
        txt = (x.get("name") or "") + " " + (x.get("details") or "")
        bk = None
        if BOOK.search(x.get("name") or ""):
            for m in PH.findall(txt):
                for a in byph.get(norm_ph(m), []):
                    if a["createdAt"] >= x["createdAt"] and (not bk or (a["type"] in KASHF and bk["type"] not in KASHF)):
                        bk = a
        stt, why = classify(x, bk)
        pt = x.get("patient") or {}
        items.append({"id": x["id"], "n": mask(x.get("name"))[:300], "d": mask(x.get("details"))[-900:],
                      "pr": x.get("priority") or "", "br": (x.get("branch") or {}).get("name", ""),
                      "cr": x["createdAt"], "ca": x.get("completedAt") or "", "cb": (x.get("completedBy") or {}).get("name", ""),
                      "u": [u["name"] for u in (x.get("users") or [])], "pid": pt.get("id") or "",
                      "pn": ((pt.get("firstName") or "") + " " + (pt.get("lastName") or "")).strip(),
                      "st": stt, "why": why,
                      "bk": {"t": bk["start"], "k": 1 if bk["type"] in KASHF else 0, "br": (bk.get("branch") or {}).get("name", "")} if bk else None})
    last = {}
    for x in TI:
        if x.get("task") and x.get("completedAt"):
            k = x["task"]["id"]; last[k] = max(last.get(k, ""), x["completedAt"])
    rec = [{"id": t["id"], "n": t["name"].strip(), "type": t.get("type"), "days": t.get("days") or [], "u": [u["name"] for u in (t.get("users") or [])],
            "br": (t.get("branch") or {}).get("name", ""), "last": last.get(t["id"], "")} for t in TT]
    doc = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "days": DAYS, "items": items, "rec": rec}
    for i in sorted(items, key=lambda i: i["cr"]):   # خلية الشيت حدها ~50 ألف حرف → نشيل تفاصيل الأقدم اللي اتقفلت بنتيجة
        if len(json.dumps(doc, ensure_ascii=False)) <= 45000: break
        if i["st"] == "ok": i["d"] = ""
    return doc


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        print("RESULT: failed —", type(e).__name__); sys.exit(1)
