#!/usr/bin/env bash
# أكاديمية رمـز — بطاقة «أكاديمية رمـز» بشعارها في صفحة روابط رمز (links.ramz.net.sa)، قبل بطاقة «تواصل معنا»، بالعربي والإنجليزي.
# صفحة الروابط لرمز (طلب المالك 15 ديسمبر): ما نغيّر فيها غير إضافة البطاقة وصورة شعارها (assets/academy-logo.png)، بعد نسخة احتياطية، وبدون أي تغيير على Caddy.
#   bash deploy/links/add-academy.sh          # يضيف البطاقة (يسأل قبل)
#   bash deploy/links/add-academy.sh --undo   # يرجّع الصفحتين كما كانت من آخر نسخة احتياطية
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; DIR=/var/www/links
BK_ROOT=/var/backups/academy-links      # outside the web folder: nothing of it is served
PAGES=("$DIR/index.html:academy-card.ar.html" "$DIR/en/index.html:academy-card.en.html")
LOGO="$DIR/assets/academy-logo.png"   # the badge: the academy's orange mark on a paper circle, like Sanad's
answer() { python3 -c 'import re,sys; a=re.sub(r"\x1b\[[0-9;?]*[~A-Za-z]","",sys.argv[1]); o=[]; [o.pop() if c in "\b\x7f" and o else None if c in "\b\x7f" else o.append(c) for c in a]; a=re.sub(r"[^A-Za-zء-ي]","","".join(o)).lower(); print("yes" if a in ("y","yes","غ","نعم") else "no" if a in ("n","no","لا","ل") else "?")' "$1"; }
ask() {
  echo; echo "── $1"
  if [ -t 0 ]; then read -r -t 0.3 -n 10000 _ || true; fi
  local a n=0
  while :; do
    read -r -p "   موافق؟ اكتب y ثم Enter للتنفيذ، أو n للإيقاف: " a || a=""
    case "$(answer "$a")" in
      yes) return 0 ;;
      no)  echo "   وقفنا بطلبك. ما تغيّر شي."; exit 0 ;;
      *)   n=$((n + 1)); [ "$n" -ge 3 ] && { echo "   ما فهمنا الإجابة — وقفنا بدون تغيير."; exit 0; }
           echo "   ما فهمنا الإجابة. اكتب حرف y بس ثم Enter." ;;
    esac
  done
}
check() {   # what visitors get now, straight from the site
  for u in https://links.ramz.net.sa/ https://links.ramz.net.sa/en/; do
    n=$(curl -s --max-time 10 "$u" | grep -c 'academy.ramz.net.sa' || true)
    echo "   $u → $( [ "$n" -gt 0 ] && echo 'فيها بطاقة الأكاديمية' || echo 'بدون بطاقة الأكاديمية')"
  done
}

if [ "${1:-}" = --undo ]; then
  ask "رجّع صفحتي الروابط (العربي والإنجليزي) من آخر نسخة احتياطية قبل إضافة الأكاديمية"
  last=$(sudo bash -c "ls -1d $BK_ROOT/*/ 2>/dev/null | sort | tail -1" || true)
  [ -n "$last" ] || { echo "   ما فيه نسخة احتياطية في $BK_ROOT — ما تغيّر شي."; exit 1; }
  for e in "${PAGES[@]}"; do f=${e%%:*}; b="$last$(basename "$(dirname "$f")")-$(basename "$f")"
    if sudo test -f "$b"; then sudo cp -a "$b" "$f"; echo "   $f ← $b"; else echo "   $f: ما لها نسخة في $last — ما تغيّرت."; fi
  done
  if sudo test -f "${last}logo-added"; then sudo rm -f "$LOGO"; echo "   شلنا $LOGO (كنا أضفناه)"; fi
  check; bash "$HERE/../check-ramz.sh"; exit 0
fi

# ---------- checks first (read only) ----------
for e in "${PAGES[@]}"; do f=${e%%:*}
  sudo test -f "$f" || { echo "$f مو موجود — وقفنا (ما لمسنا شي)."; exit 1; }
done
sudo test -d "$DIR/assets" || { echo "$DIR/assets مو موجود — وقفنا (ما لمسنا شي)."; exit 1; }
if sudo test -e "$LOGO" && ! sudo cmp -s "$HERE/academy-logo.png" "$LOGO"; then echo "$LOGO موجود وهو مو شعارنا — وقفنا (ما لمسنا شي)."; exit 1; fi
if sudo grep -q 'https://academy.ramz.net.sa/' "$DIR/index.html" && sudo grep -q 'https://academy.ramz.net.sa/' "$DIR/en/index.html"; then
  echo "بطاقة الأكاديمية موجودة من قبل في الصفحتين — ما فيه شي نسويه."; check; exit 0
fi

ask "أضف بطاقة «أكاديمية رمـز» بشعارها (رابط https://academy.ramz.net.sa/) لصفحة روابط رمز بالعربي والإنجليزي، قبل «تواصل معنا». قبلها نسخة احتياطية من الصفحتين، وما نغيّر غيرها، ولا نلمس Caddy."
BK="$BK_ROOT/$(date +%Y%m%d-%H%M%S)/"; sudo install -d -m 700 "$BK"
if ! sudo test -e "$LOGO"; then
  sudo install -m 644 -o "$(sudo stat -c %u "$DIR/assets")" -g "$(sudo stat -c %g "$DIR/assets")" "$HERE/academy-logo.png" "$LOGO"; sudo touch "${BK}logo-added"
  echo "   الشعار: $LOGO"
fi
for e in "${PAGES[@]}"; do f=${e%%:*}; card=${e##*:}; b="$BK$(basename "$(dirname "$f")")-$(basename "$f")"
  if sudo grep -q 'https://academy.ramz.net.sa/' "$f"; then echo "   $f: فيها البطاقة من قبل."; continue; fi
  sudo cp -a "$f" "$b"
  if ! out=$(sudo python3 -I "$HERE/insert-card.py" "$f" "$HERE/$card" 2>&1); then
    sudo cp -a "$b" "$f"; echo "   $f: ما لقينا مكان البطاقة ($out) — رجّعناها كما كانت، ووقفنا."; exit 1
  fi
  echo "   $f: انضافت (نسختها الاحتياطية: $b)"
done
check
bash "$HERE/../check-ramz.sh"
echo; echo "تم. افتح https://links.ramz.net.sa وبتلقى «أكاديمية رمـز» قبل «تواصل معنا». للتراجع: bash deploy/links/add-academy.sh --undo"
