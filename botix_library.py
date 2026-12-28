
import sqlite3
import threading
import time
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
        """

        with self.lock:
            self.conn.executescript(tables)

        defaults = {
            "bot_status": "on",
            "anti_link": "off",
            "anti_spam": "off",
            "speaker": "off",
            "broadcast_enabled": "on",
            "subscription_mode": "free"
        }

        for key, value in defaults.items():
            if self.get(key) is None:
                self.set(key, value)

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

    def add_user(self, user_id):
        self.execute(
            "INSERT OR IGNORE INTO users VALUES(?,?)",
            (str(user_id), int(time.time()))
        )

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

    def warn(self, chat_id, user_id):
        self.execute("""
            INSERT INTO warnings(chat_id,user_id,amount)
            VALUES(?,?,1)
            ON CONFLICT(chat_id,user_id)
            DO UPDATE SET amount=amount+1
        """, (str(chat_id), str(user_id)))

        with self.lock:
            row = self.conn.execute("""
                SELECT amount FROM warnings
                WHERE chat_id=? AND user_id=?
            """, (str(chat_id), str(user_id))).fetchone()

            return int(row["amount"])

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

    def add_required_chat(self, chat_id, title="", link=""):
        self.execute("""
            INSERT INTO required_chats(chat_id,title,link)
            VALUES(?,?,?)
            ON CONFLICT(chat_id)
            DO UPDATE SET
            title=excluded.title,
            link=excluded.link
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

    def add_blocked_word(self, word):
        self.execute(
            "INSERT OR IGNORE INTO blocked_words VALUES(?)",
            (str(word).strip().lower(),)
        )

    def remove_blocked_word(self, word):
        self.execute(
            "DELETE FROM blocked_words WHERE word=?",
            (str(word).strip().lower(),)
        )

    def blocked_words(self):
        with self.lock:
            return [
                row["word"]
                for row in self.conn.execute(
                    "SELECT word FROM blocked_words"
                ).fetchall()
            ]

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

    def set_group_manager(self, chat_id, user_id):
        self.execute("""
            INSERT OR IGNORE INTO group_managers
            VALUES(?,?,?)
        """, (
            str(chat_id),
            str(user_id),
            int(time.time())
        ))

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

    def set_permission(
        self, chat_id, user_id, permission, allowed=True
    ):
        self.execute("""
            INSERT INTO group_permissions
            (chat_id,user_id,permission,allowed)
            VALUES(?,?,?,?)
            ON CONFLICT(chat_id,user_id,permission)
            DO UPDATE SET allowed=excluded.allowed
        """, (
            str(chat_id),
            str(user_id),
            str(permission),
            int(bool(allowed))
        ))

    def has_permission(self, chat_id, user_id, permission):
        with self.lock:
            row = self.conn.execute("""
                SELECT allowed FROM group_permissions
                WHERE chat_id=? AND user_id=? AND permission=?
            """, (
                str(chat_id),
                str(user_id),
                str(permission)
            )).fetchone()

            return bool(row["allowed"]) if row else False

    def set_restriction(self, chat_id, user_id, kind, seconds=0):
        now = int(time.time())
        seconds = max(0, int(seconds))
        expires = now + seconds if seconds else 0

        self.execute("""
            INSERT INTO restrictions
            VALUES(?,?,?,?,?)
            ON CONFLICT(chat_id,user_id,kind)
            DO UPDATE SET
            expires=excluded.expires,
            created=excluded.created
        """, (
            str(chat_id),
            str(user_id),
            str(kind),
            expires,
            now
        ))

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
                SELECT * FROM restrictions
                WHERE chat_id=?
            """, (str(chat_id),)).fetchall()

    def active_restrictions(self, chat_id):
        now = int(time.time())

        with self.lock:
            return self.conn.execute("""
                SELECT * FROM restrictions
                WHERE chat_id=?
                AND (expires=0 OR expires>?)
            """, (str(chat_id), now)).fetchall()

    def expired_restrictions(self):
        now = int(time.time())

        with self.lock:
            return self.conn.execute("""
                SELECT * FROM restrictions
                WHERE expires>0 AND expires<=?
            """, (now,)).fetchall()

    def clean_expired_restrictions(self):
        now = int(time.time())

        cur = self.execute("""
            DELETE FROM restrictions
            WHERE expires>0 AND expires<=?
        """, (now,))

        return cur.rowcount

    def create_code(self, code, duration_seconds, uses=1):
        self.execute("""
            INSERT OR REPLACE INTO subscription_codes
            VALUES(?,?,?,?)
        """, (
            str(code),
            int(duration_seconds),
            int(uses),
            int(time.time())
        ))

    def activate_code(self, code, user_id):
        with self.lock:
            with self.conn:
                row = self.conn.execute("""
                    SELECT * FROM subscription_codes
                    WHERE code=?
                """, (str(code),)).fetchone()

                if not row or int(row["uses_left"]) <= 0:
                    return False

                now = int(time.time())

                old = self.conn.execute("""
                    SELECT expires FROM subscriptions
                    WHERE user_id=?
                """, (str(user_id),)).fetchone()

                start = max(
                    now,
                    int(old["expires"])
                ) if old else now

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
                """, (str(code),))

                return expires

    def subscription_active(self, user_id):
        with self.lock:
            row = self.conn.execute("""
                SELECT expires FROM subscriptions
                WHERE user_id=?
            """, (str(user_id),)).fetchone()

            return bool(
                row and int(row["expires"]) > int(time.time())
            )

    def add_support(self, user_id, message):
        cur = self.execute("""
            INSERT INTO support_messages
            (user_id,message,created)
            VALUES(?,?,?)
        """, (
            str(user_id),
            str(message),
            int(time.time())
        ))

        return cur.lastrowid

    def get_support(self, message_id):
        with self.lock:
            return self.conn.execute("""
                SELECT * FROM support_messages WHERE id=?
            """, (int(message_id),)).fetchone()

    def mark_support_answered(self, message_id):
        self.execute("""
            UPDATE support_messages
            SET answered=1 WHERE id=?
        """, (int(message_id),))

    def set_custom_command(self, command, response):
        self.execute("""
            INSERT INTO custom_commands VALUES(?,?)
            ON CONFLICT(command)
            DO UPDATE SET response=excluded.response
        """, (str(command), str(response)))

    def get_custom_command(self, command):
        with self.lock:
            row = self.conn.execute("""
                SELECT response FROM custom_commands
                WHERE command=?
            """, (str(command),)).fetchone()

            return row["response"] if row else None

    def delete_custom_command(self, command):
        self.execute("""
            DELETE FROM custom_commands WHERE command=?
        """, (str(command),))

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
                WHERE chat_id=?
                ORDER BY score DESC
                LIMIT ?
            """, (str(chat_id), limit)).fetchall()

    def add_deleted_stat(self, chat_id, user_id, amount=1):
        self.execute("""
            INSERT INTO deleted_message_stats
            VALUES(?,?,?)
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

    def close(self):
        with self.lock:
            self.conn.close()
