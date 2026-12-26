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
  if (req.url.startsWith('/api/') || req.url.startsWith('/admin')) {   // like Caddy: /api/subscribe, and /admin + /api/admin/* with the internal token added
    if (!apiUp) { res.writeHead(502); return res.end(); }
    const up = http.request({ host: '127.0.0.1', port: API_PORT, path: req.url, method: req.method, headers: { ...req.headers, 'x-forwarded-for': '203.0.113.' + (Math.random() * 200 | 0), ...(/^\/(admin|api\/admin\/)/.test(req.url) ? { 'x-academy-admin': TOKEN } : {}) } }, (r) => { res.writeHead(r.statusCode, r.headers); r.pipe(res); });
    up.on('error', () => { res.writeHead(502); res.end(); }); return req.pipe(up);
  }
  let p = decodeURIComponent(req.url.split('?')[0].split('#')[0]); if (p.endsWith('/')) p += 'index.html';
  const f = path.join(DIST, p);
  if (!f.startsWith(DIST) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'content-type': TYPES[path.extname(f)] || 'application/octet-stream' }); fs.createReadStream(f).pipe(res);
});
const CAT = (() => { const c = {}; require('vm').runInNewContext(fs.readFileSync(path.join(DIST, 'assets', 'catalog.js'), 'utf8'), { window: c }); return c.CATALOG; })();
const SOON = CAT.memos[0].parts.filter((p) => !(p.read && !p.soon)).length, P2LIVE = CAT.memos[0].parts.some((p) => p.n === 2 && p.read && !p.soon);
let bad = 0; const ok = (c, m) => { console.log((c ? 'OK   ' : 'FAIL ') + m); if (!c) bad++; };
// a section: from the side menu, or on a phone from «المزيد» when it is not on the bar
const acct = async (p) => { await p.waitForFunction(() => ['#navSet', '#gear', '#navMore'].some((s) => { const e = document.querySelector(s); return e && e.getClientRects().length > 0; })); if (await p.isVisible('#navSet')) return p.click('#navSet'); if (await p.isVisible('#gear')) return p.click('#gear');
  await p.click('#navMore'); await p.click('#nsSet'); };
