
# -*- coding: utf-8 -*-

import os
import re
import json
import time
import html
import hashlib
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from hijridate import Gregorian


# ================= الإعدادات =================

CHANNEL_ID = "@b_water90au"
CHANNEL_URL = "https://t.me/b_water90au"

DISCUSSION_GROUP_ID = os.getenv("DISCUSSION_GROUP_ID", "").strip()

GROQ_MODEL = "openai/gpt-oss-120b"
TIMEZONE = "Africa/Algiers"

SCHEDULE = {
    "07:00": "إشراقات قرآنية وتدبر",
    "12:00": "فوائد علمية من أقوال العلماء",
    "17:00": "رقائق ومواعظ وتفاعل المتابعين",
    "21:00": "وقفة إيمانية ومحاسبة النفس",
}

CHANNEL_FOOTER = (
    f'<a href="{CHANNEL_URL}">•قناة رَيْحَانَۃُ المَغْࢪِبِ الأَوْسَطِ•</a>'
)

MEMORIAL_FOOTER = "•صدقۃ جاࢪيۃ لأمي أم حمزة وعقيدة ؏࣪ ـفر اللّٰـہ لها• 🖤"

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
TELEGRAM_API = "https://api.telegram.org/bot{}/{}"

DATA_DIR = "/data" if os.path.isdir("/data") else "."
HISTORY_FILE = os.path.join(DATA_DIR, "published_history.json")

MAX_HISTORY_ITEMS = 250
MAX_ATTEMPTS = 3
REQUEST_TIMEOUT = 45


# ================= السجلات =================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)

log = logging.getLogger("rayhana")


# ================= التاريخ الهجري =================

def now_local():
    return datetime.now(ZoneInfo(TIMEZONE))


def get_hijri_date():
    today = now_local().date()

    hijri = Gregorian(
        today.year,
        today.month,
        today.day
    ).to_hijri()

    months = [
        "محرم",
        "صفر",
        "ربيع الأول",
        "ربيع الآخر",
        "جمادى الأولى",
        "جمادى الآخرة",
        "رجب",
        "شعبان",
        "رمضان",
        "شوال",
        "ذو القعدة",
        "ذو الحجة",
    ]

    return (
        f"{hijri.day} "
        f"{months[hijri.month - 1]} "
        f"{hijri.year} هـ"
    )


# ================= سجل المنشورات =================

def load_history():
    if not os.path.exists(HISTORY_FILE):
        return {"items": [], "runs": []}

    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, dict):
            return {"items": [], "runs": []}

        data.setdefault("items", [])
        data.setdefault("runs", [])

        return data

    except Exception:
        log.exception("تعذر قراءة سجل المنشورات")
        return {"items": [], "runs": []}


def save_history(history):
    os.makedirs(DATA_DIR, exist_ok=True)

    temp_file = HISTORY_FILE + ".tmp"

    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(
            history,
            f,
            ensure_ascii=False,
            indent=2
        )

        f.flush()
        os.fsync(f.fileno())

    os.replace(temp_file, HISTORY_FILE)


def normalize_text(value):
    value = re.sub(r"<[^>]+>", " ", str(value or ""))
    value = re.sub(r"[ًٌٍَُِّْـ]", "", value)
    value = re.sub(
        r"[^\w\s]",
        " ",
        value,
        flags=re.UNICODE
    )

    return " ".join(value.lower().split())


def text_hash(value):
    return hashlib.sha256(
        normalize_text(value).encode("utf-8")
    ).hexdigest()


def similarity(a, b):
    wa = set(normalize_text(a).split())
    wb = set(normalize_text(b).split())

    if not wa or not wb:
        return 0.0

    return len(wa & wb) / len(wa | wb)


def is_duplicate(post, history):
    candidate = (
        f"{post.get('title', '')} "
        f"{post.get('body', '')}"
    )

    candidate_hash = text_hash(candidate)

    for item in history.get("items", [])[-MAX_HISTORY_ITEMS:]:
        old = (
            f"{item.get('title', '')} "
            f"{item.get('body', '')}"
        )

        if (
            candidate_hash == item.get("hash")
            or similarity(candidate, old) >= 0.82
        ):
            return True

    return False


# ================= Telegram =================

def telegram_request(method, payload):
    token = os.environ["TELEGRAM_TOKEN"].strip()

    url = TELEGRAM_API.format(token, method)

    response = requests.post(
        url,
        json=payload,
        timeout=REQUEST_TIMEOUT
    )

    try:
        data = response.json()
    except ValueError:
        data = {"description": response.text}

    if not response.ok or not data.get("ok", False):
        description = data.get(
            "description",
            response.text
        )

        error_code = data.get(
            "error_code",
            response.status_code
        )

        raise RuntimeError(
            f"Telegram {method} رفض الطلب: "
            f"HTTP {response.status_code}, "
            f"error_code={error_code}, "
            f"description={description}"
        )

    return data.get("result")


def check_telegram():
    result = telegram_request("getMe", {})

    log.info(
        "اتصل البوت بنجاح: @%s",
        result.get("username", "unknown")
    )


# ================= Groq =================

