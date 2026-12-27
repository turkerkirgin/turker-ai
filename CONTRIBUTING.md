# Katkı / Contributing

Hata bildirimi, çeviri, model önerisi ve kod katkısı açıktır. Türkçe veya İngilizce yazabilirsin. / Issues and pull requests are welcome in Turkish or English.

**Hata bildirirken** Ayarlar > Hakkında > *Raporu kopyala* çıktısını ekle. Sohbet ve anahtar içermez, yine de göndermeden önce göz at.

## Geliştirme ortamı

```
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
python -m turkerai --data-dir deneme-verisi
```

`--data-dir` kendi sohbetlerini denemelerden ayırır.

## Göndermeden önce

```
ruff check .
pytest --cov
```

- Testler internet, ekran kartı veya model istemez; motorun yerine `tests/fake_engine.py` çalışır.
- Yeni davranış için test ekle. Kapsam %80'in altına düşmemeli (şu an %92).
- Arayüz metinleri `turkerai/static/i18n/tr.json` ve `en.json` içindedir; ikisine de ekle, test eksikleri yakalar.
- Commit başlığı: `feat: …`, `fix: …`, `docs: …`

## Katalog ve motor güncellemesi

- Katalog: `python scripts/update_catalog.py` dosya boyutlarını, sürümleri ve SHA-256 değerlerini Hugging Face'ten yeniden okur.
- Motor: `turkerai/data/engines.json` içindeki sürüm, adres, boyut ve SHA-256 değerleri birlikte değişmeli. Yeni sürümü en az bir gerçek modelle dene.

## Sürüm çıkarma

`turkerai/__init__.py` içindeki sürümü, `CHANGELOG.md` ve `docs/SURUM-NOTU.md` dosyalarını güncelle; sonra `v1.0.1` gibi bir etiket gönder. GitHub Actions paketleri üretir, dener ve yayımlar.
