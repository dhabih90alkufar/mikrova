# -*- coding: utf-8 -*-
"""بوت ريحانة الإسلامية: نصوص موثقة من كتب تراث ووقفة تربوية منفصلة."""
import os, re, json, time, html, hashlib, logging, random, unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo
from difflib import SequenceMatcher
import requests

try:
    from hijridate import Gregorian
except ImportError:
    Gregorian = None

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
CHANNEL_ID = os.getenv("CHANNEL_ID", "@b_water90au").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
TIMEZONE = ZoneInfo(os.getenv("TIMEZONE", "Africa/Algiers"))
DATA_DIR = "/data" if os.path.isdir("/data") else "."
HISTORY_FILE = os.path.join(DATA_DIR, "published_history.json")
TURATH_SEARCH_URL = "https://api.turath.io/search"
TURATH_PAGE_URL = "https://api.turath.io/page"

PUBLISH_TIMES = {
    "07:00": {"name": "إشراقات قرآنية", "queries": ["التدبر", "الذكر والدعاء", "الإيمان واليقين"]},
    "12:00": {"name": "بصائر شرعية", "queries": ["العلم والعمل", "النية والإخلاص", "اتباع السنة"]},
    "17:00": {"name": "تزكية ورقائق", "queries": ["الصبر والرضا", "أمراض القلوب", "التوبة والاستغفار"]},
    "21:00": {"name": "وقفة من كتب أهل العلم", "queries": ["محاسبة النفس", "حسن الخلق", "الآخرة والزهد"]},
}

