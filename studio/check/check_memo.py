"""أكاديمية رمـز: الفحص الآلي لمذكرة على دليل الكتابة.

يفحص البنود اللي نتيجتها قاطعة (check: script أو both) ويطلع لكل بند: مطابق / يحتاج تعديل / يحتاج نظر،
مع الصفحة والنص. البنود اللي تحتاج حكم (ai) يكملها الذكاء الاصطناعي في المنصة.

الاستخدام: python3 -I check_memo.py ملف.pdf --memo automation-from-zero --part 2 [--json]
"""
import sys, os, re, json, argparse, unicodedata
from collections import defaultdict
import pymupdf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract import extract

HERE = os.path.dirname(os.path.abspath(__file__))
GUIDE = json.load(open(os.path.join(HERE, '..', 'guidelines', 'guidelines.json'), encoding='utf-8'))
RULES = {r['id']: r for c in GUIDE['categories'] for r in c['rules']}
AR = '\u0621-\u064A'
PASS, FAIL, LOOK = 'مطابق', 'يحتاج تعديل', 'يحتاج نظر'

def snippet(text, i, j, pad=35):
    s = text[max(0, i - pad):j + pad].replace('\n', ' ')
    return ('…' if i > pad else '') + s + ('…' if j + pad < len(text) else '')

def find_all(pages, pattern, regex=False, word=False):
    hits = []
    for p in pages:
        if regex:
            rx = re.compile(pattern)
        else:
            core = re.escape(pattern)
            rx = re.compile(f'(?<![{AR}]){core}' if word else core)
        for m in rx.finditer(p['text']):
            hits.append({'page': p['n'], 'text': snippet(p['text'], m.start(), m.end()), 'match': m.group()})
    return hits

class Report:
    def __init__(self):
        self.items = []
    def add(self, rid, status, note='', hits=None):
        self.items.append({'rule': rid, 'title': RULES[rid]['title'], 'severity': RULES[rid]['severity'],
                           'status': status, 'note': note, 'hits': (hits or [])[:12], 'count': len(hits or [])})

