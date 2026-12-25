#!/usr/bin/env bash
# shellcheck disable=SC2024  # temp files are written by the owner on purpose; sudo is only needed to read
# أكاديمية رمـز — تركيب مستقبِل التسجيل وصفحة الإدارة على الخادم. يسأل قبل كل تغيير، ويفحص رمز بعده.
#   bash deploy/subscribe/install.sh                      # تركيب أول مرة، أو تحديث بعد git pull
#   bash deploy/subscribe/install.sh --users              # مين يقدر يدخل صفحة الإدارة (والروابط اللي بانتظار)
#   bash deploy/subscribe/install.sh --owner-link [NAME]  # رابط لمرة وحدة لمالك: مالك جديد (اثنين بالكثير)، أو نسيت كلمة السر
#   bash deploy/subscribe/install.sh --remove-user NAME   # شيل دخول شخص، حتى المالك (مو آخر مالك)
#   bash deploy/subscribe/install.sh --api-key            # مفتاح Claude لفحص المذكرات في «المحتوى» (يُكتب مخفي، ما يطلع على الشاشة)
#   bash deploy/subscribe/install.sh --sms-key            # مفتاح تقنيات لرسائل رمز دخول القرّاء (مخفي). اسم المرسل والتجربة والقفل من صفحة الإدارة ← «الدخول»
#   bash deploy/subscribe/install.sh --smtp               # بريد الإرسال لتنبيهات صفحة الإدارة بالإيميل (الخادم والبريد، وكلمة السر مخفية)
#   bash deploy/subscribe/install.sh --whatsapp           # واتساب للأعمال (Meta) لرسائل «الإعلانات» للمسجّلين (المفتاح مخفي، ورقم الهاتف واسم القالب)
#   bash deploy/subscribe/install.sh --remove             # إيقاف المستقبِل وشيله (البيانات تبقى في /var/lib/private/academy-subscribe)
# الفريق نفسه (إضافة أعضاء، روابط كلمة سر جديدة، الشيل) من صفحة الإدارة: https://academy.ramz.net.sa/admin/ ← «الفريق».
# What it adds (and nothing else):
#   /opt/academy-subscribe/app.py                    the receiver + admin page + team accounts (Python standard library, no pip)
#   /etc/systemd/system/academy-subscribe.service    its own service: 127.0.0.1:8740 only, own user, 64 MB at most
#   /opt/academy-subscribe/vendor/, guidelines.json  pdf.js (read PDFs in the browser) and the writing guidelines, for «المحتوى»
#   /etc/academy-subscribe/anthropic-key             the Claude API key (root only; empty until --api-key)
#   /etc/academy-subscribe/sms-key                   the Taqnyat key for readers' login codes (root only; empty until --sms-key)
#   /etc/academy-subscribe/smtp                      the mailbox for the admin page's email alerts, JSON (root only; empty until --smtp)
#   /etc/academy-subscribe/whatsapp                  WhatsApp Cloud API for «الإعلانات», JSON (root only; empty until --whatsapp)
#   /etc/academy-subscribe/admin-token               a long random token (root only) that only Caddy and the receiver know
#   /etc/caddy/academy-subscribe.caddy               /api/subscribe, /api/auth/* (readers' login), /admin/ with that token, and the
#                                                    readers' lock on /memos/*/part-N (forward_auth; open until owners switch it on)
#   one line in /etc/caddy/academy.caddy             import /etc/caddy/academy-subscribe.caddy   (after a backup)
# Ramz's files and services are not touched. Caddy is reloaded (never restarted), only after `caddy validate` passes.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; NAME=academy.ramz.net.sa; PORT=8740
CF=/etc/caddy/Caddyfile; SITE=/etc/caddy/academy.caddy; SNIP=/etc/caddy/academy-subscribe.caddy
KEY=/etc/academy-subscribe/anthropic-key; SMSKEY=/etc/academy-subscribe/sms-key; SMTP=/etc/academy-subscribe/smtp; WA=/etc/academy-subscribe/whatsapp; GUIDE="$HERE/../../studio/guidelines/guidelines.json"
APP=/opt/academy-subscribe/app.py; UNIT=/etc/systemd/system/academy-subscribe.service; TOKEN=/etc/academy-subscribe/admin-token
DB=/var/lib/academy-subscribe/subscribers.db
OLD_ADMINS=/etc/academy-subscribe/admins        # before: Caddy's own password box (one «user bcrypt-hash» per line)
LINE="	import $SNIP"
# yes/no from a web terminal (Workbench): «y»، «yes»، «نعم»، أو «غ» (حرف y على لوحة عربية) = نعم · «n»، «no»، «لا» = لا.
# Hidden characters from the terminal or a paste are ignored; anything unclear is asked again, showing what came in.
answer() { python3 -c 'import re,sys; a=re.sub(r"\x1b\[[0-9;?]*[~A-Za-z]","",sys.argv[1]); o=[]; [o.pop() if c in "\b\x7f" and o else None if c in "\b\x7f" else o.append(c) for c in a]; a=re.sub(r"[^A-Za-zء-ي]","","".join(o)).lower(); print("yes" if a in ("y","yes","غ","نعم") else "no" if a in ("n","no","لا","ل") else "?")' "$1"; }
# what was really typed (stdin → stdout): terminal escape codes dropped, backspaces applied (some web terminals send them
# as characters), hidden characters (direction marks, zero-width, control) and spaces dropped.
clean() { python3 -c 'import re,sys,unicodedata as u; a=re.sub(r"\x1b\[[0-9;?]*[~A-Za-z]","",sys.stdin.buffer.read().decode("utf-8","ignore")); o=[]
for c in a:
    if c in "\b\x7f":
        if o: o.pop()
    elif u.category(c) in ("Cc","Cf") or c.isspace(): pass
    else: o.append(c)
sys.stdout.buffer.write("".join(o).encode())'; }
ask() {
  echo; echo "── $1"
  if [ -t 0 ]; then read -r -t 0.3 -n 10000 _ || true; fi   # drop anything left over from the pasted command
  local a n=0
  while :; do
    read -r -p "   موافق؟ اكتب y ثم Enter للتنفيذ، أو n للإيقاف: " a || a=""
    case "$(answer "$a")" in
      yes) return 0 ;;
      no)  echo "   وقفنا بطلبك. ما تغيّر شي بعد هذي الخطوة."; exit 0 ;;
      *)   n=$((n + 1)); [ "$n" -ge 3 ] && { echo "   ما فهمنا الإجابة — وقفنا بدون تغيير."; exit 0; }
           echo "   ما فهمنا الإجابة (وصلنا: $(printf %q "$a")). اكتب حرف y بس ثم Enter." ;;
    esac
  done
}
ask_name() {         # $1 = the question; sets NAME_IN (English letters/digits, 3–32, small letters), asks up to 3 times
  local u; NAME_IN=""
  if [ -t 0 ]; then read -r -t 0.3 -n 10000 _ || true; fi
  for _ in 1 2 3; do
    read -e -r -p "$1" u || u=""; u=$(printf %s "$u" | clean | tr '[:upper:]' '[:lower:]')
    [[ "$u" =~ ^[a-z0-9._-]{3,32}$ ]] && { NAME_IN=$u; return 0; }
    echo "   وصلنا «$u» — اسم المستخدم لازم 3–32 حرف إنجليزي أو رقم بدون مسافات (لو لوحة المفاتيح عربي، حوّلها إنجليزي)."
  done
  echo "   ما انكتب اسم مستخدم صالح — وقفنا بدون تغيير."; exit 1
}
reload_or_undo() {   # $1 = the file we just changed, $2 = its backup ("" = it did not exist): validate, reload — undo on any failure
  if ! sudo caddy validate --config "$CF" --adapter caddyfile >/dev/null 2>&1; then
    if [ -n "$2" ]; then sudo cp -a "$2" "$1"; else sudo rm -f "$1"; fi; echo "   validate فشل — رجّعنا $1 كما كان، وما سوينا reload."; exit 1; fi
  if ! sudo systemctl reload caddy; then
    if [ -n "$2" ]; then sudo cp -a "$2" "$1"; else sudo rm -f "$1"; fi; echo "   reload فشل — Caddy باقي على إعداده القديم."; exit 1; fi
  echo "   Caddy: reload تم."
}
render() {           # writes $SNIP from the template + $TOKEN; sets SNIP_BK to the backup ("" = there was none)
  local R; R=$(mktemp)
  sudo python3 -c 'import sys; print(open(sys.argv[1],encoding="utf-8").read().replace("__TOKEN__",open(sys.argv[2],encoding="utf-8").read().strip()),end="")' \
    "$HERE/academy-subscribe.caddy.tmpl" "$TOKEN" > "$R"
  SNIP_BK=""; if sudo test -f "$SNIP"; then SNIP_BK="$SNIP.bak-$(date +%Y%m%d-%H%M%S)"; sudo cp -a "$SNIP" "$SNIP_BK"; fi
  sudo install -m 640 -o root -g caddy "$R" "$SNIP"; rm -f "$R"
  # keep the 3 newest backups of our own file (root:caddy 640)
  sudo find /etc/caddy -maxdepth 1 -name 'academy-subscribe.caddy.bak-*' -printf '%T@ %p\n' | sort -rn | tail -n +4 | cut -d' ' -f2- | xargs -r sudo rm -f
}
q() { sudo python3 -c 'import sqlite3,sys; r=sqlite3.connect(sys.argv[1]).execute(sys.argv[2]).fetchone(); print(r[0] if r and r[0] is not None else "")' "$DB" "$1" 2>/dev/null || true; }
team_size() { local n; n=$(q "SELECT COUNT(*) FROM users"); echo "${n:-0}"; }
waiting_owner() { q "SELECT name FROM links WHERE role='owner' AND kind='invite' AND expires_at > datetime('now') ORDER BY created_at LIMIT 1"; }
print_link() {       # $1 = the link: shown once, on this screen only
  echo
  echo "════════ رابط الدخول (لمرة وحدة، يصلح 24 ساعة) ════════"
  echo "$1"
  echo "══════════════════════════════════════════════════════"
  echo "   انسخه وافتحه في متصفحك، واختر كلمة سرك هناك (12 حرف أو أكثر)."
  echo "   لا تصوّر هذا السطر ولا ترسله لأحد: اللي يفتحه أول يختار كلمة السر."
}

