English · [Türkçe](tr/SECURITY.md)

# Security

## Threat model

A stack service may be exposed to the internet (Komuta `network.public: true`) and may carry money-moving tools. Assumptions:

- Every caller who knows `BRIDGE_TOKEN` is **fully authorised** (a single token, no roles). The `scope` field is informational, not an authorisation boundary.
- The network is protected by TLS (Komuta domain / reverse proxy). Use plain HTTP only on a local network.
- AI clients (MCP) can make mistakes or fall victim to prompt injection; therefore `confirm=True` tools over MCP are always two steps that require human approval.

## Protections provided

| Topic | Protection |
|---|---|
| Authentication | Bearer or `X-Bridge-Token`; constant-time via `hmac.compare_digest`. Only `/health` is open. A token in the query string is not accepted. |
| No token | A random 256-bit token is generated and written to the log **once**. It changes on every restart; set `BRIDGE_TOKEN` in production. |
| Brute force | 10 authentication failures per IP in 60 s → `429` for 60 s, only for requests whose identity cannot be verified; a valid token/signature always passes. Bridge/MCP and hook have separate counters (failures on one do not lock the other). |
| Body size | `/bridge/call` and `/mcp` 1 MiB, `/hook/*` 256 KiB; checked first by `Content-Length`, then counted while streaming. |
| Confirmation | `confirm_id` is bound to the tool name + argument digest, single use (a failed attempt burns it too), 120 s. Arguments cannot be changed after the preview. Always two steps over MCP. Infinite/NaN numbers are refused. |
| Timeout | A `timeout` response carries `outcome_unknown: true`: a synchronous tool may finish in the background. Use `idempotency_key` on money-moving calls; retrying with the same key does not perform the operation a second time and returns the real result (10 min, in memory). |
| Webhook inbound | HMAC-SHA256 (`X-Signature`), constant time; a ±300 s timestamp with `X-Timestamp` or in the stack→stack form. The hook name is not revealed without authentication (401, not 404). Handler time limit 10 s. Unauthenticated, excessively deep JSON gets 401 (not 500). |
| Webhook outbound | Every request is signed with a timestamp + HMAC; the receiver can reject replays. The queue is bounded. |
| Error leakage | Tool/hook exceptions go outward only as `internal_error` + a generic message. An `invalid_args` message contains the field name and the rule, not the value entered. FastAPI `/docs` and `/openapi.json` are closed. |
| Log | `create_app` and `TelegramBot` wrap the log record factory: every registered secret (`BRIDGE_TOKEN`, `HOOK_SECRET`, `WEBHOOKS_OUT` secrets, bridge tokens, `TELEGRAM_BOT_TOKEN`, values read with `secret()`) becomes `***` in messages and traces. httpx/httpcore INFO logs (the Telegram URL contains the token) are silenced. |
| Manifest | Contains no token, secret or environment value. Plugin error texts are masked too. |
| CLI | `doctor` prints only "set, N chars" for secrets; for URLs it shows only scheme+host+port (user name/password/query hidden). |
| Telegram | Chats outside `ALLOWED_CHAT_IDS` get an answer only to `/id` and `/start`. A confirmation button is accepted only from the chat that asked for the confirmation, from an allowed chat and from the **user** who sent the command (nobody else can approve in a group). Edited messages do not run commands. |

## Your responsibility

- **Keep secrets out of commits.** `.env` is in `.gitignore`; `.env.example` carries empty values. On Komuta provide secrets with `secrets` + `valueFrom.secret`.
- Generate tokens strongly: `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Keep `BRIDGE_TOKEN`, `HOOK_SECRET` and every `WEBHOOKS_OUT` secret different from each other.
- Every money-moving or irreversible tool must have `confirm=True`. Keep the `confirm` flag in place: in this project every money movement an AI starts must wait for approval.
- The HTTP `confirmed:true` shortcut is for trusted automations; for confirmed tools with scope `trade`/`admin` this shortcut is **off** by default (two steps are mandatory); it opens only with `BRIDGE_ALLOW_ONESTEP_CONFIRM=1`. Confirmed tools with scope `read` work as before.
- `run()` listens on `0.0.0.0` (all interfaces) by default: this is required for Komuta/containers. If you run it on your own machine/server, set `HTTP_HOST=127.0.0.1` (`doctor` warns, and an INFO log is written at startup).
- MCP batch requests are limited (`MCP_MAX_BATCH`, `MCP_MAX_RESPONSE_BYTES`): against memory-growth attacks.
- If you hand the bridge token to an AI or a third party, set `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP=true`.
- Plugins are your code and run in the same process with the same authority. Put only plugins you trust into the `plugins/` folder.
- Keep secrets out of tool return values and `ToolError` messages; they go to the caller verbatim. If you must log a value that contains a secret, call `register_secret(value)` first.
- **Replay attack:** the plain `X-Signature` (v1) and the body secret (`body_secret_field`) carry no timestamp; a captured request can be sent again. If the sender supports it use the `X-Timestamp` form, set `HOOK_REQUIRE_TIMESTAMP=true` where possible and write hook handlers to be idempotent (filter repeats by event id, use `idempotency_key` for money movement).
- Behind a reverse proxy all clients may appear to have the same IP; in that case the rate limit affects everyone together (tune it with `AUTH_FAIL_LIMIT`) and uvicorn may need the `--proxy-headers`/`forwarded_allow_ips` setting.

## Bridge gate (`BridgeGate`)

- `/bridge/*`, `/mcp`, `/hook/*` can be closed separately; a closed surface answers **404** (not 401: its existence is not leaked).
- Initial value: `BRIDGE_ENABLED` / `MCP_ENABLED` / `HOOKS_ENABLED` (if given) → persistent state `DATA_DIR/bridge-gate.json` (mode 600) → default (all open).
- The bridge token produced with the gate (48 characters, cryptographically random) is shown **only once**; only `sha256(salt:token)` is stored in the file, and verification is constant time. The env `BRIDGE_TOKEN` stays valid at the same time. Rotation invalidates the old one.
- The hook secret produced with the gate is shown once; because HMAC verification needs the key itself, it is stored in plain text in the file (mode 600) and is never returned in any output.
- If no surface is open and there is no env token, a random token is **not generated**; while a gate token exists, a per-process generated token (the one written to the log) is treated as invalid.
- Every change is written to the audit record in the file (time, who, action).
- Management: Python API (`app.state.gate`), CLI `python -m stack_kit gate ...`, the optional panel `komuta-stack-ui`.

## Good to know

- Access works with a single token: every caller who has it is fully authorised, and `scope` is informational. Give `BRIDGE_TOKEN` only to callers you fully trust.
- Confirmation ids, idempotency records, the event buffer and rate-limit counters live in each replica's own memory (each replica asks for its own confirmation). Run stacks that use the confirmation flow as a single replica.
- `/mcp` protects against DNS rebinding with the mandatory Bearer token (rather than the `Origin` header).
- Log masking covers every record that passes through the standard `logging`; write output that may contain a secret with `logging`, not `print()`.

## Reporting

If you find a vulnerability, report it privately to the repository owner before opening a public issue.
