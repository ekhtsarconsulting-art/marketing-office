"""رصد طلبات الأفراد العلنية (حراج، X، منتديات) لمن يبحث عن مكتب هندسي.

البحث عبر DuckDuckGo (مجاني، بدون مفاتيح). لا نرسل أي شيء: نعرض المنشور ورابطه ونص رد مقترح،
والرد يكون منك أنت بعد مراجعتك.
"""
import html
import re
import time
import urllib.parse

import requests

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
      "Accept-Language": "ar,en;q=0.8"}

# عبارات يكتبها الفرد حين يطلب الخدمة
REQUEST_WORDS = ("ابغى", "أبغى", "ابي ", "أبي ", "ابحث عن", "أبحث عن", "مطلوب", "مين يعرف", "من يعرف", "تنصحوني", "احتاج", "أحتاج",
                 "وش أفضل", "وش افضل", "دلوني", "ممكن ترشيح", "رشحوا", "مين جرب", "أريد", "اريد", "يبغى", "نبي", "نبغى")


def ddg(query, max_results=10):
    try:
        r = requests.post("https://html.duckduckgo.com/html/", data={"q": query, "kl": "xa-ar", "df": "m"}, headers=UA, timeout=25)
        r.raise_for_status()
    except requests.RequestException:
        return []
    out = []
    blocks = re.split(r'<div class="result results_links', r.text)[1:]
    for b in blocks[:max_results]:
        a = re.search(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', b, re.S)
        if not a:
            continue
        href = html.unescape(a.group(1))
        if "uddg=" in href:
            href = urllib.parse.unquote(urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("uddg", [""])[0])
        sn = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', b, re.S)
        clean = lambda t: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", t or ""))).strip()  # noqa: E731
        out.append({"url": href, "title": clean(a.group(2)), "snippet": clean(sn.group(1) if sn else "")})
    return out


def looks_like_request(item):
    t = f"{item['title']} {item['snippet']}"
    return any(w in t for w in REQUEST_WORDS)


def search(queries, pause=3):
    """يعيد المنشورات التي تبدو طلبات خدمة، بدون تكرار."""
    found, seen = [], set()
    for q in queries:
        for it in ddg(q):
            if it["url"] in seen or not it["url"].startswith("http"):
                continue
            seen.add(it["url"])
            if looks_like_request(it):
                it["query"] = q
                found.append(it)
        time.sleep(pause)
    return found
