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

    print("===== 1) Logs: التابات")
    pg.goto(C.SITE + "/logs/attendance", wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(6000)
    try:
        tabs = pg.eval_on_selector_all("[role=tab], a, button", "els => els.map(e => (e.innerText||'').trim()).filter(t => t && t.length < 30)")
        print("  نصوص:", sorted(set(tabs))[:80])
        hh = sorted({h for h in pg.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))") if h and h.startswith("/logs")})
        print("  لينكات logs:", hh)
    except Exception as e:
        print("  tabs:", str(e)[:120])
    for t in ("Encounters", "Encounter", "encounters", "الزيارات", "Clinical Notes"):
        n0 = len(F.CAPT)
        try:
            loc = pg.get_by_text(t, exact=True)
            if not loc.count(): continue
            loc.first.click(timeout=4000); pg.wait_for_timeout(7000)
        except Exception as e:
            print("  click", t, str(e)[:80]); continue
        print(f"  ضغطت «{t}» → {pg.url.replace(C.SITE,'')}")
        for nm, root, b in ops_since(n0):
            if re.search(r"me$|Flags|NOTIFICATION|LAST_ATTENDANCE|BRANCH", nm + root): continue
            q = b.get("query") or ""
            flds = sorted(set(re.findall(r"\b([a-zA-Z_]\w*)\b", q[q.find("{", q.find(root)):] if root in q else "")))[:70]
            print(f"   op={nm} root={root} vars={sorted((b.get('variables') or {}).keys())}")
            print(f"   fields={flds}")
        break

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
