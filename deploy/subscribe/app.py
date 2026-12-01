#!/usr/bin/env python3
"""أكاديمية رمـز — تسجيل الراغبين في رسائل المذكرات وأجزائها والدورات التدريبية، وصفحة إدارة المالك.

A tiny receiver for the site's signup form, plus the owner's admin page. Python standard library only (no pip), listens on
127.0.0.1 only; Caddy forwards to it (see academy-subscribe.caddy.tmpl). Registrations stay on this server, in SQLite.

  python3 app.py serve  --db /var/lib/academy-subscribe/subscribers.db [--port 8740] [--admin-token-file F]
  python3 app.py export --db ... > subscribers.csv     # Excel-ready CSV (UTF-8 with BOM)
  python3 app.py stats  --db ...                      # counts, no personal data
  python3 app.py remove --db ... --phone 05XXXXXXXX    # someone asked to stop: delete them

Admin page (/admin/, /api/admin/*): Caddy asks for the owner's password (basicauth) and then adds a long random token
header; this app answers admin requests only with that token (from systemd's credential «admin-token» or --admin-token-file).
No token configured → no admin page at all.

Stored per person: name, phone (normalised, e.g. +966501234567), interests, the consent text version, the page they
signed up on, and the time. No IP address is stored (it is only held in memory, briefly, to slow down abuse).
"""
import argparse, csv, hmac, io, json, os, re, sqlite3, sys, threading, time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONSENT_VERSION = '2026-12-01'
INTERESTS = {'parts': 'أجزاء المذكرات القادمة', 'memos': 'المذكرات الجديدة', 'courses': 'الدورات التدريبية'}
MAX_BODY = 4096
RATE = (10, 600)           # at most 10 tries per address in 10 minutes
MIN_FILL_SECONDS = 2.5     # a person takes longer than this to fill the form
SITE = 'https://academy.ramz.net.sa'
LOCAL_ORIGIN = re.compile(r'http://(localhost|127\.0\.0\.1)(:\d+)?$')

ARABIC_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')


def norm_phone(raw):
    """Saudi mobiles in any common form → +9665XXXXXXXX; other countries must start with + or 00 (8–15 digits)."""
    s = (raw or '').translate(ARABIC_DIGITS)
    s = re.sub(r'[\s\-().]', '', s)
    if s.startswith('00'):
        s = '+' + s[2:]
    if re.fullmatch(r'(\+?966|0)?5\d{8}', s):
        return '+966' + s[-9:]
    if re.fullmatch(r'\+[1-9]\d{7,14}', s) and not s.startswith('+966'):
        return s
    return None


def norm_name(raw):
    s = re.sub(r'\s+', ' ', (raw or '').strip())
    if not (2 <= len(s) <= 60) or re.search(r'[<>{}\[\]\\/@:;=]|https?|www\.', s, re.I):
        return None
    return s


def db_open(path):
    con = sqlite3.connect(path, timeout=10)
    con.execute('''CREATE TABLE IF NOT EXISTS subscribers (
        phone TEXT PRIMARY KEY, name TEXT NOT NULL, interests TEXT NOT NULL,
        consent_version TEXT NOT NULL, source TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)''')
    # who did what on the admin page (deletions keep only a masked number, so the person is really gone)
    con.execute('CREATE TABLE IF NOT EXISTS admin_log (at TEXT NOT NULL, user TEXT NOT NULL, action TEXT NOT NULL, detail TEXT)')
    con.commit()
    return con


def read_rows(con):
    return [dict(zip(('phone', 'name', 'interests', 'source', 'created_at', 'updated_at'), r)) for r in
            con.execute('SELECT phone,name,interests,source,created_at,updated_at FROM subscribers ORDER BY created_at DESC')]


def mask(phone):
    return phone[:6] + '•••' + phone[-4:] if len(phone) > 10 else '•••'


