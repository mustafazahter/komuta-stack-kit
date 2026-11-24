English · [Türkçe](tr/PROTOCOL.md)

# Bridge contract — protocol v1

All komuta-stack services speak this contract. `stack_kit` is its reference implementation. If you want to implement it in your own language (Node, Go…) this document is enough.

The raw `curl` examples below were run and verified on this machine while `examples/hello_stack.py` was running:

```bash
BRIDGE_TOKEN=dev-token-change-me-0123456789 HOOK_SECRET=hook-secret-change-me \
HTTP_HOST=127.0.0.1 HTTP_PORT=18765 PLUGINS_DIR=examples/plugins \
.venv/bin/python examples/hello_stack.py

T=dev-token-change-me-0123456789
U=http://127.0.0.1:18765
```

## 1. Environment variables

| Variable | Required | Meaning |
|---|---|---|
| `BRIDGE_TOKEN` | yes (if missing a random one is generated and written to the log once) | The shared secret of all protected endpoints. 32+ characters recommended. |
| `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP` | no (`false`) | `true` → the `confirmed:true` shortcut over HTTP is switched off. |
| `BRIDGE_ALLOW_ONESTEP_CONFIRM` | no (`false`) | `true` → the `confirmed:true` shortcut also works for confirmed tools with scope `trade`/`admin` (off by default). |
| `MCP_MAX_BATCH`, `MCP_MAX_RESPONSE_BYTES` | no (`100`, `1048576`) | Limits for JSON-RPC batch size and response size. |
| `HOOK_SECRET` | no | HMAC key of inbound webhooks. |
| `WEBHOOKS_OUT` | no | `url\|secret,url2\|secret2` — the addresses events are pushed to. |
| `WEBHOOKS_OUT_URL[_N]` + `WEBHOOKS_OUT_SECRET[_N]` | no | Split form (N = 2..9), added to the `WEBHOOKS_OUT` list. |
| `BRIDGES` | no | `name=url\|token,name2=local` — the other stacks this service will call. |
| `BRIDGE_<NAME>_URL` + `BRIDGE_<NAME>_TOKEN` | no | Split form; merges with `BRIDGES`, **the split form wins** on the same name. `BRIDGE_<NAME>_URL=local` is the local registry. The bridge name is the lower case of `<NAME>`. |
| `PLUGINS_DIR` | no (`plugins`) | Plugin folder. |
| `HTTP_HOST`, `HTTP_PORT` | no (`0.0.0.0`, `8080`) | Listen address. |

**Why the split form?** Komuta does not merge environment values (no interpolation); `valueFrom.service` gives only a URL/host, `valueFrom.secret` gives only a secret. A combined value such as `name=url|token` cannot be produced from the manifest; the kit merges the two parts itself (no entrypoint script needed). Example `komuta.yaml` fragment (same format as stack-spec `examples/iki-stack-kopru.yaml`; the full manifest and validation rules are there):

```yaml
env:
  - name: BRIDGE_MT5_URL
    valueFrom:
      service:
        stack: <provider-stack-name>
        name: <provider-service-name>
        property: url
  - name: BRIDGE_MT5_TOKEN
    sensitive: true
    valueFrom:
      secret: provider-bridge-token
```

## 2. Authentication

- `Authorization: Bearer <BRIDGE_TOKEN>` **or** `X-Bridge-Token: <BRIDGE_TOKEN>`.
- Constant-time comparison (`hmac.compare_digest`).
- Only `GET /health` is open. Everything else, the manifest included, is protected.
- After 10 authentication failures per IP in 60 s, requests whose identity **cannot be verified** get `429 rate_limited` (+ `Retry-After`) for 60 s; a valid token always passes. Bridge/MCP and hooks use separate counters.
- A token in the query string (`?token=`) is **not accepted**.

```bash
curl -s -o /dev/null -w "%{http_code}\n" $U/bridge/manifest     # 401
```

## 3. Endpoints

### `GET /health`

```bash
curl -s $U/health
# {"ok":true,"stack":"hello","version":"0.1.0"}
```

### `GET /bridge/manifest`

