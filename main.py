
import os
import re
import time
import asyncio
from collections import defaultdict, deque

from rubpy import BotClient
from rubpy.bot import filters
from rubpy.bot.models import Keypad, KeypadRow, Button
from rubpy.bot.enums import ChatKeypadTypeEnum

from botix_library import BotixDB


# ==================================================
# تنظیمات اصلی
# ==================================================

TOKEN = os.getenv("RUBIKA_TOKEN", "").strip()
OWNER_ID = os.getenv("OWNER_ID", "").strip()

if not TOKEN or not OWNER_ID:
    raise RuntimeError("توکن یا شناسه مالک در Secrets تنظیم نشده است.")

bot = BotClient(TOKEN, rate_limit=1.0)
db = BotixDB()

states = {}
message_cache = defaultdict(lambda: deque(maxlen=500))
spam_cache = defaultdict(deque)
speaker_cache = defaultdict(float)

URL_RE = re.compile(
    r"(https?://|www\.|rubika\.ir/|t\.me/)",
    re.IGNORECASE
)


# ==================================================
# ساخت کیبورد
# ==================================================

def make_keypad(rows):
    return Keypad(
        rows=[
            KeypadRow(
                buttons=[
                    Button(
                        id=f"botix_{r}_{c}",
                        type="Simple",
                        button_text=label
                    )
                    for c, label in enumerate(row)
                ]
            )
            for r, row in enumerate(rows)
        ],
        resize_keyboard=True,
        on_time_keyboard=False
    )


OWNER_KEYPAD = make_keypad([
    ["🟢 روشن کردن", "🔴 خاموش کردن"],
    ["📊 آمار ربات", "👥 فهرست مدیران"],
    ["➕ افزودن مدیر", "➖ حذف مدیر"],
    ["🛡 مدیریت امنیت", "🗣 مدیریت سخنگو"],
    ["📌 عضویت اجباری", "📢 ارسال همگانی"],
    ["📚 راهنمای دستورات"]
])

SECURITY_KEYPAD = make_keypad([
    ["🔗 ضدلینک روشن", "🔗 ضدلینک خاموش"],
    ["🚫 ضداسپم روشن", "🚫 ضداسپم خاموش"],
    ["🔙 بازگشت به پنل"]
])

SPEAKER_KEYPAD = make_keypad([
    ["🗣 سخنگو خاموش"],
    ["🗣 سخنگو کم‌حرف"],
    ["🗣 سخنگو پرحرف"],
    ["🔙 بازگشت به پنل"]
])

REQUIRED_KEYPAD = make_keypad([
    ["➕ افزودن عضویت اجباری"],
    ["📋 فهرست عضویت اجباری"],
    ["➖ حذف عضویت اجباری"],
    ["🔙 بازگشت به پنل"]
])

USER_KEYPAD = make_keypad([
    ["🚀 شروع", "📖 راهنما"],
    ["🆔 شناسه", "✅ فعال"]
])


# ==================================================
# ترجمه دکمه‌ها به دستور
# ==================================================

BUTTON_COMMANDS = {
    "🟢 روشن کردن": "روشن کردن",
    "🔴 خاموش کردن": "خاموش کردن",
    "📊 آمار ربات": "آمار ربات",
    "👥 فهرست مدیران": "فهرست مدیران",
    "➕ افزودن مدیر": "افزودن مدیر",
    "➖ حذف مدیر": "حذف مدیر",

    "🛡 مدیریت امنیت": "منوی امنیت",
    "🗣 مدیریت سخنگو": "منوی سخنگو",
    "📌 عضویت اجباری": "منوی عضویت",

    "🔗 ضدلینک روشن": "ضدلینک روشن",
    "🔗 ضدلینک خاموش": "ضدلینک خاموش",
    "🚫 ضداسپم روشن": "ضداسپم روشن",
    "🚫 ضداسپم خاموش": "ضداسپم خاموش",

    "🗣 سخنگو خاموش": "سخنگو خاموش",
    "🗣 سخنگو کم‌حرف": "سخنگو کم‌حرف",
    "🗣 سخنگو پرحرف": "سخنگو پرحرف",

    "➕ افزودن عضویت اجباری": "افزودن عضویت اجباری",
    "📋 فهرست عضویت اجباری": "فهرست عضویت اجباری",
    "➖ حذف عضویت اجباری": "حذف عضویت اجباری",

    "📢 ارسال همگانی": "ارسال همگانی",
    "📚 راهنمای دستورات": "راهنمای دستورات",

    "🔙 بازگشت به پنل": "مدیریت ربات",

    "🚀 شروع": "شروع",
    "📖 راهنما": "راهنما",
    "🆔 شناسه": "شناسه",
    "✅ فعال": "فعال"
}


