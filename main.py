# -*- coding: utf-8 -*-
"""
BOTIX GARD — هسته اصلی
پلتفرم: روبیکا | کتابخانه: rubpy
فایل‌های موردنیاز: main.py و botix_library.py
توکن و شناسه مالک فقط از GitHub Secrets خوانده می‌شوند.
"""
import os
import re
import time
import asyncio
import logging
from collections import defaultdict, deque

from rubpy.bot import BotClient
from rubpy.bot.models import Keypad, KeypadRow, Button
from rubpy.bot.enums import ChatKeypadTypeEnum

from botix_library import BotixDB, normalize_text, parse_duration

# -------------------- تنظیمات --------------------
TOKEN = os.getenv("RUBIKA_TOKEN", "").strip()
OWNER_ID = os.getenv("OWNER_ID", "").strip()
if not TOKEN or not OWNER_ID:
    raise RuntimeError("RUBIKA_TOKEN و OWNER_ID باید در GitHub Secrets باشند.")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)
log = logging.getLogger("BOTIX-GARD")
bot = BotClient(TOKEN)
db = BotixDB()

LOCK_NAMES = [
    "متن", "لینک", "عکس", "ویدئو", "استیکر", "گیف", "فایل", "ویس",
    "فوروارد", "ریپلای", "انگلیسی", "ایموجی", "عدد", "شماره",
    "نظرسنجی", "تبلیغ", "لوکیشن", "اسپم", "کپشن", "هشتگ", "همه"
]
LIST_COMMANDS = [
    "لیست قفل", "لیست داشبورد", "لیست ادمین‌ها", "لیست ویژه",
    "لیست معاف", "لیست بلاک", "لیست کیل", "لیست فیلتر",
    "لیست مجاز", "لیست سکوت", "لیست گزارشات", "لیست محدودیت",
    "لیست ریست", "لیست تگ", "لیست منشن", "لیست سرگرمی",
    "لیست کاربردی", "لیست زبان‌ها"
]
MEDIA_ATTRIBUTES = {
    "عکس": ("photo", "image", "file_inline"),
    "ویدئو": ("video", "video_file"),
    "استیکر": ("sticker",),
    "گیف": ("gif", "animation"),
    "فایل": ("file", "document"),
    "ویس": ("voice", "audio"),
    "لوکیشن": ("location", "live_location"),
    "نظرسنجی": ("poll",),
}
SPAM_CACHE = defaultdict(lambda: deque(maxlen=12))
USER_LAST_MESSAGE = {}
BROADCAST_DELAY = 0.12

# -------------------- ابزار پیام --------------------
def get_message(update):
    return getattr(update, "new_message", None)

def get_value(obj, *names, default=None):
    for name in names:
        value = getattr(obj, name, None)
        if value is not None:
            return value
    return default

def get_sender(message):
    return str(get_value(message, "sender_id", "author_id", default="") or "")

def get_chat(update, message):
    return str(get_value(update, "chat_id", default=None)
               or get_value(message, "chat_id", default="") or "")

def get_text(message):
    return normalize_text(str(get_value(message, "text", "caption", default="") or "").strip())

def is_private(chat_id, user_id):
    return str(chat_id) == str(user_id)

def is_owner(uid):
    return str(uid) == OWNER_ID

def role(uid):
    if is_owner(uid):
        return "owner"
    return db.get_role(uid)

def can_manage(uid):
    return role(uid) in ("owner", "manager", "special")

def is_enabled():
    return db.get_setting("bot_enabled", "1") == "1"

def is_user_active(uid):
    return db.is_active(uid)

# -------------------- صفحه‌کلیدها --------------------
def keypad(rows):
    return Keypad(
        rows=[
            KeypadRow(buttons=[
                Button(id=f"bg_{i}_{j}", type="Simple", button_text=str(label))
                for j, label in enumerate(row)
            ])
            for i, row in enumerate(rows)
        ],
        resize_keyboard=True,
        on_time_keyboard=False
    )

def owner_keyboard():
    status = "🟢 ربات روشن است" if is_enabled() else "🔴 ربات خاموش است"
    return keypad([
        [status],
        ["روشن کردن ربات", "خاموش کردن ربات"],
        ["آمار", "مدیریت مدیران"],
        ["مدیریت عضویت", "پیام همگانی"],
        ["مدیریت کاربران", "دستورات ربات"],
        ["گزارشات", "تنظیمات"],
        ["حالت رایگان", "حالت اشتراکی"],
    ])

def group_keyboard():
    return keypad([
        ["قوانین", "آمار گروه"],
        ["خوشامد روشن", "خوشامد خاموش"],
        ["سخنگو خاموش", "سخنگو کم‌حرف", "سخنگو پرحرف"],
        ["ضدلینک روشن", "ضدلینک خاموش"],
        ["ضداسپم روشن", "ضداسپم خاموش"],
        ["لیست قفل", "لیست فیلتر"],
    ])

