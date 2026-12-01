#!/usr/bin/env bash
# أكاديمية رمـز — تركيب مستقبِل التسجيل (الاسم والجوال) على الخادم. يسأل قبل كل تغيير، ويفحص رمز بعده.
#   bash deploy/subscribe/install.sh            # تركيب أول مرة، أو تحديث بعد git pull
#   bash deploy/subscribe/install.sh --remove   # إيقافه وشيله (البيانات تبقى في /var/lib/private/academy-subscribe)
# What it adds (and nothing else):
#   /opt/academy-subscribe/app.py                      the receiver (Python standard library, no pip)
#   /etc/systemd/system/academy-subscribe.service      its own service: 127.0.0.1:8740 only, own user, 64 MB at most
#   one line in /etc/caddy/academy.caddy               reverse_proxy /api/* 127.0.0.1:8740   (after a backup)
# Ramz's files and services are not touched. Caddy is reloaded (never restarted), only after `caddy validate` passes.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; NAME=academy.ramz.net.sa; PORT=8740
SITE=/etc/caddy/academy.caddy; CF=/etc/caddy/Caddyfile; APP=/opt/academy-subscribe/app.py; UNIT=/etc/systemd/system/academy-subscribe.service
LINE="	reverse_proxy /api/* 127.0.0.1:$PORT"
ask() { echo; echo "── $1"; read -r -p "   موافق؟ اكتب y للتنفيذ، أي شي ثاني يوقف: " a; a=$(printf %s "$a" | tr -d "\r[:space:]" | tr A-Z a-z); { [ "$a" = y ] || [ "$a" = yes ]; } || { echo "   وقفنا بطلبك. ما تغيّر شي بعد هذي الخطوة."; exit 0; }; }
caddy_swap() {   # $1 = new content file for academy.caddy: backup, install, validate, reload — undo on any failure
  local BK="$SITE.bak-subscribe-$(date +%Y%m%d-%H%M%S)"
  sudo cp -a "$SITE" "$BK"; sudo install -m 644 "$1" "$SITE"
  if ! sudo caddy validate --config "$CF" --adapter caddyfile >/dev/null 2>&1; then sudo cp -a "$BK" "$SITE"; echo "   validate فشل — رجّعنا ملف الأكاديمية كما كان، وما سوينا reload."; exit 1; fi
  if ! sudo systemctl reload caddy; then sudo cp -a "$BK" "$SITE"; echo "   reload فشل — Caddy باقي على إعداده القديم."; exit 1; fi
  echo "   Caddy: reload تم (النسخة الاحتياطية: $BK)."
}

if [ "${1:-}" = --remove ]; then
  ask "شيل سطر /api/* من $SITE (بعد نسخة احتياطية) ثم reload، وأوقف خدمة academy-subscribe وشيلها. البيانات تبقى."
  if sudo grep -qF "reverse_proxy /api/*" "$SITE"; then T=$(mktemp); sudo grep -vF "reverse_proxy /api/*" "$SITE" > "$T"; caddy_swap "$T"; rm -f "$T"; fi
  sudo systemctl disable --now academy-subscribe 2>/dev/null || true
  sudo rm -f "$UNIT" "$APP"; sudo rmdir /opt/academy-subscribe 2>/dev/null || true; sudo systemctl daemon-reload
  echo "   الخدمة انشالت. البيانات باقية في /var/lib/private/academy-subscribe/ (تنحذف يدويًا إذا تبي)."
  bash "$HERE/../check-ramz.sh"; exit 0
fi

