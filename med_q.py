# ⚡ «سؤال سريع» لـ Medicolize: Claude بيبعت سؤال صغير متشفّر → ده بيقرا الحتة دي بس (قراءة بس) → الرد متشفّر لمفتاح جلسة Claude.
# الأمر بييجي في MQ_BOX (input للـ workflow) متشفّر لمفتاح القناة (نفس مفتاح prl_cmd، مشتق من FIN_PASS).
# أي mutation مرفوضة. السجل العام: «RESULT: ok/failed» + عدد + نص متشفّر بس — من غير أسامي ولا أرقام.
import os, sys, json, re, time
from datetime import datetime, timedelta, timezone
os.environ.setdefault("SHEET_URL", ""); os.environ.setdefault("SHEET_KEY", "")
os.environ.setdefault("MZ_STATE", ".session/state.json")
from prl_cmd import open_box, seal_to
import collect_sync as cs
from playwright.sync_api import sync_playwright

T0 = time.time()
APPTS_Q = ("query Q($orderBy:String!,$skip:Int!,$take:Int!,$searchTerm:String,$rangeDate:[DateTime!]!,$filters:Filter)"
           "{createdAppointments(orderBy:$orderBy skip:$skip take:$take searchTerm:$searchTerm rangeDate:$rangeDate filters:$filters)"
           "{id start end status type doctor{name} branch{name} patient{id firstName lastName} createdAt updatedAt}}")


def day_range(d_from, d_to):
    """أيام القاهرة (YYYY-MM-DD) → مدى UTC (مصر بتغيّر بين +2 و+3)."""
    a = datetime.strptime(d_from, "%Y-%m-%d").replace(tzinfo=cs.TZ).astimezone(timezone.utc)
    b = (datetime.strptime(d_to, "%Y-%m-%d") + timedelta(days=1)).replace(tzinfo=cs.TZ).astimezone(timezone.utc) - timedelta(milliseconds=1)
    return [a.strftime("%Y-%m-%dT%H:%M:%S.000Z"), b.strftime("%Y-%m-%dT%H:%M:%S.999Z")]


def plan(cmd):
    """الأمر → لستة استعلامات (q, v, اسم المفتاح)."""
    out = []
    if cmd.get("appts"):
        a = cmd["appts"]; d1 = a.get("from") or a.get("date"); d2 = a.get("to") or d1
        for skip in range(0, int(a.get("max", 1500)), 500):
            out.append(("appts", APPTS_Q, {"orderBy": "start-desc", "skip": skip, "take": 500, "searchTerm": a.get("search", ""),
                                            "rangeDate": day_range(d1, d2), "filters": {"rangeDateKey": a.get("key", "start")}}, "createdAppointments"))
    for i, g in enumerate(cmd.get("gql") or []):
        out.append((g.get("name") or f"q{i}", g["q"], g.get("v") or {}, g.get("key")))
    for _, q, _, _ in out:
        if re.search(r"\bmutation\b|\bsubscription\b", q, re.I) or not re.match(r"\s*(query\b|\{)", q):
            raise ValueError("read-only queries only")
    return out


def main():
    cmd = open_box(json.loads(os.environ["MQ_BOX"]))
    todo = plan(cmd)
    res, errs = {}, {}
    with sync_playwright() as p:
        try: br = p.chromium.launch(channel="chrome")
        except Exception: br = p.chromium.launch()
        st = os.environ["MZ_STATE"]
        ctx = br.new_context(storage_state=st) if os.path.exists(st) else br.new_context()
        pg = ctx.new_page(); AUTH, SEEN = [], {}

        def on_req(r):
            try: b = r.post_data_json
            except Exception: return
            if isinstance(b, dict) and "query" in b and "url" not in SEEN:
                SEEN["url"] = r.url
                SEEN["h"] = {k: v for k, v in r.headers.items() if k[:2] == "x-" or k in ("content-type", "authorization")}
        pg.on("request", on_req)

        def on_resp(r):
            try:
                pd = r.request.post_data or ""
                if r.request.method == "POST" and re.search(r"login|signin|auth|token", pd + r.url, re.I): AUTH.append(r)
            except Exception: pass
        pg.on("response", on_resp)

        pg.goto(cs.SITE + "/calendar", wait_until="domcontentloaded", timeout=90000)
        for _ in range(40):
            if "url" in SEEN or "/auth/login" in pg.url or pg.locator("input[type=password]:visible").count(): break
            pg.wait_for_timeout(500)
        if "url" not in SEEN:
            print("login:", cs.login(pg, AUTH))
            os.makedirs(os.path.dirname(st), exist_ok=True); ctx.storage_state(path=st)
            if "/calendar" not in pg.url: pg.goto(cs.SITE + "/calendar", wait_until="domcontentloaded", timeout=90000)
            for _ in range(60):
                if "url" in SEEN: break
                pg.wait_for_timeout(500)
        print(f"ready in {time.time() - T0:.0f}s")

        for name, q, v, key in todo:
            if name == "appts" and isinstance(res.get("appts"), list) and len(res["appts"]) < v["skip"]:
                continue   # the previous page was the last one
            try:
                r = ctx.request.post(SEEN["url"], data={"query": q, "variables": v}, headers=SEEN["h"], timeout=90000)
                j = r.json()
                if isinstance(j, dict) and j.get("errors"):
                    errs[name] = str(j["errors"])[:300]; continue
                d = j.get("data") if isinstance(j, dict) else j
                val = cs.dec(d, key) if key else d
                if name == "appts":
                    res.setdefault("appts", []).extend(val or [])
                else:
                    res[name] = val
            except Exception as e:
                errs[name] = type(e).__name__ + ": " + str(e)[:200]
        br.close()
    reply = {"id": cmd.get("id"), "at": datetime.now(timezone.utc).isoformat(), "secs": round(time.time() - T0), "res": res, "err": errs}
    print(f"RESULT: ok — {len(res)} parts, {len(errs)} errors, {time.time() - T0:.0f}s")
    if cmd.get("reply"): print("REPLY:" + json.dumps(seal_to(cmd["reply"], reply)))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("RESULT: failed —", type(e).__name__); sys.exit(1)