# -------------------- ارسال و پاسخ --------------------
async def say(chat_id, text, keyboard=None):
    try:
        kwargs = {}
        if keyboard:
            kwargs.update(
                chat_keypad=keyboard,
                chat_keypad_type=ChatKeypadTypeEnum.NEW
            )
        await bot.send_message(chat_id, str(text), **kwargs)
        return True
    except Exception:
        log.exception("ارسال پیام ناموفق بود")
        return False

async def reply(update, text, keyboard=None):
    try:
        kwargs = {}
        if keyboard:
            kwargs.update(
                chat_keypad=keyboard,
                chat_keypad_type=ChatKeypadTypeEnum.NEW
            )
        await update.reply(str(text), **kwargs)
        return True
    except Exception:
        log.exception("پاسخ به پیام ناموفق بود")
        return False

async def delete_message(update):
    try:
        await update.delete()
        return True
    except Exception:
        log.exception("حذف پیام ناموفق بود")
        return False

# -------------------- آمار و راهنما --------------------
def format_stats():
    stats = db.stats()
    return (
        "📊 آمار BOTIX GARD\n"
        f"👤 کاربران: {stats['users']}\n"
        f"✅ فعال‌شده‌ها: {stats['active']}\n"
        f"👥 گروه‌ها: {stats['groups']}\n"
        f"🛡 مدیران: {stats['managers']}\n"
        f"🚫 مسدودهای ربات: {stats['bot_blocked']}"
    )

def help_text():
    return (
        "📚 راهنمای BOTIX GARD\n\n"
        "پنل مالک: پنل\n"
        "قوانین: قوانین متن\n"
        "اخراج واقعی: اخراج شناسه\n"
        "رفع اخراج: رفع اخراج شناسه\n"
        "ارتقای مدیر: ارتقای مدیر شناسه\n"
        "تعداد اعضا: تعداد اعضا\n"
        "اخطار: اخطار شناسه\n"
        "پاک‌کردن اخطار: پاک کردن اخطار شناسه\n"
        "مسدود گروه: مسدود شناسه\n"
        "رفع مسدودی: رفع مسدودی شناسه\n"
        "سکوت: سکوت شناسه ۱۰ دقیقه\n"
        "رفع سکوت: لغو سکوت شناسه\n"
        "قفل: قفل لینک ۱۰ دقیقه\n"
        "بازکردن: بازکردن لینک\n"
        "فیلتر: کلمه ممنوعه واژه\n"
        "حذف فیلتر: حذف کلمه ممنوعه واژه\n"
        "معاف‌کردن: معاف شناسه\n"
        "لغو معافیت: لغو معاف شناسه\n"
        "ضدلینک: ضدلینک روشن / ضدلینک خاموش\n"
        "ضداسپم: ضداسپم روشن / ضداسپم خاموش\n"
        "سخنگو: سخنگو خاموش / کم‌حرف / پرحرف\n"
        "خوشامد: خوشامد روشن / خوشامد خاموش\n"
        "فهرست‌ها: لیست قفل / لیست فیلتر / لیست سکوت\n"
        "\nنکته: اجرای اخراج، ارتقای مدیر و بررسی عضویت به متدهای\n"
        "پشتیبانی‌شده در نسخه نصب‌شده روبیکا نیاز دارد؛ این نسخه\n"
        "گزارش موفقیت جعلی برای آن‌ها نمایش نمی‌دهد."
    )

