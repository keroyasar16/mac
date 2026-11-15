# Takım sayfaları ve tarih seçimi

Takım sayfasında **Fikstür / Kadro / Puan durumu / Transferler** sekmeleri vardır.
Fikstürün sezon başından itibaren geçmiş ve gelecek maçları göstermesi korunur.

- Kadro, kaynağın sezon kadrosunun tamamını gösterir; ilk 11 ile sınırlanmaz.
  Oyuncu fotoğrafı, adı, forma numarası, mevki, varsa yaş ve maç sayısı yer alır.
- Puan durumu lig tablosunu gösterir; seçilen takım vurgulanır. Boş sütunlar
  çıkartılırken veriler kaydırılmaz. Basketbol için takımın yakın tarihli maçından
  lig sayfasına gidilir; futbol takımıyla karıştırılmaz.
- Futbolda gelen ve giden transferler, diğer takım, bedel ve transfer türü
  kaynakta varsa ayrı listelenir. Kaynak basketbol transfer akışı sunmadığından
  basketbol Transferler sekmesi bilgi paylaşılmadığını gösterir; kadro değişimi
  otomatik olarak transfer kabul edilmez.
- Açık takım sekmeleri 60 saniyede bir tekrar sorgulanır. Geçici erişim hatası,
  veri yayınlanmamış olmasıyla aynı açıklamaya dönüştürülmez.

## Takvim

Ana sayfa ve basketbol sayfasındaki tarih alanına tıklayınca tarayıcının takvimi
açılır. Gün seçilince o tarihin maçları listelenir. Lig / arama filtreleri korunur.
Seçim URL'de `?date=YYYY-MM-DD` olarak saklanır; geçmiş ve gelecek günler seçilebilir.
Seçilen maçın detayları da kendi başlama tarihinden bulunur. Geçmiş maçların
eski oranları bulunamadığında bugünün oranları o maça atanmaz.

Favoriler, başka bir tarihe bakılırken de bugünün / önceki gecenin canlı
akışından güncellenir. Gece yarısını aşan maçlar, saniyelik canlı sorgulama,
sezon fikstürü ve bot güncellemeleri korunur. Geçersiz tarih bugüne döner.
Kaynağın sonuç sunmadığı günler için maç üretilmez.

## Doğrulama

44 test geçti. Takvim API'si, geçmiş maç detayına tarih aktarımı, favorilerin
tarihten bağımsız yenilenmesi, tam kadro listesi ve tablo sütunları kontrol edildi.
Gerçek Bursaspor sayfalarında futbolda 28, basketbolda 16 oyuncu; 20 takımlı futbol
ve 16 takımlı basketbol tablosu ayrıştırıldı. Transfer sayfasında 23 gelen ve 13
giden kayıt okundu. Bunlar kontrol anındaki kaynak kayıtlarıdır; sabit veri değildir.
Yeni sekmeler ve seçilmiş tarihli sayfa ayrıca render edilerek kontrol edildi.

Başlatma komutu ve bağımlılıklar aynı: `python run_web.py`.
Tüm paketi yükleyip yeniden yayınlayın. Canlı siteye otomatik dağıtım yapılmadı.
