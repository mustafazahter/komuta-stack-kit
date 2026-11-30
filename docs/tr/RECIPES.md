[English](../RECIPES.md) · Türkçe

# Tarifler

Her tarifin altında "doğrulandı" notu varsa komutlar bu makinede çalıştırıldı. Claude Desktop ve n8n arayüzü tarifleri ilgili aracın belgelerine göredir; kendi kurulumunuzda doğrulayın.

Örneklerdeki değişkenler:

```bash
T=dev-token-change-me-0123456789          # BRIDGE_TOKEN
U=http://127.0.0.1:18765                   # stack adresi
```

İçindekiler

1. [n8n'den bir aracı çağırmak](#1-n8nden-bir-aracı-çağırmak)
2. [TradingView alarmını almak](#2-tradingview-alarmını-almak)
3. [Claude Desktop / Claude Code'a `/mcp` eklemek](#3-claude-desktop--claude-codea-mcp-eklemek)
4. [Olayları dışarı itmek (`WEBHOOKS_OUT`)](#4-olayları-dışarı-itmek-webhooks_out)
5. [Giden webhook imzasını doğrulamak](#5-giden-webhook-imzasını-doğrulama)
6. [İki stack'i köprülemek (`BRIDGES` / `BRIDGE_<AD>_URL`)](#6-iki-stacki-koprulemek)
7. [Olayları yoklayarak okumak](#7-olayları-yoklayarak-okumak)
8. [Telegram komutu + düğmeli onay](#8-telegram-komutu--düğmeli-onay)

---

## 1. n8n'den bir aracı çağırmak

n8n **HTTP Request** düğümü (düğüm ayarları n8n belgelerine göre; kendi n8n'inizde doğrulayın):

| Alan | Değer |
|---|---|
| Method | `POST` |
| URL | `https://<stack-adresi>/bridge/call/hello.greet` |
| Authentication | Generic Credential → Header Auth: Name `Authorization`, Value `Bearer <BRIDGE_TOKEN>` |
| Send Body | JSON: `{"args": {"name": "{{ $json.name }}"}}` |

Aynı isteğin ham hali (doğrulandı):

```bash
curl -s -X POST $U/bridge/call/hello.greet -H "Authorization: Bearer $T" \
  -H 'Content-Type: application/json' -d '{"args":{"name":"Ada"}}'
# {"ok":true,"result":{"text":"Merhaba Ada."}}
```

Para hareketi yapan (`confirm=True`) bir aracı n8n'den çalıştırmanın iki yolu var:

- **İki adım (önerilen):** ilk yanıttaki `confirm_id`'yi bir onay adımından (ör. Telegram/Slack onayı) sonra aynı argümanlarla geri gönderin.
- **Tek adım:** gövdeye `"confirmed": true` ekleyin (`scope` değeri `trade`/`admin` olan onaylı araçlarda bu kısayol varsayılan **kapalıdır** (iki adım zorunlu); yalnız `BRIDGE_ALLOW_ONESTEP_CONFIRM=1` ile açılır. `read` kapsamlı onaylı araçlarda eskisi gibi çalışır.). Bunu yalnız akışın kendisi zaten bir onay içeriyorsa yapın. Sunucuda `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP=true` ise iki adımlı yolu kullanın.

## 2. TradingView alarmını almak

TradingView gizli anahtarı JSON gövdenin içinde gönderir; yalnız buna açıkça izin veren hook kabul eder. Hazır plugin: [`examples/plugins/tradingview.py`](../../examples/plugins/tradingview.py).

```python
@hook("tv", body_secret_field="secret")
def tradingview(req): ...
```

TradingView ayarı:

- Webhook URL: `https://<stack-adresi>/hook/tv`
- Mesaj: `{"secret": "<HOOK_SECRET>", "ticker": "{{ticker}}", "action": "buy", "price": {{close}}}`

Yerelde deneme (doğrulandı):

```bash
BRIDGE_TOKEN=$T HOOK_SECRET=hook-secret-change-me HTTP_HOST=127.0.0.1 HTTP_PORT=18765 \
PLUGINS_DIR=examples/plugins .venv/bin/python examples/hello_stack.py &

curl -s -X POST $U/hook/tv -H 'Content-Type: application/json' \
  -d '{"secret":"hook-secret-change-me","ticker":"XAUUSD","action":"buy","price":2004.5}'
# {"ok":true,"result":{"accepted":true}}
```

> Gövdedeki gizli anahtar TLS ile korunur ama TradingView hesabınızda düz metin durur. `HOOK_SECRET`'ı yalnız bu iş için kullanın, `BRIDGE_TOKEN`'dan farklı tutun.

## 3. Claude Desktop / Claude Code'a `/mcp` eklemek

Sunucu MCP Streamable HTTP konuşur ve `Authorization: Bearer` ister. Elle el sıkışma [PROTOCOL.md](PROTOCOL.md#post-mcp--mcp-streamable-http-json-rpc-20) içinde curl ile doğrulandı. İstemci yapılandırmaları her istemcinin belgelerine göredir; ekledikten sonra **kendi makinenizde doğrulayın**:

**Claude Code** (HTTP aktarımı ve başlık desteğiyle):

```bash
claude mcp add --transport http hello https://<stack-adresi>/mcp --header "Authorization: Bearer <BRIDGE_TOKEN>"
```

**Claude Desktop** (`claude_desktop_config.json`; uzak sunucuya `mcp-remote` köprüsüyle):

```json
{
  "mcpServers": {
    "hello": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "https://<stack-adresi>/mcp", "--header", "Authorization:${AUTH_HEADER}"],
      "env": { "AUTH_HEADER": "Bearer <BRIDGE_TOKEN>" }
    }
  }
}
```

Araçlar `hello_greet`, `hello_transfer` adlarıyla görünür. `confirm=True` araçlarda Claude önce önizleme alır; çalıştırmak için sizin onayınızla `_confirm_id` ile ikinci kez çağırır.

## 4. Olayları dışarı itmek (`WEBHOOKS_OUT`)

```python
from stack_kit import emit
emit("order.opened", {"ticket": 42, "symbol": "XAUUSD"})
```

Hedefleri ortamla verin:

```bash
WEBHOOKS_OUT='https://n8n.example/webhook/stack|whsec-1,https://diger.example/in|whsec-2'
# Komuta'da parçalı biçim (her değer ayrı değişkende):
WEBHOOKS_OUT_URL=https://n8n.example/webhook/stack
WEBHOOKS_OUT_SECRET=whsec-1          # valueFrom.secret ile
WEBHOOKS_OUT_URL_2=https://diger.example/in
WEBHOOKS_OUT_SECRET_2=whsec-2
```

Uçtan uca deneme (doğrulandı): standart kütüphaneyle yazılmış alıcı + örnek stack.

```bash
RECEIVER_SECRET=whsec-change-me .venv/bin/python examples/webhook_receiver.py &
BRIDGE_TOKEN=$T HOOK_SECRET=hook-secret-change-me HTTP_HOST=127.0.0.1 HTTP_PORT=18765 \
PLUGINS_DIR=examples/plugins WEBHOOKS_OUT='http://127.0.0.1:9000/events|whsec-change-me' \
.venv/bin/python examples/hello_stack.py &

curl -s -X POST $U/bridge/call/hello.greet -H "Authorization: Bearer $T" \
  -H 'Content-Type: application/json' -d '{"args":{"name":"Ada"}}'
# alıcının çıktısı:  verified greeting.sent #1: {'name': 'Ada'}
```

## 5. Giden webhook imzasını doğrulama

İmza: `X-Stack-Signature = "sha256=" + hex(hmac_sha256(secret, X-Stack-Timestamp + "." + ham_gövde))`. **Ham gövdeyi** kullanın (JSON'u ayrıştırıp yeniden yazmak imzayı bozar) ve zaman damgasını kontrol edin (tekrar oynatma).

**Python, stack_kit ile:**

```python
from stack_kit import verify_signature

ok = verify_signature(secret, raw_body, headers["X-Stack-Timestamp"], headers["X-Stack-Signature"])
```

**Python, bağımlılıksız:** [`examples/webhook_receiver.py`](../../examples/webhook_receiver.py) içindeki `verify()` (doğrulandı).

**Node.js / n8n Code düğümü** (fonksiyon Node 22 ile doğrulandı; n8n içinde ham gövdeye erişim için Webhook düğümünde "Raw Body" seçeneğini açın):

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

<a id="6-iki-stacki-koprulemek"></a>

## 6. İki stack'i köprülemek

Tüketici stack'te:

```bash
# Tek değişken (elle çalıştırırken):
BRIDGES='mt5=http://mt5-trader:8080|<mt5-BRIDGE_TOKEN>'
# Komuta'da parçalı biçim (BRIDGES ile birleşir, aynı adda parçalı kazanır):
BRIDGE_MT5_URL=http://mt5-trader:8080      # valueFrom.service ... property: url
BRIDGE_MT5_TOKEN=<mt5-BRIDGE_TOKEN>        # valueFrom.secret
```

```python
from stack_kit import Bridges

bridges = Bridges.from_env()
tools = await bridges.tools()                       # [{"name": "mt5.buy", ..., "bridge": "mt5"}, ...]
r = await bridges.call("mt5.buy", {"symbol": "XAUUSD", "lot": 0.01})
if r.get("needs_confirmation"):
    # kullanıcıya r["preview"] gösterin; onaylarsa:
    r = await bridges.call("mt5.buy", {"symbol": "XAUUSD", "lot": 0.01}, confirm_id=r["confirm_id"])
```

İki stack'i **tek serviste** birleştirmek için ikisini aynı süreçte yükleyin ve `BRIDGES=mt5=local` (veya `BRIDGE_MT5_URL=local`) verin; çağrılar ağa çıkmaz.

Köprüleri kontrol etmek için (token yazdırmaz, doğrulandı):

```bash
BRIDGE_MT5_URL=http://mt5-trader:8080 BRIDGE_MT5_TOKEN=xxxxxxxxxxxx .venv/bin/python -m stack_kit doctor
# [ok] BRIDGES (+ BRIDGE_<NAME>_URL/_TOKEN): 1
#        - mt5 = http://mt5-trader:8080, token set
```

## 7. Olayları yoklayarak okumak

Webhook yerine olayları kendisi çeken bir sistem için (doğrulandı):

```bash
curl -s -H "Authorization: Bearer $T" "$U/bridge/events?since=0&limit=100"
# {"ok":true,"events":[...],"last_id":2}
# bir sonraki istekte since=<last_id>
```

Tampon bir sonraki yeniden başlatmaya kadar bellekte durur (varsayılan 500 olay); kalıcı kayıt için `WEBHOOKS_OUT` kullanın.

## 8. Telegram komutu + düğmeli onay

[`examples/telegram_bot.py`](../../examples/telegram_bot.py):

```python
@command("sifirla", help="Sayacı sıfırlar: /sifirla <ad>")
async def sifirla(ctx):
    result = await ctx.run_tool("tgdemo.reset", {"counter": ctx.args[0]})   # Onayla / İptal düğmeleri
    return result["result"] if result["ok"] else f"İşlem yapılmadı: {result['error']['message']}"
```

Chat kimliğinizi öğrenmek için `ALLOWED_CHAT_IDS`'i boş bırakıp bota `/id` yazın; dönen sayıyı `ALLOWED_CHAT_IDS`'e ekleyin. Testler sahte bir Telegram API'siyle (`httpx.MockTransport`) çalışır; uçtan uca doğrulamayı kendi bot token'ınızla yapın.