def log(con, user, action, detail=''):
    con.execute('INSERT INTO admin_log VALUES (?,?,?,?)', (datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'), user, action, detail))
    con.commit()


def safe(v):   # a cell that starts like a formula is shown as text in Excel
    v = str(v)
    return "'" + v if v[:1] in ('=', '+', '-', '@') else v


def export_csv(con):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(['الاسم', 'الجوال', 'واتساب', 'الاهتمامات', 'صفحة التسجيل', 'تاريخ التسجيل (UTC)', 'آخر تحديث (UTC)', 'نسخة الموافقة'])
    for phone, name, ints, ver, src, c, u in con.execute('SELECT phone,name,interests,consent_version,source,created_at,updated_at FROM subscribers ORDER BY created_at'):
        # the phone as text (="...") so Excel keeps the + and every digit; the number is normalised, so this is safe
        w.writerow([safe(name), f'="{phone}"', 'https://wa.me/' + phone.lstrip('+'), '، '.join(INTERESTS.get(i, i) for i in ints.split(',') if i), safe(src), c, u, ver])
    return '﻿' + out.getvalue()


def stats(con):
    total = con.execute('SELECT COUNT(*) FROM subscribers').fetchone()[0]
    week = con.execute("SELECT COUNT(*) FROM subscribers WHERE created_at >= datetime('now','-7 days')").fetchone()[0]
    per = {k: con.execute("SELECT COUNT(*) FROM subscribers WHERE ','||interests||',' LIKE ?", (f'%,{k},%',)).fetchone()[0] for k in INTERESTS}
    return total, week, per


def load_token(path):
    for p in filter(None, [path, os.path.join(os.environ.get('CREDENTIALS_DIRECTORY', ''), 'admin-token') if os.environ.get('CREDENTIALS_DIRECTORY') else None]):
        try:
            t = open(p, encoding='utf-8').read().strip()
            if len(t) >= 32:
                return t
        except OSError:
            pass
    return None


class Limiter:
    def __init__(self):
        self.hits, self.lock = {}, threading.Lock()

    def allow(self, key):
        n, window = RATE
        now = time.monotonic()
        with self.lock:
            hits = [t for t in self.hits.get(key, []) if now - t < window]
            if len(self.hits) > 5000:
                self.hits.clear()
            ok = len(hits) < n
            if ok:
                hits.append(now)
            self.hits[key] = hits
            return ok


def make_handler(db_path, token):
    limiter, lock = Limiter(), threading.Lock()

    class H(BaseHTTPRequestHandler):
        server_version = 'academy-subscribe'
        sys_version = ''

        def log_message(self, fmt, *args):      # no access log: it would hold addresses
            pass

        def send(self, code, data, ctype, extra=()):
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Robots-Tag', 'noindex, nofollow')
            for k, v in extra:
                self.send_header(k, v)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def reply(self, code, body):
            self.send(code, json.dumps(body, ensure_ascii=False).encode(), 'application/json; charset=utf-8')

        def origin_ok(self, required):
            o = self.headers.get('Origin', '')
            if not o:
                return not required
            return o == SITE or bool(LOCAL_ORIGIN.match(o))

        def admin_ok(self):
            return bool(token) and hmac.compare_digest(self.headers.get('X-Academy-Admin', ''), token)

        def who(self):
            u = self.headers.get('X-Academy-User', '')
            return u if re.fullmatch(r'[A-Za-z0-9._-]{1,32}', u) else '؟'

        def body_json(self):
            if not self.headers.get('Content-Type', '').startswith('application/json'):
                return None
            try:
                size = int(self.headers.get('Content-Length') or 0)
                if size <= 0 or size > MAX_BODY:
                    return None
                body = json.loads(self.rfile.read(size))
                return body if isinstance(body, dict) else None
            except Exception:
                return None

        def do_GET(self):
            path = self.path.split('?')[0]
            if path == '/api/health':
                return self.reply(200, {'ok': True})
            if path in ('/admin', '/admin/', '/api/admin/list', '/api/admin/export.csv'):
                if not self.admin_ok():
                    return self.reply(404, {'ok': False})
                if path in ('/admin', '/admin/'):
                    return self.send(200, ADMIN_HTML.encode(), 'text/html; charset=utf-8',
                                     [('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'")])
                con = db_open(db_path)
                try:
                    if path == '/api/admin/list':
                        total, week, per = stats(con)
                        recent = [dict(zip(('at', 'user', 'action', 'detail'), r)) for r in con.execute('SELECT at,user,action,detail FROM admin_log ORDER BY rowid DESC LIMIT 15')]
                        return self.reply(200, {'ok': True, 'who': self.who(), 'total': total, 'week': week, 'per': per, 'labels': INTERESTS, 'rows': read_rows(con), 'log': recent})
                    name = 'academy-subscribers-' + datetime.now(timezone.utc).strftime('%Y%m%d') + '.csv'
                    data = export_csv(con).encode('utf-8')
                    log(con, self.who(), 'export', str(con.execute('SELECT COUNT(*) FROM subscribers').fetchone()[0]))
                    return self.send(200, data, 'text/csv; charset=utf-8', [('Content-Disposition', f'attachment; filename="{name}"')])
                finally:
                    con.close()
            self.reply(404, {'ok': False})

        def do_POST(self):
            path = self.path.split('?')[0]
            if path == '/api/admin/remove':
                if not self.admin_ok():
                    return self.reply(404, {'ok': False})
                if not self.origin_ok(required=True):      # the owner's own page only: no other site can post with his password
                    return self.reply(403, {'ok': False})
                body = self.body_json()
                phone = norm_phone((body or {}).get('phone'))
                if not phone:
                    return self.reply(400, {'ok': False, 'error': 'phone'})
                with lock:
                    con = db_open(db_path)
                    try:
                        n = con.execute('DELETE FROM subscribers WHERE phone=?', (phone,)).rowcount
                        con.commit()
                        if n:
                            log(con, self.who(), 'remove', mask(phone))
                    finally:
                        con.close()
                return self.reply(200, {'ok': True, 'removed': n})
            if path != '/api/subscribe':
                return self.reply(404, {'ok': False})
            if not self.origin_ok(required=False):
                return self.reply(403, {'ok': False, 'error': 'bad_request'})
            ip = (self.headers.get('X-Forwarded-For') or self.client_address[0]).split(',')[0].strip()
            if not limiter.allow(ip):
                return self.reply(429, {'ok': False, 'error': 'too_many'})
            body = self.body_json()
            if body is None:
                return self.reply(400, {'ok': False, 'error': 'bad_request'})
            # bots: a hidden field people never fill, and a form filled faster than a person could
            if body.get('website'):
                return self.reply(200, {'ok': True, 'status': 'new'})
            try:
                if float(body.get('elapsed', 0)) < MIN_FILL_SECONDS:
                    return self.reply(400, {'ok': False, 'error': 'too_fast'})
            except (TypeError, ValueError):
                return self.reply(400, {'ok': False, 'error': 'bad_request'})
            name, phone = norm_name(body.get('name')), norm_phone(body.get('phone'))
            interests = [i for i in INTERESTS if isinstance(body.get('interests'), list) and i in body['interests']]
            if not name:
                return self.reply(400, {'ok': False, 'error': 'name'})
            if not phone:
                return self.reply(400, {'ok': False, 'error': 'phone'})
            if not interests:
                return self.reply(400, {'ok': False, 'error': 'interests'})
            if body.get('consent') is not True:
                return self.reply(400, {'ok': False, 'error': 'consent'})
            source = str(body.get('source') or '')[:80]
            now = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
            with lock:
                con = db_open(db_path)
                try:
                    old = con.execute('SELECT 1 FROM subscribers WHERE phone=?', (phone,)).fetchone()
                    if old:
                        con.execute('UPDATE subscribers SET name=?, interests=?, consent_version=?, source=?, updated_at=? WHERE phone=?',
                                    (name, ','.join(interests), CONSENT_VERSION, source, now, phone))
                    else:
                        con.execute('INSERT INTO subscribers VALUES (?,?,?,?,?,?,?)', (phone, name, ','.join(interests), CONSENT_VERSION, source, now, now))
                    con.commit()
                finally:
                    con.close()
            self.reply(200, {'ok': True, 'status': 'updated' if old else 'new'})

    return H


# ---------------- the owner's admin page (served at /admin/ behind Caddy's password) ----------------
ADMIN_HTML = r'''<!doctype html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow"><title>الإدارة — أكاديمية رمـز</title>
<link rel="icon" type="image/png" href="/assets/brand/icon-512.png"><link rel="stylesheet" href="/assets/fonts/alan-sans.css">
<style>
:root{--paper:#F2EFE8;--ink:#141413;--ink-3:#2E2E2B;--muted:#66625A;--sand:#E5DFD3;--signal:#FF5A1F;--line:rgba(20,20,19,.12)}
*{box-sizing:border-box;margin:0;padding:0}body{font-family:'Alan Sans';background:var(--paper);color:var(--ink);-webkit-font-smoothing:antialiased;font-size:16px;line-height:1.6}
button,input{font:inherit;color:inherit}a{color:inherit;text-decoration:none}:focus-visible{outline:3px solid var(--signal);outline-offset:3px}
.wrap{max-width:980px;margin:0 auto;padding:22px 16px 60px}
.top{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:10px;font-size:20px;font-weight:800}.brand img{width:36px}.brand small{font-size:14px;font-weight:800;color:var(--signal);margin-right:4px}
.acts{display:flex;gap:8px;flex-wrap:wrap}
.btn{display:inline-flex;align-items:center;gap:8px;min-height:44px;padding:10px 18px 12px;border-radius:999px;border:0;cursor:pointer;font-size:15px;font-weight:800;background:var(--ink);color:var(--paper)}
.btn.line{background:transparent;color:var(--ink);box-shadow:inset 0 0 0 2px var(--line)}.btn.sig{background:var(--signal);color:var(--ink)}
.btn svg{color:var(--signal)}.btn.sig svg,.btn.line svg{color:inherit}
.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-top:22px}
.st{background:var(--ink);color:var(--paper);border-radius:22px;padding:16px 18px}.st small{display:block;font-size:13px;font-weight:800;color:rgba(242,239,232,.62)}
.st b{display:block;font-size:34px;font-weight:900;line-height:1.2;direction:ltr;text-align:right}.st.new b{color:var(--signal)}
.ints{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}.ints span{background:var(--sand);border-radius:999px;padding:6px 12px 8px;font-size:14px;font-weight:800}.ints b{color:var(--signal);margin-right:4px}
.search{margin-top:18px}.search input{width:100%;min-height:48px;border:2px solid var(--line);background:#fff;border-radius:16px;padding:10px 14px;font-size:16px;outline:none}.search input:focus{border-color:var(--signal)}
.list{display:grid;gap:8px;margin-top:14px}
.row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:10px 14px;align-items:center;background:#fff;border-radius:20px;padding:14px 16px;box-shadow:inset 0 0 0 1px var(--line)}
.row.is-new{box-shadow:inset 0 0 0 2px var(--signal)}
.who b{font-size:18px;font-weight:800}.who .ph{display:inline-block;direction:ltr;font-weight:800;color:var(--muted);margin-right:8px;font-size:15px}
.tag{display:inline-block;background:var(--signal);color:var(--ink);border-radius:999px;padding:2px 10px 4px;font-size:12px;font-weight:900;margin-right:8px;vertical-align:2px}
.meta{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;font-size:13px;font-weight:700;color:var(--muted)}.meta .c{background:var(--sand);color:var(--ink);border-radius:999px;padding:3px 10px 5px}
.ra{display:flex;gap:6px}.ra .btn{padding:8px 14px 10px;font-size:14px}.ra .del{background:transparent;color:var(--muted);box-shadow:inset 0 0 0 2px var(--line)}
.empty{margin-top:30px;text-align:center;color:var(--muted);font-weight:700}
.msg{margin-top:14px;font-weight:700;color:var(--signal)}.msg:empty{display:none}
.me{align-self:center;font-size:14px;font-weight:800;color:var(--muted)}.me b{color:var(--ink)}
.logw{margin-top:28px}.logw h2{font-size:17px;font-weight:800}.logw ul{list-style:none;margin-top:8px;display:grid;gap:4px}
.logw li{font-size:14px;font-weight:600;color:var(--muted);background:var(--sand);border-radius:12px;padding:8px 12px}.logw li b{color:var(--ink)}.logw bdi{direction:ltr}.logw time{display:block;font-size:13px;font-weight:500;margin-top:2px}
.note{margin-top:26px;font-size:13px;color:var(--muted);font-weight:600;line-height:1.8}
@media(max-width:700px){.stats{grid-template-columns:repeat(2,minmax(0,1fr))}.row{grid-template-columns:minmax(0,1fr)}.ra{justify-content:flex-start}}
</style></head><body><div class="wrap">
<div class="top"><div class="brand"><img src="/assets/brand/ramz-mark-orange.png" alt="">أكاديمية رمـز<small>الإدارة</small></div>
<div class="acts"><span class="me" id="me"></span><button class="btn line" id="reload">تحديث</button><a class="btn sig" id="xl" href="/api/admin/export.csv">حمّل Excel</a></div></div>
<div class="stats"><div class="st"><small>كل المسجّلين</small><b id="sTotal">—</b></div><div class="st new"><small>جدد من آخر زيارة</small><b id="sNew">—</b></div>
<div class="st"><small>آخر 7 أيام</small><b id="sWeek">—</b></div><div class="st"><small>آخر تسجيل</small><b id="sLast" style="font-size:17px;line-height:1.6;direction:rtl">—</b></div></div>
<div class="ints" id="ints"></div>
<div class="search"><input id="q" type="search" placeholder="ابحث بالاسم أو الرقم" aria-label="ابحث بالاسم أو الرقم"></div>
<p class="msg" id="msg" role="status"></p><div class="list" id="list"></div>
<div class="logw" id="logw" hidden><h2>آخر العمليات</h2><ul id="log"></ul></div>
<p class="note">القائمة فيها أسماء وأرقام: لا ترسلها لأحد خارج الفريق. اللي يطلب «إيقاف»: احذفه من هنا. الأوقات بتوقيت الرياض.</p>
</div>
<script>
(function(){
  const $=(s)=>document.querySelector(s), KEY='ramz-academy:admin-last-seen';
  let rows=[],labels={},seen=0; try{seen=+localStorage.getItem(KEY)||0}catch(_){}
  const esc=(s)=>String(s).replace(/[&<>"']/g,(c)=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const t=(s)=>new Date(s.replace(' ','T')+'Z');
  const when=(s)=>t(s).toLocaleString('ar-SA-u-ca-gregory-nu-latn',{timeZone:'Asia/Riyadh',day:'numeric',month:'long',year:'numeric',hour:'numeric',minute:'2-digit'});
  const wa='<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20l1.3-3.9A8 8 0 1 1 8 19z"/></svg>';
  const draw=()=>{const q=$('#q').value.trim().replace(/\s/g,''),list=rows.filter((r)=>!q||r.name.replace(/\s/g,'').includes(q)||r.phone.includes(q.replace(/^0/,'')));
    $('#list').innerHTML=list.length?list.map((r)=>{const isNew=t(r.created_at).getTime()>seen;
      return '<div class="row'+(isNew?' is-new':'')+'"><div class="who"><b>'+esc(r.name)+'</b><span class="ph">'+esc(r.phone)+'</span>'+(isNew?'<span class="tag">جديد</span>':'')+
      '<div class="meta">'+r.interests.split(',').filter(Boolean).map((i)=>'<span class="c">'+esc(labels[i]||i)+'</span>').join('')+'<span>'+esc(when(r.created_at))+'</span>'+(r.updated_at!==r.created_at?'<span>· حدّث بياناته '+esc(when(r.updated_at))+'</span>':'')+'</div></div>'+
      '<div class="ra"><a class="btn" href="https://wa.me/'+esc(r.phone.replace('+',''))+'" target="_blank" rel="noopener">'+wa+'واتساب</a><button class="btn del" data-p="'+esc(r.phone)+'" data-n="'+esc(r.name)+'">حذف</button></div></div>';}).join('')
      :'<p class="empty">'+(rows.length?'ما فيه نتيجة لهذا البحث.':'ما سجّل أحد للحين.')+'</p>';};
  const load=async()=>{$('#msg').textContent='';try{const r=await fetch('/api/admin/list',{cache:'no-store'});if(!r.ok)throw 0;const j=await r.json();
    rows=j.rows;labels=j.labels;$('#sTotal').textContent=j.total;$('#sWeek').textContent=j.week;
    $('#sNew').textContent=rows.filter((r)=>t(r.created_at).getTime()>seen).length;$('#sLast').textContent=rows.length?when(rows[0].created_at):'—';
    $('#ints').innerHTML=Object.keys(labels).map((k)=>'<span>'+esc(labels[k])+'<b>'+(j.per[k]||0)+'</b></span>').join('');draw();
    $('#me').innerHTML='داخل باسم: <b>'+esc(j.who)+'</b>';
    const what={remove:(d)=>'حذف <bdi>'+esc(d)+'</bdi>',export:(d)=>'حمّل Excel ('+esc(d)+' مسجّل)'};
    $('#logw').hidden=!j.log.length;$('#log').innerHTML=j.log.map((l)=>'<li><b>'+esc(l.user)+'</b> · '+(what[l.action]?what[l.action](l.detail):esc(l.action))+'<time>'+esc(when(l.at))+'</time></li>').join('');
    try{localStorage.setItem(KEY,String(Date.now()))}catch(_){}}catch(_){$('#msg').textContent='ما قدرنا نجيب القائمة. حدّث الصفحة.';}};
  $('#q').addEventListener('input',draw);$('#reload').addEventListener('click',load);$('#xl').addEventListener('click',()=>setTimeout(load,1500));
  $('#list').addEventListener('click',async(e)=>{const b=e.target.closest('.del');if(!b)return;
    if(!confirm('تحذف «'+b.dataset.n+'» ('+b.dataset.p+') من القائمة نهائيًا؟'))return;
    const r=await fetch('/api/admin/remove',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({phone:b.dataset.p})});
    $('#msg').textContent=r.ok?'انحذف.':'ما قدرنا نحذفه. جرّب مرة ثانية.';load();});
  load();
})();
</script></body></html>
'''


def cmd_serve(a):
    db_open(a.db).close()
    token = load_token(a.admin_token_file)
    srv = ThreadingHTTPServer(('127.0.0.1', a.port), make_handler(a.db, token))
    print(f'academy-subscribe on 127.0.0.1:{a.port}, db {a.db}, admin page {"on" if token else "off (no token)"}', flush=True)
    srv.serve_forever()


def cmd_export(a):
    sys.stdout.buffer.write(export_csv(db_open(a.db)).encode('utf-8'))


def cmd_stats(a):
    total, week, per = stats(db_open(a.db))
    print(f'المسجّلين: {total} (آخر 7 أيام: {week})')
    for k, label in INTERESTS.items():
        print(f'  {label}: {per[k]}')


def cmd_remove(a):
    phone = norm_phone(a.phone)
    if not phone:
        sys.exit('رقم غير صحيح.')
    con = db_open(a.db)
    n = con.execute('DELETE FROM subscribers WHERE phone=?', (phone,)).rowcount
    con.commit()
    print(f'انحذف {phone}.' if n else f'{phone} مو مسجّل.')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = p.add_subparsers(dest='cmd', required=True)
    for name in ('serve', 'export', 'stats', 'remove'):
        s = sub.add_parser(name)
        s.add_argument('--db', required=True)
        if name == 'serve':
            s.add_argument('--port', type=int, default=8740)
            s.add_argument('--admin-token-file')
        if name == 'remove':
            s.add_argument('--phone', required=True)
    a = p.parse_args()
    {'serve': cmd_serve, 'export': cmd_export, 'stats': cmd_stats, 'remove': cmd_remove}[a.cmd](a)