if [ "${1:-}" = --remove ]; then
  ask "شيل سطر الاستيراد من $SITE (بعد نسخة احتياطية) ثم reload، وأوقف خدمة academy-subscribe وشيلها مع ملفاتها. البيانات تبقى."
  if sudo grep -qF "import $SNIP" "$SITE"; then BK="$SITE.bak-subscribe-$(date +%Y%m%d-%H%M%S)"; sudo cp -a "$SITE" "$BK"
    T=$(mktemp); sudo grep -vF "import $SNIP" "$SITE" > "$T"; sudo install -m 644 "$T" "$SITE"; rm -f "$T"; reload_or_undo "$SITE" "$BK"; fi
  sudo systemctl disable --now academy-subscribe 2>/dev/null || true
  sudo rm -f "$UNIT" "$APP" "$SNIP" "$TOKEN" "$KEY" "$SMSKEY" "$SMTP" "$WA" "$OLD_ADMINS" /opt/academy-subscribe/guidelines.json; sudo rm -rf /opt/academy-subscribe/vendor
  sudo rmdir /opt/academy-subscribe /etc/academy-subscribe 2>/dev/null || true; sudo systemctl daemon-reload
  echo "   انشالت. البيانات باقية في /var/lib/private/academy-subscribe/ (تنحذف يدويًا إذا تبي)."
  bash "$HERE/../check-ramz.sh"; exit 0
