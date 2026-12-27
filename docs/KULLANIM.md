# Kullanım

## Model seçmek

Her modelin yanında bu bilgisayar için bir tahmin yazar:

| Etiket | Anlamı |
|---|---|
| Rahat çalışır | Tamamı ekran kartına sığar, akıcı yazar |
| İyi çalışır | Okuma hızında veya üstünde |
| Yavaş çalışır | Çalışır ama beklersin |
| Belleğe sığmaz | İndirme düğmesi kapalıdır |

**Sürümler** düğmesi aynı modelin sıkıştırılmış hallerini gösterir. `Q4_K_M` çoğu kişi için doğru dengedir. Küçük sayı daha az yer ve daha düşük kalite, büyük sayı tersidir. "Önerilen" yazanı al.

**Hugging Face'te ara** sekmesine model adı yaz veya bağlantı yapıştır. Bu modelleri biz denemedik. "İzin gerekir" yazan modeller için Hugging Face'te koşulları kabul edip anahtarını Ayarlar'a gir.

Diskinde zaten GGUF modeller varsa **Bilgisayardan ekle** ile dosya veya klasör yolunu ver. Dosyalar kopyalanmaz.

## Sohbet

| Ne | Nasıl |
|---|---|
| Gönder, yeni satır | Enter, Shift+Enter |
| Dosya veya resim ekle | Ataş düğmesi, sürükle bırak veya yapıştır |
| Modele düşünme süresi ver | **Düşün** |
| İnternette aramaya izin ver | **Web** |
| Mesajını değiştir | Mesajın altındaki kalem. Eski hali kaybolmaz, oklarla dönersin |
| Başka cevap iste | Cevabın altındaki dönen ok |
| Durdur | Kare düğme veya Esc |
| Modeli değiştir, bellekten çıkar | Üstteki model adı |
| Sohbeti dışa aktar | Üstteki indirme düğmesi (Markdown veya JSON) |

Pencereyi kapatsan bile cevap yazılmaya devam eder.

Kısayollar: **Ctrl+Shift+O** yeni sohbet, **Ctrl+K** sohbetlerde ara, **Ctrl+B** kenar çubuğu.

HTML veya SVG kod bloğunda çıkan **Önizleme** düğmesi kodu sohbetin yanında çalıştırır. Önizleme uygulamandan yalıtılmıştır ve internet istekleri engellenir.

## Belgeler ve projeler

Tek seferlik iş için dosyayı mesaja ekle. Aynı belgelerle sık çalışacaksan **Projeler** bölümünde proje aç, dosyaları ve talimatlarını ekle, sonra **Bu projede sohbet** de. Cevabın altında hangi bölümlerin okunduğunu görürsün.

Uzun belgenin tamamı modelin hafızasına sığmaz; soruyla ilgili bölümler okunur ve bu cevapta belirtilir. "Belgenin tamamını özetle" gibi isteklerde bu yüzden eksik kalabilir.

**Ayarlar > Belgeler > Anlamsal arama** kurulursa farklı kelimelerle anlatılan yerler de bulunur.

Taranmış (resimden oluşan) PDF'lerde metin yoktur. Sayfanın ekran görüntüsünü, resim görebilen bir modele ekle.

## Araçlar

Model gerektiğinde bunları kendisi kullanır; kullandığında cevabın üstünde görünür, tıklayınca ayrıntısı açılır.

| Araç | Ne zaman |
|---|---|
| Hesap makinesi | Her zaman |
| Hafıza | Kendinle ilgili kalıcı bir şey söylediğinde. Liste **Ayarlar > Kişisel** bölümünde, silinebilir |
| Web araması, sayfa okuma, hava durumu | Sadece **Web** açıkken |
| Resim çizme | Görseller kuruluysa, resim istediğinde |

Yaklaşık 8B'den küçük modeller araçları gereksiz yere çağırabildiği için, onlara yalnızca mesajınla ilgili görünen araçlar sunulur.

## Görseller

**Görseller** sayfasından bir kez kur (yaklaşık 7 GB). İngilizce tarifler genelde daha iyi sonuç verir. Resim yapılırken dil modeli bellekten çıkar, sonraki soruda geri yüklenir.

## Asistanlar

Hazır asistanlardan ekle veya kendin yaz. Talimat, tercih edilen model, üslup ve örnek sorular tanımlayabilirsin.

## Başka sunucular

**Ayarlar > Bağlantılar > Yeni bağlantı**:

| Program | Adres |
|---|---|
| Ollama | `http://127.0.0.1:11434/v1` |
| LM Studio | `http://127.0.0.1:1234/v1` |
| OpenAI uyumlu başka hizmet | hizmetin verdiği adres ve anahtar |

Bu modellere yazdıkların o sunucuya gider.

## Yerel API

**Ayarlar > Yerel API** bölümünden aç; adres ve anahtar orada görünür. Yalnızca bu bilgisayardan erişilir.

```python
from openai import OpenAI
client = OpenAI(base_url="http://127.0.0.1:8775/v1", api_key="tai-…")
reply = client.chat.completions.create(model="Qwen 3.5 4B", messages=[{"role": "user", "content": "Selam"}])
print(reply.choices[0].message.content)
```

## Programı kapatmak

Pencereyi kapatmak programı durdurmaz. **Ayarlar > Genel > Türker AI'ı kapat** durdurur ve belleği boşaltır. Model, 15 dakika soru gelmezse bellekten kendiliğinden çıkar; süre ayarlanabilir.
