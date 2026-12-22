"""账号客户端调度：一个后台 asyncio 线程管理多个 Telethon 客户端。

- 登录、同步、发送都串行提交到同一个事件循环，避免多线程操作同一个 client；
- 每个账号独立 worker / 独立 Session / 独立看门狗，一个账号掉线不影响其他；
- 状态变化同时写入数据库并通知界面。
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import Callable

from ..settings import proxy_of
from ..store import Store
from .worker import AccountWorker, friendly_error, is_auth_error

log = logging.getLogger(__name__)


class Manager:
    def __init__(self, store: Store, settings: dict,
                 notify: Callable[[str, dict], None]):
        self.store = store
        self.settings = settings
        self.notify = notify
        self.handles: dict[int, AccountWorker] = {}
        self.loop = asyncio.new_event_loop()
        self._thread: threading.Thread | None = None
        self._restoring = False
        self._last_join: dict[int, float] = {}
        self._join_times: dict[int, list[float]] = {}

    # ---------------- 线程与循环 ----------------
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run_loop, daemon=True,
                                        name="telegram-loop")
        self._thread.start()

    def _run_loop(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def stop(self):
        if self._thread and self._thread.is_alive():
            self.submit(self._stop_all(), timeout=30)
            self.loop.call_soon_threadsafe(self.loop.stop)
            self._thread.join(timeout=5)
        self._thread = None

    def submit(self, coro, timeout: float = 90):
        if not self.loop.is_running():
            raise RuntimeError("后台事件循环未启动")
        future = asyncio.run_coroutine_threadsafe(coro, self.loop)
        return future.result(timeout=timeout)

    async def _stop_all(self):
        await asyncio.gather(*[h.stop() for h in list(self.handles.values())],
                             return_exceptions=True)
        self.handles.clear()

    # ---------------- worker ----------------
    def worker(self, account: dict) -> AccountWorker:
        aid = int(account["id"])
        old = self.handles.get(aid)
        if old is not None:
            return old
        h = AccountWorker(account, self.settings.get("api_id", 0),
                          self.settings.get("api_hash", ""),
                          proxy_of(self.settings), self._on_event, self.store)
        self.handles[aid] = h
        return h

    def _start_watchdog(self, h: AccountWorker):
        """登录成功后从后台工作线程启动看门狗，必须切回事件循环线程。"""
        if self.loop.is_running():
            self.loop.call_soon_threadsafe(h.start_watchdog)

    def _on_event(self, event: str, payload: dict):
        try:
            if event == "account_state":
                aid = int(payload["account_id"])
                state = payload.get("state", "")
                if state == "online":
                    self.store.mark_online(aid)
                elif state == "auth_required":
                    self.store.mark_offline(aid, "auth_required",
                                            payload.get("detail", ""),
                                            payload.get("error", ""))
                    self.store.set_auth_state(aid, "logged_out")
                elif state in ("connecting", "reconnecting", "offline", "stopped"):
                    self.store.mark_offline(aid, state, payload.get("detail", ""),
                                            payload.get("error", ""))
                self.notify(event, payload)
            elif event == "new_message":
                self.notify(event, payload)
            elif event == "log":
                self.store.add_log("error", "Telegram", payload.get("message", ""))
                self.notify(event, payload)
        except Exception as e:  # noqa: BLE001
            log.exception("处理后台事件失败：%s", e)

    # ---------------- 连接 ----------------
    def connect(self, account_id: int) -> bool:
        account = self.store.get_account(account_id)
        if account is None:
            return False
        h = self.worker(account)

        async def _go():
            self.store.update_account(account_id, status="connecting")
            self.store.add_event(account_id, "connecting", "正在连接 Telegram")
            self.notify("account_state", {"account_id": account_id,
                                          "state": "connecting"})
            try:
                authorized = await h.start()
            except Exception as e:  # noqa: BLE001
                msg = friendly_error(e)
                self.store.mark_offline(account_id, "offline", msg, msg)
                self.notify("account_state", {"account_id": account_id,
                                              "state": "offline", "error": msg})
                return False
            if not authorized:
                self.store.update_account(account_id, status="offline",
                                          auth_state="logged_out")
                self.store.add_event(account_id, "auth_required", "需要登录")
                self.notify("account_state", {"account_id": account_id,
                                              "state": "auth_required",
                                              "detail": "账号尚未登录"})
                return False
            profile = await h._profile()
            self.store.update_account(account_id,
                                      username=profile.get("username", ""),
                                      first_name=profile.get("first_name", ""),
                                      auth_state="logged_in")
            self.store.mark_online(account_id)
            self.notify("account_state", {"account_id": account_id,
                                          "state": "online"})
            h.start_watchdog()
            try:
                await h.sync_dialogs(int(self.settings.get("sync_dialog_limit", 100)))
                self.notify("chats_synced", {"account_id": account_id})
            except Exception as e:  # noqa: BLE001
                self.store.add_log("error", "同步",
                                   f"账号 {account_id} 同步会话失败：{friendly_error(e)}")
            return True

        return bool(self.submit(_go(), timeout=180))

    def stop_account(self, account_id: int):
        h = self.handles.pop(account_id, None)
        if h is None:
            self.store.update_account(account_id, status="stopped")
            self.store.add_event(account_id, "stopped", "已停止（未连接）")
            self.notify("account_state", {"account_id": account_id,
                                          "state": "stopped"})
            return

        async def _go():
            await h.stop()
            self.store.update_account(account_id, status="stopped")
            self.store.add_event(account_id, "stopped", "用户手动停止")
            self.notify("account_state", {"account_id": account_id,
                                          "state": "stopped"})
        self.submit(_go(), timeout=60)

    def restore_connections(self):
        if self._restoring:
            return
        accounts = [a for a in self.store.list_accounts()
                    if a["auth_state"] == "logged_in"]
        if not accounts or not self.settings.get("api_id"):
            return
        self._restoring = True

        def work():
            for idx, a in enumerate(accounts):
                if idx:
                    time.sleep(3)
                try:
                    self.connect(a["id"])
                except Exception as e:  # noqa: BLE001
                    self.store.add_log("error", "恢复",
                                       f"账号 {a['id']} 恢复连接失败：{friendly_error(e)}")
            self._restoring = False
        threading.Thread(target=work, daemon=True, name="restore").start()

    # ---------------- 登录 ----------------
    def request_code(self, account_id: int):
        account = self.store.get_account(account_id)
        h = self.worker(account)
        return self.submit(h.request_code(), timeout=120)

    def submit_code(self, account_id: int, code: str, password: str = "") -> dict:
        h = self.worker(self.store.get_account(account_id))
        result = self.submit(h.sign_in(code, password), timeout=120)
        if result.get("ok"):
            self.store.update_account(account_id, auth_state="logged_in",
                                      username=result.get("username", ""),
                                      first_name=result.get("first_name", ""))
            self.store.mark_online(account_id)
            self._start_watchdog(h)
        elif result.get("need_password"):
            self.store.set_auth_state(account_id, "awaiting_password")
        return result

    def qr_start(self, account_id: int) -> str:
        h = self.worker(self.store.get_account(account_id))
        url = self.submit(h.qr_start(), timeout=120)
        self.store.set_auth_state(account_id, "awaiting_qr")
        return url

    def qr_wait(self, account_id: int) -> dict:
        h = self.handles.get(account_id)
        if h is None:
            return {"error": "请先生成二维码"}
        result = self.submit(h.qr_wait(), timeout=150)
        if result.get("ok"):
            self.store.update_account(account_id, auth_state="logged_in",
                                      username=result.get("username", ""),
                                      first_name=result.get("first_name", ""))
            self.store.mark_online(account_id)
            self._start_watchdog(h)
        elif result.get("need_password"):
            self.store.set_auth_state(account_id, "awaiting_password")
        return result

    def qr_password(self, account_id: int, password: str) -> dict:
        h = self.handles.get(account_id)
        if h is None:
            return {"error": "登录会话已失效，请重新生成二维码"}
        result = self.submit(h.qr_sign_in(password), timeout=120)
        if result.get("ok"):
            self.store.update_account(account_id, auth_state="logged_in",
                                      username=result.get("username", ""),
                                      first_name=result.get("first_name", ""))
            self.store.mark_online(account_id)
            self._start_watchdog(h)
        return result

    # ---------------- 数据操作 ----------------
    def sync(self, account_id: int) -> int:
        h = self.handles.get(account_id)
        if h is None:
            raise RuntimeError("账号未连接，无法同步")
        try:
            count = self.submit(h.sync_dialogs(
                int(self.settings.get("sync_dialog_limit", 100)),
            ), timeout=240)
        except Exception as e:  # noqa: BLE001
            self._raise_if_expired(account_id, h, e)
            raise
        self.notify("chats_synced", {"account_id": account_id})
        return int(count)

    def _raise_if_expired(self, account_id: int, h: AccountWorker,
                          err: BaseException):
        if not is_auth_error(err):
            return
        h.mark_expired(err)
        raise RuntimeError(friendly_error(err)) from err

    def fetch_history(self, account_id: int, peer_id: int, limit: int = 40,
                      before_msg_id: int | None = None) -> int:
        h = self.handles.get(account_id)
        if h is None:
            raise RuntimeError("账号未连接，无法从 Telegram 拉取历史")
        try:
            rows = self.submit(h.fetch_history(peer_id, limit, before_msg_id),
                               timeout=120)
        except Exception as e:  # noqa: BLE001
            self._raise_if_expired(account_id, h, e)
            raise
        self.notify("history_loaded", {"account_id": account_id, "peer_id": peer_id})
        return len(rows)

    def send(self, account_id: int, peer_id: int, text: str) -> dict:
        h = self.handles.get(account_id)
        if h is None:
            raise RuntimeError("账号未连接，无法发送（请先启动该账号）")
        try:
            result = self.submit(h.send_text(peer_id, text), timeout=120)
        except Exception as e:  # noqa: BLE001
            self._raise_if_expired(account_id, h, e)
            raise
        self.notify("message_sent", result)
        return result

    def mark_read(self, account_id: int, peer_id: int):
        h = self.handles.get(account_id)
        if h is None:
            raise RuntimeError("账号未连接")
        try:
            self.submit(h.mark_read(peer_id), timeout=60)
        except Exception as e:  # noqa: BLE001
            self._raise_if_expired(account_id, h, e)
            raise

    def download(self, account_id: int, peer_id: int, msg_id: int) -> str:
        h = self.handles.get(account_id)
        if h is None:
            raise RuntimeError("账号未连接，无法下载附件")
        try:
            return self.submit(h.download(peer_id, msg_id), timeout=300)
        except Exception as e:  # noqa: BLE001
            self._raise_if_expired(account_id, h, e)
            raise

    # ---------------- 链接预览与加入 ----------------
    JOIN_COOLDOWN = 8          # 两次加入之间最少间隔秒数
    JOIN_PER_HOUR = 15         # 单账号每小时最多加入多少个

    def save_peer(self, account_id: int, peer_id: int, peer_type: str,
                  title: str, username: str = "") -> int:
        """把点开的用户/群写进会话列表，便于直接发消息。"""
        chat_id = self.store.upsert_chat(account_id, peer_id, peer_type,
                                         title, username)
        self.notify("chats_synced", {"account_id": account_id})
        return chat_id

    def preview_link(self, account_id: int, url: str) -> dict:
        h = self.handles.get(account_id)
        if h is None:
            raise RuntimeError("该账号未连接，请先在“账号管理”里启动它")
        try:
            return self.submit(h.preview_link(url), timeout=60)
        except Exception as e:  # noqa: BLE001
            self._raise_if_expired(account_id, h, e)
            raise

    def join_link(self, account_id: int, url: str) -> dict:
        h = self.handles.get(account_id)
        if h is None:
            raise RuntimeError("该账号未连接，请先在“账号管理”里启动它")
        now = time.time()
        wait = self.JOIN_COOLDOWN - (now - self._last_join.get(account_id, 0))
        if wait > 0:
            raise RuntimeError(f"操作太快了，请等 {int(wait) + 1} 秒后再加入")
        recent = [t for t in self._join_times.get(account_id, [])
                  if now - t < 3600]
        if len(recent) >= self.JOIN_PER_HOUR:
            raise RuntimeError(
                f"这个账号一小时内已加入 {len(recent)} 个群，"
                "先歇一会儿再操作，避免被 Telegram 判定为异常")
        try:
            result = self.submit(h.join_link(url), timeout=180)
        except Exception as e:  # noqa: BLE001
            self._raise_if_expired(account_id, h, e)
            raise
        if result.get("ok") and not result.get("pending"):
            self._last_join[account_id] = time.time()
            recent.append(self._last_join[account_id])
            self._join_times[account_id] = recent
            self.notify("chats_synced", {"account_id": account_id})
        return result

    def health(self) -> dict:
        return {
            "loop": bool(self.loop and self.loop.is_running()),
            "handles": len(self.handles),
            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
