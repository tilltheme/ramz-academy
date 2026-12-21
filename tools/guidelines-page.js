// أكاديمية رمـز — builds the readable page of the writing guidelines from their data.
// One source: studio/guidelines/guidelines.json (the platform reads the same file). This page is only its view.
// Usage: node tools/guidelines-page.js  ->  studio/guidelines/guidelines.html
const fs = require('fs'), path = require('path');
const ROOT = path.resolve(__dirname, '..'), DIR = path.join(ROOT, 'studio', 'guidelines');
const g = JSON.parse(fs.readFileSync(path.join(DIR, 'guidelines.json'), 'utf8'));
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
// Latin runs (terms, colours, links) are isolated so they read left to right inside the Arabic text
const ltr = (s) => String(s ?? '').split(/([A-Za-z#][A-Za-z0-9#\-\/.:_ ]*[A-Za-z0-9])/).map((p, i) => i % 2 ? `<bdi>${esc(p)}</bdi>` : esc(p)).join('');
const SEV = g.severity, CHK = { script: 'سكربت', ai: 'ذكاء اصطناعي', both: 'سكربت + ذكاء اصطناعي' };
const all = g.categories.flatMap((c) => c.rules);
const count = (k) => all.filter((r) => r.severity === k).length;
const memo = g.memos[0];

const rule = (r) => `
  <article class="rule" id="${r.id}">
    <header><span class="rid">${r.id}</span><h4>${esc(r.title)}</h4></header>
    <div class="tags"><span class="sev ${r.severity}">${esc(SEV[r.severity].name)}</span><span class="chk">${CHK[r.check]}</span>${r.ruleStatus ? `<span class="pend">${esc(r.ruleStatus)}</span>` : ''}</div>
    <p class="r">${ltr(r.rule)}</p>
    <p class="why"><b>ليش؟</b> ${ltr(r.why)}</p>
    ${(r.examples || []).map((e) => `<div class="ex"><p class="bad"><span>خطأ</span>${ltr(e.bad)}</p><p class="good"><span>صواب</span>${ltr(e.good)}</p></div>`).join('')}
    ${r.palette ? `<div class="sw">${Object.values(r.palette).map((c) => `<span style="--c:${c}"><i></i><bdi>${c}</bdi></span>`).join('')}</div>` : ''}
    ${r.nouns ? `<div class="scroll"><table><thead><tr><th>المفرد</th><th>3 إلى 10</th><th>11 إلى 99</th></tr></thead><tbody>${r.nouns.map((n) => `<tr><td>${esc(n.singular)}</td><td>3 ${esc(n.plural)}</td><td>15 ${esc(n.accusative)}</td></tr>`).join('')}</tbody></table></div>` : ''}
    ${r.patterns && r.check !== 'ai' && !/[\[\\]/.test(r.patterns.join('')) ? `<p class="pat"><b>يلتقطها السكربت:</b> ${r.patterns.map((p) => `<code>${esc(p)}</code>`).join(' ')}</p>` : ''}
    <details><summary>كيف تفحصها المنصة</summary><p>${ltr(r.how)}</p></details>
  </article>`;

const html = `<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>دليل كتابة المذكرات</title>
<meta name="claude:search" content="دليل كتابة مذكرات أكاديمية رمـز: القواعد التي تفحص عليها منصة المحتوى كل مذكرة قبل اعتمادها. يشمل الهوية البصرية، وبنية الجزء، واللغة والوضوح، وعلامات الكتابة الآلية، والربط بين الأجزاء، والأمثلة، والاتساق، والتمارين، ومستوى كل مذكرة. صفحة عربية بألوان الورق والحبر والبرتقالي، فيها بطاقة لكل قاعدة مع درجتها وطريقة فحصها. يشبه دليل الأسلوب أو معايير التحرير.">
<meta name="claude:viewport-fit-sides" content="cover">
<style>
@font-face { font-family: "Alan Sans"; font-weight: 300 900; font-display: swap; src: url(fonts/alan-sans-arabic-wght-normal.woff2) format("woff2"); unicode-range: U+0600-06FF, U+0750-077F, U+08A0-08FF, U+FB50-FDFF, U+FE70-FEFF, U+200C-200F; }
@font-face { font-family: "Alan Sans"; font-weight: 300 900; font-display: swap; src: url(fonts/alan-sans-latin-wght-normal.woff2) format("woff2"); }
:root { color-scheme: light; --paper:#F2EFE8; --ink:#141413; --ink2:#232321; --sand:#E5DFD3; --muted:#66625A; --signal:#FF5A1F; --line:rgba(20,20,19,.12); --pm:rgba(242,239,232,.66); }
* { box-sizing: border-box; min-width: 0; }
html { scroll-padding-top: 76px; }
body { margin: 0; background: var(--paper); color: var(--ink); font: 450 17px/1.85 "Alan Sans", system-ui, sans-serif; overflow-x: clip; }
.band { padding-block: clamp(28px,5vw,72px); padding-left: max(5vw,16px,env(safe-area-inset-left,0px)); padding-right: max(5vw,16px,env(safe-area-inset-right,0px)); }
.in { max-width: 1240px; margin-inline: auto; }
bdi { unicode-bidi: isolate; direction: ltr; }
h1,h2,h3,h4 { margin: 0; font-weight: 800; line-height: 1.25; }
.hero { background: linear-gradient(170deg,#262624,#141413); color: var(--paper); margin-top: calc(-1*env(safe-area-inset-top,0px)); padding-top: calc(env(safe-area-inset-top,0px) + clamp(36px,6vw,88px)); border-radius: 0 0 clamp(46px,9vw,120px) 0; }
.hero .top { display: flex; align-items: center; gap: 12px; color: var(--signal); font-weight: 800; font-size: 16px; }
.hero .top i { width: 10px; height: 10px; border-radius: 50%; background: var(--signal); }
.hero h1 { font-size: clamp(34px,6vw,64px); margin-top: 18px; }
.hero h1 em { font-style: normal; color: var(--signal); }
.hero p { color: var(--pm); font-size: clamp(17px,2vw,21px); max-width: 62ch; margin: 18px 0 0; }
.meta { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 26px; }
.meta span { border: 1px solid rgba(242,239,232,.18); border-radius: 999px; padding: 7px 16px 9px; font-size: 15px; font-weight: 700; }
.meta b { color: var(--signal); font-weight: 900; }
.stats { display: grid; grid-template-columns: repeat(4,minmax(0,1fr)); gap: 12px; margin-top: 34px; }
.stats div { background: var(--ink2); border-radius: 24px; padding: 18px 20px; }
.stats b { display: block; font-size: clamp(30px,4vw,44px); font-weight: 900; color: var(--signal); line-height: 1.1; }
.stats span { color: var(--pm); font-size: 15px; font-weight: 600; }
nav.scroll { display: flex; gap: 8px; overflow-x: auto; position: sticky; top: env(safe-area-inset-top,0px); z-index: 5; background: var(--paper); padding-block: 12px; border-bottom: 1px solid var(--line); scrollbar-width: none; }
nav.scroll a { flex: none; color: var(--ink); text-decoration: none; font-weight: 800; font-size: 15px; border-radius: 999px; background: var(--sand); padding: 10px 16px 12px; min-height: 44px; display: inline-flex; align-items: center; }
nav.scroll a:focus-visible, summary:focus-visible { outline: 3px solid var(--signal); outline-offset: 2px; }
.kick { display: flex; align-items: center; gap: 10px; color: var(--signal); font-weight: 800; font-size: 16px; margin-bottom: 10px; }
.kick i { width: 10px; height: 10px; border-radius: 50%; background: var(--signal); }
h2 { font-size: clamp(28px,4vw,44px); }
.lead { color: var(--muted); font-size: 19px; max-width: 70ch; margin: 12px 0 0; }
.decide { background: var(--ink); color: var(--paper); border-radius: 34px; padding: clamp(22px,4vw,40px); }
.decide ol { margin: 18px 0 0; padding: 0; list-style: none; display: grid; gap: 12px; counter-reset: d; }
.decide li { background: var(--ink2); border-radius: 22px; padding: 16px 20px 18px; display: flex; gap: 14px; counter-increment: d; }
.decide li::before { content: counter(d); flex: none; width: 34px; height: 34px; border-radius: 50%; background: var(--signal); color: var(--ink); font-weight: 900; display: grid; place-items: center; }
.decide p { margin: 0; color: var(--pm); }
.grid2 { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap: 14px; margin-top: 22px; }
.card { background: var(--sand); border-radius: 28px; padding: 20px 22px; }
.card h3 { font-size: 21px; }
.card p { margin: 8px 0 0; color: #3B3A36; font-size: 16px; }
.card dl { margin: 12px 0 0; display: grid; grid-template-columns: auto 1fr; gap: 4px 12px; font-size: 15px; }
.card dt { color: var(--muted); font-weight: 700; } .card dd { margin: 0; font-weight: 800; }
.card.dk { background: var(--ink); color: var(--paper); } .card.dk p { color: var(--pm); } .card.dk dt { color: var(--pm); }
.parts { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap: 14px; margin-top: 22px; }
.part { border: 2px solid var(--line); border-radius: 28px; padding: 20px 22px; }
.part.on { border-color: var(--signal); }
.part .n { font-size: 40px; font-weight: 900; color: var(--signal); line-height: 1; }
.part h3 { font-size: 24px; margin-top: 6px; }
.part .st { font-size: 14px; font-weight: 800; color: var(--muted); }
.part .key { margin-top: 10px; font-size: 15px; } .part .key b { color: var(--signal); font-size: 20px; letter-spacing: .1em; }
.part ul { margin: 10px 0 0; padding-inline-start: 18px; font-size: 15px; color: #3B3A36; }
.cat { border-top: 1px solid var(--line); }
.cat h3 { font-size: clamp(24px,3vw,34px); display: flex; gap: 12px; align-items: baseline; flex-wrap: wrap; }
.cat h3 small { font-size: 15px; color: var(--muted); font-weight: 700; }
.rules { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 14px; margin-top: 22px; }
.rule { background: #FBF9F4; border: 1px solid var(--line); border-radius: 26px; padding: 18px 20px 14px; }
.rule header { display: flex; gap: 10px; align-items: baseline; }
.rid { font-weight: 900; color: var(--signal); font-size: 15px; direction: ltr; flex: none; }
.rule h4 { font-size: 19px; }
.tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
.tags span { border-radius: 999px; padding: 3px 12px 5px; font-size: 13px; font-weight: 800; }
.sev.block { background: var(--ink); color: var(--paper); }
.sev.major { background: var(--sand); color: var(--ink); }
.sev.minor { border: 1px solid var(--line); color: var(--muted); }
.chk { border: 1px solid var(--line); color: var(--muted); }
.pend { background: var(--signal); color: var(--ink); }
.r { margin: 12px 0 0; }
.why { margin: 8px 0 0; color: var(--muted); font-size: 16px; } .why b { color: var(--ink); }
.ex { display: grid; gap: 6px; margin-top: 10px; }
.ex p { margin: 0; border-radius: 16px; padding: 8px 14px 10px; font-size: 16px; display: flex; gap: 10px; }
.ex span { flex: none; font-weight: 800; font-size: 13px; padding-top: 3px; }
.bad { background: var(--sand); } .bad span { color: var(--muted); text-decoration: line-through; }
.good { background: var(--ink); color: var(--paper); } .good span { color: var(--signal); }
.sw { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.sw span { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 700; }
.sw i { width: 22px; height: 22px; border-radius: 50%; background: var(--c); border: 1px solid var(--line); }
.pat { font-size: 14px; color: var(--muted); margin: 10px 0 0; line-height: 2.1; }
code { background: var(--sand); border-radius: 8px; padding: 1px 8px; font: inherit; font-weight: 700; color: var(--ink); overflow-wrap: anywhere; }
details { margin-top: 10px; border-top: 1px solid var(--line); }
summary { cursor: pointer; font-weight: 800; font-size: 15px; min-height: 44px; display: flex; align-items: center; color: var(--muted); }
details p { margin: 0 0 6px; font-size: 15px; color: #3B3A36; }
.scroll { overflow-x: auto; }
table { border-collapse: collapse; margin-top: 10px; font-size: 15px; width: 100%; }
th, td { text-align: start; padding: 6px 10px; border-bottom: 1px solid var(--line); }
th { color: var(--muted); font-weight: 800; }
.dev li { margin-top: 8px; }
.foot { background: var(--ink); color: var(--pm); font-size: 15px; }
.foot b { color: var(--paper); }
@media (max-width: 860px) { .rules, .grid2, .parts { grid-template-columns: minmax(0,1fr); } .stats { grid-template-columns: repeat(2,minmax(0,1fr)); } }
@media print { nav.scroll { display: none; } details { display: block; } }
</style>
</head>
<body>
<header class="band hero"><div class="in">
  <div class="top"><i></i>أكاديمية رمـز · منصة المحتوى</div>
  <h1>دليل كتابة <em>المذكرات</em></h1>
  <p>${esc(g.about)}</p>
  <div class="meta"><span>الإصدار <b><bdi>${esc(g.version)}</bdi></b></span><span><bdi>${esc(g.date)}</bdi></span><span>${esc(g.status)}</span></div>
  <div class="stats">
    <div><b>${all.length}</b><span>قاعدة في ${g.categories.length} أقسام</span></div>
    <div><b>${count('block')}</b><span>«مانع»: لا اعتماد بدونها</span></div>
    <div><b>${count('major')}</b><span>«مهم»: تُصلح قبل النشر</span></div>
    <div><b>${all.filter((r) => r.check !== 'ai').length}</b><span>يفحصها سكربت بنتيجة قاطعة</span></div>
  </div>
</div></header>

<nav class="scroll" aria-label="أقسام الدليل">
  <a href="#decide">القرارات</a><a href="#how">كيف يُحكم</a><a href="#levels">المستويات</a><a href="#memo">المذكرة</a>
  ${g.categories.map((c) => `<a href="#${c.id}">${esc(c.name)}</a>`).join('')}<a href="#dev">الجزء الأول</a>
</nav>

<main>
<section class="band" id="decide"><div class="in decide">
  <div class="kick"><i></i>قرارات المالك</div>
  <h2>${g.decisions.length} قرارات اعتمدها المالك</h2>
  <ol>${g.decisions.map((d) => `<li><p><b style="color:var(--paper)">${esc(d.q)}:</b> ${ltr(d.a)}</p></li>`).join('')}</ol>
</div></section>

<section class="band" id="how"><div class="in">
  <div class="kick"><i></i>الحكم</div>
  <h2>كيف تحكم المنصة على الملف</h2>
  <p class="lead">لمن تُكتب المذكرة: ${esc(g.audience)}</p>
  <div class="grid2">
    ${Object.entries(SEV).map(([k, s]) => `<div class="card${k === 'block' ? ' dk' : ''}"><h3>${esc(s.name)}</h3><p>${esc(s.meaning)}</p></div>`).join('')}
  </div>
  <div class="grid2">
    <div class="card dk"><h3>مطابق</h3><p>${esc(g.verdict.approved.replace(/^مطابق: /, ''))}</p></div>
    <div class="card"><h3>يحتاج تعديل</h3><p>${esc(g.verdict.needsWork.replace(/^يحتاج تعديل: /, ''))}</p></div>
    <div class="card"><h3>التقرير</h3><p>${esc(g.verdict.report)}</p></div>
  </div>
</div></section>

<section class="band" id="levels"><div class="in">
  <div class="kick"><i></i>التدرج</div>
  <h2>المذكرة ثلاثة أجزاء، والمستوى للمذكرة كاملة</h2>
  <p class="lead">${esc(g.structure.rule)}</p>
  <div class="parts">${g.structure.plan.map((m, i) => `<div class="part${i === 0 ? ' on' : ''}"><div class="st">${esc(m.level)}</div><h3>${esc(m.memo)}</h3><ul>${m.parts.map((p) => `<li><b>${esc(p.verb)}</b>${p.status ? ': ' + esc(p.status) : ''}</li>`).join('')}</ul></div>`).join('')}</div>
  <p class="lead" style="margin-top:22px">حدود كل مستوى (تنطبق على كل أجزاء المذكرة):</p>
  <div class="grid2">${g.levels.map((l) => `<div class="card${l.id === 1 ? ' dk' : ''}">
    <h3>${esc(l.name)}</h3>${l.nameStatus ? `<div class="tags"><span class="pend">${esc(l.nameStatus)}</span></div>` : ''}
    <p>${esc(l.for)} ${esc(l.allows)}</p>
    <dl><dt>مصطلحات جديدة في الصفحة</dt><dd>${l.maxNewTermsPerPage} (المقارنة ${l.maxNewTermsPerPageComparison})</dd>
    <dt>في الجزء كله</dt><dd>${l.maxNewTermsPerPart}</dd><dt>متوسط الجملة</dt><dd>${l.avgSentenceWords} كلمة</dd><dt>أطول جملة</dt><dd>${l.maxSentenceWords} كلمة</dd></dl>
  </div>`).join('')}</div>
</div></section>

<section class="band" id="memo"><div class="in">
  <div class="kick"><i></i>${esc(g.levels.find((l) => l.id === memo.level).name)}</div>
  <h2>${esc(memo.title)}</h2>
  <p class="lead">ما تعرفه المنصة عن المذكرة لتفحص الربط بين أجزائها: المواضيع، وكلمة المفاتيح، وأدوات كل جزء وصفحاتها.</p>
  <div class="parts">${memo.parts.map((p) => `<div class="part${p.n === 2 ? ' on' : ''}">
    <div class="n"><bdi>0${p.n}</bdi></div><h3>${esc(p.verb)}</h3><div class="st">${esc(p.status)}</div>
    ${p.chapter ? `<p style="margin:8px 0 0;font-size:15px">${esc(p.chapter)}</p>` : ''}
    ${p.keys ? `<div class="key">كلمة المفاتيح: <b>${esc(p.keys)}</b></div>` : ''}
    ${p.topics ? `<ul>${p.topics.map((t) => `<li>${esc(t)}</li>`).join('')}</ul>` : ''}
    ${p.tools ? `<p style="margin:10px 0 0;font-size:14px;color:var(--muted)">الأدوات: ${p.tools.map((t) => `${esc(t.name)} (ص ${t.page})`).join('، ')}</p>` : ''}
    ${p.glossary ? p.glossary.map((gl) => `<p style="margin:10px 0 0;font-size:14px"><b>${esc(gl.of)}:</b> ${gl.canonical.map((c) => `<code>${esc(c)}</code>`).join(' ')}</p>`).join('') : ''}
  </div>`).join('')}</div>
</div></section>

${g.categories.map((c) => `<section class="band cat" id="${c.id}"><div class="in">
  <div class="kick"><i></i>القسم <bdi>${c.id}</bdi></div>
  <h3>${esc(c.name)} <small>${c.rules.length} قواعد</small></h3>
  <p class="lead">${esc(c.intro)}</p>${c.ruleStatus ? `<div class="tags"><span class="pend">${esc(c.ruleStatus)}</span></div>` : ''}
  <div class="rules">${c.rules.map(rule).join('')}</div>
</div></section>`).join('')}

<section class="band cat" id="dev"><div class="in">
  <div class="kick"><i></i>للعلم</div>
  <h3>مواضع في الجزء الأول تخالف الدليل</h3>
  <p class="lead">${esc(g.knownDeviations.note)}</p>
  <ul class="dev">${g.knownDeviations.items.map((d) => `<li><a href="#${d.rule}"><bdi>${d.rule}</bdi></a>: ${esc(d.text)}</li>`).join('')}</ul>
</div></section>
</main>

<footer class="band foot"><div class="in">
  <b>أكاديمية رمـز</b> · مبادرة تعليمية من رمـز أتمتة الأعمال. هذه الصفحة تُبنى من ملف الدليل نفسه الذي تقرأه المنصة: <code>studio/guidelines/guidelines.json</code>
</div></footer>
</body>
</html>
`;
fs.writeFileSync(path.join(DIR, 'guidelines.html'), html);
console.log('wrote studio/guidelines/guidelines.html', all.length, 'rules');