# ==================================================
# منوهای متنی
# ==================================================

USER_MENU = """
🤖 BOTIX GARD

به ربات مدیریت گروه خوش آمدید.

دستورات:
شروع
راهنما
شناسه
فعال

برای استفاده از امکانات گروه،
ربات را به گروه اضافه کنید.
"""

GROUP_HELP = """
🛡 راهنمای BOTIX GARD

مدیریت اعضا:
اخطار شناسه
پاک کردن اخطار شناسه
اخراج شناسه
مسدود شناسه
رفع مسدودی شناسه
ارتقا شناسه

مدیریت پیام:
حذف
پاکسازی تعداد
کیل شناسه تعداد

مدیریت گروه:
قفل
بازکردن
قفل زمان‌دار ۱۰ دقیقه
قوانین
تنظیم قوانین متن
آمار گروه

امنیت:
ضدلینک روشن
ضدلینک خاموش
ضداسپم روشن
ضداسپم خاموش

خوشامدگویی:
خوشامد روشن
خوشامد خاموش
تنظیم خوشامد متن

کلمات ممنوعه:
افزودن کلمه
حذف کلمه
فهرست کلمات

سرگرمی:
امتیاز
برترین‌ها
"""


# ==================================================
# ابزارهای عمومی
# ==================================================

def is_owner(uid):
    return str(uid) == OWNER_ID


def is_manager(uid):
    return is_owner(uid) or db.is_admin(str(uid))


def is_group_manager(chat_id, uid):
    return (
        is_manager(uid)
        or db.is_group_manager(chat_id, uid)
    )


async def reply(update, text):
    try:
        await update.reply(str(text))
    except Exception as exc:
        print("REPLY ERROR:", repr(exc))


async def send_panel(update, text, keypad):
    try:
        await update.reply(
            text,
            chat_keypad=keypad,
            chat_keypad_type=ChatKeypadTypeEnum.NEW
        )
    except Exception as exc:
        print("KEYPAD ERROR:", repr(exc))
        await reply(update, text)


def message_id_of(msg):
    if not msg:
        return None

    value = getattr(msg, "message_id", None)

    if value is None:
        return None

    return str(
        getattr(value, "message_id", None) or value
    )


async def delete_by_id(chat_id, msg_id):
    try:
        await bot.delete_message(
            str(chat_id),
            str(msg_id)
        )
        return True
    except Exception as exc:
        print("DELETE ERROR:", repr(exc))
        return False


async def delete_current(update):
    try:
        await update.delete()
        return True
    except Exception as exc:
        print("DELETE CURRENT ERROR:", repr(exc))
        return False


def parse_duration(value):
    match = re.fullmatch(
        r"\s*(\d+)\s*(ثانیه|دقیقه|ساعت|روز)\s*",
        value
    )

    if not match:
        return None

    amount = int(match.group(1))

    multipliers = {
        "ثانیه": 1,
        "دقیقه": 60,
        "ساعت": 3600,
        "روز": 86400
    }

    seconds = amount * multipliers[match.group(2)]

    if seconds <= 0 or seconds > 31536000:
        return None

    return seconds


def replied_user_id(msg):
    forwarded = getattr(msg, "forwarded_from", None)

    if forwarded:
        return getattr(forwarded, "from_sender_id", None)

    return None


# ==================================================
# عضویت اجباری
# ==================================================

async def check_membership(uid):

    for item in db.required_chats():

        try:
            member = await bot.get_chat_member(
                str(item["chat_id"]),
                str(uid)
            )

            status = str(
                getattr(member, "status", "")
            ).lower()

            if any(
                word in status
                for word in ("left", "kicked", "banned")
            ):
                return False

        except Exception as exc:
            print("MEMBERSHIP ERROR:", repr(exc))
            return False

    return True


