import sys
from pypdf import PdfReader, PdfWriter
src = sys.argv[1]
r = PdfReader(src); w = PdfWriter(clone_from=r)
w.add_metadata({"/Author": "فريق أكاديمية رمـز", "/Title": "أتمتة الأعمال من الصفر · الجزء الثاني",
                "/Subject": "من الفكرة إلى مخطط واضح خطوة بخطوة", "/Creator": "أكاديمية رمـز"})
with open(src, "wb") as f: w.write(f)
