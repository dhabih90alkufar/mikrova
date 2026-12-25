# -*- coding: utf-8 -*-
"""
بوت ريحانة الإسلامية
- يجلب النصوص من واجهة تراث العامة.
- لا ينشئ اقتباسات دينية؛ النص الأصلي وبياناته من نتيجة المكتبة.
- Groq يكتب وقفة تفسيرية منفصلة فقط.
- ينشر فور التشغيل مرة واحدة يوميًا، ثم في المواعيد المحددة.
- ينشر استطلاعًا واحدًا فقط بعد منشور الساعة 21:00.
"""

import os
import re
import json
import time
import html
import hashlib
import logging
import random
from datetime import datetime, date
from zoneinfo import ZoneInfo
from difflib import SequenceMatcher

import requests

try:
    from hijridate import Gregorian
except ImportError:
    Gregorian = None


# -------------------- الإعدادات --------------------

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
CHANNEL_ID = os.getenv("CHANNEL_ID", "@b_water90au").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()

TIMEZONE = ZoneInfo(os.getenv("TIMEZONE", "Africa/Algiers"))

DATA_DIR = "/data" if os.path.isdir("/data") else "."
HISTORY_FILE = os.path.join(DATA_DIR, "published_history.json")

TURATH_SEARCH_URL = "https://api.turath.io/search"
TURATH_TIMEOUT = 35
GROQ_TIMEOUT = 45
TELEGRAM_TIMEOUT = 30

PUBLISH_TIMES = {
    "07:00": {
        "name": "إشراقات قرآنية",
        "queries": ["التدبر والقرآن", "الذكر والدعاء", "الإيمان واليقين"],
    },
    "12:00": {
        "name": "بصائر شرعية",
        "queries": ["العلم والعمل", "النية والإخلاص", "اتباع السنة"],
    },
    "17:00": {
        "name": "تزكية ورقائق",
        "queries": ["الصبر والرضا", "أمراض القلوب", "التوبة والاستغفار"],
    },
    "21:00": {
        "name": "وقفة من كتب أهل العلم",
        "queries": ["محاسبة النفس", "حسن الخلق", "الآخرة والزهد"],
    },
}

# لا نسمح إلا بالكتب المحددة هنا، مع مطابقة اسم المؤلف عند الحاجة.
BOOK_RULES = [
    ("صيد الخاطر", ("صيد الخاطر",), ("ابن الجوزي",)),
    ("تلبيس إبليس", ("تلبيس إبليس",), ("ابن الجوزي",)),
    ("صفة الصفوة", ("صفة الصفوة",), ("ابن الجوزي",)),
    ("مدارج السالكين", ("مدارج السالكين",), ("ابن القيم", "ابن قيم")),
    ("الوابل الصيب", ("الوابل الصيب", "الوابل الصيّب"), ("ابن القيم", "ابن قيم")),
    ("طريق الهجرتين", ("طريق الهجرتين",), ("ابن القيم", "ابن قيم")),
    ("الفوائد", ("الفوائد",), ("ابن القيم", "ابن قيم")),
    ("عدة الصابرين", ("عدة الصابرين",), ("ابن القيم", "ابن قيم")),
    ("حادي الأرواح", ("حادي الأرواح",), ("ابن القيم", "ابن قيم")),
    ("مفتاح دار السعادة", ("مفتاح دار السعادة",), ("ابن القيم", "ابن قيم")),
    ("الأذكار", ("الأذكار",), ("النووي",)),
    ("رياض الصالحين", ("رياض الصالحين",), ("النووي",)),
    ("جامع العلوم والحكم", ("جامع العلوم والحكم",), ("ابن رجب",)),
    ("لطائف المعارف", ("لطائف المعارف",), ("ابن رجب",)),
    ("الزهد", ("الزهد",), ("أحمد بن حنبل", "أحمد بن محمد")),
    ("الزهد", ("الزهد",), ("ابن المبارك", "عبد الله بن المبارك")),
    ("حلية الأولياء", ("حلية الأولياء", "حلية الاولياء"), ("أبو نعيم",)),
    ("سير أعلام النبلاء", ("سير أعلام النبلاء", "سير اعلام النبلاء"), ("الذهبي",)),
    ("تنبيه الغافلين", ("تنبيه الغافلين",), ("السمرقندي", "أبو الليث")),
    ("أدب الدنيا والدين", ("أدب الدنيا والدين",), ("الماوردي",)),
    ("روضة العقلاء", ("روضة العقلاء",), ("ابن حبان",)),
    ("بهجة المجالس", ("بهجة المجالس",), ("ابن عبد البر",)),
]

