"""دورة عمل واحدة للفريق. يشغّلها GitHub Actions تلقائيًا كل ساعتين.

الاستخدام:
    GEMINI_API_KEY=... DASHBOARD_USERS="majed:كلمة_سر" python agents/run.py
    DASHBOARD_USERS="majed:كلمة_سر" python agents/run.py --demo   # بيانات تجريبية بدون Gemini
"""
import hashlib
import re
import time
import json
import os
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
import contacts  # noqa: E402
import etimad  # noqa: E402
import individuals  # noqa: E402
import gemini  # noqa: E402
import store  # noqa: E402

RIYADH = timezone(timedelta(hours=3))
RUN_INTERVAL_HOURS = int(os.environ.get("RUN_INTERVAL_HOURS", "2"))
TYPES = {"individual": "فرد", "developer": "شركة تطوير عقاري", "contractor": "شركة مقاولات", "government": "جهة حكومية", "other": "أخرى"}


# ======================= النطاق الجغرافي =======================
def _norm(text):
    t = re.sub(r"[\u064B-\u0652\u0640]", "", str(text or "").lower())
    return re.sub(r"[أإآ]", "ا", t)


def _tokens(text):
    """كلمات النص مع نسخ بلا حروف الجر والتعريف (بمصر، في الرياض، والرياض...)."""
    out = set()
    for w in re.findall(r"\w+", _norm(text)):
        out.add(w)
        for pre in ("وبال", "بال", "وال", "لل", "ال", "و", "ب", "ل", "ك"):
            if w.startswith(pre) and len(w) > len(pre) + 1:
                out.add(w[len(pre):])
    return out


SAUDI_WORDS = {_norm(x) for x in ("السعودية", "سعودي", "سعوديه", "saudi", "ksa")}
FOREIGN_WORDS = {_norm(x) for x in (
    "الامارات", "دبي", "ابوظبي", "الشارقة", "عجمان", "راس الخيمة", "مصر", "القاهرة", "الاسكندرية", "الجيزة",
    "الكويت", "قطر", "الدوحة", "البحرين", "المنامة", "عمان", "مسقط", "الاردن", "العراق", "بغداد",
    "لبنان", "بيروت", "سوريا", "اليمن", "السودان", "الخرطوم", "المغرب", "الجزائر", "تونس", "ليبيا",
    "تركيا", "اسطنبول", "باكستان", "الهند", "ماليزيا", "لندن", "بريطانيا", "امريكا",
    "dubai", "uae", "egypt", "cairo", "qatar", "kuwait", "oman", "bahrain", "jordan", "turkey", "london",
)}
RIYADH_WORDS = {_norm(x) for x in ("الرياض", "riyadh", "الدرعية", "الخرج", "القدية", "المزاحمية", "ضرما", "الدوادمي")}
SAUDI_CITY_WORDS = RIYADH_WORDS | {_norm(x) for x in (
    "جدة", "مكة", "المدينة", "المنورة", "الدمام", "الخبر", "الظهران", "الاحساء", "الهفوف", "القطيف", "الجبيل",
    "الطائف", "ابها", "خميس", "جازان", "نجران", "تبوك", "حائل", "بريدة", "عنيزة", "القصيم", "ينبع", "الباحة",
    "عرعر", "سكاكا", "الجوف", "رابغ",
)}


def is_riyadh(city):
    return bool(_tokens(city) & RIYADH_WORDS)


def verified_city(city, evidence):
    """نقبل المدينة فقط إذا كانت مكتوبة فعلًا في نص المصدر، وإلا «غير محدد» (لا تخمين)."""
    c = (city or "").strip()
    if not c or c == "غير محدد":
        return "غير محدد"
    ct = {w for w in _tokens(c) if len(w) > 2}
    return c if ct and (ct & _tokens(evidence)) else "غير محدد"


def lead_evidence(r):
    """النص الذي نتحقق منه: عنوان الخبر للأخبار، ووصف النتيجة للبحث المباشر."""
    st = r.get("source_title") or ""
    if st and st != "بحث مباشر":
        return st
    return " ".join(str(r.get(k) or "") for k in ("project", "signal"))


def in_saudi(row):
    """يقرر هل الجهة داخل السعودية. لا يخمّن: إن لم تُذكر الدولة نعتمد على المدينة والنص."""
    country, city = _tokens(row.get("country")), _tokens(row.get("city"))
    if country:
        # الدولة مذكورة صراحة
        return bool(country & SAUDI_WORDS) and not (city & FOREIGN_WORDS)
    if city & FOREIGN_WORDS:
        return False
    if city & SAUDI_CITY_WORDS:
        return True
    text = _tokens(" ".join(str(row.get(k) or "") for k in ("name", "project", "source_title")))
    return not (text & FOREIGN_WORDS)


def now():
    return datetime.now(timezone.utc)


def iso(dt=None):
    return (dt or now()).isoformat()


def lid(*parts):
    return hashlib.sha1("|".join(p or "" for p in parts).encode()).hexdigest()[:12]


class Office:
    def __init__(self, state):
        self.s = state
        for m in config.TEAM:
            default = "ترد على عملاء الواتساب فور وصول رسائلهم" if m["id"] == "whatsapp" else "في انتظار المهام"
            self.s["agents"].setdefault(m["id"], {"status": "idle", "task": default, "done": 0})

    def log(self, agent, text, kind="info"):
        self.s["activity"].append({"t": iso(), "agent": agent, "text": text, "kind": kind})
        print(f"[{agent}] {text}")

    def work(self, agent, task):
        a = self.s["agents"][agent]
        a.update(status="working", task=task, since=iso())
        self.log(agent, task)

    def rest(self, agent, task="أنهى مهامه في هذه الدورة", done=0):
        a = self.s["agents"][agent]
        a.update(status="idle", task=task, last_active=iso())
        a["done"] = a.get("done", 0) + done

    def fail(self, agent, err):
        self.s["agents"][agent].update(status="error", task=f"تعثّر: {str(err)[:120]}", last_active=iso())
        self.log(agent, f"تعثّر: {str(err)[:200]}", "error")

    # ---------------- أدوات ----------------
    def seen(self, key):
        return key in self.s["seen"]

    def mark(self, key):
        self.s["seen"].append(key)

    def find_lead(self, name):
        n = (name or "").strip().lower()
        for l in self.s["leads"]:
            if l["name"].strip().lower() == n:
                return l
        return None


