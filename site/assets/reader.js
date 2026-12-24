// أكاديمية رمـز — what every reading page shares (part 2 on; part 1 still has its own copy inline):
// icons, the dark shape around the paper pocket, dominoes, the parts list, the topics with their «علّم الموضوع كمنتهٍ»
// buttons and letters, the practice lock (five topics or the word from the PDF), progress, «كمّل من حيث وقفت» and highlights.
// The page gives its part and its own pieces; storage names come from catalog.js (part.store), so «تقدّمي» reads the same.
// Reader.start({ part: 2, here: 'memos/…/part-2/index.html', chapter: 'ch2', chapterLabel: 'بداية الفصل الثاني', places: { story: '…' } })
window.Reader = (function () {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const NS = 'http://www.w3.org/2000/svg';
  const pad = (n) => String(n).padStart(2, '0');
  const store = { get(k, d) { try { const v = localStorage.getItem('ramz-academy:' + k); return v === null ? d : JSON.parse(v); } catch (_) { return d; } },
                  set(k, v) { try { localStorage.setItem('ramz-academy:' + k, JSON.stringify(v)); } catch (_) {} } };

  // ---------- icons (simple strokes, coloured by the parent) ----------
  const P = {
    book: '<path d="M12 6.5C10.5 5 8.2 4.5 4 4.6v13.6c4.2-.1 6.5.4 8 1.9 1.5-1.5 3.8-2 8-1.9V4.6c-4.2-.1-6.5.4-8 1.9zM12 6.5v13.6"/>',
    arrow: '<path d="M20 12H5M11 6l-6 6 6 6"/>',
    search: '<circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l5 5"/>',
    nodes: '<circle cx="12" cy="5.5" r="2.5"/><circle cx="5.5" cy="18" r="2.5"/><circle cx="18.5" cy="18" r="2.5"/><path d="M12 8v4M12 12l-5 4.2M12 12l5 4.2"/>',
    play: '<circle cx="12" cy="12" r="9"/><path d="M10 8.5v7l6-3.5z" fill="currentColor" stroke="none"/>',
    alert: '<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.4v.1"/>',
    bulb: '<path d="M9 17.5h6M10 21h4M12 3a6 6 0 0 0-3.6 10.8c.6.5 1 1.2 1 2v.2h5.2v-.2c0-.8.4-1.5 1-2A6 6 0 0 0 12 3z"/>',
    life: '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c.8-3.8 3.6-6 7-6s6.2 2.2 7 6"/>',
    code: '<path d="M9 7l-5 5 5 5M15 7l5 5-5 5M13.5 5l-3 14"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    repeat: '<path d="M4 11V9a3 3 0 0 1 3-3h12M16 3l3 3-3 3M20 13v2a3 3 0 0 1-3 3H5M8 21l-3-3 3-3"/>',
    db: '<ellipse cx="12" cy="5.5" rx="7" ry="2.5"/><path d="M5 5.5v13c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5v-13M5 12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5"/>',
    chart: '<path d="M4 20h16M7 16v-3M11 16V9M15 16v-5M19 16V5"/>',
    cursor: '<path d="M5 4l6.5 16 2.2-6.8L20.5 11z"/><path d="M14 14l5 5"/>',
    layers: '<path d="M12 3l9 5-9 5-9-5zM3 13l9 5 9-5"/>',
    list: '<rect x="4" y="3" width="16" height="18" rx="3"/><path d="M8 8h8M8 12h8M8 16h5"/>',
    target: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.5"/><circle cx="12" cy="12" r="1" fill="currentColor"/>',
    copy: '<rect x="8" y="8" width="12" height="12" rx="3"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
    down: '<path d="M12 3v12M7 10l5 5 5-5M4 20h16"/>',
    pen: '<path d="M4 20l1-4.5L15.5 5a2.1 2.1 0 0 1 3 3L8 18.5zM13.5 7l3 3"/>',
    chev: '<path d="M6 9l6 6 6-6"/>',
    lock: '<rect x="5" y="10.5" width="14" height="10" rx="3"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/>',
    unlock: '<rect x="5" y="10.5" width="14" height="10" rx="3"/><path d="M8 10.5V8a4 4 0 0 1 7.7-1.6"/>',
    users: '<circle cx="9" cy="8" r="3.2"/><path d="M3.5 19c.7-3.2 2.9-5 5.5-5s4.8 1.8 5.5 5"/><circle cx="17" cy="9" r="2.6"/><path d="M16 14.2c2.3.2 4 1.8 4.5 4.8"/>',
    shield: '<path d="M12 3l7 3v5c0 4.5-3 8-7 10-4-2-7-5.5-7-10V6z"/><path d="M9 12l2 2 4-4"/>',
    scissors: '<circle cx="6" cy="6.5" r="2.8"/><circle cx="6" cy="17.5" r="2.8"/><path d="M8.3 8.2L20 18M8.3 15.8L20 6"/>',
    minimize: '<path d="M4 9h5V4M20 9h-5V4M4 15h5v5M20 15h-5v5"/>',
    equal: '<path d="M5 9h14M5 15h14"/>',
    zap: '<path d="M13 3L5 13.5h6L10 21l8-10.5h-6z"/>',
    msg: '<path d="M4 5h16v11H9l-5 4z"/>',
    doc: '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5M10 13h6M10 17h4"/>',
    help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.6 2.6 0 0 1 5 .9c0 1.7-2.5 2.2-2.5 3.8M12 17.3v.1"/>',
    image: '<rect x="3.5" y="5" width="17" height="14" rx="3"/><circle cx="9" cy="10" r="1.6"/><path d="M20.5 16l-5-5-8 8"/>'
  };
  const icon = (n, s = 22) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[n] || ''}</svg>`;
  const paintIcons = (root = document) => $$('i[data-ic]', root).forEach((i) => { const big = i.closest('.ic'); i.outerHTML = icon(i.dataset.ic, big ? 24 : i.closest('.ok,.bx') ? 18 : 20); });

  // ---------- the dark shape: one soft path around the paper pocket ----------
  let uid = 0;
  const paint = (host) => {
    const W = host.clientWidth, H = host.clientHeight; if (!W || !H) return;
    let svg = host.querySelector(':scope > svg.shape-bg');
    if (!svg) { svg = document.createElementNS(NS, 'svg'); svg.setAttribute('class', 'shape-bg'); host.prepend(svg); svg.dataset.id = 'r' + (++uid); }
    svg.setAttribute('width', W); svg.setAttribute('height', H);
    const id = svg.dataset.id, hr = host.getBoundingClientRect(), mode = host.dataset.pocket;
    const O = Math.max(46, Math.min(150, W * 0.11)), I = O * 0.72;
    let pts;
    const pk = host.querySelector('.pocket');
    if (mode === 'none' || !pk) pts = [[0, 0, O], [W, 0, O], [W, H, O], [0, H, O]];
    else {
      const r = pk.getBoundingClientRect(), ph = r.bottom - hr.top;
      const x = mode === 'tr' ? r.left - hr.left : r.right - hr.left;
      const full = mode === 'tr' ? x < W * 0.22 : x > W * 0.78;
      if (full) pts = [[0, ph, O], [W, ph, O], [W, H, O], [0, H, O]];
      else if (mode === 'tr') pts = [[0, 0, O], [x, 0, O * .8], [x, ph, I], [W, ph, O * .8], [W, H, O], [0, H, O * 1.15]];
      else pts = [[x, 0, O * .8], [W, 0, O], [W, H, O * 1.15], [0, H, O], [0, ph, O * .8], [x, ph, I]];
    }
    const d = window.RamzOrganic.smoothPoly(pts, 0.4);
    svg.innerHTML = `<defs><linearGradient id="sg${id}" x1="0" y1="0" x2="0.35" y2="1"><stop offset="0" stop-color="#262624"/><stop offset="1" stop-color="#141413"/></linearGradient>
      <clipPath id="cp${id}"><path d="${d}"/></clipPath>
      <filter id="gr${id}" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency=".85" numOctaves="2" stitchTiles="stitch"/><feColorMatrix type="saturate" values="0"/></filter></defs>
      <path d="${d}" fill="url(#sg${id})"/>
      <rect width="${W}" height="${H}" filter="url(#gr${id})" opacity=".09" clip-path="url(#cp${id})" style="mix-blend-mode:overlay"/>`;
  };

  // ---------- dominoes: soft dark tiles in a row; the last «lit» pieces (right) are orange, the first one tipping ----------
  const domino = (svg, k) => {
    const [, , VW, VH] = svg.getAttribute('viewBox').split(' ').map(Number), lit = +svg.dataset.dom, n = 8;
    const rr = (x, y, w, h, r) => window.RamzOrganic.smoothPoly([[x, y, r], [x + w, y, r], [x + w, y + h, r], [x, y + h, r]], 0.42);
    let g = `<defs><linearGradient id="dg${k}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3A3A37"/><stop offset="1" stop-color="#242422"/></linearGradient>
      <linearGradient id="og${k}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FF7A45"/><stop offset="1" stop-color="#FF5A1F"/></linearGradient>
      <filter id="glow${k}" x="-20%" y="-200%" width="140%" height="500%"><feGaussianBlur stdDeviation="6"/></filter></defs>`;
    const base = VH - 18, x0 = 20, x1 = VW - 60;
    const line = `M${x0},${base - VH * 0.32} C${VW * 0.35},${base - VH * 0.2} ${VW * 0.6},${base - 6} ${x1 + 40},${base}`;
    g += `<path d="${line}" fill="none" stroke="#FF5A1F" stroke-width="8" opacity=".45" filter="url(#glow${k})"/><path d="${line}" fill="none" stroke="#FF5A1F" stroke-width="2.4" stroke-linecap="round" opacity=".9"/>`;
    for (let i = 0; i < n; i++) {
      const t = i / (n - 1), s = 0.62 + 0.38 * t;
      const h = VH * 0.62 * s, w = h * 0.52, cx = x0 + 30 + (x1 - x0 - 60) * Math.pow(t, 1.08);
      const by = base - VH * 0.32 * (1 - t) - 4 * t;
      const isLit = i >= n - lit, tip = i === n - 1 ? -17 : 0;
      const x = cx - w / 2, y = by - h, r = w * 0.26, side = w * 0.16;
      g += `<g transform="rotate(${tip} ${cx - w / 2} ${by})">
        <path d="${rr(x - side, y + side * .5, w, h, r)}" fill="${isLit ? '#B8401A' : '#1B1B1A'}"/>
        <path d="${rr(x, y, w, h, r)}" fill="url(#${isLit ? 'og' : 'dg'}${k})"/>
        <path d="${rr(x + w * .14, y + h * .08, w * .72, h * .07, h * .035)}" fill="#fff" opacity="${isLit ? .22 : .06}"/></g>`;
    }
    svg.innerHTML = g;
  };

  const start = (cfg) => {
    const MEMO = (window.CATALOG.memos || []).find((m) => m.slug === (cfg.memo || 'automation-from-zero'));
    const PART = MEMO.parts.find((p) => p.n === cfg.part), ROOT = document.body.dataset.root || '../../../';
    const TOP = PART.topics.map((t, i) => ['t' + (i + 1), t]), KEYS = PART.keys, N = TOP.length;

    // the part's estimated time, and the memo's parts
    if (PART.minutes && $('.hero-pocket .hero-meta')) $('.hero-pocket .hero-meta').insertAdjacentHTML('beforeend', `<span>${Site.minsWord(PART.minutes)} قراءة + ${Site.minsWord(PART.practiceMinutes)} تطبيق</span>`);
    if ($('#chapters')) $('#chapters').innerHTML = MEMO.parts.map((p) => {
      const st = p === PART ? 'في هذا الجزء' : Site.live(p) ? '' : 'قريبًا', name = `${p.name}${p.chapters ? ': ' + p.chapters.join(' · ') : ''}`;
      const inner = `<span class="num">${pad(p.n)}</span><span class="n">${name}</span><span class="st">${st}</span>`;
      return p !== PART && Site.live(p) ? `<li class="ch"><a href="${ROOT + p.read}">${inner}</a></li>` : `<li class="ch${p === PART ? ' open' : ''}">${inner}</li>`;
    }).join('');
    $$('.ch.open').forEach((c) => c.addEventListener('click', () => { location.hash = '#' + cfg.chapter; }));

    // chapter topics, progress
    if ($('#opList')) $('#opList').innerHTML = TOP.map(([, t], i) => `<li><span class="num">${pad(i + 1)}</span>${t}</li>`).join('');
    $('#toc').innerHTML = TOP.map(([id, t]) => `<li data-id="${id}"><a href="#${id}"><span class="bx"><i data-ic="check"></i></span>${t}</a></li>`).join('') +
      '<li class="gate" id="tocGate"><a href="#practice"><span class="bx"></span>التطبيق العملي</a></li>';
    // phones: the topics are hidden in the sticky bar; «المواضيع» opens them
    const aside = $('.aside'), tg = document.createElement('button');
    tg.type = 'button'; tg.className = 'toc-toggle'; tg.setAttribute('aria-controls', 'toc'); tg.setAttribute('aria-expanded', 'false');
    tg.innerHTML = 'المواضيع' + icon('chev', 16); $('.aside .pt').appendChild(tg);
    const tocOpen = (on) => { aside.classList.toggle('toc-open', on); tg.setAttribute('aria-expanded', on ? 'true' : 'false'); };
    tg.addEventListener('click', () => tocOpen(!aside.classList.contains('toc-open')));
    $('#toc').addEventListener('click', (e) => { if (e.target.closest('a')) tocOpen(false); });
    document.addEventListener('click', (e) => { if (!e.target.closest('.aside')) tocOpen(false); });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') tocOpen(false); });

    let done = store.get(PART.store.done, {}) || {};
    let practiceOpen = !!store.get(PART.store.open, false);
    TOP.forEach(([id], i) => {
      const k = document.createElement('div'); k.className = 'tkey'; k.dataset.id = id;
      k.innerHTML = `<span class="kc"></span><div><b>مفتاح الموضوع ${pad(i + 1)}</b><span class="ks"></span></div>`;
      $('#' + id).appendChild(k);
      const b = document.createElement('button'); b.className = 'done-btn'; b.dataset.id = id;
      b.innerHTML = '<span class="bx"><i data-ic="check"></i></span><span>أنهيت هذا الموضوع</span>';
      b.addEventListener('click', () => { const was = practiceOpen; done[id] = !done[id]; store.set(PART.store.done, done); progress(); if (practiceOpen && !was) gateToast(); });
      $('#' + id).appendChild(b);
    });
    const gate = (n) => {
      if (n === N && !practiceOpen) { practiceOpen = true; store.set(PART.store.open, true); }
      $('#practice').classList.toggle('locked', !practiceOpen);
      $('#gateNote').classList.toggle('open', practiceOpen);
      $('#gateNote .gi').innerHTML = icon(practiceOpen ? 'unlock' : 'lock', 24);
      $('#tocGate').classList.toggle('open', practiceOpen); $('#tocGate .bx').innerHTML = icon(practiceOpen ? 'unlock' : 'lock', 15);
      $('#gateLeft').innerHTML = TOP.map(([id, t], i) => `<li class="${done[id] ? 'done' : ''}"><a href="#${id}"><span class="bx">${done[id] ? KEYS[i] : ''}</span>${t}</a></li>`).join('');
      TOP.forEach(([id], i) => { const k = $(`.tkey[data-id="${id}"]`); k.classList.toggle('on', !!done[id]);
        k.querySelector('.kc').innerHTML = done[id] ? KEYS[i] : icon('lock', 18);
        k.querySelector('.ks').textContent = done[id] ? `حرف هذا الموضوع. اجمع الحروف ${N === 5 ? 'الخمسة' : ''} بالترتيب.`.replace('  ', ' ') : 'علّم الموضوع كمنتهٍ ويطلع لك حرفه'; });
    };
    const gateToast = () => {
      const t = document.createElement('div'); t.className = 'gate-toast'; t.setAttribute('role', 'status');
      t.innerHTML = `<span class="gi">${icon('unlock', 22)}</span><span>انفتح التطبيق العملي!</span><a href="#practice">افتحه</a>`;
      document.body.appendChild(t); requestAnimationFrame(() => t.classList.add('on'));
      setTimeout(() => { t.classList.remove('on'); setTimeout(() => t.remove(), 400); }, 5000);
    };
    // read from the PDF: the letters open it too (the word is the letters in order)
    const norm = (w) => w.replace(/[\u064B-\u065F\u0670\u0640]/g, '').replace(/[أإآٱ]/g, 'ا').replace(/[یى]/g, 'ي').replace(/[^\u0621-\u064A]/g, '');
    $('#gateCode').addEventListener('submit', (e) => {
      e.preventDefault();
      if (norm($('#gateWord').value) === KEYS.join('')) { practiceOpen = true; store.set(PART.store.open, true); progress(); gateToast(); }
      else $('#gateMsg').textContent = `الكلمة مو صحيحة. الحروف في أسفل آخر صفحة من كل موضوع، بالترتيب من 01 إلى ${pad(N)}.`;
    });
    const progress = () => {
      const n = TOP.filter(([id]) => done[id]).length;
      gate(n);
      $$('.p-count').forEach((e) => { e.textContent = n + ' من ' + N; });
      $('#pbar').style.width = (n / N * 100) + '%';
      $$('.ring-fill').forEach((c) => c.setAttribute('stroke-dasharray', `${(n / N) * 53.4} 60`));
      TOP.forEach(([id]) => { $(`#toc li[data-id="${id}"]`).classList.toggle('done', !!done[id]); const b = $(`.done-btn[data-id="${id}"]`); b.classList.toggle('on', !!done[id]); b.lastChild.textContent = done[id] ? 'أنهيت هذا الموضوع' : 'علّم الموضوع كمنتهٍ'; });
    };
    // highlight the topic being read
    const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) $$('#toc a').forEach((a) => a.classList.toggle('cur', a.getAttribute('href') === '#' + e.target.id)); }), { rootMargin: '-40% 0px -55% 0px' });
    TOP.forEach(([id]) => io.observe($('#' + id)));

    // empty links stay hidden until the team gives them
    $$('a[data-link]').forEach((a) => { const u = ((window.CATALOG || {}).links || {})[a.dataset.link]; if (u) { a.href = u; a.target = '_blank'; } else a.remove(); });

    paintIcons();
    progress();
    $$('svg[data-dom]').forEach((s, i) => domino(s, i));
    $$('svg[data-flow]').forEach((s) => { const [, , w, h] = s.getAttribute('viewBox').split(' ').map(Number); s.innerHTML = window.RamzOrganic.flowArt(w, h); });

    // «كمّل من حيث وقفت»
    const HERE = cfg.here, AT = HERE.includes('?') ? '&at=' : '?at=', PLACES = { [cfg.chapter]: cfg.chapterLabel, ...(cfg.places || {}) };
    TOP.forEach(([id, t]) => { PLACES[id] = t; });
    const stateAt = (id) => ({ memo: MEMO.slug, memoTitle: `${MEMO.title} ${MEMO.titleHl}`, part: PART.n, partName: PART.name, mode: 'read', label: PLACES[id], href: `${HERE}${AT}${id}` });
    let here = cfg.chapter;
    const goTo = (id) => { const el = $('#' + id); if (!el) return; document.documentElement.style.scrollBehavior = 'auto'; scrollTo(0, el.getBoundingClientRect().top + scrollY - 20); document.documentElement.style.scrollBehavior = ''; };
    const keep = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { here = e.target.id; if (window.Resume) Resume.set(stateAt(here)); } }), { rootMargin: '-35% 0px -60% 0px' });
    Object.keys(PLACES).forEach((id) => $('#' + id) && keep.observe($('#' + id)));
    const startResume = () => {
      if (!window.Resume) return;
      const at = new URLSearchParams(location.search).get('at'), saved = Resume.get();
      if (at && PLACES[at]) goTo(at);
      else if (location.hash.length > 1 && $(location.hash.replace(/[^#\w-]/g, ''))) goTo(location.hash.slice(1).replace(/[^\w-]/g, ''));   // e.g. #practice, printed in the PDF
      else if (saved && saved.href && saved.href.startsWith(HERE + AT)) {
        const id = saved.href.split(AT)[1];
        if (PLACES[id] && id !== cfg.chapter) Resume.toast(`وقفت آخر مرة عند <b>«${PLACES[id]}»</b>`, 'كمّل', () => goTo(id));
      }
      const saver = Resume.mount({ root: ROOT, state: () => stateAt(here), showAfter: $('#' + cfg.chapter) });
      if (window.Highlights) Highlights.init({ key: `${MEMO.slug}:${PART.n}`, fab: true, share: () => saver.open(),
        scopes: () => [$('.article')], selScope: (el) => (el.closest('.article') ? $('.article') : null) });
    };
    const shapes = () => $$('.shape').forEach(paint);
    document.fonts.ready.then(() => { shapes(); if (cfg.onLayout) cfg.onLayout(); new ResizeObserver(() => { shapes(); if (cfg.onLayout) cfg.onLayout(); }).observe(document.body); startResume(); document.body.dataset.ready = '1'; });
  };

  return { start, icon, paintIcons, pad };
})();
