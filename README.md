<div align="center">

# 🧩 komuta-stack-kit

**Komuta stack'lerinin ortak köprüsü.**
Bir Python fonksiyonu yaz, `@tool` de: HTTP köprüsü, MCP sunucusu, webhook, Telegram komutu ve diğer stack'lerden çağrılabilir araç olsun.

[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![MCP](https://img.shields.io/badge/MCP-Streamable%20HTTP-6E56CF)](docs/PROTOCOL.md#post-mcp--mcp-streamable-http-json-rpc-20)
[![Protocol](https://img.shields.io/badge/bridge%20protocol-v1-0A7EA4)](docs/PROTOCOL.md)
[![Tests](https://img.shields.io/badge/tests-pytest-success)](tests/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[English](README.en.md) · [API](docs/API.md) · [Protokol](docs/PROTOCOL.md) · [Güvenlik](docs/SECURITY.md) · [Tarifler](docs/RECIPES.md)

</div>

---

## İçindekiler

- [Ne işe yarar?](#ne-işe-yarar)
- [Mimari](#mimari)
- [Hızlı başlangıç](#hızlı-başlangıç)
- [Tek dosyayla ilk aracını yaz](#tek-dosyayla-ilk-aracını-yaz)
- [Plugin yaz (fork'la, `plugins/`'e koy)](#plugin-yaz)
- [Onay akışı: para hareketi asla tek tıkla değil](#onay-akışı)
- [Webhook giriş / çıkış](#webhook-giriş--çıkış)
- [Stack'leri birbirine bağla](#stackleri-birbirine-bağla)
- [Telegram](#telegram)
- [Yönetim arayüzü](#yönetim-arayüzü)
- [CLI](#cli)
- [Ayarlar](#ayarlar)
- [Stack reposuna ekleme (vendor)](#stack-reposuna-ekleme-vendor)
- [Geliştirici beceri paketi (Claude Code)](#geliştirici-beceri-paketi-claude-code)
- [Test](#test)
- [SSS](#sss)
- [Lisans](#lisans)

## Ne işe yarar?

| Özellik | Kısaca |
|---|---|
| 🛠️ **Araç kaydı** | `@tool("hava.durum", "...")` — tip ipuçlarından JSON şeması, sync/async fonksiyon. |
| 🔌 **Plugin yükleyici** | `plugins/*.py` açılışta yüklenir; bozuk plugin uygulamayı çökertmez, manifestte görünür. |
| 🌉 **HTTP köprüsü** | `/health`, `/bridge/manifest`, `/bridge/call/{ad}`, `/bridge/events`, `/hook/{ad}` — Bearer token, sabit zamanlı karşılaştırma, hız sınırı, gövde sınırı. |
| 🤖 **MCP sunucusu** | `POST /mcp` (Streamable HTTP, JSON-RPC 2.0): Claude ve diğer MCP istemcileri araçlarını doğrudan görür. |
| ✅ **Onay akışı** | `confirm=True` araçlar önce önizleme + tek kullanımlık `confirm_id`, sonra çalışır. MCP'de her zaman iki adım. |
| 📣 **Olaylar** | `emit("order.opened", data)` → bellek günlüğü + imzalı webhook (5 deneme, üstel geri çekilme). |
| 🔗 **Köprü istemcisi** | `Bridges.from_env()` ile başka stack'lerin araçlarını çağır; aynı süreçte `local`. |
| 💬 **Telegram** | Uzun polling, izin listesi, `@command`, otomatik `/help` `/id`, düğmeli onay — telegram kütüphanesi gerekmez. |
| 🖥️ **Yönetim arayüzü** | `mount_ui(...)` → `/ui`: Komuta girişi (ES256 JWT) veya parola, CSRF, sıkı CSP, ayar ve yalnız-yazılır sır depoları, ortak tasarım dili. |
| 🩺 **CLI** | `python -m stack_kit tools \| call \| doctor \| new-plugin` — `doctor` sır sızdırmaz. |

Bağımlılıklar yalnız **fastapi, uvicorn, httpx, pydantic>=2** (yönetim arayüzünün Komuta modu için isteğe bağlı `cryptography`: `[ui]`).

## Mimari

```mermaid
flowchart LR
    subgraph Dış dünya
        CL[Claude / MCP istemcisi]
        N8N[n8n / otomasyon]
        TV[TradingView / webhook kaynağı]
        TG[Telegram]
        RX[Webhook alıcıları]
    end

    subgraph Stack servisi
        direction TB
        APP[create_app<br/>FastAPI]
        REG[(Stack<br/>araçlar · hook'lar · komutlar)]
        PL[plugins/*.py]
        CF[ConfirmStore<br/>tek kullanımlık confirm_id]
        EV[EventLog + WebhookDispatcher]
        BOT[TelegramBot<br/>uzun polling]
        BR[Bridges istemcisi]
    end

    OTHER[Başka bir stack<br/>aynı protokol v1]

    CL -- "POST /mcp" --> APP
    N8N -- "POST /bridge/call/{ad}" --> APP
    TV -- "POST /hook/{ad}" --> APP
    TG <-- "getUpdates / sendMessage" --> BOT
    PL -- "@tool @hook @command" --> REG
    APP --> REG
    BOT --> REG
    REG --> CF
    REG -- "emit()" --> EV
    EV -- "imzalı POST" --> RX
    BR -- "Bearer" --> OTHER
    REG -. "local" .- BR
```

## Hızlı başlangıç

```bash
cd stack-kit
uv venv --python 3.12
uv pip install -e ".[dev]"
.venv/bin/python -m pytest            # hepsi yeşil olmalı
```

Örnek stack'i çalıştır:

```bash
BRIDGE_TOKEN=dev-token-change-me-0123456789 .venv/bin/python examples/hello_stack.py
```

Başka bir terminalde:

```bash
curl -s localhost:8080/health
# {"ok":true,"stack":"hello","version":"0.1.0"}

curl -s -X POST localhost:8080/bridge/call/hello.greet \
  -H "Authorization: Bearer dev-token-change-me-0123456789" \
  -H 'Content-Type: application/json' -d '{"args":{"name":"Ada"}}'
# {"ok":true,"result":{"text":"Merhaba Ada."}}
```

> `BRIDGE_TOKEN` vermezsen kit rastgele bir token üretir ve log'a **bir kez** yazar. Üretimde mutlaka kendin ver.

## Tek dosyayla ilk aracını yaz

`benim_stackim.py`:

```python
from stack_kit import ToolError, configure, run, tool

configure(name="hava", version="0.1.0")


@tool("hava.donustur", "Santigratı Fahrenhayta çevirir")
def donustur(celsius: float) -> dict:
    return {"fahrenheit": celsius * 9 / 5 + 32}


@tool("hava.alarm_sil", "Tüm alarmları siler", confirm=True, scope="admin")
async def alarm_sil(sehir: str) -> str:
    if not sehir:
        raise ToolError("şehir gerekli", code="invalid_args")
    return f"{sehir} alarmları silindi"


if __name__ == "__main__":
    run()
```

```bash
BRIDGE_TOKEN=dev-token-change-me-0123456789 .venv/bin/python benim_stackim.py
```

Bu kadar. `hava.donustur` artık şuralarda:

- HTTP: `POST /bridge/call/hava.donustur` gövde `{"args": {"celsius": 21}}`
- MCP: `hava_donustur` aracı (Claude'a ekleme: [Tarifler §3](docs/RECIPES.md#3-claude-desktop--claude-codea-mcp-eklemek))
- Başka stack: `await Bridges.from_env().call("hava.donustur", {"celsius": 21})`
- Manifest: `GET /bridge/manifest` (şema: `{"celsius": {"type": "number"}}`, zorunlu)

## Plugin yaz

Stack'i fork'la, `plugins/` klasörüne bir `.py` dosyası koy, yeniden başlat. Şablonla:

```bash
.venv/bin/python -m stack_kit new-plugin selam     # plugins/selam.py oluşturur
.venv/bin/python -m stack_kit tools                # selam.hello, selam.reset görünür
.venv/bin/python -m stack_kit call selam.hello '{"who": "Ada"}'
```

Kurallar:

- `_` ile başlayan dosyalar yüklenmez (yardımcı modüller için).
- Plugin hata verirse diğerleri yüklenmeye devam eder; hata log'a ve `/bridge/manifest` → `plugin_errors` alanına düşer, yarım kaydedilen araçları geri alınır.
- Araç adı `<stack>.<eylem>`, küçük harf. MCP'de nokta alt çizgiye döner.

## Onay akışı

Para hareketi yapan ya da geri alınamaz her araç `confirm=True` olmalı:

```mermaid
sequenceDiagram
    participant C as Çağıran (HTTP/MCP/Telegram)
    participant S as Stack
    C->>S: call mt5.buy {symbol, lot}
    S-->>C: needs_confirmation, preview, confirm_id (120 sn, tek kullanım)
    Note over C: İnsan önizlemeyi görür ve onaylar
    C->>S: call mt5.buy {aynı argümanlar} + confirm_id
    S-->>C: ok, result
```

- `confirm_id` araç adı + argüman özetine bağlıdır: argüman değişirse reddedilir. Süresi dolmuş, kullanılmış ya da yanlış denenmiş kimlik reddedilir.
- HTTP'de yetkili otomasyon `"confirmed": true` ile tek adımda çalıştırabilir; `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP=true` bu kısayolu kapatır.
- **MCP'de kısayol yoktur**; AI her zaman iki adım yapmak zorundadır.
- Telegram'da `ctx.run_tool(...)` önizlemeyi **Onayla / İptal** düğmeleriyle gösterir.

## Webhook giriş / çıkış

```python
from stack_kit import emit, hook

@hook("tv", body_secret_field="secret")     # TradingView: gizli anahtar gövdede
def tv(req):
    data = req.json()
    emit("signal.received", data)            # WEBHOOKS_OUT'a imzalı POST
    return {"accepted": True}
```

- Giriş kimliği: `X-Signature: sha256=<hmac(HOOK_SECRET, gövde)>`, Bearer token, başka stack'in imzası veya (yalnız izin verilen hook'ta) gövdedeki gizli alan.
- Çıkış: `X-Stack-Event`, `X-Stack-Timestamp`, `X-Stack-Signature: sha256=<hmac(secret, timestamp + "." + gövde)>`. Alıcı tarafta `verify_signature(...)` ya da [bağımsız Python/Node kodu](docs/RECIPES.md#5-giden-webhook-imzasını-doğrulama).

## Stack'leri birbirine bağla

```bash
BRIDGES='mt5=http://mt5-trader:8080|<mt5 token>,ai=local'
# Komuta'da (env interpolasyonu yok) parçalı biçim; BRIDGES ile birleşir, aynı adda bu kazanır:
BRIDGE_MT5_URL=http://mt5-trader:8080
BRIDGE_MT5_TOKEN=<mt5 token>
WEBHOOKS_OUT_URL=https://n8n.example/webhook/stack
WEBHOOKS_OUT_SECRET=<secret>                 # çoklu hedef: _2 ... _9
```

```python
from stack_kit import Bridges

bridges = Bridges.from_env()
print(await bridges.tools())                       # tüm köprülerin araçları
r = await bridges.call("mt5.price", {"symbol": "XAUUSD"})
```

Uzak manifest 60 sn önbelleklenir; iki köprü aynı araç adını sunarsa açık bir `name_conflict` hatası alırsın.

## Telegram

```python
from stack_kit import get_stack
from stack_kit.telegram import TelegramBot, command

@command("fiyat", help="Fiyat sorgula: /fiyat XAUUSD")
async def fiyat(ctx):
    r = await ctx.run_tool("mt5.price", {"symbol": ctx.args[0]})
    return str(r.get("result"))

bot = TelegramBot()                        # TELEGRAM_BOT_TOKEN, ALLOWED_CHAT_IDS
get_stack().background(bot.run)            # HTTP köprüsüyle aynı süreçte
get_stack().on_shutdown(bot.aclose)
```

`ALLOWED_CHAT_IDS` boşsa bot yalnız `/id` ve `/start`'a yanıt verir: chat kimliğini öğren, ekle. Ağ kopması, 409 ve 429 durumlarında bekleyip devam eder; token hiçbir log'a yazılmaz.

## Yönetim arayüzü

Her stack, Komuta girişiyle korunan küçük bir panel (`/ui`) açabilir: durum, ayarlar, yalnız-yazılır gizli değerler, kendi sayfalarınız. Derleme yok, dış istek yok; ortak tasarım dili (`komuta-ui.css`, `komuta-ui.js`) kitte.

```python
from stack_kit.ui import Setting, mount_ui, secret_store, secrets_router, settings_router, settings_store

settings = settings_store([Setting("MAX_LOT", "float", default=0.1, min=0.01, max=5)])
app = create_app(stack)
mount_ui(app, stack, title="Benim stack'im", static_dir="ui",
         api_router=[settings_router(settings), secrets_router(secret_store(), ["LLM_API_KEY"])])
```

| `UI_AUTH` | Ne zaman | Gerekli |
|---|---|---|
| `komuta` (varsayılan) | Komuta'da giriş korumalı yayın | `pip install "komuta-stack-kit[ui]"`, önerilen `UI_ALLOWED_HOSTS` |
| `password` | kendi sunucunuz / docker compose | `UI_PASSWORD` (8+ karakter) |
| `off` | yalnız yerel deneme | `UI_ALLOW_INSECURE=1` |

Kimlik yoksa arayüz kapalıdır (403). Komuta'da `/health`, `/bridge/`, `/mcp`, `/hook/` yollarını girişten muaf tutun; kendi token'larıyla korunmaya devam ederler. Ayrıntı: [docs/UI.md](docs/UI.md) · güvenlik: [docs/SECURITY.md](docs/SECURITY.md#yönetim-arayüzü-ui).

Denemek için (parola modu):

```bash
uv pip install -e ".[ui]"
UI_AUTH=password UI_PASSWORD=change-me-please BRIDGE_TOKEN=dev-token-change-me-0123456789 \
DATA_DIR=/tmp/ui-demo-data .venv/bin/python examples/ui_stack.py      # http://127.0.0.1:8080/ui/
```

## CLI

```bash
.venv/bin/python -m stack_kit tools                       # yerel araçlar (STACK_MODULES + plugins/)
.venv/bin/python -m stack_kit call hello.greet '{"name":"Ada"}' --module examples.hello_stack
.venv/bin/python -m stack_kit tools --url http://127.0.0.1:8080      # uzak (BRIDGE_TOKEN env)
.venv/bin/python -m stack_kit doctor                      # ortam + plugin durumu, sır yazdırmaz
.venv/bin/python -m stack_kit new-plugin ad
```

## Ayarlar

Tam tablo: [API.md §13](docs/API.md#13-ortam-değişkenleri). En önemlileri:

| Değişken | Varsayılan | Not |
|---|---|---|
| `BRIDGE_TOKEN` | üretilir | Tüm korumalı uçlar. |
| `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP` | `false` | HTTP `confirmed:true` kısayolunu kapatır. |
| `HOOK_SECRET` | — | Gelen webhook HMAC. |
| `WEBHOOKS_OUT` / `WEBHOOKS_OUT_URL[_N]` + `_SECRET[_N]` | — | Olay hedefleri. |
| `BRIDGES` / `BRIDGE_<AD>_URL` + `_TOKEN` | — | Diğer stack'ler. |
| `PLUGINS_DIR` | `plugins` | |
| `HTTP_HOST` / `HTTP_PORT` | `0.0.0.0` / `8080` | |
| `TELEGRAM_BOT_TOKEN` / `ALLOWED_CHAT_IDS` | — | |

`run()` açılışta `.env` dosyasını (varsa) okur; ortamda olan değer kazanır. Örnek: [.env.example](.env.example).

## Stack reposuna ekleme (vendor)

Komuta build'i yalnız stack reposunun içeriğini görür; bu yüzden kit her stack'e kopyalanır:

```bash
scripts/sync-kit.sh ../mt5-trader            # ../mt5-trader/stack_kit/ güncellenir
scripts/sync-kit.sh ../mt5-trader --skills   # + skills-shared/* → ../mt5-trader/.claude/skills/
```

Vendor edilen klasörde `VENDORED.txt` bulunur; orada değişiklik yapma, kit'i değiştirip yeniden kopyala.

## Geliştirici beceri paketi (Claude Code)

- `.claude/skills/` — bu repo için: `extend-kit`, `new-plugin`, `add-tool`, `add-hook`, `add-bridge`, `emit-event`, `add-mcp-client`.
- `skills-shared/` — stack repolarına kopyalanan ortak şablonlar: `add-tool`, `add-hook`, `add-bridge`, `emit-event`, `add-mcp-client`, `deploy-to-komuta`, `validate-stack`.
- [CLAUDE.md](CLAUDE.md) / [AGENTS.md](AGENTS.md) — repo haritası, komutlar, asla-yapma listesi.

## Test

```bash
scripts/check.sh                 # .venv yoksa kurar, kurulumu yapar, pytest çalıştırır
```

Kapsam: şema üretimi, plugin yükleme ve bozuk plugin, kimlik (yok/yanlış/doğru) ve hız sınırı, onay akışı (süre dolumu, yeniden kullanım, farklı argüman), MCP el sıkışma + toplu istek + hata kodları, hook HMAC, emit → imzalı webhook + yeniden deneme, Bridges (uzak ASGI + yerel + parçalı ortam), Telegram (sahte API), CLI `doctor`'ın sır sızdırmaması.

## SSS

<details><summary><b>BRIDGE_TOKEN'ı unuttum, servis neden her açılışta farklı token istiyor?</b></summary>

Token verilmezse her açılışta yenisi üretilir ve log'a bir kez yazılır. Kalıcı olsun diye `BRIDGE_TOKEN` ortam değişkenini (Komuta'da `secrets` + `valueFrom.secret`) ayarla.
</details>

<details><summary><b>AI (MCP) benim yerime işlem açabilir mi?</b></summary>

`confirm=True` araçlarda hayır: MCP'de ilk çağrı yalnız önizleme döner; çalıştırmak için tek kullanımlık `_confirm_id` ile ikinci bir çağrı gerekir ve bu kimlik argümanlara bağlıdır. İstemcinin bu adımı senin onayınla yapması beklenir.
</details>

<details><summary><b>Senkron fonksiyon yazabilir miyim?</b></summary>

Evet. Senkron araçlar iş parçacığı havuzunda çalışır, sunucuyu bloklamaz. Paylaşılan kaynakları (SQLite bağlantısı gibi) buna göre koru.
</details>

<details><summary><b>Bir plugin bozuksa ne olur?</b></summary>

Uygulama açılır, diğer plugin'ler çalışır. Hata log'a ve `GET /bridge/manifest` yanıtındaki `plugin_errors` listesine yazılır; `python -m stack_kit doctor` da gösterir.
</details>

<details><summary><b>Neden <code>BRIDGE_MT5_URL</code> + <code>BRIDGE_MT5_TOKEN</code> gibi parçalı değişkenler var?</b></summary>

Komuta ortam değerlerini birleştirmez: servis adresi `valueFrom.service`'ten, token `valueFrom.secret`'tan gelir. `ad=url|token` tek değişkende üretilemediği için kit iki parçayı kendisi birleştirir.
</details>

<details><summary><b>Birden fazla replika çalıştırabilir miyim?</b></summary>

Onay kimlikleri ve olay tamponu bellektedir, replikalar arasında paylaşılmaz. Onay akışı kullanan stack'leri tek replika çalıştır.
</details>

<details><summary><b>TradingView başlık gönderemiyor, nasıl doğrulanıyor?</b></summary>

Hook'u `@hook("tv", body_secret_field="secret")` ile aç; gövdedeki `secret` alanı `HOOK_SECRET` ile sabit zamanlı karşılaştırılır ve işleyiciden önce silinir. Ayrıntı: [Tarifler §2](docs/RECIPES.md#2-tradingview-alarmını-almak).
</details>

## Lisans

[MIT](LICENSE)
