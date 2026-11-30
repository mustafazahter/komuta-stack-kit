[English](../SECURITY.md) · Türkçe

# Güvenlik

## Tehdit modeli

Bir stack servisi internete açık olabilir (Komuta `network.public: true`) ve para hareketi yapan araçlar taşıyabilir. Varsayımlar:

- `BRIDGE_TOKEN`'ı bilen her çağıran **tam yetkilidir** (tek token, rol yok). `scope` alanı bilgi amaçlıdır, yetki sınırı değildir.
- Ağ TLS ile korunur (Komuta alan adı / ters vekil). Düz HTTP'yi yalnız yerel ağda kullanın.
- AI istemcileri (MCP) hata yapabilir veya istem enjeksiyonuna uğrayabilir; bu yüzden `confirm=True` araçlar MCP'de her zaman insan onayı gerektiren iki adımlıdır.

## Sağlanan korumalar

| Konu | Koruma |
|---|---|
| Kimlik | Bearer veya `X-Bridge-Token`; `hmac.compare_digest` ile sabit zamanlı. Yalnız `/health` açık. Sorgu dizesinde token kabul edilmez. |
| Token yoksa | Rastgele 256 bit token üretilir, log'a **bir kez** yazılır. Her yeniden başlatmada değişir; üretimde `BRIDGE_TOKEN` verin. |
| Kaba kuvvet | IP başına 60 sn'de 10 kimlik hatası → 60 sn `429` yalnız kimliği doğrulanamayan isteklere; geçerli token/imza her zaman geçer. Köprü/MCP ve hook ayrı sayaç (birinin hataları diğerini kilitlemez). |
| Gövde boyutu | `/bridge/call` ve `/mcp` 1 MiB, `/hook/*` 256 KiB; önce `Content-Length`, sonra akış sırasında sayılır. |
| Onay | `confirm_id` araç adı + argüman özetine bağlı, tek kullanımlık (başarısız deneme de yakar), 120 sn. Önizleme sonrası argüman değiştirilemez. MCP'de her zaman iki adım. Sonsuz/NaN sayılar reddedilir. |
| Zaman aşımı | `timeout` yanıtı `outcome_unknown: true` taşır: senkron araç arka planda bitebilir. Para hareketi yapan çağrılarda `idempotency_key` kullanın; aynı anahtarla yeniden deneme işlemi ikinci kez yapmaz, gerçek sonucu döner (10 dk, bellekte). |
| Webhook giriş | HMAC-SHA256 (`X-Signature`), sabit zamanlı; `X-Timestamp` veya stack→stack biçimde ±300 sn zaman damgası. Hook adı kimlik doğrulanmadan açığa çıkmaz (401, 404 değil). İşleyici süre sınırı 10 sn. Kimliksiz aşırı derin JSON 401 alır (500 değil). |
| Webhook çıkış | Her istek zaman damgası + HMAC ile imzalı; alıcı tekrar oynatmayı reddedebilir. Kuyruk sınırlı. |
| Hata sızıntısı | Araç/hook istisnaları dışarıya yalnız `internal_error` + genel mesaj olarak döner. `invalid_args` mesajı alan adı ve kuralı içerir, girilen değeri içermez. FastAPI `/docs` ve `/openapi.json` kapalı. |
| Log | `create_app` ve `TelegramBot` log kayıt fabrikasını sarar: kayıtlı her sır (`BRIDGE_TOKEN`, `HOOK_SECRET`, `WEBHOOKS_OUT` secret'ları, köprü token'ları, `TELEGRAM_BOT_TOKEN`, `secret()` ile okunanlar) mesajlarda ve iz kayıtlarında `***` olur. httpx/httpcore INFO log'ları (Telegram URL'si token içerir) susturulur. |
| Manifest | Token, secret veya ortam değeri içermez. Plugin hata metinleri de maskelenir. |
| CLI | `doctor` sırlar için yalnız "set, N chars" yazar; URL'lerde yalnız şema+host+port gösterir (kullanıcı adı/parola/sorgu gizlenir). |
| Telegram | `ALLOWED_CHAT_IDS` dışındaki sohbetler yalnız `/id` ve `/start` yanıtı alır. Onay düğmesi yalnız onayı isteyen sohbetten, izinli sohbetten ve komutu gönderen **kullanıcıdan** kabul edilir (grupta başkası onaylayamaz). Düzenlenen mesajlar komut çalıştırmaz. |

## Sizin sorumluluğunuz

