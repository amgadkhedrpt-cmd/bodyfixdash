"""🧪 فحص تلقائي لكل تعديل (قرار أمجد 24/12 — بعد ما الإيميل الليلي وقف أسبوعين بسبب دالة اتمسحت بالغلط).
1) كل برامج Python بتتقري من غير أخطاء، ومفيش اسم/دالة بيتنادى ومش موجود (pyflakes).
2) الإيميل الليلي بيتعمل كامل (من غير إرسال) ومفيهوش أسامي مرضى ولا لينكات ملفاتهم.
3) مفيش أرقام موبايلات دخلت الكود في التعديل ده.
اللوج: أسامي ملفات وأعداد بس — من غير أي بيانات مرضى."""
import json, os, re, subprocess, sys, glob, py_compile

fails = []
SKIP = (".session", "node_modules", ".git")
pys = [p for p in glob.glob("**/*.py", recursive=True) if not p.startswith(SKIP)]

# 1) Python
for p in pys:
    try:
        py_compile.compile(p, doraise=True)
    except Exception as e:
        fails.append(f"Python مش بيتقري: {p}: {str(e).splitlines()[-1][:160]}")
try:
    r = subprocess.run([sys.executable, "-m", "pyflakes", *pys], capture_output=True, text=True)
    und = [l for l in r.stdout.splitlines() if "undefined name" in l]
    for l in und:
        fails.append("اسم مش موجود: " + l.strip()[:200])
    print(f"Python: {len(pys)} ملف · {len(und)} اسم مش موجود")
except Exception as e:
    fails.append(f"pyflakes: {type(e).__name__}")

# 2) الإيميل الليلي (معاينة من غير إرسال)
if os.environ.get("CI_DIGEST", "1") == "1" and os.path.exists("alerts.json"):
    out = "/tmp/ci_digest.html"
    env = dict(os.environ, DIGEST_FORCE="1", DIGEST_PREVIEW=out)
    for k in ("GMAIL_USER", "GMAIL_APP_PASS"):
        env.pop(k, None)
    try:
        r = subprocess.run([sys.executable, "digest.py"], capture_output=True, text=True, timeout=600, env=env)
        if r.returncode != 0 or not os.path.exists(out):
            tail = [l for l in (r.stderr or "").splitlines() if l.strip()][-1:] or ["—"]
            fails.append("الإيميل الليلي ما اتعملش: " + tail[0][:200])
        else:
            h = open(out, encoding="utf-8").read()
            if len(h) < 3000:
                fails.append(f"الإيميل الليلي قصير بشكل غريب ({len(h)} حرف)")
            if "medicolize.com/patient" in h:
                fails.append("الإيميل الليلي فيه لينكات ملفات مرضى")
            names = set()
            try:
                al = json.load(open("alerts.json", encoding="utf-8"))
                for row in al.get("pt_index") or []:
                    n = re.sub(r"\s+", " ", str(row[0] if row else "")).strip()
                    if len(n.split()) >= 3:
                        names.add(n)
            except Exception:
                pass
            txt = re.sub(r"<[^>]+>", " ", h)
            leak = sum(1 for n in names if n in txt)
            if leak:
                fails.append(f"الإيميل الليلي فيه {leak} اسم مريض")
            print(f"الإيميل الليلي: اتعمل ({len(h)//1024}KB) · أسامي مرضى: {leak}")
    except subprocess.TimeoutExpired:
        fails.append("الإيميل الليلي: أخد أكتر من 10 دقايق")

# 3) موبايلات في الكود الجديد
before = os.environ.get("BEFORE", "")
if before and not re.fullmatch(r"0+", before):
    try:
        d = subprocess.run(["git", "diff", "-U0", before, "HEAD", "--", "*.py", "*.js", "*.html", "*.md", "*.yml", "*.gs"],
                           capture_output=True, text=True).stdout
        cur, hits = "", {}
        for l in d.splitlines():
            if l.startswith("+++ "):
                cur = l[6:]
            elif l.startswith("+") and re.search(r"(?<!\d)01[0125]\d{8}(?!\d)", l):
                hits[cur] = hits.get(cur, 0) + 1
        for f, c in hits.items():
            fails.append(f"رقم موبايل اتضاف في {f} ({c} سطر)")
        print(f"موبايلات في التعديل: {sum(hits.values())}")
    except Exception as e:
        print("diff:", type(e).__name__)

if fails:
    print("\n".join("❌ " + f for f in fails))
    open("/tmp/ci_fails.txt", "w", encoding="utf-8").write("\n".join(fails))
    sys.exit(1)
print("✅ كله تمام")
