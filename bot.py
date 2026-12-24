import os, re, json, time, html, hashlib, logging, requests
from datetime import datetime
from zoneinfo import ZoneInfo
from hijridate import Gregorian

BOT_TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
CHANNEL_ID = os.getenv("CHANNEL_ID", "@Athar_Dz_Islamicc").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
TIMEZONE_NAME = os.getenv("TZ", "Africa/Algiers").strip()
TIMEZONE = ZoneInfo(TIMEZONE_NAME)

DATA_DIR = "/data" if os.path.isdir("/data") else "."
HISTORY_FILE = os.path.join(DATA_DIR, "published_history.json")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
TELEGRAM_URL = f"https://api.telegram.org/bot{BOT_TOKEN}"

CHANNEL_LINK = "https://t.me/Athar_Dz_Islamicc"
FOOTER = (
    "\n\n━━━━━━━━━━━━━━\n"
    f'<a href="{CHANNEL_LINK}">•قناة رَيْحَانَةُ المَغْرِبِ الأَوْسَطِ•</a>\n'
    "•صدقة جارية لأمي أم حمزة وعقيدة غ ـفر الله لها• 🖤"
)
MAX_HISTORY = 500
SCHEDULE = {
    "07:00": "إشراقات قرآنية وتدبر",
    "12:00": "فوائد علمية من أقوال العلماء",
    "17:00": "رقائق ومواعظ وتفاعل المتابعين",
    "21:00": "وقفة إيمانية ومحاسبة النفس",
}
HIJRI_MONTHS = [
    "مُحَرَّم", "صَفَر", "ربيع الأول", "ربيع الآخر",
    "جمادى الأولى", "جمادى الآخرة", "رجب", "شعبان",
    "رمضان", "شوال", "ذو القعدة", "ذو الحجة"
]

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("Rayhana")
session = requests.Session()

def get_hijri_date():
    now = datetime.now(TIMEZONE)
    h = Gregorian(now.year, now.month, now.day).to_hijri()
    return f"{h.day} {HIJRI_MONTHS[h.month - 1]} {h.year} هـ"

def load_history():
    if not os.path.exists(HISTORY_FILE):
        return {"titles": [], "bodies": [], "runs": []}
    with open(HISTORY_FILE, encoding="utf-8") as f:
        data = json.load(f)
    return {
        "titles": data.get("titles", []),
        "bodies": data.get("bodies", []),
        "runs": data.get("runs", [])
    }

def save_history(data):
    tmp = HISTORY_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, HISTORY_FILE)

def normalize(text):
    text = text.lower().strip()
    text = re.sub(r"[ًٌٍَُِّْـ]", "", text)
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text)

def digest(text):
    return hashlib.sha256(normalize(text).encode("utf-8")).hexdigest()

def is_duplicate(post, history):
    th = digest(post["title"])
    bh = digest(post["body"])
    if th in {x.get("hash") for x in history["titles"]}:
        return True
    if bh in {x.get("hash") for x in history["bodies"]}:
        return True
    new_words = set(normalize(post["body"]).split())
    if len(new_words) >= 12:
        for old in history["bodies"][-120:]:
            old_words = set(old.get("text", "").split())
            if old_words:
                score = len(new_words & old_words) / max(1, len(new_words | old_words))
                if score >= 0.82:
                    return True
    return False

def record_success(post, run_key, history):
    today = datetime.now(TIMEZONE).strftime("%Y-%m-%d")
    history["titles"].append({
        "title": post["title"], "hash": digest(post["title"]), "date": today
    })
    body = normalize(post["body"])
    history["bodies"].append({
        "hash": digest(post["body"]), "text": body[:5000], "date": today
    })
    history["titles"] = history["titles"][-MAX_HISTORY:]
    history["bodies"] = history["bodies"][-120:]
    history["runs"].append(run_key)
    history["runs"] = history["runs"][-120:]
    save_history(history)

SYSTEM_PROMPT = """
أنت محرر مجلة رَيْحَانَةُ المَغْرِبِ الأَوْسَطِ، مجلة إسلامية شاملة وعميقة.
اكتب بالعربية الفصيحة السهلة، بعنوان واضح وفقرات منظمة، بين 100 و180 كلمة.
نوّع بين القرآن والتدبر، السنة الصحيحة، فوائد العلماء، التوبة وأعمال القلوب،
الأخلاق والآداب، الرقائق، السنن والعبادات، القصص والسير والتاريخ الإسلامي.
الأمانة العلمية واجبة: لا تختلق آية أو حديثا أو أثرا أو قول عالم أو كتابا أو رقما.
لا تنسب قولا إلا إذا كنت واثقا من نسبته. عند عدم التأكد اكتب تأملا تربويا أصليا
واجعل المصدر: "تأمل تربوي من صياغة المجلة". لا تقدم المختلف فيه كأنه إجماع.
التصويت اختياري ومحترم، من خيارين إلى أربعة، ولا تجعل كل منشور استطلاعا.
أخرج JSON صالحا فقط:
{"title":"عنوان","body":"النص","source":"المصدر أو تأمل تربوي من صياغة المجلة",
"poll":false,"question":"","options":[]}
لا تكتب HTML أو Markdown أو أي نص خارج JSON.
لا تكتب اسم القناة أو رابطها أو الخاتمة؛ سيضيفها البرنامج.
"""

