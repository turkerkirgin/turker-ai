# Kurulum

## Windows

1. [Son sürüm](https://github.com/turkerkirgin/turker-ai/releases/latest) sayfasından `TurkerAI-…-windows-x64-setup.exe` dosyasını indir.
2. Dosyayı aç. "Windows kişisel bilgisayarınızı korudu" uyarısı çıkarsa **Ek bilgi > Yine de çalıştır** de. Uyarı, programın ücretli imza sertifikası olmamasından gelir.
3. Kurulum yönetici şifresi istemez. Bitince masaüstündeki **Türker AI** simgesini aç.

Kurmadan kullanmak için `portable.zip` dosyasını bir klasöre çıkar ve `TurkerAI.exe` dosyasını aç. `_internal` klasörünü ayırma.

Program kendi penceresini Edge veya Chrome ile açar. İkisi de yoksa varsayılan tarayıcında bir sekme açılır.

## macOS (Apple Silicon)

1. `TurkerAI-…-macos-arm64.zip` dosyasını indir, aç ve `TurkerAI` uygulamasını Uygulamalar klasörüne taşı.
2. İlk açılışta macOS engeller. **Sistem Ayarları > Gizlilik ve Güvenlik** bölümünde **Yine de Aç** düğmesine bas.

Intel işlemcili Mac'ler desteklenmez.

## Linux (x64)

```
tar -xzf TurkerAI-…-linux-x64.tar.gz
./TurkerAI/TurkerAI
```

NVIDIA kart için güncel sürücü, AMD ve Intel kartlar için Vulkan sürücüsü gerekir.

## İlk açılış

1. **Modeller** sayfası bilgisayarını tarar ve en fazla üç öneri gösterir. "Sana önerimiz" iyi bir başlangıçtır.
2. **İndir** düğmesine bas. Modelle birlikte çalıştırma motoru da iner (NVIDIA kartlarda yüzlerce MB).
3. İndirme bitince **Sohbet et** de. İlk soruda model belleğe yüklenir; bu birkaç saniye sürer.

## Diskte ne kadar yer?

| Parça | Yaklaşık |
|---|---|
| Program | 70 MB |
| Dil modeli | 0,5–25 GB (seçime göre) |
| Resim üretimi (isteğe bağlı) | 7 GB |
| Belgelerde anlamsal arama (isteğe bağlı) | 0,3 GB |

Modelleri başka diskte tutmak için **Ayarlar > Motor ve bellek > Model klasörü** alanını kullan.

## Verilerin yeri

| Sistem | Klasör |
|---|---|
| Windows | `%LOCALAPPDATA%\TurkerAI` |
| macOS | `~/Library/Application Support/TurkerAI` |
| Linux | `~/.local/share/turkerai` |

Yedek almak için programı kapatıp bu klasörü kopyala. `models` ve `engines` yeniden indirilebilir; sohbetlerin `turkerai.db` ile `uploads` ve `images` klasörlerindedir.

## Güncelleme

**Ayarlar > Hakkında > Güncelleme var mı?** yeni sürümü gösterir. Yeni kurulum dosyasını eskisinin üstüne kur; verilerin kalır.

## Kaldırma

Windows'ta **Ayarlar > Uygulamalar** bölümünden kaldır. Kaldırıcı, sohbet ve modellerin de silinmesini isteyip istemediğini sorar. Diğer sistemlerde uygulamayı ve yukarıdaki veri klasörünü sil.

## Kaynak koddan

Python 3.11 veya yenisini kur, projeyi indir, sonra Windows'ta `baslat.cmd`, diğerlerinde `./start.sh` çalıştır. İlk çalıştırma gerekli paketleri proje içindeki `.venv` klasörüne kurar.

| Seçenek | İşi |
|---|---|
| `--port 9000` | Başka port (varsayılan 8775; doluysa boş bir port seçilir) |
| `--data-dir KLASÖR` | Başka veri klasörü |
| `--no-window` | Pencere açmaz, adresi yazar |
| `--version` | Sürümü yazar |
