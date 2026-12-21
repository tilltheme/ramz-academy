# Shared helpers: CSS, icons, dominoes, flowchart primitives
import math

ORANGE = "#ff5a1f"
DARK = "#141413"
BEIGE = "#e5dfd3"
CREAM = "#f2efe8"

CSS = r"""
@font-face{font-family:'Alan Sans';font-weight:300 900;src:url(fonts/alansans-arabic.woff2) format('woff2');
 unicode-range:U+0600-06FF,U+0750-077F,U+0870-08FF,U+200C-200E,U+2010-2011,U+FB50-FDFF,U+FE70-FEFC;}
@font-face{font-family:'Alan Sans';font-weight:300 900;src:url(fonts/alansans-latinext.woff2) format('woff2');
 unicode-range:U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+1E00-1E9F,U+20A0-20AB,U+20AD-20C4,U+2C60-2C7F,U+A720-A7FF;}
@font-face{font-family:'Alan Sans';font-weight:300 900;src:url(fonts/alansans-latin.woff2) format('woff2');
 unicode-range:U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD;}
@page{size:A4;margin:0}
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:#f2efe8}
body{font-family:'Alan Sans',sans-serif;color:#141413;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.page{width:210mm;height:297mm;position:relative;overflow:hidden;background:#f2efe8;direction:rtl;page-break-after:always;break-after:page}
.page:last-child{page-break-after:auto;break-after:auto}
.ltr{direction:ltr;unicode-bidi:isolate;display:inline-block}
.o{color:#ff5a1f}
b,strong{font-weight:800}

/* header / footer */
.hdr{position:absolute;top:30px;right:52px;left:52px;height:44px;border-bottom:1.5px solid #d8d2c6;display:flex;justify-content:space-between;align-items:center}
.hdr:after{content:'';position:absolute;right:0;bottom:-2px;width:64px;height:2.5px;background:#ff5a1f}
.hdr .t{font-weight:800;font-size:11.5px;color:#5c5a56}
.hdr img{width:25px;height:25px}
.ftr{position:absolute;bottom:30px;right:52px;left:52px;border-top:1.5px solid #d8d2c6;height:44px;display:flex;justify-content:space-between;align-items:center;font-size:11px;font-weight:800;color:#5c5a56}
.ftr .num{color:#ff5a1f;font-weight:900;font-size:12.5px}
.keypill{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);background:#141413;color:#fff;border-radius:22px;padding:4px 14px 4px 5px;display:flex;gap:9px;align-items:center;font-size:10.5px;font-weight:800;white-space:nowrap}
.keypill .l{background:#ff5a1f;width:24px;height:24px;border-radius:50%;display:grid;place-items:center;color:#141413;font-weight:900;font-size:13px;order:2}
.body{position:absolute;top:96px;right:52px;left:52px;bottom:84px}

/* titles */
.eyebrow{display:flex;gap:10px;align-items:center;margin:4px 0 10px;white-space:nowrap}
.pill{background:#141413;color:#fff;border-radius:20px;padding:3px 13px 4px;font-weight:800;font-size:11px}
.pill b{color:#ff5a1f;font-weight:900;margin-left:4px}
.eyebrow .name{color:#ff5a1f;font-weight:800;font-size:12.5px}
.eyebrow .en{color:#6b6862;font-weight:700;font-size:10.5px;direction:ltr}
.eyebrow .dot{width:8px;height:8px;border-radius:50%;background:#ff5a1f;display:inline-block}
h1{font-size:30px;font-weight:900;margin:0 0 8px;line-height:1.35}
h1 em,h2 em{color:#ff5a1f;font-style:normal}
h2{font-size:18.5px;font-weight:900;margin:16px 0 8px;line-height:1.4}
h3{font-size:14px;font-weight:900;margin:0 0 4px}
p{margin:0 0 10px}
.lead{font-size:13.3px;line-height:2;color:#2b2a27}
.txt{font-size:13px;line-height:1.95;color:#2b2a27}
.sm{font-size:11.5px;line-height:1.8;color:#5c5a56}

/* tags */
.tag{display:inline-flex;align-items:center;gap:6px;border-radius:20px;padding:4px 12px 5px;font-size:11px;font-weight:800;background:#e5dfd3;color:#141413;white-space:nowrap}
.tag svg{width:13px;height:13px}
.tag.dark{background:#141413;color:#fff}
.tag.warn{background:transparent;border:1.5px solid #ff5a1f;color:#ff5a1f}
.tagrow{margin:10px 0 7px}

/* concept card */
.concept{display:grid;grid-template-columns:175px 1fr;gap:8px;margin:0 0 8px}
.concept .term{background:#141413;color:#fff;border-radius:16px;padding:13px 16px;font-weight:900;font-size:14.5px;line-height:1.45;display:flex;flex-direction:column;justify-content:center}
.concept .term small{display:block;color:#ff5a1f;font-size:10.5px;font-weight:800;margin-top:3px}
.concept .def{background:#e5dfd3;border-radius:16px;padding:12px 18px;font-size:13px;line-height:1.9;display:flex;align-items:center}

/* callouts */
.keyidea{border-right:4px solid #ff5a1f;padding:3px 14px 3px 0;font-size:13.3px;line-height:1.95;margin:12px 0}
.tipcard{background:#141413;color:#d9d4ca;border-radius:16px;padding:14px 20px;font-size:12.8px;line-height:1.9}
.tipcard b{color:#fff}
.warncard{border:1.5px solid #ff5a1f;border-radius:16px;padding:12px 20px;font-size:12.8px;line-height:1.9}
.lifecard{background:#e5dfd3;border-radius:20px;padding:16px 20px}
.orangecard{background:#ff5a1f;border-radius:18px;padding:14px 20px;color:#141413}
.orangecard h3{font-size:15px}
.outcard{border:1.5px solid #d8d2c6;border-radius:18px;padding:14px 18px;background:#f2efe8}

/* quote card */
.quote{background:linear-gradient(160deg,#232321,#141413);border-radius:30px;padding:24px 34px 26px;color:#fff}
.quote .lbl{color:#ff5a1f;font-size:11px;font-weight:800;margin-bottom:6px}
.quote .q{font-size:22px;font-weight:900;line-height:1.6}
.quote .q em{color:#ff5a1f;font-style:normal}

/* tables (row-bar style) */
.tbl .tr{display:grid;background:#e5dfd3;border-radius:13px;padding:9px 16px;margin-bottom:5px;align-items:center;font-size:12.3px;line-height:1.6;column-gap:12px}
.tbl .tr.th{background:#141413;color:#fff;font-weight:800;font-size:11.5px;padding:10px 16px}
.tbl .tr .k{font-weight:800}

/* status chips */
.st{border-radius:20px;padding:2px 10px 3px;font-size:10.8px;font-weight:800;display:inline-block;white-space:nowrap;line-height:1.6}
.st.ok{background:#ff5a1f;color:#141413}
.st.pay{background:#141413;color:#fff}
.st.rev{border:1.5px solid #141413;color:#141413;padding:1px 9px 2px}
.st.can{background:#cdc6b8;color:#3a3834}

/* grid helpers */
.g2{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.g3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px}
.g4{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
.g5{display:grid;grid-template-columns:repeat(5,1fr);gap:8px}

/* icon square */
.isq{width:32px;height:32px;border-radius:9px;background:#141413;display:grid;place-items:center}
.isq svg{width:16px;height:16px}
.isq.o{background:#ff5a1f}

/* flowchart */
.fc{position:relative;margin:0 auto}
.fc svg.ar{position:absolute;left:0;top:0;overflow:visible}
.n{position:absolute;transform:translate(-50%,-50%);display:flex;align-items:center;justify-content:center;text-align:center;font-size:11.5px;font-weight:800;line-height:1.45;padding:0 14px}
.n.pill{background:#141413;color:#fff;border-radius:30px;height:36px}
.n.pill.ok{background:#ff5a1f;color:#141413}
.n.rect{background:#fff;border:1.6px solid #141413;border-radius:7px;height:38px}
.n.para{background:#141413;color:#fff;height:38px;clip-path:polygon(9% 0,100% 0,91% 100%,0 100%);padding:0 26px}
.n.dia{background:#ff5a1f;color:#141413;clip-path:polygon(50% 0,100% 50%,50% 100%,0 50%);padding:0 46px;font-weight:900}
.yn{position:absolute;font-size:11px;font-weight:900;transform:translate(-50%,-50%);background:#f2efe8;padding:0 4px}
.yn.y{color:#ff5a1f}
.yn.no{color:#6b6862}
.legend{display:flex;gap:18px;align-items:center;justify-content:center;font-size:10.5px;font-weight:700;color:#5c5a56;margin-top:6px}
.legend span{display:inline-flex;align-items:center;gap:6px}
.lg-pill{width:26px;height:12px;border-radius:8px;background:#141413;display:inline-block}
.lg-para{width:26px;height:12px;background:#141413;clip-path:polygon(18% 0,100% 0,82% 100%,0 100%);display:inline-block}
.lg-dia{width:20px;height:14px;background:#ff5a1f;clip-path:polygon(50% 0,100% 50%,50% 100%,0 50%);display:inline-block}
.lg-rect{width:24px;height:13px;border:1.6px solid #141413;border-radius:3px;background:#fff;display:inline-block}

/* L-shaped dark panels */
.lsvg{position:absolute;left:0;top:0}
.onDark{color:#fff}
.dk2{background:#262624;border-radius:14px}
"""

