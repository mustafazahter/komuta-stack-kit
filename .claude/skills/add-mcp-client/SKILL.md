---
name: add-mcp-client
description: Check a stack's /mcp endpoint with curl and add it to Claude Code or Claude Desktop. Use when someone wants Claude to use the stack's tools over MCP.
---

# Add /mcp to an MCP client

1. Verify the server (verified):
   ```bash
   T=dev-token-change-me-0123456789; U=http://127.0.0.1:8080
   H=(-H "Authorization: Bearer $T" -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream')
   curl -s -X POST $U/mcp "${H[@]}" -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"curl","version":"1"}}}'
   curl -s -X POST $U/mcp "${H[@]}" -d '{"jsonrpc":"2.0","id":2,"method":"tools/list"}'
   ```
2. Add it to the client (**not verified on this machine**; Claude Code / Desktop were not installed here):
   - Claude Code: `claude mcp add --transport http <name> https://<stack-address>/mcp --header "Authorization: Bearer <BRIDGE_TOKEN>"`
   - Claude Desktop: the `mcp-remote` configuration in `docs/RECIPES.md` §3.
3. Tool names have no dots (`hello.greet` → `hello_greet`). `confirm=True` tools first return a preview + `_confirm_id`; the second call must be made only with the user's approval.

Do not put the token in shared files or commits. For a token handed to an AI, `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP=true` is recommended on the server.
