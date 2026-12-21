const { chromium } = require('playwright');
(async () => {
  const dir = process.argv[2] || __dirname;
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 794, height: 1123 } });
  await page.goto('file://' + dir + '/part2.html', { waitUntil: 'networkidle' });
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(400);
  // overflow check: any element inside .body extending below its .body
  const issues = await page.evaluate(() => {
    const out = [];
    document.querySelectorAll('.page').forEach((pg, i) => {
      const body = pg.querySelector('.body');
      const pr = pg.getBoundingClientRect();
      const limit = body ? body.getBoundingClientRect().bottom : pr.bottom - 34;
      let maxB = 0;
      (body || pg).querySelectorAll('*').forEach(el => { const r = el.getBoundingClientRect(); if (r.height && r.bottom > maxB) maxB = r.bottom; });
      if (maxB > limit + 1) out.push(`page ${i+1}: content bottom ${Math.round(maxB - pr.top)} > limit ${Math.round(limit - pr.top)}`);
    });
    return out;
  });
  console.log(issues.join('\n') || 'no overflow');
  await page.pdf({ path: dir + '/part2.pdf', format: 'A4', printBackground: true, preferCSSPageSize: true });
  await browser.close();
})();