# كل كتاب مع مؤلفه؛ جرى فصل كتابَي «الزهد» حتى لا يختلط المؤلفان.
BOOK_RULES = [
    ("صيد الخاطر", ("صيد الخاطر",), ("الجوزي",)),
    ("تلبيس إبليس", ("تلبيس إبليس",), ("الجوزي",)),
    ("صفة الصفوة", ("صفة الصفوة",), ("الجوزي",)),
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
    ("الزهد — الإمام أحمد", ("الزهد",), ("أحمد بن حنبل", "أحمد بن محمد")),
    ("الزهد — ابن المبارك", ("الزهد",), ("ابن المبارك", "عبد الله بن المبارك")),
    ("حلية الأولياء", ("حلية الأولياء", "حلية الاولياء"), ("أبو نعيم",)),
    ("سير أعلام النبلاء", ("سير أعلام النبلاء", "سير اعلام النبلاء"), ("الذهبي",)),
    ("تنبيه الغافلين", ("تنبيه الغافلين",), ("السمرقندي", "أبو الليث")),
    ("أدب الدنيا والدين", ("أدب الدنيا والدين",), ("الماوردي",)),
    ("روضة العقلاء", ("روضة العقلاء",), ("ابن حبان",)),
    ("بهجة المجالس", ("بهجة المجالس",), ("ابن عبد البر",)),
]
BOOK_SEARCH_NAMES = list(dict.fromkeys(rule[1][0] for rule in BOOK_RULES))
FOOTER = (
    '<a href="https://t.me/b_water90au">•قناة رَيْحَانَةُ المَغْرِبِ الأَوْسَطِ•</a>'
    '\n•صدقة جارية لأمي أم حمزة وعقيدة غ ـفر الله لها• 🖤'
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("rayhana")
session = requests.Session()
session.headers.update({"User-Agent": "RayhanaIslamicMagazine/1.2", "Accept": "application/json"})
PAGE_CACHE = {}


def normalize_text(value):
    return re.sub(r"\s+", " ", value if isinstance(value, str) else "").strip()


def normalize_arabic(value):
    value = normalize_text(value)
    value = "".join(ch for ch in unicodedata.normalize("NFKD", value) if not unicodedata.combining(ch))
    value = value.replace("ـ", "")
    value = re.sub(r"[إأآٱ]", "ا", value).replace("ى", "ي")
    return value


def parse_api_object(value, field_name="بيانات تراث"):
    if isinstance(value, dict):
        return value
    current = value
    for _ in range(3):
        if not isinstance(current, str) or not current.strip():
            break
        try:
            current = json.loads(current.strip())
        except (json.JSONDecodeError, TypeError):
            log.warning("%s ليست JSON صالحة", field_name)
            return {}
        if isinstance(current, dict):
            return current
    return current if isinstance(current, dict) else {}


def parse_api_list(value, field_name="نتائج تراث"):
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            result = json.loads(value)
            return result if isinstance(result, list) else []
        except (ValueError, TypeError):
            pass
    log.warning("%s ليست قائمة (النوع: %s)", field_name, type(value).__name__)
    return []


def api_string(value):
    return str(value).strip() if isinstance(value, (str, int, float)) else ""


def strip_html(raw):
    raw = re.sub(r"(?i)<br\s*/?>", "\n", raw or "")
    raw = re.sub(r"(?i)</(p|div|li|h[1-6])\s*>", "\n", raw)
    raw = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    return normalize_text(raw.replace("\u200f", "").replace("\u200e", ""))


def allowed_book(book_name, author_name):
    b, a = normalize_arabic(book_name), normalize_arabic(author_name)
    if not b or not a:
        return None
    for display, book_fragments, author_fragments in BOOK_RULES:
        if any(normalize_arabic(x) in b for x in book_fragments) and any(normalize_arabic(x) in a for x in author_fragments):
            return display
    return None


def load_history():
    empty = {"posted": [], "startup_date": "", "runs": []}
    try:
        with open(HISTORY_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("صيغة سجل النشر غير صحيحة")
        for key, default in empty.items():
            if not isinstance(data.get(key), type(default)):
                data[key] = default
        return data
    except FileNotFoundError:
        return empty
    except Exception:
        log.exception("تعذر قراءة سجل النشر")
        return empty


def save_history(data):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = HISTORY_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, HISTORY_FILE)


def text_hash(value):
    return hashlib.sha256(normalize_text(value).encode("utf-8")).hexdigest()


def already_published(text, history):
    digest, candidate = text_hash(text), normalize_text(text)
    for item in history.get("posted", []):
        if not isinstance(item, dict):
            continue
        if item.get("hash") == digest:
            return True
        old = normalize_text(item.get("text", ""))
        if old and SequenceMatcher(None, candidate, old).ratio() >= 0.90:
            return True
    return False


def remember_post(candidate, history):
    history.setdefault("posted", []).append({
        "hash": text_hash(candidate["text"]), "text": normalize_text(candidate["text"])[:1800],
        "book": candidate["display_book"], "author": candidate["author"],
        "volume": candidate["volume"], "page": candidate["page"],
        "date": datetime.now(TIMEZONE).isoformat(),
    })
    history["posted"] = history["posted"][-2000:]
    save_history(history)


def search_turath(query):
    r = session.get(TURATH_SEARCH_URL, params={"q": query, "ver": 3}, timeout=35)
    r.raise_for_status()
    payload = parse_api_object(r.json(), "استجابة بحث تراث")
    rows = parse_api_list(payload.get("data", []))
    log.info("بحث تراث: (%s) أعاد %d نتيجة", query, len(rows))
    return rows


def fetch_full_page(book_id, page_id):
    key = (str(book_id), str(page_id))
    if key in PAGE_CACHE:
        return PAGE_CACHE[key]
    r = session.get(TURATH_PAGE_URL, params={"book_id": book_id, "pg": page_id, "ver": 3}, timeout=30)
    r.raise_for_status()
    payload = parse_api_object(r.json(), "استجابة صفحة تراث")
    page_meta = parse_api_object(payload.get("meta", {}), "meta الصفحة")
    text = payload.get("text", "")
    result = (page_meta, text if isinstance(text, str) else "")
    PAGE_CACHE[key] = result
    return result


def useful_passage(text):
    """نقبل الفائدة القصيرة الواضحة؛ لا نشترط 180 حرفًا كما في النسخة السابقة."""
    clean = normalize_text(text)
    if len(clean) < 25 or len(clean.split()) < 4:
        return False
    if clean.count("...") >= 2 or clean.count("…") >= 2:
        return False
    if re.fullmatch(r"[\W\d_]+", clean):
        return False
    return True


def candidate_from_row(raw_row):
    row = parse_api_object(raw_row, "عنصر نتيجة البحث")
    if not row:
        return None
    original_meta = parse_api_object(row.get("meta", {}), "meta نتيجة البحث")
    if not original_meta:
        return None

    book_id = api_string(row.get("book_id") or original_meta.get("book_id") or original_meta.get("id"))
    page_id = api_string(original_meta.get("page_id"))
    if not book_id or not page_id:
        return None

    # نتحقق أولًا من بيانات نتيجة البحث لتجنب جلب صفحات كتب غير مطلوبة.
    book_name = api_string(original_meta.get("book_name"))
    author_name = api_string(original_meta.get("author_name"))
    display_book = allowed_book(book_name, author_name)
    if not display_book:
        return None

    meta, raw_text = original_meta, ""
    try:
        page_meta, full_text = fetch_full_page(book_id, page_id)
        # لا نفقد بيانات الكتاب والمؤلف إن كانت استجابة الصفحة ناقصة.
        meta = {**original_meta, **page_meta}
        raw_text = full_text
    except requests.RequestException as exc:
        log.debug("تعذر جلب الصفحة %s/%s: %s", book_id, page_id, exc)

    # لا نسمح لبيانات الصفحة بتغيير الكتاب/المؤلف إلى عنوان غير مطابق.
    final_book = api_string(meta.get("book_name") or book_name)
    final_author = api_string(meta.get("author_name") or author_name)
    final_display = allowed_book(final_book, final_author)
    if not final_display:
        return None

    passage = strip_html(raw_text)
    if not useful_passage(passage):
        snippet = strip_html(api_string(row.get("text") or row.get("snip")))
        # المقتطف يقبل فقط إذا كان مكتملًا ولا تظهر عليه علامة بتر.
        if not any(mark in snippet for mark in ("…", "...")) and useful_passage(snippet):
            passage = snippet
    if not useful_passage(passage):
        return None

    page = api_string(meta.get("page"))
    volume = api_string(meta.get("vol"))
    if not page:
        return None
    return {
        "text": passage[:3500], "book": final_book, "display_book": final_display,
        "author": final_author, "volume": volume, "page": page,
        "book_id": book_id, "page_id": page_id,
        "source_url": "https://app.turath.io/book/" + book_id,
    }


def collect_candidates(topic):
    # نبحث باسم كل كتاب في القائمة، لا عينة عشوائية من ستة كتب فقط.
    queries = list(dict.fromkeys(BOOK_SEARCH_NAMES + topic.get("queries", [])))
    random.shuffle(queries)
    candidates, seen_pages = [], set()
    book_counts = {rule[0]: 0 for rule in BOOK_RULES}
    stats = {"rows": 0, "valid": 0, "rejected": 0, "errors": 0}

    for query in queries:
        try:
            rows = search_turath(query)
            stats["rows"] += len(rows)
            inspected = 0
            for raw_row in rows:
                if inspected >= 6:
                    break
                row = parse_api_object(raw_row, "عنصر نتيجة البحث")
                meta = parse_api_object(row.get("meta", {}), "meta نتيجة البحث")
                # لا نستهلك طلب صفحة إلا إذا كان الكتاب والمؤلف ضمن القائمة.
                if not allowed_book(api_string(meta.get("book_name")), api_string(meta.get("author_name"))):
                    continue
                inspected += 1
                try:
                    item = candidate_from_row(row)
                    if not item:
                        stats["rejected"] += 1
                        continue
                    key = (item["book_id"], item["page_id"])
                    if key in seen_pages:
                        continue
                    seen_pages.add(key)
                    candidates.append(item)
                    book_counts[item["display_book"]] = book_counts.get(item["display_book"], 0) + 1
                    stats["valid"] += 1
                except (ValueError, TypeError, KeyError, requests.RequestException) as exc:
                    stats["errors"] += 1
                    log.warning("تعذر فحص نتيجة من (%s): %s", query, exc)
            time.sleep(0.20)
        except requests.RequestException as exc:
            stats["errors"] += 1
            log.warning("تعذر البحث في تراث عن (%s): %s", query, exc)
        # نكمل بقية أسماء الكتب حتى لا تحرم الكتب المتأخرة من فرصة البحث.

    log.info("حصيلة البحث: نتائج=%d، صالحة=%d، مستبعدة=%d، أخطاء=%d",
             stats["rows"], stats["valid"], stats["rejected"], stats["errors"])
    for book, count in book_counts.items():
        log.info("نتائج الكتاب [%s]: %d", book, count)
    return candidates


def choose_passage(topic, history):
    candidates = collect_candidates(topic)
    available = [c for c in candidates if not already_published(c["text"], history)]
    if not available:
        log.warning("لم نعثر على نص جديد صالح؛ المرشحة=%d", len(candidates))
        return None

    # توازن حقيقي: نفضّل الكتب الأقل ظهورًا في سجل النشر، ثم نختار عشوائيًا بينها.
    counts = {}
    for item in history.get("posted", []):
        if isinstance(item, dict):
            name = item.get("book", "")
            counts[name] = counts.get(name, 0) + 1
    least_used = min(counts.get(c["display_book"], 0) for c in available)
    pool = [c for c in available if counts.get(c["display_book"], 0) == least_used]
    chosen = random.choice(pool)
    log.info("اختيار متوازن: %s | مرات النشر السابقة: %d", chosen["display_book"], least_used)
    return chosen


def explain_passage(passage, book, author):
    if not GROQ_API_KEY:
        return ""
    prompt = f"""اكتب وقفة تربوية موجزة من 35 إلى 65 كلمة حول النص التالي فقط.
قد يكون النص قصيرًا؛ استخرج فائدته دون تكلف أو تكرار.
لا تنشئ آية أو حديثًا أو أثرًا، ولا تنسب أي عبارة للمؤلف، ولا تضف حكمًا شرعيًا.
اجعل الشرح منفصلًا بوضوح عن الاقتباس الأصلي.
النص من كتاب {book} للمؤلف {author}:
{passage}"""
    try:
        r = requests.post("https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"},
            json={"model": GROQ_MODEL, "messages": [
                {"role": "system", "content": "اشرح النص بأمانة ووضوح. لا تختلق اقتباسات ولا تضف معلومات غير موجودة."},
                {"role": "user", "content": prompt}], "temperature": 0.3, "max_tokens": 180}, timeout=45)
        r.raise_for_status()
        return normalize_text(r.json()["choices"][0]["message"]["content"])[:700]
    except Exception as exc:
        log.warning("تعذر توليد الوقفة؛ سينشر النص الأصلي دونها: %s", exc)
        return ""