fi

if [ "${1:-}" = --api-key ]; then
  sudo test -f "$APP" || { echo "المستقبِل مو مركّب. شغّل أول: bash deploy/subscribe/install.sh"; exit 1; }
  echo "مفتاح Claude لفحص المذكرات. انسخه من console.anthropic.com ← API Keys، والصقه هنا. ما يطلع على الشاشة."
  if [ -t 0 ]; then read -r -t 0.3 -n 10000 _ || true; fi
  read -r -s -p "   المفتاح (يبدأ بـ sk-ant-): " k || k=""; echo
  k=$(printf %s "$k" | clean)
  [[ "$k" =~ ^sk-ant-[A-Za-z0-9_-]{20,}$ ]] || { echo "   هذا مو شكل مفتاح Claude (يبدأ بـ sk-ant-). ما تغيّر شي."; exit 1; }
  ask "احفظ المفتاح في $KEY (root فقط) وأعد تشغيل خدمة academy-subscribe عشان تقراه (خدمتنا فقط)"
  sudo install -d -m 700 /etc/academy-subscribe; printf %s "$k" | sudo tee "$KEY" >/dev/null; sudo chmod 600 "$KEY"; unset k
  sudo systemctl restart academy-subscribe
  ok=""; for _ in $(seq 1 10); do ok=$(curl -s --max-time 3 http://127.0.0.1:$PORT/api/health || true); [ "$ok" = '{"ok": true}' ] && break; sleep 1; done
  [ "$ok" = '{"ok": true}' ] || { echo "   الخدمة ما ردّت. شوف: journalctl -u academy-subscribe -n 30"; exit 1; }
  if journalctl -u academy-subscribe -n 5 --no-pager 2>/dev/null | grep -q 'content checks on'; then echo "   تم: فحص المذكرات شغّال."; else echo "   الخدمة شغّالة، بس ما قرت المفتاح. شوف: journalctl -u academy-subscribe -n 10"; fi
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 https://api.anthropic.com/v1/messages || true)
  case "$code" in 000|"") echo "   تنبيه: الخادم ما وصل لـ api.anthropic.com — الفحص ما بيشتغل لين يُسمح له بالاتصال." ;; *) echo "   الخادم يوصل لـ Claude (api.anthropic.com)." ;; esac
  bash "$HERE/../check-ramz.sh"; exit 0
