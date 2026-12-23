// أكاديمية رمـز — readers' login end to end: the real receiver (deploy/subscribe/app.py) behind a proxy that does what Caddy
// does (academy-subscribe.caddy.tmpl: /api/auth/* through, and forward_auth on /memos/*/part-N). Codes are written to a
// test outbox (ACADEMY_SMS_OUTBOX) instead of being sent. Throwaway database; nothing reaches Taqnyat.
// Lock off → parts open; owners set it up on the admin page («الدخول»); lock on → a part sends you to /login/ and back to the
// same place (#practice too) after the code (until the browser closes); wrong codes, waiting between codes, signing out, deleting the account, and links
// to other sites never followed.
// Usage: npm run check-login   (or: NODE_PATH=/opt/node22/lib/node_modules node tools/check-login.js)
const path = require('path'), http = require('http'), fs = require('fs'), os = require('os'), { spawn, execFileSync } = require('child_process');
const { chromium } = require('playwright');
const DIST = path.resolve(__dirname, '..', 'site'), APP = path.resolve(__dirname, '..', 'deploy', 'subscribe', 'app.py');
const TMPD = fs.mkdtempSync(path.join(os.tmpdir(), 'login-')), DB = path.join(TMPD, 'subscribers.db'), OUT = path.join(TMPD, 'outbox.jsonl'), KEYF = path.join(TMPD, 'sms-key');
const TOKEN = require('crypto').randomBytes(32).toString('hex'), API_PORT = 20000 + Math.floor(Math.random() * 20000);
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.png': 'image/png', '.woff2': 'font/woff2', '.pdf': 'application/pdf', '.xml': 'application/xml' };
const LOCKED = /^\/memos\/[a-z0-9-]+\/part-[0-9]+(\/.*)?$/, AUTH = ['/api/auth/start', '/api/auth/verify', '/api/auth/me', '/api/auth/logout', '/api/auth/delete'];
const relay = (req, res, extra = {}) => {
  const up = http.request({ host: '127.0.0.1', port: API_PORT, path: req.url, method: req.method, headers: { ...req.headers, 'x-forwarded-for': '203.0.113.' + (1 + (Math.random() * 200 | 0)), ...extra } },
    (r) => { res.writeHead(r.statusCode, r.headers); r.pipe(res); });
  up.on('error', () => { res.writeHead(502); res.end(); }); req.pipe(up);
};
const file = (req, res) => {
  let p = decodeURIComponent(req.url.split('?')[0].split('#')[0]); if (p.endsWith('/')) p += 'index.html';
  const f = path.join(DIST, p);
  if (!f.startsWith(DIST) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'content-type': TYPES[path.extname(f)] || 'application/octet-stream' }); fs.createReadStream(f).pipe(res);
};
const server = http.createServer((req, res) => {
  const p = req.url.split('?')[0];
  if (AUTH.includes(p) || p === '/api/health') return relay(req, res);
  if (p.startsWith('/admin') || p.startsWith('/api/admin/')) return relay(req, res, { 'x-academy-admin': TOKEN });
  if (p.startsWith('/api/')) { res.writeHead(404); return res.end(); }
  if (LOCKED.test(p)) {          // forward_auth: ask the receiver first, with the original address
    const q = http.request({ host: '127.0.0.1', port: API_PORT, path: '/api/auth/check', method: 'GET', headers: { cookie: req.headers.cookie || '', 'x-forwarded-uri': req.url, 'x-forwarded-method': req.method } }, (r) => {
      if (r.statusCode >= 200 && r.statusCode < 300) { r.resume(); return file(req, res); }
      res.writeHead(r.statusCode, r.headers); r.pipe(res);
    });
    q.on('error', () => { res.writeHead(502); res.end(); }); return q.end();
  }
  file(req, res);
});
const CAT = (() => { const c = {}; require('vm').runInNewContext(fs.readFileSync(path.join(DIST, 'assets', 'catalog.js'), 'utf8'), { window: c }); return c.CATALOG; })();
const LOGIN_ON = CAT.login !== false;   // catalog «login»: the header button and the account box in «تقدّمي»
let bad = 0; const ok = (c, m) => { console.log((c ? 'OK   ' : 'FAIL ') + m); if (!c) bad++; };
fs.writeFileSync(path.join(TMPD, 'token'), TOKEN);
const api = spawn('python3', ['-I', APP, 'serve', '--db', DB, '--port', String(API_PORT), '--admin-token-file', path.join(TMPD, 'token'), '--sms-key-file', KEYF],
  { stdio: 'ignore', env: { ...process.env, ACADEMY_SMS_OUTBOX: OUT } });
