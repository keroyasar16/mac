# Maç Çek

Uygulama aynı Flask uygulamasını hem Windows masaüstü penceresinde hem de web
sunucusu olarak çalıştırır.

Maç verisi **football-data.org** API'sinden alınır (eski versiyon Mackolik kullanıyordu).

## Windows masaüstü

Python ortamında masaüstü ve paketleme bağımlılıklarını kur:

```powershell
python -m pip install -r requirements-desktop.txt
```

Kaynak koddan masaüstü penceresini başlat:

```powershell
python app.py
```

Tek dosyalı Windows uygulamasını üret:

```powershell
pyinstaller --noconfirm app.spec
```

Çıktı `dist\maccek.exe` olur. Windows WebView2 Runtime, uygulamanın gömülü
penceresini görüntülemek için gereklidir.

## Web sunucusu

Web sunucusu için masaüstü bileşenleri gerekmez:

```powershell
python -m pip install -r requirements.txt
python run_web.py
```

Yerel makinede `http://127.0.0.1:8000` adresini aç. Başka bir makineden aynı
ağ üzerinden erişim için sunucuyu tüm ağ arayüzlerinde dinlet:

```powershell
$env:APP_HOST = "0.0.0.0"
python run_web.py
```

İnternette bir Python web barındırma servisine dağıtmak için proje dosyalarını
yükle, `requirements.txt` bağımlılıklarını kur ve başlangıç komutu olarak
`python run_web.py` kullan. Servis ortamında `PORT` değişkeni sağlanıyorsa
uygulama bu portu ve `0.0.0.0` adresini otomatik kullanır. Gerektiğinde
`APP_HOST` ve `PORT` değişkenleriyle bu ayarlar değiştirilebilir. `Procfile`,
Procfile destekleyen platformlar için başlangıç komutunu tanımlar.

### Çevre değişkenleri

Uygulama aşağıdaki çevre değişkenlerini kullanır:

| Değişken | Açıklama |
|----------|----------|
| `FOOTBALL_DATA_API_KEY` | **Zorunlu** - football-data.org API anahtarı (https://www.football-data.org/client/register adresinden alınabilir) |
| `LEGAL_OPERATOR` | Yasal bilgi sayfası için işletme adı |
| `LEGAL_EMAIL` | Yasal bilgi sayfası için iletişim e-postası |
| `LEGAL_ADDRESS` | Yasal bilgi sayfası için adres |
| `LEGAL_RETENTION` | Veri saklama süresi bilgisi |
| `LEGAL_PROCESSORS` | Veri işleyenler listesi |
| `LEGAL_TRANSFERS` | Uluslararası veri transferi bilgisi |

`.env.example` dosyası örnek yapılandırmayı içerir.

### Render veya Railway ile mac.vcchats.com

1. Projeyi bir Git deposuna gönderip Render Web Service veya Railway Web
   Service olarak dağıt. Kurulum komutu `pip install -r requirements.txt`,
   başlatma komutu `python run_web.py` olmalı.
2. Dağıtım tamamlandıktan sonra platformun verdiği geçici uygulama adresini
   aç. Sağlık kontrolü `https://<platform-adresi>/healthz` altında
   `{"status":"ok"}` döndürür.
3. Servisin özel alan adı (Custom Domain) ayarına `mac.vcchats.com` ekle.
   Platformun bu alan adı için gösterdiği DNS kaydını, domain sağlayıcının DNS
   panelinde oluştur. `mac` alt alan adı için bu genellikle platformun verdiği
   hedefe yönlenen bir CNAME kaydıdır; hedef adresi platformun panelinden aynen
   kopyala, platformlar arasında farklılık gösterebilir.
4. DNS yayılımı tamamlandıktan sonra platformun TLS/SSL sertifikasını
   etkinleştirmesini bekle ve `https://mac.vcchats.com` adresini kontrol et.

Masaüstü EXE yerel çalışır; web sürümü ise seçtiğin barındırma servisinde
çalıştırılır. Bu iki çalışma biçimi aynı maç verisi ve sayfaları kullanır.
