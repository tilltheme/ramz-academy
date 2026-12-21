// RAMZ ACADEMY — the memo as a book: check every sheet, print the PDF, and screenshot the flip-book.
// Usage: npm run pdf  (part one)  ·  part two has its own source: tools/part-2 (npm run pdf:2)  ·  optional first argument: the out dir
// Fails if a glyph is not Alan Sans, an image does not load, or any sheet's content overflows its page.
const path = require('path'), fs = require('fs');
const { chromium } = require('playwright');
const N_PART = +(process.env.RAMZ_PART || 1), P1 = N_PART === 1;
const ROOT = path.resolve(__dirname, '..'), PART = path.join(ROOT, 'site', 'memos', 'automation-from-zero', 'part-' + N_PART), PAGE = 'file://' + path.join(PART, 'book.html');
const OUT = path.resolve(process.argv[2] || path.join(ROOT, 'tools', 'out', P1 ? '' : 'part-' + N_PART));
const PDF = path.join(OUT, `ramz-academy-part${N_PART}.pdf`);
(async () => {
  fs.mkdirSync(path.join(OUT, 'book'), { recursive: true });
  const b = await chromium.launch(); let bad = false;
  const p = await b.newPage({ viewport: { width: 1600, height: 1000 } });
  await p.goto(PAGE);
  await p.waitForFunction(() => document.body.dataset.ready === '1', null, { timeout: 20000 });

  // 1) overflow: the content of every sheet must fit its page
  const over = await p.evaluate(() => [...document.querySelectorAll('#store .page')].map((pg, i) => {
    const b = pg.querySelector('.pbody') || pg; return b.scrollHeight - b.clientHeight > 1 ? `${i + 1} (+${b.scrollHeight - b.clientHeight}px)` : null; }).filter(Boolean));
  console.log(over.length ? 'OVERFLOW on pages ' + over.join(', ') : 'all pages fit');
  if (over.length) bad = true;

  // 2) fonts and images (the store holds every sheet)
  const cdp = await p.context().newCDPSession(p); await cdp.send('DOM.enable'); await cdp.send('CSS.enable');
  const { root } = await cdp.send('DOM.getDocument', { depth: -1 });
  const { nodeIds } = await cdp.send('DOM.querySelectorAll', { nodeId: root.nodeId, selector: 'body *' });
  const used = {};
  for (const nodeId of nodeIds) { try { const { fonts } = await cdp.send('CSS.getPlatformFontsForNode', { nodeId }); for (const f of fonts) used[f.familyName] = (used[f.familyName] || 0) + f.glyphCount; } catch (_) {} }
  const broken = await p.evaluate(() => [...document.images].filter((i) => !i.naturalWidth).map((i) => i.src.slice(0, 80)));
  const other = Object.keys(used).filter((f) => !/^Alan Sans/.test(f));
  console.log(JSON.stringify(used), other.length ? 'FALLBACK ' + other : 'fonts OK', broken.length ? 'BROKEN IMG ' + broken : 'images OK');
  if (other.length || broken.length) bad = true;

  // 3) every sheet as a picture, then the spreads and a page mid-turn
  const n = await p.evaluate(() => document.querySelectorAll('#store .page').length);
  await p.screenshot({ path: path.join(OUT, 'book-closed.png') });
  await p.click('#next'); await p.waitForTimeout(1000);
  await p.screenshot({ path: path.join(OUT, 'book-spread-1.png') });
  await p.click('#next'); await p.waitForTimeout(450);
  await p.screenshot({ path: path.join(OUT, 'book-turning.png') });
  await p.waitForTimeout(700);
  await p.evaluate(() => { const r = document.getElementById('jump'); r.value = 4; r.dispatchEvent(new Event('input')); });
  await p.waitForTimeout(200); await p.screenshot({ path: path.join(OUT, 'book-spread-chapter.png') });
  const ph = await b.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
  await ph.goto(PAGE + '?p=8'); await ph.waitForFunction(() => document.body.dataset.ready === '1');
  await ph.screenshot({ path: path.join(OUT, 'book-phone.png') });

  // 4) the PDF, exactly what «اطبع / احفظ PDF» gives
  await p.emulateMedia({ media: 'print' });
  await p.pdf({ path: PDF, preferCSSPageSize: true, printBackground: true });
  console.log('pdf written,', n, 'pages');
  // title and author in the PDF's properties (read from the page's <title> and <meta name="author">)
  const meta = await p.evaluate(() => ({ t: document.title, a: (document.querySelector('meta[name=author]') || {}).content || '' }));
  try { require('child_process').execFileSync('python3', ['-c', 'import sys\nfrom pypdf import PdfReader, PdfWriter\nr=PdfReader(sys.argv[1]); w=PdfWriter(clone_from=r)\nw.add_metadata({"/Title": sys.argv[2], "/Author": sys.argv[3]})\nw.write(sys.argv[1])', PDF, meta.t, meta.a]); console.log('pdf metadata:', meta.a); }
  catch (e) { console.log('pypdf not available: PDF metadata skipped'); }
  // every sheet as a picture, taken from the PDF itself (page-01.png …)
  try { require('child_process').execFileSync('pdftoppm', ['-png', '-r', '96', PDF, path.join(OUT, 'book', 'page')]); }
  catch (e) { console.log('pdftoppm not available: page pictures skipped'); }
  // the site serves its own copies: the PDF next to the part, the cover next to the article
  fs.copyFileSync(PDF, path.join(PART, `automation-from-zero-part-${N_PART}.pdf`));
  // the memo's picture on the site is part one's cover
  if (P1 && fs.existsSync(path.join(OUT, 'book', 'page-01.png'))) fs.copyFileSync(path.join(OUT, 'book', 'page-01.png'), path.join(PART, '..', 'cover.png'));
  console.log(`copied into the site: part-${N_PART} PDF` + (P1 ? ', article cover' : ''));
  if (!P1) { await b.close(); if (bad) process.exit(1); return; }   // only part one has a practice PDF of its own

  // 5) the practice on its own (book.html?practice): offered on the site once the reader opens it.
  //    The memo's PDF above carries the locked page instead.
  const pp = await b.newPage({ viewport: { width: 1600, height: 1000 } });
  await pp.goto(PAGE + '?practice'); await pp.waitForFunction(() => document.body.dataset.ready === '1', null, { timeout: 20000 });
  const pover = await pp.evaluate(() => [...document.querySelectorAll('#store .page')].map((pg, i) => {
    const b = pg.querySelector('.pbody') || pg; return b.scrollHeight - b.clientHeight > 1 ? `${i + 1} (+${b.scrollHeight - b.clientHeight}px)` : null; }).filter(Boolean));
  if (pover.length) { console.log('PRACTICE OVERFLOW on pages ' + pover.join(', ')); bad = true; }
  await pp.emulateMedia({ media: 'print' });
  const PPDF = path.join(OUT, 'ramz-academy-part1-practice.pdf');
  await pp.pdf({ path: PPDF, preferCSSPageSize: true, printBackground: true });
  const pmeta = await pp.evaluate(() => ({ t: document.title, a: (document.querySelector('meta[name=author]') || {}).content || '', n: document.querySelectorAll('#store .page').length }));
  try { require('child_process').execFileSync('python3', ['-c', 'import sys\nfrom pypdf import PdfReader, PdfWriter\nr=PdfReader(sys.argv[1]); w=PdfWriter(clone_from=r)\nw.add_metadata({"/Title": sys.argv[2], "/Author": sys.argv[3]})\nw.write(sys.argv[1])', PPDF, pmeta.t, pmeta.a]); }
  catch (e) { console.log('pypdf not available: practice PDF metadata skipped'); }
  fs.copyFileSync(PPDF, path.join(PART, 'automation-from-zero-part-1-practice.pdf'));
  console.log('practice pdf written,', pmeta.n, 'pages, copied into the site');
  await b.close();
  if (bad) process.exit(1);
})();