```bash
curl -s -H "Authorization: Bearer $T" $U/bridge/manifest
```

```json
{
  "protocol": 1,
  "stack": "hello",
  "version": "0.1.0",
  "tools": [
    {"name": "hello.greet", "description": "Birini selamlar / Greets someone",
     "input_schema": {"type": "object", "additionalProperties": false,
                      "properties": {"name": {"type": "string"}, "excited": {"type": "boolean", "default": false}},
                      "required": ["name"]},
     "confirm": false, "scope": "read"}
  ],
  "events": ["greeting.sent", "signal.received"],
  "commands": [{"name": "al", "help": "..."}],
  "hooks": ["ping", "tv"],
  "plugin_errors": [{"plugin": "bozuk.py", "error": "SyntaxError: ..."}]
}
```

`commands`, `hooks`, `plugin_errors` are informational for clients; a client that does not know them may ignore them.

### `POST /bridge/call/{name}`

Body: `{"args": {...}, "confirmed": false, "confirm_id": null, "idempotency_key": null}` (all optional; an empty body counts as `{}`). Limit: 1 MiB.

```bash
curl -s -X POST $U/bridge/call/hello.greet -H "X-Bridge-Token: $T" \
  -H 'Content-Type: application/json' -d '{"args":{"name":"Ada"}}'
# {"ok":true,"result":{"text":"Merhaba Ada."}}
```

Response shapes:

