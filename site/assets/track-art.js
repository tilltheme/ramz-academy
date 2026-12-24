// أكاديمية رمـز — the courses' four tracks: a moving picture each, in the memo cover's way (soft dark blocks, one orange
// block lit, a glowing orange line). Owner, 24 Dec: «صور متحركة كغلاف». SVG only (SMIL), nothing from outside; with
// «reduce motion» on, the same pictures stand still.
// TrackArt.draw(svg, kind, k)   kind: flow (automation) · ai · shield (cybersecurity) · pen (content design); k: a unique number
window.TrackArt = (function () {
  const W = 560, H = 300;
  const still = () => window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  const rr = (x, y, w, h, r) => window.RamzOrganic.smoothPoly([[x, y, r], [x + w, y, r], [x + w, y + h, r], [x, y + h, r]], 0.42);
  const defs = (k) => `<defs>
    <linearGradient id="tb${k}" x1="0" y1="0" x2=".35" y2="1"><stop offset="0" stop-color="#2A2A28"/><stop offset="1" stop-color="#141413"/></linearGradient>
    <linearGradient id="tg${k}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3A3A37"/><stop offset="1" stop-color="#242422"/></linearGradient>
    <linearGradient id="to${k}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FF7A45"/><stop offset="1" stop-color="#FF5A1F"/></linearGradient>
    <radialGradient id="th${k}" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#FF5A1F" stop-opacity=".34"/><stop offset="1" stop-color="#FF5A1F" stop-opacity="0"/></radialGradient>
    <radialGradient id="td${k}" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#FFD2BC"/><stop offset=".45" stop-color="#FF7A45"/><stop offset="1" stop-color="#FF5A1F" stop-opacity="0"/></radialGradient>
    <filter id="tw${k}" x="-20%" y="-200%" width="140%" height="500%"><feGaussianBlur stdDeviation="6"/></filter></defs>
    <rect width="${W}" height="${H}" fill="url(#tb${k})"/>`;
  // a soft block: its darker side, its face, a light line on top
  const blk = (k, x, y, w, h, lit) => { const r = Math.min(w, h) * .24, sd = w * .11;
    return `<path d="${rr(x - sd, y + sd * .5, w, h, r)}" fill="${lit ? '#B8401A' : '#1B1B1A'}"/><path d="${rr(x, y, w, h, r)}" fill="url(#${lit ? 'to' : 'tg'}${k})"/>
      <path d="${rr(x + w * .16, y + h * .09, w * .68, Math.max(4, h * .07), Math.max(2, h * .035))}" fill="#fff" opacity="${lit ? .22 : .07}"/>`; };
  const icon = (name, cx, cy, s, color, sw = 2) => window.Site.icon(name, s).replace('<svg ', `<svg x="${cx - s / 2}" y="${cy - s / 2}" style="color:${color}" `).replace('stroke-width="2.2"', `stroke-width="${sw}"`);
  const glowLine = (k, d) => `<path d="${d}" fill="none" stroke="#FF5A1F" stroke-width="8" opacity=".45" filter="url(#tw${k})"/><path d="${d}" fill="none" stroke="#FF5A1F" stroke-width="2.4" stroke-linecap="round" opacity=".9"/>`;
  const spark = (k, path, dur, begin, r = 7) => `<circle r="${r}" fill="url(#td${k})" opacity="0"><animateMotion dur="${dur}s" begin="${begin}s" repeatCount="indefinite" path="${path}" keyPoints="0;1" keyTimes="0;1" calcMode="linear"/>
      <animate attributeName="opacity" values="0;1;1;0" keyTimes="0;.1;.85;1" dur="${dur}s" begin="${begin}s" repeatCount="indefinite"/></circle>`;
  const pulse = (attr, values, dur, begin = 0) => `<animate attributeName="${attr}" values="${values}" dur="${dur}s" begin="${begin}s" repeatCount="indefinite"/>`;

  const SCENES = {
    // automation: the same task piled up → through the chart's pieces → one orange result; work runs along the line
    flow(k, move) {
      const line = 'M430,204 C347,214 235,186 154,200';
      let g = `<ellipse cx="280" cy="170" rx="250" ry="120" fill="url(#th${k})"/><g transform="translate(0,70)">${window.RamzOrganic.flowArt(W, 210)}</g>`;
      if (move) g += spark(k, line, 2.8, 0, 8) + spark(k, line, 2.8, 1.4, 8) +
        `<ellipse cx="89" cy="215" rx="70" ry="22" fill="#FF5A1F" opacity=".0" filter="url(#tw${k})">${pulse('opacity', '0;.55;0', 2.8, 2.2)}</ellipse>`;
      return g;
    },
    // AI: signals from the dots around come into the lit block
    ai(k, move) {
      const C = [280, 132], nodes = [[92, 74], [70, 170], [150, 238], [468, 74], [490, 170], [410, 238]];
      let g = `<ellipse cx="280" cy="150" rx="240" ry="130" fill="url(#th${k})"/>`;
      nodes.forEach(([x, y], i) => {
        const d = `M${x},${y} L${C[0]},${C[1]}`;
        g += `<path d="${d}" stroke="#3A3A37" stroke-width="2" stroke-dasharray="3 7" fill="none"/>`;
        g += `<circle cx="${x}" cy="${y}" r="15" fill="#242422" stroke="#3A3A37" stroke-width="2"/><circle cx="${x}" cy="${y}" r="5" fill="#FF5A1F" opacity=".75">${move ? pulse('opacity', '.25;1;.25', 2.4, i * .4) : ''}</circle>`;
        if (move) g += spark(k, d, 2.4, i * .4, 6);
      });
      g += glowLine(k, 'M-10,258 C150,270 400,250 570,262') + blk(k, 222, 74, 116, 116, true) + icon('ai', 280, 132, 58, '#141413');
      if (move) g += `<g>${icon('ai', 340, 70, 22, '#FFB08A', 2.4)}<animate attributeName="opacity" values="0;1;0" dur="3s" repeatCount="indefinite"/></g>`;
      return g;
    },
    // cybersecurity: the shield in the middle, a ring turning around it, a light passing over it
    shield(k, move) {
      const cx = 280, cy = 140;
      let g = `<ellipse cx="${cx}" cy="${cy + 10}" rx="240" ry="130" fill="url(#th${k})"/>`;
      g += `<circle cx="${cx}" cy="${cy}" r="104" fill="none" stroke="#FF5A1F" stroke-opacity=".45" stroke-width="2" stroke-dasharray="7 13">${move ? `<animateTransform attributeName="transform" type="rotate" from="0 ${cx} ${cy}" to="360 ${cx} ${cy}" dur="22s" repeatCount="indefinite"/>` : ''}</circle>`;
      g += `<circle cx="${cx}" cy="${cy}" r="128" fill="none" stroke="#3A3A37" stroke-width="2" stroke-dasharray="2 11">${move ? `<animateTransform attributeName="transform" type="rotate" from="360 ${cx} ${cy}" to="0 ${cx} ${cy}" dur="34s" repeatCount="indefinite"/>` : ''}</circle>`;
      g += glowLine(k, 'M-10,262 C150,250 400,272 570,256');
      g += blk(k, 60, 150, 74, 70, false) + icon('lock', 97, 185, 28, '#8E8A80') + blk(k, 428, 150, 74, 70, false) + icon('lock', 465, 185, 28, '#8E8A80');
      g += blk(k, 222, 82, 116, 116, true) + icon('shield', cx, cy, 60, '#141413');
      if (move) g += `<clipPath id="tc${k}"><path d="${rr(222, 82, 116, 116, 28)}"/></clipPath><rect x="222" y="82" width="116" height="6" fill="#fff" opacity=".35" clip-path="url(#tc${k})">${pulse('y', '82;192;82', 3.6)}</rect>`;
      return g;
    },
    // content design: a page that writes itself, the pen beside it, the three colours
    pen(k, move) {
      let g = `<ellipse cx="280" cy="150" rx="240" ry="130" fill="url(#th${k})"/>` + glowLine(k, 'M-10,256 C150,268 400,246 570,260');
      g += `<g transform="rotate(-5 250 150)"><path d="${rr(150, 52, 196, 196, 22)}" fill="#0E0E0D" opacity=".55" transform="translate(-12,8)"/><path d="${rr(150, 52, 196, 196, 22)}" fill="#F2EFE8"/>`;
      const lines = [[176, 92, 120, 10, '#FF5A1F', 1], [176, 124, 144, 7, '#141413', .28], [176, 146, 132, 7, '#141413', .28], [176, 168, 140, 7, '#141413', .28], [176, 200, 64, 26, '#E5DFD3', 1]];
      lines.forEach(([x, y, w, h, c, o], i) => {
        if (i === 4) { g += `<path d="${rr(x, y, w, h, 8)}" fill="${c}"/><path d="${rr(x + 74, y, w, h, 8)}" fill="#141413" opacity=".85"/>`; return; }
        g += `<path d="M${x + w},${y + h / 2} H${x}" stroke="${c}" stroke-opacity="${o}" stroke-width="${h}" stroke-linecap="round" fill="none" stroke-dasharray="${w}" stroke-dashoffset="0">${move ? `<animate attributeName="stroke-dashoffset" values="${w};0;0;${w}" keyTimes="0;.35;.85;1" dur="4.8s" begin="${i * .5}s" repeatCount="indefinite"/>` : ''}</path>`;
      });
      g += '</g>';
      g += `<g>${blk(k, 384, 104, 100, 100, true)}${icon('pen', 434, 154, 50, '#141413')}${move ? '<animateTransform attributeName="transform" type="translate" values="0 0;0 -8;0 0" dur="3.2s" repeatCount="indefinite"/>' : ''}</g>`;
      [['#FF5A1F', 0], ['#E5DFD3', 1], ['#F2EFE8', 2]].forEach(([c, i]) => {
        g += `<circle cx="${70 + i * 34}" cy="232" r="12" fill="${c}" stroke="#141413" stroke-opacity=".25">${move ? pulse('r', '12;14;12', 2.4, i * .3) : ''}</circle>`;
      });
      return g;
    }
  };

  const draw = (svg, kind, k) => {
    const scene = SCENES[kind]; if (!scene) return;
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    svg.innerHTML = defs(k) + scene(k, !still());
  };
  return { draw };
})();
