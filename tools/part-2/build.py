import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import *

SEC = "الفصل الثاني"
# page numbers of topic key pages (filled in order below; checked after render)
KEYP = {1: 8, 2: 10, 3: 13, 4: 15, 5: 17}
ANS_PAGE = 22

def arrowL(color="#ff5a1f"):
    return (f'<svg width="14" height="10" viewBox="0 0 14 10" style="flex:none"><path d="M13 5H2M6 1L2 5l4 4" '
            f'fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>')

def chips(items, first_orange=True, dark=False):
    out = ['<div style="display:flex;flex-wrap:wrap;gap:7px;align-items:center">']
    for i, t in enumerate(items):
        if i:
            out.append(arrowL())
        if i == 0 and first_orange:
            st = "background:#ff5a1f;color:#141413"
        elif dark:
            st = "background:#2c2c2a;color:#fff"
        else:
            st = "background:#e5dfd3;color:#141413"
        out.append(f'<span style="{st};border-radius:20px;padding:5px 13px 6px;font-size:11.5px;font-weight:800;white-space:nowrap">{t}</span>')
    out.append('</div>')
    return "".join(out)

def plainchips(items, dark=True):
    st = "background:#2c2c2a;color:#fff" if dark else "background:#e5dfd3;color:#141413"
    return ('<div style="display:flex;flex-wrap:wrap;gap:7px">' +
            "".join(f'<span style="{st};border-radius:20px;padding:5px 13px 6px;font-size:11.5px;font-weight:800">{t}</span>' for t in items)
            + '</div>')

def eq(s):
    return f'<span class="ltr" style="font-weight:800">{s}</span>'

pages = []

# ============ 1. COVER ============
cover = f'''
{lshape_svg(34, 34, 726, 1055, 432, 452, 48)}
<div style="position:absolute;right:62px;top:62px;width:390px">
  <div style="display:flex;gap:9px;align-items:center;justify-content:flex-start">
    <img src="img/logo.png" style="width:30px;height:30px"><span style="font-weight:900;font-size:16px">أكاديمية رمـز</span>
  </div>
  <div style="margin-top:16px"><span class="tag dark">{icon("book")}الدليل العملي</span></div>
  <div style="font-size:54px;font-weight:900;line-height:1.25;margin-top:14px">أتمتة الأعمال<br><span class="o">من الصفر</span></div>
  <p class="lead" style="font-size:15px;margin-top:12px;line-height:1.9">من الفكرة إلى <b>مخطط واضح</b><br>خطوة بخطوة</p>
  <div style="display:flex;gap:7px;align-items:center;font-size:13px;margin-top:6px">{icon("pencil", size=13)}<span style="color:#5c5a56">إعداد</span> <b>فريق أكاديمية رمـز</b></div>
  <div style="display:flex;gap:18px;align-items:center;font-size:11.5px;font-weight:800;color:#5c5a56;margin-top:16px">
    <span style="display:inline-flex;gap:7px;align-items:center"><span class="dot" style="width:8px;height:8px;border-radius:50%;background:#ff5a1f;display:inline-block"></span>مستوى تأسيسي</span>
    <span>الجزء الثاني</span><span>الإصدار الأول</span>
  </div>
</div>
<img src="img/logo.png" style="position:absolute;left:112px;top:92px;width:128px;height:128px">
<div style="position:absolute;left:58px;right:58px;top:540px">{dominoes(8, 2, uid="cv")}</div>
<div style="position:absolute;right:76px;left:76px;top:870px;color:#fff">
  <div style="font-size:27px;font-weight:900">الحركة الثانية <span class="o">ترسم الطريق</span></div>
  <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:22px;margin-top:22px">
    <div style="border-top:1.5px solid #3a3a37;padding-top:14px;color:#8d897f"><div style="font-size:19px;font-weight:900"><span style="font-size:12px;margin-left:6px">01</span>اكتشف</div><div style="font-size:11.5px;font-weight:700;margin-top:6px">المهام القابلة للأتمتة</div></div>
    <div style="border-top:2.5px solid #ff5a1f;padding-top:13px"><div style="font-size:19px;font-weight:900"><span class="o" style="font-size:12px;margin-left:6px">02</span>صمّم</div><div style="font-size:11.5px;font-weight:700;margin-top:6px;color:#cfcac0">سير العمل بكفاءة</div></div>
    <div style="border-top:1.5px solid #3a3a37;padding-top:14px;color:#8d897f"><div style="font-size:19px;font-weight:900"><span style="font-size:12px;margin-left:6px">03</span>شغّل</div><div style="font-size:11.5px;font-weight:700;margin-top:6px">نفّذ أول أتمتة لك</div></div>
  </div>
  <div style="display:flex;justify-content:space-between;font-size:10.5px;font-weight:800;color:#8d897f;margin-top:40px">
    <span>أكاديمية رمـز / الإصدار الأول</span><span>أتمتة الأعمال من الصفر · الجزء الثاني</span>
  </div>
</div>
'''
pages.append(page(cover, hdr=False))

# ============ 2. MAP ============
def maprow(n, title, side, current=False):
    bg = "#141413" if current else "#e5dfd3"
    col = "#fff" if current else "#141413"
    nc = "#ff5a1f" if current else "#7a766e"
    sc = "#ff5a1f" if current else "#7a766e"
    return (f'<div style="background:{bg};color:{col};border-radius:16px;padding:15px 20px;margin-bottom:7px;display:flex;align-items:center;gap:16px">'
            f'<span style="font-weight:900;font-size:17px;color:{nc}">{n}</span><span style="font-weight:900;font-size:14.5px;flex:1">{title}</span>'
            f'<span style="font-weight:800;font-size:11.5px;color:{sc}">{side}</span></div>')

needs = [("pencil", "ورقة وقلم رصاص", "ستصمم على الورق، وتعدّل بالممحاة."),
         ("book", "الجزء الأول بجانبك", "سنرجع إلى بعض صفحاته أكثر من مرة."),
         ("target", "مهمة من حياتك", "ستصمم لها خطة كاملة في التطبيق العملي.")]
needs_html = "".join(f'<div class="lifecard" style="padding:16px 18px"><div class="isq">{icon(i)}</div>'
                     f'<h3 style="margin-top:12px">{t}</h3><div class="sm">{d}</div></div>' for i, t, d in needs)
p2 = f'''<div class="body">
{eyebrow_dot("خريطة التعلّم")}
<h1>أين أنت <em>الآن؟</em></h1>
<div class="sm" style="font-size:13px;margin-bottom:18px">أجزاء المذكرة</div>
{maprow("01", "الجزء الأول: من المهمة المتكررة إلى الأتمتة", "اكتشف")}
{maprow("02", "الجزء الثاني: من الفكرة إلى المخطط", "في هذا الجزء", True)}
{maprow("03", "الجزء الثالث", "شغّل")}
<h2 style="margin-top:26px">ماذا ستفعل في هذا الجزء؟</h2>
<p class="lead">ستأخذ مشروعًا صغيرًا من الحياة، وترسم خطة أتمتته خطوة بخطوة. كل العمل في هذا الجزء على الورق، ولن تحتاج إلى أي برنامج بعد.</p>
<div class="g3" style="margin-top:6px">{needs_html}</div>
<div class="sm" style="font-weight:800;color:#5c5a56;margin:22px 0 9px">الرموز نفسها التي عرفتها في الجزء الأول:</div>
<div style="display:flex;gap:8px;flex-wrap:wrap">{tag("warn")}{tag("tip")}{tag("concept")}{tag("life")}{tag("tech")}</div>
<div class="quote" style="position:absolute;bottom:0;left:0;right:0">
  <div class="lbl">من المذكرة</div>
  <div class="q">«في الجزء الأول عرفت <em>ماذا</em> نؤتمت.<br>وفي هذا الجزء تتعلم <em>كيف</em> ترسم خطته.»</div>
</div>
</div>'''
pages.append(page(p2, "خريطة التعلّم", 2))

# ============ 3. RECALL ============
def recall_card(ic, title, ref, inner, note):
    return (f'<div class="lifecard" style="padding:16px 20px;margin-bottom:10px">'
            f'<div style="display:flex;align-items:center;gap:12px;margin-bottom:12px"><div class="isq">{icon(ic)}</div>'
            f'<h3 style="font-size:15px;margin:0;flex:1">{title}</h3><span class="sm" style="font-weight:800">{ref}</span></div>'
            f'{inner}<div class="sm" style="margin-top:10px">{note}</div></div>')

qs = ["هل تتكرر كثيرًا؟", "هل خطواتها واضحة؟", "هل بياناتها متاحة؟", "هل يمكن تنفيذها دون تدخلك في كل مرة؟", "هل تستحق الأتمتة؟"]
q_html = '<div class="g5">' + "".join(
    f'<div style="background:#f2efe8;border-radius:12px;padding:10px 10px;font-size:11.5px;font-weight:800;line-height:1.6">'
    f'<span class="o" style="font-weight:900">{i+1:02d}</span><br>{q}</div>' for i, q in enumerate(qs)) + '</div>'

shapes = [("lg-pill", "البيضاوي", "البداية والنهاية"), ("lg-para", "متوازي الأضلاع", "إدخال البيانات"),
          ("lg-dia", "المعيّن", "قرار أو شرط"), ("lg-rect", "المستطيل", "إجراء أو خطوة")]
sh_html = '<div class="g4">' + "".join(
    f'<div style="background:#f2efe8;border-radius:12px;padding:12px 12px;display:flex;gap:10px;align-items:center">'
    f'<i class="{c}" style="transform:scale(1.5);margin:0 6px 0 8px;flex:none"></i>'
    f'<div><div style="font-size:12px;font-weight:900">{n}</div><div class="sm" style="font-size:10.8px">{m}</div></div></div>'
    for c, n, m in shapes) + '</div>'

