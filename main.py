import os
import re
import time
import asyncio
from collections import defaultdict, deque

from rubpy import BotClient
from rubpy.bot import filters
from botix_library import BotixDB


# =============== CONFIG ===============

TOKEN = os.getenv("RUBIKA_TOKEN", "").strip()
OWNER_ID = os.getenv("OWNER_ID", "").strip()

if not TOKEN or not OWNER_ID:
    raise RuntimeError("GitHub Secrets تنظیم نشده‌اند.")

bot = BotClient(TOKEN, rate_limit=1.0)
db = BotixDB()

states = {}
message_times = defaultdict(deque)
speaker_times = defaultdict(float)

URL_RE = re.compile(
    r"(https?://|www\.|rubika\.ir/|t\.me/)",
    re.IGNORECASE
)


# =============== MENUS ===============

OWNER_MENU = """
🛡 BOTIX GARD | پنل مالک

🔘 روشن کردن
🔴 خاموش کردن

📊 آمار
👥 فهرست مدیران
➕ افزودن مدیر
➖ حذف مدیر

🔗 ضدلینک روشن
🔗 ضدلینک خاموش

🚫 ضداسپم روشن
🚫 ضداسپم خاموش

🗣 سخنگو خاموش
🗣 سخنگو کم‌حرف
🗣 سخنگو پرحرف

📢 ارسال همگانی

📌 افزودن عضویت اجباری
📌 فهرست عضویت اجباری
📌 حذف عضویت اجباری

برای اجرای گزینه‌ها، متن آن‌ها را ارسال کن.
"""

USER_MENU = """
🌟 به BOTIX GARD خوش آمدی.

دستورات:
/start
/help
/id
/active

ربات را به گروه اضافه کن و دسترسی‌های لازم را بده.
"""


# =============== SECURITY ===============

def is_owner(uid):
    return str(uid) == OWNER_ID


def is_manager(uid):
    return is_owner(uid) or db.is_admin(uid)


async def reply(update, text):
    try:
        await update.reply(str(text))
    except Exception as exc:
        print("REPLY ERROR:", repr(exc))


async def delete_message(update):
    try:
        await update.delete()
        return True
    except Exception as exc:
        print("DELETE ERROR:", repr(exc))
        return False


async def check_membership(uid):
    required = db.required_chats()

    for item in required:
        try:
            member = await bot.get_chat_member(
                str(item["chat_id"]),
                str(uid)
            )

            if member is None:
                return False

            status = str(
                getattr(member, "status", "")
            ).lower()

            if any(x in status for x in ("left", "kicked", "banned")):
                return False

        except Exception as exc:
            print("MEMBERSHIP ERROR:", repr(exc))
            return False

    return True


# =============== OWNER PANEL ===============

async def show_owner(update):
    users, groups = db.counts()

    status = (
        "روشن 🟢"
        if db.get("bot_status", "on") == "on"
        else "خاموش 🔴"
    )

    await reply(
        update,
        OWNER_MENU
        + f"\n\nوضعیت: {status}"
        + f"\nکاربران: {users}"
        + f"\nگروه‌ها: {groups}"
    )


async def broadcast(message):
    success = 0
    failed = 0

    for group in db.groups():
        try:
            await bot.send_message(
                str(group["chat_id"]),
                message
            )
            success += 1
        except Exception as exc:
            failed += 1
            print("BROADCAST ERROR:", repr(exc))

        await asyncio.sleep(1.3)

    return success, failed


# =============== PRIVATE MESSAGES ===============

