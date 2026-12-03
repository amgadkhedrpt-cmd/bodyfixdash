"""🔎 PROBE 11 — هل المريض ممكن يكون متسجل برقم تاني (مش الأساسي) على Medicolize؟ (قراية بس)
1) أسامي خانات التليفون على المريض · 2) من الأرقام اللي فاتتنا ومش لاقيينها بالرقم الأساسي: كام منها متسجل كرقم تاني
اللوج عام: أسامي خانات وأعداد بس — مفيش أسامي مرضى ولا أرقام."""
import re, datetime as dt
from collections import Counter
import conf_probe as CP


def dec(a, key):
    if isinstance(a, dict): return a.get(key)
    if not isinstance(a, list): return None
    def r(i):
        v = a[i]
        if isinstance(v, dict): return {k: r(x) for k, x in v.items()}
        return [r(x) for x in v] if isinstance(v, list) else v
    for i, v in enumerate(a):
        if isinstance(v, dict) and key in v: return r(i)[key]


def ph10(s):
    d = re.sub(r"\D", "", str(s or ""))
    return d[-10:] if len(d) >= 10 else ""


def phones_in(v):
    """أي رقم تليفون جوه القيمة (نص / ليستة / أوبجكت)."""
    out = []
    if isinstance(v, dict): v = list(v.values())
    if isinstance(v, list):
        for x in v: out += phones_in(x)
    elif v is not None:
        for m in re.findall(r"[\d+][\d\s\-]{8,}\d", str(v)):
            p = ph10(m)
            if p: out.append(p)
    return out


CANDS = ["phone", "phones", "phoneNumbers", "phoneNumber2", "secondPhoneNumber", "secondaryPhoneNumber", "secondPhone",
         "secondaryPhone", "otherPhone", "otherPhoneNumber", "otherPhones", "alternativePhone", "alternativePhoneNumber",
         "altPhone", "additionalPhone", "additionalPhones", "extraPhone", "mobile", "mobileNumber", "mobile2", "landline",
         "landLine", "telephone", "tel", "homePhone", "workPhone", "whatsapp", "whatsappNumber", "whatsAppNumber",
         "emergencyPhone", "emergencyContact", "emergencyNumber", "contactNumber", "contactNumbers", "contacts",
         "guardianPhone", "relativePhone", "parentPhone", "phoneNumber1", "countryCode", "contact"]
SUBS = ["", "{number}", "{phoneNumber}", "{phone}", "{value}", "{name phoneNumber}"]


