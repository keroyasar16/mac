# Goalcheck — Android ve Google Play hazırlığı

## Hazırlananlar

Flask sayfalarına ortak mobil stil, 44 px dokunma hedefleri, dar ekran düzeni, kaydırılan tablolar/sekme şeritleri, açılabilen mobil spor menüsü ve erişilebilir odak stilleri eklendi. Gizlilik, KVKK, veri silme ve kullanım koşulları tüm sayfaların altından erişilebilir.

`android/` gerçek HTTPS sunucusunu açan yerel Java WebView istemcisidir. Flask/Python telefonda çalıştırılmaz; canlı sunucu ve internet gerekir. Ana sayfa, yenileme, gizlilik, geri gezinme, bağlantı hatası/tekrar deneme, ekran döndürme durum koruması ve sistem çubuğu boşlukları vardır. Yalnız INTERNET izni vardır; reklam/analitik SDK'sı yoktur. Dosya erişimi, karma HTTP içerik, üçüncü taraf çerezleri ve üretimde WebView hata ayıklama kapalıdır. TLS hataları atlanmaz. Paket kimliği `com.baynora.goalcheck` ilk mağaza kaydından önce size ait adla doğrulanmalıdır.

## 1. Web sunucusunu yapılandır

Mevcut Flask uygulamasını HTTPS alan adınızda yayınlayın. Hosting ortam değişkenlerinde `.env.example` içindeki altı LEGAL değişkenini gerçek bilgilerle doldurun. Uygulama `.env` dosyasını kendiliğinden yüklemez.

- LEGAL_OPERATOR: veri sorumlusunun gerçek kişi adı veya tam ticari unvanı.
- LEGAL_EMAIL / LEGAL_ADDRESS: çalışan başvuru kanalı ve adres.
- LEGAL_RETENTION: IP/erişim/hata kayıtları, başvurular ve yedekler için gerçek süreler ve imha işleyişi.
- LEGAL_PROCESSORS: barındırma/CDN/görsel/destek alıcıları ve amaçları.
- LEGAL_TRANSFERS: gerçek ülkeler, aktarım durumu ve KVKK m.9 kapsamında geçerli mekanizma; aktarım yoksa doğrulanmış açıklama.

Boş değerler varsa metinlerde taslak uyarısı kalır. Metinler hukuki uygunluk belgesi değildir. Fiili altyapı, hukuki sebepler, aktarım mekanizmaları ve veri kullanım izinleri işletmeci tarafından doğrulanmalıdır. Ayrı açık rıza gereken bir işleme eklenirse önceden işaretli kutu veya zorunlu genel onay kullanmayın; ayrı izin akışı oluşturun.

Mağazaya verilecek adresler:
- `https://goalcheck.org/gizlilik`
- `https://goalcheck.org/kvkk`
- `https://goalcheck.org/veri-silme`

Mevcut sürümde hesap yoktur. Silme düğmesi yalnız uygulamaya ait iki yerel tercih anahtarını siler. Sunucu günlükleri için başvuru yolu sunulur. Gelecekte üyelik eklenirse gerçek uygulama içi/web hesap ve ilişkili veri silme sistemi eklenmelidir.

## 2. Android araçları ve derleme

Bu ortamda Android SDK, Gradle ve JDK 17 yoktur (bulunan Java 8 yeterli değildir). Ağ DNS kısıtı nedeniyle resmi Gradle wrapper indirilemedi. Dolayısıyla APK/AAB üretilmedi ve Android cihaz/emülatör testi yapılmadı.

Bilgisayarınızda Android Studio, JDK 17, Android SDK Platform 36 ve Gradle 8.13 kurun. Android Studio'da `android` klasörünü açın; Gradle dağıtımı olarak yerel Gradle 8.13 klasörünü seçin. AGP 8.13.0, compileSdk/targetSdk 36, minSdk 26 kullanılır. Alternatif olarak `android` klasöründe PowerShell:

```powershell
gradle wrapper --gradle-version 8.13 --distribution-type bin
.\gradlew.bat assembleDebug -PGOALCHECK_URL=https://goalcheck.org/
```

Alan adı sonunda `/` bulunmalı; URL yalnız HTTPS origin olmalıdır. Örnek alan adıyla release engellenir. Debug APK: `app/build/outputs/apk/debug/app-debug.apk`.

**Projeye eklenen geliştirmeler:**
- `network_security_config.xml`: TLS zorlaması ve cleartext trafiği engelleme
- Uyarlanabilir (adaptive) launcher ikonu: `mipmap-anydpi-v26/ic_launcher.xml`
- WebChromeClient ile ilerleme çubuğu ve dosya/konum izinleri reddi
- WebView önbellek ve User-Agent ayarları
- ProGuard kuralları (`proguard-rules.pro`)
- `launchMode="singleTop"` ile tekrar açılma davranışı

## 3. İmzalı AAB

Android Studio veya JDK keytool ile size ait yükleme anahtarı oluşturun. Anahtarı, şifreleri ve kurtarma yedeğini güvenli tutun; Git'e koymayın. Ayrı bir yükleme anahtarı ve Play App Signing kullanın. PowerShell oturumunda gerçek değerlerle:

```powershell
$env:GOALCHECK_KEYSTORE = 'C:/guvenli/goalcheck-upload.jks'
$env:GOALCHECK_KEY_ALIAS = 'goalcheck-upload'
$env:GOALCHECK_STORE_PASSWORD = 'KENDI_PAROLANIZ'
$env:GOALCHECK_KEY_PASSWORD = 'KENDI_PAROLANIZ'
.\gradlew.bat bundleRelease -PGOALCHECK_URL=https://goalcheck.org/
```

