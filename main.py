
import os
import re
import time
import asyncio
import secrets
from rubpy import BotClient
from rubpy.bot import filters
from botix_library import BotixDB

TOKEN = os.getenv("RUBIKA_TOKEN", "").strip()
OWNER_ID = os.getenv("OWNER_ID", "").strip()
AI_KEY = os.getenv("OPENAI_API_KEY", "").strip()

if not TOKEN or not OWNER_ID:
    raise RuntimeError("RUBIKA_TOKEN و OWNER_ID را در Secrets تنظیم کن.")

bot = BotClient(TOKEN)
db = BotixDB()

BOT_ENABLED = db.setting("bot_enabled", "1") == "1"

LOCKS = [
    "آیدی", "متن", "لینک", "ویدئو", "عکس", "استیکر",
    "گیف", "فایل", "ویس", "فحش", "آهنگ", "فوروارد",
    "ریپلای", "متن انگلیسی", "کد هنگی", "ایموجی",
    "ویرایش پیام", "عدد", "شماره تلفن", "نظرسنجی",
    "کپشن", "متا دیتا", "هشتگ", "فایل حجیم", "اسپم",
    "تبلیغ", "هایپرلینک", "لوکیشن", "پیام انگلیسی",
    "کلمات نامناسب"
]

def value(obj, *names):
    for name in names:
        v = getattr(obj, name, None)
        if v is not None:
            return v
    return None

def uid_of(msg):
    return str(value(
        msg, "author_object_guid", "author_guid", "sender_id"
    ) or "")

def gid_of(msg):
    return str(value(
        msg, "chat_id", "object_guid", "group_guid"
    ) or "")

def text_of(msg):
    return str(value(msg, "text", "message", "body") or "").strip()

def is_owner(uid):
    return uid == OWNER_ID

def is_manager(uid):
    return is_owner(uid) or db.is_manager(uid)

def replied_id(msg):
    reply = value(msg, "reply_to_message", "reply_message")
    if reply:
        return str(value(
            reply, "author_object_guid", "author_guid"
        ) or "")
    return ""

async def send(chat, text):
    try:
        await bot.send_message(chat, text)
    except Exception as e:
        print("SEND ERROR:", e)

async def delete(msg):
    try:
        await msg.delete()
    except Exception as e:
        print("DELETE ERROR:", e)

def owner_panel():
    status = "🟢 روشن" if BOT_ENABLED else "🔴 خاموش"
    return (
        "👑 پنل مالک BOTIX GARD\n\n"
        f"وضعیت: {status}\n\n"
        "🔘 تغییر وضعیت\n"
        "📊 آمار\n"
        "👥 کاربران\n"
        "🏘 گروه‌ها\n"
        "🛡 مدیریت مدیران\n"
        "⭐ مدیریت ویژه\n"
        "📢 پیام همگانی\n"
        "📌 عضویت اجباری\n"
        "🚫 بن کاربر ربات\n"
        "✅ رفع بن کاربر ربات\n"
        "📋 دستورات\n"
        "💎 حالت اشتراک\n"
        "🤖 تنظیم هوش مصنوعی\n"
        "🎟 ساخت کد اشتراک\n"
    )

def commands():
    return (
        "📋 دستورات BOTIX GARD\n\n"
        "قوانین\n"
        "قوانین متن\n"
        "خوشامد روشن\n"
        "خوشامد خاموش\n"
        "اخطار (با ریپلای)\n"
        "پاک کردن اخطار (با ریپلای)\n"
        "بن (با ریپلای)\n"
        "آن بن (با ریپلای)\n"
        "اخراج (با ریپلای)\n"
        "سکوت مدت (با ریپلای)\n"
        "رفع سکوت (با ریپلای)\n"
        "قفل نام\n"
        "باز نام\n"
        "لیست قفل\n"
        "کلمه ممنوعه کلمه\n"
        "حذف کلمه ممنوعه کلمه\n"
        "سخنگو خاموش/کم‌حرف/پرحرف\n"
        "برترین‌ها\n"
        "گزارش متن\n"
        "لیست گزارشات\n"
        "لیست مدیران\n"
        "لیست ویژه\n"
        "لیست بلاک\n"
        "لیست سکوت\n"
    )

def parse_duration(s):
    m = re.fullmatch(r"(\d+)\s*(ثانیه|دقیقه|ساعت|روز)", s)
    if not m:
        return None
    return int(m.group(1)) * {
        "ثانیه": 1, "دقیقه": 60,
        "ساعت": 3600, "روز": 86400
    }[m.group(2)]

