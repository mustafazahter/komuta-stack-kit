[English](../API.md) · Türkçe

# stack_kit API (v1.0.0)

Bu belge stack repolarının bağımlı olduğu **genel API**'yi anlatır. Burada olmayan her şey (alt çizgiyle başlayan adlar, modül içi yardımcılar) iç ayrıntıdır ve haber verilmeden değişebilir.

> Protokol (HTTP/MCP uçları, gövdeler, başlıklar) için: [PROTOCOL.md](PROTOCOL.md). Güvenlik modeli: [SECURITY.md](SECURITY.md). Hazır tarifler: [RECIPES.md](RECIPES.md).

## İçindekiler

1. [İçe aktarma özeti](#1-ice-aktarma-ozeti)
2. [Araçlar: `@tool`](#2-araçlar-tool)
3. [`Stack` sınıfı](#3-stack-sınıfı)
4. [Plugin yükleyici](#4-plugin-yükleyici)
5. [HTTP uygulaması: `create_app`, `run`, `BridgeConfig`](#5-http-uygulaması)
6. [Gelen webhook: `@hook`, `HookRequest`](#6-gelen-webhook)
7. [Olaylar ve giden webhook: `emit`, imza yardımcıları](#7-olaylar-ve-giden-webhook)
8. [Köprü istemcisi: `Bridges`](#8-köprü-istemcisi-bridges) · [Köprü kapısı](#8b-köprü-kapısı-bridgegate)
9. [Telegram: `stack_kit.telegram`](#9-telegram)
10. [Ayarlar ve sırlar](#10-ayarlar-ve-sırlar)
11. [Hatalar ve hata kodları](#11-hatalar-ve-hata-kodları)
12. [CLI](#12-cli)
13. [Ortam değişkenleri tablosu](#13-ortam-değişkenleri)
14. [Tasarım kararları (sözleşmede belirsiz kalan yerler)](#14-tasarım-kararları)

---

<a id="1-ice-aktarma-ozeti"></a>

## 1. İçe aktarma özeti

```python
from stack_kit import (
    # kayıt
    tool, hook, emit, on_startup, on_shutdown, background, configure,
    Stack, Tool, Hook, Command, get_stack, set_default_stack, use_stack, load_plugins,
    # HTTP
    create_app, run, BridgeConfig, HookRequest, FailLimiter,
    # köprü istemcisi
    Bridges, Bridge, parse_bridges,
    # olaylar / imza
    sign, verify_signature, hook_signature, verify_hook_signature,
    EventLog, WebhookDispatcher, WebhookTarget, parse_webhooks_out,
    # onay
    ConfirmStore, CONFIRM_TTL,
    # hatalar
    ToolError, BridgeError, ErrorCode,
    # ayarlar / sırlar
    env_str, env_int, env_float, env_bool, env_list, secret, load_dotenv, redact, register_secret,
    PROTOCOL_VERSION, __version__,
)
from stack_kit.telegram import TelegramBot, CommandContext, command, split_message, TelegramAPIError
```

Bağımlılıklar yalnız `fastapi`, `uvicorn`, `httpx`, `pydantic>=2`. Paket kendi içinde bağımsızdır; stack repoları `stack_kit/` klasörünü olduğu gibi kopyalar (`scripts/sync-kit.sh`).

## 2. Araçlar: `@tool`

```python
@tool(name, description=None, *, confirm=False, scope="read", preview=None, timeout=None)
```

| Parametre | Tür | Anlamı |
|---|---|---|
| `name` | `str` | `<stack>.<eylem>`; küçük harf, rakam, `_`, noktayla ayrılmış parçalar (`^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$`), en çok 64 karakter. MCP'de `.` → `_` olur (`mt5.buy` → `mt5_buy`); bu dönüşümden sonra çakışan iki ad kayıtta reddedilir. |
| `description` | `str \| None` | Araç açıklaması. Verilmezse fonksiyonun docstring'i kullanılır. |
| `confirm` | `bool` | `True` ise araç iki adımlıdır: önce önizleme + `confirm_id`, sonra çalıştırma. Para/durum değiştiren her araç `True` olmalı. |
| `scope` | `"read" \| "trade" \| "admin"` | Bilgi amaçlı sınıf; manifestte ve MCP `annotations` içinde (`readOnlyHint`, `destructiveHint`) görünür. |
| `preview` | `callable \| None` | Onay önizlemesini üreten fonksiyon (sync/async). Aracın argümanlarını anahtar kelime olarak alır, JSON'a çevrilebilir bir değer döner. Verilmezse önizleme `{"tool", "description", "args"}` olur. `ToolError` fırlatırsa çağrı o hatayla biter. |
| `timeout` | `float \| None` | Bu araç için saniye cinsinden süre sınırı. Verilmezse `Stack.tool_timeout` (`TOOL_TIMEOUT`, varsayılan 60). |

Fonksiyon kuralları:

- `def` veya `async def` olabilir. **Senkron araçlar iş parçacığı havuzunda** (`asyncio.to_thread`) çalışır; olay döngüsünü bloklamaz. Paylaşılan kaynakları buna göre koruyun (ör. SQLite için `check_same_thread=False` + kilit).
- Parametreler tip ipuçlarından pydantic modeline çevrilir; `input_schema` bu modelin JSON şemasıdır (`additionalProperties: false`). Sonsuz/NaN sayılar (`Infinity`, `NaN`) `invalid_args` ile reddedilir. Varsayılanı olmayan parametre zorunludur. `Annotated[float, Field(gt=0, description="...")]` desteklenir.
- `*args`, `**kwargs`, yalnız-konumsal parametreler ve `_` ile başlayan parametre adları reddedilir (`_confirm_id` MCP için ayrılmıştır).
- Dönüş değeri JSON'a çevrilir (`pydantic_core.to_jsonable_python`, çevrilemeyen nesneler `str`).
- Kullanıcıya gösterilecek hata için `raise ToolError("mesaj", code="kod")`. Başka her istisna `internal_error` olur; mesajı ve iz kaydı yalnız sunucu log'una gider (log'da da kayıtlı sırlar `***` olur).

Modül düzeyindeki `tool`, `hook`, `emit`, `on_startup`, `on_shutdown`, `background` **geçerli stack**'e yazar (`get_stack()`): varsayılan global stack, plugin yüklenirken yüklenen stack, araç/hook/komut çalışırken o çağrıyı yapan stack.

## 3. `Stack` sınıfı

```python
Stack(name=None, version=None, *, events=None, require_confirm_roundtrip=None,
      tool_timeout=None, event_buffer=None)
```

| Parametre | Varsayılan | Anlamı |
|---|---|---|
| `name` | `STACK_NAME` veya `"stack"` | `/health`, manifest, MCP `serverInfo.name`. |
| `version` | `STACK_VERSION` veya `"0.0.0"` | Sürüm metni. |
| `events` | `[]` | Manifestte listelenecek olay adları (emit edilen adlar da otomatik eklenir). |
| `require_confirm_roundtrip` | `None` → `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP` (false) | `True` ise HTTP `confirmed:true` kısayolu kapanır. |

`Stack.allow_onestep_confirm` (özellik; `None` → `BRIDGE_ALLOW_ONESTEP_CONFIRM`, varsayılan false): `trade`/`admin` kapsamlı `confirm=True` araçlarda `confirmed:true` kısayoluna izin verir. Kapalıyken (varsayılan) bu araçlar her yoldan iki adım ister; `read` kapsamlı onaylı araçlar etkilenmez. `require_confirm_roundtrip` her zaman önceliklidir.
| `tool_timeout` | `TOOL_TIMEOUT` veya 60 | Saniye. `0` sınırsız. |
| `event_buffer` | `EVENTS_BUFFER` veya 500 | Bellekteki olay halka tamponu boyutu. |

Öznitelikler: `tools: dict[str, Tool]`, `hooks: dict[str, Hook]`, `commands: dict[str, Command]`, `events: list[str]`, `plugin_errors: list[dict]`, `loaded_plugins: list[str]`, `confirmations: ConfirmStore`, `event_log: EventLog`, `webhooks: WebhookDispatcher`.

Yöntemler:

| Yöntem | Açıklama |
|---|---|
| `tool(...)` / `add_tool(func, name, ...)` | Araç kaydı (bkz. §2). Geçersiz ad/kapsam/tekrar → `ValueError`; desteklenmeyen imza → `TypeError`. |
| `hook(name, *, body_secret_field=None)` | Gelen webhook işleyicisi (bkz. §6). Ad: `^[a-z0-9][a-z0-9_-]{0,63}$`. |
| `command(name, help="")` | Telegram komutu (`^[a-z0-9_]{1,32}$`, baştaki `/` atılır). Manifestin `commands` alanında görünür. |
| `declare_event(name)` | Olay adını manifestte ilan eder. |
| `emit(event, data=None) -> dict` | Olay kaydı + giden webhook kuyruğu (bkz. §7). Her iş parçacığından güvenli. |
| `on_startup(fn)` / `on_shutdown(fn)` | Uygulama açılış/kapanışında çalışır (sync/async). Kapanış ters sırayla çalışır; hata kapanışı durdurmaz. |
| `background(fn)` | `async def fn()` açılışta görev olarak başlar, kapanışta iptal edilir. Çökerse log'lanır (yeniden başlatılmaz). |
| `await call(name, args=None, *, confirm_id=None, confirmed=False, allow_shortcut=None, idempotency_key=None) -> dict` | Aracı çalıştırır ve protokol v1 sonuç sözlüğünü döner; araç sorunlarında istisna fırlatmaz. `allow_shortcut=None` → `not require_confirm_roundtrip`; `False` → `confirmed` yok sayılır (MCP böyle çağırır). `idempotency_key`: aşağıdaki "Zaman aşımı ve idempotency". |
| `manifest() -> dict` | `/bridge/manifest` gövdesi. |
| `await startup()` / `await shutdown()` | Yaşam döngüsü (`create_app` lifespan'i bunları çağırır; HTTP'siz kullanımda elle çağırın). |

Yardımcılar: `get_stack()`, `set_default_stack(stack)`, `use_stack(stack)` (bağlam yöneticisi), `configure(name=None, version=None, *, events=None) -> Stack` (geçerli stack'in ad/sürümünü ayarlar).

`call()` dönüşleri:

```python
{"ok": True, "result": ...}
{"ok": False, "error": {"code": "...", "message": "..."}}
{"ok": False, "needs_confirmation": True, "confirm_id": "cf_...", "preview": ..., "expires_in": 120}
```

### Zaman aşımı ve idempotency

- Süre sınırı aşılırsa yanıt `{"ok": false, "error": {"code": "timeout", "message": "... outcome is unknown ...", "outcome_unknown": true}}` olur. **Sonuç belirsizdir:** `async` araçlar iptal edilir ama yarıda kalmış olabilir; **senkron araçlar iş parçacığında çalışmaya devam eder ve işlemi tamamlayabilir**. Yeniden denemeden önce durumu kontrol edin.
- `trade`/`admin` araçlarda isteğe bağlı `idempotency_key` (1–200 karakter): aynı anahtar + aynı araç + aynı argüman özeti **10 dakika** içinde yeniden gelirse araç tekrar çalışmaz:
  - önceki çağrı bittiyse önceki sonuç + `"idempotent_replay": true` döner (zaman aşımına uğramış ama arka planda biten senkron aracın gerçek sonucu da kaydedilir);
  - hâlâ sürüyorsa `in_progress` (`outcome_unknown: true`);
  - anahtar başka araç/argümanla kullanıldıysa `idempotency_conflict`.
  - Onay önizlemesi veya reddedilen `confirm_id` anahtarı tüketmez; başarılı bir çağrının tekrarı yeni onay istemez (aynı işlem yeniden yapılmaz).
  - `read` araçlarda anahtar yok sayılır. Kayıt bellektedir (en çok 1000 anahtar, süreç yeniden başlayana kadar tutulur).

### Onay kuralları (`ConfirmStore`)

- `confirm_id` = `cf_` + 24 rastgele karakter; **araç adı + doğrulanmış argümanların kanonik JSON'unun SHA-256 özetine** bağlıdır (özet Python değerleri üzerinden alınır, JSON'da aynı görünen değerler karışmaz); 120 sn geçerlidir.
- **Tek kullanımlık:** her kullanma denemesi (başarılı ya da başarısız) kimliği siler. Yani yanlış argümanla denenen bir `confirm_id` artık doğru argümanla da çalışmaz; yeni önizleme gerekir.
- Hata kodları: `confirm_unknown` (bilinmeyen/kullanılmış), `confirm_expired`, `confirm_mismatch` (başka araç veya başka argüman).
- Argümanlar doğrulandıktan sonra karşılaştırılır: `{"lot": "0.1"}` ile `{"lot": 0.1}` aynı sayılır.
- Bellekte en çok 1000 bekleyen kimlik tutulur (en eskisi düşer).

## 4. Plugin yükleyici

```python
load_plugins(stack=None, plugins_dir=None) -> list[str]
```

- Klasör: `plugins_dir` → `PLUGINS_DIR` → `plugins`. Klasör yoksa sessizce `[]`.
- `*.py` dosyaları ad sırasıyla içe aktarılır; `_` ile başlayanlar atlanır.
- Plugin içindeki `@tool`, `@hook`, `@command`, `emit` verilen stack'e yazar.
- Bir plugin hata verirse (sözdizimi, import, yinelenen araç adı, `SystemExit` dahil) diğerleri yüklenmeye devam eder; hata log'lanır ve `stack.plugin_errors` listesine `{"plugin": "dosya.py", "error": "Tür: mesaj"}` olarak eklenir (manifestte görünür). O plugin'in hata öncesi kaydettiği araç/hook/komutlar **geri alınır**.
- Dönüş: başarıyla yüklenen plugin adları.

## 5. HTTP uygulaması

```python
create_app(stack=None, *, config=None, load_plugins=True, plugins_dir=None) -> FastAPI
run(stack=None, *, host=None, port=None, dotenv=".env", **uvicorn_kwargs) -> None
```

`create_app`:

1. Log maskelemesini kurar (`install_log_redaction`).
2. `config` verilmezse `BridgeConfig.from_env()`.
3. `BRIDGE_TOKEN` yoksa `secrets.token_urlsafe(32)` üretir ve **bir kez** WARNING olarak log'a yazar (bu, maskelemenin tek bilinçli istisnasıdır).
4. Plugin'leri yükler (aynı stack için ikinci `create_app` yeniden yüklemez).
5. Lifespan: açılışta webhook işçisi + `on_startup` + arka plan görevleri; kapanışta tersi.
6. FastAPI `/docs`, `/redoc`, `/openapi.json` kapalıdır (saldırı yüzeyi küçük kalsın).

`run`: `.env` dosyasını okur (`dotenv=None` ile kapatılır), log'u `LOG_LEVEL` (INFO) ile kurar ve uvicorn'u `HTTP_HOST` (0.0.0.0) / `HTTP_PORT` (8080) ile başlatır.

### `BridgeConfig`

| Alan | Ortam değişkeni | Varsayılan | Anlamı |
|---|---|---|---|
| `token` | `BRIDGE_TOKEN` | üretilir | Bearer / `X-Bridge-Token`. |
| `hook_secret` | `HOOK_SECRET` | yok | Gelen webhook HMAC anahtarı. |
| `webhooks_out` | `WEBHOOKS_OUT` | `[]` | `url\|secret,url2\|secret2`. |
| `require_confirm_roundtrip` | `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP` | `None` (=false) | HTTP kısayolunu kapatır. |
| `max_body` | `BRIDGE_MAX_BODY` | 1 MiB | `/bridge/call`, `/mcp` gövde sınırı. |
| `hook_max_body` | `HOOK_MAX_BODY` | 256 KiB | `/hook/*` gövde sınırı. |
| `hook_timeout` | `HOOK_TIMEOUT` | 10 sn | Hook işleyicisi süre sınırı. |
| `hook_tolerance` | `HOOK_TOLERANCE` | 300 sn | `X-Stack-Timestamp` ve `X-Timestamp` için tekrar oynatma penceresi. |
| `hook_require_timestamp` | `HOOK_REQUIRE_TIMESTAMP` | `false` | `true` → hook'lar yalnız zaman damgalı imza (`X-Timestamp`/`X-Stack-*`) veya Bearer kabul eder; düz `X-Signature` ve gövde sırrı kapanır. |
| `auth_fail_limit` | `AUTH_FAIL_LIMIT` | 10 | Pencere içinde izin verilen kimlik hatası (IP başına). `0` kapatır. Köprü/MCP ve hook'lar **ayrı sayaç** kullanır; geçerli kimlik her zaman geçer. |
| `auth_fail_window` | `AUTH_FAIL_WINDOW` | 60 sn | Hız sınırı penceresi. |
| `webhook_queue_size` | `WEBHOOKS_QUEUE_SIZE` | 1000 | Giden olay kuyruğu. |
| `webhook_max_attempts` | `WEBHOOKS_MAX_ATTEMPTS` | 5 | Hedef başına deneme. |
| `webhook_backoff` | `WEBHOOKS_BACKOFF` | 1.0 sn | Üstel geri çekilme tabanı (1, 2, 4, 8 sn; üst sınır 30). |
| `mcp_max_batch` | `MCP_MAX_BATCH` | 100 | JSON-RPC toplu istek öğe sınırı (aşınca -32600, HTTP 400). |
| `mcp_max_response_bytes` | `MCP_MAX_RESPONSE_BYTES` | 1 MiB | MCP yanıt boyutu sınırı. |
| `allow_onestep_confirm` | `BRIDGE_ALLOW_ONESTEP_CONFIRM` | `None` (=false) | `trade`/`admin` onaylı araçlarda tek adım kısayolu. |
| `webhook_drain_timeout` | `WEBHOOKS_DRAIN_TIMEOUT` | 5 sn | Kapanışta kuyruktaki/yoldaki teslimatlar için bekleme; kalanlar düşürülür, sayılır ve log'lanır. |
| `token_generated` | — | `False` | Token üretildiyse `True`. |

`app.state.stack` ve `app.state.config` uygulamadan erişilebilir.

`FailLimiter(limit=10, window=60.0)`: `retry_after(key) -> int`, `fail(key)`. Anahtar istemci IP'sidir; ters vekil arkasında hepsi aynı IP görünebilir (bkz. SECURITY.md).

## 6. Gelen webhook

```python
@hook(name, *, body_secret_field=None)
def handler(req: HookRequest): ...        # veya async def
```

Kimlik doğrulama sırası (biri yeterli):

1. `X-Signature` (yalnız `HOOK_SECRET` varsa). İki biçim:
   - `X-Timestamp: <unix sn>` başlığı varsa: `X-Signature: sha256=<hex(hmac_sha256(HOOK_SECRET, timestamp + "." + ham_gövde))>` ve zaman ±`HOOK_TOLERANCE` (300 sn) içinde olmalı (tekrar saldırısına karşı korumalı biçim, önerilen).
   - v1 biçimi: `sha256=<hex(hmac_sha256(HOOK_SECRET, ham_gövde))>` (zaman damgası yok, yakalanan istek tekrar oynatılabilir). `HOOK_REQUIRE_TIMESTAMP=true` ise kabul edilmez.
2. `Authorization: Bearer <BRIDGE_TOKEN>` veya `X-Bridge-Token`.
3. `X-Stack-Timestamp` + `X-Stack-Signature` (başka bir stack_kit'in giden webhook biçimi, anahtar `HOOK_SECRET`, ±`HOOK_TOLERANCE` sn).
4. Yalnız `body_secret_field` verilmiş hook'larda: JSON gövdedeki o alan `HOOK_SECRET` ile sabit zamanlı karşılaştırılır ve işleyiciden önce gövdeden **silinir**. Başlık ayarlayamayan kaynaklar (TradingView) içindir. Tekrar korumasız; `X-Timestamp` gelirse pencere dışındaysa reddedilir; `HOOK_REQUIRE_TIMESTAMP=true` ise bu yol kapalıdır.

Tekrar saldırısı: zaman damgasız yollarla gelen bir istek yakalanırsa yeniden gönderilebilir. Hook işleyicilerini **idempotent** yazın (ör. uyarı/olay kimliğiyle tekrarları ayıklayın, para hareketi yapan araçları `idempotency_key` ile çağırın).

Kimlik geçmezse 401 (hook var mı yok mu söylenmez); geçerse ve hook yoksa 404. Gövde sınırı → 413, süre aşımı → 504 (`outcome_unknown: true`; senkron işleyici arka planda bitebilir), `ToolError` → 400 + kod, geçersiz JSON (`req.json()` hatası) → 400 `bad_request`, diğer istisna → 500 `internal_error`. Başarılı yanıt: `{"ok": true, "result": <dönüş değeri>}`.

`HookRequest` öznitelikleri: `name`, `body: bytes` (ham), `headers: dict`, `query: dict`, `via` (`"signature" | "token" | "stack-signature" | "body-secret"`), `json()`, `text()`.

## 7. Olaylar ve giden webhook

```python
emit(event: str, data=None) -> dict   # {"id", "event", "ts", "stack", "data"}
```

- Olay adı: `^[a-z0-9][a-z0-9_.-]{0,99}$` (ör. `order.opened`).
- Bellekteki halka tampona yazılır (`GET /bridge/events`), sonra her `WEBHOOKS_OUT` hedefi için kuyruğa girer.
- Kuyruk doluysa yeni olay webhook için **düşürülür** (log + `stack.webhooks.stats["dropped"]`); halka tampona yine yazılır.
- Arka plan işçisi her hedefe imzalı POST atar; ağ hatası, beklenmeyen istisnalar (ör. geçersiz URL), 408, 429, 5xx yeniden denenir (en çok 5 deneme, 1-2-4-8 sn); diğer 4xx kesin hatadır. Sayaçlar: `stats = {"queued", "delivered", "failed", "dropped"}`.
- Kapanışta `WEBHOOKS_DRAIN_TIMEOUT` (5 sn) kadar beklenir; bitmeyen teslimatlar `dropped` sayacına eklenir ve sayısı log'lanır.
- Senkron araçlardan (iş parçacığı) çağrılabilir.

İmza yardımcıları:

| Fonksiyon | Açıklama |
|---|---|
| `sign(secret, timestamp, body) -> "sha256=<hex>"` | `hmac_sha256(secret, f"{timestamp}." + body)`. |
| `verify_signature(secret, body, timestamp, signature, *, tolerance=300, now=None) -> bool` | Giden webhook doğrulaması. Asla istisna fırlatmaz; eksik/bozuk başlık, eski zaman damgası (`tolerance=0` kontrolü kapatır) veya yanlış imza → `False`. Sabit zamanlı. `body` ham bayt olmalı. |
| `hook_signature(secret, body) -> "sha256=<hex>"` | `/hook/*` için beklenen `X-Signature`. |
| `verify_hook_signature(secret, body, header) -> bool` | `sha256=<hex>` veya çıplak hex kabul eder. |
| `parse_webhooks_out(value) -> list[WebhookTarget]` | Gizli anahtarsız hedef `ValueError`. `WebhookTarget.safe_url()` yalnız şema+host+port gösterir. |
| `webhooks_out_from_env(environ=None) -> list[WebhookTarget]` | `WEBHOOKS_OUT` + parçalı biçim (aşağıda). `BridgeConfig.from_env()` bunu kullanır. |

**Parçalı biçim (Komuta için).** Komuta'da her ortam değeri kendi kaynağından gelir ve sırlar ayrı `valueFrom.secret` ile verilir; URL'yi ve secret'ı iki ayrı değişkenle verin:

```
WEBHOOKS_OUT_URL=https://n8n.example/webhook/stack      WEBHOOKS_OUT_SECRET=<secret>
WEBHOOKS_OUT_URL_2=...                                  WEBHOOKS_OUT_SECRET_2=...      (N = 2..9)
```

Hedefler `WEBHOOKS_OUT` listesinin **sonuna eklenir** (sıra: `WEBHOOKS_OUT`, `_URL`, `_URL_2` … `_URL_9`). URL ve secret birlikte verilmelidir; biri eksikse `ValueError` (uygulama açılmaz).

Alıcı tarafında örnek: [RECIPES.md → İmza doğrulama](RECIPES.md#5-giden-webhook-imzasını-doğrulama).

## 8. Köprü istemcisi: `Bridges`

```python
Bridges(bridges=None, *, stack=None, timeout=30.0, transport=None, manifest_ttl=60.0, negative_ttl=15.0)
Bridges.from_env(var="BRIDGES", **kwargs)
parse_bridges("mt5=http://mt5-trader:8080|<token>,me=local") -> list[Bridge]
bridges_from_env(environ=None) -> list[Bridge]
```

**Parçalı biçim (Komuta için).** Komuta'da `valueFrom.service` URL/host'u verir, token ayrı bir secret olarak gelir; her değer ayrı değişkendedir. Kit `BRIDGES="ad=url|token"` yanında bu parçalı biçimi de okur:

```
BRIDGE_<AD>_URL=http://mt5-trader:8080     BRIDGE_<AD>_TOKEN=<token>
BRIDGE_<AD>_URL=local                      (yerel kayıt; token gerekmez)
```

- `<AD>` büyük harf, rakam ve `_`; köprü adı küçük harfe çevrilir (`BRIDGE_MT5_URL` → `mt5`, `BRIDGE_N8N_FLOWS_URL` → `n8n_flows`).
- `BRIDGES` ile birlikte kullanılabilir; ikisi birleşir, **aynı adda parçalı olan kazanır**.
- URL `http://`/`https://` ile başlamalı (ya da `local`); token eksikse `BridgeError` (adı söyler, değeri söylemez).
- `BRIDGE_TOKEN` ve `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP` `_URL` ile bitmediği için köprü sayılmaz.
- `Bridges.from_env()` (varsayılan `var="BRIDGES"`) iki biçimi birden okur; başka bir `var` verilirse yalnız o değişken ayrıştırılır.

| Yöntem | Açıklama |
|---|---|
| `await tools(*, refresh=False) -> list[dict]` | Ulaşılabilen tüm köprülerin araçları; her girdiye `bridge` alanı eklenir. Ulaşılamayan köprüler atlanır ve `bridges.errors[ad] = {code, message}` olarak raporlanır (`unreachable`, `timeout`, `remote_error`). İki köprü aynı araç adını sunarsa `BridgeError(code="name_conflict")`. |
| `await call(name, args=None, *, confirm_id=None, confirmed=False, idempotency_key=None) -> dict` | Aracı sahibi olan köprüde çalıştırır; protokol v1 sonucunu döner. Ağ sorunları istisna değil sonuçtur: `timeout`, `unreachable`, `remote_error`. Araç sahibi yerel kayıttan veya taze önbellekten biliniyorsa diğer köprüler **beklenmez**; bilinmiyorsa manifestler toplanır (bulunamazsa bir kez tazelenir), sonra `not_found`. Yalnız ad çakışmasında `BridgeError` (hızlı yol yalnız bilinen manifestler arasında çakışma denetler; tam denetim `tools()`'ta). |
| `await manifest(bridge, *, refresh=False)` | Tek köprünün manifesti (60 sn önbellek). |
| `invalidate()` | Önbelleği temizler. |
| `await aclose()` / `async with` | HTTP istemcisini kapatır. |

- Başarısız manifest çekimi `negative_ttl` (15 sn, `0` kapatır) boyunca önbelleklenir; ölü bir köprü her çağrıyı yavaşlatmaz. `invalidate()` iki önbelleği de temizler.
- `ad=local` köprüsü aynı süreçteki stack'i (`stack` veya `get_stack()`) kullanır; ağ yoktur, onay kuralları aynıdır.
- Token'lar `repr()`, hata mesajı ve log'da görünmez.
- Not: sözleşme metnindeki `call(..., confirm=...)` biçimi, açık olsun diye `confirm_id=` / `confirmed=` olarak uygulandı.

## 8b. Köprü kapısı: `BridgeGate`

```python
from stack_kit import BridgeGate, create_app

app = create_app(stack, gates=BridgeGate(default={"bridge": True, "mcp": False, "hook": True}))
gate = app.state.gate
```

`BridgeGate(default=None, *, path=None, use_env=True)` — `/bridge/*`, `/mcp`, `/hook/*` yüzeylerini ayrı ayrı açar/kapatır. Kapalı yüzey **404** döner (bilinmeyen rota ile aynı gövde; kimlik denetiminden önce).

| Öğe | Anlam |
|---|---|
| `default` | `{"bridge", "mcp", "hook"}` → bool; eksik anahtar `True`. `create_app(gates=None)` → `BridgeGate()`: hepsi açık (geriye uyumlu). |
| Başlangıç değeri | env (`BRIDGE_ENABLED`, `MCP_ENABLED`, `HOOKS_ENABLED`) → kalıcı durum (`DATA_DIR/bridge-gate.json`, izin 600) → `default`. `status()["sources"]`: `env` / `saved` / `default`. |
| `enabled(surface)`, `any_enabled()`, `set(surface, enabled, *, actor)` | durum oku / değiştir (kalıcı, denetim kaydı) |
| `rotate_token(*, actor) -> str` | 48 karakterlik yeni köprü token'ı; **yalnız dönüş değerinde bir kez** görünür, dosyada `sha256(tuz:token)` saklanır. Eski kapı token'ı geçersiz olur. Env `BRIDGE_TOKEN` ayrıca geçerli kalır. |
| `revoke_token`, `verify_token(token)` (sabit zamanlı), `has_panel_token` | |
| `rotate_hook_secret(*, actor) -> str`, `revoke_hook_secret`, `hook_secret` | gelen webhook HMAC anahtarı (env `HOOK_SECRET` ile birlikte geçerli). HMAC anahtarın kendisini gerektirdiğinden dosyada saklanır (600), hiçbir çıktıda geri verilmez. |
| `status()`, `audit(limit)` | sır içermez |

Davranış: hiçbir yüzey açık değilse ve env token yoksa rastgele `BRIDGE_TOKEN` **üretilmez**; bir kapı token'ı oluşunca süreç başına üretilmiş (log'a yazılmış) token geçersiz olur. Başka bir süreçte (CLI) yapılan değişiklik dosya değişim zamanından algılanır ve **yeniden başlatmadan** uygulanır.

CLI (doğrulandı):

```bash
python -m stack_kit gate status
python -m stack_kit gate disable mcp            # bridge | mcp | hook | all
python -m stack_kit gate enable all
python -m stack_kit gate rotate                 # yeni köprü token'ı (bir kez yazdırılır)
python -m stack_kit gate rotate hook-secret
python -m stack_kit gate revoke token           # token | hook-secret
```

Panelden yönetim isteğe bağlı paket **komuta-stack-ui** ile (`/ui/api/bridge`).

## 9. Telegram

```python
TelegramBot(token=None, *, allowed_chat_ids=None, stack=None, api_base="https://api.telegram.org",
            poll_timeout=30, confirm_timeout=120.0, transport=None, backoff_base=1.0,
            backoff_max=60.0, set_commands=True, conflict_delay=5.0)
```

| Parametre | Anlamı |
|---|---|
| `token` | Varsayılan `TELEGRAM_BOT_TOKEN`; maskelenmek üzere kaydedilir. |
| `allowed_chat_ids` | Varsayılan `ALLOWED_CHAT_IDS` (virgüllü tam sayılar; grup kimlikleri negatif). Boşsa yalnız `/id` ve `/start` yanıt verir. |
| `stack` | Komutların okunduğu stack (varsayılan geçerli stack). |
| `poll_timeout` | `getUpdates` uzun polling süresi (sn). |
| `confirm_timeout` | `ask_confirm` bekleme süresi (sn); dolunca `False`. |
| `transport` | Testler için `httpx.MockTransport`. |
| `backoff_base`, `backoff_max` | Ağ/sunucu hatasında üstel bekleme. |
| `set_commands` | Açılışta `setMyCommands` ile komut menüsünü yayınla (hata verirse yok sayılır). |
| `conflict_delay` | 409 (başka bir örnek polling yapıyor / webhook kurulu) sonrası en az bekleme. |

Yöntemler: `command(name, help="")` (stack'e kaydeder), `on_message(fn)` (komut olmayan metin, yalnız izinli sohbetlerden), `await send(chat_id, text, **kwargs)` (4096 karakterlik parçalara böler; ekstra parametreler son parçaya), `await ask_confirm(chat_id, text, *, timeout=None, yes=..., no=..., user_id=None) -> bool` (`user_id` verilirse düğmeye yalnız o kullanıcı basabilir), `await run_tool(chat_id, name, args=None, *, via=None, user_id=None) -> dict` (`via`: `Stack` veya `Bridges`; `needs_confirmation` gelirse düğmeli onay ister, reddedilirse `{"ok": false, "error": {"code": "cancelled"}}`), `await api(method, **params)`, `await process_update(update)`, `await run()`, `await stop()`, `await aclose()`, `help_text()`, `is_allowed(chat_id)`.

`CommandContext`: `bot`, `chat_id`, `user_id`, `text`, `command` (komut değilse `None`), `args` (boşlukla bölünmüş), `arg_text` (komuttan sonraki ham metin), `message`, `await reply(text)`, `await confirm(text)`, `await run_tool(name, args, via=None)`. `confirm` ve `run_tool` onayı **komutu gönderen kullanıcıya** bağlar: grup sohbetinde başkası basarsa düğme çalışmaz ve "Bu onay sana ait değil" uyarısı (alert) görür. İşleyici `str` dönerse yanıt olarak gönderilir.

Davranış:

- Komutlar yalnız yeni mesajlarda (`message`) çalışır; düzenlenen mesajlar (`edited_message`) yok sayılır ve `getUpdates` bunları istemez (bir düzenleme komutu yeniden çalıştıramaz).
- `/al@BotAdi ...` biçimi desteklenir. Yerleşik `/help` ve `/id` (ve `/start`) aynı adla bir komut kaydedilirse onun yerine geçer.
- İşleyiciler görev olarak çalışır (polling döngüsü düğme beklerken tıkanmaz).
- `ToolError` → `<mesaj>`; diğer istisna → genel hata metni (ayrıntı yalnız log'da, token maskeli).
- Onay düğmesine yalnız aynı sohbetten ve izinli sohbetten basılabilir; başka sohbetten gelen basış reddedilir.
- Hatalar: ağ kopması → üstel bekleme; 409 → `conflict_delay`; 429 → `retry_after`; 401/404 → "token reddedildi" log'u ve bot durur.
- Token hiçbir log'a yazılmaz: httpx/httpcore INFO log'ları susturulur, log kayıtları maskelenir, `repr(bot)` token içermez.
- Modül düzeyi `command(name, help)` geçerli stack'e kaydeder.
- Bot'u HTTP köprüsüyle aynı süreçte çalıştırmak için: `stack.background(bot.run)` ve `stack.on_shutdown(bot.aclose)` (bkz. `examples/telegram_bot.py`).

`split_message(text, limit=4096) -> list[str]`: önce satır sonundan, sonra boşluktan, en son sert böler.

## 10. Ayarlar ve sırlar

| Fonksiyon | Davranış |
|---|---|
| `env_str(name, default=None)` | Boş/eksik → `default`; değer kırpılır. |
| `env_int(name, default)` / `env_float` | Geçersizse adı içeren `ValueError`. |
| `env_bool(name, default=False)` | `1/true/yes/on/y/evet` ve `0/false/no/off/n/hayır`; başka değer `ValueError`. |
| `env_list(name, default=None, *, sep=",")` | Bölünür, kırpılır, boşlar atılır. |
| `secret(name, default=None)` | `env_str` + maskeleme kaydı. |
| `load_dotenv(path=".env", *, override=False) -> dict` | Bağımlılıksız ayrıştırıcı: `#` yorumları, `export` öneki, tek/çift tırnak (çift tırnakta `\n`), tırnaksız değerde ` # yorum`. Var olan ortam değişkenleri kazanır (`override=True` hariç). Dosya yoksa `{}`. |
| `register_secret(value)` | 6 karakterden uzun değerleri maskeleme listesine ekler. |
| `redact(text)` | Kayıtlı sırları `***` yapar. |

## 11. Hatalar ve hata kodları

`ToolError(message, code="tool_error")`, `BridgeError(message, code="bad_request")`, `ErrorCode` sabitleri:

| Kod | HTTP | Ne zaman |
|---|---|---|
| `unauthorized` | 401 | Token/imza yok veya yanlış. |
| `rate_limited` | 429 | Çok fazla kimlik hatası (`Retry-After` başlığı). |
| `payload_too_large` | 413 | Gövde sınırı. |
| `bad_request` | 400 | Gövde JSON değil / şekil yanlış. |
| `not_found` | 404 | Araç, hook veya yol yok. |
| `invalid_args` | 422 | Argüman şemaya uymuyor (mesaj alan adlarını içerir, girilen değeri içermez). |
| `confirm_unknown` / `confirm_expired` / `confirm_mismatch` | 409 | Onay kimliği sorunları. |
| `tool_error` veya özel kod | 400 | `ToolError`. |
| `timeout` | 504 | Araç/hook süre sınırı (hata nesnesinde `outcome_unknown: true`); Bridges'te uzak zaman aşımı. |
| `in_progress` | 409 | Aynı `idempotency_key` ile çağrı hâlâ sürüyor (`outcome_unknown: true`). |
| `idempotency_conflict` | 409 | `idempotency_key` başka araç/argümanla kullanılmış. |
| `internal_error` | 500 | Beklenmeyen istisna (ayrıntı yalnız log'da). |
| `unreachable`, `remote_error`, `name_conflict` | — | Yalnız `Bridges` istemcisi. |
| `cancelled` | — | `TelegramBot.run_tool` kullanıcı reddetti. |
| `method_not_allowed` | 405 | `GET/DELETE /mcp`. |

## 12. CLI

```
python -m stack_kit [--env-file .env] tools      [--module M]... [--plugins-dir D] [--url URL] [--json]
python -m stack_kit [--env-file .env] call NAME [ARGS_JSON] [--confirmed] [--confirm-id ID] [--module M]... [--url URL]
python -m stack_kit [--env-file .env] doctor     [--module M]... [--plugins-dir D]
python -m stack_kit new-plugin AD [--plugins-dir D]
```

- Yerel mod: önce `--module` (veya `STACK_MODULES`, virgüllü) modüllerini içe aktarır, sonra plugin'leri yükler.
- `--url`: uzak köprü; token `BRIDGE_TOKEN` ortam değişkeninden (veya `--token`, ama süreç listesinde görünür).
- `call` çıkış kodu: başarı veya `needs_confirmation` → 0; hata → 1; geçersiz ARGS → 2.
- `doctor`: Python/bağımlılık sürümleri, sırlar için yalnız "set, N chars", `WEBHOOKS_OUT`/`BRIDGES` (parçalı biçimler dahil) için yalnız şema+host ve "token set", plugin durumu ve hataları. Sorun varsa çıkış kodu 1. **Sır değeri asla yazdırılmaz** (testle doğrulanır).
- `new-plugin AD`: `plugins/AD.py` şablonunu oluşturur (var olanı ezmez).
- Paket kurulursa aynı komutlar `stack-kit` adıyla da çalışır.

## 13. Ortam değişkenleri

| Değişken | Varsayılan | Kullanan |
|---|---|---|
| `BRIDGE_TOKEN` | üretilir | HTTP, MCP, hook, CLI `--url` |
| `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP` | `false` | onay |
| `HOOK_SECRET` | — | hook |
| `WEBHOOKS_OUT` | — | emit |
| `BRIDGES` | — | `Bridges.from_env` |
| `BRIDGE_<AD>_URL` + `BRIDGE_<AD>_TOKEN` | — | `Bridges.from_env` (parçalı biçim, `BRIDGES` ile birleşir, parçalı kazanır) |
| `WEBHOOKS_OUT_URL[_N]` + `WEBHOOKS_OUT_SECRET[_N]` | — | emit (N = 2..9; `WEBHOOKS_OUT`'a eklenir) |
| `PLUGINS_DIR` | `plugins` | plugin yükleyici, CLI |
| `BRIDGE_ENABLED`, `MCP_ENABLED`, `HOOKS_ENABLED` | — (açık) | köprü kapısı başlangıç değeri |
| `DATA_DIR` | `data` | `bridge-gate.json` |
| `HTTP_HOST` / `HTTP_PORT` | `0.0.0.0` / `8080` | `run()` |
| `STACK_NAME` / `STACK_VERSION` | `stack` / `0.0.0` | `Stack()` |
| `STACK_MODULES` | — | CLI |
| `TOOL_TIMEOUT` | `60` | araçlar |
| `EVENTS_BUFFER` | `500` | olay tamponu |
| `BRIDGE_MAX_BODY`, `HOOK_MAX_BODY`, `HOOK_TIMEOUT`, `HOOK_TOLERANCE` | 1048576, 262144, 10, 300 | HTTP |
| `HOOK_REQUIRE_TIMESTAMP` | `false` | hook tekrar koruması zorunlu |
| `WEBHOOKS_DRAIN_TIMEOUT` | `5` | kapanışta teslimat beklemesi |
| `AUTH_FAIL_LIMIT`, `AUTH_FAIL_WINDOW` | 10, 60 | hız sınırı |
| `WEBHOOKS_QUEUE_SIZE`, `WEBHOOKS_MAX_ATTEMPTS`, `WEBHOOKS_BACKOFF` | 1000, 5, 1.0 | giden webhook |
| `TELEGRAM_BOT_TOKEN`, `ALLOWED_CHAT_IDS` | — | Telegram |
| `LOG_LEVEL` | `INFO` | `run()` |

## 14. Tasarım kararları

Sözleşmenin (tasarım belgesi §7) açık bıraktığı yerlerde en güvenli ve en basit yorum seçildi:

1. **Manifest korumalıdır.** §7 için parantez içindeki açıklama ("manifest de korumalı; yalnız `/health` açık") uygulandı.
2. **HTTP durum kodları** gövdeye ek olarak anlamlıdır (tablo §11). Gövde her zaman `{ok, ...}` biçimindedir; istemciler gövdeye bakmalıdır. `needs_confirmation` 200 döner.
3. **Başarısız onay denemesi `confirm_id`'yi yakar.** Tahmin/deneme saldırılarını ve yanlış argümanla yeniden kullanımı engeller.
4. **MCP'de `needs_confirmation`** `isError: false` + "NOT executed" ile başlayan metin olarak döner; ikinci çağrının nasıl yapılacağı metinde yazar. `confirmed` kısayolu yalnız HTTP içindir; MCP'de ek argüman şemada olmadığı için reddedilir.
5. **MCP durumsuzdur:** yalnız JSON yanıt, oturum kimliği yok, SSE yok; `GET /mcp` ve `DELETE /mcp` 405. Desteklenen sürümler `2025-11-25`, `2025-06-18`, `2025-03-26`, `2024-11-05`; istenen sürüm desteklenmiyorsa en yenisi önerilir. Geçersiz `MCP-Protocol-Version` başlığı 400. Toplu istek (batch) desteklenir (görev tanımı gereği; 2025-06-18 belirtimi batch'i kaldırmış olsa da eski istemciler için zararsız). Bilinmeyen araç JSON-RPC `-32602`, araç hatası `isError: true`.
6. **Manifest ek alanları:** `commands` öğeleri `{name, help}` nesneleridir; ayrıca `hooks` ve `plugin_errors` alanları eklenmiştir (ek alanlar sözleşmeyi bozmaz).
7. **Hook ek kimlik yolları:** stack→stack için `X-Stack-Signature`, TradingView için yalnız açıkça istenen hook'larda `body_secret_field`. Sorgu dizesinde token **kabul edilmez** (log'lara sızar).
8. **Senkron araçlar iş parçacığında** çalışır; olay döngüsü bloklanmaz.
9. **Hız sınırı** yalnız kimlik hatalarını sayar (IP başına 10/60 sn) ve yalnız kimlik **doğrulanamadığında** uygulanır: geçerli token/imza blok sırasında da geçer. Köprü/MCP ile hook'lar ayrı sayaç kullanır (yanlış webhook imzaları köprü çağıranlarını kilitlemez).
10. **Üretilen token log'a bir kez yazılır** (sözleşme gereği); bu kayıt maskelenmez, başka hiçbir kayıtta görünmez.
11. **Telegram `/id` ve `/start`** izin listesinde olmayan sohbetlere de yanıt verir (yalnız sohbetin kendi kimliğini söyler); diğer her şey sessizce yok sayılır.
12. **`Bridges.call`** imzası `confirm_id=` / `confirmed=`; ağ hataları istisna değil sonuçtur, böylece AI döngüleri tek tip ele alır. Ad çakışması yapılandırma hatası olduğundan istisnadır.
13. **Kuyruk doluysa yeni olay düşürülür** (eski olaylar korunur); sayaçla izlenir.
14. **Parçalı ortam değişkenleri** (`BRIDGE_<AD>_URL/_TOKEN`, `WEBHOOKS_OUT_URL/_SECRET[_N]`) Komuta'da her değer kendi kaynağından geldiği için eklendi (sözleşme eki). Çakışmada parçalı biçim kazanır; yarım tanım (URL var, token/secret yok) açılışı durdurur, böylece erkenden yakalanır.
15. **Zaman aşımı sonucu belirsizdir** (`outcome_unknown: true`); para hareketi yapan araçlar için `idempotency_key` (10 dk) eklendi. Gövdede üst düzey alan olduğu için mevcut istemciler etkilenmez. HTTP'de (`/bridge/call`) ve `Bridges.call` içinde kullanılır.
16. **Telegram onayı kullanıcıya bağlıdır** ve `edited_message` komut çalıştırmaz.
17. **Hook `X-Timestamp`** isteğe bağlıdır; v1 biçimi geçerli kalır. Zaman damgalı imza başlık silinerek v1 imzasına dönüştürülemez (imzalanan metin farklıdır), bu yüzden geri dönüş güvenlidir.
18. **Sonsuz/NaN sayılar** araç argümanlarında reddedilir (JSON yanıtlarını bozar ve onay özetinde belirsizlik yaratır).
19. **Köprü kapısı** kapalı yüzeyde 404 döner (401 değil, varlık sızdırılmaz) ve kimlik denetiminden önce çalışır; varsayılan hepsi açık, böylece mevcut kurulumlar değişmez. Yönetim paneli çekirdekte değildir (ayrı paket `komuta-stack-ui`).
20. **Tek adım onay kısayolu `trade`/`admin` araçlarında varsayılan kapalı** (sızma testi bulgusu: ticaret stack'i ayarı unutursa para aracı tek adımda çalışmasın). Geriye uyumluluk: bu araçları `confirmed:true` ile tek adımda çağıran otomasyonlar artık `needs_confirmation` alır; `BRIDGE_ALLOW_ONESTEP_CONFIRM=1` eski davranışı geri getirir.
21. **MCP toplu istek ve yanıt boyutu sınırlı** (100 öğe, 1 MiB; env ile ayarlanır).