p3 = f'''<div class="body">
{eyebrow_dot("قبل أن نبدأ")}
<h1>تذكّر من <em>الجزء الأول</em></h1>
<p class="lead">ستحتاج في هذا الجزء إلى ثلاثة أشياء تعلّمتها سابقًا. راجعها هنا في دقيقة، أو ارجع إلى صفحاتها في الجزء الأول.</p>
{recall_card("help", "الأسئلة الخمسة", "الجزء الأول، صفحة 9", q_html, "تخبرك هل المهمة تستحق الأتمتة.")}
{recall_card("flow", "القطع الخمس لسير العمل", "الجزء الأول، صفحة 11", chips(["المحفّز", "المدخلات", "الشروط", "الإجراء", "المخرج"]).replace("background:#e5dfd3", "background:#f2efe8"), "تصف ما تحتاجه أي عملية لكي تعمل.")}
{recall_card("pencil", "أشكال المخطط الانسيابي", "الجزء الأول، صفحة 12", sh_html, "تساعدك على رسم الخطوات والقرارات.")}
<div class="keyidea"><b>ما الجديد في هذا الجزء؟</b> في الجزء الأول استخدمت هذه الأدوات لتكتشف مهمة تستحق الأتمتة. وهنا ستستخدمها لترسم خطة كاملة لتلك المهمة.</div>
<div class="quote" style="position:absolute;bottom:0;left:0;right:0">
  <div class="lbl">من المذكرة</div>
  <div class="q">«إذا أتمتَّ خطوات غير مرتبة، ستتكرر الأخطاء نفسها،<br>لكن <em>بسرعة أكبر.</em>»</div>
</div>
</div>'''
pages.append(page(p3, "قبل أن نبدأ", 3))

# ============ 4. CHAPTER OPENER ============
topics = ["ارسم الوضع الحالي", "ابحث عن سبب المشكلة", "صمّم الطريقة الجديدة", "حدّد من يفعل ماذا", "استعدّ للأخطاء"]
tl = "".join(f'<div style="display:flex;gap:14px;align-items:center;padding:12px 0;border-bottom:1px solid #34342f">'
             f'<span class="o" style="font-weight:900;font-size:12px">{i+1:02d}</span><span style="font-weight:900;font-size:15px">{t}</span></div>'
             for i, t in enumerate(topics))
mini_flow = '''<svg viewBox="0 0 620 120" width="100%">
<defs><filter id="mfb" x="-10%" y="-300%" width="120%" height="700%"><feGaussianBlur stdDeviation="5"/></filter></defs>
<path d="M60 62 H560" stroke="#ff5a1f" stroke-width="10" opacity=".45" filter="url(#mfb)"/>
<path d="M60 62 H560" stroke="#ff5a1f" stroke-width="3"/>
<rect x="500" y="40" width="100" height="44" rx="22" fill="#2f2f2c"/><rect x="514" y="57" width="56" height="9" rx="4.5" fill="#4a4a46"/>
<path d="M382 40 H470 L450 84 H362 Z" fill="#2f2f2c"/><rect x="392" y="57" width="52" height="9" rx="4.5" fill="#4a4a46"/>
<path d="M300 22 L342 62 L300 102 L258 62 Z" fill="#ff5a1f"/>
<rect x="150" y="40" width="84" height="44" rx="8" fill="#2f2f2c"/><rect x="164" y="57" width="52" height="9" rx="4.5" fill="#4a4a46"/>
<rect x="20" y="20" width="84" height="84" rx="20" fill="#c9461b"/><rect x="28" y="14" width="84" height="84" rx="20" fill="#ff5a1f"/>
<path d="M50 56 l14 14 l26 -28" fill="none" stroke="#141413" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>
</svg>'''
p4 = f'''
{lshape_svg(52, 104, 690, 935, 424, 300, 44)}
<div style="position:absolute;right:52px;top:118px;width:400px">
  <span class="pill"><b>02</b> الفصل الثاني</span>
  <div style="font-size:42px;font-weight:900;line-height:1.3;margin-top:12px">من الفكرة<br><span class="o">إلى المخطط</span></div>
  <p class="lead" style="margin-top:8px">نأخذ مشروعًا صغيرًا من الحياة،<br>ونرسم خطته خطوة بخطوة.</p>
  <div style="display:flex;gap:7px;align-items:center;font-size:12.5px">{icon("pencil", size=13)}<span style="color:#5c5a56">إعداد</span> <b>فريق أكاديمية رمـز</b></div>
</div>
<div style="position:absolute;left:52px;width:266px;top:150px;text-align:center;color:#fff">
  <div style="font-size:118px;font-weight:900;color:#ff5a1f;line-height:1">02</div>
  <div style="font-size:12px;font-weight:800;color:#8d897f;margin-top:10px">الفصل الثاني</div>
</div>
<div style="position:absolute;right:90px;left:90px;top:440px;color:#fff">
  {tl}
  <div class="orangecard" style="margin-top:26px"><div style="font-size:11px;font-weight:800;color:#5a2410">عبارة الفصل</div>
  <div style="font-size:17px;font-weight:900;margin-top:4px">الخطوة الأولى تمنحك البداية، وحسن الترتيب يمنحك الوصول.</div></div>
  <div style="margin-top:56px">{mini_flow}</div>
</div>
'''
pages.append(page(p4, SEC, 4))

# ============ 5. STORY ============
msgs = [("أم ريان", "السلام عليكم، كم سعر علبة المعمول؟", "9:12"),
        ("خالد", "أبغى علبتين تمر وعلبة فستق", "9:15"),
        ("نوف", "IMG حوّلت المبلغ، متى أستلم؟", "9:20"),
        ("خالد", "نسيت أقول لك، أبغاها يوم الخميس", "9:31"),
        ("أم ريان", "طيب، أبغى 3 علب جوز", "9:40"),
        ("0559 ٠٠٠ ٠٠٠", "عندكم توصيل لحي النرجس؟", "9:52")]
bub = []
for who, m, t in msgs:
    if who.startswith("0559"):
        who = '<span class="ltr">رقم غير محفوظ</span>'
    if m.startswith("IMG"):
        m = (f'<div style="background:#e9e4da;border-radius:8px;height:46px;display:flex;align-items:center;justify-content:center;gap:6px;'
             f'font-size:10.5px;color:#6b6862;margin:3px 0 5px">{icon("image", "#8d897f", size=16)}صورة إيصال تحويل</div>' + m[4:])
    bub.append(f'<div style="background:#fff;border-radius:12px 2px 12px 12px;padding:7px 11px 5px;margin-bottom:7px;max-width:88%;box-shadow:0 1px 0 rgba(0,0,0,.06)">'
               f'<div style="color:#ff5a1f;font-size:10.5px;font-weight:900">{who}</div>'
               f'<div style="font-size:12.3px;line-height:1.65">{m}</div>'
               f'<div style="font-size:9.5px;color:#9a968d;text-align:left">{t}</div></div>')
chat = (f'<div style="border-radius:22px;overflow:hidden;border:1.5px solid #d8d2c6">'
        f'<div style="background:#141413;color:#fff;padding:12px 16px;display:flex;align-items:center;gap:10px">'
        f'<div style="width:30px;height:30px;border-radius:50%;background:#ff5a1f;display:grid;place-items:center">{icon("msg", "#141413", size=16)}</div>'
        f'<div><div style="font-weight:900;font-size:13px">بيت المعمول</div><div style="font-size:10.5px;color:#a9a49a">6 رسائل جديدة</div></div></div>'
        f'<div style="background:#e5dfd3;padding:12px 12px 6px">{"".join(bub)}</div></div>')
notice = ["طلب خالد وصل في رسالتين، وبينهما ربع ساعة.",
          "نوف أرسلت صورة تحويل، لكن سارة لا تعرف ماذا طلبت نوف أصلًا.",
          "أم ريان سألت عن السعر، ثم طلبت بعد نصف ساعة.",
          "لم يذكر أحد طريقة الاستلام: من البيت أم توصيل؟"]
notice_html = "".join(f'<div style="display:flex;gap:10px;padding:9px 0;border-bottom:1px solid #d8d2c6;font-size:12.5px;line-height:1.75">'
                      f'<span class="o" style="font-weight:900">{i+1:02d}</span><span>{t}</span></div>' for i, t in enumerate(notice))
p5 = f'''<div class="body">
<div class="tagrow" style="margin-top:2px">{tag("life")}</div>
<h1>مشروع سارة: <em>بيت المعمول</em></h1>
<p class="lead">سارة تصنع المعمول في بيتها وتبيعه لأهل حيّها. يرسل العملاء طلباتهم على واتساب، ويصلها نحو 40 طلبًا في الأسبوع. في البداية كان الأمر سهلًا، ومع زيادة الطلبات صارت الرسائل تختلط عليها. هذه رسائل صباح يوم واحد:</p>
<div style="display:grid;grid-template-columns:330px 1fr;gap:24px;margin-top:6px">
  <div>{chat}</div>
  <div>
    <h2 style="margin-top:4px">ماذا تلاحظ؟</h2>
    {notice_html}
    <div class="keyidea" style="margin-top:16px">40 طلبًا في الأسبوع عدد معقول. لكن <b>جمع معلومات كل طلب من رسائل متفرقة</b>، ثم السؤال عن الناقص، يأخذ من سارة وقتًا طويلًا.</div>
  </div>
</div>
<div class="g3" style="position:absolute;bottom:64px;left:0;right:0">
  <div style="background:#141413;color:#fff;border-radius:16px;padding:14px 18px"><div class="o" style="font-size:26px;font-weight:900">40</div><div style="font-size:12px;font-weight:800">طلبًا في الأسبوع</div></div>
  <div style="background:#141413;color:#fff;border-radius:16px;padding:14px 18px"><div class="o" style="font-size:26px;font-weight:900">10</div><div style="font-size:12px;font-weight:800">طلبات تصل ناقصة كل أسبوع</div></div>
  <div style="background:#141413;color:#fff;border-radius:16px;padding:14px 18px"><div class="o" style="font-size:26px;font-weight:900">4 ساعات</div><div style="font-size:12px;font-weight:800">تقضيها سارة في ترتيب الطلبات</div></div>
</div>
<div class="outcard" style="position:absolute;bottom:0;left:0;right:0;display:flex;gap:10px;align-items:center;padding:11px 18px">
  {icon("alert", "#7a766e", size=16)}<span class="sm" style="font-size:11.5px">سارة ومشروعها مثال تعليمي من تأليفنا، والأرقام في هذا الجزء تقريبية.</span>
</div>
</div>'''
pages.append(page(p5, SEC + " / مشروع سارة", 5))

