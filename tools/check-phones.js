// أكاديمية رمـز — phones: no line cut off or hidden, at any common phone width and with the phone's text made bigger.
// Usage: npm run check-phones   (or: NODE_PATH=/opt/node22/lib/node_modules node tools/check-phones.js)
// Many Samsung phones have the system text size turned up; the browser then makes every font bigger
// (or zooms the page, which is the same as a narrower screen). We test 280px (Galaxy Fold cover screen) to 412px,
// at normal text, +15% and +30%. For every line of text on every page:
//   EDGE  the line runs past the screen edge (the page hides what's outside, so the reader sees half a line)
//   CLIP  the line runs out of a box that hides overflow
//   HIDE  the line is light-on-light or dark-on-dark (e.g. light text left outside the dark shape)
// The book's pages are fixed sheets like the PDF, so the book is checked at normal and +15% text only.
const path = require('path'), http = require('http'), fs = require('fs');
const { chromium } = require('playwright');
const DIST = path.resolve(__dirname, '..', 'site');
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.png': 'image/png', '.woff2': 'font/woff2', '.pdf': 'application/pdf' };
const server = http.createServer((req, res) => {
  // the readers' login, set up but not signed in: /login/ shows its form, «تقدّمي» its «ادخل برقم جوالك»
  // a part published from the admin platform (the example in tools/fixtures), for /memos/read/
  if (/^\/api\/pub\/(page|catalog|img|pdf)$/.test(req.url.split('?')[0])) {
    const fx = JSON.parse(require('fs').readFileSync(require('path').resolve(__dirname, 'fixtures', 'pub-page-example.json'), 'utf8')), w = req.url.split('?')[0];
    if (w === '/api/pub/img') { res.writeHead(200, { 'content-type': 'image/jpeg' }); return res.end(Buffer.from('/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAAIAAgBAREA/8QAFQABAQAAAAAAAAAAAAAAAAAAAAf/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oACAEBAAA/AL+AD//Z', 'base64')); }
    if (w === '/api/pub/pdf') { res.writeHead(200, { 'content-type': 'application/pdf' }); return res.end('%PDF-1.4\n%%EOF'); }
    res.writeHead(200, { 'content-type': 'application/json' });
    return res.end(JSON.stringify(w === '/api/pub/page' ? { ok: true, page: { ...fx, img: '/api/pub/img?n=', pdf: '/api/pub/pdf' } }
      : { ok: true, parts: [{ memo: fx.memo, part: fx.part, partName: fx.partName, memoTitle: fx.memoTitle, pages: fx.pages, url: `/memos/read/?m=${fx.memo}&p=${fx.part}` }] }));
  }
  // the example course (a test fixture) on the preview pages; the public courses.json has none
  if (req.url.split('?')[0] === '/assets/courses.json' && /preview|register|courses\/my|courses\/done/.test(req.headers.referer || '')) { res.writeHead(200, { 'content-type': 'application/json' }); return res.end(require('fs').readFileSync(require('path').resolve(__dirname, 'fixtures', 'courses-example.json'))); }
  if (req.url.split('?')[0] === '/api/courses/status') { res.writeHead(200, { 'content-type': 'application/json' }); return res.end(JSON.stringify({ ok: true, status: 'paid', course: 'أساسيات الأتمتة لأصحاب الأعمال' })); }
  if (req.url.split('?')[0] === '/api/courses/mine') { const c = JSON.parse(require('fs').readFileSync(require('path').resolve(__dirname, 'fixtures', 'courses-example.json'), 'utf8')).courses[0];
    res.writeHead(200, { 'content-type': 'application/json' }); return res.end(JSON.stringify({ ok: true, phone: '+96650•••4567', courses: [{ ...c, sessions: c.sessions.map((x, k) => ({ ...x, live: k === 0 ? 'https://zoom.us/j/1' : '', rec: k === 0 ? 'https://example.com/r/1' : '' })) }] })); }
  if (req.url.split('?')[0] === '/api/auth/me') { res.writeHead(200, { 'content-type': 'application/json' }); return res.end('{"ok":true,"in":false,"gate":true,"ready":true}'); }
  let p = decodeURIComponent(req.url.split('?')[0].split('#')[0]); if (p.endsWith('/')) p += 'index.html';
  const f = path.join(DIST, p);
  if (!f.startsWith(DIST) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404, { 'content-type': TYPES['.html'] }); return res.end(fs.readFileSync(path.join(DIST, '404.html'))); }
  res.writeHead(200, { 'content-type': TYPES[path.extname(f)] || 'application/octet-stream' }); fs.createReadStream(f).pipe(res);
});
// part-1 twice: as a first visit (the practice still locked) and with the practice open (?open)
const PAGES = ['/', '/memos/', '/courses/', '/subscribe/', '/privacy/', '/progress/', '/login/', '/courses/?preview', '/courses/register/?c=example-automation-basics&preview', '/courses/done/?e=x&t=y', '/courses/my/', '/memos/read/?m=automation-from-zero&p=3', '/memos/automation-from-zero/', '/memos/automation-from-zero/part-1/', '/memos/automation-from-zero/part-1/?open', '/memos/automation-from-zero/part-2/', '/memos/automation-from-zero/part-2/?open', '/memos/automation-from-zero/part-1/book.html', '/404.html'];
const WIDTHS = [280, 320, 360, 384, 412], SCALES = [1, 1.15, 1.3];

