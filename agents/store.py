"""حفظ حالة المكتب مشفرة (AES-256-GCM) حتى لا يراها أحد غيرك وفريقك حتى لو كان المستودع عامًا.

تعدد المستخدمين: البيانات تُشفَّر بمفتاح عشوائي جديد في كل دورة، وهذا المفتاح يُغلَّف بكلمة مرور كل مستخدم.
حذف مستخدم من DASHBOARD_USERS يلغي دخوله من الدورة التالية. أسماء المستخدمين لا تُحفظ، فقط بصمتها (SHA-256).

DASHBOARD_USERS: سطر لكل مستخدم بالشكل  الاسم:كلمة_المرور
(إن لم يوجد يُستخدم DASHBOARD_PASSWORD لمستخدم واحد باسم admin)
"""
import base64
import hashlib
import json
import os
from datetime import datetime, timezone

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_FILE = os.path.join(ROOT, "docs", "data.enc.json")
ITER = 250_000
b64 = lambda x: base64.b64encode(x).decode()
unb64 = base64.b64decode


def users_from_env():
    """يقرأ المستخدمين من المتغيرات. يعيد dict: الاسم -> كلمة المرور."""
    users = {}
    for line in os.environ.get("DASHBOARD_USERS", "").splitlines():
        line = line.strip()
        if ":" in line:
            name, pw = line.split(":", 1)
            if name.strip() and pw.strip():
                users[name.strip()] = pw.strip()
    if not users and os.environ.get("DASHBOARD_PASSWORD"):
        users["admin"] = os.environ["DASHBOARD_PASSWORD"]
    return users


def user_id(name):
    return hashlib.sha256(name.strip().lower().encode("utf-8")).hexdigest()[:24]


def _kek(password, salt, iterations=ITER):
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iterations)
    return kdf.derive(password.encode("utf-8"))


def encrypt(obj, users):
    if not users:
        raise ValueError("لا يوجد مستخدمون: أضف DASHBOARD_USERS أو DASHBOARD_PASSWORD")
    dek, iv = AESGCM.generate_key(256), os.urandom(12)
    ct = AESGCM(dek).encrypt(iv, json.dumps(obj, ensure_ascii=False).encode("utf-8"), None)
    keys = []
    for name, pw in users.items():
        salt, kiv = os.urandom(16), os.urandom(12)
        keys.append({"u": user_id(name), "salt": b64(salt), "iv": b64(kiv), "wk": b64(AESGCM(_kek(pw, salt)).encrypt(kiv, dek, None))})
    return {"v": 2, "iter": ITER, "iv": b64(iv), "ct": b64(ct), "keys": keys}


def decrypt(blob, name, password):
    if blob.get("v", 1) == 1:  # الصيغة القديمة: كلمة مرور واحدة
        key = _kek(password, unb64(blob["salt"]), blob.get("iter", 200_000))
        return json.loads(AESGCM(key).decrypt(unb64(blob["iv"]), unb64(blob["ct"]), None))
    uid = user_id(name)
    for k in blob["keys"]:
        if k["u"] == uid:
            dek = AESGCM(_kek(password, unb64(k["salt"]), blob["iter"])).decrypt(unb64(k["iv"]), unb64(k["wk"]), None)
            return json.loads(AESGCM(dek).decrypt(unb64(blob["iv"]), unb64(blob["ct"]), None))
    raise ValueError("المستخدم غير موجود")


def empty_state():
    return {
        "updated_at": None,
        "next_run_at": None,
        "run_count": 0,
        "agents": {},
        "activity": [],
        "seen": [],
        "leads": [],
        "reports": [],
        "stats": {"gemini_calls_today": 0, "day": None},
    }


def load(users):
    if not os.path.exists(DATA_FILE):
        return empty_state()
    with open(DATA_FILE, encoding="utf-8") as f:
        blob = json.load(f)
    tries = list(users.items())
    if os.environ.get("DASHBOARD_PASSWORD"):
        tries.append(("admin", os.environ["DASHBOARD_PASSWORD"]))
    for name, pw in tries:
        try:
            base = empty_state()
            base.update(decrypt(blob, name, pw))
            return base
        except Exception:  # noqa: BLE001
            continue
    print("تعذر فك تشفير البيانات السابقة (تغيّرت كل كلمات المرور؟). سيبدأ الفريق بسجل جديد.")
    return empty_state()


def save(state, users):
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    state["activity"] = state["activity"][-400:]
    state["seen"] = state["seen"][-3000:]
    state["reports"] = state["reports"][-30:]
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(encrypt(state, users), f)