def generate_post(category, history):
    titles = "\n".join("- " + x["title"] for x in history["titles"][-50:])
    bodies = "\n".join("- " + x.get("text", "")[:180] for x in history["bodies"][-20:])
    prompt = f"""
أنشئ منشورا جديدا لمجلة ريحانة.
التصنيف: {category}
التاريخ الميلادي: {datetime.now(TIMEZONE).strftime("%Y-%m-%d")}
التاريخ الهجري: {get_hijri_date()}
عناوين سابقة تجنبها:
{titles}
مقتطفات سابقة تجنب تكرار أفكارها وصياغاتها:
{bodies}
اكتب موضوعا جديدا. في موعد 17:00 يفضل التصويت المناسب.
لا تخترع التوثيق؛ عند الشك اكتب تأملا أصليا دون نسبة.
"""
    r = session.post(
        GROQ_URL,
        headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"},
        json={
            "model": MODEL,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.7,
            "max_completion_tokens": 2200,
            "response_format": {"type": "json_object"}
        },
        timeout=120
    )
    r.raise_for_status()
    return json.loads(r.json()["choices"][0]["message"]["content"])

def validate_post(post):
    if not isinstance(post, dict):
        raise ValueError("صيغة المنشور غير صحيحة")
    for key in ("title", "body", "source"):
        if not isinstance(post.get(key), str) or not post[key].strip():
            raise ValueError(f"حقل مفقود أو فارغ: {key}")
    if len(post["title"]) > 180 or len(post["body"]) > 3500 or len(post["source"]) > 350:
        raise ValueError("أحد حقول المنشور أطول من المسموح")
    if not isinstance(post.get("poll", False), bool):
        raise ValueError("قيمة poll غير صحيحة")
    if post.get("poll"):
        q, opts = post.get("question"), post.get("options")
        if not isinstance(q, str) or not q.strip() or len(q) > 300:
            raise ValueError("سؤال التصويت غير صالح")
        if not isinstance(opts, list) or not 2 <= len(opts) <= 4:
            raise ValueError("عدد خيارات التصويت يجب أن يكون من 2 إلى 4")
        if any(not isinstance(x, str) or not x.strip() or len(x) > 100 for x in opts):
            raise ValueError("أحد خيارات التصويت غير صالح")
    return post

def telegram_request(method, payload):
    r = session.post(f"{TELEGRAM_URL}/{method}", json=payload, timeout=45)
    r.raise_for_status()
    result = r.json()
    if not result.get("ok"):
        raise RuntimeError(result.get("description", "Telegram API error"))
    return result["result"]

def publish_post(post):
    message = (
        f"🗓️ <b>{html.escape(get_hijri_date())}</b>\n\n"
        f"📚 <b>{html.escape(post['title'])}</b>\n\n"
        f"{html.escape(post['body'])}\n\n"
        f"━━━━━━━━━━━━━━\n"
        f"📖 <i>{html.escape(post['source'])}</i>"
        f"{FOOTER}"
    )
    telegram_request("sendMessage", {
        "chat_id": CHANNEL_ID,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    })
    log.info("نُشر: %s", post["title"])
    if post.get("poll"):
        try:
            time.sleep(2)
            telegram_request("sendPoll", {
                "chat_id": CHANNEL_ID,
                "question": post["question"],
                "options": post["options"],
                "is_anonymous": True,
                "allows_multiple_answers": False
            })
        except Exception:
            log.exception("فشل التصويت؛ نص المنشور نُشر بنجاح")

def create_and_publish(category, slot):
    today = datetime.now(TIMEZONE).strftime("%Y-%m-%d")
    run_key = f"{today}_{slot}"
    history = load_history()
    if run_key in history["runs"]:
        log.info("هذا الموعد منشور سابقا اليوم: %s", run_key)
        return
    for attempt in range(1, 4):
        try:
            post = validate_post(generate_post(category, history))
            if is_duplicate(post, history):
                log.warning("محتوى مكرر أو شديد التشابه؛ إعادة التوليد")
                continue
            publish_post(post)
            record_success(post, run_key, history)
            log.info("حُفظ سجل النشر: %s", run_key)
            return
        except Exception:
            log.exception("فشلت المحاولة %s من 3", attempt)
            if attempt < 3:
                time.sleep(8)
    log.error("تعذر النشر للموعد: %s", run_key)

def run_scheduler():
    log.info("بدأ المجدول بتوقيت %s", TIMEZONE_NAME)
    while True:
        try:
            now = datetime.now(TIMEZONE)
            slot = now.strftime("%H:%M")
            if slot in SCHEDULE:
                create_and_publish(SCHEDULE[slot], slot)
        except Exception:
            log.exception("خطأ في المجدول")
        time.sleep(10)

def main():
    if not BOT_TOKEN:
        raise RuntimeError("أضف TELEGRAM_TOKEN في Railway Variables")
    if not CHANNEL_ID:
        raise RuntimeError("أضف CHANNEL_ID في Railway Variables")
    if not GROQ_API_KEY:
        raise RuntimeError("أضف GROQ_API_KEY في Railway Variables")
    os.makedirs(DATA_DIR, exist_ok=True)
    info = telegram_request("getMe", {})
    log.info("اتصل البوت بنجاح: @%s", info.get("username", "unknown"))
    log.info("التاريخ الهجري: %s", get_hijri_date())

    # منشور فوري عند أول تشغيل في كل يوم؛ لا يتكرر إذا كان مسجلا
    create_and_publish("منشور افتتاحي إيماني متنوع لمجلة ريحانة", "STARTUP")
    run_scheduler()

if __name__ == "__main__":
    main()
