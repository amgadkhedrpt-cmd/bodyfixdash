"""🔒 تشفير ملفات بيانات المرضى قبل ما تترفع على الريبو العام (المرحلة 1 — قرار أمجد 23/12).

نفس طريقة المرتبات (fin_sync.py): gzip ← AES-256-GCM، والمفتاح = PBKDF2-SHA256 من SHEET_KEY
(نفس المفتاح اللي على كل جهاز مربوط من «لينك ربط الجهاز»، فالداشبورد بيفك لوحده من غير باسورد جديد).

الاستخدام:
  python pt_seal.py              ← بيشفّر كل الملفات اللي في PT_FILES ويكتبها في data/pt/<اسم>.enc
  python pt_seal.py audit_range  ← ملف واحد بس
  from pt_seal import load_json  ← لأي برنامج: بيقرا الملف العادي لو موجود، وإلا المتشفر

في المرحلة 1 الملفات العادية بتفضل موجودة (احتياطي)، والتشفير ما بيوقفش السحب لو فشل.
اللوج: أسامي ملفات وأحجام بس — من غير أي بيانات.
"""
import base64
import gzip
import hashlib
import json
import os
import sys

# الملف العادي ← اسمه المتشفر في data/pt/
PT_FILES = {
    "alerts.json": "alerts",
    "appointments.json": "appointments",
    "summary.json": "summary",
    "packages.json": "packages",
    "data/audit.json": "audit",
    "data/audit_range.json": "audit_range",
}
OUT_DIR = "data/pt"
ITER = 100000   # المفتاح عشوائي وطويل (مش باسورد بيتكتب) — والمفتاح بيتحسب مرة واحدة لكل سحب


def _key(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, ITER, 32)


def _pw():
    return os.environ.get("SHEET_KEY", "")


def seal_bytes(raw_json_bytes, key, salt):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    iv = os.urandom(12)
    ct = AESGCM(key).encrypt(iv, gzip.compress(raw_json_bytes, 9), None)
    return json.dumps({"v": 1, "kdf": "PBKDF2-SHA256", "iter": ITER, "salt": base64.b64encode(salt).decode(),
                       "iv": base64.b64encode(iv).decode(), "data": base64.b64encode(ct).decode()},
                      separators=(",", ":"))


def open_text(txt, pw=None):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    j = json.loads(txt)
    key = _key(pw or _pw(), base64.b64decode(j["salt"])) if j.get("iter") == ITER else \
        hashlib.pbkdf2_hmac("sha256", (pw or _pw()).encode("utf-8"), base64.b64decode(j["salt"]), j["iter"], 32)
    raw = AESGCM(key).decrypt(base64.b64decode(j["iv"]), base64.b64decode(j["data"]), None)
    return json.loads(gzip.decompress(raw).decode("utf-8"))


def load_json(path, default=None):
    """يقرا ملف بيانات المرضى: العادي لو موجود، وإلا النسخة المتشفرة (محتاج SHEET_KEY)."""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    name = PT_FILES.get(path)
    enc = os.path.join(OUT_DIR, name + ".enc") if name else None
    if enc and os.path.exists(enc) and _pw():
        with open(enc, encoding="utf-8") as f:
            return open_text(f.read())
    return default


def seal_all(only=None):
    pw = _pw()
    if not pw:
        print("🔒 pt_seal: SHEET_KEY مش موجود — ما اتشفرش حاجة (الملفات العادية زي ما هي)")
        return 0
    salt = os.urandom(16)
    key = _key(pw, salt)
    os.makedirs(OUT_DIR, exist_ok=True)
    n = 0
    for src, name in PT_FILES.items():
        if only and name not in only:
            continue
        if not os.path.exists(src):
            continue
        with open(src, "rb") as f:
            raw = f.read()
        try:
            json.loads(raw)
        except Exception:
            print(f"🔒 pt_seal: {src} مش JSON سليم — اتساب")
            continue
        out = os.path.join(OUT_DIR, name + ".enc")
        txt = seal_bytes(raw, key, salt)
        # تأكيد إن النسخة المتشفرة بتتفك صح قبل ما تتكتب
        if open_text(txt, pw) != json.loads(raw):
            print(f"🔒 pt_seal: {src} — فك التجربة ما طابقش، اتساب")
            continue
        with open(out, "w", encoding="utf-8") as f:
            f.write(txt)
        n += 1
        print(f"🔒 pt_seal: {src} {len(raw)//1024}KB → {out} {len(txt)//1024}KB")
    return n


if __name__ == "__main__":
    try:
        seal_all(set(sys.argv[1:]) or None)
    except Exception as e:   # التشفير ما يوقفش السحب في المرحلة 1
        print("🔒 pt_seal: فشل —", type(e).__name__)
