#!/usr/bin/env bash
# أكاديمية رمـز — تركيب النشر التلقائي (مرة وحدة). يسأل قبل التغيير.
#   bash deploy/auto/install.sh            ·   لإيقافه وإزالته:  bash deploy/auto/install.sh --remove
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; U=/etc/systemd/system
# the yes/no from a web terminal (Workbench): what's left over from the pasted command is dropped first, and terminal escape
# codes, backspaces and hidden characters are cleaned, like deploy/subscribe/install.sh. «y»، «yes»، «نعم»، «غ» = yes.
ok() {
  if [ -t 0 ]; then read -r -t 0.3 -n 10000 _ || true; fi
  local a n=0
  while :; do
    read -r -p "   موافق؟ اكتب y ثم Enter: " a || a=""
    a=$(python3 -c 'import re,sys; a=re.sub(r"\x1b\[[0-9;?]*[~A-Za-z]","",sys.argv[1]); o=[]
for c in a:
    if c in "\b\x7f":
        if o: o.pop()
    else: o.append(c)
a=re.sub(r"[^A-Za-zء-ي]","","".join(o)).lower(); print("yes" if a in ("y","yes","غ","نعم") else "no" if a in ("n","no","لا","ل") else "?")' "$a")
    case "$a" in
      yes) return 0 ;;
      no)  echo "   وقفنا بطلبك. ما تغيّر شي."; exit 1 ;;
      *)   n=$((n + 1)); [ "$n" -ge 3 ] && { echo "   ما فهمنا الإجابة — وقفنا بدون تغيير."; exit 1; }; echo "   ما فهمنا الإجابة. اكتب حرف y بس ثم Enter." ;;
    esac
  done
}
if [ "${1:-}" = --remove ]; then
  echo "── يوقف النشر التلقائي ويشيل ملفاته (الموقع نفسه يبقى كما هو)."; ok
  sudo systemctl disable --now academy-autoupdate.timer academy-subscribe-reload.path 2>/dev/null || true
  sudo rm -f $U/academy-autoupdate.timer $U/academy-autoupdate.service $U/academy-subscribe-reload.path $U/academy-subscribe-reload.service /srv/academy/bin/academy-autoupdate.sh
  sudo systemctl daemon-reload; echo "انشال."; exit 0
fi
[ -d /srv/academy/releases ] || { echo "/srv/academy غير موجود — ركّب الأكاديمية أولًا."; exit 1; }
echo "── يضيف: /srv/academy/bin/academy-autoupdate.sh + خدمة ومؤقت جديدين باسم academy-autoupdate في $U"
echo "   كل 5 دقايق يشيك على فرع live في GitHub ويحدّث ملفات الموقع في /srv/academy،"
echo "   وكود صفحة الإدارة في /opt/academy-subscribe (بعد ما يجرّبه على منفذ جانبي)، ثم يعيد تشغيل خدمتنا academy-subscribe بس."
echo "   لا Caddy ولا رمز. ولو النسخة الجديدة ما ردّت، يرجّع القديمة بنفسه."; ok
sudo install -d -m 755 /srv/academy/bin
sudo install -m 755 "$HERE/academy-autoupdate.sh" /srv/academy/bin/
sudo install -m 644 "$HERE/academy-autoupdate.service" "$HERE/academy-autoupdate.timer" "$HERE/academy-subscribe-reload.path" "$HERE/academy-subscribe-reload.service" $U/
sudo systemctl daemon-reload
sudo systemctl enable --now academy-autoupdate.timer
if [ -f /opt/academy-subscribe/app.py ]; then sudo touch /opt/academy-subscribe/.deployed; sudo systemctl enable --now academy-subscribe-reload.path; fi
echo "── أول تشغيل الحين:"; sudo systemctl start academy-autoupdate.service || true
sudo journalctl -u academy-autoupdate.service -n 5 --no-pager -o cat || true
# sed (not head): head closes the pipe early, systemctl gets SIGPIPE, and pipefail + set -e
# ended the script silently here, so the Ramz check below never ran.
systemctl list-timers academy-autoupdate.timer --no-pager | sed -n 1,2p || true
echo "── فحص رمز:"; bash "$HERE/../check-ramz.sh" || true