# ---------- checks first (read only) ----------
command -v caddy >/dev/null && systemctl is-active --quiet caddy || { echo "Caddy مو شغّال — وقفنا."; exit 1; }
[ -f "$SITE" ] || { echo "$SITE مو موجود — الأكاديمية مو مركّبة على هذا الخادم؟ وقفنا."; exit 1; }
[ -f ~/academy-deploy/base-home-code.txt ] || { echo "خط الأساس لرمز (~/academy-deploy) مو موجود — وقفنا."; exit 1; }
py=$(command -v python3 || true); [ -n "$py" ] || { echo "python3 مو موجود — وقفنا."; exit 1; }
"$py" -c 'import sys,sqlite3; assert sys.version_info >= (3, 8)' || { echo "python3 قديم أو بدون sqlite3 — وقفنا."; exit 1; }
if ! systemctl is-active --quiet academy-subscribe && ss -ltn | grep -q ":$PORT "; then echo "المنفذ $PORT مستخدم من برنامج ثاني — وقفنا (ما لمسنا شي)."; ss -ltnp 2>/dev/null | grep ":$PORT " || true; exit 1; fi
# the installed academy.caddy must be the one from this repo (plus, maybe, our line) — never overwrite something we didn't write
if ! diff -q <(grep -vF "reverse_proxy /api/*" "$HERE/../caddy/academy.caddy") <(sudo grep -vF "reverse_proxy /api/*" "$SITE") >/dev/null; then
  echo "ملف $SITE على الخادم مختلف عن نسخة المستودع — وقفنا عشان ما نمسح شي. الفرق:"; diff <(grep -vF "reverse_proxy /api/*" "$HERE/../caddy/academy.caddy") <(sudo grep -vF "reverse_proxy /api/*" "$SITE") || true; exit 1
fi
echo "Caddy سليم، و$("$py" --version)، والمنفذ $PORT متاح، وملف الأكاديمية مطابق للمستودع."

# ---------- 1) the receiver ----------
if systemctl is-active --quiet academy-subscribe; then
  ask "حدّث $APP من المستودع وأعد تشغيل خدمة academy-subscribe (خدمتنا نحن فقط، مو رمز ولا Caddy)"
  sudo install -m 644 "$HERE/app.py" "$APP"; sudo install -m 644 "$HERE/academy-subscribe.service" "$UNIT"
  sudo systemctl daemon-reload; sudo systemctl restart academy-subscribe
else
  ask "ركّب المستقبِل في $APP وخدمته academy-subscribe (127.0.0.1:$PORT فقط، مستخدم خاص بها، بياناتها في /var/lib/academy-subscribe) وشغّلها"
  sudo install -d -m 755 /opt/academy-subscribe
  sudo install -m 644 "$HERE/app.py" "$APP"; sudo install -m 644 "$HERE/academy-subscribe.service" "$UNIT"
  sudo systemctl daemon-reload; sudo systemctl enable --now academy-subscribe
fi
ok=""; for i in $(seq 1 10); do ok=$(curl -s --max-time 3 http://127.0.0.1:$PORT/api/health || true); [ "$ok" = '{"ok": true}' ] && break; sleep 1; done
[ "$ok" = '{"ok": true}' ] || { echo "   الخدمة ما ردّت. شوف: journalctl -u academy-subscribe -n 30"; exit 1; }
echo "   المستقبِل شغّال على 127.0.0.1:$PORT."

# ---------- 2) Caddy: /api/* → the receiver ----------
if sudo grep -qF "reverse_proxy /api/*" "$SITE"; then
  echo "   Caddy فيه سطر /api/* من قبل — ما يحتاج تغيير."
else
  ask "انسخ $SITE احتياطيًا، وأضف له سطر واحد: «reverse_proxy /api/* 127.0.0.1:$PORT»، ثم caddy validate، وإذا نجح: reload (مو restart). رمز ما يتأثر."
  T=$(mktemp); sudo awk -v line="$LINE" '{print} /^\tencode gzip$/ && !done {print line; done=1}' "$SITE" > "$T"
  grep -qF "reverse_proxy /api/*" "$T" || { rm -f "$T"; echo "   ما لقينا مكان السطر في الملف — وقفنا."; exit 1; }
  caddy_swap "$T"; rm -f "$T"
fi

# ---------- 3) check: the form's address answers through HTTPS, Ramz unchanged ----------
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 https://$NAME/api/health || true)
echo "   https://$NAME/api/health → $code"
[ "$code" = 200 ] || { echo "   ما وصلنا للمستقبِل من برّا. شوف: journalctl -u academy-subscribe -n 30"; }
bash "$HERE/../check-ramz.sh" || exit 1
echo; echo "تم. نموذج التسجيل يقدر يحفظ الحين. الأوامر: bash deploy/subscribe/admin.sh stats | export | remove 05XXXXXXXX"