ICONS = {
 "book": '<path d="M2 4h6a4 4 0 0 1 4 4v13a3 3 0 0 0-3-3H2z"/><path d="M22 4h-6a4 4 0 0 0-4 4v13a3 3 0 0 1 3-3h7z"/>',
 "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
 "code": '<path d="M8 6l-6 6 6 6"/><path d="M16 6l6 6-6 6"/>',
 "bulb": '<path d="M9 18h6"/><path d="M10 22h4"/><path d="M12 2a7 7 0 0 0-4 12.7V17h8v-2.3A7 7 0 0 0 12 2z"/>',
 "alert": '<circle cx="12" cy="12" r="10"/><path d="M12 7.5v5.5"/><path d="M12 16.5h.01"/>',
 "lock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
 "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
 "clock": '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
 "pointer": '<path d="M4 4l7 16 2.2-6.8L20 11z"/>',
 "layers": '<path d="M12 2l10 5-10 5L2 7z"/><path d="M2 12l10 5 10-5"/><path d="M2 17l10 5 10-5"/>',
 "db": '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v6c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 11v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/>',
 "doc": '<path d="M6 2h9l5 5v15H6z"/><path d="M14 2v6h6"/><path d="M9 13h6"/><path d="M9 17h6"/>',
 "target": '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
 "search": '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.5-4.5"/>',
 "pencil": '<path d="M16 3l5 5L8 21H3v-5z"/>',
 "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><circle cx="17" cy="9" r="2.8"/><path d="M16 14.2a5.5 5.5 0 0 1 6 5.8"/>',
 "shield": '<path d="M12 2l8 3v6c0 5-3.4 9.3-8 11-4.6-1.7-8-6-8-11V5z"/>',
 "grid": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18"/><path d="M3 15h18"/><path d="M12 9v12"/>',
 "flow": '<rect x="3" y="3" width="7" height="5" rx="1"/><rect x="14" y="16" width="7" height="5" rx="1"/><path d="M6.5 8v4.5h11V16"/>',
 "msg": '<path d="M21 12a8 8 0 0 1-11.8 7L3 21l2-6.2A8 8 0 1 1 21 12z"/>',
 "image": '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M21 16l-5-5-9 9"/>',
 "calc": '<rect x="5" y="2" width="14" height="20" rx="2"/><path d="M8 6h8"/><path d="M8 11h.01M12 11h.01M16 11h.01M8 15h.01M12 15h.01M16 15h.01M8 19h.01M12 19h.01M16 19h.01"/>',
 "help": '<circle cx="12" cy="12" r="10"/><path d="M9.2 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3"/><path d="M12 17h.01"/>',
 "scissors": '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M8.1 8.1L20 20"/><path d="M8.1 15.9L20 4"/>',
 "minimize": '<path d="M4 14h6v6"/><path d="M20 10h-6V4"/><path d="M14 10l7-7"/><path d="M3 21l7-7"/>',
 "equal": '<path d="M5 9h14"/><path d="M5 15h14"/>',
 "zap": '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
}