# -------------------- پنل مالک --------------------
async def owner_command(update, uid, chat_id, text):
    if not is_owner(uid):
        return False

    if text in ("پنل", "/start", "شروع"):
        await reply(update, "پنل اختصاصی مالک BOTIX GARD", owner_keyboard())
        return True

    if text == "روشن کردن ربات":
        db.set_setting("bot_enabled", "1")
        await reply(update, "🟢 ربات روشن شد.", owner_keyboard())
        return True

    if text == "خاموش کردن ربات":
        db.set_setting("bot_enabled", "0")
        await reply(update, "🔴 ربات خاموش شد. پنل مالک فعال می‌ماند.", owner_keyboard())
        return True

    if text == "آمار":
        await reply(update, format_stats(), owner_keyboard())
        return True

    if text == "دستورات ربات":
        await reply(update, help_text(), owner_keyboard())
        return True

    if text == "مدیریت مدیران":
        await reply(
            update,
            "افزودن مدیر شناسه\nحذف مدیر شناسه\n"
            "افزودن ویژه شناسه\nحذف ویژه شناسه\n"
            "لیست ادمین‌ها\nلیست ویژه",
            owner_keyboard()
        )
        return True

    if text.startswith("افزودن مدیر "):
        target = text.removeprefix("افزودن مدیر ").strip()
        if target and target != OWNER_ID:
            db.add_manager(target, "manager")
            await reply(update, f"مدیر {target} ثبت شد.")
        return True

    if text.startswith("حذف مدیر "):
        target = text.removeprefix("حذف مدیر ").strip()
        if target:
            db.remove_manager(target)
            await reply(update, f"دسترسی مدیریتی {target} حذف شد.")
        return True

    if text.startswith("افزودن ویژه "):
        target = text.removeprefix("افزودن ویژه ").strip()
        if target and target != OWNER_ID:
            db.add_special(target)
            await reply(update, f"مدیر ویژه {target} ثبت شد.")
        return True

    if text.startswith("حذف ویژه "):
        target = text.removeprefix("حذف ویژه ").strip()
        if target:
            db.remove_special(target)
            await reply(update, f"دسترسی ویژه {target} حذف شد.")
        return True

    if text == "لیست ادمین‌ها":
        managers = db.manager_list()
        await reply(update, "مدیران:\n" + ("\n".join(managers) if managers else "خالی است."))
        return True

    if text == "لیست ویژه":
        special = db.special_list()
        await reply(update, "مدیران ویژه:\n" + ("\n".join(special) if special else "خالی است."))
        return True

    if text.startswith("مسدود ربات "):
        target = text.removeprefix("مسدود ربات ").strip()
        if target:
            db.block_bot_user(target)
            await reply(update, f"کاربر {target} از ربات مسدود شد.")
        return True

    if text.startswith("آزاد ربات "):
        target = text.removeprefix("آزاد ربات ").strip()
        if target:
            db.unblock_bot_user(target)
            await reply(update, f"کاربر {target} آزاد شد.")
        return True

    if text.startswith("افزودن عضویت "):
        channel = text.removeprefix("افزودن عضویت ").strip()
        if channel:
            db.add_forced_channel(channel)
            await reply(
                update,
                "مقصد ذخیره شد. توجه: تا وقتی متد رسمی بررسی عضویت در "
                "نسخه RubPy شما مشخص نشده، فعال‌سازی به‌عنوان عضویت تأییدشده اعلام نمی‌شود."
            )
        return True

    if text.startswith("حذف عضویت "):
        channel = text.removeprefix("حذف عضویت ").strip()
        if channel:
            db.remove_forced_channel(channel)
            await reply(update, "مقصد عضویت حذف شد.")
        return True

    if text == "مدیریت عضویت":
        channels = db.forced_channels()
        await reply(
            update,
            "مقصدهای ثبت‌شده:\n" +
            ("\n".join(channels) if channels else "هیچ مقصدی ثبت نشده.") +
            "\n\nافزودن: افزودن عضویت شناسه\nحذف: حذف عضویت شناسه",
            owner_keyboard()
        )
        return True

    if text == "مدیریت کاربران":
        await reply(
            update,
            "مسدود ربات شناسه\nآزاد ربات شناسه\n"
            "کاربر برای فعال‌سازی «فعال» را ارسال کند.",
            owner_keyboard()
        )
        return True

    if text == "گزارشات":
        reports = db.latest_reports(10)
        lines = [f"{r['group_id']} | {r['user_id']} | {r['details']}" for r in reports]
        await reply(update, "آخرین گزارش‌ها:\n" + ("\n".join(lines) if lines else "گزارشی نیست."))
        return True

    if text == "تنظیمات":
        await reply(
            update,
            f"وضعیت: {'روشن' if is_enabled() else 'خاموش'}\n"
            f"حالت سرویس: {db.get_setting('service_mode', 'free')}\n"
            f"تعداد مقصدهای عضویت: {len(db.forced_channels())}",
            owner_keyboard()
        )
        return True

    if text == "حالت رایگان":
        db.set_setting("service_mode", "free")
        await reply(update, "حالت سرویس روی رایگان قرار گرفت.")
        return True

    if text == "حالت اشتراکی":
        db.set_setting("service_mode", "subscription")
        await reply(update, "حالت سرویس روی اشتراکی قرار گرفت.")
        return True

    if text.startswith("پیام همگانی "):
        content = text.removeprefix("پیام همگانی ").strip()
        if not content:
            await reply(update, "متن پیام را بعد از دستور بنویس.")
            return True
        sent = failed = 0
        destinations = set(db.users(active_only=True) + db.groups())
        for dest in destinations:
            ok = await say(dest, content)
            if ok:
                sent += 1
            else:
                failed += 1
            await asyncio.sleep(BROADCAST_DELAY)
        await reply(update, f"ارسال تمام شد.\nموفق: {sent}\nناموفق: {failed}")
        return True

    return False