def hijri_date_text():
    now = datetime.now(TIMEZONE)
    if Gregorian is None:
        return now.strftime("%Y-%m-%d")
    try:
        h = Gregorian(now.year, now.month, now.day).to_hijri()
        return f"{h.day} {h.month_name('ar')} {h.year} هـ"
    except Exception:
        return now.strftime("%Y-%m-%d")


def build_message(candidate):
    # Telegram يسمح برسالة محدودة الطول؛ نقصّ الاقتباس عند حد كلمة مع إبقاء علامة الحذف.
    original = candidate["text"]
    if len(original) > 2350:
        cut = original[:2350].rsplit(" ", 1)[0]
        original = cut + " …"
    passage = html.escape(original, quote=False)
    book = html.escape(candidate["display_book"], quote=False)
    author = html.escape(candidate["author"], quote=False)
    location = (f"الجزء {html.escape(candidate['volume'])}، " if candidate["volume"] else "") + f"الصفحة {html.escape(candidate['page'])}"
    explanation = explain_passage(candidate["text"], candidate["display_book"], candidate["author"])
    reflection = "\n\n<b>وقفة وتأمل</b>\n" + html.escape(explanation, quote=False) if explanation else ""
    return (f"<b>{html.escape(hijri_date_text())}</b>\n"
            "<b>• من نفائس كتب أهل العلم •</b>\n\n"
            f"<blockquote>{passage}</blockquote>{reflection}\n\n"
            "<b>المصدر</b>\n"
            f"<blockquote>الكتاب: {book}\nالمؤلف: {author}\n{location}</blockquote>\n"
            f"<a href=\"{candidate['source_url']}\">عرض بيانات الكتاب في تراث</a>\n\n{FOOTER}")


