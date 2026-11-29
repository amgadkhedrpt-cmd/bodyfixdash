# فحص مؤقت للقراية بس: صفحة Encounters في Logs + خانة المساعد في الموعد — أسامي خانات وأعداد بس
import json, os, re
import fin_sync as F
import collect_sync as C
from playwright.sync_api import sync_playwright

def ops_since(n0):
    out = []
    for b in F.CAPT[n0:]:
        q = b.get("query") or ""
        nm = b.get("operationName") or (re.findall(r"(?:query|mutation)\s+(\w+)", q) or ["?"])[0]
        body = q[q.find("{") + 1:] if "{" in q else ""
        root = (re.findall(r"^\s*(\w+)", body) or ["?"])[0]
        out.append((nm, root, b))
    return out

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

    print("===== 1) أكتوبر كله: أعداد بس")
    brs = F.gql(ctx, "{me{branches{id name}}}", {}, "me").get("branches") or []
    q = ("query E($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!,$branchId:ID)"
         "{patientEncounters(orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate,branchId:$branchId){id createdAt doctor{id} createdBy{id} appointment{id} branch{name}}}")
    for b in brs:
        tot = []; sk = 0
        while True:
            r = F.gql1(ctx, q, {"orderBy": "createdAt-asc", "skip": sk, "take": 500, "branchId": b["id"], "rangeDate": ["2026-10-01T00:00:00.000Z", "2026-10-31T23:59:59.000Z"]}, "patientEncounters") or []
            tot += r; sk += 500
            if len(r) < 500 or sk > 20000: break
        same = sum(1 for x in tot if (x.get("doctor") or {}).get("id") == (x.get("createdBy") or {}).get("id"))
        wapt = sum(1 for x in tot if x.get("appointment"))
        brn = {(x.get("branch") or {}).get("name") for x in tot}
        print(f"  فرع {'FIXZONE' if 'FIX' in b['name'].upper() else 'HARAM'}: encounters={len(tot)} · كتبها الدكتور نفسه={same} · كتبها حد تاني={len(tot)-same} · مربوطة بموعد={wapt} · فروع في الداتا={len(brn)}")
    print("===== 2) خلاص")
    br.close(); raise SystemExit(0)
    print("===== 2) خانة المساعد في الموعد")
    brs = F.gql(ctx, "{me{branches{id name}}}", {}, "me").get("branches") or []
    bid = next((b["id"] for b in brs if "FIXZONE" not in b["name"].upper().replace(" ", "")), brs[0]["id"] if brs else None)
    rng = ["2026-10-03T00:00:00.000Z", "2026-10-04T23:59:59.000Z"]
    for f in ("assistant{name}", "assistants{name}", "assistant{id name}", "assistant", "assistantId", "assistants", "assistantsIds"):
        q = ("query A($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!,$filters:Filter,$branchId:ID)"
             "{createdAppointments(branchId:$branchId,orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate,filters:$filters){id status " + f + "}}")
        try:
            rows = F.gql1(ctx, q, {"branchId": bid, "orderBy": "start-asc", "filters": {"status": [], "rangeDateKey": "start"}, "skip": 0, "take": 500, "rangeDate": rng}, "createdAppointments") or []
            key = f.split("{")[0]
            nn = sum(1 for r in rows if r.get(key))
            print(f"  ✅ {f}: rows={len(rows)} فيها قيمة={nn} · شكل القيمة={type(next((r.get(key) for r in rows if r.get(key)), None)).__name__}")
        except Exception as e:
            print(f"  ❌ {f}: {str(e)[:140]}")
    br.close()
