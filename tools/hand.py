# temp: hand the daily-plan PERF lines (secretary performance) to the Claude session, sealed to its X25519 key
import base64,gzip,json,os,re,urllib.request
from collections import Counter
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes, serialization
PUB='LvQjUBS1zkYpCWUeEGkZEgebv60Zq3VuPfPG6qipBCM='
URL="https://script.google.com/macros/s/AKfycbzy1UbUmQmVOLnrgP69vALV_RH8VlejQ5Npo9a9xS1u9Hhz5oRiPKF7GIgSVYAxCp_m/exec"
raw=urllib.request.urlopen(URL+"?action=getAll&callback=cb",timeout=60).read().decode("utf-8")
m=re.search(r"cb\((.*)\)\s*;?\s*$",raw,re.S); R=json.loads(m.group(1) if m else raw).get("reasons") or {}
pre=Counter(k.split('|')[0] for k in R)
out={"perf":{k:v for k,v in R.items() if k.startswith("PERF|")},"other":{k:v for k,v in R.items() if k.split('|')[0] in ('CARD','PLAN','PLANREV','REV')},"prefixes":dict(pre)}
print('perf',len(out["perf"]),'prefixes',len(pre))
e=X25519PrivateKey.generate();sh=e.exchange(X25519PublicKey.from_public_bytes(base64.b64decode(PUB)))
key=HKDF(algorithm=hashes.SHA256(),length=32,salt=b"bodyfix-prl",info=b"reply").derive(sh);iv=os.urandom(12)
rw=lambda k:k.public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)
json.dump({"epk":base64.b64encode(rw(e.public_key())).decode(),"iv":base64.b64encode(iv).decode(),
  "ct":base64.b64encode(AESGCM(key).encrypt(iv,gzip.compress(json.dumps(out,ensure_ascii=False).encode()),None)).decode()},open('hand.enc','w'))
# cleanup
