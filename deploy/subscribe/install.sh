#!/usr/bin/env bash
# shellcheck disable=SC2024  # temp files are written by the owner on purpose; sudo is only needed to read
# أكاديمية رمـز — تركيب مستقبِل التسجيل وصفحة الإدارة على الخادم. يسأل قبل كل تغيير، ويفحص رمز بعده.
#   bash deploy/subscribe/install.sh                    # تركيب أول مرة، أو تحديث بعد git pull
#   bash deploy/subscribe/install.sh --users            # مين يقدر يدخل صفحة الإدارة
#   bash deploy/subscribe/install.sh --add-user         # أضف شخص: اسم مستخدم وكلمة سر خاصة فيه
#   bash deploy/subscribe/install.sh --remove-user NAME # شيل دخول شخص (الباقين ما يتأثرون)
#   bash deploy/subscribe/install.sh --password         # غيّر كلمة سر أي مستخدم
#   bash deploy/subscribe/install.sh --rename-user      # غيّر اسم مستخدم (كلمة سره تبقى نفسها)
#   bash deploy/subscribe/install.sh --remove           # إيقاف المستقبِل وشيله (البيانات تبقى في /var/lib/private/academy-subscribe)
# What it adds (and nothing else):
#   /opt/academy-subscribe/app.py                    the receiver + admin page (Python standard library, no pip)
#   /etc/systemd/system/academy-subscribe.service    its own service: 127.0.0.1:8740 only, own user, 64 MB at most
#   /etc/academy-subscribe/admin-token               a long random token (root only) that only Caddy and the receiver know
#   /etc/academy-subscribe/admins                    who may open /admin/: one «user bcrypt-hash» per line (root only)
#   /etc/caddy/academy-subscribe.caddy               /api/subscribe + the password-protected /admin/, written from the template
#   one line in /etc/caddy/academy.caddy             import /etc/caddy/academy-subscribe.caddy   (after a backup)
# Ramz's files and services are not touched. Caddy is reloaded (never restarted), only after `caddy validate` passes.
set -euo pipefail
T=""; trap 'rm -f "$T"' EXIT     # temp files can hold a password hash: never leave one behind
HERE="$(cd "$(dirname "$0")" && pwd)"; NAME=academy.ramz.net.sa; PORT=8740
CF=/etc/caddy/Caddyfile; SITE=/etc/caddy/academy.caddy; SNIP=/etc/caddy/academy-subscribe.caddy
APP=/opt/academy-subscribe/app.py; UNIT=/etc/systemd/system/academy-subscribe.service; TOKEN=/etc/academy-subscribe/admin-token
ADMINS=/etc/academy-subscribe/admins
LINE="	import $SNIP"
# yes/no from a web terminal (Workbench): «y»، «yes»، «نعم»، أو «غ» (حرف y على لوحة عربية) = نعم · «n»، «no»، «لا» = لا.
# Hidden characters from the terminal or a paste are ignored; anything unclear is asked again, showing what came in.
answer() { python3 -c 'import re,sys; a=re.sub(r"\x1b\[[0-9;?]*[~A-Za-z]","",sys.argv[1]); o=[]; [o.pop() if c in "\b\x7f" and o else None if c in "\b\x7f" else o.append(c) for c in a]; a=re.sub(r"[^A-Za-z\u0621-\u064a]","","".join(o)).lower(); print("yes" if a in ("y","yes","غ","نعم") else "no" if a in ("n","no","لا","ل") else "?")' "$1"; }
# what was really typed (stdin → stdout): terminal escape codes dropped, backspaces applied (some web terminals send them
# as characters), hidden characters (direction marks, zero-width, control) dropped. $1 = name: spaces dropped too.
clean() { python3 -c 'import re,sys,unicodedata as u; a=re.sub(r"\x1b\[[0-9;?]*[~A-Za-z]","",sys.stdin.buffer.read().decode("utf-8","ignore")); o=[]
for c in a:
    if c in "\b\x7f":
        if o: o.pop()
    elif u.category(c) in ("Cc","Cf") or (sys.argv[1]=="name" and c.isspace()): pass
    else: o.append(c)
sys.stdout.buffer.write("".join(o).encode())' "$1"; }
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
reload_or_undo() {   # $1 = the file we just changed, $2 = its backup ("" = it did not exist): validate, reload — undo on any failure
  if ! sudo caddy validate --config "$CF" --adapter caddyfile >/dev/null 2>&1; then
    if [ -n "$2" ]; then sudo cp -a "$2" "$1"; else sudo rm -f "$1"; fi; echo "   validate فشل — رجّعنا $1 كما كان، وما سوينا reload."; exit 1; fi
  if ! sudo systemctl reload caddy; then
    if [ -n "$2" ]; then sudo cp -a "$2" "$1"; else sudo rm -f "$1"; fi; echo "   reload فشل — Caddy باقي على إعداده القديم."; exit 1; fi
  echo "   Caddy: reload تم."
}
users_init() {       # the first run after the multi-user update takes the existing user from the Caddy file
  sudo test -s "$ADMINS" && return 0
  sudo test -f "$SNIP" || return 0
  sudo awk '/basicauth/{f=1;next} f&&/^}/{f=0} f&&NF==2{print $1, $2}' "$SNIP" | sudo tee "$ADMINS" >/dev/null; sudo chmod 600 "$ADMINS"
}
users() { if sudo test -s "$ADMINS"; then sudo awk '{print $1}' "$ADMINS"; fi; }
ask_name() {         # $1 = the question; sets NAME_IN (English letters/digits, 3–32), asks up to 3 times
  local u; NAME_IN=""
  if [ -t 0 ]; then read -r -t 0.3 -n 10000 _ || true; fi   # drop anything left over from the pasted command
  for _ in 1 2 3; do
    read -e -r -p "$1" u || u=""; u=$(printf %s "$u" | clean name)
    [[ "$u" =~ ^[A-Za-z0-9._-]{3,32}$ ]] && { NAME_IN=$u; return 0; }
    echo "   وصلنا «$u» — اسم المستخدم لازم 3–32 حرف إنجليزي أو رقم بدون مسافات (لو لوحة المفاتيح عربي، حوّلها إنجليزي)."
  done
  echo "   ما انكتب اسم مستخدم صالح — وقفنا بدون تغيير."; exit 1
}
ask_hash() {         # sets HASH_IN: the password typed twice (hidden), hashed (bcrypt) by Caddy itself; never on a command line
  local p1 p2
  echo "   اكتب كلمة السر مرتين (ما تظهر وأنت تكتب): 12 حرف أو أكثر، حروف إنجليزية وأرقام."
  for _ in 1 2 3; do
    read -r -s -p "   كلمة السر: " p1 || p1=""; echo; p1=$(printf %s "$p1" | clean pass)
    read -r -s -p "   مرة ثانية: " p2 || p2=""; echo; p2=$(printf %s "$p2" | clean pass)
    if [ "${#p1}" -lt 12 ]; then echo "   كلمة السر لازم 12 حرف أو أكثر (وصل ${#p1}) — نعيد."
    elif [ "$p1" != "$p2" ]; then echo "   المرتين مو نفس الشي — نعيد."
    else
      HASH_IN=$(printf '%s\n' "$p1" | caddy hash-password 2>/dev/null) || HASH_IN=""
      [[ "$HASH_IN" == \$2* ]] || { echo "   ما قدرنا نجهّز كلمة السر — وقفنا بدون تغيير."; exit 1; }
      return 0
    fi
  done
  echo "   ما انكتبت كلمة السر — وقفنا بدون تغيير."; exit 1
}
render() {           # $1 = a users file: writes $SNIP from the template + $1 + $TOKEN; sets SNIP_BK to the backup ("" = there was none)
  local R; R=$(mktemp)
  sudo python3 - "$HERE/academy-subscribe.caddy.tmpl" "$1" "$TOKEN" > "$R" <<'PY'
import sys
t, admins, tok = sys.argv[1:]
users = [l.split() for l in open(admins, encoding='utf-8') if len(l.split()) == 2]
assert users, 'no admin users'
print(open(t, encoding='utf-8').read().replace('__USERS__', '\n'.join(f'\t{u} {h}' for u, h in users))
      .replace('__TOKEN__', open(tok, encoding='utf-8').read().strip()), end='')
PY
  SNIP_BK=""; if sudo test -f "$SNIP"; then SNIP_BK="$SNIP.bak-$(date +%Y%m%d-%H%M%S)"; sudo cp -a "$SNIP" "$SNIP_BK"; fi
  sudo install -m 640 -o root -g caddy "$R" "$SNIP"; rm -f "$R"
  # keep the 3 newest backups of our own file (they hold the same hashes and token, root:caddy 640)
  sudo find /etc/caddy -maxdepth 1 -name 'academy-subscribe.caddy.bak-*' -printf '%T@ %p\n' | sort -rn | tail -n +4 | cut -d' ' -f2- | xargs -r sudo rm -f
}
apply_users() {      # $1 = the new users list (temp file): write the Caddy file from it, validate, reload — only then keep it as $ADMINS
  render "$1"; reload_or_undo "$SNIP" "$SNIP_BK"
  sudo install -m 600 -o root -g root "$1" "$ADMINS"; rm -f "$1"
  echo "   اللي يقدرون يدخلون https://$NAME/admin/ الحين: $(users | tr '\n' ' ')"
}

if [ "${1:-}" = --remove ]; then
  ask "شيل سطر الاستيراد من $SITE (بعد نسخة احتياطية) ثم reload، وأوقف خدمة academy-subscribe وشيلها مع ملفاتها. البيانات تبقى."
  if sudo grep -qF "import $SNIP" "$SITE"; then BK="$SITE.bak-subscribe-$(date +%Y%m%d-%H%M%S)"; sudo cp -a "$SITE" "$BK"
    T=$(mktemp); sudo grep -vF "import $SNIP" "$SITE" > "$T"; sudo install -m 644 "$T" "$SITE"; rm -f "$T"; reload_or_undo "$SITE" "$BK"; fi
  sudo systemctl disable --now academy-subscribe 2>/dev/null || true
  sudo rm -f "$UNIT" "$APP" "$SNIP" "$TOKEN" "$ADMINS"; sudo rmdir /opt/academy-subscribe /etc/academy-subscribe 2>/dev/null || true; sudo systemctl daemon-reload
  echo "   انشالت. البيانات باقية في /var/lib/private/academy-subscribe/ (تنحذف يدويًا إذا تبي)."
  bash "$HERE/../check-ramz.sh"; exit 0
fi

case "${1:-}" in
  --users|--add-user|--remove-user|--password|--rename-user)
    { sudo test -f "$SNIP" && sudo test -f "$TOKEN"; } || { echo "صفحة الإدارة مو مركّبة. شغّل: bash deploy/subscribe/install.sh"; exit 1; }
    users_init ;;
