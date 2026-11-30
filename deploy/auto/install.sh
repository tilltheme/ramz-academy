#!/usr/bin/env bash
# أكاديمية رمـز — تركيب النشر التلقائي (مرة وحدة). يسأل قبل التغيير.
#   bash deploy/auto/install.sh            ·   لإيقافه وإزالته:  bash deploy/auto/install.sh --remove
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; U=/etc/systemd/system
ok() { read -r -p "   موافق؟ اكتب y: " a; a=$(printf %s "$a" | tr -d "\r[:space:]" | tr A-Z a-z); [ "$a" = y ] || [ "$a" = yes ] || [ "$a" = نعم ] || { echo "   وقفنا بدون تغيير."; exit 1; }; }
if [ "${1:-}" = --remove ]; then
  echo "── يوقف النشر التلقائي ويشيل ملفاته (الموقع نفسه يبقى كما هو)."; ok
  sudo systemctl disable --now academy-autoupdate.timer 2>/dev/null || true
  sudo rm -f $U/academy-autoupdate.timer $U/academy-autoupdate.service /srv/academy/bin/academy-autoupdate.sh
  sudo systemctl daemon-reload; echo "انشال."; exit 0
fi
[ -d /srv/academy/releases ] || { echo "/srv/academy غير موجود — ركّب الأكاديمية أولًا."; exit 1; }
echo "── يضيف: /srv/academy/bin/academy-autoupdate.sh + خدمة ومؤقت جديدين باسم academy-autoupdate في $U"
echo "   كل 5 دقايق يشيك على فرع live في GitHub ويحدّث ملفات /srv/academy فقط. لا Caddy ولا رمز ولا restart."; ok
sudo install -d -m 755 /srv/academy/bin
sudo install -m 755 "$HERE/academy-autoupdate.sh" /srv/academy/bin/
sudo install -m 644 "$HERE/academy-autoupdate.service" "$HERE/academy-autoupdate.timer" $U/
sudo systemctl daemon-reload
sudo systemctl enable --now academy-autoupdate.timer
echo "── أول تشغيل الحين:"; sudo systemctl start academy-autoupdate.service || true
sudo journalctl -u academy-autoupdate.service -n 5 --no-pager -o cat || true
# sed (not head): head closes the pipe early, systemctl gets SIGPIPE, and pipefail + set -e
# ended the script silently here, so the Ramz check below never ran.
systemctl list-timers academy-autoupdate.timer --no-pager | sed -n 1,2p || true
echo "── فحص رمز:"; bash "$HERE/../check-ramz.sh" || true
