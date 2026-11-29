#!/usr/bin/env bash
# أكاديمية رمـز — نشر تلقائي: كل 5 دقايق يشيك على فرع live في GitHub، وإذا تغيّر ينزّل نسخته وينقل الموقع لها.
# Runs from academy-autoupdate.timer. Touches /srv/academy only: no Caddy reload, no restart, nothing of Ramz.
# Publishing = moving the `live` branch (done only after the owner approves). Back: bash ~/ramz-academy/deploy/update.sh --back
set -euo pipefail
ROOT=${ACADEMY_ROOT:-/srv/academy}; REPO=https://github.com/tilltheme/ramz-academy; BRANCH=${ACADEMY_BRANCH:-live}
SITE_URL=${ACADEMY_URL:-https://academy.ramz.net.sa}
sha=$(git ls-remote "$REPO" "refs/heads/$BRANCH" | cut -f1)
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { echo "ما قدرنا نقرأ فرع $BRANCH من GitHub — ما تغيّر شي."; exit 0; }
[ "$sha" = "$(cat "$ROOT/deployed-sha" 2>/dev/null || true)" ] && exit 0      # nothing new

REL=$ROOT/releases/$(date +%Y%m%d-%H%M%S)-${sha:0:7}
install -d -m 755 "$REL"
if ! curl -fsSL --max-time 120 "$REPO/archive/$sha.tar.gz" | tar -xz --no-same-owner -C "$REL" --strip-components=2 --wildcards '*/site/' \
   || [ ! -f "$REL/index.html" ] || [ ! -f "$REL/404.html" ]; then
  rm -rf "$REL"; echo "التنزيل ناقص للنسخة ${sha:0:7} — الموقع الحالي ما تغيّر."; exit 1
fi
find "$REL" -type d -exec chmod 755 {} + ; find "$REL" -type f -exec chmod 644 {} +
ln -sfn "$REL" "$ROOT/site.new" && mv -Tf "$ROOT/site.new" "$ROOT/site"        # atomic switch
echo "$sha" > "$ROOT/deployed-sha"
# keep the last 5 releases
ls -1 "$ROOT/releases" | sort | head -n -5 | while read -r old; do rm -rf "$ROOT/releases/$old"; done
sleep 1
echo "نُشرت النسخة ${sha:0:7} — الأكاديمية: $(curl -s -o /dev/null -w '%{http_code}' --max-time 15 "$SITE_URL/") · رمز: $(curl -s -o /dev/null -w '%{http_code}' --max-time 15 https://ramz.net.sa/)"