@bot.on_update()
async def handle(update):
    global BOT_ENABLED

    msg = value(update, "new_message", "message")
    if not msg:
        return

    uid = uid_of(msg)
    gid = gid_of(msg)
    txt = text_of(msg)

    if not uid or not txt:
        return

    private = not gid or gid == uid
    if private:
        gid = uid
        db.add_user(uid)

        if is_owner(uid):
            if txt == "پنل":
                await send(uid, owner_panel())
                return

            if txt == "تغییر وضعیت":
                BOT_ENABLED = not BOT_ENABLED
                db.set_setting("bot_enabled", int(BOT_ENABLED))
                await send(uid, owner_panel())
                return

            if txt == "دستورات":
                await send(uid, commands())
                return

            if txt == "آمار":
                u, g = db.stats()
                await send(uid, f"کاربران: {u}\nگروه‌ها: {g}")
                return

            if txt == "کاربران":
                rows = db.execute(
                    "SELECT user_id,active FROM users ORDER BY joined_at DESC"
                ).fetchall()
                result = "\n".join(
                    f"{r['user_id']} | فعال: {r['active']}"
                    for r in rows[:100]
                )
                await send(uid, result or "کاربری ثبت نشده است.")
                return

            if txt == "گروه‌ها":
                await send(uid, "\n".join(db.groups()) or "گروهی نیست.")
                return

            if txt.startswith("افزودن مدیر "):
                db.add_manager(txt[12:].strip())
                await send(uid, "مدیر اضافه شد.")
                return

            if txt.startswith("حذف مدیر "):
                db.remove_manager(txt[10:].strip())
                await send(uid, "مدیر حذف شد.")
                return

            if txt.startswith("افزودن ویژه "):
                db.add_special(txt[12:].strip())
                await send(uid, "کاربر ویژه اضافه شد.")
                return

            if txt.startswith("حذف ویژه "):
                db.remove_special(txt[10:].strip())
                await send(uid, "کاربر ویژه حذف شد.")
                return

            if txt.startswith("بن کاربر "):
                db.bot_ban(txt[9:].strip())
                await send(uid, "کاربر از ربات مسدود شد.")
                return

            if txt.startswith("رفع بن کاربر "):
                db.bot_unban(txt[13:].strip())
                await send(uid, "رفع مسدودی انجام شد.")
                return

            if txt.startswith("افزودن عضویت "):
                db.add_forced_channel(txt[13:].strip())
                await send(uid, "مقصد ثبت شد.")
                return

            if txt.startswith("حذف عضویت "):
                db.remove_forced_channel(txt[11:].strip())
                await send(uid, "مقصد حذف شد.")
                return

            if txt == "حالت اشتراک":
                current = db.setting("subscription_mode", "رایگان")
                new = "اشتراکی" if current == "رایگان" else "رایگان"
                db.set_setting("subscription_mode", new)
                await send(uid, "حالت جدید: " + new)
                return

            if txt.startswith("ساخت کد اشتراک "):
                parts = txt.split()
                if len(parts) != 4:
                    await send(uid, "ساخت کد اشتراک تعداد روز تعداد مصرف")
                    return
                try:
                    days, uses = int(parts[3]), int(parts[2])
                    if days < 1 or uses < 1:
                        raise ValueError
                    code = secrets.token_hex(4).upper()
                    db.create_code(code, int(time.time()) + days * 86400, uses)
                    await send(uid, f"کد: {code}\nروز: {days}\nمصرف: {uses}")
                except ValueError:
                    await send(uid, "اعداد معتبر وارد کن.")
                return

            if txt.startswith("پیام همگانی "):
                content = txt[len("پیام همگانی "):]
                targets = set(db.users() + db.groups())
                success = 0
                failed = 0
                for target in targets:
                    if target == uid:
                        continue
                    try:
                        await bot.send_message(target, content)
                        success += 1
                    except Exception:
                        failed += 1
                    await asyncio.sleep(0.15)
                await send(uid, f"موفق: {success}\nناموفق: {failed}")
                return

        if not BOT_ENABLED and not is_owner(uid):
            return

        if db.is_bot_banned(uid):
            await send(uid, "دسترسی شما به ربات مسدود شده است.")
            return

        if txt.startswith("فعال سازی "):
            ok, result = db.redeem_code(
                txt.replace("فعال سازی ", "", 1).strip(), uid
            )
            if ok:
                db.activate_user(uid)
            await send(uid, result)
            return

        if txt == "فعال":
            db.activate_user(uid)
            await send(uid, "درخواست فعال‌سازی ثبت شد.")
            return

        await send(uid, "به BOTIX GARD خوش آمدی.\nبرای مشاهده دستورات «دستورات» را بفرست.")
        return

    db.add_group(gid)

    if not BOT_ENABLED:
        return

    role = db.get_role(gid, uid)
    privileged = is_manager(uid) or role in ("ادمین", "ویژه")

    if txt.startswith("افزودن ادمین ") and is_owner(uid):
        db.set_role(gid, txt[12:].strip(), "ادمین")
        await send(gid, "ادمین ربات ثبت شد.")
        return

    if txt.startswith("افزودن ویژه ") and is_owner(uid):
        db.set_role(gid, txt[12:].strip(), "ویژه")
        await send(gid, "ویژه ثبت شد.")
        return

    if txt == "دستورات":
        await send(gid, commands())
        return

    if txt == "قوانین":
        await send(gid, db.get_rules(gid))
        return

    if privileged:
        if txt.startswith("قوانین "):
            db.set_rules(gid, txt[7:])
            await send(gid, "قوانین ثبت شد.")
            return

        if txt == "خوشامد روشن":
            db.set_welcome(gid, True)
            await send(gid, "خوشامد روشن شد.")
            return

        if txt == "خوشامد خاموش":
            db.set_welcome(gid, False)
            await send(gid, "خوشامد خاموش شد.")
            return

        target = replied_id(msg)

        if txt in ("بن", "مسدود") and target:
            db.block(gid, target)
            await send(gid, "کاربر در فهرست بن ثبت شد.")
            return

        if txt in ("آن بن", "رفع مسدودی", "آزاد") and target:
            db.unblock(gid, target)
            await send(gid, "رفع بن ثبت شد.")
            return

        if txt == "اخراج" and target:
            await send(gid, "برای اخراج واقعی، متد حذف عضو باید با نسخه نصب‌شده Rubpy تنظیم شود.")
            return

        if txt.startswith("سکوت ") and target:
            duration = parse_duration(txt[6:])
            if duration is None:
                await send(gid, "مثال: سکوت ۱۰ دقیقه")
                return
            db.mute(gid, target, duration)
            await send(gid, "سکوت ثبت شد.")
            return

        if txt in ("رفع سکوت", "آزاد") and target:
            db.unmute(gid, target)
            await send(gid, "رفع سکوت انجام شد.")
            return

        if txt == "اخطار" and target:
            await send(gid, f"اخطار: {db.warn(gid, target)}")
            return

        if txt == "پاک کردن اخطار" and target:
            db.clear_warnings(gid, target)
            await send(gid, "اخطارها پاک شدند.")
            return

        if txt.startswith("کلمه ممنوعه "):
            db.add_forbidden(gid, txt[13:])
            await send(gid, "کلمه ثبت شد.")
            return

        if txt.startswith("حذف کلمه ممنوعه "):
            db.remove_forbidden(gid, txt[17:])
            await send(gid, "کلمه حذف شد.")
            return

        if txt.startswith("قفل "):
            feature = txt[4:].strip()
            if feature in LOCKS:
                db.set_lock(gid, feature=feature)
                await send(gid, feature + " قفل شد.")
            return

        if txt.startswith("باز "):
            feature = txt[4:].strip()
            if feature in LOCKS:
                db.unlock(gid, feature)
                await send(gid, feature + " باز شد.")
            return

        if txt == "لیست قفل":
            rows = db.lock_list(gid)
            await send(gid, "\n".join(r["feature"] for r in rows) or "قفل فعالی نیست.")
            return

        if txt.startswith("سخنگو "):
            mode = txt[7:].strip()
            if mode in ("خاموش", "کم‌حرف", "پرحرف"):
                db.set_speech(gid, mode)
                await send(gid, "حالت سخنگو ثبت شد.")
            return

        if txt == "لیست مدیران":
            rows = db.role_list(gid, "ادمین")
            await send(gid, "\n".join(r["user_id"] for r in rows) or "مدیری نیست.")
            return

        if txt == "لیست ویژه":
            rows = db.role_list(gid, "ویژه")
            await send(gid, "\n".join(r["user_id"] for r in rows) or "کاربر ویژه نیست.")
            return

        if txt == "لیست بلاک":
            rows = db.execute(
                "SELECT user_id FROM blocked WHERE group_id=?", (gid,)
            ).fetchall()
            await send(gid, "\n".join(r[0] for r in rows) or "فهرست خالی است.")
            return

        if txt == "لیست سکوت":
            await send(gid, "\n".join(db.muted_users(gid)) or "فهرست خالی است.")
            return

        if txt.startswith("گزارش "):
            db.report(gid, uid, txt[6:])
            await send(gid, "گزارش ثبت شد.")
            return

        if txt == "لیست گزارشات":
            rows = db.reports(gid)
            await send(gid, "\n".join(
                f"{r['user_id']}: {r['content']}" for r in rows
            ) or "گزارشی نیست.")
            return

        if txt == "برترین‌ها":
            rows = db.top_scores(gid)
            await send(gid, "\n".join(
                f"{i+1}. {r['user_id']} — {r['score']}"
                for i, r in enumerate(rows)
            ) or "امتیازی نیست.")
            return

    if db.is_blocked(gid, uid) or db.is_muted(gid, uid):
        await delete(msg)
        return

    if db.is_locked(gid, "همه") and not privileged:
        await delete(msg)
        return

    if not db.is_exempt(gid, uid) and not privileged:
        if db.is_locked(gid, "لینک") and re.search(
            r"(https?://|www\.|rubika\.ir/)", txt, re.I
        ):
            await delete(msg)
            return

        if db.is_locked(gid, "فحش") and any(
            w in txt for w in db.forbidden_words(gid)
        ):
            await delete(msg)
            return

    db.add_score(gid, uid, 1)


print("BOTIX GARD started")
bot.run()