# -------------------- ابزارهای مدیریت گروه --------------------
async def is_group_admin(uid, gid):
    """بررسی نقش مالک/مدیر ثبت‌شده یا مدیر واقعی همان گروه در روبیکا."""
    if can_manage(uid):
        return True
    try:
        result = await bot.get_chat_administrators(gid)
        members = []
        if isinstance(result, dict):
            members = (result.get("administrators") or result.get("admins")
                       or result.get("members") or result.get("data") or [])
        else:
            members = getattr(result, "administrators", None) or getattr(result, "admins", None) or []
        for member in members:
            member_id = str(
                get_value(member, "user_id", "member_id", "user_guid", "id", default="") or ""
            )
            if member_id == str(uid):
                return True
    except Exception:
        log.exception("دریافت مدیران گروه ناموفق بود")
    return False


async def group_command(update, uid, gid, text):
    if not await is_group_admin(uid, gid):
        return False

    # مدیریت واقعی اعضا با متدهای مستند BotClient
    if text.startswith("اخراج "):
        target = text.removeprefix("اخراج ").strip()
        if not target:
            await reply(update, "شناسه کاربر را بنویس.")
            return True
        try:
            result = await bot.ban_chat_member(gid, target)
            if result:
                db.block(gid, target)
                db.add_report(gid, uid, f"اخراج واقعی عضو {target}")
                await reply(update, f"عضو {target} از گروه اخراج شد.")
            else:
                await reply(update, "روبیکا اخراج عضو را تأیید نکرد.")
        except Exception as exc:
            log.exception("اخراج عضو ناموفق بود")
            await reply(update, f"اخراج انجام نشد؛ دسترسی ربات یا شناسه را بررسی کن. ({type(exc).__name__})")
        return True

    if text.startswith("رفع اخراج "):
        target = text.removeprefix("رفع اخراج ").strip()
        if not target:
            await reply(update, "شناسه کاربر را بنویس.")
            return True
        try:
            result = await bot.unban_chat_member(gid, target)
            if result:
                db.unblock(gid, target)
                await reply(update, f"محدودیت ورود {target} از فهرست سیاه روبیکا برداشته شد.")
            else:
                await reply(update, "روبیکا رفع اخراج را تأیید نکرد.")
        except Exception as exc:
            log.exception("رفع اخراج ناموفق بود")
            await reply(update, f"رفع اخراج انجام نشد. ({type(exc).__name__})")
        return True

    if text.startswith("ارتقای مدیر "):
        target = text.removeprefix("ارتقای مدیر ").strip()
        if not target:
            await reply(update, "شناسه کاربر را بنویس.")
            return True
        try:
            result = await bot.promote_chat_member(gid, target)
            if result:
                db.add_report(gid, uid, f"ارتقای واقعی عضو {target} به مدیر")
                await reply(update, f"درخواست ارتقای {target} به مدیر با موفقیت انجام شد.")
            else:
                await reply(update, "روبیکا ارتقای مدیر را تأیید نکرد.")
        except Exception as exc:
            log.exception("ارتقای مدیر ناموفق بود")
            await reply(update, f"ارتقا انجام نشد؛ ربات باید دسترسی لازم را داشته باشد. ({type(exc).__name__})")
        return True

    if text == "تعداد اعضا":
        try:
            count = await bot.get_chat_member_count(gid)
            await reply(update, f"👥 تعداد اعضای گروه: {count}")
        except Exception as exc:
            log.exception("دریافت تعداد اعضا ناموفق بود")
            await reply(update, f"دریافت تعداد اعضا ممکن نشد. ({type(exc).__name__})")
        return True

    # یادداشت‌های گروه: ذخیره و بازیابی متن‌های ثابت
    if text.startswith("یادداشت جدید "):
        payload = text.removeprefix("یادداشت جدید ").strip()
        if "|" not in payload:
            await reply(update, "نمونه: یادداشت جدید قوانین | متن کامل قوانین")
            return True
        key, content = [part.strip() for part in payload.split("|", 1)]
        if key and content:
            db.set_note(gid, key, content, uid)
            db.audit(gid, uid, "ثبت یادداشت", key)
            await reply(update, f"یادداشت «{key}» ذخیره شد.")
        return True

    if text.startswith("یادداشت حذف "):
        key = text.removeprefix("یادداشت حذف ").strip()
        if key:
            db.delete_note(gid, key)
            db.audit(gid, uid, "حذف یادداشت", key)
            await reply(update, f"یادداشت «{key}» حذف شد.")
        return True

    if text == "لیست یادداشت":
        notes = db.list_notes(gid)
        await reply(update, "یادداشت‌ها:\\n" + ("\\n".join(r["note_key"] for r in notes) if notes else "خالی است."))
        return True

    if text.startswith("یادداشت "):
        key = text.removeprefix("یادداشت ").strip()
        note = db.get_note(gid, key)
        await reply(update, note["content"] if note else "چنین یادداشتی وجود ندارد.")
        return True

    # پاسخ خودکار سفارشی برای کلیدواژه‌های دقیق
    if text.startswith("پاسخ جدید "):
        payload = text.removeprefix("پاسخ جدید ").strip()
        if "|" not in payload:
            await reply(update, "نمونه: پاسخ جدید سلام | سلام، خوش آمدی")
            return True
        trigger, response = [part.strip() for part in payload.split("|", 1)]
        if trigger and response:
            db.set_custom_reply(gid, trigger, response, uid)
            db.audit(gid, uid, "ثبت پاسخ سفارشی", trigger)
            await reply(update, f"پاسخ خودکار «{trigger}» ذخیره شد.")
        return True

    if text.startswith("حذف پاسخ "):
        trigger = text.removeprefix("حذف پاسخ ").strip()
        if trigger:
            db.delete_custom_reply(gid, trigger)
            db.audit(gid, uid, "حذف پاسخ سفارشی", trigger)
            await reply(update, "پاسخ خودکار حذف شد.")
        return True

    if text == "لیست پاسخ‌ها":
        items = db.list_custom_replies(gid)
        await reply(update, "پاسخ‌های خودکار:\\n" + ("\\n".join(r["trigger_text"] for r in items) if items else "خالی است."))
        return True

    # پیام خوشامد سفارشی؛ متغیر {user} جایگزین شناسه عضو می‌شود.
    if text.startswith("متن خوشامد "):
        template = text.removeprefix("متن خوشامد ").strip()
        if template:
            db.set_welcome_template(gid, template)
            await reply(update, "متن خوشامد ذخیره شد. متغیر قابل استفاده: {user}")
        return True

    # فهرست مجاز گروه
    if text.startswith("مجاز "):
        target = text.removeprefix("مجاز ").strip()
        if target:
            db.allow_user(gid, target)
            await reply(update, f"{target} به فهرست مجاز اضافه شد.")
        return True

    if text.startswith("حذف مجاز "):
        target = text.removeprefix("حذف مجاز ").strip()
        if target:
            db.disallow_user(gid, target)
            await reply(update, f"{target} از فهرست مجاز حذف شد.")
        return True

    if text == "لیست مجاز":
        allowed = db.allowed_users(gid)
        await reply(update, "فهرست مجاز:\\n" + ("\\n".join(allowed) if allowed else "خالی است."))
        return True

    # برچسب‌گذاری اعضا
    if text.startswith("برچسب "):
        parts = text.split(maxsplit=2)
        if len(parts) == 3:
            db.add_tag(gid, parts[1], parts[2], uid)
            await reply(update, "برچسب برای کاربر ثبت شد.")
        else:
            await reply(update, "نمونه: برچسب شناسه مشتری")
        return True

    if text.startswith("برچسب‌های "):
        target = text.removeprefix("برچسب‌های ").strip()
        tags = db.tags_for_user(gid, target)
        await reply(update, "برچسب‌ها:\\n" + ("\\n".join(tags) if tags else "بدون برچسب"))
        return True

    if text.startswith("حذف برچسب "):
        parts = text.split(maxsplit=2)
        if len(parts) == 3:
            db.remove_tag(gid, parts[1], parts[2])
            await reply(update, "برچسب حذف شد.")
        return True

    if text == "گزارش مدیریتی":
        history = db.audit_history(gid, 15)
        lines = [
            f"{row['actor_id']} | {row['action']} | {row['target_id']} | {row['details']}"
            for row in history
        ]
        await reply(update, "گزارش اقدامات مدیران:\\n" + ("\\n".join(lines) if lines else "موردی ثبت نشده."))
        return True

    if text == "آمار گروه":
        await reply(update, "آمار کلی ربات:\n" + format_stats(), group_keyboard())
        return True

    if text.startswith("قوانین "):
        rules = text.removeprefix("قوانین ").strip()
        db.set_rules(gid, rules)
        await reply(update, "قوانین گروه ذخیره شد.")
        return True

    if text == "قوانین":
        await reply(update, db.get_rules(gid))
        return True

    if text == "خوشامد روشن":
        db.set_welcome(gid, True)
        await reply(update, "خوشامدگویی روشن شد.")
        return True

    if text == "خوشامد خاموش":
        db.set_welcome(gid, False)
        await reply(update, "خوشامدگویی خاموش شد.")
        return True

    if text.startswith("اخطار "):
        target = text.removeprefix("اخطار ").strip()
        if target:
            count = db.warn(gid, target)
            db.add_report(gid, uid, f"اخطار برای {target}؛ مجموع {count}")
            await reply(update, f"اخطار ثبت شد. تعداد اخطار: {count}")
        return True

    if text.startswith("پاک کردن اخطار "):
        target = text.removeprefix("پاک کردن اخطار ").strip()
        if target:
            db.clear_warnings(gid, target)
            await reply(update, "اخطارهای کاربر پاک شد.")
        return True

    if text.startswith("مسدود "):
        target = text.removeprefix("مسدود ").strip()
        if target:
            db.block(gid, target)
            db.add_report(gid, uid, f"ثبت مسدودی {target}")
            await reply(update, "کاربر در فهرست مسدودی ربات ثبت شد؛ اخراج واقعی انجام نشده است.")
        return True

    if text.startswith("رفع مسدودی "):
        target = text.removeprefix("رفع مسدودی ").strip()
        if target:
            db.unblock(gid, target)
            await reply(update, "کاربر از فهرست مسدودی ربات حذف شد.")
        return True

    if text.startswith("سکوت "):
        parts = text.split(maxsplit=2)
        if len(parts) >= 2:
            seconds = parse_duration(parts[2]) if len(parts) == 3 else 0
            if len(parts) == 2 or seconds is not None:
                db.mute(gid, parts[1], seconds or 0)
                await reply(update, "سکوت در سامانه ربات ثبت شد؛ محدودیت ارسال پیام در سطح روبیکا وابسته به دسترسی API است.")
            else:
                await reply(update, "نمونه: سکوت شناسه ۱۰ دقیقه")
        return True

    if text.startswith("لغو سکوت "):
        target = text.removeprefix("لغو سکوت ").strip()
        if target:
            db.unmute(gid, target)
            await reply(update, "سکوت ثبت‌شده برداشته شد.")
        return True

    if text.startswith("قفل "):
        parts = text.split()
        if len(parts) >= 2:
            feature = parts[1]
            seconds = parse_duration(" ".join(parts[2:])) if len(parts) > 2 else 0
            if feature not in LOCK_NAMES:
                await reply(update, "نام قفل معتبر نیست. برای فهرست: لیست داشبورد")
            elif len(parts) == 2 or seconds is not None:
                db.set_lock(gid, feature, seconds or 0)
                await reply(update, f"قفل «{feature}» ثبت شد.")
            else:
                await reply(update, "نمونه: قفل لینک ۱۰ دقیقه")
        return True

    if text.startswith("بازکردن "):
        feature = text.removeprefix("بازکردن ").strip()
        if feature:
            db.unlock(gid, feature)
            await reply(update, f"قفل «{feature}» برداشته شد.")
        return True

    if text.startswith("کلمه ممنوعه "):
        word = text.removeprefix("کلمه ممنوعه ").strip()
        if word:
            db.add_forbidden(gid, word)
            await reply(update, "کلمه به فهرست فیلتر اضافه شد.")
        return True

    if text.startswith("حذف کلمه ممنوعه "):
        word = text.removeprefix("حذف کلمه ممنوعه ").strip()
        if word:
            db.remove_forbidden(gid, word)
            await reply(update, "کلمه از فهرست فیلتر حذف شد.")
        return True

    if text.startswith("سخنگو "):
        mode = text.removeprefix("سخنگو ").strip()
        if mode in ("خاموش", "کم‌حرف", "پرحرف"):
            db.set_speech(gid, mode)
            await reply(update, f"حالت سخنگو: {mode}")
        else:
            await reply(update, "حالت‌های مجاز: خاموش، کم‌حرف، پرحرف")
        return True

    for prefix, feature, enabled in (
        ("ضدلینک روشن", "ضدلینک", True),
        ("ضدلینک خاموش", "ضدلینک", False),
        ("ضداسپم روشن", "ضداسپم", True),
        ("ضداسپم خاموش", "ضداسپم", False),
    ):
        if text == prefix:
            db.set_feature(gid, feature, enabled)
            await reply(update, f"{feature} {'روشن' if enabled else 'خاموش'} شد.")
            return True

    if text.startswith("معاف "):
        target = text.removeprefix("معاف ").strip()
        if target:
            db.add_exemption(gid, target)
            await reply(update, "کاربر از بررسی ضداسپم و قفل‌ها معاف شد.")
        return True

    if text.startswith("لغو معاف "):
        target = text.removeprefix("لغو معاف ").strip()
        if target:
            db.remove_exemption(gid, target)
            await reply(update, "معافیت کاربر حذف شد.")
        return True

    if text == "لیست قفل":
        active = [name for name in LOCK_NAMES if db.is_locked(gid, name)]
        await reply(update, "قفل‌های فعال:\n" + ("\n".join(active) if active else "هیچ‌کدام"))
        return True

    if text == "لیست داشبورد":
        await reply(update, "قابلیت‌های قابل قفل:\n" + "\n".join(LOCK_NAMES))
        return True

    if text == "لیست فیلتر":
        words = db.forbidden_words(gid)
        await reply(update, "کلمات فیلتر:\n" + ("\n".join(words) if words else "خالی است."))
        return True

    if text == "لیست سکوت":
        muted = db.muted_users(gid)
        await reply(update, "کاربران ساکت:\n" + ("\n".join(muted) if muted else "خالی است."))
        return True

    if text == "لیست بلاک":
        blocked = db.blocked_users(gid)
        await reply(update, "مسدودهای گروه:\n" + ("\n".join(blocked) if blocked else "خالی است."))
        return True

    if text == "لیست معاف":
        exempt = db.exempt_users(gid)
        await reply(update, "کاربران معاف:\n" + ("\n".join(exempt) if exempt else "خالی است."))
        return True

    if text == "لیست گزارشات":
        reports = db.latest_reports(15, gid)
        lines = [f"{r['user_id']}: {r['details']}" for r in reports]
        await reply(update, "گزارش‌ها:\n" + ("\n".join(lines) if lines else "گزارشی نیست."))
        return True

    if text == "لیست سرگرمی":
        top = db.top_scores(gid, 10)
        lines = [f"{r['user_id']}: {r['score']}" for r in top]
        await reply(update, "جدول امتیاز:\n" + ("\n".join(lines) if lines else "هنوز امتیازی ثبت نشده."))
        return True

    if text in LIST_COMMANDS:
        await reply(update, "این فهرست در نسخه فعلی داده‌ای برای نمایش ندارد.")
        return True

    return False