# ============ 6. FIVE QUESTIONS ON SARA ============
checks = [("هل تتكرر كثيرًا؟", "نعم. نحو 40 طلبًا في الأسبوع، وكلها تمر بالخطوات نفسها."),
          ("هل خطواتها واضحة؟", "نعم. تسأل عن الطلب، وتراجع الموعد، وتتأكد من الدفع، ثم تؤكد."),
          ("هل بياناتها متاحة؟", "نعم. نوع المعمول، والكمية، والموعد، وطريقة الاستلام."),
          ("هل يمكن تنفيذها دون تدخلها في كل مرة؟", "في أغلب الطلبات نعم. أما الطلبات الكبيرة فتحتاج إلى قرار سارة."),
          ("هل تستحق الأتمتة؟", "نعم. تقضي سارة نحو 4 ساعات كل أسبوع في ترتيب الطلبات فقط.")]
ch_html = "".join(f'<div style="display:flex;gap:12px;align-items:flex-start;padding:9px 0;border-bottom:1px solid #d3ccbf">'
                  f'<span style="width:22px;height:22px;border-radius:6px;background:#ff5a1f;display:grid;place-items:center;flex:none;margin-top:2px">{icon("check", "#141413", 3, 14)}</span>'
                  f'<div style="font-size:12.5px;line-height:1.8"><b>{q}</b> {a}</div></div>' for q, a in checks)
steps5 = [("pencil", "ارسم الوضع الحالي"), ("search", "ابحث عن السبب"), ("flow", "صمّم الطريقة الجديدة"),
          ("users", "حدّد من يفعل ماذا"), ("shield", "استعدّ للأخطاء")]
st_html = '<div class="g5">' + "".join(
    f'<div style="background:#141413;color:#fff;border-radius:16px;padding:14px 12px 16px"><div class="isq" style="background:#2c2c2a">{icon(i)}</div>'
    f'<div class="o" style="font-size:11px;font-weight:900;margin-top:12px">{n+1:02d}</div><div style="font-size:12.5px;font-weight:900;line-height:1.5">{t}</div></div>'
    for n, (i, t) in enumerate(steps5)) + '</div>'
p6 = f'''<div class="body">
{eyebrow_dot("مشروع سارة")}
<h1>هل يستحق مشروع سارة <em>الأتمتة؟</em></h1>
<p class="lead">قبل أن نرسم أي شيء، نطبّق الأسئلة الخمسة التي تعلّمتها في الجزء الأول (صفحة 9)، كما فعلنا مع نورة.</p>
<div class="lifecard" style="padding:10px 22px 14px">
{ch_html}
<div style="font-size:13.5px;font-weight:900;margin-top:12px">النتيجة: <span class="o">اكتشفنا فرصة للأتمتة!</span> تبيّن أن استقبال الطلبات مرشّح مناسب للأتمتة.</div>
</div>
<h2 style="margin-top:20px">وماذا بعد الاكتشاف؟</h2>
<p class="txt">في الجزء الأول توقفنا هنا: عرفنا أن المهمة تستحق الأتمتة. في هذا الجزء نكمل الطريق، ونرسم خطة العمل على الورق في خمس خطوات:</p>
{st_html}
<div class="tagrow" style="margin-top:16px">{tag("tip")}</div>
<div class="tipcard"><b>لماذا على الورق أولًا؟</b> تعديل رسم على الورق يأخذ دقيقة، أما تعديل نظام بُني بطريقة خاطئة فقد يأخذ أيامًا.</div>
</div>'''
pages.append(page(p6, SEC + " / مشروع سارة", 6))

# ============ 7. TOPIC 1a ============
pieces = [("pointer", "المحفّز", "رسالة طلب على واتساب"),
          ("layers", "المدخلات", "النوع، والكمية، والموعد، وطريقة الاستلام"),
          ("db", "الشروط", "هل المعلومات كاملة؟ هل وصل المبلغ؟"),
          ("doc", "الإجراء", "كتابة الطلب في الدفتر"),
          ("target", "المخرج", "رسالة تأكيد للعميل")]
pc_html = '<div class="g5">' + "".join(
    f'<div style="background:{"#141413" if n==0 else "#e5dfd3"};color:{"#fff" if n==0 else "#141413"};border-radius:16px;padding:14px 12px 16px">'
    f'<div class="isq {"o" if n==0 else ""}">{icon(i, "#141413" if n==0 else "#ff5a1f")}</div>'
    f'<div class="o" style="font-size:11px;font-weight:900;margin-top:12px">{n+1:02d}</div>'
    f'<div style="font-size:13.5px;font-weight:900">{t}</div>'
    f'<div style="font-size:11px;line-height:1.7;color:{"#cfcac0" if n==0 else "#5c5a56"};margin-top:4px;font-weight:600">{d}</div></div>'
    for n, (i, t, d) in enumerate(pieces)) + '</div>'
be = [("البداية", "تصل رسالة طلب على واتساب.", True), ("النهاية", "يصبح الطلب مؤكدًا، أو يتوقف لسبب واضح.", True),
      ("خارج الرسم", "صنع المعمول والتوصيل. يمكن أن نرسمهما لاحقًا في مخطط آخر.", False)]
be_html = '<div class="g3">' + "".join(
    f'<div class="{"lifecard" if f else "outcard"}" style="padding:13px 16px"><h3>{t}</h3><div class="txt" style="font-size:12.3px;line-height:1.8">{d}</div></div>'
    for t, d, f in be) + '</div>'
p7 = f'''<div class="body">
{eyebrow(1, "ارسم الوضع الحالي", "Current State")}
<h1>كيف تعمل سارة <em>اليوم؟</em></h1>
<p class="lead">قبل أن نغيّر أي شيء، نرسم ما يحدث الآن كما هو، حتى الخطوات التي لا تعجبنا. لا يمكنك أن تحسّن شيئًا لا تراه بوضوح.</p>
<div class="tagrow">{tag("concept")}</div>
{concept("مخطط الوضع الحالي", "As-Is", "رسم يوضح خطوات العمل كما تحدث اليوم، قبل أي تحسين.")}
<h2>أولًا: حدّد البداية والنهاية</h2>
<p class="txt">لكل عملية لحظة تبدأ فيها ولحظة تنتهي فيها. حدّدهما قبل الرسم، حتى لا يكبر الرسم بلا نهاية.</p>
{be_html}
<h2>ثانيًا: املأ القطع الخمس</h2>
<p class="txt">هذه هي القطع الخمس من الجزء الأول (صفحة 11)، في مشروع سارة:</p>
{pc_html}
<div class="tagrow" style="margin-top:14px">{tag("tip")}</div>
<div class="tipcard">إذا لم تستطع أن تملأ إحدى القطع الخمس، فأنت لا تعرف العملية جيدًا بعد. اسأل صاحب العمل، أو راقبه وهو يعمل.</div>
</div>'''
pages.append(page(p7, SEC + " / 01", 7))

# ============ 8. TOPIC 1b AS-IS ============
W, H = 640, 520
mx, sx = 400, 115
asis_nodes = [
    fc_node("pill", mx, 22, 240, "رسالة طلب جديدة على واتساب"),
    fc_node("para", mx, 88, 300, "سارة تسأل عن النوع والكمية والموعد"),
    fc_node("dia", mx, 182, 230, "هل المعلومات كاملة؟", h=100),
    fc_node("rect", sx, 182, 180, "تنتظر رد العميل"),
    fc_node("rect", mx, 285, 250, "تراجع الموعد في التقويم"),
    fc_node("rect", mx, 355, 300, "تبحث عن صورة التحويل في المحادثة"),
    fc_node("rect", mx, 425, 250, "تكتب الطلب في الدفتر"),
    fc_node("pill ok", mx, 495, 220, "ترسل رسالة التأكيد"),
]
asis_ar = fc_arrows([
    [(mx, 40), (mx, 68)], [(mx, 107), (mx, 131)],
    [(mx - 115, 182), (sx + 92, 182)],
    [(sx, 163), (sx, 88), (mx - 150 + 12, 88)],
    [(mx, 232), (mx, 265)], [(mx, 304), (mx, 335)], [(mx, 374), (mx, 405)], [(mx, 444), (mx, 476)],
], W, H, orange_idx=(3,))
asis = (f'<div class="fc" style="width:{W}px;height:{H}px">{asis_ar}{"".join(asis_nodes)}'
        f'<div class="yn no" style="left:{(mx-115+sx+92)//2}px;top:170px">لا</div>'
        f'<div class="yn y" style="left:{mx+22}px;top:249px">نعم</div>'
        f'<div style="position:absolute;left:{sx+10}px;top:112px;font-size:10.5px;font-weight:800;color:#ff5a1f">قد يتكرر أكثر من مرة</div>'
        f'</div>')
p8 = f'''<div class="body">
{eyebrow(1, "ارسم الوضع الحالي", "Current State")}
<h1>حوّل الخطوات إلى <em>رسم</em></h1>
<p class="lead">هذا مخطط طريقة سارة الحالية. استخدمنا فيه الأشكال نفسها التي تعلّمتها في الجزء الأول (صفحة 12).</p>
<div class="outcard" style="padding:20px 10px 14px;background:#f7f5f0">
{asis}
{legend()}
</div>
<div class="keyidea" style="margin-top:16px"><b>تابع المسار «لا»:</b> كل رسالة ناقصة تعيد سارة إلى السؤال من جديد، وقد يتكرر هذا أكثر من مرة للطلب الواحد.<br><b>وفي المسار «نعم»</b> ثلاث خطوات يدوية تأخذ وقتًا: مراجعة الموعد، والبحث عن صورة التحويل، والكتابة في الدفتر.</div>
</div>'''
pages.append(page(p8, SEC + " / 01", 8, key=("01", "ت")))

