// أكاديمية رمـز — a phone recording of the locked practice: announced at the start, locked, five topics marked, opened.
// Usage: npm run gate-video [out.mp4]   (default tools/out/practice-gate.mp4) — vertical 1080×1920, real time, no sound.
// Records the real reading page (served from site/) with Chrome's screencast; captions and tap rings are added only for the video.
const path = require('path'), http = require('http'), fs = require('fs'), { execFileSync } = require('child_process');
const { chromium } = require('playwright');
const DIST = path.resolve(__dirname, '..', 'site');
const OUT = path.resolve(process.argv[2] || path.join(__dirname, 'out', 'practice-gate.mp4'));
const TMP = path.join(path.dirname(OUT), '.gate-frames');
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.png': 'image/png', '.woff2': 'font/woff2', '.pdf': 'application/pdf' };
const server = http.createServer((req, res) => {
  let p = decodeURIComponent(req.url.split('?')[0].split('#')[0]); if (p.endsWith('/')) p += 'index.html';
  const f = path.join(DIST, p);
  if (!f.startsWith(DIST) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'content-type': TYPES[path.extname(f)] || 'application/octet-stream' }); fs.createReadStream(f).pipe(res);
});

// caption + tap ring, only for the recording
const OVERLAY = () => {
  try { localStorage.setItem('ramz-academy:hl-tip', '1'); } catch (_) {}   // the one-time highlighting tip would cover the top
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
      .gate-toast{bottom:92px!important}`;
    document.head.appendChild(st);
    const c = document.createElement('div'); c.id = '__cap'; c.innerHTML = '<b></b><span></span>';
    const r = document.createElement('div'); r.id = '__ring';
    document.body.append(c, r);
  };
  if (document.body) add(); else document.addEventListener('DOMContentLoaded', add);
};

server.listen(0, async () => {
  const U = `http://localhost:${server.address().port}/memos/automation-from-zero/part-1/`;
  const b = await chromium.launch();
  // 405×720 at 8/3 → 1080×1920 frames
  const ctx = await b.newContext({ viewport: { width: 405, height: 720 }, deviceScaleFactor: 8 / 3, isMobile: true, hasTouch: true, locale: 'ar-SA' });
  await ctx.addInitScript(OVERLAY);
  const p = await ctx.newPage(), errs = []; p.on('pageerror', (e) => errs.push(e.message));
  await p.goto(U); await p.waitForFunction(() => document.body.dataset.ready === '1');
  await p.evaluate(() => { document.documentElement.style.scrollBehavior = 'auto'; });
  await p.waitForTimeout(500);

  const wait = (ms) => p.waitForTimeout(ms);
  const cap = (n, text) => p.evaluate(([n, t]) => { const c = document.getElementById('__cap'); c.classList.remove('on');
    setTimeout(() => { c.querySelector('b').textContent = n; c.querySelector('span').textContent = t; c.classList.add('on'); }, 220); }, [n, text]);
  // smooth scroll so the element's top lands `top` px below the screen's top
  const scrollTo = (sel, top = 110, ms = 1400) => p.evaluate(([sel, top, ms]) => new Promise((done) => {
    const el = document.querySelector(sel), y0 = scrollY, y1 = Math.max(0, el.getBoundingClientRect().top + scrollY - top), t0 = performance.now();
    const ease = (x) => x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
    const step = (now) => { const k = Math.min(1, (now - t0) / ms); window.scrollTo(0, y0 + (y1 - y0) * ease(k)); k < 1 ? requestAnimationFrame(step) : done(); };
    requestAnimationFrame(step); }), [sel, top, ms]);
  const scrollBy = (dy, ms) => p.evaluate(([dy, ms]) => new Promise((done) => { const y0 = scrollY, t0 = performance.now();
    const step = (now) => { const k = Math.min(1, (now - t0) / ms); window.scrollTo(0, y0 + dy * k); k < 1 ? requestAnimationFrame(step) : done(); }; requestAnimationFrame(step); }), [dy, ms]);
  const tap = async (sel) => {
    await p.evaluate((sel) => { const r = document.querySelector(sel).getBoundingClientRect(), g = document.getElementById('__ring');
      g.style.left = (r.left + r.width / 2) + 'px'; g.style.top = (r.top + r.height / 2) + 'px'; g.classList.remove('on'); void g.offsetWidth; g.classList.add('on'); }, sel);
    await wait(260); await p.evaluate((sel) => document.querySelector(sel).click(), sel);
  };

  // ---------- record ----------
  fs.rmSync(TMP, { recursive: true, force: true }); fs.mkdirSync(TMP, { recursive: true });
  const cdp = await ctx.newCDPSession(p), frames = [];
  cdp.on('Page.screencastFrame', ({ data, metadata, sessionId }) => { frames.push({ t: metadata.timestamp, data }); cdp.send('Page.screencastFrameAck', { sessionId }).catch(() => {}); });
  await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 90, maxWidth: 1080, maxHeight: 1920, everyNthFrame: 1 });

  await cap('1', 'صفحة قراءة الجزء الأول من مذكرة «أتمتة الأعمال من الصفر»'); await wait(2600);
  await scrollTo('#gateNote', 150, 2200); await cap('2', 'في بداية الفصل: تنبيه إن في نهايته تطبيق عملي، وينفتح بعد ما تخلص المواضيع الخمسة'); await wait(4200);
  await scrollTo('#practice', 90, 2400); await cap('3', 'التطبيق العملي مقفل: يبين عنوانه، والمواضيع الخمسة اللي لازم تخلصها'); await wait(2400);
  await scrollBy(260, 1200); await wait(2000);
  await cap('4', 'اضغط على أي موضوع وتروح له'); await wait(1400);
  await tap('#gateLeft a[href="#t1"]'); await wait(1600);
  await scrollTo('.done-btn[data-id="t1"]', 330, 1600); await cap('5', 'في آخر كل موضوع: «علّم الموضوع كمنتهٍ»'); await wait(1800);
  await tap('.done-btn[data-id="t1"]'); await wait(1900);
  await cap('6', 'وكذا لين تخلص الخمسة… وشريط التقدّم فوق يمشي معك');
  for (const id of ['t2', 't3', 't4']) { await scrollTo(`.done-btn[data-id="${id}"]`, 330, 1500); await wait(500); await tap(`.done-btn[data-id="${id}"]`); await wait(1100); }
  await scrollTo('.done-btn[data-id="t5"]', 330, 1500); await cap('7', 'آخر موضوع…'); await wait(1300);
  await tap('.done-btn[data-id="t5"]'); await wait(700);
  await cap('8', 'انفتح التطبيق العملي! ويبقى مفتوح لك في هذا المتصفح'); await wait(3200);
  await tap('.gate-toast a'); await wait(1800);
  await cap('9', 'التطبيق العملي كامل: القطع الخمس والخطوات'); await wait(1200);
  await scrollBy(1500, 6500); await wait(900);
  await scrollTo('#gateNote', 150, 2200); await cap('10', 'وبطاقة البداية صارت زر يوديك للتطبيق العملي'); await wait(3800);

  await cdp.send('Page.stopScreencast'); await wait(200);
  await b.close(); server.close();

  // ---------- frames → MP4 (each frame lasts until the next one) ----------
  const list = [];
  frames.forEach((f, i) => { const name = `f${String(i).padStart(5, '0')}.jpg`; fs.writeFileSync(path.join(TMP, name), Buffer.from(f.data, 'base64'));
    const next = frames[i + 1] ? frames[i + 1].t : f.t + 1.5; list.push(`file '${name}'`, `duration ${Math.max(0.001, next - f.t).toFixed(4)}`); });
  list.push(`file 'f${String(frames.length - 1).padStart(5, '0')}.jpg'`);
  fs.writeFileSync(path.join(TMP, 'list.txt'), list.join('\n'));
  execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', path.join(TMP, 'list.txt'),
    '-vf', 'fps=30,scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=0xF2EFE8',
    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '24', '-preset', 'medium', '-movflags', '+faststart', OUT]);
  fs.rmSync(TMP, { recursive: true, force: true });
  console.log(`video: ${OUT} (${frames.length} frames captured, ${(frames[frames.length - 1].t - frames[0].t).toFixed(1)}s)`);
  if (errs.length) { console.log('JS errors:', errs.join(' | ')); process.exit(1); }
});
