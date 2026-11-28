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
    print("🔎 HIST PROBE 9f — هل الحالة في سجل النشاط هي القديمة ولا الجديدة؟ + توقيت التأكيد الصح (أعداد بس)")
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
    norm = lambda s: str(s or "").upper().replace(" ", "").replace("_", "")
    eq = ne = 0
    for aid, S in seq.items():
        a = A.get(aid)
        if not a: continue
        S.sort(); fin = norm(a.get("status_en") or a.get("status"))
        if norm(S[-1][1]) == fin: eq += 1
        else: ne += 1
    print(f"آخر حالة في السجل = حالة الميعاد دلوقتي: {eq} · مختلفة: {ne}")
    # لو السجل بيكتب الحالة القديمة: لحظة التأكيد = الحدث اللي بعده الحالة القديمة بقت CONFIRMED (أو الميعاد دلوقتي Confirmed)
    R = defaultdict(Counter)
    for aid, S in seq.items():
        a = A.get(aid)
        if not a or (a.get("branch") or {}).get("name") != "FIX ZONE": continue
        st = wall(a["start"])
        if not (dt.date(2026, 11, 1) <= st.date() <= dt.date(2026, 11, 25)): continue
        S.sort(); olds = [x[1] for x in S] + [norm(a.get("status_en") or a.get("status"))]
        for j in range(len(S)):
            if olds[j] != "CONFIRMED" and olds[j + 1] == "CONFIRMED":
                t, _, by = S[j]; m = (st - t).total_seconds() / 60
                b = "يوم قبلها أو أكتر" if t.date() < st.date() else ("نفس اليوم قبلها بساعتين+" if m >= 120 else ("خلال ساعتين قبلها" if m >= 0 else "بعد ميعاده"))
                R[by][b] += 1; R[by]["n"] += 1; break
    for by, k in sorted(R.items(), key=lambda x: -x[1]["n"]):
        if k["n"] < 3: continue
        n = k["n"]; print(f"===== {by}: n={n} · " + " · ".join(f"{b}: {k[b]} ({round(k[b]*100/n)}%)" for b in ("يوم قبلها أو أكتر", "نفس اليوم قبلها بساعتين+", "خلال ساعتين قبلها", "بعد ميعاده")))
# run 9f
