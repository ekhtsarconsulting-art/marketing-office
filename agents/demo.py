"""بيانات تجريبية (أسماء وهمية) لمعاينة الشاشة قبل ربط Gemini."""
from datetime import datetime, timedelta, timezone

import store

TEAM_IDS = ["bdm", "research", "tender", "leadgen", "intel", "qualify", "outreach", "crm"]


def build(users):
    n = datetime.now(timezone.utc)
    t = lambda m: (n - timedelta(minutes=m)).isoformat()
    s = store.empty_state()
    s["run_count"] = 12
    s["demo"] = True
    s["next_run_at"] = (n + timedelta(minutes=95)).isoformat()
    s["last_run"] = {"at": t(25), "gemini_calls": 7}
    s["agents"] = {
        "bdm": {"status": "idle", "task": "يراجع 3 فرص قوية و2 مسودة", "done": 12},
        "research": {"status": "idle", "task": "آخر قراءة: 18 خبرًا جديدًا", "done": 140},
        "tender": {"status": "idle", "task": "آخر رصد: 4 منافسات جديدة", "done": 31},
        "leadgen": {"status": "idle", "task": "آخر دورة: 6 عملاء محتملين", "done": 58},
        "intel": {"status": "idle", "task": "آخر بحث: 2 جهات", "done": 14},
        "qualify": {"status": "idle", "task": "آخر تقييم: 3 فرص قوية", "done": 58},
        "outreach": {"status": "idle", "task": "2 مسودة بانتظار موافقتك", "done": 9},
        "crm": {"status": "idle", "task": "القائمة فيها 4 عملاء", "done": 58},
        "whatsapp": {"status": "idle", "task": "ترد على عملاء الواتساب فور وصول رسائلهم", "done": 0},
    }
    acts = [
        ("bdm", "يبدأ الدورة رقم 12 ويوزع المهام على الفريق", "info"),
        ("research", "تقرأ أخبار المشاريع العقارية والإنشائية الجديدة", "info"),
        ("research", "وجدت 18 خبرًا جديدًا عن مشاريع محتملة", "result"),
        ("tender", "يرصد المنافسات الحكومية المطروحة (اعتماد، الأمانات، البلديات)", "info"),
        ("tender", "رصدت 4 خبر منافسة جديد", "result"),
        ("leadgen", "تستخرج العملاء المحتملين من 22 خبرًا", "info"),
        ("leadgen", "حددت 6 عملاء محتملين", "result"),
        ("crm", "أضفت 4 عملاء جدد (المجموع 4)", "result"),
        ("qualify", "قيّمت 4 عملاء، منهم 3 باهتمام مرتفع", "result"),
        ("intel", "يبحث عن أصحاب القرار في «شركة الأفق للتطوير (مثال)»", "info"),
        ("intel", "«شركة الأفق للتطوير (مثال)»: وجدت 2 من أصحاب القرار", "result"),
        ("outreach", "جهزت 2 مسودة بانتظار موافقتك", "result"),
        ("bdm", "انتهت الدورة: 3 فرص قوية، 2 مسودة بانتظارك", "result"),
    ]
    s["activity"] = [{"t": t(40 - i * 2), "agent": a, "text": x, "kind": k} for i, (a, x, k) in enumerate(acts)]
    s["leads"] = [
        {"id": "d1", "name": "شركة الأفق للتطوير (مثال)", "type": "developer", "project": "مجمع سكني 40 فيلا شمال الرياض",
         "city": "الرياض", "signal": "أعلنت شراء أرض وبدء التخطيط، تحتاج تصميمًا ورخصًا", "services": ["التصميم المعماري والإنشائي", "استخراج رخص البناء (بلدي) وتعديلها"],
         "source_url": "https://example.com", "source_title": "خبر تجريبي", "website": "https://example.com", "score": 86, "interest": "مرتفع",
         "score_reason": "مشروع في مرحلة مبكرة وحجم مناسب", "stage": "drafted", "intel_done": True,
         "decision_makers": [{"name": "م. أحمد (مثال)", "title": "الرئيس التنفيذي", "linkedin": "", "source": "https://example.com"},
                             {"name": "م. سعد (مثال)", "title": "مدير المشاريع", "linkedin": "", "source": "https://example.com"}],
         "contact": {"email": "info@example.com", "phone": ""},
         "draft": {"to_name": "م. أحمد", "email_subject": "دعم مشروعكم السكني شمال الرياض بالتصميم والرخص",
                   "email_body": "السلام عليكم م. أحمد،\n\nاطلعنا على إعلانكم عن مشروع المجمع السكني شمال الرياض، ونود أن نعرض دعمنا في التصميم المعماري والإنشائي واستخراج رخص البناء عبر بلدي بسرعة ووضوح.\n\nهل يناسبكم اتصال قصير هذا الأسبوع لنستعرض خبرتنا في مشاريع مشابهة؟\n\nمع التحية،\nفريق مكتب الاستشارات الهندسية",
                   "linkedin_note": "م. أحمد، تهانينا على مشروعكم الجديد شمال الرياض. نحن مكتب استشارات هندسية متخصص في التصميم والرخص، ويسعدنا التواصل.",
                   "whatsapp": "السلام عليكم، معكم مكتب الاستشارات الهندسية بخصوص مشروعكم شمال الرياض.", "created_at": t(5)},
         "created_at": t(30), "updated_at": t(5)},
        {"id": "d2", "name": "أمانة محافظة (مثال)", "type": "government", "project": "منافسة تصميم وإشراف حديقة عامة", "city": "القصيم",
         "signal": "طرحت منافسة خدمات استشارية صغيرة", "services": ["الإشراف الهندسي الميداني"], "source_url": "https://example.com",
         "source_title": "خبر تجريبي", "score": 72, "interest": "مرتفع", "score_reason": "منافسة بحجم مناسب", "stage": "qualified",
         "decision_makers": [], "created_at": t(28), "updated_at": t(20)},
        {"id": "d3", "name": "مؤسسة البناء الحديث للمقاولات (مثال)", "type": "contractor", "project": "فازت بعقد مبنى تجاري في جدة", "city": "جدة",
         "signal": "تحتاج مكتب إشراف أو تصميم تنفيذي", "services": ["الإشراف الهندسي الميداني"], "source_url": "https://example.com",
         "source_title": "خبر تجريبي", "score": 64, "interest": "متوسط", "score_reason": "قد يكون لديها استشاري معتمد", "stage": "drafted",
         "decision_makers": [{"name": "أ. فيصل (مثال)", "title": "مدير المشتريات", "linkedin": "", "source": "https://example.com"}], "intel_done": True,
         "draft": {"to_name": "أ. فيصل", "email_subject": "خدمات إشراف هندسي لمشروعكم التجاري في جدة",
                   "email_body": "السلام عليكم أ. فيصل،\n\nنبارك لكم ترسية مشروع المبنى التجاري في جدة. نقدم خدمات الإشراف الهندسي الميداني والتصميم التنفيذي، ونسعد بدعم فريقكم.\n\nهل يمكن ترتيب مكالمة قصيرة؟\n\nمع التحية،\nفريق مكتب الاستشارات الهندسية",
                   "linkedin_note": "أ. فيصل، مبارك ترسية مشروعكم في جدة. يسعدنا التواصل بخصوص الإشراف الهندسي.", "whatsapp": "", "created_at": t(5)},
         "created_at": t(26), "updated_at": t(5)},
        {"id": "d4", "name": "مالك فيلا خاصة (منشور عام، مثال)", "type": "individual", "project": "يبحث عن مكتب لتصميم فيلا واستخراج رخصة", "city": "الدمام",
         "signal": "منشور عام يطلب عروض أسعار", "services": ["التصميم المعماري والإنشائي"], "source_url": "https://example.com",
         "source_title": "بحث مباشر", "score": 55, "interest": "متوسط", "score_reason": "طلب مباشر لكن لا توجد بيانات تواصل كاملة", "stage": "qualified",
         "decision_makers": [], "created_at": t(24), "updated_at": t(20)},
    ]
    s["reports"] = [{"date": n.date().isoformat(), "text": "• 4 فرص جديدة اليوم، 3 منها بتقييم مرتفع.\n• الأولوية: شركة الأفق للتطوير (مشروع في مرحلة التصميم).\n• منافسة الأمانة تستحق تجهيز عرض فني.\n• توصية: راجع المسودتين وأرسلهما قبل نهاية اليوم."}]
    s["requests"] = [{"id": "demo1", "url": "https://haraj.com.sa/", "title": "ابغى مكتب هندسي يصمم لي فيلا (مثال)", "snippet": "أرض 600م في حي النرجس، أبي تصميم واستخراج رخصة",
                      "site": "haraj.com.sa", "need": "تصميم فيلا واستخراج رخصة بناء", "city": "الرياض", "service": "التصميم المعماري",
                      "reply": "السلام عليكم، نحن مكتب استشارات هندسية في الرياض نقدم التصميم واستخراج الرخص. يسعدنا نخدمك، تواصل معنا على الخاص.", "found_at": n.isoformat()}]
    store.save(s, users)
    print("تم إنشاء بيانات تجريبية")