fi
if [ "${1:-}" = --sms-key ]; then
  sudo test -f "$APP" || { echo "المستقبِل مو مركّب. شغّل أول: bash deploy/subscribe/install.sh"; exit 1; }
  sudo grep -q 'sms-key' "$UNIT" || { echo "الخدمة ما تعرف مفتاح تقنيات للحين. شغّل أول: bash deploy/subscribe/install.sh ثم أعد هذا الأمر."; exit 1; }
  echo "مفتاح تقنيات (Bearer Token) لرسائل رمز الدخول: من حساب تقنيات ← Developers ← Application ← انسخ الـToken، والصقه هنا. ما يطلع على الشاشة."
  if [ -t 0 ]; then read -r -t 0.3 -n 10000 _ || true; fi
  read -r -s -p "   المفتاح: " k || k=""; echo
  k=$(printf %s "$k" | clean)
  [[ "$k" =~ ^[A-Za-z0-9._~+/=-]{16,200}$ ]] || { echo "   هذا مو شكل مفتاح (حروف إنجليزية وأرقام، 16 حرف أو أكثر). ما تغيّر شي."; exit 1; }
  ask "احفظ المفتاح في $SMSKEY (root فقط) وأعد تشغيل خدمة academy-subscribe عشان تقراه (خدمتنا فقط)"
  sudo install -d -m 700 /etc/academy-subscribe; printf %s "$k" | sudo tee "$SMSKEY" >/dev/null; sudo chmod 600 "$SMSKEY"; unset k
  sudo systemctl restart academy-subscribe
  ok=""; for _ in $(seq 1 10); do ok=$(curl -s --max-time 3 http://127.0.0.1:$PORT/api/health || true); [ "$ok" = '{"ok": true}' ] && break; sleep 1; done
  [ "$ok" = '{"ok": true}' ] || { echo "   الخدمة ما ردّت. شوف: journalctl -u academy-subscribe -n 30"; exit 1; }
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 https://api.taqnyat.sa/system/status || true)
  case "$code" in 200) echo "   الخادم يوصل لتقنيات (api.taqnyat.sa)." ;; *) echo "   تنبيه: الخادم ما وصل لـ api.taqnyat.sa (رد: ${code:-لا شيء}) — الرسائل ما بتنرسل لين يوصل." ;; esac
  echo "   تم. الباقي من صفحة الإدارة https://$NAME/admin/ ← «الدخول»: اسم المرسل، ثم «رسالة تجربة»، ثم «اطلب الدخول»."
  bash "$HERE/../check-ramz.sh"; exit 0
