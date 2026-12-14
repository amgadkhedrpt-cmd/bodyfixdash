# 🔑 تجديد جلسة Medicolize من لابتوب (Windows) — أمجد بيدخل بنفسه ويعدّي فحص Cloudflare، ومفيش أي تحايل.
# الجلسة (مش الباسورد) بتتشفّر لمفتاح القناة (نفس prl_seal) وتتنسخ، وبتتلصق في workflow «mz_session» على GitHub.
# مفيش حاجة بتتحفظ على اللابتوب ولا بتتبعت في أي حتة تانية.
import base64, gzip, json, os, subprocess, sys, time, webbrowser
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


def main():
    print("=" * 60)
    print(" BODYFIX - Medicolize login")
    print(" 1) A browser window will open on Medicolize.")
    print(" 2) Log in yourself + tick 'Remember me'.")
    print(" 3) Wait here - this window does the rest.")
    print("=" * 60)
    with sync_playwright() as p:
        b = None
        for ch in ("chrome", "msedge"):
            try:
                b = p.chromium.launch(channel=ch, headless=False); break
            except Exception:
                continue
        if not b:
            print("!! Could not open Chrome or Edge."); return 1
        ctx = b.new_context(no_viewport=True)
        pg = ctx.new_page()
        pg.goto(SITE + "/auth/login", wait_until="domcontentloaded", timeout=120000)
        t0 = time.time()
        while time.time() - t0 < 15 * 60:
            try:
                u = pg.url
            except Exception:
                print("!! The browser was closed before login."); return 1
            if "medicolize.com" in u and "/auth" not in u: break
            time.sleep(1)
        else:
            print("!! 15 minutes passed without login."); return 1
        print("Logged in - saving the session...")
        pg.wait_for_timeout(6000)
        st = ctx.storage_state()
        b.close()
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
