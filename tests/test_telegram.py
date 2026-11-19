import asyncio
import json
import logging

import httpx
import pytest

from stack_kit import Stack, ToolError
from stack_kit.telegram import TelegramBot, command, split_message

from .conftest import build_demo_stack

BOT_TOKEN = "123456:FAKE-telegram-token-xyz"
ALLOWED = 1001
STRANGER = 2002


class FakeTelegram:
    """Minimal Bot API double driven through httpx.MockTransport."""

    def __init__(self):
        self.updates: asyncio.Queue = asyncio.Queue()
        self.calls: list[tuple[str, dict]] = []
        self.next_message_id = 100
        self.script: list = []  # queued special responses for getUpdates
        self.update_id = 0

    def push_text(self, chat_id: int, text: str) -> None:
        self.update_id += 1
        self.updates.put_nowait({"update_id": self.update_id, "message": {
            "message_id": self.update_id, "chat": {"id": chat_id}, "from": {"id": chat_id}, "text": text}})

    def push_callback(self, chat_id: int, data: str, message_id: int = 1, user_id: int | None = None) -> None:
        self.update_id += 1
        self.updates.put_nowait({"update_id": self.update_id, "callback_query": {
            "id": f"cq{self.update_id}", "data": data, "from": {"id": chat_id if user_id is None else user_id},
            "message": {"message_id": message_id, "chat": {"id": chat_id}}}})

    def sent(self, method: str = "sendMessage") -> list[dict]:
        return [p for m, p in self.calls if m == method]

    async def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path.startswith(f"/bot{BOT_TOKEN}/")
        method = request.url.path.rsplit("/", 1)[1]
        payload = json.loads(request.content or b"{}")
        self.calls.append((method, payload))
        if method == "getUpdates":
            if self.script:
                item = self.script.pop(0)
                if isinstance(item, Exception):
                    raise item
                return item
            try:
                first = await asyncio.wait_for(self.updates.get(), 0.05)
            except asyncio.TimeoutError:
                return httpx.Response(200, json={"ok": True, "result": []})
            batch = [first]
            while not self.updates.empty():
                batch.append(self.updates.get_nowait())
            return httpx.Response(200, json={"ok": True, "result": batch})
        if method == "sendMessage":
            self.next_message_id += 1
            return httpx.Response(200, json={"ok": True, "result": {
                "message_id": self.next_message_id, "chat": {"id": payload["chat_id"]}, "text": payload["text"]}})
        return httpx.Response(200, json={"ok": True, "result": True})


async def wait_for(cond, timeout=3.0):
    for _ in range(int(timeout / 0.01)):
        if cond():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("condition not met")


def make_bot(fake: FakeTelegram, stack: Stack, allowed=(ALLOWED,), **kw) -> TelegramBot:
    return TelegramBot(BOT_TOKEN, allowed_chat_ids=list(allowed), stack=stack, poll_timeout=1,
                       transport=httpx.MockTransport(fake.handler), backoff_base=0.01, conflict_delay=0.01, **kw)


def texts(fake, chat_id=None):
    return [p["text"] for p in fake.sent() if chat_id is None or p["chat_id"] == chat_id]


def test_split_message():
    assert split_message("abc") == ["abc"]
    long = "\n".join(["x" * 100] * 100)  # 10099 chars
    parts = split_message(long)
    assert all(len(p) <= 4096 for p in parts) and len(parts) == 3
    assert "".join(parts).replace("\n", "") == long.replace("\n", "")
    nospace = "y" * 9000
    assert [len(p) for p in split_message(nospace)] == [4096, 4096, 808]


