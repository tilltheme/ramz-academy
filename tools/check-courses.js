// أكاديمية رمـز — courses end to end: the real receiver (deploy/subscribe/app.py, with ACADEMY_COURSES_TEST=1: the example
// course and a pretend payment page) behind a proxy that does what Caddy does (academy-subscribe.caddy.tmpl). Throwaway
// database; codes go to a test outbox, nothing reaches Taqnyat or a payment company.
// The list (only with «?preview» while courses.json is not live) → register (name, mobile, email) → pay → «تم تسجيلك» →
// sign in with the same number → «دوراتي». Owners: who registered, «تم الدفع» by hand, each session's links, which only
// the paid person sees. The login button shows on the courses pages only; the memos stay open.
// Usage: npm run check-courses   (or: NODE_PATH=/opt/node22/lib/node_modules node tools/check-courses.js)
const path = require('path'), http = require('http'), fs = require('fs'), os = require('os'), { spawn, execFileSync } = require('child_process');
const { chromium } = require('playwright');
const DIST = path.resolve(__dirname, '..', 'site'), APP = path.resolve(__dirname, '..', 'deploy', 'subscribe', 'app.py');
const TMPD = fs.mkdtempSync(path.join(os.tmpdir(), 'courses-')), DB = path.join(TMPD, 'subscribers.db'), OUT = path.join(TMPD, 'outbox.jsonl'), KEYF = path.join(TMPD, 'sms-key');
const TOKEN = require('crypto').randomBytes(32).toString('hex'), API_PORT = 20000 + Math.floor(Math.random() * 20000);
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.json': 'application/json', '.png': 'image/png', '.woff2': 'font/woff2', '.pdf': 'application/pdf' };
// the paths the Caddy snippet sends to the receiver (the pretend payment page too: it exists only in test mode)
const API = ['/api/auth/start', '/api/auth/verify', '/api/auth/me', '/api/auth/logout', '/api/auth/delete', '/api/courses/register', '/api/courses/status', '/api/courses/mine', '/api/courses/pay/test', '/api/health'];
const snippet = fs.readFileSync(path.resolve(__dirname, '..', 'deploy', 'subscribe', 'academy-subscribe.caddy.tmpl'), 'utf8');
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
  if (API.includes(p)) return relay(req, res);
  if (p === '/assets/courses.json') { res.writeHead(200, { 'content-type': 'application/json' }); return fs.createReadStream(FIX).pipe(res); }
  if (p.startsWith('/admin') || p.startsWith('/api/admin/')) return relay(req, res, { 'x-academy-admin': TOKEN });
  if (p.startsWith('/api/')) { res.writeHead(404); return res.end(); }
  file(req, res);
});
let bad = 0; const ok = (c, m) => { console.log((c ? 'OK   ' : 'FAIL ') + m); if (!c) bad++; };
fs.writeFileSync(path.join(TMPD, 'token'), TOKEN); fs.writeFileSync(KEYF, 'test-taqnyat-bearer-0123456789');
// the example course is a test fixture (the public courses.json has none): the pages and the receiver both get it
const FIX = path.resolve(__dirname, 'fixtures', 'courses-example.json'), COURSES = JSON.parse(fs.readFileSync(FIX, 'utf8')), C0 = COURSES.courses[0];
const SITE2 = path.join(TMPD, 'site'); fs.mkdirSync(path.join(SITE2, 'assets'), { recursive: true }); fs.copyFileSync(FIX, path.join(SITE2, 'assets', 'courses.json'));
const api = spawn('python3', ['-I', APP, 'serve', '--db', DB, '--port', String(API_PORT), '--admin-token-file', path.join(TMPD, 'token'), '--sms-key-file', KEYF],
  { stdio: 'ignore', env: { ...process.env, ACADEMY_SMS_OUTBOX: OUT, ACADEMY_COURSES_TEST: '1', ACADEMY_SITE_DIR: SITE2 } });
process.on('exit', () => { try { api.kill(); } catch (_) {} });
process.on('uncaughtException', (e) => { console.error(e); process.exit(1); });
const lastCode = () => { const l = fs.existsSync(OUT) ? fs.readFileSync(OUT, 'utf8').trim().split('\n').filter(Boolean) : []; return l.length ? JSON.parse(l[l.length - 1]).text.match(/\d{6}/)[0] : ''; };

