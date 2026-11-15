# Favoriler ve saniyelik canlı yenileme

Önceki logo, kadro, maç detayları, basketbol ve sadeleştirme değişiklikleri korunur.

## Favoriler

Eski sürüm tarayıcıya kaydedilen favori maçların verilerini yenilemiyordu.
Arşiv / yeni kaynak kimliklerinin değişmesi ve lig filtresinin favoriyi listeden
çıkarması da güncellemeyi engelleyebiliyordu.

Favoriler artık her başarılı skor sorgusunda güncel kayıtlarla eşleştirilir.
Kimlik değişmişse aynı tarih ve iddaa kodu; bu yoksa aynı tarih, saat ve iki
takımın tam adı kullanılır. Belirsiz eşleşme kabul edilmez. Eski kimlik yeniye
taşınır, çift favoriler tekilleştirilir. Güncel skor, durum ve saat tarayıcıya
kaydedilir. Lig / arama filtresi favorileri güncellemeyi durdurmaz.

Favori kartlar her saniye silinip baştan oluşturulmaz; açık oran menüleri korunur.
Önceki gün favorilerinin son skorları da sorgulanır. İstek başına en çok 100 favori,
son 90 gün içinde en çok 7 ayrı geçmiş gün işlenir. Geçmiş günler 60 saniye
önbelleklenir. Eşleştirilemeyen favori silinmez; güncelleme beklendiği gösterilir.

## Güncellik

- Skor sorgusu: 1 saniye. Güncel ana kaynak önbelleği: 1 saniye.
- Canlı maç açıkken detay ve kadro sorgusu: 1 saniye; önbellek: 1 saniye.
- Başlamamış / bitmiş açık maçın detayları: 20 saniye.
- Canlı oran sorgusu: 1 saniye; canlı oran kaynağı önbelleği: 1 saniye.
- Maç öncesi oranlar da yenilemeye dahil edildi; bülten önbelleği 15 saniye.
- Takım fikstürü ve takımın son maçları için uzun önbellekler 60 saniyeye indirildi.
- Üst maç şeridi, favoriler ve açık maç başlığı aynı güncel skor kaydını kullanır.
- Yeni eklenen maçlar listede görünür; Türkiye'de gün değişince sayfa yenilenir.

Aynı sorgular üst üste bindirilmez. Birden çok ziyaretçi aynı kaynak önbelleğini
paylaşır. Büyük JSON yanıtları tarayıcı destekliyorsa gzip ile sıkıştırılır.
Sekme arka plandayken sorgular durur; geri dönünce yeniden başlar.

1 saniye sorgu aralığıdır. Kaynak verisinin yayınlama gecikmesini veya ağın
yanıt süresini ortadan kaldırmaz. Kaynakta değişmeyen bilgi için skor üretilmez.
Oyuncu puanlarına ilişkin önceki kaynak sınırı devam eder.

## Kontroller

26 Python testi; favori kimlik taşıma, tekilleştirme, yanlış günle eşleşmeyi
reddetme ve veri alınamadığında işaretleme için 4 JavaScript kontrolü geçti.
Fransa–Türkiye favorisinin Premier League filtresi açıkken de güncel canlı
skor aldığı gerçek servis isteğiyle doğrulandı.

Paket içeriğini `static/favorite-sync.js` dahil yükleyip yeniden yayınlayın.
Başlatma komutu aynı: `python run_web.py`. Canlı hosting ortamına bu çalışma
sırasında otomatik dağıtım yapılmadı.
