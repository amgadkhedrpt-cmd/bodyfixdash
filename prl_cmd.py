# 🧾 قناة Claude لتعديل بيانات «حساب المرتبات» من غير ما حد يشوف الباسورد.
# الباسورد = FIN_PASS (سر في GitHub). الأوامر بتيجي متشفّرة لمفتاح القناة (مشتق من FIN_PASS)، والرد بيرجع متشفّر لمفتاح جلسة Claude.
# السجل العام ما بيطبعش غير «تم / فشل» ونص متشفّر. ما بيعدلش غير المطلوب بالاسم.
import time, hashlib, base64, gzip, json, os, sys, urllib.request as U
from datetime import datetime, timezone
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PASS, URL, KEY = os.environ["FIN_PASS"], os.environ["SHEET_URL"], os.environ["SHEET_KEY"]
b64e = lambda b: base64.b64encode(b).decode()
b64d = base64.b64decode
raw = lambda k: k.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)

def hk(secret, info):
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"bodyfix-prl", info=info).derive(secret)

CH = X25519PrivateKey.from_private_bytes(hk(PASS.encode(), b"channel-v1"))

def open_box(box):
    sh = CH.exchange(X25519PublicKey.from_public_bytes(b64d(box["epk"])))
    return json.loads(gzip.decompress(AESGCM(hk(sh, b"cmd")).decrypt(b64d(box["iv"]), b64d(box["ct"]), None)))

def seal_to(pub_b64, obj):
    e = X25519PrivateKey.generate(); sh = e.exchange(X25519PublicKey.from_public_bytes(b64d(pub_b64))); iv = os.urandom(12)
    return {"epk": b64e(raw(e.public_key())), "iv": b64e(iv), "ct": b64e(AESGCM(hk(sh, b"reply")).encrypt(iv, gzip.compress(json.dumps(obj, ensure_ascii=False).encode()), None))}

def call(body):
    body = dict(body, key=KEY)
    r = U.Request(URL, data=json.dumps(body).encode(), headers={"Content-Type": "text/plain;charset=utf-8"})
    j = json.loads(U.urlopen(r, timeout=120).read())
    if j.get("error"): raise RuntimeError(j["error"])
    return j

def doc(j):
    d = j.get("doc")
    if isinstance(d, dict) and isinstance(d.get("data"), dict) and "s" not in d and "n" not in d: d = d["data"]
    return d

_K = None
def key():
    global _K
    if _K is None:
        salt = (doc(call({"action": "get", "path": "prl/m/salt"})) or {}).get("salt")
        if not salt: raise RuntimeError("no salt")
        _K = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=b64d(salt), iterations=250000).derive(PASS.encode())
    return _K

def get(name):
    m = doc(call({"action": "get", "path": "prl/m/" + name}))
    if not m or not m.get("n"): return None, None
    ct = "".join((doc(call({"action": "get", "path": f"prl/c/{name}/{m['slot']}/{i}"})) or {}).get("s", "") for i in range(m["n"]))
    if len(ct) != m["len"]: raise RuntimeError("partial " + name)
    return json.loads(gzip.decompress(AESGCM(key()).decrypt(b64d(m["iv"]), b64d(ct), None))), m