def google_news(query, days=3, limit=8):
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": f"{query} when:{days}d", "hl": "ar", "gl": "SA", "ceid": "SA:ar"}
    )
    for attempt in range(3):
        time.sleep(2 + attempt * 8)  # تهدئة حتى لا يرفض Google News الطلبات المتتالية
        r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0 (compatible; MarketingOffice/1.0)"})
        if r.status_code != 429:
            break
    r.raise_for_status()
    items = []
    for it in list(ET.fromstring(r.content).iter("item"))[:limit]:
        items.append({
            "title": (it.findtext("title") or "").strip(),
            "url": (it.findtext("link") or "").strip(),
            "date": it.findtext("pubDate") or "",
            "source": (it.findtext("source") or "").strip(),
            "source_site": (it.find("source").get("url", "") if it.find("source") is not None else ""),
        })
    for n in items:
        n["trusted"] = is_trusted(n["source_site"])
    return items


def is_trusted(site_url):
    """هل الخبر من موقع موثوق (قائمة المواقع في config أو أي موقع حكومي .gov.sa)؟"""
    host = urllib.parse.urlparse(site_url if "//" in site_url else "https://" + site_url).netloc.lower().removeprefix("www.")
    if not host:
        return False
    if host.endswith(".gov.sa") or host == "gov.sa":
        return True
    return any(host == d or host.endswith("." + d) for d in getattr(config, "TRUSTED_NEWS_DOMAINS", []))


def friendly_error(e):
    """رسالة مفهومة بدل نص الخطأ التقني الطويل."""
    t = str(e)
    if "429" in t or "RESOURCE_EXHAUSTED" in t or "quota" in t.lower():
        return "انتهت حصة البحث المجانية لهذا اليوم (تتجدد تلقائيًا)، وأكملنا بالمصادر البديلة"
    if "503" in t or "overloaded" in t.lower() or "timeout" in t.lower():
        return "خدمة الذكاء الاصطناعي مزدحمة الآن، سنعيد المحاولة في الدورة القادمة"
    return t[:160]


# ======================= الموظفون =======================

def rotate(items, run_no, k):
    """يأخذ k عنصرًا متناوبًا في كل دورة حتى تُغطى كل الكلمات خلال عدة دورات."""
    if len(items) <= k:
        return list(items)
    start = (run_no * k) % len(items)
    return [items[(start + i) % len(items)] for i in range(k)]


def research_analyst(o):
    """سارة: تقرأ الأخبار العقارية والإنشائية."""
    o.work("research", "تقرأ أخبار المشاريع العقارية والإنشائية الجديدة")
    news = []
    total = getattr(config, "NEWS_PER_RUN", 10)
    n_r = min(total, getattr(config, "NEWS_RIYADH_PER_RUN", 7))
    queries = rotate(config.NEWS_QUERIES_RIYADH, o.s["run_count"], n_r) + rotate(config.NEWS_QUERIES_OTHER, o.s["run_count"], total - n_r)
    queries += rotate(getattr(config, "GOV_SITE_QUERIES", []), o.s["run_count"], 2)
    dropped = 0
    for q in queries:
        try:
            for n in google_news(q, days=7 if q.startswith("site:") else 3):
                if o.seen(n["url"]):
                    continue
                if not n["trusted"]:
                    dropped += 1
                    continue
                news.append(n)
        except Exception as e:  # noqa: BLE001
            o.log("research", f"تعذر البحث في الأخبار بالكلمات «{q}» (سنعيد المحاولة في الدورة القادمة): {str(e)[:60]}", "info")
    uniq = {n["url"]: n for n in news}
    news = list(uniq.values())[:45]
    if dropped:
        o.log("research", f"استبعدت {dropped} خبرًا من مواقع غير موثوقة")
    o.log("research", f"وجدت {len(news)} خبرًا جديدًا من مصادر موثوقة", "result")
    o.rest("research", f"آخر قراءة: {len(news)} خبرًا جديدًا", len(news))
    return news


def tender_analyst(o):
    """فهد: يرصد المنافسات الحكومية الصغيرة."""
    o.work("tender", "يرصد المنافسات الحكومية المطروحة (اعتماد، الأمانات، البلديات)")
    items = []
    total = getattr(config, "TENDERS_PER_RUN", 5)
    n_r = min(total, getattr(config, "TENDERS_RIYADH_PER_RUN", 4))
    queries = rotate(config.TENDER_QUERIES_RIYADH, o.s["run_count"], n_r) + rotate(config.TENDER_QUERIES_OTHER, o.s["run_count"], total - n_r)
    # 1) منصة اعتماد مباشرة (المصدر الرسمي للمنافسات الحكومية)
    if getattr(config, "ETIMAD_ENABLED", True):
        o.work("tender", "يقرأ المنافسات الجديدة من منصة اعتماد")
        et, err = etimad.fetch(pages=getattr(config, "ETIMAD_PAGES", 3))
        et = [n for n in et if not o.seen(n["url"])]
        et.sort(key=lambda n: n.get("city_hint") != "الرياض")  # الرياض أولًا
        items += et[:20]
        if err:
            o.log("tender", f"منصة اعتماد غير متاحة الآن ({err})، أكملت من الأخبار الرسمية")
        else:
            o.log("tender", f"وجدت {len(et)} منافسة هندسية جديدة على منصة اعتماد", "result")
    # 2) أخبار المنافسات من المصادر الموثوقة
    for q in queries:
        try:
            for n in google_news(q, days=7):
                if not o.seen(n["url"]) and n["trusted"]:
                    n["tender"] = True
                    items.append(n)
        except Exception as e:  # noqa: BLE001
            o.log("tender", f"تعذر البحث في الأخبار بالكلمات «{q}» (سنعيد المحاولة في الدورة القادمة): {str(e)[:60]}", "info")
    # 3) الشركات الفائزة بالعقود والمناقصات (مقاولون ومطورون)
    awards = 0
    for q in rotate(getattr(config, "AWARD_QUERIES", []), o.s["run_count"], getattr(config, "AWARDS_PER_RUN", 3)):
        try:
            for n in google_news(q, days=14):
                if not o.seen(n["url"]) and n["trusted"]:
                    n["award"] = True
                    items.append(n)
                    awards += 1
        except Exception as e:  # noqa: BLE001
            o.log("tender", f"تعذر البحث عن الفائزين بالعقود «{q}»: {str(e)[:60]}", "info")
    items = list({n["url"]: n for n in items}.values())[:35]
    o.log("tender", f"رصدت {len(items)} منافسة وخبر ترسية جديد، منها {awards} عن شركات فازت بعقود", "result")
    o.rest("tender", f"آخر رصد: {len(items)} منافسة جديدة", len(items))
    return items


