#!/usr/bin/env bash
# shellcheck disable=SC2024  # the export file belongs to the owner on purpose (not root); sudo is only needed to read the list
# أكاديمية رمـز — قائمة المسجّلين في الرسائل. قراءة فقط، إلا remove.
#   bash deploy/subscribe/admin.sh stats                 # كم واحد سجّل، وكم لكل اهتمام (بدون أسماء)
#   bash deploy/subscribe/admin.sh export                # يحفظ القائمة في ~/academy-subscribers-<التاريخ>.csv (تنفتح في Excel)
#   bash deploy/subscribe/admin.sh show                  # يعرض القائمة على الشاشة
#   bash deploy/subscribe/admin.sh remove 05XXXXXXXX     # أحد طلب يوقف الرسائل: يحذفه نهائيًا
set -euo pipefail
APP=/opt/academy-subscribe/app.py; DB=/var/lib/academy-subscribe/subscribers.db
[ -f "$APP" ] || { echo "المستقبِل مو مركّب. شغّل: bash deploy/subscribe/install.sh"; exit 1; }
echo "صفحة الإدارة (أسهل من هنا): https://academy.ramz.net.sa/admin/"
case "${1:-}" in
  stats)  sudo python3 "$APP" stats --db "$DB" ;;
  export) f=~/academy-subscribers-$(date +%Y%m%d).csv; sudo python3 "$APP" export --db "$DB" > "$f"; chmod 600 "$f"
          echo "انحفظت في $f ($(($(wc -l < "$f") - 1)) مسجّل). احذفه بعد ما تنزّله: rm $f" ;;
  show)   sudo python3 "$APP" export --db "$DB" | tail -n +1 | column -s, -t 2>/dev/null || sudo python3 "$APP" export --db "$DB" ;;
  remove) [ -n "${2:-}" ] || { echo "اكتب الرقم: bash deploy/subscribe/admin.sh remove 05XXXXXXXX"; exit 1; }
          sudo python3 "$APP" remove --db "$DB" --phone "$2" ;;
  *) sed -n '2,7p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
