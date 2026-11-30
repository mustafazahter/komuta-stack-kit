<div align="center">

<img src="assets/komuta-stack-banner.svg" alt="Komuta Stack" width="100%">

# komuta-stack-kit

**Her projeyi ortak bir [Komuta](https://komuta.io/tr) stack'ine uyduran geliştirici kiti.**
Bir Python fonksiyonu yaz, `@tool` de: projenin işlevi HTTP köprüsünde, MCP sunucusunda ve diğer stack'lerde çağrılabilir bir araç olsun. Projen hangi alanda olursa olsun aynı küçük çekirdek yeter.

[![Komuta Stack](https://img.shields.io/badge/Komuta-Stack-0A7EA4)](https://komuta.io/tr/docs/stacks/stacks)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![MCP](https://img.shields.io/badge/MCP-Streamable%20HTTP-6E56CF)](docs/tr/PROTOCOL.md#post-mcp--mcp-streamable-http-json-rpc-20)
[![Bridge protocol v1](https://img.shields.io/badge/bridge%20protocol-v1-0A7EA4)](docs/tr/PROTOCOL.md)
[![Tests](https://img.shields.io/badge/tests-pytest-success)](tests/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[English](README.md) · Türkçe · [API](docs/tr/API.md) · [Protokol](docs/tr/PROTOCOL.md) · [Güvenlik](docs/tr/SECURITY.md) · [Tarifler](docs/tr/RECIPES.md)

</div>

---

## İçindekiler

- [Ne işe yarar?](#ne-işe-yarar)
- [Mimari](#mimari)
- [Hızlı başlangıç](#hızlı-başlangıç)
- [Tek dosyayla ilk aracını yaz](#tek-dosyayla-ilk-aracını-yaz)
- [Mevcut projeyi stack'e çevir](#mevcut-projeyi-stacke-çevir)
- [Plugin yaz (fork'la, `plugins/`'e koy)](#plugin-yaz)
- [Onay akışı: geri alınamaz iş onayla çalışır](#onay-akışı)
- [Stack'leri birbirine bağla](#stackleri-birbirine-bağla)
- [Köprü kapısı](#köprü-kapısı)
- [CLI](#cli)
- [Ayarlar](#ayarlar)
- [İsteğe bağlı modüller](#istege-bagli-moduller)
  - [Olaylar ve webhook](#olaylar-ve-webhook)
  - [Kanal modülü](#kanal-modülü-sohbet-kanalı-gerektiren-stackler-için)
  - [Yönetim paneli (`stack_ui`)](#yönetim-paneli-stack_ui)
- [Stack reposuna ekleme (vendor)](#stack-reposuna-ekleme-vendor)
- [Geliştirici beceri paketi (Claude Code)](#geliştirici-beceri-paketi-claude-code)
- [Test](#test)
- [SSS](#sss)
- [Lisans](#lisans)

## Ne işe yarar?

Kitin amacı bir **şema** sunmaktır: projeyi analiz edip ortak bir stack biçimine uydurmak. Çekirdekte her projeye uyan parçalar vardır; kanal, bot ve bildirim gibi parçalar onları kullanan projeler için isteğe bağlı modül olarak gelir.

| Çekirdek | Kısaca |
|---|---|
| **Araç kaydı** | `@tool("hava.durum", "...")`: tip ipuçlarından JSON şeması, sync/async fonksiyon. |
| **Plugin yükleyici** | `plugins/*.py` açılışta yüklenir; bozuk plugin uygulamayı çökertmez, manifestte görünür. |
| **HTTP köprüsü** | `/health`, `/bridge/manifest`, `/bridge/call/{ad}`, `/bridge/events`: Bearer token, sabit zamanlı karşılaştırma, hız sınırı, gövde sınırı. |
| **MCP sunucusu** | `POST /mcp` (Streamable HTTP, JSON-RPC 2.0): Claude ve diğer MCP istemcileri araçlarını doğrudan görür. |
| **Onay akışı** | `confirm=True` araçlar önce önizleme + tek kullanımlık `confirm_id`, sonra çalışır. MCP'de her zaman iki adım. |
| **Köprü istemcisi** | `Bridges.from_env()` ile başka stack'lerin araçlarını çağır; aynı süreçte `local`. |
| **Köprü kapısı** | `/bridge`, `/mcp`, `/hook` ayrı ayrı açılıp kapanır; kapalı yüzey 404 döner. |
| **CLI** | `python -m stack_kit tools \| call \| doctor \| new-plugin \| gate`: `doctor` sır sızdırmaz. |

Bağımlılıklar yalnız **fastapi, uvicorn, httpx, pydantic>=2**. Yönetim paneli isteğe bağlıdır: ayrı paket [**komuta-stack-ui**](#yönetim-paneli-stack_ui) (`stack_ui`). Olay/webhook ve sohbet kanalı gibi belirli ihtiyaçlara yönelik parçalar [isteğe bağlı modüller](#istege-bagli-moduller) altındadır.

## Mimari

```mermaid
flowchart LR
    subgraph Dış dünya
        CL[Claude / MCP istemcisi]
        AUTO[n8n / otomasyon / başka servis]
    end

    subgraph Stack servisi
        direction TB
        APP[create_app<br/>FastAPI]
        REG[(Stack<br/>araçlar · hook'lar)]
        PL[plugins/*.py]
        CF[ConfirmStore<br/>tek kullanımlık confirm_id]
        BR[Bridges istemcisi]
    end

    OTHER[Başka bir Komuta stack'i<br/>aynı protokol v1]

    CL -- "POST /mcp" --> APP
    AUTO -- "POST /bridge/call/{ad}" --> APP
    PL -- "@tool" --> REG
    APP --> REG
    REG --> CF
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
- MCP: `hava_donustur` aracı (Claude'a ekleme: [Tarifler §3](docs/tr/RECIPES.md#3-claude-desktop--claude-codea-mcp-eklemek))
- Başka stack: `await Bridges.from_env().call("hava.donustur", {"celsius": 21})`
- Manifest: `GET /bridge/manifest` (şema: `{"celsius": {"type": "number"}}`, zorunlu)

## Mevcut projeyi stack'e çevir

Kitin asıl işi, projeyi olduğu gibi bırakıp ona ortak bir yüz vermektir: işlevlerini `@tool` olarak sarar, Dockerfile, `/health`, ortam/sır ayrımı ve `komuta.yaml` ile Komuta'ya hazır hâle getirirsin.

- **Dönüştürücü:** `komuta-stack-spec` reposundaki `convert-project-to-stack` becerisi projeyi analiz edip bu adımları sırayla yürütür; `new-stack-from-template` şablondan sıfırdan başlatır.
- **Örnek:** kit ile yazılmış, km-ai'ye köprüyle bağlanan küçük bir stack (`km-ai` reposunda `examples/ornek-stack/`).
- Projenin alanı ne olursa olsun çekirdek yeterlidir; kanal ya da webhook gereken proje bunları üstüne ekler.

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

Geri alınamaz ya da para hareketi yapan her araç `confirm=True` olmalı:

```mermaid
sequenceDiagram
    participant C as Çağıran (HTTP/MCP)
    participant S as Stack
    C->>S: call siparis.iptal {siparis_no}
    S-->>C: needs_confirmation, preview, confirm_id (120 sn, tek kullanım)
    Note over C: İnsan önizlemeyi görür ve onaylar
    C->>S: call siparis.iptal {aynı argümanlar} + confirm_id
    S-->>C: ok, result
```

- `confirm_id` araç adı + argüman özetine bağlıdır: argüman değişirse reddedilir. Süresi dolmuş, kullanılmış ya da yanlış denenmiş kimlik reddedilir.
- HTTP'de yetkili otomasyon `"confirmed": true` ile tek adımda çalıştırabilir; `scope` değeri `trade`/`admin` olan onaylı araçlarda bu kısayol varsayılan **kapalıdır** (iki adım zorunlu); yalnız `BRIDGE_ALLOW_ONESTEP_CONFIRM=1` ile açılır. `read` kapsamlı onaylı araçlarda eskisi gibi çalışır. `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP=true` bu kısayolu kapatır.
- **MCP'de her zaman iki adım vardır**: AI önce önizleme adımını, sonra onay adımını yapmak zorundadır.
- İsteğe bağlı kanal modülünde `ctx.run_tool(...)` önizlemeyi kullanıcıya gösterip onay ister.

## Stack'leri birbirine bağla

```bash
BRIDGES='siparis=http://siparis-stack:8080|<siparis token>,ai=local'
# Komuta'da parçalı biçimi kullan (her değer ayrı değişkende); BRIDGES ile birleşir, aynı adda bu kazanır:
BRIDGE_SIPARIS_URL=http://siparis-stack:8080
BRIDGE_SIPARIS_TOKEN=<siparis token>
```

```python
from stack_kit import Bridges

bridges = Bridges.from_env()
print(await bridges.tools())                       # tüm köprülerin araçları
r = await bridges.call("siparis.durum", {"no": "1042"})
```

Uzak manifest 60 sn önbelleklenir; iki köprü aynı araç adını sunarsa açık bir `name_conflict` hatası alırsın.

## Köprü kapısı

`/bridge/*`, `/mcp`, `/hook/*` ayrı ayrı kapatılabilir; kapalı yüzey 404 döner. Varsayılan hepsi açık.

```bash
python -m stack_kit gate status
python -m stack_kit gate disable mcp
python -m stack_kit gate rotate          # yeni köprü token'ı: yalnız bir kez gösterilir, yalnız özeti saklanır
```

Ayrıntı: [API.md §8b](docs/tr/API.md#8b-köprü-kapısı-bridgegate).

## CLI

```bash
.venv/bin/python -m stack_kit tools                       # yerel araçlar (STACK_MODULES + plugins/)
.venv/bin/python -m stack_kit call hello.greet '{"name":"Ada"}' --module examples.hello_stack
.venv/bin/python -m stack_kit tools --url http://127.0.0.1:8080      # uzak (BRIDGE_TOKEN env)
.venv/bin/python -m stack_kit doctor                      # ortam + plugin durumu, sır yazdırmaz
.venv/bin/python -m stack_kit new-plugin ad
```

## Ayarlar

Tam tablo: [API.md §13](docs/tr/API.md#13-ortam-değişkenleri). Çekirdeğin en önemlileri:

| Değişken | Varsayılan | Not |
|---|---|---|
| `BRIDGE_TOKEN` | üretilir | Tüm korumalı uçlar. |
| `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP` | `false` | HTTP `confirmed:true` kısayolunu kapatır. |
| `BRIDGES` / `BRIDGE_<AD>_URL` + `_TOKEN` | — | Diğer stack'ler. |
| `PLUGINS_DIR` | `plugins` | |
| `HTTP_HOST` / `HTTP_PORT` | `0.0.0.0` / `8080` | |

İsteğe bağlı modüllerin ayarları (`HOOK_SECRET`, `WEBHOOKS_OUT*`, `TELEGRAM_BOT_TOKEN`, `ALLOWED_CHAT_IDS`) ilgili bölümde.

`run()` açılışta `.env` dosyasını (varsa) okur; ortamda olan değer kazanır. Örnek: [.env.example](.env.example).

<a id="istege-bagli-moduller"></a>

## İsteğe bağlı modüller

Bu modüller çekirdeğin yanında durur: kit bunları hazır bir şema olarak taşır, ihtiyacı olan stack'e eklenir.

### Olaylar ve webhook

Bir stack dışarıya olay bildirecekse ya da dışarıdan webhook alacaksa:

```python
from stack_kit import emit, hook

@hook("tv", body_secret_field="secret")     # gizli anahtar gövdede gelen kaynaklar için
def tv(req):
    data = req.json()
    emit("signal.received", data)            # WEBHOOKS_OUT'a imzalı POST
    return {"accepted": True}
```

- Giriş kimliği: `X-Signature: sha256=<hmac(HOOK_SECRET, gövde)>`, Bearer token, başka stack'in imzası veya (yalnız izin verilen hook'ta) gövdedeki gizli alan.
- Çıkış: `X-Stack-Event`, `X-Stack-Timestamp`, `X-Stack-Signature: sha256=<hmac(secret, timestamp + "." + gövde)>`. Alıcı tarafta `verify_signature(...)` ya da [bağımsız Python/Node kodu](docs/tr/RECIPES.md#5-giden-webhook-imzasını-doğrulama).
- Ayarlar: `HOOK_SECRET` (gelen HMAC), `WEBHOOKS_OUT` / `WEBHOOKS_OUT_URL[_N]` + `_SECRET[_N]` (çoklu hedef `_2` ... `_9`; 5 deneme, üstel geri çekilme).

### Kanal modülü (sohbet kanalı gerektiren stack'ler için)

Bazı stack'lerin kullanıcıyla bir sohbet kanalından konuşması gerekir. Kit bunun için hazır bir kanal uygulaması taşır: **Telegram** (`stack_kit.telegram`). Telegram bir örnektir, kit'in kendisi kanala bağlı değildir: aynı kalıp başka kanallar için de geçerlidir (km-ai'de WhatsApp, Microsoft Teams, Slack ve e-posta kanalları aynı mantıkla yazılmıştır). Uzun polling, izin listesi, `@command`, otomatik `/help` `/id`, düğmeli onay sağlar; telegram kütüphanesi gerekmez.

```python
from stack_kit import get_stack
from stack_kit.telegram import TelegramBot, command

@command("durum", help="Durum sorgula: /durum 1042")
async def durum(ctx):
    r = await ctx.run_tool("siparis.durum", {"no": ctx.args[0]})
    return str(r.get("result"))

bot = TelegramBot()                        # TELEGRAM_BOT_TOKEN, ALLOWED_CHAT_IDS
get_stack().background(bot.run)            # HTTP köprüsüyle aynı süreçte
get_stack().on_shutdown(bot.aclose)
```

`ALLOWED_CHAT_IDS` boşsa bot yalnız `/id` ve `/start`'a yanıt verir: chat kimliğini öğren, ekle. Ağ kopması, 409 ve 429 durumlarında bekleyip devam eder; token hiçbir log'a yazılmaz. Komutlar `stack.commands` kayıt defterindedir; kanal-bağımsız çalıştırıcı için km-ai'deki `ai_bot/commands.py` bir örnektir.

### Yönetim paneli (`stack_ui`)

Stack tarayıcıdan yönetilecekse ayrı paket **komuta-stack-ui** (`stack_ui`) eklenir: giriş (Komuta kimliği veya parola), ayarlar, yalnız-yazılır sırlar ve köprü kapısı (`/bridge`, `/mcp`, `/hook` aç/kapat, token). Çekirdek ondan bağımsızdır; panel kullanmayan stack'in kodu olduğu gibi kalır.

```python
from stack_kit import create_app
from stack_ui import mount_ui

app = create_app(stack)
mount_ui(app, stack, title="My stack", static_dir="ui", default_auth="password")
```

Kurulum, çalışan örnek ve kimlik modları: [komuta-stack-ui](https://github.com/mustafazahter/komuta-stack-ui/blob/main/README.tr.md).

## Stack reposuna ekleme (vendor)

Komuta build'i stack reposunun içeriğinden yapılır; bu yüzden kit her stack'e kopyalanır:

```bash
scripts/sync-kit.sh ../siparis-stack            # ../siparis-stack/stack_kit/ güncellenir
scripts/sync-kit.sh ../siparis-stack --skills   # + skills-shared/* → ../siparis-stack/.claude/skills/
```

Vendor edilen klasörde `VENDORED.txt` bulunur; değişikliği kit'te yap ve yeniden kopyala.

## Geliştirici beceri paketi (Claude Code)

- `.claude/skills/`: bu repo için `extend-kit`, `new-plugin`, `add-tool`, `add-hook`, `add-bridge`, `emit-event`, `add-mcp-client`.
- `skills-shared/`: stack repolarına kopyalanan ortak şablonlar: `add-tool`, `add-hook`, `add-bridge`, `emit-event`, `add-mcp-client`, `deploy-to-komuta`, `validate-stack`.
- [CLAUDE.md](CLAUDE.md) / [AGENTS.md](AGENTS.md): repo haritası, komutlar, asla-yapma listesi.

## Test

```bash
scripts/check.sh                 # .venv yoksa kurar, kurulumu yapar, pytest çalıştırır
```

Kapsam: şema üretimi, plugin yükleme ve bozuk plugin, kimlik (yok/yanlış/doğru) ve hız sınırı, onay akışı (süre dolumu, yeniden kullanım, farklı argüman), MCP el sıkışma + toplu istek + hata kodları, Bridges (uzak ASGI + yerel + parçalı ortam), CLI `doctor`'ın sır sızdırmaması; isteğe bağlı modüllerde hook HMAC, emit → imzalı webhook + yeniden deneme ve Telegram (sahte API).

## SSS

<details><summary><b>BRIDGE_TOKEN'ı unuttum, servis neden her açılışta farklı token istiyor?</b></summary>

Token verilmezse her açılışta yenisi üretilir ve log'a bir kez yazılır. Kalıcı olsun diye `BRIDGE_TOKEN` ortam değişkenini (Komuta'da `secrets` + `valueFrom.secret`) ayarla.
</details>

<details><summary><b>AI (MCP) benim yerime işlem açabilir mi?</b></summary>

`confirm=True` araçlarda senin onayını bekler: MCP'de ilk çağrı önizleme döner; çalıştırmak için tek kullanımlık `_confirm_id` ile ikinci bir çağrı gerekir ve bu kimlik argümanlara bağlıdır. İstemcinin bu adımı senin onayınla yapması beklenir.
</details>

<details><summary><b>Projemin Telegram ya da başka bir kanalla işi yok, kit gene uyar mı?</b></summary>

Evet. Çekirdek (araç kaydı, plugin, köprü, MCP, onay akışı) kanaldan bağımsızdır; kanal ve webhook [isteğe bağlı modüllerdir](#istege-bagli-moduller), kullanmazsan koda girmez ve ayar istemez.
</details>

<details><summary><b>Senkron fonksiyon yazabilir miyim?</b></summary>

Evet. Senkron araçlar iş parçacığı havuzunda çalışır, sunucuyu bloklamaz. Paylaşılan kaynakları (SQLite bağlantısı gibi) buna göre koru.
</details>

<details><summary><b>Bir plugin bozuksa ne olur?</b></summary>

Uygulama açılır, diğer plugin'ler çalışır. Hata log'a ve `GET /bridge/manifest` yanıtındaki `plugin_errors` listesine yazılır; `python -m stack_kit doctor` da gösterir.
</details>

<details><summary><b>Neden <code>BRIDGE_SIPARIS_URL</code> + <code>BRIDGE_SIPARIS_TOKEN</code> gibi parçalı değişkenler var?</b></summary>

Komuta'da her ortam değeri kendi kaynağından gelir: servis adresi `valueFrom.service`'ten, token `valueFrom.secret`'tan. Kit iki parçayı `ad=url|token` biçiminde kendisi birleştirir. Bkz. Komuta [ortam değişkenleri](https://komuta.io/tr/docs/services/services-environment-variables).
</details>

<details><summary><b>Birden fazla replika çalıştırabilir miyim?</b></summary>

Onay kimlikleri ve olay tamponu her replikanın kendi belleğindedir; onay akışı kullanan stack'leri tek replika çalıştır.
</details>

<details><summary><b>Gizli anahtarı gövdede gönderen bir webhook kaynağı nasıl doğrulanıyor?</b></summary>

Hook'u `@hook("tv", body_secret_field="secret")` ile aç; gövdedeki `secret` alanı `HOOK_SECRET` ile sabit zamanlı karşılaştırılır ve işleyiciden önce silinir. Ayrıntı: [Tarifler §2](docs/tr/RECIPES.md#2-tradingview-alarmını-almak) (isteğe bağlı webhook modülü).
</details>

## Lisans

[MIT](LICENSE)
