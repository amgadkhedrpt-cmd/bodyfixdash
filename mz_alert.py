"""🔑 تنبيه انتهاء جلسة Medicolize — إيميل لأمجد مرة واحدة لما الجلسة تخلص، وإيميل تاني لما ترجع.
   fail: السحب فشل والجلسة المحفوظة ما اتقبلتش (اتحوّل لصفحة الدخول) → إيميل «جددها من الكمبيوتر».
   ok:   السحب نجح → لو كان فيه تنبيه مفتوح، إيميل «رجعت تشتغل» ونقفل العلامة.
   العلامة في data/mz_alert.json (وقت بس، من غير أي بيانات)."""
import json, os, sys, smtplib
from datetime import datetime, timezone, timedelta
from email.mime.text import MIMEText

F = "data/mz_alert.json"
WF = "https://github.com/amgadkhedrpt-cmd/bodyfixdash/actions/workflows/mz_session.yml"


def send(subj, body):
    user, pw = os.environ.get("GMAIL_USER", ""), os.environ.get("GMAIL_APP_PASS", "")
    to = os.environ.get("DIGEST_TO", "").strip() or user
    if not (user and pw): print("mz_alert: no mail creds"); return False
    m = MIMEText(body, "plain", "utf-8"); m["Subject"], m["From"], m["To"] = subj, user, to
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
        s.login(user, pw); s.sendmail(user, [to], m.as_string())
    return True


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    try: st = json.load(open(F))
    except Exception: st = {}
    now = datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=2)))
    if mode == "fail":
        if st.get("open"): print("mz_alert: already sent"); return
        ok = send("🔑 جلسة Medicolize خلصت — الداشبورد واقف",
                  "الداشبورد مش قادر يسحب من Medicolize لأن الجلسة خلصت.\n\n"
                  "من كمبيوتر العيادة: شغّل «BODYFIX-Medicolize» — هتفتح نافذة Chrome منفصلة «BODYFIX سحب» (للداشبورد بس، ما تدوسش فيها «خروج»):\n"
                  "1) ادخل Medicolize بنفسك + علّم Remember me\n"
                  "2) 🧩 ← BODYFIX - Medicolize ← انسخ الجلسة\n"
                  "3) في GitHub: Run workflow ← الصق (Ctrl+V) ← Run workflow\n"
                  "4) اقفل النافذة عادي (من غير خروج)\n\n"
                  "مش في العيادة؟ ادخل على الكمبيوتر من موبايلك بـ Chrome Remote Desktop (remotedesktop.google.com/support) واعمل نفس الخطوات — الباسورد بتكتبه إنت.\n\n"
                  f"{WF}\n\n(الإيميل ده بيتبعت مرة واحدة لحد ما الجلسة ترجع)")
        if ok: json.dump({"open": now.strftime("%Y-%m-%d %H:%M")}, open(F, "w")); print("mz_alert: sent")
    elif mode == "ok":
        if not st.get("open"): return
        send("✅ جلسة Medicolize رجعت تشتغل", "الداشبورد رجع يسحب من Medicolize عادي. مش محتاج تعمل حاجة.")
        json.dump({}, open(F, "w")); print("mz_alert: cleared")


if __name__ == "__main__":
    try: main()
    except Exception as e: print(f"mz_alert error: {type(e).__name__}")
