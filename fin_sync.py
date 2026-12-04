# BodyFix finance sync: Medicolize Finances (Payments + Expense payments) + invoices + appointments since 2024-06
# -> data/fin.enc, encrypted with the owner's own password (GitHub secret FIN_PASS). Nothing readable is committed.
# data/fin_meta.json holds only field names, row counts and timings (no amounts, no names) so the sync can be checked.
import base64, gzip, json, os, re, sys, time, datetime as dt
import collect_sync as C
from playwright.sync_api import sync_playwright

PASS = os.environ.get("FIN_PASS", "")
START = "2024-06"
ENC, META = "data/fin.enc", "data/fin_meta.json"          # fin.enc = closed months (rarely rewritten)
ENC_T = "data/fin_today.enc"                               # today only: payments + appointments, every run (end-of-day summary)
ENC_C = "data/fin_c.enc"                                    # the last 2 months (small, rewritten when they change)
DROP_COLS = {"apt": {"patient.firstName", "patient.lastName"},
             "att": {"createdIp", "updatedIp", "startUseragent", "endUseragent", "startImage", "endImage",   # fingerprint: times + who only
                     "startLatitude", "startLongitude", "endLatitude", "endLongitude", "createdLocation", "updatedLocation"}}
MAX_BACKFILL = int(os.environ.get("FIN_BACKFILL", "30"))   # months per kind per branch per run (the first runs fill the history)
TZ = C.TZ
NOW = dt.datetime.now(dt.timezone.utc)
CUR = NOW.astimezone(TZ).strftime("%Y-%m")
META_D = {"at": C.NOW, "errors": []}
CAPT, SEEN = [], {}

APT_Q = ("query A($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!,$filters:Filter,$branchId:ID)"
         "{createdAppointments(branchId:$branchId,orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate,filters:$filters)"
         "{id start status type createdAt updatedAt createdBy{name} room{name} doctor{name} patient{id referenceId firstName lastName gender phoneNumber}}}")
APT_Q2 = ("query A($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!,$filters:Filter,$branchId:ID)"
          "{createdAppointments(branchId:$branchId,orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate,filters:$filters)"
          "{id start status type doctor{name} patient{id referenceId firstName lastName}}}")
CONF_Q = ("query A($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!,$filters:Filter,$branchId:ID)"
          "{createdAppointments(branchId:$branchId,orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate,filters:$filters)"
          "{id start status type createdAt updatedAt createdBy{name} updatedBy{name} lastUpdatedBy{name} modifiedBy{name} cancellationReason cancelReason cancelationReason doctor{name} patient{id referenceId firstName lastName phoneNumber secondaryPhoneNumber phoneNumber2 secondPhoneNumber secondaryPhone otherPhoneNumber alternativePhone phone2 mobile2}}}")
PH2_F = ['secondaryPhoneNumber', 'phoneNumber2', 'secondPhoneNumber', 'secondaryPhone', 'otherPhoneNumber', 'alternativePhone', 'phone2', 'mobile2']   # الرقم التاني (secondary) — الأسامي اللي مش موجودة بتتشال لوحدها
CONF_COLS = ["aid", "start", "up", "cr", "type", "pid", "pn", "ph", "doc", "b", "by", "seen", "puid", "ph2", "ub", "nx", "nxm"]   # nx/nxm = الحالة اللي بعد «مؤكد» وبعدها بكام دقيقة (من سجل النشاط)
UB_F = ["updatedBy", "lastUpdatedBy", "modifiedBy"]
RSN_F = ["cancellationReason", "cancelReason", "cancelationReason"]   # سبب الإلغاء — اللي مش موجود بيتشال لوحده
# 🔍 مراجعة يوم: كل ميعاد اتلغى / No Show — مين غيّر الحالة وإمتى وسبب الإلغاء (أول مرة السحب يشوفه بالحالة دي)
CX_COLS = ["aid", "start", "st", "up", "ub", "rsn", "type", "pid", "pn", "ph", "doc", "b", "by", "cr", "seen", "puid"]   # مين عمل «مؤكد» = آخر حد عدّل الميعاد ساعة ما السحب شافه مؤكد أول مرة (Medicolize بيكتب فوقه بعدين)
PAY_Q = ("query P($branchId:ID,$orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!,$filters:Filter)"
         "{payments(branchId:$branchId,orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate,filters:$filters)"
         "{id type amount balance refunded refundedAt details createdAt createdBy{name} doctor{name} transaction{treasury{publicName}}"
         " invoice{id referenceId total discount paid patient{id referenceId firstName lastName}}"
         " patient{id referenceId firstName lastName} appointment{type doctor{name}}}}")
EXP_Q = ("query E($branchId:ID,$orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!,$filters:Filter)"
         "{expensePayments(branchId:$branchId,orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate,filters:$filters)"
         "{id type amount details refunded refundedAt expenseType expense{name type date branch{name}} transaction{treasury{publicName}}"
         " createdAt createdBy{name}}}")
OPS_Q = ("query Q($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
         "{createdOperationSteps(orderBy:$orderBy skip:$skip take:$take rangeDate:$rangeDate)"
         "{id name end createdAt paidAt paidDate status total paid discount operation{name} doctor{name}"
         " patient{referenceId firstName lastName tags{name}} branch{name}}}")
XP_Q = ("query X($branchId:ID,$orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!,$filters:Filter)"
        "{expenses(branchId:$branchId,orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate,filters:$filters)"
        "{id name type mainType details amount paid date isDebt salaryAdjustment{id} user{name} supplier{name} createdAt branch{name} createdBy{name}}}")
# nutrition section: only nutrition / slimming services are kept from the operation steps (keeps the file small)
def _norm_ar(t):
    t = re.sub("[أإآ]", "ا", str(t or "")).replace("ة", "ه").replace("ى", "ي")
    return re.sub(r"\s+", " ", t).strip().lower()
NUT_RX = re.compile(r"تغذي|مونجار|ويجوفي|ريتا|تيرز|mounjaro|wegovy|ميزو|راديوفريكونسي|كرايو|كافيتيشن|اكسيليس|excilis|بشره|اسكن|كومبريشن"
                    r"|انبدي|inbody|^م ت \d|^م تغذي|نحت|تخسيس|\bdo\b|\brf\b|cryo|cavitation|تيارات", re.I)
ALAA_RX = re.compile(r"الاء|آلاء|alaa|حرفوش", re.I)


def keep_ops(r):
    n = _norm_ar(r.get("name")) + " " + _norm_ar((r.get("operation") or {}).get("name"))
    return bool(NUT_RX.search(n) or ALAA_RX.search(str((r.get("doctor") or {}).get("name") or "")))
INV_Q = ("query INV($branchId:ID,$orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
         "{invoices(branchId:$branchId,orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate)"
         "{id referenceId createdAt total paid discount patient{id referenceId firstName lastName} referralSource{name} doctor{name}}}")
INV_Q2 = ("query INV($branchId:ID,$orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
          "{invoices(branchId:$branchId,orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate)"
          "{id createdAt total paid discount patient{id referenceId firstName lastName} referralSource{name}}}")


# ---------- crypto (AES-256-GCM, key = PBKDF2-SHA256 of the password; the page does the same with WebCrypto) ----------
ITER = 250000


def _key(pw, salt):
    import hashlib
    return hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, ITER, 32)


