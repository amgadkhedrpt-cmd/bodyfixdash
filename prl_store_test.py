# فحص مؤقت: هل شيت التحصيل بيقبل مسار prl/ وخانة 40 ألف حرف؟ (بيانات تجربة عشوائية مش حقيقية)
import json, os, random, string, urllib.request as U
URL, KEY = os.environ["SHEET_URL"], os.environ["SHEET_KEY"]
def call(b):
    b["key"] = KEY
    r = U.Request(URL, data=json.dumps(b).encode(), headers={"Content-Type": "text/plain;charset=utf-8"})
    return json.loads(U.urlopen(r, timeout=90).read())
s = "".join(random.choice(string.ascii_letters) for _ in range(40000))
w = call({"action": "batch", "items": [{"path": "prl/test/c0", "data": {"s": s}}, {"path": "prl/test/m", "data": {"n": 1, "t": 1}}]})
print("write:", {k: (v if k != "doc" else "..") for k, v in w.items()})
g = call({"action": "get", "path": "prl/test/c0"})
d = g.get("doc") or {}
dd = d.get("data", d) if isinstance(d, dict) else {}
print("read keys:", list(d.keys()) if isinstance(d, dict) else type(d), "len ok:", len((dd or {}).get("s", "")) == 40000)
w2 = call({"action": "batch", "items": [{"path": "prl/test/c0", "data": {"s": ""}}]})
print("cleared:", w2.get("ok"), w2.get("error"))
