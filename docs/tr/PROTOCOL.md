[English](../PROTOCOL.md) · Türkçe

# Köprü sözleşmesi — protokol v1

Bütün komuta-stack servisleri bu sözleşmeyi konuşur. `stack_kit` bunun başvuru uygulamasıdır. Kendi dilinizde (Node, Go…) uygulamak isterseniz bu belge yeterlidir.

Aşağıdaki ham `curl` örnekleri `examples/hello_stack.py` çalışırken bu makinede çalıştırılıp doğrulanmıştır:

```bash
BRIDGE_TOKEN=dev-token-change-me-0123456789 HOOK_SECRET=hook-secret-change-me \
HTTP_HOST=127.0.0.1 HTTP_PORT=18765 PLUGINS_DIR=examples/plugins \
.venv/bin/python examples/hello_stack.py

T=dev-token-change-me-0123456789
U=http://127.0.0.1:18765
```

## 1. Ortam değişkenleri

| Değişken | Zorunlu | Anlamı |
|---|---|---|
| `BRIDGE_TOKEN` | evet (yoksa rastgele üretilir, log'a bir kez yazılır) | Tüm korumalı uçların ortak gizli anahtarı. 32+ karakter önerilir. |
| `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP` | hayır (`false`) | `true` → HTTP'de `confirmed:true` kısayolu kapanır. |
| `BRIDGE_ALLOW_ONESTEP_CONFIRM` | hayır (`false`) | `true` → `trade`/`admin` kapsamlı onaylı araçlarda da `confirmed:true` kısayolu (varsayılan kapalı). |
| `MCP_MAX_BATCH`, `MCP_MAX_RESPONSE_BYTES` | hayır (`100`, `1048576`) | JSON-RPC toplu istek ve yanıt boyutu sınırı. |
| `HOOK_SECRET` | hayır | Gelen webhook HMAC anahtarı. |
| `WEBHOOKS_OUT` | hayır | `url\|secret,url2\|secret2` — olayların itileceği adresler. |
| `WEBHOOKS_OUT_URL[_N]` + `WEBHOOKS_OUT_SECRET[_N]` | hayır | Parçalı biçim (N = 2..9), `WEBHOOKS_OUT` listesine eklenir. |
| `BRIDGES` | hayır | `ad=url\|token,ad2=local` — bu servisin çağıracağı diğer stack'ler. |
| `BRIDGE_<AD>_URL` + `BRIDGE_<AD>_TOKEN` | hayır | Parçalı biçim; `BRIDGES` ile birleşir, aynı adda **parçalı kazanır**. `BRIDGE_<AD>_URL=local` yerel kayıt. Köprü adı `<AD>`'ın küçük harfidir. |
| `PLUGINS_DIR` | hayır (`plugins`) | Plugin klasörü. |
| `HTTP_HOST`, `HTTP_PORT` | hayır (`0.0.0.0`, `8080`) | Dinleme adresi. |

**Neden parçalı biçim?** Komuta ortam değerlerini birleştirmez (interpolasyon yok); `valueFrom.service` yalnız bir URL/host, `valueFrom.secret` yalnız bir secret verir. `ad=url|token` gibi birleşik bir değer manifestten üretilemez; kit iki parçayı kendisi birleştirir (entrypoint betiği gerekmez). Örnek `komuta.yaml` parçası (biçim stack-spec `examples/iki-stack-kopru.yaml` ile aynı; tam manifest ve doğrulama kuralları orada):

```yaml
env:
  - name: BRIDGE_MT5_URL
    valueFrom:
      service:
        stack: <saglayici-stack-adi>
        name: <saglayici-servis-adi>
        property: url
  - name: BRIDGE_MT5_TOKEN
    sensitive: true
    valueFrom:
      secret: saglayici-bridge-token
```

## 2. Kimlik doğrulama

- `Authorization: Bearer <BRIDGE_TOKEN>` **veya** `X-Bridge-Token: <BRIDGE_TOKEN>`.
- Sabit zamanlı karşılaştırma (`hmac.compare_digest`).
- Yalnız `GET /health` açıktır. Manifest dahil diğer her şey korumalıdır.
- IP başına 60 sn'de 10 kimlik hatasından sonra 60 sn boyunca kimliği **doğrulanamayan** istekler `429 rate_limited` (+ `Retry-After`) alır; geçerli token her zaman geçer. Köprü/MCP ve hook'lar ayrı sayaç kullanır.
- Token sorgu dizesinde (`?token=`) **kabul edilmez**.

```bash
curl -s -o /dev/null -w "%{http_code}\n" $U/bridge/manifest     # 401
```

## 3. Uçlar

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

`commands`, `hooks`, `plugin_errors` istemciler için bilgi amaçlıdır; bilmeyen istemci yok sayabilir.

### `POST /bridge/call/{name}`

Gövde: `{"args": {...}, "confirmed": false, "confirm_id": null, "idempotency_key": null}` (hepsi isteğe bağlı; boş gövde `{}` sayılır). Sınır: 1 MiB.

```bash
curl -s -X POST $U/bridge/call/hello.greet -H "X-Bridge-Token: $T" \
  -H 'Content-Type: application/json' -d '{"args":{"name":"Ada"}}'
# {"ok":true,"result":{"text":"Merhaba Ada."}}
```

Yanıt biçimleri:

| Gövde | HTTP |
|---|---|
| `{"ok": true, "result": ...}` | 200 |
| `{"ok": false, "needs_confirmation": true, "confirm_id": "cf_...", "preview": ..., "expires_in": 120}` | 200 |
| `{"ok": false, "error": {"code": "...", "message": "..."}}` | 400/404/409/422/500/504 (kod tablosu: [API.md §11](API.md#11-hatalar-ve-hata-kodları)) |

#### Zaman aşımı ve `idempotency_key`

- Araç süre sınırını aşarsa: `504` + `{"ok": false, "error": {"code": "timeout", "message": "...outcome is unknown...", "outcome_unknown": true}}`. İşlem **olmuş olabilir** (senkron araçlar arka planda bitebilir). Durumu kontrol etmeden körlemesine yeniden denemeyin.
- `trade`/`admin` araçlar için üst düzey `idempotency_key` (1–200 karakter) gönderin. Aynı anahtar + aynı araç + aynı argümanlar 10 dk içinde tekrar gelirse araç yeniden çalışmaz:
  - bitti → önceki yanıt + `"idempotent_replay": true` (aynı HTTP kodu);
  - sürüyor → `409 in_progress` (`outcome_unknown: true`);
  - anahtar başka argümanla → `409 idempotency_conflict`.
- `read` araçlarda yok sayılır. Bilmeyen sunucular alanı yok sayar; geriye uyumludur.

```bash
curl -s -X POST $U/bridge/call/hello.transfer -H "Authorization: Bearer $T" -H 'Content-Type: application/json' \
  -d '{"args":{"to":"bob","points":5},"confirm_id":"cf_...","idempotency_key":"transfer-bob-001"}'
# {"ok":true,"result":{...}}           ikinci kez: {"ok":true,"result":{...},"idempotent_replay":true}
# (hello.transfer trade kapsamlıdır: önce önizlemeyle confirm_id alın; tek adım yalnız BRIDGE_ALLOW_ONESTEP_CONFIRM=1 ile)
```

#### Onay akışı (`confirm=True` araçlar)

1. İlk çağrı → `needs_confirmation` + `confirm_id` + `preview`. Araç **çalışmaz**.
2. Aynı argümanlarla `confirm_id` gönderilir → araç çalışır.
3. `confirm_id`: araç adı + argüman özetine bağlı, **tek kullanımlık** (başarısız deneme de yakar), 120 sn.
4. Kısayol: yetkili çağıran `"confirmed": true` ile tek adımda çalıştırabilir (`scope` değeri `trade`/`admin` olan onaylı araçlarda bu kısayol varsayılan **kapalıdır** (iki adım zorunlu); yalnız `BRIDGE_ALLOW_ONESTEP_CONFIRM=1` ile açılır. `read` kapsamlı onaylı araçlarda eskisi gibi çalışır.); `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP=true` bunu kapatır.

```bash
curl -s -X POST $U/bridge/call/hello.transfer -H "Authorization: Bearer $T" \
  -H 'Content-Type: application/json' -d '{"args":{"to":"bob","points":5}}'
# {"ok":false,"needs_confirmation":true,"confirm_id":"cf_...","preview":{...},"expires_in":120}

curl -s -X POST $U/bridge/call/hello.transfer -H "Authorization: Bearer $T" \
  -H 'Content-Type: application/json' -d '{"args":{"to":"bob","points":5},"confirm_id":"cf_..."}'
# {"ok":true,"result":{"to":"bob","points":5,"status":"done"}}
```

### `GET /bridge/events?since=<id>&limit=<n>`

Bellekteki halka tampon (varsayılan 500 olay). `limit` 1–500 (varsayılan 100). `since` verilen kimlikten **sonrakileri** döner; `last_id` ile yoklamaya devam edin. Süreç yeniden başlarsa kimlikler 1'den başlar.

```bash
curl -s -H "Authorization: Bearer $T" "$U/bridge/events?since=0"
# {"ok":true,"events":[{"id":1,"event":"greeting.sent","ts":1795107608.382,"stack":"hello","data":{"name":"Ada"}}],"last_id":1}
```

### `POST /hook/{name}` — gelen webhook

Kimlik (biri yeterli):

1. `X-Signature`, iki biçim:
   - önerilen, tekrar korumalı: `X-Timestamp: <unix sn>` + `X-Signature: sha256=<hex(hmac_sha256(HOOK_SECRET, timestamp + "." + ham_gövde))>`, zaman ±300 sn
   - v1: `X-Signature: sha256=<hex(hmac_sha256(HOOK_SECRET, ham_gövde))>` (tekrar oynatılabilir; `HOOK_REQUIRE_TIMESTAMP=true` ile kapatılır)
2. `Authorization: Bearer <BRIDGE_TOKEN>` / `X-Bridge-Token`
3. `X-Stack-Timestamp` + `X-Stack-Signature` (başka stack'in giden webhook'u; anahtar `HOOK_SECRET`; ±300 sn)
4. Yalnız `@hook(..., body_secret_field="secret")` ile açılmış hook'larda: JSON gövdede `"secret": "<HOOK_SECRET>"` (işleyiciden önce silinir; tekrar korumasız; `HOOK_REQUIRE_TIMESTAMP=true` ile kapanır)

**Tekrar saldırısı riski:** v1 imzası ve gövde sırrı zaman damgası taşımaz; yakalanan bir istek aynen yeniden gönderilebilir. Mümkünse zaman damgalı biçimi kullanın ve hook işleyicilerini idempotent yazın (olay/uyarı kimliğiyle tekrarları ayıklayın; para hareketinde `idempotency_key`).

Sınırlar: gövde 256 KiB (413), işleyici 10 sn (504, `outcome_unknown: true`). Kimlik yanlışsa hook var olsa da olmasa da 401.

```bash
BODY='{"hello":"world"}'
SIG=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac 'hook-secret-change-me' | sed 's/^.* //')
curl -s -X POST $U/hook/ping -H "X-Signature: sha256=$SIG" -H 'Content-Type: application/json' -d "$BODY"
# {"ok":true,"result":{"received":{"hello":"world"}}}

# tekrar korumalı biçim
TS=$(date +%s)
SIG=$(printf '%s.%s' "$TS" "$BODY" | openssl dgst -sha256 -hmac 'hook-secret-change-me' | sed 's/^.* //')
curl -s -X POST $U/hook/ping -H "X-Timestamp: $TS" -H "X-Signature: sha256=$SIG" -H 'Content-Type: application/json' -d "$BODY"
# {"ok":true,"result":{"received":{"hello":"world"}}}
```

### `POST /mcp` — MCP (Streamable HTTP, JSON-RPC 2.0)

- Tek uç, yalnız POST. Yanıtlar `application/json` (SSE yok, oturum yok). `GET /mcp` → 405.
- Bearer token şart.
- Toplu istek en çok `MCP_MAX_BATCH` (100) öğe; seri hale getirilmiş yanıt en çok `MCP_MAX_RESPONSE_BYTES` (1 MiB). Aşınca `-32600` ve HTTP 400.
- Yöntemler: `initialize`, `notifications/initialized` (→ 202, gövdesiz), `ping`, `tools/list`, `tools/call`. Toplu istek (dizi) desteklenir; yalnız bildirimlerden oluşan dizi → 202.
- Sürüm: istemcinin `protocolVersion`'ı destekleniyorsa aynen döner (`2025-11-25`, `2025-06-18`, `2025-03-26`, `2024-11-05`), değilse `2025-11-25`. `MCP-Protocol-Version` başlığı desteklenmeyen bir değerse 400.
- Araç adı: `.` → `_` (`hello.greet` → `hello_greet`), `^[a-zA-Z0-9_-]{1,64}$`.
- `confirm=True` araçlar **her zaman iki adım**: ilk çağrı "CONFIRMATION REQUIRED - the tool was NOT executed" metni ve `_confirm_id` döner; ikinci çağrı aynı argümanlar + `"_confirm_id"` ile. `confirmed` kısayolu MCP'de yoktur.
- Hata kodları: `-32700` parse, `-32600` geçersiz istek, `-32601` yöntem yok, `-32602` geçersiz parametre / bilinmeyen araç, `-32603` iç hata. Araç hataları `result.isError: true` olarak döner.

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

## 4. Olaylar ve giden webhook

`emit("order.opened", data)` → halka tampon + her `WEBHOOKS_OUT` hedefine:

```
POST <url>
Content-Type: application/json
User-Agent: stack-kit-webhook/1
X-Stack-Event: order.opened
X-Stack-Timestamp: 1795107608
X-Stack-Signature: sha256=<hex(hmac_sha256(secret, timestamp + "." + ham_gövde))>

{"id":1,"event":"order.opened","ts":1795107608.38,"stack":"mt5","data":{...}}
```

- 2xx başarı. Ağ hatası (ve beklenmeyen istemci hataları), 408, 429, 5xx → üstel geri çekilmeyle yeniden (1, 2, 4, 8 sn), **en çok 5 deneme**; diğer 4xx kesin hata.
- Kapanışta en çok 5 sn (`WEBHOOKS_DRAIN_TIMEOUT`) beklenir; teslim edilemeyenler log'lanır.
- Kuyruk sınırlı (1000); doluysa yeni olay düşürülür ve sayılır.
- Alıcı: zaman damgası ±300 sn içinde mi, imza tutuyor mu kontrol eder (`stack_kit.verify_signature` veya [RECIPES.md](RECIPES.md#5-giden-webhook-imzasını-doğrulama)'daki bağımsız kod).

## 5. İstemci davranışı (`Bridges`)

- Uzak manifest 60 sn önbelleklenir; bulunamayan araç için bir kez tazelenir. Başarısız çekim 15 sn negatif önbelleklenir; araç sahibi biliniyorsa diğer köprüler beklenmez.
- `ad=local` (veya `BRIDGE_<AD>_URL=local`) aynı süreçteki kaydı kullanır.
- İki köprü aynı araç adını sunarsa `name_conflict` hatası; sessizce birini seçmez.
- Ağ hataları sonuç olarak döner: `timeout`, `unreachable`, `remote_error`.

## 6. Uyumluluk

- Protokol numarası manifestte `protocol: 1`. Geriye uyumsuz her değişiklik numarayı artırır.
- Yeni alan eklemek uyumludur; istemciler bilmedikleri alanları yok saymalıdır.