# ============ 9. TOPIC 2a WHY ============
chain = [("المشكلة", "بعض الطلبات تتأخر، وسارة مشغولة طوال اليوم بالرسائل.", "dark"),
         ("لماذا؟", "لأن سارة تنتظر ردود العملاء على أسئلتها.", ""),
         ("لماذا تسألهم؟", "لأن الطلب يصلها ناقصًا: مرة بلا موعد، ومرة بلا كمية.", ""),
         ("لماذا يصل ناقصًا؟", "لأن كل عميل يكتب طلبه بطريقته، ولا يعرف ما المعلومات المطلوبة.", ""),
         ("السبب", "لا يوجد مكان واحد يوضح للعميل ما يجب أن يكتبه.", "orange")]
ch_rows = []
for i, (k, v, kind) in enumerate(chain):
    if kind == "dark":
        bg, kc, vc = "#141413", "#ff5a1f", "#fff"
    elif kind == "orange":
        bg, kc, vc = "#ff5a1f", "#141413", "#141413"
    else:
        bg, kc, vc = "#e5dfd3", "#141413", "#2b2a27"
    if i:
        ch_rows.append(f'<div style="height:16px;display:flex;justify-content:flex-start;padding-right:70px"><svg width="12" height="16" viewBox="0 0 12 16"><path d="M6 1v12M2 9l4 4 4-4" fill="none" stroke="#ff5a1f" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg></div>')
    ch_rows.append(f'<div style="background:{bg};border-radius:14px;padding:11px 18px;display:grid;grid-template-columns:150px 1fr;gap:12px;align-items:center">'
                   f'<span style="font-weight:900;font-size:13.5px;color:{kc}">{k}</span><span style="font-size:13px;line-height:1.7;color:{vc};font-weight:{800 if kind else 600}">{v}</span></div>')
p9 = f'''<div class="body">
{eyebrow(2, "ابحث عن سبب المشكلة", "Root Cause")}
<h1>أين يضيع <em>الوقت؟</em></h1>
<p class="lead">رأينا في الرسم أن سارة تعيد الأسئلة كثيرًا. قبل أن نختار حلًا، نريد أن نعرف السبب الحقيقي. والطريقة سهلة: اسأل «لماذا؟» أكثر من مرة.</p>
<div class="tagrow">{tag("concept")}</div>
{concept("سؤال «لماذا؟» المتكرر", "5 Whys", "طريقة لمعرفة سبب المشكلة: تسأل «لماذا؟»، ثم تسأل «لماذا؟» عن الجواب، حتى تصل إلى سبب تستطيع إصلاحه. وقد تصل إليه قبل المرة الخامسة.")}
<div style="margin-top:14px">{"".join(ch_rows)}</div>
<div class="outcard" style="margin-top:12px;display:flex;gap:12px;align-items:center"><div class="isq o">{icon("bulb", "#141413")}</div>
<div class="txt"><b>الحل الذي سنجربه:</b> نموذج طلب فيه خانة لكل معلومة، فلا يُرسَل الطلب ناقصًا.</div></div>
<div class="tagrow" style="margin-top:14px">{tag("tip")}</div>
<div class="tipcard">لا تتوقف عند أول جواب. لو توقفت سارة عند جواب «الطلبات تتأخر»، وقررت أن ترد على الرسائل أسرع، فستبقى الطلبات تصلها ناقصة كما هي.</div>
</div>'''
pages.append(page(p9, SEC + " / 02", 9))

# ============ 10. TOPIC 2b CALC ============
def calc_col(title, sub, rows, eqs, total, dark=False):
    rh = "".join(f'<div style="display:flex;justify-content:space-between;gap:10px;padding:7px 0;border-bottom:1px solid #d3ccbf;font-size:12.2px;line-height:1.6">'
                 f'<span>{a}</span><span style="font-weight:900;white-space:nowrap">{b}</span></div>' for a, b in rows)
    eh = "".join(f'<div style="font-size:12.5px;padding:3px 0">{e}</div>' for e in eqs)
    return (f'<div class="lifecard" style="padding:14px 18px"><h3 style="font-size:15px">{title}</h3><div class="sm" style="margin-bottom:4px">{sub}</div>{rh}'
            f'<div style="margin-top:10px">{eh}</div>'
            f'<div style="background:#141413;color:#fff;border-radius:12px;padding:9px 14px;margin-top:8px;font-size:13px;font-weight:900">{total}</div></div>')
now = calc_col("الآن", "الطريقة الحالية", [("عدد الطلبات في الأسبوع", "40 طلبًا"), ("مراجعة الطلب الواحد وتسجيله", "5 دقائق"),
                                         ("طلبات تصل ناقصة", "10 طلبات"), ("إكمال الطلب الناقص", "4 دقائق")],
               [eq("40 × 5 = 200") + " دقيقة للمراجعة والتسجيل", eq("10 × 4 = 40") + " دقيقة لإكمال الناقص"],
               'المجموع: <span class="o">240 دقيقة</span>، أي 4 ساعات')
after = calc_col("بعد النموذج", "الطريقة الجديدة", [("طلبات تصل ناقصة", "لا يوجد"), ("التأكد من وصول المبلغ", "دقيقة لكل طلب"),
                                                  ("طلبات كبيرة تراجعها سارة", "نحو 5 طلبات"), ("مراجعة الطلب الكبير", "4 دقائق")],
                 [eq("40 × 1 = 40") + " دقيقة للتأكد من المبالغ", eq("5 × 4 = 20") + " دقيقة للطلبات الكبيرة"],
                 'المجموع: <span class="o">60 دقيقة</span>، أي ساعة واحدة')
p10 = f'''<div class="body">
{eyebrow(2, "ابحث عن سبب المشكلة", "Root Cause")}
<h1>احسب الوقت <em>قبل وبعد</em></h1>
<p class="lead">الأرقام تساعدك على أن تقرر. لنحسب كم دقيقة تقضيها سارة في ترتيب الطلبات كل أسبوع. نحسب وقت الرسائل والتسجيل فقط، أما الخَبز والتغليف فلا ندخلهما في الحساب.</p>
<div class="g2">{now}{after}</div>
<div class="sm" style="margin-top:6px">لماذا لا تصل طلبات ناقصة؟ لأن النموذج لا يُرسَل إذا بقيت فيه خانة فارغة.</div>
<div class="quote" style="margin-top:12px;padding:16px 28px;text-align:center">
  <div class="lbl" style="color:#a9a49a">الوقت الذي توفّره سارة كل أسبوع</div>
  <div style="font-size:42px;font-weight:900;color:#ff5a1f;line-height:1.3">180 دقيقة</div>
  <div style="font-size:12.5px;color:#cfcac0">{eq("240 − 60 = 180")} دقيقة، أي 3 ساعات</div>
</div>
<div class="tagrow" style="margin-top:12px">{tag("warn")}</div>
<div class="warncard">هذه أرقام تقديرية. الرقم الحقيقي تعرفه بعد أن تجرّب الطريقة الجديدة لمدة أسبوعين، وتقيس الوقت فعلًا.</div>
<div class="tagrow">{tag("tech").replace("مثال تقني", "مثال تطبيقي")}</div>
<div class="lifecard" style="padding:12px 20px"><div class="txt">مكتبة المدرسة تستقبل 30 طلب استعارة في الأسبوع، ويأخذ كل طلب 3 دقائق. كم دقيقة تقضيها المكتبة في الطلبات كل أسبوع؟</div>
<div class="o" style="font-weight:900;font-size:12.5px">الحل في صفحة الإجابات (صفحة {ANS_PAGE})</div></div>
</div>'''
pages.append(page(p10, SEC + " / 02", 10, key=("02", "ص")))

# ============ 11. TOPIC 3a ORDER ============
four = [("scissors", "احذف", "اسأل: هل نحتاج هذه الخطوة أصلًا؟", "نسخ الطلب إلى الدفتر. النموذج يحفظ الطلب، فلا داعي للنسخ."),
        ("minimize", "بسّط", "اجعل الخطوة أسهل وأقصر.", "بدلًا من رسائل كثيرة ذهابًا وإيابًا، نموذج واحد فيه كل الأسئلة."),
        ("equal", "وحّد", "اجعل الطريقة واحدة لكل العملاء.", "سعر واحد مكتوب، وطريقة دفع واحدة، ومواعيد ثابتة."),
        ("zap", "أتمت", "أعطِ النظام ما بقي من عمل متكرر.", "إرسال طريقة الدفع ورسالة التأكيد تلقائيًا.")]
four_html = '<div class="g4">' + "".join(
    f'<div class="lifecard" style="padding:14px 14px 16px;display:flex;flex-direction:column">'
    f'<div style="display:flex;justify-content:space-between;align-items:center"><div class="isq">{icon(i)}</div><span class="o" style="font-weight:900;font-size:12px">{n+1:02d}</span></div>'
    f'<div style="font-size:18px;font-weight:900;margin-top:10px">{t}</div>'
    f'<div style="font-size:11.8px;line-height:1.7;font-weight:700;margin-top:2px">{d}</div>'
    f'<div style="border-top:1px solid #d3ccbf;margin-top:10px;padding-top:8px;font-size:11.2px;line-height:1.7;color:#4a4844"><b style="color:#141413">في مشروع سارة:</b> {e}</div></div>'
    for n, (i, t, d, e) in enumerate(four)) + '</div>'
ba = [("المعلومات متفرقة في عدة رسائل", "نموذج واحد فيه كل المعلومات"),
      ("سارة تتذكر حالة كل طلب", "لكل طلب حالة مكتوبة"),
      ("تسأل العميل السؤال نفسه أكثر من مرة", "النموذج يطلب كل معلومة مرة واحدة"),
      ("تبحث عن صورة التحويل في المحادثة", "تراجع حسابها البنكي، ثم تؤكد الطلب"),
      ("تنسخ الطلب إلى الدفتر", "النظام يحفظ الطلب وحده")]