@pytest.mark.anyio
async def test_allowlist_empty_only_id_and_start():
    fake = FakeTelegram()
    stack = Stack("s")

    @stack.command("secret", help="hidden")
    async def secret_cmd(ctx):
        await ctx.reply("SHOULD NOT SEND")

    bot = make_bot(fake, stack, allowed=())
    task = asyncio.create_task(bot.run())
    fake.push_text(STRANGER, "/secret")
    fake.push_text(STRANGER, "/help")
    fake.push_text(STRANGER, "/id")
    fake.push_text(STRANGER, "/start")
    await wait_for(lambda: len(fake.sent()) >= 2)
    await asyncio.sleep(0.1)
    await bot.aclose()
    await task
    out = texts(fake)
    assert len(out) == 2
    assert f"Chat ID: {STRANGER}" in out[0] or f"Chat ID: {STRANGER}" in out[1]
    assert any("not authorized" in t for t in out)
    assert not any("SHOULD NOT SEND" in t for t in out)


@pytest.mark.anyio
async def test_commands_help_messages_and_errors():
    fake = FakeTelegram()
    stack = Stack("s")
    seen = {}

    @stack.command("al", help="Alış emri / buy")
    async def al(ctx):
        seen["args"] = ctx.args
        seen["arg_text"] = ctx.arg_text
        return f"ok {' '.join(ctx.args)}"

    @stack.command("boom")
    def boom(ctx):
        raise RuntimeError(f"crash with {BOT_TOKEN}")

    @stack.command("nope")
    async def nope(ctx):
        raise ToolError("piyasa kapalı")

    bot = make_bot(fake, stack)

    @bot.on_message
    async def chat(ctx):
        await ctx.reply(f"echo: {ctx.text}")

    task = asyncio.create_task(bot.run())
    fake.push_text(ALLOWED, "/al@MyBot XAUUSD 0.1  sl 10")
    fake.push_text(ALLOWED, "/help")
    fake.push_text(ALLOWED, "/unknown")
    fake.push_text(ALLOWED, "merhaba")
    fake.push_text(ALLOWED, "/boom")
    fake.push_text(ALLOWED, "/nope")
    fake.push_text(STRANGER, "/al X")
    fake.push_text(STRANGER, "hello")
    await wait_for(lambda: len(fake.sent()) >= 6)
    await asyncio.sleep(0.1)
    await bot.aclose()
    await task
    out = texts(fake, ALLOWED)
    assert seen["args"] == ["XAUUSD", "0.1", "sl", "10"] and seen["arg_text"] == "XAUUSD 0.1  sl 10"
    assert "ok XAUUSD 0.1 sl 10" in out
    help_text = next(t for t in out if "/al" in t and "/help" in t)
    assert "Alış emri / buy" in help_text and "/id" in help_text
    assert any("Unknown command" in t for t in out)
    assert "echo: merhaba" in out
    assert any("failed" in t for t in out) and not any(BOT_TOKEN in t for t in out)
    assert "⚠️ piyasa kapalı" in out
    assert texts(fake, STRANGER) == []
    assert fake.sent("setMyCommands")[0]["commands"][0] == {"command": "al", "description": "Alış emri / buy"}


@pytest.mark.anyio
async def test_run_tool_with_inline_confirmation():
    fake = FakeTelegram()
    stack = build_demo_stack("mt5")
    results = []

    @stack.command("buy")
    async def buy(ctx):
        results.append(await ctx.run_tool("demo.buy", {"symbol": ctx.args[0]}))

    bot = make_bot(fake, stack)
    task = asyncio.create_task(bot.run())

    async def press(answer: str, chat=ALLOWED):
        await wait_for(lambda: any("reply_markup" in p for p in fake.sent()))
        msg = [p for p in fake.sent() if "reply_markup" in p][-1]
        data = msg["reply_markup"]["inline_keyboard"][0][0 if answer == "y" else 1]["callback_data"]
        fake.calls.clear()
        fake.push_callback(chat, data)
        return data

    fake.push_text(ALLOWED, "/buy XAUUSD")
    await press("y")
    await wait_for(lambda: len(results) == 1)
    assert results[0] == {"ok": True, "result": {"bought": "XAUUSD", "lot": 0.1}}
    assert fake.sent("answerCallbackQuery")[0]["text"] == "Onaylandı"

    fake.push_text(ALLOWED, "/buy EURUSD")
    await press("n")
    await wait_for(lambda: len(results) == 2)
    assert results[1]["error"]["code"] == "cancelled"
    assert stack.event_log.last_id == 1  # only the confirmed order ran

    # a button press from another chat is rejected and does not resolve the confirmation
    fake.push_text(ALLOWED, "/buy GBPUSD")
    data = await press("y", chat=STRANGER)
    await wait_for(lambda: fake.sent("answerCallbackQuery"))
    assert "Geçersiz" in fake.sent("answerCallbackQuery")[0]["text"]
    assert len(results) == 2
    fake.push_callback(ALLOWED, data)
    await wait_for(lambda: len(results) == 3)
    assert results[2]["ok"] is True
    await bot.aclose()
    await task


