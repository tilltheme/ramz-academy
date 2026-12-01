// أكاديمية رمـز — the signup form end to end: the real receiver (deploy/subscribe/app.py) behind the site, like on the server.
// Usage: npm run check-signup   (or: NODE_PATH=/opt/node22/lib/node_modules node tools/check-signup.js)
// Empty form → errors; Arabic digits → saved as +966…; same phone again → updated; ?i=parts → only that interest;
// receiver down → a clear message; the «نبّهني» links lead here. Uses a throwaway database.
const path = require('path'), http = require('http'), fs = require('fs'), os = require('os'), { spawn, execFileSync } = require('child_process');
const { chromium } = require('playwright');
const DIST = path.resolve(__dirname, '..', 'site'), APP = path.resolve(__dirname, '..', 'deploy', 'subscribe', 'app.py');
const TMPD = fs.mkdtempSync(path.join(os.tmpdir(), 'signup-')), DB = path.join(TMPD, 'subscribers.db'), TOKEN = require('crypto').randomBytes(32).toString('hex'), API_PORT = 20000 + Math.floor(Math.random() * 20000);
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.png': 'image/png', '.woff2': 'font/woff2', '.pdf': 'application/pdf', '.xml': 'application/xml' };
let apiUp = true;
const server = http.createServer((req, res) => {
  if (req.url.startsWith('/api/') || req.url.startsWith('/admin')) {   // like Caddy: /api/subscribe, and /admin + /api/admin/* after a password (signed in as «sara»)
    if (!apiUp) { res.writeHead(502); return res.end(); }
    const up = http.request({ host: '127.0.0.1', port: API_PORT, path: req.url, method: req.method, headers: { ...req.headers, 'x-forwarded-for': '203.0.113.' + (Math.random() * 200 | 0), ...(/^\/(admin|api\/admin\/)/.test(req.url) ? { 'x-academy-admin': TOKEN, 'x-academy-user': 'sara' } : {}) } }, (r) => { res.writeHead(r.statusCode, r.headers); r.pipe(res); });
    up.on('error', () => { res.writeHead(502); res.end(); }); return req.pipe(up);
  }
  let p = decodeURIComponent(req.url.split('?')[0].split('#')[0]); if (p.endsWith('/')) p += 'index.html';
  const f = path.join(DIST, p);
  if (!f.startsWith(DIST) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'content-type': TYPES[path.extname(f)] || 'application/octet-stream' }); fs.createReadStream(f).pipe(res);
});
let bad = 0; const ok = (c, m) => { console.log((c ? 'OK   ' : 'FAIL ') + m); if (!c) bad++; };
fs.writeFileSync(path.join(TMPD, 'token'), TOKEN);
const api = spawn('python3', ['-I', APP, 'serve', '--db', DB, '--port', String(API_PORT), '--admin-token-file', path.join(TMPD, 'token')], { stdio: 'ignore' });
process.on('exit', () => { try { api.kill(); } catch (_) {} });   // never leave a receiver behind, even on a crash
process.on('uncaughtException', (e) => { console.error(e); process.exit(1); });