ba_html = ('<div class="tbl">' +
           '<div class="tr th" style="grid-template-columns:1fr 1fr"><span>الآن</span><span>بعد التصميم الجديد</span></div>' +
           "".join(f'<div class="tr" style="grid-template-columns:1fr 1fr"><span style="color:#5c5a56">{a}</span><span class="k">{b}</span></div>' for a, b in ba) +
           '</div>')
p11 = f'''<div class="body">
{eyebrow(3, "صمّم الطريقة الجديدة", "Future State")}
<h1>رتّب الخطوات <em>قبل أن تؤتمتها</em></h1>
<p class="lead">عرفنا السبب. الآن نصمم طريقة العمل الجديدة على أربع خطوات، وبهذا الترتيب:</p>
{four_html}
<div class="keyidea" style="margin-top:16px"><b>الفكرة الأساسية:</b> لا تؤتمت خطوة تستطيع حذفها. الخطوة الزائدة تبقى زائدة، حتى لو صار النظام يقوم بها.</div>
<h2>قبل وبعد</h2>
{ba_html}
<div class="quote" style="position:absolute;bottom:0;left:0;right:0">
  <div class="lbl">من المذكرة</div>
  <div class="q">«لا تؤتمت خطوة <em>تستطيع حذفها.</em>»</div>
</div>
</div>'''
pages.append(page(p11, SEC + " / 03", 11))

# ============ 12. TOPIC 3b TO-BE ============
W, H = 640, 548
mx, sx = 400, 112
tobe_nodes = [
    fc_node("pill", mx, 20, 230, "العميل يرسل نموذج الطلب"),
    fc_node("para", mx, 82, 220, "استلام بيانات الطلب"),
    fc_node("dia", mx, 172, 250, "هل الكمية 10 علب أو أقل؟", h=100),
    fc_node("rect", sx, 172, 205, "سارة تراجع الطلب وتوافق عليه"),
    fc_node("rect", mx, 270, 240, "إرسال طريقة الدفع للعميل"),
    fc_node("dia", mx, 362, 250, "هل وصل المبلغ خلال يوم؟", h=100),
    fc_node("rect", sx, 362, 205, "إلغاء الطلب وإبلاغ العميل"),
    fc_node("pill", sx, 436, 130, "طلب ملغى"),
    fc_node("rect", mx, 460, 290, "تسجيل الطلب وإرسال رسالة التأكيد"),
    fc_node("pill ok", mx, 526, 150, "طلب مؤكد"),
]
tobe_ar = fc_arrows([
    [(mx, 38), (mx, 62)], [(mx, 101), (mx, 121)],
    [(mx - 125, 172), (sx + 104, 172)],
    [(sx, 191), (sx, 270), (mx - 120, 270)],
    [(mx, 222), (mx, 250)], [(mx, 289), (mx, 311)],
    [(mx - 125, 362), (sx + 104, 362)],
    [(sx, 381), (sx, 417)],
    [(mx, 412), (mx, 440)], [(mx, 479), (mx, 507)],
], W, H)
tobe = (f'<div class="fc" style="width:{W}px;height:{H}px">{tobe_ar}{"".join(tobe_nodes)}'
        f'<div class="yn no" style="left:{(mx-125+sx+104)//2}px;top:160px">لا</div>'
        f'<div class="yn y" style="left:{mx+22}px;top:236px">نعم</div>'
        f'<div class="yn no" style="left:{(mx-125+sx+104)//2}px;top:350px">لا</div>'
        f'<div class="yn y" style="left:{mx+22}px;top:426px">نعم</div>'
        f'</div>')
p12 = f'''<div class="body">
{eyebrow(3, "صمّم الطريقة الجديدة", "Future State")}
<h1>ارسم الوضع <em>الجديد</em></h1>
{concept("مخطط الوضع الجديد", "To-Be", "رسم يوضح كيف ستعمل الخطوات بعد التحسين.")}
<div class="outcard" style="padding:16px 10px 12px;background:#f7f5f0;margin-top:10px">
{tobe}
{legend()}
</div>
<div class="keyidea" style="margin-top:14px"><b>قارن بالرسم الأول (صفحة 8):</b> اختفى سؤال «هل المعلومات كاملة؟»، لأن النموذج لا يُرسَل إذا بقيت فيه خانة فارغة. واختفت معه الحلقة التي كانت تعيد سارة إلى السؤال من جديد.</div>
</div>'''
pages.append(page(p12, SEC + " / 03", 12))

# ============ 13. TOPIC 3c DECISION TABLE ============
dt_rows = [("1", "10 علب أو أقل", "وصل", "نسجل الطلب ونرسل رسالة التأكيد", '<span class="st ok">مؤكد</span>'),
           ("2", "10 علب أو أقل", "لم يصل بعد", "نرسل طريقة الدفع وننتظر", '<span class="st pay">بانتظار الدفع</span>'),
           ("3", "10 علب أو أقل", "لم يصل خلال يوم", "نلغي الطلب ونبلغ العميل", '<span class="st can">ملغى</span>'),
           ("4", "أكثر من 10 علب", "لا يهم الآن", "نرسل الطلب إلى سارة لتراجعه أولًا", '<span class="st rev">بانتظار المراجعة</span>')]
cols = "26px 1.05fr 1.05fr 1.9fr 1.25fr"
dt = ('<div class="tbl">' +
      f'<div class="tr th" style="grid-template-columns:{cols}"><span>#</span><span>الكمية</span><span>المبلغ</span><span>ماذا نفعل؟</span><span>حالة الطلب</span></div>' +
      "".join(f'<div class="tr" style="grid-template-columns:{cols}"><span class="o" style="font-weight:900">{a}</span><span class="k">{b}</span><span class="k">{c}</span><span>{d}</span><span>{e}</span></div>'
              for a, b, c, d, e in dt_rows) + '</div>')
p13 = f'''<div class="body">
{eyebrow(3, "صمّم الطريقة الجديدة", "Future State")}
<h1>جدول القرار: <em>لكل حالة جواب</em></h1>
<p class="lead">عندما تكثر الشروط، يصعب أن نتابعها في الرسم. جدول القرار يكتبها بشكل مرتب: كل سطر حالة واحدة، وبجانبها ما نفعله.</p>
<div class="tagrow">{tag("concept")}</div>
{concept("جدول القرار", "Decision Table", "جدول يوضح ماذا نفعل في كل حالة. نقرأ الشروط في السطر، فنعرف الإجراء والنتيجة.")}
<div class="keyidea"><b>تذكّر الجزء الأول:</b> هذه هي «الشروط» من القطع الخمس، وهي نفسها فكرة «الأتمتة القائمة على القواعد» (صفحة 13): إذا تحقق الشرط، ينفّذ النظام الإجراء.</div>
{dt}
<div class="sm" style="margin-top:4px"><b style="color:#141413">«لا يهم الآن» في السطر 4:</b> الطلب الكبير يتوقف عند سارة قبل أن نطلب الدفع، فلا ننظر إلى المبلغ بعد. وإذا وافقت سارة، يكمل الطلب من السطر 2.</div>
<div class="tagrow" style="margin-top:12px">{tag("tip")}</div>
<div class="tipcard">اقرأ كل سطر كأنه جملة: <b>إذا كانت الكمية 10 علب أو أقل، ووصل المبلغ، نسجل الطلب ونرسل رسالة التأكيد.</b></div>
<div class="tagrow">{tag("tech").replace("مثال تقني", "مثال تطبيقي")}</div>
<div class="lifecard" style="padding:12px 20px"><div class="txt">عميل طلب 7 علب، وحوّل المبلغ بعد ساعتين. أي سطر ينطبق على طلبه؟ وما حالته؟</div>
<div class="o" style="font-weight:900;font-size:12.5px">الحل في صفحة الإجابات (صفحة {ANS_PAGE})</div></div>
</div>'''
pages.append(page(p13, SEC + " / 03", 13, key=("03", "م")))

# ============ 14. TOPIC 4a SWIMLANE ============
SW, SH, LW = 690, 330, 74
lanes = [("العميل", "user"), ("النظام", "zap"), ("سارة", "user")]
colw = (SW - LW) / 6
cx = [SW - LW - colw * (i + 0.5) for i in range(6)]
ly = [55, 165, 275]
steps = [(0, 0, "يملأ النموذج ويرسله"), (1, 1, "يعطي الطلب رقمًا، ويرسل طريقة الدفع"), (2, 0, "يحوّل المبلغ"),
         (3, 2, "تتأكد من وصول المبلغ إلى حسابها"), (4, 1, "يغيّر الحالة إلى «مؤكد» ويرسل رسالة التأكيد"), (5, 0, "تصله رسالة التأكيد")]
BW, BH = 92, 66
lane_bg = "".join(f'<div style="position:absolute;left:0;width:{SW - LW - 4}px;top:{i*110 + (0 if i==0 else 2)}px;height:{108 if i<2 else 108}px;'
                  f'background:{"#e5dfd3" if i%2==0 else "#ece7de"};border-radius:{"14px 0 0 0" if i==0 else ("0 0 0 14px" if i==2 else "0")}"></div>'
                  for i in range(3))
lane_lbl = "".join(f'<div style="position:absolute;right:0;width:{LW}px;top:{i*110 + (0 if i==0 else 2)}px;height:108px;background:#141413;color:#fff;'
                   f'border-radius:{"0 14px 0 0" if i==0 else ("0 0 14px 0" if i==2 else "0")};display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;font-weight:900;font-size:12.5px">'
                   f'{icon(ic, "#ff5a1f", size=16)}{nm}</div>' for i, (nm, ic) in enumerate(lanes))
boxes = "".join(f'<div style="position:absolute;left:{cx[c]-BW/2:.0f}px;top:{ly[l]-BH/2:.0f}px;width:{BW}px;height:{BH}px;background:#fff;border:1.6px solid #141413;'
                f'border-radius:8px;display:flex;align-items:center;justify-content:center;text-align:center;font-size:10.4px;font-weight:800;line-height:1.45;padding:4px 6px">{t}</div>'
                for c, l, t in steps)
