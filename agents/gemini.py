"""عميل بسيط لـ Google Gemini API (الخطة المجانية)."""
import json
import os
import re
import time

import requests

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
_last_call = 0.0
CALLS = 0


class GeminiError(Exception):
    pass


def pick_model(key):
    """إذا لم يعد الموديل الافتراضي متاحًا نختار أحدث موديل «flash» متاح مجانًا تلقائيًا."""
    r = requests.get("https://generativelanguage.googleapis.com/v1beta/models", params={"pageSize": 200}, headers={"x-goog-api-key": key}, timeout=30)
    r.raise_for_status()
    names = [m["name"].split("/", 1)[1] for m in r.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    def rank(n):
        return ("flash" in n, "lite" not in n, "preview" not in n and "exp" not in n, n)
    names = [n for n in names if "gemini" in n and "image" not in n and "tts" not in n and "embedding" not in n]
    if not names:
        raise GeminiError("لا يوجد موديل Gemini متاح لهذا المفتاح")
    return sorted(names, key=rank)[-1]


def ask(prompt, *, search=False, as_json=True, retries=4):
    """يرسل طلبًا إلى Gemini. search=True يفعّل بحث Google (للمعلومات الحديثة)."""
    global _last_call, CALLS, MODEL
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise GeminiError("GEMINI_API_KEY غير موجود")

    body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.4}}
    if search:
        body["tools"] = [{"google_search": {}}]
    elif as_json:
        body["generationConfig"]["responseMimeType"] = "application/json"

    for attempt in range(retries):
        wait = 7 - (time.time() - _last_call)  # احترام حد الطلبات في الدقيقة
        if wait > 0:
            time.sleep(wait)
        _last_call = time.time()
        r = requests.post(API.format(model=MODEL), headers={"x-goog-api-key": key}, json=body, timeout=120)
        CALLS += 1
        if r.status_code == 404 and attempt == 0:
            MODEL = pick_model(key)
            print(f"الموديل غير متاح، تم التحويل إلى: {MODEL}")
            continue
        if r.status_code in (429, 500, 503):
            time.sleep(20 * (attempt + 1))
            continue
        if r.status_code != 200:
            raise GeminiError(f"{r.status_code}: {r.text[:300]}")
        data = r.json()
        try:
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts)
        except (KeyError, IndexError):
            raise GeminiError(f"رد غير متوقع: {str(data)[:300]}")
        sources = []
        meta = data["candidates"][0].get("groundingMetadata", {})
        for c in meta.get("groundingChunks", []):
            w = c.get("web") or {}
            if w.get("uri"):
                sources.append({"title": w.get("title", ""), "url": w["uri"]})
        if not as_json:
            return text, sources
        return parse_json(text), sources
    raise GeminiError("تجاوز حد الطلبات (429) بعد عدة محاولات")


def parse_json(text):
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        for open_c, close_c in (("[", "]"), ("{", "}")):
            s, e = text.find(open_c), text.rfind(close_c)
            if s != -1 and e > s:
                try:
                    return json.loads(text[s : e + 1])
                except json.JSONDecodeError:
                    pass
    raise GeminiError("تعذر قراءة JSON من الرد")