def groq_request(
    messages,
    max_tokens=2200,
    temperature=0.75
):
    api_key = os.environ["GROQ_API_KEY"].strip()

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": GROQ_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    response = requests.post(
        GROQ_URL,
        headers=headers,
        json=payload,
        timeout=REQUEST_TIMEOUT
    )

    try:
        data = response.json()
    except ValueError:
        data = {
            "error": {
                "message": response.text
            }
        }

    if not response.ok:
        error = data.get("error", {})

        message = error.get(
            "message",
            response.text
        )

        kind = error.get("type", "unknown")

        raise RuntimeError(
            f"Groq رفض الطلب: HTTP {response.status_code}, "
            f"type={kind}, message={message}"
        )

    try:
        return data["choices"][0]["message"]["content"].strip()

    except (KeyError, IndexError, TypeError):
        raise RuntimeError(
            f"استجابة Groq غير متوقعة: {str(data)[:1200]}"
        )


def recent_context(history):
    items = history.get("items", [])[-25:]

    return "\n".join(
        f"- {x.get('title', '')}: "
        f"{x.get('body', '')[:180]}"
        for x in items
    ) or "لا توجد منشورات سابقة."


# ================= إنشاء المنشورات =================

def generate_post(category, history):

    system_prompt = """
أنتِ محررة مجلة إسلامية عربية اسمها ريحانة.

اكتبي بالعربية الفصحى الواضحة،
وبأسلوب إيماني هادئ ودافئ ومباشر.

أنشئي منشورًا أصليًا من 120 إلى 200 كلمة.

ابدئي بعنوان قصير واضح في السطر الأول،
ثم متن المنشور.

لا تكتبي اسم القناة أو رابطها أو عبارة الصدقة الجارية.
لا تستخدمي الهاشتاغات.
لا تكتبي عبارة: إليك منشورًا.

الأمانة العلمية واجبة:

لا تختلقي آية أو حديثًا أو قول عالم أو نسبة.

إذا أوردت آية فاذكري اسم السورة ورقم الآية عند التثبت.

إذا أوردت حديثًا فلا تذكريه إلا إذا تأكدت من لفظه
ومصدره ودرجته.

إذا لم تتأكدي من نص أو نسبة،
اكتبي معنى تربويًا عامًا بلا نسبة.

المصدر مهم جدًا:

اجعلي حقل source مرجعًا مختصرًا ومنسقًا،
مثل:
صحيح البخاري (رقم الحديث)
صحيح مسلم (رقم الحديث)
سنن النسائي (رقم الحديث)
تفسير ابن كثير (اسم السورة ورقم الآية)
أو اسم الكتاب والجزء والصفحة عند توفرها.

لا تختلقي رقم حديث أو اسم كتاب أو صفحة.
لا تضعي مصدرًا لمجرد ملء الخانة.
إذا لم يكن للمنشور مرجع محدد متحقق منه،
اتركي source فارغًا.

أعيدي النتيجة بصيغة JSON فقط،
دون أسوار markdown.

المفاتيح المطلوبة:
title
body
source
poll_question
poll_options

اجعلي poll_question سؤالًا مناسبًا للتفاعل أو فارغًا.
واجعلي poll_options قائمة من خيارين إلى أربعة
أو قائمة فارغة.
"""

    user_prompt = f"""
موضوع المنشور: {category}

هذه منشورات سابقة لتجنب التكرار:

{recent_context(history)}

اكتبي منشورًا جديدًا مختلفًا في الفكرة والصياغة.
"""

    raw = groq_request(
        [
            {
                "role": "system",
                "content": system_prompt
            },
            {
                "role": "user",
                "content": user_prompt
            },
        ],
        max_tokens=2400
    )

    raw = re.sub(
        r"^\s*```(?:json)?\s*",
        "",
        raw
    )

    raw = re.sub(
        r"\s*```\s*$",
        "",
        raw
    )

    try:
        post = json.loads(raw)

    except json.JSONDecodeError:
        raise RuntimeError(
            f"Groq أعاد تنسيقًا غير صالح بدل JSON: {raw[:1000]}"
        )

    validate_post(post)

    return post


def validate_post(post):
    if not isinstance(post, dict):
        raise RuntimeError(
            "صيغة المنشور ليست كائن JSON"
        )

    for key in ("title", "body"):
        if (
            not isinstance(post.get(key), str)
            or not post[key].strip()
        ):
            raise RuntimeError(
                f"المنشور يفتقد الحقل: {key}"
            )

    post["title"] = post["title"].strip()
    post["body"] = post["body"].strip()

    post["source"] = str(
        post.get("source") or ""
    ).strip()

    post["poll_question"] = str(
        post.get("poll_question") or ""
    ).strip()

    options = post.get("poll_options") or []

    if not isinstance(options, list):
        options = []

    options = [
        str(x).strip()
        for x in options
        if str(x).strip()
    ]

    if (
        len(options) < 2
        or len(options) > 4
        or not post["poll_question"]
    ):
        post["poll_question"] = ""
        options = []

    post["poll_options"] = options


# ================= تجهيز المنشور =================

