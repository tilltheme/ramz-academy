// أكاديمية رمـز — a part published from the admin platform, read on the site (site/memos/read/?m=…&p=…).
// A stand-in for the receiver's /api/pub/* (the real one: deploy/subscribe/app.py → pub_get) serves the example in
// tools/fixtures/pub-page-example.json as the memo's part 3. Checks: the page draws every kind of piece, the topics with their
// letters, the practice lock (all topics, or the word), «كمّل من حيث وقفت», the parts lists and «تقدّمي» pick the part up,
// a part that isn't published says so, and nothing is wider than a phone.
// Usage: npm run check-pub-read   (or: NODE_PATH=/opt/node22/lib/node_modules node tools/check-pub-read.js)
const path = require('path'), http = require('http'), fs = require('fs');
const { chromium } = require('playwright');
const DIST = path.resolve(__dirname, '..', 'site'), PAGE = JSON.parse(fs.readFileSync(path.resolve(__dirname, 'fixtures', 'pub-page-check.json'), 'utf8'));
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.json': 'application/json', '.png': 'image/png', '.woff2': 'font/woff2', '.pdf': 'application/pdf' };
// a tiny grey JPEG (8×8)
const JPG = Buffer.from('/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAAIAAgBAREA/8QAFQABAQAAAAAAAAAAAAAAAAAAAAf/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oACAEBAAA/AL+AD//Z', 'base64');
const M = PAGE.memo, N = PAGE.part, WIDE = fs.readFileSync(path.resolve(__dirname, 'fixtures', 'pub-fig-wide.jpg'));   // 1400px, like the platform's crops
// the platform's own example (the shape its real pages have, tools/fixtures/pub-page-example.json) as part 4; part 5: one topic
// without its letter and no word; part 6: no practical at all
const REAL = JSON.parse(fs.readFileSync(path.resolve(__dirname, 'fixtures', 'pub-page-example.json'), 'utf8'));
const BOOKN = 6;   // part 3's PDF pages as pictures (page-01.jpg …)
const VARIANT = { 3: { ...PAGE, bookPages: BOOKN }, 4: { ...REAL, part: 4 },
  5: { ...PAGE, part: 5, word: '', keys: ['ت', null, 'غ', 'ي', 'ل'], sections: PAGE.sections.map((x) => (x.n === 2 ? { ...x, key: null } : x)) },
  6: { ...PAGE, part: 6, sections: PAGE.sections.filter((x) => x.kind !== 'practice') } };
const server = http.createServer((req, res) => {
  const u = new URL(req.url, 'http://x'), p = u.pathname;
  const json = (code, o) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(o)); };
  if (p === '/api/pub/catalog') return json(200, { ok: true, parts: [{ memo: M, part: N, partName: PAGE.partName, memoTitle: PAGE.memoTitle, pages: PAGE.pages, url: `/memos/read/?m=${M}&p=${N}`, published_at: '2026-12-23 18:00:00', book: true,
    topics: PAGE.sections.filter((s) => s.kind === 'topic').map((s) => s.title), keys: PAGE.keys, word: PAGE.word }] });
  if (p === '/api/pub/page') { const v = u.searchParams.get('m') === M && VARIANT[+u.searchParams.get('p')], n = +u.searchParams.get('p');
    return v ? json(200, { ok: true, page: { ...v, img: `/api/pub/img?m=${M}&p=${n}&n=`, pdf: `/api/pub/pdf?m=${M}&p=${n}` } }) : json(404, { ok: false }); }
  if (p === '/api/pub/img') { res.writeHead(200, { 'content-type': 'image/jpeg' }); return res.end(/^page-\d{2,3}\.jpg$/.test(u.searchParams.get('n') || '') ? JPG : WIDE); }
  if (p === '/api/pub/pdf') { res.writeHead(200, { 'content-type': 'application/pdf' }); return res.end('%PDF-1.4\n%%EOF'); }
  if (p === '/api/auth/me') return json(200, { ok: true, in: false, gate: false, ready: true });
  if (p.startsWith('/api/')) { res.writeHead(404); return res.end(); }
  let f = decodeURIComponent(p); if (f.endsWith('/')) f += 'index.html'; f = path.join(DIST, f);
  if (!f.startsWith(DIST) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'content-type': TYPES[path.extname(f)] || 'application/octet-stream' }); fs.createReadStream(f).pipe(res);
});
let bad = 0; const ok = (c, m) => { console.log((c ? 'OK   ' : 'FAIL ') + m); if (!c) bad++; };
process.on('uncaughtException', (e) => { console.error(e); process.exit(1); });

