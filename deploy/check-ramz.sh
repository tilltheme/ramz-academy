#!/usr/bin/env bash
# أكاديمية رمـز — فحص إن موقع رمز ما تأثر (القسم 6 من دليل النشر). قراءة فقط. شغّله بعد كل خطوة.
#   bash deploy/check-ramz.sh [اسم-خدمة-رمز]      # مثال: bash deploy/check-ramz.sh ramz-server
set -uo pipefail
cd ~/academy-deploy || { echo "شغّل 1-inventory.sh أولًا (يسجّل خط الأساس)"; exit 1; }
R=https://ramz.net.sa; bad=0
chk() { if diff -q <(eval "$2") "$3" >/dev/null; then echo "OK   $1"; else echo "FAIL $1 — كان: $(cat "$3") · الحين: $(eval "$2")"; bad=1; fi; }
chk "رمز — الرئيسية تفتح"        "curl -s -o /dev/null -w '%{http_code}\n' $R/"            base-home-code.txt
# Ramz's own content can change (their team updates it): then compare what Caddy serves with Ramz's app directly.
# Same bytes = Caddy passes Ramz through untouched (not us); different = something between them changed (us → stop).
t=$(mktemp); trap 'rm -f "$t"' EXIT; curl -s $R/ > "$t"; now=$(sha256sum < "$t")
if [ ! -s "$t" ]; then echo "FAIL رمز — الرئيسية رجعت فاضية"; bad=1
elif [ "$now" = "$(cat base-home-hash.txt)" ]; then echo "OK   رمز — محتوى الرئيسية نفسه"
elif [ "$now" = "$(curl -s -H 'Host: ramz.net.sa' http://127.0.0.1:4321/ | sha256sum)" ]; then
  echo "OK   رمز — المحتوى تغيّر من تطبيق رمز نفسه، وCaddy يوصله كما هو (مو مننا)"
  echo "     لتحديث البصمة المحفوظة: curl -s $R/ | sha256sum > ~/academy-deploy/base-home-hash.txt"
else echo "FAIL رمز — الصفحة من خلال Caddy مختلفة عن تطبيق رمز مباشرة"; bad=1; fi
chk "رمز — خادم الطلبات"          "curl -s -o /dev/null -w '%{http_code}\n' $R/api/requests" base-api-code.txt
chk "رمز — www"                   "curl -s -o /dev/null -w '%{http_code}\n' https://www.ramz.net.sa/" base-www-code.txt
if [ -n "${1:-}" ]; then
  if systemctl is-active --quiet "$1"; then echo "OK   خدمة رمز ($1) active"; else echo "FAIL خدمة رمز ($1) مو active"; bad=1; fi
fi
if [ $bad = 0 ]; then echo "رمز كما هو."; else echo "!! تغيّر شي في رمز: وقّف، وبلّغ المالك. التراجع على هذا الخادم (Caddy): bash deploy/caddy-rollback.sh"; exit 1; fi
