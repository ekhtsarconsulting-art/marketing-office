"""جمع بيانات التواصل العامة للجهات (مجاني وبدون مفاتيح).

1) يجد الموقع الرسمي عبر بحث DuckDuckGo (إذا لم يكن معروفًا).
2) يقرأ الصفحة الرئيسية وصفحة «اتصل بنا» ويستخرج: البريد، أرقام الهاتف السعودية، رابط الخريطة، حسابات التواصل.
3) يضيف دائمًا رابط بحث في خرائط Google باسم الجهة والمدينة.
لا يخترع أي شيء: كل ما يُعاد موجود فعلًا في الصفحات العامة.
"""
import html
import re
import time
import urllib.parse

import requests

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
      "Accept-Language": "ar,en;q=0.8"}

# مواقع ليست مواقع رسمية للشركات (أخبار، أدلة، تواصل اجتماعي)
SKIP_DOMAINS = (
    "duckduckgo.", "google.", "bing.", "wikipedia.", "facebook.", "instagram.", "twitter.", "x.com", "youtube.",
    "tiktok.", "snapchat.", "linkedin.", "argaam.", "aleqt.", "alriyadh.", "okaz.", "sabq.", "spa.gov.sa",
    "alarabiya.", "aljazeera.", "cnbcarabia.", "asharq", "mubasher.", "maaal.", "almadina.", "alyaum.", "al-jazirah.",
    "arabnews.", "saudigazette.", "zawya.", "bayut.", "aqar.", "haraj.", "opensooq.", "yellowpages", "daleeli",
    "tadawul.", "saudiexchange.", "etimad.", "amazon.", "noon.", "wikimapia.", "mapcarta.",
)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+|00)?966[\s-]?\d{1,2}[\s-]?\d{3}[\s-]?\d{4}|\b05\d[\s-]?\d{3}[\s-]?\d{4}\b|\b01\d[\s-]?\d{3}[\s-]?\d{4}\b|\b9200[\s-]?\d{5}\b|\b800[\s-]?\d{3}[\s-]?\d{4}\b")
BAD_EMAIL = ("example.", "sentry", "wixpress", "@2x", ".png", ".jpg", ".webp", ".svg", "domain.com", "email.com", "yourmail")


def maps_link(name, city=""):
    q = " ".join(x for x in (name, city if city and city != "غير محدد" else "", "السعودية") if x)
    return "https://www.google.com/maps/search/?api=1&query=" + urllib.parse.quote(q)


def _get(url, timeout=20):
    r = requests.get(url, headers=UA, timeout=timeout, allow_redirects=True)
    r.raise_for_status()
    return r


def find_website(name, city=""):
    """أول نتيجة بحث تبدو موقعًا رسميًا للجهة."""
    q = f"{name} {city if city and city != 'غير محدد' else ''} الموقع الرسمي".strip()
    try:
        r = requests.post("https://html.duckduckgo.com/html/", data={"q": q, "kl": "xa-ar"}, headers=UA, timeout=25)
        r.raise_for_status()
    except requests.RequestException:
        return ""
    links = re.findall(r'class="result__a"[^>]*href="([^"]+)"', r.text)
    for href in links:
        href = html.unescape(href)
        if "uddg=" in href:
            href = urllib.parse.unquote(urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("uddg", [""])[0])
        host = urllib.parse.urlparse(href).netloc.lower()
        if not host or any(s in host for s in SKIP_DOMAINS):
            continue
        return f"{urllib.parse.urlparse(href).scheme or 'https'}://{host}"
    return ""


def _norm_phone(p):
    d = re.sub(r"\D", "", p)
    if d.startswith("00"):
        d = d[2:]
    if d.startswith("966"):
        d = "0" + d[3:]
    return d


CITIES = ("الرياض", "جدة", "مكة المكرمة", "المدينة المنورة", "الدمام", "الخبر", "الظهران", "الأحساء", "الجبيل", "القطيف",
          "الطائف", "أبها", "خميس مشيط", "جازان", "نجران", "تبوك", "حائل", "بريدة", "عنيزة", "ينبع", "الخرج", "الدرعية")
CITY_EN = {"riyadh": "الرياض", "jeddah": "جدة", "makkah": "مكة المكرمة", "mecca": "مكة المكرمة", "madinah": "المدينة المنورة",
           "dammam": "الدمام", "khobar": "الخبر", "dhahran": "الظهران", "ahsa": "الأحساء", "jubail": "الجبيل", "taif": "الطائف",
           "abha": "أبها", "jazan": "جازان", "tabuk": "تبوك", "hail": "حائل", "buraidah": "بريدة", "yanbu": "ينبع"}


