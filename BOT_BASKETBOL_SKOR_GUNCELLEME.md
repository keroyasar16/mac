# İddaa botu: basketbol, kadro ve skor tahmini

Botta Futbol / Basketbol seçimi eklendi. İki spor için günün başlamamış maçları
listelenir. Oran alınamaması skor analizini durdurmaz; veri yokken oran üretilmez.

## Analiz

- Futbol: Maçkolik karşılaştırma sayfasındaki geçmiş maçlar ve mevcut futbol
  Poisson / pazar analiz modeli kullanılır; önceki yedek akış korunur.
- Basketbol: Maçkolik form sayfasından iki takımın geçmiş maçları alınır.
  En az üçer tamamlanmış maç gerekir. Son maçlardaki atılan ve yenilen sayı
  ortalamaları eşleştirilir. Değişkenlik, en az 8 sayı standart sapma kullanan
  ayrık normal dağılımla temsil edilir. Bağımsız skor dağılımı uzatma dahil
  beraberliksiz sonuçlara koşullanır. Bu yaklaşık model kalibre edilmiş bir
  profesyonel tahmin sistemi değildir. Basketbola futbolun gol pazarları uygulanmaz.

## Kadro, sakat / cezalı listesi ve diziliş

Kaynağın açıkladığı ilk 11 / muhtemel kadro, futbol dizilişi ve sakat / cezalı
listesindeki oyuncular eklenir. Takım kimlikleri kontrol edilir. Basketbolda
erişilebilen başlangıç beşi işaretleri kullanılır; teyitli olmadığı durumda
muhtemel kabul edilir. Basketbola futbol dizilişi üretilmez.

Bu bilgiler ayrı maç öncesi değerlendirmede ve sohbet yanıtlarında kullanılır.
Eksik oyuncuların sayısı ve kadronun açıklanıp açıklanmadığı belirsizlik olarak
belirtilir. Doğrulanmış oyuncu etki ölçüsü olmadığı için sakatlıklara uydurma
puan / gol katsayısı verilmez. Skor yüzdeleri geçmiş sonuçlardan hesaplanır.
Bilgi bulunamaması “sakat yok” anlamına gelmez; “Bilgi paylaşılmadı” gösterilir.

## Skor tahmini

Maç seçiminde ve analiz sonucunda **Skor tahmini** düğmesi vardır. En olası beş
maç sonu skoru tam sayılarla, model olasılıkları yüzde olarak gösterilir.
Yüzdeler yalnızca beş seçenek arasında yeniden %100'e ölçeklenmez; tüm skor
dağılımındaki olasılıklarıdır. %1 altı olasılıklar “%1’den az” gösterilir.
Bu özellikle basketboldaki kesin skor tahminlerinin yanlışlıkla %0 görünmesini
önler. Beklenen skor ve tahmin yüzdeleri ondalıksız sunulur. Gerçek bahis oranları
ayrı veridir ve doğruluğunu bozmamak için yuvarlanmaz.

Sohbete spor seçimi taşınır; analiz önbelleği spora göre ayrılır. Skor, kadro ve
sakatlık soruları iki sporda desteklenir. Futbolun mevcut bahis sohbeti korunur;
basketbolda sohbet maç sonucu ve skor modelini açıklar, desteklenmeyen kombo
bahis olasılığı hesaplanmış gibi sunulmaz.

## Kontrol / kurulum

31 test geçti. Gerçek futbol ve basketbol sayfa örnekleriyle geçmiş sonuçlardan
beş skor oluşturulması ve iki sporun analiz ekranı kontrol edildi.
Logo, Maçlar sekmesi düzeltmesi, favoriler ve saniyelik canlı yenileme korunur.
Başlatma komutu ve pip bağımlılıkları aynı: `python run_web.py`.
Paketin tamamını yükleyip yeniden yayınlayın; canlı siteye otomatik dağıtılmadı.