// runs in the page: every line of text that is cut off or can't be seen
const inspect = () => {
  const vw = document.documentElement.clientWidth, out = [];
  const lum = (c) => { const m = c.match(/[\d.]+/g); if (!m) return null; const [r, g, b, a = 1] = m.map(Number); if (a < .05) return null;
    const f = (v) => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }; return .2126 * f(r) + .7152 * f(g) + .0722 * f(b); };
  const contrast = (a, b) => (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
  const PAPER = lum('rgb(242,239,232)'), INK = lum('rgb(20,20,19)');
  const bgAt = (el, x, y) => {             // what is behind the text at (x, y): a box colour, the dark shape, or the paper
    for (let e = el; e && e !== document.documentElement; e = e.parentElement) {
      const cs = getComputedStyle(e), l = lum(cs.backgroundColor); if (l !== null) return l;
      if (cs.backgroundImage !== 'none' && !/gradient/.test(cs.backgroundImage)) return null;
      if (e.classList.contains('shape')) {
        const svg = e.querySelector(':scope > svg.shape-bg'), p = svg && svg.querySelector('path');
        if (!p) return 'unpainted';
        const r = svg.getBoundingClientRect(), pt = svg.createSVGPoint(); pt.x = x - r.left; pt.y = y - r.top;
        if (p.isPointInFill(pt)) return INK;
      }
    }
    return PAPER;
  };
  const name = (el) => `<${el.tagName.toLowerCase()}${typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/).join('.') : ''}>`;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n; (n = walker.nextNode());) {
    if (!n.textContent.trim()) continue;
    const el = n.parentElement, cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || el.closest('[hidden],[aria-hidden="true"],.ticker,dialog:not([open]),svg')) continue;
    const rg = document.createRange(); rg.selectNodeContents(n);
    const txt = `«${n.textContent.trim().slice(0, 40)}» ${name(el)}`;
    for (const r of [...rg.getClientRects()].filter((q) => q.width > 1 && q.height > 1)) {
      if (r.left < -1 || r.right > vw + 1) { out.push(`EDGE  ${txt} (${Math.round(r.left)}..${Math.round(r.right)} of ${vw}px)`); break; }
      let clip = null;
      for (let a = el; a && a !== document.body; a = a.parentElement) {
        const s = getComputedStyle(a); if (!/(hidden|clip)/.test(s.overflowX + s.overflowY)) continue;
        const ar = a.getBoundingClientRect();
        if (r.left < ar.left - 1 || r.right > ar.right + 1 || r.top < ar.top - 1 || r.bottom > ar.bottom + 1) { clip = a; break; }
      }
      if (clip) { out.push(`CLIP  ${txt} in ${name(clip)}`); break; }
      const fg = lum(cs.color); if (fg === null) continue;
      let bad = null;
      for (const x of [r.left + 2, r.left + r.width / 2, r.right - 2]) {
        const bg = bgAt(el, x, r.top + r.height / 2);
        if (bg === 'unpainted') { bad = 'dark shape not drawn'; break; }
        if (bg !== null && contrast(fg, bg) < 2) { bad = 'same colour as the background'; break; }
      }
      if (bad) { out.push(`HIDE  ${txt}: ${bad}`); break; }
    }
  }
  const h = document.documentElement.scrollWidth - innerWidth; if (h > 0) out.unshift(`EDGE  the page is ${h}px wider than the screen`);
  return out;
};

let bad = 0;
server.listen(0, async () => {
  const B = `http://localhost:${server.address().port}`, b = await chromium.launch();
  for (const w of WIDTHS) for (const s of SCALES) {
    const ctx = await b.newContext({ viewport: { width: w, height: 800 }, isMobile: true, hasTouch: true, reducedMotion: 'reduce' });
    for (const pg of PAGES) {
      if (s > 1.15 && pg.endsWith('book.html')) continue;
      const p = await ctx.newPage(), errs = [];
      p.on('pageerror', (e) => errs.push(e.message));
      if (pg.endsWith('?open')) await p.addInitScript(() => { localStorage.setItem('ramz-academy:practiceOpen', 'true'); localStorage.setItem('ramz-academy:practiceOpen:automation-from-zero:2', 'true'); });
      await p.goto(B + pg);
      if (!pg.endsWith('404.html')) await p.waitForFunction(() => document.body.dataset.ready === '1', null, { timeout: 20000 }).catch(() => errs.push('page never got ready'));
      if (s !== 1) {   // the phone's bigger text: every font on the page grows by s
        await p.evaluate((s) => { const els = [...document.querySelectorAll('body, body *')], fs = els.map((e) => parseFloat(getComputedStyle(e).fontSize));
          els.forEach((e, i) => e.style.setProperty('font-size', fs[i] * s + 'px', 'important')); }, s);
        await p.waitForTimeout(400);
      }
      const res = await p.evaluate(inspect), label = `${w}px, text ${s === 1 ? 'normal' : '+' + Math.round((s - 1) * 100) + '%'}, ${pg}`;
      if (res.length || errs.length) { bad++; console.log(`FAIL ${label}` + (errs.length ? ' JS: ' + errs.join(' | ') : '')); res.slice(0, 8).forEach((l) => console.log('       ' + l)); if (res.length > 8) console.log(`       … ${res.length - 8} more`); }
      else console.log(`OK   ${label}`);
      await p.close();
    }
    await ctx.close();
  }
  await b.close(); server.close();
  console.log(bad ? `${bad} problem(s)` : 'every line shows in full on every phone');
  process.exit(bad ? 1 : 0);
});
