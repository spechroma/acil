# Gemma 4 E2B: neyi, nasıl iyileştirebiliriz?

20 Aralık 2026. "Ölçtük" yazanlar bu projedeki masaüstü ölçümleridir (i5-7500). Pi 4'te henüz ölçüm yapılmadı.

## Sonuç

1. **Asıl sorun büyük olasılıkla okuma hızı.** Pi 4 için bulunan tek sayı saniyede 5,5 token okuma ve 2,5 token yazma [1]. Yöntemi açıklanmamış bir blog ölçümü. Doğruysa yaklaşık 285 tokenlik bir soruda yanıtın başlaması 40-50 saniye sürer. Her şeyden önce gerçek Pi 4'te ölçülmeli.
2. **Genel Türkçe dil eğitimi önerilmiyor.** Pahalı, sonucu belirsiz ve bizim işimizin zayıf noktası Türkçe değil.
3. **Eğitim yapılacaksa göreve özel olmalı:** verilen metinden yanıtlama, yanlış metni eleme ve "bilgi yok" deme.
4. **En güvenli kazanç modelin dışında:** daha iyi arama ve modele hiç gitmeden gösterilen onaylı metinler.

## Uygulananlar ve sonuçları (20 Aralık 2026)

Puanlar otomatik etiketlerdir (200 soru); değişen yanıtlar ayrıca okundu.

| Uygulanan | Ölçülen sonuç |
|---|---|
| Çelişen kaynak bulucu (`acil/check.py`): yalnız çelişki varsa modele "en yenisini esas al ya da ikisini de söyle" denir | Doğru 164 → 172, yanlış 0. 20 çelişkinin 18'i bulundu, diğer 180 soruda yanlış alarm yok. Kurallar bu sorulara bakılarak yazıldı, gerçek metinde daha az tutabilir |
| Modele yalnız işaretli cümle taşıyan kaynağı vermek | 119 soruda okunan metin 293 → 192 token; doğru 104 → 103, yanlış 0 |
| `ngram-simple` hızlandırması | Yazma yaklaşık %20 hızlı (11 soru). Bazı yanıtların sözleri değişti, anlamı değişmedi |
| Yapay zekâ sayfası açılınca modeli hazırlamak | Soru yazılırken yükleme ve yönerge okuma biter; hazırlık sürerken gelen soru reddedilmez, bekler |
| Soruya en yakın 2 cümleyi işaretlemek | 149 sorunun 127'sinde yanıt bu cümlelerde. Kaynak yarım saniyede ekranda |
| Kaynakta olmayan sayı uyarısı | Gemma'nın doğru yanıtlarında boş uyarı çıkmadı |
| "Deprem neden olur?" sorusu acil durum sayılıyordu | Düzeltildi, sınandı |

Denendi, uygulanmadı: kaynak başına 400 karakter (çamaşır suyu ve kalp masajı sorularında bilgi kayboldu).

### Pi 4 işlemci türü taklidi (QEMU, Cortex-A72)

- **llama.cpp b13527 çalışıyor:** `armv8-a+crc` için derlendi, Gemma'yı açtı, doğru yanıt verdi. `ngram-simple` da çalışıyor.
- **Uygulama çalışıyor:** 112 testin hepsi ARM Python 3.13'te geçti.
- **LiteRT-LM 0.21.0'ın hazır paketi çalışmıyor:** "compiled with lse enabled, but this feature is not available on this processor" diyerek kapanıyor. Pi 5 işlemci türünde (Cortex-A76) model açıldı. Pi 4 için kaynaktan, bu komutlar kapatılarak derlenmesi gerekir; denenmedi.
- LiteRT-LM kalitesi (masaüstü, 50 soru): 41 doğru, 0 yanlış; aynı sorularda şimdiki model 43 doğru. Yazma saniyede 25 token (llama.cpp 17,6).
- Taklidin hızı gerçek Pi 4 hızı değildir. Gerçek çekirdekte AES komutları da bulunmayabilir; taklit bunu göstermez.

### Pi 4 hızında kullanım denemesi (varsayılan 5,5 okuma, 2,5 yazma, 15 sn yükleme)

Kaynak 0,4 saniyede geldi. Soru, sayfa açıldıktan 6 saniye sonra sorulup iki kaynak okutulunca ilk sözcük 91. saniyede geldi. İyileştirmelerden sonra ve 30 saniyelik yazma süresiyle 37 ve 62. saniyede geldi. `araclar/yavas_model.py` ile yinelenebilir.

