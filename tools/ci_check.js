// 🧪 فحص تلقائي (قرار أمجد 24/12): كل <script> جوه صفحات HTML + كل ملفات .js لازم تتقري من غير أخطاء كود.
// بيطبع أسامي الملفات وعدد الأخطاء بس.
const fs = require('fs'), path = require('path');
const pages = fs.readdirSync('.').filter(f => f.endsWith('.html')).concat(fs.existsSync('tv') ? fs.readdirSync('tv').filter(f => f.endsWith('.html')).map(f => 'tv/' + f) : []);
const jss = fs.readdirSync('.').filter(f => f.endsWith('.js'));
let bad = 0, n = 0;
for (const f of pages) {
  const s = fs.readFileSync(f, 'utf8');
  for (const m of s.matchAll(/<script(?![^>]*\bsrc=)(?![^>]*type=["'](?:module|application\/ld\+json|text\/template)["'])[^>]*>([\s\S]*?)<\/script>/g)) {
    n++; try { new Function(m[1]); } catch (e) { bad++; const line = s.slice(0, m.index).split('\n').length; console.log(`❌ ${f} (سكريبت بيبدأ سطر ${line}): ${e.message}`); }
  }
}
for (const f of jss) { n++; try { new Function(fs.readFileSync(f, 'utf8')); } catch (e) { bad++; console.log(`❌ ${f}: ${e.message}`); } }
console.log(`JS: ${n} سكريبت · ${bad} غلط`);
process.exit(bad ? 1 : 0);
