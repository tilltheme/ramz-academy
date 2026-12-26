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
  python3 app.py backup      --db ...                  # a copy of the database now, in backups/ beside it (the 14 newest kept)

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

Admin page, 23 Dec 2026 (owner: «احترافية شكلًا وتشغيلًا»): a side menu (a bar at the bottom on a phone) with «الرئيسية»
(an overview for each role), «المسجّلين» (filters by interest, period and «تواصلنا معه», pages of 50, Excel of what is
shown), «المحتوى», «الفريق», «السجل» (every action, filtered by person, kind and period) and «النظام» (keys, backups).
Backups: once a day the service copies the database (sqlite3 backup API, consistent while in use) to backups/ beside it
and keeps the 14 newest; owners can take one now and download it, which is logged. The copy holds the list and the team's
password hashes: it is for the owners only.

Stored per person: name, phone (normalised, e.g. +966501234567), interests, the consent text version, the page they
signed up on, and the time. No IP address is stored (it is only held in memory, briefly, to slow down abuse).
"""
import argparse, base64, csv, hashlib, hmac, io, json, os, re, secrets, smtplib, sqlite3, ssl, sys, threading, time, unicodedata, urllib.error, urllib.parse, urllib.request
from email.message import EmailMessage
from email.utils import formataddr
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

ROLES = ('owner', 'member', 'writer', 'reviewer', 'tasker')
CONTENT_ROLES = ('owner', 'writer', 'reviewer')                 # who sees «المحتوى»
REVIEW_ROLES = ('owner', 'reviewer')                            # who sees every report, approves, sends back, sets a finding aside
CONTENT_ONLY = ('writer', 'reviewer', 'tasker')                 # never the signup list, the team or the log
TASK_DAYS = 400                                                  # a done task stays this long, then goes
TASK_STALE = 3                                                   # days without an update before a task «needs follow-up»
PRIORITIES = ('high', 'normal', 'low')
BACKUP_KEEP = 14                                                 # daily copies of the database kept beside it
LOG_PAGE = 50
ROUND0 = 'الجزء الثاني من «أتمتة الأعمال من الصفر»'     # the round «تواصلنا معه» began with (the part sent by hand on 25 Dec)
# the ready message the «واتساب» button in the signup list opens with (the owner edits it from the list); {الاسم} = the person's first name
WA_TEXT = ('صباح الخير ☀️\n\nيسعدنا نشاركك *الجزء الثاني* من مذكرة «أتمتة الأعمال من الصفر» ✨\n*تحليل العمليات وتصميم سير العمل*\n\n'
           'فيه تتعرّف على شغلك خطوة خطوة، وتلقى طريقة أسهل تريّحك من المهام المتكررة 😊\n\nتقدر تبدأ من هنا 👇\n'
           'https://academy.ramz.net.sa/memos/automation-from-zero/part-2/\n\nقراءة ممتعة 🧡\n*أكاديمية رمـز*')


def wa_text_for(old, d, url, first):
    """the ready WhatsApp message for a part just published from the platform: the same shape as the owner's, his greeting kept"""
    greet = (old or WA_TEXT).split('\n', 1)[0].strip() or 'صباح الخير ☀️'
    what = (f"مذكرة جديدة: *«{d.get('memoTitle', '')}»*" if first else f"*{d.get('partName', '')}* من مذكرة «{d.get('memoTitle', '')}»")
    sub = str(d.get('subtitle') or d.get('title') or '').strip()
    return (f"{greet}\n\nيسعدنا نشاركك {what} ✨\n" + (f"*{sub}*\n" if sub else '') +
            f"\nخطوة جديدة تقرّبك من شغل أسهل وأذكى 😊\n\nتقدر تبدأ من هنا 👇\n{url}\n\nقراءة ممتعة 🧡\n*أكاديمية رمـز*")
# the log's filter: each kind of action and the actions it holds
LOG_KINDS = {'subs': ('remove', 'export', 'contacted', 'wa-text', 'round'), 'content': ('content-check', 'content-approved', 'content-returned', 'content-delete', 'page-draft', 'page-publish', 'page-unpublish'),
             'team': ('invite', 'join', 'reset', 'cancel', 'remove-user', 'owner-link', 'password', 'disable', 'enable', 'signout'),
             'login': ('login-gate', 'login-sender', 'login-test', 'login-cap'), 'system': ('backup', 'backup-download', 'claude-cap', 'notify', 'mail-test'),
             'announce': ('announce', 'announce-cancel'), 'tasks': ('task-new', 'task-done', 'task-delete', 'task-nudge', 'task-edit')}
HERE = os.path.dirname(os.path.abspath(__file__))
# beside the app on the server (install.sh copies it); in the repository, from studio/guidelines
GUIDELINES = next((f for f in (os.path.join(HERE, 'guidelines.json'), os.path.join(HERE, '..', '..', 'studio', 'guidelines', 'guidelines.json')) if os.path.exists(f)), os.path.join(HERE, 'guidelines.json'))
CONTENT_MAX_BODY = 12 * 1024 * 1024                             # a check: the rules, a prompt and up to 5 page images
API_URL = os.environ.get('ACADEMY_API_URL', 'https://api.anthropic.com/v1/messages')
API_VERSION = '2026-10-21'
MODEL = 'claude-opus-5-5'
ASK_RATE = (120, 3600)                                          # Claude calls per person per hour (a 24-page check ≈ 8)
ASK_AT_ONCE = threading.Semaphore(4)                            # at most 4 calls in flight (~1.5 MB each): the service has little memory
STATIC = {'/admin/pdf.min.js': 'vendor/pdf.min.js', '/admin/pdf.worker.min.js': 'vendor/pdf.worker.min.js'}
STARTED = time.time()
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
    if 'contacted_at' not in [r[1] for r in con.execute('PRAGMA table_info(subscribers)')]:   # «تواصلنا معه» (23 Dec)
        con.execute('ALTER TABLE subscribers ADD COLUMN contacted_at TEXT')
    # «تواصلنا معه» by round (26 Dec): contacted_at = this round; contact_log keeps every round, so a new part opens a new round
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='contact_log'").fetchone():
        con.execute('CREATE TABLE contact_log (phone TEXT NOT NULL, round TEXT NOT NULL, at TEXT NOT NULL, by TEXT, PRIMARY KEY (phone, round))')
        con.execute("INSERT OR IGNORE INTO contact_log SELECT phone, ?, contacted_at, '' FROM subscribers WHERE contacted_at IS NOT NULL", (ROUND0,))
    # who did what on the admin page (deletions keep only a masked number, so the person is really gone)
    con.execute('CREATE TABLE IF NOT EXISTS admin_log (at TEXT NOT NULL, user TEXT NOT NULL, action TEXT NOT NULL, detail TEXT)')
    # the team: who can sign in, their one-time links (only a hash of the code is kept), and open sessions (hashed too)
    users_sql = '''CREATE TABLE IF NOT EXISTS users (name TEXT PRIMARY KEY, role TEXT NOT NULL CHECK (role IN ('owner','member','writer','reviewer','tasker')),
        pw TEXT NOT NULL, created_at TEXT NOT NULL, created_by TEXT, display TEXT, last_login TEXT, disabled INTEGER NOT NULL DEFAULT 0, phone TEXT, email TEXT)'''
    old = con.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
    if old and "'tasker'" not in old[0]:        # a new role (or the columns after it): rebuild with the wider check, same rows
        cols = ','.join(r[1] for r in con.execute('PRAGMA table_info(users)'))
        con.executescript('BEGIN; ' + users_sql.replace('users (', 'users_new (', 1) + f'; INSERT INTO users_new ({cols}) SELECT {cols} FROM users; '
                          'DROP TABLE users; ALTER TABLE users_new RENAME TO users; COMMIT;')
    con.execute(users_sql)
    if 'email' not in [r[1] for r in con.execute('PRAGMA table_info(users)')]:   # alerts by email (owner, 23 Dec)
        con.execute('ALTER TABLE users ADD COLUMN email TEXT')
    # «المهام» (owner, 26 Dec): each person's academy tasks, how far along, and the updates on the way
    con.execute('''CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY, title TEXT NOT NULL, notes TEXT, who TEXT NOT NULL, by TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, due TEXT, progress INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'todo')''')
    con.execute('CREATE TABLE IF NOT EXISTS task_notes (task INTEGER NOT NULL, by TEXT NOT NULL, at TEXT NOT NULL, text TEXT, progress INTEGER)')
    tcols = [r[1] for r in con.execute('PRAGMA table_info(tasks)')]
    for col, typ in (('priority', "TEXT NOT NULL DEFAULT 'normal'"), ('start', 'TEXT'), ('checklist', 'TEXT'), ('nudge', 'TEXT'), ('nudge_at', 'TEXT'),
                     ('nudge_by', 'TEXT'), ('done_at', 'TEXT')):
        if col not in tcols:
            con.execute(f'ALTER TABLE tasks ADD COLUMN {col} {typ}')
    if 'kind' not in [r[1] for r in con.execute('PRAGMA table_info(task_notes)')]:
        con.execute("ALTER TABLE task_notes ADD COLUMN kind TEXT NOT NULL DEFAULT 'update'")   # update | comment | nudge | edit
    # report comments between the writer and the reviewers, and what Claude spent (for the month's cap)
    con.execute('CREATE TABLE IF NOT EXISTS comments (sub TEXT NOT NULL, by TEXT NOT NULL, at TEXT NOT NULL, text TEXT NOT NULL)')
    con.execute('CREATE TABLE IF NOT EXISTS spend (at TEXT NOT NULL, user TEXT NOT NULL, cost REAL NOT NULL)')
    # «الإعلانات»: a WhatsApp message to the people who asked for this kind of news, sent an hour after it is made (time to cancel)
    con.execute('''CREATE TABLE IF NOT EXISTS announcements (id TEXT PRIMARY KEY, interest TEXT NOT NULL, title TEXT NOT NULL, url TEXT NOT NULL,
        by TEXT NOT NULL, at TEXT NOT NULL, send_at TEXT NOT NULL, status TEXT NOT NULL, sent INTEGER NOT NULL DEFAULT 0,
        failed INTEGER NOT NULL DEFAULT 0, done_at TEXT, error TEXT, source TEXT)''')
    if 'line' not in [r[1] for r in con.execute('PRAGMA table_info(announcements)')]:   # the short line under the title
        con.execute('ALTER TABLE announcements ADD COLUMN line TEXT')
    # «صفحة القراءة» made from an approved PDF: its data (JSON) while it is a draft, then published (phase 2 of publishing from the platform)
    con.execute('''CREATE TABLE IF NOT EXISTS pages (sub TEXT PRIMARY KEY, memo TEXT NOT NULL, part INTEGER NOT NULL, data TEXT NOT NULL,
        by TEXT NOT NULL, at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft', published_at TEXT, published_by TEXT)''')
    con.execute('CREATE TABLE IF NOT EXISTS announce_sent (ann TEXT NOT NULL, phone TEXT NOT NULL, at TEXT NOT NULL, ok INTEGER NOT NULL, PRIMARY KEY (ann, phone))')
    # Claude's answers, kept 14 days: the same step of the same file asked again (a retry after a stop) is answered from
    # here, at no cost
    con.execute('CREATE TABLE IF NOT EXISTS ask_cache (key TEXT PRIMARY KEY, text TEXT NOT NULL, at TEXT NOT NULL)')
    con.execute("DELETE FROM ask_cache WHERE at < datetime('now','-14 days')")
    # the content platform: one row per check, with its report (JSON)
    con.execute('''CREATE TABLE IF NOT EXISTS submissions (id TEXT PRIMARY KEY, title TEXT NOT NULL, memo TEXT NOT NULL, part INTEGER NOT NULL,
        pages INTEGER NOT NULL, file TEXT, by TEXT NOT NULL, at TEXT NOT NULL, status TEXT NOT NULL, guidelines TEXT, report TEXT NOT NULL,
        reviewed_by TEXT, reviewed_at TEXT)''')
    if 'decisions' not in [r[1] for r in con.execute('PRAGMA table_info(submissions)')]:   # findings set aside, with the reason
        con.execute('ALTER TABLE submissions ADD COLUMN decisions TEXT')
    con.execute('''CREATE TABLE IF NOT EXISTS links (code_hash TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('invite','reset')), created_at TEXT NOT NULL, created_by TEXT, expires_at TEXT NOT NULL)''')
    con.execute('CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL)')
    # the person's own name beside the username the page chose (23 Dec: «ramz001», «ramz002»…)
    for tbl in ('users', 'links'):
        if 'display' not in [r[1] for r in con.execute(f'PRAGMA table_info({tbl})')]:
            con.execute(f'ALTER TABLE {tbl} ADD COLUMN display TEXT')
    # readers' login: who signed in (the number only), the code waiting for each number (hashed), and open sessions (hashed)
    con.execute('CREATE TABLE IF NOT EXISTS readers (phone TEXT PRIMARY KEY, created_at TEXT NOT NULL, last_at TEXT NOT NULL)')
    con.execute('''CREATE TABLE IF NOT EXISTS reader_codes (phone TEXT PRIMARY KEY, code_hash TEXT NOT NULL, sent_at TEXT NOT NULL,
        expires_at TEXT NOT NULL, tries INTEGER NOT NULL DEFAULT 0)''')
    con.execute('CREATE TABLE IF NOT EXISTS reader_sessions (token_hash TEXT PRIMARY KEY, phone TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL)')
    con.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
    con.commit()
    return con


def read_rows(con):
    rnd = current_round(con)
    before = {}
    for ph, r in con.execute('SELECT phone, round FROM contact_log WHERE round<>? ORDER BY at', (rnd,)):
        before.setdefault(ph, []).append(r)
    return [dict(zip(('phone', 'name', 'interests', 'source', 'created_at', 'updated_at', 'contacted_at'), r), before=before.get(r[0], [])) for r in
            con.execute('SELECT phone,name,interests,source,created_at,updated_at,contacted_at FROM subscribers ORDER BY created_at DESC')]


def current_round(con):
    return setting(con, 'round', ROUND0)


def new_round(con, label):
    """a new thing to tell people about: everyone waits again; who was told about the last round stays in contact_log"""
    label = ' '.join(str(label or '').split())[:80]
    if not label or label == current_round(con):
        return False
    set_setting(con, 'round', label)
    con.execute('UPDATE subscribers SET contacted_at=NULL')
    con.commit()
    return True


def sub_filter(q):
    """the list's filter from a query string: i=interest, days=N, st=contacted|waiting"""
    q = urllib.parse.parse_qs(q)
    i = (q.get('i') or [''])[0]
    st = (q.get('st') or [''])[0]
    try:
        days = max(0, min(3650, int((q.get('days') or ['0'])[0])))
    except ValueError:
        days = 0
    where, args = [], []
    if i in INTERESTS:
        where.append("','||interests||',' LIKE ?")
        args.append(f'%,{i},%')
    if days:
        where.append(f"created_at >= datetime('now','-{days} days')")
    if st == 'contacted':
        where.append('contacted_at IS NOT NULL')
    elif st == 'waiting':
        where.append('contacted_at IS NULL')
    return (' WHERE ' + ' AND '.join(where)) if where else '', args


# ---------------- backups ----------------
def files_dir(db_path, sid):
    """one folder per checked file: the PDF itself and the pictures cut from it for its reading page"""
    return os.path.join(os.path.dirname(os.path.abspath(db_path)), 'files', sid)


def backup_dir(db_path):
    return os.path.join(os.path.dirname(os.path.abspath(db_path)), 'backups')


def backups(db_path):
    d = backup_dir(db_path)
    try:
        names = sorted((n for n in os.listdir(d) if re.fullmatch(r'academy-\d{8}(-\d{4})?\.db', n)), reverse=True)
    except OSError:
        return []
    out = []
    for n in names:
        st = os.stat(os.path.join(d, n))
        out.append({'name': n, 'size': st.st_size, 'at': datetime.fromtimestamp(st.st_mtime, timezone.utc).strftime('%Y-%m-%d %H:%M:%S')})
    return out


