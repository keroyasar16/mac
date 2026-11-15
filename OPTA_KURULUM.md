# Kadro ve Opta puan güncellemesi

Maç ayrıntılarına **Kadrolar** sekmesi eklendi. Kadro ve fotoğraflar mevcut
Sofascore bağlantısından gelir. Resmî / muhtemel kadro, diziliş ve yedekler gösterilir.
Kadro açıklanmamışsa durum mesajı görünür. Saha yerleşimi kaynağın oyuncu sırası
ve dizilişine dayanır; koordinat verisi olmayan maçlarda kesin taktik konum değildir.

**Gerçek Opta verisi bağlantısı bu pakette tamamlanmamıştır.** Verilen halka açık
sayfa otomatik isteğe doğrulama ekranı döndürdüğü için doğrulanmış bir Opta API
yanıtı alınamadı. Opta Points ile 0–10 oyuncu notunun aynı metrik olduğu varsayılmaz.
Sofascore notları Opta notu olarak kullanılmaz. Bağlantı yokken puanlar “—” görünür.

## Puan kuralı

- Başlamamış maç: aynı turnuva ve sezonun, başlama saatinden önce tamamlanmış,
  geçerli puanı olan maçlarının aritmetik ortalaması. Her maç bir kez sayılır.
- Canlı maç: yalnızca o karşılaşmadaki oyuncu notu. Veri 120 saniyeden eskiyse
  puanlar gizlenir. Ortalama puana geri dönülmez.
- Bitmiş maç: o maçın kaynaktaki son puanı. Kaynak sonradan düzeltme yapabilir.
- Eksik puan: “—”. Sıfır, tahmini puan veya farklı kaynaktan not eklenmez.
- Açık kadro sekmesi 30 saniyede bir yenilenir; başlamamış maç canlıya geçince
  puan türünü sunucunun güncel maç durumu belirler.

## Bağlantıyı tamamlamak için

Erişilebilir bir Opta veri servisi ve örnek JSON yanıtı gerekir. Sağlayıcının gerçek
şemasından aşağıdaki köprü şemasına dönüşüm ayrıca yapılmalıdır. `OPTA_BRIDGE_URL`
**resmî Opta API adresi değildir**; kendi sunucu adaptörünüzün HTTPS adresidir.
Sağlayıcı adresini doğrudan bu değişkene yazmak entegrasyonu tamamlamaz.
İsteğe bağlı `OPTA_BRIDGE_TOKEN` yalnızca sunucuda saklanır.
Bu pakete anahtar, çerez veya gizli bilgi eklenmemiştir.

Sunucu, köprü adresine `GET ?sofascore_event_id=<id>` gönderir. Köprü hem maçın
hem oyuncuların Opta ve Sofascore kimliklerini doğrulanmış eşleme ile bağlamalıdır;
isim benzerliği puan eşlemek için kullanılmamalıdır. Mevcut uygulamanın maç bulma
işlemi takım adı / saat eşleşmesi kullandığından benzer isimli maçlar ayrıca
kontrol edilmelidir. Bu işlem eski sürümden devralınmıştır.

Beklenen JSON sözleşmesi (aşağıdaki alan açıklamaları gerçek veri değildir):

| Alan | Beklenen içerik |
|---|---|
| source | `Opta` |
| metric | `player_rating_0_10` (yalnızca gerçek 0–10 oyuncu notu) |
| sofascore_event_id | İstenen maç kimliği |
| sofascore_competition_id / sofascore_season_id | Kaynaktaki turnuva ve sezon kimliği |
| match_id / competition_id / season_id | Karşılık gelen Opta kimlikleri |
| kickoff / updated_at | Saat dilimi içeren ISO 8601 zamanları |
| current | Sofascore oyuncu kimliği anahtarlı nesne; her değer `{"rating": sayı veya null}` |
| history | Sofascore oyuncu kimliği anahtarlı önceki maç kayıt listeleri |

Her geçmiş kayıt `match_id`, `competition_id`, `season_id`, `kickoff`, `status`
(`finished`) ve `rating` içermelidir. Geçmiş liste turnuva ve sezon için eksiksiz
olmalıdır; yalnızca son beş maç verilirse sezon ortalaması hesaplanamaz.
`current` yalnızca istenen karşılaşmayı içermelidir. Maça girmeyen yedeklere
canlı not üretilmemelidir. Veri kapsamı ve kimlik eşlemesinden köprü sorumludur.

## Çalıştırma

Eski proje dosyalarının yerine bu paketin içeriğini koyup mevcut başlatma
komutunu kullanın: `python run_web.py`. Yeni pip bağımlılığı yoktur.
Hesaplama kontrolleri: `python -m unittest test_player_ratings -v`.

Canlı Opta verisiyle uçtan uca doğrulama, veri erişimi sağlanana kadar yapılamaz.
