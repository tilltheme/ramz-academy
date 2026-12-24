// أكاديمية رمـز — «تقدّمي» end to end: empty, after reading (topics, letters, place, a highlight with a note),
// the link to another device (merged with what is there, twice is harmless, a broken or crafted link does nothing),
// the practice opening on the other device too, and «امسح تقدّمي». Everything stays in the browser.
// Part 2 has its own topics, letters («تصميم») and storage names, and travels in the same link.
// Usage: npm run check-progress   (or: NODE_PATH=/opt/node22/lib/node_modules node tools/check-progress.js)
const path = require('path'), http = require('http'), fs = require('fs');
const { chromium } = require('playwright');
const DIST = path.resolve(__dirname, '..', 'site');
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.png': 'image/png', '.woff2': 'font/woff2', '.pdf': 'application/pdf' };
const server = http.createServer((req, res) => {
  let p = decodeURIComponent(req.url.split('?')[0].split('#')[0]); if (p.endsWith('/')) p += 'index.html';
  const f = path.join(DIST, p);
  if (!f.startsWith(DIST) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'content-type': TYPES[path.extname(f)] || 'application/octet-stream' }); fs.createReadStream(f).pipe(res);
});
// what is published (catalog.js: a reading page and not «soon»): the numbers below follow it
const CAT = (() => { const c = {}; require('vm').runInNewContext(fs.readFileSync(path.join(DIST, 'assets', 'catalog.js'), 'utf8'), { window: c }); return c.CATALOG; })();
const LIVE = CAT.memos[0].parts.filter((p) => p.read && !p.soon), P2LIVE = LIVE.some((p) => p.n === 2);
const NT = LIVE.reduce((a, p) => a + (p.topics || []).length, 0), NG = LIVE.filter((p) => p.store).length;
const PRAC = (n) => (NG === 1 ? (n ? /مفتوح/ : /مقفل/) : new RegExp(`${n} من ${NG}`));
let bad = 0; const ok = (c, m) => { console.log((c ? 'OK   ' : 'FAIL ') + m); if (!c) bad++; };
process.on('uncaughtException', (e) => { console.error(e); process.exit(1); });

