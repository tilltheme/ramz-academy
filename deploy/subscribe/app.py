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
  python3 app.py login       --db ... [--on|--off] [--sender NAME] [--test 05XXXXXXXX --sms-key-file F]   # readers' login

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

Content platform («المحتوى», 21 Dec 2026): a third role, «writer» (كاتب محتوى), sees only this section: upload a memo PDF,
check it against the academy's writing guidelines (guidelines.json beside this file), see the report. The browser reads the
PDF and draws its pages (pdf.js, vendor/); this app only relays each request to Claude with the API key kept on the server
(systemd credential «anthropic-key», or --api-key-file), then stores the report. Owners see every report and approve or send
back; writers see their own. Members (the signup list) don't see it. Raw HTTP to the Messages API (urllib): this service is
standard library only, by design, on a server it shares with Ramz.

Readers' login («دخول», 23 Dec 2026): a reader types their Saudi mobile number, gets a 6-digit code by SMS (Taqnyat,
https://api.taqnyat.sa/v1/messages, Bearer key kept on the server: systemd credential «sms-key» or --sms-key-file) and is
signed in until the browser closes (an HttpOnly session cookie, 24 hours at most; the database keeps only a hash of it). Caddy asks /api/auth/check before every
page of a memo's parts (forward_auth): signed in, or the lock off → the page; otherwise → /login/?next=… The lock is a
setting owners switch on the admin page («الدخول»), off until then. Kept per reader: the number, when they joined and last
signed in. Codes: 5 minutes, 5 tries, one a minute per number, a few an hour and a day per number, a daily cap for the
whole site (the SMS balance). Wrong codes and addresses are counted in memory only.