PLATFORM_PROMPT = """أنت أخصائي رصد فرص لمكتب استشارات هندسية في الرياض يقدم: {services}.
هذه نتائج بحث من منصات المقاولات السعودية (مقاول، باطن، مرجان، مركز المقاول، حراج، مناقصات، وغيرها).
استخرج فقط:
1) طلبات مشاريع حقيقية: صاحب مشروع (فرد أو شركة أو جهة) يطلب مقاولًا أو مكتبًا هندسيًا أو عرض سعر لتصميم/إشراف/بناء/ترميم. هذه أهم فرصة.
2) شركات مقاولات سعودية نشطة بالاسم (تعلن عن أعمالها أو فازت بمشروع أو دخلت تحالفًا) لأنها تحتاج مخططات تنفيذية وحصر كميات وإشرافًا ودعمًا هندسيًا.
3) منافسات أو فرص استثمارية بلدية محددة تحتاج تصميمًا أو رخصًا.
تجاهل: إعلانات المكاتب الهندسية المنافسة، وإعلانات العمالة والمعدات ومواد البناء، والصفحات العامة للمنصة، وأي شيء خارج السعودية.
قاعدة صارمة: لا تخترع اسمًا. إذا كان صاحب الطلب فردًا بلا اسم فاكتب name بالشكل «طالب خدمة على <اسم المنصة>: <الحاجة باختصار>». لا تخمّن المدينة.
النتائج:
{items}
أعد JSON فقط: [{{"index": رقم النتيجة, "kind": "request|contractor|tender", "name": "...", "type": "developer|contractor|government|individual|other",
  "project": "وصف المشروع أو الطلب باختصار", "city": "المدينة أو فارغ", "signal": "لماذا هذه فرصة لنا (جملة)", "services": ["الخدمات المناسبة من قائمتنا"]}}]
أعد [] إذا لا يوجد شيء مناسب."""


def platform_name(url):
    host = urllib.parse.urlparse(url).netloc.lower().removeprefix("www.")
    for p in getattr(config, "CONTRACTING_PLATFORMS", []):
        if host == p["domain"] or host.endswith("." + p["domain"]):
            return p["name"]
    return host


def platform_scout(o):
    """فهد: يبحث في منصات المقاولات السعودية عن طلبات مشاريع ومقاولين نشطين (مصدرنا الأول)."""
    qs = rotate(getattr(config, "PLATFORM_QUERIES", []), o.s["run_count"], getattr(config, "PLATFORM_QUERIES_PER_RUN", 6))
    if not qs:
        return []
    o.work("tender", "يبحث في منصات المقاولات (مقاول، باطن، مرجان، مركز المقاول، حراج…)")
    results, seen = [], set()
    for q in qs:
        for it in individuals.ddg(q):
            url = it["url"]
            if url in seen or not url.startswith("http") or o.seen(url):
                continue
            seen.add(url)
            it["platform"] = platform_name(url)
            results.append(it)
        time.sleep(3)
    results = results[:30]
    if not results:
        o.log("tender", "لم أجد صفحات جديدة على منصات المقاولات هذه الدورة")
        return []
    listing = "\n".join(f"{i}. [{r['platform']}] {r['title']} — {r['snippet'][:300]}" for i, r in enumerate(results))
    try:
        rows, _ = gemini.ask(PLATFORM_PROMPT.format(services="، ".join(config.COMPANY["services"]), items=listing))
    except Exception as e:  # noqa: BLE001
        o.log("tender", f"منصات المقاولات: {friendly_error(e)}")
        return []  # النتائج غير المعالجة تبقى للدورة القادمة
    found, kinds = [], {"request": 0, "contractor": 0, "tender": 0}
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict) or not isinstance(r.get("index"), int) or not 0 <= r["index"] < len(results):
            continue
        src = results[r["index"]]
        kinds[r.get("kind")] = kinds.get(r.get("kind"), 0) + 1
        if r.get("kind") == "tender" and r.get("type") in (None, "", "other"):
            r["type"] = "government"
        found.append({**r, "country": "السعودية", "source_url": src["url"],
                      "source_title": f"منصة {src['platform']}: {src['title']}"[:200]})
    for r in results:
        o.mark(r["url"])
    o.log("tender", f"منصات المقاولات: راجعت {len(results)} صفحة ووجدت {kinds.get('request', 0)} طلب مشروع، "
                    f"{kinds.get('contractor', 0)} مقاولًا نشطًا، {kinds.get('tender', 0)} منافسة/فرصة", "result")
    return found