def check(pdf, memo_slug, part_n):
    memo = next(m for m in GUIDE['memos'] if m['slug'] == memo_slug)
    part = next(p for p in memo['parts'] if p['n'] == part_n)
    prev = next((p for p in memo['parts'] if p['n'] == part_n - 1), None)
    level = next(l for l in GUIDE['levels'] if l['id'] == memo['level'])
    data = extract(pdf)
    pages, meta = data['pages'], data['meta']
    doc = pymupdf.open(pdf)
    R = Report()

    # ID-01 الخط
    named = sorted({f[3] for p in doc for f in p.get_fonts() if f[3]})
    bad = [f for f in named if not re.search('alan ?sans', f.lstrip('/').split('+')[-1], re.I)]
    if bad:
        R.add('ID-01', FAIL, 'خطوط غير Alan Sans: ' + '، '.join(sorted({re.sub('^/?[A-Z]{6}\\+', '', f) for f in bad})))
    elif not named:
        R.add('ID-01', LOOK, 'الخطوط مضمّنة بلا أسماء (Type3، طريقة Chromium)، فما نقدر نقرأ اسمها. يُراجع شكلها من صور الصفحات.')
    else:
        R.add('ID-01', PASS)

    # ID-02 الألوان (نص وأشكال مرسومة؛ الصور ما تدخل)
    pal = [tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in RULES['ID-02']['palette'].values()] + [(255, 255, 255)]
    def near(rgb):
        # «درجات منها»: لون اللوحة نفسه، أو خليط بين لونين منها (شفافية لون فوق لون)
        for i, a in enumerate(pal):
            for b in pal[i:]:
                d = [y - x for x, y in zip(a, b)]; dd = sum(x * x for x in d) or 1
                t = max(0, min(1, sum((v - x) * y for v, x, y in zip(rgb, a, d)) / dd))
                if sum((v - (x + t * y)) ** 2 for v, x, y in zip(rgb, a, d)) < 14 ** 2:
                    return True
        return False
    seen = defaultdict(set)
    for p in doc:
        for d in p.get_drawings():
            for k in ('fill', 'color'):
                c = d.get(k)
                if c:
                    rgb = tuple(round(x * 255) for x in c[:3])
                    if not near(rgb):
                        seen['#%02X%02X%02X' % rgb].add(p.number + 1)
        for b in p.get_text('dict')['blocks']:
            for l in b.get('lines', []):
                for s in l['spans']:
                    c = s['color']; rgb = ((c >> 16) & 255, (c >> 8) & 255, c & 255)
                    if s['text'].strip() and not near(rgb):
                        seen['#%02X%02X%02X' % rgb].add(p.number + 1)
    if seen:
        R.add('ID-02', FAIL, 'ألوان خارج لوحة الأكاديمية',
              [{'page': min(v), 'text': f'{k} (صفحات {", ".join(map(str, sorted(v)[:8]))})', 'match': k} for k, v in sorted(seen.items(), key=lambda kv: -len(kv[1]))])
    else:
        R.add('ID-02', PASS)

    # ID-04 الاسم، LG-10 مقالة، ID-05 بقلم
    for rid in ('ID-04', 'LG-10'):
        hits = [h for pat in RULES[rid]['patterns'] for h in find_all(pages, pat)]
        note = ''
        if rid == 'ID-04':
            star = [p['n'] for p in pages if re.search('[✳✴❋✻*]\\s*أكاديمية', p['text'])]
            if star:
                note = f'الشعار مكتوب كرمز نصي (✳) بدل صورة شعار رمـز، في {len(star)} صفحة'
                hits.append({'page': star[0], 'text': 'صفحات: ' + ', '.join(map(str, star)), 'match': ''})
        R.add(rid, FAIL if hits else PASS, note, hits)
    author = meta.get('Author', '').strip()
    hits = find_all(pages, 'بقلم')
    cover = 'إعداد' in pages[0]['text'] and 'فريق أكاديمية رمـز' in pages[0]['text']
    notes = []
    if author != 'فريق أكاديمية رمـز':
        notes.append(f'حقل الكاتب في خصائص الـPDF: «{author or "فاضي"}»، والمطلوب «فريق أكاديمية رمـز»')
    if not cover:
        notes.append('الغلاف ما فيه «إعداد فريق أكاديمية رمـز»')
    R.add('ID-05', FAIL if notes or hits else PASS, '. '.join(notes), hits)

    # ID-06 الترويسة ورقم الصفحة
    no_head, bad_num = [], []
    for p in pages[1:-1]:
        top = '\n'.join(p['text'].split('\n')[:3])
        if not ('أكاديمية رمـز' in top and memo['title'] in top):
            no_head.append({'page': p['n'], 'text': top.replace('\n', ' / ')[:80], 'match': ''})
        if not re.search(rf'(?<!\d){p["n"]:02d}(?!\d)', p['text']):
            bad_num.append({'page': p['n'], 'text': f'ما لقينا رقم الصفحة {p["n"]:02d}', 'match': ''})
    R.add('ID-06', FAIL if no_head or bad_num else PASS,
          ('صفحات بدون الترويسة «أكاديمية رمـز / ' + memo['title'] + '». ' if no_head else '') + ('صفحات بدون رقمها. ' if bad_num else ''),
          no_head + bad_num)

    # ID-10 المقاس والأرقام الهندية
    notA4 = [p['n'] for p in pages if abs(p['w'] - 595) > 3 or abs(p['h'] - 842) > 3]
    hits = find_all(pages, '[٠-٩]+', regex=True)
    R.add('ID-10', FAIL if notA4 or hits else PASS, f'صفحات مو A4: {notA4}' if notA4 else '', hits)

    # ST-02 / ST-03 المواضيع والمفاتيح
    keys = []
    for p in pages:
        for m in re.finditer(r'مفتاح الموضوع\s*(\d\d)\s*([' + AR + r'])?', p['text']):
            letter = m.group(2)
            if not letter:   # الحرف أحيانًا في سطر لحاله قريب
                near_txt = p['text'][max(0, m.start() - 20):m.end() + 20]
                cand = re.findall(r'(?:^|\n)([' + AR + r'])(?:\n|$)', near_txt)
                letter = cand[0] if cand else '?'
            keys.append((int(m.group(1)), letter, p['n']))
    keys.sort()
    word = ''.join(k[1] for k in keys)
    if part.get('keys'):
        notes, hits = [], []
        if word != part['keys']:
            notes.append(f'الحروف المكتوبة في الشارات: «{word or "ما فيه"}»، والكلمة المسجّلة للجزء «{part["keys"]}»')
        if part.get('keyPages') and [k[2] for k in keys] != part['keyPages']:
            notes.append(f'صفحات المفاتيح {[k[2] for k in keys]}، والمسجّل {part["keyPages"]}')
        url = part.get('practiceUrl', '')
        if url and not any(url in p['text'].replace(' ', '') for p in pages):
            notes.append(f'رابط التطبيق العملي «{url}» ما لقيناه')
        practice = next((p for p in pages if 'مقفل' in p['text'] and 'مفتاح' in p['text']), None) or \
                   next((p for p in pages if url and url in p['text'].replace(' ', '')), None)
        if practice:
            listed = [int(x) for x in re.findall(r'صفحة\s*(\d{1,2})', practice['text'])]
            want = [k[2] for k in keys]
            if listed and want and sorted(listed[-len(want):]) != sorted(want):
                notes.append(f'صفحة التطبيق العملي ({practice["n"]}) تذكر صفحات المفاتيح {listed}، والصحيح {want}')
        R.add('ST-03', FAIL if notes else PASS, '. '.join(notes))
    if part.get('topics'):
        miss = [t for t in part['topics'] if sum(t in p['text'] for p in pages) < 2]
        R.add('ST-02', FAIL if miss else PASS, ('مواضيع ما تكررت بنفس الاسم في الافتتاحية وصفحاتها: ' + '، '.join(miss)) if miss else '')

    # LG-01 طول الجمل
    lens, long_ = [], []
    def sentences(text):   # السطور تنضم لين علامة ترقيم؛ والسطر القصير بلا علامة عنوان مستقل
        buf = []
        for line in text.split('\n'):
            if len(line.split()) < 5 and not re.search('[.؟!؛:،]$', line):
                if buf: yield ' '.join(buf); buf = []
                yield line; continue
            buf.append(line)
            if re.search('[.؟!؛:]$', line):
                yield ' '.join(buf); buf = []
        if buf: yield ' '.join(buf)
    for p in pages:
        for s in (x for blk in sentences(p['text']) for x in re.split(r'[.؟!؛:]+', blk)):
            w = [x for x in s.split() if re.search(f'[{AR}]', x)]
            if len(w) >= 4:
                lens.append(len(w))
            if len(w) > level['maxSentenceWords']:
                long_.append({'page': p['n'], 'text': ' '.join(s.split())[:140] + f' ({len(w)} كلمة)', 'match': ''})
    avg = round(sum(lens) / len(lens), 1) if lens else 0
    R.add('LG-01', FAIL if long_ or avg > level['avgSentenceWords'] else PASS,
          f'متوسط الجملة {avg} كلمة (الحد {level["avgSentenceWords"]})، وأطول من {level["maxSentenceWords"]} كلمة: {len(long_)}', long_)

    # LG-05 تمييز العدد
    hits = []
    for n in RULES['LG-05']['nouns']:
        for p in pages:
            for m in re.finditer(r'(?<![\d.:])(\d{1,3})(?![:\d])\s*(' + '|'.join(map(re.escape, sorted({n['singular'], n['plural'], n['accusative']}, key=len, reverse=True))) + r')(?![\u0621-\u0652\u0670])', p['text']):
                k, w = int(m.group(1)), m.group(2)
                ok = (3 <= k <= 10 and w == n['plural']) or (11 <= k <= 99 and w == n['accusative']) or (k % 100 == 0 and w == n['singular']) \
                     or k in (1, 2) or k > 99 and k % 100 in (0, 1, 2)
                if 3 <= k <= 10 and w != n['plural']:
                    want = n['plural']
                elif 11 <= k <= 99 and w != n['accusative']:
                    want = n['accusative']
                else:
                    continue
                hits.append({'page': p['n'], 'text': snippet(p['text'], m.start(), m.end()), 'match': f'{k} {w} ← {k} {want}'})
    R.add('LG-05', LOOK if hits else PASS, 'يُراجع: إذا كان المعدود مضافًا لكلمة بعده («30 طلبَ استعارة») فهو صحيح' if hits else '', hits)

    # LG-06 فعل النهي (السكربت يلتقط، والحكم للذكاء الاصطناعي)
    hits = [h for pat in RULES['LG-06']['patterns'] for h in find_all(pages, pat, word=True)]
    R.add('LG-06', LOOK if hits else PASS, 'صيغ ممكن تكون نهيًا غير مجزوم: تُراجع (ناهية = خطأ، نافية = صح)' if hits else '', hits)

    # LG-07 إملاء
    hits = []
    for x in RULES['LG-07']['replace']:
        for h in find_all(pages, x['wrong'], regex=x.get('regex', False), word=not x.get('regex')):
            if x['wrong'] == 'ملغي' and re.match('ملغي[ةا]', h['text'][h['text'].find('ملغي'):]):
                continue
            h['match'] += f' ← {x["right"]}'; hits.append(h)
    R.add('LG-07', FAIL if hits else PASS, '', hits)

    # AI-01 الشرطة، AI-02 الممنوع، AI-03 الانتباه، AI-04 الإيموجي
    hits = [h for pat in RULES['AI-01']['patterns'] for h in find_all(pages, pat)]
    R.add('AI-01', FAIL if hits else PASS, '', hits)
    for rid, st in (('AI-02', LOOK), ('AI-03', LOOK)):
        hits = [h for pat in RULES[rid]['patterns'] for h in find_all(pages, pat, word=True)]
        R.add(rid, st if hits else PASS, 'كلمات ممنوعة بالمعنى المجازي: يُراجع المعنى (الحقيقي مسموح، مثل رحلة مدرسية)' if hits and rid == 'AI-02' else '', hits)
    emo = re.compile('[\U0001F300-\U0001FAFF\u2600-\u26FF\u2B50\u2B55\uFE0F]')   # ✓ × ↓ ✳ مو إيموجي
    hits = find_all(pages, emo.pattern, regex=True)
    R.add('AI-04', FAIL if hits else PASS, '', hits)

    # CN-01 قاموس الجزء
    hits = []
    for g in part.get('glossary', []):
        for wrong in g['wrong']:
            for h in find_all(pages, wrong, word=True):
                h['match'] += f' (المعتمد: {" / ".join(g["canonical"])})'; hits.append(h)
    if part.get('glossary'):
        R.add('CN-01', FAIL if hits else PASS, '', hits)

    # CN-04 الروابط
    allowed = {p['practiceUrl'] for p in memo['parts'] if p.get('practiceUrl')}
    hits = []
    for p in pages:
        for m in re.finditer(r'(?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s]*)?', p['text'].replace(' ', ''), re.I):
            u = m.group().rstrip('.،')
            if re.fullmatch(r'[\d.]+', u):
                continue
            base = re.sub('^https?://', '', u)
            if not any(base.startswith(a.split('#')[0].rstrip('/')) or a.startswith(base) for a in allowed) and base != 'academy.ramz.net.sa':
                hits.append({'page': p['n'], 'text': u, 'match': u})
    R.add('CN-04', LOOK if hits else PASS, 'روابط غير رابط التطبيق العملي: يُتأكد منها' if hits else '', hits)

    # LK-02 إحالات الجزء السابق
    if prev and prev.get('tools'):
        tool_pages = {t['page'] for t in prev['tools']}
        refs = []
        for p in pages:
            for m in re.finditer(r'الجزء (?:الأول|السابق)\s*[،,]?\s*(?:ال)?صفحة\s*(\d{1,2})', p['text']):
                n = int(m.group(1))
                refs.append({'page': p['n'], 'text': snippet(p['text'], m.start(), m.end()), 'match': str(n), 'ok': n in tool_pages})
        bad = [r for r in refs if not r['ok']]
        if not refs:
            R.add('LK-02', FAIL, 'ما فيه أي إحالة إلى صفحات الجزء السابق')
        else:
            R.add('LK-02', FAIL if bad else PASS, f'{len(refs)} إحالة، منها {len(bad)} لصفحة ما فيها أداة مسجّلة' if bad else f'{len(refs)} إحالة كلها لصفحات أدوات مسجّلة', bad or refs)

    return {'file': os.path.basename(pdf), 'pages': len(pages), 'guidelines': GUIDE['version'], 'memo': memo_slug, 'part': part_n,
            'meta': {'title': meta.get('Title', ''), 'author': meta.get('Author', ''), 'creator': meta.get('Creator', '')}, 'items': R.items}