def put(name, obj, m):
    # never write over a save we didn't see: re-read the live card first; if someone saved after we read it, stop
    cur = doc(call({"action": "get", "path": "prl/m/" + name}))
    if cur and cur.get("n") and (cur.get("at") != (m or {}).get("at")):
        raise RuntimeError("conflict " + name + ": changed elsewhere since it was read — nothing saved")
    slot = "B" if (cur or {}).get("slot") == "A" else "A"; iv = os.urandom(12)
    s = b64e(AESGCM(key()).encrypt(iv, gzip.compress(json.dumps(obj, ensure_ascii=False).encode()), None))
    CHN = 40000; n = max(1, -(-len(s) // CHN))
    items = [{"path": f"prl/c/{name}/{slot}/{i}", "data": {"s": s[i * CHN:(i + 1) * CHN]}} for i in range(n)]
    for i in range(0, len(items), 6): call({"action": "batch", "items": items[i:i + 6]})
    at = datetime.now(timezone.utc).isoformat()
    call({"action": "batch", "items": [{"path": "prl/m/" + name, "data": {"v": 1, "slot": slot, "n": n, "len": len(s), "iv": b64e(iv), "at": at}}]})
    # read it back: the card must be ours and the pieces must add up
    chk = doc(call({"action": "get", "path": "prl/m/" + name})) or {}
    got = sum(len((doc(call({"action": "get", "path": f"prl/c/{name}/{slot}/{i}"})) or {}).get("s", "")) for i in range(n))
    if chk.get("at") != at or got != len(s):
        raise RuntimeError("verify failed " + name + f": card_ours={chk.get('at') == at} len={got}/{len(s)}")

def walk(o, path, create=True):
    for p in path[:-1]:
        if isinstance(o, list): o = o[int(p)]
        else:
            if p not in o or o[p] is None:
                if not create: raise KeyError(p)
                o[p] = {}
            o = o[p]
    return o

def main():
    box = json.load(open("data/prl_cmd.enc"))
    if box.get("mode") == "pub":
        print("CHANNEL_PUB:" + b64e(raw(CH.public_key()))); return
    cmd = open_box(box); reply = {"id": cmd.get("id"), "results": []}
    docs, metas, dirty = {}, {}, set()
    def D(name):
        if name not in docs: docs[name], metas[name] = get(name)
        return docs[name]
    for op in cmd.get("ops", []):
        t = op["op"]
        if t == "probe":   # which docs open fine (meta only, no content)
            out = {}
            for nm in op["docs"]:
                m = doc(call({"action": "get", "path": "prl/m/" + nm}))
                t0 = time.time()
                try:
                    get(nm); ok = "ok"
                except Exception as e:
                    ok = type(e).__name__ + ": " + str(e)[:120]
                if m and m.get("n"):   # chunk lengths vs meta (numbers only)
                    try:
                        cl = [len((doc(call({"action": "get", "path": f"prl/c/{nm}/{m['slot']}/{i}"})) or {}).get("s", "")) for i in range(m["n"])]
                        ol = [len((doc(call({"action": "get", "path": f"prl/c/{nm}/{'B' if m['slot']=='A' else 'A'}/{i}"})) or {}).get("s", "")) for i in range(m["n"] + 1)]
                    except Exception as e:
                        cl = ol = type(e).__name__
                    ok += f" | len={m.get('len')} chunks={cl} other={ol} secs={time.time()-t0:.1f}"
                out[nm] = {"ok": ok, "slot": (m or {}).get("slot"), "n": (m or {}).get("n"), "at": (m or {}).get("at")}
            sm = doc(call({"action": "get", "path": "prl/m/salt"})) or {}
            out["_salt"] = {"at": sm.get("at"), "len": len(sm.get("salt") or ""), "h": hashlib.sha256((sm.get("salt") or "").encode()).hexdigest()[:8]}
            print("PROBE:", json.dumps(out)); reply["results"].append({"probe": out}); continue
        if t == "restore":   # put back a whole document (re-encrypted with the current key) — used after the salt got replaced
            nm = op["doc"]; m = doc(call({"action": "get", "path": "prl/m/" + nm}))
            docs[nm] = op["value"]; metas[nm] = m; dirty.add(nm); reply["results"].append({"restored": nm}); continue
        if t == "read":
            reply["results"].append({"read": op["doc"], "data": D(op["doc"])})
        elif t == "newmonth":   # same as prlNewMonth in fin_prl.js: empty month + carry-over inputs from the month before
            ym = op["ym"]; name = "mon-" + ym
            if D(name) is not None: raise RuntimeError("month exists " + ym)
            y, m = int(ym[:4]), int(ym[5:7]) - 1
            if m == 0: y, m = y - 1, 12
            prev = D("mon-%04d-%02d" % (y, m)) or {}
            keep = ['loanMonths','fileBonusQty','fileBonusQlt','kpiRes','kpiResp','kpiTime','kpiRev','hygPC','eqPC','roomPC','cleanSched','autoOT']
            inp = {}
            for n, I in (prev.get("inputs") or {}).items():
                o = {k: I[k] for k in keep if I.get(k) not in (None, "")}
                if o: inp[n] = o
            docs[name] = {"inputs": inp, "dayOverrides": [], "leaves": [], "docErrFactor": 1, "punchErrFactor": 0, "fz": {}, "penaltyEdits": {}, "permDec": {},
                          "status": "open", "created": datetime.now(timezone.utc).isoformat(), "claudeLog": [{"at": datetime.now(timezone.utc).isoformat(), "path": ["newmonth"], "why": op.get("why", "")}]}
            metas[name] = None; dirty.add(name)
            ix = D("idx")
            if ym not in (ix.get("mons") or []): ix["mons"] = sorted(set((ix.get("mons") or []) + [ym])); dirty.add("idx")
            reply["results"].append({"newmonth": ym, "carried": len(inp)})
        elif t == "empset":     # change one field of one employee in cfg, found by name
            d = D("cfg"); e = next((x for x in d.get("employees", []) if x.get("name") == op["emp"]), None)
            if e is None: raise RuntimeError("no employee " + op["emp"])
            old = e.get(op["field"]); e[op["field"]] = op["value"]
            d.setdefault("claudeLog", []).append({"at": datetime.now(timezone.utc).isoformat(), "path": ["employees", op["emp"], op["field"]], "old": old, "new": op["value"], "why": op.get("why", "")})
            dirty.add("cfg"); reply["results"].append({"empset": op["emp"], "field": op["field"], "old": old, "new": op["value"]})
        elif t == "copypay":    # 💳 bring back the InstaPay mark + transfer details a closed month used (its cfgUsed) for current employees that lost them
            src = (D(op["doc"]) or {}).get("cfgUsed") or {}; d = D("cfg"); out = {}
            for se in src.get("employees", []):
                if not (se.get("instapay") or se.get("payTo")): continue
                e = next((x for x in d.get("employees", []) if x.get("name") == se.get("name")), None)
                if e is None or e.get("active") is False: out[se.get("name")] = "not current"; continue
                if op.get("only") and se.get("name") not in op["only"]: continue
                old = {"instapay": e.get("instapay"), "payTo": bool(e.get("payTo"))}
                if se.get("payTo") and not e.get("payTo"): e["payTo"] = se["payTo"]
                if se.get("instapay") and not e.get("instapay"): e["instapay"] = True
                d.setdefault("claudeLog", []).append({"at": datetime.now(timezone.utc).isoformat(), "path": ["employees", e["name"], "instapay/payTo"], "old": old, "new": {"instapay": e.get("instapay"), "payTo": bool(e.get("payTo"))}, "why": op.get("why", "")})
                pt = e.get("payTo") or {}
                out[e["name"]] = {"before": old, "instapay": bool(e.get("instapay")), "pay": (pt.get("method", "") + " …" + str(pt.get("acct", ""))[-3:]) if pt else None}
            dirty.add("cfg"); reply["results"].append({"copypay": out})
        elif t == "payto":      # 💳 transfer details from the HR «تحويل راتب» requests, for the employees named in op["map"] (name → the names they used on the form); sets payTo + instapay
            import re
            R = []
            for a in ("getAll", "getData"):
                try:
                    b = U.urlopen(op["url"] + "?action=" + a + "&callback=cb", timeout=120).read().decode("utf-8").strip()
                    j = json.loads(b[b.index("(") + 1:b.rindex(")")] if b.startswith("cb(") else b)
                    R = (j or {}).get("requests") or []
                except Exception as e:
                    R = []
                if R: break
            N = lambda v: re.sub(r"\s+", " ", str(v or "")).strip()
            K = lambda r, rx: next((r[k] for k in r if not k.startswith("_") and re.search(rx, k)), "")
            d = D("cfg"); out = {}
            for emp, names in op["map"].items():
                e = next((x for x in d.get("employees", []) if x.get("name") == emp), None)
                if e is None: out[emp] = "no employee"; continue
                L = [r for r in R if "تحويل" in str(r.get("_type", "")) and N(K(r, "اسم")) in [N(n) for n in names]]
                if not L: out[emp] = "no request"; continue
                r = L[-1]
                acct = re.sub(r"[\u200e\u200f\u202a-\u202e]", "", str(K(r, "الرقم|الاكونت|الحساب"))).strip()
                acct = re.sub(r"^\+?20\s*", "0", acct); acct = re.sub(r"^(1\d{9})(\.0)?$", r"0\1", acct); acct = re.sub(r"\s+(?=\d)", "", acct)
                meth = (str(K(r, "طريق")).strip().replace("محفظه", "محفظة")) or "تحويل"
                old = e.get("payTo") or {}
                e["payTo"] = {"method": meth, "acct": acct, "date": str(K(r, "تاريخ\\s*تقديم") or r.get("Timestamp") or "")[:40], "note": "من طلب تحويل الراتب"}
                e["instapay"] = True
                d.setdefault("claudeLog", []).append({"at": datetime.now(timezone.utc).isoformat(), "path": ["employees", emp, "payTo"], "old": ("…" + str(old.get("acct", ""))[-3:]) if old else None, "new": meth + " …" + acct[-3:], "why": op.get("why", "")})
                out[emp] = meth + " …" + acct[-3:]
            dirty.add("cfg"); reply["results"].append({"payto": out, "requests": len(R)})
        elif t in ("set", "del", "add"):
            d = D(op["doc"])
            if d is None: raise RuntimeError("missing doc " + op["doc"])
            if d.get("status") == "closed" and not op.get("allowClosed"): raise RuntimeError("closed month " + op["doc"])
            o = walk(d, op["path"]); k = op["path"][-1]; old = o.get(k) if isinstance(o, dict) else None
            if t == "set": o[k] = op["value"]
            elif t == "del": o.pop(k, None)
            else: o[k] = round((float(o.get(k) or 0) + float(op["value"])) * 100) / 100
            (d.setdefault("claudeLog", [])).append({"at": datetime.now(timezone.utc).isoformat(), "path": op["path"], "old": old, "new": o.get(k), "why": op.get("why", "")})
            dirty.add(op["doc"]); reply["results"].append({"ok": op["path"], "old": old, "new": o.get(k)})
    for n in dirty: put(n, docs[n], metas[n])
    print("RESULT: ok, %d ops, %d docs saved" % (len(cmd.get("ops", [])), len(dirty)))
    if cmd.get("reply"): print("REPLY:" + json.dumps(seal_to(cmd["reply"], reply)))

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("RESULT: failed —", type(e).__name__, str(e)[:120]); sys.exit(1)
