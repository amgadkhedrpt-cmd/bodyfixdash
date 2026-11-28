# مرة واحدة: تقييم داليا 25 و26/11 — أخطاء الكومبليت الـ 11 (اتصلحت/مش أخطاء) تتحسب «اتعملت»
import json, urllib.request, digest
raw = urllib.request.urlopen(digest.REQ_SCRIPT_URL + "?action=getAll&callback=cb", timeout=60).read().decode("utf-8")
R = json.loads(raw[raw.index("(") + 1:raw.rindex(")")]).get("reasons") or {}
for D in ("2026-11-25", "2026-11-26"):
    o = json.loads(R["PERF|%s|Dalia" % D]); o.pop("d", None); g = o["g"]["aud"]
    g["sys"] = g.get("sys", 0) + g.get("open", 0); g["open"] = 0
    n = sum(x.get("n", 0) for x in o["g"].values()); d = sum(x.get("sys", 0) + x.get("btn", 0) for x in o["g"].values())
    print("Dalia", D, d, "/", n, round(100 * d / n))
    digest.perf_save(D, {"Dalia": o})
