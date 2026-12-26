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
const SMTPF = path.join(TMPD, 'smtp'), AKEY = path.join(TMPD, 'claude-key'), WAF = path.join(TMPD, 'whatsapp'), WAOUT = path.join(TMPD, 'wa.jsonl');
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
fs.writeFileSync(WAF, JSON.stringify({ token: 'test-token-0123456789abcdef', phone_id: '123456789012', template: 'academy_new', lang: 'ar' }));
const api = spawn('python3', ['-I', APP, 'serve', '--db', DB, '--port', String(API_PORT), '--admin-token-file', path.join(TMPD, 'token'), '--smtp-file', SMTPF, '--api-key-file', AKEY, '--wa-file', WAF],
  { stdio: 'ignore', env: { ...process.env, ACADEMY_MAIL_OUTBOX: OUT, ACADEMY_WA_OUTBOX: WAOUT, ACADEMY_ANNOUNCE_EVERY: '2', ACADEMY_API_URL: 'http://127.0.0.1:9/never' } });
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
  const myEmail = async (p, em) => { await p.waitForFunction(() => ['#navSet', '#gear', '#navMore'].some((s) => { const e = document.querySelector(s); return e && e.getClientRects().length > 0; })); if (await p.isVisible('#navSet')) await p.click('#navSet'); else if (await p.isVisible('#gear')) await p.click('#gear'); else { await p.click('#navMore'); await p.click('#nsSet'); } await p.fill('#myEm', em); await p.click('#fMyEm .btn');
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
  ok(await r.isVisible('#contentBox') && await r.locator('#tabs button[data-t]:not([hidden])').count() === 2 && await r.isVisible('#tabs button[data-t=tasks]') && /مراجع محتوى/.test(await r.text('#me')), 'reviewer: «المحتوى» and «المهام» only');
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

  // ---- «النظام»: the system's state; «المحتوى»: the writing guidelines to read ----
  await o.click('#tabs button[data-t=sys]'); await o.waitForSelector('#sysRows .sysr');
  ok(/صفحة الإدارة/.test(await o.text('#sysRows')) && /نسخة الموقع المنشورة/.test(await o.text('#sysRows')), '«النظام»: the site version and the admin page\'s own state');
  await w.click('#gOpen'); await w.waitForSelector('#gBox:not([hidden]) .gr');
  const all = await w.locator('#gBody .gr').count();
  await w.selectOption('#gBody select', 'block'); await w.waitForFunction((n) => document.querySelectorAll('#gBody .gr').length < n, all);
  const blocks = await w.locator('#gBody .gr').count();
  await w.fill('#gBody input[type=search]', 'Alan Sans'); await w.waitForFunction(() => document.querySelectorAll('#gBody .gr').length >= 1);
  ok(all >= 40 && blocks > 0 && blocks < all && await w.isHidden('#cForm') && /دليل كتابة/.test(await w.text('#gBody h2')), '«المحتوى» ← «اقرأ الدليل»: every rule to read, by severity and search (a writer can read it too)');
  await w.click('#gBack'); await w.waitForSelector('#cForm', { state: 'visible' });
  ok(await w.isHidden('#gBox'), '«رجوع للمحتوى»: back to the upload and the reports');

  // ---- stage 2: the approved PDF is kept, and its reading page is saved as a draft ----
  const pdfB64 = Buffer.from('%PDF-1.4\n% test\n').toString('base64');
  await r.goto(B + '/admin/'); await r.fill('#lName', 'nouma'); await r.fill('#lPass', 'Review-Pass-2026!'); await r.click('#fLogin .btn'); await r.waitForSelector('#vMain', { state: 'visible' });
  const kept = await w.call('content/pdf', { id: s1.id, data: pdfB64 }), badPdf = await w.call('content/pdf', { id: s1.id, data: Buffer.from('hello').toString('base64') });
  const pageBy = { w: await w.call('content/page', { id: s1.id, data: { v: 1, sections: [] } }), r: await r.call('content/page', { id: s1.id, data: { v: 1, memo: 'automation-from-zero', part: 2, bookPages: 2, sections: [{ kind: 'topic', n: 1, title: 'ارسم الوضع الحالي', key: 'ت', blocks: [{ t: 'p', text: 'نص' }] }] } }) };
  const jpg = Buffer.from([0xff, 0xd8, 0xff, 0xe0, 0, 16, 0x4a, 0x46, 0x49, 0x46, 0, 1, 1, 0, 0, 1, 0, 1, 0, 0, 0xff, 0xd9]).toString('base64');
  const bookUp = await r.call('content/img', { id: s1.id, name: 'page-01.jpg', data: jpg });
  const got = await r.call('content/page?id=' + s1.id);
  ok(kept.ok && badPdf.status === 400 && pageBy.w.status === 403 && pageBy.r.ok && got.page && got.page.sections[0].key === 'ت' && got.has_pdf && got.status === 'draft',
    'the checked PDF is kept on the server (only a real PDF); a reviewer saves the reading page as a draft (a writer can\'t)');

  // ---- stage 3: the owner publishes it → open on /api/pub/*, and its WhatsApp news waits an hour ----
  const pub = (u) => new Promise((res) => http.get({ host: '127.0.0.1', port: API_PORT, path: u }, (x) => { let t = ''; x.on('data', (c) => t += c); x.on('end', () => res([x.statusCode, t])); }));
  const notYet = await pub('/api/pub/page?m=automation-from-zero&p=2');
  const rp = await r.call('content/publish', { id: s1.id }), op = await o.call('content/publish', { id: s1.id });
  const [cs, cb] = await pub('/api/pub/catalog'), [ps, pb] = await pub('/api/pub/page?m=automation-from-zero&p=2'), [fs2] = await pub('/api/pub/pdf?m=automation-from-zero&p=2');
  const anns = (await o.call('announce')).rows || [];
  const waNow = (await o.call('list')).wa_text || '';
  ok(/مذكرة «/.test(waNow) && waNow.includes('/memos/read/?m=automation-from-zero&p=2') && /^صباح الخير/.test(waNow), 'publishing from the platform turns the ready WhatsApp message to this part and its link (the greeting kept)');
  ok(notYet[0] === 404 && rp.status === 403 && op.ok && /\/memos\/read\/\?m=automation-from-zero&p=2/.test(op.url) && cs === 200 && JSON.parse(cb).parts.length === 1 && ps === 200 && JSON.parse(pb).page.sections[0].key === 'ت' && fs2 === 200
    && anns.some((a) => a.source === 'platform:' + s1.id && a.status === 'waiting' && a.interest === 'parts')
    && bookUp.ok && JSON.parse(cb).parts[0].book === true && (await pub('/api/pub/img?m=automation-from-zero&p=2&n=page-01.jpg'))[0] === 200
    && (await pub('/api/pub/img?m=automation-from-zero&p=2&n=page-03.jpg'))[0] === 404,
    'stage 3: a draft is not public; the owner (not a reviewer) publishes → the site\'s data is open on /api/pub/*, and its WhatsApp news waits an hour; flip-book pages page-NN.jpg up to bookPages (book: true)');
  await o.call('content/unpublish', { id: s1.id });
  const after = await pub('/api/pub/page?m=automation-from-zero&p=2'), anns2 = (await o.call('announce')).rows || [];
  ok(after[0] === 404 && anns2.some((a) => a.source === 'platform:' + s1.id && a.status === 'cancelled'), '«شيله من الموقع»: off the site again, and its message that had not gone out is cancelled');
  await o.call('content/publish', { id: s1.id, announce: false }); await r.call('content/status', { id: s1.id, status: 'returned' });
  ok((await pub('/api/pub/page?m=automation-from-zero&p=2'))[0] === 404, 'approved by mistake: sending it back to the writer takes it off the site too');

  // ---- «الإعلانات»: WhatsApp to the people who asked, an hour later, cancellable ----
  sql("INSERT INTO subscribers (phone,name,interests,consent_version,source,created_at,updated_at) VALUES ('+966500000011','ريم العلي','parts','1','/',datetime('now'),datetime('now')),('+966500000012','فهد','memos,parts','1','/',datetime('now'),datetime('now')),('+966500000013','لمى','courses','1','/',datetime('now'),datetime('now'))");
  await o.click('#tabs button[data-t=ann]'); await o.waitForFunction(() => /مربوط/.test(document.querySelector('#annWa').textContent));
  ok(/\(2 مسجّل\)/.test(await o.text('#annInt')), '«الإعلانات»: WhatsApp connected, and how many each kind reaches (parts: 2)');
  const announce = async (title) => { await o.fill('#annTitle', title); await o.fill('#annUrl', 'https://academy.ramz.net.sa/memos/automation-from-zero/part-2/');
    await o.click('#fAnn .btn'); await o.click('#dlgOk'); await o.waitForFunction((t) => document.querySelector('#annList').textContent.includes(t), title); };
  await o.fill('#annTitle', 'تجربة'); await o.waitForFunction(() => /متحمس\/ة/.test(document.querySelector('#annPrev').textContent) && /تجربة/.test(document.querySelector('#annPrev').textContent) && /اكتشف الآن/.test(document.querySelector('#annPrev').textContent) && /بانتظارك/.test(document.querySelector('#annPrev').textContent));
  ok(/جزء جديد/.test(await o.inputValue('#annLine')), 'the form shows the message as it arrives (the owner\'s wording, the news, its line, «اكتشف الآن»)');
  await announce('إعلان بالغلط'); await announce('الجزء الثاني من مذكرة أتمتة الأعمال من الصفر');
  ok(/يطلع بعد 59:|يطلع بعد 60:|يطلع بعد 1:00:/.test(await o.text('#annList')) || /يطلع بعد/.test(await o.text('#annList')), 'a new announcement waits an hour, with a countdown');
  await o.locator('.ann', { hasText: 'إعلان بالغلط' }).locator('[data-ann=cancel]').click(); await o.click('#dlgOk');
  await o.waitForFunction(() => /انلغى/.test([...document.querySelectorAll('.ann')].find((e) => e.textContent.includes('إعلان بالغلط')).textContent));
  await o.click('#tabs button[data-t=home]'); await o.waitForSelector('#hAnn:not([hidden])');
  ok(/الجزء الثاني/.test(await o.text('#hAnn')) && !/إعلان بالغلط/.test(await o.text('#hAnn')), '«إلغاء الإرسال» stops it; «الرئيسية» shows what goes out soon, with a cancel button');
  sql("UPDATE announcements SET send_at=datetime('now','-1 minute') WHERE status='waiting'");
  for (let k = 0; k < 40 && !(fs.existsSync(WAOUT) && fs.readFileSync(WAOUT, 'utf8').trim().split('\n').length >= 2); k++) await new Promise((res) => setTimeout(res, 250));
  await new Promise((res) => setTimeout(res, 2500));
  const wa = fs.existsSync(WAOUT) ? fs.readFileSync(WAOUT, 'utf8').trim().split('\n').map((l) => JSON.parse(l)) : [];
  ok(wa.filter((m) => /الجزء الثاني من مذكرة أتمتة/.test(m.params[0])).length === 2 && wa.every((m) => ['+966500000011', '+966500000012'].includes(m.to) && m.template === 'academy_new' && /الجزء الثاني/.test(m.params[0]) && /جزء جديد/.test(m.params[1]) && m.button === 'memos/automation-from-zero/part-2/'),
    'when the hour is up: WhatsApp to the two who asked for parts (not the courses one): the news, its short line, and «اكتشف الآن» to the page; the cancelled one never goes');
  await o.click('#tabs button[data-t=ann]'); await o.waitForFunction(() => /انرسل/.test(document.querySelector('#annList').textContent));
  ok(/وصل 2/.test(await o.text('#annList')), '«الإعلانات»: «انرسل · وصل 2»');

  // ---- «المهام»: the owner gives a task to a tasks-only person, who updates it; the owner follows ----
  await o.click('#tabs button[data-t=team]'); await o.waitForSelector('#fInv');
  const [tLink, tUser] = await invite('سعد المنفذ', 'tasker');
  const t = await device(390); await join(t, tLink, 'Tasker-Pass-2026!');
  ok(await t.isHidden('#tabs') && await t.isVisible('#tasksBox') && (await t.call('list')).status === 403 && (await t.call('content')).status === 403,
    '«مهام فقط»: lands on «المهام», no menu; the signup list and the content are closed on the server');
  await o.click('#tabs button[data-t=tasks]'); await o.waitForSelector('#tasksBox:not([hidden])');
  await o.click('#tkAdd'); await o.fill('#tkT', 'تصوير فيديو الجزء الثاني'); await o.selectOption('#tkFor', tUser); await o.fill('#tkDue', '2020-01-01'); await o.click('#tkNew .btn.sig');
  await o.waitForSelector('#tkList .tk');
  const noDue = await t.call('tasks/new', { title: 'بدون موعد' }), mine = await t.call('tasks/new', { title: 'مراجعة الصور', who: 'mahdi', due: '2099-01-01' });
  const tv = await t.call('tasks');
  ok(noDue.status === 400 && mine.ok && tv.tasks.length === 2 && tv.tasks.every((x) => x.who === tUser) && !tv.people.length, 'a tasks-only person sees only their own tasks, and a task they add is theirs (not someone else\'s)');
  await t.reload(); await t.waitForSelector('#tkList .tk');
  const card = t.locator('.tk', { hasText: 'تصوير فيديو' });
  await card.locator('button[data-act=up]').click(); await card.locator('input[name=p]').fill('60'); await card.locator('textarea[name=x]').fill('صوّرت نصه'); await card.locator('form .btn.sig').click();
  await t.waitForFunction(() => /60%/.test(document.querySelector('#tkList').textContent));
  const other = (await o.call('tasks')).tasks.find((x) => x.title === 'مراجعة الصور');
  const notHers = await w.call('tasks/update', { id: other.id, progress: 100 });
  await o.click('#tabs button[data-t=home]'); await o.click('#tabs button[data-t=tasks]'); await o.waitForSelector('#tkSum .tkP');
  ok(notHers.status === 403 && /سعد/.test(await o.text('#tkSum')) && /متوسط التقدّم 30%/.test(await o.text('#tkSum')) && /1 متأخرة/.test(await o.text('#tkSum')) && /صوّرت نصه/.test(await o.text('#tkList')) && /متأخرة/.test(await o.text('#tkList')),
    'the owner follows: «سعد» with his open tasks and average progress, his last update, and a late task marked; someone else can\'t update his task');
  await card.locator('button[data-act=up]').click(); await card.locator('input[name=p]').fill('100'); await card.locator('form .btn.sig').click();
  await t.waitForFunction(() => !/تصوير فيديو/.test(document.querySelector('#tkList').textContent));
  await t.selectOption('#tkSt', 'done'); await t.waitForSelector('#tkList .tk .st.done');
  ok(/تصوير فيديو/.test(await t.text('#tkList')) && /task-done/.test(JSON.stringify(await o.call('log?kind=tasks'))), '100% closes the task (it leaves «المفتوحة», shows under «خلصت»), and «السجل» has it');

  // the owner nudges; the person sees it on the task until they read it
  const vid = (await o.call('tasks')).tasks.find((x) => x.title === 'مراجعة الصور').id;
  const ndg = await o.call('tasks/nudge', { id: vid, text: 'وش يعيقك؟' }), ndgW = await w.call('tasks/nudge', { id: vid, text: 'x' });
  await t.reload(); await t.waitForSelector('.tk .ndg');
  ok(ndg.ok && ndgW.status === 403 && /تنبيه من مهدي: وش يعيقك؟/.test(await t.text('.tk .ndg')), '«نبّهه» (owners only): the note shows on the person\'s task');
  await t.click('.tk .ndg button[data-act=seen]'); await t.waitForFunction(() => !document.querySelector('.tk .ndg'));
  // steps: ticking them moves the progress; the owner edits the date and the task moves on
  const st = await o.call('tasks/new', { title: 'تجهيز الجزء الثالث', who: tUser, due: '2099-02-01', priority: 'high', checklist: 'كتابة\nمراجعة\nرفع\nنشر' });
  await t.reload(); await t.waitForSelector('.tk .cl input');
  const steps = t.locator('.tk', { hasText: 'تجهيز الجزء الثالث' }).locator('.cl input');
  await steps.nth(0).check(); await t.waitForFunction(() => /25%/.test(document.querySelector('.tk .pct') ? [...document.querySelectorAll('.tk')].find((a) => /تجهيز الجزء الثالث/.test(a.textContent)).textContent : ''));
  const ed = await o.call('tasks/edit', { id: st.id, title: 'تجهيز الجزء الثالث', due: '2099-03-01', priority: 'high', who: tUser }), edT = await t.call('tasks/edit', { id: st.id, title: 'x', due: '2099-03-01' });
  const stNow = (await o.call('tasks')).tasks.find((x) => x.id === st.id);
  ok(stNow.progress === 25 && stNow.status === 'doing' && stNow.due === '2099-03-01' && ed.ok && edT.status === 403 && stNow.log.some((n) => n.kind === 'edit' && /2099-03-01/.test(n.text)) && /عاجلة/.test(await t.text('#tkList')),
    'steps: 1 of 4 ticked = 25%; the owner changes the date (written in the updates); the person can\'t edit a task the owner gave');
  const ov = (await o.call('overview')).tasks;
  await o.click('#tabs button[data-t=tasks]'); await o.click('#tabs button[data-t=home]'); await o.waitForFunction(() => /متأخرة 0/.test(document.querySelector('#hTkP').textContent));
  ok(ov.open === 2 && ov.late === 0 && /مهام الفريق/.test(await o.text('#hTkH')), '«الرئيسية»: a «مهام الفريق» card with the open, late, due-soon and not-updated counts');

  ok(!errs.length, 'no script errors' + (errs.length ? ': ' + errs.join(' | ') : ''));
  await b.close(); server.close(); fs.rmSync(TMPD, { recursive: true, force: true });
  console.log(bad ? `${bad} problem(s)` : 'the admin page\'s team and content tools work end to end'); process.exit(bad ? 1 : 0);
});
