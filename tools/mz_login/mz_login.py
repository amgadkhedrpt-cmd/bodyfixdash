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


def main():
    # Cloudflare بيرفض أي نافذة بيفتحها برنامج — فبنستخدم إضافة صغيرة في الـ Chrome العادي بتاع أمجد:
    # بيدخل بنفسه، ويدوس على الإضافة، فتنسخ الجلسة متشفّرة. الملف ده بس بينزّل الإضافة ويفتح صفحة الإضافات.
    os.makedirs(EXT_DIR, exist_ok=True)
    for f in ("manifest.json", "popup.html", "popup.js"):
        with urllib.request.urlopen(EXT_URL + f + "?t=%d" % time.time(), timeout=30) as r:
            open(os.path.join(EXT_DIR, f), "wb").write(r.read())
    subprocess.run("clip", input=EXT_DIR.encode("utf-16le"), check=True)
    print("=" * 60)
    print(" BODYFIX - Medicolize (Chrome extension)")
    print(" Extension folder (already copied - just paste):")
    print("   " + EXT_DIR)
    print("")
    print(" FIRST TIME ONLY, in the Chrome page that opens:")
    print("  1) Turn ON 'Developer mode' (top right)")
    print("  2) 'Load unpacked' -> paste (Ctrl+V) in the folder box -> Select Folder")
    print("  3) Pin it: puzzle icon (top right) -> pin 'BODYFIX - Medicolize'")
    print("")
    print(" EVERY TIME: log in to Medicolize yourself (Remember me),")
    print(" click the BODYFIX icon -> copy -> paste in GitHub -> Run workflow")
    print("=" * 60)
    exe = find_browser()
    if exe: subprocess.Popen([exe, "chrome://extensions"])
    return 0


if __name__ == "__main__":
    try:
        rc = main()
    except Exception as e:
        print("!! Error:", type(e).__name__, str(e)[:200]); rc = 1
    input("\nPress Enter to close...")
    sys.exit(rc)