# ==================================================
# وضعیت قفل گروه
# ==================================================

def group_locked(chat_id):

    until = int(
        db.group_get(chat_id, "lock_until", "0") or 0
    )

    if until == 0:
        return False

    if until > int(time.time()):
        return True

    db.group_set(chat_id, "lock_until", "0")
    return False


# ==================================================
# پنل مالک
# ==================================================

async def show_owner(update):

    users, groups = db.counts()

    status = (
        "روشن 🟢"
        if db.get("bot_status", "on") == "on"
        else "خاموش 🔴"
    )

    await send_panel(
        update,
        "🛡 BOTIX GARD\n"
        "پنل اختصاصی مالک\n\n"
        f"وضعیت: {status}\n"
        f"👤 کاربران: {users}\n"
        f"👥 گروه‌ها: {groups}\n\n"
        "یک گزینه را انتخاب کنید:",
        OWNER_KEYPAD
    )


async def broadcast(text):

    success = 0
    failed = 0

    if db.get("broadcast_enabled", "on") != "on":
        return 0, len(db.groups())

    for group in db.groups():

        try:
            await bot.send_message(
                str(group["chat_id"]),
                text
            )
            success += 1

        except Exception as exc:
            failed += 1
            print("BROADCAST ERROR:", repr(exc))

        await asyncio.sleep(1.3)

    return success, failed


# ==================================================
# مدیریت پیام خصوصی
# ==================================================