def build_message(post):

    date_line = (
        f"📅 <b>{html.escape(get_hijri_date())}</b>"
    )

    title = html.escape(post["title"])
    body = html.escape(post["body"])

    parts = [
        date_line,
        f"<b>{title}</b>",
        body,
    ]

    source = post.get("source", "").strip()

    # المصدر داخل اقتباس تيليجرام

    if source:
        safe_source = html.escape(source)

        parts.append(
            f'<blockquote>📖 {safe_source}</blockquote>'
        )

    # تذييل القناة والصدقة

    parts.append(CHANNEL_FOOTER)

    parts.append(
        html.escape(MEMORIAL_FOOTER)
    )

    return "\n\n".join(parts)


# ================= النشر في القناة =================

def publish_post(post):

    message = build_message(post)

    telegram_request(
        "sendMessage",
        {
            "chat_id": CHANNEL_ID,
            "text": message,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
    )

    log.info(
        "تم نشر المنشور: %s",
        post["title"]
    )

    # نشر الاستطلاع إن وجد

    if (
        post.get("poll_question")
        and post.get("poll_options")
    ):
        try:
            telegram_request(
                "sendPoll",
                {
                    "chat_id": CHANNEL_ID,
                    "question": post["poll_question"][:300],
                    "options": post["poll_options"],
                    "is_anonymous": True,
                }
            )

            log.info(
                "تم نشر استطلاع للمنشور"
            )

        except Exception:
            log.exception(
                "نُشر المنشور لكن تعذر إرسال الاستطلاع"
            )


# ================= حفظ المنشورات =================

def record_post(post, history, run_key):

    combined = (
        f"{post['title']} {post['body']}"
    )

    history.setdefault("items", []).append({
        "title": post["title"],
        "body": post["body"][:1200],
        "hash": text_hash(combined),
        "published_at": now_local().isoformat(),
    })

    history["items"] = history["items"][
        -MAX_HISTORY_ITEMS:
    ]

    history.setdefault("runs", []).append(run_key)

    history["runs"] = history["runs"][-500:]

    save_history(history)


def create_and_publish(category, run_key):

    history = load_history()

    if run_key in history.get("runs", []):
        log.info(
            "تم تنفيذ هذا الموعد سابقًا: %s",
            run_key
        )
        return

    for attempt in range(1, MAX_ATTEMPTS + 1):

        try:
            post = generate_post(
                category,
                history
            )

            if is_duplicate(post, history):
                log.warning(
                    "المنشور مكرر؛ إعادة المحاولة %s/%s",
                    attempt,
                    MAX_ATTEMPTS
                )
                continue

            publish_post(post)

            record_post(
                post,
                history,
                run_key
            )

            return

        except Exception:
            log.exception(
                "فشلت المحاولة %s من %s",
                attempt,
                MAX_ATTEMPTS
            )

            if attempt < MAX_ATTEMPTS:
                time.sleep(5)

    log.error(
        "تعذر النشر للموعد: %s",
        run_key
    )


# ================= تشغيل البوت والجدولة =================

def main():

    if not os.environ.get("TELEGRAM_TOKEN", "").strip():
        raise RuntimeError(
            "متغير TELEGRAM_TOKEN غير موجود في Railway"
        )

    if not os.environ.get("GROQ_API_KEY", "").strip():
        raise RuntimeError(
            "متغير GROQ_API_KEY غير موجود في Railway"
        )

    os.makedirs(DATA_DIR, exist_ok=True)

    log.info("القناة: %s", CHANNEL_ID)
    log.info("رابط القناة: %s", CHANNEL_URL)

    log.info(
        "مجموعة النقاشات: %s",
        DISCUSSION_GROUP_ID or "غير محددة"
    )

    log.info("نموذج Groq: %s", GROQ_MODEL)
    log.info("التوقيت: %s", TIMEZONE)

    check_telegram()

    log.info(
        "التاريخ الهجري: %s",
        get_hijri_date()
    )

    # منشور فوري عند التشغيل مرة واحدة في اليوم

    startup_key = (
        now_local().strftime("%Y-%m-%d")
        + "_STARTUP"
    )

    create_and_publish(
        "وقفة إيمانية افتتاحية متنوعة",
        startup_key
    )

    log.info(
        "بدأ المجدول بتوقيت %s",
        TIMEZONE
    )

    last_checked_minute = None

    while True:

        current = now_local()

        minute_key = current.strftime(
            "%Y-%m-%d %H:%M"
        )

        if minute_key != last_checked_minute:

            last_checked_minute = minute_key

            clock = current.strftime("%H:%M")

            if clock in SCHEDULE:

                run_key = (
                    current.strftime("%Y-%m-%d_")
                    + clock.replace(":", "")
                )

                create_and_publish(
                    SCHEDULE[clock],
                    run_key
                )

        time.sleep(5)


# ================= نقطة البداية =================

if __name__ == "__main__":

    try:
        main()

    except KeyboardInterrupt:
        log.info("تم إيقاف البوت")

    except Exception:
        log.exception(
            "توقف البوت بسبب خطأ غير معالج"
        )
        raise
