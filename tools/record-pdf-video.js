// أكاديمية رمـز — a phone video of the PDF path: download the part's PDF, read it and collect the five topic keys,
// open the practice on the site with the word, then the practice itself (and its own PDF).
// Usage: npm run pdf-video [out.mp4]   (default tools/out/practice-pdf.mp4) — vertical 1080×1920, real time, no sound.
// The site parts are the real pages (served from site/). The PDF reading uses tools/pdf-reader.html, which shows the real
// pages of the PDFs (rendered here with pdftoppm). Captions, tap rings and the letters tray are added only for the video.
const path = require('path'), http = require('http'), fs = require('fs'), { execFileSync } = require('child_process');
const { chromium } = require('playwright');
const ROOT = path.resolve(__dirname, '..'), SITE = path.join(ROOT, 'site'), OUTDIR = path.join(__dirname, 'out');
const PART = path.join(SITE, 'memos', 'automation-from-zero', 'part-1');
const OUT = path.resolve(process.argv[2] || path.join(OUTDIR, 'practice-pdf.mp4'));
const TMP = path.join(path.dirname(OUT), '.pdf-video-frames');
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.png': 'image/png', '.woff2': 'font/woff2', '.pdf': 'application/pdf' };

// the PDFs' pages as pictures for the reader
const pages = {};
for (const [doc, file] of [['main', 'automation-from-zero-part-1.pdf'], ['practice', 'automation-from-zero-part-1-practice.pdf']]) {
  const dir = path.join(OUTDIR, 'pdf-pages', doc); fs.rmSync(dir, { recursive: true, force: true }); fs.mkdirSync(dir, { recursive: true });
  execFileSync('pdftoppm', ['-png', '-r', '130', path.join(PART, file), path.join(dir, 'page')]);
  pages[doc] = fs.readdirSync(dir).filter((f) => f.endsWith('.png')).length;
}

const server = http.createServer((req, res) => {
  let p = decodeURIComponent(req.url.split('?')[0].split('#')[0]); if (p.endsWith('/')) p += 'index.html';
  const [base, rest] = p.startsWith('/_tools/') ? [__dirname, p.slice(7)] : p.startsWith('/_out/') ? [OUTDIR, p.slice(5)] : [SITE, p];
  const f = path.join(base, rest);
  if (!f.startsWith(base) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'content-type': TYPES[path.extname(f)] || 'application/octet-stream' }); fs.createReadStream(f).pipe(res);
});

