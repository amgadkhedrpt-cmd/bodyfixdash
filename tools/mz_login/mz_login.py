# 🔑 تجديد جلسة Medicolize من لابتوب (Windows) — أمجد بيدخل بنفسه ويعدّي فحص Cloudflare، ومفيش أي تحايل.
# الجلسة (مش الباسورد) بتتشفّر لمفتاح القناة (نفس prl_seal) وتتنسخ، وبتتلصق في workflow «mz_session» على GitHub.
# مفيش حاجة بتتحفظ على اللابتوب ولا بتتبعت في أي حتة تانية.
import base64, gzip, json, os, subprocess, sys, time, urllib.request, webbrowser
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from playwright.sync_api import sync_playwright

SITE = "https://my.medicolize.com"
GH = "https://github.com/amgadkhedrpt-cmd/bodyfixdash/actions/workflows/mz_session.yml"
CHP = "VFa8ES7uBzu8P60yjmjed8bTQnUCw26MuYR9NWNcrmY="   # المفتاح العام للقناة (نفس tools/prl_seal.py)
b64e = lambda b: base64.b64encode(b).decode()
raw = lambda k: k.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def seal(obj):
    e = X25519PrivateKey.generate()
    sh = e.exchange(X25519PublicKey.from_public_bytes(base64.b64decode(CHP)))
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"bodyfix-prl", info=b"cmd").derive(sh)
    iv = os.urandom(12)
    ct = AESGCM(key).encrypt(iv, gzip.compress(json.dumps(obj).encode()), None)
    return {"epk": b64e(raw(e.public_key())), "iv": b64e(iv), "ct": b64e(ct)}


PORT = 9333
PROF = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "bodyfix_login", "profile")


def find_browser():
    pf, pfx, la = (os.environ.get(k, "") for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"))
    for c in (rf"{pf}\Google\Chrome\Application\chrome.exe", rf"{pfx}\Google\Chrome\Application\chrome.exe",
              rf"{la}\Google\Chrome\Application\chrome.exe", rf"{pfx}\Microsoft\Edge\Application\msedge.exe",
              rf"{pf}\Microsoft\Edge\Application\msedge.exe"):
        if c and os.path.exists(c): return c
    return None


def pages():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list", timeout=3) as r:
            return [x.get("url", "") for x in json.loads(r.read()) if x.get("type") == "page"]
    except Exception:
        return None


EXT_URL = "https://raw.githubusercontent.com/amgadkhedrpt-cmd/bodyfixdash/main/tools/mz_ext/"
EXT_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "bodyfix_login", "ext")
# 🔒 بروفايل Chrome منفصل للسحب بس — محدش بيستخدمه للشغل، فمحدش يدوس «خروج» فيه بالغلط ويوقّف الداشبورد (قرار أمجد 21/12)
SYNC_PROF = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "bodyfix_login", "chrome_sync")
MZ_URL = "https://my.medicolize.com/"


def main():
    # Cloudflare بيرفض أي نافذة بيفتحها برنامج — فبنستخدم إضافة صغيرة في الـ Chrome العادي بتاع أمجد:
    # بيدخل بنفسه، ويدوس على الإضافة، فتنسخ الجلسة متشفّرة. الملف ده بس بينزّل الإضافة ويفتح صفحة الإضافات.
    os.makedirs(EXT_DIR, exist_ok=True)
    for f in ("manifest.json", "popup.html", "popup.js"):
        with urllib.request.urlopen(EXT_URL + f + "?t=%d" % time.time(), timeout=30) as r:
            open(os.path.join(EXT_DIR, f), "wb").write(r.read())
    first = not os.path.exists(os.path.join(SYNC_PROF, "bodyfix_ext_ok"))
    if first:
        subprocess.run("clip", input=EXT_DIR.encode("utf-16le"), check=True)
    print("=" * 60)
    print(" BODYFIX - Medicolize  (separate Chrome window: BODYFIX sync)")
    print(" This window is ONLY for the dashboard. Nobody works in it,")
    print(" and NEVER press 'Logout' in it (that stops the dashboard).")
    print("")
    if first:
        print(" FIRST TIME ONLY, in the Chrome page that opens:")
        print("  1) Turn ON 'Developer mode' (top right)")
        print("  2) 'Load unpacked' -> paste (Ctrl+V) in the folder box -> Select Folder")
        print("     (folder: " + EXT_DIR + ")")
        print("  3) Pin it: puzzle icon (top right) -> pin 'BODYFIX - Medicolize'")
        print("")
    print(" EVERY TIME: log in to Medicolize yourself in this window (Remember me),")
    print(" click the BODYFIX icon -> copy -> paste in GitHub -> Run workflow,")
    print(" then just close this window (closing is fine - do NOT log out).")
    print("=" * 60)
    exe = find_browser()
    if exe:
        os.makedirs(SYNC_PROF, exist_ok=True)
        urls = (["chrome://extensions"] if first else []) + [MZ_URL]
        subprocess.Popen([exe, "--user-data-dir=" + SYNC_PROF, "--no-first-run", "--no-default-browser-check", "--new-window"] + urls)
        if first:
            input("\nAfter you add the extension, press Enter here...")
            open(os.path.join(SYNC_PROF, "bodyfix_ext_ok"), "w").write("1")
    else:
        print("!! Chrome not found - install Google Chrome and run this again.")
    return 0


if __name__ == "__main__":
    try:
        rc = main()
    except Exception as e:
        print("!! Error:", type(e).__name__, str(e)[:200]); rc = 1
    input("\nPress Enter to close...")
    sys.exit(rc)
