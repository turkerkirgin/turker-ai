# Güvenlik / Security

Açık bulursan lütfen herkese açık issue yerine GitHub'daki **Security > Report a vulnerability** bölümünden özel olarak bildir. / Please report vulnerabilities privately through **Security > Report a vulnerability**.

## Alınan önlemler

- Sunucu yalnızca `127.0.0.1` adresini dinler. Host ve Origin denetimi, başka sitelerin sana ait sayfaya erişmesini engeller.
- Pencere tek kullanımlık bir bağlantıyla açılır; oturum anahtarı komut satırında veya adreste görünmez.
- Model çıktısı DOMPurify ile temizlenir. Uzak resimler yüklenmez, bağlantı olur.
- Kod önizlemesi ağ istekleri engellenmiş, uygulamadan yalıtılmış bir çerçevede çalışır.
- Model yalnızca senin yazdığın veya aramada çıkan adresleri açabilir; ev ağındaki adresler hiç açılmaz. Web metni okunduktan sonra kalıcı hafızaya yazılamaz.
- Belgeler süre sınırlı ayrı bir işlemde okunur.
- Motorlar ve katalog modelleri sabit sürüm ve SHA-256 ile indirilir.
- Yerel API başlangıçta kapalıdır ve kendi anahtarını ister.

## Bilinen sınırlar

- Anahtarlar ve sohbetler diskte şifrelenmeden durur; bilgisayardaki kendi hesabına erişen biri okuyabilir.
- Sayfa okuma aracı istem enjeksiyonunu zorlaştırır ama tümüyle önleyemez. Web açıkken gizli bilgi paylaşma.
- Önizlemede WebRTC bağlantısı, `webrtc` kuralını tanımayan tarayıcılarda engellenemez. Güvenmediğin kodu önizlemede çalıştırma.
- Yayımlanan paketler henüz kod imzalı değil. `SHA256SUMS.txt` ile doğrulayabilirsin.
