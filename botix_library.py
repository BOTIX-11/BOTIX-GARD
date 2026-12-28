
import sqlite3
import threading
import time
from pathlib import Path

DB_PATH = Path(__file__).resolve().with_name("botix.db")


class BotixDB:
    def __init__(self, path=None):
        self.path = Path(path or DB_PATH)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(
            str(self.path), check_same_thread=False
        )
        self.conn.row_factory = sqlite3.Row
        self.init()

    def execute(self, query, params=()):
        with self.lock:
            cur = self.conn.execute(query, params)
            self.conn.commit()
            return cur

    def init(self):
        with self.lock:
            self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS users(
                user_id TEXT PRIMARY KEY,
                active INTEGER DEFAULT 0,
                joined_at INTEGER
            );
            CREATE TABLE IF NOT EXISTS groups(
                group_id TEXT PRIMARY KEY,
                title TEXT DEFAULT '',
                joined_at INTEGER
            );
            CREATE TABLE IF NOT EXISTS managers(
                user_id TEXT PRIMARY KEY
            );
            CREATE TABLE IF NOT EXISTS special_users(
                user_id TEXT PRIMARY KEY
            );
            CREATE TABLE IF NOT EXISTS settings(
                key TEXT PRIMARY KEY,
                value TEXT
            );
            CREATE TABLE IF NOT EXISTS warnings(
                group_id TEXT,
                user_id TEXT,
                count INTEGER DEFAULT 0,
                PRIMARY KEY(group_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS blocked(
                group_id TEXT,
                user_id TEXT,
                PRIMARY KEY(group_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS bot_blocked(
                user_id TEXT PRIMARY KEY
            );
            CREATE TABLE IF NOT EXISTS muted(
                group_id TEXT,
                user_id TEXT,
                until_time INTEGER DEFAULT 0,
                PRIMARY KEY(group_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS locks(
                group_id TEXT,
                feature TEXT,
                until_time INTEGER DEFAULT 0,
                PRIMARY KEY(group_id,feature)
            );
            CREATE TABLE IF NOT EXISTS rules(
                group_id TEXT PRIMARY KEY,
                content TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS welcome(
                group_id TEXT PRIMARY KEY,
                enabled INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS forbidden(
                group_id TEXT,
                word TEXT,
                PRIMARY KEY(group_id,word)
            );
            CREATE TABLE IF NOT EXISTS scores(
                group_id TEXT,
                user_id TEXT,
                score INTEGER DEFAULT 0,
                PRIMARY KEY(group_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS forced_channels(
                channel_id TEXT PRIMARY KEY
            );
            CREATE TABLE IF NOT EXISTS speech(
                group_id TEXT PRIMARY KEY,
                mode TEXT DEFAULT 'خاموش'
            );
            CREATE TABLE IF NOT EXISTS features(
                group_id TEXT,
                feature TEXT,
                enabled INTEGER DEFAULT 0,
                PRIMARY KEY(group_id,feature)
            );
            CREATE TABLE IF NOT EXISTS exemptions(
                group_id TEXT,
                user_id TEXT,
                PRIMARY KEY(group_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS reports(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id TEXT,
                user_id TEXT,
                content TEXT,
                created_at INTEGER
            );
            CREATE TABLE IF NOT EXISTS subscriptions(
                user_id TEXT PRIMARY KEY,
                expires INTEGER DEFAULT 0,
                uses INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS codes(
                code TEXT PRIMARY KEY,
                expires INTEGER,
                uses INTEGER,
                max_uses INTEGER
            );
            CREATE TABLE IF NOT EXISTS ai_usage(
                user_id TEXT PRIMARY KEY,
                uses INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS admins(
                group_id TEXT,
                user_id TEXT,
                role TEXT,
                PRIMARY KEY(group_id,user_id)
            );
            """)
            self.conn.commit()

    def setting(self, key, default=""):
        r = self.execute(
            "SELECT value FROM settings WHERE key=?", (key,)
        ).fetchone()
        return r["value"] if r else default

    def set_setting(self, key, value):
        self.execute(
            "INSERT OR REPLACE INTO settings VALUES(?,?)",
            (key, str(value))
        )

    def add_user(self, uid):
        self.execute(
            "INSERT OR IGNORE INTO users VALUES(?,?,?)",
            (str(uid), 0, int(time.time()))
        )

    def add_group(self, gid, title=""):
        self.execute(
            "INSERT OR IGNORE INTO groups VALUES(?,?,?)",
            (str(gid), str(title), int(time.time()))
        )

    def users(self):
        return [r[0] for r in self.execute(
            "SELECT user_id FROM users WHERE active=1"
        ).fetchall()]

    def groups(self):
        return [r[0] for r in self.execute(
            "SELECT group_id FROM groups"
        ).fetchall()]

    def activate_user(self, uid):
        self.add_user(uid)
        self.execute(
            "UPDATE users SET active=1 WHERE user_id=?", (str(uid),)
        )

    def stats(self):
        u = self.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]
        g = self.execute(
            "SELECT COUNT(*) FROM groups"
        ).fetchone()[0]
        return u, g

    def add_manager(self, uid):
        self.execute(
            "INSERT OR IGNORE INTO managers VALUES(?)", (str(uid),)
        )

    def remove_manager(self, uid):
        self.execute("DELETE FROM managers WHERE user_id=?", (str(uid),))

    def is_manager(self, uid):
        return self.execute(
            "SELECT 1 FROM managers WHERE user_id=?", (str(uid),)
        ).fetchone() is not None

    def add_special(self, uid):
        self.execute(
            "INSERT OR IGNORE INTO special_users VALUES(?)", (str(uid),)
        )

    def remove_special(self, uid):
        self.execute(
            "DELETE FROM special_users WHERE user_id=?", (str(uid),)
        )

    def is_special(self, uid):
        return self.execute(
            "SELECT 1 FROM special_users WHERE user_id=?", (str(uid),)
        ).fetchone() is not None

    def bot_ban(self, uid):
        self.execute(
            "INSERT OR IGNORE INTO bot_blocked VALUES(?)", (str(uid),)
        )

    def bot_unban(self, uid):
        self.execute(
            "DELETE FROM bot_blocked WHERE user_id=?", (str(uid),)
        )

    def is_bot_banned(self, uid):
        return self.execute(
            "SELECT 1 FROM bot_blocked WHERE user_id=?", (str(uid),)
        ).fetchone() is not None

    def warn(self, gid, uid):
        self.execute("""
        INSERT INTO warnings VALUES(?,?,1)
        ON CONFLICT(group_id,user_id)
        DO UPDATE SET count=count+1
        """, (str(gid), str(uid)))
        return self.warning_count(gid, uid)

    def warning_count(self, gid, uid):
        r = self.execute(
            "SELECT count FROM warnings WHERE group_id=? AND user_id=?",
            (str(gid), str(uid))
        ).fetchone()
        return r[0] if r else 0

    def clear_warnings(self, gid, uid):
        self.execute(
            "DELETE FROM warnings WHERE group_id=? AND user_id=?",
            (str(gid), str(uid))
        )

    def block(self, gid, uid):
        self.execute(
            "INSERT OR IGNORE INTO blocked VALUES(?,?)",
            (str(gid), str(uid))
        )

    def unblock(self, gid, uid):
        self.execute(
            "DELETE FROM blocked WHERE group_id=? AND user_id=?",
            (str(gid), str(uid))
        )

    def is_blocked(self, gid, uid):
        return self.execute(
            "SELECT 1 FROM blocked WHERE group_id=? AND user_id=?",
            (str(gid), str(uid))
        ).fetchone() is not None

    def mute(self, gid, uid, seconds=0):
        until = int(time.time()) + int(seconds) if seconds else 0
        self.execute(
            "INSERT OR REPLACE INTO muted VALUES(?,?,?)",
            (str(gid), str(uid), until)
        )

    def unmute(self, gid, uid):
        self.execute(
            "DELETE FROM muted WHERE group_id=? AND user_id=?",
            (str(gid), str(uid))
        )

    def is_muted(self, gid, uid):
        r = self.execute(
            "SELECT until_time FROM muted WHERE group_id=? AND user_id=?",
            (str(gid), str(uid))
        ).fetchone()
        if not r:
            return False
        if r[0] and r[0] <= time.time():
            self.unmute(gid, uid)
            return False
        return True

    def muted_users(self, gid):
        return [r[0] for r in self.execute(
            "SELECT user_id FROM muted WHERE group_id=?", (str(gid),)
        ).fetchall()]

    def set_lock(self, gid, seconds=0, feature="همه"):
        until = int(time.time()) + int(seconds) if seconds else 0
        self.execute(
            "INSERT OR REPLACE INTO locks VALUES(?,?,?)",
            (str(gid), str(feature), until)
        )

    def unlock(self, gid, feature="همه"):
        self.execute(
            "DELETE FROM locks WHERE group_id=? AND feature=?",
            (str(gid), str(feature))
        )

    def is_locked(self, gid, feature="همه"):
        rows = self.execute(
            "SELECT feature,until_time FROM locks WHERE group_id=?",
            (str(gid),)
        ).fetchall()
        for r in rows:
            if r["feature"] not in (feature, "همه"):
                continue
            if r["until_time"] == 0 or r["until_time"] > time.time():
                return True
        return False

    def lock_list(self, gid):
        return [dict(r) for r in self.execute(
            "SELECT feature,until_time FROM locks WHERE group_id=?",
            (str(gid),)
        ).fetchall()]

    def set_rules(self, gid, content):
        self.execute(
            "INSERT OR REPLACE INTO rules VALUES(?,?)",
            (str(gid), str(content))
        )

    def get_rules(self, gid):
        r = self.execute(
            "SELECT content FROM rules WHERE group_id=?", (str(gid),)
        ).fetchone()
        return r[0] if r else "قوانینی ثبت نشده است."

    def set_welcome(self, gid, enabled):
        self.execute(
            "INSERT OR REPLACE INTO welcome VALUES(?,?)",
            (str(gid), int(bool(enabled)))
        )

    def welcome_enabled(self, gid):
        r = self.execute(
            "SELECT enabled FROM welcome WHERE group_id=?", (str(gid),)
        ).fetchone()
        return bool(r[0]) if r else True

    def add_forbidden(self, gid, word):
        self.execute(
            "INSERT OR IGNORE INTO forbidden VALUES(?,?)",
            (str(gid), str(word))
        )

    def remove_forbidden(self, gid, word):
        self.execute(
            "DELETE FROM forbidden WHERE group_id=? AND word=?",
            (str(gid), str(word))
        )

    def forbidden_words(self, gid):
        return [r[0] for r in self.execute(
            "SELECT word FROM forbidden WHERE group_id=?", (str(gid),)
        ).fetchall()]

    def add_score(self, gid, uid, amount=1):
        self.execute("""
        INSERT INTO scores VALUES(?,?,?)
        ON CONFLICT(group_id,user_id)
        DO UPDATE SET score=score+excluded.score
        """, (str(gid), str(uid), int(amount)))

    def top_scores(self, gid, limit=10):
        return self.execute(
            "SELECT user_id,score FROM scores WHERE group_id=? "
            "ORDER BY score DESC LIMIT ?",
            (str(gid), int(limit))
        ).fetchall()

    def set_speech(self, gid, mode):
        self.execute(
            "INSERT OR REPLACE INTO speech VALUES(?,?)",
            (str(gid), str(mode))
        )

    def get_speech(self, gid):
        r = self.execute(
            "SELECT mode FROM speech WHERE group_id=?", (str(gid),)
        ).fetchone()
        return r[0] if r else "خاموش"

    def set_feature(self, gid, feature, enabled):
        self.execute(
            "INSERT OR REPLACE INTO features VALUES(?,?,?)",
            (str(gid), str(feature), int(bool(enabled)))
        )

    def feature_enabled(self, gid, feature):
        r = self.execute(
            "SELECT enabled FROM features WHERE group_id=? AND feature=?",
            (str(gid), str(feature))
        ).fetchone()
        return bool(r[0]) if r else False

    def add_forced_channel(self, channel_id):
        self.execute(
            "INSERT OR IGNORE INTO forced_channels VALUES(?)",
            (str(channel_id),)
        )

    def remove_forced_channel(self, channel_id):
        self.execute(
            "DELETE FROM forced_channels WHERE channel_id=?",
            (str(channel_id),)
        )

    def forced_channels(self):
        return [r[0] for r in self.execute(
            "SELECT channel_id FROM forced_channels"
        ).fetchall()]

    def exempt(self, gid, uid):
        self.execute(
            "INSERT OR IGNORE INTO exemptions VALUES(?,?)",
            (str(gid), str(uid))
        )

    def unexempt(self, gid, uid):
        self.execute(
            "DELETE FROM exemptions WHERE group_id=? AND user_id=?",
            (str(gid), str(uid))
        )

    def is_exempt(self, gid, uid):
        return self.execute(
            "SELECT 1 FROM exemptions WHERE group_id=? AND user_id=?",
            (str(gid), str(uid))
        ).fetchone() is not None

    def report(self, gid, uid, content):
        self.execute(
            "INSERT INTO reports(group_id,user_id,content,created_at) "
            "VALUES(?,?,?,?)",
            (str(gid), str(uid), str(content), int(time.time()))
        )

    def reports(self, gid, limit=50):
        return [dict(r) for r in self.execute(
            "SELECT * FROM reports WHERE group_id=? "
            "ORDER BY id DESC LIMIT ?", (str(gid), int(limit))
        ).fetchall()]

    def set_role(self, gid, uid, role):
        self.execute(
            "INSERT OR REPLACE INTO admins VALUES(?,?,?)",
            (str(gid), str(uid), str(role))
        )

    def remove_role(self, gid, uid):
        self.execute(
            "DELETE FROM admins WHERE group_id=? AND user_id=?",
            (str(gid), str(uid))
        )

    def get_role(self, gid, uid):
        r = self.execute(
            "SELECT role FROM admins WHERE group_id=? AND user_id=?",
            (str(gid), str(uid))
        ).fetchone()
        return r[0] if r else ""

    def role_list(self, gid, role=None):
        if role:
            rows = self.execute(
                "SELECT user_id FROM admins WHERE group_id=? AND role=?",
                (str(gid), str(role))
            ).fetchall()
        else:
            rows = self.execute(
                "SELECT user_id,role FROM admins WHERE group_id=?",
                (str(gid),)
            ).fetchall()
        return [dict(r) for r in rows]

    def create_code(self, code, expires, uses):
        self.execute(
            "INSERT OR REPLACE INTO codes VALUES(?,?,?,?)",
            (str(code), int(expires), int(uses), int(uses))
        )

    def redeem_code(self, code, uid):
        with self.lock:
            row = self.conn.execute(
                "SELECT * FROM codes WHERE code=?", (str(code),)
            ).fetchone()
            if not row:
                return False, "کد نامعتبر است."
            if row["expires"] and row["expires"] < time.time():
                return False, "اعتبار کد تمام شده است."
            if row["uses"] <= 0:
                return False, "ظرفیت کد تمام شده است."
            self.conn.execute(
                "UPDATE codes SET uses=uses-1 WHERE code=?", (str(code),)
            )
            self.conn.execute(
                "INSERT OR REPLACE INTO subscriptions VALUES(?,?,?)",
                (str(uid), row["expires"], row["max_uses"])
            )
            self.conn.commit()
            return True, "اشتراک فعال شد."

    def subscription(self, uid):
        r = self.execute(
            "SELECT * FROM subscriptions WHERE user_id=?", (str(uid),)
        ).fetchone()
        return dict(r) if r else None

    def close(self):
        with self.lock:
            self.conn.close()
