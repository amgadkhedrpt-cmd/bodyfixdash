import json,os,sys,re
import base64,gzip,hashlib
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
class F:
    @staticmethod
    def decrypt(j):
        salt=base64.b64decode(j["salt"]);iv=base64.b64decode(j["iv"])
        k=hashlib.pbkdf2_hmac("sha256",os.environ["FIN_PASS"].encode(),salt,j.get("iter",250000),32)
        return json.loads(gzip.decompress(AESGCM(k).decrypt(iv,base64.b64decode(j["data"]),None)).decode())
TM=json.loads('{"Enum1":"كشف علاج طبيعي","Enum40":"تقييم الجلسه الأخيره","Enum12":"اعادة تقييم","Enum5":"جلسة علاج طبيعي","Enum11":"ج ريكفري","Enum14":"ج حجامه","Enum2":"كشف تغذيه","Enum3":"متابعة تغذيه","Enum4":"متابعة تغذيه اونلاين","Enum6":"جلسة تغذيه","Enum7":"حقن ميزوثيرابي","Enum8":"شوك ويف منطقه واحده","Enum15":"شوك ويف علي منطقتين","Enum29":"شد فقرات","Enum10":"ماجنتك","Enum13":"جلسة علاج طبيعي علي منطقتين","Enum17":"جلسه منزليه","Enum18":"موعد محجوز","Enum19":"العنايه بالبشره","Enum20":"أجهزه","Enum21":"استرداد","Enum22":"تقرير بالحاله","Enum24":"Feedback","Enum25":"الغاء مفاجئ","Enum26":"Cavitation","Enum28":"RF","Enum16":"Cryo","Enum27":"Cryo-blade","Enum9":"Cryo-Air","Enum30":"Excilis","Enum32":"علاج طبيعي اونلاين","Enum31":"حقن مونجارو","Enum33":"متابعه","Enum23":"متابعه انقطاع","Enum34":"منقطع نهائي","Enum35":"شكوي","Enum36":"تصوير","Enum37":"مساج فقرات","Enum38":"تيكار","Enum39":"gym","Enum41":"ليزر","Enum42":"جلسه تصريف ليمفاوي"}')
K={}
for p in ['data/fin.enc','data/fin_c.enc']:
    if not os.path.exists(p): continue
    d=F.decrypt(json.load(open(p)))
    if p.endswith('fin.enc'): T=d.get('types') or {}; print('raw types:',len(T))
    for b,ms in ((d.get('kinds') or {}).get('apt') or {}).items():
        for m,t in ms.items(): K[(b,m)]=t
cnt={}
for (b,m),t in sorted(K.items()):
    if m<'2026-06': continue
    c=t['cols']; ix=lambda *n:next((i for i,x in enumerate(c) if x in n),-1)
    st,ty,pid,da=ix('status'),ix('type'),ix('patient.referenceId','patient.id'),ix('start')
    if m=='2026-09' and b==sorted(K)[0][0]: print('cols idx',st,ty,pid,da,len(c))
    for r in t['rows']:
        k=str(r[da])[:7] if da>=0 and r[da] else m
        s=str(r[st]); s=s if not s.startswith('Enum') else s
        name=T.get(str(r[ty])) or TM.get(str(r[ty])) or str(r[ty])
        ok=bool(r[pid]) and re.search('علاج طبيعي',name) and not re.search('كشف',name)
        key=(k,'all'); cnt.setdefault(k,[0,0,{}]); cnt[k][0]+=1
        if ok: cnt[k][1]+=1; cnt[k][2][s]=cnt[k][2].get(s,0)+1
for k in sorted(cnt): print(k,'rows',cnt[k][0],'physio_pid',cnt[k][1],'statuses',sorted(cnt[k][2].items(),key=lambda x:-x[1])[:4])