process.on('exit', () => { try { api.kill(); } catch (_) {} });
process.on('uncaughtException', (e) => { console.error(e); process.exit(1); });
const cli = (...a) => { try { return execFileSync('python3', ['-I', APP, 'login', '--db', DB, ...a], { stdio: ['ignore', 'pipe', 'pipe'] }).toString(); } catch (e) { return 'ERR ' + (e.stderr || '').toString() + (e.stdout || '').toString(); } };
const lastCode = () => { const l = fs.existsSync(OUT) ? fs.readFileSync(OUT, 'utf8').trim().split('\n').filter(Boolean) : []; return l.length ? JSON.parse(l[l.length - 1]) : null; };
const sent = () => (fs.existsSync(OUT) ? fs.readFileSync(OUT, 'utf8').trim().split('\n').filter(Boolean).length : 0);

server.listen(0, async () => {
  await new Promise((r) => setTimeout(r, 900));
  const B = `http://localhost:${server.address().port}`, b = await chromium.launch(), errs = [];
  const device = async (opt) => { const ctx = await b.newContext(opt); const p = await ctx.newPage(); p.on('pageerror', (e) => errs.push(e.message)); p.ctx = ctx;
    p.text = async (s) => ((await p.locator(s).first().textContent()) || '').replace(/\s+/g, ' ').trim(); return p; };
  const P1 = '/memos/automation-from-zero/part-1/', P2 = '/memos/automation-from-zero/part-2/';
  const status = async (p, url) => { const r = await p.ctx.request.get(B + url, { maxRedirects: 0 }); return [r.status(), r.headers().location || '']; };

  // ---- before anything: the memos are open, the login page says so ----
  const m = await device({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  ok((await status(m, P1))[0] === 200 && (await status(m, P2 + 'automation-from-zero-part-2.pdf'))[0] === 200, 'lock off: parts and their PDFs open');
  await m.goto(B + '/login/'); await m.waitForFunction(() => document.body.dataset.ready === '1');
  ok(await m.locator('#fPhone').isVisible(), 'login page, SMS not set up yet: the form shows');
  await m.fill('#lgPhone', '0501234567'); await m.click('#fPhone .su-btn'); await m.waitForFunction(() => document.querySelector('#lgPhoneErr').textContent.length > 0);
  ok(/مو متاح/.test(await m.text('#lgPhoneErr')) && !fs.existsSync(OUT), 'asking for a code before the SMS is set up: «مو متاح للحين», nothing sent');
  await m.goto(B + '/'); await m.waitForFunction(() => document.body.dataset.ready === '1'); await m.waitForTimeout(300);
  await m.waitForTimeout(400);
  ok(LOGIN_ON ? /تسجيل الدخول/.test(await m.text('.top .hd-in')) : (await m.locator('.top .hd-in').count()) === 0, LOGIN_ON ? 'header: «تسجيل الدخول» shows as soon as the receiver answers' : 'header: no «تسجيل الدخول» (catalog «login» off)');
  ok(/ما نقفل/.test(cli('--on')), 'the lock refuses to go on before a key and a sender name');

  // ---- owners set it up on the admin page («الدخول») ----
  const o = await device({ viewport: { width: 1280, height: 900 } });
  const link = execFileSync('python3', ['-I', APP, 'owner-link', '--db', DB, '--name', 'mahdi']).toString().trim();
  await o.goto(B + '/admin/#join=' + link.split('#join=')[1]); await o.waitForSelector('#jPass', { state: 'visible' });
  await o.fill('#jPass', 'Owner-Pass-2026!'); await o.fill('#jPass2', 'Owner-Pass-2026!'); await o.click('#jBtn'); await o.waitForSelector('#tabs:not([hidden])');
  // the «الدخول» tab left the admin page (owner, 23 Dec): the owners' settings stay on the server, reached here through its API
  ok((await o.locator('#tabs button[data-t="login"]').count()) === 0, 'admin: no «الدخول» tab');
  const api = (a, body) => o.evaluate(async ([a, body]) => { const r = await fetch('/api/admin/' + a, { method: a.includes('/') ? 'POST' : 'GET', headers: { 'Content-Type': 'application/json' }, body: a.includes('/') ? JSON.stringify(body || {}) : undefined }); return Object.assign({ status: r.status }, await r.json().catch(() => ({}))) }, [a, body]);
  let st = await api('login');
  ok(!st.key && !st.gate && (await api('login/gate', { on: true })).ok !== true, 'admin API: key missing → the lock stays off');
  fs.writeFileSync(KEYF, 'test-taqnyat-bearer-0123456789');
  ok((await api('login/sender', { sender: 'bad sender!' })).ok !== true, 'admin: a sender name that Taqnyat would not take is refused');
  ok((await api('login/sender', { sender: 'RamzAcademy' })).ok === true, 'admin: the sender name is saved');
  await api('login/test', { phone: '0559998887' });
  ok(lastCode() && lastCode().to === '+966559998887' && /تجربة/.test(lastCode().text) && lastCode().sender === 'RamzAcademy', 'admin: «رسالة تجربة» goes out with the sender name');
  ok((await api('login/gate', { on: true })).ok === true && (await api('login')).gate === true, 'admin: «شغّل» → the login is required');
  await o.click('#tabs button[data-t="subs"]'); await o.waitForFunction(() => /شغّل طلب الدخول/.test((document.querySelector('#log') || {}).textContent || ''), null, { timeout: 8000 }).catch(() => {});
  ok(/شغّل طلب الدخول/.test(await o.text('#log')) && /اسم المرسل/.test(await o.text('#log')), 'admin log: who switched the lock on, and the sender name');

  if (LOGIN_ON) {
  await m.goto(B + '/memos/'); await m.waitForSelector('.top .hd-in:not([hidden])');
  ok(/تسجيل الدخول/.test(await m.text('.top .hd-in')) && /\/login\/index\.html\?next=%2Fmemos%2F/.test(await m.getAttribute('.top .hd-in', 'href')), 'header (phone too): «تسجيل الدخول», back to this page after');
  }
  // ---- lock on: a part sends you to the login, and back to the same place after the code ----
  const [s1, l1] = await status(m, P2 + '?at=t3');
  ok(s1 === 302 && l1 === '/login/?next=/memos/automation-from-zero/part-2/%3Fat%3Dt3', 'lock on: a part → 302 /login/?next=… (the place kept)');
  ok((await status(m, P2 + 'automation-from-zero-part-2-worksheet.pdf'))[0] === 302 && (await status(m, '/memos/automation-from-zero/'))[0] === 200 && (await status(m, '/'))[0] === 200,
    'lock on: the PDFs too; the memo page and the home page stay open');
  await m.goto(B + P2 + '#practice'); await m.waitForSelector('#fPhone:not([hidden])');
  ok(/\/login\/\?next=/.test(m.url()) && /#practice$/.test(m.url()), 'the PDF link (#practice) lands on the login with its #practice');
  await m.fill('#lgPhone', '12345'); await m.click('#fPhone .su-btn');
  ok(/05/.test(await m.text('#lgPhoneErr')), 'a number that is not a Saudi mobile is refused');
  const before = sent();
  await m.fill('#lgPhone', '٠٥٠١٢٣٤٥٦٧'); await m.click('#fPhone .su-btn'); await m.waitForSelector('#fCode:not([hidden])');
  const c1 = lastCode();
  ok(sent() === before + 1 && c1.to === '+966501234567' && /@academy\.ramz\.net\.sa #\d{6}$/.test(c1.text), 'Arabic digits → one SMS to +966501234567, the code and the Android line');
  ok(/0501234567/.test(await m.text('#lgTo')) && await m.isDisabled('#lgResend') && /ثانية/.test(await m.text('#lgWait')), 'code step: the number shown, «أرسل مرة ثانية» waits a minute');
  const again = await m.evaluate(async () => (await fetch('/api/auth/start', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ phone: '0501234567' }) })).json());
  ok(again.error === 'wait' && again.wait > 0 && sent() === before + 1, 'asking again within the minute sends nothing');
  const code = c1.text.match(/\d{6}/)[0], wrong = code === '000000' ? '111111' : '000000';
  await m.fill('#lgCode', wrong); await m.waitForFunction(() => document.querySelector('#lgCodeErr').textContent.length > 0);
  ok(/غير صحيح/.test(await m.text('#lgCodeErr')), 'a wrong code says so');
  await m.fill('#lgCode', code); await m.waitForURL((u) => u.pathname === P2 && u.hash === '#practice'); await m.waitForFunction(() => document.body.dataset.ready === '1');
  ok(await m.locator('#practice').count() === 1 && /الجزء الثاني/.test(await m.title()), 'the right code → straight back to part 2, #practice');
  const ck = (await m.ctx.cookies()).find((c) => c.name === 'academy-reader');
  ok(ck && ck.httpOnly && ck.sameSite === 'Lax' && ck.expires === -1, 'the cookie: HttpOnly, SameSite=Lax, gone when the browser closes');
  ok((await status(m, P1))[0] === 200 && (await status(m, P2 + 'automation-from-zero-part-2.pdf'))[0] === 200, 'signed in: parts and PDFs open');
  ok(/القرّاء: 1/.test(cli()), 'one reader on the server (the number, no code kept)');
  await m.goto(B + '/login/?next=' + encodeURIComponent(P1)); await m.waitForURL(new RegExp(P1.replace(/\//g, '\\/') + '$'));
  ok(true, 'signed in already: /login/?next=… goes straight on');

  if (LOGIN_ON) {
  await m.goto(B + '/'); await m.waitForSelector('.top .hd-in:not([hidden])');
  ok(/حسابي/.test(await m.text('.top .hd-in')), 'header, signed in: «حسابي»');
  }
  // a new browser (closed and opened again): asked for the code again
  const fresh = await device({ viewport: { width: 390, height: 844 } });
  ok((await status(fresh, P1))[0] === 302, 'browser closed and opened again: the parts ask for the code again');
  // ---- «تقدّمي»: who is in, sign out, delete ----
  if (LOGIN_ON) {
  await m.goto(B + '/progress/'); await m.waitForSelector('#pgAcct:not([hidden])');
  ok(/0501234567|050•••4567|050/.test(await m.text('#pgAcct')) && await m.locator('#pgAcct [data-a="logout"]').count() === 1, '«تقدّمي»: signed in with the (masked) number, «خروج» and «احذف حسابي»');
  await m.click('#pgAcct [data-a="logout"]'); await m.waitForFunction(() => /ادخل برقم جوالك/.test(document.querySelector('#pgAcct').textContent));
  ok((await status(m, P1))[0] === 302, '«خروج» → the parts ask for the login again');
  } else { await m.ctx.request.post(B + '/api/auth/logout', { headers: { Origin: B, 'Content-Type': 'application/json' }, data: {} }); }

  // ---- codes: five wrong tries end the code ----
  const d = await device({ viewport: { width: 360, height: 760 }, isMobile: true, hasTouch: true });
  await d.goto(B + '/login/?next=' + encodeURIComponent(P1)); await d.waitForSelector('#fPhone:not([hidden])');
  await d.fill('#lgPhone', '0507776665'); await d.click('#fPhone .su-btn'); await d.waitForSelector('#fCode:not([hidden])');
  const good = lastCode().text.match(/\d{6}/)[0], bad6 = good === '123456' ? '654321' : '123456';
  for (let i = 0; i < 5; i++) { await d.evaluate(async (c) => fetch('/api/auth/verify', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ phone: '0507776665', code: c }) }), bad6); }
  const late = await d.evaluate(async (c) => (await fetch('/api/auth/verify', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ phone: '0507776665', code: c }) })).json(), good);
  ok(late.error === 'expired', 'after 5 wrong tries even the right code is refused (ask for a new one)');

  // ---- the account: sign in, delete it ----
  await d.goto(B + '/login/'); await d.waitForSelector('#fPhone:not([hidden])');
  await d.fill('#lgPhone', '0501112223'); await d.click('#fPhone .su-btn'); await d.waitForSelector('#fCode:not([hidden])');
  await d.fill('#lgCode', lastCode().text.match(/\d{6}/)[0]); await d.waitForURL((u) => new URL(u).pathname === '/courses/my/');
  if (LOGIN_ON) {
  await d.goto(B + '/progress/'); await d.waitForSelector('#pgAcct [data-a="delete"]');
  d.once('dialog', (x) => x.accept()); await d.click('#pgAcct [data-a="delete"]'); await d.waitForFunction(() => /حذفنا حسابك/.test(document.querySelector('#pgNotice').textContent));
  ok(/القرّاء: 1/.test(cli()) && (await status(d, P1))[0] === 302, '«احذف حسابي»: the number gone from the server, signed out');
  } else {
    await d.ctx.request.post(B + '/api/auth/delete', { headers: { Origin: B, 'Content-Type': 'application/json' }, data: {} });
    ok(/القرّاء: 1/.test(cli()) && (await status(d, P1))[0] === 302, 'delete the account (API): the number gone from the server, signed out');
  }

  // ---- what must never work ----
  await d.goto(B + '/login/?next=' + encodeURIComponent('//evil.example/x')); await d.waitForSelector('#fPhone:not([hidden])');
  await d.fill('#lgPhone', '0503334445'); await d.click('#fPhone .su-btn'); await d.waitForSelector('#fCode:not([hidden])');
  await d.fill('#lgCode', lastCode().text.match(/\d{6}/)[0]); await d.waitForURL((u) => new URL(u).pathname === '/courses/my/');
  ok(new URL(d.url()).host === new URL(B).host, 'next=//another-site is never followed (lands on /memos/)');
  const foreign = await d.ctx.request.post(B + '/api/auth/start', { headers: { Origin: 'https://evil.example', 'Content-Type': 'application/json' }, data: { phone: '0505556667' } });
  ok(foreign.status() === 403, 'another site cannot ask for codes');
  ok((await d.ctx.request.get(B + '/api/auth/check')).status() === 404, '/api/auth/check is not open from outside (Caddy only)');
  ok(/مو مطلوب/.test(cli('--off')) && (await status(d, P1))[0] === 200, 'from the server: «login --off» opens the memos again');

  ok(!errs.length, 'no script errors' + (errs.length ? ': ' + errs.join(' | ') : ''));
  await b.close(); server.close();
  console.log(bad ? `${bad} problem(s)` : 'readers\' login works end to end');
  process.exit(bad ? 1 : 0);
});
