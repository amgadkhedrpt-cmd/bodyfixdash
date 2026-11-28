"""🔎 Probe 9 — توقيت التأكيد الحقيقي في الدقي (أول مرة اتعلّم Confirmed من سجل نشاط Medicolize) · أعداد بس"""
import json, re, datetime as dt
from collections import Counter, defaultdict
import conf_probe as CP
CAI = dt.timezone(dt.timedelta(hours=2))
def dec(a, key):
    if isinstance(a, dict): return a.get(key)
    if not isinstance(a, list): return None
    def r(i):
        v = a[i]
        if isinstance(v, dict): return {k: r(x) for k, x in v.items()}
        return [r(x) for x in v] if isinstance(v, list) else v
    for i, v in enumerate(a):
        if isinstance(v, dict) and key in v: return r(i)[key]
def wall(s): return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(CAI).replace(tzinfo=None)
async def run(gql_call, page, cookie, headers, appts):
    print("🔎 HIST PROBE 9 — توقيت التأكيد الحقيقي (من سجل نشاط Medicolize) · الدقي 1–25/11 · أعداد بس")
    A = {a.get("id"): a for a in appts}
    q = 'query Q($s:Int!,$t:Int!,$r:[DateTime!]!){userActions(orderBy:"createdAt-asc",skip:$s,take:$t,rangeDate:$r){action createdAt fields appointmentId createdBy{name}}}'
    seq = defaultdict(list)
    day = dt.datetime(2026, 10, 30, 22, tzinfo=dt.timezone.utc)
    while day < dt.datetime(2026, 11, 25, 22, tzinfo=dt.timezone.utc):
        sk = 0
        while True:
            d = await gql_call(page, cookie, headers, q, {"s": sk, "t": 500, "r": [day.strftime("%Y-%m-%dT%H:%M:%S.000Z"), (day + dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S.000Z")]})
            L = dec(d, "userActions") or []
            for u in L:
                if not isinstance(u, dict) or u.get("action") != "EDIT_APPOINTMENT": continue
                f = u.get("fields")
                if isinstance(f, str):
                    try: f = json.loads(f)
                    except Exception: f = []
                for it in f or []:
                    if isinstance(it, dict) and it.get("status"):
                        seq[u.get("appointmentId")].append((wall(u["createdAt"]), str(it["status"]).upper(), ((u.get("createdBy") or {}).get("name") or "?").split(" ")[0]))
            if len(L) < 500: break
            sk += 500
        day += dt.timedelta(days=1)
    R = defaultdict(Counter); NX = defaultdict(Counter); miss = 0
    for aid, S in seq.items():
        S.sort(); conf = [x for x in S if x[1] == "CONFIRMED"]
        if not conf: continue
        a = A.get(aid)
        if not a: miss += 1; continue
        if (a.get("branch") or {}).get("name") != "FIX ZONE": continue
        st = wall(a["start"])
        if not (dt.date(2026, 11, 1) <= st.date() <= dt.date(2026, 11, 25)): continue
        t, _, by = conf[0]                       # أول مرة اتعلّم Confirmed
        m = (st - t).total_seconds() / 60
        b = "يوم قبلها أو أكتر" if t.date() < st.date() else ("نفس اليوم قبلها بساعتين+" if m >= 120 else ("خلال ساعتين قبلها" if m >= 0 else "بعد ميعاده"))
        R[by][b] += 1; R[by]["n"] += 1
        if b == "بعد ميعاده":
            prev = [x[1] for x in S if x[0] < t]
            NX[by]["قبلها كانت " + (prev[-1] if prev else "مفيش")] += 1
            if len(conf) > 1: NX[by]["اتعلّم Confirmed أكتر من مرة"] += 1
        nxt = [x for x in S if x[0] > t and x[1] != "CONFIRMED"]
        if nxt:
            g = (nxt[0][0] - t).total_seconds() / 60
            NX[by]["(" + b + ") بعده " + nxt[0][1] + (" خلال دقيقتين" if g <= 2 else " خلال 15 د" if g <= 15 else " بعد +15 د")] += 1
        else: NX[by]["(" + b + ") مفيش بعده"] += 1
    print("appointments with status changes:", len(seq), "· not in fetched list:", miss)
    # ⏱️ فحص التوقيت: آخر تغيير حالة في سجل النشاط مقابل updatedAt بتاع الميعاد (الفرق بالدقايق)
    print("appt keys:", sorted(list(appts[0].keys()))[:40] if appts else None)
    D = Counter(); D2 = Counter()
    for aid, S in seq.items():
        a = A.get(aid)
        if not a: continue
        cx = [x[0] for x in S if "CANCEL" in x[1]]
        if a.get("cancel_at") and cx:
            try: D[max(-300, min(300, (round((wall(a["cancel_at"]) - cx[-1]).total_seconds() / 60) // 30) * 30))] += 1
            except Exception: pass
        if a.get("upd"):
            try: D2[max(-300, min(300, (round((wall(a["upd"]) - max(S)[0]).total_seconds() / 60) // 30) * 30))] += 1
            except Exception: pass
    print("upd sample type:", type(next((x.get("upd") for x in appts if x.get("upd")), None)).__name__, str(next((x.get("upd") for x in appts if x.get("upd")), ""))[:30])
    print("cancel_at - CANCELED event:", sorted(D.items()))
    print("upd - last event:", sorted(D2.items()))
    for by, k in sorted(R.items(), key=lambda x: -x[1]["n"]):
        if k["n"] < 3: continue
        n = k["n"]; print(f"===== {by}: n={n} · " + " · ".join(f"{b}: {k[b]} ({round(k[b]*100/n)}%)" for b in ("يوم قبلها أو أكتر", "نفس اليوم قبلها بساعتين+", "خلال ساعتين قبلها", "بعد ميعاده")))
        if NX[by]: print("      بعد ميعاده:", dict(NX[by]))
# run 9b