async def handle_private(update):

    msg = update.new_message

    if not msg or not msg.text:
        return

    uid = str(msg.sender_id or "")
    text = msg.text.strip()

    if not uid:
        return

    db.add_user(uid)

    if text in ("لغو", "انصراف"):
        states.pop(uid, None)
        await reply(update, "عملیات لغو شد.")
        return

    if text in ("/start", "شروع"):
        states.pop(uid, None)

        if is_owner(uid):
            await show_owner(update)
        else:
            await reply(update, USER_MENU)
        return

    if text == "/id":
        await reply(update, f"شناسه شما:\n{uid}")
        return

    if text in ("/help", "راهنما"):
        await reply(update, USER_MENU)
        return

    if text in ("/active", "فعال"):
        if await check_membership(uid):
            db.set("user_active_" + uid, "on")
            await reply(update, "✅ عضویت تأیید شد.")
        else:
            await reply(
                update,
                "❌ ابتدا در تمام مقصدهای اجباری عضو شو."
            )
        return

    # فقط مالک و مدیران تأییدشده
    if not is_manager(uid):
        await reply(update, "⛔ دسترسی مدیریتی ندارید.")
        return

    state = states.get(uid)

    # افزودن مدیر
    if state == "add_admin" and is_owner(uid):
        db.add_admin(text)
        states.pop(uid, None)
        await reply(update, "✅ مدیر اضافه شد.")
        return

    # حذف مدیر
    if state == "remove_admin" and is_owner(uid):
        result = db.remove_admin(text)
        states.pop(uid, None)

        await reply(
            update,
            "✅ مدیر حذف شد." if result else "مدیر پیدا نشد."
        )
        return

    # ثبت مقصد اجباری
    if state == "add_required" and is_owner(uid):

        parts = text.split("|", 2)

        if len(parts) < 2:
            await reply(
                update,
                "فرمت صحیح:\nشناسه | عنوان | لینک"
            )
            return

        chat_id = parts[0].strip()
        title = parts[1].strip()
        link = parts[2].strip() if len(parts) > 2 else ""

        if not chat_id or not title:
            await reply(update, "اطلاعات مقصد ناقص است.")
            return

        db.add_required_chat(chat_id, title, link)
        states.pop(uid, None)

        await reply(update, "✅ مقصد ثبت شد.")
        return

    # حذف مقصد اجباری
    if state == "remove_required" and is_owner(uid):
        db.remove_required_chat(text)
        states.pop(uid, None)
        await reply(update, "درخواست حذف انجام شد.")
        return

    # ارسال همگانی
    if state == "broadcast" and is_owner(uid):
        states[uid] = "broadcast_confirm"
        states["broadcast_text"] = text

        await reply(
            update,
            "پیام آماده ارسال است.\n"
            "برای تأیید بنویس: تأیید\n"
            "برای لغو بنویس: لغو"
        )
        return

    if state == "broadcast_confirm" and is_owner(uid):

        if text == "تأیید":
            payload = states.pop("broadcast_text", "")
            states.pop(uid, None)

            ok, fail = await broadcast(payload)

            await reply(
                update,
                f"📢 پایان ارسال\nموفق: {ok}\nناموفق: {fail}"
            )
        else:
            await reply(update, "برای ادامه تأیید یا لغو بفرست.")

        return

    # تنظیمات ضدلینک
    if text == "ضدلینک روشن":
        db.set("anti_link", "on")
        await reply(update, "ضدلینک روشن شد.")
        return

    if text == "ضدلینک خاموش":
        db.set("anti_link", "off")
        await reply(update, "ضدلینک خاموش شد.")
        return

    # تنظیمات ضداسپم
    if text == "ضداسپم روشن":
        db.set("anti_spam", "on")
        await reply(update, "ضداسپم روشن شد.")
        return

    if text == "ضداسپم خاموش":
        db.set("anti_spam", "off")
        await reply(update, "ضداسپم خاموش شد.")
        return

    # تنظیمات اختصاصی مالک
    if not is_owner(uid):
        await reply(update, "⛔ این گزینه مخصوص مالک است.")
        return

    if text == "روشن کردن":
        db.set("bot_status", "on")
        await reply(update, "ربات روشن شد 🟢")
        return

    if text == "خاموش کردن":
        db.set("bot_status", "off")
        await reply(update, "ربات خاموش شد 🔴")
        return

    if text == "آمار":
        users, groups = db.counts()
        await reply(
            update,
            f"📊 آمار BOTIX GARD\n"
            f"کاربران: {users}\n"
            f"گروه‌ها: {groups}"
        )
        return

    if text == "فهرست مدیران":
        admins = db.admin_list()

        result = "\n".join(
            row["user_id"] for row in admins
        ) or "مدیری ثبت نشده است."

        await reply(update, "👥 مدیران:\n" + result)
        return

    if text == "افزودن مدیر":
        states[uid] = "add_admin"
        await reply(update, "شناسه مدیر را بفرست.")
        return

    if text == "حذف مدیر":
        states[uid] = "remove_admin"
        await reply(update, "شناسه مدیر را بفرست.")
        return

    if text == "افزودن عضویت اجباری":
        states[uid] = "add_required"
        await reply(
            update,
            "شناسه مقصد | عنوان | لینک عضویت"
        )
        return

    if text == "فهرست عضویت اجباری":
        items = db.required_chats()

        result = "\n".join(
            f'{r["chat_id"]} | {r["title"]} | {r["link"]}'
            for r in items
        ) or "مقصدی ثبت نشده است."

        await reply(update, result)
        return

    if text == "حذف عضویت اجباری":
        states[uid] = "remove_required"
        await reply(update, "شناسه مقصد را بفرست.")
        return

    if text == "ارسال همگانی":
        states[uid] = "broadcast"
        await reply(update, "متن پیام را بفرست.")
        return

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

    if text in ("پنل", "منو", "/admin"):
        await show_owner(update)
        return

    await reply(update, "گزینه شناخته نشد.\n\n" + OWNER_MENU)


