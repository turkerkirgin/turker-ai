<p align="center"><img src="turkerai/static/icon.svg" width="88" alt=""></p>
<h1 align="center">Türker AI</h1>
<p align="center">Açık yapay zekâ modellerini kendi bilgisayarında çalıştır. Ücretsiz, hesapsız, özel.<br>
<a href="README.en.md">English</a> · <a href="docs/KURULUM.md">Kurulum</a> · <a href="docs/KULLANIM.md">Kullanım</a> · <a href="docs/SORUN-GIDERME.md">Sorun giderme</a></p>

![Sohbet ekranı ve yanında çalışan HTML önizlemesi](docs/gorseller/sohbet.png)

Türker AI bilgisayarını tarar, hangi modellerin çalışacağını ve yaklaşık hızını söyler, seçtiğin modeli Hugging Face'ten indirir ve ChatGPT benzeri bir ekranda kullanmanı sağlar. Terminal, Python veya ayar dosyası bilmen gerekmez.

## İndir

[**Son sürüm**](https://github.com/turkerkirgin/turker-ai/releases/latest) sayfasından sistemine uygun dosyayı al:

| Sistem | Dosya |
|---|---|
| Windows 10/11 (64 bit) | `…-windows-x64-setup.exe`, kurmadan denemek için `…-portable.zip` |
| macOS (Apple Silicon) | `…-macos-arm64.zip` |
| Linux (x64) | `…-linux-x64.tar.gz` |

Program henüz ücretli bir imza sertifikasıyla imzalı değil. Bu yüzden Windows ilk açılışta "Windows kişisel bilgisayarınızı korudu" uyarısı gösterebilir. Ne yapacağın [kurulum rehberinde](docs/KURULUM.md) anlatılıyor.

## Neler yapar?

- **Uygun modeli bulur.** Ekran kartına, belleğe ve diske bakar; her model için "rahat", "iyi", "yavaş" veya "sığmaz" der ve hız tahmini verir.
- **İstediğin modeli indirir.** 13 seçilmiş model veya Hugging Face'teki bütün GGUF modelleri. İndirme kesilirse kaldığı yerden sürer, bitince SHA-256 ile doğrulanır.
- **Sohbet eder.** Anlık cevap, düşünme modu, mesaj düzenleme, yeniden cevaplatma ve dallar, arama, sabitleme, dışa aktarma, formül ve kod renklendirme.
- **Resim görür, belge okur.** PDF, Word, Excel, PowerPoint, metin ve kod dosyaları. Projelerde cevap, belgedeki yeri kaynak göstererek gelir.
- **Kod önizler.** Modelin yazdığı HTML ve SVG, sohbetin yanında yalıtılmış bir pencerede çalışır.
- **Araç kullanır.** Hesap makinesi, web araması, sayfa okuma, hava durumu, kalıcı hafıza.
- **Resim çizer.** Z-Image Turbo modeliyle, bilgisayarında.
- **Asistan ve projeler.** Kendi talimatları, dosyaları ve örnek soruları olan roller.
- **Başka sunuculara bağlanır.** Ollama, LM Studio veya OpenAI uyumlu herhangi bir adres.
- **Yerel API sunar.** VS Code eklentileri ve betikler modellerini OpenAI uyumlu adresten kullanabilir (başlangıçta kapalı).
- **Türkçe ve İngilizce**, açık ve koyu görünüm.

![Bilgisayara uygun model önerileri](docs/gorseller/modeller.png)

## Hangi bilgisayar gerekir?

| Bilgisayar | Beklenti |
|---|---|
| 8 GB bellek, ekran kartı yok | Küçük modeller; basit sorular |
| 16 GB bellek | 4B modeller işlemcide, okuma hızına yakın |
| 6–8 GB ekran kartı | 4B–9B modeller akıcı; resim üretimi (16 GB bellekle) |
| 16–24 GB ekran kartı | 20B–35B modeller |

RTX 4060 Laptop (8 GB) ve 16 GB bellekte ölçülen: Qwen 3.5 4B saniyede yaklaşık 63 token, 1024×1024 resim yaklaşık 30 saniye. Diğer modellerin hızları tahmindir.

## Gizlilik

Sohbetlerin, dosyaların ve ayarların yalnızca senin diskinde durur. Telemetri yok, hesap yok. Program şu durumlarda internete çıkar:

| Ne zaman | Nereye |
|---|---|
| Model ararken veya indirirken | huggingface.co |
| Motor kurarken, "Güncelleme var mı?" dediğinde | github.com |
| Web düğmesi açıkken model arama yaptığında | arama siteleri, okunan sayfa, open-meteo.com |
| Senin eklediğin bir bağlantıyı kullanırken | o sunucu (mesajların ona gider) |

Ayarlar'daki **Çevrimdışı mod** hepsini kapatır.

## Bilmen gerekenler

- Küçük modeller kendinden emin biçimde yanlış bilgi verebilir. Önemli konularda kaynağa bak.
- Hesapsız web araması bazen arama sitelerince engellenir. Sık kullanacaksan Ayarlar'dan Brave, Tavily veya kendi SearXNG adresini gir.
- Geliştirme ve elle deneme Windows'ta yapıldı. macOS ve Linux paketleri otomatik testlerden geçer, ama gerçek ekran kartlarıyla elle denenmedi.
- Mikrofonla yazma ve telefondan bağlanma henüz yok; bkz. [yol haritası](docs/YOL-HARITASI.md).

## Kaynak koddan çalıştırma

Python 3.11 veya yenisi gerekir.

```
git clone https://github.com/turkerkirgin/turker-ai
```

Windows'ta `baslat.cmd` dosyasına çift tıkla; macOS ve Linux'ta `./start.sh` çalıştır.

## Belgeler

| Belge | İçerik |
|---|---|
| [Kurulum](docs/KURULUM.md) | Üç sistemde adım adım kurulum, güncelleme, kaldırma |
| [Kullanım](docs/KULLANIM.md) | Bütün özellikler |
| [Sorun giderme](docs/SORUN-GIDERME.md) | Sık karşılaşılan sorunlar |
| [Dosyalar](docs/DOSYALAR.md) | Projedeki her dosya ne işe yarar |
| [Mimari](docs/MIMARI.md) | Program nasıl çalışır, neden böyle yapıldı |
| [Yol haritası](docs/YOL-HARITASI.md) | Eksikler ve sıradaki işler |
| [Katkı](CONTRIBUTING.md) · [Güvenlik](SECURITY.md) · [Değişiklikler](CHANGELOG.md) | |

## Lisans

[MIT](LICENSE). Kullanılan açık kaynak projeler [THIRD_PARTY.md](THIRD_PARTY.md) dosyasında. Her modelin kendi lisansı vardır; indirmeden önce model satırında görünür.