def hq_city(text):
    """مدينة المقر من صفحة التواصل: المدينة الأكثر ذكرًا قرب كلمات العنوان، أو الأكثر ذكرًا عمومًا."""
    t = text or ""
    names = list(CITIES) + list(CITY_EN)

    def first_city(zone):
        low = zone.lower()
        hits = [(low.find(n.lower()), n) for n in names if n.lower() in low]
        if not hits:
            return ""
        n = min(hits)[1]
        return CITY_EN.get(n, n)

    # 1) أول مدينة بعد كلمة «العنوان/المقر» (المقر الرئيسي يُكتب عادة أولًا)
    for m in re.finditer(r"(?:العنوان|عنوان|المقر الرئيسي|المقر|مقر الشركة|Head Office|Headquarters|Address)[^\n]{0,120}", t, re.I):
        c = first_city(m.group(0))
        if c:
            return c
    # 2) المدينة الأكثر ذكرًا في الصفحة
    counts = {}
    low = t.lower()
    for n in names:
        k = CITY_EN.get(n, n)
        counts[k] = counts.get(k, 0) + low.count(n.lower())
    best = max(counts.items(), key=lambda kv: kv[1]) if counts else ("", 0)
    if best[1]:
        return best[0]
    return ""


def scrape(website):
    """يقرأ الصفحة الرئيسية وصفحات التواصل ويعيد ما وجده فعلًا."""
    out = {"emails": [], "phones": [], "map": "", "social": {}}
    if not website:
        return out
    base = website.rstrip("/")
    pages, seen = [base], set()
    for path in ("/contact", "/contact-us", "/ar/contact", "/ar/contact-us", "/contactus", "/اتصل-بنا"):
        pages.append(base + path)
    texts = []
    for i, url in enumerate(pages):
        if len(texts) >= 3:
            break
        try:
            r = _get(url)
        except requests.RequestException:
            continue
        if r.url in seen or "text/html" not in r.headers.get("content-type", "text/html"):
            continue
        seen.add(r.url)
        texts.append(r.text)
        if i == 0:  # روابط «اتصل بنا» الفعلية من الصفحة الرئيسية
            for href, label in re.findall(r'<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>', r.text, re.S)[:400]:
                if re.search(r"contact|اتصل|تواصل", href + label, re.I):
                    pages.insert(1, urllib.parse.urljoin(r.url, href))
                    break
        time.sleep(1)
    blob = "\n".join(texts)
    emails = []
    for e in EMAIL_RE.findall(html.unescape(blob)):
        e = e.strip(".").lower()
        if not any(b in e for b in BAD_EMAIL) and e not in emails:
            emails.append(e)
    phones = []
    for p in re.findall(r'href="tel:([^"]+)"', blob) + PHONE_RE.findall(re.sub(r"<[^>]+>", " ", blob)):
        n = _norm_phone(p)
        if 9 <= len(n) <= 10 and n not in phones:
            phones.append(n)
    m = re.search(r'href="(https://(?:www\.)?(?:google\.[a-z.]+/maps|maps\.app\.goo\.gl|goo\.gl/maps)[^"]*)"', blob)
    social = {}
    for key, pat in (("linkedin", r"linkedin\.com/company/[^\"'\s<>?]+"), ("x", r"(?:twitter|x)\.com/[A-Za-z0-9_]{2,}"),
                     ("instagram", r"instagram\.com/[A-Za-z0-9_.]{2,}")):
        s = re.search(pat, blob)
        if s:
            social[key] = "https://" + s.group(0)
    out["hq_city"] = hq_city(re.sub(r"<[^>]+>", " ", texts[-1] if len(texts) > 1 else blob))
    out.update(emails=emails[:4], phones=phones[:4], map=html.unescape(m.group(1)) if m else "", social=social)
    return out


def enrich(lead):
    """يعيد قاموس تواصل جاهز للحفظ في بطاقة العميل."""
    site = lead.get("website") or find_website(lead.get("name", ""), lead.get("city", ""))
    info = scrape(site) if site else {"emails": [], "phones": [], "map": "", "social": {}}
    return {
        "website": site,
        "email": (info["emails"] or [""])[0],
        "phone": (info["phones"] or [""])[0],
        "emails": info["emails"],
        "phones": info["phones"],
        "map": info["map"] or maps_link(lead.get("name", ""), lead.get("city", "")),
        "map_is_search": not info["map"],
        "social": info["social"],
        "hq_city": info.get("hq_city", ""),
    }
