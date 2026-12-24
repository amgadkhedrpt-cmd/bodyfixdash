"""🔄 data/ver.json = بصمة كل صفحة (الصفحة + ملفات .js اللي جنبها) — self_upd.js بيبص عليه كل 5 دقايق بدل ما يحمّل الصفحة كلها.
بيشتغل لوحده في ci_check.yml مع أي تعديل في الكود (قرار أمجد 24/12)."""
import hashlib, json, glob, os
PAGES = ["index.html", "collect.html", "dev.html"]
js = b"".join(open(f, "rb").read() for f in sorted(glob.glob("*.js")))
out = {p: hashlib.sha1(open(p, "rb").read() + js).hexdigest()[:12] for p in PAGES if os.path.exists(p)}
old = None
try:
    old = json.load(open("data/ver.json"))
except Exception:
    pass
if old != out:
    os.makedirs("data", exist_ok=True)
    json.dump(out, open("data/ver.json", "w"), separators=(",", ":"))
    print("ver.json updated")
else:
    print("ver.json same")
