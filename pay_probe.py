# فحص مؤقت للقراية بس: هل مدخلات المرتبات موجودة في السحب؟ + فين Encounters / Notes / المساعد في Medicolize
# بيطبع أعداد وأسامي خانات بس — من غير أسامي مرضى ولا موظفين ولا مبالغ
import json, os, re, collections as Cn
import fin_sync as F
import collect_sync as C
from playwright.sync_api import sync_playwright

YM = "2026-10"
print("===== 1) بيانات الحسابات المسحوبة لشهر", YM)
try:
    D = F.decrypt(open("data/fin.enc").read())
    K = D.get("kinds") or {}
    try:
        D2 = F.decrypt(open("data/fin_c.enc").read())
        for kind, bs in (D2.get("kinds") or {}).items():
            for b, ms in bs.items(): K.setdefault(kind, {}).setdefault(b, {}).update(ms)
        print("  fin_c months:", {k: sorted(v2.keys()) for k, v in (D2.get("kinds") or {}).items() for b, v2 in list(v.items())[:1]})
    except Exception as e:
        print("  fin_c:", str(e)[:120])
    def rows(kind, b):
        t = (K.get(kind) or {}).get(b, {}).get(YM)
        if not t: return [], []
        return t.get("cols") or [], t.get("rows") or []
    for kind in ("att","apt","ops","exp","docerr"):
        for b,v in (K.get(kind) or {}).items():
            ks=sorted(v.keys()) if isinstance(v,dict) else type(v).__name__
            print("  struct",kind,b,(ks[:2],ks[-3:]) if isinstance(ks,list) else ks, type(v.get(YM)).__name__ if isinstance(v,dict) else "", (list(v.get(YM).keys())[:6] if isinstance(v,dict) and isinstance(v.get(YM),dict) else ""))
    print("  top keys:", list(D.keys())[:20])
    for kind in ("att", "apt", "ops", "exp", "pay", "inv", "docerr"):
        for b in sorted((K.get(kind) or {}).keys()):
            c, r = rows(kind, b)
            print(f"  {kind:7} {b:6} rows={len(r)}")
    # السلف: المصروفات اللي فيها «سلف»
    for b in sorted((K.get("exp") or {}).keys()):
        c, r = rows("exp", b)
        if not c: continue
        ix = {n: i for i, n in enumerate(c)}
        tnames = D.get("exp_types") or {}
        hits = []; refunded = 0
        for x in r:
            txt = " ".join(str(x[ix[n]] or "") for n in ("expense.name", "details") if n in ix) + " " + str(tnames.get(str(x[ix["expenseType"]]) if "expenseType" in ix else "", ""))
            if "سلف" in txt:
                if str(x[ix.get("refunded", 0)]).lower() == "true": refunded += 1
                else: hits.append(x)
        where = Cn.Counter("expense.name" if "سلف" in str(x[ix["expense.name"]] or "") else "details" if "سلف" in str(x[ix.get("details")] or "") else "type" for x in hits)
        print(f"  سلف {b}: {len(hits)} سلفة (+{refunded} مرتجعة) · الكلمة في: {dict(where)}")
    # التغذية بتاريخ الدفع من العمليات
    c, r = rows("ops", "all")
    if c:
        ix = {n: i for i, n in enumerate(c)}
        pd = [x for x in r if str(x[ix["paidAt"]] or "")[:7] == YM] if "paidAt" in ix else []
        print(f"  عمليات مدفوعة في {YM} (لمرتب التغذية): {len(pd)} · الخانات: {c}")
    print("  خانات المواعيد:", rows("apt", "haram")[0])
except Exception as e:
    print("  decrypt/read error:", str(e)[:200])

print("===== 2) skipped")
raise SystemExit(0)
with sync_playwright() as p:
    br = p.chromium.launch()
    ctx = br.new_context(storage_state=C.STATE) if os.path.exists(C.STATE) else br.new_context()
    pg = ctx.new_page()
    def on_req(r):
        try: b = r.post_data_json
        except Exception: return
        if isinstance(b, dict) and "query" in b:
            F.CAPT.append(b); F.SEEN["url"] = r.url
            F.SEEN["h"] = {k: v for k, v in r.headers.items() if k[:2] == "x-" or k in ("content-type", "authorization")}
    pg.on("request", on_req)
    pg.goto(C.SITE + "/calendar", wait_until="domcontentloaded", timeout=90000)
    for _ in range(16):
        pg.wait_for_timeout(500)
        if "/auth/login" in pg.url or pg.locator("input[type=password]:visible").count(): break
    if "/auth/login" in pg.url or pg.locator("input[type=password]:visible").count():
        C.login(pg, []); pg.goto(C.SITE + "/calendar", wait_until="domcontentloaded", timeout=90000)
    for _ in range(60):
        if F.SEEN.get("h", {}).get("x-user-id"): break
        pg.wait_for_timeout(1000)
    # كل اللينكات اللي في قوايم البرنامج
    try:
        hrefs = sorted({h for h in pg.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))") if h and h.startswith("/")})
        print("  لينكات القايمة:", [h for h in hrefs if not re.search(r"\d{3,}", h)][:80])
    except Exception as e:
        print("  menu:", str(e)[:120])
    # الـ schema (لو مسموح)
    try:
        s = F.gql(ctx, "{__schema{queryType{fields{name}}}}", {}, "__schema")
        names = [f["name"] for f in ((s or {}).get("queryType") or {}).get("fields") or []]
        print("  عدد الاستعلامات:", len(names))
        print("  اللي ليها علاقة:", [n for n in names if re.search(r"encounter|note|clinical|action|log|step|operation|assist|task|violation|attend", n, re.I)])
    except Exception as e:
        print("  schema غير متاح:", str(e)[:160])
    for tname in ("Appointment", "Encounter", "Note", "OperationStep", "UserAction"):
        try:
            t = F.gql(ctx, '{__type(name:"%s"){fields{name}}}' % tname, {}, "__type")
            print(f"  خانات {tname}:", [f["name"] for f in ((t or {}).get("fields") or [])][:80])
        except Exception as e:
            print(f"  {tname}: -", str(e)[:100])
    # افتح الصفحات اللي ممكن يكون فيها الـ Encounters والـ Notes وسجّل الاستعلامات اللي بتطلبها
    for path in ("/analytics", "/logs", "/logs/encounters", "/analytics/encounters", "/encounters/list", "/medical-records", "/clinical", "/logs/attendance", "/logs/notes", "/settings"):
        n0 = len(F.CAPT)
        try:
            pg.goto(C.SITE + path, wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(7000)
        except Exception as e:
            print(f"  {path}: goto error"); continue
        ops = []
        for b in F.CAPT[n0:]:
            q = b.get("query") or ""
            nm = b.get("operationName") or (re.findall(r"(?:query|mutation)\s+(\w+)", q) or ["?"])[0]
            body = q[q.find("{") + 1:] if "{" in q else ""
            root = (re.findall(r"^\s*(\w+)", body) or ["?"])[0]
            ops.append(f"{nm}/{root}")
        print(f"  {path} → {pg.url.replace(C.SITE,'')} · {sorted(set(ops))[:20]}")
        try:
            hh=sorted({h for h in pg.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))") if h and h.startswith("/") and not re.search(r"\d{3,}|[0-9a-f]{8}-", h)})
            print("     links:", hh[:60])
        except Exception: pass
    br.close()
# rerun
