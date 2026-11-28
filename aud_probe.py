# فحص مؤقت: أخطاء الكومبليت في مهام داليا 24–26/11 (بصمة بس، من غير أسامي)
import urllib.request, json, hashlib, re
U="https://script.google.com/macros/s/AKfycbzy1UbUmQmVOLnrgP69vALV_RH8VlejQ5Npo9a9xS1u9Hhz5oRiPKF7GIgSVYAxCp_m/exec?action=getAll&callback=cb"
raw=urllib.request.urlopen(U,timeout=60).read().decode("utf-8")
R=json.loads(raw[raw.index("(")+1:raw.rindex(")")]).get("reasons") or {}
h=lambda s: hashlib.sha1(s.encode()).hexdigest()[:12]
for D in ("2026-11-24","2026-11-25","2026-11-26"):
    v=R.get("PERF|%s|Dalia"%D)
    if v: o=json.loads(v); print("PERF",D,json.dumps((o.get("g") or {}).get("aud")), "tot", sum(x.get("n",0) for x in (o.get("g") or {}).values()), "done", sum(x.get("sys",0)+x.get("btn",0) for x in (o.get("g") or {}).values()))
for k,v in R.items():
    m=re.match(r"PLAN\|past\|(2026-11-2[2-6])\|\d+$",k)
    if not m: continue
    try: L=json.loads(v).get("L") or []
    except Exception: continue
    for x in L:
        if x.get("g")!="aud": continue
        st0=json.loads(R["PLAN|"+x["k"]]).get("s") if ("PLAN|"+x["k"]) in R else ""
        sps=[(kk.split("|")[2],json.loads(vv).get("s"),json.loads(vv).get("ts","")[:16]) for kk,vv in R.items() if kk.startswith("PLAN|past|") and kk.endswith("|"+x["k"])]
        print("ITEM", m.group(1), h(x["k"]), x["k"].split("|")[1], x.get("o"), x.get("b","")[:5], "st0="+str(st0), "past="+json.dumps(sps))