// caption, tap ring, a "downloaded" notice and the letters tray — only for the recording
const OVERLAY = () => {
  try { localStorage.setItem('ramz-academy:hl-tip', '1'); } catch (_) {}
  const add = () => {
    if (document.getElementById('__cap')) return;
    const st = document.createElement('style');
    st.textContent = `[class*="rz-"]{display:none!important}
      #__cap{position:fixed;left:12px;right:12px;bottom:14px;z-index:2147483647;display:flex;align-items:center;gap:10px;padding:12px 16px 14px;border-radius:20px;
        background:#141413;color:#F2EFE8;font-family:'Alan Sans';font-weight:800;font-size:15.5px;line-height:1.45;direction:rtl;opacity:0;transform:translateY(16px);
        transition:opacity .3s,transform .3s;box-shadow:0 14px 30px -12px rgba(0,0,0,.45);pointer-events:none}
      #__cap.on{opacity:1;transform:none}#__cap b{flex:none;width:30px;height:30px;border-radius:50%;background:#FF5A1F;color:#141413;display:grid;place-items:center;font-size:14px;font-weight:900}
      #__ring{position:fixed;width:46px;height:46px;margin:-23px 0 0 -23px;border-radius:50%;border:3px solid #FF5A1F;background:rgba(255,90,31,.18);z-index:2147483646;pointer-events:none;opacity:0}
      #__ring.on{animation:__r .6s ease-out}@keyframes __r{0%{opacity:1;transform:scale(.35)}100%{opacity:0;transform:scale(1.35)}}
      #__dl{position:fixed;top:12px;left:12px;right:12px;z-index:2147483647;display:flex;align-items:center;gap:12px;padding:12px 14px;border-radius:18px;background:#F2EFE8;color:#141413;
        font-family:'Alan Sans';direction:rtl;box-shadow:0 14px 30px -10px rgba(0,0,0,.4);opacity:0;transform:translateY(-20px);transition:opacity .35s,transform .35s;pointer-events:none}
      #__dl.on{opacity:1;transform:none}#__dl i{width:38px;height:38px;border-radius:12px;background:#141413;color:#FF5A1F;display:grid;place-items:center;flex:none}
      #__dl b{display:block;font-size:14px;font-weight:800}#__dl span{display:block;font-size:12px;font-weight:700;color:#78746B;direction:ltr;text-align:right}
      #__tray{position:fixed;top:70px;left:50%;transform:translate(-50%,-10px);z-index:2147483646;display:flex;align-items:center;gap:6px;padding:7px 8px 7px 12px;border-radius:999px;
        background:#141413;color:#F2EFE8;font-family:'Alan Sans';font-size:13px;font-weight:800;direction:rtl;opacity:0;transition:opacity .35s,transform .35s;pointer-events:none}
      #__tray.on{opacity:1;transform:translate(-50%,0)}#__tray u{text-decoration:none;margin-left:4px}
      #__tray s{text-decoration:none;width:30px;height:30px;border-radius:50%;border:2px dashed rgba(242,239,232,.35);display:grid;place-items:center;font-size:16px;font-weight:900}
      #__tray s.f{border:0;background:#FF5A1F;color:#141413}`;
    document.head.appendChild(st);
    const mk = (id, html) => { const e = document.createElement('div'); e.id = id; e.innerHTML = html; document.body.appendChild(e); };
    mk('__cap', '<b></b><span></span>'); mk('__ring', '');
    mk('__dl', '<i><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12M7 10l5 5 5-5M4 20h16"/></svg></i><div><b>تم التحميل</b><span></span></div>');
    mk('__tray', '<u>حروفك:</u><s></s><s></s><s></s><s></s><s></s>');
  };
  if (document.body) add(); else document.addEventListener('DOMContentLoaded', add);
};

