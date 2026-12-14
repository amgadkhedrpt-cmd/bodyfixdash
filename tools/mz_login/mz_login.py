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


def main():
    print("=" * 60)
    print(" BODYFIX - Medicolize login")
    print(" 1) A normal Chrome window opens on Medicolize.")
    print(" 2) Log in yourself + tick 'Remember me'.")
    print(" 3) Wait here - this window does the rest.")
    print("=" * 60)
    exe = find_browser()
    if not exe:
        print("!! Chrome / Edge not found."); return 1
    os.makedirs(PROF, exist_ok=True)
    # متصفح عادي (مش متحكَّم فيه): أمجد بيدخل بنفسه. الأداة بتبص على عناوين الصفحات بس لحد ما يدخل،
    # وبعدها بس بتتوصل عشان تاخد الجلسة.
    proc = subprocess.Popen([exe, f"--remote-debugging-port={PORT}", f"--user-data-dir={PROF}",
                             "--no-first-run", "--no-default-browser-check", "--new-window", SITE + "/auth/login"])
    t0 = time.time()
    while True:
        if time.time() - t0 > 15 * 60:
            print("!! 15 minutes passed without login."); return 1
        u = pages()
        if u is None and proc.poll() is not None and time.time() - t0 > 20:
            print("!! The browser was closed before login."); return 1
        if u and any("medicolize.com" in x and "/auth" not in x for x in u): break
        time.sleep(2)
    print("Logged in - saving the session...")
    time.sleep(6)
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(f"http://127.0.0.1:{PORT}")
        st = b.contexts[0].storage_state()
        b.close()
    try: proc.terminate()
    except Exception: pass
    st = {"cookies": [c for c in st.get("cookies", []) if "medicolize" in c.get("domain", "")],
          "origins": [o for o in st.get("origins", []) if "medicolize" in o.get("origin", "")]}
    if not st["cookies"] and not st["origins"]:
        print("!! Nothing to save - try again."); return 1
    box = json.dumps({"mz_state": st, "at": int(time.time())})
    s = json.dumps(seal(json.loads(box)), separators=(",", ":"))
    if len(s) > 60000:
        print("!! Session too big (%d). Tell Claude." % len(s)); return 1
    subprocess.run("clip", input=s.encode("ascii"), check=True)
    print("")
    print("OK - copied (encrypted). Now in the GitHub page that opens:")
    print("   Run workflow  ->  paste (Ctrl+V) in the box  ->  Run workflow")
    webbrowser.open(GH)
    return 0


if __name__ == "__main__":
    try:
        rc = main()
    except Exception as e:
        print("!! Error:", type(e).__name__, str(e)[:200]); rc = 1
    input("\nPress Enter to close...")
    sys.exit(rc)
