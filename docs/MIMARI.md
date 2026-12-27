# Mimari

```
Pencere (Edge/Chrome uygulama modu)
   │  HTTP, 127.0.0.1
Türker AI sunucusu (Python, FastAPI) ── SQLite
   ├── llama-server      dil modeli
   ├── llama-server      belge araması (işlemcide)
   ├── sd-cli            resim, yalnızca çalışırken
   └── belge okuyucu     dosya başına ayrı işlem
```

## Bir soru sorduğunda

1. `chat_routes` mesajı kaydeder, `generation` arka planda cevaba başlar.
2. Ekran kartı kilidi alınır. Gerekirse `runtime` modeli yükler.
3. `prompts` talimatları, hafızayı, ilgili belge bölümlerini ve sığan geçmişi birleştirir.
4. `llm` cevabı parça parça okur. Model araç isterse `tools` çalıştırır ve sonuç modele döner; en çok altı tur.
5. Her parça bir olay listesine yazılır. Tarayıcı bu listeyi izler; sayfa yenilense veya ikinci pencere açılsa bile baştan okunabilir.

## Uygunluk hesabı

Gereken bellek = model dosyası + sohbet hafızası (KV) + resim görme parçası + çalışma alanı. Sohbet hafızası, modelin GGUF başlığındaki katman ve boyut bilgisinden hesaplanır; Hugging Face modellerinde başlığın ilk 512 KB'ı okunur.

Hız = bellek okuma hızı ÷ kelime başına okunan veri. Model ekran kartına sığmazsa kalan kısım işlemcide sayılır. Uzman karışımı (MoE) modellerde yalnızca etkin kısım hesaba girer. Model bir kez çalışınca tahminin yerini gerçek ölçüm alır.

## Kararlar ve nedenleri

| Karar | Neden |
|---|---|
| Motorlar pakete konmaz, ilk indirmede iner | Paket 70 MB kalır; herkes kendi kartına uygun sürümü alır |
| Motor sürümü sabit ve SHA-256'lı | Herkes denenmiş sürümü çalıştırır, değiştirilmiş dosya reddedilir |
| Kurulan motor denenir, çalışmazsa sıradakine geçilir | CUDA 13 → CUDA 12 → Vulkan → işlemci |
| Motor ayrı işlemdir | Motor çökerse program ayakta kalır; bellek tam boşalır |
| Aynı anda tek iş ekran kartında | İki model birlikte çoğu karta sığmaz |
| Arayüzde derleme adımı yok | Katkı vermek kolay; internetten hiçbir şey yüklenmez |
| Mesajlar ağaç yapısında | Düzenleme ve yeniden cevaplama eskisini silmez |
| Belge araması kelime + anlam | Kelime araması her zaman çalışır; Türkçe ekler için kök eşleşmesi yapılır |
| Küçük modellere seçilmiş araçlar | Denemede 4B model kod istenince resim aracını çağırıyordu |
| Elektron yerine tarayıcı penceresi | Yüzlerce MB daha küçük; güncellemesini işletim sistemi yapar |

## Test

Testler sahte motor ve sahte Hugging Face ile çalışır. Paketler, yayımlanmadan önce `smoke.py` ile gerçekten başlatılıp denenir.