EXTRACT_PROMPT = """أنت أخصائي توليد عملاء لمكتب استشارات هندسية في السعودية يقدم: {services}.
هذه عناوين أخبار حديثة. استخرج منها فقط الجهات التي قد تحتاج خدماتنا الآن أو قريبًا
(مالك مشروع، مطور عقاري، مقاول فاز بعقد ويحتاج دعمًا هندسيًا أو إشرافًا أو مخططات تنفيذية، مالك مبنى يحتاج ترميمًا أو تقييمًا، مصنع أو منشأة تتوسع، جهة حكومية طرحت منافسة تصميم/إشراف/إنشاء/صيانة).
قاعدة جغرافية صارمة: اقبل فقط الجهات والمشاريع داخل المملكة العربية السعودية، والأولوية لمدينة الرياض وضواحيها. ارفض أي خبر أو شركة أو مشروع خارج السعودية، حتى لو كانت الشركة سعودية. لا تخمّن المدينة: إن لم تُذكر صراحة في الخبر اترك city فارغًا.
في أخبار الترسية وتوقيع العقود: العميل هو الشركة الفائزة بالعقد (المقاول أو المطور) لأنها تحتاج تصميمًا أو إشرافًا أو مخططات تنفيذية، فاذكر اسمها هي.
تجاهل الأخبار العامة والاقتصادية التي لا تخص مشروعًا محددًا، وتجاهل الشركات العملاقة جدًا (مثل أرامكو ونيوم وروشن) لأنها لا تتعامل عادة مع المكاتب الصغيرة.

الأخبار:
{news}

أعد JSON فقط بهذا الشكل:
[{{"news_index": رقم الخبر, "name": "اسم الجهة", "type": "developer|contractor|government|individual|other",
  "project": "وصف المشروع باختصار", "city": "المدينة أو فارغ", "country": "الدولة كما في الخبر أو فارغ",
  "signal": "لماذا هذه فرصة لنا (جملة)", "services": ["الخدمات المناسبة من قائمتنا"]}}]
أعد [] إذا لا يوجد شيء مناسب."""


def extract_from_news(o, news):
    """تحليل عناوين الأخبار على دفعات. يعيد قائمة الجهات المناسبة."""
    found = []
    for start in range(0, len(news), 15):  # دفعات صغيرة: أسرع وأقل عرضة للانقطاع
        batch = news[start:start + 15]
        listing = "\n".join(f"{i}. {n['title']} ({n['source']})" for i, n in enumerate(batch))
        try:
            rows, _ = gemini.ask(EXTRACT_PROMPT.format(services="، ".join(config.COMPANY["services"]), news=listing))
        except Exception as e:  # noqa: BLE001
            o.log("leadgen", friendly_error(e), "info")
            break  # الأخبار غير المعالجة تبقى للدورة القادمة
        for r in rows if isinstance(rows, list) else []:
            if not isinstance(r, dict):
                continue
            idx = r.get("news_index")
            src = batch[idx] if isinstance(idx, int) and 0 <= idx < len(batch) else {}
            if src.get("tender"):
                r["type"] = "government" if r.get("type") in (None, "", "other") else r["type"]
            if src.get("city_hint") and not r.get("city"):
                r["city"] = src["city_hint"]
            if src.get("deadline"):
                r["deadline"] = src["deadline"]
            found.append({**r, "source_url": src.get("url", ""), "source_title": src.get("title", "")})
        for n in batch:
            o.mark(n["url"])
    return found


def lead_gen_specialist(o, news):
    """نورة: تحول الأخبار إلى عملاء محتملين + تبحث مباشرة عن عملاء."""
    new_leads = []
    if news:
        o.work("leadgen", f"تستخرج العملاء المحتملين من {len(news)} خبرًا")
        new_leads += extract_from_news(o, news)
        o.log("leadgen", f"حللت {len(news)} خبرًا ({gemini.LAST_ENGINE or '—'}) ووجدت فيها {len(new_leads)} جهة مناسبة")

    # بحث مباشر متناوب
    q = config.LEADGEN_SEARCHES[o.s["run_count"] % len(config.LEADGEN_SEARCHES)]
    o.work("leadgen", f"تبحث في المواقع: {q[:70]}…")
    in_riyadh_turn = o.s["run_count"] % 3 != 2  # ثلثا الدورات للرياض فقط، والثلث لباقي المدن
    scope = "مدينة الرياض وضواحيها فقط" if in_riyadh_turn else "مدن السعودية الأخرى (جدة، الدمام، الخبر، مكة، المدينة، وغيرها) وليس الرياض"
    prompt = f"""ابحث في الويب عن: {q}
النطاق الجغرافي: {scope}. اقبل فقط ما هو داخل المملكة العربية السعودية، وارفض أي مشروع أو شركة خارجها. لا تخمّن المدينة: إن لم تُذكر في المصدر اتركها فارغة.
نحن مكتب استشارات هندسية يقدم: {"، ".join(config.COMPANY["services"])}.
أعطني حتى 5 فرص حقيقية حديثة (آخر 60 يومًا) مع رابط المصدر لكل واحدة. لا تخترع أسماء أو روابط.
أعد JSON فقط: [{{"name": "...", "type": "developer|contractor|government|individual|other", "project": "...", "city": "...", "country": "السعودية",
"signal": "...", "services": ["..."], "source_url": "...", "website": "الموقع الرسمي إن وجد"}}]"""
    try:
        rows, sources = gemini.ask(prompt, search=True)
        for r in rows if isinstance(rows, list) else []:
            if not r.get("source_url") and sources:
                r["source_url"] = sources[0]["url"]
            r["source_title"] = "بحث مباشر"
            new_leads.append(r)
    except Exception as e:  # noqa: BLE001
        o.log("leadgen", f"البحث المباشر: {friendly_error(e)}")
        fb = config.LEADGEN_NEWS_FALLBACK[o.s["run_count"] % len(config.LEADGEN_NEWS_FALLBACK)]
        o.work("leadgen", f"تبحث بدلًا من ذلك في الأخبار عن: {fb}")
        try:
            extra = [n for n in google_news(fb, days=30) if not o.seen(n["url"])][:30]
        except Exception as e2:  # noqa: BLE001
            extra = []
            o.log("leadgen", f"تعذر البحث البديل: {str(e2)[:80]}", "error")
        if extra:
            got = extract_from_news(o, extra)
            o.log("leadgen", f"البحث البديل: حللت {len(extra)} خبرًا ووجدت {len(got)} جهة مناسبة")
            new_leads += got
    o.log("leadgen", f"حددت {len(new_leads)} عميلًا محتملًا", "result")
    o.rest("leadgen", f"آخر دورة: {len(new_leads)} عميلًا محتملًا", len(new_leads))
    return new_leads