# -------------------- تشخیص نوع محتوا و نظارت --------------------
def has_media(message, feature):
    for attr in MEDIA_ATTRIBUTES.get(feature, ()):
        if getattr(message, attr, None) is not None:
            return True
    return False

def contains_link(text):
    return bool(re.search(r"(https?://|www\.|rubika\.ir/|t\.me/)", text, re.I))

def is_spam(uid, gid, text):
    now = time.time()
    key = (str(gid), str(uid))
    bucket = SPAM_CACHE[key]
    bucket.append((now, text[:180]))
    recent = [item for item in bucket if now - item[0] <= 8]
    if len(recent) >= 7:
        return True
    if len(recent) >= 4 and len({item[1] for item in recent}) <= 1:
        return True
    return False

async def moderate(update, uid, gid, text, message):
    if not gid or not uid or can_manage(uid) or db.is_exempt(gid, uid):
        return False

    if db.is_blocked(gid, uid) or db.is_muted(gid, uid):
        await delete_message(update)
        return True

    violation = False
    if db.is_locked(gid, "همه"):
        violation = True
    if db.is_locked(gid, "متن") and text:
        violation = True
    if db.is_locked(gid, "لینک") and contains_link(text):
        violation = True
    if db.is_locked(gid, "انگلیسی") and re.search(r"[a-zA-Z]", text):
        violation = True
    if db.is_locked(gid, "عدد") and re.search(r"\d", text):
        violation = True
    if db.is_locked(gid, "شماره") and re.search(r"(?:\+?\d[\d\s-]{7,})", text):
        violation = True
    if db.is_locked(gid, "فوروارد") and get_value(message, "forwarded_from", "forwarded_message_id"):
        violation = True
    if db.is_locked(gid, "ریپلای") and get_value(message, "reply_to_message_id"):
        violation = True
    if db.is_locked(gid, "اسپم") and (len(text) > 700 or is_spam(uid, gid, text)):
        violation = True
    if db.feature_enabled(gid, "ضدلینک") and contains_link(text):
        violation = True
    if db.feature_enabled(gid, "ضداسپم") and (len(text) > 1200 or is_spam(uid, gid, text)):
        violation = True
    if db.is_locked(gid, "ایموجی") and re.search(r"[\U0001F300-\U0001FAFF]", text):
        violation = True
    if db.is_locked(gid, "هشتگ") and "#" in text:
        violation = True
    if db.is_locked(gid, "تبلیغ") and re.search(r"(تبلیغ|فروش ویژه|عضوگیری|کسب درآمد)", text):
        violation = True

    for feature in MEDIA_ATTRIBUTES:
        if db.is_locked(gid, feature) and has_media(message, feature):
            violation = True

    words = db.forbidden_words(gid)
    lowered = text.lower()
    if any(word and word in lowered for word in words):
        violation = True

    if violation:
        db.add_report(gid, uid, "حذف پیام به دلیل نقض قوانین")
        await delete_message(update)
        return True
    return False