async def run_11(gql_call, page, cookie, headers, appts):
    print("🔎 PROBE 11 — رقم تاني للمريض على Medicolize (أسامي خانات وأعداد بس)")
    now = dt.datetime.utcnow()
    rng60 = [(now - dt.timedelta(days=60)).strftime("%Y-%m-%dT00:00:00.000Z"), now.strftime("%Y-%m-%dT23:59:59.000Z")]
    Q = ("query Q($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
         "{createdAppointments(orderBy:$orderBy skip:$skip take:$take rangeDate:$rangeDate){id patient{id phoneNumber %s}}}")
    found, sugg = [], Counter()
    for f in CANDS:
        for sub in SUBS:
            try:
                d = await gql_call(page, cookie, headers, Q % (f + sub), {"orderBy": "createdAt", "skip": 0, "take": 200, "rangeDate": rng60})
                lst = dec(d, "createdAppointments") or []
                vals = [((x or {}).get("patient") or {}).get(f) for x in lst if isinstance(x, dict)]
                filled = [v for v in vals if v not in (None, "", [], {})]
                diff = sum(1 for x, v in zip(lst, vals) if any(p != ph10(((x or {}).get("patient") or {}).get("phoneNumber")) for p in phones_in(v)))
                print(f"   ✅ patient.{f}{sub}: موجودة · مليانة {len(filled)}/{len(vals)} · فيها رقم مختلف عن الأساسي {diff}")
                found.append((f, sub)); break
            except Exception as e:
                m = str(e)
                for s in re.findall(r'[Dd]id you mean ([^?\]]+)', m):
                    for w in re.findall(r'"([A-Za-z0-9_]+)"', s): sugg[w] += 1
                if "selection of subfields" in m or "must have a selection" in m: continue
                if "Cannot query field" in m and sub: break
                if "Cannot query field" in m: break
    print("   💡 Medicolize اقترح:", ", ".join(w for w, _ in sugg.most_common(40)) or "—")
    # الخانات اللي Medicolize اقترحها ومجربناهاش
    extra = [w for w in sugg if re.search(r"phone|mobile|tel|contact|whats", w, re.I) and w not in CANDS and w != "phoneNumber"]
    for f in extra:
        for sub in SUBS:
            try:
                d = await gql_call(page, cookie, headers, Q % (f + sub), {"orderBy": "createdAt", "skip": 0, "take": 200, "rangeDate": rng60})
                lst = dec(d, "createdAppointments") or []
                vals = [((x or {}).get("patient") or {}).get(f) for x in lst if isinstance(x, dict)]
                print(f"   ✅ (مقترحة) patient.{f}{sub}: مليانة {sum(1 for v in vals if v not in (None, '', [], {}))}/{len(vals)}")
                found.append((f, sub)); break
            except Exception as e:
                if "subfields" in str(e): continue
                print(f"   ❌ {f}{sub}: {str(e)[:90]}"); break
    # البحث عن مريض بالرقم (زي خانة البحث في Medicolize)
    for root in ("patients", "searchPatients", "allPatients", "findPatients"):
        try:
            await gql_call(page, cookie, headers, "query{%s(skip:0 take:1){id}}" % root, {})
            print(f"   ✅ query {root}(skip,take): شغال")
        except Exception as e:
            print(f"   ℹ️ query {root}: {re.sub(r'[0-9]{6,}', '#', str(e))[:150]}")
    if not found:
        print("   ⛔ مفيش خانة رقم تاني على المريض"); return
    # كل الأرقام: أساسي + تاني (آخر 400 يوم من المواعيد)
    sel = " ".join(f + s for f, s in found)
    rng = [(now - dt.timedelta(days=400)).strftime("%Y-%m-%dT00:00:00.000Z"), now.strftime("%Y-%m-%dT23:59:59.000Z")]
    prim, sec, pts = set(), set(), set()
    for pg in range(80):
        try:
            d = await gql_call(page, cookie, headers, Q % sel, {"orderBy": "createdAt", "skip": pg * 500, "take": 500, "rangeDate": rng})
        except Exception as e:
            print("   ⚠️ paging:", str(e)[:80]); break
        lst = dec(d, "createdAppointments") or []
        for x in lst:
            p = (x or {}).get("patient") or {}
            pts.add(p.get("id")); pp = ph10(p.get("phoneNumber"))
            if pp: prim.add(pp)
            for f, _ in found:
                for q in phones_in(p.get(f)):
                    if q != pp: sec.add(q)
        if len(lst) < 500: break
    print(f"   👥 مرضى {len(pts)} · أرقام أساسية {len(prim)} · أرقام تانية (غير الأساسي) {len(sec)} · منها مش أساسي لحد تاني {len(sec - prim)}")
    # المكالمات الفايتة (من المخزن) اللي رقمها مش أساسي لأي مريض
    miss = set()
    for m in (now.strftime("%Y-%m"), (now.replace(day=1) - dt.timedelta(days=1)).strftime("%Y-%m")):
        for x in (CP.call({"action": "list", "prefix": f"calls/{m}/days"}).get("docs") or []):
            for r in CP.dd(x).get("r") or []:
                if r[2] == "m":
                    p = ph10(r[0])
                    if p: miss.add(p)
    nr = miss - prim
    print(f"   📵 أرقام فاتتنا (الشهر ده واللي قبله) {len(miss)} · مش رقم أساسي لأي مريض {len(nr)} · منهم متسجلين كرقم تاني {len(nr & sec)}")


TARGET = "ef75eace0fa28e73eb2ec532c45902693ed6bdf3f1914eb279e9824599b35617"   # رقم واحد (sha256 لآخر 10 أرقام) — الرقم نفسه مش في الكود ولا في اللوج


async def run(gql_call, page, cookie, headers, appts):
    """PROBE 12 — كل مكالمات رقم واحد في المخزن (وقت · خط · نوع · مدة) + أيام الرفع لكل خط — من غير الرقم."""
    import hashlib
    print("🔎 PROBE 12 — تاريخ رقم واحد في سجل المكالمات + أيام الرفع")
    hits, cover, near = [], Counter(), Counter()
    for m in ("2026-11", "2026-12"):
        docs = CP.call({"action": "list", "prefix": f"calls/{m}/days"}).get("docs") or []
        for x in docs:
            d = CP.dd(x); ln = d.get("ln"); rows = d.get("r") or []
            cover[(ln, d.get("d"))] += len(rows)
            base = dt.datetime.fromisoformat(d["d"] + "T00:00:00")
            for r in rows:
                raw = re.sub(r"\D", "", str(r[0]))
                p = raw[-10:]
                if hashlib.sha256(p.encode()).hexdigest() == TARGET:
                    t = base + dt.timedelta(seconds=r[1])
                    hits.append((t.strftime("%d/%m %H:%M:%S"), ln, r[2], r[3] if len(r) > 3 else None, len(raw)))
                elif len(raw) >= 7 and hashlib.sha256(("1008823" + raw[-3:]).encode()).hexdigest() == TARGET and raw[-7:-3] != "8823":
                    pass
    print(f"   📞 مكالمات الرقم ده: {len(hits)}")
    for h in sorted(hits): print("     ", h)
    days = sorted({k[1] for k in cover if k[1] and k[1] >= "2026-11-18"})
    for ln in sorted({k[0] for k in cover if k[0]}):
        print(f"   📂 خط {ln}: " + " · ".join(f"{dd[8:]}/{dd[5:7]}={cover.get((ln, dd), 0)}" for dd in days))