server.listen(0, async () => {
  const B = `http://localhost:${server.address().port}`;
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 405, height: 720 }, deviceScaleFactor: 8 / 3, isMobile: true, hasTouch: true, locale: 'ar-SA', acceptDownloads: true });
  await ctx.addInitScript(OVERLAY);
  const p = await ctx.newPage(), errs = []; p.on('pageerror', (e) => errs.push(e.message));
  const wait = (ms) => p.waitForTimeout(ms);
  const open = async (url, ready) => { await p.goto(B + url); await p.waitForFunction(ready); await p.evaluate(() => { document.documentElement.style.scrollBehavior = 'auto'; }); };
  const cap = (n, text) => p.evaluate(([n, t]) => { const c = document.getElementById('__cap'); c.classList.remove('on');
    setTimeout(() => { c.querySelector('b').textContent = n; c.querySelector('span').textContent = t; c.classList.add('on'); }, 220); }, [n, text]);
  const ring = (x, y) => p.evaluate(([x, y]) => { const g = document.getElementById('__ring'); g.style.left = x + 'px'; g.style.top = y + 'px'; g.classList.remove('on'); void g.offsetWidth; g.classList.add('on'); }, [x, y]);
  const scrollTo = (sel, top = 110, ms = 1400) => p.evaluate(([sel, top, ms]) => new Promise((done) => {
    const el = document.querySelector(sel), y0 = scrollY, y1 = Math.max(0, el.getBoundingClientRect().top + scrollY - top), t0 = performance.now();
    const ease = (x) => x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
    const step = (now) => { const k = Math.min(1, (now - t0) / ms); window.scrollTo(0, y0 + (y1 - y0) * ease(k)); k < 1 ? requestAnimationFrame(step) : done(); };
    requestAnimationFrame(step); }), [sel, top, ms]);
  const scrollBy = (dy, ms) => p.evaluate(([dy, ms]) => new Promise((done) => { const y0 = scrollY, t0 = performance.now();
    const step = (now) => { const k = Math.min(1, (now - t0) / ms); window.scrollTo(0, y0 + dy * k); k < 1 ? requestAnimationFrame(step) : done(); }; requestAnimationFrame(step); }), [dy, ms]);
  const tap = async (sel) => { const r = await p.evaluate((sel) => { const r = document.querySelector(sel).getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; }, sel);
    await ring(r.x, r.y); await wait(260); await p.evaluate((sel) => document.querySelector(sel).click(), sel); };
  const tray = (letters) => p.evaluate((L) => { const t = document.getElementById('__tray'); t.classList.add('on'); t.querySelectorAll('s').forEach((s, i) => { s.textContent = L[i] || ''; s.classList.toggle('f', !!L[i]); }); }, letters);

  // ---------- record ----------
  fs.rmSync(TMP, { recursive: true, force: true }); fs.mkdirSync(TMP, { recursive: true });
  const cdp = await ctx.newCDPSession(p), frames = [];
  cdp.on('Page.screencastFrame', ({ data, metadata, sessionId }) => { frames.push({ t: metadata.timestamp, data }); cdp.send('Page.screencastFrameAck', { sessionId }).catch(() => {}); });
  const rec = () => cdp.send('Page.startScreencast', { format: 'jpeg', quality: 90, maxWidth: 1080, maxHeight: 1920, everyNthFrame: 1 });

  // 1) download the PDF from the memo's page
  await open('/memos/automation-from-zero/', () => document.body.dataset.ready === '1'); await rec();
  await cap('1', 'صفحة مذكرة «أتمتة الأعمال من الصفر» في موقع الأكاديمية'); await wait(2400);
  await scrollTo('.prow', 120, 1800); await cap('2', 'الجزء الأول: اضغط «PDF» ويتحمّل على جوالك'); await wait(1800);
  const dl = p.waitForEvent('download'); await tap('.prow .pact a[download]'); const file = (await dl).suggestedFilename();
  await p.evaluate((f) => { const d = document.getElementById('__dl'); d.querySelector('span').textContent = f; d.classList.add('on'); }, file);
  await wait(1200); await cap('3', 'افتحه من التنزيلات في جوالك'); await wait(2200);

  // 2) read the PDF and collect the keys
  await open(`/_tools/pdf-reader.html?doc=main&n=${pages.main}&file=${encodeURIComponent(file)}`, () => window.READY === true);
  await cap('4', 'اقرأ المذكرة صفحة صفحة… مثل أي كتاب'); await wait(1800);
  const V = (fn, ...a) => p.evaluate(([fn, a]) => window.V[fn](...a), [fn, a]);
  for (const k of [2, 4, 6]) { await V('go', k, 0, .12, 1700); await wait(700); }
  await V('go', 8, .955, .5, 1600); await wait(300);
  await cap('5', 'في أسفل آخر صفحة من كل موضوع: حرف المفتاح'); await V('zoom', 8, .45, .955, 2.6); await wait(1400);
  let pt = await V('at', 8, .396, .955); await ring(pt.x, pt.y); await tray(['ا']); await wait(1800); await V('unzoom'); await wait(800);
  await cap('6', 'كمّل القراءة، واجمع الحروف الخمسة بالترتيب');
  const keys = [[10, 'ن'], [12, 'ط'], [14, 'ل'], [15, 'ق']], got = ['ا'];
  for (const [k, l] of keys) { await V('go', k, .955, .5, 1500); await V('zoom', k, .45, .955, 2.2); await wait(800);
    pt = await V('at', k, .396, .955); await ring(pt.x, pt.y); got.push(l); await tray(got); await wait(900); await V('unzoom'); await wait(600); }
  await V('go', 17, 0, .1, 1500); await cap('7', 'صفحة 17: التطبيق العملي مقفل… وكلمتك جاهزة: انطلق'); await wait(3000);
  await V('go', 17, .687, .55, 900); await wait(500);
  await cap('8', 'اضغط الرابط في الصفحة'); await wait(1200);
  pt = await V('at', 17, .5, .687); await ring(pt.x, pt.y); await wait(900);

  // 3) the practice on the site: type the word
  await open('/memos/automation-from-zero/part-1/#practice', () => document.body.dataset.ready === '1');
  await tray(got);
  await scrollTo('#practice', 90, 300); await cap('9', 'يفتح التطبيق العملي في الموقع… وهو مقفل'); await wait(2600);
  await scrollTo('#gateCode', 200, 1600); await cap('10', 'اكتب الكلمة اللي جمعتها'); await wait(1000);
  await tap('#gateWord'); await p.type('#gateWord', 'انطلق', { delay: 260 }); await wait(700);
  await tap('#gateCode button'); await wait(700);
  await p.evaluate(() => document.getElementById('__tray').classList.remove('on'));
  await cap('11', 'انفتح التطبيق العملي!'); await wait(1600);
  await scrollTo('#practice', 90, 1200); await wait(600);
  await cap('12', 'اتبع الخطوات الثمان على جوالك في تطبيق «الاختصارات»'); await scrollBy(2300, 9000); await wait(600);
  await scrollTo('.practice-body > a[download]', 380, 1500); await cap('13', 'وتقدر تحمّل التطبيق العملي PDF'); await wait(1200);
  const dl2 = p.waitForEvent('download'); await tap('.practice-body > a[download]'); const file2 = (await dl2).suggestedFilename();
  await p.evaluate((f) => { const d = document.getElementById('__dl'); d.querySelector('span').textContent = f; d.classList.add('on'); }, file2); await wait(2000);

  // 4) the practice PDF, then the summary
  await open(`/_tools/pdf-reader.html?doc=practice&n=${pages.practice}&file=${encodeURIComponent(file2)}`, () => window.READY === true);
  await cap('14', 'ملف التطبيق العملي: الخطوات في صفحتين، تطبّقها خطوة بخطوة'); await wait(1600);
  await V('go', 1, .45, .3, 2200); await wait(700); await V('go', 2, .2, .1, 2400); await wait(1800);
  await p.evaluate(() => document.getElementById('__cap').classList.remove('on')); await V('end'); await wait(4200);

  await cdp.send('Page.stopScreencast'); await wait(200);
  await b.close(); server.close();

  // ---------- frames → MP4 (each frame lasts until the next one) ----------
  const list = [];
  frames.forEach((f, i) => { const name = `f${String(i).padStart(5, '0')}.jpg`; fs.writeFileSync(path.join(TMP, name), Buffer.from(f.data, 'base64'));
    const next = frames[i + 1] ? frames[i + 1].t : f.t + 1.5; list.push(`file '${name}'`, `duration ${Math.max(0.001, Math.min(4, next - f.t)).toFixed(4)}`); });
  list.push(`file 'f${String(frames.length - 1).padStart(5, '0')}.jpg'`);
  fs.writeFileSync(path.join(TMP, 'list.txt'), list.join('\n'));
  execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', path.join(TMP, 'list.txt'),
    '-vf', 'fps=30,scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=0xF2EFE8',
    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '24', '-preset', 'medium', '-movflags', '+faststart', OUT]);
  fs.rmSync(TMP, { recursive: true, force: true });
  console.log(`video: ${OUT} (${frames.length} frames, ${(frames[frames.length - 1].t - frames[0].t).toFixed(1)}s)`);
  if (errs.length) { console.log('JS errors:', errs.join(' | ')); process.exit(1); }
});
