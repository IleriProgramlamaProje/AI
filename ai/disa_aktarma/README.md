# disa_aktarma/ (7. hafta, zaman kalırsa)
Modeli ONNX'e çevirip Godot içinde çalıştırma fizibilitesi (henüz bir çalışma motoru seçilmedi; APK ana teslimi yedek destedir).

## BUYRUK hikâye destesi

AI repo kökünden, kardeş Game deposu yanındayken çalıştır.

```sh
git lfs pull --include="data/uretilen/ham/ham_iliskili/kart.jsonl"
python -m ai.disa_aktarma.hikaye_destesi \
  data/uretilen/ham/ham_iliskili/kart.jsonl \
  ../Game/game/Veri/Hikaye/kartlar.json \
  ai/disa_aktarma/hikaye_deste_raporu.json
python -m pytest ai/testler -q
```

Çıktı `schema_version: 2` kullanır. Her rol için tercih yönleri ayrı indekslenir. Her iki belirli yönden eşit sayıda, yön başına en fazla 24 kart seçilir. Rol başına en fazla 16 belirsiz veya etiketsiz normal kart eklenir. Seçim girdi kimliklerinden kararlı biçimde yapılır. `hikaye_deste_raporu.json` ham kaynağın SHA-256 özetini ve kart şeması sürümünü kaydeder. Rapor rol bazında ham, geçerli, bozuk, filtrelenen, tekrar ve seçilen kayıtları sayar. Ham üretimdeki `kaynak` alanı birleştirme dosyasının adıysa oyun kaynağı `ogretmen` olur. Geçerli oyun türü ve mevcut lisans, kimlik ve olay grubu korunur.

Temiz kayıttan model metnine tercih eklemek için `python -m ai.ortak.kart_bicimi temiz.jsonl kart_egitim.txt` çalıştır. Veri hazırlamadaki mevcut `--istedigi` bayrağı etiketsiz eğitim deneylerinin de üretilebilmesini sağlar. Model metninden aynı kart yeniden oluşturulurken `egitimden_oyun_json(metin, temiz_kayit)` kimlik, kaynak, lisans ve açık `null` için temiz kaydı kullanır.

## M6 klasik yedek deste

```sh
python -m ai.disa_aktarma.gemma_yedek data/uretilen/ham/ham_iliskili/kart.jsonl \
  ../Game/game/Veri/yedek_deste_gemma.json ai/disa_aktarma/gemma_yedek_raporu.json
```

Bu çıktı 23 rolden 600 öğretmen kartı seçer. S1 filtresi, farklı kararlar, tekil metin ve telefon okuma uzunluğu uygulanır. Kimlik, tercih, kaynak, lisans ve etki alanları korunur. Rapor kaynak ve çıktı SHA-256 özetlerini içerir.
