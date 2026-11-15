# Maçkolik kadro güncellemesi

Önceki saha görünümü, fotoğraf altındaki puan kutuları ve 30 saniyelik yenileme
korundu. Kadro sekmesi artık Maçkolik maç sayfasından ilk 11, yedekler, forma
numarası, mevki, diziliş ve fotoğraf alır. API anahtarı gerekmez.

**Oyuncu puanlarını çekme işi tamamlanmadı.** İncelenen Maçkolik web yanıtlarında
ne canlı oyuncu notu ne de sezon/turnuva ortalaması bulunuyor. Bu yüzden bu
sürümde bu puanlar “—” kalır; puan alınamadığını açıklayan mesaj gösterilir.
Maçkolik mobil uygulamasında görünen alanların web HTML'inde de bulunduğu
varsayılmadı. Gerçek puan verisinin bulunduğu erişilebilir yanıt belirlenmeden
çalışır puan entegrasyonu iddiasında bulunulamaz.

Önceki ortalama/canlı puan hesaplama modülü ve testleri dosyalarda korunmuştur.
Kadro rotası artık Maçkolik kullanır; önceki `OPTA_BRIDGE_URL` kadro rotasında
çağrılmaz. `OPTA_KURULUM.md` önceki köprü yaklaşımına ait teknik referanstır.

Maç eşleme modern Maçkolik kimliği, arşiv kimliği veya tekil iddaa kodu + aynı
başlama tarihi/saatiyle yapılır. Belirsiz isim eşleşmesinde başka maçın kadrosu
gösterilmez. Maç bulunamazsa durum mesajı görünür. Kaynak engelleri veya henüz
yayınlanmamış kadrolar için veri üretilmez.

Gerçek Finlandiya–San Marino ve Fransa–Türkiye web yanıtlarıyla ilk 11 ve yedek
ayrıştırması kontrol edildi. Testler: `python -m unittest discover -v`.
Başlatma ve bağımlılıklar aynı: `python run_web.py`.
