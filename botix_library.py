# -*- coding: utf-8 -*-
"""
BOTIX GARD — کتابخانه پایگاه داده
SQLite با WAL، مهاجرت امن و نگهداری اطلاعات نسخه‌های قبلی.
"""
import sqlite3
import threading
import time
import re
from pathlib import Path

DB_PATH = Path(__file__).resolve().with_name("botix.db")

def normalize_text(value):
    """یکسان‌سازی حروف و ارقام فارسی/عربی برای پردازش فرمان‌ها."""
    text = str(value or "")
    return (text.replace("ي", "ی").replace("ك", "ک")
                .replace("ۀ", "ه").replace("ة", "ه")
                .replace("أ", "ا").replace("إ", "ا")
                .replace("۰", "0").replace("۱", "1")
                .replace("۲", "2").replace("۳", "3")
                .replace("۴", "4").replace("۵", "5")
                .replace("۶", "6").replace("۷", "7")
                .replace("۸", "8").replace("۹", "9")
                .strip())

def parse_duration(value):
    text = normalize_text(value)
    match = re.fullmatch(r"\s*(\d+)\s*(ثانیه|دقیقه|ساعت|روز)\s*", text)
    if not match:
        return None
    amount = int(match.group(1))
    unit = {"ثانیه": 1, "دقیقه": 60, "ساعت": 3600, "روز": 86400}
    return amount * unit[match.group(2)]