def make_backup(db_path, daily=False):
    """a consistent copy (sqlite3 backup API) in backups/; daily → one a day (academy-YYYYMMDD.db), else stamped with the time"""
    d = backup_dir(db_path)
    os.makedirs(d, mode=0o700, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d' if daily else '%Y%m%d-%H%M')
    name = f'academy-{stamp}.db'
    path = os.path.join(d, name)
    if daily and os.path.exists(path):
        return None
    tmp = path + '.part'
    src, dst = sqlite3.connect(db_path, timeout=10), sqlite3.connect(tmp)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    for old in backups(db_path)[BACKUP_KEEP:]:
        try:
            os.remove(os.path.join(d, old['name']))
        except OSError:
            pass
    return name


def backup_daily(db_path):
    while True:
        try:
            make_backup(db_path, daily=True)
        except Exception as e:                                       # never take the service down for a backup
            print(f'backup failed: {e!r}', file=sys.stderr, flush=True)
        time.sleep(3600)


def mask(phone):
    return phone[:6] + '•••' + phone[-4:] if len(phone) > 10 else '•••'


def log(con, user, action, detail=''):
    con.execute('INSERT INTO admin_log VALUES (?,?,?,?)', (now_s(), user, action, detail))
    con.commit()


def safe(v):   # a cell that starts like a formula is shown as text in Excel
    v = str(v)
    return "'" + v if v[:1] in ('=', '+', '-', '@') else v


def export_csv(con, where='', args=()):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(['الاسم', 'الجوال', 'واتساب', 'الاهتمامات', 'صفحة التسجيل', 'تاريخ التسجيل (UTC)', 'آخر تحديث (UTC)', 'نسخة الموافقة'])
    for phone, name, ints, ver, src, c, u in con.execute('SELECT phone,name,interests,consent_version,source,created_at,updated_at FROM subscribers' + where + ' ORDER BY created_at', args):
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


# the team's usernames come from the person's own name (owner, 23 Dec): 3 letters of the first name + 2 of the second, in
# English («سارة العتيبي» → sarot). Common names and family names are spelled the way people in Saudi Arabia write them; anything
# else is spelled letter by letter.
NAME_EN = {
    'محمد': 'mohammed', 'احمد': 'ahmed', 'محمود': 'mahmoud', 'مصطفى': 'mustafa', 'عبدالله': 'abdullah', 'عبدالرحمن': 'abdulrahman',
    'عبدالعزيز': 'abdulaziz', 'عبدالمجيد': 'abdulmajeed', 'عبدالاله': 'abdulelah', 'عبدالملك': 'abdulmalik', 'عبدالكريم': 'abdulkarim',
    'عبدالرحيم': 'abdulrahim', 'عبدالمحسن': 'abdulmohsen', 'عبدالهادي': 'abdulhadi', 'عبدالوهاب': 'abdulwahab', 'عبدالسلام': 'abdulsalam',
    'خالد': 'khalid', 'فهد': 'fahad', 'فيصل': 'faisal', 'سلطان': 'sultan', 'سلمان': 'salman', 'سعود': 'saud', 'سعد': 'saad', 'سعيد': 'saeed',
    'ناصر': 'nasser', 'منصور': 'mansour', 'تركي': 'turki', 'بندر': 'bandar', 'ماجد': 'majed', 'ياسر': 'yasser', 'حسن': 'hassan',
    'حسين': 'hussain', 'علي': 'ali', 'عمر': 'omar', 'عثمان': 'othman', 'يوسف': 'yousef', 'ابراهيم': 'ibrahim', 'اسماعيل': 'ismail',
    'مشاري': 'mishari', 'نايف': 'naif', 'بدر': 'badr', 'راشد': 'rashid', 'وليد': 'waleed', 'هشام': 'hisham', 'طلال': 'talal',
    'زياد': 'ziyad', 'مهدي': 'mahdi', 'نواف': 'nawaf', 'متعب': 'mutaib', 'مشعل': 'mishal', 'عادل': 'adel', 'عماد': 'emad', 'حمد': 'hamad',
    'حامد': 'hamed', 'صالح': 'saleh', 'رائد': 'raed', 'مازن': 'mazen', 'ريان': 'rayan', 'يزيد': 'yazeed', 'عبدالمحسن': 'abdulmohsen',
    'انس': 'anas', 'اياد': 'eyad', 'مالك': 'malik', 'نادر': 'nader', 'باسل': 'basel', 'هاني': 'hani', 'رامي': 'rami', 'سامي': 'sami',
    'سارة': 'sara', 'ساره': 'sara', 'نورة': 'noura', 'نوره': 'noura', 'نور': 'noor', 'ريم': 'reem', 'لمى': 'lama', 'هند': 'hind',
    'مريم': 'maryam', 'فاطمة': 'fatimah', 'فاطمه': 'fatimah', 'عائشة': 'aisha', 'عايشة': 'aisha', 'خديجة': 'khadija', 'منيرة': 'munira',
    'حصة': 'hessa', 'نوف': 'nouf', 'شهد': 'shahad', 'رغد': 'raghad', 'جود': 'joud', 'دانة': 'dana', 'دانه': 'dana', 'هيفاء': 'haifa',
    'امل': 'amal', 'اسماء': 'asma', 'منى': 'mona', 'هيا': 'haya', 'العنود': 'alanoud', 'الجوهرة': 'aljohara', 'لطيفة': 'latifa',
    'مها': 'maha', 'رهف': 'rahaf', 'غادة': 'ghada', 'وعد': 'waad', 'شوق': 'shouq', 'لين': 'leen', 'جنى': 'jana', 'ليان': 'layan',
    'رنا': 'rana', 'سلمى': 'salma', 'ندى': 'nada', 'هدى': 'huda', 'بشاير': 'bashayer', 'مهجه': 'mahja', 'مهجة': 'mahja', 'ابتسام': 'ebtisam',
    'العتيبي': 'alotaibi', 'القحطاني': 'alqahtani', 'الشهري': 'alshehri', 'الغامدي': 'alghamdi', 'الدوسري': 'aldosari', 'الحربي': 'alharbi',
    'الزهراني': 'alzahrani', 'المطيري': 'almutairi', 'العنزي': 'alanazi', 'الشمري': 'alshammari', 'السبيعي': 'alsubaie', 'الصبحي': 'alsubhi',
    'المالكي': 'almalki', 'الرشيدي': 'alrashidi', 'الجهني': 'aljohani', 'البلوي': 'albalawi', 'العمري': 'alomari', 'الشهراني': 'alshahrani',
    'اليامي': 'alyami', 'الهاجري': 'alhajri', 'المري': 'almarri', 'الخالدي': 'alkhalidi', 'السهلي': 'alsahli', 'العسيري': 'alasiri',
    'الأحمري': 'alahmari', 'الاحمري': 'alahmari', 'الفيفي': 'alfaifi', 'الثبيتي': 'althubaiti', 'السلمي': 'alsulami', 'المالك': 'almalik',
    'العمر': 'alomar', 'الراشد': 'alrashed', 'السعود': 'alsaud', 'الشريف': 'alsharif', 'الحسن': 'alhassan', 'العلي': 'alali',
    'الخليفة': 'alkhalifa', 'النعيمي': 'alnuaimi', 'الكعبي': 'alkaabi', 'البقمي': 'albuqami', 'الوادعي': 'alwadai', 'القرني': 'alqarni',
    'الزهراني': 'alzahrani', 'العتيق': 'alateeq', 'الدخيل': 'aldakhil', 'الفهد': 'alfahad', 'المحمد': 'almohammed', 'الصالح': 'alsaleh',
    'طارق': 'tariq', 'وجدان': 'wijdan', 'سلوى': 'salwa', 'بشرى': 'bushra', 'لولوة': 'lulwa', 'لولوه': 'lulwa', 'غدير': 'ghadeer', 'عبير': 'abeer', 'اريج': 'areej', 'عهود': 'ohoud',
    'مشاعل': 'mashael', 'نجلاء': 'najla', 'بسمة': 'basma', 'وفاء': 'wafa', 'سمر': 'samar', 'اروى': 'arwa', 'روان': 'rawan', 'ريما': 'reema',
    'كريم': 'karim', 'وائل': 'wael', 'جمال': 'jamal', 'كمال': 'kamal', 'طارق': 'tariq', 'عمار': 'ammar', 'معاذ': 'muath', 'اسامة': 'osama',
    'حمزة': 'hamza', 'زيد': 'zaid', 'سيف': 'saif', 'غازي': 'ghazi', 'فارس': 'fares', 'مروان': 'marwan', 'رياض': 'riyadh', 'عزيز': 'aziz'}
AR_EN = {'ا': 'a', 'أ': 'a', 'إ': 'e', 'آ': 'a', 'ب': 'b', 'ت': 't', 'ث': 'th', 'ج': 'j', 'ح': 'h', 'خ': 'kh', 'د': 'd', 'ذ': 'th', 'ر': 'r',
         'ز': 'z', 'س': 's', 'ش': 'sh', 'ص': 's', 'ض': 'd', 'ط': 't', 'ظ': 'z', 'ع': 'a', 'غ': 'gh', 'ف': 'f', 'ق': 'q', 'ك': 'k', 'ل': 'l',
         'م': 'm', 'ن': 'n', 'ه': 'h', 'ة': 'a', 'و': 'o', 'ي': 'i', 'ى': 'a', 'ء': '', 'ئ': 'e', 'ؤ': 'o'}


def name_en(word):
    """one Arabic or English word → lowercase Latin letters"""
    w = re.sub(r'[\u064B-\u0652\u0640]', '', word)                       # no tashkeel, no kashida
    if re.fullmatch(r'[A-Za-z\'-]+', w):
        return re.sub(r'[^a-z]', '', w.lower())
    key = re.sub('[أإآ]', 'ا', w)
    if w in NAME_EN or key in NAME_EN:
        return NAME_EN.get(w) or NAME_EN[key]
    out, i = '', 0
    if w.startswith('ال') and len(w) > 3:                               # the family «ال» → al
        out, w = 'al', w[2:]
    if w.startswith('عبد') and len(w) > 4:
        return out + 'abdul' + name_en(w[3:]).removeprefix('al')
    for k, ch in enumerate(w):
        t = AR_EN.get(ch, '')
        if ch == 'و' and (k == 0 or (k + 1 < len(w) and w[k + 1] in 'اوي')):
            t = 'w'
        if ch == 'ي' and (k == 0 or (k + 1 < len(w) and w[k + 1] in 'اوي')):
            t = 'y'
        out += t
        # a short vowel between two consonants that Arabic leaves unwritten
        nxt = AR_EN.get(w[k + 1], '') if k + 1 < len(w) else ''
        if k == 0 and t and t[-1] not in 'aeiou' and nxt and nxt[0] not in 'aeiou' and ch not in 'وي':
            out += 'a'
    # a word that ends in two consonants gets the vowel Arabic leaves out: katb → katib, daghthr → daghthir
    m = re.search(r'([^aeiou])((?:th|sh|kh|gh|dh|[^aeiou]))$', out)
    if m and len(out) > 3 and not re.search(r'(th|sh|kh|gh|dh)$', out[:m.end(1)]) and m.group(1) not in 'wy':
        out = out[:m.start(2)] + 'i' + out[m.start(2):]
    return re.sub(r'(.)\1{2,}', r'\1\1', out)


def username_for(con, display):
    """the owner's rule (23 Dec): 3 letters of the first name and 2 of the second, in English: «سارة العتيبي» → sarot
    (a family's «al» left out). One word → its first 5 letters. Taken → sarot2, sarot3…"""
    words = [x for x in (name_en(p) for p in (display or '').split()) if x]
    if not words:
        base = 'ramz'
    elif len(words) == 1:
        base = words[0][:5]
    else:
        second = words[1][2:] if words[1].startswith('al') and len(words[1]) > 4 else words[1]
        base = words[0][:3] + second[:2]
    base = re.sub(r'[^a-z]', '', base)
    if len(base) < 3:
        base = (base + 'ramz')[:4]
    taken = {n for (n,) in con.execute('SELECT name FROM users UNION SELECT name FROM links')}
    name, n = base, 2
    while name in taken:
        name, n = f'{base}{n}', n + 1
    return name


def status():
    """«حالة النظام»: the site version the server shows and when it changed, this page's own code, the service"""
    root = os.environ.get('ACADEMY_ROOT', '/srv/academy')
    out = {'started': datetime.fromtimestamp(STARTED, timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}
    try:
        p = os.path.join(root, 'deployed-sha')
        out['site'] = open(p).read().strip()[:7]
        out['site_at'] = datetime.fromtimestamp(os.path.getmtime(p), timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
    except OSError:
        out['site'] = ''
    try:
        out['app_at'] = datetime.fromtimestamp(os.path.getmtime(os.path.join(HERE, 'app.py')), timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
    except OSError:
        pass
    return out


def norm_display(raw):
    """the person's name as people write it: Arabic or Latin letters and spaces, 2–40 characters"""
    v = re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', str(raw or ''))).strip()
    return v if 2 <= len(v) <= 40 and re.fullmatch(r"[\u0621-\u064A\u0640\u0660-\u0669A-Za-z .'-]+", v) else None


def month_spent(con):
    return round(con.execute('SELECT COALESCE(SUM(cost),0) FROM spend WHERE at >= ?', (datetime.now(timezone.utc).strftime('%Y-%m-01'),)).fetchone()[0], 2)


def notify(con, who, subject, text, smtp_file=None):
    """an email to these team members (their own addresses, set on the admin page), in the background; only when the owners
    left alerts on and a mailbox is set up on the server. A failed alert never stops the action it tells about."""
    if setting(con, 'notify', 'on') != 'on' or not who:
        return
    cfg = load_smtp(smtp_file)
    if not cfg:
        return
    to = [e for (e,) in con.execute('SELECT email FROM users WHERE name IN (' + ','.join('?' * len(who)) + ') AND email IS NOT NULL AND disabled=0', list(who))]
    db = con.execute('PRAGMA database_list').fetchone()[2]
    body = text + f'\n\nافتح صفحة الإدارة: {SITE}/admin/\n\n— أكاديمية رمـز'

    def go():
        for e in to:
            ok, why = send_mail(cfg, e, 'أكاديمية رمـز: ' + subject, body)
            if not ok:
                c = db_open(db)
                try:
                    set_setting(c, 'notify_last_error', f'{now_s()} {why}')
                finally:
                    c.close()
    threading.Thread(target=go, daemon=True).start()


def reviewers(con, besides=''):
    return [n for (n,) in con.execute("SELECT name FROM users WHERE role IN ('owner','reviewer') AND disabled=0 AND name<>?", (besides,))]


def task_date(v):
    v = str(v or '')[:10]
    return v if re.fullmatch(r'\d{4}-\d{2}-\d{2}', v) else None


def task_list(raw):
    """the steps of a task: one per line (or a list), at most 30, each ≤ 120 letters; ticks kept by text"""
    items = raw if isinstance(raw, list) else str(raw or '').split('\n')
    out = []
    for it in items:
        t = ' '.join(str(it.get('t') if isinstance(it, dict) else it).split())[:120]
        if t:
            out.append({'t': t, 'done': bool(it.get('done')) if isinstance(it, dict) else False})
    return out[:30]


def tasks_view(con, me):
    """«المهام»: owners see everyone's; everyone else their own. Each task carries what a follower needs: days left, late,
    no update for a while, the owner's nudge"""
    con.execute("DELETE FROM tasks WHERE status='done' AND updated_at < ?", (now_s(timedelta(days=-TASK_DAYS)),))
    con.commit()
    keys = ('id', 'title', 'notes', 'who', 'by', 'created_at', 'updated_at', 'due', 'progress', 'status', 'priority', 'start', 'checklist',
            'nudge', 'nudge_at', 'nudge_by', 'done_at')
    q = 'SELECT ' + ','.join(keys) + ' FROM tasks'
    rows = con.execute(q + ('' if me['role'] == 'owner' else ' WHERE who=?'), () if me['role'] == 'owner' else (me['name'],)).fetchall()
    today = datetime.now(timezone(timedelta(hours=3))).date()          # Riyadh
    stale_before = now_s(timedelta(days=-TASK_STALE))
    tasks = []
    for r in rows:
        t = dict(zip(keys, r))
        t['checklist'] = json.loads(t['checklist'] or '[]')
        t['days_left'] = (datetime.strptime(t['due'], '%Y-%m-%d').date() - today).days if t['due'] else None
        t['late'] = t['status'] != 'done' and t['days_left'] is not None and t['days_left'] < 0
        t['stale'] = t['status'] != 'done' and t['updated_at'] < stale_before
        t['on_time'] = None if t['status'] != 'done' or not t['due'] else (t['done_at'] or t['updated_at'])[:10] <= t['due']
        t['log'] = [dict(zip(('by', 'at', 'text', 'progress', 'kind'), n)) for n in
                    con.execute('SELECT by,at,text,progress,kind FROM task_notes WHERE task=? ORDER BY rowid DESC LIMIT 40', (t['id'],))]
        tasks.append(t)
    order = {'high': 0, 'normal': 1, 'low': 2}
    tasks.sort(key=lambda t: (t['status'] == 'done', not t['late'], t['due'] or '9999', order.get(t['priority'], 1)))
    people = [dict(zip(('name', 'display', 'role'), r)) for r in con.execute('SELECT name, display, role FROM users WHERE disabled=0 ORDER BY created_at')] \
        if me['role'] == 'owner' else []
    return {'ok': True, 'tasks': tasks, 'people': people, 'names': names_of(con), 'me': me['name'], 'owner': me['role'] == 'owner',
            'today': today.isoformat(), 'stale_days': TASK_STALE}


def task_summary(con, me):
    """the numbers for «الرئيسية»"""
    v = tasks_view(con, me)
    open_ = [t for t in v['tasks'] if t['status'] != 'done']
    return {'open': len(open_), 'late': sum(t['late'] for t in open_), 'stale': sum(t['stale'] for t in open_),
            'soon': sum(1 for t in open_ if t['days_left'] is not None and 0 <= t['days_left'] <= 2),
            'nudged': sum(1 for t in open_ if t['nudge'] and t['who'] == me['name'])}


def tasks_post(con, me, act, body, smtp_file=None):
    """new / edit / update / check / comment / nudge / seen / delete.
    A person adds and updates their own tasks; an owner gives tasks to anyone, edits them, nudges and follows."""
    owner = me['role'] == 'owner'
    nm = lambda n: names_of(con).get(n, n)
    if act == 'tasks/new':
        title = ' '.join(str(body.get('title') or '').split())[:140]
        if len(title) < 2:
            return 400, {'ok': False, 'error': 'title'}
        due = task_date(body.get('due'))
        if not due:
            return 400, {'ok': False, 'error': 'due'}
        who = str(body.get('who') or me['name']) if owner else me['name']
        if not con.execute('SELECT 1 FROM users WHERE name=? AND disabled=0', (who,)).fetchone():
            return 400, {'ok': False, 'error': 'who'}
        pr = body.get('priority') if body.get('priority') in PRIORITIES else 'normal'
        notes = str(body.get('notes') or '').replace('\r', '').strip()[:2000]
        steps = task_list(body.get('checklist'))
        cur = con.execute('INSERT INTO tasks (title,notes,who,by,created_at,updated_at,due,progress,status,priority,start,checklist) '
                          "VALUES (?,?,?,?,?,?,?,0,'todo',?,?,?)",
                          (title, notes, who, me['name'], now_s(), now_s(), due, pr, task_date(body.get('start')), json.dumps(steps, ensure_ascii=False)))
        con.commit()
        log(con, me['name'], 'task-new', f'{title} ← {nm(who)}')
        if who != me['name']:
            notify(con, [who], f'مهمة جديدة: «{title}»', f'{nm(me["name"])} أضاف لك مهمة: «{title}»، التسليم {due}.', smtp_file)
        return 200, {'ok': True, 'id': cur.lastrowid}
    try:
        tid = int(body.get('id'))
    except (TypeError, ValueError):
        return 400, {'ok': False}
    t = con.execute('SELECT who, by, title, status, progress, checklist FROM tasks WHERE id=?', (tid,)).fetchone()
    if not t:
        return 404, {'ok': False}
    who, by, title, status, progress, checklist = t
    mine = who == me['name']

    def note(text, pr=None, kind='update'):
        con.execute('INSERT INTO task_notes (task,by,at,text,progress,kind) VALUES (?,?,?,?,?,?)', (tid, me['name'], now_s(), text, pr, kind))

    def set_progress(pr):
        st = 'done' if pr >= 100 else 'doing' if pr > 0 else 'todo'
        con.execute('UPDATE tasks SET progress=?, status=?, updated_at=?, done_at=? WHERE id=?',
                    (pr, st, now_s(), now_s() if st == 'done' else None, tid))
        if st == 'done' and status != 'done':
            log(con, me['name'], 'task-done', title)
            if by != me['name']:
                notify(con, [by], f'خلصت مهمة «{title}»', f'{nm(me["name"])} خلّص «{title}».', smtp_file)
    if act == 'tasks/delete':
        if not (owner or by == me['name']):
            return 403, {'ok': False, 'error': 'role'}
        con.execute('DELETE FROM tasks WHERE id=?', (tid,))
        con.execute('DELETE FROM task_notes WHERE task=?', (tid,))
        con.commit()
        log(con, me['name'], 'task-delete', title)
        return 200, {'ok': True}
    if act == 'tasks/edit':                                   # the owner (or whoever added it): title, details, dates, priority, who
        if not (owner or by == me['name']):
            return 403, {'ok': False, 'error': 'role'}
        new_title = ' '.join(str(body.get('title') or title).split())[:140]
        due = task_date(body.get('due'))
        if len(new_title) < 2 or not due:
            return 400, {'ok': False, 'error': 'due' if not due else 'title'}
        new_who = str(body.get('who') or who) if owner else who
        if not con.execute('SELECT 1 FROM users WHERE name=? AND disabled=0', (new_who,)).fetchone():
            return 400, {'ok': False, 'error': 'who'}
        pr = body.get('priority') if body.get('priority') in PRIORITIES else 'normal'
        old_due = con.execute('SELECT due FROM tasks WHERE id=?', (tid,)).fetchone()[0]
        con.execute('UPDATE tasks SET title=?, notes=?, due=?, priority=?, who=?, updated_at=? WHERE id=?',
                    (new_title, str(body.get('notes') or '').replace('\r', '').strip()[:2000], due, pr, new_who, now_s(), tid))
        what = []
        if due != old_due:
            what.append(f'التسليم صار {due}')
        if new_who != who:
            what.append(f'انتقلت لـ{nm(new_who)}')
        note('، '.join(what) or 'عدّل المهمة', None, 'edit')
        con.commit()
        log(con, me['name'], 'task-edit', new_title)
        if new_who != who:
            notify(con, [new_who], f'مهمة جديدة: «{new_title}»', f'{nm(me["name"])} حوّل لك «{new_title}»، التسليم {due}.', smtp_file)
        return 200, {'ok': True}
    if act in ('tasks/update', 'tasks/check', 'tasks/seen'):
        if not (owner or mine):
            return 403, {'ok': False, 'error': 'role'}
    if act == 'tasks/seen':                                   # the person read the owner's nudge
        if not mine:
            return 403, {'ok': False, 'error': 'role'}
        con.execute('UPDATE tasks SET nudge=NULL WHERE id=?', (tid,))
        con.commit()
        return 200, {'ok': True}
    if act == 'tasks/check':                                  # tick a step: the progress follows the steps
        steps = json.loads(checklist or '[]')
        try:
            i = int(body.get('i'))
            steps[i]['done'] = bool(body.get('done'))
        except (TypeError, ValueError, IndexError):
            return 400, {'ok': False}
        con.execute('UPDATE tasks SET checklist=? WHERE id=?', (json.dumps(steps, ensure_ascii=False), tid))
        pr = round(100 * sum(1 for x in steps if x['done']) / len(steps))
        note(('✓ ' if steps[i]['done'] else '↺ ') + steps[i]['t'], pr)
        set_progress(pr)
        con.commit()
        return 200, {'ok': True, 'progress': pr}
    if act == 'tasks/update':
        try:
            pr = max(0, min(100, int(body.get('progress'))))
        except (TypeError, ValueError):
            pr = None
        text = str(body.get('text') or '').replace('\r', '').strip()[:1000]
        if pr is None and not text:
            return 400, {'ok': False, 'error': 'text'}
        note(text, pr)
        if pr is not None:
            set_progress(pr)
        else:
            con.execute('UPDATE tasks SET updated_at=? WHERE id=?', (now_s(), tid))
        con.commit()
        return 200, {'ok': True}
    if act == 'tasks/comment':                                # a note between the owner and the person, no progress change
        if not (owner or mine or by == me['name']):
            return 403, {'ok': False, 'error': 'role'}
        text = str(body.get('text') or '').replace('\r', '').strip()[:1000]
        if not text:
            return 400, {'ok': False, 'error': 'text'}
        note(text, None, 'comment')
        con.commit()
        to = [x for x in {who, by} if x != me['name']]
        notify(con, to, f'تعليق على «{title}»', f'{nm(me["name"])} علّق على «{title}»:\n\n{text}', smtp_file)
        return 200, {'ok': True}
    if act == 'tasks/nudge':                                  # the owner: «نبّهه» — shows on the person's task until they read it
        if not owner:
            return 403, {'ok': False, 'error': 'role'}
        text = str(body.get('text') or '').replace('\r', '').strip()[:500] or 'وين وصلت في هالمهمة؟ حدّثنا لو سمحت.'
        con.execute('UPDATE tasks SET nudge=?, nudge_at=?, nudge_by=? WHERE id=?', (text, now_s(), me['name'], tid))
        note(text, None, 'nudge')
        con.commit()
        log(con, me['name'], 'task-nudge', f'{title} ← {nm(who)}')
        notify(con, [who], f'تنبيه على مهمتك «{title}»', f'{nm(me["name"])}: {text}', smtp_file)
        return 200, {'ok': True}
    return 404, {'ok': False}


def names_of(con):
    return {n: d for n, d in con.execute('SELECT name, display FROM links UNION ALL SELECT name, display FROM users') if d}


def make_link(con, name, role, kind, by, display=None):
    old = con.execute('SELECT display FROM links WHERE name=?', (name,)).fetchone()
    con.execute('DELETE FROM links WHERE name=?', (name,))           # one open link per person: a new one replaces the old
    if display is None:
        u = con.execute('SELECT display FROM users WHERE name=?', (name,)).fetchone()
        display = (u and u[0]) or (old and old[0]) or None
    code = ''.join(secrets.choice(CODE_ABC) for _ in range(20))       # ~99 bits, one use, 24 hours, wrong tries limited
    con.execute('INSERT INTO links (code_hash,name,role,kind,created_at,created_by,expires_at,display) VALUES (?,?,?,?,?,?,?,?)',
                (sha(code), name, role, kind, now_s(), by, now_s(timedelta(hours=LINK_HOURS)), display))
    con.commit()
    return f'{SITE}/admin/#join=' + '-'.join(code[i:i + 5] for i in range(0, 20, 5))


def team(con):
    tidy(con)
    users = [dict(zip(('name', 'role', 'created_at', 'created_by', 'display', 'last_login', 'disabled', 'email'), r)) for r in
             con.execute("SELECT name,role,created_at,created_by,display,last_login,disabled,email FROM users ORDER BY role<>'owner', disabled, created_at")]
    links = [dict(zip(('name', 'role', 'kind', 'created_at', 'created_by', 'expires_at', 'display'), r)) for r in
             con.execute('SELECT name,role,kind,created_at,created_by,expires_at,display FROM links ORDER BY created_at')]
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


# ---------------- WhatsApp (Meta Cloud API) for «الإعلانات» ----------------
WA_API = os.environ.get('ACADEMY_WA_URL', 'https://graph.facebook.com/v21.0')
ANNOUNCE_DELAY = 60                                             # minutes between making an announcement and sending it
# the line under the title, by kind of news (the owner, 23 Dec: «كلمتين عامة تشرح سواء كانت للدورات او لقراءة المذكرات»)
ANNOUNCE_LINE = {'parts': 'جزء جديد يكمّل رحلتك في المذكرة: اقرأه وطبّقه على شغلك.', 'memos': 'مذكرة جديدة تتعلّم منها خطوة بخطوة، من الفكرة إلى التطبيق.',
                 'courses': 'دورة تدريبية جديدة: تعلّم وطبّق مع فريق أكاديمية رمـز.'}


def load_wa(path=None):
    """JSON {token, phone_id, template, lang} (systemd credential «whatsapp», root-only file; empty = no WhatsApp)"""
    for p in filter(None, [path, os.path.join(os.environ['CREDENTIALS_DIRECTORY'], 'whatsapp') if os.environ.get('CREDENTIALS_DIRECTORY') else None]):
        try:
            c = json.load(open(p, encoding='utf-8'))
            if c.get('token') and re.fullmatch(r'\d{6,20}', str(c.get('phone_id') or '')) and re.fullmatch(r'[a-z0-9_]{1,512}', str(c.get('template') or '')):
                c['lang'] = c.get('lang') or 'ar'
                return c
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    return None


def send_wa(cfg, phone, params, path=''):
    """one template message → (True, '') or (False, why). The template (approved by Meta, the owner's wording, 23 Dec):
        هل أنت متحمس/ة تشوف جديد أكاديمية رمـز؟ ✨
        {{1}}   ← the memo, the part or the course
        {{2}}   ← one short line on what it is
        كل التفاصيل بانتظارك 👇   (Meta: a message can't end on a variable)
        [ اكتشف الآن ]  ← a «visit website» button: https://academy.ramz.net.sa/{{1}}, filled with the page's path
    Tests set ACADEMY_WA_OUTBOX: written there, nothing sent."""
    outbox = os.environ.get('ACADEMY_WA_OUTBOX')
    if outbox:
        with open(outbox, 'a', encoding='utf-8') as f:
            f.write(json.dumps({'to': phone, 'template': cfg['template'], 'params': params, 'button': path}, ensure_ascii=False) + '\n')
        return True, ''
    comps = [{'type': 'body', 'parameters': [{'type': 'text', 'text': str(x)[:200]} for x in params]}]
    if path:
        comps.append({'type': 'button', 'sub_type': 'url', 'index': '0', 'parameters': [{'type': 'text', 'text': path[:200]}]})
    body = {'messaging_product': 'whatsapp', 'to': phone.lstrip('+'), 'type': 'template',
            'template': {'name': cfg['template'], 'language': {'code': cfg['lang']}, 'components': comps}}
    req = urllib.request.Request(f"{WA_API}/{cfg['phone_id']}/messages", data=json.dumps(body, ensure_ascii=False).encode(), method='POST',
                                 headers={'Authorization': 'Bearer ' + cfg['token'], 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            j = json.loads(r.read() or b'{}')
        return (True, '') if j.get('messages') else (False, 'واتساب ما قبل الرسالة')
    except urllib.error.HTTPError as e:
        try:
            err = (json.loads(e.read() or b'{}').get('error') or {})
        except Exception:
            err = {}
        if e.code == 401:
            return False, 'مفتاح واتساب غلط أو انتهى'
        return False, f'واتساب ردّ {e.code}: ' + str(err.get('message') or '')[:140]
    except Exception:
        return False, 'ما قدرنا نوصل لواتساب'


def announce_due(db_path, wa_file=None):
    """send every announcement whose hour has passed; each person once (a restart picks up where it stopped)"""
    con = db_open(db_path)
    try:
        due = con.execute("SELECT id, interest, title, url, line FROM announcements WHERE status='waiting' AND send_at <= ?", (now_s(),)).fetchall()
        for aid, interest, title, url, line in due:
            cfg = load_wa(wa_file)
            if not cfg:
                con.execute("UPDATE announcements SET status='held', error=? WHERE id=?", ('واتساب ما انربط على الخادم للحين', aid))
                con.commit()
                continue
            con.execute("UPDATE announcements SET status='sending' WHERE id=?", (aid,))
            con.commit()
            path = url[len(SITE) + 1:] if url.startswith(SITE + '/') else ''
            people = con.execute("SELECT phone, name FROM subscribers WHERE ','||interests||',' LIKE ? AND phone NOT IN (SELECT phone FROM announce_sent WHERE ann=?)",
                                 (f'%,{interest},%', aid)).fetchall()
            last = ''
            for phone, name in people:
                if con.execute('SELECT status FROM announcements WHERE id=?', (aid,)).fetchone()[0] == 'cancelled':
                    break
                ok, why = send_wa(cfg, phone, [title, line or ANNOUNCE_LINE.get(interest, '')], path)
                con.execute('INSERT OR REPLACE INTO announce_sent VALUES (?,?,?,?)', (aid, phone, now_s(), 1 if ok else 0))
                con.execute(f"UPDATE announcements SET {'sent=sent+1' if ok else 'failed=failed+1'} WHERE id=?", (aid,))
                con.commit()
                if not ok:
                    last = why
                time.sleep(0.1)
            if con.execute('SELECT status FROM announcements WHERE id=?', (aid,)).fetchone()[0] == 'sending':
                con.execute("UPDATE announcements SET status='sent', done_at=?, error=? WHERE id=?", (now_s(), last or None, aid))
                con.commit()
    finally:
        con.close()


def announce_worker(db_path, wa_file=None):
    while True:
        try:
            announce_due(db_path, wa_file)
        except Exception as e:                                       # never take the service down for a message
            print(f'announce failed: {e!r}', file=sys.stderr, flush=True)
        time.sleep(int(os.environ.get('ACADEMY_ANNOUNCE_EVERY') or 30))     # tests check faster


def make_announcement(con, interest, title, url, by, source='', delay=ANNOUNCE_DELAY, line=None):
    aid = secrets.token_hex(6)
    con.execute('INSERT INTO announcements (id,interest,title,url,by,at,send_at,status,source,line) VALUES (?,?,?,?,?,?,?,?,?,?)',
                (aid, interest, title, url, by, now_s(), now_s(timedelta(minutes=delay)), 'waiting', source, line or ANNOUNCE_LINE.get(interest)))
    con.commit()
    log(con, by, 'announce', title)
    return aid


def load_smtp(path=None):
    """the mailbox the alerts are sent from: JSON {host, port, user, password, from} (systemd credential «smtp», root-only file)"""
    for p in filter(None, [path, os.path.join(os.environ['CREDENTIALS_DIRECTORY'], 'smtp') if os.environ.get('CREDENTIALS_DIRECTORY') else None]):
        try:
            c = json.load(open(p, encoding='utf-8'))
            if c.get('host') and c.get('user') and c.get('password'):
                c['port'] = int(c.get('port') or 587)
                c['from'] = c.get('from') or c['user']
                return c
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    return None


def norm_email(raw):
    v = str(raw or '').strip().lower()
    return v if len(v) <= 120 and re.fullmatch(r"[a-z0-9._%+'-]+@[a-z0-9.-]+\.[a-z]{2,}", v) else None


def send_mail(cfg, to, subject, text):
    """→ (True, '') or (False, why). Tests set ACADEMY_MAIL_OUTBOX: the mail is written there (one JSON line), nothing is sent."""
    outbox = os.environ.get('ACADEMY_MAIL_OUTBOX')
    if outbox:
        with open(outbox, 'a', encoding='utf-8') as f:
            f.write(json.dumps({'to': to, 'from': cfg['from'], 'subject': subject, 'text': text}, ensure_ascii=False) + '\n')
        return True, ''
    m = EmailMessage()
    m['From'] = formataddr(('أكاديمية رمـز', cfg['from']))
    m['To'] = to
    m['Subject'] = subject
    m.set_content(text)
    try:
        ctx = ssl.create_default_context()
        if cfg['port'] == 465:
            srv = smtplib.SMTP_SSL(cfg['host'], 465, timeout=20, context=ctx)
        else:
            srv = smtplib.SMTP(cfg['host'], cfg['port'], timeout=20)
            srv.starttls(context=ctx)
        with srv:
            srv.login(cfg['user'], cfg['password'])
            srv.send_message(m)
        return True, ''
    except smtplib.SMTPAuthenticationError:
        return False, 'اسم المستخدم أو كلمة سر البريد غلط'
    except (OSError, smtplib.SMTPException) as e:
        return False, f'ما قدرنا نرسل: {type(e).__name__}'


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


def make_handler(db_path, token, api_key_file=None, sms_key_file=None, smtp_file=None, wa_file=None):
    limiter, fails, lock, asks = Limiter(), Fails(), threading.Lock(), Limiter(ASK_RATE)
    otp_ip, otp_phone = Limiter(OTP_IP), [Limiter(r) for r in OTP_PHONE]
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
            r = con.execute('SELECT u.name, u.role, u.display FROM sessions s JOIN users u ON u.name=s.name WHERE s.token_hash=? AND s.expires_at > ? AND u.disabled=0', (sha(t), now_s())).fetchone()
            return {'name': r[0], 'role': r[1], 'display': r[2] or ''} if r else None

        def start(self, con, name):
            t = secrets.token_urlsafe(32)
            con.execute('INSERT INTO sessions VALUES (?,?,?,?)', (sha(t), name, now_s(), now_s(timedelta(days=SESSION_DAYS))))
            con.execute('UPDATE users SET last_login=? WHERE name=?', (now_s(), name))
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

        def pub_get(self, path):
            """the site's reading page for parts published from the platform (site/memos/read/?m=…&p=…) reads these; only what is
            published shows, never a draft"""
            q = urllib.parse.parse_qs(self.path.split('?', 1)[1] if '?' in self.path else '')
            con = db_open(db_path)
            try:
                if path == '/api/pub/catalog':
                    rows = con.execute("SELECT memo, part, data, published_at FROM pages WHERE status='published' ORDER BY memo, part").fetchall()
                    out = []
                    for memo, part, data, at in rows:
                        d = json.loads(data)
                        topics = [x.get('title', '') for x in d.get('sections', []) if x.get('kind') == 'topic']
                        out.append({'memo': memo, 'part': part, 'partName': d.get('partName'), 'memoTitle': d.get('memoTitle'), 'pages': d.get('pages'),
                                    'url': f'/memos/read/?m={memo}&p={part}', 'published_at': at,
                                    'topics': topics, 'keys': d.get('keys', []), 'word': d.get('word', ''), 'book': bool(d.get('bookPages'))})
                    return self.reply(200, {'ok': True, 'parts': out}, [('Cache-Control', 'no-cache')])
                memo = re.sub(r'[^a-z0-9-]', '', (q.get('m') or [''])[0])[:80]
                try:
                    part = int((q.get('p') or ['0'])[0])
                except ValueError:
                    part = 0
                r = con.execute("SELECT sub, data FROM pages WHERE status='published' AND memo=? AND part=?", (memo, part)).fetchone()
                if not r:
                    return self.reply(404, {'ok': False})
                sid, data = r
                if path == '/api/pub/page':
                    d = json.loads(data)
                    d['img'] = f'/api/pub/img?m={memo}&p={part}&n='           # + the picture's name
                    d['pdf'] = f'/api/pub/pdf?m={memo}&p={part}'
                    return self.reply(200, {'ok': True, 'page': d}, [('Cache-Control', 'no-cache')])
                if path == '/api/pub/img':
                    n = (q.get('n') or [''])[0]
                    bp = re.fullmatch(r'page-(\d{2,3})\.jpg', n)           # a flip-book page: page-01.jpg … up to bookPages
                    if bp:
                        ok = 1 <= int(bp.group(1)) <= int(json.loads(data).get('bookPages') or 0)
                    else:
                        ok = bool(re.fullmatch(r'[a-z0-9-]{1,40}\.jpg', n)) and n in data
                    if not ok:
                        return self.reply(404, {'ok': False})
                    try:
                        return self.send(200, open(os.path.join(files_dir(db_path, sid), n), 'rb').read(), 'image/jpeg', [('Cache-Control', 'public, max-age=86400')])
                    except OSError:
                        return self.reply(404, {'ok': False})
                if path == '/api/pub/pdf':
                    try:
                        return self.send(200, open(os.path.join(files_dir(db_path, sid), 'source.pdf'), 'rb').read(), 'application/pdf',
                                         [('Content-Disposition', f'attachment; filename="{memo}-part-{part}.pdf"')])
                    except OSError:
                        return self.reply(404, {'ok': False})
                return self.reply(404, {'ok': False})
            finally:
                con.close()

        def do_GET(self):
            path = self.path.split('?')[0]
            if path == '/api/health':
                return self.reply(200, {'ok': True})
            if path.startswith('/api/pub/'):                        # parts published from the platform: open to everyone (Caddy: /api/pub/*)
                return self.pub_get(path)
            if path in ('/api/auth/me', '/api/auth/check'):
                return self.auth_get(path)
            gets = ('/admin', '/admin/', '/api/admin/list', '/api/admin/export.csv', '/api/admin/team', '/api/admin/me', '/api/admin/login',
                    '/api/admin/overview', '/api/admin/log', '/api/admin/system', '/api/admin/backup', '/api/admin/username', '/api/admin/announce',
                    '/api/admin/content', '/api/admin/content/item', '/api/admin/content/guidelines', '/api/admin/content/job',
                    '/api/admin/content/pdf', '/api/admin/content/img', '/api/admin/content/page', '/api/admin/tasks', '/api/admin/badges')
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
                    return self.reply(200, {'ok': True, 'who': me['name'], 'display': me['display'], 'role': me['role'], 'ai': bool(load_api_key(api_key_file)), 'wa': bool(load_wa(wa_file)),
                                            'email': con.execute('SELECT email FROM users WHERE name=?', (me['name'],)).fetchone()[0]})
                if path == '/api/admin/tasks':
                    return self.reply(200, tasks_view(con, me))
                if path == '/api/admin/badges':                     # the side menu's counters, for whoever is signed in
                    k = task_summary(con, me)
                    out = {'ok': True, 'tasks': k['late'] + (k['nudged'] if me['role'] != 'owner' else 0)}
                    if me['role'] in ('owner', 'member'):
                        out['subs'] = con.execute('SELECT COUNT(*) FROM subscribers WHERE contacted_at IS NULL').fetchone()[0]
                    if me['role'] in REVIEW_ROLES:
                        out['content'] = con.execute("SELECT COUNT(*) FROM submissions WHERE status IN ('ai_ok','needs_work') AND reviewed_by IS NULL").fetchone()[0]
                    return self.reply(200, out)
                if path.startswith('/api/admin/content'):
                    if me['role'] not in CONTENT_ROLES:
                        return self.reply(403, {'ok': False, 'error': 'role'})
                    if path == '/api/admin/content/guidelines':
                        try:
                            return self.send(200, open(GUIDELINES, 'rb').read(), 'application/json; charset=utf-8')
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
                    mine = '' if me['role'] in REVIEW_ROLES else ' WHERE by=?'
                    args = () if me['role'] in REVIEW_ROLES else (me['name'],)
                    if path == '/api/admin/content':
                        rows = [sub_row(r) for r in con.execute(f'SELECT {SUB_COLS} FROM submissions{mine} ORDER BY at DESC LIMIT 200', args)]
                        return self.reply(200, {'ok': True, 'rows': rows, 'names': names_of(con)})
                    q = urllib.parse.parse_qs(self.path.split('?', 1)[1] if '?' in self.path else '')
                    sid = re.sub(r'[^0-9a-f]', '', (q.get('id') or [''])[0])[:32]
                    r = con.execute(f'SELECT {SUB_COLS} FROM submissions WHERE id=?' + (' AND by=?' if mine else ''), (sid,) + args).fetchone()
                    if not r:
                        return self.reply(404, {'ok': False})
                    if path == '/api/admin/content/pdf':             # the checked PDF, kept for making its reading page
                        try:
                            return self.send(200, open(os.path.join(files_dir(db_path, sid), 'source.pdf'), 'rb').read(), 'application/pdf')
                        except OSError:
                            return self.reply(404, {'ok': False, 'error': 'no_pdf'})
                    if path == '/api/admin/content/img':
                        n = (q.get('n') or [''])[0]
                        if not re.fullmatch(r'[a-z0-9-]{1,40}\.jpg', n):
                            return self.reply(404, {'ok': False})
                        try:
                            return self.send(200, open(os.path.join(files_dir(db_path, sid), n), 'rb').read(), 'image/jpeg')
                        except OSError:
                            return self.reply(404, {'ok': False})
                    if path == '/api/admin/content/page':
                        pg = con.execute('SELECT data, status, at, by, published_at FROM pages WHERE sub=?', (sid,)).fetchone()
                        return self.reply(200, {'ok': True, 'page': json.loads(pg[0]) if pg else None, 'status': pg[1] if pg else None,
                                                'at': pg[2] if pg else None, 'by': pg[3] if pg else None, 'published_at': pg[4] if pg else None,
                                                'has_pdf': os.path.exists(os.path.join(files_dir(db_path, sid), 'source.pdf'))})
                    item = sub_row(r, True)
                    item['decisions'] = json.loads(con.execute('SELECT decisions FROM submissions WHERE id=?', (sid,)).fetchone()[0] or '{}')
                    item['comments'] = [dict(zip(('by', 'at', 'text'), c)) for c in con.execute('SELECT by,at,text FROM comments WHERE sub=? ORDER BY rowid', (sid,))]
                    item['has_pdf'] = os.path.exists(os.path.join(files_dir(db_path, sid), 'source.pdf'))
                    pg = con.execute('SELECT status, at FROM pages WHERE sub=?', (sid,)).fetchone()
                    item['page'] = {'status': pg[0], 'at': pg[1]} if pg else None
                    return self.reply(200, {'ok': True, 'item': item, 'names': names_of(con)})
                if me['role'] in CONTENT_ONLY:                       # the signup list, the team and the log are not for writers and reviewers
                    return self.reply(403, {'ok': False, 'error': 'role'})
                if path == '/api/admin/list':
                    total, week, per = stats(con)
                    recent = [dict(zip(('at', 'user', 'action', 'detail'), r)) for r in con.execute('SELECT at,user,action,detail FROM admin_log ORDER BY rowid DESC LIMIT 15')]
                    return self.reply(200, {'ok': True, 'who': me['name'], 'role': me['role'], 'total': total, 'week': week, 'per': per, 'labels': INTERESTS, 'rows': read_rows(con), 'log': recent,
                                            'wa_text': setting(con, 'wa_text', WA_TEXT), 'round': current_round(con)})
                if path == '/api/admin/login':                         # readers' login: the lock, the SMS, the numbers
                    if me['role'] != 'owner':
                        return self.reply(403, {'ok': False})
                    return self.reply(200, {'ok': True, 'gate': setting(con, 'login_gate') == 'on', 'sender': sender_of(con),
                                            'key': bool(load_sms_key(sms_key_file)), 'today': sms_today(con),
                                            'cap': int(setting(con, 'sms_day_cap', str(OTP_DAY)) or OTP_DAY), 'error': setting(con, 'sms_last_error'),
                                            'readers': con.execute('SELECT COUNT(*) FROM readers').fetchone()[0],
                                            'week': con.execute("SELECT COUNT(*) FROM readers WHERE created_at > datetime('now','-7 days')").fetchone()[0]})
                query = self.path.split('?', 1)[1] if '?' in self.path else ''
                if path == '/api/admin/overview':                    # «الرئيسية»: the numbers that matter, by role
                    total, week, per = stats(con)
                    out = {'ok': True, 'role': me['role'], 'subs': {'total': total, 'week': week, 'per': per, 'labels': INTERESTS,
                           'today': con.execute("SELECT COUNT(*) FROM subscribers WHERE created_at >= date('now')").fetchone()[0],
                           'waiting': con.execute('SELECT COUNT(*) FROM subscribers WHERE contacted_at IS NULL').fetchone()[0]},
                           'tasks': task_summary(con, me)}
                    if me['role'] == 'owner':
                        month = datetime.now(timezone.utc).strftime('%Y-%m-01')
                        spent, checks = 0.0, 0
                        for (rep_s,) in con.execute('SELECT report FROM submissions WHERE at >= ?', (month,)):
                            checks += 1
                            try:
                                spent += float(json.loads(rep_s).get('cost') or 0)
                            except (ValueError, TypeError, AttributeError):
                                pass
                        tidy(con)
                        out['content'] = {'waiting': con.execute("SELECT COUNT(*) FROM submissions WHERE status IN ('ai_ok','needs_work') AND reviewed_by IS NULL").fetchone()[0],
                                          'month_checks': checks, 'month_cost': max(round(spent, 2), month_spent(con)),
                                          'cap': float(setting(con, 'claude_month_cap', '0') or 0),
                                          'last': [sub_row(r) for r in con.execute(f'SELECT {SUB_COLS} FROM submissions ORDER BY at DESC LIMIT 3')]}
                        out['team'] = {'people': con.execute('SELECT COUNT(*) FROM users').fetchone()[0],
                                       'links': con.execute('SELECT COUNT(*) FROM links').fetchone()[0],
                                       'roles': dict(con.execute('SELECT role, COUNT(*) FROM users GROUP BY role').fetchall())}
                        b = backups(db_path)
                        out['backup'] = b[0] if b else None
                        out['names'] = names_of(con)
                        out['announce'] = [dict(zip(('id', 'title', 'interest', 'send_at', 'status'), r)) for r in
                                           con.execute("SELECT id,title,interest,send_at,status FROM announcements WHERE status IN ('waiting','sending','held') ORDER BY send_at")]
                        out['now'] = now_s()
                        out['log'] = [dict(zip(('at', 'user', 'action', 'detail'), r)) for r in
                                      con.execute('SELECT at,user,action,detail FROM admin_log ORDER BY rowid DESC LIMIT 6')]
                    return self.reply(200, out)
                if path in ('/api/admin/log', '/api/admin/system', '/api/admin/backup', '/api/admin/username', '/api/admin/announce') and me['role'] != 'owner':
                    return self.reply(403, {'ok': False, 'error': 'owner'})
                if path == '/api/admin/announce':                    # «الإعلانات»: the list, and who each kind of news reaches
                    cols = ('id', 'interest', 'title', 'url', 'by', 'at', 'send_at', 'status', 'sent', 'failed', 'done_at', 'error', 'source', 'line')
                    rows = [dict(zip(cols, r)) for r in con.execute(f'SELECT {",".join(cols)} FROM announcements ORDER BY at DESC LIMIT 50')]
                    reach = {k: con.execute("SELECT COUNT(*) FROM subscribers WHERE ','||interests||',' LIKE ?", (f'%,{k},%',)).fetchone()[0] for k in INTERESTS}
                    return self.reply(200, {'ok': True, 'rows': rows, 'reach': reach, 'labels': INTERESTS, 'wa': bool(load_wa(wa_file)), 'lines': ANNOUNCE_LINE,
                                            'delay': ANNOUNCE_DELAY, 'now': now_s(), 'names': names_of(con)})
                if path == '/api/admin/username':                    # the username the page would pick for this name (live, while typing)
                    d = norm_display((urllib.parse.parse_qs(query).get('d') or [''])[0])
                    return self.reply(200, {'ok': True, 'name': username_for(con, d) if d else ''})
                if path == '/api/admin/log':                         # «السجل»: 50 at a time, newest first, filtered
                    q = urllib.parse.parse_qs(query)
                    where, args = [], []
                    who = (q.get('user') or [''])[0][:40]
                    if who:
                        where.append('user=?')
                        args.append(who)
                    kind = (q.get('kind') or [''])[0]
                    if kind in LOG_KINDS:
                        where.append('action IN (' + ','.join('?' * len(LOG_KINDS[kind])) + ')')
                        args += list(LOG_KINDS[kind])
                    try:
                        days = max(0, min(3650, int((q.get('days') or ['0'])[0])))
                        before = int((q.get('before') or ['0'])[0])
                    except ValueError:
                        days, before = 0, 0
                    if days:
                        where.append(f"at >= datetime('now','-{days} days')")
                    if before:
                        where.append('rowid < ?')
                        args.append(before)
                    sql = 'SELECT rowid,at,user,action,detail FROM admin_log' + (' WHERE ' + ' AND '.join(where) if where else '') + ' ORDER BY rowid DESC LIMIT ?'
                    rows = [dict(zip(('id', 'at', 'user', 'action', 'detail'), r)) for r in con.execute(sql, args + [LOG_PAGE + 1])]
                    users = [r[0] for r in con.execute('SELECT DISTINCT user FROM admin_log ORDER BY user')]
                    return self.reply(200, {'ok': True, 'rows': rows[:LOG_PAGE], 'more': len(rows) > LOG_PAGE, 'users': users, 'names': names_of(con)})
                if path == '/api/admin/system':                      # «النظام»: what is connected, and the backups
                    try:
                        g = json.load(open(GUIDELINES, encoding='utf-8')).get('version')
                    except (OSError, ValueError):
                        g = None
                    try:
                        size = os.path.getsize(db_path)
                    except OSError:
                        size = 0
                    return self.reply(200, {'ok': True, 'claude': bool(load_api_key(api_key_file)), 'sms': bool(load_sms_key(sms_key_file)),
                                            'sender': sender_of(con), 'guidelines': g, 'db_size': size, 'backups': backups(db_path), 'keep': BACKUP_KEEP,
                                            'spent': month_spent(con), 'cap': float(setting(con, 'claude_month_cap', '0') or 0),
                                            'notify': setting(con, 'notify', 'on') == 'on', 'notify_error': setting(con, 'notify_last_error'),
                                            'mail': bool(load_smtp(smtp_file)), 'mail_from': (load_smtp(smtp_file) or {}).get('from', ''),
                                            'emails': con.execute('SELECT COUNT(*) FROM users WHERE email IS NOT NULL').fetchone()[0],
                                            'wa': bool(load_wa(wa_file)), 'wa_template': (load_wa(wa_file) or {}).get('template', ''), **status()})
                if path == '/api/admin/backup':                      # download one copy (owners), logged
                    name = (urllib.parse.parse_qs(query).get('f') or [''])[0]
                    if name not in [b['name'] for b in backups(db_path)]:
                        return self.reply(404, {'ok': False})
                    data = open(os.path.join(backup_dir(db_path), name), 'rb').read()
                    log(con, me['name'], 'backup-download', name)
                    return self.send(200, data, 'application/octet-stream', [('Content-Disposition', f'attachment; filename="{name}"')])
                if path == '/api/admin/team':
                    if me['role'] != 'owner':
                        return self.reply(403, {'ok': False})
                    users, links = team(con)
                    return self.reply(200, {'ok': True, 'users': users, 'links': links, 'max_owners': MAX_OWNERS, 'owner_room': owner_count(con) < MAX_OWNERS})
                name = 'academy-subscribers-' + datetime.now(timezone.utc).strftime('%Y%m%d') + '.csv'
                where, args = sub_filter(query)                      # Excel of what the list shows (its filter)
                data = export_csv(con, where, args).encode('utf-8')
                log(con, me['name'], 'export', str(con.execute('SELECT COUNT(*) FROM subscribers' + where, args).fetchone()[0]))
                return self.send(200, data, 'text/csv; charset=utf-8', [('Content-Disposition', f'attachment; filename="{name}"')])
            finally:
                con.close()

        def do_POST(self):
            path = self.path.split('?')[0]
            if path.startswith('/api/auth/'):
                return self.auth_post(path[len('/api/auth/'):])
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
                        con.execute('INSERT INTO subscribers (phone,name,interests,consent_version,source,created_at,updated_at) VALUES (?,?,?,?,?,?,?)', (phone, name, ','.join(interests), CONSENT_VERSION, source, now, now))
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
            with lock:
                con = db_open(db_path)
                try:
                    cap = float(setting(con, 'claude_month_cap', '0') or 0)
                    over = cap > 0 and month_spent(con) >= cap
                finally:
                    con.close()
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
            if over and not hit:                                     # the owners' monthly cap: answers already paid for still come back
                return self.reply(402, {'ok': False, 'error': 'cap'})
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
                                con.execute('INSERT INTO spend VALUES (?,?,?)', (now_s(), me['name'], cost))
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
                if me['role'] == 'writer':
                    notify(con, reviewers(con), f'تقرير جديد «{title}»', f'رفع {names_of(con).get(me["name"], me["name"])} تقرير جديد: «{title}». يحتاج مراجعتك: تعتمده أو ترجّعه.', smtp_file)
                return self.reply(200, {'ok': True, 'id': sid, 'status': status})
            sid = str(body.get('id') or '')[:32]
            r = con.execute('SELECT by,title,decisions FROM submissions WHERE id=?', (sid,)).fetchone()
            if not r or (me['role'] not in REVIEW_ROLES and r[0] != me['name']):
                return self.reply(404, {'ok': False})
            if act == 'content/status':
                st = body.get('status')
                if me['role'] not in REVIEW_ROLES or st not in ('approved', 'returned'):
                    return self.reply(403, {'ok': False, 'error': 'owner'})
                con.execute('UPDATE submissions SET status=?, reviewed_by=?, reviewed_at=? WHERE id=?', (st, me['name'], now_s(), sid))
                if st == 'returned':                                 # approved by mistake: back to the writer → off the site, its news cancelled
                    con.execute("UPDATE pages SET status='draft' WHERE sub=?", (sid,))
                    con.execute("UPDATE announcements SET status='cancelled', done_at=? WHERE source=? AND status IN ('waiting','held')", (now_s(), 'platform:' + sid))
                con.commit()
                log(con, me['name'], 'content-' + st, r[1])
                if r[0] != me['name']:
                    notify(con, [r[0]], ('اعتمد تقريرك' if st == 'approved' else 'رجع لك تقريرك') + f' «{r[1]}»',
                           f'تقريرك «{r[1]}» ' + ('اعتمده ' if st == 'approved' else 'رجّعه لك بملاحظات ') + names_of(con).get(me['name'], me['name']) + '.', smtp_file)
                return self.reply(200, {'ok': True, 'status': st})
            if act == 'content/pdf':                                 # the PDF itself, right after its check (the writer or a reviewer)
                try:
                    data = base64.b64decode(str(body.get('data') or ''), validate=True)
                except (ValueError, TypeError):
                    return self.reply(400, {'ok': False, 'error': 'pdf'})
                if not data.startswith(b'%PDF') or len(data) > 9 * 1024 * 1024:
                    return self.reply(400, {'ok': False, 'error': 'pdf'})
                d = files_dir(db_path, sid)
                os.makedirs(d, mode=0o700, exist_ok=True)
                with open(os.path.join(d, 'source.pdf'), 'wb') as f:
                    f.write(data)
                return self.reply(200, {'ok': True})
            if act in ('content/img', 'content/page'):
                if me['role'] not in REVIEW_ROLES:
                    return self.reply(403, {'ok': False, 'error': 'owner'})
                if act == 'content/img':                             # a picture cut from a page (a diagram, a table drawn as art)
                    n = str(body.get('name') or '')
                    try:
                        data = base64.b64decode(str(body.get('data') or ''), validate=True)
                    except (ValueError, TypeError):
                        return self.reply(400, {'ok': False})
                    if not re.fullmatch(r'[a-z0-9-]{1,40}\.jpg', n) or not data.startswith(b'\xff\xd8') or len(data) > 3 * 1024 * 1024:
                        return self.reply(400, {'ok': False})
                    d = files_dir(db_path, sid)
                    os.makedirs(d, mode=0o700, exist_ok=True)
                    with open(os.path.join(d, n), 'wb') as f:
                        f.write(data)
                    return self.reply(200, {'ok': True})
                page = body.get('data')                              # the reading page's data, a draft until it is published
                if not isinstance(page, dict):
                    return self.reply(400, {'ok': False})
                pj = json.dumps(page, ensure_ascii=False)
                if len(pj) > 2_000_000:
                    return self.reply(400, {'ok': False, 'error': 'too_big'})
                memo, part = con.execute('SELECT memo, part FROM submissions WHERE id=?', (sid,)).fetchone()
                con.execute("INSERT INTO pages (sub,memo,part,data,by,at,status) VALUES (?,?,?,?,?,?,'draft') "
                            "ON CONFLICT(sub) DO UPDATE SET data=excluded.data, by=excluded.by, at=excluded.at", (sid, memo, part, pj, me['name'], now_s()))
                con.commit()
                log(con, me['name'], 'page-draft', r[1])
                return self.reply(200, {'ok': True})
            if act in ('content/publish', 'content/unpublish'):      # the reading page goes live on the site (owners), and its WhatsApp news an hour later
                if me['role'] != 'owner':
                    return self.reply(403, {'ok': False, 'error': 'owner'})
                pg = con.execute('SELECT memo, part, data, status FROM pages WHERE sub=?', (sid,)).fetchone()
                if not pg:
                    return self.reply(404, {'ok': False, 'error': 'no_page'})
                if act == 'content/publish':
                    st = con.execute('SELECT status FROM submissions WHERE id=?', (sid,)).fetchone()[0]
                    if st != 'approved':
                        return self.reply(409, {'ok': False, 'error': 'not_approved'})
                    # one published version per part: an older one of the same part steps back to a draft
                    con.execute("UPDATE pages SET status='draft' WHERE memo=? AND part=? AND status='published' AND sub<>?", (pg[0], pg[1], sid))
                    con.execute("UPDATE pages SET status='published', published_at=?, published_by=? WHERE sub=?", (now_s(), me['name'], sid))
                    con.commit()
                    d = json.loads(pg[2])
                    first = pg[1] == 1                                   # a memo's first part is a new memo
                    aid = None
                    if body.get('announce', True) is not False:
                        aid = make_announcement(con, 'memos' if first else 'parts',
                                                f"{d.get('partName', '')} من مذكرة «{d.get('memoTitle', '')}»" if not first else f"مذكرة «{d.get('memoTitle', '')}»",
                                                f'{SITE}/memos/read/?m={pg[0]}&p={pg[1]}', me['name'], 'platform:' + sid)
                    # the «واتساب» button in the signup list now opens with this part's message and link
                    new_round(con, f"{d.get('partName', '')} من «{d.get('memoTitle', '')}»" if not first else f"مذكرة «{d.get('memoTitle', '')}»")
                    set_setting(con, 'wa_text', wa_text_for(setting(con, 'wa_text', WA_TEXT), d, f'{SITE}/memos/read/?m={pg[0]}&p={pg[1]}', first))
                    log(con, me['name'], 'page-publish', r[1])
                    return self.reply(200, {'ok': True, 'url': f'{SITE}/memos/read/?m={pg[0]}&p={pg[1]}', 'announce': aid, 'wa_text': True})
                con.execute("UPDATE pages SET status='draft' WHERE sub=?", (sid,))
                con.execute("UPDATE announcements SET status='cancelled', done_at=? WHERE source=? AND status IN ('waiting','held')", (now_s(), 'platform:' + sid))
                con.commit()
                log(con, me['name'], 'page-unpublish', r[1])
                return self.reply(200, {'ok': True})
            if act == 'content/comment':                             # a note on the report, between the writer and the reviewers
                text = norm_text(body.get('text'), 1000)
                if not text:
                    return self.reply(400, {'ok': False, 'error': 'text'})
                con.execute('INSERT INTO comments VALUES (?,?,?,?)', (sid, me['name'], now_s(), text))
                con.commit()
                to = reviewers(con, me['name']) if me['name'] == r[0] else [r[0]]
                notify(con, to, f'تعليق على «{r[1]}»', f'{names_of(con).get(me["name"], me["name"])} علّق على «{r[1]}»:\n\n{text}', smtp_file)
                return self.reply(200, {'ok': True})
            if act == 'content/ignore':                              # set a finding aside, with the reason (reviewers); null brings it back
                if me['role'] not in REVIEW_ROLES:
                    return self.reply(403, {'ok': False, 'error': 'owner'})
                k = str(body.get('key') or '')[:400]
                if not k:
                    return self.reply(400, {'ok': False})
                dec = json.loads(r[2] or '{}')
                reason = norm_text(body.get('reason'), 300) if body.get('reason') is not None else None
                if reason:
                    dec[k] = {'by': me['name'], 'at': now_s(), 'reason': reason}
                else:
                    dec.pop(k, None)
                con.execute('UPDATE submissions SET decisions=? WHERE id=?', (json.dumps(dec, ensure_ascii=False), sid))
                con.commit()
                return self.reply(200, {'ok': True, 'decisions': dec})
            if act == 'content/delete':
                if me['role'] != 'owner' and r[0] != me['name']:
                    return self.reply(403, {'ok': False, 'error': 'owner'})
                con.execute('DELETE FROM comments WHERE sub=?', (sid,))
                con.execute("DELETE FROM pages WHERE sub=? AND status<>'published'", (sid,))
                import shutil
                if not con.execute('SELECT 1 FROM pages WHERE sub=?', (sid,)).fetchone():
                    shutil.rmtree(files_dir(db_path, sid), ignore_errors=True)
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
                r = con.execute('SELECT pw, disabled FROM users WHERE name=?', (name,)).fetchone()
                if not check_pw(str(body.get('password') or ''), r[0] if r else dummy) or not r:
                    fails.add('ip', ip)
                    fails.add('name', name)
                    return self.reply(401, {'ok': False, 'error': 'wrong'})
                if r[1]:                                             # the right password, but an owner paused the account
                    return self.reply(403, {'ok': False, 'error': 'disabled'})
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
                r = con.execute('SELECT name,role,kind,display FROM links WHERE code_hash=?', (sha(code),)).fetchone() if code else None
                if not r:
                    fails.add('code', ip)
                    return self.reply(404, {'ok': False, 'error': 'link'})
                name, role, kind, display = r
                if act == 'link':
                    return self.reply(200, {'ok': True, 'name': name, 'role': role, 'kind': kind, 'display': display or ''})
                pw = norm_pw(body.get('password'))
                if not pw or pw.lower() == name:
                    return self.reply(400, {'ok': False, 'error': 'password'})
                exists = con.execute('SELECT role FROM users WHERE name=?', (name,)).fetchone()
                if kind == 'invite' and exists:
                    con.execute('DELETE FROM links WHERE code_hash=?', (sha(code),))
                    con.commit()
                    return self.reply(409, {'ok': False, 'error': 'taken'})
                if kind == 'invite':
                    con.execute('INSERT INTO users (name,role,pw,created_at,created_by,display) VALUES (?,?,?,?,?,?)', (name, role, hash_pw(pw), now_s(), con.execute(
                        'SELECT created_by FROM links WHERE code_hash=?', (sha(code),)).fetchone()[0], display))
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
            if act.startswith('tasks/'):
                return self.reply(*tasks_post(con, me, act, body, smtp_file))
            if act == 'myemail':                                     # my own address, for the alerts
                raw = str(body.get('email') or '').strip()
                em = norm_email(raw) if raw else None
                if raw and not em:
                    return self.reply(400, {'ok': False, 'error': 'email'})
                con.execute('UPDATE users SET email=? WHERE name=?', (em, me['name']))
                con.commit()
                return self.reply(200, {'ok': True, 'email': em})
            if me['role'] in CONTENT_ONLY and act != 'password':      # writers and reviewers: their password, and the content section only
                return self.reply(403, {'ok': False, 'error': 'role'})
            if act == 'remove':
                phone = norm_phone(body.get('phone'))
                if not phone:
                    return self.reply(400, {'ok': False, 'error': 'phone'})
                n = con.execute('DELETE FROM subscribers WHERE phone=?', (phone,)).rowcount
                con.execute('DELETE FROM contact_log WHERE phone=?', (phone,))   # gone means gone, rounds too
                con.commit()
                if n:
                    log(con, me['name'], 'remove', mask(phone))
                return self.reply(200, {'ok': True, 'removed': n})
            if act == 'watext':                                      # the ready WhatsApp message of the signup list (owners)
                if me['role'] != 'owner':
                    return self.reply(403, {'ok': False, 'error': 'owner'})
                text = str(body.get('text') or '').replace('\r', '').strip()[:1500]
                set_setting(con, 'wa_text', text or WA_TEXT)
                log(con, me['name'], 'wa-text', '')
                return self.reply(200, {'ok': True, 'text': text or WA_TEXT})
            if act == 'round':                                       # «جولة جديدة»: a new thing to tell people about (owners)
                if me['role'] != 'owner':
                    return self.reply(403, {'ok': False, 'error': 'owner'})
                label = str(body.get('label') or '')
                if not new_round(con, label):
                    return self.reply(400, {'ok': False, 'error': 'round'})
                log(con, me['name'], 'round', current_round(con))
                return self.reply(200, {'ok': True, 'round': current_round(con)})
            if act == 'contacted':                                   # «تواصلنا معه» on/off
                phone = norm_phone(body.get('phone'))
                if not phone:
                    return self.reply(400, {'ok': False, 'error': 'phone'})
                on = body.get('on') is True
                n = con.execute('UPDATE subscribers SET contacted_at=? WHERE phone=?', (now_s() if on else None, phone)).rowcount
                if n and on:
                    con.execute('INSERT OR REPLACE INTO contact_log VALUES (?,?,?,?)', (phone, current_round(con), now_s(), me['name']))
                elif n:
                    con.execute('DELETE FROM contact_log WHERE phone=? AND round=?', (phone, current_round(con)))
                con.commit()
                if n and on:
                    log(con, me['name'], 'contacted', mask(phone))
                return self.reply(200, {'ok': True, 'changed': n})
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
            if act == 'announce/new':                                # news by hand (things published outside the platform)
                interest = body.get('interest') if body.get('interest') in INTERESTS else None
                title = norm_text(body.get('title'), 120)
                url = str(body.get('url') or '').strip()[:300]
                if not (interest and title and re.fullmatch(re.escape(SITE) + r'/[^\s<>"]*', url)):
                    return self.reply(400, {'ok': False, 'error': 'announce'})
                aid = make_announcement(con, interest, title, url, me['name'], 'manual', line=norm_text(body.get('line'), 160))
                return self.reply(200, {'ok': True, 'id': aid})
            if act in ('announce/cancel', 'announce/hold', 'announce/resume'):
                aid = str(body.get('id') or '')[:20]
                r = con.execute('SELECT status, title FROM announcements WHERE id=?', (aid,)).fetchone()
                if not r:
                    return self.reply(404, {'ok': False})
                if act == 'announce/cancel' and r[0] in ('waiting', 'held', 'sending'):
                    con.execute("UPDATE announcements SET status='cancelled', done_at=? WHERE id=?", (now_s(), aid))
                    log(con, me['name'], 'announce-cancel', r[1])
                elif act == 'announce/resume' and r[0] == 'held':        # WhatsApp is set up now: send it in a minute
                    con.execute("UPDATE announcements SET status='waiting', error=NULL, send_at=? WHERE id=?", (now_s(timedelta(minutes=1)), aid))
                else:
                    return self.reply(409, {'ok': False, 'error': 'status'})
                con.commit()
                return self.reply(200, {'ok': True})
            if act == 'claude/cap':                                  # the month's Claude budget in dollars; 0 = no cap
                try:
                    cap = round(float(body.get('cap')), 2)
                    assert 0 <= cap <= 10000
                except (TypeError, ValueError, AssertionError):
                    return self.reply(400, {'ok': False, 'error': 'cap'})
                set_setting(con, 'claude_month_cap', str(cap))
                log(con, me['name'], 'claude-cap', str(cap))
                return self.reply(200, {'ok': True, 'cap': cap})
            if act == 'mail/test':                                   # a test email to me
                cfg = load_smtp(smtp_file)
                to = con.execute('SELECT email FROM users WHERE name=?', (me['name'],)).fetchone()[0]
                if not cfg or not to:
                    return self.reply(400, {'ok': False, 'error': 'no_mail' if not cfg else 'no_email'})
                ok, why = send_mail(cfg, to, 'أكاديمية رمـز: إيميل تجربة', 'وصلك؟ يعني تنبيهات صفحة الإدارة توصل لبريدك.\n\n— أكاديمية رمـز')
                if not ok:
                    set_setting(con, 'notify_last_error', f'{now_s()} {why}')
                log(con, me['name'], 'mail-test', 'ok' if ok else why)
                return self.reply(200 if ok else 502, {'ok': ok, 'error': why, 'to': to})
            if act == 'notify':
                on = body.get('on') is True
                set_setting(con, 'notify', 'on' if on else 'off')
                log(con, me['name'], 'notify', 'on' if on else 'off')
                return self.reply(200, {'ok': True})
            if act == 'backup/now':
                try:
                    name = make_backup(db_path)
                except Exception as e:
                    print(f'backup failed: {e!r}', file=sys.stderr, flush=True)
                    return self.reply(500, {'ok': False, 'error': 'backup'})
                log(con, me['name'], 'backup', name)
                return self.reply(200, {'ok': True, 'name': name})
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
            if act == 'invite':                                      # the owner types the person's name; the page picks the username
                display = norm_display(body.get('display'))
                if not display:
                    return self.reply(400, {'ok': False, 'error': 'display'})
                role = body.get('role') if body.get('role') in ROLES else None
                if not role:
                    return self.reply(400, {'ok': False, 'error': 'role'})
                if role == 'owner' and owner_count(con) >= MAX_OWNERS:
                    return self.reply(409, {'ok': False, 'error': 'owners_full'})
                name = username_for(con, display)
                link = make_link(con, name, role, 'invite', me['name'], display)
                log(con, me['name'], 'invite', f'{name}:{role}')
                return self.reply(200, {'ok': True, 'link': link, 'name': name, 'display': display, 'kind': 'invite'})
            name = norm_user(body.get('name'))
            if not name:
                return self.reply(400, {'ok': False, 'error': 'name'})
            target = con.execute('SELECT role FROM users WHERE name=?', (name,)).fetchone()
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
            if act in ('disable', 'enable'):                         # pause an account without losing it; owners only from the server
                con.execute('UPDATE users SET disabled=? WHERE name=?', (1 if act == 'disable' else 0, name))
                con.commit()
                if act == 'disable':
                    end_sessions(con, name)
                log(con, me['name'], act, name)
                return self.reply(200, {'ok': True})
            if act == 'signout':                                     # out of every device now
                end_sessions(con, name)
                log(con, me['name'], 'signout', name)
                return self.reply(200, {'ok': True})
            if act == 'email':
                raw = str(body.get('email') or '').strip()
                em = norm_email(raw) if raw else None
                if raw and not em:
                    return self.reply(400, {'ok': False, 'error': 'email'})
                con.execute('UPDATE users SET email=? WHERE name=?', (em, name))
                con.commit()
                return self.reply(200, {'ok': True})
            if act == 'reset':
                link = make_link(con, name, 'member', 'reset', me['name'])
                log(con, me['name'], 'reset', name)
                return self.reply(200, {'ok': True, 'link': link, 'name': name, 'display': (names_of(con).get(name) or ''), 'kind': 'reset'})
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
.wrap{max-width:1040px;margin:0 auto;padding:22px 16px 60px}
/* the side menu: a floating dark panel on a computer (grouped, with counters, can shrink to icons);
   a floating pill at the bottom on a phone, with «المزيد» for the rest */
.navb,.navf,.nmore{display:none}
body.nav-on .wrap{padding-bottom:120px}
#tabs.nav{position:fixed;z-index:15;display:flex;margin:0;border:0;color:var(--paper);
  background:linear-gradient(170deg,#262624 0%,#141413 70%);box-shadow:0 18px 50px -20px rgba(20,20,19,.55)}
#tabs.nav button{display:flex;align-items:center;gap:12px;background:none;border:0;cursor:pointer;font-weight:800;color:inherit;font-family:inherit;position:relative}
#tabs.nav .ni{flex:none;display:grid;place-items:center;width:36px;height:36px;border-radius:12px;color:rgba(242,239,232,.7);transition:background .2s,color .2s}
#tabs.nav .ni svg{width:20px;height:20px}
#tabs.nav .nb{min-width:22px;height:22px;padding:0 7px;border-radius:99px;background:var(--signal);color:var(--ink);font-size:12.5px;font-weight:900;display:grid;place-items:center;direction:ltr;line-height:1}
#tabs.nav .nb[hidden]{display:none}
@media(min-width:981px){
  body.nav-on .wrap{margin-right:296px;max-width:none;padding:26px 40px 60px;transition:margin .25s}
  body.nav-on.nav-mini .wrap{margin-right:120px}
  #tabs.nav{top:14px;right:14px;bottom:14px;width:264px;flex-direction:column;border-radius:28px;padding:18px 12px 12px;transition:width .25s}
  .navb{display:flex;align-items:center;gap:10px;padding:4px 8px 16px;white-space:nowrap}
  .navb img{width:30px;flex:none}.navb .nbt{font-size:17px;font-weight:800}
  .navb small{font-size:11.5px;font-weight:800;color:var(--signal);border:1px solid rgba(255,90,31,.45);border-radius:99px;padding:1px 8px 3px}
  .ncol{margin-inline-start:auto;width:34px;height:34px;border-radius:10px;display:grid!important;place-items:center;color:rgba(242,239,232,.55)!important}
  .ncol:hover{background:rgba(242,239,232,.08);color:var(--paper)!important}
  .nscroll{flex:1;overflow-y:auto;display:flex;flex-direction:column;gap:2px;margin:0 -4px;padding:0 4px}
  .ng{font-size:12px;font-weight:800;color:rgba(242,239,232,.42);padding:14px 12px 6px;letter-spacing:.01em}
  .ng[hidden]{display:none}
  #tabs.nav .nscroll button{min-height:48px;padding:6px;border-radius:16px;font-size:15.5px;color:rgba(242,239,232,.78);text-align:right}
  #tabs.nav .nscroll button span{flex:1}
  #tabs.nav .nscroll button:hover{background:rgba(242,239,232,.06);color:var(--paper)}
  #tabs.nav .nscroll button:hover .ni{background:var(--ink-3);color:var(--paper)}
  #tabs.nav .nscroll button[aria-selected=true]{background:var(--paper);color:var(--ink)}
  #tabs.nav .nscroll button[aria-selected=true] .ni{background:var(--signal);color:var(--ink)}
  #tabs.nav .nscroll button[aria-selected=true] .nb{background:var(--ink);color:var(--paper)}
  .navf{display:flex;align-items:center;gap:4px;margin-top:10px;padding:10px 6px 4px;border-top:1px solid rgba(242,239,232,.12)}
  .navme{flex:1;min-width:0;display:flex;align-items:center;gap:10px}
  .navmt{min-width:0;font-size:14.5px;font-weight:800;line-height:1.45;overflow:hidden}.navmt small{display:block;font-size:12.5px;font-weight:700;color:rgba(242,239,232,.6);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #tabs.nav .navf button{width:38px;height:38px;border-radius:12px;justify-content:center;color:rgba(242,239,232,.65);flex:none}
  #tabs.nav .navf button:hover{background:rgba(242,239,232,.08);color:var(--paper)}
  #tabs.nav .navf button svg{width:19px;height:19px;flex:none}
  #tabs.nav .nmore{display:none!important}
  body.nav-on .top{display:none}body.nav-on .ptrow{margin-top:4px}
  /* shrunk to icons */
  body.nav-mini #tabs.nav{width:88px;padding-inline:12px}
  body.nav-mini .navb .nbt,body.nav-mini .navb small,body.nav-mini .ng,body.nav-mini #tabs.nav .nscroll button span,body.nav-mini .navmt{display:none}
  body.nav-mini .navb{flex-direction:column;gap:12px;padding-bottom:10px}body.nav-mini .ncol{margin:0}
  body.nav-mini #tabs.nav .nscroll button{justify-content:center;padding:6px 0}
  body.nav-mini #tabs.nav .nscroll .nb{position:absolute;top:2px;left:6px;min-width:18px;height:18px;font-size:11px;padding:0 5px}
  body.nav-mini .navf{flex-direction:column}body.nav-mini .navme{justify-content:center}
  body.nav-mini .ng+button{margin-top:10px}
}
.nind{display:none}
@media(max-width:980px){
  .ncol{display:none!important}
  body.nav-on .top{display:none}
  body.nav-on .wrap{padding-top:calc(84px + env(safe-area-inset-top));padding-bottom:40px}
  #tabs.nav{top:calc(10px + env(safe-area-inset-top));left:12px;right:12px;bottom:auto;border-radius:999px;padding:6px;justify-content:space-between;gap:2px;max-width:520px;margin:0 auto}
  .nscroll{display:contents}.ng{display:none}
  .nind{display:block;position:absolute;z-index:0;top:6px;bottom:6px;right:0;width:0;border-radius:999px;background:var(--paper);box-shadow:0 6px 18px -8px rgba(0,0,0,.5);
    transition:transform .42s cubic-bezier(.34,1.45,.55,1),width .42s cubic-bezier(.34,1.45,.55,1)}
  .nind.still{transition:none}
  #tabs.nav button{z-index:1;flex:1 1 0;min-width:0;justify-content:center;gap:6px;min-height:54px;padding:4px;border-radius:999px;font-size:13px;color:rgba(242,239,232,.7);transition:color .25s}
  #tabs.nav button span{display:none;white-space:nowrap}
  #tabs.nav button .ni{width:32px;height:32px;background:none;transition:transform .3s}
  #tabs.nav button:active .ni{transform:scale(.86)}
  #tabs.nav button[aria-selected=true]{flex-grow:1.9;background:none;color:var(--ink)}
  #tabs.nav button[aria-selected=true] span{display:inline;animation:nfade .35s .08s both}
  #tabs.nav button[aria-selected=true] .ni{color:var(--signal)}
  @keyframes nfade{from{opacity:0;transform:translateX(6px)}to{opacity:1;transform:none}}
  #tabs.nav button.nx{display:none}
  #tabs.nav .nmore,#tabs.nav .nmore[hidden]{display:flex}
  #tabs.nav .nmore[aria-expanded=true] .ni{transform:rotate(90deg);color:var(--signal)}
  #tabs.nav button .nb{position:absolute;top:4px;left:calc(50% - 22px);min-width:18px;height:18px;font-size:11px;padding:0 5px}
  #tabs.nav button[aria-selected=true] .nb{position:static}
  #tabs.nav{z-index:42}
}
@media(prefers-reduced-motion:reduce){.nind,#tabs.nav button,.nsheet,.nscrim{transition:none!important;animation:none!important}}
.nsheet{position:fixed;z-index:40;left:0;right:0;bottom:0;background:linear-gradient(170deg,#262624,#141413);color:var(--paper);border-radius:28px 28px 0 0;padding:14px 16px calc(18px + env(safe-area-inset-bottom));max-height:80vh;overflow-y:auto}
.nsheet[hidden],.nscrim[hidden]{display:none}
.nscrim{position:fixed;inset:0;z-index:39;background:rgba(20,20,19,.45)}
.nsh{display:flex;align-items:center;justify-content:space-between;padding:4px 4px 12px}.nsh b{font-size:17px}.nsh .ic{color:var(--paper);border-color:rgba(242,239,232,.2);background:none}
.nsl{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
.nsl button{display:flex;flex-direction:column;align-items:center;gap:6px;background:var(--ink-3);border:0;border-radius:20px;padding:14px 6px;color:var(--paper);font:inherit;font-weight:800;font-size:13.5px;cursor:pointer;position:relative}
.nsl button .ni{display:grid;place-items:center;color:var(--signal)}.nsl button .ni svg{width:22px;height:22px}
.nsl button.on{background:var(--paper);color:var(--ink)}
.nsl button .nb{position:absolute;top:8px;left:8px;min-width:20px;height:20px;padding:0 6px;border-radius:99px;background:var(--signal);color:var(--ink);font-size:12px;font-weight:900;display:grid;place-items:center}
.nav-av{flex:none;width:38px;height:38px;border-radius:50%;background:var(--signal);color:var(--ink);display:grid;place-items:center;font-weight:900;font-size:16px}
@keyframes ndrop{from{opacity:0;transform:translateY(-10px) scale(.97)}to{opacity:1;transform:none}}@keyframes nfade2{from{opacity:0}to{opacity:1}}
@media(max-width:980px){.nsheet{top:calc(76px + env(safe-area-inset-top));left:12px;right:12px;bottom:auto;max-width:520px;margin:0 auto;border-radius:28px;padding:14px 16px 18px;transform-origin:top center;animation:ndrop .32s cubic-bezier(.34,1.3,.55,1) both;box-shadow:0 24px 60px -20px rgba(0,0,0,.6)}
  .nscrim{animation:nfade2 .25s both}}
.nsl .nsme{grid-column:1/-1;display:flex;flex-direction:row;justify-content:flex-start;gap:10px;background:none;border-top:1px solid rgba(242,239,232,.12);border-radius:0;padding:14px 4px 4px;margin-top:6px}
h1.pt{font-size:clamp(24px,3vw,32px);font-weight:800;line-height:1.3}
.ptrow{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-top:18px}
.ic.sm{width:42px;height:42px;flex:none}
/* overview */
.hgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr));gap:12px;margin-top:18px}
.hc{background:#fff;border-radius:26px;padding:18px;box-shadow:inset 0 0 0 1px var(--line);display:grid;gap:8px;align-content:start}
.hc.dk{background:var(--ink);color:var(--paper);box-shadow:none}.hc h3{font-size:14px;font-weight:800;color:var(--muted)}.hc.dk h3{color:rgba(242,239,232,.62)}
.hc .big{font-size:44px;font-weight:900;line-height:1.1;direction:ltr;text-align:right;letter-spacing:-.02em}.hc .big.o{color:var(--signal)}
.hc p{font-size:14px;font-weight:700;color:var(--muted)}.hc.dk p{color:rgba(242,239,232,.62)}.hc p b{color:var(--ink)}.hc.dk p b{color:var(--paper)}
.hc .go{justify-self:start;margin-top:4px}.hc.dk .go.line{color:var(--paper);box-shadow:inset 0 0 0 2px rgba(242,239,232,.18)}
.hc.warn{box-shadow:inset 0 0 0 2px var(--signal)}
/* filters, pages */
.flt{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}.flt select{min-height:44px;border:2px solid var(--line);background:#fff;border-radius:999px;padding:6px 14px;font:inherit;font-size:15px;font-weight:700;color:var(--ink);max-width:100%}
.flt select:focus{border-color:var(--signal);outline:none}
.pager{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:14px;font-size:14px;font-weight:800;color:var(--muted)}.pager:empty{display:none}
.ra .ct{background:transparent;color:var(--ink);box-shadow:inset 0 0 0 2px var(--line)}.ra .ct.on{background:var(--sand);box-shadow:none}
/* log */
.lg{list-style:none;display:grid;gap:6px;margin-top:14px}.lg li{background:#fff;border-radius:16px;padding:10px 14px;box-shadow:inset 0 0 0 1px var(--line);font-size:15px;font-weight:600;color:#3B3A36}
.lg li b{color:var(--ink);font-weight:800}.lg bdi{direction:ltr}.lg time{display:block;font-size:13px;font-weight:600;color:var(--muted);margin-top:2px}
/* system */
.sysr{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px 12px;align-items:center;background:#fff;border-radius:18px;padding:14px 16px;box-shadow:inset 0 0 0 1px var(--line);margin-top:8px}
.sysr b{font-weight:800}.sysr small{grid-column:1/-1;font-size:13px;font-weight:600;color:var(--muted)}
.ok2{background:var(--ink);color:var(--paper);border-radius:999px;padding:2px 12px 4px;font-size:13px;font-weight:800}.no2{background:var(--signal);color:var(--ink);border-radius:999px;padding:2px 12px 4px;font-size:13px;font-weight:800}
/* dialog and toast in the identity, instead of the browser's */
.dlg{position:fixed;inset:0;z-index:40;background:rgba(20,20,19,.48);display:grid;place-items:center;padding:16px}
.dlgc{width:100%;max-width:420px;background:var(--paper);border-radius:28px;padding:22px 20px;display:grid;gap:16px;box-shadow:0 20px 60px rgba(20,20,19,.3)}
.dlgc p{font-size:17px;font-weight:700;line-height:1.7}.dlgc input.f{margin-top:-4px}.dlgc .ra{justify-content:flex-start}.dlgc .btn.danger{background:var(--signal);color:var(--ink)}
.toast{position:fixed;z-index:45;left:50%;transform:translateX(-50%);bottom:24px;background:var(--ink);color:var(--paper);border-radius:999px;padding:12px 20px 14px;font-weight:800;font-size:15px;box-shadow:0 10px 30px rgba(20,20,19,.25);max-width:calc(100% - 32px)}
@media(min-width:981px){body.nav-on .toast{bottom:28px;left:calc(50% - 148px)}}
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
.tkSum{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:10px;margin:14px 0}.tkP{background:var(--ink);color:var(--paper);border-radius:14px;padding:12px 14px;cursor:pointer;border:0;text-align:right;font:inherit}.tkP b{display:block;font-size:16px}.tkP small{color:rgba(242,239,232,.7);font-size:13px}.tkP.on{outline:3px solid var(--signal)}
.bar{height:8px;border-radius:99px;background:rgba(20,20,19,.1);overflow:hidden;margin-top:8px}.bar i{display:block;height:100%;background:var(--signal);border-radius:99px}.tkP .bar{background:rgba(242,239,232,.18)}
.tkNew{background:#fff;border:1px solid var(--line);border-radius:16px;padding:16px;margin-top:14px;display:grid;gap:10px}.tkRow{display:grid;grid-template-columns:1fr 1fr;gap:10px}@media(max-width:600px){.tkRow{grid-template-columns:1fr}}
.tk{background:#fff;border:1px solid var(--line);border-radius:16px;padding:14px 16px;margin-top:10px}.tk h3{margin:0;font-size:17px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}.tk .meta{display:flex;flex-wrap:wrap;gap:4px 12px;color:var(--muted);font-size:13px;margin-top:4px}.tk .nt{white-space:pre-wrap;color:var(--ink-3);margin:8px 0 0;font-size:15px}
.tk .pct{font-weight:800;font-size:14px}.tk.late{border-color:var(--signal)}.tk .st{border-radius:99px;padding:1px 10px 3px;font-size:12px;font-weight:800;background:var(--sand);color:var(--ink)}.tk .st.doing{background:var(--ink);color:var(--paper)}.tk .st.done{background:var(--signal);color:var(--ink)}
.tk .up{display:grid;gap:8px;margin-top:10px;border-top:1px solid var(--line);padding-top:10px}.tk .up input[type=range]{width:100%;accent-color:var(--signal)}.tk .ups{list-style:none;margin:10px 0 0;padding:0;display:grid;gap:6px}.tk .ups li{font-size:14px;color:var(--ink-3);background:var(--paper);border-radius:10px;padding:6px 10px}.tk .ups small{color:var(--muted)}
.tk .acts{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
.tkFol{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0 0}.tkFol button{font:inherit;font-weight:800;font-size:14px;border:0;border-radius:99px;padding:8px 14px 10px;background:var(--sand);color:var(--ink);cursor:pointer}.tkFol button.hot{background:var(--signal)}.tkFol button b{font-size:16px;margin-inline-start:4px}.tkFol span{align-self:center;font-weight:800;color:var(--muted);font-size:14px}
.tkFh{margin:0;font-size:18px}.tkRow{grid-template-columns:1fr 1fr 1fr!important}@media(max-width:700px){.tkRow{grid-template-columns:1fr!important}}
.tk .pr{border-radius:99px;padding:1px 10px 3px;font-size:12px;font-weight:800;background:var(--signal);color:var(--ink)}.tk .pr.low{background:var(--sand);color:var(--muted)}
.tk .cd{font-weight:800;font-size:14px;margin-top:6px}.tk .cd.bad{color:var(--signal)}.tk .cd.ok{color:var(--ink)}
.tk .tag2{border:1px solid var(--line);border-radius:99px;padding:0 8px 2px;font-size:12px;font-weight:800}
.tk .ndg{background:var(--ink);color:var(--paper);border-radius:12px;padding:10px 12px;margin-top:10px;display:flex;gap:10px;align-items:center;justify-content:space-between;flex-wrap:wrap;font-size:15px}.tk .ndg .btn{min-height:36px;padding:4px 14px 6px;font-size:14px}
.tk .cl{list-style:none;margin:10px 0 0;padding:0;display:grid;gap:4px}.tk .cl label{display:flex;gap:8px;align-items:center;font-size:15px;cursor:pointer}.tk .cl input{width:18px;height:18px;accent-color:var(--signal)}.tk .cl .dn{text-decoration:line-through;color:var(--muted)}
.tk .ups li.k-nudge{background:var(--ink);color:var(--paper)}.tk .ups li.k-nudge small{color:rgba(242,239,232,.7)}.tk .ups li.k-comment{background:#fff;border:1px solid var(--line)}
.tl{display:block;font-size:14px;font-weight:800;color:var(--muted)}.tl .f,.tl input[type=range]{display:block;margin-top:6px}.tl .tkpv{color:var(--ink)}.tkNew .f,.tk .up .f{border:2px solid var(--line);border-radius:12px;padding:10px 12px;font:inherit;font-size:15px;background:var(--paper);color:var(--ink);box-sizing:border-box;width:100%}
.rnd{display:flex;gap:10px;align-items:center;justify-content:space-between;flex-wrap:wrap;margin-top:14px;background:var(--ink);color:var(--paper);border-radius:14px;padding:12px 16px}.rnd b{color:var(--signal)}.rnd small{display:block;color:rgba(242,239,232,.7);font-size:13px;margin-top:2px}.rnd .btn.line{color:var(--paper);border-color:rgba(242,239,232,.4)}
.watx{margin-top:14px;background:#fff;border:1px solid var(--line);border-radius:14px;padding:12px 16px}.watx summary{cursor:pointer;font-weight:700;list-style:none}.watx summary::-webkit-details-marker{display:none}.watx summary::before{content:'＋ ';color:var(--signal)}.watx[open] summary::before{content:'－ '}.watx summary small{display:block;font-weight:400;color:var(--muted);font-size:13px;margin-top:2px}.watx textarea{width:100%;margin-top:12px;font:inherit;font-size:15px;line-height:1.7;padding:12px;border:1px solid var(--line);border-radius:10px;background:var(--paper);resize:vertical}.watx .hint{font-size:13px;color:var(--muted);margin:8px 0}.watx .acts{display:flex;gap:10px;align-items:center}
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
.mrow .nm{font-size:15px;font-weight:800;direction:ltr;unicode-bidi:isolate;color:var(--muted)}.mrow .dn{font-size:18px;font-weight:800;margin-left:6px}
.inv{margin-top:14px;background:var(--sand);border-radius:24px;padding:18px 16px;display:grid;gap:12px}
.inv h3{font-size:17px;font-weight:800}.inv label.l{display:grid;gap:6px;font-size:14px;font-weight:800;color:var(--muted)}
.roles{display:grid;gap:8px}.roles label{display:flex;gap:10px;align-items:flex-start;background:#fff;border-radius:16px;padding:12px 14px;font-size:15px;font-weight:700;cursor:pointer;box-shadow:inset 0 0 0 2px transparent}
.roles label:has(input:checked){box-shadow:inset 0 0 0 2px var(--signal)}.roles label.off{opacity:.55;cursor:default}
.roles input{accent-color:var(--signal);width:20px;height:20px;margin-top:3px;flex:none}.roles small{display:block;font-size:13px;font-weight:600;color:var(--muted)}
.newlink{margin-top:12px;background:var(--ink);color:var(--paper);border-radius:24px;padding:18px 16px;display:grid;gap:10px}
.newlink b{font-size:17px}.newlink code{display:block;font-family:inherit;font-weight:800;font-size:14px;direction:ltr;text-align:left;background:var(--ink-3);border-radius:14px;padding:10px 12px;overflow-wrap:anywhere}
.newlink p{font-size:13px;font-weight:600;color:rgba(242,239,232,.62)}.newlink .ra .btn.line{color:var(--paper);box-shadow:inset 0 0 0 2px rgba(242,239,232,.14)}
/* tabs and the content platform */
.tabs{display:flex;gap:6px;margin-top:18px}.tabs button{background:none;border:0;cursor:pointer;font-size:16px;font-weight:800;color:var(--muted);padding:10px 14px 12px;min-height:44px;border-bottom:3px solid transparent;margin-bottom:-2px}
.tabs button[aria-selected=true]{color:var(--ink);border-color:var(--signal)}
.cup{margin-top:22px;background:var(--ink);color:var(--paper);border-radius:28px;padding:20px 18px;display:grid;gap:12px}
.cup h2{font-size:22px;font-weight:800}.cup h2 .hl{color:var(--signal)}.cup p{font-size:14px;font-weight:600;color:rgba(242,239,232,.62)}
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
h3.grp{font-size:19px;font-weight:800;margin-top:22px}
.fd.off{opacity:.55}.fd .ign{margin-top:8px;font-size:13px;font-weight:700;color:var(--muted)}.fd .fa{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}.fd .fa .btn{min-height:36px;padding:5px 12px 7px;font-size:13px}
.ann{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px 14px;align-items:center;background:#fff;border-radius:20px;padding:14px 16px;box-shadow:inset 0 0 0 1px var(--line);margin-top:8px}
.ann.wait{box-shadow:inset 0 0 0 2px var(--signal)}.ann b{font-size:17px;font-weight:800}.ann .cd{font-weight:900;color:var(--signal);direction:ltr;display:inline-block}
.annf{margin-top:14px;background:var(--sand);border-radius:24px;padding:16px;display:grid;gap:10px}.annf label{display:grid;gap:6px;font-size:14px;font-weight:800;color:var(--muted)}
.wa{max-width:360px;background:#fff;border-radius:4px 18px 18px 18px;padding:12px 14px 6px;box-shadow:0 1px 2px rgba(20,20,19,.12);font-size:15px;line-height:1.8;white-space:pre-wrap}
.wa .wb{display:block;text-align:center;border-top:1px solid var(--line);margin-top:10px;padding-top:8px;font-weight:800;color:#1a73c9}
.annf select{min-height:48px;border:2px solid var(--line);background:#fff;border-radius:16px;padding:8px 12px;font:inherit;font-size:16px}
@media(max-width:700px){.ann{grid-template-columns:minmax(0,1fr)}}
.pgbox{margin-top:16px;background:var(--sand);border-radius:24px;padding:16px;display:grid;gap:10px}.pgbox h3{font-size:18px;font-weight:800}
.pv{position:fixed;inset:0;z-index:30;background:var(--paper);overflow-y:auto}.pv .pvh{position:sticky;top:0;background:var(--ink);color:var(--paper);display:flex;align-items:center;justify-content:space-between;gap:10px;padding:10px 16px;z-index:2}
.pv .pvh b{font-weight:800}.pv .pvh .btn{background:var(--paper);color:var(--ink)}
.rd{max-width:760px;margin:0 auto;padding:24px 16px 80px;font-size:18px;line-height:1.9}.rd h1{font-size:clamp(28px,5vw,40px);font-weight:800;line-height:1.3}.rd h1 em{font-style:normal;color:var(--signal)}
.rd .sec{margin-top:36px;padding-top:22px;border-top:2px solid var(--line)}.rd .sec>h2{font-size:26px;font-weight:800;line-height:1.35}.rd .sec>h2 small{display:block;font-size:15px;color:var(--signal);font-weight:800}
.rd h3{font-size:21px;font-weight:800;margin-top:20px}.rd p{margin-top:10px}.rd ul{margin:10px 22px 0 0}.rd li{margin-top:4px}
.rd .note{background:var(--sand);border-radius:20px;padding:12px 16px;margin-top:14px}.rd .note b{display:block;font-size:14px;color:var(--signal)}
.rd .quote{background:var(--ink);color:var(--paper);border-radius:24px;padding:16px 20px;margin-top:14px;font-weight:800}
.rd table{width:100%;border-collapse:separate;border-spacing:0 6px;margin-top:12px;font-size:15px}.rd th{background:var(--ink);color:var(--paper);padding:8px 10px;text-align:right}.rd td{background:#fff;padding:8px 10px}
.rd figure{margin-top:14px}.rd figure img{width:100%;border-radius:18px;background:#fff;display:block}.rd figcaption{font-size:13px;color:var(--muted);margin-top:4px}
.rd .key{display:inline-block;margin-top:16px;background:var(--ink);color:var(--paper);border-radius:999px;padding:6px 16px;font-weight:800}.rd .key b{color:var(--signal)}
.rd .lock{background:var(--ink);color:var(--paper);border-radius:24px;padding:14px 18px;margin-top:12px;font-weight:700}.rd .lock b{color:var(--signal)}
.gbtn{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-top:12px;background:var(--sand);border-radius:22px;padding:14px 16px;border:0;width:100%;cursor:pointer;text-align:right;font:inherit}
.gbtn b{font-size:17px;font-weight:800}.gbtn small{display:block;font-size:14px;font-weight:600;color:var(--muted)}.gbtn .btn{flex:none}
.gd h2.sec{margin-top:28px}.gd .about{font-size:16px;line-height:1.85;color:#3B3A36;margin-top:6px}
.sevs{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:8px;margin-top:12px}.sevs div{background:#fff;border-radius:18px;padding:12px 14px;box-shadow:inset 0 0 0 1px var(--line);font-size:14px;font-weight:600;color:#3B3A36}.sevs .sv{margin-left:6px}
.lvls{display:grid;gap:8px;margin-top:12px}.lvls div{background:var(--sand);border-radius:18px;padding:12px 14px}.lvls b{font-weight:800}.lvls p{font-size:14px;color:#3B3A36;margin-top:4px}
.gcat{margin-top:22px}.gcat h3{font-size:20px;font-weight:800}.gcat h3 small{color:var(--signal);font-size:14px;margin-left:8px}.gcat>p{font-size:15px;color:var(--muted);font-weight:600;margin-top:2px}
.gr{background:#fff;border-radius:18px;padding:12px 16px;box-shadow:inset 0 0 0 1px var(--line);margin-top:8px}.gr .hd{display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center}.gr h4{font-size:16px;font-weight:800}
.gr .id{direction:ltr;font-size:12px;font-weight:800;color:var(--muted)}.gr p{font-size:15px;margin-top:6px;line-height:1.8}.gr .why{color:var(--muted);font-size:14px}.gr .why::before{content:"ليش؟ ";font-weight:800;color:var(--ink)}
.cmp{margin-top:12px;background:var(--sand);border-radius:22px;padding:14px 16px}.cmp b{font-weight:800}.cmp ul{list-style:none;display:grid;gap:4px;margin-top:8px}.cmp li{font-size:14px;font-weight:600;background:#fff;border-radius:12px;padding:6px 12px}
.coms{margin-top:22px}.com{background:#fff;border-radius:16px;padding:10px 14px;box-shadow:inset 0 0 0 1px var(--line);margin-top:6px}.com.mine{background:var(--sand);box-shadow:none}.com b{font-weight:800}.com time{font-size:12px;font-weight:600;color:var(--muted);margin-right:6px}.com p{font-size:15px;margin-top:2px;white-space:pre-wrap}
.cform{display:flex;gap:8px;margin-top:10px;align-items:flex-end}.cform textarea{flex:1;min-height:52px;border:2px solid var(--line);border-radius:16px;padding:10px 14px;font:inherit;font-size:15px;resize:vertical;background:#fff}.cform textarea:focus{border-color:var(--signal);outline:none}ul.okl{list-style:none;display:grid;gap:4px;margin-top:8px}ul.okl li{font-size:15px;font-weight:600;padding-right:20px;position:relative}ul.okl li::before{content:"";position:absolute;right:0;top:9px;width:10px;height:10px;border-radius:50%;background:var(--signal)}
.stt{border-radius:999px;padding:2px 10px 4px;font-size:12px;font-weight:900;white-space:nowrap}.stt.needs_work{background:var(--sand)}.stt.ai_ok{background:var(--ink);color:var(--paper)}.stt.approved{background:var(--signal)}.stt.returned{box-shadow:inset 0 0 0 2px var(--line);color:var(--muted)}
.crow{cursor:pointer}.crow:hover{box-shadow:inset 0 0 0 2px var(--signal)}
@media(max-width:700px){.auth{place-items:start center;min-height:0;padding-top:28px}.stats{grid-template-columns:repeat(2,minmax(0,1fr))}.row,.mrow{grid-template-columns:minmax(0,1fr)}.ra{justify-content:flex-start}}
</style></head><body><main class="wrap">
<div class="top"><div class="brand"><img src="/assets/brand/ramz-mark-orange.png" alt="">أكاديمية رمـز<small>الإدارة</small></div>
<div class="acts" id="acts" hidden><button class="ic" id="gear" title="حسابي" aria-label="حسابي: كلمة السر والخروج" aria-expanded="false" aria-controls="side"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="8" r="3.6"/><path d="M5 20.5c.8-3.8 3.6-6 7-6s6.2 2.2 7 6"/></svg></button></div></div>

<nav class="tabs nav" id="tabs" aria-label="أقسام الإدارة" hidden><span class="nind" id="navInd" aria-hidden="true"></span><div class="navb"><img src="/assets/brand/ramz-mark-orange.png" alt=""><span class="nbt">أكاديمية رمـز</span><small>الإدارة</small><button type="button" class="ncol" id="navCol" title="صغّر القائمة" aria-label="صغّر القائمة"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="4"/><path d="M15 4v16"/></svg></button></div><div class="nscroll"><div class="ng" data-gl="0">نظرة عامة</div><button data-t="home" data-g="0" aria-selected="false" title="الرئيسية"><i class="ni"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 11l8-7 8 7v9a1 1 0 0 1-1 1h-5v-6h-4v6H5a1 1 0 0 1-1-1z"/></svg></i><span>الرئيسية</span><b class="nb" data-nb="home" hidden></b></button><div class="ng" data-gl="1">الأكاديمية</div><button data-t="subs" data-g="1" aria-selected="false" title="المسجّلين"><i class="ni"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="9" cy="8" r="3.5"/><path d="M3 20c.6-3.4 3-5.5 6-5.5s5.4 2.1 6 5.5"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 14.5c1.6.8 2.7 2.6 3 5.5"/></svg></i><span>المسجّلين</span><b class="nb" data-nb="subs" hidden></b></button><button data-t="content" data-g="1" aria-selected="false" title="المحتوى"><i class="ni"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 13h7M9 17h5"/></svg></i><span>المحتوى</span><b class="nb" data-nb="content" hidden></b></button><button data-t="tasks" data-g="1" aria-selected="false" title="المهام"><i class="ni"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6h11M9 12h11M9 18h11"/><path d="M3.5 6l1.2 1.2L7 5M3.5 12l1.2 1.2L7 11M3.5 18l1.2 1.2L7 17"/></svg></i><span>المهام</span><b class="nb" data-nb="tasks" hidden></b></button><button data-t="ann" data-g="1" aria-selected="false" title="الإعلانات"><i class="ni"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 10v4a1 1 0 0 0 1 1h2l5 4V5L7 9H5a1 1 0 0 0-1 1z"/><path d="M16 9a4 4 0 0 1 0 6M19 6a8 8 0 0 1 0 12"/></svg></i><span>الإعلانات</span><b class="nb" data-nb="ann" hidden></b></button><div class="ng" data-gl="2">الإدارة</div><button data-t="team" data-g="2" aria-selected="false" title="الفريق"><i class="ni"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="8" r="3.5"/><path d="M5 21c.7-4 3.5-6.5 7-6.5s6.3 2.5 7 6.5"/></svg></i><span>الفريق</span><b class="nb" data-nb="team" hidden></b></button><button data-t="log" data-g="2" aria-selected="false" title="السجل"><i class="ni"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h10"/></svg></i><span>السجل</span><b class="nb" data-nb="log" hidden></b></button><button data-t="sys" data-g="2" aria-selected="false" title="النظام"><i class="ni"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6z"/><path d="M9 12l2 2 4-4"/></svg></i><span>النظام</span><b class="nb" data-nb="sys" hidden></b></button></div><button type="button" class="nmore" id="navMore" aria-expanded="false" aria-controls="navSheet" title="المزيد"><i class="ni"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M5 12h.01M12 12h.01M19 12h.01"/></svg></i><span>المزيد</span><b class="nb" id="nbMore" hidden></b></button><div class="navf"><div class="navme"><span class="nav-av" id="navAv">؟</span><span class="navmt" id="navMe"></span></div><button type="button" id="navSet" title="الإعدادات" aria-label="الإعدادات"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/></svg></button><button type="button" id="navOut" title="تسجيل الخروج" aria-label="تسجيل الخروج"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3"/><path d="M10 16l-4-4 4-4M6 12h10"/></svg></button></div></nav><div class="nsheet" id="navSheet" hidden><div class="nsh"><b>كل الأقسام</b><button type="button" class="ic" id="navSheetX" aria-label="أغلق">✕</button></div><div class="nsl" id="navSheetL"></div></div><div class="nscrim" id="navScrim" hidden></div>

<section class="auth" id="vLogin" hidden><form class="card" id="fLogin" novalidate>
<h1>دخول <span class="hl">الإدارة</span></h1>
<label>اسم المستخدم<input class="f" id="lName" name="username" autocomplete="username" autocapitalize="off" spellcheck="false" dir="ltr" placeholder="ramz001" required></label>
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
<div class="ptrow"><h1 class="pt" id="pageT"></h1><button class="ic sm" id="reload" title="تحديث" aria-label="تحديث"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.34-5.66"/><path d="M20 4v5h-5"/></svg></button></div>
<div id="homeBox" hidden>
<div class="hgrid">
<div class="hc dk" id="hSubs"><h3>المسجّلين</h3><div class="big" id="hTotal">—</div><p id="hSubsP"></p><button class="btn line go" data-go="subs" data-st="waiting" id="hWait">بانتظار التواصل</button></div>
<div class="hc" id="hContent" hidden><h3>المحتوى</h3><div class="big o" id="hCw">—</div><p>تقارير تنتظر قرارك: تعتمدها أو ترجّعها للكاتب.</p><p id="hCost"></p><button class="btn go" data-go="content">افتح المحتوى</button></div>
<div class="hc" id="hTasks"><h3 id="hTkH">المهام</h3><div class="big" id="hTk">—</div><p id="hTkP"></p><button class="btn line go" data-go="tasks">المهام</button></div>
<div class="hc" id="hTeam" hidden><h3>الفريق</h3><div class="big" id="hPeople">—</div><p id="hTeamP"></p><button class="btn line go" data-go="team">الفريق</button></div>
<div class="hc warn" id="hAnn" hidden><h3>إعلانات بتطلع قريب</h3><div id="hAnnL"></div><button class="btn line go" data-go="ann">الإعلانات</button></div>
<div class="hc" id="hBackup" hidden><h3>النسخة الاحتياطية</h3><p id="hBk"></p><button class="btn line go" data-go="sys">النظام</button></div>
</div>
<div class="ints" id="hInts"></div>
<div id="hLogW" hidden><h2 class="sec">آخر العمليات</h2><ul class="lg" id="log"></ul><button class="btn line" data-go="log" style="margin-top:12px">السجل كامل</button></div>
</div>
<div id="subsBox">
<div class="stats"><div class="st"><small>كل المسجّلين</small><b id="sTotal">—</b></div><div class="st new"><small>جدد من آخر زيارة</small><b id="sNew">—</b></div>
<div class="st"><small>آخر 7 أيام</small><b id="sWeek">—</b></div><div class="st"><small>آخر تسجيل</small><b id="sLast" style="font-size:17px;line-height:1.6;direction:rtl">—</b></div></div>
<div class="ints" id="ints"></div>
<div class="rnd" id="rnd"><span>نتواصل الحين بخصوص: <b id="rndL">—</b> <small id="rndN"></small></span><button class="btn line" type="button" id="rndNew" hidden>جولة جديدة</button></div>
<div class="flt"><select id="fInt" aria-label="الاهتمام"><option value="">كل الاهتمامات</option></select>
<select id="fDays" aria-label="الفترة"><option value="0">كل الأوقات</option><option value="1">آخر يوم</option><option value="7">آخر 7 أيام</option><option value="30">آخر 30 يوم</option><option value="90">آخر 3 شهور</option></select>
<select id="fSt" aria-label="التواصل"><option value="">الكل</option><option value="waiting">بانتظار التواصل</option><option value="contacted">تواصلنا معه</option></select></div>
<div class="xlrow"><div class="search"><input id="q" type="search" placeholder="ابحث بالاسم أو الرقم" aria-label="ابحث بالاسم أو الرقم"></div><a class="btn sig" id="xl" href="/api/admin/export.csv">حمّل Excel</a></div>
<details class="watx" id="watx"><summary>رسالة واتساب الجاهزة <small>تنفتح مكتوبة لما تضغط «واتساب» عند أي مسجّل</small></summary>
<textarea id="waT" rows="10" dir="rtl" aria-label="رسالة واتساب الجاهزة"></textarea>
<p class="hint">اكتب <b>{الاسم}</b> لو تبي اسم الشخص الأول يطلع في الرسالة. والنص بين نجمتين *هكذا* يطلع عريض في واتساب.</p>
<div class="acts"><button class="btn sig" type="button" id="waSave">احفظ الرسالة</button><span id="waOk" role="status" style="font-weight:700"></span></div></details>
<p class="msg" id="msg" role="status"></p><div class="list" id="list"></div><div class="pager" id="pager"></div>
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
<button type="button" class="gbtn" id="gOpen"><span><b>دليل كتابة المذكرات</b><small id="gOpenS">القواعد اللي يمشي عليها كل كاتب، وعليها تنفحص المذكرة.</small></span><span class="btn line">اقرأ الدليل</span></button>
<section class="gd" id="gBox" hidden><div class="acts" style="margin-top:18px"><button class="btn line" type="button" id="gBack">رجوع للمحتوى</button></div><div id="gBody"></div></section>
<section id="cRun" hidden><h2 class="sec" id="cRunT">جاري الفحص</h2><p class="detect" id="cDetect" hidden></p><ol class="steps" id="cSteps"></ol><div class="bar"><i id="cBar"></i></div></section>
<section id="cRep" hidden><h2 class="sec" id="cRepT"></h2><p class="sub" id="cRepS"></p><div class="verdict" id="cVerdict"></div>
<div class="acts" id="cOwner" hidden style="margin-top:12px"><button class="btn" id="cApprove">اعتمد</button><button class="btn line" id="cReturn">رجّعه للكاتب</button><button class="btn line" id="cDel">احذف التقرير</button></div>
<div class="pgbox" id="pgBox" hidden><h3>صفحة القراءة في الموقع</h3><p class="sub" id="pgS"></p>
<div class="acts"><button class="btn sig" type="button" id="pgMake">جهّز صفحة القراءة</button><button class="btn line" type="button" id="pgView" hidden>معاينة</button>
<button class="btn" type="button" id="pgPub" hidden>انشر في الموقع</button><button class="btn line" type="button" id="pgUnpub" hidden>شيله من الموقع</button>
<label class="btn line" id="pgUpW" hidden>ارفع الملف<input type="file" id="pgUp" accept="application/pdf" hidden></label></div>
<div id="pgRun" hidden><div class="bar"><i id="pgBar"></i></div><p class="sub" id="pgRunT"></p></div><p class="err" id="pgE" role="alert"></p></div>
<div class="cmp" id="cCmp" hidden></div>
<div id="cGroups"></div><div id="cPassW" hidden><h3 class="grp">مطابق</h3><ul class="okl" id="cPass"></ul></div>
<div class="coms"><h3 class="grp">التعليقات</h3><p class="sub">بين الكاتب والمراجعين على هذا التقرير. يوصلهم تنبيه بالإيميل لو بريدهم مضاف.</p><div id="cComs"></div>
<form class="cform" id="cComF" novalidate><textarea id="cComT" maxlength="1000" placeholder="اكتب تعليقك" aria-label="تعليق"></textarea><button class="btn">أرسل</button></form></div></section>
<h2 class="sec" id="cListH">التقارير</h2><p class="sub" id="cListS">كل فحص ينحفظ تقريره هنا، تحت مذكرته وجزئه.</p><div id="cList"></div>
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
<section id="team" hidden><p class="sub">مين يقدر يدخل هذي الصفحة. المالكين (اثنين بالكثير) بس يضيفون ويشيلون.</p>
<div class="tlist" id="tList"></div>
<form class="inv" id="fInv" novalidate><h3>أضف شخص</h3>
<label class="l">اسم الشخص<input class="f" id="iName" autocomplete="off" maxlength="40" placeholder="مثل: سارة العتيبي"></label>
<p class="sub" style="margin-top:-4px" id="iPrev">الصفحة تصنع له اسم مستخدم من اسمه بالإنجليزي (3 حروف من الاسم الأول وحرفين من الثاني، مثل <bdi dir="ltr">sarot</bdi>)، ويطلع له في رابط الدعوة. ما يقدر يدخل أحد إلا باسم مستخدم من هنا.</p>
<div class="roles" role="radiogroup" aria-label="الصلاحية">
<label><input type="radio" name="role" value="member" checked><span>عضو<small>يشوف المسجّلين، يتواصل معهم، يحذف من يطلب «إيقاف»، ويحمّل Excel</small></span></label>
<label><input type="radio" name="role" value="writer"><span>كاتب محتوى<small>يرفع مذكراته ويفحصها ويشوف تقاريرها بس. ما يشوف المسجّلين ولا الفريق</small></span></label>
<label><input type="radio" name="role" value="reviewer"><span>مراجع محتوى<small>يشوف تقارير كل الكتّاب، ويعتمدها أو يرجّعها، ويعلّق، ويتجاهل ملاحظة بسبب. ما يشوف المسجّلين ولا الفريق</small></span></label>
<label><input type="radio" name="role" value="tasker"><span>مهام فقط<small>يشوف مهامه بس: يضيفها ويحدّث وين وصل. ما يشوف المسجّلين ولا المحتوى ولا الفريق</small></span></label>
<label id="rOwner"><input type="radio" name="role" value="owner"><span>مالك<small id="rOwnerS">ويضيف أعضاء ويشيلهم. المالكين اثنين بالكثير</small></span></label></div>
<p class="err" id="iErr" role="alert"></p>
<button class="btn">أنشئ رابط دعوة</button></form>
<div class="newlink" id="nl" hidden><b id="nlT"></b><code id="nlL"></code>
<div class="ra"><button class="btn sig" id="nlCopy">انسخ الرابط</button><button class="btn line" id="nlShare" hidden>شارك</button></div>
<p>الرابط لمرة وحدة ويصلح 24 ساعة. أرسله للشخص نفسه بس، وهو يختار كلمة سره. ما يطلع مرة ثانية: إذا ضاع، سوّ رابط جديد.</p></div>
</section>


<section id="annBox" hidden><p class="sub">رسالة واتساب للمسجّلين اللي طلبوا هذا النوع من الجديد. تطلع بعد <b id="annDelay">ساعة</b> من إنشائها، وخلالها تقدر تلغيها لو صار شي بالغلط. لما تنشر المنصة جزء، ينشئ الإعلان بنفسه.</p>
<div class="sysr" style="margin-top:14px"><b>واتساب</b><span id="annWa">—</span><small id="annWaN"></small></div>
<div id="annList"></div>
<form class="annf" id="fAnn" novalidate><h3 style="font-size:17px;font-weight:800">إعلان بيدك</h3><p class="sub" style="margin-top:-6px">لشي انتشر برّا المنصة (مثل جزء أو دورة نشرناها من الموقع).</p>
<label>لمين؟<select id="annInt"></select></label>
<label>وش الجديد؟ (اسم المذكرة أو الجزء أو الدورة)<input class="f" id="annTitle" maxlength="120" placeholder="مثل: الجزء الثاني من مذكرة «أتمتة الأعمال من الصفر»"></label>
<label>سطر قصير تحته<input class="f" id="annLine" maxlength="160"></label>
<label>الرابط<input class="f" id="annUrl" dir="ltr" maxlength="300" value="https://academy.ramz.net.sa/"></label>
<div><div class="sub" style="font-weight:800;margin-bottom:6px">كذا توصل الرسالة:</div><div class="wa" id="annPrev"></div></div>
<p class="err" id="annE" role="alert"></p><button class="btn sig">أنشئ الإعلان (يطلع بعد ساعة)</button></form>
</section>
<section id="logBox" hidden><p class="sub">كل عملية في هذي الصفحة: مين سوّاها ومتى. الأرقام تنكتب مخفية.</p>
<div class="flt"><select id="logUser" aria-label="الشخص"><option value="">كل الفريق</option></select>
<select id="logKind" aria-label="نوع العملية"><option value="">كل العمليات</option><option value="subs">المسجّلين</option><option value="content">المحتوى</option><option value="team">الفريق والدخول</option><option value="system">النظام</option><option value="announce">الإعلانات</option><option value="tasks">المهام</option><option value="login">دخول القرّاء</option></select>
<select id="logDays" aria-label="الفترة"><option value="0">كل الأوقات</option><option value="1">آخر يوم</option><option value="7">آخر 7 أيام</option><option value="30">آخر 30 يوم</option></select></div>
<ul class="lg" id="logList"></ul><p class="empty" id="logEmpty" hidden>ما فيه عمليات بهذا الفلتر.</p><button class="btn line" id="logMore" hidden style="margin-top:12px">أقدم</button>
</section>
<section id="tasksBox" hidden>
<p class="sub" id="tkLead"></p>
<div class="tkFol" id="tkFol" hidden></div>
<div class="tkSum" id="tkSum"></div>
<div class="flt" id="tkFlt"><select id="tkWho" aria-label="الشخص"><option value="">كل الفريق</option></select>
<select id="tkSt" aria-label="الحالة"><option value="open">المفتوحة</option><option value="follow">تحتاج متابعة</option><option value="late">المتأخرة</option><option value="soon">تسليمها خلال يومين</option><option value="todo">ما بدأت</option><option value="doing">شغّالة</option><option value="done">خلصت</option><option value="">الكل</option></select>
<button class="btn sig" type="button" id="tkAdd">مهمة جديدة</button></div>
<form class="tkNew" id="tkNew" hidden novalidate><h3 class="tkFh">مهمة جديدة</h3>
<label class="tl">المهمة<input class="f" id="tkT" maxlength="140" placeholder="مثل: كتابة الجزء الثالث"></label>
<label class="tl">تفاصيل (اختياري)<textarea class="f" id="tkN" rows="2" maxlength="2000" placeholder="وش المطلوب بالضبط، وأي رابط أو ملاحظة"></textarea></label>
<label class="tl">خطوات المهمة (اختياري): كل خطوة في سطر، والتقدّم يُحسب منها بنفسه<textarea class="f" id="tkC" rows="3" placeholder="كتابة المسودة&#10;مراجعة اللغة&#10;رفعها على المنصة"></textarea></label>
<div class="tkRow"><label class="tl" id="tkForL">لمين؟<select class="f" id="tkFor"></select></label>
<label class="tl">الأولوية<select class="f" id="tkPr"><option value="normal">عادية</option><option value="high">عاجلة</option><option value="low">على مهل</option></select></label>
<label class="tl">موعد التسليم<input class="f" type="date" id="tkDue" required></label></div>
<p class="err" id="tkErr" role="alert"></p><div class="acts"><button class="btn sig">أضف المهمة</button><button class="btn line" type="button" id="tkCancel">إلغاء</button></div></form>
<div id="tkList"></div>
</section>
<section id="sysBox" hidden><p class="sub">وش مربوط بصفحة الإدارة، والنسخ الاحتياطية.</p>
<div id="sysRows"></div>
<h2 class="sec">صرف Claude</h2><p class="sub">كل فحص يصرف من رصيد حساب Console. حط حد للشهر: لما يوصله الصرف، يوقف أي فحص جديد لين الشهر الجاي (الخطوات اللي انفحصت قبل تبقى ببلاش).</p>
<div class="sysr"><b>هالشهر</b><span id="spNow">—</span><small id="spNote"></small></div>
<form class="xlrow" id="fCap2" novalidate><div class="search" style="margin:0"><input class="f" id="capIn" dir="ltr" inputmode="decimal" maxlength="8" placeholder="مثل 30" aria-label="حد الشهر بالدولار"></div><button class="btn">احفظ الحد</button></form>
<h2 class="sec">التنبيهات بالإيميل</h2><p class="sub">إيميل للمراجعين لما يرفع كاتب مذكرة أو يعلّق، وللكاتب لما يعتمد تقريره أو يرجع له أو يجيه تعليق. كل شخص يحط بريده من «الإعدادات»، والمالك يحطه لأي عضو من «الفريق».</p>
<div class="sysr"><b id="mlS">بريد الإرسال</b><span id="mlB">—</span><small id="mlNote"></small></div>
<div class="sysr"><b id="ntS">—</b><button class="btn line" id="ntBtn" type="button">—</button><small id="ntNote"></small></div>
<div class="acts" style="margin-top:10px"><button class="btn line" id="mlTest" type="button">أرسل إيميل تجربة لي</button></div>
<h2 class="sec">النسخ الاحتياطية</h2>
<p class="sub">كل يوم تنحفظ نسخة من قائمة المسجّلين والتقارير وحسابات الفريق على الخادم، ونحتفظ بآخر <span id="bkKeep">14</span>. نزّل نسخة من وقت لوقت واحفظها عندك برّا الخادم: لو صار للخادم شي، هي اللي ترجّع كل شي. فيها أرقام المسجّلين: لا ترسلها لأحد.</p>
<div class="acts" style="margin-top:12px"><button class="btn sig" id="bkNow">خذ نسخة الحين</button></div>
<div class="list" id="bkList"></div>
</section>
<div class="dlg" id="dlg" hidden role="alertdialog" aria-modal="true" aria-labelledby="dlgT"><div class="dlgc"><p id="dlgT"></p><input class="f" id="dlgIn" hidden maxlength="300"><div class="ra"><button class="btn danger" id="dlgOk">تأكيد</button><button class="btn line" id="dlgNo">رجوع</button></div></div></div>
<div class="toast" id="toast" role="status" hidden></div>
<div class="pv" id="pv" hidden role="dialog" aria-modal="true" aria-label="معاينة صفحة القراءة"><div class="pvh"><b id="pvT">معاينة صفحة القراءة</b><button class="btn" type="button" id="pvX">سكّر المعاينة</button></div><div class="rd" id="pvB"></div></div>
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
<div class="box"><h3>بريدك للتنبيهات</h3><form id="fMyEm" novalidate><p class="sub" style="margin-top:-6px">يوصلك إيميل لما يجيك تقرير جديد أو تعليق أو يتغيّر حال تقريرك. فاضي = بدون تنبيهات.</p>
<input class="f" id="myEm" type="email" dir="ltr" maxlength="120" autocomplete="email" placeholder="name@example.com" aria-label="بريدك"><p class="err" id="myEmE" role="alert"></p><button class="btn">احفظ</button></form></div>
<button class="btn wide" id="out">تسجيل الخروج</button>
</aside>
<script>
(function(){
  const $=(s)=>document.querySelector(s), KEY='ramz-academy:admin-last-seen';
  let rows=[],labels={},seen=0,me=null,code=''; try{seen=+localStorage.getItem(KEY)||0}catch(_){}
  const esc=(s)=>String(s).replace(/[&<>"']/g,(c)=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const t=(s)=>new Date(s.replace(' ','T')+'Z');
  const when=(s)=>t(s).toLocaleString('ar-SA-u-ca-gregory-nu-latn',{timeZone:'Asia/Riyadh',day:'numeric',month:'long',year:'numeric',hour:'numeric',minute:'2-digit'});
  const ROLE={owner:'مالك',member:'عضو',writer:'كاتب محتوى',reviewer:'مراجع محتوى',tasker:'مهام فقط'};let tab='',NAMES={};
  const who=(u)=>NAMES[u]?esc(NAMES[u]):'<bdi>'+esc(u)+'</bdi>';
  // each role's sections, in the menu's order; one section only → no menu
  const NAV={owner:['home','subs','content','tasks','ann','team','log','sys'],member:['home','subs','tasks'],writer:['content','tasks'],reviewer:['content','tasks'],tasker:['tasks']};
  const BOX={ann:'annBox',home:'homeBox',subs:'subsBox',content:'contentBox',tasks:'tasksBox',team:'team',log:'logBox',sys:'sysBox',login:'loginBox'};
  const TITLE={ann:'الإعلانات',home:'الرئيسية',subs:'المسجّلين',content:'المحتوى',tasks:'المهام',team:'الفريق',log:'السجل',sys:'النظام'};
  // the identity's own confirm and notice, instead of the browser's
  let dlgDone=null;
  const sure=(text,ok)=>new Promise((res)=>{$('#dlgT').textContent=text;$('#dlgOk').textContent=ok||'تأكيد';$('#dlgIn').hidden=true;$('#dlg').hidden=false;dlgDone=res;$('#dlgNo').focus()});
  // the same box with a line to type in → the text, or null
  const sureIn=(text,ok,ph,val)=>new Promise((res)=>{$('#dlgT').textContent=text;$('#dlgOk').textContent=ok||'احفظ';const i=$('#dlgIn');i.hidden=false;i.value=val||'';i.placeholder=ph||'';
    $('#dlg').hidden=false;dlgDone=(v)=>res(v?i.value.trim():null);i.focus()});
  const dlgEnd=(v)=>{$('#dlg').hidden=true;if(dlgDone){const f=dlgDone;dlgDone=null;f(v)}};
  let toastT=0;const toast=(text)=>{const e=$('#toast');e.textContent=text;e.hidden=false;clearTimeout(toastT);toastT=setTimeout(()=>{e.hidden=true},3200)};
  const money=(x)=>'$'+(Number(x)||0).toFixed(2);
  const post=async(a,b)=>{try{const r=await fetch('/api/admin/'+a,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})});let j={};try{j=await r.json()}catch(_){}return Object.assign({status:r.status},j)}catch(_){return{status:0,error:'net'}}};
  const show=(v)=>{['vLogin','vJoin','vMain'].forEach((id)=>{$('#'+id).hidden=id!==v});$('#acts').hidden=v!=='vMain';if(v!=='vMain'){side(false);$('#tabs').hidden=true;document.body.classList.remove('nav-on')}};
  const side=(on)=>{$('#side').hidden=$('#scrim').hidden=!on;$('#gear').setAttribute('aria-expanded',String(on));if(on)$('#sideX').focus();else if(document.activeElement&&$('#side').contains(document.activeElement))$('#gear').focus()};
  const ERR={wrong:'الاسم أو كلمة السر غلط.',disabled:'حسابك موقوف. كلّم المالك.',phone:'اكتب رقم جوال سعودي يبدأ بـ 05.',email:'اكتب بريد صحيح، مثل name@example.com.',no_mail:'بريد الإرسال ما انضاف على الخادم للحين.',no_email:'حط بريدك أول من «الإعدادات».',locked:'محاولات كثيرة. جرّب بعد ربع ساعة.',net:'ما قدرنا نوصل. تأكد من الإنترنت وجرّب مرة ثانية.',
    password:'كلمة السر لازم 12 حرف أو أكثر، ومو نفس اسم المستخدم.',link:'الرابط انتهى أو انستخدم قبل. اطلب رابط جديد من المالك.',taken:'هذا الاسم موجود من قبل.',
    name:'اسم المستخدم 3–32 حرف إنجليزي أو رقم، بدون مسافات.',display:'اكتب اسم الشخص: من حرفين إلى 40 حرف، بدون أرقام أو رموز.',owners_full:'فيه مالكين اثنين — الجديد يكون عضو.',is_owner:'المالك ما يتغيّر من هنا.',login:'انتهى الدخول. ادخل مرة ثانية.'};
  const err=(j)=>ERR[j.error]||(j.status===429?ERR.locked:'صار خطأ. جرّب مرة ثانية.');

  // ---- the list ----
  const wa='<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20l1.3-3.9A8 8 0 1 1 8 19z"/></svg>';
  const PAGE=50;let pg=0,waText='';
  const waLink=(r)=>'https://wa.me/'+r.phone.replace(/\D/g,'')+(waText?'?text='+encodeURIComponent(waText.split('{الاسم}').join((r.name||'').trim().split(/\s+/)[0]||'')):'');
  const filt=()=>({i:$('#fInt').value,days:+$('#fDays').value||0,st:$('#fSt').value});
  const draw=()=>{const q=$('#q').value.trim().replace(/\s/g,''),f=filt(),since=f.days?Date.now()-f.days*864e5:0;
    const list=rows.filter((r)=>(!q||r.name.replace(/\s/g,'').includes(q)||r.phone.includes(q.replace(/^0/,'')))&&(!f.i||(','+r.interests+',').includes(','+f.i+','))&&
      (!since||t(r.created_at).getTime()>=since)&&(!f.st||(f.st==='contacted'?!!r.contacted_at:!r.contacted_at)));
    const pages=Math.max(1,Math.ceil(list.length/PAGE));if(pg>=pages)pg=pages-1;const part=list.slice(pg*PAGE,pg*PAGE+PAGE);
    // Excel downloads what the filter shows (the search box narrows the screen only)
    const qs=new URLSearchParams();if(f.i)qs.set('i',f.i);if(f.days)qs.set('days',f.days);if(f.st)qs.set('st',f.st);$('#xl').href='/api/admin/export.csv'+(qs.toString()?'?'+qs:'');
    $('#rndN').textContent='تواصلنا مع '+rows.filter((r)=>r.contacted_at).length+' من '+rows.length+'. لما تنشر جزء من المنصة تبدأ جولة جديدة بنفسها.';
    $('#list').innerHTML=part.length?part.map((r)=>{const isNew=t(r.created_at).getTime()>seen,c=!!r.contacted_at;
      return '<div class="row'+(isNew?' is-new':'')+'"><div class="who"><b>'+esc(r.name)+'</b><span class="ph">'+esc(r.phone)+'</span>'+(isNew?'<span class="tag">جديد</span>':'')+(c?'<span class="tag soft">تواصلنا</span>':'')+
      '<div class="meta">'+r.interests.split(',').filter(Boolean).map((i)=>'<span class="c">'+esc(labels[i]||i)+'</span>').join('')+'<span>'+esc(when(r.created_at))+'</span>'+(r.updated_at!==r.created_at?'<span>· حدّث بياناته '+esc(when(r.updated_at))+'</span>':'')+(c?'<span>· تواصلنا '+esc(when(r.contacted_at))+'</span>':'')+((r.before||[]).length?'<span>· قبل: '+r.before.map(esc).join('، ')+'</span>':'')+'</div></div>'+
      '<div class="ra"><a class="btn" href="'+esc(waLink(r))+'" target="_blank" rel="noopener">'+wa+'واتساب</a><button class="btn ct'+(c?' on':'')+'" data-p="'+esc(r.phone)+'" data-on="'+(c?'0':'1')+'">'+(c?'تواصلنا ✓':'تواصلنا معه')+'</button><button class="btn del" data-p="'+esc(r.phone)+'" data-n="'+esc(r.name)+'">حذف</button></div></div>';}).join('')
      :'<p class="empty">'+(rows.length?'ما فيه نتيجة لهذا البحث.':'ما سجّل أحد للحين.')+'</p>';
    $('#pager').innerHTML=list.length>PAGE?'<button class="btn line" data-pg="-1"'+(pg?'':' disabled')+'>السابق</button><span>'+(pg*PAGE+1)+'–'+(pg*PAGE+part.length)+' من '+list.length+'</span><button class="btn line" data-pg="1"'+(pg<pages-1?'':' disabled')+'>التالي</button>':(list.length?'<span>'+list.length+' مسجّل</span>':'');};
  const what={remove:(d)=>'حذف <bdi>'+esc(d)+'</bdi>',export:(d)=>'حمّل Excel ('+esc(d)+' مسجّل)',
    invite:(d)=>{const [n,r]=d.split(':');return 'أنشأ دعوة لـ'+'«'+who(n)+'»'+' ('+(ROLE[r]||'')+')'},join:(d)=>d==='reset'?'اختار كلمة سر جديدة':'فعّل حسابه',
    reset:(d)=>'أنشأ رابط كلمة سر جديدة لـ'+'«<bdi>'+esc(d)+'</bdi>»',cancel:(d)=>'ألغى رابط '+'«<bdi>'+esc(d)+'</bdi>»','remove-user':(d)=>'شال '+'«<bdi>'+esc(d)+'</bdi>»'+' من الفريق',
    password:()=>'غيّر كلمة سره','login-gate':(d)=>d==='on'?'شغّل طلب الدخول للأجزاء':'أوقف طلب الدخول (المذكرات مفتوحة)','login-sender':(d)=>'اسم المرسل: <bdi>'+esc(d)+'</bdi>',
    'login-test':(d)=>d==='ok'?'أرسل رسالة تجربة':'رسالة تجربة ما انرسلت: '+esc(d),'login-cap':(d)=>'حد الرسائل في اليوم: '+esc(d),'content-check':(d)=>'فحص: '+esc(d),'content-approved':(d)=>'اعتمد: '+esc(d),'content-returned':(d)=>'رجّع للكاتب: '+esc(d),'content-delete':(d)=>'حذف تقرير: '+esc(d),contacted:(d)=>'تواصل مع <bdi>'+esc(d)+'</bdi>','wa-text':()=>'عدّل رسالة واتساب الجاهزة','task-new':(d)=>'أضاف مهمة: '+esc(d),'task-done':(d)=>'خلّص مهمة: '+esc(d),'task-delete':(d)=>'حذف مهمة: '+esc(d),round:(d)=>'بدأ جولة تواصل جديدة: '+esc(d),disable:(d)=>'أوقف حساب «'+who(d)+'»',enable:(d)=>'رجّع حساب «'+who(d)+'»',signout:(d)=>'طلّع «'+who(d)+'» من كل الأجهزة','mail-test':(d)=>d==='ok'?'أرسل إيميل تجربة':'إيميل تجربة ما انرسل: '+esc(d),announce:(d)=>'أنشأ إعلان «'+esc(d)+'»','page-draft':(d)=>'جهّز صفحة قراءة: '+esc(d),'page-publish':(d)=>'نشر في الموقع: '+esc(d),'page-unpublish':(d)=>'شال من الموقع: '+esc(d),'announce-cancel':(d)=>'ألغى إعلان «'+esc(d)+'»','claude-cap':(d)=>+d?'حد صرف Claude: $'+esc(d)+' في الشهر':'شال حد صرف Claude',notify:(d)=>d==='on'?'شغّل التنبيهات':'أوقف التنبيهات',backup:(d)=>'أخذ نسخة احتياطية','backup-download':(d)=>'نزّل نسخة احتياطية (<bdi>'+esc(d)+'</bdi>)','owner-link':(d)=>'رابط مالك لـ'+'«<bdi>'+esc(d)+'</bdi>»'};
  const logLi=(l)=>'<li><b>'+who(l.user)+'</b> · '+(what[l.action]?what[l.action](l.detail||''):esc(l.action))+'<time>'+esc(when(l.at))+'</time></li>';
  const load=async()=>{$('#msg').textContent='';let r;try{r=await fetch('/api/admin/me',{cache:'no-store'})}catch(_){$('#msg').textContent=ERR.net;return}
    if(r.status===401){me=null;show('vLogin');return}
    let m;try{m=await r.json()}catch(_){return}me={name:m.who,role:m.role,ai:m.ai};show('vMain');if(m.display)NAMES[m.who]=m.display;
    $('#me').innerHTML=(m.display?esc(m.display)+' <span style="font-size:15px;color:rgba(242,239,232,.62)">'+esc(m.who)+'</span>':esc(m.who))+' <span class="tag'+(m.role==='owner'?'':' soft')+'">'+ROLE[m.role]+'</span>';$('#pUser').value=m.who;
    $('#myEm').value=m.email||'';
    $('#navMe').innerHTML=esc(m.display||m.who)+'<small>'+ROLE[m.role]+(m.display?' · <bdi dir="ltr">'+esc(m.who)+'</bdi>':'')+'</small>';
    const mine=(NAV[m.role]||[]).filter((t)=>t!=='ann'||m.wa);if(!mine.includes(tab))tab=mine[0];   // «الإعلانات» hides until WhatsApp is linked
    const many=mine.length>1;$('#tabs').hidden=!many;document.body.classList.toggle('nav-on',many);
    document.querySelectorAll('#tabs button[data-t]').forEach((b)=>{b.hidden=!mine.includes(b.dataset.t);b.setAttribute('aria-selected',String(b.dataset.t===tab));if(b.dataset.t===tab)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')});
    navDress(mine);
    Object.keys(BOX).forEach((k)=>{const e=$('#'+BOX[k]);if(e)e.hidden=k!==tab});$('#pageT').textContent=TITLE[tab]||'';$('#note').hidden=tab!=='subs';
    if(tab==='team'){loadTeam();return}
    if(tab==='content'){CP.open();return}
    if(tab==='home'){loadHome();return}
    if(tab==='log'){loadLog(false);return}
    if(tab==='sys'){loadSys();return}
    if(tab==='tasks'){loadTasks();return}
    if(tab==='ann'){loadAnn();return}
    try{r=await fetch('/api/admin/list',{cache:'no-store'})}catch(_){$('#msg').textContent=ERR.net;return}
    try{if(!r.ok)throw 0;const j=await r.json();
    rows=j.rows;labels=j.labels;$('#rndL').textContent=j.round||'';$('#rndNew').hidden=j.role!=='owner';
waText=j.wa_text||'';if(document.activeElement!==$('#waT'))$('#waT').value=waText;$('#waT').readOnly=j.role!=='owner';$('#waSave').hidden=j.role!=='owner';$('#sTotal').textContent=j.total;$('#sWeek').textContent=j.week;
    $('#sNew').textContent=rows.filter((r)=>t(r.created_at).getTime()>seen).length;$('#sLast').textContent=rows.length?when(rows[0].created_at):'—';
    $('#ints').innerHTML=Object.keys(labels).map((k)=>'<span>'+esc(labels[k])+'<b>'+(j.per[k]||0)+'</b></span>').join('');
    const fi=$('#fInt');if(fi.options.length<2)Object.keys(labels).forEach((k)=>fi.append(new Option(labels[k],k)));draw();
    $('#log').innerHTML=j.log.map(logLi).join('');
    try{localStorage.setItem(KEY,String(Date.now()))}catch(_){}}catch(_){$('#msg').textContent='ما قدرنا نجيب القائمة. حدّث الصفحة.';}};
  const go=(t2,st)=>{tab=t2;if(st!=null){$('#fSt').value=st;pg=0}load();scrollTo(0,0)};
  // «الرئيسية»
  const loadHome=async()=>{let j;try{const r=await fetch('/api/admin/overview',{cache:'no-store'});if(r.status===401)return load();j=await r.json()}catch(_){return}
    const s=j.subs;$('#hTotal').textContent=s.total;$('#hSubsP').innerHTML='اليوم <b>'+s.today+'</b> · آخر 7 أيام <b>'+s.week+'</b> · بانتظار التواصل <b>'+s.waiting+'</b>';
    $('#hInts').innerHTML=Object.keys(s.labels).map((k)=>'<span>'+esc(s.labels[k])+'<b>'+(s.per[k]||0)+'</b></span>').join('');
    {const k=j.tasks||{};$('#hTkH').textContent=j.role==='owner'?'مهام الفريق':'مهامك';$('#hTk').textContent=k.open;
      $('#hTkP').innerHTML='مفتوحة · متأخرة <b>'+k.late+'</b> · تسليمها خلال يومين <b>'+k.soon+'</b> · بدون تحديث <b>'+k.stale+'</b>'+(k.nudged?' · تنبيهات لك <b>'+k.nudged+'</b>':'');
      $('#hTasks').classList.toggle('warn',!!(k.late||k.nudged))}
    const own=j.role==='owner';['#hContent','#hTeam','#hBackup','#hLogW'].forEach((x)=>{$(x).hidden=!own});if(!own)return;
    $('#hCw').textContent=j.content.waiting;$('#hContent').classList.toggle('warn',j.content.waiting>0);
    $('#hCost').innerHTML='هالشهر: <b>'+j.content.month_checks+'</b> فحص، وصرف Claude <b>'+money(j.content.month_cost)+'</b>'+(j.content.cap?' من حد <b>'+money(j.content.cap)+'</b>':'');
    const rl=j.team.roles||{};$('#hPeople').textContent=j.team.people;
    $('#hTeamP').innerHTML=['owner','member','writer'].filter((k)=>rl[k]).map((k)=>ROLE[k]+' <b>'+rl[k]+'</b>').join(' · ')+(j.team.links?' · دعوات بانتظار <b>'+j.team.links+'</b>':'');
    $('#hBackup').classList.toggle('warn',!j.backup);$('#hBk').innerHTML=j.backup?'آخر نسخة: <b>'+esc(when(j.backup.at))+'</b>':'ما فيه نسخة للحين.';
    const an=j.announce||[];$('#hAnn').hidden=!an.length;if(an.length){annNow=t(j.now).getTime();
      $('#hAnnL').innerHTML=an.map((a)=>'<p><b>'+esc(a.title)+'</b> · '+(a.status==='waiting'?'بعد <span class="cd" data-cd="'+esc(a.send_at)+'">'+mmss(tdiff(a.send_at))+'</span>':ST_A[a.status])+' <button class="btn del" style="min-height:34px;padding:4px 12px 6px;font-size:13px" data-ann="cancel" data-id="'+esc(a.id)+'">إلغاء</button></p>').join('');annTimers()}
    Object.assign(NAMES,j.names||{});$('#hLogW').hidden=!j.log.length;$('#log').innerHTML=j.log.map(logLi).join('')};
  // «الإعلانات»
  let LINES={};
  const annPrev=()=>{const p=$('#annPrev');p.textContent='';p.append(document.createTextNode('هل أنت متحمس/ة تشوف جديد أكاديمية رمـز؟ ✨\n'+($('#annTitle').value.trim()||'…')+'\n'+($('#annLine').value.trim()||'')+'\nكل التفاصيل بانتظارك 👇'));
    const b=document.createElement('span');b.className='wb';b.textContent='اكتشف الآن';p.append(b)};
  $('#annInt').addEventListener('change',()=>{if(!$('#annLine').dataset.touched)$('#annLine').value=LINES[$('#annInt').value]||'';annPrev()});
  $('#annTitle').addEventListener('input',annPrev);$('#annLine').addEventListener('input',()=>{$('#annLine').dataset.touched='1';annPrev()});
  let annNow=0,annTick=0;const ST_A={waiting:'بانتظار الإرسال',sending:'يرسل الحين',sent:'انرسل',cancelled:'انلغى',held:'متوقف'};
  const tdiff=(at)=>Math.max(0,Math.round((t(at).getTime()-annNow)/1000));const mmss=(x)=>Math.floor(x/60)+':'+String(x%60).padStart(2,'0');
  const annTimers=()=>{clearInterval(annTick);annTick=setInterval(()=>{annNow+=1000;document.querySelectorAll('[data-cd]').forEach((e)=>{const x=tdiff(e.dataset.cd);e.textContent=x?mmss(x):'الحين'})},1000)};
  const annRow=(a,labels)=>{const w=a.status==='waiting'||a.status==='held';
    return '<div class="ann'+(w?' wait':'')+'"><div><b>'+esc(a.title)+'</b><div class="meta"><span class="c">'+esc(labels[a.interest]||a.interest)+'</span><span>'+ST_A[a.status]+'</span>'+
      (a.status==='waiting'?'<span>· يطلع بعد <span class="cd" data-cd="'+esc(a.send_at)+'">'+mmss(tdiff(a.send_at))+'</span></span>':'')+(a.status==='sent'?'<span>· وصل '+a.sent+(a.failed?'، وما وصل '+a.failed:'')+'</span>':'')+
      (a.error?'<span>· '+esc(a.error)+'</span>':'')+'<span>· '+(a.source==='platform'?'من المنصة':'أنشأه '+who(a.by))+' '+esc(when(a.at))+'</span></div><div class="meta"><bdi dir="ltr">'+esc(a.url)+'</bdi></div></div>'+
      '<div class="ra">'+(w||a.status==='sending'?'<button class="btn del" data-ann="cancel" data-id="'+esc(a.id)+'">إلغاء الإرسال</button>':'')+(a.status==='held'?'<button class="btn" data-ann="resume" data-id="'+esc(a.id)+'">أرسله الحين</button>':'')+'</div></div>'};
  const loadAnn=async()=>{let j;try{const r=await fetch('/api/admin/announce',{cache:'no-store'});if(r.status===401)return load();j=await r.json()}catch(_){return}
    annNow=t(j.now).getTime();Object.assign(NAMES,j.names||{});$('#annDelay').textContent=j.delay===60?'ساعة':j.delay+' دقيقة';
    $('#annWa').className=j.wa?'ok2':'no2';$('#annWa').textContent=j.wa?'مربوط':'ناقص';$('#annWaN').innerHTML=j.wa?'':'لين ينربط، الإعلانات تتوقف عند وقتها وتنتظرك. من Workbench: <bdi dir="ltr">bash deploy/subscribe/install.sh --whatsapp</bdi>';
    const sel=$('#annInt'),cur=sel.value;sel.length=0;Object.keys(j.labels).forEach((k)=>sel.append(new Option(j.labels[k]+' ('+j.reach[k]+' مسجّل)',k)));if(cur)sel.value=cur;
    LINES=j.lines||{};if(!$('#annLine').dataset.touched)$('#annLine').value=LINES[sel.value]||'';annPrev();
    $('#annList').innerHTML=j.rows.length?j.rows.map((a)=>annRow(a,j.labels)).join(''):'<p class="empty">ما فيه إعلانات للحين.</p>';annTimers()};
  document.addEventListener('click',async(e)=>{const b=e.target.closest('[data-ann]');if(!b)return;
    if(b.dataset.ann==='cancel'&&!await sure('تلغي إرسال هذا الإعلان؟ اللي ما وصلتهم الرسالة ما بتوصلهم.','إلغاء الإرسال'))return;
    const j=await post('announce/'+b.dataset.ann,{id:b.dataset.id});toast(j.ok?(b.dataset.ann==='cancel'?'انلغى الإعلان.':'بيطلع خلال دقيقة.'):'ما صار. حدّث الصفحة.');if(tab==='home')loadHome();else loadAnn()});
  $('#fAnn').addEventListener('submit',async(e)=>{e.preventDefault();$('#annE').textContent='';const title=$('#annTitle').value.trim(),url=$('#annUrl').value.trim();
    if(!title){$('#annE').textContent='اكتب وش الجديد.';return}if(!/^https:\/\/academy\.ramz\.net\.sa\//.test(url)){$('#annE').textContent='الرابط لازم يكون من موقع الأكاديمية (https://academy.ramz.net.sa/...).';return}
    const n=$('#annInt').selectedOptions[0].textContent;if(!await sure('تنشئ إعلان «'+title+'» لـ'+n+'؟ يطلع بعد ساعة، وتقدر تلغيه قبلها.','أنشئ الإعلان'))return;
    const j=await post('announce/new',{interest:$('#annInt').value,title,url,line:$('#annLine').value.trim()});if(j.ok){$('#annTitle').value='';delete $('#annLine').dataset.touched;toast('انحفظ: يطلع بعد ساعة.');loadAnn()}else $('#annE').textContent='تأكد من الخانات.'});
  // «السجل»
  let logLast=0;
  const loadLog=async(more)=>{const qs=new URLSearchParams({user:$('#logUser').value,kind:$('#logKind').value,days:$('#logDays').value});if(more&&logLast)qs.set('before',logLast);
    let j;try{const r=await fetch('/api/admin/log?'+qs,{cache:'no-store'});if(r.status===401)return load();j=await r.json()}catch(_){return}if(!j.ok)return;Object.assign(NAMES,j.names||{});
    const u=$('#logUser'),cur=u.value;if(u.options.length-1!==j.users.length){u.length=1;j.users.forEach((x)=>u.append(new Option(NAMES[x]?NAMES[x]+' ('+x+')':x,x)));u.value=cur}
    const html=j.rows.map(logLi).join('');if(more)$('#logList').insertAdjacentHTML('beforeend',html);else $('#logList').innerHTML=html;
    logLast=j.rows.length?j.rows[j.rows.length-1].id:logLast;$('#logMore').hidden=!j.more;$('#logEmpty').hidden=!!$('#logList').children.length};
  ['#logUser','#logKind','#logDays'].forEach((x)=>$(x).addEventListener('change',()=>{logLast=0;loadLog(false)}));$('#logMore').addEventListener('click',()=>loadLog(true));
  // «النظام»
  const size=(b)=>b>1048576?(b/1048576).toFixed(1)+' ميجا':Math.max(1,Math.round(b/1024))+' كيلو';
  const loadSys=async()=>{let j;try{const r=await fetch('/api/admin/system',{cache:'no-store'});if(r.status===401)return load();j=await r.json()}catch(_){return}
    const row=(name,ok,note)=>'<div class="sysr"><b>'+name+'</b><span class="'+(ok?'ok2':'no2')+'">'+(ok?'مربوط':'ناقص')+'</span>'+(note?'<small>'+note+'</small>':'')+'</div>';
    $('#sysRows').innerHTML=row('مفتاح Claude (فحص المحتوى)',j.claude,j.claude?'':'من Workbench: <bdi dir="ltr">bash deploy/subscribe/install.sh --api-key</bdi>')+
      row('واتساب (الإعلانات)',j.wa,j.wa?'القالب: '+esc(j.wa_template):'من Workbench: <bdi dir="ltr">bash deploy/subscribe/install.sh --whatsapp</bdi>')+
      row('مفتاح الرسائل (تقنيات)',j.sms,j.sms?(j.sender?'اسم المرسل: '+esc(j.sender):''):'من Workbench: <bdi dir="ltr">bash deploy/subscribe/install.sh --sms-key</bdi>')+
      '<div class="sysr"><b>دليل كتابة المذكرات</b><span class="ok2">'+esc(j.guidelines||'—')+'</span></div><div class="sysr"><b>حجم البيانات</b><span>'+size(j.db_size)+'</span></div>'+
      '<div class="sysr"><b>نسخة الموقع المنشورة</b><span class="'+(j.site?'ok2':'no2')+'"><bdi dir="ltr">'+esc(j.site||'—')+'</bdi></span>'+(j.site_at?'<small>انتشرت '+esc(when(j.site_at))+' (الخادم يشيّك كل 5 دقايق)</small>':'')+'</div>'+
      '<div class="sysr"><b>صفحة الإدارة</b><span class="ok2">شغّالة</span><small>'+(j.app_at?'آخر تحديث لكودها '+esc(when(j.app_at))+' · ':'')+'تشغّلت '+esc(when(j.started))+'</small></div>';
    $('#bkKeep').textContent=j.keep;
    $('#spNow').textContent=money(j.spent)+(j.cap?' من '+money(j.cap):'');$('#spNow').className=j.cap&&j.spent>=j.cap?'no2':'';
    $('#spNote').textContent=j.cap?(j.spent>=j.cap?'وصل الحد: الفحوصات الجديدة واقفة لين الشهر الجاي أو ترفع الحد.':'باقي '+money(j.cap-j.spent)+' لهالشهر.'):'ما فيه حد للحين.';$('#capIn').value=j.cap||'';
    $('#ntS').textContent=j.notify?'التنبيهات شغّالة':'التنبيهات موقفة';$('#ntBtn').textContent=j.notify?'أوقفها':'شغّلها';$('#ntBtn').dataset.on=j.notify?'0':'1';
    $('#mlB').className=j.mail?'ok2':'no2';$('#mlB').textContent=j.mail?'مربوط':'ناقص';
    $('#mlNote').innerHTML=j.mail?'الإيميلات تطلع من <bdi dir="ltr">'+esc(j.mail_from)+'</bdi>':'من Workbench: <bdi dir="ltr">bash deploy/subscribe/install.sh --smtp</bdi> (بريد الإرسال وكلمة سر التطبيقات). لين ينضاف، ما يطلع أي إيميل.';
    $('#ntNote').innerHTML='بريد مضاف لـ '+j.emails+' من الفريق'+(j.notify_error?' · آخر خطأ: '+esc(j.notify_error):'');
    $('#bkList').innerHTML=j.backups.length?j.backups.map((b,i)=>'<div class="row"><div class="who"><b>'+esc(when(b.at))+'</b>'+(i?'':'<span class="tag">الأحدث</span>')+'<div class="meta"><span>'+size(b.size)+'</span><span class="ph" style="margin:0">'+esc(b.name)+'</span></div></div><div class="ra"><a class="btn" href="/api/admin/backup?f='+encodeURIComponent(b.name)+'">نزّلها</a></div></div>').join('')
      :'<p class="empty">ما فيه نسخة للحين. أول نسخة تنحفظ تلقائي خلال ساعة، أو اضغط «خذ نسخة الحين».</p>'};
  $('#fCap2').addEventListener('submit',async(e)=>{e.preventDefault();const j=await post('claude/cap',{cap:+($('#capIn').value||0)});toast(j.ok?(j.cap?'انحفظ الحد: '+money(j.cap)+' في الشهر.':'شلنا الحد.'):'اكتب رقم بالدولار، مثل 30.');loadSys()});
  $('#mlTest').addEventListener('click',async()=>{$('#mlTest').disabled=true;const j=await post('mail/test');$('#mlTest').disabled=false;
    toast(j.ok?'انرسل إيميل تجربة لـ '+j.to+'. شيّك بريدك (والرسائل غير المرغوبة).':(ERR[j.error]||'ما انرسل: '+(j.error||'خطأ')));loadSys()});
  $('#ntBtn').addEventListener('click',async()=>{const j=await post('notify',{on:$('#ntBtn').dataset.on==='1'});if(j.ok)loadSys()});
  $('#bkNow').addEventListener('click',async()=>{$('#bkNow').disabled=true;const j=await post('backup/now');$('#bkNow').disabled=false;toast(j.ok?'انحفظت نسخة جديدة.':'ما قدرنا ناخذ نسخة. جرّب مرة ثانية.');loadSys()});
  $('#q').addEventListener('input',()=>{pg=0;draw()});['#fInt','#fDays','#fSt'].forEach((x)=>$(x).addEventListener('change',()=>{pg=0;draw()}));
  // ---- «المهام» ----
  let TK=null,tkMode={},tkFocus='';
  const tkName=(n)=>(TK&&TK.names&&TK.names[n])||n;
  const tkStat={todo:'ما بدأت',doing:'شغّالة',done:'خلصت'},tkPri={high:'عاجلة',low:'على مهل'};
  const days=(n)=>n===1?'يوم':n===2?'يومين':n<=10?n+' أيام':n+' يوم';
  const tkCd=(t)=>{if(t.status==='done')return t.on_time===false?['bad','خلصت بعد موعد التسليم']:['ok','خلصت'+(t.due?' في الموعد':'')];
    if(t.days_left==null)return['',''];if(t.days_left<0)return['bad','متأخرة '+days(-t.days_left)];if(t.days_left===0)return['bad','اليوم آخر يوم'];
    return[t.days_left<=2?'bad':'','باقي '+days(t.days_left)+' على التسليم']};
  const tkFollow=(t)=>t.status!=='done'&&(t.late||t.stale||(t.days_left!=null&&t.days_left<=2));
  const loadTasks=async()=>{let r;try{r=await fetch('/api/admin/tasks',{cache:'no-store'})}catch(_){toast(ERR.net);return}
    if(r.status===401){me=null;show('vLogin');return}TK=await r.json();
    $('#tkLead').textContent=TK.owner?'مهام الأكاديمية لكل الفريق: تعطي أي شخص مهمة بموعد تسليم، وتتابع تقدّمه، وتنبّهه لو تأخر.':'مهامك في الأكاديمية: أضف اللي تشتغل عليه بموعد تسليمه، وحدّث وين وصلت أول بأول. المالك يشوف تقدّمك.';
    $('#tkWho').hidden=!TK.owner;$('#tkForL').hidden=!TK.owner;
    const people=TK.owner?TK.people:[{name:TK.me}];
    $('#tkFor').innerHTML=people.map((p)=>'<option value="'+esc(p.name)+'"'+(p.name===TK.me?' selected':'')+'>'+esc(tkName(p.name))+(p.name===TK.me?' (أنا)':'')+'</option>').join('');
    const w=$('#tkWho').value;$('#tkWho').innerHTML='<option value="">كل الفريق</option>'+people.map((p)=>'<option value="'+esc(p.name)+'">'+esc(tkName(p.name))+'</option>').join('');$('#tkWho').value=w;
    if(!$('#tkDue').value){const d=new Date(Date.now()+7*864e5);$('#tkDue').value=d.toISOString().slice(0,10)}
    drawTasks()};
  const drawTasks=()=>{if(!TK)return;const who=$('#tkWho').value,st=$('#tkSt').value,all=TK.tasks.filter((t)=>!who||t.who===who),open=all.filter((t)=>t.status!=='done');
    const late=open.filter((t)=>t.late).length,soon=open.filter((t)=>!t.late&&t.days_left!=null&&t.days_left<=2).length,stale=open.filter((t)=>t.stale).length;
    $('#tkFol').hidden=!open.length;
    $('#tkFol').innerHTML='<span>يحتاج متابعة:</span><button type="button" data-f="late" class="'+(late?'hot':'')+'">متأخرة<b>'+late+'</b></button><button type="button" data-f="soon">تسليمها خلال يومين<b>'+soon+'</b></button><button type="button" data-f="follow">بدون تحديث من '+days(TK.stale_days)+'<b>'+stale+'</b></button>';
    if(TK.owner){const by={};TK.tasks.forEach((t)=>{(by[t.who]=by[t.who]||[]).push(t)});
      $('#tkSum').innerHTML=TK.people.filter((p)=>by[p.name]).map((p)=>{const a=by[p.name],o=a.filter((t)=>t.status!=='done'),d=a.filter((t)=>t.status==='done'),lt=o.filter((t)=>t.late).length,
          avg=o.length?Math.round(o.reduce((x,t)=>x+t.progress,0)/o.length):100,ontime=d.filter((t)=>t.on_time!==false).length;
        return '<button type="button" class="tkP'+(who===p.name?' on':'')+'" data-who="'+esc(p.name)+'"><b>'+esc(tkName(p.name))+'</b><small>'+o.length+' مفتوحة'+(lt?' · <span style="color:var(--signal);font-weight:800">'+lt+' متأخرة</span>':'')+' · '+d.length+' خلصت'+(d.length?' ('+ontime+' في الموعد)':'')+'</small><div class="bar"><i style="width:'+avg+'%"></i></div><small>متوسط التقدّم '+avg+'%</small></button>'}).join('')}
    else $('#tkSum').innerHTML='';
    const f={open:(t)=>t.status!=='done',follow:tkFollow,late:(t)=>t.late,soon:(t)=>t.status!=='done'&&!t.late&&t.days_left!=null&&t.days_left<=2,todo:(t)=>t.status==='todo',doing:(t)=>t.status==='doing',done:(t)=>t.status==='done','':()=>true}[st]||(()=>true);
    const list=all.filter(f);
    $('#tkList').innerHTML=list.length?list.map(tkCard).join(''):'<p class="empty">'+(TK.tasks.length?'ما فيه مهام بهالفلتر.':'ما فيه مهام للحين. اضغط «مهمة جديدة».')+'</p>';
    if(tkFocus){const e=document.querySelector('.tk[data-id="'+tkFocus+'"] textarea, .tk[data-id="'+tkFocus+'"] input.f');if(e)e.focus();tkFocus=''}};
  const tkCard=(t)=>{const mine=t.who===TK.me,can=TK.owner||mine,ed=TK.owner||t.by===TK.me,m=tkMode[t.id]||'',[cdc,cdt]=tkCd(t),last=t.log.find((n)=>n.kind==='update'&&(n.text||n.progress!=null));
    const opts=(TK.owner?TK.people:[{name:t.who}]).map((p)=>'<option value="'+esc(p.name)+'"'+(p.name===t.who?' selected':'')+'>'+esc(tkName(p.name))+'</option>').join('');
    return '<article class="tk'+(t.late?' late':'')+'" data-id="'+t.id+'"><h3>'+esc(t.title)+' <span class="st '+t.status+'">'+tkStat[t.status]+'</span>'+(tkPri[t.priority]?' <span class="pr '+t.priority+'">'+tkPri[t.priority]+'</span>':'')+'</h3>'+
      (cdt?'<div class="cd '+cdc+'">'+cdt+'</div>':'')+
      '<div class="meta">'+(TK.owner?'<span>لـ <b>'+esc(tkName(t.who))+'</b></span>':'')+(t.due?'<span>التسليم '+esc(t.due)+'</span>':'')+'<span>آخر تحديث '+esc(when(t.updated_at))+'</span>'+(t.stale?'<span class="tag2">ما تحدّثت من '+days(TK.stale_days)+' أو أكثر</span>':'')+(t.by!==t.who?'<span>أضافها '+esc(tkName(t.by))+'</span>':'')+'</div>'+
      (t.nudge?'<div class="ndg"><span>🔔 '+(mine?'تنبيه من '+esc(tkName(t.nudge_by))+': ':'نبّهته ('+esc(when(t.nudge_at))+'): ')+esc(t.nudge)+'</span>'+(mine?'<button class="btn sig" type="button" data-act="seen">تمام، شفته</button>':'')+'</div>':'')+
      '<div class="bar"><i style="width:'+t.progress+'%"></i></div><div class="meta"><span class="pct">'+t.progress+'%</span>'+(last&&last.text?'<span>آخر تحديث: «'+esc(last.text.slice(0,90))+'»</span>':'')+'</div>'+
      (t.notes?'<p class="nt">'+esc(t.notes)+'</p>':'')+
      (t.checklist.length?'<ul class="cl">'+t.checklist.map((c,i)=>'<li><label><input type="checkbox" data-i="'+i+'"'+(c.done?' checked':'')+(can?'':' disabled')+'><span class="'+(c.done?'dn':'')+'">'+esc(c.t)+'</span></label></li>').join('')+'</ul>':'')+
      '<div class="acts">'+(can&&t.status!=='done'&&!t.checklist.length?'<button class="btn line" type="button" data-act="up">'+(m==='up'?'أخفِ':'حدّث وين وصلت')+'</button>':'')+
        (can&&t.status==='done'&&!t.checklist.length?'<button class="btn line" type="button" data-act="up">'+(m==='up'?'أخفِ':'رجّعها شغّالة')+'</button>':'')+
        ((can||ed)?'<button class="btn line" type="button" data-act="com">'+(m==='com'?'أخفِ':'علّق')+'</button>':'')+
        (TK.owner&&!mine&&t.status!=='done'?'<button class="btn line" type="button" data-act="nudge">'+(m==='nudge'?'أخفِ':'نبّهه')+'</button>':'')+
        (ed?'<button class="btn line" type="button" data-act="edit">'+(m==='edit'?'أخفِ':'عدّل')+'</button>':'')+
        (t.log.length?'<button class="btn line" type="button" data-act="hist">'+(m==='hist'?'أخفِ التحديثات':'التحديثات ('+t.log.length+')')+'</button>':'')+
        (ed?'<button class="btn del" type="button" data-act="del">حذف</button>':'')+'</div>'+
      (m==='up'?'<form class="up" data-form="up" novalidate><label class="tl">وين وصلت؟ <b class="tkpv">'+t.progress+'%</b><input type="range" min="0" max="100" step="5" value="'+t.progress+'" name="p"></label><label class="tl">وش سويت؟ (اختياري)<textarea class="f" name="x" rows="2" maxlength="1000" placeholder="مثل: خلصت أول موضوعين"></textarea></label><div class="acts"><button class="btn sig">احفظ</button></div></form>':'')+
      (m==='com'?'<form class="up" data-form="com" novalidate><label class="tl">تعليقك<textarea class="f" name="x" rows="2" maxlength="1000"></textarea></label><div class="acts"><button class="btn sig">أرسل</button></div></form>':'')+
      (m==='nudge'?'<form class="up" data-form="nudge" novalidate><label class="tl">التنبيه يطلع له فوق مهمته لين يقراه'+'<textarea class="f" name="x" rows="2" maxlength="500">'+(t.late?'المهمة تأخرت عن موعدها. وين وصلت؟ وش يعيقك؟':'وين وصلت في هالمهمة؟ حدّثنا لو سمحت.')+'</textarea></label><div class="acts"><button class="btn sig">نبّهه</button></div></form>':'')+
      (m==='edit'?'<form class="up" data-form="edit" novalidate><label class="tl">المهمة<input class="f" name="t" maxlength="140" value="'+esc(t.title)+'"></label><label class="tl">تفاصيل<textarea class="f" name="n" rows="2" maxlength="2000">'+esc(t.notes||'')+'</textarea></label><div class="tkRow">'+(TK.owner?'<label class="tl">لمين؟<select class="f" name="w">'+opts+'</select></label>':'')+'<label class="tl">الأولوية<select class="f" name="pr">'+['normal','high','low'].map((k)=>'<option value="'+k+'"'+(t.priority===k?' selected':'')+'>'+({normal:'عادية',high:'عاجلة',low:'على مهل'})[k]+'</option>').join('')+'</select></label><label class="tl">موعد التسليم<input class="f" type="date" name="d" value="'+esc(t.due||'')+'"></label></div><div class="acts"><button class="btn sig">احفظ التعديل</button></div></form>':'')+
      (m==='hist'?'<ul class="ups">'+t.log.map((n)=>'<li class="k-'+n.kind+'"><b>'+esc(tkName(n.by))+'</b>'+(n.kind==='comment'?' علّق':n.kind==='nudge'?' نبّه':n.kind==='edit'?' عدّل':'')+(n.progress!=null?' · '+n.progress+'%':'')+(n.text?' · '+esc(n.text):'')+' <small>'+esc(when(n.at))+'</small></li>').join('')+'</ul>':'')+
      '</article>'};
  $('#tkWho').addEventListener('change',drawTasks);$('#tkSt').addEventListener('change',drawTasks);
  $('#tkFol').addEventListener('click',(e)=>{const b=e.target.closest('[data-f]');if(!b)return;$('#tkSt').value=b.dataset.f;drawTasks()});
  $('#tkSum').addEventListener('click',(e)=>{const b=e.target.closest('[data-who]');if(!b)return;$('#tkWho').value=$('#tkWho').value===b.dataset.who?'':b.dataset.who;drawTasks()});
  $('#tkAdd').addEventListener('click',()=>{$('#tkNew').hidden=false;$('#tkT').focus()});
  $('#tkCancel').addEventListener('click',()=>{$('#tkNew').hidden=true;$('#tkErr').textContent=''});
  $('#tkNew').addEventListener('submit',async(e)=>{e.preventDefault();
    const j=await post('tasks/new',{title:$('#tkT').value,notes:$('#tkN').value,checklist:$('#tkC').value,due:$('#tkDue').value,who:$('#tkFor').value,priority:$('#tkPr').value});
    if(!j.ok){$('#tkErr').textContent=j.error==='title'?'اكتب اسم المهمة.':j.error==='due'?'حدّد موعد التسليم.':'ما انحفظت. جرّب مرة ثانية.';return}
    $('#tkNew').reset();$('#tkDue').value='';$('#tkNew').hidden=true;$('#tkErr').textContent='';toast('انضافت المهمة.');loadTasks()});
  $('#tkList').addEventListener('input',(e)=>{if(e.target.name==='p'){e.target.closest('form').querySelector('.tkpv').textContent=e.target.value+'%'}});
  $('#tkList').addEventListener('change',async(e)=>{const c=e.target.closest('.cl input[type=checkbox]');if(!c)return;const id=+c.closest('.tk').dataset.id;
    const j=await post('tasks/check',{id,i:+c.dataset.i,done:c.checked});if(!j.ok){toast('ما انحفظ.');c.checked=!c.checked;return}if(j.progress===100)toast('خلصت المهمة 🎉');loadTasks()});
  $('#tkList').addEventListener('click',async(e)=>{const b=e.target.closest('button[data-act]');if(!b)return;const a=b.closest('.tk'),id=+a.dataset.id,act=b.dataset.act;
    if(act==='seen'){const j=await post('tasks/seen',{id});if(j.ok)loadTasks();return}
    if(act==='del'){if(!await sure('تحذف المهمة «'+a.querySelector('h3').firstChild.textContent.trim()+'» وكل تحديثاتها؟','احذف'))return;const j=await post('tasks/delete',{id});toast(j.ok?'انحذفت.':'ما انحذفت.');loadTasks();return}
    tkMode[id]=tkMode[id]===act?'':act;if(tkMode[id]&&act!=='hist')tkFocus=String(id);drawTasks()});
  $('#tkList').addEventListener('submit',async(e)=>{e.preventDefault();const f=e.target,id=+f.closest('.tk').dataset.id,k=f.dataset.form;let j;
    if(k==='up')j=await post('tasks/update',{id,progress:+f.p.value,text:f.x.value});
    else if(k==='com')j=await post('tasks/comment',{id,text:f.x.value});
    else if(k==='nudge')j=await post('tasks/nudge',{id,text:f.x.value});
    else if(k==='edit')j=await post('tasks/edit',{id,title:f.t.value,notes:f.n.value,priority:f.pr.value,due:f.d.value,who:f.w?f.w.value:undefined});
    if(!j||!j.ok){toast(j&&j.error==='due'?'حدّد موعد التسليم.':j&&j.error==='text'?'اكتب شي أول.':'ما انحفظ. جرّب مرة ثانية.');return}
    tkMode[id]='';toast(k==='up'?(+f.p.value===100?'خلصت المهمة 🎉':'انحفظ تقدّمك.'):k==='com'?'انرسل تعليقك.':k==='nudge'?'نبّهته. يطلع له فوق المهمة لين يقراه.':'انحفظ التعديل.');loadTasks()});
  // ---- the side menu: groups, the phone's «المزيد», counters, shrink to icons ----
  const NAVL={home:'الرئيسية',subs:'المسجّلين',content:'المحتوى',tasks:'المهام',ann:'الإعلانات',team:'الفريق',log:'السجل',sys:'النظام'};
  let navOver=[];
  const navDress=(mine)=>{document.querySelectorAll('#tabs .ng').forEach((g)=>{g.hidden=!document.querySelector('#tabs button[data-g="'+g.dataset.gl+'"]:not([hidden])')});
    const vis=[...document.querySelectorAll('#tabs .nscroll button[data-t]')].filter((b)=>!b.hidden).map((b)=>b.dataset.t);
    let keep=vis.length>5?vis.slice(0,4):vis;if(!keep.includes(tab)&&vis.length>5)keep=vis.slice(0,3).concat(tab);
    navOver=vis.filter((t)=>!keep.includes(t));
    document.querySelectorAll('#tabs .nscroll button[data-t]').forEach((b)=>b.classList.toggle('nx',navOver.includes(b.dataset.t)));
    $('#navMore').hidden=false;   // on a phone it is always there (the account is in it too); a computer hides it in CSS
    const nm=(me&&(NAMES[me.name]||me.name))||'';$('#navAv').textContent=(nm.trim()[0]||'؟').toUpperCase();
    document.body.classList.toggle('nav-mini',localStorage.getItem('ramz-admin:mini')==='1');navBadges();navPill()};
  // the phone bar: a paper pill slides to the section you are on
  let navFirst=true;
  const navPill=()=>{const i=$('#navInd'),b=document.querySelector('#tabs .nscroll button[aria-selected=true]');if(!i||!b||getComputedStyle(i).display==='none')return;
    requestAnimationFrame(()=>requestAnimationFrame(()=>{const n=$('#tabs').getBoundingClientRect(),r=b.getBoundingClientRect();
      if(navFirst)i.classList.add('still');i.style.width=r.width+'px';i.style.transform='translateX('+(r.right-n.right)+'px)';
      if(navFirst){i.offsetWidth;i.classList.remove('still');navFirst=false}}))};
  addEventListener('resize',()=>{navFirst=true;navPill()});
  const navBadges=async()=>{let j;try{const r=await fetch('/api/admin/badges',{cache:'no-store'});if(!r.ok)return;j=await r.json()}catch(_){return}
    let more=0;['subs','content','tasks'].forEach((k)=>{const e=document.querySelector('#tabs .nb[data-nb="'+k+'"]');if(!e)return;const n=j[k]||0;e.hidden=!n;e.textContent=n>99?'99+':n;
      e.title=k==='subs'?'بانتظار التواصل':k==='content'?'تقارير تنتظر قرارك':'مهام متأخرة أو عليها تنبيه';if(navOver.includes(k))more+=n});
    $('#nbMore').hidden=!more;$('#nbMore').textContent=more};
  const sheet=(on)=>{$('#navSheet').hidden=$('#navScrim').hidden=!on;$('#navMore').setAttribute('aria-expanded',String(on));
    if(!on)return;const nb=(t)=>{const e=document.querySelector('#tabs .nb[data-nb="'+t+'"]');return e&&!e.hidden?'<b class="nb">'+esc(e.textContent)+'</b>':''};
    $('#navSheetL').innerHTML=navOver.map((t)=>'<button type="button" data-go="'+t+'"'+(t===tab?' class="on"':'')+'><span class="ni">'+document.querySelector('#tabs button[data-t="'+t+'"] .ni').innerHTML+'</span>'+NAVL[t]+nb(t)+'</button>').join('')+
      '<button type="button" class="nsme" id="nsSet"><span class="nav-av">'+esc($('#navAv').textContent)+'</span>'+$('#navMe').innerHTML+'</button>';
    $('#navSheetX').focus()};
  $('#navMore').addEventListener('click',()=>sheet($('#navSheet').hidden));
  $('#navSheetX').addEventListener('click',()=>sheet(false));$('#navScrim').addEventListener('click',()=>sheet(false));
  $('#navSheet').addEventListener('click',(e)=>{if(e.target.closest('[data-go]'))sheet(false);if(e.target.closest('#nsSet')){sheet(false);side(true)}});
  document.addEventListener('keydown',(e)=>{if(e.key==='Escape'&&!$('#navSheet').hidden)sheet(false)});
  $('#navCol').addEventListener('click',()=>{const on=!document.body.classList.contains('nav-mini');document.body.classList.toggle('nav-mini',on);
    localStorage.setItem('ramz-admin:mini',on?'1':'0');$('#navCol').title=$('#navCol').ariaLabel=on?'كبّر القائمة':'صغّر القائمة'});
  $('#rndNew').addEventListener('click',async()=>{const v=await sureIn('جولة تواصل جديدة: بخصوص وش؟ (مثل: الجزء الثالث، دورة جديدة). كل المسجّلين يرجعون «بانتظار التواصل»، واللي تواصلنا معهم قبل يبقى مكتوب عندهم.','ابدأ الجولة','اكتب الموضوع');
    if(!v)return;const j=await post('round',{label:v});toast(j.ok?'بدأت جولة جديدة.':'ما تغيّر شي (الموضوع فاضي أو نفس الحالي).');if(j.ok)load()});
  $('#waSave').addEventListener('click',async()=>{const j=await post('watext',{text:$('#waT').value});
    $('#waOk').textContent=j.ok?'انحفظت ✓':err(j);if(j.ok){waText=j.text;$('#waT').value=j.text;draw()}setTimeout(()=>{$('#waOk').textContent=''},3000)});
  $('#pager').addEventListener('click',(e)=>{const b=e.target.closest('[data-pg]');if(!b)return;pg+=+b.dataset.pg;draw();$('#subsBox').scrollIntoView({behavior:'smooth'})});
  document.addEventListener('click',(e)=>{const b=e.target.closest('[data-go]');if(b)go(b.dataset.go,b.dataset.st)});
  $('#dlgOk').addEventListener('click',()=>dlgEnd(true));$('#dlgIn').addEventListener('keydown',(e)=>{if(e.key==='Enter'){e.preventDefault();dlgEnd(true)}});$('#dlgNo').addEventListener('click',()=>dlgEnd(false));$('#dlg').addEventListener('click',(e)=>{if(e.target===$('#dlg'))dlgEnd(false)});
  $('#reload').addEventListener('click',()=>{const b=$('#reload');b.classList.remove('spin');void b.offsetWidth;b.classList.add('spin');load()});
  $('#gear').addEventListener('click',()=>side($('#side').hidden));$('#navSet').addEventListener('click',()=>side(true));$('#sideX').addEventListener('click',()=>side(false));$('#scrim').addEventListener('click',()=>side(false));
  document.addEventListener('keydown',(e)=>{if(e.key==='Escape'){if(!$('#dlg').hidden)dlgEnd(false);else if(!$('#side').hidden)side(false)}});$('#xl').addEventListener('click',()=>setTimeout(load,1500));
  $('#list').addEventListener('click',async(e)=>{const c=e.target.closest('.ct');
    if(c){const on=c.dataset.on==='1',j=await post('contacted',{phone:c.dataset.p,on});if(j.ok){const r=rows.find((x)=>x.phone===c.dataset.p);if(r)r.contacted_at=on?new Date().toISOString().slice(0,19).replace('T',' '):null;draw()}else toast('ما انحفظ. جرّب مرة ثانية.');return}
    const b=e.target.closest('.del');if(!b)return;
    if(!await sure('تحذف «'+b.dataset.n+'» ('+b.dataset.p+') من القائمة نهائيًا؟','احذف'))return;
    const j=await post('remove',{phone:b.dataset.p});toast(j.ok?'انحذف.':'ما قدرنا نحذفه. جرّب مرة ثانية.');load();});

  // ---- sign in / out ----
  $('#fLogin').addEventListener('submit',async(e)=>{e.preventDefault();$('#lErr').textContent='';
    const n=$('#lName').value.trim(),p=$('#lPass').value;if(!n||!p){$('#lErr').textContent='اكتب اسم المستخدم وكلمة السر.';return}
    const j=await post('login',{name:n,password:p});if(j.ok){$('#lPass').value='';load()}else{$('#lErr').textContent=err(j);$('#lPass').select()}});
  document.querySelectorAll('#tabs button[data-t]').forEach((b)=>b.addEventListener('click',()=>{tab=b.dataset.t;load();scrollTo(0,0)}));
  const signOut=async()=>{side(false);await post('logout');me=null;rows=[];$('#list').innerHTML='';$('#lPass').value='';show('vLogin')};
  $('#navOut').addEventListener('click',async()=>{if(await sure('تسجّل خروج من صفحة الإدارة؟','تسجيل الخروج'))signOut()});
  $('#out').addEventListener('click',async()=>{side(false);await post('logout');me=null;rows=[];$('#list').innerHTML='';$('#lPass').value='';show('vLogin')});

  // ---- a one-time link: choose your password ----
  const joinStep=(s)=>{['jUserW','jP1W','jP2W','jRule'].forEach((id)=>{$('#'+id).hidden=s!=='pw'});$('#jCodeW').hidden=s!=='code';$('#jBtn').textContent=s==='pw'?'احفظ وادخل':'تابع'};
  const openLink=async(c)=>{show('vJoin');$('#jErr').textContent='';$('#jTitle').innerHTML='لحظة…';$('#jSub').textContent='';
    const j=await post('link',{code:c});if(!j.ok){$('#jTitle').innerHTML='الرابط <span class="hl">ما يشتغل</span>';$('#jErr').textContent=err(j);joinStep('code');$('#jCode').value=c;return}
    code=c;$('#jUser').value=j.name;$('#jTitle').innerHTML=j.kind==='reset'?'كلمة سر <span class="hl">جديدة</span>':'أهلًا'+(j.display?' '+esc(j.display.split(' ')[0]):'')+' في <span class="hl">الإدارة</span>';
    $('#jSub').textContent=(j.kind==='reset'?'اختر كلمة سر جديدة، والقديمة تنتهي.':'انضافت لك صلاحية «'+ROLE[j.role]+'». اختر كلمة سرك وادخل.')+' اسم المستخدم حقك تحت: احفظه، تدخل فيه كل مرة.';joinStep('pw');$('#jPass').focus()};
  $('#fJoin').addEventListener('submit',async(e)=>{e.preventDefault();$('#jErr').textContent='';
    if(!$('#jCodeW').hidden){const c=$('#jCode').value.trim();if(!c){$('#jErr').textContent='اكتب الرمز.';return}return openLink(c)}
    const p=$('#jPass').value;if(p.length<12){$('#jErr').textContent=ERR.password;return}if(p!==$('#jPass2').value){$('#jErr').textContent='المرتين مو نفس الشي.';return}
    const j=await post('join',{code,password:p});if(j.ok){$('#jPass').value=$('#jPass2').value='';code='';load()}else $('#jErr').textContent=err(j)});
  $('#haveCode').addEventListener('click',()=>{show('vJoin');$('#jTitle').innerHTML='معي <span class="hl">رمز دعوة</span>';$('#jSub').textContent='اكتب الرمز اللي وصلك (20 حرف).';$('#jErr').textContent='';joinStep('code');$('#jCode').focus()});
  $('#toLogin').addEventListener('click',()=>{code='';show('vLogin');$('#lName').focus()});

  // ---- the team (owners) ----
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
    j.users.forEach((x)=>{if(x.display)NAMES[x.name]=x.display});
    const nm=(x)=>(x.display?'<b class="dn">'+esc(x.display)+'</b> ':'')+'<span class="nm">'+esc(x.name)+'</span>';
    const ago=(x)=>x.last_login?'آخر دخول '+esc(when(x.last_login)):'ما دخل للحين';
    const u=j.users.map((x)=>'<div class="mrow'+(x.disabled?' wait':'')+'"><div>'+nm(x)+'<span class="tag'+(x.role==='owner'?'':' soft')+'">'+ROLE[x.role]+'</span>'+(x.disabled?'<span class="tag">موقوف</span>':'')+(x.name===me.name?'<span class="tag soft">أنت</span>':'')+
      '<div class="meta"><span>'+ago(x)+'</span><span>· '+(x.created_by?'أضافه '+who(x.created_by)+' ':'انضاف ')+esc(when(x.created_at))+'</span>'+(x.email?'<span>· التنبيهات على <bdi dir="ltr">'+esc(x.email)+'</bdi></span>':'')+'</div></div>'+
      (x.role!=='owner'?'<div class="ra">'+(x.disabled?'<button class="btn" data-a="enable" data-n="'+esc(x.name)+'">رجّع الحساب</button>':'<button class="btn quiet" data-a="disable" data-n="'+esc(x.name)+'">أوقف الحساب</button><button class="btn quiet" data-a="signout" data-n="'+esc(x.name)+'">طلّعه من كل الأجهزة</button>')+
        '<button class="btn quiet" data-a="email" data-n="'+esc(x.name)+'" data-p="'+esc(x.email||'')+'">بريد التنبيهات</button><button class="btn quiet" data-a="reset" data-n="'+esc(x.name)+'">رابط كلمة سر جديدة</button><button class="btn del" data-a="remove-user" data-n="'+esc(x.name)+'">شيل</button></div>':'')+'</div>').join('');
    const l=j.links.map((x)=>'<div class="mrow wait"><div>'+nm(x)+'<span class="tag soft">'+(x.kind==='reset'?'رابط كلمة سر':'دعوة '+ROLE[x.role])+' بانتظار</span>'+
      '<div class="meta"><span>ينتهي '+esc(when(x.expires_at))+'</span></div></div><div class="ra"><button class="btn quiet" data-a="cancel" data-n="'+esc(x.name)+'">إلغاء</button></div></div>').join('');
    $('#tList').innerHTML=u+l;const room=j.owner_room,o=$('#rOwner input');o.disabled=!room;$('#rOwner').classList.toggle('off',!room);
    if(!room){$('#rOwnerS').textContent='فيه مالكين اثنين — ما يتضاف ثالث.';if(o.checked)$('#fInv input[value=member]').checked=true}else $('#rOwnerS').textContent='ويضيف أعضاء ويشيلهم. المالكين اثنين بالكثير'};
  const showLink=(j)=>{$('#nl').hidden=false;$('#nlT').innerHTML=(j.kind==='reset'?'رابط كلمة سر جديدة لـ':'رابط الدعوة لـ')+'«'+(j.display?esc(j.display):'<bdi>'+esc(j.name)+'</bdi>')+'» · اسم المستخدم: <bdi dir="ltr">'+esc(j.name)+'</bdi>';$('#nlL').textContent=j.link;
    $('#nlShare').hidden=!navigator.share;$('#nlCopy').textContent='انسخ الرابط';$('#nl').scrollIntoView({block:'nearest',behavior:'smooth'})};
  // the username, live while the owner types the name
  let prevT=0;const prevDef=$('#iPrev').innerHTML;
  $('#iName').addEventListener('input',()=>{clearTimeout(prevT);const d=$('#iName').value.trim();if(d.length<2){$('#iPrev').innerHTML=prevDef;return}
    prevT=setTimeout(async()=>{try{const r=await fetch('/api/admin/username?d='+encodeURIComponent(d),{cache:'no-store'});const j=await r.json();
      if(j.ok&&j.name&&$('#iName').value.trim()===d)$('#iPrev').innerHTML='اسم المستخدم بيكون: <b><bdi dir="ltr">'+esc(j.name)+'</bdi></b>';else if(j.ok&&!j.name)$('#iPrev').textContent=ERR.display}catch(_){}},250)});
  $('#fInv').addEventListener('submit',async(e)=>{e.preventDefault();$('#iErr').textContent='';$('#nl').hidden=true;
    const d=$('#iName').value.trim().replace(/\s+/g,' '),role=$('#fInv input[name=role]:checked').value;
    if(d.length<2||d.length>40||/[0-9٠-٩@#$%^&*()_+=<>/\\|{}\[\]"]/.test(d)){$('#iErr').textContent=ERR.display;return}
    const j=await post('invite',{display:d,role});if(j.ok){$('#iPrev').innerHTML=prevDef;$('#iName').value='';showLink(j);loadTeam();load()}else $('#iErr').textContent=err(j)});
  $('#tList').addEventListener('click',async(e)=>{const b=e.target.closest('[data-a]');if(!b)return;const a=b.dataset.a,n=b.dataset.n;
    if(a==='remove-user'&&!await sure('تشيل «'+n+'» من الفريق؟ ما يقدر يدخل بعدها.','شيله'))return;
    if(a==='reset'&&!await sure('رابط كلمة سر جديدة لـ«'+n+'»؟ كلمة سره الحالية تبقى لين يستخدم الرابط.','أنشئ الرابط'))return;
    if(a==='disable'&&!await sure('توقف حساب «'+(NAMES[n]||n)+'»؟ يطلع من كل الأجهزة وما يقدر يدخل لين ترجّعه. بياناته وتقاريره تبقى.','أوقف الحساب'))return;
    if(a==='signout'&&!await sure('تطلّع «'+(NAMES[n]||n)+'» من كل الأجهزة الحين؟ يقدر يدخل مرة ثانية بكلمة سره.','طلّعه'))return;
    if(a==='email'){const v=await sureIn('بريد «'+(NAMES[n]||n)+'» للتنبيهات (فاضي = بدون تنبيهات):','احفظ','name@example.com',b.dataset.p);if(v===null)return;
      const j=await post('email',{name:n,email:v});toast(j.ok?'انحفظ البريد.':err(j));loadTeam();return}
    const j=await post(a,{name:n});if(j.ok&&j.link)showLink(j);else if(!j.ok)$('#iErr').textContent=err(j);loadTeam();load()});
  $('#nlCopy').addEventListener('click',async()=>{try{await navigator.clipboard.writeText($('#nlL').textContent);$('#nlCopy').textContent='انسخ ✓'}catch(_){const r=document.createRange();r.selectNodeContents($('#nlL'));const s=getSelection();s.removeAllRanges();s.addRange(r)}});
  $('#nlShare').addEventListener('click',()=>{navigator.share({text:'رابط دخولك لإدارة أكاديمية رمـز (لمرة وحدة، 24 ساعة):\n'+$('#nlL').textContent+'\nاسم المستخدم حقك يطلع في الصفحة: احفظه.'}).catch(()=>{})});

  $('#fMyEm').addEventListener('submit',async(e)=>{e.preventDefault();$('#myEmE').textContent='';const j=await post('myemail',{email:$('#myEm').value});
    if(j.ok){toast(j.email?'انحفظ بريدك للتنبيهات.':'شلنا بريدك: ما توصلك تنبيهات.')}else $('#myEmE').textContent=err(j)});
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
    stopped:'أوقفت الفحص.',cap:'وصل صرف Claude حد الشهر اللي حطه المالك. المالك يرفع الحد من «النظام»، أو انتظر الشهر الجاي.',role:'هذا القسم مو ضمن صلاحيتك.',login:'انتهى الدخول. ادخل مرة ثانية.',net:'ما قدرنا نوصل. تأكد من الإنترنت وجرّب مرة ثانية.'};
  let G=null,RULES={},file=null,stop=false,cur=null,booted=false,busy=false,spent=0,saved=0,fhash='',allRows=[];
  const REV=()=>me.role==='owner'||me.role==='reviewer';
  const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
  const script=(src)=>new Promise((ok,no)=>{if(document.querySelector('script[src="'+src+'"]'))return ok();const s=document.createElement('script');s.src=src;s.onload=ok;s.onerror=no;document.head.append(s)});
  // a memo the guidelines know is stored by its slug; a new one by the title Claude read on its cover
  const memoTitle=(slug)=>{const m=G&&G.memos.find((x)=>x.slug===slug);return m?m.title:slug};
  const partOnly=(slug,n)=>{const m=G&&G.memos.find((x)=>x.slug===slug),p=m&&m.parts.find((x)=>x.n===n),v=p?p.verb:VERB[n];return 'الجزء '+(NTH[n]||n)+(v?' «'+v+'»':'')};
  const partName=(slug,n)=>memoTitle(slug)+' · '+partOnly(slug,n);
  const when=(s)=>new Date(s.replace(' ','T')+'Z').toLocaleString('ar-SA-u-ca-gregory-nu-latn',{timeZone:'Asia/Riyadh',day:'numeric',month:'long',hour:'numeric',minute:'2-digit'});
  const ready=()=>{$('#cGo').disabled=!(G&&file)||busy};

  async function open(){
    if(!$('#gBox').hidden)showGuide(false);
    if(!booted){booted=true;
      try{const r=await fetch('/api/admin/content/guidelines',{cache:'no-store'});if(!r.ok)throw 0;G=await r.json()}catch(_){$('#cErr').textContent='ما قدرنا نحمّل دليل الكتابة من الخادم.';return}
      G.categories.forEach((c)=>c.rules.forEach((r)=>{RULES[r.id]=r}));
      $('#gOpenS').textContent='الإصدار '+G.version+' · '+Object.keys(RULES).length+' قاعدة يمشي عليها كل كاتب، وعليها تنفحص المذكرة.';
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
      // free gate before anything is paid: a memo is 8–40 pages with text on them
      if(pages.length>40||pages.length<8)throw{code:'not_memo',why:'عدد صفحاته '+pages.length+'، والمذكرة بين 8 و40 صفحة.'};
      if(pages.filter((p)=>p.text.length>80).length<pages.length/3)throw{code:'not_memo',why:'أغلب صفحاته بدون نص نقدر نقراه (صور أو ملف ممسوح).'};
      step(1,'');const id=await identify(pages);
      if(!id.isMemo)throw{code:'not_memo',why:id.why};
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
      await keepPdf(j.id,file);                                                  // kept on the server: its reading page is made from it later
      step(6);bar(1);await list();await openItem(j.id);
    }catch(x){if(x&&x.code==='not_memo')$('#cRun').hidden=true;$('#cErr').textContent=x&&x.code==='not_memo'?'الملف هذا مو مذكرة من الأكاديمية، فوقّفنا قبل الفحص الكامل'+(spent?' (صرفنا عليه $'+spent.toFixed(2)+' بس)':' وما صرفنا عليه شي')+'.'+(x.why?' السبب: '+x.why:''):CERR[x&&x.code]||('صار خطأ أثناء الفحص'+(x&&x.message?': '+x.message:'.'));$('#cErr').scrollIntoView({behavior:'smooth',block:'center'})}
    finally{clearInterval(tick);busy=false;$('#cStop').hidden=true;ready()}});

  async function identify(pages){
    const known=G.memos.map((m,i)=>({slug:m.slug,order:i+1,title:m.title,parts:m.parts.map((p)=>({n:p.n,verb:p.verb,title:p.title||'',chapter:p.chapter||'',topics:p.topics||[]}))}));
    const prompt='أنت تصنّف ملف PDF لمذكرة من «أكاديمية رمـز». كل مذكرة ثلاثة أجزاء: 1 «اكتشف»، 2 «صمّم»، 3 «شغّل». المذكرات المعروفة:\n'+JSON.stringify(known)+
      '\nالصور المرفقة هي أول صفحات الملف (الغلاف أولًا)، ومعها النص المستخرج (قد يكون ترتيب الكلمات العربية مخربطًا):\n'+pages.slice(0,3).map((p)=>'--- صفحة '+p.n+' ---\n'+p.text.slice(0,1500)).join('\n')+
      '\n\nأولًا: هل هذا الملف مذكرة تعليمية من أكاديمية رمـز (أو مسودة لها: غلاف وأجزاء ومواضيع وشرح)؟ إذا كان شيئًا آخر (فاتورة، عقد، سيرة ذاتية، عرض تقديمي، كتاب من جهة ثانية…) اكتب "memo":false ولا تكمل.\nثم حدّد: أي مذكرة (من المعروفة إذا كانت هي، بنفس slug، حتى لو الإصدار مختلف أو مسودة)، وأي جزء (1 أو 2 أو 3). إذا كانت مذكرة جديدة غير المعروفة، اكتب slug "new" وعنوانها كما في الغلاف. أرجع JSON فقط:\n{"memo":true أو false,"slug":"...","title":"عنوان المذكرة","part":رقم,"sure":true أو false,"why":"جملة قصيرة: من أين عرفت"}';
    const r=await ask('تصنيف ملفات مذكرات أكاديمية رمـز.',prompt,pages.slice(0,2).map((p)=>p.img),'low');
    let partN=Math.min(3,Math.max(1,parseInt(r.part,10)||1)),memo=G.memos.find((m)=>m.slug===r.slug),isNew=!memo,slug;
    if(memo)slug=memo.slug;
    else{const t=String(r.title||'').replace(/[\uFFFD\u0000-\u001F«»"]/g,'').replace(/\s+/g,' ').trim().slice(0,70)||'مذكرة جديدة';
      slug=t;const ord=G.memos.length+1,lv=G.levels.find((l)=>l.id===Math.min(3,ord))||G.levels[G.levels.length-1];   // the next memo is one level up (the guidelines' progression)
      memo={slug:t,title:t,level:lv.id,parts:[1,2,3].map((n)=>({n,verb:VERB[n]}))}}
    const part=memo.parts.find((p)=>p.n===partN)||{n:partN,verb:VERB[partN]},prev=memo.parts.find((p)=>p.n===partN-1)||null;
    const level=G.levels.find((l)=>l.id===memo.level)||G.levels[0];
    const i=G.memos.indexOf(memo);
    return{isMemo:r.memo!==false,slug,partN,memo,part,prev,level,isNew,ord:'المذكرة '+(ORD[i>=0?i+1:G.memos.length+1]||'الجديدة'),sure:r.sure!==false,why:String(r.why||'').slice(0,200)}}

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
    allRows=j.rows;Object.assign(NAMES,j.names||{});const box=$('#cList');box.textContent='';$('#cListS').textContent=REV()?'كل الفحوصات من كل الكتّاب، تحت مذكرتها وجزئها. افتح التقرير، ثم اعتمده أو رجّعه للكاتب.':'فحوصاتك أنت، تحت مذكرتها وجزئها. المالك يشوفها ويعتمدها.';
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
          meta.append(el('span',null,s.pages+' صفحة'));if(REV())meta.append(el('span',null,'· '+(NAMES[s.by]||s.by)));
          const c=s.counts||{};meta.append(el('span',null,'· '+(c.block||0)+' مانع، '+(c.major||0)+' مهم'));who.append(meta);
          row.append(who,el('span','stt '+s.status,ST[s.status]||s.status));const go=()=>openItem(s.id);row.addEventListener('click',go);row.addEventListener('keydown',(e)=>{if(e.key==='Enter')go()});l.append(row)});
        pg.append(l);g.append(pg)});
      box.append(g)})}

  async function getItem(id){try{const r=await fetch('/api/admin/content/item?id='+encodeURIComponent(id),{cache:'no-store'});const j=await r.json();if(j.ok)Object.assign(NAMES,j.names||{});return j.ok?j.item:null}catch(_){return null}}
  async function openItem(id){const it=await getItem(id);if(!it)return;cur=it;show2(cur);$('#cRep').scrollIntoView({behavior:'smooth'});compare(cur)}
  // the same finding in two versions: its rule and the start of its quote (pages move between versions)
  const fkey=(f)=>f.rule+'|'+String(f.quote||f.problem||'').replace(/\s+/g,' ').trim().slice(0,40);
  async function compare(s){const box=$('#cCmp');box.hidden=true;box.textContent='';
    const prev=allRows.filter((x)=>x.memo===s.memo&&x.part===s.part&&x.at<s.at).sort((a,b)=>a.at<b.at?1:-1)[0];if(!prev)return;
    const p=await getItem(prev.id);if(!p||!cur||cur.id!==s.id)return;
    const a=new Set(((p.report||{}).findings||[]).map(fkey)),bList=((s.report||{}).findings||[]),b=new Set(bList.map(fkey));
    const fixed=((p.report||{}).findings||[]).filter((f)=>!b.has(fkey(f))),added=bList.filter((f)=>!a.has(fkey(f))),kept=bList.length-added.length;
    box.hidden=false;box.append(el('b',null,'مقارنة بالنسخة اللي قبلها ('+when(p.at)+'): '),document.createTextNode('انصلح '+fixed.length+' · باقي '+kept+' · جديد '+added.length));
    if(fixed.length){const ul=el('ul');fixed.slice(0,12).forEach((f)=>ul.append(el('li',null,'✓ '+(f.page?'ص'+f.page+' · ':'')+f.title+(f.quote?': «'+f.quote.slice(0,60)+'»':''))));box.append(ul)}}
  function show2(s){const r=s.report||{};$('#cRep').hidden=false;$('#cRepT').textContent=partName(s.memo,s.part);
    $('#cRepS').textContent=s.pages+' صفحة · دليل '+(s.guidelines||'')+' · '+when(s.at)+(REV()?' · '+(NAMES[s.by]||s.by):'')+(s.reviewed_by?' · راجعه '+(NAMES[s.reviewed_by]||s.reviewed_by):'');
    const v=$('#cVerdict'),ok=r.verdict==='approved',h=el('h3');v.textContent='';
    h.append(document.createTextNode(ok?'مطابق للدليل ':'يحتاج تعديل '),el('em',null,ok?'جاهز لاعتماد المالك':((r.counts||{}).block?r.counts.block+' مانع':(r.counts||{}).major+' مهم')));
    v.append(h,el('p',null,r.summary||(r.partial?'الحكم على الجزء كامل ما اكتمل، فهذا التقرير من فحص الصفحات وحده. ترتيب الأقسام والمفاتيح والربط ما انفحصت.':'')));
    if(r.cost!=null)v.append(el('p',null,'تكلفة هذا الفحص تقريبًا: '+Number(r.cost).toFixed(2)+' دولار'+(r.reused?' · '+r.reused+' خطوة جات من فحص سابق بدون تكلفة':'')));
    if(r.detected&&r.detected.sure===false)v.append(el('p',null,'تنبيه: Claude ما كان متأكد من المذكرة والجزء ('+(r.detected.why||'')+'). إذا التصنيف غلط، أعد الرفع بعد ما يكون الغلاف واضح.'));
    if(r.skipped&&r.skipped.length)v.append(el('p',null,'تنبيه: صفحات ما قدرنا نفحصها: '+r.skipped.join('، ')+'. راجعها بنفسك أو أعد الفحص.'));const c=el('div','cnt');
    [['block','مانع'],['major','مهم'],['minor','تحسين']].forEach(([k,t])=>{const sp=el('span');sp.append(el('b',null,String((r.counts||{})[k]||0)),document.createTextNode(' '+t));c.append(sp)});
    c.append(el('span','stt '+s.status,ST[s.status]||''));v.append(c);
    $('#cOwner').hidden=false;$('#cApprove').hidden=$('#cReturn').hidden=!REV();pageState(s);$('#cDel').hidden=!(me.role==='owner'||s.by===me.name);
    const dec=s.decisions||{},nIgn=(r.findings||[]).filter((f)=>dec[fkey(f)]).length;if(nIgn)v.append(el('p',null,nIgn+' ملاحظة متجاهلة بسبب مكتوب (تحت، باهتة).'));
    const g=$('#cGroups');g.textContent='';
    ['block','major','minor'].forEach((sev)=>{const fs=(r.findings||[]).filter((f)=>f.severity===sev).sort((a,b)=>a.page-b.page);if(!fs.length)return;
      g.append(el('h3','grp',SEV[sev]+' ('+fs.length+')'));
      fs.forEach((f)=>{const k=fkey(f),ig=dec[k],d=el('div','fd'+(ig?' off':'')),hd=el('div','hd');hd.append(el('span','pg',f.page?'ص'+f.page:'الجزء كله'),el('h4',null,f.title),el('span','sv '+f.severity,f.rule));d.append(hd);
        if(f.quote)d.append(el('q',null,f.quote));if(f.problem)d.append(el('p',null,f.problem));if(f.fix)d.append(el('p','fx',f.fix));
        if(ig)d.append(el('p','ign','متجاهلة: '+ig.reason+' · '+(NAMES[ig.by]||ig.by)));
        if(REV()){const fa=el('div','fa'),bt=el('button','btn line',ig?'رجّعها':'تجاهلها بسبب');bt.type='button';
          bt.addEventListener('click',async()=>{let reason=null;if(!ig){reason=await sureIn('ليش نتجاهل هذي الملاحظة؟ (يشوف السبب الكاتب والمراجعين)','تجاهلها','مثل: مقصودة في هذا الجزء');if(!reason)return}
            const j=await post('content/ignore',{id:cur.id,key:k,reason});if(j.ok){cur.decisions=j.decisions;show2(cur)}else toast('ما انحفظ. جرّب مرة ثانية.')});fa.append(bt);d.append(fa)}
        g.append(d)})});
    const ps=$('#cPass');ps.textContent='';(r.passes||[]).forEach((t)=>ps.append(el('li',null,t)));$('#cPassW').hidden=!(r.passes||[]).length;
    const cs=$('#cComs');cs.textContent='';(s.comments||[]).forEach((c)=>{const d=el('div','com'+(c.by===me.name?' mine':'')),h=el('div');h.append(el('b',null,NAMES[c.by]||c.by),el('time',null,when(c.at)));d.append(h,el('p',null,c.text));cs.append(d)});
    if(!(s.comments||[]).length)cs.append(el('p','sub','ما فيه تعليقات للحين.'))}
  $('#cComF').addEventListener('submit',async(e)=>{e.preventDefault();const t=$('#cComT').value.trim();if(!t||!cur)return;const j=await post('content/comment',{id:cur.id,text:t});
    if(j.ok){$('#cComT').value='';const it=await getItem(cur.id);if(it){cur=it;show2(cur)}}else toast('ما انرسل. جرّب مرة ثانية.')});
  // ---- the reading page, made from the approved PDF (phase 2 of publishing from the platform) ----
  const b64=(blob)=>new Promise((ok,no)=>{const r=new FileReader();r.onload=()=>ok(String(r.result).split(',')[1]);r.onerror=no;r.readAsDataURL(blob)});
  async function keepPdf(id,f){try{if(f.size>9*1048576)return false;const j=await post('content/pdf',{id,data:await b64(f)});return !!j.ok}catch(_){return false}}
  const PG_ROLE={cover:'غلاف',back:'غلاف خلفي'};
  function pageState(s){const b=$('#pgBox');b.hidden=!(REV()&&s.status==='approved');if(b.hidden)return;$('#pgE').textContent='';$('#pgRun').hidden=true;
    const pg=s.page;$('#pgS').textContent=!s.has_pdf?'الملف ما انحفظ على الخادم (انفحص قبل هذي الميزة). ارفعه هنا مرة وحدة، وبعدها جهّز الصفحة.':
      pg?(pg.status==='published'?'منشورة في الموقع.':'جاهزة كمسودة ('+when(pg.at)+'). شوف المعاينة، ولو فيها شي جهّزها من جديد.'):'Claude يقرأ كل صفحة من الملف وينقل نصها حرفيًا، والمخططات تنقص صور من الملف. ياخذ دقايق، ويصرف تقريبًا مثل الفحص.';
    $('#pgMake').hidden=!s.has_pdf;$('#pgMake').textContent=pg?'جهّزها من جديد':'جهّز صفحة القراءة';$('#pgView').hidden=!pg;$('#pgUpW').hidden=!!s.has_pdf;
    $('#pgPub').hidden=!(pg&&pg.status!=='published'&&me.role==='owner');$('#pgUnpub').hidden=!(pg&&pg.status==='published'&&me.role==='owner');
    if(pg&&pg.status==='published')$('#pgS').innerHTML='منشورة في الموقع: <a href="/memos/read/?m='+encodeURIComponent(s.memo)+'&p='+s.part+'" target="_blank" rel="noopener" style="text-decoration:underline"><bdi dir="ltr">/memos/read/?m='+esc(s.memo)+'&p='+s.part+'</bdi></a>'}
  $('#pgUp').addEventListener('change',async(e)=>{const f=e.target.files[0];if(!f||!cur)return;$('#pgE').textContent='نرفع…';
    if(await keepPdf(cur.id,f)){const it=await getItem(cur.id);if(it){cur=it;show2(cur)}}else $('#pgE').textContent='ما انرفع. تأكد إنه PDF وأصغر من 9 ميجا.'});
  const pagePrompt=(n,total,s,part)=>'المهمة: حوّل هذه الصفحة إلى بيانات «صفحة قراءة» في موقع أكاديمية رمـز. هي الصفحة '+n+' من '+total+' من '+partName(s.memo,s.part)+'.'+
    (part&&part.topics?' مواضيع الجزء بالترتيب: '+JSON.stringify(part.topics)+'.':'')+
    '\nانقل النص حرفيًا كما في الصورة: لا تعيد الصياغة، ولا تختصر، ولا تضف، ولا تصحح. اكتبه بترتيب القراءة (من اليمين). تجاهل رأس الصفحة وتذييلها (اسم الأكاديمية، رقم الصفحة، اسم الفصل الصغير فوق).'+
    '\nالمخططات والرسومات والأشكال والصور التي لا تُقرأ نصًا: لا تنقل ما بداخلها، بل أرجعها «fig» مع مربعها على الصفحة (نِسَب من 0 إلى 1: يسار، أعلى، يمين، أسفل) وعنوانها القصير. الجدول النصي البسيط أرجعه «table».'+
    '\nأرجع JSON فقط:\n{"role":"cover|map|recall|opener|story|topic|summary|practice|worksheet|quiz|answers|next|back|other","topic":رقم الموضوع (1-5) أو null,"topicTitle":"عنوان الموضوع إن ظهر","key":"حرف المفتاح المطبوع أسفل الصفحة أو null",'+
    '"blocks":[{"t":"h","text":"عنوان"},{"t":"p","text":"فقرة"},{"t":"list","items":["..."]},{"t":"note","label":"مفهوم أو تنبيه أو نصيحة أو مثال…","title":"","text":"..."},{"t":"table","head":["..."],"rows":[["..."]]},{"t":"quote","text":"..."},{"t":"fig","box":[0.1,0.3,0.9,0.7],"alt":"وصف قصير"}]}';
  async function makePage(){if(!cur)return;const s=cur;$('#pgE').textContent='';$('#pgRun').hidden=false;$('#pgMake').disabled=true;spent=0;saved=0;
    const say=(t,x)=>{$('#pgRunT').textContent=t;if(x!=null)$('#pgBar').style.width=Math.round(x*100)+'%'};
    try{say('نقرأ الملف…',.02);
      try{await script('/admin/pdf.min.js');await script('/admin/pdf.worker.min.js')}catch(_){throw{code:'pdf'}}
      const r=await fetch('/api/admin/content/pdf?id='+encodeURIComponent(s.id),{cache:'no-store'});if(!r.ok)throw{code:'pdf'};
      const buf=await r.arrayBuffer();fhash=[...new Uint8Array(await crypto.subtle.digest('SHA-256',buf))].map((b)=>b.toString(16).padStart(2,'0')).join('');
      const doc=await pdfjsLib.getDocument({data:new Uint8Array(buf),isEvalSupported:false}).promise,total=doc.numPages;
      const memo=G.memos.find((m)=>m.slug===s.memo),part=memo&&memo.parts.find((p)=>p.n===s.part);
      const ctx='أنت تحوّل صفحات مذكرة من «أكاديمية رمـز» إلى بيانات صفحة قراءة للموقع، بأمانة تامة للنص.';
      const out=new Array(total);let done=0,figs=0,bookOk=true;
      const one=async(i)=>{const pg=await doc.getPage(i),vp=pg.getViewport({scale:1}),v2=pg.getViewport({scale:1400/vp.width}),cv=document.createElement('canvas');
        cv.width=v2.width;cv.height=v2.height;await pg.render({canvasContext:cv.getContext('2d'),viewport:v2}).promise;
        const sm=document.createElement('canvas');sm.width=1000;sm.height=Math.round(cv.height*1000/cv.width);sm.getContext('2d').drawImage(cv,0,0,sm.width,sm.height);
        const img=sm.toDataURL('image/jpeg',.82).split(',')[1];sm.width=sm.height=0;
        // the whole page as a picture too, for the flip-book (like parts 1 and 2): 992px wide, page-01.jpg…
        const bk=document.createElement('canvas');bk.width=992;bk.height=Math.round(cv.height*992/cv.width);bk.getContext('2d').drawImage(cv,0,0,bk.width,bk.height);
        const bb=await new Promise((ok)=>bk.toBlob(ok,'image/jpeg',.74));bk.width=bk.height=0;
        const bu=await post('content/img',{id:s.id,name:'page-'+String(i).padStart(total>99?3:2,'0')+'.jpg',data:await b64(bb)});if(!bu.ok)bookOk=false;
        let res;for(let k=0;k<2&&!res;k++){try{res=await ask(ctx,pagePrompt(i,total,s,part),[img],'medium')}catch(x){if(['stopped','no_key','bad_key','too_many','login','role','cap'].includes(x&&x.code))throw x}}
        res=res||{role:'other',blocks:[{t:'fig',box:[0,0,1,1],alt:'صفحة '+i}]};                       // a page Claude could not read: the whole page as a picture
        for(const b of res.blocks||[]){if(b.t!=='fig'||!Array.isArray(b.box))continue;
          let [x0,y0,x1,y1]=b.box.map((v)=>Math.min(1,Math.max(0,+v||0)));if(x1-x0<.05||y1-y0<.03){b.t='skip';continue}
          const pad=.01;x0=Math.max(0,x0-pad);y0=Math.max(0,y0-pad);x1=Math.min(1,x1+pad);y1=Math.min(1,y1+pad);
          const c2=document.createElement('canvas');c2.width=Math.round((x1-x0)*cv.width);c2.height=Math.round((y1-y0)*cv.height);
          c2.getContext('2d').drawImage(cv,x0*cv.width,y0*cv.height,c2.width,c2.height,0,0,c2.width,c2.height);
          const name='p'+i+'-'+(++figs)+'.jpg',blob=await new Promise((ok)=>c2.toBlob(ok,'image/jpeg',.86));c2.width=c2.height=0;
          const up=await post('content/img',{id:s.id,name,data:await b64(blob)});if(up.ok)b.src=name;else b.t='skip'}
        cv.width=cv.height=0;out[i-1]=res;done++;say('نقرأ الصفحات: '+done+' من '+total,.05+.85*done/total)};
      let next=1;const worker=async()=>{while(next<=total)await one(next++)};await Promise.all([worker(),worker(),worker()]);
      say('نرتّب الصفحة…',.93);const data=assemble(out,s,memo,part,total);if(bookOk)data.bookPages=total;
      const j=await post('content/page',{id:s.id,data});if(!j.ok)throw{code:j.error||'api'};
      say('جاهزة. تكلفة التجهيز تقريبًا '+spent.toFixed(2)+' دولار'+(saved?' ('+saved+' صفحة من قبل بدون تكلفة)':'')+'.',1);
      const it=await getItem(s.id);if(it){cur=it;show2(cur);$('#pgRun').hidden=false}preview()}
    catch(x){$('#pgE').textContent=CERR[x&&x.code]||'صار خطأ أثناء التجهيز. جرّب مرة ثانية: اللي خلص ما ينحسب مرة ثانية.'}
    finally{$('#pgMake').disabled=false}}
  // pages → sections: an opening, the topics (with their keys), the summary, the locked practice, the questions, what is next
  function assemble(out,s,memo,part,total){const sec=[],at=(kind,n,title)=>{let x=sec.find((y)=>y.kind===kind&&y.n===n);if(!x){x={kind,n,title:title||'',key:null,blocks:[]};sec.push(x)}return x};
    const KIND={map:'intro',recall:'intro',opener:'intro',story:'intro',summary:'summary',practice:'practice',worksheet:'practice',quiz:'quiz',answers:'quiz',next:'next'};
    let last=null;out.forEach((p)=>{if(!p||p.role==='cover'||p.role==='back')return;let x;
      if(p.role==='topic'&&+p.topic)x=at('topic',+p.topic,p.topicTitle);else if(KIND[p.role])x=at(KIND[p.role],null);else x=last||at('intro',null);
      if(x.kind==='topic'&&!x.title&&p.topicTitle)x.title=p.topicTitle;if(p.key&&String(p.key).trim().length<=2)x.key=String(p.key).trim();
      (p.blocks||[]).forEach((b)=>{if(b&&b.t&&b.t!=='skip')x.blocks.push(b)});last=x});
    const order={intro:0,topic:1,summary:2,practice:3,quiz:4,next:5};sec.sort((a,b)=>order[a.kind]-order[b.kind]||(a.n||0)-(b.n||0));
    sec.filter((x)=>x.kind==='topic').forEach((x,i)=>{if(!x.title&&part&&part.topics)x.title=part.topics[x.n-1]||''});
    const keys=sec.filter((x)=>x.kind==='topic').map((x)=>x.key||'');
    return{v:1,memo:s.memo,memoTitle:memoTitle(s.memo),part:s.part,partName:partOnly(s.memo,s.part),pages:total,made_at:new Date().toISOString().slice(0,19).replace('T',' '),
      sub:s.id,sections:sec,keys,word:keys.join('')}}
  // the preview: the reading page as the site will show it (the site's own template comes in phase 3)
  const SECT={intro:'البداية',summary:'حصيلة الجزء',practice:'التطبيق العملي',quiz:'اختبر فهمك',next:'الجزء التالي'};
  function renderPage(d,imgUrl){const w=el('div');const h=el('h1');h.append(document.createTextNode(d.memoTitle+' · '),el('em',null,d.partName));w.append(h);
    w.append(el('p','sub','نسخة الموقع من الملف المعتمد · '+d.pages+' صفحة · مفاتيح المواضيع: «'+(d.word||'—')+'»'));
    d.sections.forEach((x)=>{const sx=el('section','sec'),hh=el('h2');if(x.kind==='topic')hh.append(el('small',null,'الموضوع '+String(x.n).padStart(2,'0')));hh.append(document.createTextNode(x.kind==='topic'?x.title:(x.title||SECT[x.kind]||'')));sx.append(hh);
      if(x.kind==='practice'){const l=el('div','lock');l.append(document.createTextNode('مقفل لين يخلص القارئ المواضيع: كلمة المفاتيح '),el('b',null,'«'+(d.word||'')+'»'),document.createTextNode('. (في المعاينة يبين كامل)'));sx.append(l)}
      x.blocks.forEach((b)=>{if(b.t==='h')sx.append(el('h3',null,b.text));else if(b.t==='p')sx.append(el('p',null,b.text));
        else if(b.t==='list'){const u=el('ul');(b.items||[]).forEach((t)=>u.append(el('li',null,t)));sx.append(u)}
        else if(b.t==='note'){const n=el('div','note');if(b.label||b.title)n.append(el('b',null,[b.label,b.title].filter(Boolean).join(' · ')));n.append(el('span',null,b.text||''));sx.append(n)}
        else if(b.t==='quote')sx.append(el('div','quote',b.text));
        else if(b.t==='table'){const t=el('table');if(b.head){const tr=el('tr');b.head.forEach((c)=>tr.append(el('th',null,c)));t.append(tr)}(b.rows||[]).forEach((r)=>{const tr=el('tr');r.forEach((c)=>tr.append(el('td',null,c)));t.append(tr)});sx.append(t)}
        else if(b.t==='fig'&&b.src){const f=el('figure'),i=el('img');i.src=imgUrl(b.src);i.alt=b.alt||'';i.loading='lazy';f.append(i);if(b.alt)f.append(el('figcaption',null,b.alt));sx.append(f)}});
      if(x.kind==='topic'&&x.key){const k=el('span','key');k.append(document.createTextNode('مفتاح هذا الموضوع: '),el('b',null,x.key));sx.append(k)}
      w.append(sx)});return w}
  async function preview(){if(!cur)return;let j;try{const r=await fetch('/api/admin/content/page?id='+encodeURIComponent(cur.id),{cache:'no-store'});j=await r.json()}catch(_){return}
    if(!j.ok||!j.page)return;const b=$('#pvB');b.textContent='';b.append(renderPage(j.page,(n)=>'/api/admin/content/img?id='+encodeURIComponent(cur.id)+'&n='+encodeURIComponent(n)));
    $('#pvT').textContent='معاينة: '+partName(cur.memo,cur.part);$('#pv').hidden=false;$('#pv').scrollTop=0;$('#pvX').focus()}
  $('#pgMake').addEventListener('click',async()=>{if(cur&&cur.page&&!await sure('تجهّز صفحة القراءة من جديد؟ المسودة الحالية تتبدّل.','جهّزها'))return;makePage()});
  $('#pgView').addEventListener('click',preview);
  $('#pgPub').addEventListener('click',async()=>{if(!cur||!await sure('تنشر «'+partName(cur.memo,cur.part)+'» في موقع الأكاديمية؟ تطلع الصفحة على طول، ورسالة واتساب للمسجّلين بعد ساعة (تقدر تلغيها من «الإعلانات»).','انشر'))return;
    const j=await post('content/publish',{id:cur.id});if(j.ok){toast('انتشرت. وزر «واتساب» في المسجّلين صار برسالة هذا الجزء ورابطه.');const it=await getItem(cur.id);if(it){cur=it;show2(cur)}}else $('#pgE').textContent=j.error==='not_approved'?'لازم التقرير يكون معتمد أول.':'ما انتشرت. جرّب مرة ثانية.'});
  $('#pgUnpub').addEventListener('click',async()=>{if(!cur||!await sure('تشيل الصفحة من الموقع؟ ترجع مسودة، ورسالتها اللي ما طلعت تنلغي.','شيلها'))return;
    const j=await post('content/unpublish',{id:cur.id});if(j.ok){toast('انشالت من الموقع.');const it=await getItem(cur.id);if(it){cur=it;show2(cur)}}});$('#pvX').addEventListener('click',()=>{$('#pv').hidden=true});
  document.addEventListener('keydown',(e)=>{if(e.key==='Escape'&&!$('#pv').hidden)$('#pv').hidden=true});
  // the writing guidelines, to read (the same file the checks use)
  function guide(){const g=G;if(!g)return;const b=$('#gBody');b.textContent='';
    const h=el('h2','sec');h.style.marginTop='18px';h.textContent=g.name;b.append(h);
    b.append(el('p','sub','الإصدار '+g.version+' · '+(g.status||'')+' · '+g.categories.reduce((n,c)=>n+c.rules.length,0)+' قاعدة في '+g.categories.length+' أقسام'),el('p','about',g.about||''));
    b.append(el('h2','sec','درجات القواعد'));const sv=el('div','sevs');Object.keys(g.severity||{}).forEach((k)=>{const d=el('div');d.append(el('span','sv '+k,g.severity[k].name),document.createTextNode(g.severity[k].meaning));sv.append(d)});b.append(sv);
    if(g.structure){b.append(el('h2','sec','المذكرة ثلاثة أجزاء'),el('p','about',g.structure.rule))}
    b.append(el('h2','sec','المستويات'));const lv=el('div','lvls');(g.levels||[]).forEach((l)=>{const d=el('div');d.append(el('b',null,l.name),el('p',null,l.for||''),el('p',null,(l.assumes||'')+' '+(l.allows||'')));lv.append(d)});b.append(lv);
    // search and severity filter over the rules
    const f=el('div','flt'),q=el('input');q.type='search';q.placeholder='ابحث في القواعد';q.setAttribute('aria-label','ابحث في القواعد');q.className='f';q.style.flex='1';q.style.minWidth='0';
    const sel=el('select');sel.setAttribute('aria-label','الدرجة');[['','كل الدرجات']].concat(Object.keys(g.severity||{}).map((k)=>[k,g.severity[k].name])).forEach(([v,t])=>sel.append(new Option(t,v)));
    f.style.marginTop='26px';f.append(q,sel);b.append(el('h2','sec','القواعد'),f);const list=el('div');b.append(list);
    const draw=()=>{list.textContent='';const t=q.value.trim(),s=sel.value;
      g.categories.forEach((c)=>{const rs=c.rules.filter((r)=>(!s||r.severity===s)&&(!t||(r.title+' '+r.rule+' '+r.why+' '+r.id).includes(t)));if(!rs.length)return;
        const sec=el('section','gcat'),hh=el('h3');hh.append(el('small',null,c.id),document.createTextNode(c.name));sec.append(hh);if(c.intro)sec.append(el('p',null,c.intro));
        rs.forEach((r)=>{const d=el('div','gr'),hd=el('div','hd');hd.append(el('span','id',r.id),el('h4',null,r.title),el('span','sv '+r.severity,(g.severity[r.severity]||{}).name||r.severity));d.append(hd,el('p',null,r.rule));if(r.why)d.append(el('p','why',r.why));sec.append(d)});list.append(sec)});
      if(!list.children.length)list.append(el('p','empty','ما فيه قاعدة بهذا البحث.'))};
    q.addEventListener('input',draw);sel.addEventListener('change',draw);draw()}
  const showGuide=(on)=>{['#cForm','#cRun','#cRep','#cListH','#cListS','#cList','#gOpen'].forEach((x)=>{const e=$(x);if(e){if(on){e.dataset.was=e.hidden?'1':'';e.hidden=true}else e.hidden=e.dataset.was==='1'}});$('#gBox').hidden=!on;if(on){guide();scrollTo(0,0)}};
  $('#gOpen').addEventListener('click',()=>showGuide(true));$('#gBack').addEventListener('click',()=>showGuide(false));
  const setSt=async(status)=>{if(!cur)return;const j=await post('content/status',{id:cur.id,status});if(j.ok){cur.status=status;cur.reviewed_by=me.name;show2(cur);list();toast(status==='approved'?'اعتمدته.':'رجع للكاتب.')}};
  $('#cApprove').addEventListener('click',()=>setSt('approved'));$('#cReturn').addEventListener('click',()=>setSt('returned'));
  $('#cDel').addEventListener('click',async()=>{if(!cur||!await sure('تحذف تقرير «'+cur.title+'»؟','احذف'))return;const j=await post('content/delete',{id:cur.id});if(j.ok){cur=null;$('#cRep').hidden=true;list()}});
  return{open};
'''
ADMIN_HTML = ADMIN_HTML.replace('__CONTENT_JS__', CONTENT_JS)


def cmd_serve(a):
    db_open(a.db).close()
    token = load_token(a.admin_token_file)
    srv = ThreadingHTTPServer(('127.0.0.1', a.port), make_handler(a.db, token, a.api_key_file, a.sms_key_file, getattr(a, 'smtp_file', None), getattr(a, 'wa_file', None)))
    threading.Thread(target=announce_worker, args=(a.db, getattr(a, 'wa_file', None)), daemon=True).start()   # «الإعلانات»
    threading.Thread(target=backup_daily, args=(a.db,), daemon=True).start()       # a copy a day, the 14 newest kept
    con = db_open(a.db)
    gate, sender = setting(con, 'login_gate') == 'on', sender_of(con)
    con.close()
    print(f'academy-subscribe on 127.0.0.1:{a.port}, db {a.db}, admin page {"on" if token else "off (no token)"}, '
          f'content checks {"on" if load_api_key(a.api_key_file) else "off (no API key)"}, '
          f'readers\' login {"locked" if gate else "open"} (SMS {"ready" if load_sms_key(a.sms_key_file) and sender else "not set up"})', flush=True)
    srv.serve_forever()


def cmd_backup(a):
    print('backup:', os.path.join(backup_dir(a.db), make_backup(a.db)))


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
    con.execute('DELETE FROM contact_log WHERE phone=?', (phone,))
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
    print(make_link(con, name, 'owner', 'reset' if u else 'invite', SERVER, norm_display(getattr(a, 'display', None)) if getattr(a, 'display', None) else None))
    log(con, SERVER, 'owner-link', name)


ROLE_AR = {'owner': 'مالك', 'member': 'عضو', 'writer': 'كاتب محتوى'}


def cmd_users(a):
    con = db_open(a.db)
    users, links = team(con)
    for x in users:
        print(f"  • {x['name']}{' (' + x['display'] + ')' if x.get('display') else ''} — {ROLE_AR.get(x['role'], x['role'])} (من {x['created_at']} UTC)")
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
    for name in ('serve', 'export', 'stats', 'remove', 'owner-link', 'users', 'remove-user', 'login', 'backup'):
        s = sub.add_parser(name)
        s.add_argument('--db', required=True)
        if name == 'serve':
            s.add_argument('--port', type=int, default=8740)
            s.add_argument('--admin-token-file')
            s.add_argument('--api-key-file')
            s.add_argument('--sms-key-file')
            s.add_argument('--smtp-file')
            s.add_argument('--wa-file')
        if name == 'remove':
            s.add_argument('--phone', required=True)
        if name in ('owner-link', 'remove-user'):
            s.add_argument('--name', required=True)
        if name == 'owner-link':
            s.add_argument('--display', help="the person's name as shown on the page")
        if name == 'login':
            g = s.add_mutually_exclusive_group()
            g.add_argument('--on', action='store_true')
            g.add_argument('--off', action='store_true')
            s.add_argument('--sender')
            s.add_argument('--test', metavar='05XXXXXXXX')
            s.add_argument('--sms-key-file')
    a = p.parse_args()
    {'serve': cmd_serve, 'backup': cmd_backup, 'export': cmd_export, 'stats': cmd_stats, 'remove': cmd_remove,
     'owner-link': cmd_owner_link, 'users': cmd_users, 'remove-user': cmd_remove_user, 'login': cmd_login}[a.cmd](a)
