// أكاديمية رمـز — check site/ the way a host serves it: over HTTP, from the folder alone.
// Usage: npm run check   (or: node tools/check-site.js)
// Every page: ready, no script errors, every glyph Alan Sans, every image loads, every request answered,
// nothing requested from outside the site, every internal link answers 200. Plus the PDF, the icon, the preview.
const path = require('path'), http = require('http'), fs = require('fs');
const { chromium, devices } = require('playwright');
const DIST = path.resolve(__dirname, '..', 'site');
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.png': 'image/png', '.woff2': 'font/woff2', '.pdf': 'application/pdf', '.txt': 'text/plain', '.xml': 'application/xml' };
const server = http.createServer((req, res) => {
  // the readers' login lives in the receiver (deploy/subscribe, tools/check-login.js); here it answers like a site where it is not set up yet
  // a part published from the admin platform (the example in tools/fixtures), for /memos/read/
  if (/^\/api\/pub\/(page|catalog|img|pdf)$/.test(req.url.split('?')[0])) {
    const fx = JSON.parse(require('fs').readFileSync(require('path').resolve(__dirname, 'fixtures', 'pub-page-check.json'), 'utf8')), w = req.url.split('?')[0];
    if (w === '/api/pub/img') { res.writeHead(200, { 'content-type': 'image/jpeg' }); return res.end(require('fs').readFileSync(require('path').resolve(__dirname, 'fixtures', 'pub-fig-wide.jpg'))); }
    if (w === '/api/pub/pdf') { res.writeHead(200, { 'content-type': 'application/pdf' }); return res.end('%PDF-1.4\n%%EOF'); }
    res.writeHead(200, { 'content-type': 'application/json' });
    return res.end(JSON.stringify(w === '/api/pub/page' ? { ok: true, page: { ...fx, bookPages: 4, img: '/api/pub/img?n=', pdf: '/api/pub/pdf' } }
      : { ok: true, parts: [{ memo: fx.memo, part: fx.part, partName: fx.partName, memoTitle: fx.memoTitle, pages: fx.pages, url: `/memos/read/?m=${fx.memo}&p=${fx.part}` }] }));
  }
  // the example course (a test fixture) on the preview pages; the public courses.json has none
  if (req.url.split('?')[0] === '/assets/courses.json' && /preview|register|courses\/my|courses\/done/.test(req.headers.referer || '')) { res.writeHead(200, { 'content-type': 'application/json' }); return res.end(require('fs').readFileSync(require('path').resolve(__dirname, 'fixtures', 'courses-example.json'))); }
  if (req.url.split('?')[0] === '/api/courses/status') { res.writeHead(200, { 'content-type': 'application/json' }); return res.end(JSON.stringify({ ok: true, status: 'paid', course: 'أساسيات الأتمتة لأصحاب الأعمال' })); }
  if (req.url.split('?')[0] === '/api/courses/mine') { const c = JSON.parse(require('fs').readFileSync(require('path').resolve(__dirname, 'fixtures', 'courses-example.json'), 'utf8')).courses[0];
    res.writeHead(200, { 'content-type': 'application/json' }); return res.end(JSON.stringify({ ok: true, phone: '+96650•••4567', courses: [{ ...c, sessions: c.sessions.map((x, k) => ({ ...x, live: k === 0 ? 'https://zoom.us/j/1' : '', rec: k === 0 ? 'https://example.com/r/1' : '' })) }] })); }
  if (req.url.split('?')[0] === '/api/auth/me') { res.writeHead(200, { 'content-type': 'application/json' }); return res.end('{"ok":true,"in":false,"gate":false,"ready":false}'); }
  let p = decodeURIComponent(req.url.split('?')[0].split('#')[0]); if (p.endsWith('/')) p += 'index.html';
  const f = path.join(DIST, p);
  if (!f.startsWith(DIST) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404, { 'content-type': TYPES['.html'] }); return res.end(fs.readFileSync(path.join(DIST, '404.html'))); }
  res.writeHead(200, { 'content-type': TYPES[path.extname(f)] || 'application/octet-stream' }); fs.createReadStream(f).pipe(res);
});
const PAGES = ['/', '/memos/', '/courses/', '/subscribe/', '/privacy/', '/progress/', '/login/', '/courses/?preview', '/courses/register/?c=example-automation-basics&preview', '/courses/done/?e=x&t=y', '/courses/my/', '/memos/read/?m=automation-from-zero&p=3', '/memos/read/book.html?m=automation-from-zero&p=3', '/memos/automation-from-zero/', '/memos/automation-from-zero/part-1/', '/memos/automation-from-zero/part-2/', '/memos/automation-from-zero/part-1/book.html', '/memos/automation-from-zero/part-2/book.html'];
let bad = 0; const ok = (c, m) => { console.log((c ? 'OK   ' : 'FAIL ') + m); if (!c) bad++; };
// every page loads its stylesheets and scripts by their current version (?v=…), so a phone never mixes old files with a new page
{ let r = ''; try { r = require('child_process').execFileSync('node', [path.join(__dirname, 'stamp-assets.js'), '--check'], { encoding: 'utf8' }); ok(true, 'pages load the current versions of their files'); }
  catch (e) { ok(false, 'pages load old versions of their files — run: npm run stamp\n' + (e.stdout || '')); } }

