"""قراءة المنافسات العامة من منصة اعتماد (صفحة الزوار، بدون تسجيل دخول).

إذا تغيّر شكل المنصة أو رفضت الطلب، تُرجع الدالة قائمة فارغة مع سبب واضح،
ويكمل الفريق من المصادر الأخرى.
"""
import re

import requests

BASE = "https://tenders.etimad.sa"
LIST_URL = BASE + "/Tender/AllSupplierTendersForVisitorAsync"
DETAILS = BASE + "/Tender/DetailsForVisitor?STenderId={id}"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
      "Accept": "application/json, text/javascript, */*; q=0.01", "X-Requested-With": "XMLHttpRequest",
      "Referer": BASE + "/Tender/AllTendersForVisitor", "Accept-Language": "ar"}

# كلمات تدل على أن المنافسة تخص خدماتنا
KEYWORDS = ("تصميم", "إشراف", "اشراف", "استشار", "هندس", "دراسة", "دراسات", "مساح", "رفع مساحي", "ترميم", "تأهيل",
            "إنشاء", "انشاء", "تشييد", "مبنى", "مباني", "صيانة وتشغيل", "إدارة مشروع", "ادارة مشروع", "لاندسكيب",
            "تنسيق", "حدائق", "بنية تحتية", "طرق", "تصاميم", "مخطط")


def _pick(d, *keys):
    for k in keys:
        v = d.get(k)
        if v not in (None, ""):
            return str(v).strip()
    return ""


def fetch(pages=3, page_size=24):
    """يعيد (عناصر بشكل أخبار، سبب الفشل إن وجد)."""
    items, err = [], ""
    s = requests.Session()
    try:
        s.get(BASE + "/Tender/AllTendersForVisitor", headers=UA, timeout=30)  # للحصول على ملفات تعريف الجلسة
    except requests.RequestException:
        pass
    for page in range(1, pages + 1):
        try:
            r = s.get(LIST_URL, params={"PageSize": page_size, "PageNumber": page, "PublishDateId": 5}, headers=UA, timeout=40)
            if r.status_code != 200:
                err = f"منصة اعتماد ردت بالرمز {r.status_code}"
                break
            data = r.json()
        except (requests.RequestException, ValueError) as e:
            err = f"تعذر قراءة منصة اعتماد: {str(e)[:80]}"
            break
        rows = data.get("data") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            err = "شكل بيانات اعتماد غير متوقع"
            break
        for t in rows:
            if not isinstance(t, dict):
                continue
            name = _pick(t, "tenderName", "TenderName", "name")
            agency = _pick(t, "agencyName", "AgencyName", "branchName")
            branch = _pick(t, "branchName", "BranchName")
            activity = _pick(t, "tenderActivityName", "activityName")
            tid = _pick(t, "tenderIdString", "TenderIdString", "tenderId")
            if not name or not any(k in f"{name} {activity}" for k in KEYWORDS):
                continue
            city = ""
            m = re.search(r"(الرياض|جدة|مكة|المدينة|الدمام|الخبر|الأحساء|الطائف|أبها|تبوك|حائل|بريدة|القصيم|جازان|نجران|الخرج|الدرعية)", f"{name} {agency} {branch}")
            if m:
                city = m.group(1)
            items.append({
                "title": f"منافسة على اعتماد: {name} — {agency}{(' / ' + branch) if branch and branch != agency else ''}",
                "url": DETAILS.format(id=tid) if tid else BASE + "/Tender/AllTendersForVisitor",
                "date": _pick(t, "submitionDate", "publishDate", "createdDate"),
                "source": "منصة اعتماد",
                "trusted": True,
                "tender": True,
                "deadline": _pick(t, "lastOfferPresentationDate", "offersOpeningDate"),
                "ref": _pick(t, "referenceNumber", "ReferenceNumber"),
                "city_hint": city,
            })
    return items, err