## Türkçe dil eğitimi işe yarar mı?

| Kanıt | Sonuç |
|---|---|
| MODA 2026, Qwen2.5-7B [2] | Yalnız Türkçe metinle eğitim TurkishMMLU doğruluğunu 0,49'dan **0,41'e düşürdü**. Ardından görev eğitimi ve model birleştirme eklenince 0,53 oldu. İki H100 ekran kartı ve 25 milyar tokenlik bir derlem kullanıldı. |
| Bridging the Bosphorus 2024, Mistral-7B [3] | 2,5 milyar Türkçe token ile ARC-TR 32,7 → 39,9. İngilizce ARC 61,5 → 45,9. Aynı tabloda hiç Türkçe eğitim almamış Gemma 7B 46,2 ile daha iyi. |
| CETVEL 2025, 33 model [4] | Türkçeye uyarlanmış modeller genelde çok dilli modellerin gerisinde. İkisi kendi temel modelinin de altında kaldı. |
| Ölçtük, 100 soru (doğru/eksik/yanlış) | Qwen3.5-2B 76/21/3, Türkçe eğitilmişi **61/14/25**. Qwen3.5-4B 91/6/3, Türkçe eğitilmişi 94/5/1. |

Türkçe eğitim, Türkçesi zayıf bir modele yarar. Çok dilli, güçlü bir modelde kazanç küçük ya da eksi olabiliyor. Gemma 4 için doğrudan bir karşılaştırma bulunamadı, bu yüzden "kesin zarar verir" denemez. Gemma ikinci sınavda 89 doğru, 11 eksik, 0 yanlış aldı. Bilinen zayıflığı çelişen ya da tarihi farklı kaynaklar, dil bilgisi değil.

## Yapılacaklar, önerilen sırayla

| # | Yöntem | Beklenen kazanç | Kanıt | Emek ve risk |
|---|---|---|---|---|
| 1 | Pi 4'te ölçüm: okuma, yazma, bellek, sıcaklık, pil | Sonraki kararları belirler | Güvenilir veri yok | Düşük. Pi 4 gerekir |
| 2 | Pi 4'ün kendi üzerinde, işlemcisine göre derlenmiş llama.cpp; OpenBLAS'lı ve BLAS'sız karşılaştırma | Bilinmiyor | Pi 4 işlemcisinde yeni Pi'lerdeki hızlı `dotprod` komutu yok (doğrulanmadı) | Düşük |
| 3 | LiteRT-LM'i Pi 4 için kaynaktan derlemek | Pi 5'te okuma saniyede 24 → 99, yazma 4 → 9 token [5]. Pi 5 16 GB'ta bellek 1,5 GB [6] | Hazır paketi Pi 4 işlemci türünde açılmıyor | Yüksek, sonucu belirsiz |
| 4 | Yapay zekâ sayfası açılınca modeli yüklemek ve sabit yönergeyi önceden okutmak | İlk soruda yükleme süresi ve 54 token | **Uygulandı** | Biraz pil harcar |
| 5 | Taslak modelsiz hızlandırma (`--spec-type ngram-simple`): kaynak metindeki sözcük dizilerini tahmin olarak kullanır | Yazmada yaklaşık %20 (17,6 → 21,0-21,4 token/sn) | **Uygulandı** | - |
| 6 | Daha kısa kaynak: 600 yerine 400 karakter ya da yalnız en ilgili cümleler | Okunan metin belki üçte bir azalır | Ölçtük: 900 → 600 hem hızlandırdı hem doğruyu 157'den 167'ye çıkardı (200 soru) | **Denendi:** 400 karakterde bilgi kayboldu. Yerine ilgisiz kaynak eleniyor |
| 7 | Kaynakları hemen göstermek, yanıtı altında üretmek | Bekleme süresi değil, beklerken görülen bilgi artar | **Uygulandı** | - |
| 8 | Onaylı hazır metinleri çoğaltmak: rehber, sık sorulanlar, il bilgileri | Bu konularda model hiç çalışmaz, yanıt anında gelir | Kritik konular bugün böyle çalışıyor | Orta. İçerik ve onay emeği ister |
| 9 | Kaynak tarihini modele vermek, çelişen kaynakta en yeniyi öne almak | Çelişen kaynak bölümü **uygulandı** | Kiwix maddelerinde tarih bulunmadığından gerçek tarihler henüz modele gitmiyor |
| 10 | Göreve özel ince ayar (QLoRA) | Daha az eksik yanıt, daha kısa yönerge | RAFT [7]: Llama2-7B beş veri kümesinin hepsinde eğitimsiz hâlini geçti (ör. 43 → 87). Küçük Gemma ve Türkçe için kanıt yok | Yüksek. Aşağıda |
| 11 | Anlam tabanlı arama (küçük bir model) | Farklı sözcükle sorulan soruda doğru maddeyi bulma | Türkçe için 17-140 milyon parametreli modeller var [8]; sözcük aramasını geçtiklerine dair kanıt bulunamadı | Orta. Bütün Vikipedi'yi işlemek ağır; yalnız ilk 8 adayı yeniden sıralamak daha uygun |

