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
| Onay | `confirm_id` araç adı + argüman özetine bağlı, tek kullanımlık (başarısız deneme de yakar), 120 sn. Önizleme sonrası argüman değiştirilemez. MCP'de kısayol yok. Sonsuz/NaN sayılar reddedilir. |
| Zaman aşımı | `timeout` yanıtı `outcome_unknown: true` taşır: senkron araç arka planda bitebilir. Para hareketi yapan çağrılarda `idempotency_key` kullanın; aynı anahtarla yeniden deneme işlemi ikinci kez yapmaz, gerçek sonucu döner (10 dk, bellekte). |
| Webhook giriş | HMAC-SHA256 (`X-Signature`), sabit zamanlı; `X-Timestamp` veya stack→stack biçimde ±300 sn zaman damgası. Hook adı kimlik doğrulanmadan açığa çıkmaz (401, 404 değil). İşleyici süre sınırı 10 sn. Kimliksiz aşırı derin JSON 401 alır (500 değil). |
| Webhook çıkış | Her istek zaman damgası + HMAC ile imzalı; alıcı tekrar oynatmayı reddedebilir. Kuyruk sınırlı. |
| Hata sızıntısı | Araç/hook istisnaları dışarıya yalnız `internal_error` + genel mesaj olarak döner. `invalid_args` mesajı alan adı ve kuralı içerir, girilen değeri içermez. FastAPI `/docs` ve `/openapi.json` kapalı. |
| Log | `create_app` ve `TelegramBot` log kayıt fabrikasını sarar: kayıtlı her sır (`BRIDGE_TOKEN`, `HOOK_SECRET`, `WEBHOOKS_OUT` secret'ları, köprü token'ları, `TELEGRAM_BOT_TOKEN`, `secret()` ile okunanlar) mesajlarda ve iz kayıtlarında `***` olur. httpx/httpcore INFO log'ları (Telegram URL'si token içerir) susturulur. |
| Manifest | Token, secret veya ortam değeri içermez. Plugin hata metinleri de maskelenir. |
| CLI | `doctor` sırlar için yalnız "set, N chars" yazar; URL'lerde yalnız şema+host+port gösterir (kullanıcı adı/parola/sorgu gizlenir). |
| Telegram | `ALLOWED_CHAT_IDS` dışındaki sohbetler yalnız `/id` ve `/start` yanıtı alır. Onay düğmesi yalnız onayı isteyen sohbetten, izinli sohbetten ve komutu gönderen **kullanıcıdan** kabul edilir (grupta başkası onaylayamaz). Düzenlenen mesajlar komut çalıştırmaz. |

## Sizin sorumluluğunuz

- **Sır commit'lemeyin.** `.env` `.gitignore` içindedir; `.env.example` boş değer taşır. Komuta'da sırları `secrets` + `valueFrom.secret` ile verin.
- Token'ları güçlü üretin: `python -c "import secrets; print(secrets.token_urlsafe(32))"`. `BRIDGE_TOKEN`, `HOOK_SECRET` ve her `WEBHOOKS_OUT` secret'ı birbirinden farklı olsun.
- Para hareketi yapan veya geri alınamaz her araç `confirm=True` olmalı. `confirm` bayrağını kaldırmayın; AI'nın onaysız para hareketi yapabilmesi bu projede başarısızlık sayılır.
- HTTP `confirmed:true` kısayolu yetkili otomasyonlar içindir. Köprü token'ını AI'ya veya üçüncü tarafa veriyorsanız `BRIDGE_REQUIRE_CONFIRM_ROUNDTRIP=true` yapın.
- Plugin'ler sizin kodunuzdur ve aynı süreçte, aynı yetkiyle çalışır. Güvenmediğiniz plugin'i `plugins/` klasörüne koymayın.
- Araç dönüşlerine ve `ToolError` mesajlarına sır koymayın; bunlar çağırana aynen gider. Sır içeren değeri log'lamanız gerekiyorsa önce `register_secret(value)` çağırın.
- **Tekrar saldırısı:** düz `X-Signature` (v1) ve gövde sırrı (`body_secret_field`) zaman damgası taşımaz; yakalanan bir istek yeniden gönderilebilir. Gönderen destekliyorsa `X-Timestamp` biçimini kullanın, mümkünse `HOOK_REQUIRE_TIMESTAMP=true` yapın ve hook işleyicilerini idempotent yazın (olay kimliğiyle tekrarları ayıklayın, para hareketinde `idempotency_key`).
- Ters vekil arkasında tüm istemciler aynı IP görünebilir; bu durumda hız sınırı herkesi birlikte etkiler (`AUTH_FAIL_LIMIT` ile ayarlayın) ve uvicorn'a `--proxy-headers`/`forwarded_allow_ips` ayarı gerekebilir.

