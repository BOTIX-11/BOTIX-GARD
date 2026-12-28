
import sqlite3
import threading
import time
import secrets
import string
from pathlib import Path


DB_PATH = Path(__file__).resolve().with_name("botix.db")


class BotixDB:
    def __init__(self, path=None):
        self.path = Path(path) if path else DB_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()

        self.conn = sqlite3.connect(
            str(self.path),
            timeout=30,
            check_same_thread=False
        )
        self.conn.row_factory = sqlite3.Row

        with self.lock:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA busy_timeout=30000")
            self.conn.execute("PRAGMA foreign_keys=ON")
            self._setup()

    def _setup(self):
        tables = """
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            created INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS groups (
            chat_id TEXT PRIMARY KEY,
            title TEXT NOT NULL DEFAULT '',
            created INTEGER NOT NULL,
            last_seen INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS admins (
            user_id TEXT PRIMARY KEY,
            created INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS group_settings (
            chat_id TEXT NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            PRIMARY KEY(chat_id,key)
        );

        CREATE TABLE IF NOT EXISTS warnings (
            chat_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            amount INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(chat_id,user_id)
        );

        CREATE TABLE IF NOT EXISTS required_chats (
            chat_id TEXT PRIMARY KEY,
            title TEXT NOT NULL DEFAULT '',
            link TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS blocked_words (
            word TEXT PRIMARY KEY
        );

        CREATE TABLE IF NOT EXISTS welcome_messages (
            chat_id TEXT PRIMARY KEY,
            message TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS group_managers (
            chat_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            created INTEGER NOT NULL,
            PRIMARY KEY(chat_id,user_id)
        );

        CREATE TABLE IF NOT EXISTS group_permissions (
            chat_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            permission TEXT NOT NULL,
            allowed INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(chat_id,user_id,permission)
        );

        CREATE TABLE IF NOT EXISTS restrictions (
            chat_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            expires INTEGER NOT NULL DEFAULT 0,
            created INTEGER NOT NULL,
            PRIMARY KEY(chat_id,user_id,kind)
        );

        CREATE TABLE IF NOT EXISTS subscriptions (
            user_id TEXT PRIMARY KEY,
            expires INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS subscription_codes (
            code TEXT PRIMARY KEY,
            duration INTEGER NOT NULL,
            uses_left INTEGER NOT NULL DEFAULT 1,
            created INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS support_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            message TEXT NOT NULL,
            created INTEGER NOT NULL,
            answered INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS custom_commands (
            command TEXT PRIMARY KEY,
            response TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS games (
            chat_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            score INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(chat_id,user_id)
        );

        CREATE TABLE IF NOT EXISTS deleted_message_stats (
            chat_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            amount INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(chat_id,user_id)
        );

        CREATE TABLE IF NOT EXISTS blocked_users (
            user_id TEXT PRIMARY KEY,
            reason TEXT NOT NULL DEFAULT '',
            created INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS user_roles (
            user_id TEXT NOT NULL,
            role TEXT NOT NULL,
            created INTEGER NOT NULL,
            PRIMARY KEY(user_id,role)
        );

        CREATE TABLE IF NOT EXISTS user_lists (
            user_id TEXT NOT NULL,
            list_name TEXT NOT NULL,
            created INTEGER NOT NULL,
            PRIMARY KEY(user_id,list_name)
        );

        CREATE TABLE IF NOT EXISTS filtered_words (
            word TEXT PRIMARY KEY,
            created INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS ai_usage (
            user_id TEXT NOT NULL,
            period TEXT NOT NULL,
            text_count INTEGER NOT NULL DEFAULT 0,
            image_count INTEGER NOT NULL DEFAULT 0,
            updated INTEGER NOT NULL,
            PRIMARY KEY(user_id,period)
        );

        CREATE TABLE IF NOT EXISTS font_usage (
            user_id TEXT NOT NULL,
            period TEXT NOT NULL,
            amount INTEGER NOT NULL DEFAULT 0,
            updated INTEGER NOT NULL,
            PRIMARY KEY(user_id,period)
        );

        CREATE TABLE IF NOT EXISTS user_fonts (
            user_id TEXT PRIMARY KEY,
            font_name TEXT NOT NULL DEFAULT 'default'
        );

        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            reporter_id TEXT NOT NULL,
            reason TEXT NOT NULL,
            created INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
        );

        CREATE TABLE IF NOT EXISTS broadcast_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            target_type TEXT NOT NULL,
            target_id TEXT NOT NULL,
            status TEXT NOT NULL,
            created INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS challenges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1,
            created INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS challenge_scores (
            challenge_id INTEGER NOT NULL,
            user_id TEXT NOT NULL,
            score INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(challenge_id,user_id)
        );

        CREATE TABLE IF NOT EXISTS activity_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            action TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '',
            created INTEGER NOT NULL
        );
        """

        with self.lock:
            self.conn.executescript(tables)

        defaults = {
            "bot_status": "on",
            "anti_link": "off",
            "anti_spam": "off",
            "speaker": "off",
            "broadcast_enabled": "on",
            "subscription_mode": "free",

            "ai_enabled": "off",
            "ai_subscription_mode": "premium",
            "ai_free_text_limit": "10",
            "ai_free_image_limit": "1",
            "ai_premium_text_limit": "100",
            "ai_premium_image_limit": "15",
            "ai_period": "daily",

            "font_free_limit": "5",
            "font_premium_limit": "100",
            "font_period": "daily",

            "welcome_enabled": "on",
            "forced_membership": "off"
        }

        for key, value in defaults.items():
            if self.get(key) is None:
                self.set(key, value)

    # ---------------- BASIC DATABASE ----------------

    def execute(self, sql, args=()):
        with self.lock:
            with self.conn:
                return self.conn.execute(sql, args)

    def get(self, key, default=None):
        with self.lock:
            row = self.conn.execute(
                "SELECT value FROM settings WHERE key=?",
                (str(key),)
            ).fetchone()
            return row["value"] if row else default

    def set(self, key, value):
        self.execute("""
            INSERT INTO settings(key,value)
            VALUES(?,?)
            ON CONFLICT(key)
            DO UPDATE SET value=excluded.value
        """, (str(key), str(value)))

    def close(self):
        with self.lock:
            self.conn.close()

    # ---------------- USERS ----------------

    def add_user(self, user_id):
        self.execute(
            "INSERT OR IGNORE INTO users VALUES(?,?)",
            (str(user_id), int(time.time()))
        )

    def users(self):
        with self.lock:
            return self.conn.execute(
                "SELECT * FROM users ORDER BY created"
            ).fetchall()

    def counts(self):
        with self.lock:
            users = self.conn.execute(
                "SELECT COUNT(*) FROM users"
            ).fetchone()[0]

            groups = self.conn.execute(
                "SELECT COUNT(*) FROM groups"
            ).fetchone()[0]

            return int(users), int(groups)

    def block_user(self, user_id, reason=""):
        self.execute("""
            INSERT INTO blocked_users(user_id,reason,created)
            VALUES(?,?,?)
            ON CONFLICT(user_id)
            DO UPDATE SET reason=excluded.reason
        """, (str(user_id), str(reason), int(time.time())))

    def unblock_user(self, user_id):
        cur = self.execute(
            "DELETE FROM blocked_users WHERE user_id=?",
            (str(user_id),)
        )
        return cur.rowcount > 0

    def is_blocked(self, user_id):
        with self.lock:
            return self.conn.execute(
                "SELECT 1 FROM blocked_users WHERE user_id=?",
                (str(user_id),)
            ).fetchone() is not None

    def blocked_users(self):
        with self.lock:
            return self.conn.execute(
                "SELECT * FROM blocked_users ORDER BY created DESC"
            ).fetchall()

    # ---------------- USER ROLES ----------------

    def set_role(self, user_id, role):
        self.execute("""
            INSERT OR IGNORE INTO user_roles
            VALUES(?,?,?)
        """, (str(user_id), str(role), int(time.time())))

    def remove_role(self, user_id, role):
        cur = self.execute("""
            DELETE FROM user_roles
            WHERE user_id=? AND role=?
        """, (str(user_id), str(role)))
        return cur.rowcount > 0

    def has_role(self, user_id, role):
        with self.lock:
            return self.conn.execute("""
                SELECT 1 FROM user_roles
                WHERE user_id=? AND role=?
            """, (str(user_id), str(role))).fetchone() is not None

    def roles(self, user_id):
        with self.lock:
            return self.conn.execute("""
                SELECT role FROM user_roles
                WHERE user_id=?
            """, (str(user_id),)).fetchall()

    def role_list(self, role):
        with self.lock:
            return self.conn.execute("""
                SELECT user_id FROM user_roles
                WHERE role=?
            """, (str(role),)).fetchall()

    # ---------------- USER LISTS ----------------

    def add_to_list(self, user_id, list_name):
        self.execute("""
            INSERT OR IGNORE INTO user_lists
            VALUES(?,?,?)
        """, (str(user_id), str(list_name), int(time.time())))

    def remove_from_list(self, user_id, list_name):
        cur = self.execute("""
            DELETE FROM user_lists
            WHERE user_id=? AND list_name=?
        """, (str(user_id), str(list_name)))
        return cur.rowcount > 0

    def in_list(self, user_id, list_name):
        with self.lock:
            return self.conn.execute("""
                SELECT 1 FROM user_lists
                WHERE user_id=? AND list_name=?
            """, (str(user_id), str(list_name))).fetchone() is not None

    def get_list(self, list_name):
        with self.lock:
            return self.conn.execute("""
                SELECT user_id FROM user_lists
                WHERE list_name=?
                ORDER BY created
            """, (str(list_name),)).fetchall()

    # ---------------- ADMINS ----------------

    def add_admin(self, user_id):
        self.execute(
            "INSERT OR IGNORE INTO admins VALUES(?,?)",
            (str(user_id).strip(), int(time.time()))
        )

    def remove_admin(self, user_id):
        cur = self.execute(
            "DELETE FROM admins WHERE user_id=?",
            (str(user_id).strip(),)
        )
        return cur.rowcount > 0

    def is_admin(self, user_id):
        with self.lock:
            return self.conn.execute(
                "SELECT 1 FROM admins WHERE user_id=?",
                (str(user_id),)
            ).fetchone() is not None

    def admin_list(self):
        with self.lock:
            return self.conn.execute(
                "SELECT * FROM admins ORDER BY created"
            ).fetchall()

    # ---------------- GROUPS ----------------

    def add_group(self, chat_id, title=""):
        now = int(time.time())
        self.execute("""
            INSERT INTO groups(chat_id,title,created,last_seen)
            VALUES(?,?,?,?)
            ON CONFLICT(chat_id) DO UPDATE SET
            title=CASE WHEN excluded.title!=''
            THEN excluded.title ELSE groups.title END,
            last_seen=excluded.last_seen
        """, (str(chat_id), str(title or ""), now, now))

    def remove_group(self, chat_id):
        chat_id = str(chat_id)

        tables = [
            "group_settings",
            "warnings",
            "welcome_messages",
            "group_managers",
            "group_permissions",
            "restrictions",
            "games",
            "deleted_message_stats"
        ]

        with self.lock:
            with self.conn:
                for table in tables:
                    self.conn.execute(
                        f"DELETE FROM {table} WHERE chat_id=?",
                        (chat_id,)
                    )

                cur = self.conn.execute(
                    "DELETE FROM groups WHERE chat_id=?",
                    (chat_id,)
                )

        return cur.rowcount > 0

    def groups(self):
        with self.lock:
            return self.conn.execute(
                "SELECT * FROM groups ORDER BY created"
            ).fetchall()

    def group_get(self, chat_id, key, default="off"):
        with self.lock:
            row = self.conn.execute("""
                SELECT value FROM group_settings
                WHERE chat_id=? AND key=?
            """, (str(chat_id), str(key))).fetchone()

            return row["value"] if row else default

    def group_set(self, chat_id, key, value):
        self.execute("""
            INSERT INTO group_settings(chat_id,key,value)
            VALUES(?,?,?)
            ON CONFLICT(chat_id,key)
            DO UPDATE SET value=excluded.value
        """, (str(chat_id), str(key), str(value)))

    # ---------------- WARNINGS ----------------

    def warn(self, chat_id, user_id):
        self.execute("""
            INSERT INTO warnings(chat_id,user_id,amount)
            VALUES(?,?,1)
            ON CONFLICT(chat_id,user_id)
            DO UPDATE SET amount=amount+1
        """, (str(chat_id), str(user_id)))

        return self.get_warnings(chat_id, user_id)

    def get_warnings(self, chat_id, user_id):
        with self.lock:
            row = self.conn.execute("""
                SELECT amount FROM warnings
                WHERE chat_id=? AND user_id=?
            """, (str(chat_id), str(user_id))).fetchone()

            return int(row["amount"]) if row else 0

    def clear_warnings(self, chat_id, user_id):
        self.execute("""
            DELETE FROM warnings
            WHERE chat_id=? AND user_id=?
        """, (str(chat_id), str(user_id)))

    # ---------------- FORCED MEMBERSHIP ----------------

    def add_required_chat(self, chat_id, title="", link=""):
        self.execute("""
            INSERT INTO required_chats(chat_id,title,link)
            VALUES(?,?,?)
            ON CONFLICT(chat_id)
            DO UPDATE SET title=excluded.title,link=excluded.link
        """, (str(chat_id), str(title), str(link)))

    def remove_required_chat(self, chat_id):
        self.execute(
            "DELETE FROM required_chats WHERE chat_id=?",
            (str(chat_id),)
        )

    def required_chats(self):
        with self.lock:
            return self.conn.execute(
                "SELECT * FROM required_chats"
            ).fetchall()

    # ---------------- WORD FILTERS ----------------

    def add_blocked_word(self, word):
        word = str(word).strip().lower()
        if not word:
            return False
        self.execute(
            "INSERT OR IGNORE INTO blocked_words VALUES(?)",
            (word,)
        )
        return True

    def remove_blocked_word(self, word):
        cur = self.execute(
            "DELETE FROM blocked_words WHERE word=?",
            (str(word).strip().lower(),)
        )
        return cur.rowcount > 0

    def blocked_words(self):
        with self.lock:
            return [
                row["word"]
                for row in self.conn.execute(
                    "SELECT word FROM blocked_words"
                ).fetchall()
            ]

    def add_filtered_word(self, word):
        word = str(word).strip().lower()
        if not word:
            return False
        self.execute("""
            INSERT OR IGNORE INTO filtered_words VALUES(?,?)
        """, (word, int(time.time())))
        return True

    def remove_filtered_word(self, word):
        cur = self.execute(
            "DELETE FROM filtered_words WHERE word=?",
            (str(word).strip().lower(),)
        )
        return cur.rowcount > 0

    def filtered_words(self):
        with self.lock:
            return self.conn.execute(
                "SELECT * FROM filtered_words ORDER BY created"
            ).fetchall()

    # ---------------- WELCOME ----------------

    def set_welcome(self, chat_id, message):
        self.execute("""
            INSERT INTO welcome_messages(chat_id,message)
            VALUES(?,?)
            ON CONFLICT(chat_id)
            DO UPDATE SET message=excluded.message
        """, (str(chat_id), str(message)))

    def get_welcome(self, chat_id):
        with self.lock:
            row = self.conn.execute("""
                SELECT message FROM welcome_messages
                WHERE chat_id=?
            """, (str(chat_id),)).fetchone()

            return row["message"] if row else None

    # ---------------- GROUP MANAGERS ----------------

    def set_group_manager(self, chat_id, user_id):
        self.execute("""
            INSERT OR IGNORE INTO group_managers
            VALUES(?,?,?)
        """, (str(chat_id), str(user_id), int(time.time())))

    def is_group_manager(self, chat_id, user_id):
        with self.lock:
            return self.conn.execute("""
                SELECT 1 FROM group_managers
                WHERE chat_id=? AND user_id=?
            """, (str(chat_id), str(user_id))).fetchone() is not None

    def group_managers(self, chat_id):
        with self.lock:
            return self.conn.execute("""
                SELECT user_id FROM group_managers
                WHERE chat_id=?
            """, (str(chat_id),)).fetchall()

    def remove_group_manager(self, chat_id, user_id):
        cur = self.execute("""
            DELETE FROM group_managers
            WHERE chat_id=? AND user_id=?
        """, (str(chat_id), str(user_id)))
        return cur.rowcount > 0

    # ---------------- PERMISSIONS ----------------

    def set_permission(self, chat_id, user_id, permission, allowed=True):
        self.execute("""
            INSERT INTO group_permissions
            (chat_id,user_id,permission,allowed)
            VALUES(?,?,?,?)
            ON CONFLICT(chat_id,user_id,permission)
            DO UPDATE SET allowed=excluded.allowed
        """, (str(chat_id), str(user_id), str(permission), int(bool(allowed))))

    def has_permission(self, chat_id, user_id, permission):
        with self.lock:
            row = self.conn.execute("""
                SELECT allowed FROM group_permissions
                WHERE chat_id=? AND user_id=? AND permission=?
            """, (str(chat_id), str(user_id), str(permission))).fetchone()

            return bool(row["allowed"]) if row else False

    # ---------------- RESTRICTIONS ----------------

    def set_restriction(self, chat_id, user_id, kind, seconds=0):
        now = int(time.time())
        seconds = max(0, int(seconds))
        expires = now + seconds if seconds else 0

        self.execute("""
            INSERT INTO restrictions
            VALUES(?,?,?,?,?)
            ON CONFLICT(chat_id,user_id,kind)
            DO UPDATE SET expires=excluded.expires,created=excluded.created
        """, (str(chat_id), str(user_id), str(kind), expires, now))

    def remove_restriction(self, chat_id, user_id, kind):
        self.execute("""
            DELETE FROM restrictions
            WHERE chat_id=? AND user_id=? AND kind=?
        """, (str(chat_id), str(user_id), str(kind)))

    def restrictions(self, chat_id, kind=None):
        with self.lock:
            if kind:
                return self.conn.execute("""
                    SELECT * FROM restrictions
                    WHERE chat_id=? AND kind=?
                """, (str(chat_id), str(kind))).fetchall()

            return self.conn.execute("""
                SELECT * FROM restrictions WHERE chat_id=?
            """, (str(chat_id),)).fetchall()

    def active_restrictions(self, chat_id):
        now = int(time.time())
        with self.lock:
            return self.conn.execute("""
                SELECT * FROM restrictions
                WHERE chat_id=? AND (expires=0 OR expires>?)
            """, (str(chat_id), now)).fetchall()

    def expired_restrictions(self):
        now = int(time.time())
        with self.lock:
            return self.conn.execute("""
                SELECT * FROM restrictions
                WHERE expires>0 AND expires<=?
            """, (now,)).fetchall()

    def clean_expired_restrictions(self):
        cur = self.execute("""
            DELETE FROM restrictions
            WHERE expires>0 AND expires<=?
        """, (int(time.time()),))
        return cur.rowcount

    # ---------------- SUBSCRIPTIONS ----------------

    def create_code(self, code, duration_seconds, uses=1):
        code = str(code).strip()
        duration_seconds = int(duration_seconds)
        uses = int(uses)

        if not code or duration_seconds <= 0 or uses <= 0:
            raise ValueError("Invalid subscription code settings")

        self.execute("""
            INSERT INTO subscription_codes
            (code,duration,uses_left,created)
            VALUES(?,?,?,?)
            ON CONFLICT(code) DO UPDATE SET
            duration=excluded.duration,
            uses_left=excluded.uses_left
        """, (code, duration_seconds, uses, int(time.time())))

    def generate_code(self, duration_seconds, uses=1, length=12):
        alphabet = string.ascii_uppercase + string.digits

        while True:
            code = "".join(
                secrets.choice(alphabet) for _ in range(int(length))
            )
            with self.lock:
                exists = self.conn.execute(
                    "SELECT 1 FROM subscription_codes WHERE code=?",
                    (code,)
                ).fetchone()

            if not exists:
                self.create_code(code, duration_seconds, uses)
                return code

    def activate_code(self, code, user_id):
        with self.lock:
            with self.conn:
                row = self.conn.execute("""
                    SELECT * FROM subscription_codes
                    WHERE code=?
                """, (str(code).strip(),)).fetchone()

                if not row or int(row["uses_left"]) <= 0:
                    return False

                now = int(time.time())

                old = self.conn.execute("""
                    SELECT expires FROM subscriptions
                    WHERE user_id=?
                """, (str(user_id),)).fetchone()

                start = max(now, int(old["expires"])) if old else now
                expires = start + int(row["duration"])

                self.conn.execute("""
                    INSERT INTO subscriptions VALUES(?,?)
                    ON CONFLICT(user_id)
                    DO UPDATE SET expires=excluded.expires
                """, (str(user_id), expires))

                self.conn.execute("""
                    UPDATE subscription_codes
                    SET uses_left=uses_left-1
                    WHERE code=? AND uses_left>0
                """, (str(code).strip(),))

                return expires

    def subscription_active(self, user_id):
        with self.lock:
            row = self.conn.execute("""
                SELECT expires FROM subscriptions WHERE user_id=?
            """, (str(user_id),)).fetchone()

            return bool(row and int(row["expires"]) > int(time.time()))

    def subscription_expiry(self, user_id):
        with self.lock:
            row = self.conn.execute("""
                SELECT expires FROM subscriptions WHERE user_id=?
            """, (str(user_id),)).fetchone()
            return int(row["expires"]) if row else 0

    def subscriptions(self):
        with self.lock:
            return self.conn.execute("""
                SELECT * FROM subscriptions ORDER BY expires DESC
            """).fetchall()

    # ---------------- AI QUOTAS ----------------

    def _period_key(self, period="daily"):
        now = time.localtime()

        if period == "weekly":
            year, week, _ = time.strftime("%G %V %u", now).split()
            return f"{year}-W{week}"

        if period == "monthly":
            return time.strftime("%Y-%m", now)

        return time.strftime("%Y-%m-%d", now)

    def ai_limits(self, user_id):
        premium = self.subscription_active(user_id)

        if premium:
            text_limit = int(self.get("ai_premium_text_limit", 100))
            image_limit = int(self.get("ai_premium_image_limit", 15))
        else:
            text_limit = int(self.get("ai_free_text_limit", 10))
            image_limit = int(self.get("ai_free_image_limit", 1))

        return {
            "premium": premium,
            "text_limit": text_limit,
            "image_limit": image_limit,
            "period": self.get("ai_period", "daily")
        }

    def ai_usage(self, user_id, period=None):
        period = self._period_key(
            period or self.get("ai_period", "daily")
        )

        with self.lock:
            row = self.conn.execute("""
                SELECT * FROM ai_usage
                WHERE user_id=? AND period=?
            """, (str(user_id), period)).fetchone()

            if not row:
                return {"text": 0, "image": 0}

            return {
                "text": int(row["text_count"]),
                "image": int(row["image_count"])
            }

    def consume_ai(self, user_id, kind="text"):
        if kind not in ("text", "image"):
            raise ValueError("kind must be text or image")

        limits = self.ai_limits(user_id)
        period = self._period_key(limits["period"])
        column = "text_count" if kind == "text" else "image_count"
        limit = limits["text_limit"] if kind == "text" else limits["image_limit"]

        if limit <= 0:
            return False

        with self.lock:
            with self.conn:
                row = self.conn.execute("""
                    SELECT * FROM ai_usage
                    WHERE user_id=? AND period=?
                """, (str(user_id), period)).fetchone()

                used = int(row[column]) if row else 0

                if used >= limit:
                    return False

                self.conn.execute("""
                    INSERT INTO ai_usage
                    (user_id,period,text_count,image_count,updated)
                    VALUES(?,?,?,?,?)
                    ON CONFLICT(user_id,period)
                    DO UPDATE SET
                    text_count=text_count+?,
                    image_count=image_count+?,
                    updated=excluded.updated
                """, (
                    str(user_id), period,
                    1 if kind == "text" else 0,
                    1 if kind == "image" else 0,
                    int(time.time()),
                    1 if kind == "text" else 0,
                    1 if kind == "image" else 0
                ))

                return True

    def ai_remaining(self, user_id):
        limits = self.ai_limits(user_id)
        usage = self.ai_usage(user_id, limits["period"])

        return {
            "text": max(0, limits["text_limit"] - usage["text"]),
            "image": max(0, limits["image_limit"] - usage["image"]),
            "text_used": usage["text"],
            "image_used": usage["image"],
            "text_limit": limits["text_limit"],
            "image_limit": limits["image_limit"]
        }

    def reset_ai_usage(self, user_id):
        cur = self.execute("""
            DELETE FROM ai_usage WHERE user_id=?
        """, (str(user_id),))
        return cur.rowcount

    # ---------------- FONTS ----------------

    def font_limit(self, user_id):
        if self.subscription_active(user_id):
            return int(self.get("font_premium_limit", 100))
        return int(self.get("font_free_limit", 5))

    def font_usage(self, user_id):
        period = self._period_key(self.get("font_period", "daily"))

        with self.lock:
            row = self.conn.execute("""
                SELECT amount FROM font_usage
                WHERE user_id=? AND period=?
            """, (str(user_id), period)).fetchone()

            return int(row["amount"]) if row else 0

    def consume_font(self, user_id):
        limit = self.font_limit(user_id)
        period = self._period_key(self.get("font_period", "daily"))

        if limit <= 0:
            return False

        with self.lock:
            with self.conn:
                row = self.conn.execute("""
                    SELECT amount FROM font_usage
                    WHERE user_id=? AND period=?
                """, (str(user_id), period)).fetchone()

                used = int(row["amount"]) if row else 0

                if used >= limit:
                    return False

                self.conn.execute("""
                    INSERT INTO font_usage(user_id,period,amount,updated)
                    VALUES(?,?,1,?)
                    ON CONFLICT(user_id,period)
                    DO UPDATE SET
                    amount=amount+1,
                    updated=excluded.updated
                """, (str(user_id), period, int(time.time())))

                return True

    def set_user_font(self, user_id, font_name):
        self.execute("""
            INSERT INTO user_fonts(user_id,font_name)
            VALUES(?,?)
            ON CONFLICT(user_id)
            DO UPDATE SET font_name=excluded.font_name
        """, (str(user_id), str(font_name)))

    def get_user_font(self, user_id):
        with self.lock:
            row = self.conn.execute("""
                SELECT font_name FROM user_fonts WHERE user_id=?
            """, (str(user_id),)).fetchone()

            return row["font_name"] if row else "default"

    # ---------------- SUPPORT ----------------

    def add_support(self, user_id, message):
        cur = self.execute("""
            INSERT INTO support_messages
            (user_id,message,created)
            VALUES(?,?,?)
        """, (str(user_id), str(message), int(time.time())))

        return cur.lastrowid

    def get_support(self, message_id):
        with self.lock:
            return self.conn.execute("""
                SELECT * FROM support_messages WHERE id=?
            """, (int(message_id),)).fetchone()

    def mark_support_answered(self, message_id):
        self.execute("""
            UPDATE support_messages SET answered=1 WHERE id=?
        """, (int(message_id),))

    def support_list(self, unanswered=False):
        with self.lock:
            if unanswered:
                return self.conn.execute("""
                    SELECT * FROM support_messages
                    WHERE answered=0 ORDER BY created
                """).fetchall()

            return self.conn.execute("""
                SELECT * FROM support_messages ORDER BY created DESC
            """).fetchall()

    # ---------------- CUSTOM COMMANDS ----------------

    def set_custom_command(self, command, response):
        self.execute("""
            INSERT INTO custom_commands VALUES(?,?)
            ON CONFLICT(command)
            DO UPDATE SET response=excluded.response
        """, (str(command), str(response)))

    def get_custom_command(self, command):
        with self.lock:
            row = self.conn.execute("""
                SELECT response FROM custom_commands WHERE command=?
            """, (str(command),)).fetchone()

            return row["response"] if row else None

    def delete_custom_command(self, command):
        self.execute("""
            DELETE FROM custom_commands WHERE command=?
        """, (str(command),))

    def custom_commands(self):
        with self.lock:
            return self.conn.execute(
                "SELECT * FROM custom_commands ORDER BY command"
            ).fetchall()

    # ---------------- GAMES ----------------

    def add_score(self, chat_id, user_id, amount=1):
        self.execute("""
            INSERT INTO games VALUES(?,?,?)
            ON CONFLICT(chat_id,user_id)
            DO UPDATE SET score=score+excluded.score
        """, (str(chat_id), str(user_id), int(amount)))

    def leaderboard(self, chat_id, limit=10):
        limit = max(1, min(100, int(limit)))

        with self.lock:
            return self.conn.execute("""
                SELECT user_id,score FROM games
                WHERE chat_id=? ORDER BY score DESC LIMIT ?
            """, (str(chat_id), limit)).fetchall()

    # ---------------- DELETED MESSAGE STATS ----------------

    def add_deleted_stat(self, chat_id, user_id, amount=1):
        self.execute("""
            INSERT INTO deleted_message_stats VALUES(?,?,?)
            ON CONFLICT(chat_id,user_id)
            DO UPDATE SET amount=amount+excluded.amount
        """, (str(chat_id), str(user_id), int(amount)))

    def deleted_stats(self, chat_id, user_id):
        with self.lock:
            row = self.conn.execute("""
                SELECT amount FROM deleted_message_stats
                WHERE chat_id=? AND user_id=?
            """, (str(chat_id), str(user_id))).fetchone()

            return int(row["amount"]) if row else 0

    # ---------------- REPORTS ----------------

    def add_report(self, chat_id, user_id, reporter_id, reason):
        cur = self.execute("""
            INSERT INTO reports
            (chat_id,user_id,reporter_id,reason,created)
            VALUES(?,?,?,?,?)
        """, (
            str(chat_id), str(user_id), str(reporter_id),
            str(reason), int(time.time())
        ))
        return cur.lastrowid

    def reports(self, status=None):
        with self.lock:
            if status:
                return self.conn.execute("""
                    SELECT * FROM reports
                    WHERE status=? ORDER BY created DESC
                """, (str(status),)).fetchall()

            return self.conn.execute("""
                SELECT * FROM reports ORDER BY created DESC
            """).fetchall()

    def update_report(self, report_id, status):
        self.execute("""
            UPDATE reports SET status=? WHERE id=?
        """, (str(status), int(report_id)))

    # ---------------- BROADCAST LOGS ----------------

    def add_broadcast_log(self, target_type, target_id, status):
        self.execute("""
            INSERT INTO broadcast_logs
            (target_type,target_id,status,created)
            VALUES(?,?,?,?)
        """, (
            str(target_type), str(target_id),
            str(status), int(time.time())
        ))

    # ---------------- ACTIVITY LOGS ----------------

    def log_activity(self, user_id, action, details=""):
        self.execute("""
            INSERT INTO activity_logs
            (user_id,action,details,created)
            VALUES(?,?,?,?)
        """, (
            str(user_id), str(action), str(details), int(time.time())
        ))

    def activity_logs(self, limit=100):
        limit = max(1, min(1000, int(limit)))

        with self.lock:
            return self.conn.execute("""
                SELECT * FROM activity_logs
                ORDER BY created DESC LIMIT ?
            """, (limit,)).fetchall()

    # ---------------- CHALLENGES ----------------

    def create_challenge(self, chat_id, title, description=""):
        cur = self.execute("""
            INSERT INTO challenges
            (chat_id,title,description,created)
            VALUES(?,?,?,?)
        """, (
            str(chat_id), str(title), str(description),
            int(time.time())
        ))
        return cur.lastrowid

    def challenge_score(self, challenge_id, user_id, amount=1):
        self.execute("""
            INSERT INTO challenge_scores
            VALUES(?,?,?)
            ON CONFLICT(challenge_id,user_id)
            DO UPDATE SET score=score+excluded.score
        """, (int(challenge_id), str(user_id), int(amount)))

    def challenge_leaderboard(self, challenge_id, limit=10):
        limit = max(1, min(100, int(limit)))

        with self.lock:
            return self.conn.execute("""
                SELECT user_id,score FROM challenge_scores
                WHERE challenge_id=?
                ORDER BY score DESC LIMIT ?
            """, (int(challenge_id), limit)).fetchall()
