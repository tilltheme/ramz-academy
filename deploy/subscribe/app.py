#!/usr/bin/env python3
"""أكاديمية رمـز — تسجيل الراغبين في رسائل المذكرات وأجزائها والدورات التدريبية، وصفحة الإدارة وحسابات الفريق.

A tiny receiver for the site's signup form, plus the team's admin page. Python standard library only (no pip), listens on
127.0.0.1 only; Caddy forwards to it (see academy-subscribe.caddy.tmpl). Registrations stay on this server, in SQLite.

  python3 app.py serve  --db /var/lib/academy-subscribe/subscribers.db [--port 8740] [--admin-token-file F]
  python3 app.py export --db ... > subscribers.csv     # Excel-ready CSV (UTF-8 with BOM)
  python3 app.py stats  --db ...                      # counts, no personal data
  python3 app.py remove --db ... --phone 05XXXXXXXX    # someone asked to stop: delete them
  python3 app.py owner-link  --db ... --name mahdi     # a one-time link for an owner (new, or a forgotten password)
  python3 app.py users       --db ...                  # who can sign in to the admin page
  python3 app.py remove-user --db ... --name NAME      # take someone's access away (owners too; not the last owner)

Admin page (/admin/, /api/admin/*): Caddy adds a long random token header; this app answers admin requests only with that
token (from systemd's credential «admin-token» or --admin-token-file), so the page exists only through the site. No token
configured → no admin page at all. Inside, each person signs in with their own name and password:
- owners (two at most: the owner and the partner) add people with a one-time invite link (24 hours) where the person
  chooses their own password, give a member a new-password link, cancel links, and remove members;
- members see the list, WhatsApp, delete on «إيقاف», and download Excel.
Owners are added or removed beyond that only from the server (owner-link / remove-user), so a stolen password can't
make new owners or lock the owners out. Passwords: PBKDF2-SHA256 (600,000 rounds), never stored or logged as text.
Too many wrong passwords from one address or for one name → a 15-minute pause. Sessions: an HttpOnly, SameSite=Strict
cookie for 7 days; signing out, a new password or removal ends them.

Stored per person: name, phone (normalised, e.g. +966501234567), interests, the consent text version, the page they
signed up on, and the time. No IP address is stored (it is only held in memory, briefly, to slow down abuse).
"""
import argparse, csv, hashlib, hmac, io, json, os, re, secrets, sqlite3, sys, threading, time, unicodedata
from datetime import datetime, timedelta, timezone
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONSENT_VERSION = '2026-12-01'
INTERESTS = {'parts': 'أجزاء المذكرات القادمة', 'memos': 'المذكرات الجديدة', 'courses': 'الدورات التدريبية'}
MAX_BODY = 4096
RATE = (10, 600)           # at most 10 signups per address in 10 minutes
MIN_FILL_SECONDS = 2.5     # a person takes longer than this to fill the form
SITE = 'https://academy.ramz.net.sa'
LOCAL_ORIGIN = re.compile(r'http://(localhost|127\.0\.0\.1)(:\d+)?$')

MAX_OWNERS = 2             # the owner and the partner
PBKDF2_ROUNDS = 600_000
SESSION_DAYS = 7
LINK_HOURS = 24
FAILS = {'ip': (10, 900), 'name': (20, 900), 'code': (10, 900)}   # wrong tries allowed per 15 minutes
USER_RE = re.compile(r'[a-z0-9._-]{3,32}')
CODE_ABC = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'                     # no 0/O, 1/I/L: easy to read and type
SERVER = 'الخادم'                                               # who did it, when it was done on the server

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


def norm_user(raw):
    s = (raw or '').strip().lower() if isinstance(raw, str) else ''
    return s if USER_RE.fullmatch(s) else None


def norm_pw(raw):
    if not isinstance(raw, str):
        return None
    pw = unicodedata.normalize('NFC', raw)
    return pw if 12 <= len(pw) <= 128 else None


def norm_code(raw):
    s = re.sub(r'[^A-Za-z0-9]', '', raw if isinstance(raw, str) else '').upper()
    return s if len(s) == 20 and all(c in CODE_ABC for c in s) else None


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def hash_pw(pw, salt=None, rounds=PBKDF2_ROUNDS):
    salt = salt or secrets.token_bytes(16)
    return f'pbkdf2_sha256${rounds}${salt.hex()}$' + hashlib.pbkdf2_hmac('sha256', pw.encode('utf-8'), salt, rounds).hex()


def check_pw(pw, stored):
    try:
        algo, rounds, salt, h = stored.split('$')
        return algo == 'pbkdf2_sha256' and hmac.compare_digest(hash_pw(pw, bytes.fromhex(salt), int(rounds)).split('$')[3], h)
    except (ValueError, AttributeError):
        return False


def now_s(delta=timedelta()):
    return (datetime.now(timezone.utc) + delta).strftime('%Y-%m-%d %H:%M:%S')


def db_open(path):
    con = sqlite3.connect(path, timeout=10)
    con.execute('''CREATE TABLE IF NOT EXISTS subscribers (
        phone TEXT PRIMARY KEY, name TEXT NOT NULL, interests TEXT NOT NULL,
        consent_version TEXT NOT NULL, source TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)''')
    # who did what on the admin page (deletions keep only a masked number, so the person is really gone)
    con.execute('CREATE TABLE IF NOT EXISTS admin_log (at TEXT NOT NULL, user TEXT NOT NULL, action TEXT NOT NULL, detail TEXT)')
    # the team: who can sign in, their one-time links (only a hash of the code is kept), and open sessions (hashed too)
    con.execute('''CREATE TABLE IF NOT EXISTS users (name TEXT PRIMARY KEY, role TEXT NOT NULL CHECK (role IN ('owner','member')),
        pw TEXT NOT NULL, created_at TEXT NOT NULL, created_by TEXT)''')
    con.execute('''CREATE TABLE IF NOT EXISTS links (code_hash TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('invite','reset')), created_at TEXT NOT NULL, created_by TEXT, expires_at TEXT NOT NULL)''')
    con.execute('CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL)')
    con.commit()
    return con


def read_rows(con):
    return [dict(zip(('phone', 'name', 'interests', 'source', 'created_at', 'updated_at'), r)) for r in
            con.execute('SELECT phone,name,interests,source,created_at,updated_at FROM subscribers ORDER BY created_at DESC')]


def mask(phone):
    return phone[:6] + '•••' + phone[-4:] if len(phone) > 10 else '•••'


def log(con, user, action, detail=''):
    con.execute('INSERT INTO admin_log VALUES (?,?,?,?)', (now_s(), user, action, detail))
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