nums = "".join(f'<div style="position:absolute;left:{cx[c]+BW/2-9:.0f}px;top:{ly[l]-BH/2-9:.0f}px;width:18px;height:18px;border-radius:50%;background:#ff5a1f;'
               f'color:#141413;font-size:10px;font-weight:900;display:grid;place-items:center">{c+1}</div>' for c, l, t in steps)
paths = []
for a, b in zip(steps, steps[1:]):
    (c1, l1, _), (c2, l2, _) = a, b
    x = cx[c1]
    y0 = ly[l1] + (BH / 2 if l2 > l1 else -BH / 2)
    paths.append([(round(x), round(y0)), (round(x), ly[l2]), (round(cx[c2] + BW / 2 + 1), ly[l2])])
sw_ar = fc_arrows(paths, SW, SH, orange_idx=tuple(range(5)))
swim = f'<div class="fc" style="width:{SW}px;height:{SH}px">{lane_bg}{lane_lbl}{sw_ar}{boxes}{nums}</div>'
p14 = f'''<div class="body">
{eyebrow(4, "حدّد من يفعل ماذا", "Roles and Responsibilities")}
<h1>من المسؤول عن <em>كل خطوة؟</em></h1>
<p class="lead">الخطوات الآن مرتبة. بقي أن نعرف من يقوم بكل خطوة: العميل، أم النظام، أم سارة؟ لهذا نستخدم مخطط المسارات.</p>
<div class="tagrow">{tag("concept")}</div>
{concept("مخطط المسارات", "Swimlane", "رسم مقسّم إلى صفوف، لكل شخص أو نظام صف خاص به. ترى فيه من يقوم بكل خطوة، ومتى ينتقل العمل من طرف إلى آخر.")}
<div style="margin-top:12px">{swim}</div>
<div class="sm" style="margin-top:6px;text-align:center">اقرأ الرسم من اليمين إلى اليسار، واتبع الأرقام.</div>
<div class="keyidea" style="margin-top:12px"><b>انتبه للأسهم التي تنتقل من صف إلى صف.</b> عندها ينتقل العمل من طرف إلى آخر، وهنا يحدث أغلب التأخير: انتظار العميل حتى يحوّل، أو انتظار سارة حتى تراجع حسابها.</div>
<p class="txt">ولاحظ أن سارة ما زالت في الرسم. النظام يقوم بالخطوات المتكررة، وهي تبقى صاحبة القرار، كما قلنا في الجزء الأول: الأتمتة لا تعني إلغاء دور الإنسان.</p>
<div class="tagrow">{tag("tip")}</div>
<div class="tipcard">اكتب لكل خطوة طرفًا واحدًا مسؤولًا عنها. إذا لم تحدد المسؤول، قد ينتظر كل طرف أن يقوم بها الآخر.</div>
</div>'''
pages.append(page(p14, SEC + " / 04", 14))

# ============ 15. TOPIC 4b FORM + STATUSES ============
fields = [("الاسم", "عبدالله", "يكتبه"),
          ("رقم الجوال", '<span class="ltr">0551234567</span>', "يكتبه، ويجب أن يكون 10 أرقام"),
          ("نوع المعمول", "تمر", "يختار من قائمة: تمر، فستق، جوز"),
          ("الكمية", "3 علب", "يختار رقمًا من 1 إلى 20"),
          ("موعد الاستلام", "الخميس، 4 مساءً", "يختار من المواعيد المتاحة فقط"),
          ("طريقة الاستلام", "توصيل", "يختار: من البيت، أو توصيل. إذا اختار التوصيل يظهر له سؤال عن العنوان")]
fc_cols = "1fr 1fr 2.1fr"
fields_html = ('<div class="tbl">' + f'<div class="tr th" style="grid-template-columns:{fc_cols}"><span>الخانة</span><span>مثال</span><span>كيف يدخلها العميل؟</span></div>' +
               "".join(f'<div class="tr" style="grid-template-columns:{fc_cols};padding:7px 16px"><span class="k">{a}</span><span>{b}</span><span>{c}</span></div>' for a, b, c in fields) + '</div>')
sts = [("rev", "بانتظار المراجعة", "طلب كبير ينتظر موافقة سارة."),
       ("pay", "بانتظار الدفع", "الطلب مقبول، والمبلغ لم يصل بعد."),
       ("ok", "مؤكد", "وصل المبلغ، وسُجّل الطلب."),
       ("can", "ملغى", "لن يُنفَّذ الطلب.")]
sts_html = '<div class="g4">' + "".join(f'<div class="lifecard" style="padding:12px 12px"><span class="st {c}">{n}</span><div class="sm" style="margin-top:7px;font-size:11.3px;color:#3d3b37">{d}</div></div>' for c, n, d in sts) + '</div>'
p15 = f'''<div class="body">
{eyebrow(4, "حدّد من يفعل ماذا", "Roles and Responsibilities")}
<h1>ماذا نطلب <em>من العميل؟</em></h1>
<p class="lead">في الجزء الأول تعرّفت على «المدخلات»: البيانات التي تحتاجها العملية. في مشروع سارة، المدخلات هي خانات النموذج.</p>
{fields_html}
<div class="tagrow" style="margin-top:10px">{tag("tip")}</div>
<div class="tipcard">اجعل العميل يختار من قائمة كلما استطعت. لو كتب كل عميل بطريقته، ستصلك «تمر» و«بالتمر» و«معمول تمر»، وكلها تعني الشيء نفسه.</div>
<h2>رقم الطلب</h2>
<p class="txt">رقم يعطيه النظام لكل طلب، ولا يتكرر أبدًا، مثل رقم الشحنة. به نعرف الطلب إذا تواصل معنا العميل لاحقًا.</p>
<h2 style="margin-top:6px">حالات الطلب</h2>
<p class="txt">في أي لحظة، يكون كل طلب في حالة واحدة من هذه الحالات الأربع:</p>
{sts_html}
<div class="tagrow" style="margin-top:10px">{tag("warn")}</div>
<div class="warncard">استخدم هذه الأسماء الأربعة نفسها في كل مكان: في الرسم، وفي الجدول، وفي رسائل العملاء. إذا أعطيت الحالة الواحدة اسمين، سيظن من يقرأ أنهما حالتان مختلفتان.</div>
</div>'''
pages.append(page(p15, SEC + " / 04", 15, key=("04", "ي")))

# ============ 16. TOPIC 5a EXCEPTIONS ============
exc = [("copy", "الطلب وصل مرتين", "ضغط العميل «إرسال» مرتين لأن الصفحة كانت بطيئة.",
        "إذا وصل طلبان من الجوال نفسه وبالتفاصيل نفسها خلال 10 دقائق، نسجل طلبًا واحدًا فقط.", "لا تتغير"),
       ("clock", "العميل يريد تغيير الموعد", "تذكّر العميل أن عنده موعدًا آخر يوم الخميس.",
        "يرسل رقم طلبه، ويختار موعدًا آخر من المواعيد المتاحة. يبقى رقم الطلب نفسه.", "لا تتغير"),
       ("doc", "العميل يريد الإلغاء بعد أن دفع", "تغيّرت خطط العميل بعد أن حوّل المبلغ.",
        "نتبع قاعدة مكتوبة يراها العميل قبل أن يطلب، مثل: من يلغي قبل الموعد بيومين يسترد المبلغ كاملًا. وسارة هي من تعيد المبلغ.", '<span class="st can">ملغى</span>'),
       ("msg", "رسالة التأكيد لم تصل", "اتصل العميل يقول إن رسالة التأكيد لم تصله، والسبب أنه كتب رقم جواله خطأً.",
        "تبحث سارة عن الطلب باسم العميل، وتصحّح الرقم، ويرسل النظام رسالة التأكيد مرة ثانية.", '<span class="st ok">مؤكد</span>')]
ICONS["copy"] = '<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3"/>'
exc_html = '<div class="g2">' + "".join(
    f'<div class="lifecard" style="padding:14px 18px">'
    f'<div style="display:flex;gap:10px;align-items:center;margin-bottom:8px"><div class="isq">{icon(i)}</div><h3 style="margin:0;font-size:14.5px">{t}</h3></div>'
    f'<div style="font-size:11.8px;line-height:1.75"><b>ماذا حدث؟</b> {a}</div>'
    f'<div style="font-size:11.8px;line-height:1.75;margin-top:4px"><b>ماذا نفعل؟</b> {b}</div>'
    f'<div style="font-size:11.8px;margin-top:6px;border-top:1px solid #d3ccbf;padding-top:6px"><b>حالة الطلب:</b> {s}</div></div>'
    for i, t, a, b, s in exc) + '</div>'
p16 = f'''<div class="body">
{eyebrow(5, "استعدّ للأخطاء", "Exceptions")}
<h1>ماذا لو حدث شيء <em>غير متوقع؟</em></h1>
<p class="lead">رسمنا الطريق المعتاد للطلب. لكن في الواقع تحدث مواقف تخرج عن هذا الطريق. إذا لم نفكر فيها الآن، فقد يتوقف العمل لاحقًا بسببها.</p>
<div class="tagrow">{tag("concept")}</div>
{concept("الاستثناء", "Exception", "موقف يخرج عن الطريق المعتاد في الرسم، ويحتاج إلى تصرف خاص.")}
<h2>أربعة مواقف في مشروع سارة</h2>
{exc_html}
<div class="tagrow" style="margin-top:14px">{tag("tip")}</div>
<div class="tipcard">اسأل في كل استثناء ثلاثة أسئلة: <b>ماذا نفعل؟</b> و<b>من يقوم بذلك؟</b> و<b>ما حالة الطلب بعدها؟</b></div>
</div>'''
pages.append(page(p16, SEC + " / 05", 16))