fi
if [ "${1:-}" = --smtp ]; then
  sudo test -f "$APP" || { echo "المستقبِل مو مركّب. شغّل أول: bash deploy/subscribe/install.sh"; exit 1; }
  sudo grep -q 'smtp' "$UNIT" || { echo "الخدمة ما تعرف بريد الإرسال للحين. شغّل أول: bash deploy/subscribe/install.sh ثم أعد هذا الأمر."; exit 1; }
  echo "بريد الإرسال لتنبيهات صفحة الإدارة. تحتاج: خادم البريد (SMTP)، والبريد، وكلمة سر (في Gmail أو Google Workspace: «كلمة مرور التطبيقات» App Password، مو كلمة سرك العادية)."
  echo "   Gmail / Google Workspace: smtp.gmail.com و 587 · Outlook / Microsoft 365: smtp.office365.com و 587 · Zoho: smtp.zoho.com و 465"
  if [ -t 0 ]; then read -r -t 0.3 -n 10000 _ || true; fi
  read -r -p "   خادم البريد (مثل smtp.gmail.com): " h || h=""; h=$(printf %s "$h" | clean)
  read -r -p "   المنفذ (587 أو 465) [587]: " pt || pt=""; pt=$(printf %s "$pt" | clean); pt=${pt:-587}
  read -r -p "   البريد اللي يدخل ويرسل (مثل academy@ramz.net.sa): " u || u=""; u=$(printf %s "$u" | clean)
  read -r -s -p "   كلمة السر (ما تطلع على الشاشة): " pw || pw=""; echo
  [[ "$h" =~ ^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]] && [[ "$pt" =~ ^(25|465|587|2525)$ ]] && [[ "$u" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[A-Za-z]{2,}$ ]] && [ -n "$pw" ] \
    || { echo "   ناقص أو غلط (الخادم، المنفذ، البريد، كلمة السر). ما تغيّر شي."; exit 1; }
  ask "احفظ بريد الإرسال في $SMTP (root فقط) وأعد تشغيل خدمة academy-subscribe عشان تقراه (خدمتنا فقط)"
  sudo install -d -m 700 /etc/academy-subscribe
  H="$h" PT="$pt" U="$u" PW="$pw" python3 -c 'import json,os; print(json.dumps({"host":os.environ["H"],"port":int(os.environ["PT"]),"user":os.environ["U"],"password":os.environ["PW"],"from":os.environ["U"]}))' | sudo tee "$SMTP" >/dev/null
  sudo chmod 600 "$SMTP"; unset pw
  sudo systemctl restart academy-subscribe
  ok=""; for _ in $(seq 1 10); do ok=$(curl -s --max-time 3 http://127.0.0.1:$PORT/api/health || true); [ "$ok" = '{"ok": true}' ] && break; sleep 1; done
  [ "$ok" = '{"ok": true}' ] || { echo "   الخدمة ما ردّت. شوف: journalctl -u academy-subscribe -n 30"; exit 1; }
  if timeout 8 bash -c "exec 3<>/dev/tcp/$h/$pt" 2>/dev/null; then echo "   الخادم يوصل لـ $h:$pt."; else echo "   تنبيه: الخادم ما وصل لـ $h:$pt — الإيميلات ما بتطلع لين يوصل."; fi
  echo "   تم. جرّبه من صفحة الإدارة https://$NAME/admin/ ← «النظام» ← «أرسل إيميل تجربة لي» (حط بريدك أول من «الإعدادات»)."
  bash "$HERE/../check-ramz.sh"; exit 0
fi
if [ "${1:-}" = --whatsapp ]; then
  sudo test -f "$APP" || { echo "المستقبِل مو مركّب. شغّل أول: bash deploy/subscribe/install.sh"; exit 1; }
  sudo grep -q 'whatsapp' "$UNIT" || { echo "الخدمة ما تعرف واتساب للحين. شغّل أول: bash deploy/subscribe/install.sh ثم أعد هذا الأمر."; exit 1; }
  echo "واتساب للأعمال (WhatsApp Cloud API) لرسائل «الإعلانات». من developers.facebook.com ← تطبيقك ← WhatsApp ← API Setup:"
  echo "   Phone number ID (رقم طويل)، ومفتاح دائم (System User access token)، واسم القالب اللي وافقت عليه Meta (حروف صغيرة و _)."
  if [ -t 0 ]; then read -r -t 0.3 -n 10000 _ || true; fi
  read -r -p "   Phone number ID: " pid || pid=""; pid=$(printf %s "$pid" | clean)
  read -r -p "   اسم القالب [academy_news]: " tpl || tpl=""; tpl=$(printf %s "$tpl" | clean); tpl=${tpl:-academy_news}
  read -r -p "   لغة القالب [ar]: " lg || lg=""; lg=$(printf %s "$lg" | clean); lg=${lg:-ar}
  read -r -s -p "   المفتاح (ما يطلع على الشاشة): " tk || tk=""; echo; tk=$(printf %s "$tk" | clean)
  [[ "$pid" =~ ^[0-9]{6,20}$ ]] && [[ "$tpl" =~ ^[a-z0-9_]{1,512}$ ]] && [[ "$lg" =~ ^[a-z]{2}(_[A-Z]{2})?$ ]] && [[ "$tk" =~ ^[A-Za-z0-9_-]{20,}$ ]] \
    || { echo "   ناقص أو غلط (رقم الهاتف أرقام، القالب حروف صغيرة و _، والمفتاح). ما تغيّر شي."; exit 1; }
  ask "احفظ إعدادات واتساب في $WA (root فقط) وأعد تشغيل خدمة academy-subscribe عشان تقراها (خدمتنا فقط)"
  sudo install -d -m 700 /etc/academy-subscribe
  P="$pid" T="$tpl" L="$lg" K="$tk" python3 -c 'import json,os; print(json.dumps({"phone_id":os.environ["P"],"template":os.environ["T"],"lang":os.environ["L"],"token":os.environ["K"]}))' | sudo tee "$WA" >/dev/null
  sudo chmod 600 "$WA"; unset tk
  sudo systemctl restart academy-subscribe
  ok=""; for _ in $(seq 1 10); do ok=$(curl -s --max-time 3 http://127.0.0.1:$PORT/api/health || true); [ "$ok" = '{"ok": true}' ] && break; sleep 1; done
  [ "$ok" = '{"ok": true}' ] || { echo "   الخدمة ما ردّت. شوف: journalctl -u academy-subscribe -n 30"; exit 1; }
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 https://graph.facebook.com/ || true)
  case "$code" in 000|"") echo "   تنبيه: الخادم ما وصل لـ graph.facebook.com — الرسائل ما بتطلع لين يوصل." ;; *) echo "   الخادم يوصل لواتساب (graph.facebook.com)." ;; esac
  echo "   تم. «الإعلانات» في https://$NAME/admin/ صارت ترسل."
  bash "$HERE/../check-ramz.sh"; exit 0