def icon(name, color=ORANGE, sw=2.2, size=None):
    s = f' width="{size}" height="{size}"' if size else ''
    return (f'<svg viewBox="0 0 24 24"{s} fill="none" stroke="{color}" stroke-width="{sw}" '
            f'stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>')

def tag(kind):
    m = {
        "concept": ('', 'book', 'مفهوم'),
        "life": ('', 'user', 'مثال من الحياة'),
        "tech": ('dark', 'code', 'مثال تقني'),
        "tip": ('dark', 'bulb', 'نصيحة'),
        "warn": ('warn', 'alert', 'تنبيه'),
        "practice": ('dark', 'pencil', 'جرّب بنفسك'),
    }
    cls, ic, label = m[kind]
    return f'<span class="tag {cls}">{icon(ic)}{label}</span>'

def header():
    return ('<div class="hdr"><span class="t">أكاديمية رمـز / أتمتة الأعمال من الصفر</span>'
            '<img src="img/logo.png"></div>')

def footer(section, num, key=None):
    k = ''
    if key:
        k = f'<div class="keypill"><span>مفتاح الموضوع {key[0]}</span><span class="l">{key[1]}</span></div>'
    return f'<div class="ftr"><span>{section}</span>{k}<span class="num">{num:02d}</span></div>'

