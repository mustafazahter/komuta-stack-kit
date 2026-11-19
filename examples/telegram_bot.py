"""HTTP bridge + Telegram bot in one process.

    TELEGRAM_BOT_TOKEN=... ALLOWED_CHAT_IDS=<your chat id> BRIDGE_TOKEN=... python examples/telegram_bot.py

Unknown chat id? Leave ALLOWED_CHAT_IDS empty, send /id to the bot, then set it.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stack_kit import configure, get_stack, run, tool
from stack_kit.telegram import TelegramBot, command

configure(name="tgdemo", version="0.1.0")


@tool("tgdemo.reset", "Sayaç sıfırla / reset counter", confirm=True, scope="admin")
def reset(counter: str) -> str:
    return f"{counter} sıfırlandı"


@command("sifirla", help="Sayacı sıfırlar: /sifirla <ad>")
async def sifirla(ctx):
    if not ctx.args:
        return "Kullanım: /sifirla <ad>"
    result = await ctx.run_tool("tgdemo.reset", {"counter": ctx.args[0]})  # shows Confirm/Cancel buttons
    return result["result"] if result["ok"] else f"İşlem yapılmadı: {result['error']['message']}"


bot = TelegramBot()
get_stack().background(bot.run)
get_stack().on_shutdown(bot.aclose)

if __name__ == "__main__":
    run()
