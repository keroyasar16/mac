# Maç Çek

Uygulama aynı Flask uygulamasını hem Windows masaüstü penceresinde hem de web
sunucusu olarak çalıştırır.

Maç verisi **Mackolik**'ten alınır (Sofascore yedek kaynak olarak kullanılır).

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

## VDS (Kendi Sunucunuz) Üzerine Dağıtım

Kendi VDS/VPS sunucunuzda barındırmak için iki yöntem sunulur:

### Yöntem 1: Docker Compose (Önerilen)

En kolay ve taşınabilir yöntemdir. Tüm bağımlılıklar konteyner içinde izole edilir.

**Önkoşullar:**
- Ubuntu 22.04+ veya Debian 12+
- Docker ve Docker Compose kurulu
- Domain adı (örn. `goalcheck.org`) sunucunun IP'sine yönlendirilmiş olmalı

**Tek komutla kurulum:**

```bash
# 1. Scripti indir ve çalıştır
curl -fsSL https://raw.githubusercontent.com/keroyasar16/mac/main/deploy.sh | sudo bash
```

**Veya manuel adımlar:**

```bash
# 1. Sunucuda gerekli paketleri kur
sudo apt update && sudo apt install -y docker.io docker-compose nginx certbot python3-certbot-nginx git ufw

# 2. Güvenlik duvarı
sudo ufw allow ssh && sudo ufw allow 80 && sudo ufw allow 443 && sudo ufw --force enable

# 3. Uygulama kullanıcısı
sudo useradd -r -s /bin/bash -d /opt/goalcheck -m goalcheck

# 4. Repoyu klonla
sudo -u goalcheck git clone https://github.com/keroyasar16/mac.git /opt/goalcheck

# 5. Environment dosyasını düzenle (ÖNEMLİ!)
sudo -u goalcheck cp /opt/goalcheck/.env.example /opt/goalcheck/.env
sudo nano /opt/goalcheck/.env  # LEGAL_* değişkenlerini doldurun

# 6. Docker Compose ile başlat
cd /opt/goalcheck
docker-compose up -d --build

# 7. Nginx ve SSL (Let's Encrypt)
sudo cp nginx.conf /etc/nginx/nginx.conf
sudo nginx -t && sudo systemctl restart nginx
sudo certbot --nginx -d goalcheck.org -d www.goalcheck.org --email admin@goalcheck.org --agree-tos --non-interactive --redirect --hsts
```

### Yöntem 2: Systemd (Docker olmadan)

Docker kullanmak istemiyorsanız doğrudan systemd service olarak çalıştırabilirsiniz.

```bash
# Otomatik kurulum scripti
curl -fsSL https://raw.githubusercontent.com/keroyasar16/mac/main/deploy-systemd.sh | sudo bash
```

### Environment Değişkenleri (.env)

`.env` dosyasına **mutlaka** gerçek değerlerinizi yazın (yasal zorunluluk):

```bash
LEGAL_OPERATOR="Şirket/İsim Adı"
LEGAL_EMAIL="iletisim@ornek.com"
LEGAL_ADDRESS="Adres, Şehir, Ülke"
LEGAL_RETENTION="IP/loglar 30 gün, başvurular 1 yıl, yedekler 90 gün"
LEGAL_PROCESSORS="Hetzner (barındırma), Cloudflare (CDN), Google (reklam/analitik)"
LEGAL_TRANSFERS="Veri Almanya'da kalır, KVKK m.9 uygun SCC ile korunur"
```

### Günlük İşlemler

```bash
# Logları izle (Docker)
docker-compose -f /opt/goalcheck/docker-compose.yml logs -f

# Logları izle (Systemd)
journalctl -u goalcheck -f

# Uygulamayı yeniden başlat (Docker)
docker-compose -f /opt/goalcheck/docker-compose.yml restart

# Uygulamayı yeniden başlat (Systemd)
sudo systemctl restart goalcheck

# Güncelleme çekip yeniden başlat
cd /opt/goalcheck && git pull && docker-compose up -d --build

# SSL sertifikası yenileme (otomatik olur, manuel için):
sudo certbot renew --nginx
```

### Sağlık Kontrolü

```bash
# Yerel
curl http://localhost:8000/healthz

# Dışarıdan (HTTPS)
curl https://goalcheck.org/healthz
```

### Portlar

- **80**: HTTP → HTTPS yönlendirmesi ve ACME challenge
- **443**: HTTPS (Nginx)
- **8000**: Uygulama içi (sadece localhost/container network)

### Güvenlik

- Uygulama `goalcheck` kullanıcısıyla (root değil) çalışır
- Docker konteyneri read-only root filesystem ile çalışır
- Nginx rate limiting ve security headers aktif
- Let's Encrypt SSL sertifikası otomatik yenilenir
- UFW firewall sadece 22, 80, 443 portlarına izin verir
