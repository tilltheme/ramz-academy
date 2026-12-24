// أكاديمية رمـز — the flip book every part's «كتاب» shares (owner, 24 Dec: «make the book flip very professional… the same in
// all the parts, even part one»). The page's sheets (#store .page) are cloned into a two-page spread (one page on phones),
// read right to left. A turning page folds like paper: its corner is pulled across the book, the fold line runs between
// that corner and where it started, the page's back shows on the folded flap, with a crease, a shadow on the page it
// uncovers and a soft shadow under the flap. All of it is flat drawing (clip paths and one transform), which every browser
// and phone draws the same way. Drag a page by its free side and its corner follows the finger or the mouse, then the
// page finishes or falls back; a click, the arrows, the keyboard and the slider turn it too. The book shows the thickness
// of the pages read and still to read. With «reduce motion» the pages change without the turn.
// Flipbook.create({ pages, dragZone, ignoreClick(e), onTurn() }) → { go(i), show(), pageNow(), busy(), k() }
//   pages: the sheets · dragZone: how far from a page's free side a mouse drag may start (share of the page width; touch
//   drags start anywhere) · ignoreClick(e): true when a press is not a turn (a link, a highlight) · onTurn(): after a change
window.Flipbook = (function () {
  const ease = (t) => (t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
  const DUR = 900;   // a whole turn, ms

  // ---- plane geometry: polygons as [[x, y], …], affine maps as CSS matrix(a, b, c, d, e, f) ----
  const clipHalf = (poly, nx, ny, c) => {   // keep the part where nx·x + ny·y ≥ c (Sutherland–Hodgman, one edge)
    const out = [];
    for (let i = 0; i < poly.length; i++) {
      const P = poly[i], Q = poly[(i + 1) % poly.length], p = nx * P[0] + ny * P[1] - c, q = nx * Q[0] + ny * Q[1] - c;
      if (p >= 0) out.push(P);
      if ((p >= 0) !== (q >= 0)) { const t = p / (p - q); out.push([P[0] + (Q[0] - P[0]) * t, P[1] + (Q[1] - P[1]) * t]); }
    }
    return out;
  };
  const mul = (A, B) => [A[0] * B[0] + A[2] * B[1], A[1] * B[0] + A[3] * B[1], A[0] * B[2] + A[2] * B[3], A[1] * B[2] + A[3] * B[3],
    A[0] * B[4] + A[2] * B[5] + A[4], A[1] * B[4] + A[3] * B[5] + A[5]];
  const css = (poly) => (poly.length > 2 ? `polygon(${poly.map(([x, y]) => `${x.toFixed(1)}px ${y.toFixed(1)}px`).join(',')})` : 'polygon(0 0,0 0,0 0)');

  const create = (o) => {
    const $ = (id) => document.getElementById(id);
    const book = $('book'), slotR = $('slotR'), slotL = $('slotL'), leaf = $('leaf'), scaler = $('scaler'), stage = $('stageWrap');
    const pages = o.pages, N = pages.length, zone = o.dragZone || 1;
    const still = () => window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
    let two = true, k = 0, busy = false, PW = 0, PH = 0, sc = 1;

    // the turn's layers: the shadow on the uncovered page, the part of the page not yet lifted, the folded flap
    leaf.innerHTML = '<div class="fb-under"><i class="fb-grad"></i></div><div class="fb-front"></div>' +
      '<div class="fb-hold"><div class="fb-flap"><div class="fb-back"></div><i class="fb-grad"></i></div></div>';
    const under = leaf.querySelector('.fb-under'), uGrad = under.firstChild, frontL = leaf.querySelector('.fb-front');
    const hold = leaf.querySelector('.fb-hold'), flap = leaf.querySelector('.fb-flap'), backL = flap.querySelector('.fb-back'), fGrad = flap.querySelector('.fb-grad');
    const edgeL = document.createElement('div'); edgeL.className = 'fb-edge l'; book.appendChild(edgeL);
    const edgeR = document.createElement('div'); edgeR.className = 'fb-edge r'; book.appendChild(edgeR);

    const clone = (i) => (i >= 0 && i < N ? pages[i].cloneNode(true) : null);
    const put = (slot, i) => { slot.innerHTML = ''; const c = clone(i); if (c) slot.appendChild(c); };
    const place = (host, i, x) => {   // a page (or blank paper) at x in the book, for the turn's layers
      host.innerHTML = '';
      const c = clone(i) || Object.assign(document.createElement('div'), { className: 'fb-blank' });
      c.classList.add('fb-sheet'); c.style.left = x + 'px'; c.style.width = PW + 'px'; c.style.height = PH + 'px'; host.appendChild(c);
    };

    // two-page spreads, read right to left: spread s shows page 2s-1 on the right and 2s on the left
    const R_ = (s) => 2 * s - 1, L_ = (s) => 2 * s;
    const maxK = () => (two ? Math.floor(N / 2) : N - 1);
    const layout = () => {
      two = innerWidth >= 900 && innerWidth / innerHeight > 1.05;
      PW = pages[0].offsetWidth; PH = pages[0].offsetHeight;
      const aw = stage.clientWidth - 60, ah = stage.clientHeight - 64;
      const bw = two ? PW * 2 : PW; sc = Math.min(aw / bw, ah / PH);
      book.style.width = bw + 'px'; book.style.height = PH + 'px';
      [slotR, slotL].forEach((e) => { e.style.width = PW + 'px'; e.style.height = PH + 'px'; });
      leaf.style.width = bw + 'px'; leaf.style.height = PH + 'px';
      slotR.style.left = (two ? PW : 0) + 'px'; slotL.style.left = '0px'; slotL.style.display = two ? '' : 'none';
      book.classList.toggle('two', two);
      scaler.style.transform = `scale(${sc}) translate(-50%, -50%)`;
      $('jump').max = maxK();
    };
    // a closed book sits in the middle: the cover alone moves right, the back cover alone left
    const offset = (kk) => (!two ? '' : R_(kk) < 0 ? `translateX(${PW / 2}px)` : L_(kk) >= N ? `translateX(${-PW / 2}px)` : 'translateX(0)');
    const edges = () => {   // the pages' thickness: read ones on the right, the rest on the left
      const T = 10, px = (n) => (n > 0 ? Math.max(1.5, T * n / N) : 0) + 'px';
      if (two) { book.style.setProperty('--sr', px(R_(k) < 0 ? 0 : R_(k))); book.style.setProperty('--sl', px(L_(k) >= N ? 0 : N - L_(k) - 1)); }
      else { book.style.setProperty('--sr', '0px'); book.style.setProperty('--sl', px(N - k - 1)); }
    };
    const label = () => {
      const c = $('count');
      if (two) { const a = [R_(k), L_(k)].filter((i) => i >= 0 && i < N).map((i) => i + 1); c.innerHTML = `الصفحة <b>${a.join('–')}</b> من ${N}`; }
      else c.innerHTML = `الصفحة <b>${k + 1}</b> من ${N}`;
      $('prev').disabled = k <= 0; $('next').disabled = k >= maxK(); $('jump').value = k;
      if (o.onTurn) o.onTurn();
    };
    const show = () => { if (two) { put(slotR, R_(k)); put(slotL, L_(k)); } else put(slotR, k); book.style.transform = offset(k); edges(); label(); };

    // ---------- a turn ----------
    // Worked out as if the turning page were the left one, [0, PW], hinged at the spine x = PW, its corner C pulled to P
    // (P.x from 0 to 2PW). A turn of the right page (back, on a computer) is the same, mirrored about the spine.
    // forward (dir 1): the left page goes over to the right · back (dir -1): the right page comes over to the left ·
    // on a phone (one page): forward lifts the page off to the right; back brings the page before it in from the right.
    const begin = (dir, cy) => {
      const nk = k + dir; if (busy || nk < 0 || nk > maxK()) return null;
      busy = true;
      const t = { nk, mir: two && dir < 0, cy: cy == null ? PH : cy, back: !two && dir < 0 };
      let front, behind;
      if (two) {
        if (dir > 0) { front = L_(k); behind = R_(nk); put(slotL, L_(nk)); }
        else { front = R_(k); behind = L_(nk); put(slotR, R_(nk)); }
      } else if (dir > 0) { front = k; behind = -1; put(slotR, nk); }
      else { front = nk; behind = -1; }
      place(frontL, front, t.mir ? PW : 0); place(backL, behind, 0);
      leaf.style.display = 'block'; book.classList.add('turning');
      book.style.transform = offset(nk);
      draw(t, t.back ? [2 * PW, t.cy] : [0, t.cy]);
      return t;
    };
    const draw = (t, P) => {
      // the corner can't leave the spine: no farther from the spine's end on its own edge than a page's width
      const lim = (Q, S, r) => { const dx = Q[0] - S[0], dy = Q[1] - S[1], d = Math.hypot(dx, dy); return d > r ? [S[0] + dx * r / d, S[1] + dy * r / d] : Q; };
      P = lim(P, [PW, t.cy], PW); P = lim(P, [PW, PH - t.cy], Math.hypot(PW, PH));
      t.P = P;
      const dx = P[0], dy = P[1] - t.cy, len = Math.hypot(dx, dy), rect = [[0, 0], [PW, 0], [PW, PH], [0, PH]];
      let nx = 1, ny = 0, c = 0, front = rect, lifted = [], fl = [];
      if (len > .5) {
        nx = dx / len; ny = dy / len; c = nx * P[0] / 2 + ny * (P[1] + t.cy) / 2;   // the fold: halfway between C and P
        front = clipHalf(rect, nx, ny, c); lifted = clipHalf(rect, -nx, -ny, -c);
        fl = lifted.map(([x, y]) => { const s = 2 * (nx * x + ny * y - c); return [x - s * nx, y - s * ny]; });
        if (!two) fl = clipHalf(fl, -1, 0, -PW);                       // a phone has no page beyond the spine
      }
      // the page on the flap's back: its own point u lands at the fold's mirror of (PW - u.x, u.y)
      const Rm = [1 - 2 * nx * nx, -2 * nx * ny, -2 * nx * ny, 1 - 2 * ny * ny, 2 * nx * c, 2 * ny * c];
      let T = mul(Rm, [-1, 0, 0, 1, PW, 0]);
      const Mx = (poly) => poly.map(([x, y]) => [2 * PW - x, y]);
      let mX = nx * c, mY = ny * c + (len > .5 ? 0 : t.cy), ax = nx, ay = ny;           // a point on the fold, and its normal
      if (len > .5) { mX = P[0] / 2; mY = (P[1] + t.cy) / 2; }
      if (t.mir) { front = Mx(front); lifted = Mx(lifted); fl = Mx(fl); T = mul([-1, 0, 0, 1, 2 * PW, 0], Rm); mX = 2 * PW - mX; ax = -ax; }
      frontL.style.clipPath = css(front); under.style.clipPath = css(lifted); flap.style.clipPath = css(fl);
      backL.style.transform = `matrix(${T.map((v) => v.toFixed(4)).join(',')})`;
      // light: a crease on the flap, a shadow on the page it uncovers, a soft shadow under it; all fade in and out
      const f = Math.sin(Math.PI * Math.max(0, Math.min(1, len / (2 * PW)))), ang = Math.atan2(ay, ax) * 180 / Math.PI, L = 3 * (PW + PH);
      const at = (el, w, deg) => { el.style.cssText = `left:${mX.toFixed(1)}px;top:${(mY - L / 2).toFixed(1)}px;width:${w.toFixed(1)}px;height:${L}px;transform:rotate(${deg.toFixed(2)}deg)`; };
      at(fGrad, Math.max(24, len / 2), ang); fGrad.style.opacity = (.35 + .65 * f).toFixed(3);
      at(uGrad, Math.max(24, Math.min(len / 2, PW * .4)), ang + 180); uGrad.style.opacity = f.toFixed(3);
      hold.style.filter = f > .02 ? `drop-shadow(0 0 ${(6 + 16 * f).toFixed(1)}px rgba(0,0,0,${(.5 * f).toFixed(3)}))` : 'none';
    };
    const end = (t, done) => {
      if (done) k = t.nk;
      show(); leaf.style.display = 'none'; book.classList.remove('turning'); busy = false;
      frontL.innerHTML = ''; backL.innerHTML = '';
    };
    // the corner's way across the book on a click: along the bottom, rising a little mid-way so the fold tilts
    const path = (t, e) => [2 * PW * e, t.cy + (t.cy > 0 ? -1 : 1) * PH * .1 * Math.sin(Math.PI * e)];
    const run = (t, from, to, ms, way) => new Promise((res) => {
      if (still() || ms <= 0) { draw(t, to); return res(); }
      const t0 = performance.now();
      const step = (now) => {
        const p = Math.min(1, (now - t0) / ms), q = ease(p);
        draw(t, way ? way(q) : [from[0] + (to[0] - from[0]) * q, from[1] + (to[1] - from[1]) * q]);
        if (p < 1) requestAnimationFrame(step); else res();
      };
      requestAnimationFrame(step);
    });
    const flip = async (dir) => {
      const t = begin(dir); if (!t) return;
      const e0 = t.back ? 1 : 0, e1 = t.back ? 0 : 1;
      await run(t, null, path(t, e1), DUR, (q) => path(t, e0 + (e1 - e0) * q));
      end(t, true);
    };

    // ---------- drag a page by its free side: its corner follows ----------
    let drag = null;
    const where = (x, touch) => {   // the turn a press here would start: 1 forward, -1 back, 0 none
      const r = book.getBoundingClientRect(), w = PW * sc, z = touch ? 1 : zone; if (x < r.left || x > r.right) return 0;
      if (two) { if (x < r.left + w) return (x - r.left) <= w * z && k < maxK() && L_(k) < N ? 1 : 0; return (r.right - x) <= w * z && k > 0 && R_(k) >= 0 ? -1 : 0; }
      if (x < r.left + w / 2) return (x - r.left) <= w * z && k < maxK() ? 1 : 0;
      return (r.right - x) <= w * z && k > 0 ? -1 : 0;
    };
    stage.addEventListener('pointerdown', (e) => {
      if (busy || e.button > 0 || (o.ignoreClick && o.ignoreClick(e))) return;
      const touch = e.pointerType !== 'mouse', dir = where(e.clientX, touch); if (!dir) return;
      if (!touch) e.preventDefault();          // no text selection or picture dragging from the page's free side
      const r = book.getBoundingClientRect(), y = (e.clientY - r.top) / sc;
      drag = { dir, cy: y < PH / 2 ? 0 : PH, x0: e.clientX, y0: e.clientY, t: null, last: [[performance.now(), e.clientX]], id: e.pointerId };
    });
    stage.addEventListener('pointermove', (e) => {
      if (!drag) { if (e.pointerType === 'mouse') stage.classList.toggle('fb-grab', !busy && !!where(e.clientX, false)); return; }
      if (e.pointerId !== drag.id) return;
      const dx = e.clientX - drag.x0, dy = e.clientY - drag.y0;
      if (!drag.t) {
        if (Math.abs(dx) < 8 || Math.abs(dx) < Math.abs(dy)) return;
        if ((dx > 0) !== (drag.dir > 0)) { drag = null; return; }            // forward pulls to the right, back to the left
        drag.t = begin(drag.dir, drag.cy); if (!drag.t) { drag = null; return; }
        try { stage.setPointerCapture(e.pointerId); } catch (_) {}
        stage.classList.add('fb-drag'); const sel = getSelection(); if (sel) sel.removeAllRanges();
      }
      e.preventDefault();
      const t = drag.t, mx = Math.abs(dx) / sc * 1.15, my = dy / sc;            // the corner moves with the finger
      draw(t, t.back ? [2 * PW - mx, t.cy + my] : [mx, t.cy + my]);
      drag.last.push([performance.now(), e.clientX]); if (drag.last.length > 6) drag.last.shift();
    });
    const release = async (e) => {
      if (!drag || e.pointerId !== drag.id) return;
      const d = drag; drag = null; stage.classList.remove('fb-drag'); if (!d.t) return;
      stage.dataset.dragged = '1'; setTimeout(() => { delete stage.dataset.dragged; }, 80);
      const t = d.t, [t0, x0] = d.last[0], [t1, x1] = d.last[d.last.length - 1], v = ((x1 - x0) / Math.max(1, t1 - t0)) * d.dir;   // px/ms, the turn's way
      const pr = t.P[0] / (2 * PW), done = e.type !== 'pointercancel' && (v > .4 || (t.back ? pr < .7 : pr > .3));
      const to = (done !== t.back) ? [2 * PW, t.cy] : [0, t.cy];
      await run(t, t.P, to, DUR * Math.abs(to[0] - t.P[0]) / (2 * PW) + 140);
      end(t, done);
    };
    stage.addEventListener('pointerup', release); stage.addEventListener('pointercancel', release);
    stage.addEventListener('dragstart', (e) => e.preventDefault());

    // ---------- the other ways to turn ----------
    $('next').addEventListener('click', () => flip(1));
    $('prev').addEventListener('click', () => flip(-1));
    $('jump').addEventListener('input', (e) => { if (busy) return; k = +e.target.value; show(); });
    addEventListener('keydown', (e) => { if (e.target.closest && e.target.closest('textarea, input')) return; if (e.key === 'ArrowLeft') flip(1); if (e.key === 'ArrowRight') flip(-1); });
    // a click on the left half goes forward, on the right half back (an Arabic book opens to the right)
    stage.addEventListener('click', (e) => {
      if (stage.dataset.dragged || (o.ignoreClick && o.ignoreClick(e)) || String(getSelection()).trim()) return;
      const r = book.getBoundingClientRect(); if (e.clientX < r.left || e.clientX > r.right) return;
      flip(e.clientX < r.left + r.width / 2 ? 1 : -1);
    });
    let rt; addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(() => { if (busy) return; const was = two, first = two ? Math.max(0, R_(k)) : k; layout(); if (was !== two) go(first); else show(); }, 120); });

    const go = (i) => { if (busy) return; k = two ? Math.min(maxK(), Math.floor((i + 1) / 2)) : Math.max(0, Math.min(N - 1, i)); show(); };
    const pageNow = () => (two ? Math.max(1, R_(k) + 1) : k + 1);
    layout();
    return { go, show, pageNow, busy: () => busy, k: () => k };
  };
  return { create };
})();