# -------------------- رویدادهای ورود عضو --------------------
def extract_joined_members(update, message):
    candidates = []
    for obj in (update, message):
        for attr in ("new_members", "added_members", "members", "users"):
            value = getattr(obj, attr, None)
            if isinstance(value, (list, tuple)):
                candidates.extend(value)
    result = []
    for item in candidates:
        member_id = str(get_value(item, "user_id", "id", default="") or "")
        if member_id:
            result.append(member_id)
    return list(dict.fromkeys(result))

async def welcome_new_members(update, gid, message):
    if not db.welcome_enabled(gid):
        return
    members = extract_joined_members(update, message)
    for member_id in members:
        await reply(update, f"خوش آمدی {member_id} عزیز! 🌟\nبرای آشنایی، قوانین گروه را بخوان.")

# -------------------- پیام خصوصی و عضویت --------------------
async def verify_forced_membership(uid):
    """همه مقصدهای عضویت اجباری را از API روبیکا بررسی می‌کند؛ خطا یعنی تأییدنشده."""
    channels = db.forced_channels()
    if not channels:
        return True, []
    missing = []
    for channel_id in channels:
        try:
            member = await bot.get_chat_member(channel_id, str(uid))
            status = str(get_value(member, "status", "member_status", default="")).lower()
            is_member = get_value(member, "is_member", "member", default=None)
            # پاسخ موفق get_chat_member معمولاً یعنی عضو؛ اگر وضعیت صریحاً
            # left/kicked/banned باشد عضویت رد می‌شود.
            if status in ("left", "kicked", "banned", "not_member", "notmember"):
                missing.append(channel_id)
            elif is_member is False:
                missing.append(channel_id)
            elif not status and is_member is None and member is None:
                missing.append(channel_id)
        except Exception:
            log.exception("بررسی عضویت در مقصد %s ناموفق بود", channel_id)
            missing.append(channel_id)
    return not missing, missing


