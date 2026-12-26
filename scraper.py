import os
import json
import re
import asyncio
import time
import collections
from datetime import datetime, timezone, timedelta
from collections import defaultdict

os.environ["PLAYWRIGHT_BROWSERS_PATH"] = os.environ.get(
    "PLAYWRIGHT_BROWSERS_PATH", "/home/runner/.cache/ms-playwright"
)

from playwright.async_api import async_playwright

SITE_URL = os.environ.get("MEDICOLIZE_URL",  "https://my.medicolize.com")
USERNAME = os.environ.get("MEDICOLIZE_USER", "")
PASSWORD = os.environ.get("MEDICOLIZE_PASS", "")
SESSION_FILE = ".session/state.json"   # الجلسة المحفوظة بين الـ runs (cache في GitHub Actions)
LAST_LOGIN_REUSED = False
GMAIL_USER = os.environ.get("GMAIL_USER", "").strip()
GMAIL_PASS = os.environ.get("GMAIL_APP_PASS", "").replace(" ", "").strip()
API_URL  = "https://api.medicolize.com/"
HEADLESS = True
TIMEOUT  = 45000

# أسامي أنواع المواعيد — الحقيقية من إعدادات Medicolize (بتتحدث لوحدها أول كل سحب من load_type_names)
# الجدول ده احتياطي بس لو القراءة فشلت — اتنقل من إعدادات Medicolize يوم 9 نوفمبر 2026
APPOINTMENT_TYPES = {
    "Enum1": "كشف علاج طبيعي", "Enum40": "تقييم الجلسه الأخيره", "Enum12": "اعادة تقييم",
    "Enum5": "جلسة علاج طبيعي", "Enum11": "ج ريكفري", "Enum14": "ج حجامه", "Enum2": "كشف تغذيه",
    "Enum3": "متابعة تغذيه", "Enum4": "متابعة تغذيه اونلاين", "Enum6": "جلسة تغذيه", "Enum7": "حقن ميزوثيرابي",
    "Enum8": "شوك ويف منطقه واحده", "Enum15": "شوك ويف علي منطقتين", "Enum29": "شد فقرات", "Enum10": "ماجنتك",
    "Enum13": "جلسة علاج طبيعي علي منطقتين", "Enum17": "جلسه منزليه", "Enum18": "موعد محجوز",
    "Enum19": "العنايه بالبشره", "Enum20": "أجهزه", "Enum21": "استرداد", "Enum22": "تقرير بالحاله",
    "Enum24": "Feedback", "Enum25": "الغاء مفاجئ", "Enum26": "Cavitation", "Enum28": "RF", "Enum16": "Cryo",
    "Enum27": "Cryo-blade", "Enum9": "Cryo-Air", "Enum30": "Excilis", "Enum32": "علاج طبيعي اونلاين",
    "Enum31": "حقن مونجارو", "Enum33": "متابعه", "Enum23": "متابعه انقطاع", "Enum34": "منقطع نهائي",
    "Enum35": "شكوي", "Enum36": "تصوير", "Enum37": "مساج فقرات", "Enum38": "تيكار", "Enum39": "gym",
    "Enum41": "ليزر", "Enum42": "جلسه تصريف ليمفاوي",
}

STATUS_NAMES = {
    "OPEN":        "Open",
    "CONFIRMED":   "Confirmed",
    "WAITING":     "Waiting List",
    "COMPLETED":   "Completed",
    "CANCELLED":   "Canceled",
    "CHECKED":     "Checked In",
    "IN_PROGRESS": "In Progress",
    "CHECKEDIN":   "Checked In",
    "INPROGRESS":  "In Progress",
    "CANCELED":    "Canceled",
    "NOSHOW":      "No Show",
    "DELAYED":     "Delayed",
    "NOTE":        "Note",
}

GQL_QUERY = "query CREATED_APPOINTMENTS($orderBy:String!,$skip:Int!,$take:Int!,$searchTerm:String,$rangeDate:[DateTime!]!,$filters:Filter){createdAppointments(orderBy:$orderBy skip:$skip take:$take searchTerm:$searchTerm rangeDate:$rangeDate filters:$filters){id start end status type other doctor{id name color __typename}branch{id name __typename}patient{id firstName lastName phoneNumber phoneNumber2 birthDate __typename}createdAt __typename}}"

NOTE_FIELD = None   # اسم خانة ملحوظة الميعاد في Medicolize — بنكتشفه أول السحب
NOTE_CANDIDATES = ["note", "notes", "description", "comment", "comments", "details", "remarks", "remark",
                   "patientNote", "appointmentNote", "memo", "info"]
NOTE_PROBE = {}
ROOM_FIELD = None   # أوضة / بارتشن الموعد (P1…P11 · G1-3 · F1-4) → توزيع الحجز على عيادة 1 / عيادة 2
ROOM_CANDIDATES = ["room{name}", "room{id name}", "room", "roomName", "partition{id name}", "partition", "resource{id name}", "place{id name}", "clinic{id name}", "chair{id name}", "bed{id name}"]
ROOM_PROBE = {}
PAT_FIELDS = []     # خانات تفاصيل المريض (ملحوظة / تاجز) اللي اشتغلت
PAT_CANDIDATES = ["notes", "note", "details", "description", "comment", "comments", "remarks", "info", "medicalNotes",
                  "tags{name}", "tags{id name}", "status", "patientStatus", "type", "category"]
PAT_PROBE = {}
PAT_UPD_FIELD = None  # آخر تعديل على المريض نفسه — عشان «منقطع» القديمة ما تخبيش مريض رجع
PAT_UPD_CANDIDATES = ["updatedAt", "modifiedAt", "lastModified", "lastUpdate"]
CANCEL_FIELD = None  # وقت الإلغاء (عشان نعرف اعتذر قبل ميعاده بكام ساعة)
REASON_FIELD = None  # سبب الإلغاء / الاعتذار (لو Medicolize بيسجّله في خانة لوحدها)
REASON_CANDIDATES = ["cancelReason", "cancellationReason", "cancelationReason", "canceledReason", "cancelledReason",
                     "reason", "cancelNote", "cancellationNote", "statusReason", "rejectReason"]
UB_FIELD = None      # مين آخر حد عدّل الميعاد (updatedBy{name}) + updatedAt — عشان نعرف مين أكّد/غيّر الحالة
BY_FIELD = None      # مين عمل الميعاد على Medicolize (createdBy{name}) — عشان نعرف مين رجّع المريض من المتابعة
CANCEL_CANDIDATES = ["canceledAt", "cancelledAt", "cancelDate", "cancellationDate", "statusUpdatedAt", "statusChangedAt", "updatedAt"]
CANCEL_PROBE = {}
NOTE_PAST_DAYS = 7    # ملحوظات المواعيد اللي بتظهر في الداشبورد: من أسبوع فات
NOTE_NEXT_DAYS = 14   # ... لحد أسبوعين جايين


def gql_query_with_note():
    q = GQL_QUERY
    if NOTE_FIELD:
        q = q.replace("type other ", "type other " + NOTE_FIELD + " ", 1)
    if CANCEL_FIELD and CANCEL_FIELD != NOTE_FIELD:
        q = q.replace("type other ", "type other " + CANCEL_FIELD + " ", 1)
    if PAT_FIELDS or PAT_UPD_FIELD:
        extra = " ".join(PAT_FIELDS + ([PAT_UPD_FIELD] if PAT_UPD_FIELD and PAT_UPD_FIELD not in PAT_FIELDS else []))
        q = q.replace("phoneNumber2 birthDate __typename}", "phoneNumber2 birthDate " + extra + " __typename}", 1)
    if BY_FIELD:
        q = q.replace("type other ", "type other " + BY_FIELD + " ", 1)
    if UB_FIELD:
        q = q.replace("type other ", "type other updatedAt " + UB_FIELD + " ", 1)
    if REASON_FIELD and REASON_FIELD not in (NOTE_FIELD, CANCEL_FIELD):
        q = q.replace("type other ", "type other " + REASON_FIELD + " ", 1)
    if ROOM_FIELD:
        q = q.replace("type other ", "type other " + ROOM_FIELD + " ", 1)
    return q


def _flat_text(flat, v, depth=0):
    """يحوّل أي قيمة (كلام / ليستة تاجز / object) لنص — بيفك المراجع بتاعة الرد المضغوط."""
    if depth > 4:
        return ""
    v = resolve_val(flat, v) if isinstance(v, int) else v
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, list):
        return " · ".join(t for t in (_flat_text(flat, x, depth + 1) for x in v) if t)
    if isinstance(v, dict):
        for k in ("name", "title", "label", "text", "value"):
            if k in v:
                return _flat_text(flat, v[k], depth + 1)
    return ""


