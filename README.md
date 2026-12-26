# A.C.İ.L.

İnternet ve elektrik kesildiğinde de çalışan acil durum cihazı. Raspberry Pi ya da benzeri ucuz bir karta kurulur. İçinde şunlar var:

- kütüphane (Vikipedi gibi)
- dünya haritası ve toplanma alanları
- ilk yardım ve afet rehberi
- notlar
- yerel yapay zekâ

Telefonlar cihazın kendi Wi-Fi ağına bağlanıp bunları kullanabilir. Ücretsizdir, reklam içermez, açık kaynaktır (GNU GPL 3.0). [Project N.O.M.A.D.](https://www.projectnomad.us)'dan esinlenildi; farkı ucuz ARM kartları ve Türkçeyi hedeflemesi.

![Panel: ana ekran, toplanma alanları haritası, acil rehber ve kütüphane araması](belgeler/ekran/panel.png)

> **Alfa sürüm.** Gerçek Raspberry Pi'de henüz denenmedi; resmî Raspberry Pi OS imajıyla sanal makinede kuruldu, güncellendi ve geri alındı. Denerseniz bulduklarınızı [Issues](https://github.com/spechroma/acil/issues) bölümüne yazmanızı rica ederiz.

## Kurulum

**Gerekenler:**

- Raspberry Pi 3B+, 4 ya da 5. Debian 13 çalışan başka bir 64 bit ARM kart da olur. En az 1 GB bellek gerekir; yapay zekâ için 4 GB önerilir.
- microSD kart.
- İnternet. Yalnız kurulum sırasında gerekir.
- Aynı ağda bir bilgisayar.

**1. Kartı hazırla.** Bilgisayarda [Raspberry Pi Imager](https://www.raspberrypi.com/software/) ile karta **Raspberry Pi OS Lite (64-bit)** yaz. Imager'ın ayarlar ekranında bir kullanıcı adı ve parola belirle, Wi-Fi'ni gir ve **SSH**'yi aç.

**2. Pi'ye bağlan.** Kartı Pi'ye tak, Pi'yi aç, bir iki dakika bekle. Sonra bilgisayarın terminalinde bağlan (`kullanici` Imager'da belirlediğin addır):

```sh
ssh kullanici@raspberrypi.local
```

**3. Tek komutla kur.**

```sh
curl -fsSL https://raw.githubusercontent.com/spechroma/acil/main/kur | sudo sh
```

Komut bitince ekrana bir adres (ör. `http://192.168.1.40:8070`) ve 6 haneli bir kod yazar.

**4. Kurulumu tarayıcıda bitir.** Adresi bilgisayarın tarayıcısında aç, kodu gir. Ekran sırayla şunları sorar:

- dil
- cihaz modeli, ekranlı mı ekransız mı
- harita ve bulunduğun il
- kütüphane, yapay zekâ modeli ve araçlar

Seçtiklerinin kaç GB tuttuğunu ve kartta ne kadar yer kaldığını gösterir. Seçimden sonra içerik iner ve cihaz yeniden başlar. SSH penceresini kapatsan da kurulum sürer.

![Kurulum ekranı](belgeler/ekran/kurulum.png)

## Kurulumdan sonra

- **Ekranlı cihazda** panel kendiliğinden açılır.
- **Ekransız cihazda** cihaz kendi Wi-Fi ağını açar (`ACIL-xxxx`). Telefonu bu ağa bağla ve `http://10.42.0.1` adresini aç. Ağ adı ve parolası kurulumun sonunda gösterilir; cihaza yapıştırmak için etiket olarak yazdırabilirsin.
- **Modeme kabloyla bağlıysa** aynı ağdaki cihazlar `http://acil.local` adresini açar.
- **Yönetim:** Notları ve yönetimi (kapatma, güncelleme, yedek) açmak için kurulumda belirlediğin yönetici parolasını kullan. Telefonda bunun yeri ana ekrandaki "Yönetici girişi".
- **İçerik:** Eklemek ya da çıkarmak için Sistem → **İçerik**. İnternetsiz bir cihaza USB bellekle de taşınabilir.
- **Güncelleme:** Sistem → **Güncelleme**. Cihaz onay vermeden kurmaz ve önceki sürüme tek düğmeyle döner.

## Bağış

A.C.İ.L. ücretsizdir ve reklam içermez; geliştirmesi bağışla sürer. Bitcoin ile bağış:

`bc1qk5s2nch48rzkm4aczv5zukjmq4nc7j727z6zqz`

<img src="kurulum/web/bitcoin.svg" alt="Bitcoin adresinin QR kodu" width="148" height="148">

Kartla bağış yolu henüz yok. Kurumsal sponsorluk için: spechroma@protonmail.com

## İletişim

Hata ve öneriler için [Issues](https://github.com/spechroma/acil/issues). Sponsorluk ve diğer konular için: spechroma@protonmail.com

## Geliştiriciler için

Kararlar ve yol haritası: [acil-plan.md](acil-plan.md)

### Bilgisayarda çalıştırma

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn --factory acil.app:create_app --port 8080
```

Panel: http://127.0.0.1:8080 (tarayıcının cihaz görünümünde 360×640 önerilir). Pil sahtedir, **Sistem** sayfasından değiştirilir; kapatma yalnızca benzetimdir.

Kütüphane için:

```sh
sudo apt install kiwix-tools
kiwix-serve --port 8081 icerik/*.zim
```

Haritayı kurulum ekranı indirir (aşağıda). `icerik/harita` altındaki bütün `.pmtiles` dosyaları tek harita gibi görünür: `temel` bütün dünyanın kaba hâli, `TR` gibi kodlar ülkeler, `dunya` bütün dünya. Kaynak: [Protomaps](https://docs.protomaps.com/basemaps/downloads) günlük dosyası; ülkeler `acil/dunya.py` ile yalnız gereken parçalar indirilerek kesilir. Ülke listesini ve boyutları yenilemek için (Natural Earth 1:50m sınır dosyası gerekir):

```sh
.venv/bin/pip install shapely
.venv/bin/python araclar/ulkeler.py ne_50m_admin_0_countries.geojson   # kurulum/ulkeler.json
.venv/bin/python araclar/yer_dunya.py ne_50m_admin_0_countries.geojson # ardından: yer arama boyutları ve kurulum/toplanma.tsv
```

Türkiye dışındaki ülkelerin yer adlarını kurulum ekranı GeoNames'ten indirir ve `harita/yerler-XX.db` dosyasına çevirir (`acil/yerler_indir.py`). Toplanma alanları OpenStreetMap'tendir ve hazır gelir.

Türkiye'de yer arama ve toplanma alanları için `icerik/kaynak` altına Geofabrik Türkiye dosyası (https://download.geofabrik.de/europe/turkey-latest.osm.pbf) konur, sonra:

```sh
.venv/bin/pip install osmium shapely
.venv/bin/python araclar/yer_dizini.py        # icerik/harita/yerler.db
.venv/bin/python araclar/toplanma.py          # toplanma alanlarını ekler (--indir: yeniden indirir)
```

### Kurulum ekranı

```sh
KURULUM_HEDEF=/içeriğin/yazılacağı/klasör .venv/bin/python -m uvicorn --factory acil.setup:create_setup_app --port 8070
```

Tarayıcıda http://localhost:8070 açılır. İçerik listesi `kurulum/katalog.json` dosyasındadır; sürüm, boyut ve sağlama toplamlarını `.venv/bin/python araclar/katalog_guncelle.py` yeniler. Ekran Türkçe ve İngilizcedir: kodda Türkçe yazılır, İngilizcesi `kurulum/web/metin.js` içinde ve katalogda `_en` ile biten alanlardadır; eksik çeviriyi testler yakalar.

Araçlar katalogda `moduller` altındadır: `kategori`, `paket` (Debian paketi), `ram` (GB, en az), `bit64`, `turler` (çalıştığı cihaz türleri), `yakinda` (henüz seçilemez). Katalogda yalnız acil durumla ilgili araçlar durur. Cihaz modelleri `modeller`, cihaz türleri ve işletim sistemleri `cihazlar` bölümündedir. Seçilen cihaza uymayan seçenekler ekranda gizlenir (`kurulum.js`, `unfit`).

Bir bilgisayarda çalıştırılınca içerikleri indirir ve seçimleri `kurulum.json` dosyasına yazar. Pi'de `sistem/uzak-kur` ile başlatılınca seçimleri o cihaza kurar (aşağıda).

Cihaz panelinin İngilizcesi `web/dil.js` içindedir; dil kurulumdaki seçimden gelir, ana ekrandaki düğmeyle değişir. Acil rehber şimdilik yalnız Türkçedir.

Destekleyenler, bağış ve sponsorluk bağlantıları `kurulum/destek.json` içindedir.

### Kurulumda öncelikli il (komut satırı)

```sh
.venv/bin/python araclar/kurulum.py                 # ili sorar, bu bilgisayardaki panele uygular
.venv/bin/python araclar/kurulum.py --il İstanbul --hedef /media/kart/icerik --dagitim
```

`--hedef` harita dosyalarını da kopyalar (Kiwix arşivlerini henüz kopyalamaz). `--dagitim`, uzman onayı olmayan ilk yardım rehberini gizler. Yeni içerik eklenince lisansı `acil/licenses.py` içine yazılır; "Kaynaklar ve lisanslar" sayfası da oradan gelir. Ayar, panel yeniden başlatılınca geçerli olur.

Yapay zekâ için `icerik/modeller` altına bir `.gguf` model konur ve `llama-server` gerekir (Gemma 4 için llama.cpp b13527 ile denendi). Bu bilgisayarda derlenmiş kopyayla:

```sh
LLAMA_SERVER=$PWD/.yerel/llama-server .venv/bin/uvicorn --factory acil.app:create_app --port 8080
```

Acil rehberin metni `rehber/rehber.md` dosyasındadır; değişiklik panel yeniden başlatılınca görünür. İlk satır `onay: <durum>, <YYYY-AA-GG>` biçimindedir; yalnız `kaynaklara dayalı` ve `uzman` tanınır, başka her şey "Taslak" sayılır ve `--dagitim` ile ya da kurulum ekranından kurulan cihazda rehber gizlenir.

Uzmana verilecek yazdırılabilir inceleme belgesi rehberden üretilir; rehber değişince yeniden çalıştırılır (LibreOffice gerekir):

```
.venv/bin/python araclar/inceleme_belgesi.py   # belgeler/rehber-inceleme.pdf
```

Telefonların göreceği panel (Wi-Fi düğmesi geliştirme bilgisayarında bunu başlatmaz):

```sh
.venv/bin/uvicorn --factory acil.app:create_guest_app --port 8090
```

Yedekleme **Sistem** sayfasındadır. Geliştirme bilgisayarında USB bellek yerine `var/sahte-usb` klasörü kullanılır. Geri yükleme yalnız eksik notları ve noktaları ekler; yedek dosyası şifresizdir.

Testler: `.venv/bin/python -m pytest`

Cihazda Python 3.13 vardır. Bu bilgisayardaki daha yeni sürümde geçen kod orada açılmayabilir; Pi'ye kurmadan önce testler Debian trixie'de de çalıştırılmalıdır.

### Pi'ye kurulumun ayrıntıları

Gerçek Pi'de henüz denenmedi. Resmî Pi OS imajıyla sanal makinede `sistem/uzak-kur` üzerinden ekransız kuruldu, güncellendi ve geri alındı (26 Aralık 2026). Raspberry Pi OS Lite 64 bit (trixie) ve internet gerekir.

Kart, Pi'de ilk kez açılmadan önce bilgisayarda hazırlanır (Pi OS yazıldıktan sonra):

```sh
lsblk -o NAME,SIZE,MODEL      # kartın adını bul
sudo sistem/disk.sh /dev/sdX      # salt okunur içerik bölümünü ekler, yazmadan önce onay ister
```

İçerik sonradan panelin Sistem sayfasındaki **İçerik** bölümünden değişir (telefondan yöneticiyle de):

- **İçerik ekle veya çıkar** kurulum ekranını içerik kipinde açar (`acil-icerik-kurulum.service`, 8070, kodla). Seçilmeyen içerik silinir; iş süresince bölüm yazmaya açılır, bitince yeniden salt okunur bağlanır.
- **USB bellekten ekle** aynı ekranı açar; bellekteki `acil-icerik/` klasöründe bulunan dosyalar indirilmez, kopyalanır.
- **USB belleğe kopyala** kurulu içeriği belleğin `acil-icerik/` klasörüne yazar; internetsiz başka bir cihaz oradan ekler. 4 GB'tan büyük dosyalar için bellek exFAT olmalı.
- **Yeni sürümleri denetle** kurulu Kiwix arşivlerinin yenisini arar; onaylanan sürüm `/var/lib/acil/icerik/surumler.json`'a yazılır, eskisi yenisi doğrulanınca silinir.

Elle değiştirmek için cihazda `sudo acil-icerik ac`, bitince `sudo acil-icerik kapat`.

**Tek komutlu kurulum nasıl çalışır:** `kur` betiği projeyi `/srv/acil/kaynak` klasörüne indirir ve `sistem/uzak-kur`'u çalıştırır (başka bir adresten indirmek için `ACIL_KAYNAK`). `uzak-kur` kurulum ekranını 8070 portunda ağa açar ve tek kullanımlık kod üretir. Seçimler bitince içerik iner, aşağıdaki `kur.sh` aynı seçimlerle bu Pi'ye uygulanır ve cihaz yeniden başlar. Kart önceden `sistem/disk.sh` ile hazırlanmadıysa içerik `/srv/acil/icerik.img` dosyasındaki ayrı bir dosya sistemine yazılır ve salt okunur bağlanır; büyütmek için `sudo acil-icerik buyut 64G`. Kurulum sistemin adını A.C.İ.L., cihazın ağ adını `acil` (ağda `acil.local`) yapar.

Elle kurulum:

```sh
sudo sistem/kur.sh                # Pi'nin kendisinde; içerik "acil-icerik" bölümüne kopyalanır
sudo TARAYICI=pencere sistem/kur.sh   # tarayıcıyı elle seçmek için (cog ya da pencere)
sistem/kur.sh --kok KLASÖR        # bir bilgisayarda, yalnız hangi dosyaların yazılacağını görmek için
```

Tarayıcı kendiliğinden seçilir: dokunmatik ekran varsa Cog, yoksa WebKitGTK penceresi (Cog 0.18'de fare tıklaması düğmelerde çalışmıyor). İçerik bölümündeki `kurulum.json` içinde seçili modüllerin paketleri de kurulur.

**Ekransız kurulum (en ucuz yol):** kurulum ekranının Cihaz adımında "Ekransız" seçilir (kartta ekran takılı değilse önceden seçili gelir; elle: `sudo EKRANSIZ=1 sistem/kur.sh`). Ekran sunucusu, tarayıcı ve ekran klavyesi kurulmaz; cihaz kendi Wi-Fi ağını (`ACIL-xxxx`) hep açık tutar, telefonlar bağlanıp `http://10.42.0.1` adresini açar. Ağ adı ve parolası kurulum sonunda gösterilir, cihaza yapıştırılacak etiket olarak yazdırılabilir. Hedef: 1 GB bellekli kart (Raspberry Pi 3B/3B+, Orange Pi Zero 3 gibi).

**Telefondan yönetim:** ekransız cihazda yönetici parolası kurulumda zorunludur (ekranlıda isteğe bağlı, sonradan Sistem bölümünden de belirlenir). Telefon ana ekrandaki "Yönetici girişi" ile parolayı girince misafir paneli o telefonun isteklerini cihaz paneline iletir: notlar, yapay zekâ, Sistem (kapatma, güncelleme, yedek), silme ve paylaşım ayarları açılır. Parolanın scrypt özeti `/var/lib/acil/yonetici.json` dosyasındadır; oturum 12 saat sürer, yanlış denemede bir dakika beklenir (`acil/yonetici.py`).

**Raspberry Pi dışındaki kartlar:** Armbian ya da Debian 13 (trixie, 64 bit ARM) üzerinde aynı `sistem/uzak-kur` çalışır. Pi'ye özgü ayarlar (raspi-config, `config.txt`, pil kartı) yalnız Pi'de yapılır; pil kartı yoksa panel pili "yok" gösterir. Henüz gerçek bir Pi dışı kartta denenmedi.

**Modeme kabloyla bağlanınca:** cihaz Ethernet'le bir modeme takılıysa o ağdaki telefon ve bilgisayarlar da kütüphane, harita ve misafir panelini açar (`http://acil.local` ya da Sistem sayfasında yazan adres); notlar ve yönetim yine yalnız yönetici girişiyle açılır. Kurulumda açık gelir, Sistem → **Kablolu ağdan erişim** ile kapatılır. Kural `/etc/acil/kablolu.nft` dosyasındadır (`acil/ag.py`, root olarak `acil-ag@.service`).

**Hava ve sarsıntı (sensörler):** kurulumda "Hava ölçümü" ya da "Sarsıntı kaydı" seçilince `acil-sensor.service` I²C'deki ucuz sensörleri kendisi bulur: BME280/BMP280 (sıcaklık, nem, basınç), SPS30 ya da seri porttan PMS5003 (toz, PM2.5/PM10), ADXL345/ADXL355/MPU6050 (ivme). Hava her dakika okunur, 5 dakikalık ortalamalar 90 gün saklanır (`/var/lib/acil/hava.db`); basınç 3 saatte 3 hPa düşerse uyarı çıkar. Sarsıntı STA/LTA ile yakalanır, süresi, en yüksek ivmesi, yaklaşık şiddeti ve dalga biçimi kaydedilir (`sarsinti.db`); kapı çarpması gibi kısa darbeler atılır. Erken uyarı vermez. Sensörsüz bilgisayarda (`ACIL_DEVICE=mock`) sahte sensörler kullanılır. Gerçek sensörle henüz denenmedi.

Panel servisi uygulamayı `ACIL_DEVICE=pi` ile başlatır: gerçek pil kartı, Wi-Fi, parlaklık ve kapatma kullanılır. Her cihazın Wi-Fi adı ve parolası ilk kurulumda üretilir, `/var/lib/acil/wifi.json` içinde durur ve Sistem sayfasında, telefon erişimi açıkken görünür.

### Güncelleme

Cihaz A.C.İ.L. güncellemesini panelden (Sistem → Güncelleme) USB bellekten ya da internetten alır, kullanıcı onaylayınca kurar ve önceki sürüme tek düğmeyle döner. Güncellenen cihaz paketi USB belleğe kopyalayıp internetsiz cihazlara taşıtabilir. Debian güvenlik güncellemeleri internet varken kendiliğinden kurulur (panelden kapatılabilir; cihaz kendiliğinden yeniden başlamaz).

Paket yalnız A.C.İ.L.'in anahtarıyla imzalıysa kabul edilir. Yeni sürüm çıkarmak:

```sh
yayin/guncelleme-yap anahtar    # bir kez: özel anahtar ~/.config/acil/guncelleme-imza.pem (YEDEKLE)
# SURUM dosyasını artır, yayin/surum-notlari.json'a o sürümün notlarını (ve gerekiyorsa "paketler") yaz
yayin/guncelleme-yap pi         # .yerel/guncelleme/acil-pi-SÜRÜM.guncelleme ve acil-pi.json
```

İnternetten dağıtmak için iki dosya GitHub'da yeni bir sürümün (Releases, ön sürüm değil) eki olarak yayınlanır. Cihazlar `https://github.com/spechroma/acil/releases/latest/download` adresinden en son sürümü bulur (panel servisinde `ACIL_GUNCELLEME`; boşken düğme görünmez). Kurulumun indirdiği ve bizim ürettiğimiz dosyalar (Pi için derlenmiş `llama-server`, yer veritabanı) `ek-dosyalar` ön sürümünün ekleridir; adresleri `sistem/llama-server.surum` ve `kurulum/katalog.json`'dadır. Kurmayı root olarak `acil-guncelle@.service` yapar; yarıda kalan kurulum açılışta geri alınır. Ayrıntı: `acil/guncelleme.py`.

Pip ve konteyner araçlarının (okul, sesli okuma, çeviri) sürümü `kurulum/katalog.json`'da sabittir (`"pip"`, `"imaj"`). Aracı güncellemek için katalogdaki sürümü değiştirip yeni A.C.İ.L. sürümü çıkarılır. Cihaz güncellemeyi kurunca araçlar da yeni sürüme geçer; önceki sürüme dönünce araçlar da döner (eski sürüm klasörü ve imajı cihazda kalır). Pip araçlarının 64 bit ARM dosyaları pakete girer, böylece USB bellekle güncellenen internetsiz cihaz da onları kurar. Konteyner imajı büyük olduğundan yalnız internetten iner. Kurulamayan araç eski sürümüyle çalışır ve panelde "Araçları güncelle" düğmesi görünür. Debian paketiyle kurulan araçlar güvenlik güncellemeleriyle güncellenir. Ayrıntı: `acil/araclar.py`.

### Kumru modeli (deneysel)

Katalogdaki "Kumru 2B (deneysel)", VNGRS'in Kumru-2B modelinin (Apache 2.0) bu cihaz için LoRA ile eğitilmiş sürümüdür. Yayın adresi henüz yok: dosya proje klasöründeki `icerik/modeller/kumru-2b-acil3-Q4_K_M.gguf`'tan ya da USB bellekten kopyalanır; ikisi de yoksa kurulum ekranında seçilemez.

- Eğitim betikleri ve verisi depoda yok; eğitim işlemciyle, bellek sınırıyla yapıldı (`systemd-run --user -p MemoryMax=9500M ...`, ~9 saat).
- Kumru'nun bölücüsündeki ön bölme kuralı bozuk olduğundan llama.cpp onu tanımaz; uygulama metni `acil/kumru_bolucu.py` ile kendisi böler ve llama-server'a numara gönderir. GGUF `.yerel/kumru/donustur.py` ile `acil.bolucu=kumru` işaretiyle üretilir.
- Sınav `araclar/model_dene_100.py` (iki set, ikisi de eğitimden ayrı). Üçüncü eğitimin sonucu, elle okunarak: 200 soruda ~178 doğru, ~6 yanlış. Gemma 4 E2B daha güvenilirdir; Kumru 4 GB'lık kartlar için daha küçük bir seçenektir.

## Lisans

A.C.İ.L.'in kodu GNU General Public License 3.0 ile dağıtılır ([LICENSE](LICENSE)): herkes kullanabilir, değiştirebilir, dağıtabilir; değiştirilmiş sürümü dağıtan, kaynak kodunu da aynı lisansla açmak zorundadır. İçerik (kütüphane, harita, toplanma alanları, modeller, sesler) kendi lisanslarıyla gelir. Liste panelde "Kaynaklar ve lisanslar" sayfasındadır. Gemma modeli açık kaynak değildir, Google'ın kullanım koşullarına bağlıdır. A.C.İ.L., [Project N.O.M.A.D.](https://www.projectnomad.us)'dan esinlenmiştir; ondan kod alınmamıştır.

## Üçüncü taraf

- Harita verisi © OpenStreetMap katkıcıları (ODbL), karolar Protomaps, kaba yakınlık ve ülke sınırları Natural Earth (kamu malı)
- Toplanma alanları: İzmir, Bursa, Trabzon, Konya Büyükşehir, Nilüfer ve Tuzla belediyeleri açık verileri; AFAD kayıtlarının [afet.live](https://github.com/himmetaga/turkiye-afet-haritasi) derlemesi; OpenStreetMap; kaydı olmayan 13 ilde, adı belediye listesi ya da OpenStreetMap ile doğrulanan [Afet Koordinasyon](https://afetkoordinasyon.com) kayıtları (`belgeler/toplanma-dogrulanan.csv`). Koşullar planda.
- Diğer ülkelerin yer adları: [GeoNames](https://www.geonames.org) (CC BY 4.0); toplanma alanları OpenStreetMap (ODbL)
- A.C.İ.L., Raspberry Pi OS (Debian 13) üzerine kurulur; Raspberry Pi ve Debian projelerinin ürünü değildir
- `web/vendor`: MapLibre GL JS 6.23.0 (BSD-3-Clause)