REQUEST_PROMPT = """أنت تعمل في {company}، مكتب استشارات هندسية في الرياض يقدم: {services}.
هذه نتائج بحث لمنشورات عامة. حدد فقط المنشورات التي يكتب فيها شخص (فرد) أنه يحتاج الآن خدمة من خدماتنا داخل السعودية.
تجاهل: إعلانات المكاتب والمهندسين عن أنفسهم، والأخبار، والمقالات، وأي شيء خارج السعودية.
لكل طلب حقيقي اكتب ردًا قصيرًا مهذبًا (40 كلمة كحد أقصى) يُكتب تعليقًا أو رسالة لصاحب المنشور: يعرّف بالمكتب ويعرض المساعدة ويطلب التواصل، بدون أسعار أو وعود.
المنشورات:
{items}
أعد JSON فقط: [{{"index": رقم, "need": "ماذا يحتاج باختصار", "city": "المدينة أو فارغ", "service": "الخدمة المناسبة", "reply": "نص الرد"}}]
أعد [] إذا لا يوجد طلب حقيقي."""


def individual_requests(o):
    """نورة: ترصد طلبات الأفراد العلنية لمكتب هندسي وتقترح ردًا (لا ترسل شيئًا)."""
    qs = rotate(getattr(config, "INDIVIDUAL_QUERIES", []), o.s["run_count"], getattr(config, "INDIVIDUAL_QUERIES_PER_RUN", 4))
    if not qs:
        return
    o.work("leadgen", "تبحث عن أفراد يطلبون مكتبًا هندسيًا في حراج وX")
    posts = [p for p in individuals.search(qs) if not o.seen(p["url"])][:20]
    reqs = o.s.setdefault("requests", [])
    if not posts:
        o.log("leadgen", "لم أجد طلبات أفراد جديدة هذه الدورة")
        return
    listing = "\n".join(f"{i}. {p['title']} — {p['snippet'][:300]} ({urllib.parse.urlparse(p['url']).netloc})" for i, p in enumerate(posts))
    c = config.COMPANY
    try:
        rows, _ = gemini.ask(REQUEST_PROMPT.format(company=c["name"], services="، ".join(c["services"][:12]), items=listing))
    except Exception as e:  # noqa: BLE001
        o.log("leadgen", f"طلبات الأفراد: {friendly_error(e)}")
        return
    n = 0
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict) or not isinstance(r.get("index"), int) or not 0 <= r["index"] < len(posts):
            continue
        p = posts[r["index"]]
        if not in_saudi({"city": r.get("city"), "project": p["title"] + " " + p["snippet"]}):
            continue
        reqs.append({"id": lid(p["url"]), "url": p["url"], "title": p["title"], "snippet": p["snippet"][:400],
                     "site": urllib.parse.urlparse(p["url"]).netloc.removeprefix("www."), "need": r.get("need", ""),
                     "city": (r.get("city") or "").strip() or "غير محدد", "service": r.get("service", ""),
                     "reply": r.get("reply", ""), "found_at": iso()})
        n += 1
    for p in posts:
        o.mark(p["url"])
    o.s["requests"] = reqs[-200:]
    o.log("leadgen", f"وجدت {n} طلبًا من أفراد يحتاجون مكتبًا هندسيًا (راجعها في تبويب «طلبات أفراد»)", "result")


def crm_coordinator(o, rows):
    """هيا: تمنع التكرار وتضيف العملاء الجدد للقائمة."""
    o.work("crm", f"تنظم {len(rows)} سجلًا وتحذف المكرر")
    added = []
    rejected = 0
    for r in rows:
        name = (r.get("name") or "").strip()
        if not name:
            continue
        if not in_saudi(r):
            rejected += 1
            continue
        existing = o.find_lead(name)
        if existing:
            if r.get("project") and r["project"] not in existing.get("history", []):
                existing.setdefault("history", []).append(r["project"])
                existing["updated_at"] = iso()
            continue
        lead = {
            "id": lid(name, r.get("project")),
            "name": name,
            "type": r.get("type") if r.get("type") in TYPES else "other",
            "project": r.get("project", ""),
            "city": verified_city(r.get("city"), lead_evidence(r)),
            "hq_city": "",
            "country": "السعودية",
            "signal": r.get("signal", ""),
            "services": r.get("services", []),
            "source_url": r.get("source_url", ""),
            "source_title": r.get("source_title", ""),
            "website": r.get("website", ""),
            "deadline": r.get("deadline", ""),
            "decision_makers": [],
            "score": None,
            "stage": "new",
            "created_at": iso(),
            "updated_at": iso(),
        }
        o.s["leads"].append(lead)
        added.append(lead)
    if rejected:
        o.log("crm", f"رفضت {rejected} جهة لأنها خارج المملكة", "info")
    riyadh = sum(1 for l in added if is_riyadh(l["city"]))
    o.log("crm", f"أضفت {len(added)} عميلًا جديدًا، منهم {riyadh} في الرياض (المجموع {len(o.s['leads'])})", "result")
    o.rest("crm", f"القائمة فيها {len(o.s['leads'])} عميلًا", len(added))
    return added


QUALIFY_PROMPT = """أنت أخصائي تأهيل عملاء لمكتب استشارات هندسية سعودي صغير يقدم: {services}.
قيّم كل عميل محتمل من 0 إلى 100 حسب: حاجته الفعلية لخدماتنا الآن، توقيت المشروع (مبكر = أفضل لأن التصميم والرخص تأتي أولًا)،
وحجمه المناسب لمكتب صغير/متوسط، وإمكانية الوصول لصاحب القرار. لا تقيّم الموقع الجغرافي (يُضاف تلقائيًا).
العملاء:
{leads}
أعد JSON فقط: [{{"id": "...", "score": رقم, "reason": "سبب مختصر", "interest": "مرتفع|متوسط|منخفض"}}]"""


