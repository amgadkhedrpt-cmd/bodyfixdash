# سحب مؤقت للقراية بس (مطابقة مرتبات أكتوبر): البيانات بتتشفّر بمفتاح عام والنتيجة مش بتتطبع في اللوج
import json, os, re, base64, gzip
import fin_sync as F
import collect_sync as C
from playwright.sync_api import sync_playwright
from cryptography.hazmat.primitives import serialization, hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

OUT = {}
try:
    OUT["fin_c"] = F.decrypt(open(F.ENC_C).read())
except Exception as e:
    print("fin_c:", str(e)[:100])
R_OCT = ["2026-09-30T22:00:00.000Z", "2026-10-31T21:59:59.000Z"]          # أكتوبر بتوقيت القاهرة
R_WIDE = ["2026-09-15T00:00:00.000Z", "2026-11-15T23:59:59.000Z"]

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
    brs = F.gql(ctx, "{me{branches{id name}}}", {}, "me").get("branches") or []
    OUT["branches"] = brs

    APT = ("query A($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!,$filters:Filter,$branchId:ID)"
           "{createdAppointments(branchId:$branchId,orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate,filters:$filters)"
           "{id start status type doctor{name} assistants{name} room{name} patient{id referenceId}}}")
    ENC = ("query E($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!,$branchId:ID)"
           "{patientEncounters(orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate,branchId:$branchId)"
           "{id createdAt updatedAt doctor{name} createdBy{name} patient{id referenceId} appointment{id start} branch{name}}}")
    OPS = ("query Q($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
           "{createdOperationSteps(orderBy:$orderBy skip:$skip take:$take rangeDate:$rangeDate)"
           "{id name end createdAt paidAt paidDate status total paid discount operation{name} doctor{name}"
           " patient{id referenceId} appointment{id start} branch{name}}}")
    OUT["apt"], OUT["enc"] = {}, {}
    for b in brs:
        OUT["apt"][b["name"]] = F.run_paged(ctx, [APT], "createdAppointments", {"branchId": b["id"], "orderBy": "start-asc", "filters": {"status": [], "rangeDateKey": "start"}}, R_OCT)
        OUT["enc"][b["name"]] = F.run_paged(ctx, [ENC], "patientEncounters", {"branchId": b["id"], "orderBy": "createdAt-asc"}, R_OCT)
        print("apt", len(OUT["apt"][b["name"]]), "enc", len(OUT["enc"][b["name"]]))
    OUT["ops"] = F.run_paged(ctx, [OPS], "createdOperationSteps", {"orderBy": "createdAt-asc"}, R_WIDE)
    print("ops", len(OUT["ops"]))

    # الملاحظات: الاستعلام زي ما الصفحة بتطلبه
    n0 = len(F.CAPT); nq = None
    try:
        pg.goto(C.SITE + "/logs/notes", wait_until="domcontentloaded", timeout=60000)
        for _ in range(15):
            pg.wait_for_timeout(1000)
            for b in F.CAPT[n0:]:
                if re.search(r"\buserNotes\s*\(", b.get("query") or "") and not re.search(r"total", (b.get("operationName") or ""), re.I):
                    nq = b; break
            if nq: break
    except Exception as e:
        print("notes goto:", str(e)[:80])
    if nq:
        v = dict(nq.get("variables") or {})
        OUT["notes_vars"] = sorted(v.keys())
        rows, sk = [], 0
        while True:
            vv = dict(v, skip=sk, take=500)
            if "rangeDate" in v: vv["rangeDate"] = R_WIDE
            part = F.gql1(ctx, nq["query"], vv, "userNotes") or []
            rows += part; sk += 500
            if len(part) < 500 or sk > 20000: break
        OUT["notes"] = rows
        print("notes", len(rows), "vars", sorted(v.keys()))
    else:
        print("notes: ما اتمسكش")
    br.close()

raw = gzip.compress(json.dumps(OUT, ensure_ascii=False, default=str).encode())
k = AESGCM.generate_key(256); iv = os.urandom(12)
pub = serialization.load_pem_public_key(open("pay_pub.pem", "rb").read())
wk = pub.encrypt(k, padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
os.makedirs("out", exist_ok=True)
json.dump({"k": base64.b64encode(wk).decode(), "iv": base64.b64encode(iv).decode(), "d": base64.b64encode(AESGCM(k).encrypt(iv, raw, None)).decode()}, open("out/pay_oct.enc.json", "w"))
print("حجم الملف المشفّر:", os.path.getsize("out/pay_oct.enc.json"))
# run 2
