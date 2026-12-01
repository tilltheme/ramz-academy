#!/usr/bin/env bash
# shellcheck disable=SC2024  # temp files are written by the owner on purpose; sudo is only needed to read
# أكاديمية رمـز — تركيب مستقبِل التسجيل وصفحة الإدارة على الخادم. يسأل قبل كل تغيير، ويفحص رمز بعده.
#   bash deploy/subscribe/install.sh              # تركيب أول مرة، أو تحديث بعد git pull
#   bash deploy/subscribe/install.sh --password   # تغيير اسم المستخدم وكلمة سر صفحة الإدارة
#   bash deploy/subscribe/install.sh --remove     # إيقافه وشيله (البيانات تبقى في /var/lib/private/academy-subscribe)
# What it adds (and nothing else):
#   /opt/academy-subscribe/app.py                    the receiver + admin page (Python standard library, no pip)
#   /etc/systemd/system/academy-subscribe.service    its own service: 127.0.0.1:8740 only, own user, 64 MB at most
#   /etc/academy-subscribe/admin-token               a long random token (root only) that only Caddy and the receiver know
#   /etc/caddy/academy-subscribe.caddy               /api/subscribe + the password-protected /admin/ (your password, hashed)
#   one line in /etc/caddy/academy.caddy             import /etc/caddy/academy-subscribe.caddy   (after a backup)
# Ramz's files and services are not touched. Caddy is reloaded (never restarted), only after `caddy validate` passes.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; NAME=academy.ramz.net.sa; PORT=8740
CF=/etc/caddy/Caddyfile; SITE=/etc/caddy/academy.caddy; SNIP=/etc/caddy/academy-subscribe.caddy
APP=/opt/academy-subscribe/app.py; UNIT=/etc/systemd/system/academy-subscribe.service; TOKEN=/etc/academy-subscribe/admin-token
LINE="	import $SNIP"
# yes/no from a web terminal (Workbench): «y»، «yes»، «نعم»، أو «غ» (حرف y على لوحة عربية) = نعم · «n»، «no»، «لا» = لا.
# Hidden characters from the terminal or a paste are ignored; anything unclear is asked again, showing what came in.
answer() { python3 -c 'import re,sys; a=re.sub(r"\x1b\[[0-9;]*[~A-Za-z]","",sys.argv[1]); a=re.sub(r"[^A-Za-z\u0621-\u064a]","",a).lower(); print("yes" if a in ("y","yes","غ","نعم") else "no" if a in ("n","no","لا","ل") else "?")' "$1"; }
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
write_snippet() {    # asks the owner for a user name and a password (typed twice, hidden), writes $SNIP from the template
  local user hash
  for _ in 1 2 3; do
    read -r -p "   اسم المستخدم لصفحة الإدارة (حروف إنجليزية وأرقام، مثلًا ramz): " user || user=""; user=$(printf %s "$user" | tr -d "\r[:space:]")
    [[ "$user" =~ ^[A-Za-z0-9._-]{3,32}$ ]] && break
    echo "   اسم المستخدم لازم 3–32 حرف إنجليزي أو رقم (لو لوحة المفاتيح عربي، حوّلها إنجليزي)."; user=""
  done
  [ -n "$user" ] || { echo "   ما انكتب اسم مستخدم صالح — وقفنا بدون تغيير على Caddy."; exit 1; }
  echo "   الحين اكتب كلمة السر مرتين (ما تظهر وأنت تكتب). خلها 12 حرف أو أكثر."
  hash=$(caddy hash-password) || { echo "   ما انكتبت كلمة السر — وقفنا."; exit 1; }
  [[ "$hash" == \$2* ]] || { echo "   ما قدرنا نجهّز كلمة السر — وقفنا."; exit 1; }
  local T; T=$(mktemp)
  python3 - "$HERE/academy-subscribe.caddy.tmpl" "$user" "$hash" "$(sudo cat "$TOKEN")" > "$T" <<'PY'
import sys
t, user, h, tok = sys.argv[1:]
print(open(t, encoding='utf-8').read().replace('__USER__', user).replace('__HASH__', h).replace('__TOKEN__', tok), end='')
PY
  sudo install -m 640 -o root -g caddy "$T" "$SNIP.new"; rm -f "$T"
  echo "   صفحة الإدارة: https://$NAME/admin/ — المستخدم: $user"
}

if [ "${1:-}" = --remove ]; then
  ask "شيل سطر الاستيراد من $SITE (بعد نسخة احتياطية) ثم reload، وأوقف خدمة academy-subscribe وشيلها مع ملفاتها. البيانات تبقى."
  if sudo grep -qF "import $SNIP" "$SITE"; then BK="$SITE.bak-subscribe-$(date +%Y%m%d-%H%M%S)"; sudo cp -a "$SITE" "$BK"
    T=$(mktemp); sudo grep -vF "import $SNIP" "$SITE" > "$T"; sudo install -m 644 "$T" "$SITE"; rm -f "$T"; reload_or_undo "$SITE" "$BK"; fi
  sudo systemctl disable --now academy-subscribe 2>/dev/null || true
  sudo rm -f "$UNIT" "$APP" "$SNIP" "$TOKEN"; sudo rmdir /opt/academy-subscribe /etc/academy-subscribe 2>/dev/null || true; sudo systemctl daemon-reload
  echo "   انشالت. البيانات باقية في /var/lib/private/academy-subscribe/ (تنحذف يدويًا إذا تبي)."
  bash "$HERE/../check-ramz.sh"; exit 0
fi

if [ "${1:-}" = --password ]; then
  [ -f "$SNIP" ] && [ -f "$TOKEN" ] || { echo "صفحة الإدارة مو مركّبة. شغّل: bash deploy/subscribe/install.sh"; exit 1; }
  ask "غيّر اسم المستخدم وكلمة سر صفحة الإدارة (نسخة احتياطية من $SNIP، ثم validate وreload)"
  BK="$SNIP.bak-$(date +%Y%m%d-%H%M%S)"; sudo cp -a "$SNIP" "$BK"
  write_snippet; sudo mv -f "$SNIP.new" "$SNIP"; reload_or_undo "$SNIP" "$BK"; sudo rm -f "$BK"
  echo "تم. ادخل بكلمة السر الجديدة."; exit 0
fi

# ---------- checks first (read only) ----------
command -v caddy >/dev/null && systemctl is-active --quiet caddy || { echo "Caddy مو شغّال — وقفنا."; exit 1; }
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

# ---------- 2) the admin page's password ----------
if [ ! -f "$SNIP" ]; then
  ask "جهّز صفحة الإدارة https://$NAME/admin/ — تختار الحين اسم مستخدم وكلمة سر (تنحفظ مشفّرة في $SNIP، ما تدخل GitHub)"
  write_snippet; sudo mv -f "$SNIP.new" "$SNIP"
else
  echo "   صفحة الإدارة مجهّزة من قبل (تغيير كلمة السر: bash deploy/subscribe/install.sh --password)."
fi

# ---------- 3) Caddy: one import line in the academy's file ----------
if sudo grep -qF "import $SNIP" "$SITE"; then
  echo "   $SITE فيه سطر الاستيراد من قبل."; sudo caddy validate --config "$CF" --adapter caddyfile >/dev/null 2>&1 && sudo systemctl reload caddy && echo "   Caddy: reload تم."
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
echo; echo "تم. صفحة الإدارة: https://$NAME/admin/ — وأوامر الخادم: bash deploy/subscribe/admin.sh stats | export | remove 05XXXXXXXX"