def qualification_specialist(o):
    """ريم: تقيّم العملاء غير المقيّمين."""
    pending = [l for l in o.s["leads"] if l.get("score") is None][:25]
    if not pending:
        o.rest("qualify", "لا يوجد عملاء جدد للتقييم")
        return
    o.work("qualify", f"تقيّم مدى اهتمام {len(pending)} عميلًا محتملًا")
    data = [{"id": l["id"], "name": l["name"], "type": TYPES[l["type"]], "project": l["project"], "city": l["city"], "signal": l["signal"]} for l in pending]
    try:
        rows, _ = gemini.ask(QUALIFY_PROMPT.format(services="، ".join(config.COMPANY["services"]), leads=json.dumps(data, ensure_ascii=False)))
    except Exception as e:  # noqa: BLE001
        o.fail("qualify", e)
        return
    by_id = {l["id"]: l for l in pending}
    n = 0
    for r in rows if isinstance(rows, list) else []:
        l = by_id.get(r.get("id"))
        if l:
            base = max(0, min(100, int(r.get("score") or 0)))
            bonus = getattr(config, "RIYADH_SCORE_BONUS", 15) if is_riyadh(l.get("city")) else 0
            l.update(score=min(100, base + bonus), score_reason=r.get("reason", ""), interest=r.get("interest", ""), updated_at=iso())
            if l["stage"] == "new":
                l["stage"] = "qualified"
            n += 1
    hot = sum(1 for l in pending if (l.get("score") or 0) >= config.DRAFT_MIN_SCORE)
    o.log("qualify", f"قيّمت {n} عميلًا، منهم {hot} باهتمام مرتفع", "result")
    o.rest("qualify", f"آخر تقييم: {hot} فرصة قوية", n)


INTEL_PROMPT = """ابحث في الويب (المصادر العامة فقط: الموقع الرسمي، الأخبار، صفحات لينكدإن العامة الظاهرة في نتائج البحث، السجلات العامة) عن:
الجهة: {name} — {type} — {city}
المشروع: {project}
أريد: الموقع الرسمي، أصحاب القرار المناسبين لشراء خدمات تصميم/رخص/إشراف هندسي (الرئيس التنفيذي، مدير المشاريع، مدير المشتريات، المالك)،
وقنوات التواصل الرسمية العامة (بريد الشركة، هاتف الشركة).
لا تخترع أسماء أو روابط. إذا لم تجد اسمًا مؤكدًا اترك القائمة فارغة.
أعد JSON فقط: {{"website": "...", "company_email": "...", "company_phone": "...",
"decision_makers": [{{"name": "...", "title": "...", "linkedin": "رابط إن ظهر في البحث", "source": "رابط المصدر"}}]}}"""


def sales_intel_researcher(o):
    """عبدالله: يجمع بيانات التواصل (هاتف، بريد، موقع، خريطة) ثم أصحاب القرار لأقوى الفرص."""
    hot = sorted([l for l in o.s["leads"] if (l.get("score") or 0) >= config.DRAFT_MIN_SCORE and l["type"] != "individual"],
                 key=lambda l: (not is_riyadh(l.get("city")), -(l.get("score") or 0)))
    # 1) بيانات التواصل من المواقع الرسمية (مجاني، لا يستهلك حصة الذكاء الاصطناعي)
    need = [l for l in hot if not l.get("contacts_done")][: getattr(config, "CONTACTS_PER_RUN", 6)]
    found = 0
    for l in need:
        o.work("intel", f"يجمع أرقام وبريد وموقع «{l['name']}»")
        try:
            c = contacts.enrich(l)
        except Exception as e:  # noqa: BLE001
            o.log("intel", f"«{l['name']}»: تعذر جمع بيانات التواصل ({str(e)[:60]})", "info")
            continue
        old = l.get("contact") or {}
        l["website"] = l.get("website") or c["website"]
        l["contact"] = {**c, "email": old.get("email") or c["email"], "phone": old.get("phone") or c["phone"]}
        l["contacts_done"] = True
        if c.get("hq_city"):
            l["hq_city"] = c["hq_city"]
            if l.get("city") in (None, "", "غير محدد"):
                l["city"] = c["hq_city"]
        l["updated_at"] = iso()
        got = [x for x in (l["contact"]["phone"] and "هاتف", l["contact"]["email"] and "بريد", l["website"] and "موقع") if x]
        if got:
            found += 1
        o.log("intel", f"«{l['name']}»: " + ("وجدت " + "، ".join(got) if got else "لم أجد موقعًا رسميًا، أضفت رابط البحث في الخرائط"),
              "result" if got else "info")
    # 2) أصحاب القرار عبر بحث Gemini (يستهلك الحصة اليومية، لذلك عدد قليل)
    todo = [l for l in hot if not l.get("intel_done")][: config.INTEL_PER_RUN]
    for l in todo:
        o.work("intel", f"يبحث عن أصحاب القرار في «{l['name']}»")
        try:
            r, sources = gemini.ask(INTEL_PROMPT.format(name=l["name"], type=TYPES[l["type"]], city=l["city"], project=l["project"]), search=True)
        except Exception as e:  # noqa: BLE001
            o.log("intel", f"أصحاب القرار: {friendly_error(e)}")
            break
        r = r if isinstance(r, dict) else {}
        l["website"] = l.get("website") or r.get("website", "")
        c = l.setdefault("contact", {})
        c["email"] = c.get("email") or r.get("company_email", "")
        c["phone"] = c.get("phone") or r.get("company_phone", "")
        if not c.get("map"):
            c["map"], c["map_is_search"] = contacts.maps_link(l["name"], l.get("city", "")), True
        l["decision_makers"] = [d for d in r.get("decision_makers", []) if isinstance(d, dict) and d.get("name")][:4]
        l["intel_sources"] = sources[:5]
        l["intel_done"] = True
        l["updated_at"] = iso()
        o.log("intel", f"«{l['name']}»: وجدت {len(l['decision_makers'])} من أصحاب القرار", "result")
    o.rest("intel", f"آخر بحث: بيانات تواصل لـ {found} من {len(need)} جهات", found)


OUTREACH_PROMPT = """أنت أخصائي تواصل تسويقي في {company} (مكتب استشارات هندسية سعودي) يقدم: {services}.
اكتب رسالة تواصل أولى قصيرة ومهنية ومخصصة لكل عميل أدناه، بالعربية الفصحى المهذبة، دون مبالغة أو وعود غير واقعية.
اذكر المشروع/السبب المحدد الذي جعلنا نتواصل، والخدمة المناسبة، واطلب مكالمة قصيرة أو اجتماعًا. لا تزد عن 90 كلمة للبريد و50 للينكدإن.
التوقيع: {signature} {contact}
العملاء:
{leads}
أعد JSON فقط: [{{"id": "...", "to_name": "اسم صاحب القرار أو فارغ", "email_subject": "...", "email_body": "...", "linkedin_note": "...", "whatsapp": "..."}}]"""


