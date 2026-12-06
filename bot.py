# -*- coding: utf-8 -*-
"""
بوت أنمي — يجلب الحلقات عبر Kitsu API
تشغيل:  python bot.py
التوكن يُقرأ من ملف .env (لا يُكتب داخل الكود).
"""
import json
import os
import sys
import time
import html
import urllib.request
import urllib.parse
import urllib.error

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ضمان طباعة العربية/الإيموجي على كونسول Windows (cp1252)
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


# ---------- الإعدادات ----------
def load_env():
    env = {}
    path = os.path.join(BASE_DIR, ".env")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    return env


ENV = load_env()
TOKEN = os.environ.get("BOT_TOKEN") or ENV.get("BOT_TOKEN", "")
ADMIN_ID = int(os.environ.get("ADMIN_ID") or ENV.get("ADMIN_ID", "0") or "0")

if not TOKEN:
    print("❌ خطأ: لم يُعثر على BOT_TOKEN في ملف .env")
    sys.exit(1)

TG = "https://api.telegram.org/bot" + TOKEN
KITSU = "https://kitsu.io/api/edge"
USERS_FILE = os.path.join(BASE_DIR, "users.json")
PAGE_SIZE = 8          # نتائج البحث لكل صفحة
EP_PAGE_SIZE = 10      # الحلقات لكل صفحة


# ---------- المستخدمون (للبث والإحصاء) ----------
def load_users():
    try:
        with open(USERS_FILE, encoding="utf-8") as f:
            return set(json.load(f))
    except Exception:
        return set()


def save_users(users):
    try:
        with open(USERS_FILE, "w", encoding="utf-8") as f:
            json.dump(sorted(users), f)
    except Exception as e:
        print("save_users err:", e)


USERS = load_users()


# ---------- HTTP ----------
def http_json(url, timeout=30):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; AnimeBot/1.0)",
        "Accept": "application/vnd.api+json",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def kitsu(path, params=None):
    url = KITSU + path
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    last = None
    for attempt in range(4):
        try:
            return http_json(url)
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429, 406):       # حدّ طلبات → انتظر ثم أعد
                time.sleep(1.5 * (attempt + 1))
                continue
            raise
    raise last


