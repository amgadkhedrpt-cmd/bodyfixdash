# قناة Claude لتعديل «حساب المرتبات» (fin.html → 🧾)

البيانات متشفّرة بباسورد صفحة الحسابات (= سر `FIN_PASS` في GitHub). محدش بيشوف الباسورد.

- مفتاح القناة العام (مشتق من FIN_PASS): `VFa8ES7uBzu8P60yjmjed8bTQnUCw26MuYR9NWNcrmY=`
- الأمر: JSON زي `{"id":"…","ops":[{"op":"read","doc":"mon-2026-11"},{"op":"add","doc":"mon-2026-11","path":["inputs","Bassant","bonusDays"],"value":1,"why":"…"}]}`
  - ops: `read` · `set` · `add` · `del` (الشهر المقفول محتاج `"allowClosed":true` وبطلب صريح بس). كل تعديل بيتسجل في `claudeLog` جوه المستند.
  - المستندات: `idx` · `cfg` · `mon-YYYY-MM` (فيه `snap` لو مقفول).
- التشفير: `python3 tools/prl_seal.py seal cmd.json data/prl_cmd.enc` ثم commit + push، وworkflow «payroll edit channel» بيطبق.
  الرد في السجل سطر `REPLY:` متشفّر لمفتاح الجلسة: `python3 tools/prl_seal.py open reply.json out.json`.
- السجل العام فيه «RESULT: ok/failed» ونص متشفّر بس. ما تطبعش أرقام أو أسامي في السجل.
- قبل أي تعديل: قول لأمجد هتعمل إيه بالظبط واستنى موافقته. وما يتعدلش نفس الشهر من التاب في نفس الوقت.