## Yönetim arayüzü (`/ui`)

Ayrıntı: [UI.md](UI.md). Özet:

- **Varsayılan güvenli:** `UI_AUTH=komuta`; geçerli bir Komuta kimliği yoksa arayüz 403 döner. Yanlış yapılandırma (bilinmeyen mod, eksik `UI_PASSWORD`, `cryptography` yok, `off` ama `UI_ALLOW_INSECURE` yok) arayüzü kapatır.
- **Komuta kimliği:** yalnız `x-komuta-identity` JWT'sine güvenilir: ES256 (başka alg reddedilir), yayımlanan JWKS'teki `kid`, `iss=komuta-access`, `aud` = servisin host'u, `exp`/`nbf`/`sid`/`sub`, ömür ≤ 15 dk. `x-komuta-user-id`/`-email` başlıkları **yok sayılır**. Komuta'nın edge'i dışından doğrudan servise ulaşılabiliyorsa bile imzasız/başka servise ait kimlik geçmez.
- **`aud` için host:** `UI_ALLOWED_HOSTS` verilmezse `X-Forwarded-Host`/`Host` kullanılır. Bu başlıklar istemci tarafından değiştirilebildiğinden, başka bir Komuta servisi için üretilmiş bir kimliğin bu servise taşınması riskine karşı **`UI_ALLOWED_HOSTS`'u servisinizin public host'u ile verin**.
- **Komuta yol kuralları (önerilen):** giriş koruması açık, kimlik iletme açık; şu yollar girişten **muaf** (makine yolları, kendi korumaları sürer): `/health` (açık), `/bridge/` (Bearer token), `/mcp` (Bearer token), `/hook/` (HMAC/token). `/ui` ve `/ui/api` girişli kalır.
- **Parola modu:** imzalı HttpOnly + SameSite=Strict çerez (HTTPS'te Secure), sabit zamanlı karşılaştırma, IP başına 5 dk'da 5 deneme, parola değişince tüm oturumlar düşer, çıkış oturumu iptal eder.
- **CSRF:** `/ui/api` üzerindeki POST/PUT/PATCH/DELETE çift gönderim (`X-CSRF-Token` = `skui_csrf` çerezi) ve aynı-host `Origin`/`Referer` ister (komuta modunda da: tarayıcı Komuta oturum çerezini kendiliğinden gönderdiği için).
- **Başlıklar:** sıkı CSP (satır içi script/style yok, `frame-ancestors 'none'`), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin`; `/ui/api` yanıtları `no-store`.
- **Gizli değerler:** arayüzden girilen sırlar `DATA_DIR/ui-secrets.json` (izin 600, atomik yazım) içinde durur, hiçbir API değerini döndürmez (yalnız `…son4`), log'da maskelenir. Disk şifrelenmez: `DATA_DIR`'i yalnız servis kullanıcısı okuyabilmeli; yedeklerde bu dosyayı sır gibi koruyun.
- **Ayarlar:** şema doğrulamalı; her değişiklik denetim kaydına (kim, ne zaman, eski, yeni) yazılır.
- **Statik dosyalar:** yalnız `static_dir` içinden; `.` ile başlayan dosyalar ve dizin dışına çıkış reddedilir.

## Bilinen sınırlar

- Tek token, rol/kapsam ayrımı yok.
- Onay kimlikleri, idempotency kayıtları, olay tamponu ve hız sınırı sayaçları bellektedir; çoklu replika arasında paylaşılmaz (her replika kendi onayını ister). Onay akışı kullanan stack'leri tek replika çalıştırın.
- Parola modunda oturum iptali ve hatalı giriş sayaçları bellektedir (yeniden başlatmada sıfırlanır; çerez süresi `UI_SESSION_TTL` ile sınırlıdır).
- `/mcp` `Origin` başlığını kontrol etmez; DNS rebinding'e karşı koruma Bearer token zorunluluğudur.
- Log maskelemesi yalnız standart `logging` üzerinden geçen kayıtları kapsar; `print()` kapsanmaz.

## Bildirim

Bir güvenlik açığı bulursanız herkese açık issue açmadan önce depo sahibine özel olarak bildirin.