# ============ 17. TOPIC 5b TESTS + REQUIREMENTS ============
tests = [("طلب 3 علب، ووصل المبلغ في اليوم نفسه", '<span class="st ok">مؤكد</span>، ويستلم العميل رسالة تأكيد'),
         ("طلب 4 علب، ولم يصل المبلغ خلال يوم", '<span class="st can">ملغى</span>، ويستلم العميل رسالة بذلك'),
         ("طلب 15 علبة", '<span class="st rev">بانتظار المراجعة</span>، وتستلم سارة تنبيهًا'),
         ("الطلب نفسه وصل مرتين خلال دقيقة", "يُسجَّل طلب واحد فقط"),
         ("العميل يريد تغيير الموعد", "يختار موعدًا متاحًا، ويبقى رقم الطلب نفسه")]
tcols = "22px 1.35fr 1.65fr"
tests_html = ('<div class="tbl">' + f'<div class="tr th" style="grid-template-columns:{tcols}"><span>#</span><span>الموقف</span><span>النتيجة الصحيحة</span></div>' +
              "".join(f'<div class="tr" style="grid-template-columns:{tcols};padding:7px 16px"><span class="o" style="font-weight:900">{n+1}</span><span class="k">{a}</span><span>{b}</span></div>'
                      for n, (a, b) in enumerate(tests)) + '</div>')
reqs = ["يستقبل الطلب من النموذج، ولا يقبل نموذجًا فيه خانة فارغة.",
        "يعطي كل طلب رقمًا لا يتكرر.",
        "يرسل كل طلب فيه أكثر من 10 علب إلى سارة قبل طلب الدفع.",
        "لا يؤكد أي طلب قبل أن تتأكد سارة من وصول المبلغ.",
        "يلغي الطلب إذا لم يصل المبلغ خلال يوم، ويبلغ العميل."]
reqs_html = "".join(f'<div style="display:flex;gap:12px;padding:6px 0;border-bottom:1px solid #d8d2c6;font-size:12.5px;line-height:1.7">'
                    f'<span class="o" style="font-weight:900">{i+1:02d}</span><span>{r}</span></div>' for i, r in enumerate(reqs))
p17 = f'''<div class="body">
{eyebrow(5, "استعدّ للأخطاء", "Exceptions")}
<h1>جرّب تصميمك <em>على الورق</em></h1>
<p class="lead">قبل أن تبني أي شيء، اختبر رسمك بمواقف من الواقع. اقرأ الموقف، ثم تتبّع المخطط بإصبعك من البداية: هل وصلت إلى النتيجة الصحيحة؟</p>
{tests_html}
<div class="warncard" style="margin-top:8px;padding:10px 20px">إذا وصلت إلى نتيجة مختلفة، فالخطأ في الرسم. صحّحه الآن، فتصحيح الورق أسهل بكثير من تصحيح برنامج.</div>
<h2>اكتب ما يجب أن يفعله النظام</h2>
{concept("متطلبات النظام", "Requirements", "قائمة قصيرة بما يجب أن يفعله النظام، مكتوبة بجمل واضحة يمكن اختبارها.")}
{reqs_html}
<div class="tagrow" style="margin-top:12px">{tag("tip")}</div>
<div class="tipcard">اكتب كل متطلب بحيث تستطيع أن تختبره، ثم تجيب: هل تحقق؟ «نعم» أو «لا». جملة «النظام سهل» لا يمكن اختبارها، أما «يرسل رسالة التأكيد خلال دقيقة» فيمكن اختبارها.</div>
</div>'''
pages.append(page(p17, SEC + " / 05", 17, key=("05", "م")))

# ============ 18. SUMMARY ============
p18 = f'''
{lshape_svg(52, 104, 690, 935, 424, 292, 44)}
<div style="position:absolute;right:52px;top:118px;width:400px">
  <span class="pill">نهاية الفصل الثاني</span>
  <div style="font-size:40px;font-weight:900;line-height:1.3;margin-top:12px">حصيلة الفصل <span class="o">في<br>صفحة</span></div>
  <p class="lead" style="margin-top:8px">من رسائل متفرقة على واتساب إلى خطة واضحة على الورق. هذه أهم الأدوات التي استخدمتها في هذا الفصل.</p>
</div>
<div style="position:absolute;left:52px;width:266px;top:250px;text-align:center;font-size:12px;font-weight:800;color:#8d897f">خمس خطوات رسمت بها خطتك</div>
<div style="position:absolute;right:88px;left:88px;top:432px;color:#fff">
  <div class="dk2" style="padding:14px 18px;font-size:12.5px;line-height:1.9;color:#d9d4ca">
    <div><b class="o">مخطط الوضع الحالي (As-Is):</b> رسم يوضح خطوات العمل كما تحدث اليوم.</div>
    <div><b class="o">مخطط الوضع الجديد (To-Be):</b> رسم يوضح كيف ستعمل الخطوات بعد التحسين.</div>
  </div>
  <div style="font-size:12px;font-weight:800;color:#a9a49a;margin:18px 0 8px">خطوات التصميم</div>
  {plainchips([f'<span class="o">{i+1:02d}</span> {t}' for i, t in enumerate(topics)])}
  <div style="font-size:12px;font-weight:800;color:#a9a49a;margin:18px 0 8px">رتّب قبل أن تؤتمت</div>
  {chips(["احذف", "بسّط", "وحّد", "أتمت"], dark=True)}
  <div style="font-size:12px;font-weight:800;color:#a9a49a;margin:18px 0 8px">أدوات استخدمتها</div>
  {plainchips(["سؤال «لماذا؟» المتكرر", "جدول القرار", "مخطط المسارات", "حالات الطلب", "مواقف التجربة", "متطلبات النظام"])}
</div>
<div style="position:absolute;left:96px;right:96px;top:800px">{dominoes(8, 2, uid="sm")}</div>
'''
pages.append(page(p18, SEC + " / الحصيلة", 18))

# ============ 19. PRACTICAL (LOCKED) ============
krow = "".join(f'<div class="dk2" style="display:flex;align-items:center;gap:14px;padding:11px 18px;margin-bottom:6px">'
               f'<span class="o" style="font-weight:900;font-size:12px">{i+1:02d}</span><span style="font-weight:900;font-size:13.5px;flex:1">{t}</span>'
               f'<span style="font-size:11.5px;font-weight:800;color:#a9a49a">صفحة <span class="o">{KEYP[i+1]:02d}</span></span></div>'
               for i, t in enumerate(topics))
p19 = f'''
{lshape_svg(52, 104, 690, 935, 424, 230, 44)}
<div style="position:absolute;right:52px;top:118px;width:400px">
  <span class="pill">التطبيق العملي</span>
  <div style="font-size:36px;font-weight:900;line-height:1.3;margin-top:12px">صمّم سير عمل <span class="o">لمهمة من حياتك</span></div>
  <p class="lead" style="margin-top:6px;line-height:1.85">تطبّق فيه خطوات هذا الجزء على مهمة تختارها أنت. مقفل حتى تنهي المواضيع الخمسة.</p>
</div>
<div style="position:absolute;left:52px;width:266px;top:160px;display:flex;flex-direction:column;align-items:center;gap:10px">
  <div style="width:92px;height:92px;border-radius:24px;background:#ff5a1f;display:grid;place-items:center">{icon("lock", "#141413", 2.4, 40)}</div>
  <div style="font-size:12px;font-weight:800;color:#8d897f">مقفل</div>
</div>
<div style="position:absolute;right:88px;left:88px;top:370px;color:#fff">
  <div style="font-size:12px;font-weight:800;color:#a9a49a;margin-bottom:10px">المفاتيح الخمسة: حرف في أسفل آخر صفحة من كل موضوع</div>
  {krow}
  <div class="orangecard" style="margin-top:14px"><div style="font-size:11px;font-weight:800;color:#5a2410">كيف تفتحه؟</div>
  <div style="font-size:17px;font-weight:900;margin-top:4px;line-height:1.6">اجمع الحروف الخمسة بالترتيب، وافتح التطبيق العملي في الموقع، واكتب الكلمة.</div></div>
  <div style="background:#f2efe8;border-radius:14px;padding:11px 18px;margin-top:10px;display:flex;align-items:center;justify-content:space-between;color:#141413">
    <span class="ltr" style="font-size:11.5px;font-weight:800">academy.ramz.net.sa/memos/automation-from-zero/part-2/#practice</span>{arrowL()}</div>
  <div style="font-size:11.5px;color:#a9a49a;margin-top:10px;line-height:1.8">تقرأ في الموقع؟ يُفتح تلقائيًا عندما تحدد المواضيع الخمسة «منتهية».<br>وتجد ورقة العمل في الصفحة التالية، لتطبع ما تحتاجه.</div>
</div>
<div style="position:absolute;left:150px;right:150px;top:836px">{dominoes(8, 2, uid="pr")}</div>
'''
pages.append(page(p19, "التطبيق العملي", 19))

# ============ 20. WORKSHEET ============
def box(label, h, extra=""):
    return (f'<div style="border:1.5px dashed #b9b2a4;border-radius:12px;padding:7px 12px;height:{h}px;{extra}">'
            f'<div style="font-size:11px;font-weight:900;color:#ff5a1f">{label}</div></div>')
def table_blank(headers, n, cols):
    hh = f'<div class="tr th" style="grid-template-columns:{cols};padding:7px 14px">' + "".join(f'<span>{h}</span>' for h in headers) + '</div>'
    rr = "".join(f'<div class="tr" style="grid-template-columns:{cols};background:transparent;border:1.5px dashed #b9b2a4;height:30px;padding:0 14px;margin-bottom:4px">' +
                 "".join('<span></span>' for _ in headers) + '</div>' for _ in range(n))
    return '<div class="tbl">' + hh + rr + '</div>'