fi
case "${1:-}" in
  --users|--owner-link|--remove-user)
    sudo test -f "$APP" || { echo "المستقبِل مو مركّب. شغّل: bash deploy/subscribe/install.sh"; exit 1; }
    if sudo test -f "$SNIP" && sudo grep -q basicauth "$SNIP"; then echo "صفحة الإدارة على الطريقة القديمة. شغّل أول: bash deploy/subscribe/install.sh"; exit 1; fi ;;
esac
case "${1:-}" in
  --users)
    echo "اللي يقدرون يدخلون https://$NAME/admin/:"; sudo python3 "$APP" users --db "$DB"; exit 0 ;;
  --owner-link)
    if [ -n "${2:-}" ]; then NAME_IN=$(printf %s "$2" | clean | tr '[:upper:]' '[:lower:]')
    else sudo python3 "$APP" users --db "$DB"; ask_name "   اسم المستخدم للمالك (موجود = كلمة سر جديدة، جديد = المالك الثاني): "; fi
    ask "سوّ رابط لمرة وحدة (24 ساعة) لـ«$NAME_IN» كمالك: يختار فيه كلمة سره. لو عنده كلمة سر، القديمة تشتغل لين يستخدم الرابط."
    L=$(sudo python3 "$APP" owner-link --db "$DB" --name "$NAME_IN") || exit 1
    print_link "$L"; exit 0 ;;
  --remove-user)
    gone="${2:-}"; [ -n "$gone" ] || { echo "اكتب الاسم: bash deploy/subscribe/install.sh --remove-user NAME"; sudo python3 "$APP" users --db "$DB"; exit 1; }
    ask "شيل دخول «$gone» من صفحة الإدارة (يطلع من كل الأجهزة، والباقين ما يتأثرون)"
    sudo python3 "$APP" remove-user --db "$DB" --name "$gone"; exit 0 ;;