async def handle_private(update):

    msg = update.new_message

    if not msg:
        return

    uid = str(msg.sender_id or "")
    text = (msg.text or "").strip()

    if not uid:
        return

    db.add_user(uid)

    text = BUTTON_COMMANDS.get(text, text)

    # لغو عملیات
    if text in ("لغو", "انصراف"):

        states.pop(uid, None)

        await reply(update, "عملیات لغو شد.")
        return

    # شروع
    if text in ("شروع", "/start"):

        states.pop(uid, None)

        if is_owner(uid):
            await show_owner(update)
        else:
            await send_panel(
                update,
                USER_MENU,
                USER_KEYPAD
            )

        return

    # شناسه
    if text in ("شناسه", "/id"):

        await reply(
            update,
            f"شناسه شما:\n{uid}"
        )
        return

    # راهنما
    if text in ("راهنما", "/help"):

        await reply(
            update,
            USER_MENU + "\n\n" + GROUP_HELP
        )
        return

    # فعال‌سازی
    if text in ("فعال", "/active"):

        if await check_membership(uid):

            db.set("user_active_" + uid, "on")

            await reply(
                update,
                "✅ عضویت شما تأیید شد."
            )

        else:

            await reply(
                update,
                "❌ ابتدا در تمام مقصدهای اجباری عضو شوید."
            )

        return

    # مالک و مدیر
    if not is_manager(uid):

        await reply(
            update,
            "⛔ شما اجازه مدیریت ربات را ندارید."
        )
        return

    # ==================================================
    # حالت‌های انتظار ورودی
    # ==================================================

    state = states.get(uid)

    if state == "add_admin":

        db.add_admin(text)

        states.pop(uid, None)

        await reply(update, "✅ مدیر اضافه شد.")
        return

    if state == "remove_admin":

        result = db.remove_admin(text)

        states.pop(uid, None)

        await reply(
            update,
            "✅ مدیر حذف شد."
            if result else "مدیر پیدا نشد."
        )
        return

    if state == "add_required":

        parts = text.split("|", 2)

        if len(parts) < 2:

            await reply(
                update,
                "فرمت صحیح:\n"
                "شناسه مقصد | عنوان | لینک"
            )
            return

        chat_id = parts[0].strip()
        title = parts[1].strip()
        link = parts[2].strip() if len(parts) > 2 else ""

        if not chat_id or not title:

            await reply(update, "اطلاعات ناقص است.")
            return

        db.add_required_chat(
            chat_id,
            title,
            link
        )

        states.pop(uid, None)

        await reply(update, "✅ مقصد ثبت شد.")
        return

    if state == "remove_required":

        db.remove_required_chat(text)

        states.pop(uid, None)

        await reply(update, "درخواست حذف مقصد انجام شد.")
        return

    if state == "broadcast":

        states[uid] = {
            "action": "broadcast_confirm",
            "message": text
        }

        await reply(
            update,
            "📢 پیام آماده ارسال است.\n\n"
            "برای تأیید بنویس: تأیید\n"
            "برای لغو بنویس: لغو"
        )
        return

    if isinstance(state, dict):

        if state.get("action") == "broadcast_confirm":

            if text == "تأیید":

                payload = state["message"]

                states.pop(uid, None)

                ok, fail = await broadcast(payload)

                await reply(
                    update,
                    f"📢 پایان ارسال\n"
                    f"موفق: {ok}\n"
                    f"ناموفق: {fail}"
                )

            else:

                states.pop(uid, None)

                await reply(update, "ارسال لغو شد.")

            return

    # ==================================================
    # زیرمنوها
    # ==================================================

    if text in ("مدیریت ربات", "پنل", "منو"):

        if is_owner(uid):
            states.pop(uid, None)
            await show_owner(update)
        else:
            await reply(update, "⛔ فقط مالک دسترسی دارد.")

        return

    if text == "منوی امنیت":

        if not is_owner(uid):
            await reply(update, "⛔ دسترسی غیرمجاز")
            return

        await send_panel(
            update,
            "🛡 مدیریت امنیت BOTIX GARD",
            SECURITY_KEYPAD
        )
        return

    if text == "منوی سخنگو":

        if not is_owner(uid):
            await reply(update, "⛔ دسترسی غیرمجاز")
            return

        await send_panel(
            update,
            "🗣 تنظیمات سخنگو",
            SPEAKER_KEYPAD
        )
        return

    if text == "منوی عضویت":

        if not is_owner(uid):
            await reply(update, "⛔ دسترسی غیرمجاز")
            return

        await send_panel(
            update,
            "📌 مدیریت عضویت اجباری",
            REQUIRED_KEYPAD
        )
        return

    # ==================================================
    # کنترل روشن و خاموش
    # ==================================================

    if text == "روشن کردن":

        if not is_owner(uid):
            await reply(update, "⛔ فقط مالک اجازه دارد.")
            return

        db.set("bot_status", "on")

        await reply(update, "🟢 ربات روشن شد.")
        await show_owner(update)
        return

    if text == "خاموش کردن":

        if not is_owner(uid):
            await reply(update, "⛔ فقط مالک اجازه دارد.")
            return

        db.set("bot_status", "off")

        await reply(
            update,
            "🔴 ربات خاموش شد.\n"
            "فقط کنترل خصوصی مالک فعال باقی می‌ماند."
        )
        return

    # ==================================================
    # آمار
    # ==================================================

    if text in ("آمار", "آمار ربات"):

        users, groups = db.counts()

        await reply(
            update,
            "📊 آمار BOTIX GARD\n\n"
            f"کاربران: {users}\n"
            f"گروه‌ها: {groups}"
        )
        return

    # ==================================================
    # مدیریت مدیران
    # ==================================================

    if text == "فهرست مدیران":

        result = "\n".join(
            row["user_id"]
            for row in db.admin_list()
        ) or "مدیری ثبت نشده است."

        await reply(
            update,
            "👥 فهرست مدیران:\n" + result
        )
        return

    if text == "افزودن مدیر":

        if not is_owner(uid):
            await reply(update, "⛔ فقط مالک مجاز است.")
            return

        states[uid] = "add_admin"

        await reply(update, "شناسه مدیر را ارسال کنید.")
        return

    if text == "حذف مدیر":

        if not is_owner(uid):
            await reply(update, "⛔ فقط مالک مجاز است.")
            return

        states[uid] = "remove_admin"

        await reply(update, "شناسه مدیر را ارسال کنید.")
        return

    # ==================================================
    # عضویت اجباری
    # ==================================================

    if text == "افزودن عضویت اجباری":

        if not is_owner(uid):
            await reply(update, "⛔ فقط مالک مجاز است.")
            return

        states[uid] = "add_required"

        await reply(
            update,
            "شناسه مقصد | عنوان | لینک عضویت\n\n"
            "مثال:\n"
            "شناسه | کانال من | لینک"
        )
        return

    if text == "فهرست عضویت اجباری":

        result = "\n".join(
            f'{r["chat_id"]} | {r["title"]} | {r["link"]}'
            for r in db.required_chats()
        ) or "مقصدی ثبت نشده است."

        await reply(update, result)
        return

    if text == "حذف عضویت اجباری":

        if not is_owner(uid):
            await reply(update, "⛔ فقط مالک مجاز است.")
            return

        states[uid] = "remove_required"

        await reply(update, "شناسه مقصد را ارسال کنید.")
        return

    # ==================================================
    # ارسال همگانی
    # ==================================================

    if text == "ارسال همگانی":

        if not is_owner(uid):
            await reply(update, "⛔ فقط مالک مجاز است.")
            return

        states[uid] = "broadcast"

        await reply(
            update,
            "متن پیام همگانی را ارسال کنید."
        )
        return

    # ==================================================
    # تنظیمات امنیت
    # ==================================================

    if text in ("ضدلینک روشن", "ضدلینک خاموش"):

        if not is_owner(uid):
            await reply(update, "⛔ فقط مالک مجاز است.")
            return

        value = "on" if text.endswith("روشن") else "off"

        db.set("anti_link", value)

        await reply(
            update,
            "وضعیت ضدلینک: " + value
        )
        return

    if text in ("ضداسپم روشن", "ضداسپم خاموش"):

        if not is_owner(uid):
            await reply(update, "⛔ فقط مالک مجاز است.")
            return

        value = "on" if text.endswith("روشن") else "off"

        db.set("anti_spam", value)

        await reply(
            update,
            "وضعیت ضداسپم: " + value
        )
        return

    # ==================================================
    # سخنگو
    # ==================================================

    if text == "سخنگو خاموش":
        db.set("speaker", "off")
        await reply(update, "سخنگو خاموش شد.")
        return

    if text == "سخنگو کم‌حرف":
        db.set("speaker", "low")
        await reply(update, "سخنگوی کم‌حرف فعال شد.")
        return

    if text == "سخنگو پرحرف":
        db.set("speaker", "high")
        await reply(update, "سخنگوی پرحرف فعال شد.")
        return

    await reply(
        update,
        "گزینه شناخته نشد.\n"
        "برای بازگشت از دستور مدیریت ربات استفاده کن."
    )


