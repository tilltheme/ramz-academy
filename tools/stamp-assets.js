// أكاديمية رمـز — give every stylesheet and script a version in the pages that load them: assets/site.js?v=<hash of the file>.
// The server sends no Cache-Control for them, so a phone may keep an old copy for hours after a publish (the owner's phone
// showed the old footer on 16 Dec). A new hash is a new address, so a page that is new always gets its own new files.
// Usage: npm run stamp          — update the pages (run it before committing a change to anything in site/assets/)
//        npm run stamp -- --check — only report stale versions (check-site runs this)
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const SITE = path.resolve(__dirname, '..', 'site'), check = process.argv.includes('--check');
const pages = [];
(function walk(d) { for (const e of fs.readdirSync(d, { withFileTypes: true })) { const f = path.join(d, e.name); if (e.isDirectory()) walk(f); else if (e.name.endsWith('.html')) pages.push(f); } })(SITE);
const hashes = {};
const hashOf = (file) => hashes[file] || (hashes[file] = crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex').slice(0, 10));
let stale = 0, changed = 0;
for (const page of pages) {
  const src = fs.readFileSync(page, 'utf8');
  const out = src.replace(/((?:src|href)=")((?:\.\.\/)*|\/)(assets\/[^"?#]+\.(?:css|js))(?:\?v=[0-9a-f]*)?"/g, (m, attr, up, rel) => {
    const file = up === '/' ? path.join(SITE, rel) : path.resolve(path.dirname(page), up + rel);
    if (!fs.existsSync(file)) { console.log(`missing: ${rel} in ${path.relative(SITE, page)}`); stale++; return m; }
    return `${attr}${up}${rel}?v=${hashOf(file)}"`;
  });
  if (out !== src) { stale++; if (!check) { fs.writeFileSync(page, out); changed++; } console.log(`${check ? 'stale' : 'stamped'}: ${path.relative(SITE, page)}`); }
}
if (check) { console.log(stale ? `${stale} page(s) load old versions — run: npm run stamp` : 'every page loads the current versions'); process.exit(stale ? 1 : 0); }
console.log(changed ? `${changed} page(s) updated` : 'every page already loads the current versions');