FOOTER = (
    '<a href="https://t.me/b_water90au">'
    '•قناة رَيْحَانَةُ المَغْرِبِ الأَوْسَطِ•</a>'
    "\n•صدقة جارية لأمي أم حمزة وعقيدة غ ـفر الله لها• 🖤"
)

SEARCH_HEADERS = {
    "User-Agent": "RayhanaIslamicMagazine/1.0 (polite public API client)",
    "Accept": "application/json",
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
log = logging.getLogger("rayhana")

session = requests.Session()
session.headers.update(SEARCH_HEADERS)


# -------------------- التخزين ومنع التكرار --------------------

def load_history():
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("صيغة سجل النشر غير صحيحة")
        data.setdefault("posted", [])
        data.setdefault("startup_date", "")
        data.setdefault("runs", [])
        return data
    except FileNotFoundError:
        return {"posted": [], "startup_date": "", "runs": []}
    except Exception as exc:
        log.exception("تعذر قراءة سجل النشر: %s", exc)
        return {"posted": [], "startup_date": "", "runs": []}


def save_history(data):
    os.makedirs(DATA_DIR, exist_ok=True)
    temp_file = HISTORY_FILE + ".tmp"
    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(temp_file, HISTORY_FILE)


def normalize_text(value):
    value = re.sub(r"\s+", " ", value or "").strip()
    return value


def text_hash(value):
    normalized = normalize_text(value)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def already_published(text, history):
    digest = text_hash(text)
    if any(item.get("hash") == digest for item in history["posted"]):
        return True

    candidate = normalize_text(text)
    for item in history["posted"][-500:]:
        old = normalize_text(item.get("text", ""))
        if old and SequenceMatcher(None, candidate, old).ratio() >= 0.88:
            return True
    return False


def remember_post(text, book, author, volume, page, history):
    history["posted"].append({
        "hash": text_hash(text),
        "text": normalize_text(text)[:1200],
        "book": book,
        "author": author,
        "volume": volume,
        "page": page,
        "date": datetime.now(TIMEZONE).isoformat(),
    })
    history["posted"] = history["posted"][-1500:]
    save_history(history)


# -------------------- أدوات النص والمصدر --------------------

def strip_html(raw):
    raw = re.sub(r"(?i)<br\s*/?>", "\n", raw or "")
    raw = re.sub(r"(?i)</(p|div|li|h[1-6])\s*>", "\n", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    raw = html.unescape(raw)
    raw = raw.replace("\u200f", "").replace("\u200e", "")
    return normalize_text(raw)


def allowed_book(book_name, author_name):
    b = normalize_text(book_name)
    a = normalize_text(author_name)
    for display_name, book_fragments, author_fragments in BOOK_RULES:
        if any(fragment in b for fragment in book_fragments):
            if any(fragment in a for fragment in author_fragments):
                return display_name
    return None


def trim_passage(text, limit=950):
    text = normalize_text(text)
    if len(text) <= limit:
        return text
    cut = text[:limit]
    # حاول الوقوف عند نهاية جملة بدل قطع العبارة في منتصفها.
    stops = [cut.rfind(mark) for mark in ("。", ".", "؟", "!", "؛", "،")]
    best = max(stops)
    if best >= 450:
        cut = cut[:best + 1]
    else:
        cut = cut.rsplit(" ", 1)[0]
    return cut.strip()


def parse_api_object(value, field_name="بيانات تراث"):
    """يعيد القواميس كما هي، ويفك JSON النصي دون استخدام eval مطلقًا."""
    if isinstance(value, dict):
        return value
    current = value
    for _ in range(3):
        if not isinstance(current, str):
            break
        current = current.strip()
        if not current:
            break
        try:
            current = json.loads(current)
        except (json.JSONDecodeError, TypeError):
            log.warning("تجاهل %s لأنها نص غير قابل للتحويل إلى JSON", field_name)
            return {}
        if isinstance(current, dict):
            return current
    if isinstance(current, dict):
        return current
    log.warning("تجاهل %s لأن نوعها %s وليس قاموسًا", field_name, type(current).__name__)
    return {}


def parse_api_list(value, field_name="قائمة نتائج تراث"):
    """يدعم القائمة المباشرة أو القائمة المرسلة داخل نص JSON."""
    if isinstance(value, list):
        return value
    current = value
    for _ in range(3):
        if not isinstance(current, str):
            break
        try:
            current = json.loads(current.strip())
        except (json.JSONDecodeError, TypeError):
            log.warning("%s ليست قائمة JSON صالحة", field_name)
            return []
        if isinstance(current, list):
            return current
    if isinstance(current, list):
        return current
    log.warning("%s ليست قائمة؛ النوع المستلم: %s", field_name, type(current).__name__)
    return []


def api_string(value):
    """يحوّل قيمة API إلى نص آمن دون تحويل القواميس إلى تمثيل مضلل."""
    if isinstance(value, (str, int, float)):
        return str(value).strip()
    return ""


def search_turath(query):
    params = {"q": query, "ver": 3}
    response = session.get(TURATH_SEARCH_URL, params=params, timeout=TURATH_TIMEOUT)
    response.raise_for_status()
    payload = parse_api_object(response.json(), "استجابة البحث")
    return parse_api_list(payload.get("data", []), "نتائج البحث")


def collect_candidates(topic):
    candidates = []
    queries = list(topic["queries"])
    random.shuffle(queries)
    for query in queries:
        try:
            rows = search_turath(query)
            for raw_row in rows:
                row = parse_api_object(raw_row, "عنصر نتيجة البحث")
                if not row:
                    continue
                meta = parse_api_object(row.get("meta", {}), "meta في نتيجة تراث")
                if not meta:
                    continue
                book_name = normalize_text(api_string(meta.get("book_name", "")))
                author_name = normalize_text(api_string(meta.get("author_name", "")))
                display_book = allowed_book(book_name, author_name)
                raw_text = row.get("text") or row.get("snip") or ""
                if not isinstance(raw_text, str):
                    raw_text = api_string(raw_text)
                passage = trim_passage(strip_html(raw_text))
                if not display_book or len(passage) < 180:
                    continue
                book_id = api_string(row.get("book_id"))
                page = api_string(meta.get("page"))
                volume = api_string(meta.get("vol"))
                page_id = api_string(meta.get("page_id"))
                if not book_id or not page:
                    log.debug("نتيجة مستبعدة لغياب book_id أو رقم الصفحة")
                    continue
                candidates.append({
                    "text": passage,
                    "book": book_name,
                    "display_book": display_book,
                    "author": author_name,
                    "volume": volume,
                    "page": page,
                    "book_id": book_id,
                    "page_id": page_id,
                    "source_url": "https://app.turath.io/book/" + book_id,
                    "api_source": "https://api.turath.io/page?book_id=" + book_id + "&pg=" + (page_id or page) + "&ver=3",
                })
        except requests.RequestException as exc:
            log.warning("تعذر البحث في تراث عن (%s): %s", query, exc)
        except (ValueError, TypeError, KeyError) as exc:
            log.warning("استجابة غير متوقعة من تراث (%s): %s", query, exc)
        if candidates:
            break
        time.sleep(1.2)
    return candidates


def choose_passage(topic, history):
    candidates = collect_candidates(topic)
    random.shuffle(candidates)
    for candidate in candidates:
        if not already_published(candidate["text"], history):
            return candidate
    return None


# -------------------- الذكاء الاصطناعي: شرح فقط --------------------

def explain_passage(passage, book, author):
    if not GROQ_API_KEY:
        return ""

    prompt = f"""
أنت محرر مساعد لمجلة إسلامية.
المطلوب: اكتب وقفة تأمل قصيرة باللغة العربية الفصيحة الهادئة حول النص المرفق.
ممنوع تمامًا:
- إعادة صياغة النص على أنه اقتباس.
- إضافة آية أو حديث أو أثر أو نسبة قول إلى عالم.
- ادعاء أحكام شرعية أو تخريج أحاديث.
- القول إن النص صحيح أو ثابت من عندك.
اجعل الشرح بين 45 و75 كلمة، وابدأ مباشرة بمعنى تربوي مستفاد من النص.
النص الأصلي من كتاب: {book}، للمؤلف: {author}.
النص:
{passage}
"""
    try:
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {GROQ_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": GROQ_MODEL,
                "messages": [
                    {
                        "role": "system",
                        "content": "اكتب شرحًا أمينًا وموجزًا، ولا تنشئ نصوصًا منسوبة للمؤلف.",
                    },
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.35,
                "max_tokens": 220,
            },
            timeout=GROQ_TIMEOUT,
        )
        response.raise_for_status()
        data = response.json()
        result = data["choices"][0]["message"]["content"]
        return normalize_text(result)[:900]
    except Exception as exc:
        log.warning("تعذر توليد الوقفة التأملية: %s", exc)
        return ""


# -------------------- التاريخ والمنشور --------------------

def hijri_date_text():
    now = datetime.now(TIMEZONE)
    if Gregorian is None:
        return now.strftime("%Y-%m-%d")
    try:
        hijri = Gregorian(now.year, now.month, now.day).to_hijri()
        return f"{hijri.day} {hijri.month_name('ar')} {hijri.year} هـ"
    except Exception:
        return now.strftime("%Y-%m-%d")


def build_message(candidate, topic):
    passage = html.escape(candidate["text"], quote=False)
    book = html.escape(candidate["display_book"], quote=False)
    author = html.escape(candidate["author"], quote=False)

    volume_page = []
    if candidate["volume"]:
        volume_page.append("الجزء " + html.escape(candidate["volume"]))
    if candidate["page"]:
        volume_page.append("الصفحة " + html.escape(candidate["page"]))
    location = "، ".join(volume_page)

    source_lines = [
        f"الكتاب: {book}",
        f"المؤلف: {author}",
    ]
    if location:
        source_lines.append(location)

    explanation = explain_passage(
        candidate["text"],
        candidate["display_book"],
        candidate["author"],
    )
    explanation_html = ""
    if explanation:
        explanation_html = (
            "\n\n<b>وقفة وتأمل</b>\n"
            + html.escape(explanation, quote=False)
        )

    message = (
        f"<b>{html.escape(hijri_date_text())}</b>\n"
        f"<b>• من نفائس كتب أهل العلم •</b>\n\n"
        f"<blockquote>{passage}</blockquote>"
        f"{explanation_html}\n\n"
        f"<b>المصدر</b>\n"
        f"<blockquote>{' — '.join(source_lines)}</blockquote>\n"
        f'<a href="{candidate["source_url"]}">عرض بيانات الكتاب في تراث</a>'
        f"\n\n{FOOTER}"
    )
    return message


# -------------------- تيليجرام --------------------

def telegram_request(method, payload):
    if not TELEGRAM_TOKEN:
        raise RuntimeError("متغير TELEGRAM_TOKEN غير مضبوط في Railway")
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/{method}"
    response = requests.post(url, json=payload, timeout=TELEGRAM_TIMEOUT)
    response.raise_for_status()
    data = response.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram API: {data}")
    return data.get("result")


def send_message(text):
    return telegram_request("sendMessage", {
        "chat_id": CHANNEL_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    })


def send_daily_poll():
    # استطلاع عام للتفاعل، ولا يُرسل إلا بعد نجاح منشور 21:00.
    return telegram_request("sendPoll", {
        "chat_id": CHANNEL_ID,
        "question": "ما الأثر الذي تحرصين على أخذه من قراءة كتب أهل العلم؟",
        "options": [
            "العمل بما أتعلمه",
            "محاسبة النفس وإصلاحها",
            "زيادة العلم والفهم",
        ],
        "is_anonymous": True,
        "allows_multiple_answers": False,
    })


# -------------------- دورة النشر --------------------

def publish(topic_name, topic, history, is_last_post=False):
    candidate = choose_passage(topic, history)
    if not candidate:
        log.warning("لم نعثر على نص مناسب غير مكرر لموضوع: %s", topic_name)
        return False

    message = build_message(candidate, topic)
    send_message(message)

    # نحفظ بعد نجاح تيليجرام فقط.
    remember_post(
        candidate["text"],
        candidate["display_book"],
        candidate["author"],
        candidate["volume"],
        candidate["page"],
        history,
    )

    log.info(
        "تم النشر: %s | %s | %s | الجزء %s | الصفحة %s",
        topic_name,
        candidate["display_book"],
        candidate["author"],
        candidate["volume"],
        candidate["page"],
    )

    if is_last_post:
        try:
            send_daily_poll()
            log.info("تم نشر استطلاع نهاية اليوم بعد منشور 21:00")
        except Exception as exc:
            log.exception("تعذر نشر استطلاع نهاية اليوم: %s", exc)

    return True


def main():
    if not TELEGRAM_TOKEN:
        raise SystemExit("أضف TELEGRAM_TOKEN في متغيرات Railway.")
    if not CHANNEL_ID:
        raise SystemExit("أضف CHANNEL_ID في متغيرات Railway.")

    os.makedirs(DATA_DIR, exist_ok=True)
    history = load_history()

    log.info("بدأ بوت ريحانة. المنطقة الزمنية: %s", TIMEZONE)
    log.info("مصدر النصوص: واجهة تراث العامة.")

    # منشور فوري مرة واحدة فقط في اليوم، ولا يتبعه استطلاع.
    today = datetime.now(TIMEZONE).date().isoformat()
    if history.get("startup_date") != today:
        startup_topic = {
            "name": "من نفائس كتب أهل العلم",
            "queries": ["تزكية النفس", "الذكر والرضا", "الصبر وحسن الخلق"],
        }
        try:
            if publish("منشور بدء التشغيل", startup_topic, history):
                history["startup_date"] = today
                save_history(history)
        except Exception as exc:
            log.exception("فشل منشور بدء التشغيل: %s", exc)

    attempted = set()

    while True:
        now = datetime.now(TIMEZONE)
        today_key = now.date().isoformat()
        current_time = now.strftime("%H:%M")

        if current_time in PUBLISH_TIMES:
            run_key = f"{today_key}_{current_time}"
            if run_key not in attempted and run_key not in history.get("runs", []):
                attempted.add(run_key)
                topic = PUBLISH_TIMES[current_time]
                try:
                    success = publish(
                        topic["name"],
                        topic,
                        history,
                        is_last_post=(current_time == "21:00"),
                    )
                    if success:
                        history["runs"].append(run_key)
                        history["runs"] = history["runs"][-500:]
                        save_history(history)
                except Exception as exc:
                    log.exception("فشل النشر في %s: %s", current_time, exc)

        # نظّف مفاتيح المحاولات القديمة.
        if len(attempted) > 20:
            attempted = {key for key in attempted if key.startswith(today_key)}

        time.sleep(15)


if __name__ == "__main__":
    main()