async def handle_private(update, uid, chat_id, text):
    db.add_user(uid)
    if is_owner(uid):
        if await owner_command(update, uid, chat_id, text):
            return

    if db.is_bot_blocked(uid):
        await reply(update, "دسترسی شما به ربات مسدود شده است.")
        return

    if not is_enabled() and not is_owner(uid):
        await reply(update, "ربات موقتاً خاموش است.")
        return

    if text == "فعال":
        verified, missing = await verify_forced_membership(uid)
        if not verified:
            await reply(
                update,
                "عضویت شما در همه مقصدها تأیید نشد. ابتدا عضو شو و دوباره «فعال» را بفرست.\n"
                "مقصدهای تأییدنشده:\n" + "\n".join(missing)
            )
            return
        db.activate_user(uid)
        await reply(update, "✅ عضویت تأیید شد و حساب شما فعال شد.")
        return

    if not text or text in ("شروع", "/start"):
        channels = db.forced_channels()
        suffix = "\nمقصدهای عضویت:\n" + "\n".join(channels) if channels else ""
        await reply(
            update,
            "به BOTIX GARD خوش آمدید.\nبرای فعال‌سازی «فعال» را ارسال کنید." + suffix
        )
        return

    if not is_user_active(uid):
        await reply(update, "برای استفاده از امکانات، ابتدا «فعال» را ارسال کنید.")
        return

    await reply(update, "پنل کاربری شما فعال است. برای راهنما «راهنما» را ارسال کنید.")

