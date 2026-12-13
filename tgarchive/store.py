"""本地数据库：账号登录信息、连接事件与日志。

消息与会话只在本次运行的内存里显示，退出程序即丢弃，不写入数据库；
导出/导入的账号包也只包含登录凭证，不包含聊天记录。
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
        self._memory_chats: dict[tuple[int, int], dict] = {}
        self._memory_messages: dict[tuple[int, int, int], dict] = {}
        self._chat_seq = 0
        self._msg_seq = 0
        self._purge_persisted_content()

    def _purge_persisted_content(self):
        """旧版本建过聊天表；启动时直接删表，数据库只留账号与运行日志。"""
        with self._lock:
            names = {r["name"] for r in self._conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            if "chats" in names or "messages" in names:
                self._conn.execute("DROP TABLE IF EXISTS messages")
                self._conn.execute("DROP TABLE IF EXISTS chats")
                self._conn.commit()
                try:
                    self._conn.execute("VACUUM")
                except sqlite3.Error:
                    pass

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
            for key in list(self._memory_chats):
                if key[0] == account_id:
                    self._memory_chats.pop(key, None)
            for key in list(self._memory_messages):
                if key[0] == account_id:
                    self._memory_messages.pop(key, None)
            self._conn.execute("DELETE FROM events WHERE account_id=?", (account_id,))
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

    # ---------------- 会话与消息（仅本次运行的内存） ----------------
    def upsert_chat(self, account_id: int, peer_id: int, peer_type: str,
                    title: str, username: str = "", unread: int | None = None,
                    last_msg_at: str | None = None, last_msg_text: str | None = None,
                    last_sender: str | None = None) -> int:
        with self._lock:
            key = (int(account_id), int(peer_id))
            chat = self._memory_chats.get(key)
            if chat is None:
                self._chat_seq += 1
                chat = {
                    "id": self._chat_seq, "account_id": key[0],
                    "peer_id": key[1], "peer_type": peer_type or "user",
                    "title": title or "", "username": username or "",
                    "unread": 0, "last_msg_at": "", "last_msg_text": "",
                    "last_sender": "", "updated_at": now(),
                }
                self._memory_chats[key] = chat
            if peer_type:
                chat["peer_type"] = peer_type
            if title:
                chat["title"] = title
            if username:
                chat["username"] = username
            if unread is not None:
                chat["unread"] = max(0, int(unread))
            if last_msg_at is not None:
                chat["last_msg_at"] = last_msg_at or ""
            if last_msg_text is not None:
                chat["last_msg_text"] = last_msg_text or ""
            if last_sender is not None:
                chat["last_sender"] = last_sender or ""
            chat["updated_at"] = now()
            return int(chat["id"])

    def chat_by_peer(self, account_id: int, peer_id: int) -> dict | None:
        with self._lock:
            chat = self._memory_chats.get((int(account_id), int(peer_id)))
            return dict(chat) if chat else None

    def get_chat(self, chat_id: int) -> dict | None:
        with self._lock:
            for chat in self._memory_chats.values():
                if chat["id"] == int(chat_id):
                    return dict(chat)
        return None

    def list_chats(self, account_id: int | None = None, peer_type: str | None = None,
                   keyword: str = "", limit: int = 500) -> list[dict]:
        with self._lock:
            rows = []
            kw = (keyword or "").lower()
            for chat in self._memory_chats.values():
                if account_id is not None and chat["account_id"] != int(account_id):
                    continue
                if peer_type and chat["peer_type"] != peer_type:
                    continue
                if kw:
                    text = f"{chat['title']} {chat['username']} {chat['last_msg_text']}".lower()
                    if kw not in text:
                        continue
                rows.append(dict(chat))
            rows.sort(key=lambda c: (c["last_msg_at"], c["id"]), reverse=True)
            return rows[:int(limit)]

    def set_chat_unread(self, chat_id: int, unread: int):
        with self._lock:
            for chat in self._memory_chats.values():
                if chat["id"] == int(chat_id):
                    chat["unread"] = max(0, int(unread))
                    return

    def unread_total(self, account_id: int) -> int:
        with self._lock:
            return sum(int(c["unread"]) for c in self._memory_chats.values()
                       if c["account_id"] == int(account_id))

    def add_message(self, account_id: int, chat_id: int, peer_id: int, msg_id: int,
                    sender_id: int | None, sender_name: str, text: str,
                    is_out: int = 0, media_type: str = "", media_name: str = "",
                    media_size: int = 0, msg_date: str = "") -> bool:
        with self._lock:
            key = (int(account_id), int(peer_id), int(msg_id))
            if key in self._memory_messages:
                return False
            self._msg_seq += 1
            self._memory_messages[key] = {
                "id": self._msg_seq, "account_id": key[0],
                "chat_id": int(chat_id), "peer_id": key[1], "msg_id": key[2],
                "sender_id": sender_id, "sender_name": sender_name or "",
                "is_out": int(bool(is_out)), "text": text or "",
                "media_type": media_type or "", "media_name": media_name or "",
                "media_size": int(media_size or 0), "msg_date": msg_date or "",
                "saved_at": now(),
            }
            return True

    def list_messages(self, chat_id: int, before_msg_id: int | None = None,
                      limit: int = 60) -> list[dict]:
        with self._lock:
            rows = [dict(m) for m in self._memory_messages.values()
                    if m["chat_id"] == int(chat_id)
                    and (not before_msg_id or m["msg_id"] < int(before_msg_id))]
        rows.sort(key=lambda m: m["msg_id"], reverse=True)
        return rows[:int(limit)]

    def get_message(self, account_id: int, peer_id: int, msg_id: int) -> dict | None:
        with self._lock:
            msg = self._memory_messages.get(
                (int(account_id), int(peer_id), int(msg_id)))
            return dict(msg) if msg else None

    def search_messages(self, keyword: str, account_id: int | None = None,
                        chat_id: int | None = None, limit: int = 200) -> list[dict]:
        with self._lock:
            rows = []
            for msg in self._memory_messages.values():
                if keyword and keyword.lower() not in (msg["text"] or "").lower():
                    continue
                if account_id is not None and msg["account_id"] != int(account_id):
                    continue
                if chat_id is not None and msg["chat_id"] != int(chat_id):
                    continue
                rows.append(dict(msg))
            rows.sort(key=lambda m: (m["msg_date"], m["id"]), reverse=True)
            return rows[:int(limit)]

    def latest_message(self, account_id: int) -> dict | None:
        with self._lock:
            rows = [m for m in self._memory_messages.values()
                    if m["account_id"] == int(account_id)]
            return dict(max(rows, key=lambda m: m["id"])) if rows else None

    def recent_messages(self, limit: int = 12) -> list[dict]:
        with self._lock:
            rows = [dict(m) for m in self._memory_messages.values()]
            rows.sort(key=lambda m: m["id"], reverse=True)
            rows = rows[:int(limit)]
            for msg in rows:
                chat = self.get_chat(msg["chat_id"])
                msg["title"] = chat["title"] if chat else ""
            return rows

    def ingest(self, p: dict) -> dict:
        """写入一条内存消息并更新会话；同一 msg_id 只保留一次。"""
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
                for chat in self._memory_chats.values():
                    if chat["id"] == chat_id:
                        chat["unread"] = int(chat["unread"]) + 1
                        unread = int(chat["unread"])
                        break
        else:
            chat = self.get_chat(chat_id)
            unread = int(chat["unread"]) if chat else 0
        return {"chat_id": chat_id, "is_new": is_new, "unread": unread}

    def save_history(self, p: dict, unread: int | None = None) -> int:
        """写入历史消息（仅内存，不增加未读），返回 chat_id。"""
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
        with self._lock:
            chat_count = len(self._memory_chats)
            message_count = len(self._memory_messages)
        return {
            "accounts": len(accounts),
            "online": sum(1 for a in accounts if a["status"] == "online"),
            "chats": chat_count,
            "messages": message_count,
            "unread": sum(self.unread_total(a["id"]) for a in accounts),
        }
