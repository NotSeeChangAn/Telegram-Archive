"""群链接识别、解析与加入节流测试。"""
from __future__ import annotations

import pytest

from tgarchive.telegram.links import find_links, normalize, parse_link
from tgarchive.telegram.manager import Manager
from tgarchive.store import Store


def test_find_links_private_and_public():
    text = ("拉你进群 https://t.me/+AbCdEf123456 还有 t.me/joinchat/XyZ12345 "
            "和 telegram.me/somegroup。")
    raw = [item[2] for item in find_links(text)]
    assert raw == ["https://t.me/+AbCdEf123456", "t.me/joinchat/XyZ12345",
                   "telegram.me/somegroup"]


def test_find_links_strips_trailing_punctuation():
    links = find_links("看这个 https://t.me/+AbCdEf123456，谢谢")
    assert links[0][2] == "https://t.me/+AbCdEf123456"


def test_find_links_keeps_query_string():
    links = find_links("这是邀请 https://t.me/soso?start=a_5493151958\n[other] (21.1 KB)")
    assert links[0][2] == "https://t.me/soso?start=a_5493151958"
    assert links[0][3] == "https://t.me/soso?start=a_5493151958"


def test_find_links_right_after_chinese_text():
    assert [i[2] for i in find_links("进群看https://t.me/+AbCdEf123456吧")] \
        == ["https://t.me/+AbCdEf123456"]
    assert [i[2] for i in find_links("问一下@yonghumyong")] == ["@yonghumyong"]


def test_find_links_ignores_plain_url():
    assert [i[2] for i in find_links("https://example.com/t.me/abc")] == []


def test_find_mentions_as_user_links():
    items = find_links("找 @soso 或者 @yonghumyong 都行")
    assert [i[2] for i in items] == ["@soso", "@yonghumyong"]
    assert [i[3] for i in items] == ["https://t.me/soso",
                                     "https://t.me/yonghumyong"]


def test_find_links_skips_email_like_mentions():
    assert find_links("发到 abc@example.com 就行") == []


def test_parse_link_kinds():
    assert parse_link("https://t.me/+AbCdEf123456") == ("invite", "AbCdEf123456")
    assert parse_link("t.me/joinchat/XyZ12345") == ("invite", "XyZ12345")
    assert parse_link("https://t.me/somegroup") == ("username", "somegroup")
    assert parse_link("t.me/somegroup/12") == ("username", "somegroup")
    assert parse_link("https://example.com") == ("", "")
    assert parse_link("https://t.me/soso?start=a_5493151958") == ("username", "soso")
    assert parse_link("t.me/+AbCdEf123456/?x=1") == ("invite", "AbCdEf123456")
    assert parse_link("tg://resolve?domain=soso") == ("username", "soso")
    assert parse_link("tg://join?invite=AbCdEf123456") == ("invite", "AbCdEf123456")


def test_normalize_url():
    assert normalize("t.me/+abc") == "https://t.me/+abc"
    assert normalize("https://t.me/+abc") == "https://t.me/+abc"


class _FakeWorker:
    def __init__(self):
        self.calls = 0

    async def join_link(self, url):
        self.calls += 1
        return {"ok": True, "title": "测试群", "peer_id": -100123, "peer_type": "channel"}


def test_join_link_throttle(tmp_path):
    store = Store(tmp_path / "t.db")
    m = Manager(store, {}, lambda *a, **k: None)
    worker = _FakeWorker()
    m.handles[1] = worker
    m.submit = lambda coro, timeout=90: _run(coro)

    first = m.join_link(1, "https://t.me/+AbCdEf123456")
    assert first["ok"] and worker.calls == 1
    with pytest.raises(RuntimeError, match="太快"):
        m.join_link(1, "https://t.me/+AbCdEf123456")
    assert worker.calls == 1
    store.close()


def test_join_link_hourly_cap(tmp_path):
    store = Store(tmp_path / "t.db")
    m = Manager(store, {}, lambda *a, **k: None)
    m.handles[1] = _FakeWorker()
    m.submit = lambda coro, timeout=90: _run(coro)
    m.JOIN_COOLDOWN = 0
    for _ in range(m.JOIN_PER_HOUR):
        assert m.join_link(1, "https://t.me/+AbCdEf123456")["ok"]
    with pytest.raises(RuntimeError, match="一小时内"):
        m.join_link(1, "https://t.me/+AbCdEf123456")
    store.close()


def _run(coro):
    import asyncio
    return asyncio.new_event_loop().run_until_complete(coro)
