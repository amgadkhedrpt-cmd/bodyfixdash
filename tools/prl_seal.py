import base64, gzip, json, os, sys
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
CHP='VFa8ES7uBzu8P60yjmjed8bTQnUCw26MuYR9NWNcrmY='
b64e=lambda b: base64.b64encode(b).decode(); b64d=base64.b64decode
raw=lambda k: k.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
def hk(s,i): return HKDF(algorithm=hashes.SHA256(),length=32,salt=b"bodyfix-prl",info=i).derive(s)
KP=os.path.expanduser('~/.prl_sess.key')   # مفتاح الجلسة: بيتعمل جديد في كل جلسة ومش بيترفع
if not os.path.exists(KP): open(KP,'wb').write(X25519PrivateKey.generate().private_bytes(serialization.Encoding.Raw,serialization.PrivateFormat.Raw,serialization.NoEncryption()))
ME=X25519PrivateKey.from_private_bytes(open(KP,'rb').read())
def seal(cmd):
    cmd=dict(cmd,reply=b64e(raw(ME.public_key())))
    e=X25519PrivateKey.generate(); sh=e.exchange(X25519PublicKey.from_public_bytes(b64d(CHP))); iv=os.urandom(12)
    return {"epk":b64e(raw(e.public_key())),"iv":b64e(iv),"ct":b64e(AESGCM(hk(sh,b"cmd")).encrypt(iv,gzip.compress(json.dumps(cmd,ensure_ascii=False).encode()),None))}
def open_reply(box):
    sh=ME.exchange(X25519PublicKey.from_public_bytes(b64d(box["epk"])))
    return json.loads(gzip.decompress(AESGCM(hk(sh,b"reply")).decrypt(b64d(box["iv"]),b64d(box["ct"]),None)))
if __name__=='__main__':
    if sys.argv[1]=='seal': json.dump(seal(json.load(open(sys.argv[2]))),open(sys.argv[3],'w'))
    else:
        r=open_reply(json.loads(open(sys.argv[2]).read())); json.dump(r,open(sys.argv[3],'w'),ensure_ascii=False)