def encrypt(obj):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    salt, iv = os.urandom(16), os.urandom(12)
    raw = gzip.compress(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)
    ct = AESGCM(_key(PASS, salt)).encrypt(iv, raw, None)
    return json.dumps({"v": 1, "kdf": "PBKDF2-SHA256", "iter": ITER, "salt": base64.b64encode(salt).decode(),
                       "iv": base64.b64encode(iv).decode(), "data": base64.b64encode(ct).decode()})


def decrypt(txt):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    j = json.loads(txt)
    salt, iv = base64.b64decode(j["salt"]), base64.b64decode(j["iv"])
    raw = AESGCM(_key(PASS, salt)).decrypt(iv, base64.b64decode(j["data"]), None)
    return json.loads(gzip.decompress(raw).decode("utf-8"))


# ---------- helpers ----------
def months(a, b):
    y, m = int(a[:4]), int(a[5:7])
    out = []
    while "%04d-%02d" % (y, m) <= b:
        out.append("%04d-%02d" % (y, m))
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


def mrange(k):
    y, m = int(k[:4]), int(k[5:7])
    a = dt.datetime(y, m, 1, tzinfo=TZ)
    b = dt.datetime(y + (m == 12), 1 if m == 12 else m + 1, 1, tzinfo=TZ)
    return [C.iso(a.astimezone(dt.timezone.utc)), C.iso((b - dt.timedelta(milliseconds=1)).astimezone(dt.timezone.utc))]


def flat(o, pre="", out=None, depth=0):
    """a row as {path: scalar}; nested objects become a.b paths, lists of objects are summarised"""
    out = {} if out is None else out
    if depth > 3:
        return out
    if isinstance(o, dict):
        for k, v in o.items():
            if k == "__typename":
                continue
            p = pre + k
            if isinstance(v, dict):
                flat(v, p + ".", out, depth + 1)
            elif isinstance(v, list):
                if v and all(isinstance(x, dict) for x in v):
                    names = [str(x.get("name") or x.get("title") or "") for x in v]
                    if any(names):
                        out[p + "[].name"] = " | ".join(n for n in names if n)[:300]
                    amts = [x.get("amount") for x in v if isinstance(x.get("amount"), (int, float))]
                    if amts:
                        out[p + "[].amount"] = sum(amts)
                elif v and not any(isinstance(x, (dict, list)) for x in v):
                    out[p] = " | ".join(str(x) for x in v)[:300]
            else:
                if isinstance(v, str) and len(v) > 400:
                    v = v[:400]
                out[p] = v
    return out


def table(rows, kind=""):
    cols = []
    seen = set()
    drop = DROP_COLS.get(kind, set())
    keep_id = kind == "inv"   # رقم الفاتورة: بيربطها بعدد الجلسات اللي جواها (packages.json) — تحليل الكشوفات
    fl = [{k: v for k, v in flat(r).items() if v is not None and k not in drop and (k != "id" or keep_id) and not k.endswith(".id")}
          for r in rows if isinstance(r, dict)]
    for f in fl:
        for k in f:
            if k not in seen:
                seen.add(k)
                cols.append(k)
    return {"cols": cols, "rows": [[f.get(c) for c in cols] for f in fl]}


# ---------- Medicolize ----------
STRIPPED = {}


def strip_field(q, f):
    """remove field `f` (and its sub-selection) from a query text"""
    out, i = q, 0
    m = re.search(r"(?<![\w$])%s\s*(\{)?" % re.escape(f), out[out.index("{"):])
    if not m:
        return out
    st = out.index("{") + m.start()
    en = out.index("{") + m.end()
    if m.group(1):
        depth = 1
        while depth and en < len(out):
            depth += {"{": 1, "}": -1}.get(out[en], 0)
            en += 1
    return out[:st] + out[en:]


FIXED_Q = {}


def gql(ctx, q, v, key):
    q0 = q
    q = FIXED_Q.get(q0, q)
    for _ in range(10):
        try:
            r = gql1(ctx, q, v, key)
            FIXED_Q[q0] = q
            return r
        except RuntimeError as e:
            bad = re.findall(r'Cannot query field \\?"(\w+)\\?"', str(e)) + \
                  re.findall(r'Field \\?"(\w+)\\?" of type [^.]*must have a selection', str(e))
            scal = re.findall(r'Field \\?"(\w+)\\?" must not have a selection', str(e))
            for f in scal:                       # a scalar asked with sub-fields: keep the field, drop its braces
                q = re.sub(r"(?<![\w$])%s\s*\{[^{}]*\}" % re.escape(f), f, q, count=1)
                STRIPPED.setdefault(key, []).append(f + "{}")
            if not bad and not scal:
                raise
            for f in bad:
                if f not in STRIPPED.setdefault(key, []):
                    STRIPPED[key].append(f)
                q = strip_field(q, f)
    return gql1(ctx, q, v, key)


def gql1(ctx, q, v, key):
    r = ctx.request.post(SEEN["url"], data={"query": q, "variables": v}, headers=SEEN["h"], timeout=120000)
    j = r.json()
    if j.get("errors") and not j.get("data"):
        raise RuntimeError(str(j["errors"])[:300])
    d = j.get("data")
    return C.dec(d, key)


def capture(pg, paths, want, avoid=r"total|count|sum|stat"):
    """open the app's own pages and keep the first list query whose name matches `want`"""
    tried = {}
    for path in paths:
        n0 = len(CAPT)
        try:
            pg.goto(C.SITE + path, wait_until="domcontentloaded", timeout=60000)
        except Exception as e:
            tried[path] = "goto: %s" % str(e)[:80]
            continue
        for _ in range(18):
            pg.wait_for_timeout(1000)
            for b in CAPT[n0:]:
                q = b.get("query") or ""
                name = b.get("operationName") or (re.findall(r"query\s+(\w+)", q) or [""])[0]
                if re.search(want, name + " " + q[:200], re.I) and not re.search(avoid, name, re.I) and "amount" in q:
                    tried[path] = {"url": pg.url, "op": name}
                    return b, tried
        tried[path] = {"url": pg.url, "ops": sorted({(b.get("operationName") or "?") for b in CAPT[n0:]})[:30]}
    return None, tried


def capture_att(pg, paths):
    """Logs → Attendance (fingerprint): keep the first list query about attendance; record what each page asked for"""
    tried = {}
    want = r"attend|clock|punch|finger|checkin|check_in|timesheet|presence"
    for path in paths:
        n0 = len(CAPT)
        try:
            pg.goto(C.SITE + path, wait_until="domcontentloaded", timeout=60000)
        except Exception as e:
            tried[path] = "goto: %s" % str(e)[:80]
            continue
        for i in range(15):
            pg.wait_for_timeout(1000)
            if i == 3:
                for t in ("Attendance", "Attendances", "الحضور", "Attendance Logs"):
                    try:
                        loc = pg.get_by_text(t, exact=True)
                        if loc.count():
                            loc.first.click(timeout=3000)
                            break
                    except Exception:
                        pass
            for b in CAPT[n0:]:
                q = b.get("query") or ""
                name = b.get("operationName") or (re.findall(r"(?:query|mutation)\s+(\w+)", q) or [""])[0]
                body = q[q.find("{") + 1:] if "{" in q else ""
                root = (re.findall(r"^\s*(\w+)", body) or [""])[0]
                if q.lstrip().startswith("query") and not re.search(r"CURRENT_USER|^me$|count|total|stat|summary|setting", name + " " + root, re.I) \
                        and (re.search(want, name, re.I) or re.search(want, root, re.I)):
                    tried[path] = {"url": pg.url, "op": name}
                    return b, tried
        tried[path] = {"url": pg.url, "ops": sorted({(b.get("operationName") or "?") for b in CAPT[n0:]})[:40],
                       "roots": sorted({(re.findall(r"^\s*(\w+)", (b.get("query") or "{")[(b.get("query") or "{").find("{") + 1:]) or ["?"])[0] for b in CAPT[n0:]})[:40]}
    return None, tried


