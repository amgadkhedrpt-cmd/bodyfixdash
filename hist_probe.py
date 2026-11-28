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
    print("🔎 HIST PROBE 9e — أنواع الأحداث في سجل نشاط Medicolize (أسامي وأعداد بس)")
    q = 'query Q($s:Int!,$t:Int!,$r:[DateTime!]!){userActions(orderBy:"createdAt-asc",skip:$s,take:$t,rangeDate:$r){action createdAt fields appointmentId createdBy{name}}}'
    act = Counter(); fk = defaultdict(Counter); stv = defaultdict(Counter); hr = defaultdict(Counter)
    day = dt.datetime(2026, 11, 22, 22, tzinfo=dt.timezone.utc)
    while day < dt.datetime(2026, 11, 25, 22, tzinfo=dt.timezone.utc):
        sk = 0
        while True:
            d = await gql_call(page, cookie, headers, q, {"s": sk, "t": 500, "r": [day.strftime("%Y-%m-%dT%H:%M:%S.000Z"), (day + dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S.000Z")]})
            L = dec(d, "userActions") or []
            for u in L:
                if not isinstance(u, dict): continue
                a = u.get("action"); act[a] += 1
                f = u.get("fields")
                if isinstance(f, str):
                    try: f = json.loads(f)
                    except Exception: f = f[:0]
                if isinstance(f, dict): f = [f]
                for it in (f or []):
                    if isinstance(it, dict):
                        for k, v in it.items():
                            fk[a][k] += 1
                            if k == "status": stv[a][str(v)] += 1
                try: hr[a][wall(u["createdAt"]).hour] += 1
                except Exception: pass
            if len(L) < 500: break
            sk += 500
        day += dt.timedelta(days=1)
    print("actions:", act.most_common())
    for a in act:
        print("  ", a, "· fields:", fk[a].most_common(12), "· status values:", dict(stv[a]), "· hours:", sorted(hr[a].items()))
# run 9e
