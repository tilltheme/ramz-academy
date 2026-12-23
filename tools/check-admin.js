// أكاديمية رمـز — the admin page's team and content tools (phase 2, 23 Dec 2026): the real receiver (deploy/subscribe/app.py)
// behind a small proxy that adds the admin token like Caddy does. Throwaway database; email alerts are written to a test outbox
// (ACADEMY_MAIL_OUTBOX), nothing reaches a mail server or Claude.
// Owner invites a writer and a reviewer by their names (the page picks khaka, nouma) → each joins → their emails for alerts →
// the writer's report alerts the reviewers → the reviewer sets a finding aside with a reason, comments, approves (the writer
// is alerted) → a second version compares with the first → the reviewer can't see the signup list or the team → the owner sees
// last sign-ins, pauses and brings back an account, signs someone out everywhere → a monthly Claude cap stops new checks.
// Usage: npm run check-admin   (or: NODE_PATH=/opt/node22/lib/node_modules node tools/check-admin.js)
const path = require('path'), http = require('http'), fs = require('fs'), os = require('os'), { spawn, execFileSync } = require('child_process');
const { chromium } = require('playwright');
const DIST = path.resolve(__dirname, '..', 'site'), APP = path.resolve(__dirname, '..', 'deploy', 'subscribe', 'app.py');
const TMPD = fs.mkdtempSync(path.join(os.tmpdir(), 'admin-')), DB = path.join(TMPD, 'subscribers.db'), OUT = path.join(TMPD, 'outbox.jsonl');
const SMTPF = path.join(TMPD, 'smtp'), AKEY = path.join(TMPD, 'claude-key');
const TOKEN = require('crypto').randomBytes(32).toString('hex'), API_PORT = 20000 + Math.floor(Math.random() * 20000);
const relay = (req, res) => {
  const up = http.request({ host: '127.0.0.1', port: API_PORT, path: req.url, method: req.method, headers: { ...req.headers, 'x-academy-admin': TOKEN } },
    (r) => { res.writeHead(r.statusCode, r.headers); r.pipe(res); });
  up.on('error', () => { res.writeHead(502); res.end(); }); req.pipe(up);
};
const server = http.createServer((req, res) => {
  const p = req.url.split('?')[0];
  if (p.startsWith('/admin') || p.startsWith('/api/admin/')) return relay(req, res);
  const f = path.join(DIST, decodeURIComponent(p));
  if (!f.startsWith(DIST) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200); fs.createReadStream(f).pipe(res);
});
let bad = 0; const ok = (c, m) => { console.log((c ? 'OK   ' : 'FAIL ') + m); if (!c) bad++; };
fs.writeFileSync(path.join(TMPD, 'token'), TOKEN); fs.writeFileSync(SMTPF, JSON.stringify({ host: 'smtp.example.com', port: 587, user: 'academy@example.com', password: 'x', from: 'academy@example.com' })); fs.writeFileSync(AKEY, 'sk-ant-test-0123456789');
const api = spawn('python3', ['-I', APP, 'serve', '--db', DB, '--port', String(API_PORT), '--admin-token-file', path.join(TMPD, 'token'), '--smtp-file', SMTPF, '--api-key-file', AKEY],
  { stdio: 'ignore', env: { ...process.env, ACADEMY_MAIL_OUTBOX: OUT, ACADEMY_API_URL: 'http://127.0.0.1:9/never' } });
process.on('exit', () => { try { api.kill(); } catch (_) {} });
process.on('uncaughtException', (e) => { console.error(e); process.exit(1); });
const mails = () => (fs.existsSync(OUT) ? fs.readFileSync(OUT, 'utf8').trim().split('\n').filter(Boolean).map((l) => JSON.parse(l)) : []);
const sql = (q) => execFileSync('python3', ['-I', '-c', 'import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); c.execute(sys.argv[2]); c.commit()', DB, q]);
const report = (titles) => ({ verdict: 'needs_work', counts: { block: 0, major: titles.length, minor: 0 }, summary: 'تجربة',
  findings: titles.map((t, i) => ({ rule: 'LG-03', title: 'لغة', severity: 'major', page: i + 3, quote: t, problem: 'مشكلة', fix: 'إصلاح', by: 'ai' })), passes: [] });