# ==================================================
# مدیریت پیام‌های گروه
# ==================================================

async def handle_group(update):

    msg = update.new_message

    if not msg:
        return

    chat_id = str(update.chat_id or "")
    uid = str(msg.sender_id or "")
    text = (msg.text or "").strip()

    if not chat_id:
        return

    db.add_group(chat_id)

    if uid:
        db.add_user(uid)

    msg_id = message_id_of(msg)

    if msg_id:

        message_cache[chat_id].append({
            "id": msg_id,
            "user": uid,
            "time": time.time()
        })

    if db.get("bot_status", "on") != "on":
        return

    privileged = bool(
        uid and is_group_manager(chat_id, uid)
    )

    # ==================================================
    # دستورات عمومی
    # ==================================================

    if text in ("راهنما", "دستورات"):

        await reply(update, GROUP_HELP)
        return

    if text in ("شناسه", "آیدی"):

        await reply(
            update,
            f"شناسه کاربر: {uid}\n"
            f"شناسه گروه: {chat_id}"
        )
        return

    if text == "قوانین":

        rules = db.group_get(
            chat_id,
            "rules",
            "قوانین هنوز تنظیم نشده‌اند."
        )

        await reply(
            update,
            "📜 قوانین گروه:\n" + rules
        )
        return

    if text == "آمار گروه":

        try:

            count = await bot.get_chat_member_count(chat_id)

            await reply(
                update,
                f"📊 تعداد اعضای گروه: {count}"
            )

        except Exception as exc:

            print("STATS ERROR:", repr(exc))

            await reply(
                update,
                "دریافت آمار ناموفق بود."
            )

        return

    # ==================================================
    # محافظت از گروه
    # ==================================================

    if not privileged:

        if group_locked(chat_id):

            await delete_current(update)
            return

        for row in db.active_restrictions(chat_id):

            if (
                row["user_id"] == uid
                and row["kind"] == "mute"
            ):

                await delete_current(update)
                return

        if (
            db.group_get(chat_id, "anti_link") == "on"
            and URL_RE.search(text)
        ):

            await delete_current(update)
            return

        if (
            db.get("anti_link", "off") == "on"
            and URL_RE.search(text)
        ):

            await delete_current(update)
            return

        if (
            db.group_get(chat_id, "anti_spam") == "on"
            or db.get("anti_spam", "off") == "on"
        ):

            now = time.time()
            key = (chat_id, uid)
            bucket = spam_cache[key]

            while bucket and now - bucket[0] > 8:
                bucket.popleft()

            bucket.append(now)

            if len(bucket) >= 6 or len(text) > 2500:

                await delete_current(update)
                return

        lower = text.lower()

        for word in db.blocked_words():

            if word and word in lower:

                await delete_current(update)
                return

    # ==================================================
    # سخنگو
    # ==================================================

    if not privileged:

        mode = db.get("speaker", "off")

        if mode != "off" and text:

            answer = None

            if "سلام" in text:
                answer = "سلام! خوش اومدی 🌹"

            elif "اسم ربات" in text:
                answer = "من BOTIX GARD هستم 🤖"

            elif "چه خبر" in text:
                answer = "همه‌چیز تحت کنترله! 😎"

            if answer:

                now = time.time()

                cooldown = 30 if mode == "low" else 8

                if now - speaker_cache[chat_id] >= cooldown:

                    await reply(update, answer)

                    speaker_cache[chat_id] = now

    # کاربران عادی اجازه اجرای دستورات مدیریتی ندارند
    if not privileged:
        return

    if not text:
        return

    # ==================================================
    # قوانین
    # ==================================================

    if text.startswith("تنظیم قوانین "):

        rules = text[len("تنظیم قوانین "):].strip()

        db.group_set(chat_id, "rules", rules)

        await reply(update, "✅ قوانین ذخیره شدند.")
        return

    # ==================================================
    # اخطار
    # ==================================================

    if text.startswith("اخطار "):

        target = text.split(maxsplit=1)[1].strip()

        amount = db.warn(chat_id, target)

        await reply(
            update,
            f"⚠️ اخطار ثبت شد.\n"
            f"شناسه: {target}\n"
            f"تعداد: {amount}"
        )

        if amount >= 3:

            try:

                await bot.ban_chat_member(
                    chat_id,
                    target
                )

                await reply(
                    update,
                    "عضو پس از سه اخطار مسدود شد."
                )

            except Exception as exc:

                print("BAN ERROR:", repr(exc))

                await reply(
                    update,
                    "مسدودسازی ناموفق بود."
                )

        return

    if text.startswith("پاک کردن اخطار "):

        target = text[len("پاک کردن اخطار "):].strip()

        db.clear_warnings(chat_id, target)

        await reply(update, "اخطارهای کاربر پاک شدند.")
        return

    # ==================================================
    # اخراج
    # ==================================================

    if text == "اخراج":

        await reply(
            update,
            "برای اخراج، شناسه کاربر را بنویس:\n"
            "اخراج شناسه"
        )
        return

    if text.startswith("اخراج "):

        target = text.split(maxsplit=1)[1].strip()

        try:

            await bot.ban_chat_member(chat_id, target)

            await bot.unban_chat_member(chat_id, target)

            await reply(update, "✅ عضو اخراج شد.")

        except Exception as exc:

            print("KICK ERROR:", repr(exc))

            await reply(update, "اخراج ناموفق بود.")

        return

    # ==================================================
    # مسدودسازی
    # ==================================================

    if text.startswith("مسدود "):

        target = text.split(maxsplit=1)[1].strip()

        try:

            await bot.ban_chat_member(chat_id, target)

            await reply(update, "✅ عضو مسدود شد.")

        except Exception as exc:

            print("BAN ERROR:", repr(exc))

            await reply(update, "مسدودسازی ناموفق بود.")

        return

    if text.startswith("رفع مسدودی "):

        target = text.split(maxsplit=1)[1].strip()

        try:

            await bot.unban_chat_member(chat_id, target)

            await reply(update, "رفع مسدودی انجام شد.")

        except Exception as exc:

            print("UNBAN ERROR:", repr(exc))

            await reply(update, "رفع مسدودی ناموفق بود.")

        return

    # ==================================================
    # ارتقا
    # ==================================================

    if text == "ارتقا":

        target = replied_user_id(msg)

        if not target:

            await reply(
                update,
                "برای ارتقا، شناسه کاربر را بنویس:\n"
                "ارتقا شناسه"
            )
            return

    elif text.startswith("ارتقا "):

        target = text.split(maxsplit=1)[1].strip()

    else:

        target = None

    if target:

        try:

            await bot.promote_chat_member(
                chat_id,
                str(target)
            )

            await reply(update, "✅ درخواست ارتقا انجام شد.")

        except Exception as exc:

            print("PROMOTE ERROR:", repr(exc))

            await reply(update, "ارتقا ناموفق بود.")

        return

    # ==================================================
    # سکوت
    # ==================================================

    if text.startswith("سکوت "):

        parts = text.split(maxsplit=2)

        if len(parts) < 2:

            await reply(
                update,
                "فرمت: سکوت شناسه [مدت]"
            )
            return

        target = parts[1]
        seconds = 0

        if len(parts) == 3:

            seconds = parse_duration(parts[2])

            if seconds is None:

                await reply(update, "مدت معتبر نیست.")
                return

        db.set_restriction(
            chat_id,
            target,
            "mute",
            seconds
        )

        await reply(update, "🔇 سکوت ثبت شد.")
        return

    if text.startswith("لغو سکوت "):

        target = text[len("لغو سکوت "):].strip()

        db.remove_restriction(
            chat_id,
            target,
            "mute"
        )

        await reply(update, "🔊 سکوت برداشته شد.")
        return

    # ==================================================
    # قفل گروه
    # ==================================================

    if text == "قفل":

        db.group_set(
            chat_id,
            "lock_until",
            str(int(time.time()) + 31536000)
        )

        await reply(
            update,
            "🔒 قفل گروه فعال شد."
        )
        return

    if text == "بازکردن":

        db.group_set(
            chat_id,
            "lock_until",
            "0"
        )

        await reply(
            update,
            "🔓 قفل گروه برداشته شد."
        )
        return

    if text.startswith("قفل زمان‌دار "):

        duration_text = text[len("قفل زمان‌دار "):].strip()

        seconds = parse_duration(duration_text)

        if seconds is None:

            await reply(
                update,
                "مثال:\nقفل زمان‌دار ۱۰ دقیقه"
            )
            return

        until = int(time.time()) + seconds

        db.group_set(
            chat_id,
            "lock_until",
            str(until)
        )

        await reply(
            update,
            f"🔒 گروه برای {duration_text} قفل شد."
        )
        return

    # ==================================================
    # امنیت گروه
    # ==================================================

    if text == "ضدلینک روشن":

        db.group_set(chat_id, "anti_link", "on")

        await reply(update, "ضدلینک روشن شد.")
        return

    if text == "ضدلینک خاموش":

        db.group_set(chat_id, "anti_link", "off")

        await reply(update, "ضدلینک خاموش شد.")
        return

    if text == "ضداسپم روشن":

        db.group_set(chat_id, "anti_spam", "on")

        await reply(update, "ضداسپم روشن شد.")
        return

    if text == "ضداسپم خاموش":

        db.group_set(chat_id, "anti_spam", "off")

        await reply(update, "ضداسپم خاموش شد.")
        return

    # ==================================================
    # خوشامدگویی
    # ==================================================

    if text == "خوشامد روشن":

        db.group_set(chat_id, "welcome", "on")

        await reply(update, "خوشامدگویی روشن شد.")
        return

    if text == "خوشامد خاموش":

        db.group_set(chat_id, "welcome", "off")

        await reply(update, "خوشامدگویی خاموش شد.")
        return

    if text.startswith("تنظیم خوشامد "):

        message = text[len("تنظیم خوشامد "):].strip()

        db.set_welcome(chat_id, message)

        await reply(update, "پیام خوشامد ذخیره شد.")
        return

    # ==================================================
    # کلمات ممنوعه
    # ==================================================

    if text.startswith("افزودن کلمه "):

        word = text[len("افزودن کلمه "):].strip()

        if word:

            db.add_blocked_word(word)

            await reply(update, "کلمه ممنوعه اضافه شد.")

        return

    if text.startswith("حذف کلمه "):

        word = text[len("حذف کلمه "):].strip()

        db.remove_blocked_word(word)

        await reply(update, "کلمه حذف شد.")
        return

    if text == "فهرست کلمات":

        words = db.blocked_words()

        await reply(
            update,
            "کلمات ممنوعه:\n"
            + ("\n".join(words) or "موردی ثبت نشده است.")
        )
        return

    # ==================================================
    # حذف پیام
    # ==================================================

    if text == "حذف":

        target_id = msg.reply_to_message_id

        if target_id:

            result = await delete_by_id(
                chat_id,
                target_id
            )

            await reply(
                update,
                "پیام حذف شد."
                if result else "حذف ناموفق بود."
            )

        else:

            await delete_current(update)

        return

    # ==================================================
    # پاکسازی
    # ==================================================

    if text.startswith("پاکسازی "):

        try:

            amount = int(text.split(maxsplit=1)[1])

            amount = max(1, min(amount, 100))

        except (ValueError, IndexError):

            await reply(update, "فرمت: پاکسازی ۲۰")
            return

        selected = list(message_cache[chat_id])[-amount:]

        deleted = 0

        for item in selected:

            if await delete_by_id(chat_id, item["id"]):

                deleted += 1

        await reply(
            update,
            f"🧹 پاکسازی تمام شد.\n"
            f"حذف موفق: {deleted}"
        )
        return

    # ==================================================
    # کیل
    # ==================================================

    if text.startswith("کیل "):

        parts = text.split()

        if len(parts) != 3:

            await reply(
                update,
                "فرمت:\nکیل شناسه تعداد"
            )
            return

        target = parts[1]

        try:

            amount = max(1, min(int(parts[2]), 100))

        except ValueError:

            await reply(update, "تعداد معتبر نیست.")
            return

        selected = [
            item
            for item in message_cache[chat_id]
            if item["user"] == target
        ][-amount:]

        deleted = 0

        for item in selected:

            if await delete_by_id(chat_id, item["id"]):

                deleted += 1

        await reply(
            update,
            f"کیل انجام شد.\n"
            f"پیام حذف‌شده: {deleted}"
        )
        return

    if text == "کیل" and msg.reply_to_message_id:

        result = await delete_by_id(
            chat_id,
            msg.reply_to_message_id
        )

        await reply(
            update,
            "پیام حذف شد."
            if result else "حذف ناموفق بود."
        )
        return

    # ==================================================
    # امتیاز
    # ==================================================

    if text == "امتیاز":

        db.add_score(chat_id, uid, 1)

        await reply(update, "⭐ یک امتیاز دریافت کردی.")
        return

    if text == "برترین‌ها":

        rows = db.leaderboard(chat_id, 10)

        result = "\n".join(
            f"{i}. {row['user_id']} — {row['score']}"
            for i, row in enumerate(rows, 1)
        ) or "هنوز امتیازی ثبت نشده است."

        await reply(
            update,
            "🏆 برترین اعضا:\n" + result
        )
        return

    # ==================================================
    # دستورات سفارشی
    # ==================================================

    custom = db.get_custom_command(text)

    if custom:

        await reply(update, custom)
        return


# ==================================================
# هندلر خصوصی
# ==================================================

@bot.on_update(filters.private)
async def private_handler(client, update):

    try:

        await handle_private(update)

    except Exception as exc:

        print("PRIVATE ERROR:", repr(exc))

        await reply(
            update,
            "⚠️ خطای داخلی رخ داد.\n"
            "جزئیات خطا در گزارش سرور ثبت شد."
        )


# ==================================================
# هندلر گروه
# ==================================================

@bot.on_update(filters.group)
async def group_handler(client, update):

    try:

        await handle_group(update)

    except Exception as exc:

        print("GROUP ERROR:", repr(exc))


# ==================================================
# اجرای ربات
# ==================================================

if __name__ == "__main__":

    print("================================")
    print("BOTIX GARD")
    print("ربات در حال راه‌اندازی است...")
    print("مالک:", OWNER_ID)
    print("پایگاه داده:", db.path)
    print("================================")

    bot.run()
