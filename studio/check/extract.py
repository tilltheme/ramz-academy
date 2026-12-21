"""أكاديمية رمـز: استخراج نص المذكرة من الـPDF صفحة صفحة.

لا توجد أداة واحدة تستخرج العربي من كل أنواع الـPDF صحيحًا، فنجمع اثنتين:
- pdftotext (poppler): ترتيب الكلمات والمسافات صحيح، لكن في ملفات Chromium (مثل كتب الأكاديمية)
  يطلع «لا» المتصلة مقلوبة («ثالثة» بدل «ثلاثة»)، والشدة والتنوين قبل حرفها («سابًقا»).
- pypdf: حروف «لا» صحيحة، لكن ترتيب الكلمات بصري.
نأخذ نص pdftotext، ونصحح الحركات، ولكل كلمة فيها ألف بعدها لام نختار الصيغة الموجودة في نص pypdf.
والحروف بأشكالها المتصلة (Canva مثلًا) ترجع لحروفها العادية بـ NFKC.
"""
import sys, json, re, subprocess, unicodedata, itertools
import pypdf

MARKS = '\u064B-\u0652\u0670'
ALEF_LAM = re.compile('[اأإآ]ل')
STRIP = re.compile(f'[\\s{MARKS}\u0640\u200c-\u200f\u202a-\u202e\u2066-\u2069]')

def _norm(s):
    s = unicodedata.normalize('NFKC', s)
    s = re.sub('[\u200e\u200f\u202a-\u202e\u2066-\u2069]', '', s)
    return re.sub(f'([{MARKS}]+)([\u0621-\u0626\u0628-\u0648\u064A])', r'\2\1', s)   # الحركة بعد حرفها (التنوين قبل الألف مكانه صحيح)

def _fix_word(w, ref):
    spots = [m.start() for m in ALEF_LAM.finditer(w)]
    if not spots or len(spots) > 6:
        return w
    # نص pypdf ينقسم عند الحركات، فنتحقق من كل قطعة بين الحركات لحالها
    def found(s):
        parts = [x for x in re.split(f'[{MARKS}]', s) if x]
        return all(STRIP.sub('', x) in ref for x in parts if len(x) > 1) and any(len(x) > 1 for x in parts)
    plain = lambda s: s
    if found(w):
        best = w
    else:
        best = None
    for flips in itertools.product([0, 1], repeat=len(spots)):
        if not any(flips):
            continue
        c = list(w)
        for on, i in zip(flips, spots):
            if on:
                c[i], c[i + 1] = c[i + 1], c[i]
        c = ''.join(c)
        if found(c) and (best is None or best == w and not found(w)):
            best = c
    return best or w

def extract(path):
    reader = pypdf.PdfReader(path)
    meta = {k.lstrip('/'): str(v) for k, v in (reader.metadata or {}).items()}
    pages, fonts = [], set()
    for i, pg in enumerate(reader.pages):
        ref = STRIP.sub('', _norm(pg.extract_text() or ''))
        raw = subprocess.run(['pdftotext', '-f', str(i + 1), '-l', str(i + 1), path, '-'],
                             capture_output=True, text=True).stdout
        lines = []
        for line in _norm(raw).split('\n'):
            line = ' '.join(re.sub('[\u0621-\u064A\u0640' + MARKS + ']+', lambda m: _fix_word(m.group(), ref), w) for w in line.split())
            line = re.sub(r'(?<![\u0621-\u064A])ال(?![\u0621-\u064A])', 'لا', line)   # «ال» وحدها كلمة = «لا» مقلوبة
            line = re.sub(f'([{MARKS}]) ([\u0621-\u0647\u0649-\u064A])(?=$|[\\s.،؛:!؟])', r'\1\2', line)  # «تذكّ ر» -> «تذكّر»
            line = re.sub('(?<=\\S) ([.،؛:!؟]+)(?=[\u0621-\u064A])', r'\1 ', line)                     # «سابقًا .راجعها»
            if line:
                lines.append(line)
        res = pg.get('/Resources') or {}
        for f in (res.get('/Font') or {}).values():
            f = f.get_object()
            fonts.add(str(f.get('/BaseFont') or f.get('/Subtype')))
        box = pg.mediabox
        pages.append({'n': i + 1, 'w': round(float(box.width)), 'h': round(float(box.height)), 'text': '\n'.join(lines)})
    return {'pages': pages, 'meta': meta, 'fonts': sorted(fonts)}

if __name__ == '__main__':
    d = extract(sys.argv[1])
    if '--json' in sys.argv:
        print(json.dumps(d, ensure_ascii=False))
    else:
        for p in d['pages']:
            print(f"\n===== صفحة {p['n']} =====\n{p['text']}")