server.listen(0, async () => {
  await new Promise((r) => setTimeout(r, 900));
  const B = `http://localhost:${server.address().port}`, b = await chromium.launch(), errs = [];
  const device = async (w) => { const ctx = await b.newContext({ viewport: { width: w, height: 900 } }); const p = await ctx.newPage(); p.on('pageerror', (e) => errs.push(e.message));
    p.text = async (s) => ((await p.locator(s).first().textContent()) || '').replace(/\s+/g, ' ').trim();
    p.call = (a, body) => p.evaluate(async ([a, body]) => { const r = await fetch('/api/admin/' + a, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      return Object.assign({ status: r.status }, await r.json().catch(() => ({}))) }, [a, body]); return p; };
  const join = async (p, link, pw) => { await p.goto(B + '/admin/#join=' + link.split('#join=')[1]); await p.waitForSelector('#jPass', { state: 'visible' });
    await p.fill('#jPass', pw); await p.fill('#jPass2', pw); await p.click('#jBtn'); await p.waitForSelector('#vMain', { state: 'visible' }); };
  const myEmail = async (p, em) => { await p.click(await p.isVisible('#navSet') ? '#navSet' : '#gear'); await p.fill('#myEm', em); await p.click('#fMyEm .btn');
    await p.waitForSelector('#toast:not([hidden])'); await p.keyboard.press('Escape'); };

  // ---- the owner adds a writer and a reviewer by their names ----
  const o = await device(1280);
  await join(o, execFileSync('python3', ['-I', APP, 'owner-link', '--db', DB, '--name', 'mahdi', '--display', 'مهدي']).toString(), 'Owner-Pass-2026!');
  await myEmail(o, 'owner@example.com');
  await o.click('#tabs button[data-t=team]'); await o.waitForSelector('#fInv');
  const invite = async (name, role) => { await o.fill('#iName', name); await o.check(`#fInv input[value=${role}]`); await o.click('#fInv .btn');
    await o.waitForFunction((n) => document.querySelector('#nlT').textContent.includes(n), name); return [await o.text('#nlL'), (await o.text('#nlT')).match(/[a-z0-9]+$/)[0]]; };
  const [wLink, wUser] = await invite('خالد الكاتب', 'writer'), [rLink, rUser] = await invite('نورة المراجعة', 'reviewer');
  ok(wUser === 'khaka' && rUser === 'nouma', 'usernames from the names, 3 letters of the first + 2 of the second: khaka (writer), nouma (reviewer)');
  const w = await device(390), r = await device(1280);
  await join(w, wLink, 'Writer-Pass-2026!'); await join(r, rLink, 'Review-Pass-2026!');
  ok(await r.isHidden('#tabs') && await r.isVisible('#contentBox') && /مراجع محتوى/.test(await r.text('#me')), 'reviewer: «المحتوى» only, no menu');
  ok((await r.call('list')).status === 403 && (await r.call('team')).status === 403 && (await r.call('log')).status === 403, 'reviewer: the signup list, the team and the log are closed on the server');
  await myEmail(w, 'writer@example.com'); await myEmail(r, 'reviewer@example.com');

  // ---- the writer's report alerts the reviewers ----
  const before = mails().length;
  const s1 = await w.call('content/save', { title: 'الجزء الثاني', file: 'p2.pdf', memo: 'automation-from-zero', part: 2, pages: 24, guidelines: '2.0', report: report(['جملة أولى', 'جملة ثانية']) });
  await new Promise((res) => setTimeout(res, 500));
  const a1 = mails().slice(before);
  ok(s1.ok && a1.some((m) => m.to === 'owner@example.com') && a1.some((m) => m.to === 'reviewer@example.com') && a1.every((m) => /تقرير جديد/.test(m.subject) && /خالد الكاتب/.test(m.text) && /\/admin\//.test(m.text)), 'a writer\'s new report: an email to the owner and the reviewer');

  // ---- the reviewer: sets a finding aside, comments, approves ----
  await r.click('#tabs button[data-t=content]').catch(() => {}); await r.reload(); await r.waitForSelector('#cList .crow'); await r.click('#cList .crow'); await r.waitForSelector('#cRep:not([hidden]) .fd');
  await r.locator('.fd .fa .btn').first().click(); await r.waitForSelector('#dlgIn:not([hidden])'); await r.fill('#dlgIn', 'مقصودة في هذا الجزء'); await r.click('#dlgOk');
  await r.waitForSelector('.fd.off');
  ok(/مقصودة في هذا الجزء/.test(await r.text('.fd.off .ign')) && /نورة المراجعة/.test(await r.text('.fd.off .ign')), 'reviewer: «تجاهلها بسبب» → the finding fades, with the reason and who');
  const b2 = mails().length;
  await r.fill('#cComT', 'عدّل الجملة الثانية لو سمحت'); await r.click('#cComF .btn'); await r.waitForSelector('#cComs .com');
  await r.click('#cApprove'); await r.waitForFunction(() => /معتمد/.test(document.querySelector('#cVerdict').textContent));
  await new Promise((res) => setTimeout(res, 500));
  const a2 = mails().slice(b2);
  ok(a2.length === 2 && a2.every((m) => m.to === 'writer@example.com') && /تعليق/.test(a2[0].subject) && /عدّل الجملة الثانية/.test(a2[0].text) && /اعتمد/.test(a2[1].subject), 'the writer gets an email for the comment (with its text) and for the approval');

  // ---- a second version: what was fixed ----
  await w.call('content/save', { title: 'الجزء الثاني', file: 'p2.pdf', memo: 'automation-from-zero', part: 2, pages: 24, guidelines: '2.0', report: report(['جملة ثانية']) });
  await w.reload(); await w.waitForSelector('#cList .crow'); await w.click('#cList .crow'); await w.waitForSelector('#cCmp:not([hidden])');
  ok(/انصلح 1 · باقي 1 · جديد 0/.test(await w.text('#cCmp')) && /جملة أولى/.test(await w.text('#cCmp')), 'version 2 compares with version 1: «انصلح 1 · باقي 1 · جديد 0», and what was fixed');
  await w.click('#cList .crow >> nth=1'); await w.waitForSelector('#cComs .com');
  ok(/نورة المراجعة/.test(await w.text('#cComs .com b')) && await w.isHidden('#cApprove') && (await w.call('content/status', { id: s1.id, status: 'approved' })).status === 403, 'writer: sees the reviewer\'s comment by name; can\'t approve');

  // ---- the owner and the team ----
  await o.click('#tabs button[data-t=home]'); await o.click('#tabs button[data-t=team]'); await o.waitForSelector('[data-a=disable][data-n="khaka"]');
  ok(/آخر دخول/.test(await o.text('#tList')) && /نورة المراجعة/.test(await o.text('#tList')) && /writer@example\.com/.test(await o.text('#tList')), 'team: each person\'s name, last sign-in and alert email');
  await o.click('[data-a=disable][data-n="khaka"]'); await o.click('#dlgOk'); await o.waitForSelector('[data-a=enable][data-n="khaka"]');
  await w.reload(); await w.waitForSelector('#fLogin', { state: 'visible' });
  await w.fill('#lName', 'khaka'); await w.fill('#lPass', 'Writer-Pass-2026!'); await w.click('#fLogin .btn'); await w.waitForFunction(() => document.querySelector('#lErr').textContent.length > 0);
  ok(/موقوف/.test(await w.text('#lErr')), '«أوقف الحساب»: out at once, and the right password says «حسابك موقوف»');
  await o.click('[data-a=enable][data-n="khaka"]'); await o.waitForSelector('[data-a=disable][data-n="khaka"]');
  await w.click('#fLogin .btn'); await w.waitForSelector('#vMain', { state: 'visible' });
  ok(true, '«رجّع الحساب»: signs in again');
  await o.click('[data-a=signout][data-n="nouma"]'); await o.click('#dlgOk'); await o.waitForSelector('#toast, #tList');
  await new Promise((res) => setTimeout(res, 300)); await r.reload(); await r.waitForSelector('#fLogin', { state: 'visible' });
  ok(true, '«طلّعه من كل الأجهزة»: the reviewer is signed out');

  // ---- «النظام»: the mailbox and a test email; the month's Claude cap ----
  await o.click('#tabs button[data-t=sys]'); await o.waitForFunction(() => /مربوط/.test(document.querySelector('#mlB').textContent));
  const b3 = mails().length; await o.click('#mlTest'); await o.waitForSelector('#toast:not([hidden])'); await new Promise((res) => setTimeout(res, 300));
  ok(mails().slice(b3).length === 1 && mails().slice(b3)[0].to === 'owner@example.com' && /تجربة/.test(mails().slice(b3)[0].subject), '«النظام»: the mailbox is connected, and «أرسل إيميل تجربة لي» sends one to me'); await o.fill('#capIn', '1'); await o.click('#fCap2 .btn'); await o.waitForFunction(() => /\$1\.00/.test(document.querySelector('#spNow').textContent));
  sql("INSERT INTO spend VALUES (datetime('now'),'khaka',1.5)");
  const capped = await w.call('content/ask', { context: 'x', prompt: 'y', images: [], effort: 'low' });
  await o.click('#tabs button[data-t=home]'); await o.click('#tabs button[data-t=sys]'); await o.waitForFunction(() => /وصل الحد/.test(document.querySelector('#spNote').textContent));
  ok(capped.status === 402 && capped.error === 'cap', 'a monthly cap of $1, $1.50 spent: a new Claude step is refused («cap»), and «النظام» says so');
  await o.click('#tabs button[data-t=log]'); await o.waitForSelector('#logList li');
  ok(/أوقف حساب «خالد الكاتب»/.test(await o.text('#logList')) && /حد صرف Claude/.test(await o.text('#logList')), '«السجل»: the pause and the cap, by name');

  // ---- phase 3: two-step sign-in with an authenticator app ----
  const totp = (secret, step) => { const b32 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'; let bits = ''; for (const c of secret.replace(/\s/g, '')) bits += b32.indexOf(c).toString(2).padStart(5, '0');
    const key = Buffer.from(bits.match(/.{8}/g).map((x) => parseInt(x, 2))), msg = Buffer.alloc(8); msg.writeBigUInt64BE(BigInt(step));
    const h = require('crypto').createHmac('sha1', key).update(msg).digest(), o2 = h[h.length - 1] & 15;
    return String((h.readUInt32BE(o2) & 0x7fffffff) % 1000000).padStart(6, '0'); };
  const now = () => Math.floor(Date.now() / 30000);
  await o.click('#navSet'); await o.click('#tfBtn'); await o.waitForSelector('#tfSet:not([hidden]) #tfQr svg');
  const secret = (await o.text('#tfKey')).replace(/\s/g, '');
  await o.fill('#tfCode', '000000'); await o.click('#tfBtn'); await o.waitForFunction(() => document.querySelector('#tfE').textContent.length > 0);
  const wrongFirst = /غلط/.test(await o.text('#tfE'));
  await o.fill('#tfCode', totp(secret, now())); await o.click('#tfBtn'); await o.waitForFunction(() => /شغّال:/.test(document.querySelector('#tfS').textContent));
  ok(wrongFirst && secret.length >= 32, 'two-step: a QR code and the key to type; a wrong code is refused, the app\'s code switches it on');
  await o.keyboard.press('Escape'); await o.click('#navOut'); await o.click('#dlgOk'); await o.waitForSelector('#fLogin', { state: 'visible' });
  await o.fill('#lName', 'mahdi'); await o.fill('#lPass', 'Owner-Pass-2026!'); await o.click('#fLogin .btn'); await o.waitForSelector('#lCodeW:not([hidden])');
  await o.fill('#lCode', totp(secret, now() - 5)); await o.click('#fLogin .btn'); await o.waitForFunction(() => /غلط/.test(document.querySelector('#lErr').textContent));
  await o.fill('#lCode', totp(secret, now() + 1)); await o.click('#fLogin .btn'); await o.waitForSelector('#vMain', { state: 'visible' });
  ok(true, 'sign-in: after the password it asks for the app\'s code; an old code is refused, the current one lets in');
  await o.click('#tabs button[data-t=team]'); await o.waitForSelector('#tList .mrow');
  ok(/بخطوتين ✓/.test(await o.text('#tList .mrow')), 'team: «بخطوتين ✓» beside who has it');
  await o.click('#tabs button[data-t=sys]'); await o.waitForSelector('#sysRows .sysr');
  ok(/صفحة الإدارة/.test(await o.text('#sysRows')) && /نسخة الموقع المنشورة/.test(await o.text('#sysRows')), '«النظام»: the site version and the admin page\'s own state');
  const reset = execFileSync('python3', ['-I', APP, 'owner-link', '--db', DB, '--name', 'mahdi']).toString();
  const o2 = await device(1280); await join(o2, reset, 'Owner-Pass-2027!');
  await o2.click('#navOut'); await o2.click('#dlgOk'); await o2.fill('#lName', 'mahdi'); await o2.fill('#lPass', 'Owner-Pass-2027!'); await o2.click('#fLogin .btn'); await o2.waitForSelector('#vMain', { state: 'visible' });
  ok(true, 'a lost phone: the owner\'s link from the server (new password) also turns two-step off');

  ok(!errs.length, 'no script errors' + (errs.length ? ': ' + errs.join(' | ') : ''));
  await b.close(); server.close(); fs.rmSync(TMPD, { recursive: true, force: true });
  console.log(bad ? `${bad} problem(s)` : 'the admin page\'s team and content tools work end to end'); process.exit(bad ? 1 : 0);
});