def menu_paths(pg):
    """links under Finances in the app's own menu"""
    try:
        pg.goto(C.SITE + "/finances", wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(4000)
        hrefs = pg.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))")
        return sorted({h for h in hrefs if h and h.startswith("/") and re.search("financ|expens|payment|treasur", h, re.I)})
    except Exception as e:
        META_D["errors"].append("menu: %s" % str(e)[:120])
        return []


def run_listing(ctx, op, bid, rng):
    q = op["query"]
    root = re.search(r"\{\s*(\w+)\s*[\({]", q[q.index("{"):]).group(1)
    v0 = dict(op.get("variables") or {})
    v = dict(v0)
    has_skip = False
    for k in list(v):
        lk = k.lower()
        if lk in ("branchid", "branch"):
            v[k] = bid
        elif lk == "rangedate" or (lk.endswith("date") and isinstance(v[k], list)) or lk in ("range", "daterange"):
            v[k] = rng
        elif lk == "take":
            v[k] = 500
        elif lk == "skip":
            v[k] = 0
            has_skip = True
        elif lk == "searchterm":
            v[k] = ""
    if not any(k.lower() in ("branchid", "branch") for k in v) and re.search(r"\$branch(Id)?\b", q):
        v["branchId"] = bid
    rows, sk = [], 0
    while True:
        for k in v:
            if k.lower() == "skip":
                v[k] = sk
        part = gql(ctx, q, v, root) or []
        if isinstance(part, dict):
            part = next((x for x in part.values() if isinstance(x, list)), [])
        rows += part
        if not has_skip or len(part) < 500 or sk > 60000:
            break
        sk += 500
    return rows


def run_paged(ctx, qs, root, var, rng):
    last = None
    for q in qs:
        try:
            rows, sk = [], 0
            while True:
                v = dict(var, skip=sk, take=500, rangeDate=rng)
                part = gql(ctx, q, v, root) or []
                rows += part
                if len(part) < 500 or sk > 60000:
                    break
                sk += 500
            return rows
        except Exception as e:
            last = e
            META_D.setdefault("fallbacks", []).append("%s: %s" % (root, str(e)[:220]))
    raise last



# ---------- 💼 payroll-tab inputs (encrypted with the rest; from Oct 2026) ----------
PR_FROM, PR_OPS_FROM = "2026-08", "2026-05"
PR_ENC_Q = ("query E($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!,$branchId:ID)"
            "{patientEncounters(orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate,branchId:$branchId)"
            "{createdAt doctor{name} createdBy{name} patient{referenceId} appointment{start}}}")
PR_ASST_Q = ("query A($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!,$filters:Filter,$branchId:ID)"
             "{createdAppointments(branchId:$branchId,orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate,filters:$filters)"
             "{start status type doctor{name} assistants{name} patient{referenceId}}}")
PR_OPS_Q = ("query Q($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
            "{createdOperationSteps(orderBy:$orderBy skip:$skip take:$take rangeDate:$rangeDate)"
            "{name end paidAt status total paid discount doctor{name} patient{referenceId} branch{name}}}")
PR_FILE_RX = re.compile(r"^ج\s*ع\s*ط\s*\d+$|^جلسه علاج طبيعي$")
PR_NUT_EX = re.compile(r"ماجنتك|مجناتي|ليزر")
PR_NUT_RX = re.compile(r"حقن|كشف التغذ|تغذيه|^(م ت |متابعه ت )|كافيت|كرايو|كر ايو|راديو|فريكونس|rf|اكسيليس|excilis|هيدروفيشيال|بشره|تخسيس|تيارات", re.I)
PR_NOTE_RX = re.compile(r"مخالف|جزاء|مكاف|بونص|حافز")


def _pr_txt(h):
    import html as _h
    h = re.sub(r"<(br|/p|/h\d|/li)[^>]*>", " ", str(h or ""))
    return re.sub(r"\s+", " ", _h.unescape(re.sub(r"<[^>]+>", " ", h))).strip()[:1500]


def pr_inputs(ctx, pg, data, ALL, t0):
    """Encounters (file completion), assistants on appointments, penalty / bonus notes, operation steps for files and
    nutrition pay. Each part is separate: one failing doesn't stop the others or the rest of the sync."""
    K = data["kinds"]
    mons = [k for k in ALL if k >= PR_FROM]
    late = lambda k, st: k not in st or k in ALL[-2:]           # missing, or current / last month (late edits)
    info = {}
    def tl():
        return time.time() - t0 > 11 * 60
    # Encounters + assistants: per branch, per month
    for kind in ("pr_enc", "pr_asst"):
        n = 0
        try:
            for key, b in data["branches"].items():
                st = K.setdefault(kind, {}).setdefault(key, {})
                for k in mons:
                    if not late(k, st) or tl():
                        continue
                    if kind == "pr_enc":
                        rows = run_paged(ctx, [PR_ENC_Q], "patientEncounters", {"branchId": b["id"], "orderBy": "createdAt-asc"}, mrange(k))
                        out = [[r.get("createdAt"), (r.get("doctor") or {}).get("name"), (r.get("createdBy") or {}).get("name"),
                                (r.get("patient") or {}).get("referenceId"), (r.get("appointment") or {}).get("start")] for r in rows if isinstance(r, dict)]
                        st[k] = {"cols": ["createdAt", "doctor", "by", "pid", "aptStart"], "rows": out, "at": C.NOW}
                    else:
                        rows = run_paged(ctx, [PR_ASST_Q], "createdAppointments",
                                         {"branchId": b["id"], "orderBy": "start-asc", "filters": {"status": [], "rangeDateKey": "start"}}, mrange(k))
                        out = [[r.get("start"), r.get("status"), r.get("type"), (r.get("doctor") or {}).get("name"),
                                ", ".join(x.get("name") or "" for x in (r.get("assistants") or []) if isinstance(x, dict)),
                                (r.get("patient") or {}).get("referenceId")] for r in rows if isinstance(r, dict) and r.get("assistants")]
                        st[k] = {"cols": ["start", "status", "type", "doctor", "assistants", "pid"], "rows": out, "at": C.NOW}
                    n += len(out)
        except Exception as e:
            META_D["errors"].append("%s: %s" % (kind, str(e)[:160]))
        info[kind] = n
    # penalty / bonus notes: the query the Logs → Notes page uses
    try:
        st = K.setdefault("pr_notes", {}).setdefault("all", {})
        need = [k for k in mons if late(k, st)]
        if need and not tl():
            n0 = len(CAPT)
            nq = None
            pg.goto(C.SITE + "/logs/notes", wait_until="domcontentloaded", timeout=60000)
            for _ in range(15):
                pg.wait_for_timeout(1000)
                nq = next((x for x in CAPT[n0:] if re.search(r"\buserNotes\s*\(", x.get("query") or "")
                           and not re.search(r"total", x.get("operationName") or "", re.I)), None)
                if nq:
                    break
            if not nq:
                raise RuntimeError("notes query not seen")
            v0 = dict(nq.get("variables") or {})
            n = 0
            for k in need:
                rows, sk = [], 0
                while True:
                    part = gql1(ctx, nq["query"], dict(v0, skip=sk, take=500, rangeDate=mrange(k)), "userNotes") or []
                    rows += part
                    if len(part) < 500 or sk > 20000:
                        break
                    sk += 500
                out = []
                for r in rows:
                    t = _pr_txt(r.get("details")) if isinstance(r, dict) else ""
                    if not PR_NOTE_RX.search(t):
                        continue
                    us = r.get("users") if isinstance(r.get("users"), list) else []
                    out.append([r.get("createdAt"), ", ".join(u.get("name") or "" for u in us if isinstance(u, dict)), t])
                st[k] = {"cols": ["createdAt", "users", "details"], "rows": out, "at": C.NOW}
                n += len(out)
            info["pr_notes"] = n
    except Exception as e:
        META_D["errors"].append("pr_notes: %s" % str(e)[:160])
    # operation steps by creation month: completed physio steps (file completion) + nutrition / slimming (nutrition pay)
    try:
        st = K.setdefault("pr_ops", {}).setdefault("all", {})
        n = 0
        for k in [k for k in ALL if k >= PR_OPS_FROM]:
            ref = ALL[-4:] if NOW.astimezone(TZ).hour >= 22 else ALL[-2:]     # older package steps get paid / done later: nightly
            if not (k not in st or k in ref) or tl():
                continue
            rows = run_paged(ctx, [PR_OPS_Q], "createdOperationSteps", {"orderBy": "createdAt"}, mrange(k))
            out = []
            for r in rows:
                if not isinstance(r, dict):
                    continue
                nm, stt = _norm_ar(r.get("name")), str(r.get("status") or "").upper()
                fil = PR_FILE_RX.search(nm) and stt == "COMPLETED"
                nut = PR_NUT_RX.search(nm) and not PR_NUT_EX.search(nm) and stt != "REJECTED"
                if fil or nut:
                    out.append([r.get("name"), r.get("end"), r.get("paidAt"), r.get("status"), r.get("total"), r.get("paid"), r.get("discount"),
                                (r.get("doctor") or {}).get("name"), (r.get("patient") or {}).get("referenceId"), (r.get("branch") or {}).get("name")])
            st[k] = {"cols": ["name", "end", "paidAt", "status", "total", "paid", "discount", "doctor", "pid", "branch"], "rows": out, "at": C.NOW}
            n += len(out)
        info["pr_ops"] = n
    except Exception as e:
        META_D["errors"].append("pr_ops: %s" % str(e)[:160])
    META_D["payroll"] = info


