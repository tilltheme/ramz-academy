# الفحص الآلي للمذكرات

يفحص ملف PDF على دليل الكتابة (`../guidelines/guidelines.json`)، ويغطي البنود اللي `check` فيها `script` أو `both`. والبنود اللي تحتاج حكم يكملها الذكاء الاصطناعي في المنصة.

```
pip install pymupdf pypdf          # ومعها pdftotext (poppler-utils)
python3 -I studio/check/check_memo.py ملف.pdf --part 2          # تقرير نصي
python3 -I studio/check/check_memo.py ملف.pdf --part 2 --json   # للمنصة
python3 -I studio/check/extract.py ملف.pdf                      # النص صفحة صفحة
```

- `extract.py`: نص الـPDF العربي يطلع مخربط («ثالثة» بدل «ثلاثة»، الشدة قبل حرفها)، فنجمع pdftotext وpypdf ونصلحه.
- ملفات Chromium (كتب الأكاديمية) خطوطها Type3 بلا أسماء: بند الخط يطلع «يحتاج نظر» ويُراجع من صور الصفحات.
- الألوان: لون اللوحة أو خليط بين لونين منها (شفافية) مقبول.
- أول تجربة (21 ديسمبر 2026): `../reports/report-2026-12-21.html`.
