# Futbol ve basketbol veri erişimi düzeltmesi

Önceki logo ve kadro çalışmaları korunmuştur. Bu paket kaynak kod güncellemesidir;
canlı hosting hesabına otomatik dağıtım yapılmamıştır.

## Düzeltilen akış

Eski sürüm futbol maç detaylarını yalnızca Sofascore'dan alıyordu. Kontrol sırasında
bu servis HTTP 403 döndürürken aynı maçın Maçkolik istatistik sayfası erişilebilirdi.
Basketbol listesi de Sofascore ve iddaa bülteniyle sınırlıydı.

Artık her iki sporun ana maç listesi Maçkolik'in güncel canlı sonuç JSON akışıdır.
Maçkolik'in kendi sırası korunur. Türkiye saatiyle aynı güne ait maçlar seçilir;
API yanıtında bulunan başka günlerin maçları bugünün listesine eklenmez.
Kaynak listeyi vermiyorsa önceki yedek kaynaklar denenir.

Maç detayları önce Maçkolik maç ve istatistik sayfalarından alınır. Futbolda
topla oynama, pas, hücum, savunma, disiplin tabloları ve kaynakta yayınlanan
gol, kart, oyuncu değişikliği olayları okunur. Basketbolda sayı, ribaund,
asist, şutlar, faul, blok, top çalma ve top kaybı takım toplamları okunur.
Basketbol bu akışında maç olayları yayınlanmadığında bu durum ekranda belirtilir.
Maçkolik sayfalarına erişilemezse önceki Sofascore ayrıntı yolu kullanılabilir.

## Yenileme

- Maç listesi tarayıcıda 10 saniyede bir sorgulanır; sunucu önbelleği 15 saniyedir.
- Açık maç detayları 20 saniyede bir sorgulanır; kaynak önbelleği 20 saniyedir.
- Kadro sekmesi açıkken aynı 20 saniyelik döngüde yenilenir.
- Sorgular üst üste bindirilmez; yanıt bekleme süresi sınırlıdır.
- Kaynaktaki yeni karşılaşmalar sayfaya eklenir; lig / arama filtresi korunur.
- Sekmeye geri dönülünce ve internet bağlantısı geri gelince tekrar sorgulanır.
- Türkiye'de gün değişince liste yeni gün için yenilenir.
- Geçici ayrıntı erişim hatasında son başarılı veri, güncel olmadığı uyarısıyla
  korunur. Son alınma saati gösterilir; bu saat kaynağın yayınlama saati değildir.
- Eski istatistik yolundaki süresiz bellek önbelleği ve bir saatlik tarayıcı
  önbelleği kaldırıldı.

## Doğrulama

15 Kasım 2026 tarihinde uygulamanın gerçek HTTP istekleriyle futbol için
169 lig / 950 maç, basketbol için 62 lig / 242 maç alındı. Örnek bitmiş futbol
maçında 22 istatistik satırı ve 17 olay; örnek basketbol maçında 10 istatistik
satırı okundu. Ayrıca gerçek Finlandiya–San Marino sayfasında 21 istatistik
satırı ve 25 olay kontrol edildi. Sayılar anlık kapsama aittir; sabit değildir.

`python -m unittest discover -v` ile kontroller çalıştırılabilir.
Başlatma komutu ve bağımlılıklar aynı: `python run_web.py`.

## Kapsam sınırları

Kaynağın yayınlamadığı istatistikler, oyuncu puanları veya turnuva ortalamaları
bu güncellemeyle üretilmez. Önceki puan veri eksikliği devam eder. Bugün maçı
olmayan liglerin günlük listesi boş olabilir. Bu durum erişim hatası değildir.
Tüm liglerin kesintisiz kapsamı veya kaynakların her hosting IP'sine erişim
vermesi garanti edilemez. Paket yüklendikten sonra Railway/Render ortamında
da kontrol edilmelidir.