server.listen(0, async () => {
  const B = `http://localhost:${server.address().port}`, b = await chromium.launch(), errs = [];
  const device = async (opt) => { const ctx = await b.newContext(opt); const p = await ctx.newPage(); p.on('pageerror', (e) => errs.push(e.message)); p.ctx = ctx;
    p.text = async (s) => ((await p.locator(s).first().textContent()) || '').replace(/\s+/g, ' ').trim(); return p; };
  const ready = (p) => p.waitForFunction(() => document.body.dataset.ready === '1');
  const URLP = `/memos/read/?m=${M}&p=${N}`, T = PAGE.sections.filter((s) => s.kind === 'topic');
  const d = await device({ viewport: { width: 1280, height: 900 } });

  // ---- the page ----
  await d.goto(B + URLP); await ready(d);
  ok(/الجزء الثالث/.test(await d.title()) && /أتمتة الأعمال/.test(await d.title()), 'the title: the memo and the part');
  ok(await d.locator('.article .topic[data-topic]').count() === T.length && (await d.text('#t1 h2')) === T[0].title, 'every topic, in order, with its title');
  ok(await d.locator('#toc li[data-id]').count() === T.length && await d.locator('#opList li').count() === T.length, 'the topics list and the opener list');
  ok(await d.locator('.callout').count() === 3 && /مفهوم/.test(await d.text('#t1 .callout')) && await d.locator('#t2 .callout .tag-c.out').count() === 1, 'notes: «مفهوم», «تنبيه» (outlined), «نصيحة»');
  ok(await d.locator('#t2 .dtab .dr').count() === 3 && /الشرط/.test(await d.text('#t2 .dtab .dh')), 'the table: its head and two rows');
  ok(await d.locator('#t1 .pub-fig img').count() === 1 && await d.evaluate(() => document.querySelector('#t1 .pub-fig img').complete && document.querySelector('#t1 .pub-fig img').naturalWidth > 0), 'the picture loads from /api/pub/img');
  ok(await d.evaluate(() => document.documentElement.scrollWidth <= innerWidth && document.querySelector('#t1 .pub-fig img').getBoundingClientRect().width <= document.querySelector('#t1').getBoundingClientRect().width + 1), 'a wide picture (1400px) fits its column');
  ok(await d.locator('#t1 p br').count() === 1 && await d.locator('#intro .pub-list li').count() === 2 && await d.locator('#t3 .keyline').count() === 1, 'a line break in a paragraph, a list, a quote');
  ok((await d.getAttribute('.hero-cta a[download]', 'href')) === `/api/pub/pdf?m=${M}&p=${N}`, '«حمّل PDF» from /api/pub/pdf');
  ok(/في الجزء الجاي/.test(await d.text('.next .nx')), 'the end of the part: its words');
  ok(await d.locator('#chapters li').count() >= 3 && /في هذا الجزء/.test(await d.text('#chapters li.open')), 'the memo\'s parts, this one marked');

  // ---- the practice lock: all topics, with their letters ----
  ok(await d.evaluate(() => document.querySelector('#practice').classList.contains('locked')), 'the practice is locked at first');
  for (let i = 1; i <= T.length; i++) await d.click(`.done-btn[data-id="t${i}"]`);
  await d.waitForSelector('.gate-toast');
  ok(!(await d.evaluate(() => document.querySelector('#practice').classList.contains('locked'))) && /انفتح/.test(await d.text('.gate-toast')), 'all topics finished → «انفتح التطبيق العملي!»');
  ok(PAGE.keys.every((k, i) => true) && (await d.locator('.tkey.on .kc').allTextContents()).join('') === PAGE.keys.join(''), 'each topic shows its letter');
  const st = await d.evaluate(([dk, ok]) => [localStorage.getItem('ramz-academy:' + dk), localStorage.getItem('ramz-academy:' + ok)], [`done:${M}:${N}`, `open:${M}:${N}`]);
  ok(/t5/.test(st[0] || '') && st[1] === 'true', `kept as «done:${M}:${N}» and «open:${M}:${N}» (what «تقدّمي» reads)`);

  // ---- the word from the PDF opens it on another device ----
  const w = await device({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await w.goto(B + URLP); await ready(w);
  await w.fill('#gateWord', 'غلط'); await w.click('#gateCode .btn');
  ok(/مو صحيحة/.test(await w.text('#gateMsg')), 'a wrong word says so');
  await w.fill('#gateWord', PAGE.word); await w.click('#gateCode .btn'); await w.waitForSelector('.gate-toast');
  ok(!(await w.evaluate(() => document.querySelector('#practice').classList.contains('locked'))), `the word «${PAGE.word}» opens the practice`);
  ok(await w.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'phone: nothing wider than the screen');

  // ---- «كمّل من حيث وقفت» ----
  await d.evaluate(() => document.getElementById('t3').scrollIntoView()); await d.waitForTimeout(700);
  const saved = await d.evaluate(() => JSON.parse(localStorage.getItem('ramz-academy:resume') || 'null'));
  ok(saved && saved.href === `memos/read/index.html?m=${M}&p=${N}&at=t3` && saved.label === T[2].title, '«كمّل من حيث وقفت» keeps this page and topic (…&at=t3)');
  await d.goto(B + `/memos/read/index.html?m=${M}&p=${N}&at=t3`); await ready(d); await d.waitForTimeout(300);
  ok(await d.evaluate(() => Math.abs(document.getElementById('t3').getBoundingClientRect().top) < 120), '…&at=t3 opens at that topic');

  // ---- the lists pick the part up ----
  await d.goto(B + '/memos/automation-from-zero/'); await ready(d);
  await d.waitForFunction(() => [...document.querySelectorAll('#partList a')].some((a) => /memos\/read\//.test(a.getAttribute('href'))));
  ok(true, 'the memo page: part 3 gets «اقرأ» to its page');
  await d.goto(B + '/progress/'); await ready(d);
  await d.waitForFunction((n) => document.querySelectorAll('.pg-part').length >= n, 3);
  ok(/الجزء الثالث/.test(await d.text('#pgPartList')) && /5 من 5|100/.test(await d.text('#pgPartList .pg-part:nth-of-type(3), #pgPartList')), '«تقدّمي»: part 3 with its topics finished');

  // ---- the platform's own example: every section kind, its pictures by name (p5-2.jpg) ----
  await d.goto(B + `/memos/read/?m=${M}&p=4`); await ready(d);
  const RT = REAL.sections.filter((x) => x.kind === 'topic'), figs = REAL.sections.flatMap((x) => x.blocks || []).filter((x) => x.t === 'fig' && x.src).length;
  ok(await d.locator('.article .topic[data-topic]').count() === RT.length && await d.locator('.pub-fig img').count() === figs && await d.locator('#gateCode:not([hidden])').count() === 1,
    `the platform's example: ${RT.length} topics, ${figs} pictures, the word box (${REAL.word})`);
  // a topic without its letter, no word: the practice opens by the topics only, no word box
  await d.goto(B + `/memos/read/?m=${M}&p=5`); await ready(d);
  ok(await d.locator('#gateCode[hidden]').count() === 1 && await d.locator('#gateNote:not([hidden])').count() === 1, 'a letter missing, no word: no word box, the lock stays (opens by the topics)');
  for (let i = 1; i <= T.length; i++) await d.click(`.done-btn[data-id="t${i}"]`);
  ok(!(await d.evaluate(() => document.querySelector('#practice').classList.contains('locked'))) && (await d.locator('.tkey.on .kc').allTextContents()).join('') === 'ت•غيل', '…and opens once the topics are finished; the missing letter shows as «•»');
  // no practical: no lock, no «التطبيق العملي» in the list
  await d.goto(B + `/memos/read/?m=${M}&p=6`); await ready(d);
  ok(await d.locator('#gateNote[hidden]').count() === 1 && await d.locator('#tocGate[hidden]').count() === 1 && await d.locator('#practice[hidden]').count() === 1, 'no practical in the part: no lock and no «التطبيق العملي» in the topics list');

  // ---- the book: the PDF's pages as pictures, flipped like the hand-made parts' books ----
  await d.goto(B + URLP); await ready(d);
  ok((await d.getAttribute('.hero-cta a[href^="book.html"]', 'href')) === `book.html?m=${M}&p=${N}`, 'the reading page: «كتاب» beside «حمّل PDF»');
  await d.goto(B + `/memos/read/book.html?m=${M}&p=${N}`); await ready(d);
  ok(await d.locator('#store .page').count() === BOOKN && /أتمتة الأعمال/.test(await d.title()) && /الصفحة/.test(await d.text('#count')), `the book: ${BOOKN} pages, its title, the page count`);
  ok(await d.evaluate(() => [...document.querySelectorAll('#book img')].some((i) => i.complete && i.naturalWidth > 0)), 'the book: the pages show (from /api/pub/img …page-NN.jpg)');
  await d.click('#next'); await d.waitForTimeout(1200);
  ok(/2–3|2-3/.test(await d.text('#count')) || /3/.test(await d.text('#count')), 'the book: it turns');
  const bs = await d.evaluate(() => JSON.parse(localStorage.getItem('ramz-academy:resume') || 'null'));
  ok(bs && bs.href === `memos/read/book.html?m=${M}&p=${N}&pg=2`, '«كمّل من حيث وقفت» keeps the book\'s page (…&pg=2)');
  await d.goto(B + `/memos/read/book.html?m=${M}&p=9`); await ready(d);
  ok(/مو منشور/.test(await d.text('#stageWrap')), 'a book that isn\'t published says so');
  await d.goto(B + '/memos/automation-from-zero/'); await ready(d);
  await d.waitForFunction(() => [...document.querySelectorAll('#partList a')].some((a) => /memos\/read\/book\.html/.test(a.getAttribute('href'))));
  ok(true, 'the memo page: part 3 gets «كتاب» to its book');

  // ---- not published ----
  await d.goto(B + `/memos/read/?m=${M}&p=9`); await ready(d);
  ok(/مو منشور/.test(await d.text('#app h1')), 'a part that isn\'t published: «هذا الجزء مو منشور»');

  ok(!errs.length, 'no script errors' + (errs.length ? ': ' + errs.join(' | ') : ''));
  await b.close(); server.close();
  console.log(bad ? `\n${bad} problem(s)` : '\na published part reads on the site');
  process.exit(bad ? 1 : 0);
});