server.listen(0, async () => {
  const B = `http://localhost:${server.address().port}`, b = await chromium.launch(), errs = [];
  const READ = '/memos/automation-from-zero/part-1/', PG = '/progress/';
  const device = async (opt) => {
    const ctx = await b.newContext({ ...opt, permissions: ['clipboard-read', 'clipboard-write'] });
    const p = await ctx.newPage(); p.on('pageerror', (e) => errs.push(e.message)); p.on('dialog', (d) => d.accept());
    p.open = async (u) => { await p.goto(B + u); await p.waitForFunction(() => document.body.dataset.ready === '1'); await p.waitForTimeout(250); };
    p.text = async (s) => (await p.locator(s).first().textContent()).replace(/\s+/g, ' ').trim();
    p.finish = async (ids) => { for (const id of ids) { await p.locator(`.done-btn[data-id="${id}"]`).scrollIntoViewIfNeeded(); await p.click(`.done-btn[data-id="${id}"]`); } };
    p.moveLink = async () => { await p.click('#pgMoveBtns [data-a="copy"]'); await p.waitForTimeout(300); return p.evaluate(() => navigator.clipboard.readText()); };
    p.keys = () => p.evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith('ramz-academy:')).sort());
    return p;
  };

  // ---- a new reader ----
  const a = await device({ viewport: { width: 1280, height: 900 } });
  await a.open(PG);
  ok(/ما بدأت/.test(await a.text('#pgNow')) && (await a.locator('#pgNow a[href*="part-1/index.html"]').count()) === 1, 'empty: «ما بدأت» and a button to the first part');
  ok(new RegExp(`0 من ${NT}`).test(await a.text('#pgStats')) && PRAC(0).test(await a.text('#pgStats')), `empty: 0 of ${NT} topics, no practice open`);
  ok(await a.isDisabled('#pgMoveBtns [data-a="copy"]') && await a.isDisabled('#pgClear'), 'empty: nothing to carry or wipe');
  ok(await a.locator('.pg-empty').isVisible() && (await a.locator('.prow.off').count()) === 3 - LIVE.length && (await a.locator('.pg-part').count()) === LIVE.length, `empty: no highlights yet; ${LIVE.length} part(s) as cards, the rest «قريبًا»`);
  await a.open('/');
  ok(/ابدأ القراءة/.test(await a.text('.top .nav .btn')) && (await a.locator('.rz-banner').count()) === 0, 'home, new reader: «ابدأ القراءة», no banner');

  // ---- reads three topics, stops at the third, highlights a line with a note ----
  await a.open(READ + '?at=t3'); await a.waitForTimeout(700);
  await a.finish(['t1', 't2', 't3']);
  await a.open(READ + '?at=t3'); await a.waitForTimeout(700);
  await a.evaluate(() => { const t = document.querySelector('#t1 p').textContent.trim(); Highlights.addTo('automation-from-zero:1', [[t.slice(0, 40), '', t.slice(40, 60), 'o', 'ملاحظتي على السطر']]); });
  await a.open(PG);
  ok(/مكونات سير العمل/.test(await a.text('#pgNow')) && (await a.locator('#pgNow a[href*="?at=t3"]').count()) === 1, 'place: «مكونات سير العمل», «كمّل القراءة» opens there');
  ok(new RegExp(`3 من ${NT}`).test(await a.text('#pgStats')) && PRAC(0).test(await a.text('#pgStats')), `numbers: 3 of ${NT}, no practice open yet`);
  ok((await a.locator('.pg-topics li.on').count()) === 3 && (await a.$$eval('.pg-topics .key', (k) => k.map((e) => e.textContent).join(''))) === 'انط', 'topics: three ticked, letters ا ن ط');
  ok((await a.$$eval('.pg-word span.on', (k) => k.map((e) => e.textContent).join(''))) === 'انط' && /مقفل/.test(await a.text('.pg-gate')), 'the word so far, practice still locked');
  ok(/60%/.test(await a.text('.pg-pct')) && (await a.getAttribute('.pg-bar', 'aria-valuenow')) === '3', 'bar: 60%, read out as 3');
  ok((await a.locator('.pg-q').count()) === 1 && /ملاحظتي على السطر/.test(await a.text('.pg-q')) && /منها 1 بملاحظة/.test(await a.text('#pgStats')), 'highlights: one, with its note');
  ok(!(await a.isDisabled('#pgMoveBtns [data-a="copy"]')), 'now there is something to carry');
  await a.open('/');
  ok(/ابدأ القراءة/.test(await a.text('.top .nav .btn')) && (await a.locator('.rz-banner').count()) === 0 && (await a.locator('footer a[href$="progress/index.html"]').count()) >= 1, 'home, returning reader: the same header as anyone («ابدأ القراءة», no «كمّل» box); «تقدّمي» in the footer');
  await a.open(PG);
  ok((await a.locator('.rz-banner').count()) === 0, '«تقدّمي» itself has no «كمّل» banner (its own card shows the place)');
  const link1 = await a.moveLink();
  ok(/\/progress\/(index\.html)?#move=[zj][A-Za-z0-9_-]+$/.test(link1) && link1.length < 3000, `the link: one line, ${link1.length} characters`);

  // ---- the other device already finished topic 4 there ----
  const m = await device({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await m.open(READ); await m.finish(['t4']);
  await m.goto(link1); await m.waitForFunction(() => document.body.dataset.ready === '1'); await m.waitForTimeout(250);
  ok(/وصلك من جهازك الثاني/.test(await m.text('#pgNotice')) && /3 مواضيع/.test(await m.text('#pgNotice')) && /تظليلة/.test(await m.text('#pgNotice')), 'phone: «وصلك…» names the place, 3 topics, a highlight');
  ok(!/#move=/.test(m.url()), 'phone: the link is wiped from the address bar');
  ok(new RegExp(`4 من ${NT}`).test(await m.text('#pgStats')) && /مكونات سير العمل/.test(await m.text('#pgNow')), 'phone: merged with what was there: 4 topics, and the place');
  ok((await m.locator('.pg-q').count()) === 1, 'phone: the highlight came with its note');
  await m.goto(link1); await m.waitForFunction(() => document.body.dataset.ready === '1'); await m.waitForTimeout(250);
  ok(/موجود هنا من قبل/.test(await m.text('#pgNotice')) && (await m.locator('.pg-q').count()) === 1, 'phone: the same link twice adds nothing');
  await m.open(READ);
  ok((await m.locator('#toc li.done').count()) === 4, 'phone: the reading page shows the 4 topics');

  // ---- the practice opens on the computer, and travels ----
  await a.open(READ); await a.finish(['t4', 't5']);
  await a.open(PG);
  ok(/مفتوح/.test(await a.text('.pg-gate')) && (await a.$$eval('.pg-word span.on', (k) => k.map((e) => e.textContent).join(''))) === 'انطلق', 'computer: five topics, «انطلق», practice open');
  const link2 = await a.moveLink();
  const c = await device({ viewport: { width: 360, height: 760 }, isMobile: true, hasTouch: true });
  await c.goto(B + '/'); await c.goto(link2); await c.waitForFunction(() => document.body.dataset.ready === '1'); await c.waitForTimeout(250);
  ok(/فتح التطبيق العملي/.test(await c.text('#pgNotice')) && PRAC(1).test(await c.text('#pgStats')), 'third device: the practice arrives open');
  await c.open(READ);
  ok(!(await c.evaluate(() => document.querySelector('#practice').classList.contains('locked'))), 'third device: the reading page opens the practice');

  // ---- part 2: its own topics, letters and lock, apart from part 1 (once it is published) ----
  if (P2LIVE) {
  const READ2 = '/memos/automation-from-zero/part-2/';
  await a.open(READ2); await a.finish(['t1', 't2']);
  ok((await a.$$eval('.tkey.on .kc', (k) => k.map((e) => e.textContent).join(''))) === 'تص' && /2 من 5/.test(await a.text('.p-count')), 'part 2 page: two topics give «تص»');
  await a.open(PG);
  ok(/7 من 10/.test(await a.text('#pgStats')) && (await a.locator('.pg-part').nth(1).locator('.pg-topics li.on').count()) === 2 && (await a.locator('.pg-part').nth(1).locator('.pg-word span.on').allTextContents()).join('') === 'تص', 'progress: part 2 card with its two topics and «تص»; 7 of 10 in all');
  ok((await a.locator('.pg-part').nth(1).locator('.pg-gate a').getAttribute('href')).endsWith('part-2/index.html#practice'), 'progress: part 2 lock leads to its own #practice');
  const link3 = await a.moveLink();
  await c.goto(link3); await c.waitForFunction(() => document.body.dataset.ready === '1'); await c.waitForTimeout(250);
  ok(/7 من 10/.test(await c.text('#pgStats')), 'third device: part 2 topics travel in the same link');
  await c.open(READ2); await c.fill('#gateWord', 'تصميم'); await c.click('#gateCode button'); await c.waitForTimeout(300);
  ok(!(await c.evaluate(() => document.querySelector('#practice').classList.contains('locked'))), 'part 2 page: the word «تصميم» from the PDF opens its practice');
  await c.open(READ);
  ok(!(await c.evaluate(() => document.querySelector('#practice').classList.contains('locked'))) && (await c.evaluate(() => localStorage.getItem('ramz-academy:practiceOpen:automation-from-zero:2'))) === 'true', 'part 2 opened under its own name; part 1 stays as it was');
  await c.open(PG);
  ok(/2 من 2/.test(await c.text('#pgStats')), 'progress: both practices open on the third device');
  } else console.log('--   part 2 is held back (catalog «soon»): its checks wait');

  // ---- links that must do nothing ----
  await c.open(PG); const before = await c.keys();
  await c.goto(B + PG + '#move=zbroken'); await c.waitForFunction(() => document.body.dataset.ready === '1');
  ok(/ما قدرنا نقرأ الرابط/.test(await c.text('#pgNotice')), 'a broken link: a clear message');
  const evil = await c.evaluate(() => Highlights.pack({ v: 1, r: { href: 'javascript:alert(1)', label: '<img src=x onerror=alert(1)>', time: Date.now() + 1e9 }, p: [['automation-from-zero', 1, { t1: true, x: '<b>' }, 'yes', [['<img src=x onerror=alert(2)>', '', '', 'o', '']]]] }));
  await c.goto(B + PG + '#move=' + evil); await c.waitForFunction(() => document.body.dataset.ready === '1'); await c.waitForTimeout(250);
  ok((await c.evaluate(() => JSON.parse(localStorage.getItem('ramz-academy:resume')).href)) !== 'javascript:alert(1)', 'a crafted link: an odd place is ignored');
  ok((await c.locator('.pg-q img').count()) === 0 && /&lt;img|<img/.test(await c.text('.pg-q')), 'a crafted link: a highlight shows as text, never as markup');
  ok(JSON.stringify(before.filter((k) => !k.startsWith('ramz-academy:hl:'))) === JSON.stringify((await c.keys()).filter((k) => !k.startsWith('ramz-academy:hl:'))), 'a crafted link: no new storage names');

  // ---- start over ----
  await m.open(PG); await m.click('#pgClear'); await m.waitForTimeout(250);
  const left = await m.keys();
  ok(/مسحنا/.test(await m.text('#pgNotice')) && new RegExp(`0 من ${NT}`).test(await m.text('#pgStats')) && /ما بدأت/.test(await m.text('#pgNow')), '«امسح تقدّمي»: back to empty');
  ok(!left.some((k) => /:(resume|done|practiceOpen)$|:hl:/.test(k)), `«امسح تقدّمي»: nothing of the reading left (${left.join(', ') || 'no keys'})`);

  ok(!errs.length, 'no script errors' + (errs.length ? ': ' + errs.join(' | ') : ''));
  await b.close(); server.close();
  console.log(bad ? `${bad} problem(s)` : '«تقدّمي» works end to end');
  process.exit(bad ? 1 : 0);
});
