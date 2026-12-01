#!/usr/bin/env python3
"""أكاديمية رمـز — تسجيل الراغبين في رسائل المذكرات وأجزائها والدورات التدريبية.

A tiny receiver for the site's signup form. Python standard library only (no pip), listens on 127.0.0.1 only;
Caddy forwards https://academy.ramz.net.sa/api/subscribe to it. Registrations stay on this server, in SQLite.

  python3 app.py serve  --db /var/lib/academy-subscribe/subscribers.db [--port 8740]
  python3 app.py export --db ... > subscribers.csv     # Excel-ready CSV (UTF-8 with BOM)
  python3 app.py stats  --db ...                      # counts, no personal data
  python3 app.py remove --db ... --phone 05XXXXXXXX    # someone asked to stop: delete them

Stored per person: name, phone (normalised, e.g. +966501234567), interests, the consent text version, the page they
signed up on, and the time. No IP address is stored (it is only held in memory, briefly, to slow down abuse).
"""
import argparse, csv, io, json, re, sqlite3, sys, threading, time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONSENT_VERSION = '2026-12-01'
INTERESTS = {'memos': 'المذكرات الجديدة', 'parts': 'أجزاء المذكرات القادمة', 'courses': 'الدورات التدريبية'}
MAX_BODY = 4096
RATE = (10, 600)           # at most 10 tries per address in 10 minutes
MIN_FILL_SECONDS = 2.5     # a person takes longer than this to fill the form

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
    con.commit()
    return con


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


def make_handler(db_path):
    limiter, lock = Limiter(), threading.Lock()

    class H(BaseHTTPRequestHandler):
        server_version = 'academy-subscribe'
        sys_version = ''

        def log_message(self, fmt, *args):      # no access log: it would hold addresses
            pass

        def reply(self, code, body):
            data = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == '/api/health':
                return self.reply(200, {'ok': True})
            self.reply(404, {'ok': False})

        def do_POST(self):
            if self.path != '/api/subscribe':
                return self.reply(404, {'ok': False})
            if not self.headers.get('Content-Type', '').startswith('application/json'):
                return self.reply(415, {'ok': False, 'error': 'bad_request'})
            # only the site itself may post (the form's own origin)
            origin = self.headers.get('Origin', '')
            if origin and origin not in ('https://academy.ramz.net.sa', 'http://localhost', 'http://127.0.0.1') and not re.match(r'http://(localhost|127\.0\.0\.1):\d+$', origin):
                return self.reply(403, {'ok': False, 'error': 'bad_request'})
            ip = (self.headers.get('X-Forwarded-For') or self.client_address[0]).split(',')[0].strip()
            if not limiter.allow(ip):
                return self.reply(429, {'ok': False, 'error': 'too_many'})
            try:
                size = int(self.headers.get('Content-Length') or 0)
                if size <= 0 or size > MAX_BODY:
                    raise ValueError
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise ValueError
            except Exception:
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
            interests = [i for i in (body.get('interests') or []) if i in INTERESTS] if isinstance(body.get('interests'), list) else []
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


def cmd_serve(a):
    db_open(a.db).close()
    srv = ThreadingHTTPServer(('127.0.0.1', a.port), make_handler(a.db))
    print(f'academy-subscribe on 127.0.0.1:{a.port}, db {a.db}', flush=True)
    srv.serve_forever()


def safe(v):   # a cell that starts like a formula is shown as text in Excel
    v = str(v)
    return "'" + v if v[:1] in ('=', '+', '-', '@') else v


def cmd_export(a):
    con = db_open(a.db)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(['الاسم', 'الجوال', 'واتساب', 'الاهتمامات', 'صفحة التسجيل', 'تاريخ التسجيل (UTC)', 'آخر تحديث (UTC)', 'نسخة الموافقة'])
    for phone, name, ints, ver, src, c, u in con.execute('SELECT phone,name,interests,consent_version,source,created_at,updated_at FROM subscribers ORDER BY created_at'):
        # the phone as text (="...") so Excel keeps the + and every digit; the number is normalised, so this is safe
        w.writerow([safe(name), f'="{phone}"', 'https://wa.me/' + phone.lstrip('+'), '، '.join(INTERESTS.get(i, i) for i in ints.split(',') if i), safe(src), c, u, ver])
    sys.stdout.buffer.write(('﻿' + out.getvalue()).encode('utf-8'))


def cmd_stats(a):
    con = db_open(a.db)
    total = con.execute('SELECT COUNT(*) FROM subscribers').fetchone()[0]
    week = con.execute("SELECT COUNT(*) FROM subscribers WHERE created_at >= datetime('now','-7 days')").fetchone()[0]
    print(f'المسجّلين: {total} (آخر 7 أيام: {week})')
    for k, label in INTERESTS.items():
        n = con.execute("SELECT COUNT(*) FROM subscribers WHERE ','||interests||',' LIKE ?", (f'%,{k},%',)).fetchone()[0]
        print(f'  {label}: {n}')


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
        if name == 'remove':
            s.add_argument('--phone', required=True)
    a = p.parse_args()
    {'serve': cmd_serve, 'export': cmd_export, 'stats': cmd_stats, 'remove': cmd_remove}[a.cmd](a)