esac

# ---------- checks first (read only) ----------
{ command -v caddy >/dev/null && systemctl is-active --quiet caddy; } || { echo "Caddy مو شغّال — وقفنا."; exit 1; }
[ -f "$SITE" ] || { echo "$SITE مو موجود — الأكاديمية مو مركّبة على هذا الخادم؟ وقفنا."; exit 1; }
[ -f ~/academy-deploy/base-home-code.txt ] || { echo "خط الأساس لرمز (~/academy-deploy) مو موجود — وقفنا."; exit 1; }
getent group caddy >/dev/null || { echo "مجموعة caddy مو موجودة — وقفنا."; exit 1; }
py=$(command -v python3 || true); [ -n "$py" ] || { echo "python3 مو موجود — وقفنا."; exit 1; }
"$py" -c 'import sys,sqlite3; assert sys.version_info >= (3, 8)' || { echo "python3 قديم أو بدون sqlite3 — وقفنا."; exit 1; }
if ! systemctl is-active --quiet academy-subscribe && ss -ltn | grep -q ":$PORT "; then echo "المنفذ $PORT مستخدم من برنامج ثاني — وقفنا (ما لمسنا شي)."; exit 1; fi
# the installed academy.caddy must be the one from this repo (plus, maybe, our line) — never overwrite something we didn't write
if ! diff -q <(grep -vF "import $SNIP" "$HERE/../caddy/academy.caddy") <(sudo grep -vF "import $SNIP" "$SITE") >/dev/null; then
  echo "ملف $SITE على الخادم مختلف عن نسخة المستودع — وقفنا عشان ما نمسح شي. الفرق:"; diff <(grep -vF "import $SNIP" "$HERE/../caddy/academy.caddy") <(sudo grep -vF "import $SNIP" "$SITE") || true; exit 1
fi
echo "Caddy سليم، و$("$py" --version)، والمنفذ $PORT متاح، وملف الأكاديمية مطابق للمستودع."

# ---------- 1) the receiver ----------
if systemctl is-active --quiet academy-subscribe; then
  ask "حدّث $APP من المستودع وأعد تشغيل خدمة academy-subscribe (خدمتنا نحن فقط، مو رمز ولا Caddy)"
else
  ask "ركّب المستقبِل في $APP وخدمته academy-subscribe (127.0.0.1:$PORT فقط، مستخدم خاص بها، بياناتها في /var/lib/academy-subscribe) وشغّلها"
fi
if ! sudo test -s "$TOKEN"; then
  sudo install -d -m 700 /etc/academy-subscribe
  python3 -c 'import secrets; print(secrets.token_hex(32))' | sudo tee "$TOKEN" >/dev/null; sudo chmod 600 "$TOKEN"
  echo "   رمز داخلي جديد في $TOKEN (root فقط)."