def today_snapshot(branches):
    """light run (every 30 min): today's payments + appointments into a small encrypted file"""
    import hashlib
    c = NOW.astimezone(TZ)
    a = dt.datetime(c.year, c.month, c.day, tzinfo=TZ)
    rng = [C.iso(a.astimezone(dt.timezone.utc)), C.iso((a + dt.timedelta(days=1) - dt.timedelta(milliseconds=1)).astimezone(dt.timezone.utc))]
    out = {"v": 1, "day": a.strftime("%Y-%m-%d"), "at": C.NOW, "kinds": {"pay": {}, "apt": {}}}
    with sync_playwright() as p:
        try:
            br = p.chromium.launch(channel="chrome")
        except Exception:
            br = p.chromium.launch()
        ctx = br.new_context(storage_state=C.STATE) if os.path.exists(C.STATE) else br.new_context()
        pg = ctx.new_page()

        def on_req(r):
            try:
                b = r.post_data_json
            except Exception:
                return
            if isinstance(b, dict) and "query" in b:
                SEEN["url"] = r.url
                SEEN["h"] = {k: v for k, v in r.headers.items() if k[:2] == "x-" or k in ("content-type", "authorization")}
        pg.on("request", on_req)
        pg.goto(C.SITE + "/calendar", wait_until="domcontentloaded", timeout=90000)
        for _ in range(30):
            pg.wait_for_timeout(500)
            if SEEN.get("url") or "/auth/login" in pg.url:
                break
        if not SEEN.get("url"):
            C.login(pg, [])
            pg.goto(C.SITE + "/calendar", wait_until="domcontentloaded", timeout=90000)
            for _ in range(30):
                pg.wait_for_timeout(500)
                if SEEN.get("url"):
                    break
        for key, b in branches.items():
            pay = run_paged(ctx, [PAY_Q], "payments", {"branchId": b["id"], "orderBy": "createdAt-asc", "filters": {}}, rng)
            apt = run_paged(ctx, [APT_Q, APT_Q2], "createdAppointments", {"branchId": b["id"], "orderBy": "start-asc", "filters": {"status": [], "rangeDateKey": "start"}}, rng)
            out["kinds"]["pay"][key] = table(pay, "pay")
            out["kinds"]["apt"][key] = table(apt, "apt")
        br.close()
    body = json.dumps(dict(out, at=""), sort_keys=True, ensure_ascii=False).encode()
    h = hashlib.sha256(body).hexdigest()[:16]
    if h != META_D.get("today_hash") or not os.path.exists(ENC_T):
        with open(ENC_T, "w") as f:
            f.write(encrypt(out))
    META_D["today_hash"] = h
    META_D["today_at"] = C.NOW
    META_D["today_n"] = {k: {b: len(v.get("rows", [])) for b, v in bs.items()} for k, bs in out["kinds"].items()}