@pytest.mark.anyio
async def test_confirm_timeout():
    fake = FakeTelegram()
    bot = make_bot(fake, Stack("s"), confirm_timeout=0.05)
    assert await bot.ask_confirm(ALLOWED, "sure?") is False
    assert any("expired" in t for t in texts(fake))
    await bot.aclose()


@pytest.mark.anyio
async def test_resilience_and_token_never_logged(caplog):
    caplog.set_level(logging.DEBUG)
    fake = FakeTelegram()
    fake.script = [
        httpx.ConnectError(f"connection to https://api.telegram.org/bot{BOT_TOKEN}/getUpdates failed"),
        httpx.Response(409, json={"ok": False, "error_code": 409, "description": "Conflict: terminated by other getUpdates"}),
        httpx.Response(429, json={"ok": False, "error_code": 429, "description": "Too Many Requests",
                                  "parameters": {"retry_after": 0}}),
        httpx.Response(502, text="bad gateway"),
    ]
    stack = Stack("s")

    @stack.command("ping")
    async def ping(ctx):
        logging.getLogger("plugin").info("token is %s", BOT_TOKEN)  # even careless plugins are redacted
        await ctx.reply("pong")

    bot = make_bot(fake, stack)
    task = asyncio.create_task(bot.run())
    fake.push_text(ALLOWED, "/ping")
    await wait_for(lambda: "pong" in texts(fake))
    await bot.aclose()
    await task
    assert "pong" in texts(fake)
    messages = " ".join(r.getMessage() for r in caplog.records) + caplog.text
    assert "409" in messages and "flood" in messages and "ConnectError" in messages
    assert BOT_TOKEN not in messages
    assert "FAKE-telegram-token" not in repr(bot)


@pytest.mark.anyio
async def test_invalid_token_stops(caplog):
    fake = FakeTelegram()
    fake.script = [httpx.Response(401, json={"ok": False, "error_code": 401, "description": "Unauthorized"})]
    bot = make_bot(fake, Stack("s"), set_commands=False)
    await asyncio.wait_for(bot.run(), 2)
    assert "rejected the bot token" in caplog.text and BOT_TOKEN not in caplog.text
    await bot.aclose()


@pytest.mark.anyio
async def test_long_messages_are_chunked():
    fake = FakeTelegram()
    bot = make_bot(fake, Stack("s"))
    await bot.send(ALLOWED, "z" * 9000)
    assert [len(p["text"]) for p in fake.sent()] == [4096, 4096, 808]
    await bot.aclose()


def test_env_configuration(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", BOT_TOKEN)
    monkeypatch.setenv("ALLOWED_CHAT_IDS", "1, -1002")
    bot = TelegramBot(stack=Stack("s"))
    assert bot.allowed_chat_ids == {1, -1002}
    assert bot.token == BOT_TOKEN
    monkeypatch.setenv("ALLOWED_CHAT_IDS", "abc")
    with pytest.raises(ValueError):
        TelegramBot(stack=Stack("s"))


def test_module_level_command_registers_on_current_stack():
    from stack_kit import use_stack

    s = Stack("c")
    with use_stack(s):
        @command("hi", help="selam")
        async def hi(ctx):
            pass
    assert s.manifest()["commands"] == [{"name": "hi", "help": "selam"}]
