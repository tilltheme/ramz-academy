// أكاديمية رمـز — the practice (a morning summary in the Shortcuts app) as a vertical video, 1080×1920, 30 fps.
// Usage: npm run practice-video [out.mp4]          (default tools/out/practice-video.mp4)
//        node tools/practice-video.js --stills 3,9,20   (a few frames as PNG in tools/out/practice-stills/, to check the look)
// The scenes are drawn by tools/practice-video.html (window.render(t)); this captures every frame and encodes with ffmpeg.
const path = require('path'), fs = require('fs'), { spawn } = require('child_process');
const { chromium } = require('playwright');
const FPS = 30, W = 1080, H = 1920, SRC = 'file://' + path.join(__dirname, 'practice-video.html');
const args = process.argv.slice(2), si = args.indexOf('--stills');
const STILLS = si >= 0 ? args[si + 1].split(',').map(Number) : null;
const OUT = path.resolve(args.find((a, i) => !a.startsWith('--') && i !== si + 1) || path.join(__dirname, 'out', 'practice-video.mp4'));

(async () => {
  const b = await chromium.launch(), p = await b.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: 1 });
  const errs = []; p.on('pageerror', (e) => errs.push(e.message)); p.on('requestfailed', (r) => errs.push('missing ' + r.url()));
  await p.goto(SRC); await p.waitForFunction(() => window.READY === true, null, { timeout: 30000 });
  const total = await p.evaluate(() => window.TOTAL);
  if (STILLS) {
    const dir = path.join(__dirname, 'out', 'practice-stills'); fs.mkdirSync(dir, { recursive: true });
    for (const t of STILLS) { await p.evaluate((t) => window.render(t), t); await p.screenshot({ path: path.join(dir, `t${String(t).padStart(5, '0')}.png`) }); }
    console.log(`stills in ${dir} (video is ${total.toFixed(1)}s)`);
  } else {
    fs.mkdirSync(path.dirname(OUT), { recursive: true });
    const n = Math.round(total * FPS);
    const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(FPS), '-c:v', 'mjpeg', '-i', '-',
      '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '20', '-preset', 'medium', '-movflags', '+faststart', OUT], { stdio: ['pipe', 'inherit', 'inherit'] });
    for (let i = 0; i < n; i++) {
      await p.evaluate((t) => window.render(t), i / FPS);
      const buf = await p.screenshot({ type: 'jpeg', quality: 92 });
      if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once('drain', r));
      if (i % 300 === 0) console.log(`${Math.round(i / n * 100)}%`);
    }
    ff.stdin.end(); await new Promise((res, rej) => ff.on('close', (c) => c ? rej(new Error('ffmpeg exited ' + c)) : res()));
    console.log(`video: ${OUT} (${total.toFixed(1)}s, ${n} frames)`);
  }
  await b.close();
  if (errs.length) { console.log('PROBLEMS:', errs.join(' | ')); process.exit(1); }
})();
