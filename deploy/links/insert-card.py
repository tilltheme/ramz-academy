"""Insert a card into a links page, right before the WhatsApp («تواصل معنا» / «Contact us») card.
   python3 insert-card.py PAGE CARD  → writes PAGE in place (same file, so owner and permissions stay)."""
import sys
page, card = sys.argv[1], sys.argv[2]
s = open(page, encoding='utf-8').read()
c = open(card, encoding='utf-8').read()
if 'https://academy.ramz.net.sa/' in s:
    sys.exit('already')
wa = s.find('<a class="card-go" href="https://wa.me/')
start = s.rfind('<div class="card">', 0, wa)
if wa < 0 or start < 0 or s.count('<a class="card-go" href="https://wa.me/') != 1:
    sys.exit('anchor')
line = s.rfind('\n', 0, start) + 1                     # keep the page's own indentation: insert at the start of that line
s = s[:line] + c + s[line:]
with open(page, 'r+', encoding='utf-8') as f:
    f.seek(0); f.write(s); f.truncate()