def main():
    if not PASS:
        print("FIN_PASS secret not set - finance sync skipped (add it in GitHub → Settings → Secrets → Actions)")
        META_D["skipped"] = "no FIN_PASS"
    old = {}
    for fn in (ENC, ENC_C):
        if PASS and os.path.exists(fn):
            try:
                o = decrypt(open(fn).read())
                old.setdefault("branches", {}).update(o.get("branches", {}))
                old.setdefault("types", {}).update(o.get("types", {}))
                old["xpv"] = max(old.get("xpv", 0), o.get("xpv", 0))
                old["aptv"] = max(old.get("aptv", 0), o.get("aptv", 0))
                old["opsv"] = max(old.get("opsv", 0), o.get("opsv", 0))
                old["invv"] = max(old.get("invv", 0), o.get("invv", 0))
                old["att_op"] = o.get("att_op") or old.get("att_op") or ""
                old.setdefault("exp_types", {}).update(o.get("exp_types", {}))
                for kind, bs in (o.get("kinds") or {}).items():
                    for b, ms in bs.items():
                        old.setdefault("kinds", {}).setdefault(kind, {}).setdefault(b, {}).update(ms)
            except Exception as e:
                print("old data not readable with this password (password changed?) - full refill:", str(e)[:80])
    data = {"v": 1, "start": START, "branches": old.get("branches", {}), "kinds": old.get("kinds", {}), "types": old.get("types", {}),
            "exp_types": old.get("exp_types", {})}
    ALL = months(START, CUR)
    if old.get("aptv", 0) < 5:                    # v5: by appointment day (rangeDateKey=start) instead of booking day — fetch again
        data["kinds"].pop("apt", None)
    data["aptv"] = 5
    if old.get("xpv", 0) < 2:                     # expenses list gained details / employee / supplier: fetch it again
        data["kinds"].pop("xp", None)
    data["xpv"] = 2
    if old.get("opsv", 0) < 3:                    # nutrition steps: paid date (revenue = collected) + slimming electric-current packages: fetch again
        data["kinds"].pop("ops", None)
    data["opsv"] = 3
    if old.get("invv", 0) < 2:                    # invoices keep their id (package size from packages.json): fetch again
        data["kinds"].pop("inv", None)
    data["invv"] = 2
    data["att_op"] = old.get("att_op", "")
    # the history is filled on every run; once complete, scheduled runs refresh only a few times a day (keeps the repo small)
    full = all(len(data["kinds"].get(kd, {}).get(b, {})) >= len(ALL) - 2 for kd in ("pay", "exp", "inv", "apt")
               for b in (data["branches"] or {"x": 0})) and data["branches"] \
        and len(data["kinds"].get("ops", {}).get("all", {})) >= len(ALL) - 2 \
        and all(len(data["kinds"].get("xp", {}).get(b, {})) >= len(ALL) - 2 for b in data["branches"])
    cai = NOW.astimezone(TZ)
    if PASS and full and os.environ.get("GITHUB_EVENT_NAME") == "schedule" and not ((cai.hour in (11, 14, 17, 20, 23) and cai.minute < 30) or cai.hour == 0):
        if os.path.exists(META):
            prev = json.load(open(META))
            META_D.clear()
            META_D.update(prev)
        META_D["skipped_at"] = C.NOW
        print("finance: history complete - this scheduled run only refreshes today (full refresh at 11, 14, 17, 20, 23)")
        try:
            today_snapshot(data["branches"])
        except Exception as e:
            META_D.setdefault("errors", []).append("today: %s" % str(e)[:160])
        return
    t0 = time.time()
    with sync_playwright() as p:
        try:
            br = p.chromium.launch(channel="chrome")
        except Exception:
            br = p.chromium.launch()
        ctx = br.new_context(storage_state=C.STATE) if os.path.exists(C.STATE) else br.new_context()
        pg = ctx.new_page()

        def on_req(r):
            try:
                b = r.post_data_json
            except Exception:
                return
            if isinstance(b, dict) and "query" in b:
                CAPT.append(b)
                SEEN["url"] = r.url
                SEEN["h"] = {k: v for k, v in r.headers.items() if k[:2] == "x-" or k in ("content-type", "authorization")}
        pg.on("request", on_req)
        pg.goto(C.SITE + "/calendar", wait_until="domcontentloaded", timeout=90000)
        for _ in range(16):
            pg.wait_for_timeout(500)
            if "/auth/login" in pg.url or pg.locator("input[type=password]:visible").count():
                break
        if "/auth/login" in pg.url or pg.locator("input[type=password]:visible").count():
            C.login(pg, [])
            try:
                ctx.storage_state(path=C.STATE)
            except Exception:
                pass
            pg.goto(C.SITE + "/calendar", wait_until="domcontentloaded", timeout=90000)
        for _ in range(60):
            if SEEN.get("h", {}).get("x-user-id"):
                break
            pg.wait_for_timeout(1000)
        brs = gql(ctx, "{me{branches{id name}}}", {}, "me").get("branches") or []
        for b in brs:
            key = "dokki" if "FIXZONE" in b["name"].upper().replace(" ", "") else "haram"
            data["branches"][key] = {"id": b["id"], "name": b["name"]}
        try:
            raw = (gql(ctx, "{me{company{appointmentTypes}}}", {}, "me").get("company") or {}).get("appointmentTypes")
            lst = json.loads(raw) if isinstance(raw, str) else (raw or [])
            data["types"] = {t["enum"]: str(t["name"]).strip() for t in lst if isinstance(t, dict) and t.get("enum") and t.get("name")}
        except Exception as e:
            META_D["errors"].append("types: %s" % str(e)[:120])
        # expense items are saved as codes (Enum1…): their names live in the company settings, like appointment types
        data.setdefault("exp_types", {})
        for qq, path in (("{me{company{expenseTypes}}}", ("company", "expenseTypes")), ("{me{company{expensesTypes}}}", ("company", "expensesTypes")),
                         ("{me{company{expenseCategories}}}", ("company", "expenseCategories"))):
            try:
                o = gql(ctx, qq, {}, "me")
                raw = (o.get(path[0]) or {}).get(path[1])
                lst = json.loads(raw) if isinstance(raw, str) else (raw or [])
                mp_ = {str(t.get("enum") or t.get("id") or t.get("value")): str(t.get("name") or t.get("label") or "").strip()
                       for t in lst if isinstance(t, dict) and (t.get("enum") or t.get("id") or t.get("value")) and (t.get("name") or t.get("label"))}
                if mp_:
                    data["exp_types"] = mp_
                    META_D["exp_types_from"] = qq
                    break
            except Exception as e:
                META_D.setdefault("exp_types_tries", []).append(str(e)[:150])
        mp = menu_paths(pg)
        META_D["finance_links"] = mp
        pay_paths = [x for x in mp if re.search("payment", x, re.I) and not re.search("expens", x, re.I)] + \
                    ["/finances/payments", "/finances/payment", "/payments"]
        exp_paths = [x for x in mp if re.search("expens", x, re.I)] + \
                    ["/finances/expense-payments", "/finances/expenses-payments", "/finances/expensePayments",
                     "/finances/expenses", "/finances/expense", "/expenses"]
        ops = {}
        ops["pay"], META_D["pay_pages"] = capture(pg, list(dict.fromkeys(pay_paths)), r"payment", r"total|count|sum|stat|expens")
        n_exp0 = len(CAPT)
        ops["exp"], META_D["exp_pages"] = capture(pg, list(dict.fromkeys(exp_paths)), r"expens")
        ops["xp"], META_D["xp_pages"] = capture(pg, ["/finances/expenses", "/expenses", "/finances/expense"], r"^(GET_)?EXPENSES\b", r"PAYMENT|total|count|sum|stat")
        META_D["exp_page_ops"] = sorted({re.sub(r"\s+", " ", b.get("query") or "")[:300] for b in CAPT[n_exp0:]
                                         if re.search(r"expenseType|company|setting", b.get("query") or "", re.I)})[:8]
        try:
            ops["att"], META_D["att_pages"] = capture_att(pg, ["/logs/attendance", "/logs/attendances", "/logs/attendance-logs", "/logs/attendanceLogs",
                                                               "/logs/employees-attendance", "/logs/employee-attendance", "/attendance", "/logs"])
        except Exception as e:
            ops["att"] = None
            META_D["errors"].append("att capture: %s" % str(e)[:160])
        for k in ("pay", "exp", "xp", "att"):
            if ops.get(k):
                META_D[k + "_op"] = {"name": ops[k].get("operationName"), "vars": sorted((ops[k].get("variables") or {}).keys()),
                                    "query": re.sub(r"\s+", " ", ops[k]["query"])[:1500]}
        if not PASS:
            br.close()
            return
        def own_or_page(q, root, kind):
            def f(bid, rng):
                try:
                    return run_paged(ctx, [q], root, {"branchId": bid, "orderBy": "createdAt-asc", "filters": {}}, rng)
                except Exception as e:
                    META_D["errors"].append("%s own query: %s" % (kind, str(e)[:200]))
                    if not ops[kind]:
                        raise
                    return run_listing(ctx, ops[kind], bid, rng)
            return f
        kinds = {
            "pay": own_or_page(PAY_Q, "payments", "pay"),
            "exp": own_or_page(EXP_Q, "expensePayments", "exp"),
            "inv": lambda bid, rng: run_paged(ctx, [INV_Q, INV_Q2], "invoices", {"branchId": bid, "orderBy": "createdAt-asc"}, rng),
            "apt": lambda bid, rng: run_paged(ctx, [APT_Q, APT_Q2], "createdAppointments",
                                              {"branchId": bid, "orderBy": "start-asc", "filters": {"status": [], "rangeDateKey": "start"}}, rng),
            "xp": own_or_page(XP_Q, "expenses", "xp"),
            "att": (lambda bid, rng: run_listing(ctx, ops["att"], bid, rng)) if ops.get("att") else None,
            "ops": lambda bid, rng: [r for r in run_paged(ctx, [OPS_Q, OPS_Q.replace(" discount", "")], "createdOperationSteps",
                                                          {"orderBy": "createdAt"}, rng) if isinstance(r, dict) and keep_ops(r)],
        }
        an = (ops.get("att") or {}).get("operationName") or ""
        if an and data.get("att_op") != an + "|v2":
            data["kinds"].pop("att", None)                 # different / first attendance query: fetch the history again
            data["att_op"] = an + "|v2"
        for kind, fn in kinds.items():
            if not fn:
                META_D["errors"].append("%s: no query found" % kind)
                continue
            store = data["kinds"].setdefault(kind, {})
            targets = list(data["branches"].items())
            if kind == "ops":
                targets = [("all", {"id": None})]        # steps have no branch filter: one list, split by branch.name in the page
            if kind == "att" and not re.search(r"\$branch", ops["att"]["query"], re.I):
                targets = [("all", {"id": None})]        # fingerprint logs: one list, split by branch / employee in the page
            if kind == "exp" and ops["exp"] and not re.search(r"\$branch", ops["exp"]["query"], re.I):
                targets = [("all", {"id": None})]        # one list for both branches (split later by its branch column, if any)
                META_D["exp_scope"] = "all"
            for key, b in targets:
                bstore = store.setdefault(key, {})
                todo = [k for k in ALL if k not in bstore]
                refresh = [k for k in ALL[-2:] if k in bstore]        # current + last month every run (late edits)
                if kind == "ops":
                    refresh = [k for k in ALL[-4:] if k in bstore]    # package steps get paid / done over the next months
                    if NOW.astimezone(TZ).weekday() == 4 and NOW.astimezone(TZ).hour >= 22:
                        refresh = [k for k in ALL if k in bstore]      # Friday night: the whole history
                if kind == "inv" and (NOW.astimezone(TZ).hour >= 22 or os.environ.get("FIN_FULL")):
                    refresh = [k for k in ALL if k in bstore]          # every night: old invoices get paid later
                for k in todo[:MAX_BACKFILL] + refresh:
                    if time.time() - t0 > 10 * 60:
                        META_D["errors"].append("time limit - continues next run")
                        break
                    try:
                        rr = mrange(k)
                        if kind == "apt" and k == ALL[-1]:          # الشهر الحالي + المواعيد الجاية (90 يوم) — بقت بيوم الميعاد
                            rr = [rr[0], C.iso((NOW + dt.timedelta(days=90)).astimezone(dt.timezone.utc))]
                        rows = fn(b["id"], rr)
                        bstore[k] = table(rows, kind)
                        bstore[k]["at"] = C.NOW
                    except Exception as e:
                        META_D["errors"].append("%s %s %s: %s" % (kind, key, k, str(e)[:160]))
                    time.sleep(0.2)
        # 📞 confirmations snapshot: every appointment that is Confirmed right now (yesterday .. +4 days), with the exact
        # time Medicolize last changed it (= when it was confirmed). Kept by appointment id the first time it is seen,
        # so a later check-in / completion doesn't erase it. The page matches it against the uploaded call logs.
        try:
            c3 = NOW.astimezone(TZ)
            a0 = dt.datetime(c3.year, c3.month, c3.day, tzinfo=TZ) - dt.timedelta(days=1)
            rng = [C.iso(a0.astimezone(dt.timezone.utc)), C.iso((a0 + dt.timedelta(days=6) - dt.timedelta(milliseconds=1)).astimezone(dt.timezone.utc))]
            cst = data["kinds"].setdefault("conf", {}).setdefault("all", {})
            have = {r[0] for t in cst.values() for r in t.get("rows", [])}
            byaid = {r[0]: (t, r) for t in cst.values() for r in t.get("rows", [])}   # عشان نكمّل الرقم التاني للصفوف القديمة
            n_conf = n_new = n_cx = 0
            cxs = data["kinds"].setdefault("cx", {}).setdefault("all", {})
            cx_by = {r[0]: (t, r) for t in cxs.values() for r in t.get("rows", [])}
            for key, b in data["branches"].items():
                rows = run_paged(ctx, [CONF_Q], "createdAppointments", {"branchId": b["id"], "orderBy": "start-asc", "filters": {"status": [], "rangeDateKey": "start"}}, rng)
                for r in rows:
                    stu = str((r or {}).get("status") or "").upper() if isinstance(r, dict) else ""
                    if stu in ("CANCELED", "CANCELLED", "NOSHOW", "NO_SHOW"):
                        try:
                            aid = r.get("id"); pt = r.get("patient") or {}
                            ub = next(((r.get(f) or {}).get("name") for f in UB_F if isinstance(r.get(f), dict) and (r.get(f) or {}).get("name")), None)
                            rsn = next((str(r.get(f)) for f in RSN_F if r.get(f)), None)
                            if not META_D.get("rsn_field"):
                                META_D["rsn_field"] = next((f for f in RSN_F if f in r), "") or "مش موجود"
                            old = cx_by.get(aid)
                            if old and old[1][2] == stu:
                                if rsn and not old[1][5]: old[1][5] = rsn
                                continue                      # نفس الحالة → سيب مين/إمتى زي ما اتسجلوا أول مرة
                            mk = dt.datetime.fromisoformat(str(r["start"]).replace("Z", "+00:00")).astimezone(TZ).strftime("%Y-%m")
                            row = [aid, r.get("start"), stu, r.get("updatedAt"), ub, rsn, r.get("type"), pt.get("referenceId"),
                                   " ".join(x for x in (pt.get("firstName"), pt.get("lastName")) if x), pt.get("phoneNumber"),
                                   (r.get("doctor") or {}).get("name"), key, (r.get("createdBy") or {}).get("name"), r.get("createdAt"), C.NOW, pt.get("id")]
                            if old:
                                old[1][:] = row
                            else:
                                t_ = cxs.setdefault(mk, {"cols": CX_COLS, "rows": []}); t_["rows"].append(row); cx_by[aid] = (t_, row)
                            n_cx += 1
                        except Exception as e:
                            META_D["errors"].append("cx: %s" % str(e)[:120])
                        continue
                    if not isinstance(r, dict) or stu != "CONFIRMED":
                        continue
                    n_conf += 1
                    aid = r.get("id")
                    pt = r.get("patient") or {}
                    ub = next(((r.get(f) or {}).get("name") for f in UB_F if isinstance(r.get(f), dict) and (r.get(f) or {}).get("name")), None)
                    if not META_D.get("ub_field"):
                        META_D["ub_field"] = next((f for f in UB_F if f in r), "") or "مش موجود"
                    if aid and aid in have:
                        tb0, r00 = byaid.get(aid, (None, None))
                        # لسه ما اتسجلش مين عمل «مؤكد» والميعاد ما اتعدلش من ساعتها → آخر واحد عدّل = اللي أكد
                        if r00 is not None and ub and str(r.get("updatedAt") or "") == str(r00[2] or ""):
                            if tb0.get("cols") != CONF_COLS: tb0["cols"] = CONF_COLS
                            while len(r00) < len(CONF_COLS): r00.append(None)
                            if not r00[CONF_COLS.index("ub")]: r00[CONF_COLS.index("ub")] = ub
                        tb, r0 = byaid.get(aid, (None, None))   # (مش t0 — ده وقت بداية السحب)
                        p2 = next((str(pt.get(f)) for f in PH2_F if pt.get(f)), None)
                        if not META_D.get("ph2_field"):
                            META_D["ph2_field"] = next((f for f in PH2_F if f in pt), "") or "مش موجود"
                        if p2:
                            META_D["ph2_n"] = META_D.get("ph2_n", 0) + 1
                        if r0 is not None and p2:
                            if tb.get("cols") != CONF_COLS:
                                tb["cols"] = CONF_COLS
                            while len(r0) < len(CONF_COLS):
                                r0.append(None)
                            r0[CONF_COLS.index("ph2")] = p2
                        continue
                    if not aid:
                        continue
                    try:
                        mk = dt.datetime.fromisoformat(str(r["start"]).replace("Z", "+00:00")).astimezone(TZ).strftime("%Y-%m")
                    except Exception:
                        continue
                    t = cst.setdefault(mk, {"cols": CONF_COLS, "rows": []})
                    t["rows"].append([aid, r.get("start"), r.get("updatedAt"), r.get("createdAt"), r.get("type"), pt.get("referenceId"),
                                      " ".join(x for x in (pt.get("firstName"), pt.get("lastName")) if x), pt.get("phoneNumber"),
                                      (r.get("doctor") or {}).get("name"), key, (r.get("createdBy") or {}).get("name"), C.NOW, pt.get("id"),
                                      next((str(pt.get(f)) for f in PH2_F if pt.get(f)), None), ub])
                    if not META_D.get("ph2_field"):
                        META_D["ph2_field"] = next((f for f in PH2_F if f in pt), "") or "مش موجود"
                    if next((1 for f in PH2_F if pt.get(f)), None):
                        META_D["ph2_n"] = META_D.get("ph2_n", 0) + 1
                    have.add(aid)
                    n_new += 1
            # 🕓 تاريخ التأكيد من سجل نشاط Medicolize (userActions): مين خلّى الميعاد CONFIRMED وإمتى — بيكمّل الأيام اللي قبل
            #    ما السحب ده يبدأ يسجّل (من 25/10)، وبعد كده آخر يومين في كل سحب · فيه برده الاسم الحقيقي للي أكدت (createdBy)
            try:
                UA_Q = ("query U($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!){userActions(orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate)"
                        "{action createdAt fields appointmentId createdBy{name}}}")
                # ⚠️ سجل النشاط بيكتب الحالة «القديمة» (قبل التعديل) — فلحظة التأكيد = الحدث اللي بعده الحالة القديمة بقت CONFIRMED
                #    (أو الميعاد دلوقتي Confirmed) · ومين أكد = اللي عمل الحدث ده · conf_bf3: إعادة حساب كل اللي فات من 25/10 مرة واحدة
                full = not data.get("conf_bf3")
                d0 = dt.datetime(2026, 10, 25, tzinfo=TZ) if full else a0 - dt.timedelta(days=1)
                seqs = {}
                dd_ = d0
                while dd_ <= a0 + dt.timedelta(days=1):
                    r1 = [C.iso(dd_.astimezone(dt.timezone.utc)), C.iso((dd_ + dt.timedelta(days=1) - dt.timedelta(milliseconds=1)).astimezone(dt.timezone.utc))]
                    for u in run_paged(ctx, [UA_Q], "userActions", {"orderBy": "createdAt-asc"}, r1):
                        if not isinstance(u, dict) or u.get("action") != "EDIT_APPOINTMENT" or not u.get("appointmentId"):
                            continue
                        f = u.get("fields")
                        if isinstance(f, str):
                            try: f = json.loads(f)
                            except Exception: f = []
                        for it in (f or []):
                            if isinstance(it, dict) and it.get("status"):
                                seqs.setdefault(u["appointmentId"], []).append((str(u.get("createdAt")), str(it["status"]).upper(),
                                    (u.get("createdBy") or {}).get("name") if isinstance(u.get("createdBy"), dict) else None))
                    dd_ += dt.timedelta(days=1)
                ev = seqs
                def conf_pick(aid, r):
                    S = sorted(seqs.get(aid, []), key=lambda x: x[0])
                    olds = [x[1] for x in S] + [str(r.get("status") or "").upper().replace(" ", "")]
                    hits = [j for j in range(len(S)) if olds[j] != "CONFIRMED" and olds[j + 1] == "CONFIRMED"]
                    if not hits: return None
                    pre = [j for j in hits if S[j][0] <= str(r.get("start"))] or hits
                    j = pre[-1]; t_, by_ = S[j][0], S[j][2]; nx_ = nxm_ = None
                    if j + 1 < len(S):                     # الحدث اللي بعده خرّج الميعاد من Confirmed → لحالة olds[j+2]
                        nx_ = olds[j + 2]
                        try: nxm_ = round((dt.datetime.fromisoformat(S[j + 1][0].replace("Z", "+00:00")) - dt.datetime.fromisoformat(str(t_).replace("Z", "+00:00"))).total_seconds() / 60)
                        except Exception: nxm_ = None
                    return t_, by_, nx_, nxm_
                n_bf = n_ub = 0
                if seqs:
                    rngB = [C.iso(d0.astimezone(dt.timezone.utc)), rng[1]]
                    for key, b in data["branches"].items():
                        for r in run_paged(ctx, [CONF_Q], "createdAppointments", {"branchId": b["id"], "orderBy": "start-asc", "filters": {"status": [], "rangeDateKey": "start"}}, rngB):
                            if not isinstance(r, dict) or r.get("id") not in seqs:
                                continue
                            aid = r["id"]; pk = conf_pick(aid, r)
                            if not pk: continue
                            t_, by_, nx_, nxm_ = pk
                            if aid in have:
                                tb0, r00 = byaid.get(aid, (None, None))
                                if r00 is not None:
                                    if tb0.get("cols") != CONF_COLS: tb0["cols"] = CONF_COLS
                                    while len(r00) < len(CONF_COLS): r00.append(None)
                                    if (full or not r00[CONF_COLS.index("ub")]) and by_:
                                        r00[CONF_COLS.index("ub")] = by_; r00[CONF_COLS.index("up")] = t_; n_ub += 1
                                    if nx_ and (full or not r00[CONF_COLS.index("nx")]):
                                        r00[CONF_COLS.index("nx")] = nx_; r00[CONF_COLS.index("nxm")] = nxm_
                                continue
                            pt = r.get("patient") or {}
                            try:
                                mk = dt.datetime.fromisoformat(str(r["start"]).replace("Z", "+00:00")).astimezone(TZ).strftime("%Y-%m")
                            except Exception:
                                continue
                            t = cst.setdefault(mk, {"cols": CONF_COLS, "rows": []})
                            t["rows"].append([aid, r.get("start"), t_, r.get("createdAt"), r.get("type"), pt.get("referenceId"),
                                              " ".join(x for x in (pt.get("firstName"), pt.get("lastName")) if x), pt.get("phoneNumber"),
                                              (r.get("doctor") or {}).get("name"), key, (r.get("createdBy") or {}).get("name"), C.NOW, pt.get("id"),
                                              next((str(pt.get(f)) for f in PH2_F if pt.get(f)), None), by_, nx_, nxm_])
                            have.add(aid); byaid[aid] = (t, t["rows"][-1]); n_bf += 1
                data["conf_bf"] = data["conf_bf2"] = data["conf_bf3"] = C.NOW
                META_D["conf_hist"] = {"from": d0.strftime("%Y-%m-%d"), "events": len(ev), "added": n_bf, "named": n_ub}
            except Exception as e:
                META_D["errors"].append("conf_hist: %s" % str(e)[:160])
            for mk in [k for k in cst if k < months(START, CUR)[-4]]:
                cst.pop(mk, None)                       # keep ~4 months
            for mk in [k for k in cxs if k < months(START, CUR)[-4]]:
                cxs.pop(mk, None)
            META_D["conf"] = {"confirmed_now": n_conf, "new": n_new, "cx_changed": n_cx}
        except Exception as e:
            META_D["errors"].append("conf: %s" % str(e)[:160])
        try:
            pr_inputs(ctx, pg, data, ALL, t0)
        except Exception as e:
            META_D["errors"].append("payroll: %s" % str(e)[:160])
        br.close()
    # complete-errors snapshot (nightly): errors still open at the end of the session day are kept even if fixed later
    cai2 = NOW.astimezone(TZ)
    if PASS and (cai2.hour in (22, 23, 0) or os.environ.get("FIN_DOCERR")) and os.path.exists("data/audit.json"):
        try:
            import audit_err
            day = (cai2 - dt.timedelta(hours=3)).strftime("%Y-%m-%d")
            rows, info = audit_err.snapshot(json.load(open("data/audit.json", encoding="utf-8")), open("index.html", encoding="utf-8").read(), day)
            st = data["kinds"].setdefault("docerr", {}).setdefault("all", {})
            added = 0
            for r in rows:
                mk = r[0][6:10] + "-" + r[0][3:5]
                t = st.setdefault(mk, {"cols": audit_err.COLS, "rows": []})
                keys = {tuple(x[:7]) for x in t["rows"]}
                if tuple(r[:7]) not in keys:
                    t["rows"].append(r + [day])
                    added += 1
            META_D["docerr"] = dict(info, day=day, open_now=len(rows), added=added)
        except Exception as e:
            META_D["errors"].append("docerr: %s" % str(e)[:160])
    # meta: structure only
    for kind, st in data["kinds"].items():
        mk = META_D.setdefault("kinds", {}).setdefault(kind, {})
        for key, bs in st.items():
            cols = []
            for k in sorted(bs):
                for c in bs[k].get("cols", []):
                    if c not in cols:
                        cols.append(c)
            vals = {}
            for col in {"pay": ["type", "refunded"], "exp": ["type", "refunded"], "apt": ["status"], "ops": ["status", "branch.name"],
                        "xp": ["type", "refunded", "salaryAdjustment"]}.get(kind, []):
                vs = set()
                for x in bs.values():
                    if col in x.get("cols", []):
                        i = x["cols"].index(col)
                        vs.update(str(r[i]) for r in x["rows"] if i < len(r))
                vals[col] = sorted(vs)[:20]
            mk[key] = {"values": vals, "months": len(bs), "first": min(bs) if bs else "", "last": max(bs) if bs else "",
                       "rows": sum(len(x.get("rows", [])) for x in bs.values()), "cols": cols,
                       "missing": [k for k in ALL if k not in bs]}
    # nutrition sanity check for the page's rules — service NAMES and COUNTS only (no amounts, no patients)
    try:
        cats = [("inj", r"مونجار|ويجوفي|ريتا|تيرز|mounjaro|wegovy"), ("mezo", r"ميزو"), ("exam", r"^كشف (ال)?تغذيه"),
                ("fu", r"^م تغذيه|^م ت \d|^متابعه (ال)?تغذيه|^متابعه ت|تغذيه اون ?لاين"),
                ("dev", r"راديوفريكونسي|كر ?ايو|كافيتي?ت?شن|اكسيليس|excilis|بشره|اسكن|\bdo\b|كومبريشن|cryo|cavitation|\brf\b"), ("inbody", r"انبدي|inbody")]
        unc, cnt = {}, {}
        for mk, t in (data["kinds"].get("ops", {}).get("all", {}) or {}).items():
            cols = t.get("cols", [])
            if "name" not in cols:
                continue
            ni, bi, ei = cols.index("name"), cols.index("branch.name") if "branch.name" in cols else -1, cols.index("end") if "end" in cols else -1
            for r in t["rows"]:
                if bi >= 0 and "FIXZONE" in str(r[bi] or "").upper().replace(" ", ""):
                    continue
                n = _norm_ar(r[ni])
                c = "physio" if re.search(r"ع ط|علاج طبيعي|ريكفري|حجام", n) else next((k for k, rx in cats if re.search(rx, n)), None)
                if c is None and re.search(r"شريط|علبه|امبول|كبسول|slim|lipotrix|fatzorb|diet|metabolites", n):
                    c = "prod"
                em = str(r[ei] or "")[:7] if ei >= 0 else ""
                if c is None:
                    unc[str(r[ni])] = unc.get(str(r[ni]), 0) + 1
                elif em in ALL[-3:]:
                    cnt.setdefault(em, {}).setdefault(c, 0)
                    cnt[em][c] += 1
        META_D["nut_check"] = {"unclassified": sorted(unc.items(), key=lambda x: -x[1])[:40], "counts": cnt}
    except Exception as e:
        META_D["errors"].append("nut_check: %s" % str(e)[:120])
    META_D["stripped"] = STRIPPED
    data["at"] = C.NOW
    os.makedirs("data", exist_ok=True)
    cur = set(ALL[-2:])
    cur_ops = set(ALL[-4:])
    old_h = json.load(open(META)).get("hash", {}) if os.path.exists(META) else {}
    META_D["hash"] = {}
    for fn, keep in ((ENC, lambda k, kd: k not in (cur_ops if kd in ("ops", "pr_ops") else cur)), (ENC_C, lambda k, kd: k in (cur_ops if kd in ("ops", "pr_ops") else cur))):
        part = {"v": 1, "start": START, "branches": data["branches"], "at": data["at"], "types": data.get("types", {}), "exp_types": data.get("exp_types", {}), "xpv": data.get("xpv", 0), "aptv": data.get("aptv", 0), "opsv": data.get("opsv", 0), "invv": data.get("invv", 0), "att_op": data.get("att_op", ""),
                "kinds": {kd: {b: {k: v for k, v in ms.items() if keep(k, kd)} for b, ms in bs.items()} for kd, bs in data["kinds"].items()}}
        body = dict(part, at="")
        for bs in body["kinds"].values():
            for ms in bs.values():
                for v in ms.values():
                    v.pop("at", None) if isinstance(v, dict) else None
        import hashlib
        h = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
        META_D["hash"][fn] = h
        if h != old_h.get(fn) or not os.path.exists(fn):
            with open(fn, "w") as f:
                f.write(encrypt(part))
            META_D.setdefault("written", []).append(fn)
    META_D["secs"] = int(time.time() - t0)


if __name__ == "__main__":
    try:
        main()
    except BaseException as e:
        import traceback
        META_D["errors"].append("fatal: " + traceback.format_exc()[-800:])
        print(traceback.format_exc())
    finally:
        os.makedirs("data", exist_ok=True)
        with open(META, "w", encoding="utf-8") as f:
            json.dump(META_D, f, ensure_ascii=False, indent=1)
        # 📌 ملف صغير بـ«بصمة» كل ملف مشفّر (الـ iv بيتغير مع كل كتابة) — صفحة الحسابات بتقارنه بالنسخة اللي على الموبايل وما تنزّلش الملف الكبير غير لو اتغير
        try:
            ver = {}
            for fn in (ENC, ENC_C):
                if os.path.exists(fn):
                    ver[os.path.basename(fn)] = json.load(open(fn)).get("iv", "")
            with open("data/fin_ver.json", "w") as f:
                json.dump(ver, f)
        except Exception as e:
            print("fin_ver:", e)
        print(json.dumps({k: v for k, v in META_D.items() if k != "kinds"}, ensure_ascii=False)[:3000])
