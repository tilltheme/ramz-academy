#!/usr/bin/env bash
# أكاديمية رمـز — نشر تلقائي: كل 5 دقايق يشيك على فرع live في GitHub، وإذا تغيّر ينزّل نسخته وينقل الموقع لها.
# Runs from academy-autoupdate.timer. Touches /srv/academy and our own /opt/academy-subscribe: no Caddy reload, nothing of Ramz.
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

# ---- the admin page + content platform (academy-subscribe): its code follows `live` too ----
# Only our own files in /opt/academy-subscribe change (app.py, pdf.js, the writing guidelines). The new app.py is first started
# on a spare port with a throwaway database; only if it answers is it put in place. Then a stamp file is touched, and
# academy-subscribe-reload.path restarts our own service (never Caddy, never Ramz). If it doesn't answer after that, the
# previous files come back. The service unit and Caddy's file still change only by hand (deploy/subscribe/install.sh).
APPDIR=${ACADEMY_APPDIR:-/opt/academy-subscribe}; LIVE_PORT=${ACADEMY_APP_PORT:-8740}
if [ -f "$APPDIR/app.py" ]; then
  T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
  if curl -fsSL --max-time 120 "${ACADEMY_ARCHIVE:-$REPO/archive/$sha.tar.gz}" | tar -xz --no-same-owner -C "$T" --strip-components=1 \
       --wildcards '*/deploy/subscribe/app.py' '*/deploy/subscribe/vendor/*' '*/studio/guidelines/guidelines.json' 2>/dev/null \
     && [ -f "$T/deploy/subscribe/app.py" ] && [ -f "$T/studio/guidelines/guidelines.json" ]; then
    new() { ! cmp -s "$1" "$2"; }
    changed=""
    new "$T/deploy/subscribe/app.py" "$APPDIR/app.py" && changed=1
    new "$T/studio/guidelines/guidelines.json" "$APPDIR/guidelines.json" && changed=1
    for f in "$T"/deploy/subscribe/vendor/*; do new "$f" "$APPDIR/vendor/$(basename "$f")" && changed=1 || true; done
    if [ -n "$changed" ]; then
      # smoke test: the new code must start and answer on a spare port before it replaces anything
      ok=""
      if python3 -c 'import json,sys; json.load(open(sys.argv[1]))' "$T/studio/guidelines/guidelines.json" 2>"$T/smoke.log"; then
        python3 "$T/deploy/subscribe/app.py" serve --db "$T/test.db" --port 8749 >"$T/smoke.log" 2>&1 & pid=$!
        for _ in 1 2 3 4 5 6 7 8; do sleep 1; [ "$(curl -s --max-time 2 http://127.0.0.1:8749/api/health)" = '{"ok": true}' ] && { ok=1; break; }; done
        kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true
      fi
      if [ -z "$ok" ]; then
        echo "صفحة الإدارة: النسخة ${sha:0:7} ما اشتغلت في التجربة — بقينا على القديمة. $(tail -n 3 "$T/smoke.log" | tr '\n' ' ')"
      else
        B=$APPDIR/.previous; rm -rf "$B"; install -d -m 755 "$B/vendor"
        cp -a "$APPDIR/app.py" "$APPDIR/guidelines.json" "$B/" 2>/dev/null || true; cp -a "$APPDIR"/vendor/. "$B/vendor/" 2>/dev/null || true
        install -m 644 "$T/deploy/subscribe/app.py" "$APPDIR/app.py"
        install -m 644 "$T/studio/guidelines/guidelines.json" "$APPDIR/guidelines.json"
        install -d -m 755 "$APPDIR/vendor"; install -m 644 "$T"/deploy/subscribe/vendor/* "$APPDIR/vendor/"
        date +%s > "$APPDIR/.deployed"                                   # → academy-subscribe-reload.path restarts our service
        ok=""; for _ in $(seq 1 15); do sleep 2; [ "$(curl -s --max-time 2 http://127.0.0.1:$LIVE_PORT/api/health)" = '{"ok": true}' ] && { ok=1; break; }; done
        if [ -n "$ok" ]; then echo "صفحة الإدارة: صارت على النسخة ${sha:0:7}."
        else
          cp -a "$B/app.py" "$B/guidelines.json" "$APPDIR/" 2>/dev/null || true; cp -a "$B/vendor/." "$APPDIR/vendor/" 2>/dev/null || true
          date +%s > "$APPDIR/.deployed"; echo "صفحة الإدارة: النسخة ${sha:0:7} ما ردّت بعد التشغيل — رجّعنا القديمة."
        fi
      fi
    fi
  else
    echo "صفحة الإدارة: ما قدرنا ننزّل ملفاتها من النسخة ${sha:0:7} — بقيت كما هي."
  fi
fi