def build_date_range():
    now   = datetime.now(timezone.utc)
    start = (now - timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    end   = (now + timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%S.999Z")
    return [start, end]

def resolve_val(flat, val):
    if isinstance(val, int) and 0 <= val < len(flat):
        return flat[val]
    return val

def resolve_obj(flat, ref):
    obj = resolve_val(flat, ref)
    if isinstance(obj, dict):
        return {k: resolve_val(flat, v) for k, v in obj.items() if k != '__typename'}
    return {}

def parse_flat_array(flat):
    appointments = []
    root_idx = None
    for item in reversed(flat):
        if isinstance(item, dict) and "createdAppointments" in item:
            root_idx = item["createdAppointments"]
            break
    if root_idx is None:
        return []
    appt_indices = resolve_val(flat, root_idx)
    if not isinstance(appt_indices, list):
        return []
    for idx in appt_indices:
        appt_obj = resolve_val(flat, idx)
        if not isinstance(appt_obj, dict):
            continue
        try:
            appt_id  = resolve_val(flat, appt_obj.get('id'))
            start    = resolve_val(flat, appt_obj.get('start'))
            end      = resolve_val(flat, appt_obj.get('end'))
            status   = resolve_val(flat, appt_obj.get('status'))
            type_raw = resolve_val(flat, appt_obj.get('type'))
            other    = resolve_val(flat, appt_obj.get('other'))
            note_v   = resolve_val(flat, appt_obj.get(NOTE_FIELD)) if NOTE_FIELD else None
            cancel_v = resolve_val(flat, appt_obj.get(CANCEL_FIELD)) if CANCEL_FIELD else None
            created  = resolve_val(flat, appt_obj.get('createdAt'))
            reason_v = resolve_val(flat, appt_obj.get(REASON_FIELD)) if REASON_FIELD else None
            room_v   = _flat_text(flat, appt_obj.get(ROOM_FIELD.split("{")[0])) if ROOM_FIELD else ""
            by_obj   = resolve_obj(flat, appt_obj.get(BY_FIELD.split("{")[0])) if BY_FIELD else None
            by_name  = (by_obj or {}).get("name") if isinstance(by_obj, dict) else None
            ub_obj   = resolve_obj(flat, appt_obj.get(UB_FIELD.split("{")[0])) if UB_FIELD else None
            ub_name  = (ub_obj or {}).get("name") if isinstance(ub_obj, dict) else None
            upd_at   = resolve_val(flat, appt_obj.get('updatedAt')) if UB_FIELD else None
            doctor_obj  = resolve_obj(flat, appt_obj.get('doctor'))
            branch_obj  = resolve_obj(flat, appt_obj.get('branch'))
            patient_obj = resolve_obj(flat, appt_obj.get('patient'))
            pat_raw = resolve_val(flat, appt_obj.get('patient'))
            pnote = " · ".join(t for t in (_flat_text(flat, pat_raw.get(f.split("{")[0])) for f in PAT_FIELDS)
                               if t) if isinstance(pat_raw, dict) else ""
            if other and isinstance(other, str) and not other.startswith("Enum"):
                appt_type = other
            elif type_raw and isinstance(type_raw, str) and not type_raw.startswith("Enum"):
                appt_type = type_raw
            else:
                enum_key = other if isinstance(other, str) and other.startswith("Enum") else \
                           type_raw if isinstance(type_raw, str) and type_raw.startswith("Enum") else None
                appt_type = APPOINTMENT_TYPES.get(enum_key, enum_key or "غير محدد")
            status_mapped = STATUS_NAMES.get(status, status) if isinstance(status, str) else str(status)
            appointments.append({
                "id":        appt_id,
                "start":     start,
                "end":       end,
                "status":    status_mapped,
                "status_en": status,
                "type":      appt_type,
                "createdAt": created,
                "note":      (note_v.strip()[:300] if isinstance(note_v, str) and note_v.strip() else None),
                "cancel_at": cancel_v if isinstance(cancel_v, str) else None,
                "by":        by_name if isinstance(by_name, str) else None,
                "ub":        ub_name if isinstance(ub_name, str) else None,
                "upd":       upd_at if isinstance(upd_at, str) else None,
                "reason":    (reason_v.strip()[:300] if isinstance(reason_v, str) and reason_v.strip() else None),
                "room":      (room_v[:40] or None),
                "doctor":  {"name": doctor_obj.get('name'), "color": doctor_obj.get('color')},
                "branch":  {"name": branch_obj.get('name')},
                "patient": {
                    "id":          patient_obj.get('id'),
                    "firstName":   patient_obj.get('firstName'),
                    "lastName":    patient_obj.get('lastName'),
                    "phoneNumber": patient_obj.get('phoneNumber'),
                    "phoneNumber2": patient_obj.get('phoneNumber2'),   # 📞 رقم تاني (مش الأساسي) — المكالمة الفايتة منه تتعرف على المريض
                    "birthDate":   patient_obj.get('birthDate'),
                    "pnote":       pnote[:300] or None,
                    "pupd":        (resolve_val(flat, pat_raw.get(PAT_UPD_FIELD)) if PAT_UPD_FIELD and isinstance(pat_raw, dict) else None),
                },
            })
        except Exception:
            continue
    return appointments

# ── DOC MAP: ربط أسماء Medicolize بأسماء الشيت ──────────────────
def load_doc_map():
    """يقرأ doc_map.json لو موجود"""
    if os.path.exists("doc_map.json"):
        try:
            with open("doc_map.json", "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            pass
    return {}

def save_doc_map(doc_map):
    """يحفظ doc_map.json"""
    with open("doc_map.json", "w", encoding="utf-8") as f:
        json.dump(doc_map, f, ensure_ascii=False, indent=2)
    import shutil
    if os.path.exists("doc_map.json"):
        shutil.copy("doc_map.json", "data/doc_map.json")

def update_doc_map(med_doctors, existing_map):
    """
    يضيف أي دكتور جديد من Medicolize للـ map لو مش موجود
    بيحفظ الأسماء الجديدة بـ null عشان الداشبورد يعرف يعرضها للربط اليدوي
    """
    updated = False
    for doc in med_doctors:
        if doc and doc not in existing_map:
            existing_map[doc] = None  # null = مش مربوط لسه
            updated = True
            print(f"   📋 دكتور جديد في الـ map: {doc}")
    return updated

def _fetch_code_from_gmail(since_utc, timeout_s=180):
    """يقرا كود التحقق من أحدث إيميل وصل بعد since_utc (IMAP — قراءة بس)."""
    import imaplib, email, re, time
    from email.utils import parsedate_to_datetime
    from email.header import decode_header, make_header
    if not GMAIL_USER or not GMAIL_PASS:
        raise RuntimeError("Medicolize طالبة كود تحقق — ضيف GMAIL_USER و GMAIL_APP_PASS في Secrets")

    def _hdr(v):
        try: return str(make_header(decode_header(v or "")))
        except Exception: return str(v or "")

    def _all_mail(M):
        # اسم فولدر "كل البريد" بيختلف حسب لغة الـ Gmail — نجيبه بعلامة \All
        try:
            _, boxes = M.list()
            for b in boxes or []:
                line = b.decode(errors="ignore")
                if "\\All" in line:
                    return line.split(' "/" ')[-1].strip()
        except Exception:
            pass
        return "INBOX"

    seen = set()
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            M = imaplib.IMAP4_SSL("imap.gmail.com")
            M.login(GMAIL_USER, GMAIL_PASS)
            box = _all_mail(M)
            M.select(box, readonly=True)
            day = (since_utc - timedelta(days=1)).strftime("%d-%b-%Y")
            _, ids = M.search(None, f"(SINCE {day})")
            for mid in reversed(ids[0].split()[-25:]):
                _, data = M.fetch(mid, "(RFC822)")
                msg = email.message_from_bytes(data[0][1])
                try:
                    sent = parsedate_to_datetime(msg["Date"]).astimezone(timezone.utc)
                except Exception:
                    continue
                if sent < since_utc - timedelta(seconds=90):
                    continue
                frm, subj = _hdr(msg.get("From")), _hdr(msg.get("Subject"))
                if mid not in seen:
                    seen.add(mid)
                    print(f"   📧 [{box}] {sent:%H:%M:%S} from={frm[:60]} | subject={subj[:60]}")
                text = ""
                for part in msg.walk():
                    if part.get_content_type() in ("text/plain", "text/html"):
                        try:
                            text += part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "ignore") + " "
                        except Exception:
                            pass
                text = re.sub(r"<[^>]+>", " ", text)
                text = re.sub(r"&nbsp;|\s+", " ", text)
                blob = (frm + " " + subj + " " + text).lower()
                if not any(w in blob for w in ("medicolize", "verification", "verify", "code", "كود", "رمز", "تحقق")):
                    continue
                m = re.search(r"(?:code|كود|رمز)[^0-9]{0,80}(\d{4,8})\b", subj + " " + text, re.I) \
                    or re.search(r"(?<![\d#])(\d{6})(?!\d)", text) \
                    or re.search(r"(?<![\d#])(\d{4,8})(?!\d)", subj)
                if m:
                    print(f"   ✅ code found in email from {frm[:40]}")
                    M.logout()
                    return m.group(1)
            M.logout()
        except imaplib.IMAP4.error as e:
            raise RuntimeError(f"دخول Gmail فشل — راجع GMAIL_USER و GMAIL_APP_PASS ({e})")
        except Exception as e:
            print(f"   ⚠️ Gmail: {e}")
        time.sleep(6)
    raise RuntimeError("ما وصلش إيميل فيه كود خلال 3 دقايق — شوف أسماء الإيميلات اللي فوق في اللوج")

async def _goto_settle(page, url):
    """فتح صفحة من غير ما نستنى «networkidle» للآخر: صفحة الدخول بقت ما بتهداش (طلبات شغالة على طول)
    فكانت بتعمل Timeout. بنفتح لحد ما الصفحة تتحمّل وبعدين نستنى الهدوء 15 ثانية بالكتير."""
    await page.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT)
    try: await page.wait_for_load_state("networkidle", timeout=15000)
    except Exception: pass


async def do_login(context, page):
    ts = lambda: datetime.now().strftime("%H:%M:%S")
    print(f"[{ts()}] Opening login page...")
    captured = {}
    def _on_req(req):
        try:
            if "api.medicolize.com" in req.url:
                for k, v in req.headers.items():
                    kl = k.lower()
                    if kl == "authorization" or kl.startswith("x-") or "token" in kl:
                        captured[k] = v
        except Exception:
            pass
    page.on("request", _on_req)
    global LAST_LOGIN_REUSED
    LAST_LOGIN_REUSED = False
    if os.path.exists(SESSION_FILE):
        await _goto_settle(page, SITE_URL)
        await page.wait_for_timeout(4000)
        if "/auth" not in page.url:
            LAST_LOGIN_REUSED = True
            print(f"[{ts()}] ♻️ Saved session reused — no login / no code email")
    if not LAST_LOGIN_REUSED:
        await _goto_settle(page, f"{SITE_URL}/auth/login")
        try: await page.locator('input').first.wait_for(state="visible", timeout=30000)
        except Exception: print(f"[{ts()}] login inputs not visible after 30s")
        await page.wait_for_timeout(1500)
        for sel in ['input[type="email"]', 'input[name="email"]', 'input']:
            try:
                loc = page.locator(sel).first
                if await loc.is_visible(timeout=2000):
                    await loc.click(); await loc.fill(""); await loc.type(USERNAME, delay=50)
                    print(f"[{ts()}] Email entered"); break
            except: continue
        for sel in ['input[type="password"]', 'input[name="password"]']:
            try:
                loc = page.locator(sel).first
                if await loc.is_visible(timeout=2000):
                    await loc.click(); await loc.fill(""); await loc.type(PASSWORD, delay=50)
                    print(f"[{ts()}] Password entered"); break
            except: continue
        try:
            rm = page.get_by_text("Remember me", exact=False).first
            if await rm.is_visible(timeout=1500):
                await rm.click(); print(f"[{ts()}] Remember me checked")
        except Exception:
            pass
        login_clicked_at = datetime.now(timezone.utc)
        for sel in ['button[type="submit"]', 'button:has-text("Login")', 'button']:
            try:
                loc = page.locator(sel).first
                if await loc.is_visible(timeout=2000):
                    await loc.click(); print(f"[{ts()}] Login clicked"); break
            except: continue
        await page.wait_for_timeout(6000)
        # Medicolize ساعات بطيء جداً: نستنى لحد ما يسيب صفحة الدخول أو يطلب كود (لحد 45 ثانية)
        for _ in range(13):
            if "/auth/login" not in page.url: break
            try:
                if "verification" in (await page.inner_text("body")).lower(): break
            except Exception: pass
            await page.wait_for_timeout(3000)

        # ── كود التحقق (Medicolize بتبعته على الإيميل) ──
        if "/auth/login" in page.url:
            code_inputs = page.locator('input:visible:not([type="email"]):not([type="password"]):not([type="checkbox"]):not([type="hidden"])')
            n = await code_inputs.count()
            names = []
            for i in range(min(n, 8)):
                try:
                    el = code_inputs.nth(i)
                    names.append(f"{await el.get_attribute('type')}/{await el.get_attribute('name')}/{await el.get_attribute('maxlength')}")
                except Exception:
                    pass
            print(f"[{ts()}] Still on login page — candidate code inputs: {names}")
            body_txt = ""
            try: body_txt = await page.inner_text("body")
            except Exception: pass
            if "verification" in body_txt.lower() and n:
                print(f"[{ts()}] Verification code requested — reading Gmail...")
                code = await asyncio.to_thread(_fetch_code_from_gmail, login_clicked_at)
                print(f"[{ts()}] Code received ({len(code)} digits)")
                # نختار خانة الكود: آخر خانات مش الإيميل — تشتغل مع خانة واحدة أو خانة لكل رقم
                singles = []
                for i in range(n):
                    el = code_inputs.nth(i)
                    if (await el.get_attribute("maxlength")) == "1":
                        singles.append(el)
                if len(singles) >= len(code):
                    for el, ch in zip(singles, code):
                        await el.fill(ch)
                else:
                    target = code_inputs.nth(n - 1)
                    await target.click(); await target.fill(""); await target.type(code, delay=60)
                for sel in ['button:has-text("Verify")', 'button:has-text("Continue")', 'button[type="submit"]', 'button:has-text("Login")']:
                    try:
                        loc = page.locator(sel).first
                        if await loc.is_visible(timeout=1500):
                            await loc.click(); print(f"[{ts()}] Code submitted"); break
                    except: continue
                await page.wait_for_timeout(8000)
    print(f"[{ts()}] After login URL: {page.url}")
    if "/auth/login" in page.url:
        try:
            body = (await page.inner_text("body"))[:300].replace("\n", " | ")
        except Exception:
            body = ""
        raise RuntimeError(f"اللوجين فشل — لسه على صفحة الدخول. نص الصفحة: {body}")
    cookies = await context.cookies()
    print(f"[{ts()}] Cookies: {len(cookies)} ({', '.join(c['name'] for c in cookies)[:200]})")
    # لو الموقع ما بعتش طلب للـ API لوحده، ندور على توكن في الـ storage
    if not any(k.lower() == "authorization" for k in captured):
        try:
            store = await page.evaluate("""() => { const o = {};
                for (const s of [localStorage, sessionStorage])
                    for (let i = 0; i < s.length; i++) { const k = s.key(i); o[k] = s.getItem(k); }
                return o; }""")
        except Exception:
            store = {}
        print(f"[{ts()}] Storage keys: {list(store.keys())[:15]}")
        import re as _re
        for k, v in (store or {}).items():
            m = _re.search(r"eyJ[\w-]+\.[\w-]+\.[\w-]+", str(v or ""))
            if m:
                captured["Authorization"] = "Bearer " + m.group(0)
                print(f"[{ts()}] Token found in storage key: {k}")
                break
    print(f"[{ts()}] Auth headers captured: {list(captured.keys())}")
    cookie_str = "; ".join([f"{c['name']}={c['value']}" for c in cookies])
    return cookie_str, captured

# ══ استدعاء GraphQL عام (نفس طريقة سحب المواعيد) + فك الرد المضغوط ══
async def gql_call(page, cookie_str, extra_headers, query, variables):
    headers = {"Content-Type": "application/json", "Origin": "https://my.medicolize.com",
               "Referer": "https://my.medicolize.com/", "Cookie": cookie_str}
    headers.update(extra_headers or {})
    res = await page.evaluate("""
        async (args) => {
            try {
                const r = await fetch(args.url, {method:'POST', credentials:'include', headers: args.headers, body: JSON.stringify(args.payload)});
                return { ok: true, text: await r.text() };
            } catch(e) { return { ok: false, error: e.message }; }
        }
    """, {"url": API_URL, "payload": {"query": query, "variables": variables}, "headers": headers})
    if not res.get("ok"):
        raise RuntimeError(res.get("error"))
    j = json.loads(res["text"])
    if isinstance(j, dict) and j.get("errors"):
        raise RuntimeError(str(j["errors"])[:200])
    return j.get("data") if isinstance(j, dict) else j


def gql_dec(a, key):
    """يفك رد Medicolize المضغوط (list فيها مراجع بالأرقام) ويرجع قيمة key."""
    if isinstance(a, dict):
        return a.get(key)
    if not isinstance(a, list):
        return None
    def r(i):
        v = a[i]
        if isinstance(v, dict):
            return {k: r(x) for k, x in v.items()}
        return [r(x) for x in v] if isinstance(v, list) else v
    for i, v in enumerate(a):
        if isinstance(v, dict) and key in v:
            return r(i)[key]
    return None


async def detect_note_field(page, cookie_str, extra_headers):
    """يجرب أسامي خانة الملحوظة على 5 مواعيد، ويستخدم أول اسم بيرجع كلام."""
    global NOTE_FIELD
    now = datetime.now(timezone.utc)
    rng = [(now - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S.000Z"), now.strftime("%Y-%m-%dT%H:%M:%S.999Z")]
    first_ok = None
    for f in NOTE_CANDIDATES:
        q = ("query Q($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
             "{createdAppointments(orderBy:$orderBy skip:$skip take:$take rangeDate:$rangeDate){id " + f + "}}")
        try:
            d = await gql_call(page, cookie_str, extra_headers, q, {"orderBy": "createdAt", "skip": 0, "take": 30, "rangeDate": rng})
            lst = gql_dec(d, "createdAppointments") or []
            vals = [x.get(f) for x in lst if isinstance(x, dict)]
            has_text = any(isinstance(v, str) and v.strip() for v in vals)
            NOTE_PROBE[f] = "OK text" if has_text else "OK " + ("empty" if not any(vals) else type(next(v for v in vals if v)).__name__)
            if has_text and not NOTE_FIELD:
                NOTE_FIELD = f
            if first_ok is None:
                first_ok = f
        except Exception as e:
            NOTE_PROBE[f] = "ERR " + str(e)[:80]
    if not NOTE_FIELD and first_ok:
        NOTE_FIELD = first_ok
    # وقت الإلغاء: أول خانة شغالة ليها قيمة على المواعيد الملغية
    global CANCEL_FIELD
    for f in CANCEL_CANDIDATES:
        q = ("query Q($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
             "{createdAppointments(orderBy:$orderBy skip:$skip take:$take rangeDate:$rangeDate){id status " + f + "}}")
        try:
            d = await gql_call(page, cookie_str, extra_headers, q, {"orderBy": "createdAt", "skip": 0, "take": 80, "rangeDate": rng})
            lst = [x for x in (gql_dec(d, "createdAppointments") or []) if isinstance(x, dict)]
            canc = [x.get(f) for x in lst if "CANCEL" in str(x.get("status") or "").upper()]
            CANCEL_PROBE[f] = f"OK {sum(1 for v in canc if v)}/{len(canc)} ملغي"
            if not CANCEL_FIELD and any(canc):
                CANCEL_FIELD = f
        except Exception as e:
            CANCEL_PROBE[f] = "ERR " + str(e)[:60]
    print(f"   ⏱ خانة وقت الإلغاء: {CANCEL_FIELD or 'مش موجودة'} · {CANCEL_PROBE}")
    global REASON_FIELD
    rprobe = {}
    for f in REASON_CANDIDATES:
        q = ("query Q($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
             "{createdAppointments(orderBy:$orderBy skip:$skip take:$take rangeDate:$rangeDate){id status " + f + "}}")
        try:
            d = await gql_call(page, cookie_str, extra_headers, q, {"orderBy": "createdAt", "skip": 0, "take": 100, "rangeDate": rng})
            lst = [x for x in (gql_dec(d, "createdAppointments") or []) if isinstance(x, dict)]
            vals = [x.get(f) for x in lst if "CANCEL" in str(x.get("status") or "").upper()]
            n = sum(1 for v in vals if isinstance(v, str) and v.strip())
            rprobe[f] = f"OK {n}/{len(vals)}"
            if n and not REASON_FIELD:
                REASON_FIELD = f
        except Exception as e:
            rprobe[f] = "ERR " + str(e)[:50]
    print(f"   ❌ خانة سبب الإلغاء: {REASON_FIELD or 'مش موجودة'} · {rprobe}")
    global BY_FIELD
    for f in ("createdBy{name}", "user{name}", "creator{name}"):
        q = ("query Q($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
             "{createdAppointments(orderBy:$orderBy skip:$skip take:$take rangeDate:$rangeDate){id " + f + "}}")
        try:
            d = await gql_call(page, cookie_str, extra_headers, q, {"orderBy": "createdAt", "skip": 0, "take": 10, "rangeDate": rng})
            gql_dec(d, "createdAppointments")
            BY_FIELD = f; break
        except Exception as e:
            print(f"   ℹ️ {f}: {str(e)[:80]}")
    print(f"   👤 خانة مين عمل الميعاد: {BY_FIELD or 'مش موجودة'}")
    global UB_FIELD
    for f in ("updatedBy{name}", "lastUpdatedBy{name}", "modifiedBy{name}"):
        q = ("query Q($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
             "{createdAppointments(orderBy:$orderBy skip:$skip take:$take rangeDate:$rangeDate){id updatedAt " + f + "}}")
        try:
            d = await gql_call(page, cookie_str, extra_headers, q, {"orderBy": "createdAt", "skip": 0, "take": 10, "rangeDate": rng})
            gql_dec(d, "createdAppointments")
            UB_FIELD = f; break
        except Exception as e:
            print(f"   ℹ️ {f}: {str(e)[:80]}")
    print(f"   ✏️ خانة آخر حد عدّل الميعاد: {UB_FIELD or 'مش موجودة'}")
    global ROOM_FIELD
    for f in ROOM_CANDIDATES:
        q = ("query Q($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
             "{createdAppointments(orderBy:$orderBy skip:$skip take:$take rangeDate:$rangeDate){id " + f + "}}")
        try:
            d = await gql_call(page, cookie_str, extra_headers, q, {"orderBy": "createdAt", "skip": 0, "take": 40, "rangeDate": rng})
            lst = [x for x in (gql_dec(d, "createdAppointments") or []) if isinstance(x, dict)]
            k_ = f.split("{")[0]
            vals = [x.get(k_) for x in lst]
            txt = [v for v in vals if v]
            ex = next((v.get("name") if isinstance(v, dict) else v for v in txt), "")
            ROOM_PROBE[f] = f"OK {len(txt)}/{len(vals)} e.g. {str(ex)[:20]}"
            if txt and not ROOM_FIELD:
                ROOM_FIELD = f
        except Exception as e:
            m = str(e); sug = re.findall(r"[Dd]id you mean ([^?\]]+)", m)
            ROOM_PROBE[f] = ("did you mean " + sug[0][:120]) if sug else ("ERR " + m[:60])
    print(f"   🚪 خانة الأوضة/البارتشن: {ROOM_FIELD or 'مش موجودة'} · {ROOM_PROBE}")
    # تفاصيل المريض نفسه (مش الميعاد)
    seen_keys = set()
    for f in PAT_CANDIDATES:
        key = f.split("{")[0]
        if key in seen_keys:
            continue
        q = ("query Q($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
             "{createdAppointments(orderBy:$orderBy skip:$skip take:$take rangeDate:$rangeDate){id patient{id " + f + "}}}")
        try:
            d = await gql_call(page, cookie_str, extra_headers, q, {"orderBy": "createdAt", "skip": 0, "take": 60, "rangeDate": rng})
            lst = gql_dec(d, "createdAppointments") or []
            vals = [((x.get("patient") or {}) if isinstance(x, dict) else {}).get(key) for x in lst]
            txt = [v for v in vals if (isinstance(v, str) and v.strip()) or (isinstance(v, list) and v)]
            PAT_PROBE[f] = f"OK {len(txt)}/{len(vals)}"
            if txt and key not in ("status", "type", "category", "patientStatus") or (txt and any("منقطع" in str(v) for v in vals)):
                PAT_FIELDS.append(f); seen_keys.add(key)
        except Exception as e:
            PAT_PROBE[f] = "ERR " + str(e)[:60]
    print(f"   👤 خانات تفاصيل المريض: {PAT_FIELDS or 'مفيش'} · {PAT_PROBE}")
    global PAT_UPD_FIELD
    for f in PAT_UPD_CANDIDATES:
        q = ("query Q($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
             "{createdAppointments(orderBy:$orderBy skip:$skip take:$take rangeDate:$rangeDate){id patient{id " + f + "}}}")
        try:
            d = await gql_call(page, cookie_str, extra_headers, q, {"orderBy": "createdAt", "skip": 0, "take": 10, "rangeDate": rng})
            lst = gql_dec(d, "createdAppointments") or []
            if any(isinstance(((x.get("patient") or {}) if isinstance(x, dict) else {}).get(f), str) for x in lst):
                PAT_UPD_FIELD = f; break
        except Exception as e:
            print(f"   ℹ️ patient.{f}: {str(e)[:80]}")
    print(f"   🕓 آخر تعديل على المريض: {PAT_UPD_FIELD or 'مش موجود'}")
    print(f"   📝 خانة الملحوظة: {NOTE_FIELD or 'مش موجودة'} · {NOTE_PROBE}")


async def load_type_names(page, cookie_str, extra_headers):
    """أسامي أنواع المواعيد الحقيقية من إعدادات الشركة في Medicolize (Enum5 = جلسة علاج طبيعي …)."""
    ts = lambda: datetime.now().strftime("%H:%M:%S")
    try:
        data = await gql_call(page, cookie_str, extra_headers, "{me{company{appointmentTypes}}}", {})
        me = gql_dec(data, "me") or {}
        raw = (me.get("company") or {}).get("appointmentTypes")
        lst = json.loads(raw) if isinstance(raw, str) else (raw or [])
        n = 0
        for t in lst:
            if isinstance(t, dict) and t.get("enum") and t.get("name"):
                APPOINTMENT_TYPES[t["enum"]] = str(t["name"]).strip(); n += 1
        print(f"[{ts()}] ✅ أسامي أنواع المواعيد من Medicolize: {n}")
    except Exception as e:
        print(f"[{ts()}] ⚠️ ما قدرتش أقرا أسامي الأنواع — هستخدم الجدول الاحتياطي ({str(e)[:120]})")


# ══ الباقات وجهة التحويل من الفواتير ══
# لستة الفواتير سريعة (فيها جهة التحويل)، بس خدمات الفاتورة (ب 6 / ب 12) بتيجي من تفاصيل كل فاتورة لوحدها،
# فبنفتح تفاصيل الفواتير اللي قيمتها 1000 أو أكتر بس، ونحفظ النتيجة في packages.json عشان ما نكررهاش.
PACKAGES_FILE   = "packages.json"
PKG_MIN_TOTAL   = 1000
PKG_BACKFILL    = 365     # أول مرة: نرجع سنة
PKG_DETAILS_MAX = 4000    # أقصى عدد تفاصيل فواتير في السحب الواحد (الباقي في اللي بعده)
PKG_PARALLEL    = 8       # كام فاتورة نفتحها في نفس الوقت
PKG_TIME_BUDGET = 300     # أقصى 5 دقايق للتفاصيل في السحب الواحد
PKG_RE = __import__("re").compile(r"ب\s*(\d{1,2})(?!\d)")
PKG_RE2 = __import__("re").compile(r"(?:باق[ةه]\s*(\d{1,2})(?!\d))|(?:(?<!\d)(\d{1,2})\s*(?:جلس|ج\b))")
PKG_VER = 2   # لما نغيّر طريقة القراية: الفواتير اللي اتقرت قبل كده من غير باقة بتتقري تاني
_BIDI = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\u061c\u00a0\u0640"), " ")
_ARDIG = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def pkg_size_of(name, price):
    """(حجم الباقة، طريقة) من اسم خدمة الفاتورة. 'ب 12 ع ط 12 جلسه علاج طبيعي' → 12."""
    nm = " ".join(str(name or "").translate(_BIDI).translate(_ARDIG).split())
    m = PKG_RE.search(nm)
    if m and int(m.group(1)) in (3, 4, 5, 6, 8, 10, 12, 15, 18, 20, 24):
        return int(m.group(1)), "name"
    m = PKG_RE2.search(nm)
    if m:
        n = int(m.group(1) or m.group(2))
        if n in (6, 12, 10, 8, 18, 24):
            return n, "name"
    try:
        pr = float(price or 0)
    except Exception:
        pr = 0
    if ("علاج" in nm or "ع ط" in nm) and pr >= 1000:      # من غير رقم: من السعر (6: لحد 2200 — 12: من 2500)
        return (12 if pr >= 2400 else 6), "price"
    return 0, ""
INV_LIST_Q = ("query INV($branchId:ID,$orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
              "{invoices(branchId:$branchId,orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate)"
              "{id createdAt total paid discount patient{id} referralSource{name} createAppointment{start}}}")
INV_MONEY_Q = ("query INV($branchId:ID,$orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
               "{invoices(branchId:$branchId,orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate){id createdAt total paid discount}}")
INV_STATS = {}   # فلوس النهارده والشهر لكل فرع — للملخص بس (مش بتتحفظ في أي ملف)


def _cairo_day(iso):
    try:
        return (datetime.fromisoformat(str(iso).replace("Z", "+00:00")) + timedelta(hours=2)).strftime("%Y-%m-%d")
    except Exception:
        return ""


def _money_add(acc, r):
    acc["n"] += 1
    for k_src, k in (("total", "total"), ("paid", "paid"), ("discount", "discount")):
        try:
            acc[k] += float(r.get(k_src) or 0)
        except Exception:
            pass
INV_DETAILS_Q = "query D($invoice:ID!){invoiceDetails(invoice:$invoice){id operations{name price}}}"


def load_packages():
    try:
        with open(PACKAGES_FILE, encoding="utf-8") as f:
            d = json.load(f)
            if isinstance(d, dict) and isinstance(d.get("inv"), dict):
                return d
    except Exception:
        pass
    return {"updated": "", "inv": {}}


async def sync_invoices(page, cookie_str, extra_headers):
    ts = lambda: datetime.now().strftime("%H:%M:%S")
    cache = load_packages()
    inv = cache["inv"]
    now = datetime.now(timezone.utc)
    if cache.get("updated"):
        since = datetime.fromisoformat(cache["updated"]) - timedelta(days=3)
    else:
        since = now - timedelta(days=PKG_BACKFILL)
    rng = [since.strftime("%Y-%m-%dT%H:%M:%S.000Z"), now.strftime("%Y-%m-%dT%H:%M:%S.999Z")]
    me = gql_dec(await gql_call(page, cookie_str, extra_headers, "{me{branches{id name}}}", {}), "me") or {}
    new = 0
    today_c = (now + timedelta(hours=2)).strftime("%Y-%m-%d")
    for b in me.get("branches") or []:
        INV_STATS[b["name"]] = {"today": {"n": 0, "total": 0.0, "paid": 0.0, "discount": 0.0}, "today_ids": [], "today_rows": []}
        skip = 0
        while True:
            data = await gql_call(page, cookie_str, extra_headers, INV_LIST_Q,
                                  {"branchId": b["id"], "orderBy": "createdAt-desc", "skip": skip, "take": 500, "rangeDate": rng})
            rows = gql_dec(data, "invoices") or []
            for r in rows:
                iid = r.get("id")
                if not iid:
                    continue
                cur = inv.get(iid) or {}
                if not cur:
                    new += 1
                if _cairo_day(r.get("createdAt")) == today_c:
                    _money_add(INV_STATS[b["name"]]["today"], r)
                    INV_STATS[b["name"]]["today_ids"].append(iid)
                    INV_STATS[b["name"]]["today_rows"].append({"pid": (r.get("patient") or {}).get("id") or "",
                                                              "total": float(r.get("total") or 0), "paid": float(r.get("paid") or 0)})
                cur.update({"p": (r.get("patient") or {}).get("id") or "", "d": str(r.get("createdAt") or "")[:10],
                            "a": str((r.get("createAppointment") or {}).get("start") or ""),
                            "r": ((r.get("referralSource") or {}).get("name") or "").strip(),
                            "b": b["name"],   # فرع الفاتورة
                            "big": 1 if float(r.get("total") or 0) >= PKG_MIN_TOTAL else 0,
                            "pd": 1 if float(r.get("paid") or 0) >= 1 else 0})   # دفع فيها أي مبلغ (علامة بس — من غير المبلغ)
                inv[iid] = cur
            if len(rows) < 500:
                break
            skip += 500
            await asyncio.sleep(0.3)
    # الأولوية: آخر فاتورة كبيرة لكل مريض الأول (هي اللي بتحدد باقته الحالية)، بعدين اللي قبلها، وهكذا
    by_p = {}
    for i, v in inv.items():
        if v.get("big"):
            by_p.setdefault(v.get("p", ""), []).append(i)
    ranked = []
    for p, ids in by_p.items():
        ids.sort(key=lambda i: (inv[i].get("a") or inv[i].get("d", "")), reverse=True)
        for rank, i in enumerate(ids):
            if "s" not in inv[i] or (not inv[i].get("s") and (inv[i].get("v", 1) < PKG_VER or "n" not in inv[i])):   # «أخرى» من غير اسم → نجيب اسمها
                ranked.append((rank, inv[i].get("d", ""), i))
    ranked.sort(key=lambda t: t[1], reverse=True)                     # الأحدث الأول
    ranked.sort(key=lambda t: t[0])                                   # وآخر فاتورة لكل مريض قبل أي حاجة
    todo = [t[2] for t in ranked]
    done = 0
    names = collections.Counter()
    t_end = time.time() + PKG_TIME_BUDGET

    async def one(iid):
        det = gql_dec(await gql_call(page, cookie_str, extra_headers, INV_DETAILS_Q, {"invoice": iid}), "invoiceDetails") or {}
        size, how = 0, ""
        top, top_p = "", -1.0
        for o in det.get("operations") or []:
            nm = str(o.get("name") or "").strip()
            names[nm] += 1
            try:
                pr_ = float(o.get("price") or 0)
            except Exception:
                pr_ = 0.0
            if nm and pr_ > top_p:
                top, top_p = nm, pr_
            n, h = pkg_size_of(nm, o.get("price"))
            if n and (n > size or (h == "name" and how == "price")):
                size, how = n, h
        inv[iid]["s"] = size
        inv[iid]["v"] = PKG_VER
        inv[iid]["n"] = top[:60]   # اسم الخدمة الأساسية في الفاتورة (أغلى بند) — للباقات «الأخرى»
        if how == "price":
            inv[iid]["sp"] = 1
        else:
            inv[iid].pop("sp", None)

    errors = 0
    for k in range(0, min(len(todo), PKG_DETAILS_MAX), PKG_PARALLEL):
        if time.time() > t_end:
            break
        batch = todo[k:k + PKG_PARALLEL]
        res = await asyncio.gather(*(one(i) for i in batch), return_exceptions=True)
        for r in res:
            if isinstance(r, Exception):
                errors += 1
                if errors <= 3:
                    print(f"[{ts()}] ⚠️ invoice details: {str(r)[:100]}")
            else:
                done += 1
        if errors > 20:
            break
        await asyncio.sleep(0.2)
    # أسماء الخدمات بس (من غير أي بيانات مرضى) — عشان نتأكد إن "ب 6 / ب 12" بيتقري صح
    if names:
        print(f"[{ts()}] 🧾 أكتر أسماء خدمات في الفواتير اللي اتفتحت:")
        for nm, c in names.most_common(25):
            n, h = pkg_size_of(nm, 0)
            print(f"      {c:>4} × {nm[:60]!r}  →  {('باقة ' + str(n)) if n else '-'}")
    # الفواتير الصغيرة (مش باقات) محتاجين منها آخر فاتورة لكل مريض بس (عشان جهة التحويل)
    latest = {}
    for i, v in inv.items():
        if not v.get("big") and (v["p"] not in latest or v.get("d", "") > inv[latest[v["p"]]].get("d", "")):
            latest[v["p"]] = i
    keep = set(latest.values())
    for i in [i for i, v in inv.items() if not v.get("big") and i not in keep]:
        del inv[i]
    # باقات اتباعت النهارده (من الفواتير اللي اتفتحت تفاصيلها)
    for bn, st in INV_STATS.items():
        sizes = collections.Counter(inv[i].get("s") for i in st["today_ids"] if i in inv and inv[i].get("s"))
        st["pkgs"] = {str(k): v for k, v in sizes.items()}
    # فلوس الشهر لحد النهارده (بس وقت الملخص بالليل — عشان ما نتقلش السحب طول اليوم)
    if (now + timedelta(hours=2)).hour >= DIGEST_HOUR or os.environ.get("DIGEST_FORCE") == "1":
        m0 = (now + timedelta(hours=2)).replace(day=1, hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=2)
        mrng = [m0.strftime("%Y-%m-%dT%H:%M:%S.000Z"), now.strftime("%Y-%m-%dT%H:%M:%S.999Z")]
        for b in me.get("branches") or []:
            acc = {"n": 0, "total": 0.0, "paid": 0.0, "discount": 0.0}
            skip = 0
            try:
                while True:
                    rows = gql_dec(await gql_call(page, cookie_str, extra_headers, INV_MONEY_Q,
                                                  {"branchId": b["id"], "orderBy": "createdAt-desc", "skip": skip, "take": 500, "rangeDate": mrng}), "invoices") or []
                    for r in rows:
                        _money_add(acc, r)
                    if len(rows) < 500:
                        break
                    skip += 500
                INV_STATS[b["name"]]["month"] = acc
            except Exception as e:
                print(f"[{ts()}] ⚠️ فلوس الشهر: {str(e)[:80]}")
    cache["updated"] = now.isoformat()
    with open(PACKAGES_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, separators=(",", ":"))
    pk = sum(1 for v in inv.values() if v.get("s"))
    print(f"[{ts()}] ✅ الفواتير: {len(inv)} متخزنة · {new} جديدة · فتحنا تفاصيل {done} (فاضل {max(0, len(todo) - done)}) · باقات معروفة: {pk}")
    return cache


# ── تجربة لمرة واحدة: إيه الخانات المتاحة في الفاتورة (المدفوع/الخصم/الدكتور...) ──
# بتتحفظ في packages.json تحت "_probe": أسامي الخانات ونوعها بس — من غير أي قيم أو بيانات مرضى
PROBE_VER = 2
PROBE_OP_FIELDS = ["id", "quantity", "qty", "count", "discount", "discountValue", "discountAmount", "discountPercentage",
                   "discountType", "paid", "paidAmount", "amountPaid", "totalPaid", "remaining", "remainingAmount", "due",
                   "total", "totalPrice", "finalPrice", "netPrice", "net", "amount", "status", "paymentStatus", "isPaid",
                   "paidFull", "fullyPaid", "isFullyPaid", "createdAt", "updatedAt", "paidAt", "date", "type", "code",
                   "category", "insurance", "insuranceShare", "patientShare", "coverage", "tax", "notes", "note", "description",
                   "doctor{id}", "doctor{name}", "createdBy{name}", "procedure{name}", "service{name}", "appointment{id}",
                   "appointment{start}", "operation{name}", "product{name}", "payments{amount}", "payments{id}"]
PROBE_INV_FIELDS = ["total", "subTotal", "subtotal", "paid", "paidAmount", "totalPaid", "remaining", "remainingAmount",
                    "discount", "discountValue", "totalDiscount", "status", "paymentStatus", "isPaid", "requiredToPay",
                    "preAuth", "details", "createdAt", "updatedAt", "doctor{name}", "branch{name}", "createdBy{name}",
                    "assignedTo{name}", "insuranceCompany{name}", "insurancePolicy{name}", "tags{name}",
                    "payments{id}", "payments{amount}", "payments{createdAt}", "payments{method}", "payments{paymentMethod}",
                    "payments{type}", "payments{treasury{name}}", "payments{createdBy{name}}", "payments{status}",
                    "appointment{start}", "createAppointment{start}", "referralSource{name}"]
PROBE_LIST_FIELDS = ["paid", "paidAmount", "remaining", "discount", "status", "doctor{name}", "createdBy{name}",
                     "payments{amount}", "operations{name}", "operations{price}"]


def _ptype(v):
    if v is None: return "null"
    if isinstance(v, bool): return "bool"
    if isinstance(v, (int, float)): return "number"
    if isinstance(v, str): return "string"
    if isinstance(v, list): return "list[" + (_ptype(v[0]) if v else "") + "]"
    if isinstance(v, dict): return "{" + ",".join(f"{k}:{_ptype(x)}" for k, x in list(v.items())[:6]) + "}"
    return type(v).__name__


async def probe_invoice_fields(page, cookie_str, extra_headers, cache):
    ts = lambda: datetime.now().strftime("%H:%M:%S")
    if (cache.get("_probe") or {}).get("v") == PROBE_VER:
        return cache
    inv = cache.get("inv") or {}
    ids = sorted([i for i, v in inv.items() if v.get("big") and v.get("s")], key=lambda i: inv[i].get("d", ""), reverse=True)[:3]
    if not ids:
        return cache
    out = {"v": PROBE_VER, "at": datetime.now(timezone.utc).isoformat(), "op": {}, "inv": {}, "list": {}}
    import re as _re
    def short_err(e):
        m = str(e)
        sug = _re.findall(r"[Dd]id you mean ([^?\]]+)", m)
        return ("ERR" + (" · did you mean " + sug[0][:120] if sug else " · " + m[:90]))

    async def try_q(q, var, path):
        try:
            d = await gql_call(page, cookie_str, extra_headers, q, var)
            return "OK", d
        except Exception as e:
            return short_err(e), None

    for f in PROBE_OP_FIELDS:
        q = "query D($invoice:ID!){invoiceDetails(invoice:$invoice){id operations{name " + f + "}}}"
        st, d = await try_q(q, {"invoice": ids[0]}, f)
        if st == "OK":
            ops = (gql_dec(d, "invoiceDetails") or {}).get("operations") or []
            key = f.split("{")[0]
            vals = [o.get(key) for o in ops if isinstance(o, dict)]
            st = "OK " + (_ptype(next((v for v in vals if v is not None), None)))
        out["op"][f] = st
        await asyncio.sleep(0.1)
    for f in PROBE_INV_FIELDS:
        q = "query D($invoice:ID!){invoiceDetails(invoice:$invoice){id " + f + "}}"
        st, d = await try_q(q, {"invoice": ids[0]}, f)
        if st == "OK":
            det = gql_dec(d, "invoiceDetails") or {}
            st = "OK " + _ptype(det.get(f.split("{")[0]))
        out["inv"][f] = st
        await asyncio.sleep(0.1)
    now = datetime.now(timezone.utc)
    rng = [(now - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%S.000Z"), now.strftime("%Y-%m-%dT%H:%M:%S.999Z")]
    for f in PROBE_LIST_FIELDS:
        q = ("query INV($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
             "{invoices(orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate){id " + f + "}}")
        st, d = await try_q(q, {"orderBy": "createdAt", "skip": 0, "take": 5, "rangeDate": rng}, f)
        if st == "OK":
            lst = gql_dec(d, "invoices") or []
            st = "OK " + _ptype(next((x.get(f.split("{")[0]) for x in lst if isinstance(x, dict) and x.get(f.split("{")[0]) is not None), None))
        out["list"][f] = st
        await asyncio.sleep(0.1)
    out["appt_note"] = dict(NOTE_PROBE)
    out["room"] = dict(ROOM_PROBE)
    out["room_used"] = ROOM_FIELD
    out["patient_fields"] = dict(PAT_PROBE)
    out["cancel_time"] = dict(CANCEL_PROBE)
    out["cancel_time_used"] = CANCEL_FIELD
    out["patient_fields_used"] = list(PAT_FIELDS)
    out["appt_note_field"] = NOTE_FIELD
    cache["_probe"] = out
    with open(PACKAGES_FILE, "w", encoding="utf-8") as fh:
        json.dump(cache, fh, ensure_ascii=False, separators=(",", ":"))
    okc = sum(1 for g in ("op", "inv", "list") for v in out[g].values() if v.startswith("OK"))
    print(f"[{ts()}] 🔎 تجربة خانات الفواتير: {okc} خانة شغالة — اتحفظت في packages.json (_probe)")
    return cache


# ══ ملخص آخر اليوم بالإيميل (بيتبعت مرة واحدة بعد الساعة 9 بالليل) ══
DIGEST_HOUR = 23
DASH_URL = "https://amgadkhedrpt-cmd.github.io/bodyfixdash/"
BR_AR = {"BODYFIX Center": "الهرم", "FIX ZONE": "الدقي"}


def _h(x):
    return str(x if x is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_digest(alerts, today_appts, today_str, appointments=None):
    """ملخص مختصر: جدول واحد للفرعين + قايمة قصيرة باللي محتاج أكشن. التفاصيل في الداشبورد."""
    from alerts import _norm, ATTENDED
    NOT_FUTURE = {"canceled", "cancelled", "no show", "noshow", "note"}
    svc = lambda t: bool(_re_svc.search(t or "")) and not _re_not_svc.search(t or "")
    today = datetime.strptime(today_str, "%Y-%m-%d").date()
    money = lambda v: f"{int(round(v)):,}"
    def delta(a, b):
        if not b:
            return ""
        d = round((a - b) * 100 / b)
        return f'<span style="color:{"#16a34a" if d >= 0 else "#dc2626"};font-size:11px"> {"▲" if d >= 0 else "▼"}{abs(d)}%</span>'
    N = [x for x in (_norm(r) for r in (appointments or []) if isinstance(r, dict)) if x]
    def day(br, d):
        A = [a for a in N if a["branch"] == br and a["start"].date() == d and svc(a["type"])]
        return {"A": A, "all": len(A), "att": sum(1 for a in A if a["status"] in ATTENDED),
                "loss": sum(1 for a in A if a["status"] in ("no show", "noshow", "canceled", "cancelled")),
                "cx": sum(1 for a in A if a["status"] in ("canceled", "cancelled")),
                "open": sum(1 for a in A if a["status"] == "open")}
    week0 = today - timedelta(days=(today.weekday() - 5) % 7)
    fu = alerts.get("followups") or {}
    rows = []          # (عنوان, [قيمة لكل فرع])
    acts = []          # (أيقونة, عنوان, لون, [(فرع, اسم, تفاصيل)])
    cols = {}
    for br, br_ar in BR_AR.items():
        inb = lambda x, br=br: (x.get("branch") or "") == br
        T, W, TM = day(br, today), day(br, today - timedelta(days=7)), day(br, today + timedelta(days=1))
        wk = sum(day(br, week0 + timedelta(days=i))["att"] for i in range((today - week0).days + 1))
        lwk = sum(day(br, week0 - timedelta(days=7) + timedelta(days=i))["att"] for i in range((today - week0).days + 1))
        st = INV_STATS.get(br) or {}
        td, mo, pk = st.get("today"), st.get("month"), st.get("pkgs") or {}
        kp = [x for x in alerts.get("kashf_pending") or [] if inb(x) and x.get("days_since") == 0]
        kp_no = [x for x in kp if not (x.get("next_pt") or x.get("sessions_after"))]
        fin = [x for x in alerts.get("finished_packages") or [] if inb(x) and (x.get("days_since") or 99) <= 7]
        calls = [x for x in fu.get("calls") or [] if inb(x) and x.get("is_today")]
        bad_calls = [x for x in calls if x.get("verdict") in ("few_calls", "no_note")]
        came = [x for x in fu.get("returned") or [] if inb(x) and x.get("state") == "came" and str(x.get("ret_date", ""))[:10] == today_str]
        sd = [x for x in alerts.get("sudden") or [] if inb(x) and str(x.get("date", ""))[:10] == today_str]
        sd_rep = [x for x in sd if x.get("prior_sudden") or x.get("prior_noshow")]
        mt = [x for x in alerts.get("missing_today") or [] if inb(x)]
        nn = [x for x in alerts.get("today_no_next") or [] if inb(x)]
        cols[br_ar] = [
            f'<b>{T["att"]}</b>{delta(T["att"], W["att"])}',
            f'{T["loss"]} <span style="color:#64748b;font-size:11px">({round(T["loss"] * 100 / T["all"]) if T["all"] else 0}%)</span>',
            f'<b>{wk}</b>{delta(wk, lwk)}',
            (f'<b>{money(td["paid"])}</b> <span style="color:#64748b;font-size:11px">من {money(td["total"])}</span>' if td else "—"),
            (" · ".join(f'{k}×{v}' for k, v in sorted(pk.items(), key=lambda x: -int(x[0]))) or "0") if td else "—",
            (money(mo["paid"]) if mo else "—"),
            f'{len(kp)} <span style="color:#64748b;font-size:11px">(حجز {len(kp) - len(kp_no)})</span>',
            f'{len(came)}',
            f'{TM["all"] - TM["cx"]} <span style="color:#64748b;font-size:11px">(Open {TM["open"]})</span>',
        ]
        for x in kp_no: acts.append(("🩺", "كشف النهارده وما حجزش جلسة", "#7c3aed", br_ar, x["name"], ""))
        for x in fin: acts.append(("❌", "خلص باقته ومجددش (آخر أسبوع)", "#dc2626", br_ar, x["name"],
                                   f'باقة {x.get("size") or 12} · ' + {"done": "دخل التقييم", "booked": "حاجز تقييم", "none": "ما دخلش التقييم"}.get(x.get("eval"), "")))
        for x in sd_rep: acts.append(("⚡", "اعتذار مفاجئ / No Show — ومتكرر", "#ea580c", br_ar, x["name"], "No Show" if x.get("kind") == "noshow" else "اعتذار مفاجئ"))
        for x in mt: acts.append(("🙋", "بييجي بانتظام ومالوش ميعاد النهارده", "#e11d48", br_ar, x["name"], ""))
        acts.append(("📞", "متابعات النهارده ناقصة اتصالات أو ملحوظة", "#ca8a04", br_ar, None, len(bad_calls)))
        acts.append(("📅", "حضروا النهارده ومالهمش ميعاد جاي", "#0284c7", br_ar, None, len(nn)))
    labels = ["✅ حضروا النهارده", "❌ إلغاء + No Show", "📆 من أول الأسبوع", "💰 مدفوع النهارده", "🛒 باقات اتباعت", "💰 مدفوع من أول الشهر",
              "🩺 كشوفات", "🔁 رجعوا من المتابعة", "📅 بكره محجوز"]
    brs = list(cols)
    th = "".join(f'<th style="padding:6px;background:#eff6ff;color:#1d4ed8">{b}</th>' for b in brs)
    trs = "".join(f'<tr><td style="padding:6px;border-top:1px solid #e2e8f0;font-size:13px">{l}</td>' +
                  "".join(f'<td style="padding:6px;border-top:1px solid #e2e8f0;text-align:center;font-size:13px">{cols[b][k]}</td>' for b in brs) + "</tr>"
                  for k, l in enumerate(labels))
    out = [f'<div dir="rtl" style="font-family:Tahoma,Arial,sans-serif;color:#0f172a;max-width:600px;margin:auto">'
           f'<h2 style="margin:0">📋 ملخص يوم {today_str}</h2>'
           f'<div style="color:#64748b;font-size:12px;margin:2px 0 10px">▲▼ مقارنة بنفس اليوم الأسبوع اللي فات · الجلسات = علاج طبيعي + ريكفري + حجامه</div>'
           f'<table style="width:100%;border-collapse:collapse;border:1px solid #e2e8f0;border-radius:8px"><tr><th></th>{th}</tr>{trs}</table>'
           f'<h3 style="margin:16px 0 6px">🔴 محتاج أكشن</h3>']
    groups = {}
    for ic, title, col, br_ar, name, det in acts:
        groups.setdefault((ic, title, col), []).append((br_ar, name, det))
    for (ic, title, col), items in groups.items():
        named = [it for it in items if it[1]]
        counts = [it for it in items if it[1] is None]
        if counts:
            tot = sum(int(c[2] or 0) for c in counts)
            if not tot:
                continue
            per = " · ".join(f'{c[0]} {c[2]}' for c in counts if c[2])
            out.append(f'<div style="border-inline-start:3px solid {col};padding:4px 10px;margin:6px 0;font-size:13px">{ic} {title}: <b>{tot}</b> <span style="color:#64748b">({per})</span></div>')
            continue
        lis = "".join(f'<li>{_h(n)} <span style="color:#64748b">— {b}{(" · " + _h(d)) if d else ""}</span></li>' for b, n, d in named[:6])
        more = f'<div style="color:#64748b;font-size:12px">+ {len(named) - 6} كمان</div>' if len(named) > 6 else ""
        out.append(f'<div style="border-inline-start:3px solid {col};padding:4px 10px;margin:6px 0"><div style="font-size:13px;font-weight:700">{ic} {title}: {len(named)}</div>'
                   f'<ul style="margin:2px 0;padding-inline-start:18px;font-size:13px">{lis}</ul>{more}</div>')
    if len(out) == 5:
        out.append('<div style="color:#16a34a;font-size:13px">✅ مفيش حاجة محتاجة أكشن</div>')
    out.append(f'<div style="margin-top:14px"><a href="{DASH_URL}" style="background:#2563eb;color:#fff;padding:8px 16px;border-radius:8px;text-decoration:none;font-size:13px">افتح الداشبورد للتفاصيل ←</a></div>'
               f'<div style="color:#94a3b8;font-size:11px;margin-top:10px">المدفوع = من فواتير اتعملت النهارده / الشهر.</div></div>')
    return "".join(out)


def write_digest_ctx(appointments, today_str):
    """بيانات خاصة للملخص (digest.py) — في .session، مش بتترفع على الريبو."""
    from alerts import _norm
    t = datetime.strptime(today_str, "%Y-%m-%d").date()
    lo, hi = t - timedelta(days=15), t + timedelta(days=2)
    rows = []
    for r in appointments or []:
        a = _norm(r) if isinstance(r, dict) else None
        if not a or not (lo <= a["start"].date() <= hi):
            continue
        rows.append({"start": a["start"].isoformat(), "branch": a["branch"], "doctor": a["doctor"], "type": a["type"],
                     "status": a["status"], "name": a["name"], "pid": a.get("pid") or ""})
    os.makedirs(".session", exist_ok=True)
    with open(".session/digest_ctx.json", "w", encoding="utf-8") as f:
        json.dump({"date": today_str, "appts": rows, "inv_stats": INV_STATS}, f, ensure_ascii=False)
    print(f"   📨 digest ctx: {len(rows)} ميعاد")


_re_svc = __import__("re").compile(r"جلسة?\s*علاج\s*طبيع|ريكفر|حجام")
_re_not_svc = __import__("re").compile(r"منزل|اونلاين|أونلاين|online", __import__("re").I)


def maybe_send_digest(alerts, today_appts, today_str, appointments=None):
    ts = lambda: datetime.now().strftime("%H:%M:%S")
    now_c = datetime.now(timezone.utc) + timedelta(hours=2)
    force = os.environ.get("DIGEST_FORCE") == "1"
    if now_c.hour < DIGEST_HOUR and not force:
        return
    try:
        cache = load_packages()
    except Exception:
        cache = {"updated": "", "inv": {}}
    if (cache.get("_digest") or {}).get("date") == today_str and not force:
        return
    to = os.environ.get("DIGEST_TO", "").strip() or GMAIL_USER
    if not GMAIL_USER or not GMAIL_PASS or not to:
        print(f"[{ts()}] ⚠️ الملخص: مفيش GMAIL_USER / GMAIL_APP_PASS")
        return
    import smtplib
    from email.mime.text import MIMEText
    from email.mime.multipart import MIMEMultipart
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"📋 ملخص BODYFIX — {today_str}"
    msg["From"] = GMAIL_USER
    msg["To"] = to
    msg.attach(MIMEText(build_digest(alerts, today_appts, today_str, appointments), "html", "utf-8"))
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as sm:
        sm.login(GMAIL_USER, GMAIL_PASS)
        sm.sendmail(GMAIL_USER, [to], msg.as_string())
    cache["_digest"] = {"date": today_str, "at": now_c.isoformat()}
    with open(PACKAGES_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, separators=(",", ":"))
    print(f"[{ts()}] 📧 الملخص اتبعت")


# ── تجربة لمرة واحدة: إزاي نقرا "خطوات العمليات" (Operations Steps) ──
STEPS_PROBE_VER = 2
STEPS_PATHS = ["/logs/operations/operation-steps", "/logs/operations/operations-steps", "/logs/operation-steps",
               "/logs/operations-steps", "/logs/created-operation-steps", "/logs/operations"]
STEPS_ROOTS = []
STEPS_FIELDS = ["id", "name", "createdAt", "updatedAt", "start", "end", "date", "status", "price", "amount", "total", "paid",
                "doctor{name}", "patient{id firstName lastName}", "branch{name}", "invoice{id}", "invoice{id total paid}",
                "operation{id name}", "appointment{id start}", "createdBy{name}", "step", "stepNumber", "number", "count"]


async def probe_steps(page, cookie_str, extra_headers, cache):
    ts = lambda: datetime.now().strftime("%H:%M:%S")
    if (cache.get("_probe_steps") or {}).get("v") == STEPS_PROBE_VER:
        return cache
    out = {"v": STEPS_PROBE_VER, "at": datetime.now(timezone.utc).isoformat(), "pages": {}, "ops": [], "roots": {}}
    seen = []
    def on_req(req):
        try:
            if "api.medicolize.com" in req.url and req.method == "POST":
                b = json.loads(req.post_data or "{}")
                for x in (b if isinstance(b, list) else [b]):
                    if isinstance(x, dict) and x.get("query"):
                        seen.append(x)
        except Exception:
            pass
    page.on("request", on_req)
    try:
        for path in STEPS_PATHS:
            n0 = len(seen)
            try:
                await page.goto(SITE_URL + path, wait_until="domcontentloaded", timeout=40000)
                await page.wait_for_timeout(7000)
            except Exception as e:
                out["pages"][path] = "ERR " + str(e)[:60]
                continue
            if path == "/logs/operations":
                # Logs ← Operations ← Operation Steps: ندوس على التاب بالاسم
                for label in ("Operation Steps", "Operations Steps", "خطوات العمليات"):
                    try:
                        await page.get_by_text(label, exact=False).first.click(timeout=5000)
                        await page.wait_for_timeout(7000)
                        out["pages"][path + " (click)"] = {"label": label, "url": page.url[:160]}
                        break
                    except Exception:
                        pass
            names = sorted({(x.get("operationName") or (re.findall(r"(?:query)\s+(\w+)", x["query"]) or ["?"])[0]) for x in seen[n0:]})
            out["pages"][path] = {"url": page.url[:120], "ops": names[:30]}
            for x in seen[n0:]:
                q = x["query"]
                nm = x.get("operationName") or ""
                if re.search(r"step", nm + " " + q[:300], re.I) and not any(o["query"] == q[:3000] for o in out["ops"]):
                    out["ops"].append({"page": path, "name": nm, "query": q[:3000], "vars": sorted((x.get("variables") or {}).keys())})
    finally:
        try:
            page.remove_listener("request", on_req)
        except Exception:
            pass
    # createdOperationSteps بنفس شكل createdAppointments — نجرب كل خانة لوحدها
    now = datetime.now(timezone.utc)
    rng = [(now - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%S.000Z"), now.strftime("%Y-%m-%dT%H:%M:%S.999Z")]
    out["fields"] = {}
    for f in STEPS_FIELDS:
        q = ("query Q($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
             "{createdOperationSteps(orderBy:$orderBy skip:$skip take:$take rangeDate:$rangeDate){id " + (f if f != "id" else "") + "}}")
        try:
            d = await gql_call(page, cookie_str, extra_headers, q, {"orderBy": "createdAt", "skip": 0, "take": 5, "rangeDate": rng})
            lst = gql_dec(d, "createdOperationSteps")
            k = f.split("{")[0]
            v = next((x.get(k) for x in (lst or []) if isinstance(x, dict) and x.get(k) is not None), None)
            out["fields"][f] = f"OK {len(lst or [])} rows · " + type(v).__name__
        except Exception as e:
            m = str(e)
            sug = re.findall(r"[Dd]id you mean ([^?\]]+)", m)
            out["fields"][f] = ("did you mean " + sug[0][:150]) if sug else ("ERR " + m[:150])
    cache["_probe_steps"] = out
    with open(PACKAGES_FILE, "w", encoding="utf-8") as fh:
        json.dump(cache, fh, ensure_ascii=False, separators=(",", ":"))
    print(f"[{ts()}] 🔎 تجربة خطوات العمليات: {len(out['ops'])} query اتسجلت")
    return cache


# ══ مراجعة الكومبليت أوتوماتيك: مواعيد Completed ↔ خطوات العمليات ══
AUDIT_DAYS = 35
STEPS_LOOKBACK = 365   # بنسحب سنة عشان نشوف الفلوس المدفوعة على خطوات Planned اتعملت من بدري (باقات)
STEPS_Q = ("query Q($orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
           "{createdOperationSteps(orderBy:$orderBy skip:$skip take:$take rangeDate:$rangeDate)"
           "{id name end createdAt status total paid %s operation{id name} doctor{name} patient{id firstName lastName phoneNumber} branch{name}}}")
STEPS_OP_FIELDS = ["discount", ""]   # خصم الخطوة (خصم الباقة متوزع) — لو مش مقبول نكمل من غيره
_RE_DONE = re.compile(r"complet|done|finish|منته|مكتمل", re.I)
_RE_PLAN = re.compile(r"plan|مخطط|pending", re.I)
_RE_CANC = re.compile(r"cancel|الغ|إلغ", re.I)

def _cairo_date(iso):
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except Exception:
        return None
    try:
        from zoneinfo import ZoneInfo
        return dt.astimezone(ZoneInfo("Africa/Cairo")).strftime("%Y-%m-%d")
    except Exception:
        return (dt + timedelta(hours=2)).strftime("%Y-%m-%d")

def _pname(p):
    p = p or {}
    return " ".join(str(x or "").strip() for x in (p.get("firstName"), p.get("lastName")) if str(x or "").strip())

def _step_kind(st, has_done):
    st = str(st or "")
    if _RE_CANC.search(st): return "cancel"
    if _RE_DONE.search(st): return "done"
    if _RE_PLAN.search(st): return "plan"
    return "plan" if has_done else "done"

def _money_scale(rows):
    """Total بييجي رقم صحيح (غالباً بالقرش) والمدفوع بالجنيه — نعرف المعامل من الخطوات اللي عليها مدفوع."""
    net = lambda x: float(x.get("total") or 0) - float(x.get("discount") or 0)
    ratios = sorted(net(x) / float(x.get("paid")) for x in rows if float(x.get("paid") or 0) > 0 and net(x) > 0)
    if not ratios:
        return 1.0
    med = ratios[len(ratios) // 2]
    return 100.0 if 50 <= med <= 200 else 1.0

REM_ = {}   # id → (المدفوع شامل اللي اتغطى من P، المطلوب بعد الخصم، الباقي)

def _cover_unpaid(rows, has_done, inv_money=None):
    """طريقة أمجد: المدفوع جنب الخطوة قصاد الـ Total بتاعها. خطوة C عليها باقي بتتغطى من
    الفلوس المدفوعة على خطوات P في نفس الباقة (نفس العملية). يرجّع ({id: 'paid'|'covered'|'unpaid'}, المعامل)."""
    REM_.clear()
    k_ = _money_scale(rows)
    tot_ = lambda x: max(0.0, (float(x.get("total") or 0) - float(x.get("discount") or 0)) / k_)   # المطلوب بعد الخصم
    by_op = defaultdict(list)
    for x in rows:
        op = x.get("operation") or {}
        by_op[str(op.get("id") or "") or ("step:" + str(x.get("id")))].append(x)
    res = {}
    left = defaultdict(float)     # فلوس زيادة فضلت للمريض بعد ما غطّت باقته (pid → مبلغ)
    owe = defaultdict(list)       # خدمات لسه عليها باقي (pid → خطوات)
    for key, lst in by_op.items():
        done, plan = [], []
        for x in lst:
            k = _step_kind(x.get("status"), has_done)
            if k == "done": done.append(x)
            elif k == "plan": plan.append(x)
        done.sort(key=lambda x: str(x.get("end") or x.get("createdAt") or ""))
        credit = sum(float(x.get("paid") or 0) for x in plan)                       # فلوس على خطوات P
        credit += sum(max(0.0, float(x.get("paid") or 0) - tot_(x)) for x in done)  # زيادة على خطوات C
        for x in done:
            need = tot_(x) - float(x.get("paid") or 0)
            if tot_(x) <= 0 or need <= 1:
                res[x.get("id")] = "paid"
            elif credit + 1 >= need:
                credit -= need; res[x.get("id")] = "covered"
            else:
                REM_[x.get("id")] = (round(float(x.get("paid") or 0) + credit, 2), round(tot_(x), 2), round(need - credit, 2))
                credit = 0.0; res[x.get("id")] = "unpaid"
                owe[str((x.get("patient") or {}).get("id") or "")].append(x)
        if credit > 1 and lst:
            left[str((lst[0].get("patient") or {}).get("id") or "")] += credit
    # المريض دافع زيادة في فاتورة/باقة تانية → تغطي الباقي اللي عليه هنا (الحساب على المريض كله مش كل فاتورة لوحدها)
    for pid_, xs in owe.items():
        c = left.get(pid_, 0.0)
        for x in xs:                                       # الأقدم الأول
            if c <= 1: break
            pd_, net_, rem_ = REM_[x.get("id")]
            if c + 1 >= rem_:
                c -= rem_; res[x.get("id")] = "covered"; REM_.pop(x.get("id"), None)
            else:
                REM_[x.get("id")] = (round(pd_ + c, 2), net_, round(rem_ - c, 2)); c = 0.0
    return res, k_

def _audN(x):
    """نفس audN في الصفحة: توحيد الحروف وشيل الأرقام من الآخر"""
    x = re.sub(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069\u0640]", "", str(x or ""))
    x = re.sub(r"[أإآ]", "ا", x).replace("ى", "ي").replace("ة", "ه")
    x = re.sub(r"\s+", " ", x).strip()
    return re.sub(r"[\s\d.\u0660-\u0669]+$", "", x).strip().lower()

def _svc_map():
    """جدول ربط نوع الموعد بأسامي الخطوات — نفس AUD_MAP_DEFAULT في index.html (بيتقري منه عشان يفضل واحد).
    يرجّع ({نوع الموعد: {أسامي الخطوات}}, {أنواع مش خدمة})"""
    amap, ign = {}, set()
    try:
        src = open("index.html", encoding="utf-8").read()
        blk = src[src.index("var AUD_MAP_DEFAULT=["):]
        blk = blk[:blk.index("\n];")]
        for g, on, a, s_ in re.findall(r"\{g:'([^']*)'.*?on:(\d).*?a:\[(.*?)\],\s*s:\[(.*?)\]", blk, re.S):
            A = [_audN(v) for v in re.findall(r"'([^']*)'", a)]
            S = {_audN(v) for v in re.findall(r"'([^']*)'", s_)}
            if "مش خدمة" in g:
                ign.update(A); continue
            for t in A:
                amap.setdefault(t, set()).update(S)
    except Exception as e:
        print(f"⚠️ svc map: {str(e)[:120]}")
    return amap, ign

INV_PAY_Q = ("query INV($branchId:ID,$orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
             "{invoices(branchId:$branchId,orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate){id total paid discount patient{id}}}")

async def patient_money(page, cookie_str, extra_headers, days):
    """المتبقي على فواتير كل مريض في الفترة — الفرعين."""
    now = datetime.now(timezone.utc)
    rng = [(now - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00.000Z"), now.strftime("%Y-%m-%dT23:59:59.999Z")]
    me = gql_dec(await gql_call(page, cookie_str, extra_headers, "{me{branches{id name}}}", {}), "me") or {}
    money, seen = defaultdict(float), set()
    for b in me.get("branches") or []:
        skip = 0
        while True:
            rows = gql_dec(await gql_call(page, cookie_str, extra_headers, INV_PAY_Q,
                                          {"branchId": b["id"], "orderBy": "createdAt-desc", "skip": skip, "take": 500, "rangeDate": rng}), "invoices") or []
            for r in rows:
                if r.get("id") in seen: continue
                seen.add(r.get("id"))
                pid = str((r.get("patient") or {}).get("id") or "")
                if pid:   # المتبقي على الفاتورة (من غير سالب) — الفاتورة هي الحكم
                    money[pid] += max(0.0, float(r.get("total") or 0) - float(r.get("paid") or 0) - float(r.get("discount") or 0))
            if len(rows) < 500 or skip > 40000: break
            skip += 500
            await asyncio.sleep(0.2)
    return money, len(seen)

OPS_CATALOG_Q = [   # قايمة العمليات من إعدادات Medicolize — بنجرب أكتر من اسم لحد ما واحد يرد
    ("operations", "{operations{id name}}"),
    ("operations", "{operations(skip:0,take:2000){id name}}"),
    ("allOperations", "{allOperations{id name}}"),
    ("companyOperations", "{companyOperations{id name}}"),
    ("services", "{services{id name}}"),
    ("operationTypes", "{operationTypes{id name}}"),
    ("me", "{me{company{operations}}}"),
    ("me", "{me{company{services}}}"),
]

async def ops_catalog(page, cookie_str, extra_headers, cache):
    """يرجّع أسامي كل العمليات من الإعدادات (لو لقى الـ query) + يسجّل نتيجة التجربة في packages.json['_probe_ops']."""
    log, names = {}, []
    for key, q in OPS_CATALOG_Q:
        try:
            d = await gql_call(page, cookie_str, extra_headers, q, {})
            v = gql_dec(d, key)
            if key == "me":
                v = ((v or {}).get("company") or {})
                v = v.get("operations") if "operations" in q else v.get("services")
                if isinstance(v, str):
                    try: v = json.loads(v)
                    except Exception: v = []
            lst = [str((x or {}).get("name") or "").strip() for x in (v or []) if isinstance(x, dict)]
            lst = [x for x in lst if x]
            log[q] = f"OK {len(lst)}"
            if lst:
                names = lst
                break
        except Exception as e:
            m = str(e); sug = re.findall(r"[Dd]id you mean ([^?\]]+)", m)
            log[q] = ("did you mean " + sug[0][:150]) if sug else ("ERR " + m[:120])
    try:
        cache = cache if isinstance(cache, dict) else load_packages()
        cache["_probe_ops"] = {"at": datetime.now(timezone.utc).isoformat(), "found": len(names), "log": log}
        with open(PACKAGES_FILE, "w", encoding="utf-8") as fh:
            json.dump(cache, fh, ensure_ascii=False, separators=(",", ":"))
    except Exception:
        pass
    return names

async def sync_steps(page, cookie_str, extra_headers, appointments, packages=None):
    """يسحب خطوات العمليات ويكتب data/audit.json (من غير مبالغ — بس علامة مش مدفوع بعد خصم المدفوع على Planned)."""
    ts = lambda: datetime.now().strftime("%H:%M:%S")
    now = datetime.now(timezone.utc)
    d_from = _cairo_date((now - timedelta(days=AUDIT_DAYS)).isoformat())
    d_to = _cairo_date(now.isoformat())
    rng = [(now - timedelta(days=STEPS_LOOKBACK)).strftime("%Y-%m-%dT00:00:00.000Z"),
           (now + timedelta(days=1)).strftime("%Y-%m-%dT23:59:59.999Z")]
    op_fields = None
    for f in STEPS_OP_FIELDS:          # نشوف Medicolize بيقبل المتبقي على العملية ولا لا
        try:
            await gql_call(page, cookie_str, extra_headers, STEPS_Q % f, {"orderBy": "createdAt", "skip": 0, "take": 5, "rangeDate": rng})
            op_fields = f; break
        except Exception as e:
            print(f"[{ts()}] ℹ️ step field '{f}': {str(e)[:120]}")
    q = STEPS_Q % (op_fields or "")
    # ✏️ مين قفل الخطوة (updatedBy) + إمتى — عشان نعرف مين عمل الكومبليت
    for f in ("updatedAt updatedBy{name}", "updatedAt lastUpdatedBy{name}"):
        try:
            q2 = STEPS_Q % ((op_fields or "") + " " + f)
            await gql_call(page, cookie_str, extra_headers, q2, {"orderBy": "createdAt", "skip": 0, "take": 5, "rangeDate": rng})
            q = q2; print(f"[{ts()}] ✏️ خانة مين قفل الخطوة: {f}"); break
        except Exception as e:
            print(f"[{ts()}] ℹ️ step field '{f}': {str(e)[:100]}")
    # 🏷️ علامات المريض (tags) — عشان «bad» يظهر في قايمة المهمين
    TAG_KEY = None
    try:   # اسم خانة العلامات على المريض مش معروف — نشوف أسماء خانات Patient (أسماء بس) ونجرب
        it = await gql_call(page, cookie_str, extra_headers, '{__type(name:"Patient"){fields{name type{kind name ofType{kind name ofType{name}}}}}}', {})
        fl = [f.get("name") for f in (((it or {}).get("__type") or {}).get("fields") or []) if isinstance(f, dict)]
        print(f"[{ts()}] 🏷️ خانات المريض ({len(fl)}): {', '.join(x for x in fl if x)[:900]}")
    except Exception as e:
        fl = []; print(f"[{ts()}] ℹ️ patient fields: {str(e)[:120]}")
    cands = [f for f in fl if re.search(r"tag|label|flag|mark|badge|alert|sign", f or "", re.I)] + \
            ["labels", "flags", "patientTags", "patientLabels", "marks", "badges", "tags"]
    for f in dict.fromkeys(cands):
        for sub in ("{name}", "{title}", "{label}", ""):
            qt = q.replace("patient{id firstName lastName phoneNumber}", "patient{id firstName lastName phoneNumber %s%s}" % (f, sub), 1)
            if qt == q: break
            try:
                await gql_call(page, cookie_str, extra_headers, qt, {"orderBy": "createdAt", "skip": 0, "take": 5, "rangeDate": rng})
                q = qt; TAG_KEY = f; print(f"[{ts()}] 🏷️ علامات المريض: {f}{sub}"); break
            except Exception as e:
                pass
        if TAG_KEY: break
    if not TAG_KEY: print(f"[{ts()}] ℹ️ علامات المريض: ما لقيتش الخانة")
    rows, skip = [], 0
    while True:
        d = await gql_call(page, cookie_str, extra_headers, q,
                           {"orderBy": "createdAt", "skip": skip, "take": 500, "rangeDate": rng})
        lst = gql_dec(d, "createdOperationSteps") or []
        rows.extend(lst)
        if len(lst) < 500 or len(rows) >= 60000:
            break
        skip += 500
        await asyncio.sleep(0.2)
    # خطوات اتقفلت في آخر 40 يوم بس اتعملت من أكتر من سنة (باقات قديمة) — السحب فوق بتاريخ الإنشاء، فبنسحب كمان بتاريخ التنفيذ (end) ونضيف الناقص
    try:
        have_ids = {x.get("id") for x in rows}
        q_end = q.replace("$rangeDate:[DateTime!]!)", "$rangeDate:[DateTime!]!,$filters:Filter)", 1).replace("rangeDate:$rangeDate)", "rangeDate:$rangeDate filters:$filters)", 1)
        rng_end = [(now - timedelta(days=40)).strftime("%Y-%m-%dT00:00:00.000Z"), rng[1]]
        skip, n_add = 0, 0
        while True:
            d = await gql_call(page, cookie_str, extra_headers, q_end,
                               {"orderBy": "createdAt", "skip": skip, "take": 500, "rangeDate": rng_end, "filters": {"rangeDateKey": "end"}})
            lst = gql_dec(d, "createdOperationSteps") or []
            for x in lst:
                if isinstance(x, dict) and x.get("id") not in have_ids:
                    rows.append(x); have_ids.add(x.get("id")); n_add += 1
            if len(lst) < 500 or skip > 20000:
                break
            skip += 500
            await asyncio.sleep(0.2)
        print(f"[{ts()}] 🧩 خطوات اتقفلت مؤخراً واتعملت من بدري: +{n_add}")
    except Exception as e:
        print(f"[{ts()}] ℹ️ steps by end date: {str(e)[:150]}")
    # 🏷️ المرضى اللي عليهم علامة «bad» → تتعلّم على مواعيدهم (build_alerts بيقراها من patient.bad)
    try:
        bad = set()
        for x in rows:
            pt = (x or {}).get("patient") if isinstance(x, dict) else None
            if not isinstance(pt, dict):
                continue
            tv = pt.get(TAG_KEY) if TAG_KEY else None
            tv = tv if isinstance(tv, list) else ([tv] if tv else [])
            for t in tv:
                nm = (t.get("name") or t.get("title") or t.get("label")) if isinstance(t, dict) else t
                if isinstance(nm, str) and "bad" in [w.strip().lower() for w in re.split(r"[,،|/]", nm)]:
                    bad.add(str(pt.get("id") or "")); break
        bad.discard("")
        n_b = 0
        for a in appointments or []:
            pt = a.get("patient") if isinstance(a, dict) else None
            if isinstance(pt, dict) and str(pt.get("id") or "") in bad:
                pt["bad"] = True; n_b += 1
        print(f"[{ts()}] 🏷️ علامة bad: {len(bad)} مريض · {n_b} موعد")
    except Exception as e:
        print(f"[{ts()}] ℹ️ bad tags: {str(e)[:150]}")
    statuses = collections.Counter(str(x.get("status") or "") for x in rows)
    has_done = any(_RE_DONE.search(k) for k in statuses)
    pay, n_rem = _cover_unpaid(rows, has_done)
    # الفاتورة هي الحكم: لو المتبقي على فواتير المريض 0 → مفيش عليه حاجة، ولو فيه متبقي → نعرض لحد المبلغ ده بس (الأحدث الأول)
    inv_rem, n_inv = None, 0
    try:
        inv_rem, n_inv = await patient_money(page, cookie_str, extra_headers, STEPS_LOOKBACK + 35)
    except Exception as e:
        print(f"[{ts()}] ⚠️ متبقي الفواتير: {str(e)[:150]}")
    if inv_rem is not None:
        cleared = 0
        by_p = defaultdict(list)
        for x in rows:
            if pay.get(x.get("id")) == "unpaid":
                by_p[str((x.get("patient") or {}).get("id") or "")].append(x)
        for pid_, lst in by_p.items():
            cap = float(inv_rem.get(pid_) or 0)
            for x in sorted(lst, key=lambda x: str(x.get("end") or x.get("createdAt") or ""), reverse=True):
                pd_, net_, rem_ = REM_.get(x.get("id"), (0, 0, 0))
                if cap <= 1:
                    pay[x.get("id")] = "covered"; cleared += 1
                    continue
                if rem_ > cap:
                    REM_[x.get("id")] = (round(net_ - cap, 2), net_, round(cap, 2))
                cap -= min(rem_, cap)
        print(f"[{ts()}] 🧾 متبقي الفواتير: {n_inv} فاتورة · اتشال {cleared} خدمة فواتيرها مدفوعة")
    steps, n_cov = [], 0
    for x in rows:
        dd = _cairo_date(x.get("end") or x.get("createdAt"))
        if not dd or dd < d_from or dd > d_to:
            continue
        pv = pay.get(x.get("id"))
        n_cov += pv == "covered"
        steps.append({"d": dd, "pid": str((x.get("patient") or {}).get("id") or ""), "p": _pname(x.get("patient")),
                      "dr": ((x.get("doctor") or {}).get("name") or "").strip(), "s": (x.get("name") or "").strip(),
                      "b": ((x.get("branch") or {}).get("name") or ""), "st": str(x.get("status") or ""),
                      "u": 1 if pv == "unpaid" else 0, "c": 1 if pv == "covered" else 0})
        _ub = ((x.get("updatedBy") or x.get("lastUpdatedBy") or {}) or {}).get("name") if isinstance(x.get("updatedBy") or x.get("lastUpdatedBy"), dict) else None
        if _ub and x.get("updatedAt"):
            steps[-1]["ub"] = _ub; steps[-1]["ua"] = x.get("updatedAt")
    # 🔢 رقم الجلسة من خطوات الباقة على Medicolize («ج ع ط N»، متجمّعة بالعملية = الباقة): لكل مريض الباقة الحالية
    #    = أقدم باقة لسه فيها خطوة Planned (وإلا آخر باقة) → [حجمها، الخطوات اللي اتقفلت، تاريخ آخر خطوة اتقفلت، أول خطوة، عدد الباقات، فيها Planned؟]
    pkst = {}
    try:
        _ops = {}
        for x in rows:
            _m = re.match(r"^ج\s*ع\s*ط\s*(\d+)$", (x.get("name") or "").strip())
            _oid = (x.get("operation") or {}).get("id")
            _pid = str((x.get("patient") or {}).get("id") or "")
            if not _m or not _oid or not _pid:
                continue
            _st = str(x.get("status") or "").upper()
            if "REJECT" in _st or "CANCEL" in _st:
                continue
            o = _ops.setdefault(_oid, {"pid": _pid, "c": str(x.get("createdAt") or ""), "n": {}})
            o["c"] = min(o["c"], str(x.get("createdAt") or "")) or o["c"]
            _dn = bool(_RE_DONE.search(_st))
            o["n"][int(_m.group(1))] = (_dn, (_cairo_date(x.get("end") or x.get("createdAt")) or "") if _dn else "")
        _by = defaultdict(list)
        for o in _ops.values():
            _by[o["pid"]].append(o)
        for _pid, L in _by.items():
            L.sort(key=lambda o: o["c"])
            _open = [o for o in L if any(not v[0] for v in o["n"].values())]
            o = _open[0] if _open else L[-1]
            _dd = sorted(v[1] for v in o["n"].values() if v[0] and v[1])
            pkst[_pid] = [max(o["n"]), sum(1 for v in o["n"].values() if v[0]), _dd[-1] if _dd else "", _dd[0] if _dd else "", len(L), 1 if _open else 0]
        print(f"[{ts()}] 🔢 باقات من الخطوات: {len(pkst)} مريض · مفتوحة {sum(1 for v in pkst.values() if v[5])}")
    except Exception as e:
        print(f"[{ts()}] ⚠️ باقات من الخطوات: {str(e)[:150]}")
    arr = {}   # مواعيد النهارده: أول ميعاد لكل مريض + حالته — عشان «حصّلي قبل ما يمشي» يعلّم على اللي وصل أو ميعاده قرّب (أخضر)
    for a in appointments or []:
        if _cairo_date(a.get("start")) != d_to: continue
        st_ = str(a.get("status_en") or "").upper()
        if st_ in ("NOTE",): continue
        p_ = str((a.get("patient") or {}).get("id") or "")
        dead = st_ in ("CANCELLED", "CANCELED", "NOSHOW", "WAITING")   # الملغي/الويتنج بيتعرض بس لو مفيش ميعاد تاني شغال النهارده
        o_ = arr.get(p_)
        if p_ and (o_ is None or (o_.get("x") and not dead) or (bool(o_.get("x")) == dead and str(a.get("start")) < o_["t"])):
            arr[p_] = {"t": str(a.get("start") or ""), "st": st_, **({"x": 1} if dead else {})}
    appts = []
    for a in appointments or []:
        if str(a.get("status_en") or "").upper() != "COMPLETED" and a.get("status") != "Completed":
            continue
        dd = _cairo_date(a.get("start"))
        if not dd or dd < d_from or dd > d_to:
            continue
        appts.append({"d": dd, "pid": str((a.get("patient") or {}).get("id") or ""), "p": _pname(a.get("patient")),
                      "dr": ((a.get("doctor") or {}).get("name") or "").strip(), "s": (a.get("type") or "").strip(),
                      "b": ((a.get("branch") or {}).get("name") or "")})
    # كتالوج كامل للجدول: كل أنواع المواعيد من الإعدادات + كل أسامي الخطوات/العمليات (سنة + قايمة الإعدادات)
    strip = lambda t: re.sub(r"[\s\d.\u0660-\u0669]+$", "", str(t or "").strip()).strip()
    step_names = collections.Counter()
    for x in rows:
        nm = strip(x.get("name"))          # اسم الخطوة بس — اسم الباقة (ب 6 …) مش خطوة
        if nm: step_names[nm] += 1
    try:
        for nm in await ops_catalog(page, cookie_str, extra_headers, packages):
            nm = strip(nm)
            if nm and nm not in step_names: step_names[nm] = 0
    except Exception as e:
        print(f"[{ts()}] ⚠️ ops catalog: {str(e)[:120]}")
    appt_types = collections.Counter({strip(v): 0 for v in APPOINTMENT_TYPES.values() if strip(v)})
    for a in appointments or []:
        if str(a.get("status_en") or "").upper() == "COMPLETED" or a.get("status") == "Completed":
            t = strip(a.get("type"))
            if t: appt_types[t] += 1
    debts = []   # كل الخدمات غير المدفوعة في السنة (عشان الفلوس القديمة تظهر حتى لو الفلتر على النهارده)
    for x in rows:
        if pay.get(x.get("id")) != "unpaid":
            continue
        pd_, net_, rem_ = REM_.get(x.get("id"), (0, 0, 0))
        debts.append({"id": str(x.get("id") or ""), "d": _cairo_date(x.get("end") or x.get("createdAt")), "pid": str((x.get("patient") or {}).get("id") or ""),
                      "p": _pname(x.get("patient")), "dr": ((x.get("doctor") or {}).get("name") or "").strip(),
                      "s": (x.get("name") or "").strip(), "b": ((x.get("branch") or {}).get("name") or ""),
                      "pd": pd_, "net": net_, "rem": rem_, "ph": ((x.get("patient") or {}).get("phoneNumber") or "")})
    # 💸 جاي النهارده (أي حالة غير Waiting/Cancelled/No Show) ولسه مفيش خطوة مكتملة النهارده:
    #   عنده باقة → نحسب أول خطوة Planned كأنها اتعملت ونشوف هيبقى عليه كام (v=1)
    #   مالوش باقة → تنبيه «اتأكدي إنه دفع الجلسة» من غير مبلغ (np=1)
    expect = []   # منفصلة عن debts عشان ما تلخبطش التقارير — بيقراها تنبيه «حصّلي قبل ما يمشي» بس
    # 💸 كل موعد النهارده (أي حالة غير Waiting/Cancelled/No Show) ولسه مفيش خطوة مكتملة النهارده من نفس نوع الخدمة:
    #   فيه خطوة Planned من نفس نوع الخدمة → نحسبها كأنها اتعملت ونشوف هيبقى عليه كام (v=1)
    #   مفيش → تنبيه «مالوش باقة للخدمة دي — اتأكدي إنه دفع» من غير مبلغ (np=1)
    try:
        SKIP_ST = {"WAITING", "CANCELLED", "CANCELED", "NOSHOW", "NOTE"}
        AMAP, IGN = _svc_map()
        today_ap = []
        for a in appointments or []:
            if _cairo_date(a.get("start")) != d_to: continue
            if str(a.get("status_en") or "").upper() in SKIP_ST: continue
            if str((a.get("doctor") or {}).get("name") or "").strip().lower() in ("follow up",): continue
            pid_ = str((a.get("patient") or {}).get("id") or "")
            t_ = _audN(a.get("type"))
            if not pid_ or t_ in IGN: continue            # كشف/تقييم/متابعه… = مش خدمة في جدول الربط
            today_ap.append((pid_, AMAP.get(t_), a))
        pids = {p_ for p_, _, _ in today_ap}
        steps_of = defaultdict(list)
        for x in rows:
            p_ = str((x.get("patient") or {}).get("id") or "")
            if p_ in pids: steps_of[p_].append(x)
        # «إعادة تقييم» اتحجزت النهارده (ميعاد تقييم جاي اتعمل النهارده) → بتقفل مهمة «مالوش باقة»
        EV_RE = re.compile(r"تقييم|تقيم|evaluat|assess", re.I)
        ev_today = set()
        for a2 in appointments or []:
            if str(a2.get("status_en") or "").upper() in SKIP_ST: continue
            if EV_RE.search(str(a2.get("type") or "")) and _cairo_date(a2.get("createdAt")) == d_to and (_cairo_date(a2.get("start")) or "") >= d_to:
                ev_today.add(str((a2.get("patient") or {}).get("id") or ""))
        # 🩺 كشف جديد: ما نطلبش «افتحيله باقة» غير لما الكشف يبقى Completed (جه فعلاً) — قبل كده المريض لسه ما اتكشفش
        KS_RE = re.compile(r"كشف|kashf|consult", re.I)
        kashf_day = defaultdict(dict)                      # يوم → {مريض: True لو الكشف Completed}
        for a2 in appointments or []:
            if str(a2.get("status_en") or "").upper() in SKIP_ST: continue
            if not KS_RE.search(str(a2.get("type") or "")): continue
            p2 = str((a2.get("patient") or {}).get("id") or ""); d2 = _cairo_date(a2.get("start"))
            if p2 and d2:
                kashf_day[d2][p2] = kashf_day[d2].get(p2, False) or str(a2.get("status_en") or "").upper() == "COMPLETED"
        def np_row(a, p_, extra):
            return dict({"id": "np:" + str(a.get("id")), "d": d_to, "pid": p_, "p": _pname(a.get("patient")),
                         "dr": ((a.get("doctor") or {}).get("name") or "").strip(), "s": (a.get("type") or "").strip(),
                         "b": ((a.get("branch") or {}).get("name") or ""), "pd": 0, "net": 0, "rem": 0, "np": 1, "t": a.get("start"),
                         "ph": ((a.get("patient") or {}).get("phoneNumber") or "")}, **extra)
        virt, used, seen_ap = {}, set(), set()
        for p_, names, a in sorted(today_ap, key=lambda z: str(z[2].get("start") or "")):
            key_ = (p_, tuple(sorted(names)) if names else ("?" + _audN(a.get("type")),))
            if key_ in seen_ap: continue                   # نفس الخدمة مرتين النهارده = مرة واحدة
            seen_ap.add(key_)
            match = (lambda x: _audN(x.get("name")) in names) if names else (lambda x: False)
            mine = [x for x in steps_of[p_] if match(x)]
            done_t = [x for x in mine if _step_kind(x.get("status"), has_done) == "done" and _cairo_date(x.get("end") or x.get("createdAt")) == d_to]
            # «مالوش باقة» = مفيش جلسات فاضلة للخدمة دي من قبل النهارده (مفيش خطوة Planned، ولا خطوة قديمة اتقفلت النهارده)
            #   — حتى لو كان عنده باقة قديمة وخلصت (قرار أمجد 26/12، حفيظة: الباقة خلصت الخميس وجت السبت من غير باقة)
            #   → المطلوب: تتفتحله باقة (خطوات اتعملت النهارده) أو يتحجزله إعادة تقييم
            pre_ = [x for x in mine if (_cairo_date(x.get("createdAt")) or d_to) < d_to]
            left_ = [x for x in pre_ if _step_kind(x.get("status"), has_done) == "plan" or x in done_t]
            if not left_ and kashf_day[d_to].get(p_, True):
                new_ = [x for x in mine if x not in pre_ and _step_kind(x.get("status"), has_done) != "cancel"]
                pkg = any(_step_kind(x.get("status"), has_done) == "plan" for x in new_) or len(new_) >= 2
                ev = p_ in ev_today
                unp = any(pay.get(x.get("id")) == "unpaid" for x in done_t)
                expect.append(np_row(a, p_, {"ok": 1 if (pkg or ev) else 0, "pkg": 1 if pkg else 0, "ev": 1 if ev else 0,
                                             "unp": 1 if unp else 0, "one": 1 if (done_t and not pkg) else 0}))
            if done_t:                                     # الدكتور قفلها → الحساب العادي
                continue
            plans = sorted([x for x in mine if _step_kind(x.get("status"), has_done) == "plan" and x.get("id") not in used],
                           key=lambda x: str(x.get("createdAt") or ""))
            if plans:
                used.add(plans[0]["id"])
                if not (inv_rem is not None and float(inv_rem.get(p_) or 0) <= 1):
                    virt[plans[0]["id"]] = (p_, a)
                continue
        # 🩺 الكشف اتعمل Completed النهارده ومفيش ولا خطوة Planned للمريض (باقة) → «افتحيله باقة» (حتى لو مالوش ميعاد جلسة النهارده)
        try:
            have_np = {r_["pid"] for r_ in expect if r_.get("np")}
            allst = defaultdict(list)
            kp = {p2 for p2, ok in kashf_day[d_to].items() if ok}
            for x in rows:
                p2 = str((x.get("patient") or {}).get("id") or "")
                if p2 in kp: allst[p2].append(x)
            for a2 in appointments or []:
                p2 = str((a2.get("patient") or {}).get("id") or "")
                if p2 not in kp or p2 in have_np or _cairo_date(a2.get("start")) != d_to: continue
                if not KS_RE.search(str(a2.get("type") or "")) or str(a2.get("status_en") or "").upper() != "COMPLETED": continue
                have_np.add(p2)
                pkg = any(_step_kind(x.get("status"), has_done) == "plan" for x in allst[p2])
                ev = p2 in ev_today
                expect.append(np_row(a2, p2, {"id": "npk:" + str(a2.get("id")), "ok": 1 if (pkg or ev) else 0, "pkg": 1 if pkg else 0,
                                              "ev": 1 if ev else 0, "unp": 0, "one": 0, "kashf": 1}))
        except Exception as e:
            print(f"[{ts()}] ⚠️ kashf no-package: {str(e)[:150]}")
        # 📅 يوم الشغل الجاي (من غير الجمعة): جاي ومالوش باقة للخدمة → مهمة لإنجي تكلّمه النهارده · بتتقفل 🤖 لما الباقة تتعمل (خطوة Planned اتعملت النهارده)
        try:
            nd = (datetime.strptime(d_to, "%Y-%m-%d") + timedelta(days=1)).date()
            if nd.weekday() == 4: nd += timedelta(days=1)
            nd = nd.isoformat()
            nx_ap = []
            for a in appointments or []:
                if _cairo_date(a.get("start")) != nd: continue
                if str(a.get("status_en") or "").upper() in SKIP_ST: continue
                if str((a.get("doctor") or {}).get("name") or "").strip().lower() in ("follow up",): continue
                pid_ = str((a.get("patient") or {}).get("id") or ""); t_ = _audN(a.get("type"))
                if not pid_ or t_ in IGN or not AMAP.get(t_): continue
                nx_ap.append((pid_, AMAP.get(t_), a))
            nx_p = {p_ for p_, _, _ in nx_ap}
            nsteps = defaultdict(list)
            for x in rows:
                p_ = str((x.get("patient") or {}).get("id") or "")
                if p_ in nx_p: nsteps[p_].append(x)
            seen_nx = set()
            for p_, names, a in sorted(nx_ap, key=lambda z: str(z[2].get("start") or "")):
                k_ = (p_, tuple(sorted(names)))
                if k_ in seen_nx: continue
                seen_nx.add(k_)
                plans = [x for x in nsteps[p_] if _audN(x.get("name")) in names and _step_kind(x.get("status"), has_done) == "plan"]
                if plans and not all(_cairo_date(x.get("createdAt")) == d_to for x in plans):
                    continue                               # عنده باقة من قبل → مش محتاج حاجة
                if p_ in kashf_day[nd]:
                    continue                               # كشف جديد بكره → الباقة تتطلب بعد ما الكشف يتعمل
                ev = p_ in ev_today
                expect.append({"id": "nx:" + str(a.get("id")), "d": nd, "pid": p_, "p": _pname(a.get("patient")),
                               "dr": ((a.get("doctor") or {}).get("name") or "").strip(), "s": (a.get("type") or "").strip(),
                               "b": ((a.get("branch") or {}).get("name") or ""), "pd": 0, "net": 0, "rem": 0, "np": 1, "nx": 1,
                               "ok": 1 if (plans or ev) else 0, "pkg": 1 if plans else 0, "ev": 1 if ev else 0,
                               "t": a.get("start"), "ph": ((a.get("patient") or {}).get("phoneNumber") or "")})
        except Exception as e:
            print(f"[{ts()}] ⚠️ next-day no-package: {str(e)[:150]}")
        if virt:
            saved = dict(REM_)
            rows2 = [dict(x, status="COMPLETED", end=now.isoformat()) if x.get("id") in virt else x for x in rows]
            pay2, _ = _cover_unpaid(rows2, has_done)
            vrem = {i: REM_.get(i) for i in virt if pay2.get(i) == "unpaid"}
            REM_.clear(); REM_.update(saved)
            left_cap = {}
            for i, r_ in vrem.items():
                p_, a = virt[i]
                x = next(y for y in rows if y.get("id") == i)
                pd_, net_, rem_ = r_
                if inv_rem is not None:
                    cap = left_cap.setdefault(p_, float(inv_rem.get(p_) or 0))
                    rem_ = min(rem_, cap); left_cap[p_] = cap - rem_
                if rem_ < 20: continue
                expect.append({"id": "v:" + str(i), "d": d_to, "pid": p_, "p": _pname(x.get("patient")),
                               "dr": ((a.get("doctor") or {}).get("name") or "").strip(), "s": (x.get("name") or "").strip(),
                               "b": ((a.get("branch") or {}).get("name") or ((x.get("branch") or {}).get("name") or "")),
                               "pd": pd_, "net": net_, "rem": round(rem_, 2), "v": 1, "ph": ((x.get("patient") or {}).get("phoneNumber") or "")})
        print(f"[{ts()}] 💸 جايين النهارده: {len(virt)} محسوب لهم جلسة النهارده · {sum(1 for r in expect if r.get('np'))} مالهمش باقة للخدمة")
    except Exception as e:
        print(f"[{ts()}] ⚠️ جلسة النهارده المتوقعة: {str(e)[:150]}")
    # 🧾 خدمة اتعملت من غير فاتورة (آخر 30 يوم): مواعيد حضرها (Completed/Checked In/In Progress) لخدمة معينة
    #   أكتر من خطوات نفس الخدمة (المكتملة في نفس الفترة + الـ Planned اللي لسه ما اتقفلتش) → الزيادة = من غير فاتورة
    noinv = []
    try:
        AMAP, IGN = _svc_map()
        w_from = _cairo_date((now - timedelta(days=30)).isoformat())
        CAME = {"COMPLETED", "CHECKED", "CHECKEDIN", "IN_PROGRESS", "INPROGRESS"}
        LIVE = {"OPEN", "CONFIRMED", "CHECKED", "CHECKEDIN", "IN_PROGRESS", "INPROGRESS", "DELAYED"}
        came = defaultdict(list); nxt = {}
        for a in appointments or []:
            dd = _cairo_date(a.get("start")); st_ = str(a.get("status_en") or "").upper()
            pid_ = str((a.get("patient") or {}).get("id") or "")
            if not pid_ or str((a.get("doctor") or {}).get("name") or "").strip().lower() == "follow up": continue
            if dd and dd > d_to and st_ in LIVE and (pid_ not in nxt or str(a.get("start")) < str(nxt[pid_].get("start"))):
                nxt[pid_] = a
            t_ = _audN(a.get("type"))
            if not dd or dd < w_from or dd > d_to or st_ not in CAME or t_ in IGN or t_ not in AMAP: continue
            came[(pid_, frozenset(AMAP[t_]))].append(a)
        st_by = defaultdict(list)
        pids = {k[0] for k in came}
        for x in rows:
            p_ = str((x.get("patient") or {}).get("id") or "")
            if p_ in pids: st_by[p_].append(x)
        for (p_, names), aps in came.items():
            mine = [x for x in st_by[p_] if _audN(x.get("name")) in names]
            kinds = [(_step_kind(x.get("status"), has_done), _cairo_date(x.get("end") or x.get("createdAt"))) for x in mine]
            have = sum(1 for k, d in kinds if k == "plan" or (k == "done" and d and d >= w_from))
            miss = len(aps) - have
            if miss <= 0: continue
            for a in sorted(aps, key=lambda a: str(a.get("start")))[-miss:]:
                n_ = nxt.get(p_)
                noinv.append({"id": str(a.get("id")), "d": _cairo_date(a.get("start")), "time": str(a.get("start") or ""), "pid": p_,
                              "p": _pname(a.get("patient")), "dr": ((a.get("doctor") or {}).get("name") or "").strip(),
                              "s": (a.get("type") or "").strip(), "b": ((a.get("branch") or {}).get("name") or ""),
                              "st": str(a.get("status_en") or ""), "ph": ((a.get("patient") or {}).get("phoneNumber") or ""),
                              "next": (str(n_.get("start")) if n_ else ""), "next_t": ((n_.get("type") or "") if n_ else "")})
        print(f"[{ts()}] 🧾 خدمات من غير فاتورة (30 يوم): {len(noinv)}")
    except Exception as e:
        print(f"[{ts()}] ⚠️ خدمات من غير فاتورة: {str(e)[:150]}")
    # 👤 مين عمل إيه النهارده على Medicolize (لكل مريض): حجز ميعاد · تعديل ميعاد (تأكيد/حالة) · قفل خطوة · دفع — عشان الإنجاز يتحسب للي عملت فعلاً
    acts = defaultdict(list)
    try:
        for a in appointments or []:
            pid_ = str((a.get("patient") or {}).get("id") or "")
            if not pid_: continue
            if a.get("by") and _cairo_date(a.get("createdAt")) == d_to:
                acts[pid_].append([str(a.get("createdAt")), "book", a["by"]])
            if a.get("ub") and _cairo_date(a.get("upd")) == d_to:
                acts[pid_].append([str(a.get("upd")), "upd", a["ub"]])
        for x in rows:
            ub = ((x.get("updatedBy") or x.get("lastUpdatedBy") or {}) if isinstance(x.get("updatedBy") or x.get("lastUpdatedBy"), dict) else {}).get("name")
            if ub and _cairo_date(x.get("updatedAt")) == d_to:
                acts[str((x.get("patient") or {}).get("id") or "")].append([str(x.get("updatedAt")), "step", ub])
        me_ = gql_dec(await gql_call(page, cookie_str, extra_headers, "{me{branches{id name}}}", {}), "me") or {}
        PQ = ("query P($branchId:ID,$orderBy:String!,$skip:Int!,$take:Int!,$rangeDate:[DateTime!]!)"
              "{payments(branchId:$branchId,orderBy:$orderBy,skip:$skip,take:$take,rangeDate:$rangeDate){id createdAt createdBy{name} patient{id}}}")
        prng = [(now - timedelta(days=1)).strftime("%Y-%m-%dT00:00:00.000Z"), (now + timedelta(days=1)).strftime("%Y-%m-%dT23:59:59.999Z")]
        for b in me_.get("branches") or []:
            lst = gql_dec(await gql_call(page, cookie_str, extra_headers, PQ, {"branchId": b["id"], "orderBy": "createdAt-desc", "skip": 0, "take": 500, "rangeDate": prng}), "payments") or []
            for y in lst:
                by_ = ((y.get("createdBy") or {}) or {}).get("name"); pid_ = str((y.get("patient") or {}).get("id") or "")
                if by_ and pid_ and _cairo_date(y.get("createdAt")) == d_to:
                    acts[pid_].append([str(y.get("createdAt")), "pay", by_])
        print(f"[{ts()}] 👤 مين عمل إيه النهارده: {sum(len(v) for v in acts.values())} حاجة لـ {len(acts)} مريض")
    except Exception as e:
        print(f"[{ts()}] ⚠️ acts: {str(e)[:150]}")
    # 💸 اتحصّل النهارده من فلوس الجلسات المستهلكة (خدمات قبل النهارده): لقطة أول اليوم (آخر سحب امبارح) − اللي لسه عليه دلوقتي
    debt_base, col_today = {"date": d_to, "ids": {}}, []
    try:
        prev_ = json.load(open("data/audit.json", encoding="utf-8")) if os.path.exists("data/audit.json") else {}
        pb_ = prev_.get("debt_base") or {}
        if pb_.get("date") == d_to:
            debt_base["ids"] = dict(pb_.get("ids") or {})
        else:   # أول سحب في اليوم: اللي كان عليه في آخر سحب امبارح
            for r_ in prev_.get("debts") or []:
                if r_.get("id") and (r_.get("d") or "") < d_to and (r_.get("rem") or 0) > 0:
                    debt_base["ids"][r_["id"]] = [r_["rem"], r_.get("pid") or "", r_.get("p") or "", r_.get("b") or "", r_.get("d") or ""]
        cur_ = {r_["id"]: r_ for r_ in debts if r_.get("id")}
        for i_, r_ in cur_.items():   # خدمة قديمة ظهرت دلوقتي بس (سحب فات) → تدخل اللقطة بمبلغها الحالي
            if (r_.get("d") or "") < d_to and (r_.get("rem") or 0) > 0 and i_ not in debt_base["ids"]:
                debt_base["ids"][i_] = [r_["rem"], r_.get("pid") or "", r_.get("p") or "", r_.get("b") or "", r_.get("d") or ""]
        by_p = {}
        for i_, v_ in debt_base["ids"].items():
            v_ = (list(v_) + ["", "", "", ""])[:5] if isinstance(v_, list) else [v_, "", "", "", ""]
            got = round(float(v_[0] or 0) - float((cur_.get(i_) or {}).get("rem") or 0), 2)
            if got < 1:
                continue
            x_ = {"pid": v_[1], "p": v_[2], "b": v_[3], "d": v_[4]}
            o_ = by_p.setdefault(x_.get("pid") or i_, {"pid": x_.get("pid") or "", "p": x_.get("p") or "", "b": x_.get("b") or "", "amt": 0, "n": 0, "old": x_.get("d") or ""})
            o_["amt"] = round(o_["amt"] + got, 2); o_["n"] += 1
            if (x_.get("d") or "") and (x_.get("d") or "") < o_["old"]: o_["old"] = x_["d"]
        col_today = sorted(by_p.values(), key=lambda o: -o["amt"])
        print(f"[{ts()}] 💸 اتحصّل النهارده من الجلسات المستهلكة: {len(col_today)} مريض")
    except Exception as e:
        print(f"[{ts()}] ⚠️ col_today: {str(e)[:150]}")
    out = {"last_updated": now.isoformat(), "from": d_from, "to": d_to, "lookback_days": STEPS_LOOKBACK, "acts": dict(acts),
           "statuses": dict(statuses), "appts": appts, "steps": steps, "pkst": pkst, "debts": debts, "debt_base": debt_base, "col_today": col_today, "expect": expect, "noinv": noinv, "arr": arr,
           "catalog": {"appt_types": dict(appt_types), "step_names": dict(step_names)}}
    os.makedirs("data", exist_ok=True)
    with open("data/audit.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
    print(f"[{ts()}] ✅ audit.json: {len(appts)} مواعيد Completed · {len(steps)} خطوة · "
          f"{sum(s_['u'] for s_ in steps)} مش مدفوعة · {n_cov} متغطية من الباقة · معامل الـ Total ÷{n_rem:g} · خصم الخطوة: {'آه' if op_fields else 'مش متاح'} · من {len(rows)} خطوة سنة · حالات: {dict(statuses)}")
    return out

async def fetch_all_appointments(cookie_str, page, extra_headers=None):
    ts         = lambda: datetime.now().strftime("%H:%M:%S")
    range_date = build_date_range()
    all_appts  = []
    skip, take, page_num = 0, 100, 1
    print(f"[{ts()}] Fetching appointments...")
    async def _fetch_page(payload, headers):
        result = await page.evaluate("""
            async (args) => {
                try {
                    const res = await fetch(args.url, {
                        method: 'POST', credentials: 'include',
                        headers: args.headers, body: JSON.stringify(args.payload)
                    });
                    return { ok: true, text: await res.text(), status: res.status };
                } catch(e) { return { ok: false, error: e.message }; }
            }
        """, {"url": API_URL, "payload": payload, "headers": headers})
        if not result.get("ok"):
            print(f"[{ts()}] Error: {result.get('error')}"); return None
        try: data = json.loads(result["text"])
        except Exception: print(f"[{ts()}] Parse error"); return None
        if isinstance(data, dict) and data.get("errors"):
            print(f"[{ts()}] GQL error (HTTP {result.get('status')}): {json.dumps(data['errors'], ensure_ascii=False)[:400]}"); return None
        raw = []
        if isinstance(data, dict) and "data" in data:
            inner = data["data"]
            if isinstance(inner, list): raw = inner
            elif isinstance(inner, dict): raw = inner.get("createdAppointments") or []
        elif isinstance(data, list): raw = data
        if not raw:
            print(f"[{ts()}] No data — HTTP {result.get('status')}: {str(result.get('text'))[:400]}"); return None
        batch = parse_flat_array(raw)
        if not batch:
            batch = [x for x in raw if isinstance(x, dict) and 'id' in x and 'start' in x]
        return batch
    while True:
        payload = {
            "operationName": "CREATED_APPOINTMENTS",
            "variables": {"skip": skip, "take": take, "orderBy": "start-desc",
                          "searchTerm": "", "rangeDate": range_date,
                          "filters": {"rangeDateKey": "start"}},
            "query": gql_query_with_note(),
        }
        headers = {
            "Content-Type": "application/json",
            "Origin":  "https://my.medicolize.com",
            "Referer": "https://my.medicolize.com/",
            "Cookie":  cookie_str,
        }
        headers.update(extra_headers or {})
        batch = None
        for _try in range(3):   # 🔁 لو صفحة فشلت: استنى وأعيدها (3 مرات) بدل ما السحب يقف ناقص
            batch = await _fetch_page(payload, headers)
            if batch: break
            if _try < 2: print(f"[{ts()}] 🔁 إعادة الصفحة {page_num}"); await asyncio.sleep(3)
        if not batch: print(f"[{ts()}] Empty batch"); break
        all_appts.extend(batch)
        print(f"[{ts()}] Page {page_num}: {len(batch)} (total: {len(all_appts)})")
        if len(batch) < take: break
        skip += take; page_num += 1   # ⚡ من غير استنى بين الصفحات (اتجرب على 23000 ميعاد: نفس النتيجة و1 دقيقة بدل 3)
        if len(all_appts) >= 23000: break
    print(f"[{ts()}] Total: {len(all_appts)}")
    return all_appts

async def fetch_speed_test(cookie_str, page, extra_headers=None, pages=20):
    """🧪 تجربة سرعة السحب بس (FETCH_TEST=1): مفيش ملفات بتتكتب. بنقارن:
    (1) زي دلوقتي: صفحة 100 + استنى نص ثانية · (2) صفحة 100 من غير استنى · (3) صفحة 500 · (4) 4 صفحات مع بعض
    وبنتأكد إن نفس المواعيد رجعت في كل طريقة."""
    import time as _t
    range_date = build_date_range()
    headers = {"Content-Type": "application/json", "Origin": "https://my.medicolize.com", "Referer": "https://my.medicolize.com/", "Cookie": cookie_str}
    headers.update(extra_headers or {})
    async def one(skip, take):
        payload = {"operationName": "CREATED_APPOINTMENTS",
                   "variables": {"skip": skip, "take": take, "orderBy": "start-desc", "searchTerm": "", "rangeDate": range_date, "filters": {"rangeDateKey": "start"}},
                   "query": gql_query_with_note()}
        r = await page.evaluate("""async (a) => { try { const res = await fetch(a.url, {method:'POST', credentials:'include', headers:a.headers, body: JSON.stringify(a.payload)});
                                   return {ok:true, status:res.status, text: await res.text()}; } catch(e) { return {ok:false, error:e.message}; } }""",
                                {"url": API_URL, "payload": payload, "headers": headers})
        if not r.get("ok"): return None, "net " + str(r.get("error"))[:80]
        try: d = json.loads(r["text"])
        except Exception: return None, "parse HTTP %s" % r.get("status")
        if isinstance(d, dict) and d.get("errors"): return None, "gql HTTP %s %s" % (r.get("status"), json.dumps(d["errors"], ensure_ascii=False)[:150])
        raw = []
        if isinstance(d, dict) and "data" in d:
            inner = d["data"]
            raw = inner if isinstance(inner, list) else ((inner or {}).get("createdAppointments") or [])
        elif isinstance(d, list):
            raw = d
        b = parse_flat_array(raw) or [x for x in raw if isinstance(x, dict) and "id" in x]
        return [x.get("id") for x in b], ""
    N = pages * 100
    res = {}
    t0 = _t.time(); ids = []
    for i in range(pages):
        b, e = await one(i * 100, 100)
        if e: print("   (1) error:", e); break
        ids += b; await asyncio.sleep(0.5)
    res["1_now"] = (_t.time() - t0, ids)
    t0 = _t.time(); ids = []
    for i in range(pages):
        b, e = await one(i * 100, 100)
        if e: print("   (2) error:", e); break
        ids += b
    res["2_nosleep"] = (_t.time() - t0, ids)
    t0 = _t.time(); ids = []
    for i in range(0, N, 500):
        b, e = await one(i, 500)
        if e: print("   (3) error:", e); break
        ids += b
    res["3_take500"] = (_t.time() - t0, ids)
    t0 = _t.time(); ids = []; errs = 0
    for k in range(0, pages, 4):
        rs = await asyncio.gather(*(one(i * 100, 100) for i in range(k, min(k + 4, pages))))
        for b, e in rs:
            if e: errs += 1; print("   (4) error:", e)
            else: ids += b
    res["4_parallel4"] = (_t.time() - t0, ids)
    base = res["1_now"][1]
    print(f"\n🧪 FETCH SPEED TEST — {pages} صفحة ({N} ميعاد):")
    for k, (sec, ids_) in res.items():
        same = sorted(ids_) == sorted(base)
        print(f"   {k}: {sec:.1f} ث · {len(ids_)} ميعاد · نفس المواعيد: {'✅' if same else '❌'} · متوقع للـ 23000: {sec * 230 / pages:.0f} ث")

def analyze(appointments):
    by_doctor  = defaultdict(list)
    by_branch  = defaultdict(list)
    by_date    = defaultdict(lambda: defaultdict(list))
    by_type    = defaultdict(int)
    by_status  = defaultdict(int)

    today_str = (datetime.now(timezone.utc) + timedelta(hours=2) - timedelta(hours=2)).strftime("%Y-%m-%d")   # بتوقيت مصر − ساعتين: يوم الشغل بيخلص 2 الفجر (زي alerts.DAY_CUTOFF_H)
    today_appointments = []
    # الملحوظات بتتنشر للمواعيد القريبة بس (من أسبوع فات لحد أسبوعين جايين)
    note_from = (datetime.now(timezone.utc) + timedelta(hours=2) - timedelta(days=NOTE_PAST_DAYS)).strftime("%Y-%m-%d")
    note_to = (datetime.now(timezone.utc) + timedelta(hours=2) + timedelta(days=NOTE_NEXT_DAYS)).strftime("%Y-%m-%d")

    for a in appointments:
        if not isinstance(a, dict): continue
        doc    = (a.get("doctor") or {}).get("name") or "غير محدد"
        branch = (a.get("branch") or {}).get("name") or "غير محدد"
        start  = str(a.get("start") or "")[:10]
        atype  = str(a.get("type")   or "غير محدد")
        status = str(a.get("status") or "غير محدد")
        pat    = a.get("patient") or {}
        name   = f"{pat.get('firstName') or ''} {pat.get('lastName') or ''}".strip()

        entry = {
            "id":      a.get("id"),
            "start":   a.get("start"),
            "end":     a.get("end"),
            "status":  status,
            "type":    atype,
            "doctor":  doc,
            "branch":  branch,
            "patient": name,
            "phone":   pat.get("phoneNumber") or "",
        }
        if a.get("note") and note_from <= start <= note_to:
            entry["note"] = a["note"]
        if a.get("reason") and note_from <= start <= note_to:
            entry["reason"] = a["reason"]

        by_doctor[doc].append(entry)
        by_branch[branch].append(entry)
        if start:
            by_date[start][doc].append(entry)
        by_type[atype]   += 1
        by_status[status] += 1

        if start == today_str:
            today_appointments.append(entry)

    by_date_output = {}
    for date, doc_map in sorted(by_date.items(), reverse=True)[:90]:
        by_date_output[date] = {
            "total":   sum(len(v) for v in doc_map.values()),
            "doctors": {doc: len(appts) for doc, appts in doc_map.items()}
        }

    return {
        "by_doctor": {
            d: {"total": len(v), "appointments": v[:300]}
            for d, v in sorted(by_doctor.items())
        },
        "by_branch": {
            b: {"total": len(v), "appointments": v[:300]}
            for b, v in sorted(by_branch.items())
        },
        "by_date":        by_date_output,
        "by_type":        dict(sorted(by_type.items(), key=lambda x: -x[1])),
        "by_status":      dict(sorted(by_status.items(), key=lambda x: -x[1])),
        "today_date":     today_str,
        "today_appointments": today_appointments,
    }

AUTH_CTX = {}

async def audit_range(page, cookie_str, extra_headers, appointments, f, t):
    """📅 مراجعة كومبليت لفترة قديمة (بيتطلب من تاب المراجعة) → data/audit_range.json
    المواعيد Completed في الفترة + الخطوات اللي اتقفلت فيها (بتاريخ القفل — مهما كانت الباقة اتفتحت امتى) + Planned اتعملت فيها"""
    ts = lambda: datetime.now().strftime("%H:%M:%S")
    appts = []
    for a in appointments or []:
        if str(a.get("status_en") or "").upper() != "COMPLETED" and a.get("status") != "Completed":
            continue
        dd = _cairo_date(a.get("start"))
        if not dd or dd < f or dd > t:
            continue
        appts.append({"d": dd, "pid": str((a.get("patient") or {}).get("id") or ""), "p": _pname(a.get("patient")),
                      "dr": ((a.get("doctor") or {}).get("name") or "").strip(), "s": (a.get("type") or "").strip(),
                      "b": ((a.get("branch") or {}).get("name") or "")})
    f0 = (datetime.fromisoformat(f) - timedelta(days=1)).strftime("%Y-%m-%dT00:00:00.000Z")
    t0 = (datetime.fromisoformat(t) + timedelta(days=1)).strftime("%Y-%m-%dT23:59:59.999Z")
    q = STEPS_Q % ""
    q_end = q.replace("$rangeDate:[DateTime!]!)", "$rangeDate:[DateTime!]!,$filters:Filter)", 1).replace("rangeDate:$rangeDate)", "rangeDate:$rangeDate filters:$filters)", 1)
    rows, ids = [], set()
    for qq, extra in ((q_end, {"filters": {"rangeDateKey": "end"}}), (q, {})):
        skip = 0
        while True:
            d = await gql_call(page, cookie_str, extra_headers, qq, {"orderBy": "createdAt", "skip": skip, "take": 500, "rangeDate": [f0, t0], **extra})
            lst = gql_dec(d, "createdOperationSteps") or []
            for x in lst:
                if isinstance(x, dict) and x.get("id") not in ids:
                    rows.append(x); ids.add(x.get("id"))
            if len(lst) < 500 or skip > 80000:
                break
            skip += 500
            await asyncio.sleep(0.2)
    steps = []
    for x in rows:
        dd = _cairo_date(x.get("end") or x.get("createdAt"))
        if not dd or dd < f or dd > t:
            continue
        steps.append({"d": dd, "pid": str((x.get("patient") or {}).get("id") or ""), "p": _pname(x.get("patient")),
                      "dr": ((x.get("doctor") or {}).get("name") or "").strip(), "s": (x.get("name") or "").strip(),
                      "b": ((x.get("branch") or {}).get("name") or ""), "st": str(x.get("status") or ""), "u": 0, "c": 0})
    statuses = collections.Counter(s_["st"] for s_ in steps)
    out = {"last_updated": datetime.now(timezone.utc).isoformat(), "req": f + "," + t, "from": f, "to": t,
           "statuses": dict(statuses), "appts": appts, "steps": steps}
    os.makedirs("data", exist_ok=True)
    with open("data/audit_range.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
    print(f"[{ts()}] ✅ audit_range.json {f} → {t}: {len(appts)} موعد Completed · {len(steps)} خطوة")


async def main():
    print("=" * 55)
    print("   BODYFIX — Medicolize Sync")
    print(f"   Time: {datetime.now():%Y-%m-%d %H:%M:%S}")
    print("=" * 55)
    if not USERNAME or not PASSWORD:
        raise ValueError("Secrets not set")

    async with async_playwright() as pw:
        _args = ["--no-sandbox","--disable-setuid-sandbox","--disable-dev-shm-usage","--disable-gpu"]
        try:   # Chrome متسطّب جاهز على GitHub — بيوفّر 4 دقايق تسطيب Chromium في كل سحب
            browser = await pw.chromium.launch(channel="chrome", headless=HEADLESS, args=_args)
        except Exception:
            browser = await pw.chromium.launch(headless=HEADLESS, args=_args)
        async def _attempt(use_state):
            ctx = await browser.new_context(
                viewport={"width": 1400, "height": 900},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                storage_state=SESSION_FILE if use_state else None,
            )
            pg = await ctx.new_page()
            cookie_str, auth_headers = await do_login(ctx, pg)
            await load_type_names(pg, cookie_str, auth_headers)
            try:
                await detect_note_field(pg, cookie_str, auth_headers)
            except Exception as e:
                print(f"   ⚠️ note field: {e}")
            if os.environ.get("CONF_PROBE") == "1":   # 🔎 فحص تأكيد المواعيد من سجل المكالمات — قراية بس، مفيش ملفات
                import conf_probe
                conf_probe.run(await fetch_all_appointments(cookie_str, pg, auth_headers))
                raise SystemExit(0)
            if os.environ.get("HIST_PROBE") == "1":   # 🔎 فحص تاريخ تغيير حالة الميعاد — أسامي حقول بس
                import hist_probe
                await hist_probe.run(gql_call, pg, cookie_str, auth_headers, await fetch_all_appointments(cookie_str, pg, auth_headers))
                raise SystemExit(0)
            if os.environ.get("FETCH_TEST") == "1":   # 🧪 تجربة سرعة بس — مفيش ملفات
                await fetch_speed_test(cookie_str, pg, auth_headers, int(os.environ.get("FETCH_TEST_PAGES", "20")))
                raise SystemExit(0)
            appts = await fetch_all_appointments(cookie_str, pg, auth_headers)
            AUTH_CTX.update(cookie=cookie_str, headers=auth_headers)
            return ctx, pg, appts
        try:
            use_state = os.path.exists(SESSION_FILE)
            context, page, appointments = await _attempt(use_state)
            if not appointments and use_state:
                print("   ♻️ الجلسة المحفوظة خلصت — دخول جديد بكود")
                await context.close()
                os.remove(SESSION_FILE)
                context, page, appointments = await _attempt(False)
            if appointments:
                os.makedirs(os.path.dirname(SESSION_FILE), exist_ok=True)
                await context.storage_state(path=SESSION_FILE)
                print("   💾 Session saved for next run")
            rng_req = os.environ.get("AUDIT_RANGE", "").strip()
            if rng_req and appointments:   # 📅 سحب مراجعة فترة قديمة بس (من تاب المراجعة) — مش السحب العادي
                f_, t_ = [x.strip() for x in rng_req.split(",")][:2]
                await audit_range(page, AUTH_CTX.get("cookie", ""), AUTH_CTX.get("headers"), appointments, f_, t_)
                return
            if not appointments:
                # ما نكتبش ملفات فاضية فوق الداتا السليمة — نخلي الـ run يفشل باللون الأحمر
                raise RuntimeError("Medicolize رجع 0 مواعيد — غالبًا اللوجين فشل أو الـ API اتغير")
            analysis     = analyze(appointments)
            now_str      = datetime.now(timezone.utc).isoformat()

            os.makedirs("data", exist_ok=True)

            # ── تحديث doc_map.json ──────────────────────────────
            doc_map = load_doc_map()
            med_doctors = list(analysis["by_doctor"].keys())
            updated = update_doc_map(med_doctors, doc_map)
            if updated or not os.path.exists("doc_map.json"):
                save_doc_map(doc_map)
                print(f"   ✅ doc_map.json updated ({len(doc_map)} entries)")
            else:
                save_doc_map(doc_map)  # نحفظ دايما عشان data/ يتحدث
                print(f"   ✅ doc_map.json saved ({len(doc_map)} entries)")

            with open("appointments.json", "w", encoding="utf-8") as f:
                json.dump({
                    "last_updated": now_str,
                    "total": len(appointments),
                    "appointments": [{**{k: v for k, v in a.items() if k not in ("note", "cancel_at", "by", "reason", "ub", "upd")}, "patient": {k: v for k, v in (a.get("patient") or {}).items() if k not in ("birthDate", "pnote", "pupd")}} for a in appointments[:500]],   # تاريخ الميلاد ما يتنشرش
                    "analysis": analysis
                }, f, ensure_ascii=False, indent=2)

            with open("summary.json", "w", encoding="utf-8") as f:
                json.dump({
                    "last_updated":       now_str,
                    "total":              len(appointments),
                    "doctors":            list(analysis["by_doctor"].keys()),
                    "branches":           list(analysis["by_branch"].keys()),
                    "by_type":            analysis["by_type"],
                    "by_status":          analysis["by_status"],
                    "by_date":            analysis["by_date"],
                    "doctor_totals":      {d: v["total"] for d, v in analysis["by_doctor"].items()},
                    "today_date":         analysis["today_date"],
                    "today_appointments": analysis["today_appointments"],
                    "doc_map":            doc_map,  # ← بنضيف الـ map هنا كمان
                }, f, ensure_ascii=False, indent=2)

            # ── الباقات وجهة التحويل من الفواتير (لو فشلت ما توقفش المزامنة) ──
            packages = load_packages()
            try:
                packages = await sync_invoices(page, AUTH_CTX.get("cookie", ""), AUTH_CTX.get("headers"))
            except Exception as e:
                print(f"   ⚠️ invoices/packages failed: {e}")
            try:
                packages = await probe_invoice_fields(page, AUTH_CTX.get("cookie", ""), AUTH_CTX.get("headers"), packages)
            except Exception as e:
                print(f"   ⚠️ invoice probe failed: {e}")
            try:
                await sync_steps(page, AUTH_CTX.get("cookie", ""), AUTH_CTX.get("headers"), appointments, packages)
            except Exception as e:
                print(f"   ⚠️ steps sync failed: {e}")

            # ── تنبيهات اللوحة الرئيسية (محسوبة على التاريخ كله) ──
            try:
                from alerts import build_alerts
                alerts = build_alerts(appointments, packages=packages)
                alerts["last_updated"] = now_str
                with open("alerts.json", "w", encoding="utf-8") as f:
                    json.dump(alerts, f, ensure_ascii=False, separators=(",", ":"))
                print(f"   ✅ alerts.json: {len(alerts['dropped'])} dropped regular patients")
                try:
                    write_digest_ctx(appointments, analysis["today_date"])
                except Exception as e:
                    print(f"   ⚠️ digest ctx failed: {e}")
            except Exception as e:  # التنبيهات ما توقفش المزامنة
                print(f"   ⚠️ alerts failed: {e}")

            import shutil
            shutil.copy("appointments.json", "data/appointments.json") if os.path.exists("appointments.json") else None
            shutil.copy("summary.json", "data/summary.json") if os.path.exists("summary.json") else None

            print(f"\n✅ Done! {len(appointments)} appointments")
            print(f"   Today: {len(analysis['today_appointments'])} appointments on {analysis['today_date']}")
            print(f"   Doctors:  {list(analysis['by_doctor'].keys())[:8]}")
            print(f"   Branches: {list(analysis['by_branch'].keys())}")

        except Exception as e:
            print(f"\n❌ Error: {e}")
            import traceback; traceback.print_exc()
            raise
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(main())