class BotixDB:
    def __init__(self, path=None):
        self.path = Path(path) if path else DB_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(
            str(self.path), check_same_thread=False, timeout=30
        )
        self.conn.row_factory = sqlite3.Row
        with self.lock:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA foreign_keys=ON")
            self.conn.execute("PRAGMA busy_timeout=30000")
            self._create_tables()
            self._migrate()
            self.conn.commit()

    def _create_tables(self):
        statements = [
            """CREATE TABLE IF NOT EXISTS users(
                user_id TEXT PRIMARY KEY, active INTEGER DEFAULT 0,
                joined_at INTEGER DEFAULT 0)""",
            """CREATE TABLE IF NOT EXISTS groups(
                group_id TEXT PRIMARY KEY, title TEXT DEFAULT '',
                joined_at INTEGER DEFAULT 0)""",
            """CREATE TABLE IF NOT EXISTS managers(
                user_id TEXT PRIMARY KEY, role TEXT DEFAULT 'manager')""",
            """CREATE TABLE IF NOT EXISTS settings(
                key TEXT PRIMARY KEY, value TEXT DEFAULT '')""",
            """CREATE TABLE IF NOT EXISTS warnings(
                group_id TEXT, user_id TEXT, count INTEGER DEFAULT 0,
                PRIMARY KEY(group_id,user_id))""",
            """CREATE TABLE IF NOT EXISTS blocked(
                group_id TEXT, user_id TEXT,
                PRIMARY KEY(group_id,user_id))""",
            """CREATE TABLE IF NOT EXISTS muted(
                group_id TEXT, user_id TEXT, until_time INTEGER DEFAULT 0,
                PRIMARY KEY(group_id,user_id))""",
            """CREATE TABLE IF NOT EXISTS locks(
                group_id TEXT, feature TEXT, until_time INTEGER DEFAULT 0,
                PRIMARY KEY(group_id,feature))""",
            """CREATE TABLE IF NOT EXISTS rules(
                group_id TEXT PRIMARY KEY, content TEXT DEFAULT '')""",
            """CREATE TABLE IF NOT EXISTS welcome(
                group_id TEXT PRIMARY KEY, enabled INTEGER DEFAULT 1)""",
            """CREATE TABLE IF NOT EXISTS forbidden(
                group_id TEXT, word TEXT,
                PRIMARY KEY(group_id,word))""",
            """CREATE TABLE IF NOT EXISTS scores(
                group_id TEXT, user_id TEXT, score INTEGER DEFAULT 0,
                PRIMARY KEY(group_id,user_id))""",
            """CREATE TABLE IF NOT EXISTS forced_channels(
                channel_id TEXT PRIMARY KEY)""",
            """CREATE TABLE IF NOT EXISTS speech(
                group_id TEXT PRIMARY KEY, mode TEXT DEFAULT 'خاموش')""",
            """CREATE TABLE IF NOT EXISTS features(
                group_id TEXT, feature TEXT, enabled INTEGER DEFAULT 0,
                PRIMARY KEY(group_id,feature))""",
            """CREATE TABLE IF NOT EXISTS special_users(
                user_id TEXT PRIMARY KEY)""",
            """CREATE TABLE IF NOT EXISTS bot_blocked(
                user_id TEXT PRIMARY KEY)""",
            """CREATE TABLE IF NOT EXISTS exemptions(
                group_id TEXT, user_id TEXT,
                PRIMARY KEY(group_id,user_id))""",
            """CREATE TABLE IF NOT EXISTS reports(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id TEXT, user_id TEXT, details TEXT,
                created_at INTEGER)""",
            """CREATE TABLE IF NOT EXISTS subscriptions(
                user_id TEXT PRIMARY KEY, expires_at INTEGER DEFAULT 0)""",
            """CREATE TABLE IF NOT EXISTS codes(
                code TEXT PRIMARY KEY, days INTEGER DEFAULT 0,
                uses INTEGER DEFAULT 1, used INTEGER DEFAULT 0)""",
            """CREATE TABLE IF NOT EXISTS ai_usage(
                user_id TEXT PRIMARY KEY, used INTEGER DEFAULT 0,
                reset_at INTEGER DEFAULT 0)""",
            """CREATE TABLE IF NOT EXISTS group_notes(
                group_id TEXT, note_key TEXT, content TEXT,
                created_by TEXT DEFAULT '', created_at INTEGER DEFAULT 0,
                PRIMARY KEY(group_id,note_key))""",
            """CREATE TABLE IF NOT EXISTS custom_replies(
                group_id TEXT, trigger_text TEXT, response_text TEXT,
                created_by TEXT DEFAULT '', created_at INTEGER DEFAULT 0,
                PRIMARY KEY(group_id,trigger_text))""",
            """CREATE TABLE IF NOT EXISTS group_config(
                group_id TEXT, config_key TEXT, config_value TEXT DEFAULT '',
                PRIMARY KEY(group_id,config_key))""",
            """CREATE TABLE IF NOT EXISTS audit_events(
                id INTEGER PRIMARY KEY AUTOINCREMENT, group_id TEXT,
                actor_id TEXT, action TEXT, target_id TEXT DEFAULT '',
                details TEXT DEFAULT '', created_at INTEGER DEFAULT 0)""",
            """CREATE TABLE IF NOT EXISTS user_tags(
                group_id TEXT, user_id TEXT, tag TEXT,
                created_by TEXT DEFAULT '', created_at INTEGER DEFAULT 0,
                PRIMARY KEY(group_id,user_id,tag))""",
            """CREATE TABLE IF NOT EXISTS group_allowlist(
                group_id TEXT, user_id TEXT,
                PRIMARY KEY(group_id,user_id))""",
            """CREATE TABLE IF NOT EXISTS message_counters(
                group_id TEXT, user_id TEXT, day_key TEXT,
                message_count INTEGER DEFAULT 0,
                PRIMARY KEY(group_id,user_id,day_key))""",
            """CREATE TABLE IF NOT EXISTS welcome_templates(
                group_id TEXT PRIMARY KEY, template TEXT DEFAULT '')""",
        ]
        for sql in statements:
            self.conn.execute(sql)

    def _migrate(self):
        columns = {
            row["name"] for row in self.conn.execute("PRAGMA table_info(locks)")
        }
        if "feature" not in columns:
            self.conn.execute("ALTER TABLE locks RENAME TO locks_old")
            self.conn.execute("""CREATE TABLE locks(
                group_id TEXT, feature TEXT, until_time INTEGER DEFAULT 0,
                PRIMARY KEY(group_id,feature))""")
            old = {r["name"] for r in self.conn.execute("PRAGMA table_info(locks_old)")}
            if {"group_id", "until_time"}.issubset(old):
                self.conn.execute("""
                    INSERT OR IGNORE INTO locks(group_id,feature,until_time)
                    SELECT group_id,'همه',until_time FROM locks_old
                """)
            self.conn.execute("DROP TABLE locks_old")
        for table, column, definition in [
            ("groups", "title", "TEXT DEFAULT ''"),
            ("users", "active", "INTEGER DEFAULT 0"),
            ("users", "joined_at", "INTEGER DEFAULT 0"),
        ]:
            existing = {
                row["name"] for row in self.conn.execute(f"PRAGMA table_info({table})")
            }
            if column not in existing:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def execute(self, sql, params=()):
        with self.lock:
            cursor = self.conn.execute(sql, params)
            self.conn.commit()
            return cursor

    def close(self):
        with self.lock:
            self.conn.close()

    def set_setting(self, key, value):
        self.execute(
            "INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
            (str(key), str(value))
        )

    def get_setting(self, key, default=""):
        row = self.execute(
            "SELECT value FROM settings WHERE key=?", (str(key),)
        ).fetchone()
        return row["value"] if row else default

    def add_user(self, uid):
        self.execute(
            "INSERT OR IGNORE INTO users(user_id,joined_at) VALUES(?,?)",
            (str(uid), int(time.time()))
        )

    def activate_user(self, uid):
        self.add_user(uid)
        self.execute("UPDATE users SET active=1 WHERE user_id=?", (str(uid),))

    def is_active(self, uid):
        row = self.execute(
            "SELECT active FROM users WHERE user_id=?", (str(uid),)
        ).fetchone()
        return bool(row and row["active"])

    def deactivate_user(self, uid):
        self.execute("UPDATE users SET active=0 WHERE user_id=?", (str(uid),))

    def users(self, active_only=False):
        sql = "SELECT user_id FROM users"
        if active_only:
            sql += " WHERE active=1"
        return [row["user_id"] for row in self.execute(sql).fetchall()]

    def user_count(self):
        return self.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]

    def add_group(self, gid, title=""):
        self.execute(
            """INSERT INTO groups(group_id,title,joined_at) VALUES(?,?,?)
            ON CONFLICT(group_id) DO UPDATE SET title=excluded.title""",
            (str(gid), str(title), int(time.time()))
        )

    def groups(self):
        return [row["group_id"] for row in self.execute(
            "SELECT group_id FROM groups"
        ).fetchall()]

    def group_count(self):
        return self.execute("SELECT COUNT(*) n FROM groups").fetchone()["n"]

    def stats(self):
        return {
            "users": self.user_count(),
            "active": self.execute("SELECT COUNT(*) n FROM users WHERE active=1").fetchone()["n"],
            "groups": self.group_count(),
            "managers": self.execute("SELECT COUNT(*) n FROM managers").fetchone()["n"],
            "bot_blocked": self.execute("SELECT COUNT(*) n FROM bot_blocked").fetchone()["n"],
        }

    def add_manager(self, uid, role="manager"):
        self.execute(
            "INSERT OR REPLACE INTO managers(user_id,role) VALUES(?,?)",
            (str(uid), str(role))
        )

    def remove_manager(self, uid):
        self.execute("DELETE FROM managers WHERE user_id=?", (str(uid),))

    def is_manager(self, uid):
        return self.get_role(uid) in ("manager", "special")

    def get_role(self, uid):
        row = self.execute(
            "SELECT role FROM managers WHERE user_id=?", (str(uid),)
        ).fetchone()
        if row:
            return row["role"]
        row = self.execute(
            "SELECT 1 FROM special_users WHERE user_id=?", (str(uid),)
        ).fetchone()
        return "special" if row else ""

    def manager_list(self):
        return [r["user_id"] for r in self.execute(
            "SELECT user_id FROM managers ORDER BY user_id"
        ).fetchall()]

    def add_special(self, uid):
        self.execute("INSERT OR IGNORE INTO special_users VALUES(?)", (str(uid),))

    def remove_special(self, uid):
        self.execute("DELETE FROM special_users WHERE user_id=?", (str(uid),))

    def special_list(self):
        return [r["user_id"] for r in self.execute(
            "SELECT user_id FROM special_users ORDER BY user_id"
        ).fetchall()]

    def block_bot_user(self, uid):
        self.execute("INSERT OR IGNORE INTO bot_blocked VALUES(?)", (str(uid),))

    def unblock_bot_user(self, uid):
        self.execute("DELETE FROM bot_blocked WHERE user_id=?", (str(uid),))

    def is_bot_blocked(self, uid):
        return bool(self.execute(
            "SELECT 1 FROM bot_blocked WHERE user_id=?", (str(uid),)
        ).fetchone())

    def add_forced_channel(self, channel):
        self.execute("INSERT OR IGNORE INTO forced_channels VALUES(?)", (str(channel),))

    def remove_forced_channel(self, channel):
        self.execute("DELETE FROM forced_channels WHERE channel_id=?", (str(channel),))

    def forced_channels(self):
        return [r["channel_id"] for r in self.execute(
            "SELECT channel_id FROM forced_channels ORDER BY channel_id"
        ).fetchall()]

    def warn(self, gid, uid):
        self.execute("""INSERT INTO warnings(group_id,user_id,count)
            VALUES(?,?,1) ON CONFLICT(group_id,user_id)
            DO UPDATE SET count=count+1""", (str(gid), str(uid)))
        return self.warning_count(gid, uid)

    def warning_count(self, gid, uid):
        row = self.execute(
            "SELECT count FROM warnings WHERE group_id=? AND user_id=?",
            (str(gid), str(uid))
        ).fetchone()
        return row["count"] if row else 0

    def clear_warnings(self, gid, uid):
        self.execute("DELETE FROM warnings WHERE group_id=? AND user_id=?", (str(gid), str(uid)))

    def warning_list(self, gid):
        return self.execute(
            "SELECT user_id,count FROM warnings WHERE group_id=? ORDER BY count DESC",
            (str(gid),)
        ).fetchall()

    def block(self, gid, uid):
        self.execute("INSERT OR IGNORE INTO blocked VALUES(?,?)", (str(gid), str(uid)))

    def unblock(self, gid, uid):
        self.execute("DELETE FROM blocked WHERE group_id=? AND user_id=?", (str(gid), str(uid)))

    def is_blocked(self, gid, uid):
        return bool(self.execute(
            "SELECT 1 FROM blocked WHERE group_id=? AND user_id=?", (str(gid), str(uid))
        ).fetchone())

    def blocked_users(self, gid):
        return [r["user_id"] for r in self.execute(
            "SELECT user_id FROM blocked WHERE group_id=? ORDER BY user_id", (str(gid),)
        ).fetchall()]

    def mute(self, gid, uid, seconds=0):
        until = int(time.time()) + int(seconds) if seconds else 0
        self.execute(
            "INSERT OR REPLACE INTO muted VALUES(?,?,?)",
            (str(gid), str(uid), until)
        )

    def unmute(self, gid, uid):
        self.execute("DELETE FROM muted WHERE group_id=? AND user_id=?", (str(gid), str(uid)))

    def is_muted(self, gid, uid):
        row = self.execute(
            "SELECT until_time FROM muted WHERE group_id=? AND user_id=?", (str(gid), str(uid))
        ).fetchone()
        if not row:
            return False
        if row["until_time"] and row["until_time"] <= int(time.time()):
            self.unmute(gid, uid)
            return False
        return True

    def muted_users(self, gid):
        now = int(time.time())
        rows = self.execute(
            "SELECT user_id,until_time FROM muted WHERE group_id=? ORDER BY user_id", (str(gid),)
        ).fetchall()
        active = []
        for row in rows:
            if row["until_time"] and row["until_time"] <= now:
                self.unmute(gid, row["user_id"])
            else:
                active.append(row["user_id"])
        return active

    def set_lock(self, gid, feature, seconds=0):
        until = int(time.time()) + int(seconds) if seconds else 0
        self.execute(
            "INSERT OR REPLACE INTO locks VALUES(?,?,?)",
            (str(gid), str(feature), until)
        )

    def unlock(self, gid, feature):
        self.execute("DELETE FROM locks WHERE group_id=? AND feature=?", (str(gid), str(feature)))

    def is_locked(self, gid, feature):
        row = self.execute(
            "SELECT until_time FROM locks WHERE group_id=? AND feature=?", (str(gid), str(feature))
        ).fetchone()
        if not row:
            return False
        if row["until_time"] and row["until_time"] <= int(time.time()):
            self.unlock(gid, feature)
            return False
        return True

    def lock_list(self, gid):
        now = int(time.time())
        rows = self.execute(
            "SELECT feature,until_time FROM locks WHERE group_id=? ORDER BY feature", (str(gid),)
        ).fetchall()
        active = []
        for row in rows:
            if row["until_time"] and row["until_time"] <= now:
                self.unlock(gid, row["feature"])
            else:
                active.append(row["feature"])
        return active

    def set_rules(self, gid, content):
        self.execute("INSERT OR REPLACE INTO rules VALUES(?,?)", (str(gid), str(content)))

    def get_rules(self, gid):
        row = self.execute("SELECT content FROM rules WHERE group_id=?", (str(gid),)).fetchone()
        return row["content"] if row else "قوانینی ثبت نشده است."

    def set_welcome(self, gid, enabled):
        self.execute("INSERT OR REPLACE INTO welcome VALUES(?,?)", (str(gid), int(bool(enabled))))

    def welcome_enabled(self, gid):
        row = self.execute("SELECT enabled FROM welcome WHERE group_id=?", (str(gid),)).fetchone()
        return bool(row["enabled"]) if row else True

    def add_forbidden(self, gid, word):
        self.execute("INSERT OR IGNORE INTO forbidden VALUES(?,?)", (str(gid), str(word).lower()))

    def remove_forbidden(self, gid, word):
        self.execute("DELETE FROM forbidden WHERE group_id=? AND word=?", (str(gid), str(word).lower()))

    def forbidden_words(self, gid):
        return [r["word"] for r in self.execute(
            "SELECT word FROM forbidden WHERE group_id=? ORDER BY word", (str(gid),)
        ).fetchall()]

    def set_speech(self, gid, mode):
        self.execute("INSERT OR REPLACE INTO speech VALUES(?,?)", (str(gid), str(mode)))

    def get_speech(self, gid):
        row = self.execute("SELECT mode FROM speech WHERE group_id=?", (str(gid),)).fetchone()
        return row["mode"] if row else "خاموش"

    def set_feature(self, gid, feature, enabled):
        self.execute(
            "INSERT OR REPLACE INTO features VALUES(?,?,?)",
            (str(gid), str(feature), int(bool(enabled)))
        )

    def feature_enabled(self, gid, feature):
        row = self.execute(
            "SELECT enabled FROM features WHERE group_id=? AND feature=?", (str(gid), str(feature))
        ).fetchone()
        return bool(row["enabled"]) if row else False

    def add_score(self, gid, uid, amount=1):
        self.execute("""INSERT INTO scores(group_id,user_id,score)
            VALUES(?,?,?) ON CONFLICT(group_id,user_id)
            DO UPDATE SET score=score+excluded.score""",
            (str(gid), str(uid), int(amount)))

    def top_scores(self, gid, limit=10):
        return self.execute(
            "SELECT user_id,score FROM scores WHERE group_id=? ORDER BY score DESC LIMIT ?",
            (str(gid), int(limit))
        ).fetchall()

    def add_exemption(self, gid, uid):
        self.execute("INSERT OR IGNORE INTO exemptions VALUES(?,?)", (str(gid), str(uid)))

    def remove_exemption(self, gid, uid):
        self.execute("DELETE FROM exemptions WHERE group_id=? AND user_id=?", (str(gid), str(uid)))

    def is_exempt(self, gid, uid):
        return bool(self.execute(
            "SELECT 1 FROM exemptions WHERE group_id=? AND user_id=?", (str(gid), str(uid))
        ).fetchone())

    def exempt_users(self, gid):
        return [r["user_id"] for r in self.execute(
            "SELECT user_id FROM exemptions WHERE group_id=? ORDER BY user_id", (str(gid),)
        ).fetchall()]

    def add_report(self, gid, uid, details):
        self.execute(
            "INSERT INTO reports(group_id,user_id,details,created_at) VALUES(?,?,?,?)",
            (str(gid), str(uid), str(details), int(time.time()))
        )

    def latest_reports(self, limit=10, gid=None):
        if gid is None:
            return self.execute(
                "SELECT * FROM reports ORDER BY id DESC LIMIT ?", (int(limit),)
            ).fetchall()
        return self.execute(
            "SELECT * FROM reports WHERE group_id=? ORDER BY id DESC LIMIT ?",
            (str(gid), int(limit))
        ).fetchall()


    # -------------------- یادداشت‌های گروه --------------------
    def set_note(self, gid, key, content, actor=""):
        self.execute(
            """INSERT OR REPLACE INTO group_notes
            (group_id,note_key,content,created_by,created_at)
            VALUES(?,?,?,?,?)""",
            (str(gid), str(key).strip().lower(), str(content),
             str(actor), int(time.time()))
        )

    def get_note(self, gid, key):
        return self.execute(
            "SELECT content FROM group_notes WHERE group_id=? AND note_key=?",
            (str(gid), str(key).strip().lower())
        ).fetchone()

    def delete_note(self, gid, key):
        self.execute(
            "DELETE FROM group_notes WHERE group_id=? AND note_key=?",
            (str(gid), str(key).strip().lower())
        )

    def list_notes(self, gid):
        return self.execute(
            "SELECT note_key,created_by,created_at FROM group_notes "
            "WHERE group_id=? ORDER BY note_key", (str(gid),)
        ).fetchall()

    def clear_notes(self, gid):
        self.execute("DELETE FROM group_notes WHERE group_id=?", (str(gid),))

    # -------------------- پاسخ‌های سفارشی --------------------
    def set_custom_reply(self, gid, trigger, response, actor=""):
        self.execute(
            """INSERT OR REPLACE INTO custom_replies
            (group_id,trigger_text,response_text,created_by,created_at)
            VALUES(?,?,?,?,?)""",
            (str(gid), str(trigger).strip().lower(), str(response),
             str(actor), int(time.time()))
        )

    def get_custom_reply(self, gid, trigger):
        return self.execute(
            "SELECT response_text FROM custom_replies "
            "WHERE group_id=? AND trigger_text=?",
            (str(gid), str(trigger).strip().lower())
        ).fetchone()

    def delete_custom_reply(self, gid, trigger):
        self.execute(
            "DELETE FROM custom_replies WHERE group_id=? AND trigger_text=?",
            (str(gid), str(trigger).strip().lower())
        )

    def list_custom_replies(self, gid):
        return self.execute(
            "SELECT trigger_text,response_text FROM custom_replies "
            "WHERE group_id=? ORDER BY trigger_text", (str(gid),)
        ).fetchall()

    # -------------------- تنظیمات مستقل گروه --------------------
    def set_group_config(self, gid, key, value):
        self.execute(
            """INSERT OR REPLACE INTO group_config(group_id,config_key,config_value)
            VALUES(?,?,?)""",
            (str(gid), str(key), str(value))
        )

    def get_group_config(self, gid, key, default=""):
        row = self.execute(
            "SELECT config_value FROM group_config WHERE group_id=? AND config_key=?",
            (str(gid), str(key))
        ).fetchone()
        return row["config_value"] if row else default

    def delete_group_config(self, gid, key):
        self.execute(
            "DELETE FROM group_config WHERE group_id=? AND config_key=?",
            (str(gid), str(key))
        )

    def list_group_config(self, gid):
        return self.execute(
            "SELECT config_key,config_value FROM group_config WHERE group_id=? "
            "ORDER BY config_key", (str(gid),)
        ).fetchall()

    def clear_group_config(self, gid):
        self.execute("DELETE FROM group_config WHERE group_id=?", (str(gid),))

    # -------------------- ثبت رویدادهای مدیریتی --------------------
    def audit(self, gid, actor, action, target="", details=""):
        self.execute(
            """INSERT INTO audit_events
            (group_id,actor_id,action,target_id,details,created_at)
            VALUES(?,?,?,?,?,?)""",
            (str(gid), str(actor), str(action), str(target),
             str(details), int(time.time()))
        )

    def audit_history(self, gid, limit=30):
        return self.execute(
            "SELECT * FROM audit_events WHERE group_id=? "
            "ORDER BY id DESC LIMIT ?", (str(gid), int(limit))
        ).fetchall()

    def clear_audit(self, gid):
        self.execute("DELETE FROM audit_events WHERE group_id=?", (str(gid),))

    # -------------------- برچسب کاربران --------------------
    def add_tag(self, gid, uid, tag, actor=""):
        self.execute(
            """INSERT OR IGNORE INTO user_tags
            (group_id,user_id,tag,created_by,created_at)
            VALUES(?,?,?,?,?)""",
            (str(gid), str(uid), str(tag), str(actor), int(time.time()))
        )

    def remove_tag(self, gid, uid, tag):
        self.execute(
            "DELETE FROM user_tags WHERE group_id=? AND user_id=? AND tag=?",
            (str(gid), str(uid), str(tag))
        )

    def tags_for_user(self, gid, uid):
        return [r["tag"] for r in self.execute(
            "SELECT tag FROM user_tags WHERE group_id=? AND user_id=? ORDER BY tag",
            (str(gid), str(uid))
        ).fetchall()]

    def tagged_users(self, gid, tag):
        return [r["user_id"] for r in self.execute(
            "SELECT user_id FROM user_tags WHERE group_id=? AND tag=? ORDER BY user_id",
            (str(gid), str(tag))
        ).fetchall()]

    # -------------------- فهرست مجاز --------------------
    def allow_user(self, gid, uid):
        self.execute(
            "INSERT OR IGNORE INTO group_allowlist VALUES(?,?)",
            (str(gid), str(uid))
        )

    def disallow_user(self, gid, uid):
        self.execute(
            "DELETE FROM group_allowlist WHERE group_id=? AND user_id=?",
            (str(gid), str(uid))
        )

    def is_allowed(self, gid, uid):
        return bool(self.execute(
            "SELECT 1 FROM group_allowlist WHERE group_id=? AND user_id=?",
            (str(gid), str(uid))
        ).fetchone())

    def allowed_users(self, gid):
        return [r["user_id"] for r in self.execute(
            "SELECT user_id FROM group_allowlist WHERE group_id=? ORDER BY user_id",
            (str(gid),)
        ).fetchall()]

    # -------------------- شمارنده پیام روزانه --------------------
    def count_message(self, gid, uid):
        day = time.strftime("%Y-%m-%d", time.gmtime())
        self.execute(
            """INSERT INTO message_counters(group_id,user_id,day_key,message_count)
            VALUES(?,?,?,1)
            ON CONFLICT(group_id,user_id,day_key)
            DO UPDATE SET message_count=message_count+1""",
            (str(gid), str(uid), day)
        )
        row = self.execute(
            "SELECT message_count FROM message_counters "
            "WHERE group_id=? AND user_id=? AND day_key=?",
            (str(gid), str(uid), day)
        ).fetchone()
        return int(row["message_count"]) if row else 0

    def daily_message_count(self, gid, uid):
        day = time.strftime("%Y-%m-%d", time.gmtime())
        row = self.execute(
            "SELECT message_count FROM message_counters "
            "WHERE group_id=? AND user_id=? AND day_key=?",
            (str(gid), str(uid), day)
        ).fetchone()
        return int(row["message_count"]) if row else 0

    def top_daily_messages(self, gid, limit=10):
        day = time.strftime("%Y-%m-%d", time.gmtime())
        return self.execute(
            "SELECT user_id,message_count FROM message_counters "
            "WHERE group_id=? AND day_key=? ORDER BY message_count DESC LIMIT ?",
            (str(gid), day, int(limit))
        ).fetchall()

    def prune_message_counters(self, keep_days=45):
        cutoff = time.strftime(
            "%Y-%m-%d", time.gmtime(time.time() - int(keep_days) * 86400)
        )
        self.execute("DELETE FROM message_counters WHERE day_key<?", (cutoff,))

    # -------------------- پیام خوشامد سفارشی --------------------
    def set_welcome_template(self, gid, template):
        self.execute(
            "INSERT OR REPLACE INTO welcome_templates VALUES(?,?)",
            (str(gid), str(template))
        )

    def get_welcome_template(self, gid):
        row = self.execute(
            "SELECT template FROM welcome_templates WHERE group_id=?", (str(gid),)
        ).fetchone()
        return row["template"] if row else "خوش آمدی {user} عزیز! 🌟"

    # -------------------- ابزارهای نگهداری دیتابیس --------------------
    def table_counts(self):
        names = [
            "users", "groups", "managers", "warnings", "blocked", "muted",
            "locks", "forbidden", "scores", "forced_channels", "reports",
            "group_notes", "custom_replies", "audit_events"
        ]
        result = {}
        for name in names:
            row = self.execute(f"SELECT COUNT(*) AS n FROM {name}").fetchone()
            result[name] = int(row["n"])
        return result

    def integrity_check(self):
        row = self.execute("PRAGMA integrity_check").fetchone()
        return str(row[0]) if row else "unknown"

    def checkpoint(self):
        with self.lock:
            self.conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
            self.conn.commit()

    def vacuum(self):
        with self.lock:
            self.conn.commit()
            self.conn.execute("VACUUM")

    def export_group_snapshot(self, gid):
        """خروجی ساختاریافته برای پشتیبان‌گیری منطقی از تنظیمات یک گروه."""
        return {
            "group_id": str(gid),
            "rules": self.get_rules(gid),
            "welcome_enabled": self.welcome_enabled(gid),
            "welcome_template": self.get_welcome_template(gid),
            "speech": self.get_speech(gid),
            "locks": self.lock_list(gid),
            "forbidden": self.forbidden_words(gid),
            "blocked": self.blocked_users(gid),
            "muted": self.muted_users(gid),
            "exempt": self.exempt_users(gid),
            "allowed": self.allowed_users(gid),
            "notes": [
                {"key": r["note_key"], "created_by": r["created_by"]}
                for r in self.list_notes(gid)
            ],
            "custom_replies": [
                {"trigger": r["trigger_text"], "response": r["response_text"]}
                for r in self.list_custom_replies(gid)
            ],
        }

    def reset_group_runtime(self, gid):
        """پاک‌سازی وضعیت‌های موقت؛ قوانین و یادداشت‌ها حفظ می‌شوند."""
        for table in ("muted", "locks", "warnings", "message_counters"):
            self.execute(f"DELETE FROM {table} WHERE group_id=?", (str(gid),))

    def remove_group_data(self, gid):
        """حذف کامل داده‌های یک گروه؛ فقط برای عملیات مدیریتی صریح."""
        tables = (
            "warnings", "blocked", "muted", "locks", "rules", "welcome",
            "forbidden", "scores", "speech", "features", "exemptions",
            "reports", "group_notes", "custom_replies", "group_config",
            "audit_events", "user_tags", "group_allowlist",
            "message_counters", "welcome_templates"
        )
        for table in tables:
            self.execute(f"DELETE FROM {table} WHERE group_id=?", (str(gid),))
        self.execute("DELETE FROM groups WHERE group_id=?", (str(gid),))


    # -------------------- ابزارهای فهرست‌بندی و صفحه‌بندی --------------------
    def users_page(self, page=1, page_size=20, active_only=False):
        page = max(1, int(page))
        page_size = min(100, max(1, int(page_size)))
        offset = (page - 1) * page_size
        where = "WHERE active=1" if active_only else ""
        return self.execute(
            f"SELECT user_id,active,joined_at FROM users {where} "
            "ORDER BY joined_at DESC LIMIT ? OFFSET ?",
            (page_size, offset)
        ).fetchall()

    def groups_page(self, page=1, page_size=20):
        page = max(1, int(page))
        page_size = min(100, max(1, int(page_size)))
        offset = (page - 1) * page_size
        return self.execute(
            "SELECT group_id,title,joined_at FROM groups "
            "ORDER BY joined_at DESC LIMIT ? OFFSET ?",
            (page_size, offset)
        ).fetchall()

    def reports_page(self, page=1, page_size=20, gid=None):
        page = max(1, int(page))
        page_size = min(100, max(1, int(page_size)))
        offset = (page - 1) * page_size
        if gid is None:
            return self.execute(
                "SELECT * FROM reports ORDER BY id DESC LIMIT ? OFFSET ?",
                (page_size, offset)
            ).fetchall()
        return self.execute(
            "SELECT * FROM reports WHERE group_id=? "
            "ORDER BY id DESC LIMIT ? OFFSET ?",
            (str(gid), page_size, offset)
        ).fetchall()

    def report_count(self, gid=None):
        if gid is None:
            row = self.execute("SELECT COUNT(*) n FROM reports").fetchone()
        else:
            row = self.execute(
                "SELECT COUNT(*) n FROM reports WHERE group_id=?", (str(gid),)
            ).fetchone()
        return int(row["n"])

    def clear_reports(self, gid=None):
        if gid is None:
            self.execute("DELETE FROM reports")
        else:
            self.execute("DELETE FROM reports WHERE group_id=?", (str(gid),))

    # -------------------- ابزارهای وضعیت کاربران و گروه‌ها --------------------
    def user_joined_at(self, uid):
        row = self.execute(
            "SELECT joined_at FROM users WHERE user_id=?", (str(uid),)
        ).fetchone()
        return int(row["joined_at"]) if row else 0

    def group_title(self, gid):
        row = self.execute(
            "SELECT title FROM groups WHERE group_id=?", (str(gid),)
        ).fetchone()
        return str(row["title"]) if row else ""

    def update_group_title(self, gid, title):
        self.add_group(gid, title)

    def deactivate_all_users(self):
        self.execute("UPDATE users SET active=0")

    def activate_all_users(self):
        self.execute("UPDATE users SET active=1")

    def remove_user(self, uid):
        uid = str(uid)
        self.execute("DELETE FROM users WHERE user_id=?", (uid,))
        self.execute("DELETE FROM bot_blocked WHERE user_id=?", (uid,))
        self.execute("DELETE FROM managers WHERE user_id=?", (uid,))
        self.execute("DELETE FROM special_users WHERE user_id=?", (uid,))
        self.execute("DELETE FROM subscriptions WHERE user_id=?", (uid,))
        self.execute("DELETE FROM ai_usage WHERE user_id=?", (uid,))

    def remove_user_from_all_group_lists(self, uid):
        uid = str(uid)
        for table in ("warnings", "blocked", "muted", "scores", "exemptions",
                      "user_tags", "group_allowlist", "message_counters"):
            self.execute(f"DELETE FROM {table} WHERE user_id=?", (uid,))

    def group_user_summary(self, gid, uid):
        return {
            "warnings": self.warning_count(gid, uid),
            "blocked": self.is_blocked(gid, uid),
            "muted": self.is_muted(gid, uid),
            "exempt": self.is_exempt(gid, uid),
            "allowed": self.is_allowed(gid, uid),
            "score": self.execute(
                "SELECT score FROM scores WHERE group_id=? AND user_id=?",
                (str(gid), str(uid))
            ).fetchone(),
            "tags": self.tags_for_user(gid, uid),
            "daily_messages": self.daily_message_count(gid, uid),
        }

    # -------------------- آمار جزئی و رتبه‌بندی --------------------
    def group_stats(self, gid):
        def count(sql, params=(str(gid),)):
            row = self.execute(sql, params).fetchone()
            return int(row["n"]) if row else 0
        return {
            "warnings": count("SELECT COUNT(*) n FROM warnings WHERE group_id=?"),
            "blocked": count("SELECT COUNT(*) n FROM blocked WHERE group_id=?"),
            "muted": len(self.muted_users(gid)),
            "locks": len(self.lock_list(gid)),
            "forbidden": count("SELECT COUNT(*) n FROM forbidden WHERE group_id=?"),
            "exempt": count("SELECT COUNT(*) n FROM exemptions WHERE group_id=?"),
            "notes": count("SELECT COUNT(*) n FROM group_notes WHERE group_id=?"),
            "custom_replies": count("SELECT COUNT(*) n FROM custom_replies WHERE group_id=?"),
            "reports": self.report_count(gid),
        }

    def rank_of_user(self, gid, uid):
        rows = self.execute(
            "SELECT user_id,score FROM scores WHERE group_id=? ORDER BY score DESC",
            (str(gid),)
        ).fetchall()
        for index, row in enumerate(rows, 1):
            if row["user_id"] == str(uid):
                return index, int(row["score"])
        return None, 0

    def reset_scores(self, gid):
        self.execute("DELETE FROM scores WHERE group_id=?", (str(gid),))

    def reset_warnings(self, gid):
        self.execute("DELETE FROM warnings WHERE group_id=?", (str(gid),))

    def reset_forbidden_words(self, gid):
        self.execute("DELETE FROM forbidden WHERE group_id=?", (str(gid),))

    def reset_features(self, gid):
        self.execute("DELETE FROM features WHERE group_id=?", (str(gid),))

    # -------------------- ابزارهای پاکسازی و سلامت --------------------
    def cleanup_expired_state(self):
        now = int(time.time())
        self.execute("DELETE FROM muted WHERE until_time>0 AND until_time<=?", (now,))
        self.execute("DELETE FROM locks WHERE until_time>0 AND until_time<=?", (now,))
        self.execute("DELETE FROM subscriptions WHERE expires_at>0 AND expires_at<=?", (now,))
        self.prune_message_counters()

    def expired_subscriptions(self, limit=100):
        now = int(time.time())
        return self.execute(
            "SELECT user_id,expires_at FROM subscriptions "
            "WHERE expires_at<=? ORDER BY expires_at LIMIT ?",
            (now, int(limit))
        ).fetchall()

    def subscription_days_left(self, uid):
        expiry = self.subscription_expiry(uid)
        if expiry <= int(time.time()):
            return 0
        return max(0, (expiry - int(time.time()) + 86399) // 86400)

    def delete_code(self, code):
        self.execute("DELETE FROM codes WHERE code=?", (str(code),))

    def code_info(self, code):
        return self.execute(
            "SELECT code,days,uses,used FROM codes WHERE code=?", (str(code),)
        ).fetchone()

    def list_codes(self):
        return self.execute(
            "SELECT code,days,uses,used FROM codes ORDER BY code"
        ).fetchall()

    # -------------------- محدودیت استفاده روزانه --------------------
    def ai_usage_status(self, uid):
        row = self.execute(
            "SELECT used,reset_at FROM ai_usage WHERE user_id=?", (str(uid),)
        ).fetchone()
        if not row:
            return {"used": 0, "reset_at": 0}
        if int(row["reset_at"]) <= int(time.time()):
            return {"used": 0, "reset_at": 0}
        return {"used": int(row["used"]), "reset_at": int(row["reset_at"])}

    def reset_ai_usage(self, uid=None):
        if uid is None:
            self.execute("DELETE FROM ai_usage")
        else:
            self.execute("DELETE FROM ai_usage WHERE user_id=?", (str(uid),))

    # -------------------- پشتیبان‌گیری منطقی --------------------
    def export_users(self, active_only=False):
        query = "SELECT user_id,active,joined_at FROM users"
        if active_only:
            query += " WHERE active=1"
        query += " ORDER BY joined_at"
        return [dict(row) for row in self.execute(query).fetchall()]

    def export_groups(self):
        return [dict(row) for row in self.execute(
            "SELECT group_id,title,joined_at FROM groups ORDER BY joined_at"
        ).fetchall()]

    def export_managers(self):
        managers = [dict(row) for row in self.execute(
            "SELECT user_id,role FROM managers ORDER BY user_id"
        ).fetchall()]
        special = [{"user_id": row["user_id"], "role": "special"}
                   for row in self.execute(
                       "SELECT user_id FROM special_users ORDER BY user_id"
                   ).fetchall()]
        return managers + special

    def import_basic_snapshot(self, snapshot):
        """بازیابی حداقلی کاربران، گروه‌ها و نقش‌ها از ساختار export شده."""
        if not isinstance(snapshot, dict):
            raise ValueError("ساختار پشتیبان باید دیکشنری باشد.")
        with self.lock:
            for user in snapshot.get("users", []):
                self.conn.execute(
                    "INSERT OR IGNORE INTO users(user_id,active,joined_at) VALUES(?,?,?)",
                    (str(user["user_id"]), int(user.get("active", 0)),
                     int(user.get("joined_at", time.time())))
                )
            for group in snapshot.get("groups", []):
                self.conn.execute(
                    "INSERT OR REPLACE INTO groups(group_id,title,joined_at) VALUES(?,?,?)",
                    (str(group["group_id"]), str(group.get("title", "")),
                     int(group.get("joined_at", time.time())))
                )
            for manager in snapshot.get("managers", []):
                if manager.get("role") == "special":
                    self.conn.execute(
                        "INSERT OR IGNORE INTO special_users(user_id) VALUES(?)",
                        (str(manager["user_id"]),)
                    )
                else:
                    self.conn.execute(
                        "INSERT OR REPLACE INTO managers(user_id,role) VALUES(?,?)",
                        (str(manager["user_id"]), str(manager.get("role", "manager")))
                    )
            self.conn.commit()

    def add_subscription(self, uid, days):
        expires = int(time.time()) + int(days) * 86400
        self.execute("INSERT OR REPLACE INTO subscriptions VALUES(?,?)", (str(uid), expires))
        return expires

    def subscription_active(self, uid):
        row = self.execute(
            "SELECT expires_at FROM subscriptions WHERE user_id=?", (str(uid),)
        ).fetchone()
        return bool(row and row["expires_at"] > int(time.time()))

    def subscription_expiry(self, uid):
        row = self.execute(
            "SELECT expires_at FROM subscriptions WHERE user_id=?", (str(uid),)
        ).fetchone()
        return int(row["expires_at"]) if row else 0

    def add_code(self, code, days, uses=1):
        self.execute(
            "INSERT OR REPLACE INTO codes(code,days,uses,used) VALUES(?,?,?,0)",
            (str(code), int(days), int(uses))
        )

    def redeem_code(self, code, uid):
        code = str(code).strip()
        with self.lock:
            row = self.conn.execute(
                "SELECT days,uses,used FROM codes WHERE code=?", (code,)
            ).fetchone()
            if not row or row["used"] >= row["uses"]:
                return False
            expires = int(time.time()) + int(row["days"]) * 86400
            self.conn.execute(
                "INSERT OR REPLACE INTO subscriptions VALUES(?,?)", (str(uid), expires)
            )
            self.conn.execute("UPDATE codes SET used=used+1 WHERE code=?", (code,))
            self.conn.commit()
            return True

    def increment_ai_usage(self, uid, daily_limit=0):
        now = int(time.time())
        with self.lock:
            row = self.conn.execute("SELECT used,reset_at FROM ai_usage WHERE user_id=?", (str(uid),)).fetchone()
            if not row or row["reset_at"] <= now:
                self.conn.execute(
                    "INSERT OR REPLACE INTO ai_usage VALUES(?,?,?)", (str(uid), 1, now + 86400)
                )
                self.conn.commit()
                return True
            if daily_limit and row["used"] >= daily_limit:
                return False
            self.conn.execute("UPDATE ai_usage SET used=used+1 WHERE user_id=?", (str(uid),))
            self.conn.commit()
            return True