# -------------------- پردازش اصلی --------------------
@bot.on_update()
async def handle_update(client, update):
    try:
        message = get_message(update)
        if message is None:
            return

        uid = get_sender(message)
        chat_id = get_chat(update, message)
        text = get_text(message)
        if not uid or not chat_id:
            return

        if is_private(chat_id, uid):
            await handle_private(update, uid, chat_id, text)
            return

        db.add_group(chat_id, str(get_value(message, "chat_title", "title", default="") or ""))

        if not is_enabled():
            return

        # پیام‌های مدیریتی فقط برای نقش‌های ثبت‌شده پذیرفته می‌شوند.
        if await group_command(update, uid, chat_id, text):
            return

        await welcome_new_members(update, chat_id, message)
        if await moderate(update, uid, chat_id, text, message):
            return

        db.add_score(chat_id, uid, 1)
        db.count_message(chat_id, uid)

        custom = db.get_custom_reply(chat_id, text.lower()) if text else None
        if custom:
            await reply(update, custom["response_text"])

        mode = db.get_speech(chat_id)
        if mode == "پرحرف" and text and not text.startswith("!"):
            if text.endswith(("?", "؟")):
                await reply(update, "سؤال جالبیه! 😊")
        elif mode == "کم‌حرف" and text in ("سلام", "درود"):
            await reply(update, "سلام! 🌟")

        if text == "راهنما":
            await reply(update, help_text(), group_keyboard())

    except Exception:
        log.exception("خطا در پردازش به‌روزرسانی")

# -------------------- اجرای برنامه --------------------
def main():
    log.info("BOTIX GARD starting")
    try:
        bot.run()
    finally:
        try:
            db.close()
        except Exception:
            pass

if __name__ == "__main__":
    main()
