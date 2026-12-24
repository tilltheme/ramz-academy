// أكاديمية رمـز — shared page parts: header, footer, icons, the dark shape, memo/part cards, quotes.
// A page sets <body data-root="…"> (its path back to the site root) and calls what it needs, then Site.ready().
window.Site = (function () {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const NS = 'http://www.w3.org/2000/svg';
  const root = () => document.body.dataset.root || '';
  const mark = () => root() + '../assets/brand/ramz-mark-orange.png';
  const C = () => window.CATALOG || { memos: [] };
  const pad = (n) => String(n).padStart(2, '0');
  const lat = (t) => t.replace(/([A-Za-z][A-Za-z0-9 ]*[A-Za-z0-9])/g, '<span class="latin">$1</span>');

  // ---------- icons (strokes, coloured by the parent) ----------
  const P = {
    book: '<path d="M12 6.5C10.5 5 8.2 4.5 4 4.6v13.6c4.2-.1 6.5.4 8 1.9 1.5-1.5 3.8-2 8-1.9V4.6c-4.2-.1-6.5.4-8 1.9zM12 6.5v13.6"/>',
    arrow: '<path d="M20 12H5M11 6l-6 6 6 6"/>', alert: '<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.4v.1"/>',
    bulb: '<path d="M9 17.5h6M10 21h4M12 3a6 6 0 0 0-3.6 10.8c.6.5 1 1.2 1 2v.2h5.2v-.2c0-.8.4-1.5 1-2A6 6 0 0 0 12 3z"/>',
    life: '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c.8-3.8 3.6-6 7-6s6.2 2.2 7 6"/>', code: '<path d="M9 7l-5 5 5 5M15 7l5 5-5 5M13.5 5l-3 14"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>', pen: '<path d="M4 20l1-4.5L15.5 5a2.1 2.1 0 0 1 3 3L8 18.5zM13.5 7l3 3"/>',
    cpu: '<rect x="6" y="6" width="12" height="12" rx="3"/><path d="M10 2.5v3M14 2.5v3M10 18.5v3M14 18.5v3M2.5 10h3M2.5 14h3M18.5 10h3M18.5 14h3"/><circle cx="12" cy="12" r="2"/>',
    brief: '<rect x="3" y="7" width="18" height="13" rx="3"/><path d="M9 7V5.5A1.5 1.5 0 0 1 10.5 4h3A1.5 1.5 0 0 1 15 5.5V7M3 12.5h18"/>',
    spark: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M6 18l2.5-2.5M15.5 8.5L18 6"/>',
    down: '<path d="M12 3v12M7 10l5 5 5-5M4 20h16"/>', layers: '<path d="M12 3l9 5-9 5-9-5zM3 13l9 5 9-5"/>',
    copy: '<rect x="8" y="8" width="12" height="12" rx="3"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
    search: '<circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l5 5"/>', nodes: '<circle cx="12" cy="5.5" r="2.5"/><circle cx="5.5" cy="18" r="2.5"/><circle cx="18.5" cy="18" r="2.5"/><path d="M12 8v4M12 12l-5 4.2M12 12l5 4.2"/>',
    bookmark: '<path d="M6 3.5h12v17l-6-4.5-6 4.5z"/>',
    send: '<path d="M21 3L10 14M21 3l-7 18-4-7-7-4z"/>', chart: '<path d="M4 20h16M7 16v-3M11 16V9M15 16v-5M19 16V5"/>',
    check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    flow: '<circle cx="5" cy="6" r="2.5"/><circle cx="19" cy="6" r="2.5"/><circle cx="12" cy="18" r="2.5"/><path d="M7.5 6h9M6.4 8.3l4.2 7.4M17.6 8.3l-4.2 7.4"/>',
    ai: '<path d="M10 3.5c.6 4 2.6 6 6.5 6.5-3.9.6-5.9 2.6-6.5 6.5-.6-3.9-2.6-5.9-6.5-6.5 3.9-.5 5.9-2.5 6.5-6.5z"/><path d="M18 14.5c.3 1.9 1.2 2.8 3 3-1.8.3-2.7 1.2-3 3-.3-1.8-1.2-2.7-3-3 1.8-.2 2.7-1.1 3-3z"/>',
    pen: '<path d="M4 20l1.2-4.1L15.8 5.3a2.1 2.1 0 0 1 3 3L8.2 18.8 4 20z"/><path d="M13.8 7.3l3 3"/>',
    users: '<circle cx="9" cy="8" r="3.2"/><path d="M3.5 19c.6-3.2 2.9-5 5.5-5s4.9 1.8 5.5 5"/><circle cx="17" cy="9" r="2.6"/><path d="M16.2 14.2c2.2.3 3.8 1.9 4.3 4.8"/>',
    phone: '<rect x="7" y="2.5" width="10" height="19" rx="2.6"/><path d="M10.5 18.2h3"/>', lock: '<rect x="5" y="10.5" width="14" height="10.5" rx="2.6"/><path d="M8.5 10.5V7.8a3.5 3.5 0 0 1 7 0v2.7"/>',
    bell: '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15zM10 21h4"/>',
    shield: '<path d="M12 3l7 3v5c0 4.5-3 8-7 10-4-2-7-5.5-7-10V6z"/><path d="M9 12l2 2 4-4"/>',
    stop: '<circle cx="12" cy="12" r="9"/><path d="M8.5 8.5l7 7"/>',
    db: '<ellipse cx="12" cy="5.5" rx="7" ry="2.5"/><path d="M5 5.5v13c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5v-13M5 12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5"/>',
    play: '<circle cx="12" cy="12" r="9"/><path d="M10 8.5v7l6-3.5z" fill="currentColor" stroke="none"/>', list: '<rect x="4" y="3" width="16" height="18" rx="3"/><path d="M8 8h8M8 12h8M8 16h5"/>'
  };
  const icon = (n, s) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[n] || ''}</svg>`;
  const icons = (r = document) => $$('i[data-ic]', r).forEach((i) => { i.outerHTML = icon(i.dataset.ic, i.closest('.ic') ? 24 : i.closest('.byline') ? 16 : 20); });

  // ---------- header and footer ----------
  const live = (p) => !!(p.read && !p.soon);                   // published: it has a reading page and is not held back («soon»)
  const pub = (a) => a.parts.filter(live);
  const firstPart = () => { const a = C().memos[0]; const ps = a ? pub(a) : []; return ps[0]; };   // «ابدأ القراءة» starts at the first part
  const header = (el, active) => {
    const R = root(), l = firstPart(), back = !!(window.Resume && Resume.get()), items = [['home', 'الرئيسية', R + 'index.html'], ['about', 'عن الأكاديمية', R + 'index.html#about'], ['memos', 'المذكرات', R + 'memos/index.html'], ['courses', 'الدورات', R + 'courses/index.html'], ['team', 'من نحن', R + 'index.html#team']];
    el.className = 'top';
    el.innerHTML = `<a class="brand" href="${R}index.html" id="top"><span class="mark"><img src="${mark()}" alt="رمـز"></span><span class="ar">أكاديمية رمـز</span></a>
      <nav class="nav" aria-label="القائمة الرئيسية">${items.map(([k, t, h]) => `<a href="${h}"${k === active ? ' class="cur"' : ''}>${t}</a>`).join('')}
      ${back && active !== 'progress' ? `<a class="btn ink" href="${R}progress/index.html" style="font-size:15px;padding:11px 18px 12px">تقدّمي<i data-ic="chart"></i></a>`
        : l ? `<a class="btn ink" href="${R + l.read}" style="font-size:15px;padding:11px 18px 12px">ابدأ القراءة<i data-ic="arrow"></i></a>` : ''}</nav>`;
    // no «كمّل من حيث وقفت» box on top any more (owner, 24 Dec: the site opens on its own header, phone too): «تقدّمي» in the menu takes the reader back
  };
  // readers' login lives in the courses only (owner, 23 Dec): «تسجيل الدخول» in the header, or «دوراتي» once signed in
  const loginBtn = (el) => {
    const R = root(), hd = el || $('.top'); if (!hd || $('.hd-in', hd)) return;
    const a = document.createElement('a'); a.className = 'btn line hd-in'; a.hidden = true; $('.brand', hd).after(a);
    fetch('/api/auth/me', { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null)).then((m) => {
      if (!m || !m.ok) return;
      a.href = m.in ? R + 'courses/my/index.html' : R + 'login/index.html?next=' + encodeURIComponent('/courses/my/');
      a.textContent = m.in ? 'دوراتي' : 'تسجيل الدخول'; a.hidden = false;
    }).catch(() => {});
  };
  // ---------- courses: the public list (assets/courses.json); «?preview» shows example courses and a list not live yet ----------
  const courses = async () => {
    let d = {}; try { const r = await fetch(root() + 'assets/courses.json', { cache: 'no-cache' }); if (r.ok) d = await r.json(); } catch (_) {}
    const preview = /[?&]preview(=|&|$)/.test(location.search);
    return { cur: d.currency || 'ر.س', preview, list: (d.courses || []).filter((c) => c && c.slug && (preview || (d.live && !c.example))) };
  };
  // ---------- parts published from the admin platform: /api/pub/catalog → the catalog (parts made by hand keep their page) ----------
  let pubP = null;
  const pubMerge = () => pubP || (pubP = fetch('/api/pub/catalog', { cache: 'no-cache' }).then((r) => (r.ok ? r.json() : null)).catch(() => null).then((j) => {
    let changed = false;
    ((j && j.parts) || []).forEach((x) => {
      const m = (C().memos || []).find((a) => a.slug === x.memo), n = +x.part;
      if (!m || !n || typeof x.url !== 'string' || !/^\/memos\/read\//.test(x.url)) return;
      let p = m.parts.find((q) => q.n === n);
      if (p && p.read && !p.pub) return;
      if (!p) { p = { n }; m.parts.push(p); m.parts.sort((a, b) => a.n - b.n); }
      Object.assign(p, { pub: true, soon: false, read: x.url.slice(1), pdf: `api/pub/pdf?m=${encodeURIComponent(x.memo)}&p=${n}`,
        name: x.partName || p.name || '', pages: x.pages || p.pages, store: p.store || { done: `done:${x.memo}:${n}`, open: `open:${x.memo}:${n}` } });
      if (Array.isArray(x.topics) && x.topics.length) { p.topics = x.topics; if (Array.isArray(x.keys)) p.keys = x.keys; }
      delete p.book;
      changed = true;
    });
    return changed;
  }));
  const when = (s, o) => { const d = new Date(s); return isNaN(d) ? '' : d.toLocaleString('ar-SA-u-ca-gregory-nu-latn', Object.assign({ timeZone: 'Asia/Riyadh' }, o)); };
  const day = (s) => when(s, { weekday: 'long', day: 'numeric', month: 'long' }), hour = (s) => when(s, { hour: 'numeric', minute: '2-digit' });
  const footer = (el) => {
    const R = root();
    const L = C().links || {}, follow = [['social', 'منصات التواصل الاجتماعي'], ['community', 'مجتمعاتنا'], ['ramzNews', 'رمـز أتمتة الأعمال']].filter(([k]) => L[k]).map(([k, t]) => `<a href="${L[k]}" target="_blank" rel="noopener">${t}</a>`).join('');
    el.className = 'shape site-foot' + (follow ? '' : ' no-follow'); el.dataset.pocket = 'none';
    el.innerHTML = `<div class="fgrid on-dark">
        <div class="fcol fbrand"><a class="brand" href="${R}index.html"><span class="mark"><img src="${mark()}" alt="رمـز"></span><span class="ar">أكاديمية رمـز</span></a>
          <p>مبادرة تعليمية من رمـز أتمتة الأعمال، نتعلّم فيها الأتمتة من الصفر بأسلوب بسيط وعملي.</p></div>
        <div class="fcol"><h3>الأكاديمية</h3><a href="${R}index.html#about">عن الأكاديمية</a><a href="${R}index.html#method">طريقتنا</a><a href="${R}index.html#team">من نحن</a><a href="${R}index.html#faq">الأسئلة الشائعة</a><a href="${R}courses/index.html">الدورات التدريبية</a><a href="${R}subscribe/index.html">رسائل الأكاديمية</a><a href="${R}privacy/index.html">سياسة الخصوصية</a></div>
        <div class="fcol"><h3>المذكرات</h3><a href="${R}memos/index.html">كل المذكرات</a>${C().memos.map((a) => `<a href="${R}memos/${a.slug}/index.html">${a.title} ${a.titleHl}</a>`).join('')}<a href="${R}progress/index.html">تقدّمي</a></div>${follow ? `
        <div class="fcol"><h3>تابعنا</h3>${follow}</div>` : ''}
      </div>
      <div class="fbottom on-dark"><span>© أكاديمية رمـز</span><span>مبادرة تعليمية من رمـز أتمتة الأعمال</span></div>`;
  };

  // ---------- signup: name + phone for messages about memos, parts and courses (stored on our server, see deploy/subscribe) ----------
  const SU_INTERESTS = [['parts', 'أجزاء المذكرات القادمة'], ['memos', 'المذكرات الجديدة'], ['courses', 'الدورات التدريبية']];
  const SU_ERR = { name: 'اكتب اسمك (حرفين على الأقل).', phone: 'اكتب رقم جوال صحيح، مثل 0501234567 (أو رقم دولي يبدأ بـ +).',
    interests: 'اختر اهتمام واحد على الأقل.', consent: 'لازم توافق عشان نقدر نرسل لك.', too_many: 'محاولات كثيرة. جرّب بعد شوي.',
    other: 'ما قدرنا نسجلك الحين. جرّب بعد شوي.' };
  const suPhone = (raw) => { let s = String(raw || '').replace(/[٠-٩]/g, (d) => '٠١٢٣٤٥٦٧٨٩'.indexOf(d)).replace(/[۰-۹]/g, (d) => '۰۱۲۳۴۵۶۷۸۹'.indexOf(d)).replace(/[\s\-().]/g, '');
    if (s.startsWith('00')) s = '+' + s.slice(2);
    if (/^(\+?966|0)?5\d{8}$/.test(s)) return '+966' + s.slice(-9);
    return /^\+[1-9]\d{7,14}$/.test(s) && !s.startsWith('+966') ? s : null; };
  const signup = (el, opts = {}) => {
    // opts: h1 (the page's title), pre (interests ticked here, e.g. ['courses']), title [words, highlighted words], lead
    const R = root(), q = new URLSearchParams(location.search).getAll('i').filter((k) => SU_INTERESTS.some(([v]) => v === k)), pre = q.length ? q : (opts.pre || []);
    const [tt, th] = opts.title || ['يوصلك الجديد ', 'أول بأول'], H = opts.h1 ? 'h1' : 'h2';
    let seen = false; try { seen = !!localStorage.getItem('ramz-academy:signedUp'); } catch (_) {}
    el.innerHTML = `<div class="shape signup" data-pocket="tr">
      <div class="su-grid">
        <div class="pocket su-pocket">
          <span class="kicker"><i class="dot"></i>رسائل الأكاديمية</span>
          <${H} class="h2">${tt}<span class="hl">${th}</span></${H}>
          <p class="lead">${opts.lead || 'سجّل اسمك وجوالك، ونرسل لك لما ينزل جزء جديد من المذكرات، أو مذكرة جديدة، أو دورة تدريبية.'}</p>
          ${seen ? '<p class="su-seen"><i data-ic="check"></i>سجّلت معنا من قبل. تقدر تحدّث بياناتك واهتماماتك هنا.</p>' : ''}
        </div>
        <div class="su-side on-dark">
          <form class="su-form" novalidate>
            <div class="su-field"><label for="suName">الاسم</label>
              <input id="suName" name="name" autocomplete="name" maxlength="60" aria-describedby="suNameErr"><p class="su-err" id="suNameErr"></p></div>
            <div class="su-field"><label for="suPhone">رقم الجوال <small>سعودي، أو دولي يبدأ بـ +</small></label>
              <input id="suPhone" name="phone" type="tel" inputmode="tel" autocomplete="tel" placeholder="05XXXXXXXX" dir="ltr" maxlength="20" aria-describedby="suPhoneErr"><p class="su-err" id="suPhoneErr"></p></div>
            <fieldset class="su-ints" aria-describedby="suIntsErr"><legend>وش يهمك؟</legend>
              <div class="su-chips">${SU_INTERESTS.map(([v, t]) => `<label class="su-chip"><input type="checkbox" name="interests" value="${v}"${!pre.length || pre.includes(v) ? ' checked' : ''}><span><i data-ic="check"></i>${t}</span></label>`).join('')}</div>
              <p class="su-err" id="suIntsErr"></p></fieldset>
            <label class="su-consent"><input type="checkbox" name="consent" aria-describedby="suConsentErr"><span class="bx"><i data-ic="check"></i></span>
              <span>أوافق على استلام رسائل من أكاديمية رمـز على جوالي (واتساب أو رسالة نصية) بخصوص المذكرات والدورات التدريبية، وأقدر أوقفها متى ما أبي. <a href="${R}privacy/index.html">سياسة الخصوصية</a></span></label>
            <p class="su-err" id="suConsentErr"></p>
            <div class="su-hp" aria-hidden="true"><label>اترك هذي الخانة فاضية<input name="website" tabindex="-1" autocomplete="off"></label></div>
            <button class="btn signal su-btn" type="submit">سجّلني<i data-ic="arrow"></i></button>
            <p class="su-msg" role="status" aria-live="polite"></p>
          </form>
          <div class="su-done" hidden tabindex="-1"><span class="gi"><i data-ic="check"></i></span><b></b><p></p>
            <button class="btn line-d" type="button">تعديل البيانات</button></div>
        </div>
      </div>
      <div class="su-trust on-dark"><span><i data-ic="shield"></i>ما نشارك رقمك مع أي جهة</span><span><i data-ic="bell"></i>رسائل قليلة، بس لما يكون فيه جديد</span><span><i data-ic="stop"></i>توقفها متى ما تبي</span></div>
    </div>`;
    icons(el);
    const f = el.querySelector('.su-form'), inName = el.querySelector('#suName'), inPhone = el.querySelector('#suPhone'), inConsent = f.querySelector('input[name=consent]'), inHp = f.querySelector('input[name=website]'), done = el.querySelector('.su-done'), msg = f.querySelector('.su-msg'), btn = f.querySelector('.su-btn'), t0 = performance.now();
    const err = (id, text) => { const p = el.querySelector('#' + id); p.textContent = text || ''; const inp = el.querySelector(`[aria-describedby~="${id}"]`); if (inp) inp.setAttribute('aria-invalid', text ? 'true' : 'false'); };
    const clear = () => ['suNameErr', 'suPhoneErr', 'suIntsErr', 'suConsentErr'].forEach((id) => err(id)) || (msg.textContent = '');
    const field = { name: 'suNameErr', phone: 'suPhoneErr', interests: 'suIntsErr', consent: 'suConsentErr' };
    f.addEventListener('submit', async (e) => {
      e.preventDefault(); clear();
      const name = inName.value.trim().replace(/\s+/g, ' '), phone = suPhone(inPhone.value);
      const interests = [...f.querySelectorAll('input[name=interests]:checked')].map((i) => i.value), consent = inConsent.checked;
      const bad = [];
      if (name.length < 2) bad.push('name');
      if (!phone) bad.push('phone');
      if (!interests.length) bad.push('interests');
      if (!consent) bad.push('consent');
      if (bad.length) { bad.forEach((k) => err(field[k], SU_ERR[k])); const first = { name: inName, phone: inPhone, interests: f.querySelector('input[name=interests]'), consent: inConsent }[bad[0]]; first.focus(); return; }
      btn.disabled = true; btn.classList.add('busy'); msg.textContent = 'لحظة...';
      try {
        const r = await fetch('/api/subscribe', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name, phone: inPhone.value, interests, consent, website: inHp.value, elapsed: (performance.now() - t0) / 1000, source: location.pathname }) });
        const j = await r.json().catch(() => ({}));
        if (r.ok && j.ok) {
          try { localStorage.setItem('ramz-academy:signedUp', '1'); } catch (_) {}
          done.querySelector('b').textContent = j.status === 'updated' ? `حدّثنا بياناتك يا ${name}.` : `تم تسجيلك يا ${name}!`;
          done.querySelector('p').innerHTML = ''; done.querySelector('p').append('بنرسل لك على ', Object.assign(document.createElement('bdi'), { textContent: phone, dir: 'ltr' }), ' أول ما ينزل جديد.');
          f.hidden = true; done.hidden = false; done.focus(); msg.textContent = '';
        } else if (field[j.error]) { err(field[j.error], SU_ERR[j.error]); msg.textContent = ''; }
        else msg.textContent = SU_ERR[j.error] || SU_ERR.other;
      } catch (_) { msg.textContent = SU_ERR.other; }
      btn.disabled = false; btn.classList.remove('busy');
    });
    done.querySelector('button').addEventListener('click', () => { done.hidden = true; f.hidden = false; inName.focus(); });
  };

  // ---------- memo and part cards ----------
  const cover = (a, href, cls = '') => `<a class="cover-card ${cls}" href="${href}" style="background-image:url('${root() + a.cover}')" aria-label="${a.title} ${a.titleHl}"><span class="tape"></span></a>`;
  const partsWord = (n) => n === 1 ? 'جزء واحد' : n === 2 ? 'جزآن' : n + ' أجزاء';
  const ORD = ['الأول', 'الثاني', 'الثالث', 'الرابع', 'الخامس'];
  // «10 دقائق», «15 دقيقة»; a part's estimated time = reading + its practice
  const minsWord = (n) => `${n} ${n >= 3 && n <= 10 ? 'دقائق' : 'دقيقة'}`;
  const partMins = (p) => (p.minutes || 0) + (p.practiceMinutes || 0);
  const memoRow = (a) => {
    const R = root(), first = pub(a)[0], url = `${R}memos/${a.slug}/index.html`;
    return `<div class="shape arow" data-pocket="none"><div class="memo-grid on-dark">
      ${cover(a, url)}
      <div class="memo-info">
        <span class="badge" style="background:var(--ink-3)">${a.kind}</span>
        <h3><a href="${url}">${a.title} <span class="hl">${a.titleHl}</span></a></h3>
        <p class="lead">${a.sub}</p>
        <div class="byline"><i data-ic="pen"></i>إعداد <b>${a.author}</b></div>
        <div class="chips"><span>${a.level}</span><span>${partsWord(a.parts.length)}</span>${first && partMins(first) ? `<span>${first.name}: ${minsWord(partMins(first))} تقريبًا</span>` : ''}</div>
        <div class="memo-cta">
          <a class="btn signal" href="${url}">افتح المذكرة<i data-ic="arrow"></i></a>
          ${first ? `<a class="btn line-d" href="${R + first.read}">ابدأ القراءة<i data-ic="book"></i></a>` : ''}
        </div>
      </div></div></div>`;
  };
  const partRow = (a, p) => {
    const R = root(), before = a.parts.slice(0, a.parts.indexOf(p)).reduce((n, q) => n + (q.chapters ? q.chapters.length : 0), 0);   // chapters run on across the parts
    if (!live(p)) return `<div class="prow off"><div class="pnum"><span class="num">${pad(p.n)}</span><small>الجزء</small></div>
      <div class="pinfo"><b>${p.name}</b></div><div class="pact"><span class="soon-tag">قريبًا</span><a class="btn line" href="${R}subscribe/index.html?i=parts">نبّهني<i data-ic="bell"></i></a></div></div>`;
    return `<div class="prow">
      <div class="pnum"><span class="num">${pad(p.n)}</span><small>الجزء</small></div>
      <div class="pinfo"><b>${p.name}</b>${p.chapters ? `<span>${p.chapters.map((c, i) => `الفصل ${ORD[before + i] || before + i + 1}: ${c}`).join(' · ')}</span>` : ''}
        <div class="pmeta">${p.pages ? `<span>${p.pages} صفحة</span>` : ''}${p.minutes ? `<span>${minsWord(p.minutes)} قراءة</span>` : ''}${p.practiceMinutes ? `<span>${minsWord(p.practiceMinutes)} تطبيق عملي</span>` : ''}</div></div>
      <div class="pact">
        <a class="btn ink" href="${R + p.read}">اقرأ<i data-ic="arrow"></i></a>
        ${p.book ? `<a class="btn line" href="${R + p.book}">كتاب<i data-ic="book"></i></a>` : ''}
        ${p.pdf ? `<a class="btn line" href="${R + p.pdf}" download>PDF<i data-ic="down"></i></a>` : ''}
      </div></div>`;
  };

  // ---------- the dark shape around the paper pocket ----------
  let uid = 0;
  const paint = (host) => {
    const W = host.clientWidth, H = host.clientHeight; if (!W || !H) return;
    let svg = host.querySelector(':scope > svg.shape-bg');
    if (!svg) { svg = document.createElementNS(NS, 'svg'); svg.setAttribute('class', 'shape-bg'); host.prepend(svg); svg.dataset.id = 's' + (++uid); }
    svg.setAttribute('width', W); svg.setAttribute('height', H);
    const id = svg.dataset.id, hr = host.getBoundingClientRect(), mode = host.dataset.pocket;
    const O = Math.max(46, Math.min(150, W * 0.11)), I = O * 0.72, pk = host.querySelector('.pocket');
    let pts;
    if (mode === 'none' || !pk) pts = [[0, 0, O], [W, 0, O], [W, H, O], [0, H, O]];
    else {
      const r = pk.getBoundingClientRect(), ph = r.bottom - hr.top, x = mode === 'tr' ? r.left - hr.left : r.right - hr.left;
      const full = mode === 'tr' ? x < W * 0.22 : x > W * 0.78;
      if (full) pts = [[0, ph, O], [W, ph, O], [W, H, O], [0, H, O]];
      else if (mode === 'tr') pts = [[0, 0, O], [x, 0, O * .8], [x, ph, I], [W, ph, O * .8], [W, H, O], [0, H, O * 1.15]];
      else pts = [[x, 0, O * .8], [W, 0, O], [W, H, O * 1.15], [0, H, O], [0, ph, O * .8], [x, ph, I]];
    }
    const d = window.RamzOrganic.smoothPoly(pts, 0.4);
    svg.innerHTML = `<defs><linearGradient id="g${id}" x1="0" y1="0" x2="0.35" y2="1"><stop offset="0" stop-color="#262624"/><stop offset="1" stop-color="#141413"/></linearGradient>
      <clipPath id="c${id}"><path d="${d}"/></clipPath>
      <filter id="n${id}" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency=".85" numOctaves="2" stitchTiles="stitch"/><feColorMatrix type="saturate" values="0"/></filter></defs>
      <path d="${d}" fill="url(#g${id})"/><rect width="${W}" height="${H}" filter="url(#n${id})" opacity=".09" clip-path="url(#c${id})" style="mix-blend-mode:overlay"/>`;
  };

  // ---------- quotes: short lines from the memos, each naming its memo ----------
  const quotes = () => {
    if (!$('#qMain')) return;
    const QT = [];
    C().memos.forEach((m) => (m.quotes || []).forEach(([t, h, where]) => QT.push({ t, h, where, m })));
    if (!QT.length) return;
    let qi = 0, qTimer = null;
    $('#qOf').textContent = 'من ' + pad(QT.length);
    $('#qDots').innerHTML = QT.map((_, i) => `<button aria-label="اقتباس ${i + 1}"></button>`).join('');
    const setQ = (i, anim = true) => {
      qi = (i + QT.length) % QT.length;
      const { t, h, where, m } = QT[qi], main = $('#qMain');
      const put = () => { const tx = $('#qText'); tx.textContent = ''; const at = t.indexOf(h);
        tx.append(t.slice(0, at)); const sp = document.createElement('span'); sp.className = 'hl'; sp.textContent = h; tx.append(sp, t.slice(at + h.length));
        const src = $('#qSrc'); src.innerHTML = `<a class="q-memo" href="${root()}memos/${m.slug}/index.html"><i data-ic="book"></i>من مذكرة «${m.title} ${m.titleHl}»</a><span class="q-where">${where}</span>`; icons(src);
        $('#qNum').textContent = pad(qi + 1);
        $$('#qDots button').forEach((d, j) => d.classList.toggle('on', j === qi)); main.classList.remove('out'); };
      if (!anim) return put();
      main.classList.add('out'); setTimeout(put, 300);
    };
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const auto = () => { clearInterval(qTimer); if (!reduce) qTimer = setInterval(() => setQ(qi + 1), 7000); };
    $('#qNext').addEventListener('click', () => { setQ(qi + 1); auto(); });
    $('#qPrev').addEventListener('click', () => { setQ(qi - 1); auto(); });
    $$('#qDots button').forEach((d, j) => d.addEventListener('click', () => { setQ(j); auto(); }));
    const qs = $('#quotes'); qs.addEventListener('mouseenter', () => clearInterval(qTimer)); qs.addEventListener('mouseleave', auto);
    $('#qCopy').addEventListener('click', async () => { const lbl = $('#qCopy span'), q = QT[qi], txt = `«${q.t}» — من مذكرة «${q.m.title} ${q.m.titleHl}»، أكاديمية رمـز`;
      try { await navigator.clipboard.writeText(txt); lbl.textContent = 'تم النسخ'; } catch (_) { lbl.textContent = 'ما قدرت أنسخ'; }
      setTimeout(() => lbl.textContent = 'انسخ الاقتباس', 1800); });
    setQ(0, false); auto();
  };

  // ---------- go: icons, quotes, then paint the shapes once fonts and pictures are in ----------
  const ready = () => {
    icons(); quotes();
    // buttons tied to a link in the catalogue: shown only once the link is filled in
    const L = C().links || {};
    $$('a[data-link]').forEach((a) => { const u = L[a.dataset.link]; if (u) { a.href = u; a.target = '_blank'; a.rel = 'noopener'; } else a.remove(); });
    $$('.links').forEach((g) => { if (!g.querySelector('a')) g.remove(); });
    // «ابدأ رحلة التعلم»: the first published part of the first memo that has one
    const firstMemo = C().memos.find((m) => pub(m).length);
    if (firstMemo) $$('a[data-start]').forEach((a) => { a.href = root() + pub(firstMemo)[0].read; });
    const imgs = $$('img').map((im) => im.complete ? Promise.resolve() : new Promise((r) => { im.onload = im.onerror = r; }));
    Promise.all([document.fonts.ready, ...imgs]).then(() => { const go = () => $$('.shape').forEach(paint); go(); new ResizeObserver(go).observe(document.body); document.body.dataset.ready = '1'; });
  };
  return { $, $$, C, root, mark, pad, pub, live, partsWord, minsWord, partMins, signup, icon, icons, header, footer, cover, memoRow, partRow, paint, ready, loginBtn, courses, day, hour, pubMerge };
})();