server.listen(0, async () => {
  const B = `http://localhost:${server.address().port}`;
  const b = await chromium.launch();
  for (const [name, ctxOpts] of [['desktop', { viewport: { width: 1440, height: 900 } }], ['phone', devices['iPhone 13']]]) {
    const ctx = await b.newContext(ctxOpts);
    for (const pg of PAGES) {
      const p = await ctx.newPage(), errs = [], failed = [], outside = [];
      p.on('pageerror', (e) => errs.push(e.message));
      p.on('requestfailed', (r) => failed.push(r.url()));
      p.on('response', (r) => { if (r.status() >= 400) failed.push(r.status() + ' ' + r.url()); });
      p.on('request', (r) => { const u = r.url(); if (!u.startsWith(B) && !u.startsWith('data:') && !u.startsWith('blob:')) outside.push(u); });
      await p.goto(B + pg); await p.waitForFunction(() => document.body.dataset.ready === '1', null, { timeout: 20000 });
      const cdp = await ctx.newCDPSession(p); await cdp.send('DOM.enable'); await cdp.send('CSS.enable');
      const { root } = await cdp.send('DOM.getDocument', { depth: -1 });
      const { nodeIds } = await cdp.send('DOM.querySelectorAll', { nodeId: root.nodeId, selector: 'body *' });
      const fonts = new Set(); for (const nodeId of nodeIds) { try { (await cdp.send('CSS.getPlatformFontsForNode', { nodeId })).fonts.forEach((f) => fonts.add(f.familyName)); } catch (_) {} }
      const broken = await p.evaluate(() => [...document.images].filter((i) => !i.naturalWidth && !(i.loading === 'lazy' && !i.complete)).map((i) => i.src));
      const hscroll = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      const other = [...fonts].filter((f) => !/^Alan Sans/.test(f));
      ok(!errs.length && !failed.length && !outside.length && !other.length && !broken.length && hscroll <= 0,
        `${name} ${pg}` + (errs.length ? ' JS:' + errs : '') + (failed.length ? ' FAILED:' + failed : '') + (outside.length ? ' OUTSIDE:' + outside : '') + (other.length ? ' FONT:' + other : '') + (broken.length ? ' IMG:' + broken : '') + (hscroll > 0 ? ' HSCROLL' : ''));
      if (name === 'desktop') {
        const links = await p.evaluate(() => [...new Set([...document.querySelectorAll('a[href]')].map((a) => a.href).filter((h) => h.startsWith(location.origin)).map((h) => h.split('#')[0]))]);
        for (const l of links) { const r = await ctx.request.get(l); if (r.status() !== 200) ok(false, `link ${l} → ${r.status()}`); }
        const head = await p.evaluate(() => ({ icon: !!document.querySelector('link[rel=icon]'), og: (document.querySelector('meta[property="og:image"]') || {}).content }));
        if (!head.icon || !head.og) ok(false, `${pg} misses the icon or the share preview`);
      }
      await p.close();
    }
    await ctx.close();
  }
  const r404 = await (await b.newContext()).request.get(B + '/no-such-page');
  ok(r404.status() === 404 && (await r404.text()).includes('الصفحة مو موجودة'), 'unknown address shows the academy 404 page');
  for (const f of ['/assets/brand/share.png', '/assets/brand/icon-512.png', '/memos/automation-from-zero/part-1/automation-from-zero-part-1.pdf', '/robots.txt']) {
    const r = await (await b.newContext()).request.get(B + f); ok(r.status() === 200, `${f} served`);
  }
  await b.close(); server.close();
  console.log(bad ? `${bad} problem(s)` : 'site is ready to publish');
  process.exit(bad ? 1 : 0);
});
