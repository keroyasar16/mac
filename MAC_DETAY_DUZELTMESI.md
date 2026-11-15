# Maç detayları düzeltmesi

Basketbolun Maçlar sekmesindeki genel hata düzeltildi. Önceki sunucu rotası
yalnızca futbol için çalışıyor, arayüz basketbolda da bu rotayı çağırıyordu.
Arayüz ayrıca normal bir veri-yok yanıtını bağlantı hatasına dönüştürüyordu.

Artık basketbol Maçlar sekmesi Maçkolik form sayfasından iki takımın son
karşılaşmalarını ve aralarındaki maçları alır. Futbolda karşılaştırma sayfasındaki
son maçlar kullanılır. Futbolda bu yol başarısız olursa önceki yedek yol korunur.
Henüz yayınlanmamış bilgi normal boş durum olarak gösterilir; veri üretilmez.

Maç geçmişi takım kimlikleriyle eşleştirilir. Seçilen karşılaşma ve gelecekteki
maçlar geçmişe eklenmez; devre skorları maç sonu skorlarından ayrılır.
Kaynaktaki liste eksikse yalnızca alınabilen geçmiş maçlar gösterilir.

Beşiktaş–Bursaspor (15.11.2026, 76–71) gerçek sunucu rotasıyla kontrol edildi:
HTTP 200, her takımın 5 geçmiş maçı ve 5 ikili karşılaşma alındı. Futbol için de
Finlandiya–San Marino karşılaştırma sayfası kontrol edildi. 23 test geçti.

Logo, kadro ekranı, açıklama temizliği, basketbol ligleri ve canlı yenileme
korundu. Kaynağın yayınlamadığı oyuncu puanları için önceki sınır devam eder.
Bu paket canlı siteye otomatik dağıtılmadı. Aynı başlatma komutu kullanılır:
`python run_web.py`.
