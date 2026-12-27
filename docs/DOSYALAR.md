# Projedeki dosyalar

## Ana klasör

| Dosya | İşi |
|---|---|
| `README.md`, `README.en.md` | Tanıtım (Türkçe, İngilizce) |
| `baslat.cmd`, `start.sh` | Kaynak koddan başlatır; ilk seferde paketleri kurar |
| `pyproject.toml` | Python paketi, bağımlılıklar, test ve denetim ayarları |
| `LICENSE`, `THIRD_PARTY.md` | Lisans ve kullanılan projeler |
| `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md` | Katkı, güvenlik, sürüm geçmişi |

## `turkerai/`: program

**Başlangıç ve temel**

| Dosya | İşi |
|---|---|
| `__main__.py` | Programı başlatır, port seçer, pencereyi açar |
| `instance.py` | Aynı anda tek kopya çalışmasını sağlar; ikinci açılış ilk pencereyi bulur |
| `server.py` | Web sunucusunu kurar, hataları düzgün cevaba çevirir |
| `security.py` | Erişim denetimi, oturum, tarayıcı güvenlik kuralları |
| `services.py` | Bütün parçaları birbirine bağlar |
| `paths.py` | Veri klasörünün yeri |
| `db.py` | SQLite veritabanı ve sürüm geçişleri |
| `settings.py` | Ayarlar, varsayılanlar, denetimleri |
| `stores.py` | Projeler, asistanlar, hafıza, bağlantılar |
| `errors.py` | Kullanıcıya gösterilebilen hatalar |
| `textutil.py` | Türkçe harf eşitleme, dosya adı temizleme, tekrar yakalama |

**Model bulma ve çalıştırma**

| Dosya | İşi |
|---|---|
| `hardware.py` | İşlemci, bellek, ekran kartı ve disk bilgisi |
| `compat.py` | "Bu model burada çalışır mı, ne hızda?" hesabı |
| `gguf.py` | Model dosyasının başlığını okur |
| `huggingface.py` | Hugging Face araması ve dosya listesi |
| `library.py` | Katalog, öneriler, kurulu modeller |
| `downloads.py` | İndirme kuyruğu: sürdürme, SHA-256 |
| `engines.py` | Motor kurar, bu bilgisayarda çalışanı bulur |
| `runtime.py` | Modeli yükler, boşta kalınca bellekten çıkarır |
| `proc.py` | Motor işlemlerini başlatır ve geride bırakmaz |

**Sohbet**

| Dosya | İşi |
|---|---|
| `chats.py` | Sohbetler, mesaj dalları, arama, dışa aktarma |
| `generation.py` | Bir cevabın baştan sona yazılması |
| `prompts.py` | Modele gönderilen metni hazırlar, sığmayanı çıkarır |
| `llm.py` | OpenAI uyumlu sunucularla konuşur |
| `tools.py` | Hesap makinesi, hafıza, web ve resim araçları |
| `websearch.py` | Arama hizmetleri ve hava durumu |
| `netguard.py` | Web sayfalarını güvenli biçimde okur |
| `documents.py` | PDF, Word, Excel, PowerPoint ve metin okuma |
| `knowledge.py` | Belgeleri saklar ve içinde arar |
| `images.py` | Resim üretimi |

**Adresler (`api/`)**: `chat_routes.py` sohbet ve dosyalar, `model_routes.py` donanım, modeller ve indirmeler, `app_routes.py` diğer her şey, `openai_routes.py` yerel API.

**Sabit veriler (`data/`)**: `catalog.json` seçilmiş modeller, `engines.json` motor sürümleri ve SHA-256 değerleri, `extras.json` resim ve arama modelleri.

## `turkerai/static/`: arayüz

Derleme adımı yoktur; dosyayı değiştirip sayfayı yenilemek yeter.

| Dosya | İşi |
|---|---|
| `index.html`, `icon.svg`, `icon.png` | Sayfa iskeleti ve simge |
| `js/app.js` | Başlangıç, sayfa geçişleri, kısayollar |
| `js/state.js` | Ortak veriler ve değişiklik haberleri |
| `js/api.js`, `js/i18n.js` | Sunucuya istek, çeviri |
| `js/ui.js` | Düğme, menü, pencere, bildirim gibi parçalar |
| `js/sidebar.js` | Kenar çubuğu |
| `js/chat.js`, `js/message.js`, `js/composer.js` | Sohbet ekranı, mesaj, yazma kutusu |
| `js/markdown.js` | Model çıktısını güvenli sayfaya çevirir |
| `js/models.js`, `js/images.js`, `js/library.js`, `js/settings.js` | Modeller, görseller, projeler ve asistanlar, ayarlar |
| `css/base.css`, `css/chat.css`, `css/pages.css` | Renkler ve parçalar, sohbet, diğer sayfalar |
| `i18n/tr.json`, `i18n/en.json` | Bütün metinler |
| `vendor/` | Hazır kütüphaneler ve lisansları |

## Diğer klasörler

| Klasör | İçerik |
|---|---|
| `tests/` | Otomatik testler. `fake_engine.py` gerçek motorun yerine geçer |
| `packaging/` | `turkerai.spec` paketleme, `installer.iss` Windows kurulumu, `smoke.py` paket denemesi, `launcher.py`, `icon.ico` |
| `scripts/` | `update_catalog.py` kataloğu Hugging Face'ten yeniler |
| `.github/workflows/` | `test.yml` her değişiklikte test, `release.yml` etiketle sürüm yayımlama |
| `docs/` | Bu belgeler ve ekran görüntüleri |

## Senin bilgisayarında oluşan dosyalar

[Veri klasöründe](KURULUM.md#verilerin-yeri):

| Dosya | İçerik |
|---|---|
| `turkerai.db` | Sohbetler, ayarlar, projeler, hafıza |
| `uploads/`, `images/` | Eklediğin dosyalar, üretilen resimler |
| `models/`, `engines/`, `downloads/` | Modeller, motorlar, geçici indirmeler |
| `logs/` | Kayıtlar |
| `session.key` | Bu kurulumun gizli anahtarı; paylaşma |
| `instance.json`, `app.lock` | Program açıkken kullanılır |