# ---------------- the team ----------------
def tidy(con):
    con.execute('DELETE FROM links WHERE expires_at <= ?', (now_s(),))
    con.execute('DELETE FROM sessions WHERE expires_at <= ?', (now_s(),))
    con.commit()


def owner_count(con, besides=''):
    """owners, plus open invites to become one (a person's own pending link left out: a new link replaces it)"""
    tidy(con)
    return (con.execute("SELECT COUNT(*) FROM users WHERE role='owner'").fetchone()[0] +
            con.execute("SELECT COUNT(*) FROM links WHERE role='owner' AND kind='invite' AND name<>?", (besides,)).fetchone()[0])


def make_link(con, name, role, kind, by):
    con.execute('DELETE FROM links WHERE name=?', (name,))           # one open link per person: a new one replaces the old
    code = ''.join(secrets.choice(CODE_ABC) for _ in range(20))       # ~99 bits, one use, 24 hours, wrong tries limited
    con.execute('INSERT INTO links VALUES (?,?,?,?,?,?,?)', (sha(code), name, role, kind, now_s(), by, now_s(timedelta(hours=LINK_HOURS))))
    con.commit()
    return f'{SITE}/admin/#join=' + '-'.join(code[i:i + 5] for i in range(0, 20, 5))


def team(con):
    tidy(con)
    users = [dict(zip(('name', 'role', 'created_at', 'created_by'), r)) for r in
             con.execute("SELECT name,role,created_at,created_by FROM users ORDER BY role='member', created_at")]
    links = [dict(zip(('name', 'role', 'kind', 'created_at', 'created_by', 'expires_at'), r)) for r in
             con.execute('SELECT name,role,kind,created_at,created_by,expires_at FROM links ORDER BY created_at')]
    return users, links


def end_sessions(con, name):
    con.execute('DELETE FROM sessions WHERE name=?', (name,))
    con.commit()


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


class Fails:
    """wrong passwords / codes, in memory only: too many in 15 minutes → a pause"""
    def __init__(self):
        self.d, self.lock = {}, threading.Lock()

    def blocked(self, kind, key):
        n, window = FAILS[kind]
        now = time.monotonic()
        with self.lock:
            hits = [t for t in self.d.get((kind, key), []) if now - t < window]
            self.d[(kind, key)] = hits
            return len(hits) >= n

    def add(self, kind, key):
        with self.lock:
            if len(self.d) > 5000:
                self.d.clear()
            self.d.setdefault((kind, key), []).append(time.monotonic())


