# Sorun giderme

| Belirti | Çözüm |
|---|---|
| "Güvenlik için lütfen uygulamayı kendi simgesinden aç" | Adresi tarayıcıya elle yazmışsın. Simgeden aç. |
| Bellek yetmedi | Oyun ve tarayıcı sekmelerini kapat; daha küçük model veya daha kısa sohbet hafızası seç (Ayarlar > Motor ve bellek). |
| Cevaplar çok yavaş | Modelin "Yavaş çalışır" etiketi var mı? Daha küçük bir model veya sürüm seç. Dizüstünde şarj aletini tak. |
| Ekran kartı kullanılmıyor | Modeller sayfasında motor `cpu` görünüyorsa ekran kartı sürücünü güncelle, tarama düğmesine bas, sonra Ayarlar > Motor ve bellek > Kur. |
| İndirme durdu | **Devam et** kaldığı yerden sürdürür. |
| "Dosya bozuk çıktı" | İndirme SHA-256 denetiminden geçmedi ve silindi. Yeniden indir. |
| "Giriş sayfası geldi" | Otel, okul veya iş yeri ağı oturum istiyor. Tarayıcıda giriş yapıp yeniden dene. |
| "Bu model izin istiyor" | Hugging Face'te model sayfasında koşulları kabul et, Ayarlar'a erişim anahtarını gir. |
| "Model türü desteklenmiyor" | Model, bu sürümdeki motordan yeni. Program güncellemesini bekle. |
| Arama siteleri isteği geri çevirdi | Biraz bekle veya Ayarlar > Web araması bölümünden Brave, Tavily ya da SearXNG seç. |
| PDF okunmuyor | Parolalıysa parolayı kaldır; taranmışsa ekran görüntüsü olarak ekle. |
| Model saçmalıyor veya kendini tekrarlıyor | Yeni sohbet aç, daha büyük model dene. Küçük modellerde olağandır. |
| Yanlış bilgi veriyor | Dil modelleri uydurabilir. Web'i aç veya belgeyi ekle ve kaynağa bak. |
| Antivirüs uyarısı | İmzasız programlarda görülebilir. Dosyayı yalnızca GitHub sürüm sayfasından al ve `SHA256SUMS.txt` ile karşılaştır: `Get-FileHash DOSYA`. |

## Rapor göndermek

Ayarlar > Hakkında > **Raporu kopyala**, donanım ve motor kayıtlarını panoya alır. Sohbet, anahtar ve kullanıcı adı çıkarılır; yine de göz atıp [GitHub Issues](https://github.com/turkerkirgin/turker-ai/issues) bölümüne ekle.

Ayrıntılı kayıtlar veri klasöründeki `logs` içindedir: `app.log` program, `engine-chat.log` dil modeli, `engine-image.log` resim motoru.

## Sıfırdan başlamak

Programı kapat ve [veri klasörünü](KURULUM.md#verilerin-yeri) yeniden adlandır. Sadece motoru yenilemek için içindeki `engines` klasörünü silmek yeter.
