// BODYFIX: بتاخد جلسة Medicolize بتاعتك (بعد ما تدخل بنفسك) وتشفّرها لمفتاح القناة (نفس tools/prl_seal.py)
// وتنسخها — وبتفتح صفحة GitHub عشان تلصقها. مفيش أي حاجة بتتبعت لأي حتة تانية.
const CHP = 'VFa8ES7uBzu8P60yjmjed8bTQnUCw26MuYR9NWNcrmY=';
const GH = 'https://github.com/amgadkhedrpt-cmd/bodyfixdash/actions/workflows/mz_session.yml';
const b64 = u => btoa(String.fromCharCode(...new Uint8Array(u)));
const unb64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
async function gzip(bytes) {
  const s = new Blob([bytes]).stream().pipeThrough(new CompressionStream('gzip'));
  return new Uint8Array(await new Response(s).arrayBuffer());
}
async function seal(obj) {
  const S = globalThis.crypto.subtle;
  const eph = await S.generateKey({ name: 'X25519' }, true, ['deriveBits']);
  const pub = await S.importKey('raw', unb64(CHP), { name: 'X25519' }, false, []);
  const sh = await S.deriveBits({ name: 'X25519', public: pub }, eph.privateKey, 256);
  const hk = await S.importKey('raw', sh, 'HKDF', false, ['deriveKey']);
  const key = await S.deriveKey({ name: 'HKDF', hash: 'SHA-256', salt: new TextEncoder().encode('bodyfix-prl'), info: new TextEncoder().encode('cmd') },
    hk, { name: 'AES-GCM', length: 256 }, false, ['encrypt']);
  const iv = globalThis.crypto.getRandomValues(new Uint8Array(12));
  const ct = await S.encrypt({ name: 'AES-GCM', iv }, key, await gzip(new TextEncoder().encode(JSON.stringify(obj))));
  return { epk: b64(await S.exportKey('raw', eph.publicKey)), iv: b64(iv), ct: b64(ct) };
}
const SS = { no_restriction: 'None', lax: 'Lax', strict: 'Strict' };
async function run() {
  const m = document.getElementById('m');
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const u = new URL(tab.url || 'about:blank');
    if (!u.hostname.endsWith('medicolize.com') || u.pathname.startsWith('/auth')) {
      m.textContent = '⚠️ افتح Medicolize وادخل الأول، وبعدين دوس هنا.'; return;
    }
    const ck = await chrome.cookies.getAll({ domain: 'medicolize.com' });
    const [r] = await chrome.scripting.executeScript({ target: { tabId: tab.id },
      func: () => Object.keys(localStorage).map(k => ({ name: k, value: localStorage.getItem(k) })) });
    const st = {
      cookies: ck.map(c => ({ name: c.name, value: c.value, domain: c.domain, path: c.path,
        expires: c.expirationDate || -1, httpOnly: c.httpOnly, secure: c.secure, sameSite: SS[c.sameSite] || 'Lax' })),
      origins: [{ origin: u.origin, localStorage: r.result || [] }]
    };
    const box = JSON.stringify(await seal({ mz_state: st, at: Math.floor(Date.now() / 1000) }));
    if (box.length > 60000) { m.textContent = '⚠️ الجلسة كبيرة (' + box.length + ') — قول لـ Claude.'; return; }
    await navigator.clipboard.writeText(box);
    m.textContent = '✅ اتنسخت. في صفحة GitHub: Run workflow ← الصق (Ctrl+V) ← Run workflow';
    chrome.tabs.create({ url: GH });
  } catch (e) { m.textContent = '⚠️ ' + (e && e.message || e); }
}
document.getElementById('go').addEventListener('click', run);
if (typeof module !== 'undefined') module.exports = { seal };