server.listen(0, async () => {
  await new Promise((r) => setTimeout(r, 800));
  const B = `http://localhost:${server.address().port}`, b = await chromium.launch(), errs = [];
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const p = await ctx.newPage(); p.on('pageerror', (e) => errs.push(e.message));
  const open = async (u) => { await p.goto(B + u); await p.waitForFunction(() => document.body.dataset.ready === '1'); };
  const text = (s) => p.locator(s).first().textContent();

  await open('/subscribe/');
  await p.click('.su-btn');
  ok((await text('#suNameErr')).length > 0 && (await text('#suPhoneErr')).length > 0 && (await text('#suConsentErr')).length > 0, 'empty form: name, phone and consent errors');
  ok(await p.evaluate(() => document.activeElement.id === 'suName'), 'empty form: focus goes to the name');
  await p.fill('#suName', 'سارة العتيبي'); await p.fill('#suPhone', '٠٥٠١٢٣٤٥٦٧'); await p.check('.su-consent input', { force: true });
  await p.waitForTimeout(2700); await p.click('.su-btn');
  await p.waitForSelector('.su-done:not([hidden])', { timeout: 5000 }).catch(() => {});
  ok(/تم تسجيلك يا سارة العتيبي/.test(await text('.su-done b')) && /\+966501234567/.test(await text('.su-done p')), 'Arabic digits: registered as +966501234567, thanks by name');
  const csv = execFileSync('python3', ['-I', APP, 'export', '--db', DB]).toString();
  ok(/سارة العتيبي/.test(csv) && /\+966501234567/.test(csv) && /أجزاء المذكرات القادمة، المذكرات الجديدة، الدورات التدريبية/.test(csv) && /\/subscribe\//.test(csv), 'saved on the server with all three interests and the page');
  await p.click('.su-done button'); await p.fill('#suName', 'سارة'); await p.waitForTimeout(300); await p.click('.su-btn');
  await p.waitForSelector('.su-done:not([hidden])', { timeout: 5000 }).catch(() => {});
  ok(/حدّثنا بياناتك يا سارة/.test(await text('.su-done b')), 'same phone again: updated, not doubled');
  ok((execFileSync('python3', ['-I', APP, 'stats', '--db', DB]).toString().match(/المسجّلين: (\d+)/) || [])[1] === '1', 'one person in the list');

  // the admin page (the test server plays Caddy here: password given, token and user name added)
  await p.goto(B + '/admin/'); await p.waitForSelector('.row');
  ok(await p.locator('.row').count() === 1 && /سارة/.test(await text('.row .who b')) && /\+966501234567/.test(await text('.row .ph')) && await p.locator('.row a[href="https://wa.me/966501234567"]').count() === 1, 'admin: the person, the number and a WhatsApp button');
  const [dl] = await Promise.all([p.waitForEvent('download'), p.click('a[href="/api/admin/export.csv"]')]);
  ok(/^academy-subscribers-\d{8}\.csv$/.test(dl.suggestedFilename()), 'admin: «حمّل Excel» downloads the list');
  p.once('dialog', (d) => d.accept()); await p.click('.row .del'); await p.waitForSelector('.empty');
  ok(/ما سجّل أحد/.test(await text('#list')), 'admin: «حذف» removes the person');
  await p.waitForFunction(() => document.querySelectorAll('#log li').length === 2);
  ok(/sara/.test(await text('#me')) && /^sara · حذف \+96650•••4567/.test(await text('#log li')) && /^sara · حمّل Excel \(1 مسجّل\)/.test(await text('#log li:nth-child(2)')), 'admin: who is signed in, and the log (who removed / downloaded what, number masked)');
  const direct = await new Promise((r) => http.get({ host: '127.0.0.1', port: API_PORT, path: '/api/admin/list' }, (res) => r(res.statusCode)));
  ok(direct === 404, 'admin: closed without the token (going around Caddy gets nothing)');

  await open('/subscribe/?i=parts');
  ok(JSON.stringify(await p.evaluate(() => [...document.querySelectorAll('input[name=interests]:checked')].map((i) => i.value))) === '["parts"]', '?i=parts: only «أجزاء المذكرات القادمة» is ticked');
  ok(await p.evaluate(() => !!document.querySelector('.su-seen')), 'a returning visitor sees «سجّلت معنا من قبل»');

  apiUp = false; await open('/subscribe/');
  await p.fill('#suName', 'نورة'); await p.fill('#suPhone', '0561111111'); await p.check('.su-consent input', { force: true });
  await p.waitForTimeout(2700); await p.click('.su-btn'); await p.waitForTimeout(800);
  ok(/ما قدرنا نسجلك الحين/.test(await text('.su-msg')) && await p.isVisible('.su-form'), 'receiver down: a clear message, the form stays');
  apiUp = true;

  await open('/'); ok(await p.isVisible('#signup .su-form'), 'home: the form is on the page');
  await open('/memos/automation-from-zero/'); ok(await p.locator('.prow.off a[href$="subscribe/index.html?i=parts"]').count() === 2, 'memo page: «نبّهني» on both coming parts');
  await open('/memos/automation-from-zero/part-1/'); ok(await p.locator('.next-notify[href$="subscribe/index.html?i=parts"]').count() === 1, 'end of part 1: «نبّهني أول ما ينزل»');
  ok(!errs.length, 'no script errors' + (errs.length ? ': ' + errs.join(' | ') : ''));
  await b.close(); server.close(); api.kill();
  fs.rmSync(TMPD, { recursive: true, force: true });
  console.log(bad ? `${bad} problem(s)` : 'signup works end to end');
  process.exit(bad ? 1 : 0);
});
