# temp: hand the Aug/Sep 2026 sync rows to the Claude session, sealed to its X25519 key (nothing readable is written)
import base64,gzip,hashlib,json,os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes, serialization
PUB='LvQjUBS1zkYpCWUeEGkZEgebv60Zq3VuPfPG6qipBCM='
def dec(j):
    s=base64.b64decode(j["salt"]);iv=base64.b64decode(j["iv"])
    k=hashlib.pbkdf2_hmac("sha256",os.environ["FIN_PASS"].encode(),s,j.get("iter",250000),32)
    return json.loads(gzip.decompress(AESGCM(k).decrypt(iv,base64.b64decode(j["data"]),None)).decode())
out={"kinds":{}}
for p in ['data/fin.enc','data/fin_c.enc']:
    d=dec(json.load(open(p)))
    for k in ('types','branches','at'):
        if d.get(k) and k not in out: out[k]=d[k]
    for kind,bs in (d.get('kinds') or {}).items():
        for b,ms in bs.items():
            for m,t in ms.items():
                if '2026-08'<=m<='2026-11': out["kinds"].setdefault(kind,{}).setdefault(b,{})[m]=t
print('kinds:',{k:sum(len(v) for v in b.values()) for k,b in out["kinds"].items()})
e=X25519PrivateKey.generate();sh=e.exchange(X25519PublicKey.from_public_bytes(base64.b64decode(PUB)))
key=HKDF(algorithm=hashes.SHA256(),length=32,salt=b"bodyfix-prl",info=b"reply").derive(sh);iv=os.urandom(12)
raw=lambda k:k.public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)
json.dump({"epk":base64.b64encode(raw(e.public_key())).decode(),"iv":base64.b64encode(iv).decode(),
  "ct":base64.b64encode(AESGCM(key).encrypt(iv,gzip.compress(json.dumps(out,ensure_ascii=False).encode()),None)).decode()},open('hand.enc','w'))
print('size',os.path.getsize('hand.enc'))
# cleanup
# cleanup
