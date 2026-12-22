"""单个 Telegram 账号的客户端封装：登录、同步、查看、手动发送。

只做「读取与人工发送」：
- 登录（验证码 / 二维码 / 两步验证）
- 同步会话列表与历史消息，落到本地数据库
- 实时接收新消息
- 用户点击发送时发送一条文本
- 下载某条消息的附件
没有任何定时发送、群发、素材轮播逻辑。
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import Callable

from telethon import TelegramClient, events, utils
from telethon.errors import (AuthKeyUnregisteredError, ChannelPrivateError,
                             ChannelsTooMuchError, FloodWaitError,
                             InviteHashExpiredError, InviteHashInvalidError,
                             InviteRequestSentError, SessionPasswordNeededError,
                             SessionRevokedError, UnauthorizedError,
                             UserAlreadyParticipantError, UserDeactivatedError,
                             UsernameInvalidError, UsernameNotOccupiedError,
                             UsersTooMuchError)
from telethon.tl import types
from telethon.tl.functions.channels import JoinChannelRequest
from telethon.tl.functions.contacts import ResolveUsernameRequest
from telethon.tl.functions.messages import (CheckChatInviteRequest,
                                            ImportChatInviteRequest)
from telethon.tl.functions.users import GetFullUserRequest
from telethon.tl.types import ChatInvite, ChatInviteAlready, ChatInvitePeek

from ..paths import media_dir, session_path
from .links import normalize, parse_link

log = logging.getLogger(__name__)


def friendly_error(err: BaseException) -> str:
    text = str(err) or err.__class__.__name__
    mapping = (
        ("FloodWait", "操作过于频繁，Telegram 要求等待"),
        ("PhoneCodeInvalid", "验证码不正确"),
        ("PhoneCodeExpired", "验证码已过期，请重新获取"),
        ("PasswordHashInvalid", "两步验证密码不正确"),
        ("PhoneNumberInvalid", "手机号格式不正确"),
        ("PhoneNumberBanned", "该手机号已被 Telegram 限制"),
        ("AuthKeyUnregistered", "登录状态已失效，需要重新登录"),
        ("SessionRevoked", "该会话已被其他设备退出，需要重新登录"),
        ("UserDeactivated", "账号已注销"),
        ("ApiIdInvalid", "api_id / api_hash 不正确"),
        ("ConnectionError", "网络连接失败，请检查网络或代理"),
        ("Timeout", "连接超时，请稍后重试"),
    )
    for key, cn in mapping:
        if key in err.__class__.__name__ or key in text:
            return f"{cn}（{text}）"
    return text


AUTH_ERRORS = (AuthKeyUnregisteredError, SessionRevokedError, UnauthorizedError,
               UserDeactivatedError)


def is_auth_error(err: BaseException) -> bool:
    """是否是 Telegram 服务端判定这条登录会话已失效。"""
    return isinstance(err, AUTH_ERRORS)


def _fmt(value) -> str:
    if isinstance(value, datetime):
        return value.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    return str(value or "")


def _peer_type(entity) -> str:
    if isinstance(entity, types.User):
        return "user"
    if isinstance(entity, types.Channel):
        return "channel"
    if isinstance(entity, types.Chat):
        return "group"
    return "user"


def _peer_title(entity) -> str:
    title = getattr(entity, "title", None)
    if title:
        return str(title)
    name = " ".join(x for x in (getattr(entity, "first_name", "") or "",
                                getattr(entity, "last_name", "") or "") if x)
    return name or getattr(entity, "username", "") or ""


def _media_info(msg) -> tuple[str, str, int]:
    """返回 (类型, 文件名, 大小)，只做展示与下载定位。"""
    if not getattr(msg, "media", None):
        return "", "", 0
    name = ""
    size = 0
    file = getattr(msg, "file", None)
    if file is not None:
        name = getattr(file, "name", "") or ""
        size = int(getattr(file, "size", 0) or 0)
    if isinstance(msg.media, types.MessageMediaPhoto):
        return "photo", name or "photo.jpg", size
    if isinstance(msg.media, types.MessageMediaDocument):
        doc = getattr(msg.media, "document", None)
        mime = getattr(doc, "mime_type", "") or ""
        if mime.startswith("video"):
            return "video", name or "video.mp4", size
        if mime.startswith("audio"):
            return "audio", name or "audio", size
        return "file", name or "file", size
    return "other", name, size


KIND_TEXT = {
    "group": "群组", "channel": "频道", "user": "用户",
}


def _user_info(user) -> dict:
    """用户资料：只显示公开信息，不含手机号等隐私。"""
    name = " ".join(x for x in (getattr(user, "first_name", "") or "",
                                getattr(user, "last_name", "") or "") if x).strip()
    return {
        "title": name or getattr(user, "username", "") or "未知用户",
        "peer_type": "user",
        "peer_id": int(utils.get_peer_id(user)),
        "username": getattr(user, "username", "") or "",
        "members": 0,
        "about": "",
        "joined": False,
        "kicked": False,
        "verified": bool(getattr(user, "verified", False)),
        "scam": bool(getattr(user, "scam", False))
        or bool(getattr(user, "fake", False)),
        "is_bot": bool(getattr(user, "bot", False)),
        "is_user": True,
    }


def _chat_info(entity, joined: bool) -> dict:
    """把 Chat / Channel / User 实体整理成界面要显示的字段。"""
    ptype = _peer_type(entity)
    members = int(getattr(entity, "participants_count", 0) or 0)
    return {
        "title": _peer_title(entity),
        "peer_type": ptype,
        "peer_id": int(utils.get_peer_id(entity)),
        "username": getattr(entity, "username", "") or "",
        "members": members,
        "about": getattr(entity, "about", "") or "",
        "joined": bool(joined),
        "kicked": bool(getattr(entity, "kicked", False)),
        "verified": bool(getattr(entity, "verified", False)),
        "scam": bool(getattr(entity, "scam", False))
        or bool(getattr(entity, "fake", False)),
    }


class AccountWorker:
    def __init__(self, account: dict, api_id: int, api_hash: str,
                 proxy: dict | None, notify: Callable[[str, dict], None],
                 store=None):
        self.account_id = int(account["id"])
        self.phone = account["phone"]
        self.api_id = int(api_id or 0)
        self.api_hash = api_hash or ""
        self.proxy = proxy
        self.notify = notify
        self.store = store
        self.client: TelegramClient | None = None
        self._code_hash = ""
        self._qr = None
        self._running = False
        self._watch_task: asyncio.Task | None = None
        self._reconnects = 0
        self._expired = False
        self._ticks = 0

    # ---------------- 生命周期 ----------------
    def _new_client(self) -> TelegramClient:
        if self.client is None:
            self.client = TelegramClient(
                str(session_path(self.account_id)), self.api_id, self.api_hash,
                proxy=self.proxy, flood_sleep_threshold=0,
                device_model="Telegram Archive", system_version="Windows",
                app_version="1.0.0", lang_code="zh")
            self.client.add_event_handler(self._on_message, events.NewMessage())
        return self.client

    async def start(self):
        """连接并注册实时消息；未登录时只连接，等待用户登录。"""
        client = self._new_client()
        await client.connect()
        self._running = True
        self._expired = False
        try:
            # 不能用 is_user_authorized：Telethon 会缓存首次结果，
            # 手机端或其他设备退出后这里仍会返回 True。
            await client.get_me()
            return True
        except (AuthKeyUnregisteredError, SessionRevokedError,
                UserDeactivatedError) as e:
            self.mark_expired(e)
            return False
        except UnauthorizedError:
            return False

    def mark_expired(self, err: BaseException):
        """Telegram 已注销这条 auth key：停止重试并通知界面重新登录。"""
        if self._expired:
            return
        self._expired = True
        self._running = False
        self.notify("account_state", {
            "account_id": self.account_id, "state": "auth_required",
            "detail": "登录会话已失效（手机或其他设备退出/被终止），需要重新登录",
            "error": friendly_error(err)})

    async def _check_authorized(self, client: TelegramClient) -> bool:
        """主动向服务端确认授权，避免 Telethon 的缓存误报在线。"""
        try:
            await client.get_me()
            return True
        except (AuthKeyUnregisteredError, SessionRevokedError,
                UserDeactivatedError) as e:
            self.mark_expired(e)
            return False
        except UnauthorizedError as e:
            self.mark_expired(e)
            return False

    async def stop(self):
        self._running = False
        if self._watch_task:
            self._watch_task.cancel()
            self._watch_task = None
        if self.client:
            try:
                await self.client.disconnect()
            except Exception:  # noqa: BLE001
                pass

    def start_watchdog(self):
        if self._watch_task is None or self._watch_task.done():
            self._watch_task = asyncio.create_task(self._watch())

    async def _watch(self):
        while self._running:
            await asyncio.sleep(20)
            if not self._running:
                break
            client = self.client
            if client is None:
                continue
            try:
                if client.is_connected():
                    # 连接还在不代表授权还在，定期向服务端确认一次。
                    self._ticks += 1
                    if self._ticks % 3 == 0 and not await self._check_authorized(client):
                        await client.disconnect()
                        return
                    continue
                self.notify("account_state", {"account_id": self.account_id,
                                              "state": "reconnecting",
                                              "detail": "连接已断开，正在重连"})
                await client.connect()
                if await self._check_authorized(client):
                    self._reconnects = 0
                    self.notify("account_state", {"account_id": self.account_id,
                                                  "state": "online"})
                    asyncio.create_task(self.sync_dialogs())
                else:
                    await client.disconnect()
                    return
            except Exception as e:  # noqa: BLE001
                self._reconnects += 1
                self.notify("account_state", {
                    "account_id": self.account_id, "state": "reconnecting",
                    "detail": f"重连失败（第 {self._reconnects} 次）：{friendly_error(e)}",
                    "error": friendly_error(e)})
                await asyncio.sleep(min(60, 5 * self._reconnects))

    # ---------------- 登录 ----------------
    async def _reset_session(self):
        """重新登录前丢掉旧的 auth key；服务端已注销的 Session 不能复用。"""
        self._expired = False
        self._running = False
        if self.client is not None:
            try:
                await self.client.disconnect()
            except Exception:  # noqa: BLE001
                pass
            self.client = None
        path = Path(session_path(self.account_id))
        for candidate in (path, Path(str(path) + "-journal")):
            try:
                candidate.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                log.warning("删除旧 Session 失败：%s", candidate)

    async def request_code(self):
        await self._reset_session()
        client = self._new_client()
        await client.connect()
        sent = await client.send_code_request(self.phone)
        self._code_hash = sent.phone_code_hash
        return {"phone_code_hash": self._code_hash}

    async def sign_in(self, code: str, password: str = ""):
        client = self._new_client()
        await client.connect()
        if await client.is_user_authorized():
            result = await self._profile()
            self._running = True
            self._expired = False
            return result
        try:
            await client.sign_in(self.phone, code, phone_code_hash=self._code_hash)
        except SessionPasswordNeededError:
            if not password:
                return {"need_password": True}
            await client.sign_in(password=password)
        result = await self._profile()
        self._running = True
        self._expired = False
        return result

    async def qr_start(self) -> str:
        await self._reset_session()
        client = self._new_client()
        await client.connect()
        if await client.is_user_authorized():
            self._running = True
            return ""
        self._qr = None
        if hasattr(client, "qr_login"):
            self._qr = await client.qr_login()
            return self._qr.url
        return ""

    async def qr_wait(self, timeout: float = 120) -> dict:
        if self._qr is None:
            return {"expired": True}
        try:
            await self._qr.wait(timeout)
        except SessionPasswordNeededError:
            return {"need_password": True}
        except asyncio.TimeoutError:
            return {"expired": True}
        except Exception as e:  # noqa: BLE001
            return {"error": friendly_error(e)}
        self._running = True
        self._expired = False
        return {"ok": True, **await self._profile()}

    async def qr_sign_in(self, password: str) -> dict:
        client = self._new_client()
        await client.sign_in(password=password)
        result = await self._profile()
        self._running = True
        self._expired = False
        return result

    async def _profile(self) -> dict:
        client = self._new_client()
        me = await client.get_me()
        return {
            "ok": True,
            "user_id": getattr(me, "id", 0),
            "username": getattr(me, "username", "") or "",
            "first_name": " ".join(x for x in (
                getattr(me, "first_name", "") or "",
                getattr(me, "last_name", "") or "") if x).strip(),
        }

    # ---------------- 链接预览与加入 ----------------
    async def preview_link(self, url: str) -> dict:
        """只查询，不加入：返回群名、类型、成员数、简介、是否已加入。"""
        client = self._new_client()
        if not await self._check_authorized(client):
            raise RuntimeError("账号登录已失效，请重新登录后再查看链接")
        kind, key = parse_link(url)
        if not kind:
            raise RuntimeError("这不是可识别的 Telegram 群组链接")
        info = {"url": normalize(url), "link_kind": kind, "title": "",
                "peer_type": "group", "peer_id": 0, "username": "",
                "members": 0, "about": "", "joined": False,
                "need_request": False, "expired": False, "blocked": "",
                "verified": False, "scam": False}
        if kind == "invite":
            try:
                res = await client(CheckChatInviteRequest(key))
            except (InviteHashExpiredError, InviteHashInvalidError):
                info["expired"] = True
                return info
            except ChannelPrivateError:
                info["blocked"] = "该链接对应的群组已限制访问"
                return info
            if isinstance(res, ChatInviteAlready):
                info.update(_chat_info(res.chat, joined=True))
                self._remember_chat(res.chat)
                return info
            if isinstance(res, ChatInvitePeek):
                info.update(_chat_info(res.chat, joined=False))
                return info
            if isinstance(res, ChatInvite):
                broadcast = bool(getattr(res, "broadcast", False))
                megagroup = bool(getattr(res, "megagroup", False))
                info.update({
                    "title": getattr(res, "title", "") or "",
                    "members": int(getattr(res, "participants_count", 0) or 0),
                    "about": getattr(res, "about", "") or "",
                    "need_request": bool(getattr(res, "request_needed", False)),
                    "peer_type": "channel" if broadcast else (
                        "group" if megagroup else "channel"),
                    "verified": bool(getattr(res, "verified", False)),
                    "scam": bool(getattr(res, "scam", False))
                    or bool(getattr(res, "fake", False)),
                })
                return info
            return info

        try:
            res = await client(ResolveUsernameRequest(key))
        except (UsernameNotOccupiedError, UsernameInvalidError):
            raise RuntimeError("找不到这个群组或频道，链接可能已失效")
        except FloodWaitError as e:
            raise RuntimeError(f"查询太频繁，请等待 {e.seconds} 秒后再试")
        chats = list(getattr(res, "chats", None) or [])
        users = list(getattr(res, "users", None) or [])
        if not chats and users:
            user = users[0]
            info.update(_user_info(user))
            try:
                full = await client(GetFullUserRequest(user))
                info["about"] = getattr(full.full_user, "about", "") or ""
            except Exception:  # noqa: BLE001
                log.info("读取用户简介失败，忽略")
            return info
        if not chats:
            info["blocked"] = "这个链接没有指向任何群组或用户"
            return info
        chat = chats[0]
        if isinstance(chat, types.Chat):
            joined = True  # 基础群只要出现就说明已经在里面
        else:
            joined = not bool(getattr(chat, "left", False)) and not bool(
                getattr(chat, "kicked", False))
        info.update(_chat_info(chat, joined=joined))
        info["need_request"] = bool(getattr(chat, "join_request", False))
        if joined:
            self._remember_chat(chat)
        return info

    async def join_link(self, url: str) -> dict:
        """真实加入：私有邀请用 hash 加入，公开群用用户名加入。"""
        client = self._new_client()
        if not await self._check_authorized(client):
            raise RuntimeError("账号登录已失效，请重新登录后再加入")
        kind, key = parse_link(url)
        if not kind:
            raise RuntimeError("这不是可识别的 Telegram 群组链接")
        if kind == "username":
            try:
                entity = await client.get_entity(key)
            except Exception:  # noqa: BLE001
                raise RuntimeError("找不到这个群组或频道，链接可能已失效")
            if _peer_type(entity) == "user":
                self._remember_chat(entity)
                return {"ok": True, "already": True, **_user_info(entity)}
            if isinstance(entity, types.Chat):
                return {"ok": True, "already": True, **_chat_info(entity, True)}
            if not bool(getattr(entity, "left", True)):
                return {"ok": True, "already": True, **_chat_info(entity, True)}
            try:
                await client(JoinChannelRequest(entity))
            except UserAlreadyParticipantError:
                return {"ok": True, "already": True, **_chat_info(entity, True)}
            except InviteRequestSentError:
                return {"ok": True, "pending": True, "title": _peer_title(entity)}
            except ChannelsTooMuchError:
                raise RuntimeError("这个账号加入的群组已达上限，请先退出一些不用的群")
            except ChannelPrivateError:
                raise RuntimeError("该群组已限制加入")
            except FloodWaitError as e:
                raise RuntimeError(f"操作过于频繁，请等待 {e.seconds} 秒后再试")
            entity = await client.get_entity(key)
            info = _chat_info(entity, joined=True)
            self._remember_chat(entity)
            return {"ok": True, **info}

        try:
            updates = await client(ImportChatInviteRequest(key))
        except UserAlreadyParticipantError:
            res = await client(CheckChatInviteRequest(key))
            chat = getattr(res, "chat", None)
            if chat is None:
                raise RuntimeError("这个账号已经在该群组里")
            info = _chat_info(chat, joined=True)
            self._remember_chat(chat)
            return {"ok": True, "already": True, **info}
        except InviteRequestSentError:
            return {"ok": True, "pending": True, "title": ""}
        except (InviteHashExpiredError, InviteHashInvalidError):
            raise RuntimeError("邀请链接已失效，请让对方重新生成")
        except UsersTooMuchError:
            raise RuntimeError("该群组人数已满，无法加入")
        except ChannelsTooMuchError:
            raise RuntimeError("这个账号加入的群组已达上限，请先退出一些不用的群")
        except ChannelPrivateError:
            raise RuntimeError("该账号被限制加入这个群组")
        except FloodWaitError as e:
            raise RuntimeError(f"操作过于频繁，请等待 {e.seconds} 秒后再试")
        chats = list(getattr(updates, "chats", None) or [])
        if not chats:
            raise RuntimeError("加入请求已发送，但 Telegram 没有返回群信息")
        chat = chats[0]
        info = _chat_info(chat, joined=True)
        self._remember_chat(chat)
        return {"ok": True, **info}

    def _remember_chat(self, entity):
        """加入成功后立刻写进本地会话列表，避免等下次同步才出现。"""
        if self.store is None:
            return
        try:
            self.store.upsert_chat(
                self.account_id, int(utils.get_peer_id(entity)),
                _peer_type(entity), _peer_title(entity),
                getattr(entity, "username", "") or "")
        except Exception:  # noqa: BLE001
            log.exception("写入新加入会话失败")

    # ---------------- 同步 ----------------
    async def sync_dialogs(self, limit: int = 100) -> int:
        client = self._new_client()
        if not await self._check_authorized(client):
            return 0
        try:
            dialogs = await client.get_dialogs(limit=int(limit or 100))
        except AUTH_ERRORS as e:
            self.mark_expired(e)
            return 0
        for d in dialogs:
            entity = d.entity
            peer_id = int(d.id)
            ptype = _peer_type(entity)
            last = d.message
            await self._save_dialog(peer_id, ptype, d.name, entity, d.unread_count, last)
        return len(dialogs)

    async def _save_dialog(self, peer_id: int, ptype: str, title: str, entity,
                           unread: int, last):
        if self.store is None:
            return
        self.store.upsert_chat(
            self.account_id, peer_id, ptype, title,
            getattr(entity, "username", "") or "", int(unread or 0),
            _fmt(getattr(last, "date", "")),
            (getattr(last, "message", "") or "")[:200],
            getattr(getattr(last, "sender", None), "first_name", "") or "")
        if last is not None:
            payload = self._msg_payload(last, peer_id, ptype, title,
                                        getattr(entity, "username", "") or "")
            self.store.save_history(payload, int(unread or 0))

    async def fetch_history(self, peer_id: int, limit: int = 60,
                            before_msg_id: int | None = None) -> list[dict]:
        client = self._new_client()
        kwargs = {"limit": int(limit or 60)}
        if before_msg_id:
            kwargs["max_id"] = int(before_msg_id)
        messages = await client.get_messages(peer_id, **kwargs)
        out = []
        for msg in messages:
            if msg is None:
                continue
            payload = self._msg_payload(msg, peer_id, "", "")
            if self.store is not None:
                self.store.save_history(payload)
            out.append(payload)
        return out

    async def send_text(self, peer_id: int, text: str) -> dict:
        client = self._new_client()
        if not await self._check_authorized(client):
            raise RuntimeError("账号登录已失效，请重新登录后再发送")
        try:
            msg = await client.send_message(peer_id, text)
        except AUTH_ERRORS as e:
            self.mark_expired(e)
            raise
        payload = self._msg_payload(msg, peer_id, "", "")
        if self.store is not None:
            info = self.store.ingest(payload)
            payload.update(info)
        return payload

    async def mark_read(self, peer_id: int):
        client = self._new_client()
        await client.send_read_acknowledge(peer_id)

    async def download(self, peer_id: int, msg_id: int) -> str:
        client = self._new_client()
        msg = await client.get_messages(peer_id, ids=int(msg_id))
        if msg is None or not getattr(msg, "media", None):
            raise RuntimeError("这条消息没有可下载的附件")
        kind, name, _ = _media_info(msg)
        safe = "".join(c for c in (name or f"{kind}_{msg_id}") if c.isalnum() or c in "._-") or "file"
        target = media_dir() / f"{self.account_id}_{msg_id}_{safe}"
        path = await client.download_media(msg, file=str(target))
        return str(path)

    # ---------------- 消息 ----------------
    def _msg_payload(self, msg, peer_id: int, ptype: str, title: str,
                     username: str = "") -> dict:
        media_type, media_name, media_size = _media_info(msg)
        sender = getattr(msg, "sender", None)
        sender_name = ""
        if sender is not None:
            sender_name = (getattr(sender, "first_name", "") or
                           getattr(sender, "title", "") or
                           getattr(sender, "username", "") or "")
        return {
            "account_id": self.account_id,
            "peer_id": int(peer_id),
            "peer_type": ptype,
            "title": title,
            "username": username,
            "msg_id": int(getattr(msg, "id", 0) or 0),
            "sender_id": getattr(sender, "id", None),
            "sender_name": sender_name,
            "is_out": 1 if getattr(msg, "out", False) else 0,
            "text": getattr(msg, "message", "") or "",
            "media_type": media_type,
            "media_name": media_name,
            "media_size": media_size,
            "msg_date": _fmt(getattr(msg, "date", "")),
        }

    async def _on_message(self, event):
        try:
            msg = event.message
            peer_id = int(event.chat_id or event.peer_id)
            chat = getattr(event, "chat", None)
            ptype = _peer_type(chat) if chat is not None else "user"
            title = _peer_title(chat) if chat is not None else ""
            username = getattr(chat, "username", "") or ""
            payload = self._msg_payload(msg, peer_id, ptype, title, username)
            if self.store is not None:
                payload.update(self.store.ingest(payload))
            self.notify("new_message", payload)
        except Exception as e:  # noqa: BLE001
            log.exception("处理新消息失败")
            self.notify("log", {"level": "error",
                                "message": f"处理新消息失败：{friendly_error(e)}"})
