# The worksheet (page 20 of the part 2 PDF) as its own file, for «حمّل ورقة العمل PDF» on the reading page.
# Usage (npm run pdf:2 runs it): python3 worksheet.py part2.pdf out.pdf
import sys
from pypdf import PdfReader, PdfWriter

src, out = sys.argv[1], sys.argv[2]
r = PdfReader(src)
assert len(r.pages) == 24, f"expected 24 pages, got {len(r.pages)}"
text = r.pages[19].extract_text() or ""
assert "ورقة" in text or "العمل" in text, "page 20 is not the worksheet any more: update worksheet.py"
w = PdfWriter()
w.add_page(r.pages[19])
w.add_metadata({"/Title": "ورقة العمل · أتمتة الأعمال من الصفر · الجزء الثاني · أكاديمية رمـز", "/Author": "فريق أكاديمية رمـز"})
with open(out, "wb") as f:
    w.write(f)
print("worksheet:", out)