# =============== GROUP MESSAGES ===============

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

    if db.get("bot_status", "on") != "on":
        return

    privileged = bool(uid and is_manager(uid))

    if text == "/id":
        await reply(
            update,
            f"شناسه کاربر: {uid}\nشناسه گروه: {chat_id}"
        )
        return

    if text == "/rules":
        rules = db.group_get(
            chat_id,
            "rules",
            "قوانین هنوز تنظیم نشده‌اند."
        )
        await reply(update, "📜 قوانین:\n" + rules)
        return

    if text.startswith("/setrules ") and privileged:
        db.group_set(chat_id, "rules", text[10:].strip())
        await reply(update, "قوانین ذخیره شد.")
        return

    if text.startswith("/warn ") and privileged:
        target = text.split(maxsplit=1)[1].strip()
        amount = db.warn(chat_id, target)

        await reply(
            update,
            f"⚠️ اخطار برای {target}\nتعداد: {amount}"
        )

        if amount >= 3:
            try:
                await bot.ban_chat_member(chat_id, target)
                await reply(update, "عضو مسدود شد.")
            except Exception as exc:
                print("BAN ERROR:", repr(exc))
                await reply(update, "مسدودسازی ناموفق بود.")

        return

    if text.startswith("/clearwarn ") and privileged:
        target = text.split(maxsplit=1)[1].strip()
        db.clear_warnings(chat_id, target)
        await reply(update, "اخطارها پاک شدند.")
        return

    if text.startswith("/ban ") and privileged:
        target = text.split(maxsplit=1)[1].strip()

        try:
            await bot.ban_chat_member(chat_id, target)
            await reply(update, "کاربر مسدود شد.")
        except Exception as exc:
            print("BAN ERROR:", repr(exc))
            await reply(update, "مسدودسازی ناموفق بود.")

        return

    if text.startswith("/unban ") and privileged:
        target = text.split(maxsplit=1)[1].strip()

        try:
            await bot.unban_chat_member(chat_id, target)
            await reply(update, "مسدودیت برداشته شد.")
        except Exception as exc:
            print("UNBAN ERROR:", repr(exc))
            await reply(update, "رفع مسدودیت ناموفق بود.")

        return

    if text.startswith("/promote ") and privileged:
        target = text.split(maxsplit=1)[1].strip()

        try:
            await bot.promote_chat_member(chat_id, target)
            await reply(update, "درخواست ارتقا ارسال شد.")
        except Exception as exc:
            print("PROMOTE ERROR:", repr(exc))
            await reply(update, "ارتقا ناموفق بود.")

        return

    if text == "/welcome_on" and privileged:
        db.group_set(chat_id, "welcome", "on")
        await reply(update, "خوشامدگویی روشن شد.")
        return

    if text == "/welcome_off" and privileged:
        db.group_set(chat_id, "welcome", "off")
        await reply(update, "خوشامدگویی خاموش شد.")
        return

    if text.startswith("/setwelcome ") and privileged:
        db.set_welcome(chat_id, text[12:].strip())
        await reply(update, "پیام خوشامدگویی ذخیره شد.")
        return

    if text.startswith("/addword ") and privileged:
        word = text.split(maxsplit=1)[1].strip()
        db.add_blocked_word(word)
        await reply(update, "کلمه ممنوعه ثبت شد.")
        return

    if text.startswith("/delword ") and privileged:
        word = text.split(maxsplit=1)[1].strip()
        db.remove_blocked_word(word)
        await reply(update, "کلمه ممنوعه حذف شد.")
        return

    if text == "/groupstats" and privileged:
        try:
            count = await bot.get_chat_member_count(chat_id)
            await reply(update, f"📊 تعداد اعضا: {count}")
        except Exception as exc:
            print("STATS ERROR:", repr(exc))
            await reply(update, "دریافت آمار ناموفق بود.")

        return

    if not text:
        return

    # نظارت بر پیام‌های اعضا
    if not privileged:

        if (
            db.get("anti_link", "off") == "on"
            and URL_RE.search(text)
        ):
            await delete_message(update)
            return

        if db.get("anti_spam", "off") == "on":

            now = time.time()
            key = (chat_id, uid)
            bucket = message_times[key]

            while bucket and now - bucket[0] > 8:
                bucket.popleft()

            bucket.append(now)

            if len(bucket) >= 6 or len(text) > 2500:
                await delete_message(update)
                return

        lower_text = text.lower()

        for word in db.blocked_words():
            if word and word in lower_text:
                await delete_message(update)
                return

    # سخنگوی قانون‌محور
    mode = db.get("speaker", "off")

    if mode != "off" and not privileged:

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

            if now - speaker_times[chat_id] >= cooldown:
                await reply(update, answer)
                speaker_times[chat_id] = now


# =============== HANDLERS ===============

@bot.on_update(filters.private)
async def private_handler(client, update):
    try:
        await handle_private(update)
    except Exception as exc:
        print("PRIVATE ERROR:", repr(exc))
        await reply(update, "خطای داخلی رخ داد.")


@bot.on_update(filters.group)
async def group_handler(client, update):
    try:
        await handle_group(update)
    except Exception as exc:
        print("GROUP ERROR:", repr(exc))


# =============== START ===============

if __name__ == "__main__":
    print("BOTIX GARD is starting...")
    print("Owner:", OWNER_ID)
    print("Database:", db.path)
    bot.run()