def make_handler(db_path, token):
    limiter, fails, lock = Limiter(), Fails(), threading.Lock()
    dummy = hash_pw(secrets.token_hex(8))          # a wrong name costs the same time as a wrong password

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

        def reply(self, code, body, extra=()):
            self.send(code, json.dumps(body, ensure_ascii=False).encode(), 'application/json; charset=utf-8', extra)

        def origin_ok(self, required):
            o = self.headers.get('Origin', '')
            if not o:
                return not required
            return o == SITE or bool(LOCAL_ORIGIN.match(o))

        def admin_ok(self):
            return bool(token) and hmac.compare_digest(self.headers.get('X-Academy-Admin', ''), token)

        def ip(self):
            return (self.headers.get('X-Forwarded-For') or self.client_address[0]).split(',')[0].strip()

        # ---- sessions: a random token in a cookie; the database keeps only its hash ----
        def https(self):
            return self.headers.get('X-Forwarded-Proto') == 'https'

        def cookie_name(self):
            return '__Host-academy-admin' if self.https() else 'academy-admin'

        def cookie(self, value, age):
            return ('Set-Cookie', f'{self.cookie_name()}={value}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}' + ('; Secure' if self.https() else ''))

        def session_token(self):
            try:
                c = SimpleCookie(self.headers.get('Cookie', ''))
            except CookieError:
                return None
            m = c.get(self.cookie_name())
            return m.value if m and re.fullmatch(r'[A-Za-z0-9_-]{30,80}', m.value) else None

        def me(self, con):
            t = self.session_token()
            if not t:
                return None
            r = con.execute('SELECT u.name, u.role FROM sessions s JOIN users u ON u.name=s.name WHERE s.token_hash=? AND s.expires_at > ?', (sha(t), now_s())).fetchone()
            return {'name': r[0], 'role': r[1]} if r else None

        def start(self, con, name):
            t = secrets.token_urlsafe(32)
            con.execute('INSERT INTO sessions VALUES (?,?,?,?)', (sha(t), name, now_s(), now_s(timedelta(days=SESSION_DAYS))))
            con.commit()
            return self.cookie(t, SESSION_DAYS * 86400)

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
            if path not in ('/admin', '/admin/', '/api/admin/list', '/api/admin/export.csv', '/api/admin/team') or not self.admin_ok():
                return self.reply(404, {'ok': False})
            if path in ('/admin', '/admin/'):
                return self.send(200, ADMIN_HTML.encode(), 'text/html; charset=utf-8',
                                 [('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'"),
                                  ('Referrer-Policy', 'no-referrer')])
            con = db_open(db_path)
            try:
                me = self.me(con)
                if not me:
                    return self.reply(401, {'ok': False, 'error': 'login'})
                if path == '/api/admin/list':
                    total, week, per = stats(con)
                    recent = [dict(zip(('at', 'user', 'action', 'detail'), r)) for r in con.execute('SELECT at,user,action,detail FROM admin_log ORDER BY rowid DESC LIMIT 15')]
                    return self.reply(200, {'ok': True, 'who': me['name'], 'role': me['role'], 'total': total, 'week': week, 'per': per, 'labels': INTERESTS, 'rows': read_rows(con), 'log': recent})
                if path == '/api/admin/team':
                    if me['role'] != 'owner':
                        return self.reply(403, {'ok': False})
                    users, links = team(con)
                    return self.reply(200, {'ok': True, 'users': users, 'links': links, 'max_owners': MAX_OWNERS, 'owner_room': owner_count(con) < MAX_OWNERS})
                name = 'academy-subscribers-' + datetime.now(timezone.utc).strftime('%Y%m%d') + '.csv'
                data = export_csv(con).encode('utf-8')
                log(con, me['name'], 'export', str(con.execute('SELECT COUNT(*) FROM subscribers').fetchone()[0]))
                return self.send(200, data, 'text/csv; charset=utf-8', [('Content-Disposition', f'attachment; filename="{name}"')])
            finally:
                con.close()

        def do_POST(self):
            path = self.path.split('?')[0]
            if path.startswith('/api/admin/'):
                if not self.admin_ok():
                    return self.reply(404, {'ok': False})
                if not self.origin_ok(required=True):      # the admin page itself only: no other site can post with a session
                    return self.reply(403, {'ok': False})
                body = self.body_json()
                if body is None:
                    return self.reply(400, {'ok': False, 'error': 'bad_request'})
                with lock:
                    con = db_open(db_path)
                    try:
                        return self.admin_post(path[len('/api/admin/'):], body, con)
                    finally:
                        con.close()
            if path != '/api/subscribe':
                return self.reply(404, {'ok': False})
            if not self.origin_ok(required=False):
                return self.reply(403, {'ok': False, 'error': 'bad_request'})
            if not limiter.allow(self.ip()):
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
            now = now_s()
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

        def admin_post(self, act, body, con):
            ip = self.ip()
            # ---- without a session: sign in, and the one-time links ----
            if act == 'login':
                name = norm_user(body.get('name')) or ''
                if fails.blocked('ip', ip) or fails.blocked('name', name):
                    return self.reply(429, {'ok': False, 'error': 'locked'})
                r = con.execute('SELECT pw FROM users WHERE name=?', (name,)).fetchone()
                if not check_pw(str(body.get('password') or ''), r[0] if r else dummy) or not r:
                    fails.add('ip', ip)
                    fails.add('name', name)
                    return self.reply(401, {'ok': False, 'error': 'wrong'})
                return self.reply(200, {'ok': True}, [self.start(con, name)])
            if act == 'logout':
                t = self.session_token()
                if t:
                    con.execute('DELETE FROM sessions WHERE token_hash=?', (sha(t),))
                    con.commit()
                return self.reply(200, {'ok': True}, [self.cookie('', 0)])
            if act in ('link', 'join'):
                if fails.blocked('code', ip):
                    return self.reply(429, {'ok': False, 'error': 'locked'})
                code = norm_code(body.get('code'))
                tidy(con)
                r = con.execute('SELECT name,role,kind FROM links WHERE code_hash=?', (sha(code),)).fetchone() if code else None
                if not r:
                    fails.add('code', ip)
                    return self.reply(404, {'ok': False, 'error': 'link'})
                name, role, kind = r
                if act == 'link':
                    return self.reply(200, {'ok': True, 'name': name, 'role': role, 'kind': kind})
                pw = norm_pw(body.get('password'))
                if not pw or pw.lower() == name:
                    return self.reply(400, {'ok': False, 'error': 'password'})
                exists = con.execute('SELECT role FROM users WHERE name=?', (name,)).fetchone()
                if kind == 'invite' and exists:
                    con.execute('DELETE FROM links WHERE code_hash=?', (sha(code),))
                    con.commit()
                    return self.reply(409, {'ok': False, 'error': 'taken'})
                if kind == 'invite':
                    con.execute('INSERT INTO users VALUES (?,?,?,?,?)', (name, role, hash_pw(pw), now_s(), con.execute(
                        'SELECT created_by FROM links WHERE code_hash=?', (sha(code),)).fetchone()[0]))
                elif exists:
                    con.execute('UPDATE users SET pw=? WHERE name=?', (hash_pw(pw), name))
                else:
                    return self.reply(404, {'ok': False, 'error': 'link'})
                con.execute('DELETE FROM links WHERE code_hash=?', (sha(code),))
                con.commit()
                end_sessions(con, name)                              # a new password ends every old session
                log(con, name, 'join', kind)
                return self.reply(200, {'ok': True}, [self.start(con, name)])
            # ---- signed in ----
            me = self.me(con)
            if not me:
                return self.reply(401, {'ok': False, 'error': 'login'})
            if act == 'remove':
                phone = norm_phone(body.get('phone'))
                if not phone:
                    return self.reply(400, {'ok': False, 'error': 'phone'})
                n = con.execute('DELETE FROM subscribers WHERE phone=?', (phone,)).rowcount
                con.commit()
                if n:
                    log(con, me['name'], 'remove', mask(phone))
                return self.reply(200, {'ok': True, 'removed': n})
            if act == 'password':
                if fails.blocked('name', me['name']):
                    return self.reply(429, {'ok': False, 'error': 'locked'})
                cur = con.execute('SELECT pw FROM users WHERE name=?', (me['name'],)).fetchone()[0]
                if not check_pw(str(body.get('current') or ''), cur):
                    fails.add('name', me['name'])
                    return self.reply(401, {'ok': False, 'error': 'wrong'})
                pw = norm_pw(body.get('password'))
                if not pw or pw.lower() == me['name']:
                    return self.reply(400, {'ok': False, 'error': 'password'})
                con.execute('UPDATE users SET pw=? WHERE name=?', (hash_pw(pw), me['name']))
                con.commit()
                end_sessions(con, me['name'])                        # sign out everywhere else, stay signed in here
                log(con, me['name'], 'password')
                return self.reply(200, {'ok': True}, [self.start(con, me['name'])])
            # ---- owners only ----
            if me['role'] != 'owner':
                return self.reply(403, {'ok': False, 'error': 'owner'})
            name = norm_user(body.get('name'))
            if not name:
                return self.reply(400, {'ok': False, 'error': 'name'})
            target = con.execute('SELECT role FROM users WHERE name=?', (name,)).fetchone()
            if act == 'invite':
                role = body.get('role') if body.get('role') in ('owner', 'member') else None
                if not role:
                    return self.reply(400, {'ok': False, 'error': 'role'})
                if target:
                    return self.reply(409, {'ok': False, 'error': 'taken'})
                if role == 'owner' and owner_count(con, besides=name) >= MAX_OWNERS:
                    return self.reply(409, {'ok': False, 'error': 'owners_full'})
                link = make_link(con, name, role, 'invite', me['name'])
                log(con, me['name'], 'invite', f'{name}:{role}')
                return self.reply(200, {'ok': True, 'link': link, 'name': name, 'kind': 'invite'})
            if act == 'cancel':
                n = con.execute('DELETE FROM links WHERE name=?', (name,)).rowcount
                con.commit()
                if n:
                    log(con, me['name'], 'cancel', name)
                return self.reply(200, {'ok': True})
            if not target:
                return self.reply(404, {'ok': False, 'error': 'name'})
            if target[0] == 'owner':                                 # owners: only from the server
                return self.reply(403, {'ok': False, 'error': 'is_owner'})
            if act == 'reset':
                link = make_link(con, name, 'member', 'reset', me['name'])
                log(con, me['name'], 'reset', name)
                return self.reply(200, {'ok': True, 'link': link, 'name': name, 'kind': 'reset'})
            if act == 'remove-user':
                con.execute('DELETE FROM users WHERE name=?', (name,))
                con.execute('DELETE FROM links WHERE name=?', (name,))
                con.commit()
                end_sessions(con, name)
                log(con, me['name'], 'remove-user', name)
                return self.reply(200, {'ok': True})
            return self.reply(404, {'ok': False})

    return H


# ---------------- the admin page (served at /admin/ through Caddy, which adds the token) ----------------
ADMIN_HTML = r'''<!doctype html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow"><title>الإدارة — أكاديمية رمـز</title>
<link rel="icon" type="image/png" href="/assets/brand/icon-512.png"><link rel="stylesheet" href="/assets/fonts/alan-sans.css">
<style>
:root{--paper:#F2EFE8;--ink:#141413;--ink-3:#2E2E2B;--muted:#66625A;--sand:#E5DFD3;--signal:#FF5A1F;--line:rgba(20,20,19,.12)}
*{box-sizing:border-box;margin:0;padding:0}body{font-family:'Alan Sans';background:var(--paper);color:var(--ink);-webkit-font-smoothing:antialiased;font-size:16px;line-height:1.6}
[hidden]{display:none!important}
button,input{font:inherit;color:inherit}a{color:inherit;text-decoration:none}:focus-visible{outline:3px solid var(--signal);outline-offset:3px}
.wrap{max-width:980px;margin:0 auto;padding:22px 16px 60px}
.top{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:10px;font-size:20px;font-weight:800}.brand img{width:36px}.brand small{font-size:14px;font-weight:800;color:var(--signal);margin-right:4px}
.acts{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:44px;padding:10px 18px 12px;border-radius:999px;border:0;cursor:pointer;font-size:15px;font-weight:800;background:var(--ink);color:var(--paper)}
.btn.line{background:transparent;color:var(--ink);box-shadow:inset 0 0 0 2px var(--line)}.btn.sig{background:var(--signal);color:var(--ink)}
.btn.wide{width:100%;font-size:17px;min-height:52px}.btn[disabled]{opacity:.55;cursor:default}
.btn svg{color:var(--signal)}.btn.sig svg,.btn.line svg{color:inherit}
.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-top:22px}
.st{background:var(--ink);color:var(--paper);border-radius:22px;padding:16px 18px}.st small{display:block;font-size:13px;font-weight:800;color:rgba(242,239,232,.62)}
.st b{display:block;font-size:34px;font-weight:900;line-height:1.2;direction:ltr;text-align:right}.st.new b{color:var(--signal)}
.ints{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}.ints span{background:var(--sand);border-radius:999px;padding:6px 12px 8px;font-size:14px;font-weight:800}.ints b{color:var(--signal);margin-right:4px}
.search{margin-top:18px}input.f,.search input{width:100%;min-height:48px;border:2px solid var(--line);background:#fff;border-radius:16px;padding:10px 14px;font-size:16px;outline:none}
input.f:focus,.search input:focus{border-color:var(--signal)}input.f[dir=ltr]{text-align:left}input.f[readonly]{background:var(--sand);border-color:transparent;font-weight:800}
.list{display:grid;gap:8px;margin-top:14px}
.row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:10px 14px;align-items:center;background:#fff;border-radius:20px;padding:14px 16px;box-shadow:inset 0 0 0 1px var(--line)}
.row.is-new{box-shadow:inset 0 0 0 2px var(--signal)}
.who b{font-size:18px;font-weight:800}.who .ph{display:inline-block;direction:ltr;font-weight:800;color:var(--muted);margin-right:8px;font-size:15px}
.tag{display:inline-block;background:var(--signal);color:var(--ink);border-radius:999px;padding:2px 10px 4px;font-size:12px;font-weight:900;margin-right:8px;vertical-align:2px}
.tag.soft{background:var(--sand)}
.meta{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;font-size:13px;font-weight:700;color:var(--muted)}.meta .c{background:var(--sand);color:var(--ink);border-radius:999px;padding:3px 10px 5px}
.ra{display:flex;gap:6px;flex-wrap:wrap}.ra .btn{padding:8px 14px 10px;font-size:14px}.ra .del,.ra .quiet{background:transparent;color:var(--muted);box-shadow:inset 0 0 0 2px var(--line)}
.empty{margin-top:30px;text-align:center;color:var(--muted);font-weight:700}
.msg{margin-top:14px;font-weight:700;color:var(--signal)}.msg:empty{display:none}
.me{align-self:center;font-size:14px;font-weight:800;color:var(--muted)}.me b{color:var(--ink)}
h2.sec{font-size:22px;font-weight:800;margin-top:40px}p.sub{font-size:15px;font-weight:600;color:var(--muted);margin-top:4px}
.logw{margin-top:28px}.logw h2{font-size:17px;font-weight:800}.logw ul{list-style:none;margin-top:8px;display:grid;gap:4px}
.logw li{font-size:14px;font-weight:600;color:var(--muted);background:var(--sand);border-radius:12px;padding:8px 12px}.logw li b{color:var(--ink)}.logw bdi{direction:ltr}.logw time{display:block;font-size:13px;font-weight:500;margin-top:2px}
.note{margin-top:26px;font-size:13px;color:var(--muted);font-weight:600;line-height:1.8}
/* sign in / choose a password */
.auth{display:grid;place-items:center;min-height:calc(100vh - 120px);padding:24px 0}
.card{width:100%;max-width:440px;background:var(--ink);color:var(--paper);border-radius:34px;padding:30px 26px 28px;display:grid;gap:14px}
.card h1{font-size:28px;font-weight:800;line-height:1.3}.card h1 .hl{color:var(--signal)}.card p.sub{color:rgba(242,239,232,.62);margin-top:-6px}
.card label{display:grid;gap:6px;font-size:14px;font-weight:800;color:rgba(242,239,232,.62)}
.card input.f{border-color:transparent;color:var(--ink)}.card input.f[readonly]{background:var(--ink-3);color:var(--paper)}
.card .rule{font-size:13px;font-weight:600;color:rgba(242,239,232,.62)}
.err{font-size:14px;font-weight:800;color:var(--signal)}.err:empty{display:none}
.card .hint{font-size:13px;font-weight:600;color:rgba(242,239,232,.62);line-height:1.8}
.lnk{background:none;border:0;cursor:pointer;color:var(--paper);font-weight:800;text-decoration:underline;text-underline-offset:4px;min-height:44px;padding:0 2px}
/* the team (owners) */
.tlist{display:grid;gap:8px;margin-top:14px}
.mrow{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:10px 14px;align-items:center;background:#fff;border-radius:20px;padding:14px 16px;box-shadow:inset 0 0 0 1px var(--line)}
.mrow.wait{background:transparent;box-shadow:inset 0 0 0 2px var(--line)}
.mrow .nm{font-size:17px;font-weight:800;direction:ltr;unicode-bidi:isolate}
.inv{margin-top:14px;background:var(--sand);border-radius:24px;padding:18px 16px;display:grid;gap:12px}
.inv h3{font-size:17px;font-weight:800}.inv label.l{display:grid;gap:6px;font-size:14px;font-weight:800;color:var(--muted)}
.roles{display:grid;gap:8px}.roles label{display:flex;gap:10px;align-items:flex-start;background:#fff;border-radius:16px;padding:12px 14px;font-size:15px;font-weight:700;cursor:pointer;box-shadow:inset 0 0 0 2px transparent}
.roles label:has(input:checked){box-shadow:inset 0 0 0 2px var(--signal)}.roles label.off{opacity:.55;cursor:default}
.roles input{accent-color:var(--signal);width:20px;height:20px;margin-top:3px;flex:none}.roles small{display:block;font-size:13px;font-weight:600;color:var(--muted)}
.newlink{margin-top:12px;background:var(--ink);color:var(--paper);border-radius:24px;padding:18px 16px;display:grid;gap:10px}
.newlink b{font-size:17px}.newlink code{display:block;font-family:inherit;font-weight:800;font-size:14px;direction:ltr;text-align:left;background:var(--ink-3);border-radius:14px;padding:10px 12px;overflow-wrap:anywhere}
.newlink p{font-size:13px;font-weight:600;color:rgba(242,239,232,.62)}.newlink .ra .btn.line{color:var(--paper);box-shadow:inset 0 0 0 2px rgba(242,239,232,.14)}
details.acct{margin-top:28px;background:var(--sand);border-radius:24px;padding:4px 16px}details.acct summary{cursor:pointer;font-size:17px;font-weight:800;min-height:48px;display:flex;align-items:center}
details.acct form{display:grid;gap:10px;padding:4px 0 16px}details.acct label{display:grid;gap:6px;font-size:14px;font-weight:800;color:var(--muted)}
@media(max-width:700px){.auth{place-items:start center;min-height:0;padding-top:28px}.stats{grid-template-columns:repeat(2,minmax(0,1fr))}.row,.mrow{grid-template-columns:minmax(0,1fr)}.ra{justify-content:flex-start}}
</style></head><body><main class="wrap">
<div class="top"><div class="brand"><img src="/assets/brand/ramz-mark-orange.png" alt="">أكاديمية رمـز<small>الإدارة</small></div>
<div class="acts" id="acts" hidden><span class="me" id="me"></span><button class="btn line" id="reload">تحديث</button><a class="btn sig" id="xl" href="/api/admin/export.csv">حمّل Excel</a><button class="btn line" id="out">خروج</button></div></div>

<section class="auth" id="vLogin" hidden><form class="card" id="fLogin" novalidate>
<h1>دخول <span class="hl">الإدارة</span></h1>
<label>اسم المستخدم<input class="f" id="lName" name="username" autocomplete="username" autocapitalize="off" spellcheck="false" dir="ltr" required></label>
<label>كلمة السر<input class="f" id="lPass" name="password" type="password" autocomplete="current-password" dir="ltr" required></label>
<p class="err" id="lErr" role="alert"></p>
<button class="btn sig wide">دخول</button>
<p class="hint">نسيت كلمة السر؟ اطلب من المالك رابط جديد. <button type="button" class="lnk" id="haveCode">معي رمز دعوة</button></p>
</form></section>

<section class="auth" id="vJoin" hidden><form class="card" id="fJoin" novalidate>
<h1 id="jTitle">اختر كلمة <span class="hl">سرك</span></h1><p class="sub" id="jSub"></p>
<label id="jCodeW" hidden>رمز الدعوة<input class="f" id="jCode" dir="ltr" autocomplete="one-time-code" autocapitalize="characters" spellcheck="false" placeholder="XXXXX-XXXXX-XXXXX-XXXXX"></label>
<label id="jUserW" hidden>اسم المستخدم<input class="f" id="jUser" name="username" autocomplete="username" dir="ltr" readonly></label>
<label id="jP1W" hidden>كلمة السر<input class="f" id="jPass" type="password" autocomplete="new-password" dir="ltr"></label>
<label id="jP2W" hidden>كلمة السر مرة ثانية<input class="f" id="jPass2" type="password" autocomplete="new-password" dir="ltr"></label>
<p class="rule" id="jRule" hidden>12 حرف أو أكثر، ولا تستخدمها في أي مكان ثاني.</p>
<p class="err" id="jErr" role="alert"></p>
<button class="btn sig wide" id="jBtn">تابع</button>
<p class="hint"><button type="button" class="lnk" id="toLogin">عندي حساب: دخول</button></p>
</form></section>

<section id="vMain" hidden>
<div class="stats"><div class="st"><small>كل المسجّلين</small><b id="sTotal">—</b></div><div class="st new"><small>جدد من آخر زيارة</small><b id="sNew">—</b></div>
<div class="st"><small>آخر 7 أيام</small><b id="sWeek">—</b></div><div class="st"><small>آخر تسجيل</small><b id="sLast" style="font-size:17px;line-height:1.6;direction:rtl">—</b></div></div>
<div class="ints" id="ints"></div>
<div class="search"><input id="q" type="search" placeholder="ابحث بالاسم أو الرقم" aria-label="ابحث بالاسم أو الرقم"></div>
<p class="msg" id="msg" role="status"></p><div class="list" id="list"></div>

<section id="team" hidden><h2 class="sec">الفريق</h2><p class="sub">مين يقدر يدخل هذي الصفحة. المالكين (اثنين بالكثير) بس يضيفون ويشيلون.</p>
<div class="tlist" id="tList"></div>
<form class="inv" id="fInv" novalidate><h3>أضف شخص</h3>
<label class="l">اسم المستخدم (حروف إنجليزية وأرقام)<input class="f" id="iName" dir="ltr" autocapitalize="off" autocomplete="off" spellcheck="false"></label>
<div class="roles" role="radiogroup" aria-label="الصلاحية">
<label><input type="radio" name="role" value="member" checked><span>عضو<small>يشوف المسجّلين، يتواصل معهم، يحذف من يطلب «إيقاف»، ويحمّل Excel</small></span></label>
<label id="rOwner"><input type="radio" name="role" value="owner"><span>مالك<small id="rOwnerS">ويضيف أعضاء ويشيلهم. المالكين اثنين بالكثير</small></span></label></div>
<p class="err" id="iErr" role="alert"></p>
<button class="btn">أنشئ رابط دعوة</button></form>
<div class="newlink" id="nl" hidden><b id="nlT"></b><code id="nlL"></code>
<div class="ra"><button class="btn sig" id="nlCopy">انسخ الرابط</button><button class="btn line" id="nlShare" hidden>شارك</button></div>
<p>الرابط لمرة وحدة ويصلح 24 ساعة. أرسله للشخص نفسه بس، وهو يختار كلمة سره. ما يطلع مرة ثانية: إذا ضاع، سوّ رابط جديد.</p></div>
</section>

<details class="acct" id="acct"><summary>غيّر كلمة سرك</summary><form id="fPw" novalidate>
<input type="text" id="pUser" name="username" autocomplete="username" hidden>
<label>كلمة السر الحالية<input class="f" id="pCur" type="password" autocomplete="current-password" dir="ltr"></label>
<label>كلمة السر الجديدة (12 حرف أو أكثر)<input class="f" id="pNew" type="password" autocomplete="new-password" dir="ltr"></label>
<label>الجديدة مرة ثانية<input class="f" id="pNew2" type="password" autocomplete="new-password" dir="ltr"></label>
<p class="err" id="pErr" role="alert"></p><button class="btn">احفظ</button></form></details>

<div class="logw" id="logw" hidden><h2>آخر العمليات</h2><ul id="log"></ul></div>
<p class="note">القائمة فيها أسماء وأرقام: لا ترسلها لأحد خارج الفريق. اللي يطلب «إيقاف»: احذفه من هنا. الأوقات بتوقيت الرياض.</p>
</section>
</main>
<script>
(function(){
  const $=(s)=>document.querySelector(s), KEY='ramz-academy:admin-last-seen';
  let rows=[],labels={},seen=0,me=null,code=''; try{seen=+localStorage.getItem(KEY)||0}catch(_){}
  const esc=(s)=>String(s).replace(/[&<>"']/g,(c)=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const t=(s)=>new Date(s.replace(' ','T')+'Z');
  const when=(s)=>t(s).toLocaleString('ar-SA-u-ca-gregory-nu-latn',{timeZone:'Asia/Riyadh',day:'numeric',month:'long',year:'numeric',hour:'numeric',minute:'2-digit'});
  const ROLE={owner:'مالك',member:'عضو'};
  const post=async(a,b)=>{try{const r=await fetch('/api/admin/'+a,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})});let j={};try{j=await r.json()}catch(_){}return Object.assign({status:r.status},j)}catch(_){return{status:0,error:'net'}}};
  const show=(v)=>{['vLogin','vJoin','vMain'].forEach((id)=>{$('#'+id).hidden=id!==v});$('#acts').hidden=v!=='vMain'};
  const ERR={wrong:'الاسم أو كلمة السر غلط.',locked:'محاولات كثيرة. جرّب بعد ربع ساعة.',net:'ما قدرنا نوصل. تأكد من الإنترنت وجرّب مرة ثانية.',
    password:'كلمة السر لازم 12 حرف أو أكثر، ومو نفس اسم المستخدم.',link:'الرابط انتهى أو انستخدم قبل. اطلب رابط جديد من المالك.',taken:'هذا الاسم موجود من قبل.',
    name:'اسم المستخدم 3–32 حرف إنجليزي أو رقم، بدون مسافات.',owners_full:'فيه مالكين اثنين — الجديد يكون عضو.',is_owner:'المالك ما يتغيّر من هنا.',login:'انتهى الدخول. ادخل مرة ثانية.'};
  const err=(j)=>ERR[j.error]||(j.status===429?ERR.locked:'صار خطأ. جرّب مرة ثانية.');

  // ---- the list ----
  const wa='<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20l1.3-3.9A8 8 0 1 1 8 19z"/></svg>';
  const draw=()=>{const q=$('#q').value.trim().replace(/\s/g,''),list=rows.filter((r)=>!q||r.name.replace(/\s/g,'').includes(q)||r.phone.includes(q.replace(/^0/,'')));
    $('#list').innerHTML=list.length?list.map((r)=>{const isNew=t(r.created_at).getTime()>seen;
      return '<div class="row'+(isNew?' is-new':'')+'"><div class="who"><b>'+esc(r.name)+'</b><span class="ph">'+esc(r.phone)+'</span>'+(isNew?'<span class="tag">جديد</span>':'')+
      '<div class="meta">'+r.interests.split(',').filter(Boolean).map((i)=>'<span class="c">'+esc(labels[i]||i)+'</span>').join('')+'<span>'+esc(when(r.created_at))+'</span>'+(r.updated_at!==r.created_at?'<span>· حدّث بياناته '+esc(when(r.updated_at))+'</span>':'')+'</div></div>'+
      '<div class="ra"><a class="btn" href="https://wa.me/'+esc(r.phone.replace('+',''))+'" target="_blank" rel="noopener">'+wa+'واتساب</a><button class="btn del" data-p="'+esc(r.phone)+'" data-n="'+esc(r.name)+'">حذف</button></div></div>';}).join('')
      :'<p class="empty">'+(rows.length?'ما فيه نتيجة لهذا البحث.':'ما سجّل أحد للحين.')+'</p>';};
  const what={remove:(d)=>'حذف <bdi>'+esc(d)+'</bdi>',export:(d)=>'حمّل Excel ('+esc(d)+' مسجّل)',
    invite:(d)=>{const [n,r]=d.split(':');return 'أنشأ دعوة لـ'+'«<bdi>'+esc(n)+'</bdi>»'+' ('+(ROLE[r]||'')+')'},join:(d)=>d==='reset'?'اختار كلمة سر جديدة':'فعّل حسابه',
    reset:(d)=>'أنشأ رابط كلمة سر جديدة لـ'+'«<bdi>'+esc(d)+'</bdi>»',cancel:(d)=>'ألغى رابط '+'«<bdi>'+esc(d)+'</bdi>»','remove-user':(d)=>'شال '+'«<bdi>'+esc(d)+'</bdi>»'+' من الفريق',
    password:()=>'غيّر كلمة سره','owner-link':(d)=>'رابط مالك لـ'+'«<bdi>'+esc(d)+'</bdi>»'};
  const load=async()=>{$('#msg').textContent='';let r;try{r=await fetch('/api/admin/list',{cache:'no-store'})}catch(_){$('#msg').textContent=ERR.net;return}
    if(r.status===401){me=null;show('vLogin');return}
    try{if(!r.ok)throw 0;const j=await r.json();me={name:j.who,role:j.role};show('vMain');
    rows=j.rows;labels=j.labels;$('#sTotal').textContent=j.total;$('#sWeek').textContent=j.week;
    $('#sNew').textContent=rows.filter((r)=>t(r.created_at).getTime()>seen).length;$('#sLast').textContent=rows.length?when(rows[0].created_at):'—';
    $('#ints').innerHTML=Object.keys(labels).map((k)=>'<span>'+esc(labels[k])+'<b>'+(j.per[k]||0)+'</b></span>').join('');draw();
    $('#me').innerHTML='داخل باسم: <b>'+esc(j.who)+'</b> · '+ROLE[j.role];$('#pUser').value=j.who;
    $('#logw').hidden=!j.log.length;$('#log').innerHTML=j.log.map((l)=>'<li><b>'+esc(l.user)+'</b> · '+(what[l.action]?what[l.action](l.detail||''):esc(l.action))+'<time>'+esc(when(l.at))+'</time></li>').join('');
    $('#team').hidden=j.role!=='owner';if(j.role==='owner')loadTeam();
    try{localStorage.setItem(KEY,String(Date.now()))}catch(_){}}catch(_){$('#msg').textContent='ما قدرنا نجيب القائمة. حدّث الصفحة.';}};
  $('#q').addEventListener('input',draw);$('#reload').addEventListener('click',load);$('#xl').addEventListener('click',()=>setTimeout(load,1500));
  $('#list').addEventListener('click',async(e)=>{const b=e.target.closest('.del');if(!b)return;
    if(!confirm('تحذف «'+b.dataset.n+'» ('+b.dataset.p+') من القائمة نهائيًا؟'))return;
    const j=await post('remove',{phone:b.dataset.p});$('#msg').textContent=j.ok?'انحذف.':'ما قدرنا نحذفه. جرّب مرة ثانية.';load();});

  // ---- sign in / out ----
  $('#fLogin').addEventListener('submit',async(e)=>{e.preventDefault();$('#lErr').textContent='';
    const n=$('#lName').value.trim(),p=$('#lPass').value;if(!n||!p){$('#lErr').textContent='اكتب اسم المستخدم وكلمة السر.';return}
    const j=await post('login',{name:n,password:p});if(j.ok){$('#lPass').value='';load()}else{$('#lErr').textContent=err(j);$('#lPass').select()}});
  $('#out').addEventListener('click',async()=>{await post('logout');me=null;rows=[];$('#list').innerHTML='';$('#lPass').value='';show('vLogin')});

  // ---- a one-time link: choose your password ----
  const joinStep=(s)=>{['jUserW','jP1W','jP2W','jRule'].forEach((id)=>{$('#'+id).hidden=s!=='pw'});$('#jCodeW').hidden=s!=='code';$('#jBtn').textContent=s==='pw'?'احفظ وادخل':'تابع'};
  const openLink=async(c)=>{show('vJoin');$('#jErr').textContent='';$('#jTitle').innerHTML='لحظة…';$('#jSub').textContent='';
    const j=await post('link',{code:c});if(!j.ok){$('#jTitle').innerHTML='الرابط <span class="hl">ما يشتغل</span>';$('#jErr').textContent=err(j);joinStep('code');$('#jCode').value=c;return}
    code=c;$('#jUser').value=j.name;$('#jTitle').innerHTML=j.kind==='reset'?'كلمة سر <span class="hl">جديدة</span>':'أهلًا في <span class="hl">الإدارة</span>';
    $('#jSub').textContent=j.kind==='reset'?'اختر كلمة سر جديدة، والقديمة تنتهي.':'انضافت لك صلاحية «'+ROLE[j.role]+'». اختر كلمة سرك وادخل.';joinStep('pw');$('#jPass').focus()};
  $('#fJoin').addEventListener('submit',async(e)=>{e.preventDefault();$('#jErr').textContent='';
    if(!$('#jCodeW').hidden){const c=$('#jCode').value.trim();if(!c){$('#jErr').textContent='اكتب الرمز.';return}return openLink(c)}
    const p=$('#jPass').value;if(p.length<12){$('#jErr').textContent=ERR.password;return}if(p!==$('#jPass2').value){$('#jErr').textContent='المرتين مو نفس الشي.';return}
    const j=await post('join',{code,password:p});if(j.ok){$('#jPass').value=$('#jPass2').value='';code='';load()}else $('#jErr').textContent=err(j)});
  $('#haveCode').addEventListener('click',()=>{show('vJoin');$('#jTitle').innerHTML='معي <span class="hl">رمز دعوة</span>';$('#jSub').textContent='اكتب الرمز اللي وصلك (20 حرف).';$('#jErr').textContent='';joinStep('code');$('#jCode').focus()});
  $('#toLogin').addEventListener('click',()=>{code='';show('vLogin');$('#lName').focus()});

  // ---- the team (owners) ----
  const loadTeam=async()=>{let j;try{const r=await fetch('/api/admin/team',{cache:'no-store'});if(!r.ok)return;j=await r.json()}catch(_){return}
    const u=j.users.map((x)=>'<div class="mrow"><div><span class="nm">'+esc(x.name)+'</span><span class="tag'+(x.role==='owner'?'':' soft')+'">'+ROLE[x.role]+'</span>'+(x.name===me.name?'<span class="tag soft">أنت</span>':'')+
      '<div class="meta"><span>'+(x.created_by?'أضافه <bdi>'+esc(x.created_by)+'</bdi> · ':'')+esc(when(x.created_at))+'</span></div></div>'+
      (x.role==='member'?'<div class="ra"><button class="btn quiet" data-a="reset" data-n="'+esc(x.name)+'">رابط كلمة سر جديدة</button><button class="btn del" data-a="remove-user" data-n="'+esc(x.name)+'">شيل</button></div>':'')+'</div>').join('');
    const l=j.links.map((x)=>'<div class="mrow wait"><div><span class="nm">'+esc(x.name)+'</span><span class="tag soft">'+(x.kind==='reset'?'رابط كلمة سر':'دعوة '+ROLE[x.role])+' بانتظار</span>'+
      '<div class="meta"><span>ينتهي '+esc(when(x.expires_at))+'</span></div></div><div class="ra"><button class="btn quiet" data-a="cancel" data-n="'+esc(x.name)+'">إلغاء</button></div></div>').join('');
    $('#tList').innerHTML=u+l;const room=j.owner_room,o=$('#rOwner input');o.disabled=!room;$('#rOwner').classList.toggle('off',!room);
    if(!room){$('#rOwnerS').textContent='فيه مالكين اثنين — ما يتضاف ثالث.';if(o.checked)$('#fInv input[value=member]').checked=true}else $('#rOwnerS').textContent='ويضيف أعضاء ويشيلهم. المالكين اثنين بالكثير'};
  const showLink=(j)=>{$('#nl').hidden=false;$('#nlT').innerHTML=(j.kind==='reset'?'رابط كلمة سر جديدة لـ':'رابط الدعوة لـ')+'«<bdi>'+esc(j.name)+'</bdi>»';$('#nlL').textContent=j.link;
    $('#nlShare').hidden=!navigator.share;$('#nlCopy').textContent='انسخ الرابط';$('#nl').scrollIntoView({block:'nearest',behavior:'smooth'})};
  $('#fInv').addEventListener('submit',async(e)=>{e.preventDefault();$('#iErr').textContent='';$('#nl').hidden=true;
    const n=$('#iName').value.trim().toLowerCase(),role=$('#fInv input[name=role]:checked').value;
    if(!/^[a-z0-9._-]{3,32}$/.test(n)){$('#iErr').textContent=ERR.name;return}
    const j=await post('invite',{name:n,role});if(j.ok){$('#iName').value='';showLink(j);loadTeam();load()}else $('#iErr').textContent=err(j)});
  $('#tList').addEventListener('click',async(e)=>{const b=e.target.closest('[data-a]');if(!b)return;const a=b.dataset.a,n=b.dataset.n;
    if(a==='remove-user'&&!confirm('تشيل «'+n+'» من الفريق؟ ما يقدر يدخل بعدها.'))return;
    if(a==='reset'&&!confirm('رابط كلمة سر جديدة لـ«'+n+'»؟ كلمة سره الحالية تبقى لين يستخدم الرابط.'))return;
    const j=await post(a,{name:n});if(j.ok&&j.link)showLink(j);else if(!j.ok)$('#iErr').textContent=err(j);loadTeam();load()});
  $('#nlCopy').addEventListener('click',async()=>{try{await navigator.clipboard.writeText($('#nlL').textContent);$('#nlCopy').textContent='انسخ ✓'}catch(_){const r=document.createRange();r.selectNodeContents($('#nlL'));const s=getSelection();s.removeAllRanges();s.addRange(r)}});
  $('#nlShare').addEventListener('click',()=>{navigator.share({text:'رابط دخولك لإدارة أكاديمية رمـز (لمرة وحدة، 24 ساعة):\n'+$('#nlL').textContent}).catch(()=>{})});

  // ---- my password ----
  $('#fPw').addEventListener('submit',async(e)=>{e.preventDefault();$('#pErr').textContent='';const c=$('#pCur').value,p=$('#pNew').value;
    if(p.length<12){$('#pErr').textContent=ERR.password;return}if(p!==$('#pNew2').value){$('#pErr').textContent='المرتين مو نفس الشي.';return}
    const j=await post('password',{current:c,password:p});if(j.ok){['#pCur','#pNew','#pNew2'].forEach((s)=>$(s).value='');$('#pErr').textContent='انحفظت. وطلعنا من الأجهزة الثانية.';load()}
    else $('#pErr').textContent=j.error==='wrong'?'كلمة السر الحالية غلط.':err(j)});

  // a link opened from WhatsApp: #join=CODE (the code never goes to the server in the address, and leaves the address bar)
  const m=location.hash.match(/^#join=([A-Za-z0-9-]{20,40})$/);
  if(m){history.replaceState(null,'',location.pathname);openLink(m[1])}else load();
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


def cmd_owner_link(a):
    """prints only the link (stdout); messages go to stderr"""
    name = norm_user(a.name)
    if not name:
        sys.exit('اسم المستخدم لازم 3–32 حرف إنجليزي أو رقم، بدون مسافات.')
    con = db_open(a.db)
    u = con.execute('SELECT role FROM users WHERE name=?', (name,)).fetchone()
    if u and u[0] != 'owner':
        sys.exit(f'«{name}» عضو مو مالك. المالك يقدر يعطيه رابط كلمة سر جديدة من صفحة الإدارة.')
    if not u and owner_count(con, besides=name) >= MAX_OWNERS:
        sys.exit(f'فيه {MAX_OWNERS} مالكين (أو دعوة مالك مفتوحة). شيل واحد أول: remove-user --name NAME')
    print(make_link(con, name, 'owner', 'reset' if u else 'invite', SERVER))
    log(con, SERVER, 'owner-link', name)


def cmd_users(a):
    con = db_open(a.db)
    users, links = team(con)
    for x in users:
        print(f"  • {x['name']} — {'مالك' if x['role'] == 'owner' else 'عضو'} (من {x['created_at']} UTC)")
    for x in links:
        print(f"  • {x['name']} — رابط {'دعوة' if x['kind'] == 'invite' else 'كلمة سر'} بانتظار، ينتهي {x['expires_at']} UTC")
    if not users and not links:
        print('  ما فيه أحد للحين.')


def cmd_remove_user(a):
    name = norm_user(a.name)
    con = db_open(a.db)
    u = con.execute('SELECT role FROM users WHERE name=?', (name or '',)).fetchone()
    if not u and not con.execute('SELECT 1 FROM links WHERE name=?', (name or '',)).fetchone():
        sys.exit(f'«{a.name}» مو موجود.')
    if u and u[0] == 'owner' and con.execute("SELECT COUNT(*) FROM users WHERE role='owner'").fetchone()[0] == 1:
        sys.exit(f'«{name}» آخر مالك — ما نشيله وإلا ما يقدر أحد يدير الفريق. سوّ رابط لمالك ثاني أول.')
    con.execute('DELETE FROM users WHERE name=?', (name,))
    con.execute('DELETE FROM links WHERE name=?', (name,))
    con.commit()
    end_sessions(con, name)
    log(con, SERVER, 'remove-user', name)
    print(f'تم. «{name}» ما يقدر يدخل بعد الحين.')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = p.add_subparsers(dest='cmd', required=True)
    for name in ('serve', 'export', 'stats', 'remove', 'owner-link', 'users', 'remove-user'):
        s = sub.add_parser(name)
        s.add_argument('--db', required=True)
        if name == 'serve':
            s.add_argument('--port', type=int, default=8740)
            s.add_argument('--admin-token-file')
        if name == 'remove':
            s.add_argument('--phone', required=True)
        if name in ('owner-link', 'remove-user'):
            s.add_argument('--name', required=True)
    a = p.parse_args()
    {'serve': cmd_serve, 'export': cmd_export, 'stats': cmd_stats, 'remove': cmd_remove,
     'owner-link': cmd_owner_link, 'users': cmd_users, 'remove-user': cmd_remove_user}[a.cmd](a)