| Body | HTTP |
|---|---|
| `{"ok": true, "result": ...}` | 200 |
| `{"ok": false, "needs_confirmation": true, "confirm_id": "cf_...", "preview": ..., "expires_in": 120}` | 200 |
| `{"ok": false, "error": {"code": "...", "message": "..."}}` | 400/404/409/422/500/504 (code table: [API.md §11](API.md#11-errors-and-error-codes)) |

#### Timeout and `idempotency_key`

- If a tool exceeds its time limit: `504` + `{"ok": false, "error": {"code": "timeout", "message": "...outcome is unknown...", "outcome_unknown": true}}`. The operation **may have happened** (synchronous tools can finish in the background). Do not retry blindly without checking the state.
- For `trade`/`admin` tools send a top-level `idempotency_key` (1–200 characters). If the same key + the same tool + the same arguments arrive again within 10 min, the tool does not run again:
  - finished → the previous response + `"idempotent_replay": true` (same HTTP code);
  - still running → `409 in_progress` (`outcome_unknown: true`);
  - key with different arguments → `409 idempotency_conflict`.
- Ignored for `read` tools. Servers that do not know the field ignore it; it is backward compatible.

```bash
curl -s -X POST $U/bridge/call/hello.transfer -H "Authorization: Bearer $T" -H 'Content-Type: application/json' \
  -d '{"args":{"to":"bob","points":5},"confirm_id":"cf_...","idempotency_key":"transfer-bob-001"}'
# {"ok":true,"result":{...}}           second time: {"ok":true,"result":{...},"idempotent_replay":true}
# (hello.transfer has scope trade: first get a confirm_id with a preview; one step only with BRIDGE_ALLOW_ONESTEP_CONFIRM=1)
```

#### Confirmation flow (`confirm=True` tools)

1. First call → `needs_confirmation` + `confirm_id` + `preview`. The tool does **not run**.
2. Send `confirm_id` with the same arguments → the tool runs.
3. `confirm_id`: bound to the tool name + argument digest, **single use** (a failed attempt burns it too), 120 s.
4. Shortcut: a trusted caller can run it in one step with `"confirmed": true` (for confirmed tools with scope `trade`/`admin` this shortcut is **off** by default (two steps are mandatory); it opens only with `BRIDGE_ALLOW_ONESTEP_CONFIRM=1`. Confirmed tools with scope `read` work as before.); `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP=true` switches it off.

```bash
curl -s -X POST $U/bridge/call/hello.transfer -H "Authorization: Bearer $T" \
  -H 'Content-Type: application/json' -d '{"args":{"to":"bob","points":5}}'
# {"ok":false,"needs_confirmation":true,"confirm_id":"cf_...","preview":{...},"expires_in":120}

curl -s -X POST $U/bridge/call/hello.transfer -H "Authorization: Bearer $T" \
  -H 'Content-Type: application/json' -d '{"args":{"to":"bob","points":5},"confirm_id":"cf_..."}'
# {"ok":true,"result":{"to":"bob","points":5,"status":"done"}}
```

### `GET /bridge/events?since=<id>&limit=<n>`

An in-memory ring buffer (500 events by default). `limit` is 1–500 (default 100). `since` returns those **after** the given id; keep polling with `last_id`. If the process restarts the ids start again from 1.

```bash
curl -s -H "Authorization: Bearer $T" "$U/bridge/events?since=0"
# {"ok":true,"events":[{"id":1,"event":"greeting.sent","ts":1795107608.382,"stack":"hello","data":{"name":"Ada"}}],"last_id":1}
```

### `POST /hook/{name}` — inbound webhook

Authentication (any one is enough):

1. `X-Signature`, two forms:
   - recommended, replay-protected: `X-Timestamp: <unix s>` + `X-Signature: sha256=<hex(hmac_sha256(HOOK_SECRET, timestamp + "." + raw_body))>`, time ±300 s
   - v1: `X-Signature: sha256=<hex(hmac_sha256(HOOK_SECRET, raw_body))>` (replayable; switched off with `HOOK_REQUIRE_TIMESTAMP=true`)
2. `Authorization: Bearer <BRIDGE_TOKEN>` / `X-Bridge-Token`
3. `X-Stack-Timestamp` + `X-Stack-Signature` (another stack's outgoing webhook; key `HOOK_SECRET`; ±300 s)
4. Only on hooks opened with `@hook(..., body_secret_field="secret")`: `"secret": "<HOOK_SECRET>"` in the JSON body (removed before the handler; no replay protection; switched off with `HOOK_REQUIRE_TIMESTAMP=true`)

**Replay attack risk:** the v1 signature and the body secret carry no timestamp; a captured request can be sent again verbatim. Use the timestamped form if possible and write hook handlers to be idempotent (filter repeats by event/alert id; use `idempotency_key` for money movement).

Limits: body 256 KiB (413), handler 10 s (504, `outcome_unknown: true`). If the authentication is wrong the answer is 401 whether or not the hook exists.

```bash
BODY='{"hello":"world"}'
SIG=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac 'hook-secret-change-me' | sed 's/^.* //')
curl -s -X POST $U/hook/ping -H "X-Signature: sha256=$SIG" -H 'Content-Type: application/json' -d "$BODY"
# {"ok":true,"result":{"received":{"hello":"world"}}}

# replay-protected form
TS=$(date +%s)
SIG=$(printf '%s.%s' "$TS" "$BODY" | openssl dgst -sha256 -hmac 'hook-secret-change-me' | sed 's/^.* //')
curl -s -X POST $U/hook/ping -H "X-Timestamp: $TS" -H "X-Signature: sha256=$SIG" -H 'Content-Type: application/json' -d "$BODY"
# {"ok":true,"result":{"received":{"hello":"world"}}}
```

### `POST /mcp` — MCP (Streamable HTTP, JSON-RPC 2.0)

- A single endpoint, POST only. Responses are `application/json` (no SSE, no session). `GET /mcp` → 405.
- A Bearer token is required.
- A batch request has at most `MCP_MAX_BATCH` (100) items; the serialised response is at most `MCP_MAX_RESPONSE_BYTES` (1 MiB). Exceeding either gives `-32600` and HTTP 400.
- Methods: `initialize`, `notifications/initialized` (→ 202, no body), `ping`, `tools/list`, `tools/call`. Batch requests (arrays) are supported; an array made only of notifications → 202.
- Version: if the client's `protocolVersion` is supported it is returned as is (`2025-11-25`, `2025-06-18`, `2025-03-26`, `2024-11-05`), otherwise `2025-11-25`. If the `MCP-Protocol-Version` header carries an unsupported value → 400.
- Tool name: `.` → `_` (`hello.greet` → `hello_greet`), `^[a-zA-Z0-9_-]{1,64}$`.
- `confirm=True` tools are **always two steps**: the first call returns the text "CONFIRMATION REQUIRED - the tool was NOT executed" and a `_confirm_id`; the second call has the same arguments + `"_confirm_id"`. There is no `confirmed` shortcut over MCP.
- Error codes: `-32700` parse, `-32600` invalid request, `-32601` method not found, `-32602` invalid params / unknown tool, `-32603` internal error. Tool errors come back as `result.isError: true`.

```bash
H=(-H "Authorization: Bearer $T" -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream')

curl -s -X POST $U/mcp "${H[@]}" -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"curl","version":"1"}}}'
# {"jsonrpc":"2.0","id":1,"result":{"protocolVersion":"2025-06-18","capabilities":{"tools":{"listChanged":false}},"serverInfo":{"name":"hello","version":"0.1.0"},"instructions":"..."}}

curl -s -o /dev/null -w "%{http_code}\n" -X POST $U/mcp "${H[@]}" -d '{"jsonrpc":"2.0","method":"notifications/initialized"}'
# 202

curl -s -X POST $U/mcp "${H[@]}" -d '{"jsonrpc":"2.0","id":2,"method":"tools/list"}'
# {"jsonrpc":"2.0","id":2,"result":{"tools":[{"name":"hello_greet","title":"hello.greet","description":"...","inputSchema":{...},"annotations":{"readOnlyHint":true,...}}, ...]}}

curl -s -X POST $U/mcp "${H[@]}" -d '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"hello_greet","arguments":{"name":"Ada","excited":true}}}'
# {"jsonrpc":"2.0","id":3,"result":{"content":[{"type":"text","text":"{\n  \"text\": \"Merhaba Ada!\"\n}"}],"isError":false}}

curl -s -X POST $U/mcp "${H[@]}" -d '{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"hello_transfer","arguments":{"to":"bob","points":5}}}'
# ... "CONFIRMATION REQUIRED - the tool was NOT executed. ... \"_confirm_id\": \"cf_...\"" ...

curl -s -X POST $U/mcp "${H[@]}" -d '{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"hello_transfer","arguments":{"to":"bob","points":5,"_confirm_id":"cf_..."}}}'
# {"jsonrpc":"2.0","id":5,"result":{"content":[{"type":"text","text":"{\n  \"to\": \"bob\", ... \"status\": \"done\"\n}"}],"isError":false}}
```

## 4. Events and outgoing webhook

`emit("order.opened", data)` → ring buffer + every `WEBHOOKS_OUT` target:

```
POST <url>
Content-Type: application/json
User-Agent: stack-kit-webhook/1
X-Stack-Event: order.opened
X-Stack-Timestamp: 1795107608
X-Stack-Signature: sha256=<hex(hmac_sha256(secret, timestamp + "." + raw_body))>

{"id":1,"event":"order.opened","ts":1795107608.38,"stack":"mt5","data":{...}}
```

- 2xx is success. A network error (and unexpected client errors), 408, 429, 5xx → retried with exponential backoff (1, 2, 4, 8 s), **at most 5 attempts**; other 4xx are final failures.
- On shutdown it waits at most 5 s (`WEBHOOKS_DRAIN_TIMEOUT`); undeliverable events are logged.
- The queue is bounded (1000); when full a new event is dropped and counted.
- Receiver: checks that the timestamp is within ±300 s and that the signature matches (`stack_kit.verify_signature` or the standalone code in [RECIPES.md](RECIPES.md#5-verify-an-outgoing-webhook-signature)).

## 5. Client behaviour (`Bridges`)

- A remote manifest is cached for 60 s; for a tool that is not found it is refreshed once. A failed fetch is negatively cached for 15 s; if the tool's owner is known the other bridges are not waited for.
- `name=local` (or `BRIDGE_<NAME>_URL=local`) uses the registry in the same process.
- If two bridges offer the same tool name, a `name_conflict` error is raised; it never silently picks one.
- Network errors come back as results: `timeout`, `unreachable`, `remote_error`.

## 6. Compatibility

- The protocol number is `protocol: 1` in the manifest. Every backward-incompatible change raises the number.
- Adding a new field is compatible; clients must ignore fields they do not know.