def telegram_request(method, payload):
    if not TELEGRAM_TOKEN:
        raise RuntimeError("متغير TELEGRAM_TOKEN غير مضبوط في Railway")
    r = requests.post(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/{method}", json=payload, timeout=30)
    r.raise_for_status()
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram API: {data}")
    return data.get("result")


def send_message(message):
    return telegram_request("sendMessage", {"chat_id": CHANNEL_ID, "text": message,
        "parse_mode": "HTML", "disable_web_page_preview": True})


def send_daily_poll():
    return telegram_request("sendPoll", {"chat_id": CHANNEL_ID,
        "question": "ما الأثر الذي تحرصين على أخذه من قراءة كتب أهل العلم؟",
        "options": ["العمل بما أتعلمه", "محاسبة النفس وإصلاحها", "زيادة العلم والفهم"],
        "is_anonymous": True, "allows_multiple_answers": False})


def publish(topic_name, topic, history, is_last_post=False):
    candidate = choose_passage(topic, history)
    if not candidate:
        log.warning("لم نعثر على نص جديد مناسب لموضوع: %s", topic_name)
        return False
    send_message(build_message(candidate))
    remember_post(candidate, history)
    log.info("تم النشر: %s | %s | %s | الجزء %s | الصفحة %s",
             topic_name, candidate["display_book"], candidate["author"], candidate["volume"], candidate["page"])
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
    log.info("مصدر النصوص: تراث؛ البحث يشمل جميع الكتب المعتمدة ثم موضوعات المنشور.")

    today = datetime.now(TIMEZONE).date().isoformat()
    if history.get("startup_date") != today:
        startup_topic = {"name": "من نفائس كتب أهل العلم",
                         "queries": ["تزكية النفس", "الذكر والرضا", "الصبر وحسن الخلق"]}
        try:
            if publish("منشور بدء التشغيل", startup_topic, history):
                history["startup_date"] = today
                save_history(history)
        except Exception as exc:
            log.exception("فشل منشور بدء التشغيل: %s", exc)

    attempted = set()
    while True:
        now = datetime.now(TIMEZONE)
        today_key, current_time = now.date().isoformat(), now.strftime("%H:%M")
        if current_time in PUBLISH_TIMES:
            run_key = f"{today_key}_{current_time}"
            if run_key not in attempted and run_key not in history.get("runs", []):
                attempted.add(run_key)
                topic = PUBLISH_TIMES[current_time]
                try:
                    success = publish(topic["name"], topic, history, current_time == "21:00")
                    if success:
                        history.setdefault("runs", []).append(run_key)
                        history["runs"] = history["runs"][-500:]
                        save_history(history)
                except Exception as exc:
                    log.exception("فشل النشر في %s: %s", current_time, exc)
        if len(attempted) > 20:
            attempted = {key for key in attempted if key.startswith(today_key)}
        time.sleep(15)


if __name__ == "__main__":
    main()