def eyebrow(idx, name, en=None):
    e = f'<span class="en">{en}</span>' if en else ''
    return (f'<div class="eyebrow"><span class="pill"><b>{idx:02d}</b> من 05</span>'
            f'<span class="name">{name}</span>{e}</div>')

def eyebrow_dot(name):
    return f'<div class="eyebrow"><span class="dot"></span><span class="name">{name}</span></div>'

def concept(term, en, definition):
    return (f'<div class="concept"><div class="term">{term}<small class="ltr" style="text-align:right">{en}</small></div>'
            f'<div class="def">{definition}</div></div>')

def page(content, section=None, num=None, key=None, hdr=True, extra_cls=''):
    h = header() if hdr else ''
    f = footer(section, num, key) if section else ''
    return f'<section class="page {extra_cls}">{h}{content}{f}</section>'

# ---------- L-shaped dark panel path ----------
def lshape_path(x, y, w, h, nw, nh, r):
    xn = x + w - nw
    return (f"M{x+r},{y} H{xn-r} A{r},{r} 0 0 1 {xn},{y+r} V{y+nh-r} "
            f"A{r},{r} 0 0 0 {xn+r},{y+nh} H{x+w-r} A{r},{r} 0 0 1 {x+w},{y+nh+r} "
            f"V{y+h-r} A{r},{r} 0 0 1 {x+w-r},{y+h} H{x+r} A{r},{r} 0 0 1 {x},{y+h-r} "
            f"V{y+r} A{r},{r} 0 0 1 {x+r},{y} Z")

def lshape_svg(x, y, w, h, nw, nh, r=44):
    return (f'<svg class="lsvg" width="794" height="1123" viewBox="0 0 794 1123">'
            f'<defs><linearGradient id="lg{x}{y}{nw}" x1="0" y1="0" x2="1" y2="1">'
            f'<stop offset="0" stop-color="#252523"/><stop offset="1" stop-color="#121211"/></linearGradient></defs>'
            f'<path d="{lshape_path(x,y,w,h,nw,nh,r)}" fill="url(#lg{x}{y}{nw})"/></svg>')