esac
case "${1:-}" in
  --users)
    echo "اللي يقدرون يدخلون https://$NAME/admin/:"; users | sed 's/^/  • /'; exit 0 ;;
  --add-user)
    echo "المستخدمين الحاليين: $(users | tr '\n' ' ')"
    ask_name "   اسم المستخدم للشخص الجديد (حروف إنجليزية وأرقام): "
    users | grep -qxF "$NAME_IN" && { echo "   «$NAME_IN» موجود من قبل. لتغيير كلمة سره: bash deploy/subscribe/install.sh --password"; exit 1; }
    ask "أضف «$NAME_IN» لصفحة الإدارة (كلمة سر خاصة فيه، والباقين ما يتأثرون)، ثم validate وreload"
    ask_hash; T=$(mktemp); { sudo cat "$ADMINS"; echo "$NAME_IN $HASH_IN"; } > "$T"
    apply_users "$T"; echo "تم. أعطِ «$NAME_IN» الرابط واسم المستخدم وكلمة السر (كلمة السر يفضّل تنقال له شفهيًا، مو في رسالة)."; exit 0 ;;
  --remove-user)
    gone="${2:-}"; [ -n "$gone" ] || { echo "اكتب الاسم: bash deploy/subscribe/install.sh --remove-user NAME   (الأسماء: $(users | tr '\n' ' '))"; exit 1; }
    users | grep -qxF "$gone" || { echo "«$gone» مو موجود. الأسماء: $(users | tr '\n' ' ')"; exit 1; }
    [ "$(users | wc -l)" -gt 1 ] || { echo "«$gone» هو المستخدم الوحيد — ما نشيله وإلا تنقفل الصفحة على الكل. أضف غيره أول."; exit 1; }
    ask "شيل دخول «$gone» من صفحة الإدارة (الباقين ما يتأثرون)، ثم validate وreload"
    T=$(mktemp); sudo awk -v u="$gone" '$1 != u' "$ADMINS" > "$T"
    apply_users "$T"; echo "تم. «$gone» ما يقدر يدخل بعد الحين."; exit 0 ;;
  --password)
    echo "المستخدمين: $(users | tr '\n' ' ')"
    ask_name "   اسم المستخدم اللي تبي تغيّر كلمة سره: "
    users | grep -qxF "$NAME_IN" || { echo "   «$NAME_IN» مو موجود."; exit 1; }
    ask "غيّر كلمة سر «$NAME_IN» (الباقين ما يتأثرون)، ثم validate وreload"
    ask_hash; T=$(mktemp); sudo awk -v u="$NAME_IN" -v h="$HASH_IN" '$1 == u {print u, h; next} {print}' "$ADMINS" > "$T"
    apply_users "$T"; echo "تم. «$NAME_IN» يدخل بكلمة السر الجديدة."; exit 0 ;;
  --rename-user)
    if [ "$(users | wc -l)" -eq 1 ]; then old=$(users); echo "اسم المستخدم الحالي: $old"
    else echo "المستخدمين: $(users | tr '\n' ' ')"; ask_name "   اسم المستخدم اللي تبي تغيّره: "; old=$NAME_IN; fi
    users | grep -qxF "$old" || { echo "   «$old» مو موجود."; exit 1; }
    ask_name "   الاسم الجديد (حروف إنجليزية وأرقام): "
    [ "$NAME_IN" != "$old" ] || { echo "   نفس الاسم — ما تغيّر شي."; exit 0; }
    users | grep -qxF "$NAME_IN" && { echo "   «$NAME_IN» موجود من قبل — اختر اسم ثاني."; exit 1; }
    ask "غيّر اسم المستخدم «$old» إلى «$NAME_IN» (كلمة السر نفسها، والباقين ما يتأثرون)، ثم validate وreload"
    T=$(mktemp); sudo awk -v o="$old" -v n="$NAME_IN" '$1 == o {print n, $2; next} {print}' "$ADMINS" > "$T"
    apply_users "$T"; echo "تم. ادخل الحين باسم «$NAME_IN» وبنفس كلمة السر (إذا المتصفح يطلب الدخول مرة ثانية، هذا طبيعي)."; exit 0 ;;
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
sudo install -d -m 755 /opt/academy-subscribe
sudo install -m 644 "$HERE/app.py" "$APP"; sudo install -m 644 "$HERE/academy-subscribe.service" "$UNIT"
sudo systemctl daemon-reload; sudo systemctl enable academy-subscribe >/dev/null 2>&1; sudo systemctl restart academy-subscribe
ok=""; for _ in $(seq 1 10); do ok=$(curl -s --max-time 3 http://127.0.0.1:$PORT/api/health || true); [ "$ok" = '{"ok": true}' ] && break; sleep 1; done
[ "$ok" = '{"ok": true}' ] || { echo "   الخدمة ما ردّت. شوف: journalctl -u academy-subscribe -n 30"; exit 1; }
echo "   المستقبِل شغّال على 127.0.0.1:$PORT."

# ---------- 2) the admin page: who may open it ----------
users_init
if [ -z "$(users)" ]; then
  ask "جهّز صفحة الإدارة https://$NAME/admin/ — تختار الحين اسم مستخدم وكلمة سر (تنحفظ مشفّرة على الخادم، ما تدخل GitHub). تقدر تضيف أشخاص بعدين."
  ask_name "   اسم المستخدم لصفحة الإدارة (حروف إنجليزية وأرقام، مثلًا ramz): "; ask_hash
  T=$(mktemp); echo "$NAME_IN $HASH_IN" > "$T"; sudo install -m 600 -o root -g root "$T" "$ADMINS"; rm -f "$T"
else
  ask "حدّث إعداد صفحة الإدارة في Caddy (نفس المستخدمين وكلمات السر: $(users | tr '\n' ' '))"
fi
render "$ADMINS"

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

# ---------- 4) check from outside: the form's address answers, the admin page asks for a password, Ramz unchanged ----------
h=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 https://$NAME/api/health || true)
a=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 https://$NAME/admin/ || true)
echo "   https://$NAME/api/health → $h (المطلوب 200) · https://$NAME/admin/ بدون كلمة سر → $a (المطلوب 401)"
bash "$HERE/../check-ramz.sh" || exit 1
echo; echo "تم. صفحة الإدارة: https://$NAME/admin/ — لإضافة شخص: bash deploy/subscribe/install.sh --add-user"