Çıktı: `app/build/outputs/bundle/release/app-release.aab`. Anahtar değişkenleri eksikse release engellenir. Her güncellemede versionCode artırılmalıdır. Android 8, 13, 15 ve 16 cihazlarında/emülatörlerinde özellikle geri tuşu, klavye, ekran döndürme, favoriler, internet kesilmesi, sertifika hatası, dış bağlantılar ve 320/360/390/768 px sayfa genişlikleri test edilmelidir.

## 4. Google Play başvurusu

Kasım 2026 itibarıyla yeni telefon uygulamaları API 36 veya üstünü hedeflemelidir. Spor kategorisi, gerçek geliştirici iletişim bilgileri, herkese açık gizlilik URL'si, içerik derecelendirmesi, hedef kitle, reklam beyanı, uygulama erişimi ve Veri Güvenliği formunu gerçek işleyişle tutarlı doldurun. 512×512 mağaza ikonu, 1024×500 tanıtım grafiği ve gerçek cihaz ekran görüntüleri ayrıca hazırlanmalıdır; Android launcher ikonu bu projede vektör olarak bulunmaktadır. Yeni kişisel hesaplarda Console'un istediği kapalı test/üretim erişimi koşullarını tamamlayın.

Veri Güvenliği için başlangıç envanteri (kesin beyan değildir):

| Veri | İşleyiş | Kontrol |
|---|---|---|
| Favoriler, açık gruplar | Cihazdaki localStorage | Uygulama içindeki silme düğmesi |
| IP, cihaz/tarayıcı, istek zamanı | Sunucu/barındırma kayıtları olabilir | Gerçek günlük ve saklama ayarlarını inceleyin |
| Takım araması, API istekleri | Sunucuya hizmet isteği | Günlükleme ve sağlayıcı aktarımını inceleyin |
| Dış kaynak görseller | Görsel sunucusuna IP/istek bilgisi gidebilir | Sağlayıcı, ülke, hukuki dayanak |
| Hak başvurusu | E-posta/yazılı kanalla gelen bilgiler | Kimlik doğrulama ve 30 gün içinde yanıt |

Sırf hesap veya analitik yok diye formda otomatik olarak “veri toplanmıyor” seçmeyin. Hosting ve görsel sağlayıcılarının fiili işleyişini kontrol edin.

### Bahis özellikleri — yayın öncesi karar gerekli

Projede İddaa Botu, oranlar, tahminler ve iddaa.com bağlantıları korunmuştur. Bunlar Play'in gerçek parayla kumar/bahis ve yönlendirme politikaları bakımından ayrıca değerlendirilmelidir. Mevcut sürüme mağaza onayı garanti edilemez. Genel bir “bahis kabul etmiyoruz” metni izin veya lisans koşullarını ortadan kaldırmaz. İlgili ülke ve geliştirici koşullarını doğrulayın; uygun değilse bot, oran, bahis yönlendirmeleri ve ilgili API/sayfa yollarının kaldırıldığı ayrı bir spor sürümü hazırlayın. Sadece menüyü gizlemek veya inceleyiciye farklı içerik göstermek uygun değildir.

## Doğrulama sınırları

Python testleri çalıştırıldı. Android derleme ve görsel tarayıcı/cihaz doğrulaması araç eksikliği nedeniyle yapılmadı. Mağazaya yükleme/yayınlama yapılmadı.

## Resmi kaynaklar

- https://developer.android.com/google/play/requirements/target-sdk
- https://developer.android.com/build/releases/agp-8-13-0-release-notes
- https://developer.android.com/develop/ui/views/layout/webapps/webview
- https://support.google.com/googleplay/android-developer/answer/10144311
- https://support.google.com/googleplay/android-developer/answer/9877032
- https://www.kvkk.gov.tr/Icerik/2033/Aydinlatma-Yukumlulugu-
- https://www.kvkk.gov.tr/Icerik/4132/aydinlatma-yukumlulugunun-yerine-getirilmesinde-uyulacak-usul-ve-esaslar-hakkinda-teblig


## Android Studio olmadan GitHub üzerinden APK üretme

Bu değişiklikleri kendi `keroyasar16/mac` GitHub deponuza yükledikten sonra:

1. GitHub deposunda **Actions → Android APK and AAB → Run workflow** açın.
2. İlk denemede `release` kutusunu kapalı bırakın.
3. İşlem başarılı olunca çalıştırmanın **Artifacts** bölümündeki **Goalcheck-Test-APK** dosyasını indirin; ZIP içindeki APK'yı Android cihazınıza kurup deneyin.
4. Bu test APK'sı Google Play'e yüklenmez. Play için imzalı AAB gerekir.

AAB üretmek için kendi yükleme anahtarınızı oluşturun ve **Settings → Secrets and variables → Actions** altında şu sırları tanımlayın: `GOALCHECK_KEYSTORE_BASE64` (keystore dosyasının Base64 biçimi), `GOALCHECK_KEY_ALIAS`, `GOALCHECK_STORE_PASSWORD`, `GOALCHECK_KEY_PASSWORD`. Anahtarı veya şifreleri sohbet mesajına ya da Git dosyalarına koymayın. Sonra aynı workflow'u `release` açık çalıştırın ve **Goalcheck-Google-Play-AAB** artifact'ini indirin.

Akış API 36 SDK'sını ve Gradle 8.13'ü kurar, lint kontrolünü çalıştırır ve dosyaları artifact olarak saklar; mağazaya otomatik yüklemez. Bu akış henüz GitHub'a gönderilmedi ve çalıştırılmadı. Yerel ortamda Android araçları bulunmadığından gerçek derleme sonucu doğrulanmış değildir.