def outreach_specialist(o):
    """سلطان: يكتب مسودات التواصل (لا يرسل شيئًا)."""
    todo = [
        l for l in o.s["leads"]
        if (l.get("score") or 0) >= config.DRAFT_MIN_SCORE and not l.get("draft")
    ]
    # الأولوية لمن عُرف أصحاب القرار فيهم، ولا ننتظر البحث إذا انتهت حصته (تُكتب المسودة بصيغة عامة للجهة)
    todo = sorted(todo, key=lambda l: (not l.get("intel_done"), -(l.get("score") or 0)))[:6]
    if not todo:
        o.rest("outreach", "لا توجد مسودات جديدة مطلوبة")
        return
    o.work("outreach", f"يكتب {len(todo)} مسودة تواصل لمراجعتك")
    c = config.COMPANY
    contact = " | ".join(x for x in (c.get("phone"), c.get("email"), c.get("website")) if x)
    data = [{"id": l["id"], "name": l["name"], "project": l["project"], "signal": l["signal"], "services": l["services"],
             "decision_makers": l.get("decision_makers", [])[:2]} for l in todo]
    try:
        rows, _ = gemini.ask(OUTREACH_PROMPT.format(company=c["name"], services="، ".join(c["services"]), signature=c["signature"],
                                                    contact=contact, leads=json.dumps(data, ensure_ascii=False)))
    except Exception as e:  # noqa: BLE001
        o.fail("outreach", e)
        return
    by_id = {l["id"]: l for l in todo}
    n = 0
    for r in rows if isinstance(rows, list) else []:
        l = by_id.get(r.get("id"))
        if l:
            l["draft"] = {k: r.get(k, "") for k in ("to_name", "email_subject", "email_body", "linkedin_note", "whatsapp")}
            wa = (c.get("whatsapp") or "").strip().lstrip("+")
            if wa:
                link = f"https://wa.me/{wa}?text=" + urllib.parse.quote(f"السلام عليكم، بخصوص {l['project'] or 'مشروعنا'}")
                l["draft"]["email_body"] = (l["draft"]["email_body"] or "").rstrip() + f"\n\nللتواصل السريع عبر واتساب: {link}"
                l["draft"]["linkedin_note"] = (l["draft"]["linkedin_note"] or "").rstrip() + f" واتساب: wa.me/{wa}"
            l["draft"]["created_at"] = iso()
            l["stage"] = "drafted"
            l["updated_at"] = iso()
            n += 1
    o.log("outreach", f"جهزت {n} مسودة بانتظار موافقتك", "result")
    o.rest("outreach", f"{n} مسودة بانتظار موافقتك", n)