def text_report(r):
    out = [f"# فحص آلي: {r['file']} ({r['pages']} صفحة) · الجزء {r['part']} · دليل الكتابة {r['guidelines']}",
           f"الأداة اللي صنعته: {r['meta']['creator']} · الكاتب: {r['meta']['author'] or '(فاضي)'}", '']
    sev = {k: v['name'] for k, v in GUIDE['severity'].items()}
    for it in sorted(r['items'], key=lambda i: ({FAIL: 0, LOOK: 1, PASS: 2}[i['status']], ['block', 'major', 'minor'].index(i['severity']))):
        out.append(f"- [{it['status']}] {it['rule']} {it['title']} ({sev[it['severity']]})" + (f": {it['note']}" if it['note'] else '') + (f" [{it['count']}]" if it['count'] else ''))
        for h in it['hits']:
            out.append(f"    ص{h['page']}: {h['text']}" + (f"  ⟵ {h['match']}" if h['match'] and h['match'] not in h['text'] or '←' in h['match'] else ''))
    return '\n'.join(out)

if __name__ == '__main__':
    a = argparse.ArgumentParser()
    a.add_argument('pdf'); a.add_argument('--memo', default='automation-from-zero'); a.add_argument('--part', type=int, required=True)
    a.add_argument('--json', action='store_true')
    o = a.parse_args()
    res = check(o.pdf, o.memo, o.part)
    print(json.dumps(res, ensure_ascii=False, indent=1) if o.json else text_report(res))