- **Sırları commit dışında tutun.** `.env` `.gitignore` içindedir; `.env.example` boş değer taşır. Komuta'da sırları `secrets` + `valueFrom.secret` ile verin.
- Token'ları güçlü üretin: `python -c "import secrets; print(secrets.token_urlsafe(32))"`. `BRIDGE_TOKEN`, `HOOK_SECRET` ve her `WEBHOOKS_OUT` secret'ı birbirinden farklı olsun.
- Para hareketi yapan veya geri alınamaz her araç `confirm=True` olmalı. `confirm` bayrağını yerinde tutun: bu projede AI'nın başlattığı her para hareketi onay beklemek zorundadır.
- HTTP `confirmed:true` kısayolu yetkili otomasyonlar içindir; `scope` değeri `trade`/`admin` olan onaylı araçlarda bu kısayol varsayılan **kapalıdır** (iki adım zorunlu); yalnız `BRIDGE_ALLOW_ONESTEP_CONFIRM=1` ile açılır. `read` kapsamlı onaylı araçlarda eskisi gibi çalışır.
- `run()` varsayılan olarak `0.0.0.0` (tüm arayüzler) dinler: Komuta/konteyner için gereklidir. Kendi makinenizde/sunucunuzda çalıştırıyorsanız `HTTP_HOST=127.0.0.1` verin (`doctor` uyarır, açılışta INFO log'u yazılır).
- MCP toplu istekleri sınırlıdır (`MCP_MAX_BATCH`, `MCP_MAX_RESPONSE_BYTES`): bellek büyütme saldırısına karşı.
- Köprü token'ını AI'ya veya üçüncü tarafa veriyorsanız `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP=true` yapın.
- Plugin'ler sizin kodunuzdur ve aynı süreçte, aynı yetkiyle çalışır. `plugins/` klasörüne yalnız güvendiğiniz plugin'leri koyun.
- Sırları araç dönüşlerinin ve `ToolError` mesajlarının dışında tutun; bunlar çağırana aynen gider. Sır içeren değeri log'lamanız gerekiyorsa önce `register_secret(value)` çağırın.
- **Tekrar saldırısı:** düz `X-Signature` (v1) ve gövde sırrı (`body_secret_field`) zaman damgası taşımaz; yakalanan bir istek yeniden gönderilebilir. Gönderen destekliyorsa `X-Timestamp` biçimini kullanın, mümkünse `HOOK_REQUIRE_TIMESTAMP=true` yapın ve hook işleyicilerini idempotent yazın (olay kimliğiyle tekrarları ayıklayın, para hareketinde `idempotency_key`).
- Ters vekil arkasında tüm istemciler aynı IP görünebilir; bu durumda hız sınırı herkesi birlikte etkiler (`AUTH_FAIL_LIMIT` ile ayarlayın) ve uvicorn'a `--proxy-headers`/`forwarded_allow_ips` ayarı gerekebilir.

## Köprü kapısı (`BridgeGate`)

- `/bridge/*`, `/mcp`, `/hook/*` ayrı ayrı kapatılabilir; kapalı yüzey **404** döner (401 değil: varlığı sızdırılmaz).
- Başlangıç değeri: `BRIDGE_ENABLED` / `MCP_ENABLED` / `HOOKS_ENABLED` (verilmişse) → kalıcı durum `DATA_DIR/bridge-gate.json` (izin 600) → varsayılan (hepsi açık).
- Kapıyla üretilen köprü token'ı (48 karakter, kriptografik rastgele) **yalnız bir kez** gösterilir; dosyada yalnız `sha256(tuz:token)` saklanır, doğrulama sabit zamanlıdır. Env `BRIDGE_TOKEN` aynı anda geçerli kalır. Yenileme eskisini geçersiz kılar.
- Kapıyla üretilen hook sırrı bir kez gösterilir; HMAC doğrulaması anahtarın kendisini gerektirdiği için dosyada düz saklanır (izin 600) ve hiçbir çıktıda geri verilmez.
- Hiçbir yüzey açık değilse ve env token yoksa rastgele token **üretilmez**; kapı token'ı varken süreç başına üretilmiş (log'a yazılmış) token geçersiz sayılır.
- Her değişiklik dosyadaki denetim kaydına (zaman, kim, eylem) yazılır.
- Yönetim: Python API (`app.state.gate`), CLI `python -m stack_kit gate ...`, isteğe bağlı panel `komuta-stack-ui`.

## Bilmekte fayda var

- Erişim tek token ile çalışır: ona sahip her çağıran tam yetkilidir, `scope` bilgi amaçlıdır. `BRIDGE_TOKEN`'ı yalnız tam güvendiğiniz çağıranlara verin.
- Onay kimlikleri, idempotency kayıtları, olay tamponu ve hız sınırı sayaçları her replikanın kendi belleğindedir (her replika kendi onayını ister). Onay akışı kullanan stack'leri tek replika çalıştırın.
- `/mcp` DNS rebinding'e karşı korumayı zorunlu Bearer token ile sağlar (`Origin` başlığı yerine).
- Log maskelemesi standart `logging` üzerinden geçen her kaydı kapsar; sır içerebilecek çıktıyı `print()` yerine `logging` ile yazın.

## Bildirim

Bir güvenlik açığı bulursanız herkese açık issue açmadan önce depo sahibine özel olarak bildirin.