p20 = f'''<div class="body">
{eyebrow_dot("التطبيق العملي")}
<h1 style="margin-bottom:4px">ورقة <em>العمل</em></h1>
<p class="txt" style="font-size:12.3px;line-height:1.85">اطبع هذه الصفحة أو انقلها إلى دفترك. اختر مهمة تتكرر في حياتك، مثل: جمع مبلغ رحلة الفصل إن كنت طالبًا، أو طلبات الإجازة في فريقك إن كنت موظفًا، أو حجز مواعيد العملاء إن كان لديك مشروع.</p>
<div class="g3">{box("المهمة", 54)}{box("البداية", 54)}{box("النهاية", 54)}</div>
<div class="g5" style="margin-top:8px">{box("المحفّز", 58)}{box("المدخلات", 58)}{box("الشروط", 58)}{box("الإجراء", 58)}{box("المخرج", 58)}</div>
<div class="g2" style="margin-top:8px">{box("ارسم الوضع الحالي (As-Is)", 290)}{box("ارسم الوضع الجديد (To-Be)", 290)}</div>
<div style="margin-top:8px">{box("اسأل «لماذا؟» حتى تصل إلى السبب", 96)}</div>
<div class="g2" style="margin-top:10px">
  <div><div style="font-size:11px;font-weight:900;color:#ff5a1f;margin-bottom:5px">جدول القرار</div>{table_blank(["الشرط", "ماذا نفعل؟", "النتيجة"], 3, "1fr 1.3fr 1fr")}</div>
  <div><div style="font-size:11px;font-weight:900;color:#ff5a1f;margin-bottom:5px">مواقف التجربة</div>{table_blank(["الموقف", "النتيجة الصحيحة"], 3, "1fr 1fr")}</div>
</div>
</div>'''
pages.append(page(p20, "التطبيق العملي", 20))

# ============ 21. QUIZ ============
quiz = [("البداية والنهاية", "في مشروع سارة، متى تبدأ العملية؟ ومتى تنتهي؟"),
        ("الأشكال", "ما الشكل الذي نرسم به القرار؟ وما الشكل الذي نرسم به البداية والنهاية؟"),
        ("السبب أولًا", "لاحظت سارة أنها تسأل العملاء عن الموعد كثيرًا. هل تبدأ بأتمتة الرد على العملاء، أم بالبحث عن السبب؟ ولماذا؟"),
        ("حساب", "مخبز صغير يستقبل 50 طلبًا في الأسبوع، ومراجعة كل طلب تأخذ 4 دقائق، و10 طلبات منها تحتاج 3 دقائق إضافية. كم دقيقة يقضي المخبز في الطلبات كل أسبوع؟"),
        ("الترتيب", "رتّب هذه الخطوات: أتمت، احذف، وحّد، بسّط."),
        ("جدول القرار", "طلب فيه 6 علب، ولم يصل المبلغ بعد. ما حالة الطلب؟"),
        ("مخطط المسارات", "لماذا ننتبه للأسهم التي تنتقل من صف إلى صف؟"),
        ("الاستثناءات", "ضغط عميل زر «إرسال» مرتين. كيف نمنع تسجيل طلبين؟")]
quiz_html = '<div style="display:flex;flex-direction:column;gap:10px">' + "".join(
    f'<div class="lifecard" style="padding:15px 20px;border-right:4px solid #ff5a1f;border-radius:14px;display:grid;grid-template-columns:150px 1fr;gap:16px;align-items:center">'
    f'<div style="font-size:13px;font-weight:900"><span class="o">{i+1:02d}</span> | {t}</div>'
    f'<div class="txt" style="font-size:12.8px;line-height:1.8">{q}</div>'
    f'</div>' for i, (t, q) in enumerate(quiz)) + '</div>'
p21 = f'''<div class="body">
{eyebrow_dot("اختبر فهمك")}
<h1>هل فهمت <em>الفكرة؟</em></h1>
<p class="lead">أجب بكلماتك. لا يلزم أن تطابق إجابتك إجابتنا حرفيًا، المهم أن تكون الفكرة صحيحة.</p>
{quiz_html}
<div class="outcard" style="margin-top:14px;display:flex;gap:12px;align-items:center"><div class="isq o">{icon("pencil", "#141413")}</div>
<div class="txt"><b>اختبر رسمك أنت:</b> ارجع إلى ورقة العمل واسأل: هل لكل مسار في الرسم نهاية؟ وهل لكل خطوة طرف واحد مسؤول عنها؟</div></div>
</div>'''
pages.append(page(p21, "اختبر فهمك", 21))

# ============ 22. ANSWERS ============
ans = [("01", "تبدأ عند وصول طلب العميل، وتنتهي عندما يصبح الطلب مؤكدًا أو ملغى."),
       ("02", "القرار: المعيّن. البداية والنهاية: الشكل البيضاوي."),
       ("03", "تبحث عن السبب أولًا. لو أتمتت الرد فقط، ستبقى الطلبات تصلها ناقصة، وكل ما سيتغير أنها سترد أسرع."),
       ("04", eq("50 × 4 = 200") + " دقيقة<br>" + eq("10 × 3 = 30") + " دقيقة<br>المجموع: 230 دقيقة."),
       ("05", "احذف، ثم بسّط، ثم وحّد، ثم أتمت."),
       ("06", '<span class="st pay">بانتظار الدفع</span> (السطر 2 في جدول القرار).'),
       ("07", "لأن العمل ينتقل عندها من طرف إلى آخر، وعند هذا الانتقال يحدث أغلب التأخير."),
       ("08", "إذا وصل طلبان من الجوال نفسه وبالتفاصيل نفسها خلال 10 دقائق، نسجل طلبًا واحدًا فقط."),
       ("صفحة 10", eq("30 × 3 = 90") + " دقيقة، أي ساعة ونصف."),
       ("صفحة 13", 'الكمية 7 علب (10 أو أقل)، والمبلغ وصل قبل أن يمر يوم، فهو السطر 1: <span class="st ok">مؤكد</span>.')]
ans_html = "".join(f'<div style="background:#e5dfd3;border-radius:13px;padding:9px 18px;margin-bottom:6px;display:grid;grid-template-columns:70px 1fr;gap:10px;align-items:center">'
                   f'<span class="o" style="font-weight:900;font-size:{14 if len(k)==2 else 12}px">{k}</span><span style="font-size:12.5px;line-height:1.75">{v}</span></div>' for k, v in ans)
p22 = f'''<div class="body">
{eyebrow_dot("مفتاح الإجابات")}
<h1>قارن <em>إجاباتك</em></h1>
<p class="lead">هذه إجابات نموذجية. إذا كتبت إجابتك بكلمات مختلفة وكانت تؤدي المعنى نفسه، فهي صحيحة.</p>
<div class="sm" style="font-weight:800;margin-bottom:8px">أسئلة «اختبر فهمك»</div>
{ans_html.replace('<div style="background:#e5dfd3;border-radius:13px;padding:9px 18px;margin-bottom:6px;display:grid;grid-template-columns:70px 1fr;gap:10px;align-items:center"><span class="o" style="font-weight:900;font-size:12px">صفحة 10', '<div class="sm" style="font-weight:800;margin:14px 0 8px">تمارين داخل الفصل</div><div style="background:#e5dfd3;border-radius:13px;padding:9px 18px;margin-bottom:6px;display:grid;grid-template-columns:70px 1fr;gap:10px;align-items:center"><span class="o" style="font-weight:900;font-size:12px">صفحة 10')}
</div>'''
pages.append(page(p22, "مفتاح الإجابات", 22))

# ============ 23. PART 3 TEASER ============
p23 = f'''
{lshape_svg(52, 104, 690, 935, 424, 212, 44)}
<div style="position:absolute;right:52px;top:118px;width:400px">
  <span class="pill"><b>03</b> من 03</span>
  <div style="font-size:42px;font-weight:900;line-height:1.3;margin-top:12px">الجزء <span class="o">الثالث</span></div>
  <p class="lead" style="margin-top:6px">من مذكرة أتمتة الأعمال من الصفر</p>
</div>
<div style="position:absolute;left:52px;width:266px;top:140px;text-align:center">
  <div style="font-size:118px;font-weight:900;color:#ff5a1f;line-height:1">03</div>
  <div style="font-size:12px;font-weight:800;color:#8d897f;margin-top:10px">الجزء القادم</div>
</div>
<div style="position:absolute;right:88px;left:88px;top:352px">
  <div class="orangecard"><div style="font-size:11px;font-weight:800;color:#5a2410">شغّل</div>
  <div style="font-size:17px;font-weight:900;margin-top:4px;line-height:1.6">في الجزء الثالث نأخذ المخطط الذي رسمته، ونحوّله إلى أتمتة تعمل.</div></div>
  <div style="color:#a9a49a;font-size:12px;font-weight:700;margin-top:14px;line-height:1.9">احتفظ بورقة العمل التي صممتها، فستحتاج إليها في الجزء الثالث.</div>
</div>
<div style="position:absolute;left:80px;right:80px;top:700px">{dominoes(8, 3, uid="t3")}</div>
'''
pages.append(page(p23, "الجزء الثالث", 23))

# ============ 24. BACK COVER ============
p24 = f'''
<div style="position:absolute;inset:34px;border-radius:48px;background:linear-gradient(160deg,#252523,#121211)"></div>
<div style="position:absolute;left:0;right:0;top:430px;text-align:center;color:#fff">
  <img src="img/logo.png" style="width:118px;height:118px">
  <div style="font-size:25px;font-weight:900;margin-top:26px;line-height:1.6">«هنا لا تكتفِ بما تعلمته... <span class="o">بل اصنع طريقك<br>وابتكر.</span>»</div>
  <div style="font-size:17px;font-weight:900;margin-top:18px">أكاديمية رمـز</div>
  <div style="font-size:11px;font-weight:700;color:#8d897f;margin-top:6px">أتمتة الأعمال من الصفر · الجزء الثاني · إعداد فريق أكاديمية رمـز · الإصدار الأول</div>
</div>
'''
pages.append(page(p24, hdr=False))

html = f'''<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<title>أتمتة الأعمال من الصفر · الجزء الثاني · أكاديمية رمـز</title>
<style>{CSS}</style></head><body>{"".join(pages)}</body></html>'''
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "part2.html")
open(out, "w", encoding="utf-8").write(html)
print("pages:", len(pages))
