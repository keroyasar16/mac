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

## Windows Server 2022 Üzerine Dağıtım (IIS + Flask)

Windows Server 2022'de IIS reverse proxy arkasında Flask uygulaması çalıştırma.

### Önkoşullar

- Windows Server 2022 (Standard/Datacenter)
- Domain adı (örn. `goalcheck.org`) sunucunun public IP'sine A kaydı olarak yönlendirilmiş
- Administrator yetkili PowerShell
- İnternet bağlantısı (Let's Encrypt için)

### Tek Komutla Kurulum (Önerilen)

**PowerShell'i Administrator olarak açın ve çalıştırın:**

```powershell
# Domain ve email'inizi değiştirin
$Domain = "goalcheck.org"
$Email  = "admin@goalcheck.org"

# Scripti indir ve çalıştır
irm https://raw.githubusercontent.com/keroyasar16/mac/main/deploy-windows.ps1 | iex -Domain $Domain -Email $Email
```

**Veya parametrelerle:**

```powershell
.\deploy-windows.ps1 -Domain "goalcheck.org" -Email "admin@goalcheck.org" -InstallPath "C:\goalcheck"
```

### Script Ne Yapar?

1. **Chocolatey** kurar (paket yöneticisi)
2. **Python 3.12**, **Git**, **NSSM**, **win-acme** kurar
3. **IIS** kurar (URL Rewrite, Compression, Static Content modülleri ile)
4. Uygulamayı `C:\goalcheck` dizinine klonlar
5. Python **virtual environment** oluşturur ve bağımlılıkları kurar
6. **web.config** ile IIS reverse proxy yapılandırır
7. **NSSM** ile Windows Service olarak kaydeder (otomatik başlangıç, crash restart)
8. **win-acme** ile Let's Encrypt SSL sertifikası alır ve IIS'e bağlar

### Manuel Kurulum (Adım Adım)

Script çalışmazsa veya kontrol etmek isterseniz:

```powershell
# 1. Administrator PowerShell
# 2. Chocolatey kur
Set-ExecutionPolicy Bypass -Scope Process -Force
[System.Net.ServicePointManager]::SecurityProtocol = [System.Net.ServicePointManager]::SecurityProtocol -bor 3072
iex ((New-Object System.Net.WebClient).DownloadString('https://community.chocolatey.org/install.ps1'))

# 3. Bağımlılıkları kur
choco install -y python --version=3.12
choco install -y git nssm win-acme

# 4. IIS kur (URL Rewrite dahil)
Enable-WindowsOptionalFeature -Online -FeatureName IIS-WebServerRole -All
Enable-WindowsOptionalFeature -Online -FeatureName IIS-UrlRewrite -All
# ... (deploy-windows.ps1'deki Install-IIS fonksiyonuna bakın)

# 5. Uygulama kur
git clone https://github.com/keroyasar16/mac.git C:\goalcheck
cd C:\goalcheck
python -m venv venv
.\venv\Scripts\pip.exe install -r requirements.txt
copy .env.example .env
notepad .env  # LEGAL_* değişkenlerini doldurun!

# 6. web.config kopyala
# (repo'da zaten var: web.config)

# 7. IIS Site oluştur
# AppPool: "GoalcheckAppPool" (No Managed Code, AlwaysRunning)
# Site: "Goalcheck", PhysicalPath: C:\goalcheck, Port 80, HostHeader: goalcheck.org

# 8. Windows Service (NSSM)
nssm install Goalcheck "C:\goalcheck\venv\Scripts\python.exe" "C:\goalcheck\run_web.py"
nssm set Goalcheck AppDirectory "C:\goalcheck"
nssm set Goalcheck AppEnvironmentExtra "APP_HOST=0.0.0.0;PORT=8000;PYTHONUNBUFFERED=1"
nssm set Goalcheck Start SERVICE_AUTO_START
Start-Service Goalcheck

# 9. SSL (win-acme)
wacs.exe --target iis --host goalcheck.org --host www.goalcheck.org --email admin@goalcheck.org --accepttos --validation selfhosting --store pemfiles --installation iis
```

### .env Dosyası (ZORUNLU - Yasal)

`C:\goalcheck\.env` dosyasını **mutlaka** düzenleyin:

```env
LEGAL_OPERATOR="Gerçek Şirket/İsim Adınız"
LEGAL_EMAIL="iletisim@sizindomain.com"
LEGAL_ADDRESS="Adres, Şehir, Türkiye"
LEGAL_RETENTION="IP/loglar 30 gün, başvurular 1 yıl, yedekler 90 gün"
LEGAL_PROCESSORS="Hetzner (barındırma), Cloudflare (CDN), Google (reklam/analitik)"
LEGAL_TRANSFERS="Veri Almanya'da kalır, KVKK m.9 uygun SCC ile korunur"
```

**Değişiklik sonrası:** `Restart-Service Goalcheck`

### Günlük İşlemler (Windows)

```powershell
# Servis durumu
Get-Service Goalcheck

# Yeniden başlat
Restart-Service Goalcheck

# Durdur
Stop-Service Goalcheck

# Logları izle (hata logları)
Get-Content C:\goalcheck\logs\goalcheck-stderr.log -Wait

# Logları izle (standart çıktı)
Get-Content C:\goalcheck\logs\goalcheck-stdout.log -Wait

# IIS site durumu
Get-Website -Name "Goalcheck"

# Uygulama güncelle
cd C:\goalcheck
git pull
Restart-Service Goalcheck

# SSL sertifikası durumu
wacs.exe --list
# Otomatik yenilenir (Windows Task Scheduler: "win-acme renewal")
```

### Sağlık Kontrolü

```powershell
# Yerel (Flask doğrudan)
Invoke-WebRequest http://localhost:8000/healthz

# IIS üzerinden (HTTP → HTTPS)
Invoke-WebRequest http://goalcheck.org/healthz

# HTTPS (SSL kurulduktan sonra)
Invoke-WebRequest https://goalcheck.org/healthz
```

### Portlar ve Firewall

| Port | Protokol | Açıklama |
|------|----------|----------|
| 80   | HTTP     | IIS - HTTP → HTTPS redirect, ACME challenge |
| 443  | HTTPS    | IIS - SSL terminal, ana trafik |
| 8000 | HTTP     | Flask (sadece localhost, dışarıya kapalı) |

**Windows Firewall:** Sadece 80 ve 443'e izin verin (8000 **açmayın**).

```powershell
New-NetFirewallRule -DisplayName "HTTP" -Direction Inbound -LocalPort 80 -Protocol TCP -Action Allow
New-NetFirewallRule -DisplayName "HTTPS" -Direction Inbound -LocalPort 443 -Protocol TCP -Action Allow
```

### Sorun Giderme

| Sorun | Çözüm |
|-------|-------|
| Service "Starting" takılır | `Get-Content C:\goalcheck\logs\goalcheck-stderr.log` - Python hatası var |
| 502 Bad Gateway | Flask çalışmıyor. Service durumunu ve logları kontrol edin |
| 500 Internal Server Error | `web.config` veya `.env` hatası. Event Viewer → Windows Logs → Application |
| SSL alınamıyor | Port 80 internetten erişilebilir mi? DNS A kaydı doğru mu? |
| Static dosyalar 404 | IIS `Static Content` ve `Static File` handler'ları kurulu mu? |

### Event Viewer Logları

- **Application Log**: Flask/Waitress hataları
- **System Log**: Service başlangıç/çökme olayları
- **IIS Logs**: `C:\inetpub\logs\LogFiles\W3SVC1\`

### Güvenlik Notları

- Flask **sadece localhost:8000**'de dinler (dışarıya kapalı)
- IIS **80/443** portlarında SSL terminal
- Windows Service **Normal kullanıcı** hesabıyla çalışır (AppPool identity)
- `web.config`'de `.env`, `venv`, `.git` gizli segmentler olarak tanımlı
- Security headers: X-Frame-Options, CSP, HSTS (SSL sonrası)
- Rate limiting: `web.config`'de yapılandırılabilir (IIS Dynamic IP Restrictions modülü ile)