## Göreve özel eğitim nasıl yapılır?

- **Donanım:** E2B için 8-10 GB bellekli ekran kartı yeterli [9][10]. Kiralık kart da olur.
- **Başlangıç ayarı (Google rehberi [9]):** rank 16, alpha 32, öğrenme hızı 2e-4, 1 tur.
- **Veri:** elimizdeki 3.183 örnek. Şunlar artırılmalı: yanına ilgisiz metin konmuş sorular, çelişen ya da tarihi farklı iki kaynak ve yanıtı metinde bulunmayan sorular.
- **"Bilgi yok" örnekleri şart.** Yalnız yanıtla eğitilen bir 7B modelin "bilmiyorum" deme oranı %0'a indi, uydurması arttı [11].
- **Dönüşüm riski:** şimdiki dosya sıkıştırmaya dayanıklı eğitilmiş (QAT) sürüm. İnce ayardan sonra yeniden sıkıştırılınca bu üstünlük kaybolabilir. Eğitilen modelin sıkıştırılmış hâli ölçülmeli.
- **Geçme ölçütü:** ikinci 100 soruda 89'dan çok doğru ve 0 yanlış, elle okunarak. Tutmazsa bugünkü model kalır.

## Daha sonra denenebilecekler

- **Doğru ve yanlış yanıt çiftleriyle eğitim (DPO):** ince ayardan sonra uydurmayı azaltmak için.
- **Büyük bir modelin yanıtlarıyla eğitmek (damıtma):** veri üretimini hızlandırır. Büyük modelin lisansı ticari kullanıma izin vermeli.
- **Az miktarda Türkçe metinle ek eğitim:** yalnız görev eğitimi dil hatalarına takılırsa. Tek başına değil, görev eğitimiyle birlikte.
- **Güven eşiği:** modelin kendi olasılıkları düşükse yanıt yerine yalnız kaynağı göstermek. llama-server bu değerleri veriyor (`n_probs`).
- **Pi 5:** LiteRT-LM ile okuma saniyede 99-133 token [5][6]. Yavaşlığı en kesin çözen seçenek, ama güç tüketimi, 6 saatlik pil hedefi ve pil kartı uyumu yeniden hesaplanmalı.

## Denendi, kazandırmadı

- Q2 sıkıştırma: doğruluk çöktü.
- Bağlamı kısaltmak ve bağlam belleğini sıkıştırmak: yalnız yaklaşık 10 MB.
- MTP taslak modeli: masaüstünde yazma 15'ten 5 token/sn'ye düştü. Pi 5'te başka biri 9,0 → 13,1 ölçmüş [12], Pi 4'te bir kez daha denenebilir.

## Kaynaklar

1. https://voipnuggets.com/2026/04/12/run-gemma-4-raspberry-pi-4b/
2. https://aclanthology.org/2026.sigturk-1.17.pdf (Tablo 1)
3. https://arxiv.org/html/2405.04685 (Tablo 4, bölüm 5.3)
4. https://arxiv.org/html/2508.16431v1 (bölüm 5.1)
5. https://localaiscout.com/raspberry-pi-llm/ (Raspberry Pi ve Google'ın Ağustos 2026 testini aktarıyor; özgün yazı okunmadı, ekinde llama.cpp için 58 okuma ve 7 yazma da geçiyor)
6. https://huggingface.co/litert-community/gemma-4-E2B-it-litert-lm
7. https://arxiv.org/html/2403.10131v2 (Tablo 1)
8. https://arxiv.org/html/2511.16528v1
9. https://gemma.ai/tuning/qlora/
10. https://unsloth.ai/docs/models/gemma-4/train
11. https://arxiv.org/html/2411.06037v3 (Tablo 3, Mistral 3 7B; değer otomatik özetten alındı)
12. https://mjrovai.com/articles/slm-on-raspberry-pi-mtp/
