---
name: add-mcp-client
description: Check a stack's /mcp endpoint with curl and add it to Claude Code or Claude Desktop. Use when someone wants Claude to use the stack's tools over MCP.
---

# /mcp'yi bir MCP istemcisine ekle

1. Sunucuyu doğrula (doğrulandı):
   ```bash
   T=dev-token-change-me-0123456789; U=http://127.0.0.1:8080
   H=(-H "Authorization: Bearer $T" -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream')
   curl -s -X POST $U/mcp "${H[@]}" -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"curl","version":"1"}}}'
   curl -s -X POST $U/mcp "${H[@]}" -d '{"jsonrpc":"2.0","id":2,"method":"tools/list"}'
   ```
2. İstemciye ekle (**bu makinede doğrulanmadı**; Claude Code / Desktop burada kurulu değildi):
   - Claude Code: `claude mcp add --transport http <ad> https://<stack-adresi>/mcp --header "Authorization: Bearer <BRIDGE_TOKEN>"`
   - Claude Desktop: `docs/RECIPES.md` §3'teki `mcp-remote` yapılandırması.
3. Araç adları noktasızdır (`hello.greet` → `hello_greet`). `confirm=True` araçlar önce önizleme + `_confirm_id` döner; ikinci çağrı yalnız kullanıcı onayıyla yapılmalı.

Token'ı paylaşılan dosyalara/commit'e koyma. AI'ya verilen token için sunucuda `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP=true` önerilir.
