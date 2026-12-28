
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
            PRIMARY KEY(chat_id, key)
        );

        CREATE TABLE IF NOT EXISTS warnings (
            chat_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            amount INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(chat_id, user_id)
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
        """

        with self.conn:
            self.conn.executescript(tables)

        defaults = {
            "bot_status": "on",
            "anti_link": "off",
            "anti_spam": "off",
            "speaker": "off",
            "broadcast_enabled": "on",
        }

        for key, value in defaults.items():
            if self.get(key) is None:
                self.set(key, value)

    def get(self, key, default=None):
        with self.lock:
            row = self.conn.execute(
                "SELECT value FROM settings WHERE key=?",
                (str(key),)
            ).fetchone()
            return row["value"] if row else default

    def set(self, key, value):
        with self.lock, self.conn:
            self.conn.execute("""
                INSERT INTO settings(key,value)
                VALUES(?,?)
                ON CONFLICT(key)
                DO UPDATE SET value=excluded.value
            """, (str(key), str(value)))

    def add_user(self, user_id):
        with self.lock, self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO users VALUES(?,?)",
                (str(user_id), int(time.time()))
            )

    def add_group(self, chat_id, title=""):
        now = int(time.time())
        with self.lock, self.conn:
            self.conn.execute("""
                INSERT INTO groups(chat_id,title,created,last_seen)
                VALUES(?,?,?,?)
                ON CONFLICT(chat_id) DO UPDATE SET
                title=CASE WHEN excluded.title!=''
                    THEN excluded.title ELSE groups.title END,
                last_seen=excluded.last_seen
            """, (str(chat_id), str(title or ""), now, now))

    def remove_group(self, chat_id):
        with self.lock, self.conn:
            cur = self.conn.execute(
                "DELETE FROM groups WHERE chat_id=?",
                (str(chat_id),)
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
            u = self.conn.execute(
                "SELECT COUNT(*) FROM users"
            ).fetchone()[0]
            g = self.conn.execute(
                "SELECT COUNT(*) FROM groups"
            ).fetchone()[0]
            return int(u), int(g)

    def add_admin(self, user_id):
        with self.lock, self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO admins VALUES(?,?)",
                (str(user_id).strip(), int(time.time()))
            )

    def remove_admin(self, user_id):
        with self.lock, self.conn:
            cur = self.conn.execute(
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
        with self.lock, self.conn:
            self.conn.execute("""
                INSERT INTO group_settings(chat_id,key,value)
                VALUES(?,?,?)
                ON CONFLICT(chat_id,key)
                DO UPDATE SET value=excluded.value
            """, (str(chat_id), str(key), str(value)))

    def warn(self, chat_id, user_id):
        with self.lock, self.conn:
            self.conn.execute("""
                INSERT INTO warnings(chat_id,user_id,amount)
                VALUES(?,?,1)
                ON CONFLICT(chat_id,user_id)
                DO UPDATE SET amount=amount+1
            """, (str(chat_id), str(user_id)))
            row = self.conn.execute("""
                SELECT amount FROM warnings
                WHERE chat_id=? AND user_id=?
            """, (str(chat_id), str(user_id))).fetchone()
            return int(row["amount"])

    def clear_warnings(self, chat_id, user_id):
        with self.lock, self.conn:
            self.conn.execute(
                "DELETE FROM warnings WHERE chat_id=? AND user_id=?",
                (str(chat_id), str(user_id))
            )

    def add_required_chat(self, chat_id, title="", link=""):
        with self.lock, self.conn:
            self.conn.execute("""
                INSERT INTO required_chats(chat_id,title,link)
                VALUES(?,?,?)
                ON CONFLICT(chat_id) DO UPDATE SET
                title=excluded.title, link=excluded.link
            """, (str(chat_id), str(title), str(link)))

    def remove_required_chat(self, chat_id):
        with self.lock, self.conn:
            self.conn.execute(
                "DELETE FROM required_chats WHERE chat_id=?",
                (str(chat_id),)
            )

    def required_chats(self):
        with self.lock:
            return self.conn.execute(
                "SELECT * FROM required_chats"
            ).fetchall()

    def add_blocked_word(self, word):
        with self.lock, self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO blocked_words VALUES(?)",
                (str(word).lower(),)
            )

    def remove_blocked_word(self, word):
        with self.lock, self.conn:
            self.conn.execute(
                "DELETE FROM blocked_words WHERE word=?",
                (str(word).lower(),)
            )

    def blocked_words(self):
        with self.lock:
            return [
                r["word"] for r in self.conn.execute(
                    "SELECT word FROM blocked_words"
                ).fetchall()
            ]

    def set_welcome(self, chat_id, message):
        with self.lock, self.conn:
            self.conn.execute("""
                INSERT INTO welcome_messages(chat_id,message)
                VALUES(?,?)
                ON CONFLICT(chat_id)
                DO UPDATE SET message=excluded.message
            """, (str(chat_id), str(message)))

    def get_welcome(self, chat_id):
        with self.lock:
            row = self.conn.execute(
                "SELECT message FROM welcome_messages WHERE chat_id=?",
                (str(chat_id),)
            ).fetchone()
            return row["message"] if row else None

    def close(self):
        with self.lock:
            self.conn.close()