Courses («الدورات», 23 Dec 2026): the courses and their sessions are public, in the site's assets/courses.json (read from
ACADEMY_SITE_DIR, /srv/academy/site). A person registers for a course (name, mobile, email), then pays; once paid, they sign in
with the same mobile number (the readers' login) and «دوراتي» (/courses/my/) shows their courses with each session's live link
and its recording, which owners add on the admin page («الدورات») and which never sit in the public files. No payment company
yet: registrations stay «pending» and owners mark them paid by hand; ACADEMY_COURSES_TEST=1 (local checks only) turns on the
example courses and a pretend payment page. Kept per registration: course, name, mobile, email, status, amount, times.

Stored per person: name, phone (normalised, e.g. +966501234567), interests, the consent text version, the page they
signed up on, and the time. No IP address is stored (it is only held in memory, briefly, to slow down abuse).
"""
import argparse, csv, hashlib, hmac, io, json, os, re, secrets, sqlite3, sys, threading, time, unicodedata, urllib.error, urllib.parse, urllib.request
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
FAILS = {'ip': (10, 900), 'name': (20, 900), 'code': (10, 900), 'otp': (15, 900)}   # wrong tries allowed per 15 minutes
USER_RE = re.compile(r'[a-z0-9._-]{3,32}')
CODE_ABC = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'                     # no 0/O, 1/I/L: easy to read and type
SERVER = 'الخادم'                                               # who did it, when it was done on the server

ROLES = ('owner', 'member', 'writer')
CONTENT_ROLES = ('owner', 'writer')                             # who sees «المحتوى»
HERE = os.path.dirname(os.path.abspath(__file__))
CONTENT_MAX_BODY = 12 * 1024 * 1024                             # a check: the rules, a prompt and up to 5 page images
API_URL = os.environ.get('ACADEMY_API_URL', 'https://api.anthropic.com/v1/messages')
API_VERSION = '2026-10-21'
MODEL = 'claude-opus-5-5'
ASK_RATE = (120, 3600)                                          # Claude calls per person per hour (a 24-page check ≈ 8)
ASK_AT_ONCE = threading.Semaphore(4)                            # at most 4 calls in flight (~1.5 MB each): the service has little memory
STATIC = {'/admin/pdf.min.js': 'vendor/pdf.min.js', '/admin/pdf.worker.min.js': 'vendor/pdf.worker.min.js'}
STATUSES = ('needs_work', 'ai_ok', 'approved', 'returned')

# readers' login: a code by SMS
READER_HOURS = 24                              # the cookie ends when the browser closes (owner, 23 Dec); the server's limit
OTP_MINUTES = 5
OTP_TRIES = 5
OTP_GAP = 60                                   # seconds between two codes to one number
OTP_PHONE = ((3, 900), (8, 86400))             # codes per number: 3 in 15 minutes, 8 in a day
OTP_IP = (12, 3600)                            # codes asked from one address in an hour (memory only)
OTP_DAY = 300                                  # codes the whole site sends in a day (the SMS balance); a setting can change it
SMS_URL = os.environ.get('ACADEMY_SMS_URL', 'https://api.taqnyat.sa/v1/messages')
SMS_SENDER = 'TheRamzAI'                       # the sender name active in the academy's Taqnyat account (owner, 23 Dec 2026)
# the last line lets Android fill the code in by itself (WebOTP); iPhone reads the code from the text
OTP_TEXT = 'رمز دخولك لأكاديمية رمـز: {code}\nصالح {m} دقائق. لا تعطيه لأحد.\n\n@academy.ramz.net.sa #{code}'
SMS_ERRORS = {2: 'الرصيد صفر', 3: 'الرصيد ما يكفي', 6: 'خدمة الرسائل ما ترد، جرّب بعدين', 13: 'اسم المرسل غير صحيح (حساس لحالة الأحرف)',
              14: 'اسم المرسل غير مفعّل', 15: 'رقم الجوال غير صحيح', 16: 'اسم المرسل ناقص', 17: 'نص الرسالة ناقص', 18: 'الإرسال موقوف من الدعم',
              24: 'اسم المرسل منتهي', 101: 'الإرسال بالـAPI مقفل في حساب تقنيات', 102: 'عنوان الخادم مو مسموح في حساب تقنيات',
              103: 'الدولة مو مسموحة في حساب تقنيات', 104: 'تقنيات ترفض الإرسال عبر وسيط'}
LOCKED_PATH = re.compile(r'/memos/[a-z0-9-]+/part-\d+(/.*)?')

# courses: the public list is the site's own assets/courses.json; what only a paid person sees stays here
SITE_DIR = os.environ.get('ACADEMY_SITE_DIR', '/srv/academy/site')
COURSES_TEST = os.environ.get('ACADEMY_COURSES_TEST') == '1'   # local checks only: example courses + a pretend payment
ENROLL_RATE = (6, 3600)                                         # registrations from one address in an hour
EMAIL_RE = re.compile(r'[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}')
LINK_RE = re.compile(r'https://[^\s<>"\'`]{4,490}')
SLUG_RE = re.compile(r'[a-z0-9-]{2,60}')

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


def norm_text(raw, n):
    s = re.sub(r'\s+', ' ', raw.strip()) if isinstance(raw, str) else ''
    return s[:n]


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
    users_sql = '''CREATE TABLE IF NOT EXISTS users (name TEXT PRIMARY KEY, role TEXT NOT NULL CHECK (role IN ('owner','member','writer')),
        pw TEXT NOT NULL, created_at TEXT NOT NULL, created_by TEXT)'''
    old = con.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
    if old and "'writer'" not in old[0]:          # before the writer role: rebuild the table with the wider check, same rows
        con.executescript('BEGIN; ' + users_sql.replace('users (', 'users_new (', 1) + '; INSERT INTO users_new SELECT * FROM users; '
                          'DROP TABLE users; ALTER TABLE users_new RENAME TO users; COMMIT;')
    con.execute(users_sql)
    # Claude's answers, kept 14 days: the same step of the same file asked again (a retry after a stop) is answered from
    # here, at no cost
    con.execute('CREATE TABLE IF NOT EXISTS ask_cache (key TEXT PRIMARY KEY, text TEXT NOT NULL, at TEXT NOT NULL)')
    con.execute("DELETE FROM ask_cache WHERE at < datetime('now','-14 days')")
    # the content platform: one row per check, with its report (JSON)
    con.execute('''CREATE TABLE IF NOT EXISTS submissions (id TEXT PRIMARY KEY, title TEXT NOT NULL, memo TEXT NOT NULL, part INTEGER NOT NULL,
        pages INTEGER NOT NULL, file TEXT, by TEXT NOT NULL, at TEXT NOT NULL, status TEXT NOT NULL, guidelines TEXT, report TEXT NOT NULL,
        reviewed_by TEXT, reviewed_at TEXT)''')
    con.execute('''CREATE TABLE IF NOT EXISTS links (code_hash TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('invite','reset')), created_at TEXT NOT NULL, created_by TEXT, expires_at TEXT NOT NULL)''')
    con.execute('CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL)')
    # readers' login: who signed in (the number only), the code waiting for each number (hashed), and open sessions (hashed)
    con.execute('CREATE TABLE IF NOT EXISTS readers (phone TEXT PRIMARY KEY, created_at TEXT NOT NULL, last_at TEXT NOT NULL)')
    con.execute('''CREATE TABLE IF NOT EXISTS reader_codes (phone TEXT PRIMARY KEY, code_hash TEXT NOT NULL, sent_at TEXT NOT NULL,
        expires_at TEXT NOT NULL, tries INTEGER NOT NULL DEFAULT 0)''')
    con.execute('CREATE TABLE IF NOT EXISTS reader_sessions (token_hash TEXT PRIMARY KEY, phone TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL)')
    con.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
    # courses: one row per registration (the token that opens its own status page is hashed), and the private links per session
    con.execute('''CREATE TABLE IF NOT EXISTS enrollments (id TEXT PRIMARY KEY, course TEXT NOT NULL, name TEXT NOT NULL, phone TEXT NOT NULL,
        email TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('pending','paid')), amount INTEGER NOT NULL, token_hash TEXT NOT NULL,
        pay_ref TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, paid_at TEXT, paid_by TEXT)''')
    con.execute('''CREATE TABLE IF NOT EXISTS course_links (course TEXT NOT NULL, idx INTEGER NOT NULL, live TEXT NOT NULL DEFAULT '',
        rec TEXT NOT NULL DEFAULT '', PRIMARY KEY (course, idx))''')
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


def load_api_key(path=None):
    for p in filter(None, [path, os.path.join(os.environ['CREDENTIALS_DIRECTORY'], 'anthropic-key') if os.environ.get('CREDENTIALS_DIRECTORY') else None]):
        try:
            k = open(p, encoding='utf-8').read().strip()
            if k.startswith('sk-ant-'):
                return k
        except OSError:
            pass
    return None


def load_sms_key(path=None):
    for p in filter(None, [path, os.path.join(os.environ['CREDENTIALS_DIRECTORY'], 'sms-key') if os.environ.get('CREDENTIALS_DIRECTORY') else None]):
        try:
            k = open(p, encoding='utf-8').read().strip()
            if re.fullmatch(r'[A-Za-z0-9._~+/=-]{16,200}', k):
                return k
        except OSError:
            pass
    return None


def setting(con, key, default=''):
    r = con.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
    return r[0] if r else default


def set_setting(con, key, value):
    con.execute('INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, str(value)))
    con.commit()


def sender_of(con):
    """the Taqnyat sender name: the owner's (23 Dec 2026: «TheRamzAI»), unless one was saved on the admin page"""
    return setting(con, 'sms_sender') or SMS_SENDER


def sms_today(con):
    day, _, n = setting(con, 'sms_day').partition(':')
    return int(n) if day == datetime.now(timezone.utc).strftime('%Y-%m-%d') and n.isdigit() else 0


def sms_count(con):
    set_setting(con, 'sms_day', datetime.now(timezone.utc).strftime('%Y-%m-%d') + ':' + str(sms_today(con) + 1))


def norm_sender(raw):
    s = (raw or '').strip() if isinstance(raw, str) else ''
    return s if re.fullmatch(r'[A-Za-z0-9 ._&-]{2,11}', s) else None


def send_sms(key, sender, phone, text):
    """→ (True, '') or (False, why). Taqnyat: POST /v1/messages, Bearer key, numbers without + or 00.
    Tests set ACADEMY_SMS_OUTBOX: the message is written there instead (one JSON line), nothing is sent."""
    outbox = os.environ.get('ACADEMY_SMS_OUTBOX')
    if outbox:
        with open(outbox, 'a', encoding='utf-8') as f:
            f.write(json.dumps({'to': phone, 'sender': sender, 'text': text}, ensure_ascii=False) + '\n')
        return True, ''
    data = json.dumps({'recipients': [phone.lstrip('+')], 'body': text, 'sender': sender}, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(SMS_URL, data=data, method='POST', headers={
        'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json; charset=UTF-8', 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            j = json.loads(r.read() or b'{}')
        if str(j.get('statusCode', 201)) in ('200', '201') and re.search(r'\d', str(j.get('accepted', '1'))):
            return True, ''
        return False, 'تقنيات ما قبلت الرقم'
    except urllib.error.HTTPError as e:
        try:
            j = json.loads(e.read() or b'{}')
        except Exception:
            j = {}
        if e.code == 401:
            return False, 'مفتاح تقنيات غير صحيح'
        codes = [int(v) for k, v in j.items() if k.lower() in ('code', 'errorcode', 'error_code', 'statuscode') and str(v).isdigit() and int(v) < 200]
        why = next((SMS_ERRORS[c] for c in codes if c in SMS_ERRORS), '')
        return False, why or f'تقنيات ردّت {e.code}: ' + str(j.get('message') or '')[:120]
    except Exception:
        return False, 'ما قدرنا نوصل لتقنيات'


class AskError(Exception):
    pass


_courses = {'mtime': None, 'data': {}}


def load_courses():
    """the site's assets/courses.json (re-read when it changes); {} if it is missing or broken"""
    p = os.path.join(SITE_DIR, 'assets', 'courses.json')
    try:
        m = os.path.getmtime(p)
        if m != _courses['mtime']:
            with open(p, encoding='utf-8') as f:
                d = json.load(f)
            _courses.update(mtime=m, data=d if isinstance(d, dict) else {})
    except (OSError, ValueError):
        _courses.update(mtime=None, data={})
    return _courses['data']


def find_course(slug, open_only=False):
    """a course by its slug. Example courses, and every course while the list is not live, only in local checks"""
    d = load_courses()
    for c in d.get('courses') or []:
        if isinstance(c, dict) and c.get('slug') == slug:
            if not COURSES_TEST and (c.get('example') or (open_only and not d.get('live'))):
                return None
            if open_only and not c.get('open'):
                return None
            return c
    return None


def course_links(con, slug):
    return {r[0]: {'live': r[1], 'rec': r[2]} for r in con.execute('SELECT idx, live, rec FROM course_links WHERE course=?', (slug,))}


def course_view(con, c, private):
    """a course for a page: its sessions, with the live link and recording only for a paid person (or the owners)"""
    links = course_links(con, c['slug']) if private else {}
    return {'slug': c['slug'], 'title': c.get('title', ''), 'where': c.get('where', ''), 'example': bool(c.get('example')),
            'price': c.get('price'), 'seats': c.get('seats'),
            'sessions': [dict({'title': x.get('title', ''), 'start': x.get('start', ''), 'minutes': x.get('minutes')},
                              **(links.get(i, {'live': '', 'rec': ''}) if private else {})) for i, x in enumerate(c.get('sessions') or [])]}


def ask_claude(key, context, prompt, images, effort='high'):
    """one check step: the rules (cached across the steps of one check), the page images, then the step's own instructions"""
    content = [{'type': 'text', 'text': context, 'cache_control': {'type': 'ephemeral'}}]
    content += [{'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg', 'data': b}} for b in images]
    content.append({'type': 'text', 'text': prompt})
    body = {'model': MODEL, 'max_tokens': 32000, 'output_config': {'effort': effort},
            'fallbacks': 'default',                   # a safety decline is retried on the fallback model in the same call
            'messages': [{'role': 'user', 'content': content}]}
    req = urllib.request.Request(API_URL, data=json.dumps(body).encode(), method='POST', headers={
        'content-type': 'application/json', 'x-api-key': key, 'anthropic-version': API_VERSION,
        'anthropic-beta': 'server-side-fallback-2026-07-01'})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            res = json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = ''
        try:
            detail = json.loads(e.read()).get('error', {}).get('message', '')[:300]
        except Exception:
            pass
        print(f'claude api {e.code}: {detail}', file=sys.stderr, flush=True)
        raise AskError({401: 'bad_key', 403: 'bad_key', 413: 'too_big', 429: 'busy', 529: 'busy'}.get(e.code, 'busy' if e.code >= 500 else 'api'))
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        print(f'claude api unreachable: {e}', file=sys.stderr, flush=True)
        raise AskError('unreachable')
    u = res.get('usage') or {}
    cost = (u.get('input_tokens', 0) * 4 + u.get('cache_creation_input_tokens', 0) * 5 + u.get('cache_read_input_tokens', 0) * 0.2
            + u.get('output_tokens', 0) * 20) / 1e6       # dollars at this model's list prices (an estimate if a fallback ran)
    stop = res.get('stop_reason')
    if stop == 'refusal':
        raise AskError('refusal')
    if stop == 'max_tokens':
        raise AskError('too_long')
    return ''.join(b.get('text', '') for b in res.get('content', []) if b.get('type') == 'text'), round(cost, 4)


def sub_row(r, full=False):
    keys = ('id', 'title', 'memo', 'part', 'pages', 'file', 'by', 'at', 'status', 'guidelines', 'report', 'reviewed_by', 'reviewed_at')
    d = dict(zip(keys, r))
    rep = json.loads(d['report'] or '{}')
    d['counts'], d['verdict'] = rep.get('counts', {}), rep.get('verdict')
    if full:
        d['report'] = rep
    else:
        d.pop('report')
    return d


SUB_COLS = 'id,title,memo,part,pages,file,by,at,status,guidelines,report,reviewed_by,reviewed_at'


class Limiter:
    def __init__(self, rate=RATE):
        self.hits, self.lock, self.rate = {}, threading.Lock(), rate

    def allow(self, key):
        n, window = self.rate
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


def make_handler(db_path, token, api_key_file=None, sms_key_file=None):
    limiter, fails, lock, asks = Limiter(), Fails(), threading.Lock(), Limiter(ASK_RATE)
    otp_ip, otp_phone = Limiter(OTP_IP), [Limiter(r) for r in OTP_PHONE]
    enroll_ip = Limiter(ENROLL_RATE)
    jobs, jobs_lock = {}, threading.Lock()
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

        # ---- readers: their own cookie (Lax, so a link from WhatsApp opens the page signed in), until the browser closes ----
        def reader_cookie_name(self):
            return '__Host-academy-reader' if self.https() else 'academy-reader'

        def reader_cookie(self, value, age=None):     # no age: gone when the browser closes
            return ('Set-Cookie', f'{self.reader_cookie_name()}={value}; Path=/; HttpOnly; SameSite=Lax' + (f'; Max-Age={age}' if age is not None else '') + ('; Secure' if self.https() else ''))

        def reader_token(self):
            try:
                c = SimpleCookie(self.headers.get('Cookie', ''))
            except CookieError:
                return None
            m = c.get(self.reader_cookie_name())
            return m.value if m and re.fullmatch(r'[A-Za-z0-9_-]{30,80}', m.value) else None

        def reader(self, con):
            t = self.reader_token()
            if not t:
                return None
            r = con.execute('SELECT phone FROM reader_sessions WHERE token_hash=? AND expires_at > ?', (sha(t), now_s())).fetchone()
            return r[0] if r else None

        def auth_get(self, path):
            con = db_open(db_path)
            try:
                gate = setting(con, 'login_gate') == 'on'
                if path == '/api/auth/check':                         # Caddy, before each page of a memo's parts
                    if not gate or self.reader(con):
                        return self.send(204, b'', 'text/plain')
                    uri = self.headers.get('X-Forwarded-Uri') or '/'
                    nxt = uri if uri.startswith('/') and not uri.startswith('//') else '/'
                    loc = '/login/?next=' + urllib.parse.quote(nxt, safe='/')
                    return self.send(302, b'', 'text/plain', [('Location', loc)])
                phone = self.reader(con)
                return self.reply(200, {'ok': True, 'in': bool(phone), 'phone': mask(phone) if phone else '', 'gate': gate,
                                        'ready': bool(load_sms_key(sms_key_file) and sender_of(con))})
            finally:
                con.close()

        def auth_post(self, act):
            if not self.origin_ok(required=True):
                return self.reply(403, {'ok': False, 'error': 'bad_request'})
            body = self.body_json()
            if body is None:
                return self.reply(400, {'ok': False, 'error': 'bad_request'})
            ip = self.ip()
            if act == 'start':
                phone = norm_phone(body.get('phone'))
                if not phone or not phone.startswith('+9665'):
                    return self.reply(400, {'ok': False, 'error': 'phone'})
                key = load_sms_key(sms_key_file)
                with lock:
                    con = db_open(db_path)
                    try:
                        sender = sender_of(con)
                        if not key or not sender:
                            return self.reply(503, {'ok': False, 'error': 'off'})
                        r = con.execute('SELECT sent_at FROM reader_codes WHERE phone=?', (phone,)).fetchone()
                        if r:
                            left = OTP_GAP - int((datetime.now(timezone.utc) - datetime.strptime(r[0], '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)).total_seconds())
                            if left > 0:
                                return self.reply(429, {'ok': False, 'error': 'wait', 'wait': left})
                        if not otp_ip.allow(ip) or not all(l.allow(phone) for l in otp_phone):
                            return self.reply(429, {'ok': False, 'error': 'limit'})
                        if sms_today(con) >= int(setting(con, 'sms_day_cap', str(OTP_DAY)) or OTP_DAY):
                            return self.reply(503, {'ok': False, 'error': 'busy'})
                        code = f'{secrets.randbelow(10 ** 6):06d}'
                        salt = secrets.token_hex(8)
                        con.execute('INSERT INTO reader_codes VALUES (?,?,?,?,0) ON CONFLICT(phone) DO UPDATE SET code_hash=excluded.code_hash, '
                                    'sent_at=excluded.sent_at, expires_at=excluded.expires_at, tries=0',
                                    (phone, salt + '$' + sha(salt + phone + code), now_s(), now_s(timedelta(minutes=OTP_MINUTES))))
                        sms_count(con)
                    finally:
                        con.close()
                ok, why = send_sms(key, sender, phone, OTP_TEXT.format(code=code, m=OTP_MINUTES))
                if not ok:
                    with lock:
                        con = db_open(db_path)
                        try:
                            set_setting(con, 'sms_last_error', now_s() + ' ' + why)
                            con.execute('DELETE FROM reader_codes WHERE phone=?', (phone,))
                            con.commit()
                        finally:
                            con.close()
                    print('sms failed:', why, flush=True)        # journal: no number, no code
                    return self.reply(502, {'ok': False, 'error': 'send'})
                return self.reply(200, {'ok': True, 'wait': OTP_GAP, 'minutes': OTP_MINUTES})
            if act == 'verify':
                phone = norm_phone(body.get('phone'))
                code = re.sub(r'\D', '', str(body.get('code') or '').translate(ARABIC_DIGITS))
                if not phone or len(code) != 6:
                    return self.reply(400, {'ok': False, 'error': 'code'})
                if fails.blocked('otp', ip) or fails.blocked('otp', phone):
                    return self.reply(429, {'ok': False, 'error': 'locked'})
                with lock:
                    con = db_open(db_path)
                    try:
                        r = con.execute('SELECT code_hash, expires_at, tries FROM reader_codes WHERE phone=?', (phone,)).fetchone()
                        if not r or r[1] < now_s() or r[2] >= OTP_TRIES:
                            if r:
                                con.execute('DELETE FROM reader_codes WHERE phone=?', (phone,))
                                con.commit()
                            return self.reply(400, {'ok': False, 'error': 'expired'})
                        salt, h = r[0].split('$', 1)
                        if not hmac.compare_digest(sha(salt + phone + code), h):
                            fails.add('otp', ip)
                            fails.add('otp', phone)
                            con.execute('UPDATE reader_codes SET tries=tries+1 WHERE phone=?', (phone,))
                            con.commit()
                            return self.reply(400, {'ok': False, 'error': 'code', 'left': max(0, OTP_TRIES - r[2] - 1)})
                        con.execute('DELETE FROM reader_codes WHERE phone=?', (phone,))
                        con.execute('INSERT INTO readers VALUES (?,?,?) ON CONFLICT(phone) DO UPDATE SET last_at=excluded.last_at', (phone, now_s(), now_s()))
                        t = secrets.token_urlsafe(32)
                        con.execute('INSERT INTO reader_sessions VALUES (?,?,?,?)', (sha(t), phone, now_s(), now_s(timedelta(hours=READER_HOURS))))
                        con.execute('DELETE FROM reader_sessions WHERE expires_at < ?', (now_s(),))
                        con.commit()
                    finally:
                        con.close()
                return self.reply(200, {'ok': True}, [self.reader_cookie(t)])
            if act in ('logout', 'delete'):
                with lock:
                    con = db_open(db_path)
                    try:
                        phone = self.reader(con)
                        if act == 'delete' and phone:                 # «احذف حسابي»: the number and every session, gone
                            con.execute('DELETE FROM readers WHERE phone=?', (phone,))
                            con.execute('DELETE FROM reader_sessions WHERE phone=?', (phone,))
                            con.execute('DELETE FROM reader_codes WHERE phone=?', (phone,))
                        else:
                            t = self.reader_token()
                            if t:
                                con.execute('DELETE FROM reader_sessions WHERE token_hash=?', (sha(t),))
                        con.commit()
                    finally:
                        con.close()
                return self.reply(200, {'ok': True}, [self.reader_cookie('', 0)])
            return self.reply(404, {'ok': False})

        # ---- courses: register, the pretend payment (local checks), a registration's status, «دوراتي» ----
        def qs(self):
            return urllib.parse.parse_qs(self.path.split('?', 1)[1] if '?' in self.path else '')

        def enrollment(self, con):
            q = self.qs()
            eid, t = (q.get('e') or [''])[0][:40], (q.get('t') or [''])[0][:80]
            if not eid or not t:
                return None
            r = con.execute('SELECT id, course, status, token_hash FROM enrollments WHERE id=?', (eid,)).fetchone()
            return r if r and hmac.compare_digest(r[3], sha(t)) else None

        def courses_get(self, path):
            con = db_open(db_path)
            try:
                if path == '/api/courses/status':                    # the page after paying: paid yet?
                    r = self.enrollment(con)
                    if not r:
                        return self.reply(404, {'ok': False})
                    c = find_course(r[1]) or {}
                    return self.reply(200, {'ok': True, 'status': r[2], 'course': c.get('title', '')})
                if path == '/api/courses/mine':                      # «دوراتي»: signed in with the number they registered with
                    phone = self.reader(con)
                    if not phone:
                        return self.reply(401, {'ok': False, 'error': 'login'})
                    out = []
                    for (slug,) in con.execute("SELECT DISTINCT course FROM enrollments WHERE phone=? AND status='paid' ORDER BY created_at", (phone,)).fetchall():
                        c = find_course(slug)
                        if c:
                            out.append(course_view(con, c, True))
                    return self.reply(200, {'ok': True, 'phone': mask(phone), 'courses': out})
                if path == '/api/courses/pay/test' and COURSES_TEST:      # local checks only: a pretend card page
                    r = self.enrollment(con)
                    if not r:
                        return self.reply(404, {'ok': False})
                    q = self.qs()
                    back = '/courses/done/?e=' + urllib.parse.quote(r[0]) + '&t=' + urllib.parse.quote(q['t'][0])
                    if (q.get('go') or [''])[0] == '1':
                        con.execute("UPDATE enrollments SET status='paid', pay_ref='test', paid_at=?, paid_by='test' WHERE id=?", (now_s(), r[0]))
                        con.commit()
                        return self.send(303, b'', 'text/plain', [('Location', back)])
                    html = ('<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><title>دفع تجريبي</title>'
                            '<body style="font-family:sans-serif;padding:40px"><h1>دفع تجريبي</h1><p>هذي الصفحة للتجربة على الجهاز فقط.</p>'
                            f'<a id="payNow" href="/api/courses/pay/test?e={urllib.parse.quote(r[0])}&t={urllib.parse.quote(q["t"][0])}&go=1">ادفع</a></body></html>')
                    return self.send(200, html.encode(), 'text/html; charset=utf-8')
                return self.reply(404, {'ok': False})
            finally:
                con.close()

        def courses_post(self, act):
            if act != 'register':
                return self.reply(404, {'ok': False})
            if not self.origin_ok(required=True):
                return self.reply(403, {'ok': False, 'error': 'bad_request'})
            body = self.body_json()
            if body is None:
                return self.reply(400, {'ok': False, 'error': 'bad_request'})
            if body.get('website'):                                  # the field people never fill
                return self.reply(200, {'ok': True, 'pay': 'off'})
            c = find_course(str(body.get('course') or '')[:60], open_only=True)
            if not c:
                return self.reply(404, {'ok': False, 'error': 'course'})
            name, phone = norm_name(body.get('name')), norm_phone(body.get('phone'))
            email = str(body.get('email') or '').strip()[:254]
            if not name:
                return self.reply(400, {'ok': False, 'error': 'name'})
            if not phone or not phone.startswith('+9665'):
                return self.reply(400, {'ok': False, 'error': 'phone'})
            if not EMAIL_RE.fullmatch(email):
                return self.reply(400, {'ok': False, 'error': 'email'})
            if body.get('consent') is not True:
                return self.reply(400, {'ok': False, 'error': 'consent'})
            if not enroll_ip.allow(self.ip()):
                return self.reply(429, {'ok': False, 'error': 'too_many'})
            try:
                amount = int(c.get('price') or 0)
            except (TypeError, ValueError):
                amount = 0
            with lock:
                con = db_open(db_path)
                try:
                    if con.execute("SELECT 1 FROM enrollments WHERE course=? AND phone=? AND status='paid'", (c['slug'], phone)).fetchone():
                        return self.reply(200, {'ok': True, 'already': True})          # registered and paid before: sign in
                    seats = c.get('seats')
                    if isinstance(seats, int) and con.execute("SELECT COUNT(*) FROM enrollments WHERE course=? AND status='paid'", (c['slug'],)).fetchone()[0] >= seats:
                        return self.reply(409, {'ok': False, 'error': 'full'})
                    con.execute("DELETE FROM enrollments WHERE course=? AND phone=? AND status='pending'", (c['slug'], phone))   # one open request each
                    eid, t = secrets.token_urlsafe(9), secrets.token_urlsafe(24)
                    con.execute('INSERT INTO enrollments (id, course, name, phone, email, status, amount, token_hash, created_at) VALUES (?,?,?,?,?,?,?,?,?)',
                                (eid, c['slug'], name, phone, email.lower(), 'pending', amount, sha(t), now_s()))
                    con.commit()
                finally:
                    con.close()
            if COURSES_TEST:
                return self.reply(200, {'ok': True, 'e': eid, 't': t, 'pay': 'test',
                                        'url': '/api/courses/pay/test?e=' + urllib.parse.quote(eid) + '&t=' + urllib.parse.quote(t)})
            return self.reply(200, {'ok': True, 'e': eid, 't': t, 'pay': 'off'})   # no payment company yet: the owners follow up

        def body_json(self, limit=MAX_BODY):
            if not self.headers.get('Content-Type', '').startswith('application/json'):
                return None
            try:
                size = int(self.headers.get('Content-Length') or 0)
                if size <= 0 or size > limit:
                    return None
                body = json.loads(self.rfile.read(size))
                return body if isinstance(body, dict) else None
            except Exception:
                return None

        def do_GET(self):
            path = self.path.split('?')[0]
            if path == '/api/health':
                return self.reply(200, {'ok': True})
            if path in ('/api/auth/me', '/api/auth/check'):
                return self.auth_get(path)
            if path.startswith('/api/courses/'):
                return self.courses_get(path)
            gets = ('/admin', '/admin/', '/api/admin/list', '/api/admin/export.csv', '/api/admin/team', '/api/admin/me', '/api/admin/login', '/api/admin/courses',
                    '/api/admin/content', '/api/admin/content/item', '/api/admin/content/guidelines', '/api/admin/content/job')
            if (path not in gets and path not in STATIC) or not self.admin_ok():
                return self.reply(404, {'ok': False})
            if path in STATIC:                                       # pdf.js, for reading the PDF in the browser
                try:
                    data = open(os.path.join(HERE, STATIC[path]), 'rb').read()
                except OSError:
                    return self.reply(404, {'ok': False})
                return self.send(200, data, 'text/javascript; charset=utf-8')
            if path in ('/admin', '/admin/'):
                return self.send(200, ADMIN_HTML.encode(), 'text/html; charset=utf-8',
                                 [('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'"),
                                  ('Referrer-Policy', 'no-referrer')])
            con = db_open(db_path)
            try:
                me = self.me(con)
                if not me:
                    return self.reply(401, {'ok': False, 'error': 'login'})
                if path == '/api/admin/me':
                    return self.reply(200, {'ok': True, 'who': me['name'], 'role': me['role'], 'ai': bool(load_api_key(api_key_file))})
                if path.startswith('/api/admin/content'):
                    if me['role'] not in CONTENT_ROLES:
                        return self.reply(403, {'ok': False, 'error': 'role'})
                    if path == '/api/admin/content/guidelines':
                        try:
                            return self.send(200, open(os.path.join(HERE, 'guidelines.json'), 'rb').read(), 'application/json; charset=utf-8')
                        except OSError:
                            return self.reply(404, {'ok': False, 'error': 'guidelines'})
                    if path == '/api/admin/content/job':
                        jid = (self.path.split('id=')[1].split('&')[0] if 'id=' in self.path else '')[:32]
                        with jobs_lock:
                            j = dict(jobs.get(jid) or {})
                            if j.get('done'):
                                jobs.pop(jid, None)
                        if not j or j['user'] != me['name']:
                            return self.reply(404, {'ok': False, 'error': 'job'})
                        if not j.get('done'):
                            return self.reply(200, {'ok': True, 'done': False})
                        return self.reply(200, {k: v for k, v in j.items() if k in ('done', 'ok', 'text', 'error', 'cost', 'cached')})
                    mine = '' if me['role'] == 'owner' else ' WHERE by=?'
                    args = () if me['role'] == 'owner' else (me['name'],)
                    if path == '/api/admin/content':
                        rows = [sub_row(r) for r in con.execute(f'SELECT {SUB_COLS} FROM submissions{mine} ORDER BY at DESC LIMIT 200', args)]
                        return self.reply(200, {'ok': True, 'rows': rows})
                    sid = (self.path.split('id=')[1].split('&')[0] if 'id=' in self.path else '')[:32]
                    r = con.execute(f'SELECT {SUB_COLS} FROM submissions WHERE id=?' + (' AND by=?' if mine else ''), (sid,) + args).fetchone()
                    return self.reply(200, {'ok': True, 'item': sub_row(r, True)}) if r else self.reply(404, {'ok': False})
                if me['role'] == 'writer':                           # the signup list and the team are not for writers
                    return self.reply(403, {'ok': False, 'error': 'role'})
                if path == '/api/admin/list':
                    total, week, per = stats(con)
                    recent = [dict(zip(('at', 'user', 'action', 'detail'), r)) for r in con.execute('SELECT at,user,action,detail FROM admin_log ORDER BY rowid DESC LIMIT 15')]
                    return self.reply(200, {'ok': True, 'who': me['name'], 'role': me['role'], 'total': total, 'week': week, 'per': per, 'labels': INTERESTS, 'rows': read_rows(con), 'log': recent})
                if path == '/api/admin/login':                         # readers' login: the lock, the SMS, the numbers
                    if me['role'] != 'owner':
                        return self.reply(403, {'ok': False})
                    return self.reply(200, {'ok': True, 'gate': setting(con, 'login_gate') == 'on', 'sender': sender_of(con),
                                            'key': bool(load_sms_key(sms_key_file)), 'today': sms_today(con),
                                            'cap': int(setting(con, 'sms_day_cap', str(OTP_DAY)) or OTP_DAY), 'error': setting(con, 'sms_last_error'),
                                            'readers': con.execute('SELECT COUNT(*) FROM readers').fetchone()[0],
                                            'week': con.execute("SELECT COUNT(*) FROM readers WHERE created_at > datetime('now','-7 days')").fetchone()[0]})
                if path == '/api/admin/courses':                       # courses (owners): who registered, and each session's links
                    if me['role'] != 'owner':
                        return self.reply(403, {'ok': False})
                    out = []
                    for c in load_courses().get('courses') or []:
                        if not isinstance(c, dict) or not SLUG_RE.fullmatch(str(c.get('slug') or '')):
                            continue
                        v = course_view(con, c, True)
                        v['rows'] = [dict(zip(('id', 'name', 'phone', 'email', 'status', 'amount', 'created_at', 'paid_at', 'paid_by'), r)) for r in con.execute(
                            'SELECT id, name, phone, email, status, amount, created_at, paid_at, paid_by FROM enrollments WHERE course=? ORDER BY created_at DESC', (c['slug'],))]
                        out.append(v)
                    return self.reply(200, {'ok': True, 'live': bool(load_courses().get('live')), 'pay': 'test' if COURSES_TEST else 'off', 'courses': out})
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
            if path.startswith('/api/auth/'):
                return self.auth_post(path[len('/api/auth/'):])
            if path.startswith('/api/courses/'):
                return self.courses_post(path[len('/api/courses/'):])
            if path.startswith('/api/admin/'):
                if not self.admin_ok():
                    return self.reply(404, {'ok': False})
                if not self.origin_ok(required=True):      # the admin page itself only: no other site can post with a session
                    return self.reply(403, {'ok': False})
                body = self.body_json(CONTENT_MAX_BODY if path.startswith('/api/admin/content/') else MAX_BODY)
                if body is None:
                    return self.reply(400, {'ok': False, 'error': 'bad_request'})
                if path == '/api/admin/content/ask':                # minutes long: the database lock is not held while Claude reads
                    return self.content_ask(body)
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

        def content_ask(self, body):
            with lock:
                con = db_open(db_path)
                try:
                    me = self.me(con)
                finally:
                    con.close()
            if not me:
                return self.reply(401, {'ok': False, 'error': 'login'})
            if me['role'] not in CONTENT_ROLES:
                return self.reply(403, {'ok': False, 'error': 'role'})
            key = load_api_key(api_key_file)
            if not key:
                return self.reply(503, {'ok': False, 'error': 'no_key'})
            ctx, prompt, images = body.get('context'), body.get('prompt'), body.get('images') or []
            if not (isinstance(ctx, str) and isinstance(prompt, str) and 0 < len(ctx) < 200_000 and 0 < len(prompt) < 200_000
                    and isinstance(images, list) and len(images) <= 5
                    and all(isinstance(b, str) and 0 < len(b) < 3_000_000 and re.fullmatch(r'[A-Za-z0-9+/=]+', b) for b in images)):
                return self.reply(400, {'ok': False, 'error': 'bad_request'})
            if not asks.allow(me['name']):
                return self.reply(429, {'ok': False, 'error': 'too_many'})
            # a Claude call can take minutes: answer at once with a job id, run it in the background, and the page asks for
            # the result every few seconds. So no proxy or browser timeout on a long request can cut a check halfway.
            effort = body.get('effort') if body.get('effort') in ('low', 'medium', 'high') else 'high'
            jid = secrets.token_hex(12)
            # the same step of the same file: the file's own hash (page images can differ by a few bytes between renders)
            fkey = body.get('file') if isinstance(body.get('file'), str) and re.fullmatch(r'[0-9a-f]{64}', body.get('file')) else None
            ckey = hashlib.sha256('\x00'.join([MODEL, effort, ctx, prompt] + ([fkey, str(len(images))] if fkey else images)).encode()).hexdigest()
            with lock:
                con = db_open(db_path)
                try:
                    hit = con.execute('SELECT text FROM ask_cache WHERE key=?', (ckey,)).fetchone()
                finally:
                    con.close()
            if hit:                                                  # asked before: same answer, no cost
                ans = {'ok': False, 'error': 'too_long'} if hit[0] == '\x00too_long' else {'ok': True, 'text': hit[0]}
                with jobs_lock:
                    jobs[jid] = {'user': me['name'], 't': time.monotonic(), 'done': True, 'cost': 0, 'cached': True, **ans}
                return self.reply(200, {'ok': True, 'job': jid})
            with jobs_lock:
                now = time.monotonic()
                for k in [k for k, j in jobs.items() if now - j['t'] > 1800]:
                    jobs.pop(k, None)
                jobs[jid] = {'user': me['name'], 't': now, 'done': False}

            def run():
                with ASK_AT_ONCE:
                    try:
                        text, cost = ask_claude(key, ctx, prompt, images, effort)
                        out = {'done': True, 'ok': True, 'text': text, 'cost': cost}
                        with lock:
                            con = db_open(db_path)
                            try:
                                con.execute('INSERT OR REPLACE INTO ask_cache VALUES (?,?,?)', (ckey, text, now_s()))
                                con.commit()
                            finally:
                                con.close()
                    except AskError as e:
                        out = {'done': True, 'ok': False, 'error': str(e)}
                        if str(e) == 'too_long':                  # remember it: a retry goes straight to smaller groups
                            with lock:
                                con = db_open(db_path)
                                try:
                                    con.execute('INSERT OR REPLACE INTO ask_cache VALUES (?,?,?)', (ckey, '\x00too_long', now_s()))
                                    con.commit()
                                finally:
                                    con.close()
                    except Exception as e:                         # never leave a job hanging
                        print(f'content job failed: {e!r}', file=sys.stderr, flush=True)
                        out = {'done': True, 'ok': False, 'error': 'api'}
                with jobs_lock:
                    if jid in jobs:
                        jobs[jid].update(out)
            threading.Thread(target=run, daemon=True).start()
            return self.reply(200, {'ok': True, 'job': jid})

        def content_post(self, act, body, con, me):
            if me['role'] not in CONTENT_ROLES:
                return self.reply(403, {'ok': False, 'error': 'role'})
            if act == 'content/save':
                try:
                    memo, part, pages = str(body['memo'])[:80], int(body['part']), int(body['pages'])
                    title, file = norm_text(body.get('title'), 120) or 'مذكرة', norm_text(body.get('file'), 160)
                    report = body['report']
                    assert isinstance(report, dict) and 1 <= part <= 9 and 1 <= pages <= 600
                    rep_s = json.dumps(report, ensure_ascii=False)
                    assert len(rep_s) < 600_000
                except (KeyError, ValueError, TypeError, AssertionError):
                    return self.reply(400, {'ok': False, 'error': 'bad_request'})
                sid = secrets.token_hex(8)
                status = 'ai_ok' if report.get('verdict') == 'approved' else 'needs_work'
                con.execute(f'INSERT INTO submissions ({SUB_COLS}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                            (sid, title, memo, part, pages, file, me['name'], now_s(), status, str(body.get('guidelines') or '')[:20], rep_s, None, None))
                con.commit()
                log(con, me['name'], 'content-check', title)
                return self.reply(200, {'ok': True, 'id': sid, 'status': status})
            sid = str(body.get('id') or '')[:32]
            r = con.execute('SELECT by,title FROM submissions WHERE id=?', (sid,)).fetchone()
            if not r or (me['role'] != 'owner' and r[0] != me['name']):
                return self.reply(404, {'ok': False})
            if act == 'content/status':
                st = body.get('status')
                if me['role'] != 'owner' or st not in ('approved', 'returned'):
                    return self.reply(403, {'ok': False, 'error': 'owner'})
                con.execute('UPDATE submissions SET status=?, reviewed_by=?, reviewed_at=? WHERE id=?', (st, me['name'], now_s(), sid))
                con.commit()
                log(con, me['name'], 'content-' + st, r[1])
                return self.reply(200, {'ok': True, 'status': st})
            if act == 'content/delete':
                con.execute('DELETE FROM submissions WHERE id=?', (sid,))
                con.commit()
                log(con, me['name'], 'content-delete', r[1])
                return self.reply(200, {'ok': True})
            return self.reply(404, {'ok': False})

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
            if act.startswith('content/'):
                return self.content_post(act, body, con, me)
            if me['role'] == 'writer' and act != 'password':          # writers: their password, and the content section only
                return self.reply(403, {'ok': False, 'error': 'role'})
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
            # ---- readers' login (owners): the lock, the sender name, the daily cap, a test message ----
            if act == 'login/gate':
                on = body.get('on') is True
                if on and not (load_sms_key(sms_key_file) and sender_of(con)):
                    return self.reply(400, {'ok': False, 'error': 'not_ready'})       # never lock the memos while no code can be sent
                set_setting(con, 'login_gate', 'on' if on else 'off')
                log(con, me['name'], 'login-gate', 'on' if on else 'off')
                return self.reply(200, {'ok': True})
            if act == 'login/sender':
                sender = norm_sender(body.get('sender'))
                if not sender:
                    return self.reply(400, {'ok': False, 'error': 'sender'})
                set_setting(con, 'sms_sender', sender)
                log(con, me['name'], 'login-sender', sender)
                return self.reply(200, {'ok': True})
            if act == 'login/cap':
                try:
                    cap = int(body.get('cap'))
                except (TypeError, ValueError):
                    cap = 0
                if not 10 <= cap <= 5000:
                    return self.reply(400, {'ok': False, 'error': 'cap'})
                set_setting(con, 'sms_day_cap', cap)
                log(con, me['name'], 'login-cap', str(cap))
                return self.reply(200, {'ok': True})
            # ---- courses (owners): paid by hand (no payment company yet), delete a registration, each session's links ----
            if act in ('courses/paid', 'courses/delete'):
                eid = str(body.get('id') or '')[:40]
                r = con.execute('SELECT course, phone, status FROM enrollments WHERE id=?', (eid,)).fetchone()
                if not r:
                    return self.reply(404, {'ok': False})
                if act == 'courses/paid':
                    con.execute("UPDATE enrollments SET status='paid', paid_at=?, paid_by=? WHERE id=?", (now_s(), me['name'], eid))
                else:
                    con.execute('DELETE FROM enrollments WHERE id=?', (eid,))
                con.commit()
                log(con, me['name'], 'course-' + act.split('/')[1], r[0] + ' ' + mask(r[1]))
                return self.reply(200, {'ok': True})
            if act == 'courses/links':
                slug = str(body.get('course') or '')
                c = next((x for x in load_courses().get('courses') or [] if isinstance(x, dict) and x.get('slug') == slug), None)
                links = body.get('links')
                if not c or not isinstance(links, list) or len(links) != len(c.get('sessions') or []):
                    return self.reply(400, {'ok': False, 'error': 'course'})
                clean = []
                for x in links:
                    x = x if isinstance(x, dict) else {}
                    live, rec = str(x.get('live') or '').strip(), str(x.get('rec') or '').strip()
                    if (live and not LINK_RE.fullmatch(live)) or (rec and not LINK_RE.fullmatch(rec)):
                        return self.reply(400, {'ok': False, 'error': 'link'})
                    clean.append((live, rec))
                for i, (live, rec) in enumerate(clean):
                    con.execute('INSERT INTO course_links VALUES (?,?,?,?) ON CONFLICT(course, idx) DO UPDATE SET live=excluded.live, rec=excluded.rec', (slug, i, live, rec))
                con.commit()
                log(con, me['name'], 'course-links', slug)
                return self.reply(200, {'ok': True})
            if act == 'login/test':
                phone, key, sender = norm_phone(body.get('phone')), load_sms_key(sms_key_file), sender_of(con)
                if not phone or not phone.startswith('+9665'):
                    return self.reply(400, {'ok': False, 'error': 'phone'})
                if not key or not sender:
                    return self.reply(400, {'ok': False, 'error': 'not_ready'})
                ok, why = send_sms(key, sender, phone, 'رسالة تجربة من أكاديمية رمـز: الربط مع تقنيات شغّال.')
                if ok:
                    sms_count(con)
                else:
                    set_setting(con, 'sms_last_error', now_s() + ' ' + why)
                log(con, me['name'], 'login-test', 'ok' if ok else why)
                return self.reply(200 if ok else 502, {'ok': ok, 'error': why})
            name = norm_user(body.get('name'))
            if not name:
                return self.reply(400, {'ok': False, 'error': 'name'})
            target = con.execute('SELECT role FROM users WHERE name=?', (name,)).fetchone()
            if act == 'invite':
                role = body.get('role') if body.get('role') in ROLES else None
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
.ic{width:46px;height:46px;border-radius:50%;border:0;cursor:pointer;display:grid;place-items:center;background:transparent;color:var(--ink);box-shadow:inset 0 0 0 2px var(--line)}
.ic:hover{box-shadow:inset 0 0 0 2px var(--signal)}.ic.spin svg{animation:spin .7s linear}@keyframes spin{to{transform:rotate(-360deg)}}
@media(prefers-reduced-motion:reduce){.ic.spin svg{animation:none}}
/* settings: a panel from the right side */
.scrim{position:fixed;inset:0;background:rgba(20,20,19,.42);z-index:20}
.side{position:fixed;top:0;right:0;bottom:0;width:min(380px,100%);background:var(--paper);z-index:21;padding:20px 18px 28px;overflow-y:auto;display:grid;align-content:start;gap:16px;box-shadow:-12px 0 40px rgba(20,20,19,.18)}
.side .hd{display:flex;align-items:center;justify-content:space-between;gap:10px}.side h2{font-size:22px;font-weight:800}
.side .who2{background:var(--ink);color:var(--paper);border-radius:24px;padding:16px 18px}.side .who2 small{display:block;font-size:13px;font-weight:800;color:rgba(242,239,232,.62)}
.side .who2 b{font-size:20px;font-weight:800;direction:ltr;unicode-bidi:isolate}.side .who2 .tag{vertical-align:3px}
.side .box{background:var(--sand);border-radius:24px;padding:16px}.side .box h3{font-size:17px;font-weight:800;margin-bottom:10px}
.side form{display:grid;gap:10px}.side label{display:grid;gap:6px;font-size:14px;font-weight:800;color:var(--muted)}
.xlrow{display:flex;gap:8px;align-items:center;margin-top:18px}.xlrow .search{flex:1;margin-top:0}
/* the reports, grouped by memo and part */
.mgrp{margin-top:18px;background:var(--sand);border-radius:28px;padding:16px}.mgrp>h3{font-size:20px;font-weight:800;display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center}
.mgrp>h3 small{font-size:14px;font-weight:800;color:var(--signal)}.mgrp>h3 .lv{background:var(--ink);color:var(--paper);border-radius:999px;padding:2px 12px 4px;font-size:12px;font-weight:800}
.pgrp{margin-top:12px}.pgrp h4{font-size:16px;font-weight:800;color:var(--muted);margin-bottom:6px}.pgrp .list{margin-top:0}
.ver{display:inline-block;background:var(--signal);color:var(--ink);border-radius:999px;padding:1px 10px 3px;font-size:13px;font-weight:900;margin-left:10px;vertical-align:2px}
.row .stt{justify-self:start}
.detect{margin-top:12px;background:#fff;border-radius:18px;padding:10px 14px;box-shadow:inset 0 0 0 2px var(--signal);font-weight:700}.detect b{font-weight:800}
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
/* tabs and the content platform */
.tabs{display:flex;gap:6px;margin-top:18px;border-bottom:2px solid var(--line)}.tabs button{background:none;border:0;cursor:pointer;font-size:16px;font-weight:800;color:var(--muted);padding:10px 14px 12px;min-height:44px;border-bottom:3px solid transparent;margin-bottom:-2px}
.tabs button[aria-selected=true]{color:var(--ink);border-color:var(--signal)}
.cup{margin-top:22px;background:var(--ink);color:var(--paper);border-radius:28px;padding:20px 18px;display:grid;gap:12px}
.cup h2{font-size:22px;font-weight:800}.cup h2 .hl{color:var(--signal)}.cup p{font-size:14px;font-weight:600;color:rgba(242,239,232,.62)}
.crs{margin-top:22px;border-top:2px solid var(--line);padding-top:18px}.crs h3{font-size:21px;font-weight:800}.crrows{display:grid;gap:8px;margin-top:12px}.crlinks{display:grid;gap:8px;margin-top:10px}.crl{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1fr) minmax(0,1fr);gap:8px;align-items:center;background:var(--sand);border-radius:16px;padding:10px 12px}.crl b{font-size:15px;font-weight:800}.crl small{display:block;font-size:12.5px;color:var(--muted);font-weight:700;margin-top:2px}.crl input.f{min-height:46px;width:100%}.crlinks>.btn{justify-self:start}@media(max-width:700px){.crl{grid-template-columns:minmax(0,1fr)}}
.lgset{display:grid;gap:10px;margin-top:20px}.lgrow{display:grid;grid-template-columns:230px minmax(0,1fr) auto auto;gap:10px;align-items:center;background:var(--sand);border-radius:18px;padding:12px 14px}.lgrow b{font-size:16px;font-weight:800}.lgrow .lgk{font-size:15px;font-weight:700;color:var(--muted)}.lgrow .lgk.ok{color:var(--ink)}.lgrow .btn[hidden]{display:none}@media(max-width:700px){.lgrow{grid-template-columns:minmax(0,1fr)}.lgrow .btn{justify-self:start}}
.cup>*,.two>*{min-width:0}.cup select,.cup input.f{width:100%}
.cup label.l{display:grid;gap:6px;font-size:14px;font-weight:800;color:rgba(242,239,232,.62)}.cup select,.cup input.f{min-height:48px;border-radius:16px;border:0;padding:10px 14px;font:inherit;font-size:16px;background:var(--paper);color:var(--ink)}
.drop{border:2px dashed rgba(242,239,232,.28);border-radius:20px;padding:18px;text-align:center;cursor:pointer;font-weight:800}.drop.has{border-color:var(--signal)}.drop small{display:block;font-weight:600;color:rgba(242,239,232,.62)}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:10px}
.steps{list-style:none;display:grid;gap:6px;margin-top:14px}.steps li{display:flex;gap:10px;align-items:center;background:#fff;border-radius:16px;padding:8px 14px;box-shadow:inset 0 0 0 1px var(--line);font-weight:700}
.steps li b{width:24px;height:24px;border-radius:50%;display:grid;place-items:center;flex:none;background:var(--sand);font-size:13px}.steps li.on b{background:var(--signal)}.steps li.done b{background:var(--ink);color:var(--signal)}
.steps li span{flex:1}.steps li small{color:var(--muted);font-size:13px}
.bar{height:8px;border-radius:999px;background:var(--sand);overflow:hidden;margin-top:12px}.bar i{display:block;height:100%;width:0;background:var(--signal);transition:width .4s}
.verdict{margin-top:16px;background:var(--ink);color:var(--paper);border-radius:26px;padding:18px}.verdict h3{font-size:22px;font-weight:800}.verdict h3 em{font-style:normal;color:var(--signal)}.verdict p{color:rgba(242,239,232,.62);font-size:15px;margin-top:6px}
.cnt{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}.cnt span{background:var(--ink-3);border-radius:999px;padding:3px 12px 5px;font-size:13px;font-weight:800}.cnt b{color:var(--signal)}
.fd{background:#fff;border-radius:20px;padding:12px 16px 14px;box-shadow:inset 0 0 0 1px var(--line);margin-top:8px}.fd .hd{display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center}
.fd .pg{color:var(--signal);font-weight:900;font-size:14px}.fd h4{font-size:16px;font-weight:800}.fd q{display:block;background:var(--sand);border-radius:12px;padding:4px 12px 6px;margin-top:6px;quotes:none;font-size:15px}
.fd p{font-size:15px;margin-top:6px;color:#3B3A36}.fd .fx{font-weight:700;color:var(--ink)}.fd .fx::before{content:"الإصلاح: ";color:var(--signal);font-weight:800}
.sv{border-radius:999px;padding:1px 10px 3px;font-size:12px;font-weight:800}.sv.block{background:var(--ink);color:var(--paper)}.sv.major{background:var(--sand)}.sv.minor{box-shadow:inset 0 0 0 1px var(--line);color:var(--muted)}
h3.grp{font-size:19px;font-weight:800;margin-top:22px}ul.okl{list-style:none;display:grid;gap:4px;margin-top:8px}ul.okl li{font-size:15px;font-weight:600;padding-right:20px;position:relative}ul.okl li::before{content:"";position:absolute;right:0;top:9px;width:10px;height:10px;border-radius:50%;background:var(--signal)}
.stt{border-radius:999px;padding:2px 10px 4px;font-size:12px;font-weight:900;white-space:nowrap}.stt.needs_work{background:var(--sand)}.stt.ai_ok{background:var(--ink);color:var(--paper)}.stt.approved{background:var(--signal)}.stt.returned{box-shadow:inset 0 0 0 2px var(--line);color:var(--muted)}
.crow{cursor:pointer}.crow:hover{box-shadow:inset 0 0 0 2px var(--signal)}
@media(max-width:700px){.auth{place-items:start center;min-height:0;padding-top:28px}.stats{grid-template-columns:repeat(2,minmax(0,1fr))}.row,.mrow{grid-template-columns:minmax(0,1fr)}.ra{justify-content:flex-start}}
</style></head><body><main class="wrap">
<div class="top"><div class="brand"><img src="/assets/brand/ramz-mark-orange.png" alt="">أكاديمية رمـز<small>الإدارة</small></div>
<div class="acts" id="acts" hidden><button class="ic" id="reload" title="تحديث" aria-label="تحديث"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.34-5.66"/><path d="M20 4v5h-5"/></svg></button><button class="ic" id="gear" title="الإعدادات" aria-label="الإعدادات" aria-expanded="false" aria-controls="side"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/></svg></button></div></div>

<nav class="tabs" id="tabs" role="tablist" hidden><button role="tab" data-t="subs" aria-selected="true">المسجّلين</button><button role="tab" data-t="courses" aria-selected="false">الدورات</button><button role="tab" data-t="content" aria-selected="false">المحتوى</button><button role="tab" data-t="team" aria-selected="false">الفريق</button><button role="tab" data-t="login" aria-selected="false">الدخول</button></nav>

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
<div id="subsBox">
<div class="stats"><div class="st"><small>كل المسجّلين</small><b id="sTotal">—</b></div><div class="st new"><small>جدد من آخر زيارة</small><b id="sNew">—</b></div>
<div class="st"><small>آخر 7 أيام</small><b id="sWeek">—</b></div><div class="st"><small>آخر تسجيل</small><b id="sLast" style="font-size:17px;line-height:1.6;direction:rtl">—</b></div></div>
<div class="ints" id="ints"></div>
<div class="xlrow"><div class="search"><input id="q" type="search" placeholder="ابحث بالاسم أو الرقم" aria-label="ابحث بالاسم أو الرقم"></div><a class="btn sig" id="xl" href="/api/admin/export.csv">حمّل Excel</a></div>
<p class="msg" id="msg" role="status"></p><div class="list" id="list"></div>
</div>
<div id="contentBox" hidden>
<form class="cup" id="cForm" novalidate>
<h2>افحص <span class="hl">مذكرة</span></h2>
<p>ارفع ملف الجزء PDF بس: Claude يعرف من الغلاف أي مذكرة وأي جزء، ويحط التقرير تحت مذكرته. ونفحصه على دليل كتابة المذكرات صفحة صفحة، ويطلع تقرير فيه كل ملاحظة مع صفحتها وإصلاحها. ياخذ عادة من 3 إلى 6 دقايق: خلّ الصفحة مفتوحة.</p>
<label class="drop" id="cDrop" for="cFile">اختر ملف PDF أو اسحبه هنا<small id="cName">الجزء كامل، كل صفحاته</small></label>
<input type="file" id="cFile" accept="application/pdf" hidden>
<p class="err" id="cErr" role="alert"></p>
<div class="acts"><button class="btn sig" id="cGo" disabled>افحص المذكرة</button><button class="btn line" type="button" id="cStop" hidden style="color:var(--paper)">أوقف</button></div>
</form>
<section id="cRun" hidden><h2 class="sec" id="cRunT">جاري الفحص</h2><p class="detect" id="cDetect" hidden></p><ol class="steps" id="cSteps"></ol><div class="bar"><i id="cBar"></i></div></section>
<section id="cRep" hidden><h2 class="sec" id="cRepT"></h2><p class="sub" id="cRepS"></p><div class="verdict" id="cVerdict"></div>
<div class="acts" id="cOwner" hidden style="margin-top:12px"><button class="btn" id="cApprove">اعتمد</button><button class="btn line" id="cReturn">رجّعه للكاتب</button><button class="btn line" id="cDel">احذف التقرير</button></div>
<div id="cGroups"></div><div id="cPassW" hidden><h3 class="grp">مطابق</h3><ul class="okl" id="cPass"></ul></div></section>
<h2 class="sec">التقارير</h2><p class="sub" id="cListS">كل فحص ينحفظ تقريره هنا، تحت مذكرته وجزئه.</p><div id="cList"></div>
</div>

<section id="loginBox" hidden><h2 class="sec" style="margin-top:26px">دخول القرّاء</h2>
<p class="sub">القارئ يدخل برقم جواله ورمز من 6 أرقام برسالة نصية (تقنيات). لما يكون الدخول مطلوب، صفحات أجزاء المذكرات وملفاتها ما تنفتح إلا بعد الدخول. الرئيسية وصفحة المذكرة تبقى مفتوحة.</p>
<div class="stats"><div class="st"><small>القرّاء</small><b id="lgR">—</b></div><div class="st"><small>جدد آخر 7 أيام</small><b id="lgW">—</b></div>
<div class="st"><small>رسائل اليوم / الحد</small><b id="lgT">—</b></div><div class="st new"><small>الدخول</small><b id="lgG" style="font-size:20px;line-height:1.7;direction:rtl">—</b></div></div>
<div class="lgset">
<div class="lgrow"><b>1. مفتاح تقنيات</b><span id="lgK" class="lgk"></span></div>
<form class="lgrow" id="fSender" novalidate><b>2. اسم المرسل</b><input class="f" id="lgS" dir="ltr" maxlength="11" autocapitalize="off" spellcheck="false" placeholder="مثل ما هو في حساب تقنيات" aria-label="اسم المرسل"><button class="btn line">احفظ</button></form>
<form class="lgrow" id="fTest" novalidate><b>3. رسالة تجربة</b><input class="f" id="lgP" dir="ltr" inputmode="tel" maxlength="20" placeholder="05XXXXXXXX" aria-label="رقم جوال للتجربة"><button class="btn line">أرسل</button></form>
<div class="lgrow"><b>4. اطلب الدخول لقراءة الأجزاء</b><span id="lgGs" class="lgk"></span><button class="btn sig" id="lgOn" type="button">شغّل</button><button class="btn line" id="lgOff" type="button">أوقف</button></div>
<form class="lgrow" id="fCap" novalidate><b>حد الرسائل في اليوم</b><input class="f" id="lgC" dir="ltr" inputmode="numeric" maxlength="4" aria-label="حد الرسائل في اليوم"><button class="btn line">احفظ</button></form>
</div>
<p class="err" id="lgErr" role="alert"></p><p class="sub" id="lgE"></p>
</section>
<section id="coursesBox" hidden><h2 class="sec" style="margin-top:26px">الدورات</h2><p class="sub" id="crS"></p>
<p class="err" id="crErr" role="alert"></p><div id="crList"></div></section>
<section id="team" hidden><h2 class="sec" style="margin-top:26px">الفريق</h2><p class="sub">مين يقدر يدخل هذي الصفحة. المالكين (اثنين بالكثير) بس يضيفون ويشيلون.</p>
<div class="tlist" id="tList"></div>
<form class="inv" id="fInv" novalidate><h3>أضف شخص</h3>
<label class="l">اسم المستخدم (حروف إنجليزية وأرقام)<input class="f" id="iName" dir="ltr" autocapitalize="off" autocomplete="off" spellcheck="false"></label>
<div class="roles" role="radiogroup" aria-label="الصلاحية">
<label><input type="radio" name="role" value="member" checked><span>عضو<small>يشوف المسجّلين، يتواصل معهم، يحذف من يطلب «إيقاف»، ويحمّل Excel</small></span></label>
<label><input type="radio" name="role" value="writer"><span>كاتب محتوى<small>يرفع مذكراته ويفحصها ويشوف تقاريرها بس. ما يشوف المسجّلين ولا الفريق</small></span></label>
<label id="rOwner"><input type="radio" name="role" value="owner"><span>مالك<small id="rOwnerS">ويضيف أعضاء ويشيلهم. المالكين اثنين بالكثير</small></span></label></div>
<p class="err" id="iErr" role="alert"></p>
<button class="btn">أنشئ رابط دعوة</button></form>
<div class="newlink" id="nl" hidden><b id="nlT"></b><code id="nlL"></code>
<div class="ra"><button class="btn sig" id="nlCopy">انسخ الرابط</button><button class="btn line" id="nlShare" hidden>شارك</button></div>
<p>الرابط لمرة وحدة ويصلح 24 ساعة. أرسله للشخص نفسه بس، وهو يختار كلمة سره. ما يطلع مرة ثانية: إذا ضاع، سوّ رابط جديد.</p></div>
</section>



<div class="logw" id="logw" hidden><h2>آخر العمليات</h2><ul id="log"></ul></div>
<p class="note" id="note">القائمة فيها أسماء وأرقام: لا ترسلها لأحد خارج الفريق. اللي يطلب «إيقاف»: احذفه من هنا. الأوقات بتوقيت الرياض.</p>
</section>
</main>
<div class="scrim" id="scrim" hidden></div>
<aside class="side" id="side" hidden role="dialog" aria-modal="true" aria-labelledby="sideT">
<div class="hd"><h2 id="sideT">الإعدادات</h2><button class="ic" id="sideX" aria-label="أغلق"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button></div>
<div class="who2"><small>داخل باسم</small><b id="me"></b></div>
<div class="box"><h3>غيّر كلمة سرك</h3><form id="fPw" novalidate>
<input type="text" id="pUser" name="username" autocomplete="username" hidden>
<label>كلمة السر الحالية<input class="f" id="pCur" type="password" autocomplete="current-password" dir="ltr"></label>
<label>كلمة السر الجديدة (12 حرف أو أكثر)<input class="f" id="pNew" type="password" autocomplete="new-password" dir="ltr"></label>
<label>الجديدة مرة ثانية<input class="f" id="pNew2" type="password" autocomplete="new-password" dir="ltr"></label>
<p class="err" id="pErr" role="alert"></p><button class="btn">احفظ</button></form></div>
<button class="btn wide" id="out">خروج</button>
</aside>
<script>
(function(){
  const $=(s)=>document.querySelector(s), KEY='ramz-academy:admin-last-seen';
  let rows=[],labels={},seen=0,me=null,code=''; try{seen=+localStorage.getItem(KEY)||0}catch(_){}
  const esc=(s)=>String(s).replace(/[&<>"']/g,(c)=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const t=(s)=>new Date(s.replace(' ','T')+'Z');
  const when=(s)=>t(s).toLocaleString('ar-SA-u-ca-gregory-nu-latn',{timeZone:'Asia/Riyadh',day:'numeric',month:'long',year:'numeric',hour:'numeric',minute:'2-digit'});
  const ROLE={owner:'مالك',member:'عضو',writer:'كاتب محتوى'};let tab='subs';
  const post=async(a,b)=>{try{const r=await fetch('/api/admin/'+a,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})});let j={};try{j=await r.json()}catch(_){}return Object.assign({status:r.status},j)}catch(_){return{status:0,error:'net'}}};
  const show=(v)=>{['vLogin','vJoin','vMain'].forEach((id)=>{$('#'+id).hidden=id!==v});$('#acts').hidden=v!=='vMain';if(v!=='vMain')side(false)};
  const side=(on)=>{$('#side').hidden=$('#scrim').hidden=!on;$('#gear').setAttribute('aria-expanded',String(on));if(on)$('#sideX').focus();else if(document.activeElement&&$('#side').contains(document.activeElement))$('#gear').focus()};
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
    password:()=>'غيّر كلمة سره','login-gate':(d)=>d==='on'?'شغّل طلب الدخول للأجزاء':'أوقف طلب الدخول (المذكرات مفتوحة)','login-sender':(d)=>'اسم المرسل: <bdi>'+esc(d)+'</bdi>',
    'login-test':(d)=>d==='ok'?'أرسل رسالة تجربة':'رسالة تجربة ما انرسلت: '+esc(d),'login-cap':(d)=>'حد الرسائل في اليوم: '+esc(d),'course-paid':(d)=>'أكّد دفع: '+esc(d),'course-delete':(d)=>'حذف تسجيل دورة: '+esc(d),'course-links':(d)=>'حفظ روابط دورة: '+esc(d),'content-check':(d)=>'فحص: '+esc(d),'content-approved':(d)=>'اعتمد: '+esc(d),'content-returned':(d)=>'رجّع للكاتب: '+esc(d),'content-delete':(d)=>'حذف تقرير: '+esc(d),'owner-link':(d)=>'رابط مالك لـ'+'«<bdi>'+esc(d)+'</bdi>»'};
  const load=async()=>{$('#msg').textContent='';let r;try{r=await fetch('/api/admin/me',{cache:'no-store'})}catch(_){$('#msg').textContent=ERR.net;return}
    if(r.status===401){me=null;show('vLogin');$('#tabs').hidden=true;return}
    let m;try{m=await r.json()}catch(_){return}me={name:m.who,role:m.role,ai:m.ai};show('vMain');
    $('#me').innerHTML=esc(m.who)+' <span class="tag'+(m.role==='owner'?'':' soft')+'">'+ROLE[m.role]+'</span>';$('#pUser').value=m.who;
    if(m.role==='writer')tab='content';if(m.role==='member')tab='subs';
    $('#tabs').hidden=m.role!=='owner';document.querySelectorAll('#tabs button').forEach((b)=>b.setAttribute('aria-selected',String(b.dataset.t===tab)));
    $('#subsBox').hidden=tab!=='subs';$('#contentBox').hidden=tab!=='content';$('#note').hidden=tab!=='subs';$('#logw').hidden=true;
    $('#team').hidden=!(m.role==='owner'&&tab==='team');if(m.role==='owner'&&tab==='team'){loadTeam();return}
    $('#loginBox').hidden=!(m.role==='owner'&&tab==='login');if(m.role==='owner'&&tab==='login'){loadLogin();return}
    $('#coursesBox').hidden=!(m.role==='owner'&&tab==='courses');if(m.role==='owner'&&tab==='courses'){loadCourses();return}
    if(tab==='content'){CP.open();return}
    try{r=await fetch('/api/admin/list',{cache:'no-store'})}catch(_){$('#msg').textContent=ERR.net;return}
    try{if(!r.ok)throw 0;const j=await r.json();
    rows=j.rows;labels=j.labels;$('#sTotal').textContent=j.total;$('#sWeek').textContent=j.week;
    $('#sNew').textContent=rows.filter((r)=>t(r.created_at).getTime()>seen).length;$('#sLast').textContent=rows.length?when(rows[0].created_at):'—';
    $('#ints').innerHTML=Object.keys(labels).map((k)=>'<span>'+esc(labels[k])+'<b>'+(j.per[k]||0)+'</b></span>').join('');draw();
    $('#logw').hidden=!j.log.length;$('#log').innerHTML=j.log.map((l)=>'<li><b>'+esc(l.user)+'</b> · '+(what[l.action]?what[l.action](l.detail||''):esc(l.action))+'<time>'+esc(when(l.at))+'</time></li>').join('');
    try{localStorage.setItem(KEY,String(Date.now()))}catch(_){}}catch(_){$('#msg').textContent='ما قدرنا نجيب القائمة. حدّث الصفحة.';}};
  $('#q').addEventListener('input',draw);
  $('#reload').addEventListener('click',()=>{const b=$('#reload');b.classList.remove('spin');void b.offsetWidth;b.classList.add('spin');load()});
  $('#gear').addEventListener('click',()=>side($('#side').hidden));$('#sideX').addEventListener('click',()=>side(false));$('#scrim').addEventListener('click',()=>side(false));
  document.addEventListener('keydown',(e)=>{if(e.key==='Escape'&&!$('#side').hidden)side(false)});$('#xl').addEventListener('click',()=>setTimeout(load,1500));
  $('#list').addEventListener('click',async(e)=>{const b=e.target.closest('.del');if(!b)return;
    if(!confirm('تحذف «'+b.dataset.n+'» ('+b.dataset.p+') من القائمة نهائيًا؟'))return;
    const j=await post('remove',{phone:b.dataset.p});$('#msg').textContent=j.ok?'انحذف.':'ما قدرنا نحذفه. جرّب مرة ثانية.';load();});

  // ---- sign in / out ----
  $('#fLogin').addEventListener('submit',async(e)=>{e.preventDefault();$('#lErr').textContent='';
    const n=$('#lName').value.trim(),p=$('#lPass').value;if(!n||!p){$('#lErr').textContent='اكتب اسم المستخدم وكلمة السر.';return}
    const j=await post('login',{name:n,password:p});if(j.ok){$('#lPass').value='';load()}else{$('#lErr').textContent=err(j);$('#lPass').select()}});
  document.querySelectorAll('#tabs button').forEach((b)=>b.addEventListener('click',()=>{tab=b.dataset.t;load()}));
  $('#out').addEventListener('click',async()=>{side(false);await post('logout');me=null;rows=[];$('#list').innerHTML='';$('#lPass').value='';show('vLogin')});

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
  // ---- courses (owners): who registered, paid by hand, the sessions' links ----
  const sdate=(s)=>{const d=new Date(s);return isNaN(d)?'':d.toLocaleString('ar-SA-u-ca-gregory-nu-latn',{timeZone:'Asia/Riyadh',weekday:'long',day:'numeric',month:'long',hour:'numeric',minute:'2-digit'})};
  const crSay=(t)=>{$('#crErr').textContent=t||''};
  const loadCourses=async()=>{let j;try{const r=await fetch('/api/admin/courses',{cache:'no-store'});if(!r.ok)return;j=await r.json()}catch(_){return}
    $('#crS').textContent=(j.live?'الدورات ظاهرة في الموقع. ':'الدورات مو ظاهرة في الموقع للحين. ')+(j.pay==='test'?'الدفع تجريبي (على الجهاز فقط).':'ما فيه شركة دفع للحين: اللي يسجّل يبقى «بانتظار الدفع»، ولما يدفع اضغط «تم الدفع».');
    $('#crList').innerHTML=j.courses.length?j.courses.map((c)=>{const paid=c.rows.filter((r)=>r.status==='paid').length,pend=c.rows.length-paid;
      return '<div class="crs"><h3>'+esc(c.title)+(c.example?' <span class="tag soft">مثال</span>':'')+'</h3><p class="sub">'+paid+' دفع'+(c.seats?' من '+c.seats+' مقعد':'')+' · '+pend+' بانتظار الدفع</p>'+
      '<div class="crrows">'+(c.rows.length?c.rows.map((r)=>'<div class="row"><div class="who"><b>'+esc(r.name)+'</b><span class="ph">'+esc(r.phone)+'</span><span class="tag'+(r.status==='paid'?'':' soft')+'">'+(r.status==='paid'?'دفع':'بانتظار الدفع')+'</span>'+
        '<div class="meta"><span dir="ltr">'+esc(r.email)+'</span><span>'+esc(when(r.created_at))+'</span>'+(r.status==='paid'&&r.paid_by?'<span>· أكّد الدفع: '+esc(r.paid_by)+'</span>':'')+'</div></div>'+
        '<div class="ra"><a class="btn" href="https://wa.me/'+esc(r.phone.replace('+',''))+'" target="_blank" rel="noopener">'+wa+'واتساب</a>'+(r.status==='paid'?'':'<button class="btn sig crPaid" data-id="'+esc(r.id)+'" data-n="'+esc(r.name)+'">تم الدفع</button>')+
        '<button class="btn del crDel" data-id="'+esc(r.id)+'" data-n="'+esc(r.name)+'">حذف</button></div></div>').join(''):'<p class="empty">ما سجّل أحد للحين.</p>')+'</div>'+
      '<h3 class="grp">روابط الجلسات</h3><p class="sub">تظهر للي دفع بس، في «دوراتي» بعد ما يدخل برقم جواله.</p><form class="crlinks" data-c="'+esc(c.slug)+'" novalidate>'+
      c.sessions.map((x,i)=>'<div class="crl"><b>'+(i+1)+'. '+esc(x.title)+'<small>'+esc(sdate(x.start))+'</small></b><input class="f" dir="ltr" name="live" value="'+esc(x.live||'')+'" placeholder="رابط البث" aria-label="رابط بث الجلسة '+(i+1)+'"><input class="f" dir="ltr" name="rec" value="'+esc(x.rec||'')+'" placeholder="رابط التسجيل" aria-label="رابط تسجيل الجلسة '+(i+1)+'"></div>').join('')+
      '<button class="btn line">احفظ الروابط</button></form></div>';}).join(''):'<p class="empty">ما فيه دورات في ملف الدورات.</p>';};
  $('#crList').addEventListener('click',async(e)=>{const b=e.target.closest('.crPaid,.crDel');if(!b)return;crSay();
    const paid=b.classList.contains('crPaid');if(!confirm(paid?'تأكّد إن «'+b.dataset.n+'» دفع؟ بعدها يقدر يدخل ويشوف الدورة.':'تحذف تسجيل «'+b.dataset.n+'» نهائيًا؟'))return;
    const j=await post(paid?'courses/paid':'courses/delete',{id:b.dataset.id});crSay(j.ok?'':'ما تم. جرّب مرة ثانية.');loadCourses()});
  $('#crList').addEventListener('submit',async(e)=>{const f=e.target.closest('.crlinks');if(!f)return;e.preventDefault();crSay();
    const links=[...f.querySelectorAll('.crl')].map((d)=>({live:d.querySelector('[name=live]').value.trim(),rec:d.querySelector('[name=rec]').value.trim()}));
    const j=await post('courses/links',{course:f.dataset.c,links});crSay(j.ok?'انحفظت الروابط.':j.error==='link'?'كل رابط لازم يبدأ بـ https://':'ما انحفظت. جرّب مرة ثانية.');if(j.ok)loadCourses()});
  const loadLogin=async()=>{let j;try{const r=await fetch('/api/admin/login',{cache:'no-store'});if(!r.ok)return;j=await r.json()}catch(_){return}
    $('#lgR').textContent=j.readers;$('#lgW').textContent=j.week;$('#lgT').textContent=j.today+' / '+j.cap;$('#lgG').textContent=j.gate?'مطلوب':'مو مطلوب';
    const k=$('#lgK');k.textContent=j.key?'مربوط':'ناقص: في Workbench شغّل bash deploy/subscribe/install.sh --sms-key';k.classList.toggle('ok',j.key);
    $('#lgS').value=j.sender||'';$('#lgC').value=j.cap;$('#lgOn').hidden=j.gate;$('#lgOff').hidden=!j.gate;$('#lgOn').disabled=!(j.key&&j.sender);
    $('#lgGs').textContent=j.gate?'مطلوب الحين: الأجزاء تحتاج دخول.':(j.key&&j.sender?'مو مطلوب: المذكرات مفتوحة للجميع.':'يحتاج المفتاح واسم المرسل أول.');
    $('#lgE').textContent=j.error?'آخر خطأ في الإرسال: '+j.error:'';};
  const lgSay=(t)=>{$('#lgErr').textContent=t||''};
  $('#fSender').addEventListener('submit',async(e)=>{e.preventDefault();lgSay();const j=await post('login/sender',{sender:$('#lgS').value.trim()});
    if(j.ok){lgSay('انحفظ اسم المرسل.');loadLogin()}else lgSay('اسم المرسل لازم مثل ما هو في حساب تقنيات: 2–11 حرف إنجليزي أو رقم.')});
  $('#fTest').addEventListener('submit',async(e)=>{e.preventDefault();lgSay('نرسل...');const j=await post('login/test',{phone:$('#lgP').value});
    lgSay(j.ok?'انرسلت. تأكد إنها وصلت للجوال.':j.error==='phone'?'اكتب رقم جوال سعودي يبدأ بـ 05.':j.error==='not_ready'?'يحتاج المفتاح واسم المرسل أول.':'ما انرسلت: '+(j.error||'خطأ'));loadLogin()});
  $('#lgOn').addEventListener('click',async()=>{if(!confirm('تطلب الدخول لقراءة أجزاء المذكرات؟ أي قارئ ما دخل بيطلع له «ادخل برقم جوالك» قبل الأجزاء وملفاتها. جرّبت رسالة التجربة ووصلت؟'))return;
    const j=await post('login/gate',{on:true});lgSay(j.ok?'تم: الدخول مطلوب الحين.':'ما تشغّل: يحتاج المفتاح واسم المرسل أول.');loadLogin()});
  $('#lgOff').addEventListener('click',async()=>{if(!confirm('توقف طلب الدخول؟ المذكرات تصير مفتوحة للجميع.'))return;const j=await post('login/gate',{on:false});lgSay(j.ok?'تم: المذكرات مفتوحة للجميع.':'ما توقف. جرّب مرة ثانية.');loadLogin()});
  $('#fCap').addEventListener('submit',async(e)=>{e.preventDefault();const j=await post('login/cap',{cap:$('#lgC').value});lgSay(j.ok?'انحفظ الحد.':'الحد بين 10 و5000 رسالة.');loadLogin()});
  const loadTeam=async()=>{let j;try{const r=await fetch('/api/admin/team',{cache:'no-store'});if(!r.ok)return;j=await r.json()}catch(_){return}
    const u=j.users.map((x)=>'<div class="mrow"><div><span class="nm">'+esc(x.name)+'</span><span class="tag'+(x.role==='owner'?'':' soft')+'">'+ROLE[x.role]+'</span>'+(x.name===me.name?'<span class="tag soft">أنت</span>':'')+
      '<div class="meta"><span>'+(x.created_by?'أضافه <bdi>'+esc(x.created_by)+'</bdi> · ':'')+esc(when(x.created_at))+'</span></div></div>'+
      (x.role!=='owner'?'<div class="ra"><button class="btn quiet" data-a="reset" data-n="'+esc(x.name)+'">رابط كلمة سر جديدة</button><button class="btn del" data-a="remove-user" data-n="'+esc(x.name)+'">شيل</button></div>':'')+'</div>').join('');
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

  // ---- the content platform ----
  const CP=(function(){__CONTENT_JS__})();

  // a link opened from WhatsApp: #join=CODE (the code never goes to the server in the address, and leaves the address bar)
  const m=location.hash.match(/^#join=([A-Za-z0-9-]{20,40})$/);
  if(m){history.replaceState(null,'',location.pathname);openLink(m[1])}else load();
})();
</script></body></html>
'''


CONTENT_JS = r'''
  const STEPS=['قراءة الملف','التعرّف على المذكرة والجزء','الفحص الآلي','قراءة الصفحات','الحكم على الجزء كامل','حفظ التقرير'];
  const SEV={block:'مانع',major:'مهم',minor:'تحسين'},ST={needs_work:'يحتاج تعديل',ai_ok:'مطابق (الفحص)',approved:'معتمد',returned:'رجع للكاتب'};
  const NTH=['','الأول','الثاني','الثالث','الرابع','الخامس'],ORD=['','الأولى','الثانية','الثالثة','الرابعة','الخامسة','السادسة','السابعة','الثامنة','التاسعة','العاشرة'],VERB=['','اكتشف','صمّم','شغّل'];
  const CERR={no_key:'مفتاح Claude ما انضاف على الخادم للحين. المالك يضيفه من Workbench: bash deploy/subscribe/install.sh --api-key',
    busy:'Claude مشغول الحين. جرّب بعد دقايق.',bad_key:'مفتاح Claude على الخادم غلط أو انتهى.',unreachable:'الخادم ما قدر يوصل لـ Claude.',
    refusal:'Claude رفض يكمل هذي الخطوة.',too_long:'رد Claude طال زيادة. جرّب مرة ثانية.',too_many:'وصلت حد الفحوصات لهذي الساعة. جرّب بعد شوي.',
    too_big:'الطلب كبير زيادة.',api:'Claude رد بخطأ. جرّب مرة ثانية.',json:'رد Claude ما قدرنا نقراه. جرّب مرة ثانية.',pdf:'ما قدرنا نقرأ ملف الـPDF.',
    stopped:'أوقفت الفحص.',role:'هذا القسم مو ضمن صلاحيتك.',login:'انتهى الدخول. ادخل مرة ثانية.',net:'ما قدرنا نوصل. تأكد من الإنترنت وجرّب مرة ثانية.'};
  let G=null,RULES={},file=null,stop=false,cur=null,booted=false,busy=false,spent=0,saved=0,fhash='';
  const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
  const script=(src)=>new Promise((ok,no)=>{if(document.querySelector('script[src="'+src+'"]'))return ok();const s=document.createElement('script');s.src=src;s.onload=ok;s.onerror=no;document.head.append(s)});
  // a memo the guidelines know is stored by its slug; a new one by the title Claude read on its cover
  const memoTitle=(slug)=>{const m=G&&G.memos.find((x)=>x.slug===slug);return m?m.title:slug};
  const partOnly=(slug,n)=>{const m=G&&G.memos.find((x)=>x.slug===slug),p=m&&m.parts.find((x)=>x.n===n),v=p?p.verb:VERB[n];return 'الجزء '+(NTH[n]||n)+(v?' «'+v+'»':'')};
  const partName=(slug,n)=>memoTitle(slug)+' · '+partOnly(slug,n);
  const when=(s)=>new Date(s.replace(' ','T')+'Z').toLocaleString('ar-SA-u-ca-gregory-nu-latn',{timeZone:'Asia/Riyadh',day:'numeric',month:'long',hour:'numeric',minute:'2-digit'});
  const ready=()=>{$('#cGo').disabled=!(G&&file)||busy};

  async function open(){
    if(!booted){booted=true;
      try{const r=await fetch('/api/admin/content/guidelines',{cache:'no-store'});if(!r.ok)throw 0;G=await r.json()}catch(_){$('#cErr').textContent='ما قدرنا نحمّل دليل الكتابة من الخادم.';return}
      G.categories.forEach((c)=>c.rules.forEach((r)=>{RULES[r.id]=r}));
      ready()}
    if(!me.ai)$('#cErr').textContent=CERR.no_key;
    list();
  }
  const pick=(f)=>{if(!f)return;if(f.type!=='application/pdf'&&!/\.pdf$/i.test(f.name)){$('#cName').textContent='الملف لازم يكون PDF';return}
    file=f;$('#cDrop').classList.add('has');$('#cName').textContent=f.name+' · '+(f.size/1048576).toFixed(1)+' ميجا';ready()};
  $('#cFile').addEventListener('change',(e)=>pick(e.target.files[0]));
  ['dragover','dragenter'].forEach((t)=>$('#cDrop').addEventListener(t,(e)=>e.preventDefault()));
  $('#cDrop').addEventListener('drop',(e)=>{e.preventDefault();pick(e.dataTransfer.files[0])});
  $('#cStop').addEventListener('click',()=>{stop=true;$('#cStop').disabled=true});

  function step(i,sub){const ol=$('#cSteps');if(!ol.children.length)STEPS.forEach((t,k)=>{const li=el('li');li.append(el('b',null,String(k+1)),el('span',null,t),el('small'));ol.append(li)});
    [...ol.children].forEach((li,k)=>{li.className=k<i?'done':k===i?'on':'';if(k===i&&sub!=null)li.lastChild.textContent=sub})}
  const bar=(x)=>{$('#cBar').style.width=Math.round(x*100)+'%'};
  async function ask(context,prompt,images,effort){if(stop)throw{code:'stopped'};
    const s=await post('content/ask',{context,prompt,images:images||[],effort:effort||'high',file:fhash});
    if(!s.ok)throw{code:s.error||(s.status===413?'too_big':'api')};
    let j=null,misses=0;const t0=Date.now();
    while(!j){await new Promise((r)=>setTimeout(r,3000));if(stop)throw{code:'stopped'};
      if(Date.now()-t0>15*60000)throw{code:'busy'};
      try{const r=await fetch('/api/admin/content/job?id='+s.job,{cache:'no-store'});if(r.status===401)throw{code:'login'};
        const x=await r.json();misses=0;if(x.done)j=x;else if(!x.ok)throw{code:x.error||'api'}}
      catch(e){if(e&&e.code)throw e;if(++misses>20)throw{code:'net'}}}             // a few lost polls on a weak connection are fine
    if(!j.ok)throw{code:j.error||'api'};
    spent+=+j.cost||0;if(j.cached)saved++;
    const t=String(j.text||''),a=t.indexOf('{'),b=t.lastIndexOf('}');
    try{return JSON.parse(t.slice(a,b+1))}catch(_){throw{code:'json'}}}

  $('#cForm').addEventListener('submit',async(e)=>{e.preventDefault();if($('#cGo').disabled)return;
    let title='';
    busy=true;stop=false;spent=0;saved=0;ready();$('#cErr').textContent='';$('#cStop').hidden=false;$('#cStop').disabled=false;$('#cRep').hidden=true;$('#cRun').hidden=false;$('#cSteps').textContent='';$('#cDetect').hidden=true;
    const t0=Date.now(),tick=setInterval(()=>{const m=Math.floor((Date.now()-t0)/60000),sec=Math.floor((Date.now()-t0)/1000)%60;
      $('#cRunT').textContent=(title?'جاري فحص: '+title:'جاري الفحص')+' · '+m+':'+String(sec).padStart(2,'0')},1000);
    $('#cRunT').textContent='جاري الفحص';$('#cRun').scrollIntoView({behavior:'smooth'});
    try{
      step(0,'');bar(.02);
      try{await script('/admin/pdf.min.js');await script('/admin/pdf.worker.min.js')}catch(_){throw{code:'pdf'}}
      const buf=await file.arrayBuffer();try{fhash=[...new Uint8Array(await crypto.subtle.digest('SHA-256',buf))].map((b)=>b.toString(16).padStart(2,'0')).join('')}catch(_){fhash=''}
      let doc;try{doc=await pdfjsLib.getDocument({data:new Uint8Array(buf),isEvalSupported:false}).promise}catch(_){throw{code:'pdf'}}
      const meta=((await doc.getMetadata().catch(()=>({})))||{}).info||{},pages=[];
      for(let i=1;i<=doc.numPages;i++){if(stop)throw{code:'stopped'};
        const pg=await doc.getPage(i),vp=pg.getViewport({scale:1}),tc=await pg.getTextContent();
        const text=tc.items.map((t)=>t.str+(t.hasEOL?'\n':' ')).join('').normalize('NFKC').replace(/[ \t]+/g,' ').trim();
        const v2=pg.getViewport({scale:1000/vp.width}),cv=document.createElement('canvas');cv.width=v2.width;cv.height=v2.height;
        await pg.render({canvasContext:cv.getContext('2d'),viewport:v2}).promise;
        pages.push({n:i,w:Math.round(vp.width),h:Math.round(vp.height),text,img:cv.toDataURL('image/jpeg',.8).split(',')[1]});cv.width=cv.height=0;
        step(0,i+' من '+doc.numPages);bar(.02+.1*i/doc.numPages)}
      // which memo and part is this? Claude reads the cover and the first pages; the report is filed under what it finds
      step(1,'');const id=await identify(pages);
      const {slug,partN,memo,part,prev,level}=id;title=partName(slug,partN);
      $('#cDetect').hidden=false;$('#cDetect').textContent='';$('#cDetect').append(el('b',null,'عرفنا الملف: '),document.createTextNode(memoTitle(slug)+' ('+id.ord+') · '+partOnly(slug,partN)+(id.isNew?' · مذكرة جديدة ما هي في الدليل للحين':'')));
      step(2,'');const auto=checks(pages,meta,part);bar(.15);
      const ctx=context(memo,part,prev,level),chunks=[];for(let i=0;i<pages.length;i+=4)chunks.push(pages.slice(i,i+4));
      const found=[],notes=[];let done=0;step(3,'0 من '+chunks.length);
      const skipped=[],wait=(ms)=>new Promise((r)=>setTimeout(r,ms));
      // a group that fails is retried once, then split in half; a single page that still fails is noted and the check goes on
      const tryAsk=async(ch,again)=>{try{return await ask(ctx,chunkPrompt(ch,pages.length),ch.map((p)=>p.img),'medium')}
        catch(x){if(stop||(x&&x.code)==='stopped'||['no_key','bad_key','too_many','login','role'].includes(x&&x.code))throw x;
          if(!again){await wait(4000);return tryAsk(ch,true)}
          if(ch.length>1){const h=Math.ceil(ch.length/2),a=await tryAsk(ch.slice(0,h),true),b=await tryAsk(ch.slice(h),true);
            return{findings:[...(a.findings||[]),...(b.findings||[])],pages:[...(a.pages||[]),...(b.pages||[])]}}
          skipped.push(ch[0].n);return{findings:[],pages:[]}}};
      const one=async(ch)=>{const r=await tryAsk(ch,false);(r.findings||[]).forEach((f)=>found.push(f));(r.pages||[]).forEach((p)=>notes.push(p));
        done++;step(3,done+' من '+chunks.length);bar(.15+.65*done/chunks.length)};
      let next=0;const worker=async()=>{while(next<chunks.length)await one(chunks[next++])};
      await Promise.all([worker(),worker(),worker(),worker()]);                    // 4 groups at once
      step(4,'');notes.sort((a,b)=>a.page-b.page);
      // the whole-part judgment: if it fails twice, the report is built from the page findings, never lost
      let fin=null;for(let k=0;k<2&&!fin;k++){try{fin=await ask(ctx,finalPrompt(auto,found,notes,pages.length),[])}
        catch(x){if(stop||['stopped','no_key','bad_key','too_many','login','role'].includes(x&&x.code))throw x;await wait(4000)}}
      bar(.95);
      const report=build(auto,fin,found);if(skipped.length)report.skipped=skipped.sort((a,b)=>a-b);
      if(!fin)report.partial=true;report.cost=Math.round(spent*100)/100;report.reused=saved;report.detected={why:id.why,sure:id.sure};step(5,'');
      const j=await post('content/save',{title,file:file.name,memo:slug,part:partN,pages:pages.length,guidelines:G.version,report});
      if(!j.ok)throw{code:j.error||'api'};
      step(6);bar(1);await list();await openItem(j.id);
    }catch(x){$('#cErr').textContent=CERR[x&&x.code]||('صار خطأ أثناء الفحص'+(x&&x.message?': '+x.message:'.'));$('#cErr').scrollIntoView({behavior:'smooth',block:'center'})}
    finally{clearInterval(tick);busy=false;$('#cStop').hidden=true;ready()}});

  async function identify(pages){
    const known=G.memos.map((m,i)=>({slug:m.slug,order:i+1,title:m.title,parts:m.parts.map((p)=>({n:p.n,verb:p.verb,title:p.title||'',chapter:p.chapter||'',topics:p.topics||[]}))}));
    const prompt='أنت تصنّف ملف PDF لمذكرة من «أكاديمية رمـز». كل مذكرة ثلاثة أجزاء: 1 «اكتشف»، 2 «صمّم»، 3 «شغّل». المذكرات المعروفة:\n'+JSON.stringify(known)+
      '\nالصور المرفقة هي أول صفحات الملف (الغلاف أولًا)، ومعها النص المستخرج (قد يكون ترتيب الكلمات العربية مخربطًا):\n'+pages.slice(0,3).map((p)=>'--- صفحة '+p.n+' ---\n'+p.text.slice(0,1500)).join('\n')+
      '\n\nحدّد: أي مذكرة (من المعروفة إذا كانت هي، بنفس slug، حتى لو الإصدار مختلف أو مسودة)، وأي جزء (1 أو 2 أو 3). إذا كانت مذكرة جديدة غير المعروفة، اكتب slug "new" وعنوانها كما في الغلاف. أرجع JSON فقط:\n{"slug":"...","title":"عنوان المذكرة","part":رقم,"sure":true أو false,"why":"جملة قصيرة: من أين عرفت"}';
    const r=await ask('تصنيف ملفات مذكرات أكاديمية رمـز.',prompt,pages.slice(0,2).map((p)=>p.img),'low');
    let partN=Math.min(3,Math.max(1,parseInt(r.part,10)||1)),memo=G.memos.find((m)=>m.slug===r.slug),isNew=!memo,slug;
    if(memo)slug=memo.slug;
    else{const t=String(r.title||'').replace(/[\uFFFD\u0000-\u001F«»"]/g,'').replace(/\s+/g,' ').trim().slice(0,70)||'مذكرة جديدة';
      slug=t;const ord=G.memos.length+1,lv=G.levels.find((l)=>l.id===Math.min(3,ord))||G.levels[G.levels.length-1];   // the next memo is one level up (the guidelines' progression)
      memo={slug:t,title:t,level:lv.id,parts:[1,2,3].map((n)=>({n,verb:VERB[n]}))}}
    const part=memo.parts.find((p)=>p.n===partN)||{n:partN,verb:VERB[partN]},prev=memo.parts.find((p)=>p.n===partN-1)||null;
    const level=G.levels.find((l)=>l.id===memo.level)||G.levels[0];
    const i=G.memos.indexOf(memo);
    return{slug,partN,memo,part,prev,level,isNew,ord:'المذكرة '+(ORD[i>=0?i+1:G.memos.length+1]||'الجديدة'),sure:r.sure!==false,why:String(r.why||'').slice(0,200)}}

  function checks(pages,meta,part){const out=[],hit=(rule,page,quote,problem,fix)=>out.push({rule,page,quote,problem,fix,by:'script'});
    let au=String(meta.Author||'').trim();if(au.startsWith('\u00FE\u00FF')){const b=au.slice(2);au='';for(let i=0;i+1<b.length;i+=2)au+=String.fromCharCode((b.charCodeAt(i)<<8)|b.charCodeAt(i+1));au=au.trim()}
    if(au!=='فريق أكاديمية رمـز')hit('ID-05',0,'','خانة الكاتب في خصائص الـPDF: «'+(au||'فاضية')+'».','اكتب فيها «فريق أكاديمية رمـز».');
    const notA4=pages.filter((p)=>Math.abs(p.w-595)>3||Math.abs(p.h-842)>3).map((p)=>p.n);
    if(notA4.length)hit('ID-10',notA4[0],'','صفحات مو بمقاس A4: '+notA4.join('، ')+'.','اجعل كل الصفحات A4.');
    const snip=(t,i)=>t.slice(Math.max(0,i-30),i+30).replace(/\s+/g,' ');
    pages.forEach((p)=>{for(const m of p.text.matchAll(/[\u2014\u2013]/g))hit('AI-01',p.n,snip(p.text,m.index),'شرطة طويلة في النص.','استخدم الفاصلة أو النقطة أو النقطتين.');
      for(const m of p.text.matchAll(/[\u{1F300}-\u{1FAFF}\u2600-\u26FF\u2B50]/gu))hit('AI-04',p.n,snip(p.text,m.index),'رمز تعبيري (إيموجي).','احذفه.');
      if(/[\u0660-\u0669]/.test(p.text))hit('ID-10',p.n,'','أرقام هندية.','اكتبها 0 1 2.');
      (RULES['ID-04'].patterns||[]).forEach((w)=>{if(p.text.includes(w))hit('ID-04',p.n,w,'الاسم مكتوب غلط.','اكتب «أكاديمية رمـز» بالكشيدة، و«رمـز أتمتة الأعمال».')});
      (RULES['LG-10'].patterns||[]).forEach((w)=>{if(p.text.includes(w.trim()))hit('LG-10',p.n,w.trim(),'المحتوى اسمه «مذكرات».','استبدلها بـ«مذكرة».')})});
    if(part.practiceUrl&&!pages.some((p)=>p.text.replace(/\s/g,'').includes(part.practiceUrl)))hit('ST-03',0,'','رابط التطبيق العملي «'+part.practiceUrl+'» ما لقيناه في النص.','اكتب الرابط في صفحة التطبيق العملي المقفلة.');
    return out}

  function context(memo,part,prev,level){
    const rules=G.categories.map((c)=>'## '+c.id+' '+c.name+'\n'+c.rules.map((r)=>'- '+r.id+' ['+SEV[r.severity]+'] '+r.title+': '+r.rule).join('\n')).join('\n\n');
    const p=(x)=>x?JSON.stringify({n:x.n,verb:x.verb,chapter:x.chapter,topics:x.topics,keys:x.keys,keyPages:x.keyPages,practiceUrl:x.practiceUrl,tools:x.tools,terms:x.terms,glossary:x.glossary,mainExample:x.mainExample}):'لا يوجد (هذا أول جزء)';
    return 'أنت مراجع محتوى في «أكاديمية رمـز». تفحص مذكرة تعليمية على دليل الكتابة الرسمي (الإصدار '+G.version+').\nالجمهور: '+G.audience+
      '\nالمذكرة: «'+memo.title+'» · مستواها: '+level.name+'. حدود المستوى: '+level.maxNewTermsPerPage+' مصطلح جديد في الصفحة كحد أقصى ('+level.maxNewTermsPerPageComparison+' في صفحة مقارنة)، و'+level.maxNewTermsPerPart+' في الجزء، ومتوسط الجملة '+level.avgSentenceWords+' كلمة، وأطول جملة '+level.maxSentenceWords+'. '+level.assumes+
      '\n'+(G.structure?G.structure.rule:'')+
      '\nالجزء المفحوص (المسجّل في الدليل): '+p(part)+'\nالجزء السابق (المنشور، للتحقق من الربط وأرقام الصفحات): '+p(prev)+
      '\nألوان الهوية: '+JSON.stringify(RULES['ID-02'].palette)+'. الخط: Alan Sans فقط.\n\nدليل الكتابة (كل بند: رقمه [درجته] عنوانه: القاعدة):\n'+rules}
  function chunkPrompt(ch,total){
    return 'المهمة الآن: الصور المرفقة هي الصفحات '+ch.map((p)=>p.n).join('، ')+' من '+total+' (بالترتيب نفسه). ومعها النص المستخرج من الـPDF، وقد يكون ترتيب الكلمات العربية فيه مخربطًا، فاعتمد على الصورة في القراءة واستخدم النص للتأكد فقط.\n'+
      ch.map((p)=>'--- نص الصفحة '+p.n+' ---\n'+p.text.slice(0,4000)).join('\n')+
      '\n\nافحص كل صفحة على كل بنود الدليل التي تظهر فيها (الهوية والألوان والخط والشعار، المخططات ورموزها، اللغة والقواعد والإملاء، المصطلحات وتعريفها، العبارات الآلية، الأمثلة، الأرقام والحسابات، الإحالات). كن دقيقًا ومنصفًا: لا تذكر إلا مخالفة واضحة تقدر تقتبسها من الصفحة، ولا تكرر نفس المخالفة لكل صفحة: إذا تكررت في أكثر من صفحة اذكرها مرة وحدة واكتب الصفحات في المشكلة. بحد أقصى 8 مخالفات لكل صفحة، الأهم أولًا. اكتب بعربية بسيطة وقصيرة: الاقتباس أقل من 15 كلمة، والمشكلة والإصلاح جملة وحدة لكل منهما.\n'+
      'أرجع JSON فقط بهذا الشكل:\n{"findings":[{"rule":"رقم البند مثل LG-03","page":رقم,"quote":"النص كما في الصفحة (قصير)","problem":"المشكلة في جملة","fix":"الإصلاح الجاهز في جملة"}],\n"pages":[{"page":رقم,"role":"وظيفة الصفحة (غلاف، أين أنت الآن، تذكّر، افتتاحية الفصل، موضوع NN، حصيلة، تطبيق عملي مقفل، ورقة عمل، اختبر فهمك، مفتاح الإجابات، تمهيد للجزء التالي، غلاف خلفي، أخرى)","title":"العنوان","topic":"اسم الموضوع إن وجد","key":"حرف المفتاح في أسفل الصفحة إن وجد","terms":["المصطلحات الجديدة المعرّفة في بطاقة مفهوم"],"terms_undefined":["مصطلحات تقنية جديدة استُخدمت بلا تعريف"],"refs":["إحالات مثل: الجزء الأول صفحة 9، أو صفحة 22"],"names":["أسماء الحالات أو الأدوات كما كُتبت"],"numbers":["أرقام المثال والحسابات"],"summary":"سطر واحد عن محتوى الصفحة"}]}'}
  function finalPrompt(auto,found,notes,total){
    return 'المهمة الآن: الحكم على الجزء كاملًا ('+total+' صفحة). عندك ملخص كل صفحة، والمخالفات التي وُجدت صفحة صفحة، ونتائج الفحص الآلي.\nملخص الصفحات:\n'+JSON.stringify(notes)+'\nالمخالفات صفحة صفحة:\n'+JSON.stringify(found)+'\nالفحص الآلي:\n'+JSON.stringify(auto)+
      '\n\nافحص الآن البنود التي تحتاج رؤية الجزء كله: ترتيب الأقسام (ST-01)، خمسة مواضيع بأسماء متطابقة (ST-02)، حروف المفاتيح وصفحاتها والكلمة (ST-03)، الحصيلة والتطبيق والتمهيد (ST-04 إلى ST-06)، الربط بالجزء السابق وأرقام صفحاته (LK)، المثال الرئيسي (EX)، اسم واحد للشيء الواحد والأرقام المتطابقة والإحالات (CN)، التمارين وإجاباتها (EV)، وعدد المصطلحات في الجزء والتدرج (LG-04، LV).\nثم راجع قائمة المخالفات: احذف المكرر، واحذف ما لا يخالف الدليل فعلًا. اكتب بعربية بسيطة وقصيرة.\n'+
      'أرجع JSON فقط:\n{"findings":[{"rule":"...","page":رقم أو 0 إذا كانت على الجزء كله,"quote":"...","problem":"...","fix":"..."}],\n"passes":["حتى 12 نقطة قصيرة عن أهم ما جاء مطابقًا، مع الأرقام والصفحات"],\n"summary":"جملتان: الحكم العام وأهم ما يحتاج إصلاح"}'}
  function build(auto,fin,found){
    const all=[...auto,...((fin&&fin.findings)||found)].filter((f)=>f&&RULES[f.rule]).map((f)=>({rule:f.rule,title:RULES[f.rule].title,severity:RULES[f.rule].severity,
      page:+f.page||0,quote:String(f.quote||'').slice(0,300),problem:String(f.problem||'').slice(0,400),fix:String(f.fix||'').slice(0,400),by:f.by||'ai'}));
    const seen=new Set(),findings=all.filter((f)=>{const k=f.rule+'|'+f.page+'|'+f.quote;if(seen.has(k))return false;seen.add(k);return true}).slice(0,80);
    const counts={block:0,major:0,minor:0};findings.forEach((f)=>counts[f.severity]++);
    return{verdict:counts.block||counts.major?'needs_work':'approved',counts,findings,passes:((fin&&fin.passes)||[]).map(String).slice(0,14),summary:String((fin&&fin.summary)||'').slice(0,600)}}

  async function list(){let j;try{const r=await fetch('/api/admin/content',{cache:'no-store'});if(r.status===401)return load();j=await r.json()}catch(_){return}
    const box=$('#cList');box.textContent='';$('#cListS').textContent=me.role==='owner'?'كل الفحوصات من كل الكتّاب، تحت مذكرتها وجزئها. افتح التقرير، ثم اعتمده أو رجّعه للكاتب.':'فحوصاتك أنت، تحت مذكرتها وجزئها. المالك يشوفها ويعتمدها.';
    if(!j.rows.length){box.append(el('p','empty','ما فيه فحوصات للحين. ارفع أول مذكرة من فوق.'));return}
    // memos the guidelines know come first in their order (the first memo, the second…); new ones after, oldest first
    const memos=[];j.rows.slice().reverse().forEach((s)=>{if(!memos.includes(s.memo))memos.push(s.memo)});
    const rank=(m)=>{const i=G?G.memos.findIndex((x)=>x.slug===m):-1;return i>=0?i:100+memos.indexOf(m)};memos.sort((a,b)=>rank(a)-rank(b));
    memos.forEach((slug,k)=>{const rows=j.rows.filter((s)=>s.memo===slug),g=el('section','mgrp'),h=el('h3'),i=G?G.memos.findIndex((x)=>x.slug===slug):-1;
      const known=i>=0?G.memos[i]:null,lv=known&&G.levels.find((l)=>l.id===known.level);
      const ord=i>=0?i+1:G.memos.length+memos.filter((m)=>rank(m)>=100).indexOf(slug)+1;h.append(el('small',null,'المذكرة '+(ORD[ord]||ord)),document.createTextNode(memoTitle(slug)));if(lv)h.append(el('span','lv',lv.name));
      if(!known)h.append(el('span','lv','ما هي في الدليل للحين'));g.append(h);
      [...new Set(rows.map((s)=>s.part))].sort((a,b)=>a-b).forEach((n)=>{const pr=rows.filter((s)=>s.part===n),pg=el('div','pgrp'),l=el('div','list');
        pg.append(el('h4',null,partOnly(slug,n)+' · '+(pr.length===1?'نسخة وحدة':pr.length+' نسخ')));
        pr.forEach((s,v)=>{const row=el('div','row crow'),who=el('div','who');row.tabIndex=0;row.setAttribute('role','button');
          const b=el('b');b.append(el('span','ver','نسخة '+(pr.length-v)),document.createTextNode(when(s.at)));who.append(b);const meta=el('div','meta');
          meta.append(el('span',null,s.pages+' صفحة'));if(me.role==='owner')meta.append(el('span',null,'· '+s.by));
          const c=s.counts||{};meta.append(el('span',null,'· '+(c.block||0)+' مانع، '+(c.major||0)+' مهم'));who.append(meta);
          row.append(who,el('span','stt '+s.status,ST[s.status]||s.status));const go=()=>openItem(s.id);row.addEventListener('click',go);row.addEventListener('keydown',(e)=>{if(e.key==='Enter')go()});l.append(row)});
        pg.append(l);g.append(pg)});
      box.append(g)})}

  async function openItem(id){let j;try{const r=await fetch('/api/admin/content/item?id='+encodeURIComponent(id),{cache:'no-store'});j=await r.json()}catch(_){return}
    if(!j.ok)return;cur=j.item;show2(cur);$('#cRep').scrollIntoView({behavior:'smooth'})}
  function show2(s){const r=s.report||{};$('#cRep').hidden=false;$('#cRepT').textContent=partName(s.memo,s.part);
    $('#cRepS').textContent=s.pages+' صفحة · دليل '+(s.guidelines||'')+' · '+when(s.at)+(me.role==='owner'?' · '+s.by:'')+(s.reviewed_by?' · راجعه '+s.reviewed_by:'');
    const v=$('#cVerdict'),ok=r.verdict==='approved',h=el('h3');v.textContent='';
    h.append(document.createTextNode(ok?'مطابق للدليل ':'يحتاج تعديل '),el('em',null,ok?'جاهز لاعتماد المالك':((r.counts||{}).block?r.counts.block+' مانع':(r.counts||{}).major+' مهم')));
    v.append(h,el('p',null,r.summary||(r.partial?'الحكم على الجزء كامل ما اكتمل، فهذا التقرير من فحص الصفحات وحده. ترتيب الأقسام والمفاتيح والربط ما انفحصت.':'')));
    if(r.cost!=null)v.append(el('p',null,'تكلفة هذا الفحص تقريبًا: '+Number(r.cost).toFixed(2)+' دولار'+(r.reused?' · '+r.reused+' خطوة جات من فحص سابق بدون تكلفة':'')));
    if(r.detected&&r.detected.sure===false)v.append(el('p',null,'تنبيه: Claude ما كان متأكد من المذكرة والجزء ('+(r.detected.why||'')+'). إذا التصنيف غلط، أعد الرفع بعد ما يكون الغلاف واضح.'));
    if(r.skipped&&r.skipped.length)v.append(el('p',null,'تنبيه: صفحات ما قدرنا نفحصها: '+r.skipped.join('، ')+'. راجعها بنفسك أو أعد الفحص.'));const c=el('div','cnt');
    [['block','مانع'],['major','مهم'],['minor','تحسين']].forEach(([k,t])=>{const sp=el('span');sp.append(el('b',null,String((r.counts||{})[k]||0)),document.createTextNode(' '+t));c.append(sp)});
    c.append(el('span','stt '+s.status,ST[s.status]||''));v.append(c);
    $('#cOwner').hidden=false;$('#cApprove').hidden=$('#cReturn').hidden=me.role!=='owner';
    const g=$('#cGroups');g.textContent='';
    ['block','major','minor'].forEach((sev)=>{const fs=(r.findings||[]).filter((f)=>f.severity===sev).sort((a,b)=>a.page-b.page);if(!fs.length)return;
      g.append(el('h3','grp',SEV[sev]+' ('+fs.length+')'));
      fs.forEach((f)=>{const d=el('div','fd'),hd=el('div','hd');hd.append(el('span','pg',f.page?'ص'+f.page:'الجزء كله'),el('h4',null,f.title),el('span','sv '+f.severity,f.rule));d.append(hd);
        if(f.quote)d.append(el('q',null,f.quote));if(f.problem)d.append(el('p',null,f.problem));if(f.fix)d.append(el('p','fx',f.fix));g.append(d)})});
    const ps=$('#cPass');ps.textContent='';(r.passes||[]).forEach((t)=>ps.append(el('li',null,t)));$('#cPassW').hidden=!(r.passes||[]).length}
  const setSt=async(status)=>{if(!cur)return;const j=await post('content/status',{id:cur.id,status});if(j.ok){cur.status=status;show2(cur);list()}};
  $('#cApprove').addEventListener('click',()=>setSt('approved'));$('#cReturn').addEventListener('click',()=>setSt('returned'));
  $('#cDel').addEventListener('click',async()=>{if(!cur||!confirm('تحذف تقرير «'+cur.title+'»؟'))return;const j=await post('content/delete',{id:cur.id});if(j.ok){cur=null;$('#cRep').hidden=true;list()}});
  return{open};
'''
ADMIN_HTML = ADMIN_HTML.replace('__CONTENT_JS__', CONTENT_JS)


def cmd_serve(a):
    db_open(a.db).close()
    token = load_token(a.admin_token_file)
    srv = ThreadingHTTPServer(('127.0.0.1', a.port), make_handler(a.db, token, a.api_key_file, a.sms_key_file))
    con = db_open(a.db)
    gate, sender = setting(con, 'login_gate') == 'on', sender_of(con)
    con.close()
    print(f'academy-subscribe on 127.0.0.1:{a.port}, db {a.db}, admin page {"on" if token else "off (no token)"}, '
          f'content checks {"on" if load_api_key(a.api_key_file) else "off (no API key)"}, '
          f'readers\' login {"locked" if gate else "open"} (SMS {"ready" if load_sms_key(a.sms_key_file) and sender else "not set up"})', flush=True)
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


ROLE_AR = {'owner': 'مالك', 'member': 'عضو', 'writer': 'كاتب محتوى'}


def cmd_users(a):
    con = db_open(a.db)
    users, links = team(con)
    for x in users:
        print(f"  • {x['name']} — {ROLE_AR.get(x['role'], x['role'])} (من {x['created_at']} UTC)")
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


def cmd_login(a):
    """the readers' login from the server: --on/--off the lock, --sender the Taqnyat sender name, --test a number"""
    con = db_open(a.db)
    if a.sender:
        sender = norm_sender(a.sender)
        if not sender:
            sys.exit('اسم المرسل لازم مثل ما هو في حساب تقنيات: 2–11 حرف إنجليزي أو رقم.')
        set_setting(con, 'sms_sender', sender)
        log(con, SERVER, 'login-sender', sender)
    if a.test:
        phone, key = norm_phone(a.test), load_sms_key(a.sms_key_file)
        if not phone or not phone.startswith('+9665'):
            sys.exit('رقم جوال سعودي فقط (05XXXXXXXX).')
        if not key or not sender_of(con):
            sys.exit('ناقص: مفتاح تقنيات (install.sh --sms-key) أو اسم المرسل (--sender).')
        ok, why = send_sms(key, sender_of(con), phone, 'رسالة تجربة من أكاديمية رمـز: الربط مع تقنيات شغّال.')
        if not ok:
            set_setting(con, 'sms_last_error', now_s() + ' ' + why)
        print('انرسلت رسالة التجربة. تأكد إنها وصلت لجوالك.' if ok else 'ما انرسلت: ' + why)
        if not ok:
            sys.exit(1)
    if a.on or a.off:
        if a.on and not (load_sms_key(a.sms_key_file) and sender_of(con)):
            sys.exit('ما نقفل المذكرات قبل ما يكون الإرسال جاهز (المفتاح واسم المرسل).')
        set_setting(con, 'login_gate', 'on' if a.on else 'off')
        log(con, SERVER, 'login-gate', 'on' if a.on else 'off')
    print(f"الدخول: {'مطلوب لقراءة الأجزاء' if setting(con, 'login_gate') == 'on' else 'مو مطلوب (المذكرات مفتوحة)'} · "
          f"اسم المرسل: {sender_of(con) or '—'} · رسائل اليوم: {sms_today(con)} · "
          f"القرّاء: {con.execute('SELECT COUNT(*) FROM readers').fetchone()[0]}")


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = p.add_subparsers(dest='cmd', required=True)
    for name in ('serve', 'export', 'stats', 'remove', 'owner-link', 'users', 'remove-user', 'login'):
        s = sub.add_parser(name)
        s.add_argument('--db', required=True)
        if name == 'serve':
            s.add_argument('--port', type=int, default=8740)
            s.add_argument('--admin-token-file')
            s.add_argument('--api-key-file')
            s.add_argument('--sms-key-file')
        if name == 'remove':
            s.add_argument('--phone', required=True)
        if name in ('owner-link', 'remove-user'):
            s.add_argument('--name', required=True)
        if name == 'login':
            g = s.add_mutually_exclusive_group()
            g.add_argument('--on', action='store_true')
            g.add_argument('--off', action='store_true')
            s.add_argument('--sender')
            s.add_argument('--test', metavar='05XXXXXXXX')
            s.add_argument('--sms-key-file')
    a = p.parse_args()
    {'serve': cmd_serve, 'export': cmd_export, 'stats': cmd_stats, 'remove': cmd_remove,
     'owner-link': cmd_owner_link, 'users': cmd_users, 'remove-user': cmd_remove_user, 'login': cmd_login}[a.cmd](a)
