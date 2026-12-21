# 🔑 استلام جلسة Medicolize اللي أمجد دخلها بنفسه من اللابتوب (tools/mz_login) — بعد فحص Cloudflare على صفحة الدخول.
# الصندوق متشفّر لمفتاح القناة (FIN_PASS). بنفكه، نتأكد إن الجلسة شغالة (قراءة بس)، ونحطها في .session/state.json
# والـ workflow بيحفظها في الـ cache اللي sync.yml بيقرا منه. اللوج: نتيجة بس — من غير أي محتوى للجلسة.
import json, os, sys, time
from prl_cmd import open_box
from playwright.sync_api import sync_playwright

SITE = os.environ.get("MEDICOLIZE_URL") or "https://my.medicolize.com"


def main():
    try:
        d = open_box(json.loads(os.environ["MZ_BOX"].strip()))
        st = d["mz_state"]
        assert isinstance(st.get("cookies"), list) and isinstance(st.get("origins"), list)
    except Exception as e:
        print("RESULT: bad box —", type(e).__name__); return 1
    age = int(time.time()) - int(d.get("at") or 0)
    print(f"box ok — {len(st['cookies'])} cookies, {len(st['origins'])} origins, {age // 60} min old")
    os.makedirs(".session", exist_ok=True)
    json.dump(st, open(".session/state.json", "w"))
    with sync_playwright() as p:
        b = None
        for ch in ("chrome", None):
            try:
                b = p.chromium.launch(channel=ch) if ch else p.chromium.launch(); break
            except Exception:
                continue
        ctx = b.new_context(storage_state=".session/state.json")
        pg = ctx.new_page()
        pg.goto(SITE, wait_until="domcontentloaded", timeout=90000)
        try: pg.wait_for_load_state("networkidle", timeout=15000)
        except Exception: pass
        pg.wait_for_timeout(5000)
        ok = "/auth" not in pg.url
        if ok: ctx.storage_state(path=".session/state.json")
        b.close()
    if not ok:
        print("RESULT: session not accepted (still asks to log in)"); return 1
    print("RESULT: ok — session saved"); return 0


if __name__ == "__main__":
    sys.exit(main())
