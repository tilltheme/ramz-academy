// أكاديمية رمـز — the memos and their parts, in one place.
// Every page (home, memos, memo) builds its lists from this file, so a new memo or a new part is one entry
// here plus its folder: memos/<slug>/part-<n>/ (index.html to read, book.html, the PDF).
// A part without `read` is listed as not yet published. Paths are relative to the site root.
// Only facts the client gave: nothing here is invented.
window.CATALOG = {
  // readers' login on the site: false = no «تسجيل الدخول» anywhere (the owner, 23 Dec: off while the page is redesigned)
  login: false,
  // the academy's links — leave '' to keep a button hidden; fill a URL and its button appears everywhere
  links: {
    social: '',      // «تابع آخر أخبارنا على منصات التواصل»
    community: '',   // «انضم إلى مجتمعاتنا»
    ramzNews: '',    // «تابع آخر أخبار رمـز»
    partner: ''      // «انضم إلى رمـز كشريك تقني»
  },
  memos: [
    {
      slug: 'automation-from-zero',
      kind: 'الدليل العملي',
      title: 'أتمتة الأعمال',
      titleHl: 'من الصفر',
      short: 'مذكرة الأتمتة',
      sub: 'من المهام المتكررة إلى <b>سير عمل ذكي</b> خطوة بخطوة',
      author: 'فريق أكاديمية رمـز',
      level: 'مستوى تأسيسي',
      cover: 'memos/automation-from-zero/cover.png',
      steps: [['اكتشف', 'المهام القابلة للأتمتة'], ['صمّم', 'سير العمل بكفاءة'], ['شغّل', 'نفّذ أول أتمتة لك']],
      about: [
        'تبدأ معك من نواة الفكرة، وتمضي بك إلى أمثلة واقعية وتمارين مصمّمة بدقّة، إلى أن تبني مشروعك، وترى إلى أي مدى يأخذك في ابتكار مسارك الخاص.',
        'جمعنا لك فيها <span class="hl">زبدة المعرفة من أول سطر إلى أول مشروع عملي.</span>'
      ],
      // three parts, two or three chapters each
      parts: [
        {
          n: 1, name: 'الجزء الأول',
          chapters: ['من المهمة المتكررة إلى الأتمتة'],
          pages: 19,
          // estimated: ~1,750 words to read (≈150 words a minute, with diagrams) and the 8 steps of the practice on the phone
          minutes: 15, practiceMinutes: 10,
          // what the reader can do after this part — one line per topic, then the practice
          skills: ['تحديد المهام التي تستحق الأتمتة', 'فهم القطع الخمس لسير العمل', 'قراءة المخطط الانسيابي وأشكاله',
            'التمييز بين أنواع الأتمتة', 'التفريق بين الأتمتة والذكاء الاصطناعي والتحوّل الرقمي', 'بناء أول أتمتة على جوالك'],
          // the reading page's topics in order; each one, marked finished, gives a letter, and the five spell «انطلق»
          topics: ['مقدمة في أتمتة الأعمال', 'المهام المتكررة وفرص الأتمتة', 'مكونات سير العمل', 'أنواع الأتمتة', 'الفرق بين الأتمتة والذكاء الاصطناعي'],
          keys: ['ا', 'ن', 'ط', 'ل', 'ق'],
          // where this browser keeps the reader's progress (localStorage, «ramz-academy:» + the name); «تقدّمي» reads it
          store: { done: 'done', open: 'practiceOpen' },
          read: 'memos/automation-from-zero/part-1/index.html',
          book: 'memos/automation-from-zero/part-1/book.html',
          pdf: 'memos/automation-from-zero/part-1/automation-from-zero-part-1.pdf'
        },
        {
          // ready, not published yet (owner, 23 Dec: the login first, then part 2). To publish: delete «soon: true», put
          // part-2/ back in sitemap.xml and drop its «noindex».
          soon: true,
          n: 2, name: 'الجزء الثاني',
          chapters: ['من الفكرة إلى المخطط'],
          pages: 24,
          // estimated like part 1: ~1,860 words of reading plus «اختبر فهمك», with more charts and tables; the practice is a whole design on paper
          minutes: 20, practiceMinutes: 30,
          skills: ['رسم الوضع الحالي لأي عملية', 'الوصول إلى سبب المشكلة بسؤال «لماذا؟» المتكرر', 'حساب الوقت قبل التحسين وبعده',
            'تصميم الطريقة الجديدة وجدول القرار', 'تحديد المسؤول عن كل خطوة بمخطط المسارات', 'الاستعداد للاستثناءات وكتابة متطلبات النظام',
            'تصميم سير عمل لمهمة من حياتك على الورق'],
          topics: ['ارسم الوضع الحالي', 'ابحث عن سبب المشكلة', 'صمّم الطريقة الجديدة', 'حدّد من يفعل ماذا', 'استعدّ للأخطاء'],
          keys: ['ت', 'ص', 'م', 'ي', 'م'],   // «تصميم», printed in the PDF at the foot of pages 8, 10, 13, 15 and 17
          store: { done: 'done:automation-from-zero:2', open: 'practiceOpen:automation-from-zero:2' },
          read: 'memos/automation-from-zero/part-2/index.html',
          pdf: 'memos/automation-from-zero/part-2/automation-from-zero-part-2.pdf'
        },
        { n: 3, name: 'الجزء الثالث' }
      ],
      // short lines, word for word from the memo: [the line, the part to colour, where in the memo]
      quotes: [
        ['مو كل مهمة تتكرر تحتاج أتمتة!', 'تحتاج أتمتة!', 'الفصل الأول'],
        ['ليس الهدف أتمتة كل شيء، بل أتمتة ما يستحق.', 'بل أتمتة ما يستحق.', 'الفصل الأول'],
        ['لا تنتظر أن تتغير الأشياء من حولك، كن أنت القطعة التي تبدأ التغيير.', 'كن أنت القطعة التي تبدأ التغيير.', 'عبارة الفصل الأول'],
        ['بدل أن تنفّذ الخطوات المتكررة بنفسك كل مرة، تُعدّ النظام لينفّذها عنك.', 'تُعدّ النظام لينفّذها عنك.', 'الفصل الأول'],
        ['هنا لا تكتفِ بما تعلمته… بل اصنع طريقك وابتكر.', 'بل اصنع طريقك وابتكر.', 'دليل التعلّم']
      ]
    }
  ]
};
