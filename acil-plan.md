# A.C.İ.L. Proje Planı

Son güncelleme: 26 Aralık 2026

> A.C.İ.L. yalnız Raspberry Pi ve benzeri 64 bit ARM tek kart bilgisayarlar içindir. Acil/Genel kullanım ayrımı yoktur, her kurulum acil durum düzenindedir; katalogda yalnız acil durumla ilgili araçlar kalır.

## 1. Ürün tanımı

Şebeke ve internet olmadan çalışan, dokunmatik, pilli bilgi cihazı. Açılışta tam ekran panel gelir; kullanıcı buradan Wikipedia ve tıbbi kaynaklara, Türkiye haritasına, notlara ve yerel yapay zekâya ulaşır.

**Başarı ölçütleri**
- Normal kullanımda (panel, Kiwix, harita; ekran açık) en az 6 saat pil ömrü.
- Piller alet kullanmadan, kumanda pili gibi değiştirilir.
- Pil bittiğinde veya güç düğmesine basıldığında not kaybı olmaz.
- Hiçbir temel özellik internet istemez.

## 2. Kararlar

| Konu | Karar | Gerekçe |
|---|---|---|
| Bilgisayar | Raspberry Pi 4, 8 GB | Yapay zekâ ilk sürümde olduğu için 8 GB kalıyor |
| Pil kartı | **Waveshare UPS HAT (E)**, 4×21700 | Bkz. Bölüm 3 |
| Ekran | Touch Display 2, 5", **dikey** 720×1280 | Panelin doğal yönü; ekran klavyesine yer kalır |
| Saat | DS3231 (0x68), **EEPROM'suz** modül | Pil değişiminde saat korunur |
| Depolama | 256 GB A2 SD kart | İçerik yaklaşık 140 GB |
| Yedek | 1 kopya kart + harici diskte imaj ve içerik | Notlar ayrıca yedeklenir |
| İşletim sistemi | Raspberry Pi OS Lite 64-bit + labwc | Ekran klavyesi desteği |
| Tarayıcı | **WPE WebKit + Cog**; yedek `sistem/kiosk/pencere.py` (WebKitGTK) | Ana ekranda bellek: Cog 206 MB, yedek 247 MB, Chromium 482 MB, Firefox 586 MB (masaüstünde, Debian trixie paketleriyle). NetSurf ve Dillo haritayı ve paneli çalıştıramaz |
| Arka uç | Python, FastAPI | |
| Arayüz | Derleme adımı olmayan HTML/CSS/JS | |
| İngilizce Wikipedia | Görselli (119 GB) | Kartta yer var |
| Harita | Bütün dünya ya da seçilen ülkeler, hepsinde yer arama ve toplanma alanları; GPS ek modül | Rota sonraki sürüm |
| Diğer cihazlar | Ortak taban Debian 13: Pi'de Raspberry Pi OS, diğer ARM kartlarda Armbian. Arch yok | Aynı paketler ve aynı betik her yerde çalışır; Arch'ta sürekli sürüm değişimi çevrimdışı cihaz için bakım yükü olur |
| Yapay zekâ | İlk sürümde var, yalnızca istenince çalışır | Pil tasarrufu |
| Telefon erişimi | Panelden açılıp kapanan Wi-Fi ağı, varsayılan kapalı | Notlar ve sistem ayarları telefona açılmaz |
| Güneş şarjı | Sonraki sürüm | |
| Hedef | Ücretsiz, reklamsız, herkesin kurabildiği acil durum cihazı A.C.İ.L. (20 Aralık 2026; ad 22 Aralık'ta kondu) | Satış yok; bağış ve kurumsal sponsorluk. İçeriği, modeli ve sistem özelliklerini kullanıcı seçer |

## 3. Pil sistemi

### 3.1 Seçenekler

Süreler 5 W ortalama tüketim ve %88 verim varsayımıyla **hesaplanmıştır**, ölçülmemiştir. Yapay zekâ çalışırken tüketim artar.

| Seçenek | Enerji | Tahmini süre | Pil değişimi | Ölçüm | Sonuç |
|---|---|---|---|---|---|
| **Waveshare UPS HAT (E)**, 4×21700 seri | 72 Wh | ~12 sa | Yuvalı | Gerilim, akım, kapasite (I2C) | **Seçildi** |
| Waveshare UPS HAT (D), 2×21700 paralel | 36 Wh | ~6 sa | Yuvalı | Gerilim, akım (INA219) | Yedek; daha ince, ama hücre yaşlanınca 6 saatin altına iner |
| Waveshare UPS HAT (B), 2×18650 | ~19 Wh | ~3 sa | Yuvalı | Gerilim, akım | Süre yetersiz |
| PiPower 5, kendi paketi | 15 Wh | ~2,5 sa | Kablolu paket | Ayrıntılı (I2C) | Süre ve değişim kolaylığı yetersiz |
| PiPower 5 + harici 2×21700 yuva | 36 Wh | ~6 sa | Ek yuva gerekir | Ayrıntılı (I2C) | Ek kablolama ister |

### 3.2 Pil değiştirme
1. Panelden **Kapat**.
2. Karttaki anahtarı OFF yap, kapağı aç.
3. Dört hücreyi birlikte değiştir (yön işaretlerine uyarak).
4. **BOOT** düğmesine bas, anahtarı ON yap.

BOOT adımı zorunlu: kart, hücre değişiminden sonra şarja takılana veya bu düğmeye basılana kadar çıkış vermez. Kasada düğmeye dışarıdan erişim olacak.

Kurallar:
- Dört hücre aynı marka, model, yaş ve şarj seviyesinde olmalı; eski ve yeni karıştırılmaz.
- 21 × 70 mm hücre alınmalı. Koruma devreli hücreler daha uzun olabilir, yuvaya sığmayabilir.
- İki takım (8 hücre) ve harici bir 21700 şarj cihazı, kesintisiz kullanım sağlar.
- 0 °C altında şarj edilmez.

### 3.3 Kapasite takibi
- Yüzde, hücre geriliminden hesaplanır. Yük altındaki gerilim düşüşü akımla düzeltilir, son okumaların ortancası alınır.
- Kartın kendi kapasite sayacı yalnızca karşılaştırma içindir: üretici, hücre değişiminden sonra doğru sonuç için birkaç tam döngü gerektiğini söylüyor. Gerilim yöntemi yeni takılan pilde hemen çalışır.

| Eşik | Davranış |
|---|---|
| %15 | Uyarı şeridi |
| %10 (üst üste 3 okuma) | Tam ekran uyarı, 30 saniye geri sayım, güvenli kapanış. Şarj takılırsa iptal |
| En zayıf hücre 3,15 V altı (üst üste 3 okuma) | Yüzdeden bağımsız aynı kapanış. Sınır, kart üreticisinin örneğinden |
| Hücreler arası fark 0,15 V üstü | Sistem sayfasında uyarı: hücreler karışık ya da eskimiş olabilir |

Kapanışın en sonunda kartın denetleyicisine (0x2D) gücü 30 saniye sonra kesme komutu gönderilir (`sistem/guc-kes`). Yeniden başlatmada gönderilmez.

## 4. Yazılım mimarisi

| Parça | Adres | Erişim |
|---|---|---|
| Yönetici paneli | `127.0.0.1:8080` | Yalnızca cihaz |
| Misafir paneli | `:8090` | Yalnızca Wi-Fi ağı açıkken; notlar ve ayarlar bu uygulamada hiç yok |
| `kiwix-serve` | `:8081` | Panel içinde çerçevede açılır |
| `llama-server` | `127.0.0.1:8082` | İstenince başlar, boşta kapanır |

- Kiwix ayrı porttadır: ZIM içindeki betikler panelin notlarına ve kapatma komutuna erişemez.
- Durum çubuğu (pil, saat) tüm ekranlarda görünür.
- Harita: tek dosya PMTiles + MapLibre. Yer arama, OSM verisinden üretilen SQLite FTS dizini. Toplanma alanları ayrı katman.
- Yapay zekâ: llama.cpp ile 1–2B sınıfı model. Önce Kiwix'te arama yapılır, yanıt bulunan maddelere dayandırılır ve kaynak bağlantısı gösterilir. Böylece bilgi, ZIM güncellendikçe güncellenir. Tıbbi yanıtlarda uyarı gösterilir.

## 5. Depolama

| Bölüm | Boyut | Bağlama |
|---|---|---|
| boot | 512 MB | Pi OS varsayılanı |
| sistem, notlar ve ayarlar | 24 GB | yazılabilir, Pi OS varsayılanı |
| içerik (ZIM, harita, model) | kalan alan | salt okunur; `sudo acil-icerik ac` ile geçici yazılabilir |
| boş bırakılan | %5 | biraz küçük bir karta birebir kopyalanabilsin |

Sade düzen seçildi (20 Aralık 2026): OverlayFS ve ayrı veri bölümü yok. İçerik bölümünü `sistem/disk.sh` ekler, `sistem/kur.sh` salt okunur bağlar.

| İçerik | Boyut |
|---|---|
| Wikipedia İngilizce, görselli | 119 GB |
| Wikipedia Türkçe, görselli | 8,3 GB |
| Wikipedia Medicine + MDWiki + MedlinePlus | 5,6 GB |
| Afet rehberi, Vikisözlük, Wikivoyage | 2,4 GB |
| Türkiye haritası ve arama dizini | 0,74 GB (ölçüldü) |
| Yapay zekâ modeli | 2,6 GB (Gemma 4 E2B) |
| **Toplam** | **~138 GB** |

### Kuruluma özgü ayarlar

`icerik/kurulum.json` dosyasını `araclar/kurulum.py` yazar; kodda il adı geçmez. Her cihazda Türkiye'nin tüm verisi bulunur, seçilen il yalnızca öncelik verir:
- harita ilk açılışta o ili gösterir,
- aynı adlı yerlerde o ildeki sonuç öne çıkar,
- kurulum, o ildeki toplanma alanı sayısını bildirir ve kayıt yoksa uyarır.

### İçerik lisansları

Toplanma alanlarının tamamı kaynağı gösterilerek dağıtılır (20 Aralık 2026 kararı). AFAD derlemesinin açık lisansı yoktur; lisans sayfasında böyle yazılır.

| İçerik | Durum |
|---|---|
| OpenStreetMap, Wikipedia, İzmir/Bursa/Nilüfer/Trabzon/Konya/Tuzla verileri | Kaynak gösterilerek ve lisans koşullarına uyularak kullanılabilir |
| AFAD kayıtlarının gönüllü derlemesi | Açık lisansı yok. Kaynak gösterilerek dağıtılır (ticari olmayan açık kaynak; izin başvurusu iptal) |
| iFixit (cihaz onarım rehberleri) | CC BY-NC-SA: ticari kullanıma kapalı. Seçmeli; dosyayı kullanıcı Kiwix'ten kendi indirir |
| MedlinePlus | Bazı bölümleri üçüncü tarafların telifinde, incelenmeli |
| Yapay zekâ modeli | Gemma 4 E2B ve Qwen3.5 adayları Apache 2.0. Llama 3.2 ve CulTURLU-Gemma3 koşullu lisanslı |

## 6. Aşamalar

**Aşama 1: Panel iskeleti (masaüstü)**
- [x] Panel, durum çubuğu, sayfa yapısı
- [x] Sahte pil, kapasite hesabı, uyarı ve kapanış mantığı, testler
- [x] Notlar (SQLite, otomatik kayıt)
- [x] Kiwix çerçevesi
- [x] Misafir uygulaması
- [x] Küçük Türkçe ZIM dosyalarıyla Kiwix denemesi (arama ve madde açma)

**Aşama 2: Harita (masaüstü)**
- [x] Türkiye PMTiles dosyası üretildi (681 MB)
- [x] MapLibre ekranı, yer arama (437 bin kayıt)
- [x] Toplanma alanları: belediye, AFAD derlemesi ve OSM birleştirildi (`araclar/toplanma.py`)
- [x] Kullanıcının kendi noktaları
- [x] Öncelikli il kurulumda seçilir (`araclar/kurulum.py`)
- [x] ~~AFAD'a veri ve kullanım izni başvurusu~~ İptal (2026-12-25): açık kaynak, ticari olmayan dağıtım; kaynak gösteriliyor

**Aşama 3: Yapay zekâ (masaüstü)**
- [x] 14 model 100 Türkçe soruyla karşılaştırıldı; yanıtlar tek tek okundu
- [x] Kiwix aramasına dayalı yanıt; önce kaynak, sonra özet
- [x] İstenince başlatma, 3 dakika boşta kalınca kapatma
- [x] Eğitim verisi ve ayrı tutulan ikinci test seti
- [x] Gemma'ya daha kısa kaynak verip hız ve doğruluk ölçümü
- [x] Aramanın ilgisiz madde getirmesini azaltma ("Turnike" sorusuna "Sansür" maddesi geldi)
- [ ] Farklı tarihli veya çelişen kaynaklarda yanlış yanıtı azaltma
- [ ] (Beklemede) Qwen3.5-2B ve Kumru-2B'yi kiralık GPU'da eğitip ikinci setle ölçme
- [x] Kritik konularda model yerine kaynak metnini gösterme (`acil/critical.py`)
- [x] İlk yardım ve afet rehberi taslağı (`rehber/rehber.md`): ana ekranda, telefonlarda ve kritik sorularda model çalışmadan açılır
- [x] Rehber durumu ayrı alanda (26 Aralık 2026): ilk satır `onay: <durum>, <tarih>`; yalnızca `kaynaklara dayalı`/`source-based` (kaynak incelemesi) ve `uzman`/`expert` (bağımsız uzman onayı) tanınır, serbest metin taslak sayılır. Şu an iki dil de "kaynaklara dayalı"; uzman onayı yok, panel bunu yazar. Taslak rehber dağıtılan kurulumda gizlenir. (20 Aralık'taki "onay alındı" kaydı 25 Aralık kararıyla geçersiz; inceleme belgesi `belgeler/rehber-inceleme.pdf` bağımsız uzman incelemesi için duruyor)
- [x] Açık rehber soruları kaynaklarla kapatıldı (25 Aralık 2026). Rehber uzman onaylı değil, kaynaklara dayalıdır; ekranda yazar
- [ ] Pi 4'te Gemma 4 E2B için hız, bellek ve sıcaklık ölçümü

14 model aynı 100 soruyla denendi (`araclar/soru_seti.py`, `araclar/model_dene_100.py`) ve yanıtlar okunup elle etiketlendi. Her model, 20 soruluk ön denemede daha iyi sonuç verdiği yönergeyle çalıştı. Hızlar masaüstünden (i5-7500); Pi 4'te ölçülmedi.

| Model | Doğru | Eksik | Yanlış | Okuma / yazma (token/sn) | Bellek |
|---|---|---|---|---|---|
| Qwen3.5-4B-Turkce v2 (kalite adayı) | 94 | 5 | 1 | 50 / 8 | 4,4 GB |
| Qwen3.5-4B | 91 | 6 | 3 | 49 / 9 | 4,2 GB |
| **Gemma 4 E2B (varsayılan)** | 90 | 10 | 0 | 210 / 18 | 3,9 GB |
| CulTURLU-Gemma3-4B | 83 | 15 | 2 | 62 / 10 | 4,1 GB |
| Qwen3.5-2B (hafif seçenek) | 76 | 21 | 3 | 124 / 19 | 1,9 GB |
| Llama 3.2 3B | 64 | 30 | 6 | 67 / 13 | 3,5 GB |
| Qwen3.5-2B-Turkish-SFT | 61 | 14 | 25 | 129 / 18 | 1,9 GB |
| Qwen3-1.7B | 54 | 36 | 10 | 130 / 22 | 2,1 GB |
| Phi-4-mini | 47 | 51 | 2 | 54 / 11 | 3,9 GB |
| Kara-Kumru 2B | 45 | 41 | 14 | 92 / 18 | 2,4 GB |
| Qwen3.5-0.8B | 42 | 19 | 39 | 262 / 38 | 0,8 GB |
| Kumru-2B | 41 | 53 | 6 | 92 / 18 | 2,4 GB |
| EuroLLM 1.7B | 41 | 35 | 24 | 157 / 26 | 1,7 GB |
| MiniCPM5-1B-Turkish | 35 | 56 | 9 | 246 / 35 | 1,1 GB |

Kumru GGUF dosyaları llama.cpp'de özgün tokenizer'dan farklı parçalanıyor; testte özgün tokenizer kullanıldı. llama-server `--cache-ram 0` ile başlatılmalı, yoksa eski soruları saklamak için 8 GB'a kadar bellek kullanabilir.

Gemma'yı hafifletme ölçümleri (masaüstü): tablodaki bellek, boşaltılabilir dosya önbelleğini de içerir. 1,7 GB bellek sınırıyla da çalıştı (okuma 212 → 205, yazma 15,3 → 13,7 token/sn; yanıt başına diskten yaklaşık 60 MB okuma). Pi 4'te SD kartla ayrıca ölçülmeli. Bağlamı 1024'e indirmek ve bağlam belleğini sıkıştırmak yalnız yaklaşık 10 MB kazandırdı. MTP taslak modeli yazmayı 15'ten 5 token/sn'ye düşürdü. Q2 sürümü elendi: yanıt metinde varken çoğu kez "bilgi yok" dedi, "Karbonmonoksit kokar" gibi ters yanıtlar da verdi. Q4 kalıyor.

Kısa kaynak (uygulandı): kaynak sınırı 900'den 600 karaktere indi, ilgisiz paragraf eklenmiyor, sözcükler ortak köke göre eşleşiyor. Doğru metnin karışık konulu uzun sayfalara gömüldüğü 200 soruda (`araclar/kaynak_dene.py`) Gemma: eski 157 doğru / 34 eksik / 9 yanlış, yeni 167 / 27 / 6. Okunan metin ortalama 602'den 286 tokene, okuma süresi masaüstünde 2,7'den 1,3 saniyeye indi.

Model kararı: Gemma 4 E2B (`unsloth/gemma-4-E2B-it-qat-GGUF`). Diğer 13 model silindi, test sonuçları `icerik/modeller/sonuc` altında duruyor. Gerekirse yeniden indirilecek adaylar: `matrixportalx/Qwen3.5-4B-Turkce`, `unsloth/Qwen3.5-2B-GGUF`.

Arama: kütüphanede az geçen sözcük konu sayılır, konuyu içermeyen madde elenir. Kritik konularda (kanama, yanık, zehirlenme, su arıtma, ilaç vb.) model çalışmaz, maddenin metni olduğu gibi ve 112 uyarısıyla gösterilir.

Eğitim denemesi: Qwen3.5-2B ve Kumru-2B, `egitim/veri` (3.183 eğitim, 255 doğrulama örneği) ile eğitilecek. Sonuç, eğitimde kullanılmayan ikinci 100 soruyla (`araclar/soru_seti_2.py`) ölçülür. Eğitimden önceki puanlar (doğru / eksik / yanlış): Gemma 89 / 11 / 0, Qwen3.5-2B 75 / 20 / 5, Kumru-2B 35 / 57 / 8. Hedef en az 85 doğru, en çok 1 yanlış; tutmazsa Gemma kalır. Otomatik etiket bazı ters yanıtları doğru sayıyor, bu yüzden yanıtlar elle okunur.

Pi 4 için derlenmiş llama.cpp: `.yerel/arm64-pi4`; Pi OS'te açılması için Debian trixie içinde derlenir (`derle.sh` denetler) (hız ölçümü için `llama-bench` de var). Pi 4 işlemci türü taklidinde (QEMU) llama.cpp ve uygulama çalıştı; LiteRT-LM'in hazır paketi çalışmadı. İyileştirme seçenekleri, yapılanlar ve sırası: `belgeler/model-optimizasyon.md`. Genel Türkçe dil eğitimi önerilmiyor; önce Pi 4 ölçümü, eğitim olacaksa göreve özel.

Gemma için güncel llama.cpp gerekir: b13527 ile çalıştı, Ubuntu paketindeki b8681 ile açılmadı.

**Aşama 4: Pi 4 ve ekran**

Dosyalar `sistem/` altında, kurulum `sudo sistem/kur.sh`. Gerçek Pi'de henüz denenmedi. Güvenlik duvarı kuralları bu bilgisayarda sanal ağda denendi.
- [x] Servisler, kiosk, Wi-Fi ağı, güvenlik duvarı, parlaklık ve ekran uykusu dosyaları (yazıldı)
- [x] `sistem/kur.sh` resmî Pi OS imajının içinde, sanal makinede denendi (20 Aralık 2026): temiz kartta tek seferde kuruluyor; kiosk, dokunma, Türkçe klavye, harita, telefon erişimi, USB yedekleme, kapatma ve model yükleme çalıştı. Yinelemek için: `.yerel/disk-deneme` (`vm.sh`, `son.sh`), Python 3.13 testleri için `.yerel/tarayici-deneme/test313.sh`
- [ ] `sistem/kur.sh` Pi'de: açılış, labwc, ekran klavyesi, yetkiler
- [x] Tarayıcı seçimi. Cog, yedek pencere, ekran klavyesi ve benzetilmiş dokunma bu bilgisayarda denendi
- [ ] Cog Pi'de: harita akıcılığı, gerçek dokunmatik (iki parmakla yakınlaştırma dahil), güç, 24 saat kararlılık. Sorun çıkarsa `TARAYICI=pencere`

Cog 0.18 notları: ekran ölçeği kullanılmaz (`--scale=2` ile sayfa büyütülür); tam ekran yerine büyütülmüş pencere (tam ekran klavyeyi örter); fare sol tıklaması düğmelerde çalışmaz, dokunma çalışır; Debian trixie'de WPE güvenlik güncellemesi almaz.
- [ ] Wi-Fi ağı ve güvenlik duvarı Pi'de, gerçek telefonla
- [ ] Parlaklık ve ekran uykusu Pi'de

**Aşama 5: Pil kartı**
- [x] UPS HAT (E) sürücüsü (`acil/ups.py`): üretici belgesi ve örneğiyle karşılaştırıldı, sahte kartla sınandı
- [ ] Sürücüyü gerçek kartta doğrula: şarja takılı bilgisi, akımın yönü, hücre gerilimleri
- [ ] Kapanınca güç gerçekten kesiliyor mu, şarj takılınca Pi kendiliğinden açılıyor mu (üretici belgeleri çelişkili)
- [ ] Gerçek tüketim ve süre ölçümü; 6 saat hedefini doğrula
- [ ] Gerilim eğrisini seçilen hücreye göre ayarla
- [ ] Değişim, ani güç kesilmesi ve düşük pil testleri

**Aşama 6: Sağlamlaştırma ve kasa**
- [x] Notların ve noktaların USB belleğe yedeklenmesi ve geri yüklenmesi (`acil/backup.py`, `acil/usb.py`); FAT32, exFAT ve NTFS disk görüntüleriyle bu bilgisayarda denendi
- [ ] USB yedekleme Pi'de, gerçek bellekle: yetkiler, bellek çekilirse davranış
- [x] Disk düzeni: `sistem/disk.sh`, resmî Pi OS imajıyla Pi 4 öykünücüsünde denendi
- [ ] Disk düzeni gerçek kartta; güç kesme denemesi gerçek cihazda
- [ ] PETG/ASA kasa; alet istemeyen pil kapağı, BOOT ve ON/OFF erişimi, havalandırma

**Aşama 7: Arayüzlü kurulum (A.C.İ.L.)**

- [x] İçerik listesi (`kurulum/katalog.json`, `araclar/katalog_guncelle.py`) ve kurulum ekranı (`acil/setup.py`, `kurulum/web`)
- [x] Dünya haritası: istenen ülkeler ya da tamamı (239 ülke ve bölge, `acil/dunya.py`)
- [x] Türkçe ve İngilizce kurulum ekranı; canlı gereksinim sütunu; Acil durum / Genel kullanım ayrımı
- [x] Cihaz tanıma ve işletim sistemi önerisi (`acil/cihaz.py`), Gelişmiş bölümde elle seçim
- [x] Araç havuzu: 35'ten çok araç katalogda, çoğu "Yakında". Önce araçlar hazırlanır, Acil durum / Genel kullanım dağıtımını sonra kullanıcı yapar
- [x] Cihaz modeli seçimi (listeden, özel ya da tanınan) ve cihaza uymayan içerik, model ve araçların gizlenmesi
- [x] Ek modüller: GPS panelde çalışır (benzetilmiş alıcıyla denendi); radyo, sensör ve telsiz yalnız paket olarak kurulur
- [ ] Modüllerin gerçek donanımla denenmesi; radyo, sensör, telsiz ve Meshtastic için panel ekranları
- [ ] Havuzdaki araçların kurulumu ve panel ekranları
- [ ] Pi'ye SSH ile kurulum (`sistem/uzak-kur`): kurulum ekranı ağdan, tek kullanımlık kodla açılır, sonra `kur.sh` uygulanır. Kodlandı (21 Aralık 2026); 26 Aralık'ta Pi OS imajıyla sanal makinede ekransız kuruldu, güncellendi, geri alındı. Gerçek Pi'de denenmedi
- [ ] Diğer ARM kartlar: Armbian (Debian 13). Ubuntu: gelişmiş seçenek
- [x] Panelin İngilizcesi; Türkiye dışında yer arama ve toplanma alanları
- [x] Acil rehberin İngilizcesi (`rehber/rehber.en.md`; panel diline göre gösterilir, TR/EN eşleşmesi testte)
- [x] Seçilen sistem özellikleri kurulurken uygulanır
- [ ] Aynısı Raspberry Pi OS kurulumunda (`kurulum.json` içindeki `sistem`)
- [ ] SD karta yazma: aynı ekran, hedef kart
- [x] Pi'de tek komutla (SSH) kurulum (`kur`, 26 Aralık 2026); ekran yalnız kurulum sırasında ve kodla ağa açılır. Gerçek Pi'de denenmedi
- [x] Yazılım, içerik ve araç güncelleme, sorun çıkarsa eski sürüme dönme (22-24 Aralık 2026; gerçek Pi'de denenmedi)
- [x] Yayın adresi: GitHub `ek-dosyalar` ön sürümü (yer veritabanı ve Pi için derlenmiş llama-server)
- [x] Panelde ve Wi-Fi adında A.C.İ.L.


Kart veya Pi bilgisayara bağlanır, betik başlatılır, sorular yanıtlanır, sistem yazılır.
- [ ] Sorular: öncelikli il, satış ya da kişisel, içerik paketi (kart boyutuna göre), yapay zekâ modeli, Wi-Fi ağ adı ve parolası, cihaz adı
- [ ] Yanıtlar profil dosyası olarak saklanır; aynı ayarla sorusuz art arda kurulum
- [ ] Yazmadan önce hedef diskin adı, boyutu ve seri numarası gösterilip onay alınır; sistem diski hiç listelenmez
- [ ] Hazır temel imaj + içerik; her cihaza ayrı kimlik, parola ve Wi-Fi anahtarı
- [ ] Yazma sonrası sağlama ve ilk açılış öz denetimi (ekran, dokunmatik, pil kartı, saat, Kiwix, harita)
- [ ] Cihaz kayıt raporu: seri no, il, sürümler, içerik tarihleri
- [x] "Kaynaklar ve lisanslar" sayfası

## 7. Satın alma

| Sıra | Parça | Not |
|---|---|---|
| 1 | Pi 4 8 GB, 256 GB A2 SD, resmî 5V/3A adaptör | Aşama 4'ten önce |
| 1 | Touch Display 2, 5" | Pi 4 kablosu kutuda |
| 2 | Waveshare UPS HAT (E) | 32,99 $ + kargo. SAMM'da 2.522,50 TL, stokta yok görünüyordu |
| 2 | 4 veya 8 adet 21700, 5000 mAh + harici şarj cihazı | Güvenilir satıcıdan, sahte kapasiteye dikkat |
| 2 | DS3231 (EEPROM'suz) + pil | |
| 3 | İkinci 256 GB SD kart, harici disk | |
| 3 | Kasa malzemesi | Ölçüler parçalar gelince |

Pi fiyatları 2026'da birkaç kez arttı ve kaynaklar çelişkili; almadan önce güncel fiyat kontrol edilmeli.

## 8. Riskler

| Risk | Önlem |
|---|---|
| Gerçek tüketim varsayımdan yüksek | Aşama 5'te ölçüm; 12 saatlik tahmin, hedefin yaklaşık iki katı |
| Dört 21700 hücre kasayı kalınlaştırır ve ağırlaştırır | Kabul edildi; kasa HAT (E) ölçülerine göre tasarlanır |
| Pi 4'te yapay zekâ yavaş (kabaca 2–5 token/sn) | Küçük model, kısa ve kaynaklı yanıt |
| Yapay zekâ yanlış tıbbi bilgi verebilir | Kaynak gösterimi, uyarı, doğrudan rehber bağlantısı |
| Toplanma alanı verisi eksik veya eski olabilir: toplam 28.850 kaydın çoğu gönüllü bir derlemeden geliyor. Çankırı ve Ardahan'da hiç kayıt yok; Bartın ve Burdur'da birer kayıt var | Kaynak her noktada gösterilir, kaydı olmayan bölgede ekranda uyarı var; kullanıcı kendi noktasını ekler |

## Gerçek cihaz deneme listesi (26 Aralık 2026)

Tek referans cihaz; her ölçümle kart, RAM, ekran, UPS, depolama, işletim sistemi, yazılım ve içerik sürümü kaydedilir.

- [ ] İnternetsiz temiz açılış: rehber, harita, kütüphane, notlar; model kapalıyken aynısı
- [ ] Güç ve süre: ekran kapalı bekleme, harita/kütüphane, yerel model (ilk yanıt, token/sn, RAM, sıcaklık), 5 telefon bağlıyken, tam şarjdan kontrollü kapanmaya karışık kullanım. Pil süresi yalnızca ölçülen profille yayımlanır
- [ ] Kurtarma: düşük disk, USB aktarımı kesilmesi, yarıda kalan güncelleme, başarısız açılış, geri dönüş; önceden yazılan not ve noktalar karşılaştırılır
- [ ] Aynı profille iki temiz kurulum: içerik aynı, cihaz kimliği ve parolalar farklı
- [x] Toplanma alanı kaydı olmayan 11 il ve tek kayıtlı Bartın, Burdur (26 Aralık 2026): Afet Koordinasyon'dan 1.027 aday; adı belediye listesi ya da OSM ile, koordinatı ilçe sınırıyla doğrulanan 165 kayıt eklendi (`araclar/toplanma_aday.py`, `belgeler/toplanma-13-il.md`). Çankırı ve Ardahan hâlâ 0; Burdur ve Bartın 1. 805 kayıt `belgeler/toplanma-bekleyen.csv` dosyasında e-Devlet denetimi bekliyor
- [ ] Kritik soru tanıma: yazım hatalı, Türkçe karaktersiz, karışık dilli etiketli soru seti; kaçırılan ve gereksiz engellenen ayrı raporlanır