def tg(method, **params):
    clean = {k: v for k, v in params.items() if v is not None}
    data = urllib.parse.urlencode(clean).encode()
    req = urllib.request.Request(
        TG + "/" + method, data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(req, timeout=70) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def send_message(chat_id, text, kb=None):
    return tg("sendMessage", chat_id=chat_id, text=text, parse_mode="HTML",
              disable_web_page_preview="true",
              reply_markup=json.dumps(kb) if kb else None)


def edit_message(chat_id, message_id, text, kb=None):
    return tg("editMessageText", chat_id=chat_id, message_id=message_id, text=text,
              parse_mode="HTML", disable_web_page_preview="true",
              reply_markup=json.dumps(kb) if kb else None)


def send_photo(chat_id, photo, caption, kb=None):
    return tg("sendPhoto", chat_id=chat_id, photo=photo, caption=caption,
              parse_mode="HTML",
              reply_markup=json.dumps(kb) if kb else None)


def answer_cb(cb_id, text=None):
    try:
        tg("answerCallbackQuery", callback_query_id=cb_id, text=text)
    except Exception:
        pass


def safe_delete(chat_id, message_id):
    try:
        tg("deleteMessage", chat_id=chat_id, message_id=message_id)
    except Exception:
        pass


# ---------- أدوات التنسيق ----------
def esc(s):
    return html.escape(str(s if s is not None else ""))


def anime_title(a):
    at = a.get("attributes", a) or {}
    t = at.get("titles", {}) or {}
    return t.get("canonical") or at.get("canonicalTitle") or "بدون عنوان"


def kb_row(buttons):
    return {"inline_keyboard": buttons}


def main_menu():
    return kb_row([
        [{"text": "🔎 البحث عن أنمي", "callback_data": "srch"}],
        [{"text": "🔥 الأكثر شعبية", "callback_data": "top"}],
        [{"text": "ℹ️ المساعدة", "callback_data": "help"}],
    ])


def truncate(s, n):
    s = s or ""
    return s if len(s) <= n else s[: n - 1] + "…"


def render_search(results, page):
    """results: list of anime resource dicts; page: 0-based."""
    total = len(results)
    pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    page = max(0, min(page, pages - 1)) if pages else 0
    start = page * PAGE_SIZE
    chunk = results[start:start + PAGE_SIZE]

    rows = []
    for a in chunk:
        rows.append([{"text": "🎬 " + truncate(anime_title(a), 42),
                      "callback_data": "a:" + str(a["id"])}])

    nav = []
    if page > 0:
        nav.append({"text": "◀️ السابق", "callback_data": "sp:%d" % (page - 1)})
    if page < pages - 1:
        nav.append({"text": "التالي ▶️", "callback_data": "sp:%d" % (page + 1)})
    if nav:
        rows.append(nav)
    rows.append([{"text": "🏠 القائمة الرئيسية", "callback_data": "home"}])

    if not chunk:
        text = "❌ لم أجد نتائج. جرّب اسمًا آخر أو اكتبه بالإنجليزية."
    else:
        text = "📋 <b>نتائج البحث</b> (صفحة %d/%d):\nاختر أنميًا لعرض تفاصيله وحلقاته." % (page + 1, pages)
    return text, kb_row(rows), chunk, page


def build_details(a):
    at = a.get("attributes", {})
    title = anime_title(a)
    titles = at.get("titles", {}) or {}
    ja = titles.get("en_jp") or titles.get("en") or ""
    synopsis = at.get("synopsis") or "لا توجد نبذة."
    status = at.get("status") or "غير معروف"
    subtype = at.get("subtype") or ""
    eps = at.get("episodeCount")
    eps_txt = str(eps) if eps else "غير محدد"
    rating = at.get("averageRating") or "—"
    year = (at.get("startDate") or "")[:4]
    age = at.get("ageRating") or ""

    lines = ["🎬 <b>%s</b>" % esc(title)]
    if ja and ja != title:
        lines.append("🇯🇵 %s" % esc(ja))
    lines.append("")
    lines.append("📺 النوع: %s" % esc(subtype or "—"))
    lines.append("📊 الحالة: %s" % esc(status))
    lines.append("🎞 عدد الحلقات: %s" % esc(eps_txt))
    lines.append("⭐ التقييم: %s" % esc(rating))
    if year:
        lines.append("📅 السنة: %s" % esc(year))
    if age:
        lines.append("🔞 التصنيف: %s" % esc(age))
    lines.append("")
    lines.append("📖 <b>النبذة:</b>")
    lines.append(esc(truncate(synopsis, 700)))

    caption = "\n".join(lines)
    kb = kb_row([
        [{"text": "🎞 عرض الحلقات", "callback_data": "e:%s:0" % a["id"]}],
        [{"text": "🔎 بحث آخر", "callback_data": "srch"},
         {"text": "🏠 الرئيسية", "callback_data": "home"}],
    ])
    poster = (at.get("posterImage") or {}).get("original") \
        or (at.get("posterImage") or {}).get("medium")
    return caption, kb, poster


def render_episodes(episodes, anime_id, page, total_count):
    pages = (total_count + EP_PAGE_SIZE - 1) // EP_PAGE_SIZE
    pages = max(pages, 1)
    page = max(0, min(page, pages - 1))
    start = page * EP_PAGE_SIZE
    chunk = episodes[start:start + EP_PAGE_SIZE]

    lines = ["🎞 <b>الحلقات</b> (صفحة %d/%d)" % (page + 1, pages), ""]
    if not chunk:
        lines.append("⚠️ لا توجد حلقات متاحة لهذا الأنمي بعد.")
    for ep in chunk:
        at = ep.get("attributes", {})
        num = at.get("number")
        ep_t = (at.get("titles", {}) or {}).get("canonical") or at.get("canonicalTitle") or ""
        air = (at.get("airdate") or "")[:10]
        head = "الحلقة %s" % (num if num is not None else "?")
        if ep_t:
            head += ": " + ep_t
        if air:
            head += "  (%s)" % air
        lines.append("• " + esc(head))

    rows = []
    nav = []
    if page > 0:
        nav.append({"text": "◀️", "callback_data": "e:%s:%d" % (anime_id, page - 1)})
    if page < pages - 1:
        nav.append({"text": "▶️", "callback_data": "e:%s:%d" % (anime_id, page + 1)})
    if nav:
        rows.append(nav)
    rows.append([{"text": "🔙 تفاصيل الأنمي", "callback_data": "a:" + str(anime_id)}])
    rows.append([{"text": "🏠 الرئيسية", "callback_data": "home"}])
    return "\n".join(lines), kb_row(rows)


# ---------- ذاكرة نتائج البحث لكل مستخدم (للتصفح) ----------
SEARCH_CACHE = {}   # chat_id -> list of anime resources


WELCOME = (
    "👋 <b>أهلًا بك في بوت الأنمي!</b>\n\n"
    "أستطيع جلب معلومات الأنمي وقائمة حلقاته.\n"
    "🔎 ابحث بإرسال اسم الأنمي (بالعربية أو الإنجليزية)، أو اختر من الأزرار أدناه."
)


def help_text():
    return (
        "ℹ️ <b>المساعدة</b>\n\n"
        "🔎 <b>البحث:</b> أرسل اسم الأنمي مباشرة (مثل: Naruto أو ون بيس).\n"
        "🔥 <b>/top</b> — الأكثر شعبية.\n"
        "🎞 اختر أنميًا ثم اضغط «عرض الحلقات».\n"
        "🏠 <b>/start</b> — القائمة الرئيسية.\n\n"
        "المصدر: Kitsu API."
    )


def do_search(chat_id, query, page=0):
    try:
        data = kitsu("/anime", {"filter[text]": query, "page[limit]": 20})
    except Exception as e:
        send_message(chat_id, "⚠️ تعذّر الاتصال بمصدر البيانات. حاول لاحقًا.")
        print("search err:", e)
        return
    results = data.get("data", [])
    SEARCH_CACHE[chat_id] = results
    text, kb, _, _ = render_search(results, page)
    send_message(chat_id, text, kb)


def do_top(chat_id):
    try:
        data = kitsu("/anime", {"sort": "-userCount", "page[limit]": 20})
    except Exception as e:
        send_message(chat_id, "⚠️ تعذّر جلب القائمة. حاول لاحقًا.")
        print("top err:", e)
        return
    results = data.get("data", [])
    SEARCH_CACHE[chat_id] = results
    text, kb, _, _ = render_search(results, 0)
    text = "🔥 <b>الأكثر شعبية</b>\n" + text
    send_message(chat_id, text, kb)


def show_anime(chat_id, anime_id, source_msg_id=None):
    try:
        a = kitsu("/anime/" + str(anime_id))
        data = a.get("data")
    except Exception as e:
        send_message(chat_id, "⚠️ تعذّر جلب التفاصيل.")
        print("details err:", e)
        return
    if not data:
        send_message(chat_id, "❌ لم أجد هذا الأنمي.")
        return
    caption, kb, poster = build_details(data)
    if poster:
        try:
            if source_msg_id:
                safe_delete(chat_id, source_msg_id)
            send_photo(chat_id, poster, caption, kb)
            return
        except Exception as e:
            print("photo err, fallback to text:", e)
    if source_msg_id:
        try:
            edit_message(chat_id, source_msg_id, caption, kb)
            return
        except Exception:
            pass
    send_message(chat_id, caption, kb)


def show_episodes(chat_id, anime_id, page, source_msg_id=None):
    try:
        data = kitsu("/anime/%s/episodes" % anime_id,
                     {"page[limit]": EP_PAGE_SIZE, "page[offset]": page * EP_PAGE_SIZE})
        episodes = data.get("data", [])
        total = (data.get("meta", {}) or {}).get("count")
        if total is None:
            total = page * EP_PAGE_SIZE + len(episodes) + (EP_PAGE_SIZE if len(episodes) == EP_PAGE_SIZE else 0)
    except Exception as e:
        send_message(chat_id, "⚠️ تعذّر جلب الحلقات.")
        print("episodes err:", e)
        return
    text, kb = render_episodes(episodes, anime_id, page, total)
    if source_msg_id:
        try:
            edit_message(chat_id, source_msg_id, text, kb)
            return
        except Exception:
            pass
    send_message(chat_id, text, kb)


def handle_text(msg):
    chat_id = msg["chat"]["id"]
    text = (msg.get("text") or "").strip()
    if not text:
        return

    if msg["chat"].get("type") == "private" and chat_id not in USERS:
        USERS.add(chat_id)
        save_users(USERS)

    low = text.lower()

    if low in ("/start", "start"):
        send_message(chat_id, WELCOME, main_menu())
    elif low in ("/help", "help"):
        send_message(chat_id, help_text(), main_menu())
    elif low in ("/top", "top"):
        do_top(chat_id)
    elif low.startswith("/broadcast"):
        if chat_id != ADMIN_ID:
            send_message(chat_id, "⛔ هذا الأمر للآدمن فقط.")
            return
        content = text[len("/broadcast"):].strip()
        if not content:
            send_message(chat_id, "الصيغة: /broadcast نص الرسالة")
            return
        ok = fail = 0
        for uid in list(USERS):
            try:
                send_message(uid, content)
                ok += 1
            except Exception:
                fail += 1
            time.sleep(0.05)
        send_message(chat_id, "✅ تم البث: نجحت %d، فشلت %d، الإجمالي %d." % (ok, fail, len(USERS)))
    elif low in ("/stats", "stats"):
        if chat_id != ADMIN_ID:
            send_message(chat_id, "⛔ هذا الأمر للآدمن فقط.")
            return
        send_message(chat_id, "📊 عدد المستخدمين: %d\nالأدمن: %s" % (len(USERS), ADMIN_ID))
    elif low.startswith("/"):
        send_message(chat_id, "أمر غير معروف. استخدم /help")
    else:
        do_search(chat_id, text, 0)


def handle_callback(cb):
    data = cb.get("data", "")
    msg = cb.get("message", {})
    chat_id = msg.get("chat", {}).get("id")
    msg_id = msg.get("message_id")
    cb_id = cb.get("id")

    if data == "home":
        answer_cb(cb_id)
        try:
            edit_message(chat_id, msg_id, WELCOME, main_menu())
        except Exception:
            send_message(chat_id, WELCOME, main_menu())
    elif data == "srch":
        answer_cb(cb_id)
        try:
            edit_message(chat_id, msg_id, "🔎 <b>أرسل اسم الأنمي الآن</b>\nمثال: Naruto", main_menu())
        except Exception:
            send_message(chat_id, "🔎 أرسل اسم الأنمي الآن.")
    elif data == "help":
        answer_cb(cb_id)
        try:
            edit_message(chat_id, msg_id, help_text(), main_menu())
        except Exception:
            send_message(chat_id, help_text(), main_menu())
    elif data == "top":
        answer_cb(cb_id)
        do_top(chat_id)
    elif data.startswith("sp:"):
        answer_cb(cb_id)
        page = int(data.split(":")[1])
        results = SEARCH_CACHE.get(chat_id, [])
        text, kb, _, _ = render_search(results, page)
        try:
            edit_message(chat_id, msg_id, text, kb)
        except Exception:
            send_message(chat_id, text, kb)
    elif data.startswith("a:"):
        answer_cb(cb_id)
        show_anime(chat_id, data.split(":")[1], msg_id)
    elif data.startswith("e:"):
        answer_cb(cb_id)
        _, anime_id, page = data.split(":")
        show_episodes(chat_id, anime_id, int(page), msg_id)
    else:
        answer_cb(cb_id)


def process(update):
    if "message" in update:
        handle_text(update["message"])
    elif "callback_query" in update:
        handle_callback(update["callback_query"])


def main():
    print("🤖 البوت يعمل الآن ... (الأدمن: %s)" % ADMIN_ID)
    print("   للتحقق: افتح البوت واضغط /start")
    offset = None
    while True:
        try:
            resp = tg("getUpdates", offset=offset, timeout=50)
        except Exception as e:
            print("getUpdates err:", e)
            time.sleep(3)
            continue
        for upd in resp.get("result", []):
            offset = upd["update_id"] + 1
            try:
                process(upd)
            except Exception as e:
                print("handler err:", e)


if __name__ == "__main__":
    main()