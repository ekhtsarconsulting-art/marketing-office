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


_CANDIDATES = None


def candidates(key):
    """قائمة موديلات Gemini المتاحة لهذا المفتاح، الأفضل للخطة المجانية أولًا."""
    global _CANDIDATES
    if _CANDIDATES is None:
        r = requests.get("https://generativelanguage.googleapis.com/v1beta/models", params={"pageSize": 200},
                         headers={"x-goog-api-key": key}, timeout=30)
        r.raise_for_status()
        names = [m["name"].split("/", 1)[1] for m in r.json().get("models", [])
                 if "generateContent" in m.get("supportedGenerationMethods", [])]
        names = [n for n in names if "gemini" in n and not re.search(r"image|tts|embedding|audio|live|robotics|computer", n)]
        rank = lambda n: ("flash" in n, "preview" not in n and "exp" not in n, "lite" not in n, n)
        _CANDIDATES = sorted(names, key=rank, reverse=True)
        print("الموديلات المتاحة:", ", ".join(_CANDIDATES[:12]))
    return _CANDIDATES


def ask(prompt, *, search=False, as_json=True, retries=10):
    """يرسل طلبًا إلى Gemini. search=True يفعّل بحث Google (للمعلومات الحديثة).
    إذا نفدت حصة موديل (429) أو لم يعد متاحًا (404) ينتقل تلقائيًا لموديل آخر مجاني."""
    global _last_call, CALLS, MODEL
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise GeminiError("GEMINI_API_KEY غير موجود")

    def build(with_search):
        body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.4}}
        if with_search:
            body["tools"] = [{"google_search": {}}]
        elif as_json:
            body["generationConfig"]["responseMimeType"] = "application/json"
        return body

    use_search, tried, last, busy = search, set(), "", {}
    for attempt in range(retries):
        wait = 7 - (time.time() - _last_call)  # احترام حد الطلبات في الدقيقة
        if wait > 0:
            time.sleep(wait)
        _last_call = time.time()
        try:
            r = requests.post(API.format(model=MODEL), headers={"x-goog-api-key": key}, json=build(use_search), timeout=150)
        except requests.RequestException as e:  # انقطاع أو تأخر طويل: نعامله كازدحام
            r = type("R", (), {"status_code": 503, "text": f"timeout: {e}"})()
        CALLS += 1
        last = f"{MODEL} → {r.status_code}: {r.text[:400]}"
        if r.status_code == 200:
            break
        print("Gemini:", last)
        body = r.text
        if r.status_code in (404, 429) or (r.status_code == 400 and "not supported" in body.lower()):
            minute_limit = r.status_code == 429 and "PerMinute" in body and "limit: 0" not in body
            if minute_limit:
                m = re.search(r'"retryDelay":\s*"(\d+)', body)
                time.sleep(min(int(m.group(1)) + 2 if m else 30, 65))
                continue
            if r.status_code == 400 and use_search:
                use_search = False  # الموديل لا يدعم بحث Google: نكمل بدونه
                continue
            tried.add(MODEL)
            nxt = next((n for n in candidates(key) if n not in tried), None)
            if not nxt:
                break
            print(f"الموديل {MODEL} غير متاح أو نفدت حصته، التحويل إلى {nxt}")
            MODEL = nxt
            continue
        if r.status_code in (500, 503):
            # الموديل مزدحم: ننتظر قليلًا مرة واحدة، ثم ننتقل لموديل آخر بدل الانتظار الطويل
            busy[MODEL] = busy.get(MODEL, 0) + 1
            if busy[MODEL] < 2:
                time.sleep(12)
                continue
            tried.add(MODEL)
            nxt = next((n for n in candidates(key) if n not in tried), None)
            if not nxt:
                break
            print(f"الموديل {MODEL} مزدحم، التحويل إلى {nxt}")
            MODEL = nxt
            continue
        raise GeminiError(last)
    else:
        raise GeminiError(f"تعذر الوصول إلى Gemini: {last}")
    if r.status_code != 200:
        raise GeminiError(f"لا يوجد موديل متاح بحصة مجانية: {last}")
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
