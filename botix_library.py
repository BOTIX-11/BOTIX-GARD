import sqlite3
import threading
import time
from pathlib import Path

DB_PATH = Path(__file__).resolve().with_name('botix.db')

class BotixDB:
    """ذخیره‌سازی پایدار BOTIX GARD؛ جداول قبلی حذف یا بازنویسی نمی‌شوند."""
    def __init__(self, path=None):
        self.path = Path(path) if path else DB_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.path), timeout=30, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        with self.lock:
            self.conn.execute('PRAGMA busy_timeout=30000')
            self.conn.execute('PRAGMA foreign_keys=ON')
            self._setup()

    def _setup(self):
        # CREATE IF NOT EXISTS فقط؛ اطلاعات و جدول‌های قبلی دست‌نخورده می‌مانند.
        with self.conn:
            self.conn.executescript('''
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS users(user_id TEXT PRIMARY KEY, created INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS groups(chat_id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', created INTEGER NOT NULL, last_seen INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS admins(user_id TEXT PRIMARY KEY, created INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS blocked_users(user_id TEXT PRIMARY KEY, reason TEXT NOT NULL DEFAULT '', created INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS required_chats(chat_id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', created INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS group_settings(chat_id TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY(chat_id,key));
            CREATE TABLE IF NOT EXISTS muted_users(chat_id TEXT NOT NULL, user_id TEXT NOT NULL, until_ts INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(chat_id,user_id));
            CREATE TABLE IF NOT EXISTS banned_users(chat_id TEXT NOT NULL, user_id TEXT NOT NULL, created INTEGER NOT NULL, PRIMARY KEY(chat_id,user_id));
            CREATE TABLE IF NOT EXISTS warnings(chat_id TEXT NOT NULL, user_id TEXT NOT NULL, count INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(chat_id,user_id));
            CREATE TABLE IF NOT EXISTS broadcast_logs(id INTEGER PRIMARY KEY AUTOINCREMENT, target TEXT NOT NULL, ok INTEGER NOT NULL, failed INTEGER NOT NULL, created INTEGER NOT NULL);
            ''')
        defaults = {'bot_status':'on','anti_link':'off','anti_spam':'off','speaker':'off','forced_membership':'off'}
        for k,v in defaults.items():
            if self.get(k) is None: self.set(k,v)

    def get(self,key,default=None):
        with self.lock:
            row=self.conn.execute('SELECT value FROM settings WHERE key=?',(str(key),)).fetchone()
            return row['value'] if row else default

    def set(self,key,value):
        with self.lock, self.conn:
            self.conn.execute('INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(str(key),str(value)))

    def add_user(self,user_id):
        uid=str(user_id).strip()
        if not uid:return
        with self.lock,self.conn:
            self.conn.execute('INSERT OR IGNORE INTO users(user_id,created) VALUES(?,?)',(uid,int(time.time())))

    def users(self):
        with self.lock:return self.conn.execute('SELECT user_id,created FROM users ORDER BY created').fetchall()

    def add_group(self,chat_id,title=''):
        cid=str(chat_id).strip()
        if not cid:return
        now=int(time.time())
        with self.lock,self.conn:
            self.conn.execute('''INSERT INTO groups(chat_id,title,created,last_seen) VALUES(?,?,?,?)
            ON CONFLICT(chat_id) DO UPDATE SET title=CASE WHEN excluded.title!='' THEN excluded.title ELSE groups.title END,last_seen=excluded.last_seen''',(cid,str(title or ''),now,now))

    def groups(self):
        with self.lock:return self.conn.execute('SELECT chat_id,title FROM groups ORDER BY created').fetchall()

    def counts(self):
        with self.lock:
            u=self.conn.execute('SELECT COUNT(*) FROM users').fetchone()[0]
            g=self.conn.execute('SELECT COUNT(*) FROM groups').fetchone()[0]
            return int(u),int(g)

    def add_admin(self,user_id):
        uid=str(user_id).strip()
        if not uid:return
        with self.lock,self.conn:self.conn.execute('INSERT OR IGNORE INTO admins(user_id,created) VALUES(?,?)',(uid,int(time.time())))

    def remove_admin(self,user_id):
        with self.lock,self.conn:
            c=self.conn.execute('DELETE FROM admins WHERE user_id=?',(str(user_id).strip(),))
            return c.rowcount>0

    def is_admin(self,user_id):
        with self.lock:return self.conn.execute('SELECT 1 FROM admins WHERE user_id=?',(str(user_id),)).fetchone() is not None

    def admin_list(self):
        with self.lock:return self.conn.execute('SELECT user_id,created FROM admins ORDER BY created').fetchall()

    def block_user(self,user_id,reason=''):
        with self.lock,self.conn:self.conn.execute('INSERT INTO blocked_users(user_id,reason,created) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET reason=excluded.reason',(str(user_id),str(reason),int(time.time())))

    def unblock_user(self,user_id):
        with self.lock,self.conn:
            c=self.conn.execute('DELETE FROM blocked_users WHERE user_id=?',(str(user_id),));return c.rowcount>0

    def is_blocked(self,user_id):
        with self.lock:return self.conn.execute('SELECT 1 FROM blocked_users WHERE user_id=?',(str(user_id),)).fetchone() is not None

    def add_required_chat(self,chat_id,title=''):
        with self.lock,self.conn:self.conn.execute('INSERT OR REPLACE INTO required_chats(chat_id,title,created) VALUES(?,?,?)',(str(chat_id).strip(),str(title),int(time.time())))

    def remove_required_chat(self,chat_id):
        with self.lock,self.conn:
            c=self.conn.execute('DELETE FROM required_chats WHERE chat_id=?',(str(chat_id).strip(),));return c.rowcount>0

    def required_chats(self):
        with self.lock:return self.conn.execute('SELECT chat_id,title FROM required_chats ORDER BY created').fetchall()

    def group_get(self,chat_id,key,default='off'):
        with self.lock:
            r=self.conn.execute('SELECT value FROM group_settings WHERE chat_id=? AND key=?',(str(chat_id),str(key))).fetchone()
            return r['value'] if r else default

    def group_set(self,chat_id,key,value):
        with self.lock,self.conn:self.conn.execute('INSERT INTO group_settings(chat_id,key,value) VALUES(?,?,?) ON CONFLICT(chat_id,key) DO UPDATE SET value=excluded.value',(str(chat_id),str(key),str(value)))

    def mute_user(self,chat_id,user_id,seconds=0):
        until=int(time.time())+max(0,int(seconds)) if seconds else 0
        with self.lock,self.conn:self.conn.execute('INSERT INTO muted_users(chat_id,user_id,until_ts) VALUES(?,?,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET until_ts=excluded.until_ts',(str(chat_id),str(user_id),until))

    def unmute_user(self,chat_id,user_id):
        with self.lock,self.conn:
            c=self.conn.execute('DELETE FROM muted_users WHERE chat_id=? AND user_id=?',(str(chat_id),str(user_id)));return c.rowcount>0

    def is_muted(self,chat_id,user_id):
        with self.lock:
            r=self.conn.execute('SELECT until_ts FROM muted_users WHERE chat_id=? AND user_id=?',(str(chat_id),str(user_id))).fetchone()
            if not r:return False
            if r['until_ts'] and r['until_ts']<=int(time.time()):
                with self.conn:self.conn.execute('DELETE FROM muted_users WHERE chat_id=? AND user_id=?',(str(chat_id),str(user_id)))
                return False
            return True

    def close(self):
        with self.lock:self.conn.close()
