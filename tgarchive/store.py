"""本地存档数据库：账号、会话、消息、连接事件、日志。

设计目标只有两件事：
1. 把每个账号能看到的会话与消息原样保存到本机，离线也能翻看；
2. 记录账号的连接/登录状态变化，便于排查掉线。
不包含任何群发、定时发送、素材池等自动化写入路径。
"""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from .paths import db_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    phone TEXT NOT NULL UNIQUE,
    label TEXT NOT NULL DEFAULT '',
    group_name TEXT NOT NULL DEFAULT '',
    session_file TEXT NOT NULL DEFAULT '',
    username TEXT NOT NULL DEFAULT '',
    first_name TEXT NOT NULL DEFAULT '',
    auth_state TEXT NOT NULL DEFAULT 'logged_out',
    status TEXT NOT NULL DEFAULT 'offline',
    last_error TEXT NOT NULL DEFAULT '',
    last_connect_at TEXT NOT NULL DEFAULT '',
    last_disconnect_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS chats(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL,
    peer_id INTEGER NOT NULL,
    peer_type TEXT NOT NULL DEFAULT 'user',
    title TEXT NOT NULL DEFAULT '',
    username TEXT NOT NULL DEFAULT '',
    unread INTEGER NOT NULL DEFAULT 0,
    last_msg_at TEXT NOT NULL DEFAULT '',
    last_msg_text TEXT NOT NULL DEFAULT '',
    last_sender TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    UNIQUE(account_id, peer_id)
);
CREATE TABLE IF NOT EXISTS messages(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL,
    chat_id INTEGER NOT NULL,
    peer_id INTEGER NOT NULL,
    msg_id INTEGER NOT NULL,
    sender_id INTEGER,
    sender_name TEXT NOT NULL DEFAULT '',
    is_out INTEGER NOT NULL DEFAULT 0,
    text TEXT NOT NULL DEFAULT '',
    media_type TEXT NOT NULL DEFAULT '',
    media_name TEXT NOT NULL DEFAULT '',
    media_size INTEGER NOT NULL DEFAULT 0,
    msg_date TEXT NOT NULL DEFAULT '',
    saved_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    UNIQUE(account_id, peer_id, msg_id)
);
CREATE TABLE IF NOT EXISTS events(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL,
    state TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    ts TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS logs(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    level TEXT NOT NULL DEFAULT 'info',
    source TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chats_account ON chats(account_id, last_msg_at DESC);
CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id, msg_id DESC);
CREATE INDEX IF NOT EXISTS idx_messages_account ON messages(account_id, msg_id DESC);
CREATE INDEX IF NOT EXISTS idx_events_account ON events(account_id, id DESC);
"""


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class Store:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else db_path()
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=OFF")
        self._conn.executescript(SCHEMA)
        self._conn.commit()
        self._migrate()

    def _migrate(self):
        cols = {r["name"] for r in self._conn.execute("PRAGMA table_info(accounts)")}
        if "group_name" not in cols:
            self._conn.execute(
                "ALTER TABLE accounts ADD COLUMN group_name TEXT NOT NULL DEFAULT ''")
            self._conn.commit()

    # ---------------- 基础 ----------------
    def close(self):
        with self._lock:
            self._conn.close()

    def _q(self, sql: str, params=()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def _x(self, sql: str, params=()):
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    # ---------------- 账号 ----------------
    def add_account(self, phone: str, label: str = "", group_name: str = "") -> int:
        cur = self._x("INSERT INTO accounts(phone,label,group_name) VALUES(?,?,?)",
                      (phone, label, group_name))
        return int(cur.lastrowid)

    def update_account(self, account_id: int, **fields):
        allowed = {"label", "session_file", "username", "first_name", "auth_state",
                   "status", "last_error", "last_connect_at", "last_disconnect_at",
                   "phone", "group_name"}
        data = {k: v for k, v in fields.items() if k in allowed}
        if not data:
            return
        data["updated_at"] = now()
        sets = ",".join(f"{k}=?" for k in data)
        self._x(f"UPDATE accounts SET {sets} WHERE id=?",
                (*data.values(), account_id))

    def get_account(self, account_id: int) -> dict | None:
        rows = self._q("SELECT * FROM accounts WHERE id=?", (account_id,))
        return rows[0] if rows else None

    def list_accounts(self) -> list[dict]:
        return self._q("SELECT * FROM accounts ORDER BY id")

    def find_account_by_phone(self, phone: str) -> dict | None:
        rows = self._q("SELECT * FROM accounts WHERE phone=?", (phone,))
        return rows[0] if rows else None

    def delete_account(self, account_id: int):
        with self._lock:
            for table in ("messages", "chats", "events"):
                self._conn.execute(f"DELETE FROM {table} WHERE account_id=?", (account_id,))
            self._conn.execute("DELETE FROM accounts WHERE id=?", (account_id,))
            self._conn.commit()

    def mark_online(self, account_id: int):
        self._x("""UPDATE accounts SET status='online',auth_state='logged_in',
                   last_error='',last_connect_at=?,updated_at=? WHERE id=?""",
                (now(), now(), account_id))
        self.add_event(account_id, "online", "客户端已连接")

    def mark_offline(self, account_id: int, status: str = "offline",
                     detail: str = "", error: str = ""):
        fields = {"status": status, "last_disconnect_at": now()}
        if error:
            fields["last_error"] = error
        self.update_account(account_id, **fields)
        self.add_event(account_id, status, detail or error or status)

    def set_auth_state(self, account_id: int, state: str):
        self.update_account(account_id, auth_state=state)

    # ---------------- 会话 ----------------
    def upsert_chat(self, account_id: int, peer_id: int, peer_type: str,
                    title: str, username: str = "", unread: int | None = None,
                    last_msg_at: str | None = None, last_msg_text: str | None = None,
                    last_sender: str | None = None) -> int:
        with self._lock:
            self._conn.execute(
                """INSERT INTO chats(account_id,peer_id,peer_type,title,username,
                                     unread,last_msg_at,last_msg_text,last_sender,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,datetime('now','localtime'))
                   ON CONFLICT(account_id,peer_id) DO UPDATE SET
                     peer_type=CASE WHEN excluded.peer_type<>'' THEN excluded.peer_type ELSE chats.peer_type END,
                     title=CASE WHEN excluded.title<>'' THEN excluded.title ELSE chats.title END,
                     username=CASE WHEN excluded.username<>'' THEN excluded.username ELSE chats.username END,
                     unread=CASE WHEN ? IS NULL THEN chats.unread ELSE excluded.unread END,
                     last_msg_at=CASE WHEN ? IS NULL THEN chats.last_msg_at ELSE excluded.last_msg_at END,
                     last_msg_text=CASE WHEN ? IS NULL THEN chats.last_msg_text ELSE excluded.last_msg_text END,
                     last_sender=CASE WHEN ? IS NULL THEN chats.last_sender ELSE excluded.last_sender END,
                     updated_at=excluded.updated_at""",
                (account_id, peer_id, peer_type, title, username, unread or 0,
                 last_msg_at or "", last_msg_text or "", last_sender or "",
                 unread, last_msg_at, last_msg_text, last_sender))
            self._conn.commit()
            row = self._conn.execute(
                "SELECT id FROM chats WHERE account_id=? AND peer_id=?",
                (account_id, peer_id)).fetchone()
            return int(row["id"])

    def chat_by_peer(self, account_id: int, peer_id: int) -> dict | None:
        rows = self._q("SELECT * FROM chats WHERE account_id=? AND peer_id=?",
                       (account_id, peer_id))
        return rows[0] if rows else None

    def get_chat(self, chat_id: int) -> dict | None:
        rows = self._q("SELECT * FROM chats WHERE id=?", (chat_id,))
        return rows[0] if rows else None

    def list_chats(self, account_id: int | None = None, peer_type: str | None = None,
                   keyword: str = "", limit: int = 500) -> list[dict]:
        sql, params = "SELECT * FROM chats", []
        cond = []
        if account_id is not None:
            cond.append("account_id=?")
            params.append(account_id)
        if peer_type:
            cond.append("peer_type=?")
            params.append(peer_type)
        if keyword:
            cond.append("(title LIKE ? OR username LIKE ? OR last_msg_text LIKE ?)")
            params.extend([f"%{keyword}%"] * 3)
        if cond:
            sql += " WHERE " + " AND ".join(cond)
        sql += " ORDER BY last_msg_at DESC, id DESC LIMIT ?"
        params.append(limit)
        return self._q(sql, tuple(params))

    def set_chat_unread(self, chat_id: int, unread: int):
        self._x("UPDATE chats SET unread=? WHERE id=?", (max(0, int(unread)), chat_id))

    def unread_total(self, account_id: int) -> int:
        rows = self._q("SELECT COALESCE(SUM(unread),0) n FROM chats WHERE account_id=?",
                       (account_id,))
        return int(rows[0]["n"]) if rows else 0

    # ---------------- 消息 ----------------
    def add_message(self, account_id: int, chat_id: int, peer_id: int, msg_id: int,
                    sender_id: int | None, sender_name: str, text: str,
                    is_out: int = 0, media_type: str = "", media_name: str = "",
                    media_size: int = 0, msg_date: str = "") -> bool:
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO messages(account_id,chat_id,peer_id,msg_id,sender_id,
                                        sender_name,is_out,text,media_type,media_name,
                                        media_size,msg_date)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(account_id,peer_id,msg_id) DO NOTHING""",
                (account_id, chat_id, peer_id, msg_id, sender_id, sender_name,
                 int(bool(is_out)), text, media_type, media_name, media_size, msg_date))
            self._conn.commit()
            return cur.rowcount > 0

    def list_messages(self, chat_id: int, before_msg_id: int | None = None,
                      limit: int = 60) -> list[dict]:
        sql, params = "SELECT * FROM messages WHERE chat_id=?", [chat_id]
        if before_msg_id:
            sql += " AND msg_id<?"
            params.append(before_msg_id)
        sql += " ORDER BY msg_id DESC LIMIT ?"
        params.append(limit)
        return self._q(sql, tuple(params))

    def get_message(self, account_id: int, peer_id: int, msg_id: int) -> dict | None:
        rows = self._q("""SELECT * FROM messages
                          WHERE account_id=? AND peer_id=? AND msg_id=?""",
                       (account_id, peer_id, msg_id))
        return rows[0] if rows else None

    def search_messages(self, keyword: str, account_id: int | None = None,
                        chat_id: int | None = None, limit: int = 200) -> list[dict]:
        sql, params = "SELECT * FROM messages WHERE text LIKE ?", [f"%{keyword}%"]
        if account_id is not None:
            sql += " AND account_id=?"
            params.append(account_id)
        if chat_id is not None:
            sql += " AND chat_id=?"
            params.append(chat_id)
        sql += " ORDER BY msg_date DESC, id DESC LIMIT ?"
        params.append(limit)
        return self._q(sql, tuple(params))

    def latest_message(self, account_id: int) -> dict | None:
        rows = self._q("SELECT * FROM messages WHERE account_id=? ORDER BY id DESC LIMIT 1",
                       (account_id,))
        return rows[0] if rows else None

    def recent_messages(self, limit: int = 12) -> list[dict]:
        return self._q(
            """SELECT m.*, COALESCE(c.title,'') AS title
               FROM messages m LEFT JOIN chats c ON c.id=m.chat_id
               ORDER BY m.id DESC LIMIT ?""", (int(limit),))

    def ingest(self, p: dict) -> dict:
        """写入一条消息并更新会话；同一 msg_id 只保留一次。"""
        aid = int(p["account_id"])
        peer_id = int(p["peer_id"])
        chat_id = self.upsert_chat(
            aid, peer_id, p.get("peer_type", "user"), p.get("title", ""),
            p.get("username", ""), None, p.get("msg_date", ""),
            p.get("text", ""), p.get("sender_name", ""))
        is_new = self.add_message(
            aid, chat_id, peer_id, int(p.get("msg_id", 0)), p.get("sender_id"),
            p.get("sender_name", ""), p.get("text", ""), int(p.get("is_out", 0)),
            p.get("media_type", ""), p.get("media_name", ""),
            int(p.get("media_size", 0) or 0), p.get("msg_date", ""))
        unread = 0
        if is_new and not int(p.get("is_out", 0)):
            with self._lock:
                self._conn.execute("UPDATE chats SET unread=unread+1 WHERE id=?", (chat_id,))
                self._conn.commit()
            unread = int(self.get_chat(chat_id)["unread"])
        else:
            chat = self.get_chat(chat_id)
            unread = int(chat["unread"]) if chat else 0
        return {"chat_id": chat_id, "is_new": is_new, "unread": unread}

    def save_history(self, p: dict, unread: int | None = None) -> int:
        """写入历史消息（不增加未读），返回 chat_id。"""
        aid = int(p["account_id"])
        peer_id = int(p["peer_id"])
        chat_id = self.upsert_chat(
            aid, peer_id, p.get("peer_type", "user"), p.get("title", ""),
            p.get("username", ""), unread, p.get("msg_date", ""),
            p.get("text", ""), p.get("sender_name", ""))
        self.add_message(
            aid, chat_id, peer_id, int(p.get("msg_id", 0)), p.get("sender_id"),
            p.get("sender_name", ""), p.get("text", ""), int(p.get("is_out", 0)),
            p.get("media_type", ""), p.get("media_name", ""),
            int(p.get("media_size", 0) or 0), p.get("msg_date", ""))
        return chat_id

    # ---------------- 事件与日志 ----------------
    def add_event(self, account_id: int, state: str, detail: str = ""):
        self._x("INSERT INTO events(account_id,state,detail) VALUES(?,?,?)",
                (account_id, state, detail))

    def list_events(self, account_id: int | None = None, limit: int = 200) -> list[dict]:
        if account_id is None:
            return self._q("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
        return self._q("SELECT * FROM events WHERE account_id=? ORDER BY id DESC LIMIT ?",
                       (account_id, limit))

    def add_log(self, level: str, source: str, message: str):
        self._x("INSERT INTO logs(level,source,message) VALUES(?,?,?)",
                (level, source, message))

    def list_logs(self, limit: int = 300) -> list[dict]:
        return self._q("SELECT * FROM logs ORDER BY id DESC LIMIT ?", (limit,))

    def clear_logs(self):
        self._x("DELETE FROM logs")

    def stats(self) -> dict:
        accounts = self.list_accounts()
        return {
            "accounts": len(accounts),
            "online": sum(1 for a in accounts if a["status"] == "online"),
            "chats": len(self._q("SELECT id FROM chats")),
            "messages": len(self._q("SELECT id FROM messages")),
            "unread": sum(self.unread_total(a["id"]) for a in accounts),
        }