server.listen(0, async () => {
  await new Promise((r) => setTimeout(r, 900));
  const B = `http://localhost:${server.address().port}`, b = await chromium.launch(), errs = [];
  const device = async (opt) => { const ctx = await b.newContext(opt); const p = await ctx.newPage(); p.on('pageerror', (e) => errs.push(e.message)); p.ctx = ctx;
    p.text = async (s) => ((await p.locator(s).first().textContent()) || '').replace(/\s+/g, ' ').trim(); return p; };
  const ready = (p) => p.waitForFunction(() => document.body.dataset.ready === '1');
  const m = await device({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

  ok(['/api/courses/register', '/api/courses/status', '/api/courses/mine'].every((x) => snippet.includes(x)) && !snippet.includes('/api/courses/pay/test'),
    'Caddy snippet: register, status and «دوراتي» go to the receiver; the pretend payment page does not');

  // ---- the memos stay open, and the login button lives in the courses only ----
  for (const u of ['/', '/memos/', '/memos/automation-from-zero/part-1/']) {
    await m.goto(B + u); await ready(m); await m.waitForTimeout(400);
    ok((await m.locator('.top .hd-in').count()) === 0, `no «تسجيل الدخول» outside the courses: ${u}`);
  }
  // not live yet (courses.json «live: false»): the four tracks «قريبًا», no list; «تسجيل الدخول» in the header all the same
  await m.goto(B + '/courses/'); await ready(m); await m.waitForSelector('.top .hd-in:not([hidden])');
  ok(COURSES.live || (await m.locator('.track').count() === 4 && await m.isHidden('#crList') && /تسجيل الدخول/.test(await m.text('.top .hd-in'))), 'courses not live: the four tracks «قريبًا», no list, «تسجيل الدخول» in the header');

  // ---- the list (preview) ----
  await m.goto(B + '/courses/?preview'); await ready(m); await m.waitForSelector('.top .hd-in:not([hidden])');
  ok(/تسجيل الدخول/.test(await m.text('.top .hd-in')) && /next=%2Fcourses%2Fmy%2F/.test(await m.getAttribute('.top .hd-in', 'href')), 'courses page: «تسجيل الدخول» in the header, to «دوراتي» after');
  ok(await m.locator('.course').count() === COURSES.courses.length && (await m.text('.course h2')) === C0.title, 'the course card: its title');
  ok(await m.locator('.course-topics li').count() === C0.topics.length && await m.locator('.course-dates li').count() === C0.sessions.length, 'its topics and its dates');
  ok(new RegExp(String(C0.price)).test(await m.text('.course-price')) && /دورة مثال/.test(await m.text('.course-tags')), 'its price, and «دورة مثال» on the example');
  ok(/الأحد/.test(await m.text('.course-dates li')) && /7:00/.test(await m.text('.course-dates li small')), 'dates in Riyadh time (Sunday 7:00 PM)');
  ok(await m.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'phone: nothing wider than the screen');

  // ---- register ----
  await m.click('.course-buy .btn'); await m.waitForSelector('#fReg', { state: 'visible' });
  ok(/c=example-automation-basics/.test(m.url()) && new RegExp(String(C0.price)).test(await m.text('#rSum .course-price')), 'register: the course and its price');
  ok(new RegExp(C0.title).test(await m.text('#rSum h2')), 'register: the course summary beside the form');
  await m.click('#fReg .su-btn');
  ok(/اسمك/.test(await m.text('#rNameErr')) && /05/.test(await m.text('#rPhoneErr')) && /بريدك/.test(await m.text('#rEmailErr')) && /توافق/.test(await m.text('#rOkErr')), 'register: empty → each field says what it needs');
  await m.fill('#rName', 'سارة القحطاني'); await m.fill('#rPhone', '0501234567'); await m.fill('#rEmail', 'not-an-email'); await m.check('#rOk'); await m.click('#fReg .su-btn');
  ok(/بريدك/.test(await m.text('#rEmailErr')) && /register/.test(m.url()), 'register: a wrong email is refused');
  await m.fill('#rEmail', 'Sara@Example.com');
  await Promise.all([m.waitForURL(/\/api\/courses\/pay\/test/), m.click('#fReg .su-btn')]);
  ok(true, 'register → the payment page');
  // not paid yet: the status page says «بانتظار الدفع»
  const u = new URL(m.url()), e = u.searchParams.get('e'), t = u.searchParams.get('t');
  const st = await m.ctx.request.get(B + '/api/courses/status?e=' + e + '&t=' + t); ok((await st.json()).status === 'pending', 'before paying: pending');
  ok((await m.ctx.request.get(B + '/api/courses/status?e=' + e + '&t=wrong-token-123')).status() === 404, 'the status needs the registration\'s own token');
  await Promise.all([m.waitForURL(/\/courses\/done\//), m.click('#payNow')]); await ready(m); await m.waitForSelector('#dBox h1');
  ok(/تم تسجيلك/.test(await m.text('#dBox h1')) && new RegExp(C0.title).test(await m.text('#dBox')) , 'paid → «تم تسجيلك بالدورة»');
  ok(/تسجيل الدخول لمتابعة الدورة/.test(await m.text('#dBox .btn')), '«تسجيل الدخول لمتابعة الدورة»');

  // ---- sign in with the same number → «دوراتي» ----
  await m.click('#dBox .btn'); await m.waitForSelector('#fPhone:not([hidden])');
  await m.fill('#lgPhone', '0501234567'); await m.click('#fPhone .su-btn'); await m.waitForSelector('#fCode:not([hidden])');
  await Promise.all([m.waitForURL((x) => new URL(x).pathname === '/courses/my/'), m.fill('#lgCode', lastCode())]); await ready(m);
  await m.waitForSelector('.course');
  ok(new RegExp(C0.title).test(await m.text('.course h2')) && await m.isVisible('#myOut'), '«دوراتي»: the course, and «خروج»');
  ok(/الرابط ينزل قبل الجلسة/.test(await m.text('.my-next')) && await m.locator('.my-sess li').count() === C0.sessions.length, 'no links yet: «الرابط ينزل قبل الجلسة», every session listed');
  await m.goto(B + '/courses/?preview'); await ready(m); await m.waitForSelector('.top .hd-in:not([hidden])');
  ok(/دوراتي/.test(await m.text('.top .hd-in')), 'signed in: the header says «دوراتي»');

  // registering again with the same number, already paid → «أنت مسجّل»
  const again = await m.ctx.request.post(B + '/api/courses/register', { headers: { Origin: B, 'Content-Type': 'application/json' },
    data: { course: C0.slug, name: 'سارة', phone: '0501234567', email: 'sara@example.com', consent: true } });
  ok((await again.json()).already === true, 'the same number again, paid: «أنت مسجّل», no second charge');

  // ---- owners: who registered, «تم الدفع» by hand, the sessions' links ----
  const link = execFileSync('python3', ['-I', APP, 'owner-link', '--db', DB, '--name', 'mahdi']).toString();
  const d = await device({ viewport: { width: 1280, height: 900 } });
  await d.goto(B + '/admin/#join=' + link.trim().split('#join=')[1]); await d.waitForSelector('#jPass', { state: 'visible' });
  await d.fill('#jPass', 'Owner-Pass-2026!'); await d.fill('#jPass2', 'Owner-Pass-2026!'); await d.click('#jBtn'); await d.waitForSelector('#tabs:not([hidden])');
  // someone else registers; no payment yet
  await d.ctx.request.post(B + '/api/courses/register', { headers: { Origin: B, 'Content-Type': 'application/json' },
    data: { course: C0.slug, name: 'خالد', phone: '0559876543', email: 'k@example.com', consent: true } });
  await d.click('#tabs button[data-t=courses]'); await d.waitForSelector('#coursesBox .crs');
  ok(await d.locator('#coursesBox .row').count() === 2 && /1 دفع/.test(await d.text('#coursesBox .crs .sub')) && /1 بانتظار الدفع/.test(await d.text('#coursesBox .crs .sub')), 'admin «الدورات»: two registrations, one paid, one waiting');
  ok(/sara@example.com/.test(await d.text('#coursesBox')) && await d.locator('#coursesBox a[href="https://wa.me/966559876543"]').count() === 1, 'admin: the email and a WhatsApp button');
  d.once('dialog', (x) => x.accept()); await d.click('#coursesBox .crPaid'); await d.waitForFunction(() => !document.querySelector('#coursesBox .crPaid'));
  ok(/2 دفع/.test(await d.text('#coursesBox .crs .sub')), 'admin: «تم الدفع» marks him paid');
  await d.fill('#coursesBox .crl:nth-child(1) [name=live]', 'http://not-safe.example/x'); await d.click('#coursesBox .crlinks .btn');
  await d.waitForFunction(() => document.querySelector('#crErr').textContent.length > 0);
  ok(/https/.test(await d.text('#crErr')), 'admin: a link that is not https:// is refused');
  await d.fill('#coursesBox .crl:nth-child(1) [name=live]', 'https://zoom.us/j/123456789');
  await d.fill('#coursesBox .crl:nth-child(1) [name=rec]', 'https://example.com/rec/1');
  await d.click('#coursesBox .crlinks .btn'); await d.waitForFunction(() => /انحفظت/.test(document.querySelector('#crErr').textContent));
  ok(true, 'admin: the first session\'s live link and recording saved');

  // the paid person sees them; the public files and a stranger never do
  await m.goto(B + '/courses/my/'); await ready(m); await m.waitForSelector('.my-next .btn');
  ok((await m.getAttribute('.my-next .btn', 'href')) === 'https://zoom.us/j/123456789' && /ادخل البث/.test(await m.text('.my-next .btn')), '«دوراتي»: «ادخل البث» with the link');
  ok(await m.locator('.my-sess a[href="https://example.com/rec/1"]').count() === 1, '«دوراتي»: «شاهد التسجيل» with the recording');
  ok(!fs.readFileSync(path.join(DIST, 'assets', 'courses.json'), 'utf8').includes('zoom.us'), 'the links are not in the public files');
  const s = await device({ viewport: { width: 1280, height: 900 } });
  ok((await s.ctx.request.get(B + '/api/courses/mine')).status() === 401, 'signed out: «دوراتي» answers 401');
  await s.goto(B + '/courses/my/'); await s.waitForURL((x) => new URL(x).pathname.startsWith('/login/'));
  ok(/next=%2Fcourses%2Fmy%2F/.test(s.url()), 'signed out: «دوراتي» sends you to the login, and back after');
  // a person who signs in but never paid: no courses
  await s.fill('#lgPhone', '0533334444'); await s.click('#fPhone .su-btn'); await s.waitForSelector('#fCode:not([hidden])');
  await Promise.all([s.waitForURL((x) => new URL(x).pathname === '/courses/my/'), s.fill('#lgCode', lastCode())]); await ready(s); await s.waitForSelector('#myList h1');
  ok(/ما عندك دورات/.test(await s.text('#myList h1')) && !(await s.content()).includes('zoom.us'), 'signed in, never paid: «ما عندك دورات», no links');

  // ---- without the test mode, the example course can't be registered for ----
  const strict = spawn('python3', ['-I', APP, 'serve', '--db', path.join(TMPD, 'b.db'), '--port', String(API_PORT + 1)], { stdio: 'ignore', env: { ...process.env, ACADEMY_SITE_DIR: SITE2 } });
  await new Promise((r) => setTimeout(r, 900));
  const res = await new Promise((r) => { const q = http.request({ host: '127.0.0.1', port: API_PORT + 1, path: '/api/courses/register', method: 'POST', headers: { 'Content-Type': 'application/json', Origin: 'http://localhost' } },
    (x) => { let t = ''; x.on('data', (c) => (t += c)); x.on('end', () => r([x.statusCode, t])); }); q.end(JSON.stringify({ course: C0.slug, name: 'سارة', phone: '0501234567', email: 'sara@example.com', consent: true })); });
  const pay = await new Promise((r) => http.get({ host: '127.0.0.1', port: API_PORT + 1, path: '/api/courses/pay/test?e=x&t=y' }, (x) => { x.resume(); r(x.statusCode); }));
  strict.kill();
  ok(res[0] === 404 && /course/.test(res[1]) && pay === 404, 'on the server (no test mode): the example course is closed, and there is no pretend payment page');

  ok(!errs.length, 'no script errors' + (errs.length ? ': ' + errs.join(' | ') : ''));
  await b.close(); server.close();
  console.log(bad ? `\n${bad} problem(s)` : '\ncourses work end to end');
  process.exit(bad ? 1 : 0);
});