const tabTo = async (p, t) => { const b = p.locator('#tabs button[data-t=' + t + ']');
  if (await b.isVisible()) return b.click();
  await p.click('#navMore'); await p.click('#navSheet [data-go=' + t + ']'); };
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

  // the admin page (the test server plays Caddy here: it adds the token). The first owner's way in: a one-time link from the server
  const codeOf = (l) => l.trim().split('#join=')[1];
  const link = execFileSync('python3', ['-I', APP, 'owner-link', '--db', DB, '--name', 'mahdi']).toString();
  await p.goto(B + '/admin/'); await p.waitForSelector('#fLogin', { state: 'visible' });
  ok(!(await p.isVisible('#list')) && !(await p.isVisible('#acts')), 'admin: signed out → only the sign-in form');
  await p.fill('#lName', 'mahdi'); await p.fill('#lPass', 'wrong-password-1'); await p.click('#fLogin .btn');
  await p.waitForFunction(() => document.querySelector('#lErr').textContent.length > 0);
  ok(/غلط/.test(await text('#lErr')), 'admin: a wrong password says so');
  await p.goto('about:blank'); await p.goto(B + '/admin/#join=' + codeOf(link)); await p.waitForSelector('#jPass', { state: 'visible' });
  ok(await p.inputValue('#jUser') === 'mahdi' && /أهلًا/.test(await text('#jTitle')) && !/join=/.test(p.url()), 'one-time link: welcome by user name, and the code leaves the address bar');
  await p.fill('#jPass', 'short'); await p.click('#jBtn'); ok(/12 حرف/.test(await text('#jErr')), 'one-time link: a short password is refused');
  await p.fill('#jPass', 'Owner-Pass-2026!'); await p.fill('#jPass2', 'Owner-Pass-2026!'); await p.click('#jBtn'); await p.waitForSelector('#homeBox:not([hidden])');
  await p.waitForFunction(() => document.querySelector('#hTotal').textContent === '1');
  ok(await p.locator('#tabs button[data-t]:not([hidden])').count() === 7 && await p.isHidden('#tabs button[data-t=ann]') && /الرئيسية/.test(await text('#pageT')) && !(await p.isHidden('#hBackup')), 'owner: lands on «الرئيسية» (1 signed up), the side menu has its seven sections («الإعلانات» hidden until WhatsApp is linked)');
  await tabTo(p, 'subs'); await p.waitForSelector('.row');
  ok(await p.locator('.row').count() === 1 && /سارة/.test(await text('.row .who b')) && /\+966501234567/.test(await text('.row .ph')) && await p.locator('.row a[href^="https://wa.me/966501234567?text="]').count() === 1
    && /الجزء الثاني/.test(decodeURIComponent((await p.getAttribute('.row a[href^="https://wa.me/"]', 'href')).split('text=')[1])), 'admin: the person, the number and a WhatsApp button that opens with the ready message');
  await p.click('.row .ct'); await p.waitForSelector('.row .ct.on');
  await p.selectOption('#fSt', 'waiting'); await p.waitForSelector('#list .empty');
  ok(/st=waiting/.test(await p.getAttribute('#xl', 'href')), 'admin: «تواصلنا معه» marks the person; the «بانتظار التواصل» filter hides them, and Excel follows the filter');
  await p.selectOption('#fSt', ''); await p.waitForSelector('.row');
  ok(/الجزء الثاني/.test(await text('#rndL')) && /تواصلنا مع 1 من 1/.test(await text('#rndN')), 'admin: the bar says what this round is about and how many were told');
  await p.click('#rndNew'); await p.waitForSelector('#dlgIn:visible'); await p.fill('#dlgIn', 'الجزء الثالث'); await p.click('#dlgOk');
  await p.waitForFunction(() => /الجزء الثالث/.test(document.querySelector('#rndL').textContent));
  await p.waitForSelector('.row .ct:not(.on)');
  ok(/قبل: الجزء الثاني/.test(await text('.row .meta')) && /تواصلنا مع 0 من 1/.test(await text('#rndN')), '«جولة جديدة»: everyone waits again for the next thing, and the last round stays written on each person');
  const [dl] = await Promise.all([p.waitForEvent('download'), p.click('a[href="/api/admin/export.csv"]')]);
  ok(/^academy-subscribers-\d{8}\.csv$/.test(dl.suggestedFilename()), 'admin: «حمّل Excel» downloads the list');
  await p.click('.row .del'); await p.waitForSelector('#dlg:not([hidden])'); await p.click('#dlgOk'); await p.waitForSelector('.empty');
  ok(/ما سجّل أحد/.test(await text('#list')), 'admin: «حذف» removes the person');
  await tabTo(p, 'home'); await p.waitForFunction(() => /حذف/.test((document.querySelector('#log li') || {}).textContent || ''));
  ok(/mahdi/.test(await text('#me')) && /مالك/.test(await text('#me')) && /^mahdi · حذف \+96650•••4567/.test(await text('#log li')) && /^mahdi · حمّل Excel \(1 مسجّل\)/.test(await text('#log li:nth-child(2)')), 'admin: who is signed in (owner), and the log (who removed / downloaded what, number masked)');
  // the team: the owner invites a member, who opens the link on her own phone and chooses her password
  ok(!(await p.isVisible('#team')), 'owner: «الفريق» is its own tab, not under the list');
  await tabTo(p, 'log'); await p.waitForSelector('#logList li');
  await p.selectOption('#logKind', 'subs'); await p.waitForFunction(() => [...document.querySelectorAll('#logList li')].every((l) => /حذف|Excel|تواصل|جولة/.test(l.textContent)));
  ok(await p.locator('#logList li').count() === 4, '«السجل»: every action; the «المسجّلين» filter shows only its four');
  await tabTo(p, 'sys'); await p.waitForSelector('#sysRows .sysr'); await p.click('#bkNow'); await p.waitForSelector('#bkList .row');
  ok(await p.locator('#bkList a[href^="/api/admin/backup?f=academy-"]').count() >= 1, '«النظام»: «خذ نسخة الحين» → a backup to download');
  await tabTo(p, 'team'); await p.waitForSelector('#team', { state: 'visible' });
  ok(await p.isHidden('#subsBox') && !(await p.isDisabled('#rOwner input')), 'owner: the «الفريق» tab, and can still add the second owner');
  await acct(p); await p.waitForSelector('#side', { state: 'visible' });
  ok(await p.isVisible('#fPw') && await p.isVisible('#out'), 'settings: the side menu has the password and «خروج»');
  await p.keyboard.press('Escape'); await p.waitForSelector('#side', { state: 'hidden' });
  await p.fill('#iName', 'sara1'); await p.click('#fInv .btn'); await p.waitForFunction(() => document.querySelector('#iErr').textContent.length > 0);
  ok(/اسم الشخص/.test(await text('#iErr')), 'invite: a name with digits is refused (the person\'s name, not a username)');
  await p.fill('#iName', 'سارة العتيبي'); await p.waitForFunction(() => /sarot/.test(document.querySelector('#iPrev').textContent));
  ok(true, 'typing her name shows the username it will be, live: «sarot»');
  await p.click('#fInv .btn'); await p.waitForSelector('#nl', { state: 'visible' });
  const inv = await text('#nlL');
  await p.waitForFunction(() => /دعوة عضو بانتظار/.test(document.querySelector('#tList').textContent));
  ok(/#join=/.test(inv) && /سارة العتيبي/.test(await text('#nlT')) && /sarot/.test(await text('#nlT')) && /sarot/.test(await text('#tList')), 'owner types «سارة العتيبي» → the page makes the username from her name, 3 letters + 2: «sarot», with a one-time link');
  const ctx2 = await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }), q = await ctx2.newPage(); q.on('pageerror', (e) => errs.push(e.message));
  await q.goto(B + '/admin/#join=' + codeOf(inv)); await q.waitForSelector('#jPass', { state: 'visible' });
  ok(await q.inputValue('#jUser') === 'sarot' && /سارة/.test(await q.textContent('#jTitle')), 'her link: «أهلًا سارة», and her username «sarot» to keep');
  await q.fill('#jPass', 'Sara-Strong-123'); await q.fill('#jPass2', 'Sara-Strong-123'); await q.click('#jBtn'); await q.waitForSelector('#vMain', { state: 'visible' });
  ok(/سارة العتيبي/.test(await q.textContent('#me')) && /sarot/.test(await q.textContent('#me')) && /عضو/.test(await q.textContent('#me')) && !(await q.isVisible('#team')) && (await q.locator('#tabs button[data-t]:not([hidden])').count()) === 3 && (await q.locator('#tabs button[data-t=team]:not([hidden])').count()) === 0, 'member: signed in with her own password; the menu has «الرئيسية» and «المسجّلين» and «المهام» only');
  await acct(q); await q.click('#out'); await q.waitForSelector('#fLogin', { state: 'visible' });
  await q.fill('#lName', 'sarot'); await q.fill('#lPass', 'Sara-Strong-123'); await q.click('#fLogin .btn'); await q.waitForSelector('#vMain', { state: 'visible' });
  ok(true, 'member: «خروج», then back in with her name and password');
  await p.click('#reload'); await p.waitForSelector('[data-a="remove-user"][data-n="sarot"]');
  await p.click('[data-a="remove-user"][data-n="sarot"]'); await p.click('#dlgOk');
  await p.waitForFunction(() => !document.querySelector('[data-n="sarot"]'));
  await q.click('#reload'); await q.waitForSelector('#fLogin', { state: 'visible', timeout: 5000 });
  ok(true, 'owner removes her: she is out at once');
  await ctx2.close();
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

  await open('/'); ok(await p.isVisible('#signup .su-form') && await p.$eval('#signup', (e) => e.previousElementSibling.id) === 'latest' && await p.locator('.hero-cta a[href="#signup"]').count() === 1, 'home: the form right after the newest memos, and «نبّهني بالجديد» in the hero leads to it');
  const ticked = () => p.evaluate(() => [...document.querySelectorAll('#signup input[name=interests]:checked')].map((i) => i.value).join(','));
  await open('/memos/'); ok(await p.isVisible('#signup .su-form') && await ticked() === 'parts,memos' && /المذكرات/.test(await text('#signup h2')), 'memos page: its own form, parts + new memos ticked');
  await open('/courses/'); ok(await ticked() === 'courses' && /قادمة|قريبًا/.test(await text('.page-head')) && await p.locator('.nav a.cur[href$="courses/index.html"]').count() === 1, 'courses page: «قادمة», only «الدورات التدريبية» ticked, «الدورات» in the menu');
  await open('/courses/?i=parts'); ok(await ticked() === 'parts', 'a ?i= link still picks the ticks');
  await open('/memos/automation-from-zero/'); ok(await p.locator('.prow.off a[href$="subscribe/index.html?i=parts"]').count() === SOON, `memo page: «نبّهني» on the ${SOON} coming part(s)`);
  await open('/memos/automation-from-zero/part-1/'); ok(await p.locator(P2LIVE ? '.next-notify[href$="part-2/index.html"]' : '.next-notify[href$="subscribe/index.html?i=parts"]').count() === 1, P2LIVE ? 'end of part 1: «اقرأ الجزء الثاني»' : 'end of part 1: «نبّهني» (part 2 held back)');
  if (P2LIVE) { await open('/memos/automation-from-zero/part-2/'); ok(await p.locator('.next-notify[href$="subscribe/index.html?i=parts"]').count() === 1, 'end of part 2: «نبّهني أول ما ينزل» (part 3)'); }
  ok(!errs.length, 'no script errors' + (errs.length ? ': ' + errs.join(' | ') : ''));
  await b.close(); server.close(); api.kill();
  fs.rmSync(TMPD, { recursive: true, force: true });
  console.log(bad ? `${bad} problem(s)` : 'signup works end to end');
  process.exit(bad ? 1 : 0);
});