def telegram(o, text):
    """يرسل لك رسالة على تيليجرام (مجاني). يلتقط محادثتك تلقائيًا بعد أن ترسل /start للبوت."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        return False
    api = f"https://api.telegram.org/bot{token}"
    try:
        chat = os.environ.get("TELEGRAM_CHAT_ID") or o.s.get("telegram_chat")
        if not chat:
            ups = requests.get(f"{api}/getUpdates", timeout=20).json().get("result", [])
            ids = [u["message"]["chat"]["id"] for u in ups if u.get("message")]
            if not ids:
                o.log("bdm", "تيليجرام: أرسل /start للبوت حتى أستطيع مراسلتك", "error")
                return False
            chat = o.s["telegram_chat"] = ids[-1]
        for i in range(0, len(text), 3900):
            requests.post(f"{api}/sendMessage", json={"chat_id": chat, "text": text[i:i + 3900], "disable_web_page_preview": True}, timeout=20).raise_for_status()
        return True
    except Exception as e:  # noqa: BLE001
        o.log("bdm", f"تعذر الإرسال على تيليجرام: {str(e)[:80]}", "error")
        return False


def notify_new_leads(o):
    """تنبيه بالفرص القوية الجديدة التي لم يُنبَّه عنها من قبل."""
    fresh = [l for l in o.s["leads"] if (l.get("score") or 0) >= config.DRAFT_MIN_SCORE and not l.get("notified")]
    if not fresh or not os.environ.get("TELEGRAM_BOT_TOKEN"):
        return
    lines = []
    for l in sorted(fresh, key=lambda x: -(x.get("score") or 0))[:10]:
        dm = (l.get("decision_makers") or [{}])[0]
        lines.append(f"⭐ {l['score']} · {l['name']} ({TYPES.get(l['type'], '')})\n{l['project']} — {l['city']}\n"
                     f"{('👤 ' + dm.get('name', '') + ' · ' + dm.get('title', '')) if dm.get('name') else ''}\n{l.get('source_url', '')}")
    if telegram(o, f"🏢 فرص جديدة قوية ({len(fresh)})\n\n" + "\n\n".join(lines)):
        for l in fresh:
            l["notified"] = True
        o.log("bdm", f"أرسل لك {len(fresh)} فرصة جديدة على تيليجرام", "result")


def worker_auth():
    name, pw = next(iter(store.users_from_env().items()), ("", ""))
    return {"x-dashboard-user": urllib.parse.quote(name), "x-dashboard-password": pw}


def send_report_whatsapp(o, date, text):
    """يرسل التقرير لموظفة الواتساب لتوصله لك مجانًا (إن كانت مفعّلة)."""
    url = os.environ.get("WHATSAPP_WORKER_URL", "").rstrip("/")
    if not url:
        return
    try:
        r = requests.post(f"{url}/api/report", json={"date": date, "text": text},
                          headers=worker_auth(), timeout=30)
        r.raise_for_status()
        o.log("bdm", "أرسل التقرير اليومي لك على واتساب", "result")
    except Exception as e:  # noqa: BLE001
        o.log("bdm", f"تعذر إرسال التقرير على واتساب: {e}", "error")


def bd_manager(o, phase):
    """خالد: يوزع المهام ويكتب التقرير اليومي."""
    if phase == "start":
        o.work("bdm", f"يبدأ الدورة رقم {o.s['run_count']} ويوزع المهام على الفريق")
        return
    leads = o.s["leads"]
    hot = sorted([l for l in leads if (l.get("score") or 0) >= config.DRAFT_MIN_SCORE], key=lambda l: -(l.get("score") or 0))
    drafts = [l for l in leads if l.get("stage") == "drafted"]
    local = now().astimezone(RIYADH)
    today = local.date().isoformat()
    has_today = any(r["date"] == today for r in o.s["reports"])
    if local.hour >= config.DAILY_REPORT_HOUR and not has_today:
        o.work("bdm", "يكتب التقرير اليومي")
        since = (now() - timedelta(days=1)).isoformat()
        new = sorted([l for l in leads if l["created_at"] >= since], key=lambda l: -(l.get("score") or 0))
        # الجزء الرقمي يكتبه الكود من البيانات الحقيقية فقط، حتى لا يُختلق شيء
        lines = [f"📊 التقرير اليومي — {today}", "",
                 f"• عملاء جدد في آخر 24 ساعة: {len(new)}",
                 f"• فرص قوية (60+): {len(hot)}",
                 f"• مسودات بانتظار موافقتك: {len(drafts)}"]
        if new:
            lines += ["", "أعلى الفرص الجديدة:"]
            for l in new[:5]:
                lines.append(f"{l.get('score') if l.get('score') is not None else '—'} · {l['name']} — {l['project']} ({l['city'] or 'غير محدد'})")
            data = [{"name": l["name"], "type": TYPES[l["type"]], "project": l["project"], "city": l["city"],
                     "score": l.get("score"), "reason": l.get("score_reason", ""), "stage": l["stage"]} for l in new[:15]]
            prompt = f"""أنت مدير تطوير أعمال في مكتب استشارات هندسية سعودي. هذه هي البيانات الحقيقية الوحيدة لديك:
{json.dumps(data, ensure_ascii=False)}
اكتب توصية عملية واحدة لليوم (سطرين أو ثلاثة كحد أقصى) عن أي هذه الجهات نبدأ بها ولماذا.
قواعد صارمة: لا تذكر أي جهة أو رقم أو حدث غير موجود في البيانات أعلاه. لا تستخدم تنسيق Markdown أو نجوم. نص عادي فقط."""
            try:
                rec, _ = gemini.ask(prompt, as_json=False)
                lines += ["", "💡 التوصية:", rec.replace("**", "").replace("#", "").strip()]
            except Exception as e:  # noqa: BLE001
                o.log("bdm", f"تعذر كتابة التوصية: {str(e)[:120]}", "error")
        else:
            lines += ["", "لا توجد فرص جديدة اليوم. الفريق يواصل البحث كل ساعتين."]
        text = "\n".join(lines)
        o.s["reports"].append({"date": today, "text": text, "v": 2})
        o.log("bdm", "كتب التقرير اليومي", "result")
        send_report_whatsapp(o, today, text)
        if telegram(o, text):
            o.log("bdm", "أرسل التقرير اليومي على تيليجرام", "result")
    o.log("bdm", f"انتهت الدورة: {len(hot)} فرصة قوية، {len(drafts)} مسودة بانتظارك", "result")
    o.rest("bdm", f"يراجع {len(hot)} فرصة قوية و{len(drafts)} مسودة", 1)


# ======================= التشغيل =======================

def run():
    users = store.users_from_env()
    if not users:
        sys.exit("أضف DASHBOARD_USERS (سطر لكل مستخدم: الاسم:كلمة_المرور)")
    state = store.load(users)
    state["run_count"] += 1
    state["reports"] = [r for r in state.get("reports", []) if r.get("v") == 2]  # حذف التقارير القديمة غير الموثوقة
    o = Office(state)
    before = len(state["leads"])
    state["leads"] = [l for l in state["leads"] if in_saudi(l)]
    if len(state["leads"]) < before:
        o.log("crm", f"حذفت {before - len(state['leads'])} عميلًا من خارج المملكة", "info")
    fixed = 0
    for l in state["leads"]:  # مراجعة المدن القديمة: لا نبقي مدينة غير مذكورة في المصدر
        if not l.get("city_checked"):
            v = verified_city(l.get("city"), lead_evidence(l))
            if v != (l.get("city") or "غير محدد"):
                l["city"], fixed = v, fixed + 1
            l["city_checked"] = True
    if fixed:
        o.log("crm", f"صححت مدينة {fixed} عميلًا لم تكن مدينتهم مذكورة في المصدر (صارت «غير محدد» حتى نتأكد من مقرهم)")
    try:
        bd_manager(o, "start")
        rows = platform_scout(o)  # منصات المقاولات أولًا
        news = research_analyst(o) + tender_analyst(o)
        rows += lead_gen_specialist(o, news)
        crm_coordinator(o, rows)
        individual_requests(o)
        qualification_specialist(o)
        sales_intel_researcher(o)
        outreach_specialist(o)
        bd_manager(o, "end")
        notify_new_leads(o)
    finally:
        state["last_run"] = {"at": iso(), "gemini_calls": gemini.CALLS}
        state["whatsapp_url"] = os.environ.get("WHATSAPP_WORKER_URL", "").rstrip("/")
        state["settings_view"] = {  # يراها المساعد في اللوحة ليعرف الإعدادات الحالية
            "services": config.COMPANY["services"], "news_queries": config.NEWS_QUERIES,
            "tender_queries": config.TENDER_QUERIES, "award_queries": getattr(config, "AWARD_QUERIES", []),
            "individual_queries": getattr(config, "INDIVIDUAL_QUERIES", []),
            "platform_queries": getattr(config, "PLATFORM_QUERIES", []),
            "platforms": [p["name"] + " (" + p["domain"] + ")" for p in getattr(config, "CONTRACTING_PLATFORMS", [])],
            "draft_min_score": config.DRAFT_MIN_SCORE,
            "riyadh_score_bonus": getattr(config, "RIYADH_SCORE_BONUS", 15), "trusted_sources": getattr(config, "TRUSTED_NEWS_DOMAINS", []),
        }
        state["next_run_at"] = iso(now() + timedelta(hours=RUN_INTERVAL_HOURS))
        store.save(state, users)
        print(f"تم. طلبات Gemini في هذه الدورة: {gemini.CALLS}")


if __name__ == "__main__":
    if "--demo" in sys.argv:
        import demo
        demo.build(store.users_from_env() or {"admin": "demo"})
    else:
        run()
