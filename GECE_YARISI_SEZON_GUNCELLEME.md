# Gece yarısı ve sezon fikstürü

Türkiye saatine göre bugünün maçlarıyla önceki gün başlayıp hâlâ canlı olan
maçlar birlikte alınır. Saat 00.00'ı geçmesi canlı maçı listeden düşürmez.
Önceki günün bitmiş veya başlamamış maçları günlük canlı listeye eklenmez.
Canlı favorinin yeni verisi eski tarihli bir önbellek kaydıyla ezilmez.
Önceki günün favori skorları da kısa canlı önbelleğini kullanır; maç bitince
favori son skorunu güncelleyebilir. Üst maç şeridi gece yarısını aşan canlı
karşılaşmaları da içerir. Saniyelik sorgulama korunmuştur.

## Sezon maçları

Futbol ve basketbolda takım adlarından sezon fikstürüne geçilir. Günlük
listelerden bağımsız takım fikstürü sayfası kaynakta sunulan aktif sezonun
tamamını ayrıştırır; son beş maçla kesilmez. Geçmiş sonuçlar ve kalan maçlar
tarih sırasıyla gösterilir. Tüm sezon / Oynanan / Oynanacak filtreleri vardır.
Karşı takımın adına basarak onun sezonuna geçilebilir. Takım araması spor
seçimini taşır; basketbol takımı futbol takımıyla karıştırılmaz.

Maç ayrıntılarındaki Maçlar sekmesi de iki takımın sezon fikstürünü gösterir.
Mevcut ikili karşılaşma listesi korunur. Bot modeli için kullanılan son maç
örneklemi ayrıca korunur; sezon listesine geçiş skor modelini değiştirmez.

Takım fikstürü 60 saniye önbelleklenir. Sezon sayfası açıkken bugün veya önceki
geceden devam eden maçların canlı skorları saniyelik günlük akışla eşitlenir.
Kaynağın yayınlamadığı maç, tarih, skor veya turnuva üretilmez. Aktif sezon ve
karşılaşma kapsamı kaynağın takım fikstürü sayfasına bağlıdır; takvimi yıl içinde
başlayan ligler için yapay bir 1 Temmuz kesmesi uygulanmaz.

## Doğrulama

37 test geçti. İki spor için gece yarısı taşınması, çift maçların tekilleştirilmesi,
önceki gün isteği başarısızken bugünün korunması, canlı favorinin eski kayıtla
ezilmemesi ve sezon satırlarının son beşle kesilmemesi kontrol edildi.
Gerçek Bursaspor fikstüründen futbol için 41 maç (26.07.2026–08.05.2027), basketbol
için 30 maç (27.09.2026–07.05.2027) ayrıştırıldı. Sayılar kontrol anındaki kaynağa
aittir. Finlandiya futbol sezon sayfası da kontrol edildi.

Önceki bot, logo, kadro, favori ve saniyelik yenileme çalışmaları korunur.
Paketi bütünüyle yükleyip yeniden yayınlayın: `python run_web.py`.
Canlı hosting ortamına otomatik dağıtım yapılmamıştır.
