English · [Türkçe](tr/RECIPES.md)

# Recipes

If a recipe carries a "verified" note, the commands were run on this machine. Places that say "not verified on this machine" (Claude Desktop, the n8n UI) could not be tried because that program is not installed here; the format follows the documentation of the tool in question.

Variables used in the examples:

```bash
T=dev-token-change-me-0123456789          # BRIDGE_TOKEN
U=http://127.0.0.1:18765                   # stack address
```

Contents

1. [Call a tool from n8n](#1-call-a-tool-from-n8n)
2. [Receive a TradingView alert](#2-receive-a-tradingview-alert)
3. [Add `/mcp` to Claude Desktop / Claude Code](#3-add-mcp-to-claude-desktop--claude-code)
4. [Push events out (`WEBHOOKS_OUT`)](#4-push-events-out-webhooks_out)
5. [Verify an outgoing webhook signature](#5-verify-an-outgoing-webhook-signature)
6. [Bridge two stacks (`BRIDGES` / `BRIDGE_<NAME>_URL`)](#6-bridge-two-stacks)
7. [Read events by polling](#7-read-events-by-polling)
8. [Telegram command + button confirmation](#8-telegram-command--button-confirmation)

---

## 1. Call a tool from n8n

n8n **HTTP Request** node (not verified on this machine; node settings):

| Field | Value |
|---|---|
| Method | `POST` |
| URL | `https://<stack-address>/bridge/call/hello.greet` |
| Authentication | Generic Credential → Header Auth: Name `Authorization`, Value `Bearer <BRIDGE_TOKEN>` |
| Send Body | JSON: `{"args": {"name": "{{ $json.name }}"}}` |

The raw form of the same request (verified):

```bash
curl -s -X POST $U/bridge/call/hello.greet -H "Authorization: Bearer $T" \
  -H 'Content-Type: application/json' -d '{"args":{"name":"Ada"}}'
# {"ok":true,"result":{"text":"Merhaba Ada."}}
```

There are two ways to run a money-moving (`confirm=True`) tool from n8n:

- **Two steps (recommended):** after an approval step (e.g. a Telegram/Slack approval), send the `confirm_id` from the first response back with the same arguments.
- **One step:** add `"confirmed": true` to the body (for confirmed tools with scope `trade`/`admin` this shortcut is **off** by default (two steps are mandatory); it opens only with `BRIDGE_ALLOW_ONESTEP_CONFIRM=1`. Confirmed tools with scope `read` work as before.). Do this only if the flow itself already contains an approval. If the server has `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP=true` this shortcut does not work.

## 2. Receive a TradingView alert

TradingView cannot set HTTP headers; so the secret comes inside the JSON body and only a hook that explicitly allows it accepts it. Ready-made plugin: [`examples/plugins/tradingview.py`](../examples/plugins/tradingview.py).

```python
@hook("tv", body_secret_field="secret")
def tradingview(req): ...
```

TradingView settings:

- Webhook URL: `https://<stack-address>/hook/tv`
- Message: `{"secret": "<HOOK_SECRET>", "ticker": "{{ticker}}", "action": "buy", "price": {{close}}}`

Local trial (verified):

```bash
BRIDGE_TOKEN=$T HOOK_SECRET=hook-secret-change-me HTTP_HOST=127.0.0.1 HTTP_PORT=18765 \
PLUGINS_DIR=examples/plugins .venv/bin/python examples/hello_stack.py &

curl -s -X POST $U/hook/tv -H 'Content-Type: application/json' \
  -d '{"secret":"hook-secret-change-me","ticker":"XAUUSD","action":"buy","price":2004.5}'
# {"ok":true,"result":{"accepted":true}}
```

> The secret in the body is protected by TLS but sits in plain text in your TradingView account. Use `HOOK_SECRET` only for this job and keep it different from `BRIDGE_TOKEN`.

## 3. Add `/mcp` to Claude Desktop / Claude Code

The server speaks MCP Streamable HTTP and requires `Authorization: Bearer`. The manual handshake was verified with curl in [PROTOCOL.md](PROTOCOL.md#post-mcp--mcp-streamable-http-json-rpc-20). The client configurations are **not verified on this machine** (Claude Desktop/Claude Code are not installed here):

**Claude Code** (with HTTP transport and header support):

```bash
claude mcp add --transport http hello https://<stack-address>/mcp --header "Authorization: Bearer <BRIDGE_TOKEN>"
```

**Claude Desktop** (`claude_desktop_config.json`; through the `mcp-remote` bridge to a remote server):

```json
{
  "mcpServers": {
    "hello": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "https://<stack-address>/mcp", "--header", "Authorization:${AUTH_HEADER}"],
      "env": { "AUTH_HEADER": "Bearer <BRIDGE_TOKEN>" }
    }
  }
}
```

The tools show up as `hello_greet`, `hello_transfer`. For `confirm=True` tools Claude first gets a preview; to run it, it calls a second time with `_confirm_id` and your approval.

## 4. Push events out (`WEBHOOKS_OUT`)

```python
from stack_kit import emit
emit("order.opened", {"ticket": 42, "symbol": "XAUUSD"})
```

Provide the targets through the environment:

```bash
WEBHOOKS_OUT='https://n8n.example/webhook/stack|whsec-1,https://other.example/in|whsec-2'
# On Komuta (no interpolation) the split form:
WEBHOOKS_OUT_URL=https://n8n.example/webhook/stack
WEBHOOKS_OUT_SECRET=whsec-1          # via valueFrom.secret
WEBHOOKS_OUT_URL_2=https://other.example/in
WEBHOOKS_OUT_SECRET_2=whsec-2
```

End-to-end trial (verified): a receiver written with the standard library + the example stack.

```bash
RECEIVER_SECRET=whsec-change-me .venv/bin/python examples/webhook_receiver.py &
BRIDGE_TOKEN=$T HOOK_SECRET=hook-secret-change-me HTTP_HOST=127.0.0.1 HTTP_PORT=18765 \
PLUGINS_DIR=examples/plugins WEBHOOKS_OUT='http://127.0.0.1:9000/events|whsec-change-me' \
.venv/bin/python examples/hello_stack.py &

curl -s -X POST $U/bridge/call/hello.greet -H "Authorization: Bearer $T" \
  -H 'Content-Type: application/json' -d '{"args":{"name":"Ada"}}'
# output of the receiver:  verified greeting.sent #1: {'name': 'Ada'}
```

## 5. Verify an outgoing webhook signature

Signature: `X-Stack-Signature = "sha256=" + hex(hmac_sha256(secret, X-Stack-Timestamp + "." + raw_body))`. Use the **raw body** (parsing the JSON and writing it back breaks the signature) and check the timestamp (replay).

**Python, with stack_kit:**

```python
from stack_kit import verify_signature

ok = verify_signature(secret, raw_body, headers["X-Stack-Timestamp"], headers["X-Stack-Signature"])
```

**Python, dependency-free:** `verify()` in [`examples/webhook_receiver.py`](../examples/webhook_receiver.py) (verified).

**Node.js / n8n Code node** (the function was verified with Node 22; to reach the raw body inside n8n turn on the "Raw Body" option in the Webhook node):

```javascript
const crypto = require("crypto");

function verifyStackSignature(secret, rawBody, timestamp, signature, toleranceSec = 300) {
  const ts = parseInt(timestamp, 10);
  if (!Number.isFinite(ts) || Math.abs(Date.now() / 1000 - ts) > toleranceSec) return false;
  const expected = "sha256=" + crypto.createHmac("sha256", secret).update(`${ts}.`).update(rawBody).digest("hex");
  const a = Buffer.from(expected), b = Buffer.from(signature || "");
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}
```

## 6. Bridge two stacks

On the consuming stack:

```bash
# Single variable (when running by hand):
BRIDGES='mt5=http://mt5-trader:8080|<mt5-BRIDGE_TOKEN>'
# On Komuta the split form (merges with BRIDGES, the split form wins on the same name):
BRIDGE_MT5_URL=http://mt5-trader:8080      # valueFrom.service ... property: url
BRIDGE_MT5_TOKEN=<mt5-BRIDGE_TOKEN>        # valueFrom.secret
```

```python
from stack_kit import Bridges

bridges = Bridges.from_env()
tools = await bridges.tools()                       # [{"name": "mt5.buy", ..., "bridge": "mt5"}, ...]
r = await bridges.call("mt5.buy", {"symbol": "XAUUSD", "lot": 0.01})
if r.get("needs_confirmation"):
    # show r["preview"] to the user; if approved:
    r = await bridges.call("mt5.buy", {"symbol": "XAUUSD", "lot": 0.01}, confirm_id=r["confirm_id"])
```

To combine two stacks **in a single service**, load both in the same process and set `BRIDGES=mt5=local` (or `BRIDGE_MT5_URL=local`); calls never leave the process.

To check the bridges (prints no token, verified):

```bash
BRIDGE_MT5_URL=http://mt5-trader:8080 BRIDGE_MT5_TOKEN=xxxxxxxxxxxx .venv/bin/python -m stack_kit doctor
# [ok] BRIDGES (+ BRIDGE_<NAME>_URL/_TOKEN): 1
#        - mt5 = http://mt5-trader:8080, token set
```

## 7. Read events by polling

For a system that cannot receive webhooks (verified):

```bash
curl -s -H "Authorization: Bearer $T" "$U/bridge/events?since=0&limit=100"
# {"ok":true,"events":[...],"last_id":2}
# on the next request use since=<last_id>
```

The buffer lives in memory (500 events by default) and resets on restart; use `WEBHOOKS_OUT` if you need a durable record.

## 8. Telegram command + button confirmation

[`examples/telegram_bot.py`](../examples/telegram_bot.py):

```python
@command("sifirla", help="Sayacı sıfırlar: /sifirla <ad>")
async def sifirla(ctx):
    result = await ctx.run_tool("tgdemo.reset", {"counter": ctx.args[0]})   # confirm / cancel buttons
    return result["result"] if result["ok"] else f"İşlem yapılmadı: {result['error']['message']}"
```

If you do not know your chat id, leave `ALLOWED_CHAT_IDS` empty and send `/id` to the bot; add the number it returns to `ALLOWED_CHAT_IDS`. The Telegram API is faked with `httpx.MockTransport` in the tests; it was not tried with a real bot on this machine.