# ---------- dominoes ----------
def dominoes(n=8, k=2, W=1270, H=520, uid="d"):
    """n dominoes, rightmost k orange, last one tilted."""
    out = []
    out.append(f'<svg viewBox="0 0 {W} {H}" width="100%" style="display:block;overflow:visible">')
    out.append(f'''<defs>
<linearGradient id="{uid}g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3b3b38"/><stop offset="1" stop-color="#262624"/></linearGradient>
<linearGradient id="{uid}o" x1="0" y1="0" x2="0.3" y2="1"><stop offset="0" stop-color="#ff8550"/><stop offset="1" stop-color="#ff5a1f"/></linearGradient>
<filter id="{uid}blur" x="-10%" y="-200%" width="120%" height="500%"><feGaussianBlur stdDeviation="9"/></filter>
</defs>''')
    x0, x1 = 40, W - 30
    def base(x):
        t = (x - x0) / (x1 - x0)
        return 300 + 170 * (t ** 1.15)
    line = " ".join(f"{'M' if i==0 else 'L'}{x0 + (x1-x0)*i/40:.1f},{base(x0 + (x1-x0)*i/40):.1f}" for i in range(41))
    out.append(f'<path d="{line}" stroke="#ff5a1f" stroke-width="16" fill="none" opacity=".55" filter="url(#{uid}blur)"/>')
    out.append(f'<path d="{line}" stroke="#ff5a1f" stroke-width="4" fill="none" stroke-linecap="round"/>')
    step = (W - 300) / max(n - 1, 1)
    for i in range(n):
        orange = i >= n - k
        tilt = (i == n - 1) and orange
        w = 112 + i * 3
        h = 205 + i * 15
        x = 55 + i * step
        if orange and not tilt and i > 0:
            x -= 10
        if tilt:
            x += 60
        bottom = base(x + w / 2) - 8
        y = bottom - h
        front = f"url(#{uid}o)" if orange else f"url(#{uid}g)"
        side = "#bd441b" if orange else "#1d1d1b"
        hl = "rgba(255,255,255,.28)" if orange else "rgba(255,255,255,.07)"
        g = []
        g.append(f'<rect x="{x-22:.1f}" y="{y+12:.1f}" width="{w}" height="{h}" rx="26" fill="{side}"/>')
        g.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w}" height="{h}" rx="26" fill="{front}"/>')
        g.append(f'<rect x="{x+18:.1f}" y="{y+18:.1f}" width="{w-36}" height="15" rx="7.5" fill="{hl}"/>')
        body = "".join(g)
        if tilt:
            cx, cy = x + w / 2, bottom
            out.append(f'<g transform="rotate(-17 {cx:.1f} {cy:.1f})">{body}</g>')
        else:
            out.append(body)
    out.append('</svg>')
    return "".join(out)

# ---------- flowchart ----------
def fc_node(kind, x, y, w, text, h=None, extra=''):
    hh = f'height:{h}px;' if h else ''
    return f'<div class="n {kind}" style="left:{x}px;top:{y}px;width:{w}px;{hh}{extra}">{text}</div>'

def fc_arrows(paths, W, H, color=DARK, orange_idx=()):
    out = [f'<svg class="ar" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
           '<defs>'
           f'<marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{color}"/></marker>'
           '<marker id="aho" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#ff5a1f"/></marker>'
           '</defs>']
    for i, pts in enumerate(paths):
        o = i in orange_idx
        d = " ".join(f"{'M' if j==0 else 'L'}{px},{py}" for j, (px, py) in enumerate(pts))
        out.append(f'<path d="{d}" fill="none" stroke="{"#ff5a1f" if o else color}" stroke-width="1.7" '
                   f'stroke-linejoin="round" marker-end="url(#{"aho" if o else "ah"})"/>')
    out.append('</svg>')
    return "".join(out)

def legend():
    return ('<div class="legend">'
            '<span><i class="lg-pill"></i>البداية والنهاية</span>'
            '<span><i class="lg-para"></i>إدخال البيانات</span>'
            '<span><i class="lg-dia"></i>قرار</span>'
            '<span><i class="lg-rect"></i>إجراء</span>'
            '</div>')