fi
sudo install -d -m 755 /opt/academy-subscribe /opt/academy-subscribe/vendor
sudo install -m 644 "$HERE/app.py" "$APP"; sudo install -m 644 "$HERE/academy-subscribe.service" "$UNIT"
sudo install -m 644 "$HERE"/vendor/* /opt/academy-subscribe/vendor/; sudo install -m 644 "$GUIDE" /opt/academy-subscribe/guidelines.json
sudo test -f "$KEY" || { sudo install -d -m 700 /etc/academy-subscribe; sudo install -m 600 /dev/null "$KEY"; }   # empty: checks off until --api-key
sudo test -f "$SMSKEY" || sudo install -m 600 /dev/null "$SMSKEY"                                                   # empty: no login codes until --sms-key
sudo test -f "$SMTP" || sudo install -m 600 /dev/null "$SMTP"                                                       # empty: no email alerts until --smtp
sudo test -f "$WA" || sudo install -m 600 /dev/null "$WA"                                                           # empty: «الإعلانات» wait until --whatsapp
sudo systemctl daemon-reload; sudo systemctl enable academy-subscribe >/dev/null 2>&1; sudo systemctl restart academy-subscribe
ok=""; for _ in $(seq 1 10); do ok=$(curl -s --max-time 3 http://127.0.0.1:$PORT/api/health || true); [ "$ok" = '{"ok": true}' ] && break; sleep 1; done
[ "$ok" = '{"ok": true}' ] || { echo "   الخدمة ما ردّت. شوف: journalctl -u academy-subscribe -n 30"; exit 1; }
echo "   المستقبِل شغّال على 127.0.0.1:$PORT."

# ---------- 2) the admin page: sign in on the page itself; the first owner gets a one-time link ----------
LINK=""
if [ "$(team_size)" = 0 ]; then
  OWNER=$(waiting_owner)
  if [ -n "$OWNER" ]; then
    ask "ما أحد دخل صفحة الإدارة للحين. نسوي رابط جديد لـ«$OWNER» (القديم يبطل)."
  elif OWNER=$(sudo awk 'NR==1 && NF==2 {print $1}' "$OLD_ADMINS" 2>/dev/null) && [ -n "$OWNER" ]; then
    ask "صفحة الإدارة بتصير بدخول من الصفحة نفسها (كل شخص باسمه، والمالكين يضيفون الفريق منها). بنسوي لك رابط لمرة وحدة باسم المستخدم «$OWNER» تختار فيه كلمة سرك في المتصفح، ونشيل نافذة كلمة السر القديمة من Caddy."
  else
    ask "جهّز صفحة الإدارة https://$NAME/admin/ — تختار الحين اسم المستخدم حقك، وبعدين يطلع لك رابط لمرة وحدة تختار فيه كلمة سرك في المتصفح."
    ask_name "   اسم المستخدم لك (حروف إنجليزية وأرقام، مثلًا mahdi): "; OWNER=$NAME_IN
  fi
  LINK=$(sudo python3 "$APP" owner-link --db "$DB" --name "$OWNER")
else
  ask "حدّث إعداد Caddy للأكاديمية: صفحة الإدارة ودخول القرّاء (الحسابات تبقى نفسها، والمذكرات تبقى مفتوحة لين تشغّل القفل من صفحة الإدارة ← «الدخول»)"
fi
render

# ---------- 3) Caddy: one import line in the academy's file ----------
if sudo grep -qF "import $SNIP" "$SITE"; then
  echo "   $SITE فيه سطر الاستيراد من قبل."; reload_or_undo "$SNIP" "$SNIP_BK"
else
  ask "انسخ $SITE احتياطيًا، وأضف له سطر واحد: «import $SNIP»، ثم caddy validate، وإذا نجح: reload (مو restart). رمز ما يتأثر."
  BK="$SITE.bak-subscribe-$(date +%Y%m%d-%H%M%S)"; sudo cp -a "$SITE" "$BK"
  T=$(mktemp); sudo awk -v line="$LINE" '{print} /^\tencode gzip$/ && !done {print line; done=1}' "$SITE" > "$T"
  grep -qF "import $SNIP" "$T" || { rm -f "$T"; echo "   ما لقينا مكان السطر في الملف — وقفنا."; exit 1; }
  sudo install -m 644 "$T" "$SITE"; rm -f "$T"; reload_or_undo "$SITE" "$BK"
fi
# the old password box is gone: drop its list and the backups that still hold its password hashes
sudo rm -f "$OLD_ADMINS"
{ sudo find /etc/caddy -maxdepth 1 -name 'academy-subscribe.caddy.bak-*' -exec grep -l basicauth {} + 2>/dev/null || true; } | xargs -r sudo rm -f

# ---------- 4) check from outside: the form's address answers, the admin data needs a sign-in, Ramz unchanged ----------
h=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 https://$NAME/api/health || true)
a=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 https://$NAME/api/admin/list || true)
echo "   https://$NAME/api/health → $h (المطلوب 200) · بيانات الإدارة بدون دخول → $a (المطلوب 401)"
rc=0; bash "$HERE/../check-ramz.sh" || rc=1
[ $rc = 0 ] && { echo; echo "تم. صفحة الإدارة: https://$NAME/admin/ — والفريق يتضاف من الصفحة نفسها («الفريق»)."; }
if [ -n "$LINK" ]; then print_link "$LINK"; fi       # always shown: the switch is done either way
exit $rc
