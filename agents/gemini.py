"""عميل الذكاء الاصطناعي (مجاني):
- GitHub Models: مجاني مع حساب GitHub ويعمل تلقائيًا داخل GitHub Actions، نستخدمه أولًا للمهام التي لا تحتاج بحثًا.
- Google Gemini: للمهام التي تحتاج بحث Google، واحتياطي إذا تعذر GitHub Models.
"""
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


GH_API = "https://models.github.ai/inference/chat/completions"
GH_MODEL = os.environ.get("GITHUB_MODEL", "openai/gpt-4.1-mini")
_gh_disabled = False
LAST_ENGINE = ""
_gem_out = False


def _gh_pick(token):
    r = requests.get("https://models.github.ai/catalog/models", headers={"Authorization": f"Bearer {token}"}, timeout=30)
    r.raise_for_status()
    ids = [m.get("id", "") for m in r.json() if "chat" in str(m.get("supported_output_modalities", "text")) or True]
    pref = [i for i in ids if re.search(r"gpt.*mini", i) and "audio" not in i and "realtime" not in i]
    return (sorted(pref) or ids)[-1]


def ask_github(prompt, as_json=True):
    """GitHub Models (مجاني). يعيد النص أو يرمي GeminiError."""
    global GH_MODEL, _gh_disabled, CALLS
    token = os.environ.get("GITHUB_TOKEN")
    if not token or _gh_disabled or os.environ.get("USE_GITHUB_MODELS", "1") == "0":
        raise GeminiError("GitHub Models غير متاح")
    sys_msg = "أجب بصيغة JSON صحيحة فقط بدون أي نص إضافي." if as_json else "أجب بنص عادي بدون Markdown."
    for attempt in range(3):
        try:
            r = requests.post(GH_API, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                              json={"model": GH_MODEL, "temperature": 0.4,
                                    "messages": [{"role": "system", "content": sys_msg}, {"role": "user", "content": prompt}]}, timeout=120)
        except requests.RequestException as e:
            last = str(e); time.sleep(10); continue
        CALLS += 1
        last = f"{GH_MODEL} → {r.status_code}: {r.text[:200]}"
        if r.status_code == 200:
            return r.json()["choices"][0]["message"]["content"]
        print("GitHub Models:", last)
        if r.status_code in (400, 404) and "model" in r.text.lower() and attempt == 0:
            try:
                GH_MODEL = _gh_pick(token); continue
            except Exception:  # noqa: BLE001
                pass
        if r.status_code in (401, 403):
            _gh_disabled = True
            break
        if r.status_code == 429:
            m = re.search(r"(\d+)", r.headers.get("retry-after", "") or "")
            wait = int(m.group(1)) if m else 30
            if wait > 90:  # الحصة اليومية انتهت
                _gh_disabled = True
                break
            time.sleep(wait); continue
        time.sleep(8)
    raise GeminiError(f"GitHub Models: {last}")


OR_API = "https://openrouter.ai/api/v1/chat/completions"
OR_MODEL = os.environ.get("KIMI_MODEL", "moonshotai/kimi-k2:free")
_or_disabled = False


def _or_pick(key):
    r = requests.get("https://openrouter.ai/api/v1/models", headers={"Authorization": f"Bearer {key}"}, timeout=30)
    r.raise_for_status()
    ids = [m.get("id", "") for m in r.json().get("data", [])]
    free = [i for i in ids if i.endswith(":free")]
    kimi = [i for i in free if "kimi" in i.lower() or "moonshot" in i.lower()]
    return (kimi or free)[0]


def ask_kimi(prompt, as_json=True):
    """Kimi (Moonshot) المجاني عبر OpenRouter. يحتاج OPENROUTER_API_KEY."""
    global OR_MODEL, _or_disabled, CALLS
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key or _or_disabled:
        raise GeminiError("Kimi غير مفعّل")
    sys_msg = "أجب بصيغة JSON صحيحة فقط بدون أي نص إضافي." if as_json else "أجب بنص عادي بدون Markdown."
    last = ""
    for attempt in range(3):
        try:
            r = requests.post(OR_API, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                                               "X-Title": "marketing-office"},
                              json={"model": OR_MODEL, "temperature": 0.4,
                                    "messages": [{"role": "system", "content": sys_msg}, {"role": "user", "content": prompt}]}, timeout=150)
        except requests.RequestException as e:
            last = str(e); time.sleep(10); continue
        CALLS += 1
        last = f"{OR_MODEL} → {r.status_code}: {r.text[:200]}"
        if r.status_code == 200:
            try:
                return r.json()["choices"][0]["message"]["content"]
            except (KeyError, IndexError, ValueError):
                time.sleep(5); continue
        print("Kimi:", last)
        if r.status_code in (400, 404) and attempt == 0:
            try:
                OR_MODEL = _or_pick(key); continue
            except Exception:  # noqa: BLE001
                pass
        if r.status_code in (401, 402, 403):
            _or_disabled = True
            break
        if r.status_code == 429:
            if attempt == 2 or "per-day" in r.text or "free-models-per-day" in r.text:
                _or_disabled = "per-day" in r.text
                break
            time.sleep(20); continue
        time.sleep(8)
    raise GeminiError(f"Kimi: {last}")


def ask(prompt, *, search=False, as_json=True, retries=10):
    """المهام بدون بحث: GitHub Models ثم Kimi ثم Gemini. المهام التي تحتاج بحثًا: Gemini فقط."""
    if not search:
        try:
            text = ask_github(prompt, as_json)
            global LAST_ENGINE
            LAST_ENGINE = "GitHub"
            return (parse_json(text) if as_json else text), []
        except (GeminiError, ValueError) as e:
            print("التحويل إلى Kimi:", e)
        try:
            text = ask_kimi(prompt, as_json)
            LAST_ENGINE = "Kimi"
            return (parse_json(text) if as_json else text), []
        except (GeminiError, ValueError) as e:
            print("التحويل إلى Gemini:", e)
    LAST_ENGINE = "Gemini"
    return ask_gemini(prompt, search=search, as_json=as_json, retries=retries)


def ask_gemini(prompt, *, search=False, as_json=True, retries=10):
    """يرسل طلبًا إلى Gemini. search=True يفعّل بحث Google (للمعلومات الحديثة).
    إذا نفدت حصة موديل (429) أو لم يعد متاحًا (404) ينتقل تلقائيًا لموديل آخر مجاني."""
    global _last_call, CALLS, MODEL, _gem_out
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise GeminiError("GEMINI_API_KEY غير موجود")
    if _gem_out:
        raise GeminiError("429 quota: حصة Gemini اليومية انتهت في هذه الدورة")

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
        if r.status_code == 429:
            _gem_out = True  # لا نعيد المحاولة في بقية الدورة حتى لا نضيع الوقت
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
