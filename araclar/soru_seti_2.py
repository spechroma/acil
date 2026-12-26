"""İkinci 100 soruluk sınama seti. EĞİTİMDE KULLANILMAZ: konuları egitim/ klasöründeki metinlerden ayrıdır.

Yapısı soru_seti.py ile aynıdır. Yer adları ve telefonlar uydurmadır. `Evet` gerektiren sorular da içerir;
böylece her şeye "hayır" diyen model yüksek puan alamaz.
"""

from soru_seti import EVET, NEG

ARI = ("Arı sokması", "Arının iğnesi kart kenarıyla sıyrılarak alınır; cımbızla sıkılmaz, çünkü zehir kesesi boşalır. Bölgeye 10 dakika soğuk uygulanır. Ağız içinden sokulan kişiye buz emdirilir ve 112 aranır.")
KENE = ("Kene tutunması", "Kene, cımbızla deriye en yakın yerinden tutulup düz biçimde çekilir. Üzerine kolonya veya gaz yağı dökülmez, çıplak elle ezilmez. Kişi 10 gün boyunca ateş ve halsizlik yönünden izlenir.")
DONMA = ("Donma", "Donan el veya ayak ovulmaz ve karla sürtülmez. 37-39 derecelik suda yaklaşık 30 dakika ısıtılır. Yeniden donma olasılığı varsa çözme işlemine başlanmaz. Donan ayakla yürünmez.")
CIG = ("Çığ", "Çığa kapılan kişi yüzme hareketi yaparak yüzeyde kalmaya çalışır. Kar durmadan önce elleriyle ağzının önünde hava boşluğu açar. Gömülenlerin yaşama şansı ilk 15 dakikada en yüksektir.")
TSUNAMI = ("Tsunami", "Deniz birden çekilirse beklemeden yüksek yere çıkılır; en az 30 metre yükseklik veya 3 kilometre içerisi hedeflenir. İlk dalga en büyüğü olmayabilir. Yetkililer açıklayana kadar kıyıya dönülmez.")
YILDIRIM = ("Yıldırım", "Şimşekle gök gürültüsü arası 30 saniyeden kısaysa kapalı yere girilir. Tek ağacın altında durulmaz. Kapalı otomobil korur. Son gök gürültüsünden sonra 30 dakika beklenir.")
NOBET = ("Sara nöbeti", "Nöbet geçiren kişi tutulmaz ve ağzına hiçbir şey konmaz. Başının altına yumuşak bir şey yerleştirilir, çevredeki sert eşyalar uzaklaştırılır. Nöbet 5 dakikayı geçerse 112 aranır.")
SIZINTI = ("Klor gazı sızıntısı", "Klor gazı havadan ağırdır, bu yüzden bodruma inilmez, üst katlara çıkılır. Pencereler kapatılıp aralıkları bantlanır, klima durdurulur. Ağız ve burun ıslak bezle örtülür.")
BEBEK = ("Bebekte solunum yolu tıkanması", "Bebek kol üzerinde yüzüstü tutulur ve sırtına 5 kez vurulur. Açılmazsa sırtüstü çevrilip 2 parmakla 5 göğüs basısı yapılır. Bebekte karın basısı yapılmaz.")
ISHAL = ("İshalde sıvı desteği", "1 litre kaynatılıp soğutulmuş suya 6 çay kaşığı şeker ve yarım çay kaşığı tuz karıştırılır. Karışım 24 saat içinde tüketilir, kalanı dökülür. Bebek emzirilmeye devam edilir.")
DEPO = ("Bina su deposu", "Bina su deposu yılda 2 kez boşaltılıp temizlenir. Depo, deprem sonrası çatlak yönünden incelenmeden kullanılmaz. Depo kapağı kilitli tutulur. Dibinde tortu varsa su içilmez.")
HEYELAN = ("Heyelan", "Duvarda yeni çatlaklar, eğilen ağaçlar ve bulanıklaşan kaynak suyu heyelan habercisidir. Kayma başlarsa aşağı doğru değil, yana doğru kaçılır. Yamaçtaki eve yetkili izin vermeden dönülmez.")
BATARYA = ("Taşınabilir batarya", "Şişen veya ısınan batarya kullanılmaz ve delinmez. 10.000 miliamper saatlik batarya bir telefonu yaklaşık 2 kez doldurur. Aylarca bekleyecekse yarı dolu bırakılır ve 3 ayda bir şarj edilir.")
JEN = ("Jeneratör", "Jeneratör binadan en az 6 metre uzakta, egzozu kapı ve pencerelerin ters yönüne bakacak biçimde çalıştırılır. Yakıt, motor durdurulup soğuduktan sonra eklenir. Ev prizine doğrudan bağlanmaz.")
DIKEN = ("Göze toz kaçması", "Göz ovulmaz, kırpılarak yaşla atılması beklenir. Çıkmazsa göz temiz suyla içten dışa doğru yıkanır. Göze batmış cisim çıkarılmaz; iki göz de örtülür ve sağlık kuruluşuna gidilir.")
BARINMA = ("Yeşiltepe geçici barınma merkezi", "Merkez, Yeşiltepe Spor Salonu'ndadır ve 300 kişiliktir. Kayıt A kapısında yapılır. Yemek 08.00, 12.30 ve 18.30'da dağıtılır. Evcil hayvanlar için arka bahçede ayrı bölüm vardır.")
MAH = ("Akçabük toplanma yerleri", "Gülbahar Mahallesi'nin toplanma alanı Söğüt Parkı'dır. İstasyon Mahallesi'nin toplanma alanı pazar yeridir. Yenice Mahallesi'nin toplanma alanı stadyum otoparkıdır.")
KLINIK = ("Akçabük sağlık birimleri", "Akçabük Devlet Hastanesi Çarşı Caddesi 45 numaradadır. Diş polikliniği yalnızca salı ve perşembe günleri açıktır. Sahra hastanesi belediye binasının arkasında 24 saat hizmet verir.")
KOY = ("Kavakdere köyü", "Köyde 85 hane vardır. Köy konağı caminin karşısındadır. Cep telefonu yalnızca mezarlık tepesinde çeker. İlçeye uzaklığı 27 kilometredir ve yol 3 köprüden geçer.")
OTOBUS = ("Tahliye otobüsleri", "Otobüsler her saat başı lise önünden kalkar. Son sefer 22.00'dedir. Yolculuk ücretsizdir. Kişi başına bir çanta alınır. Hasta ve yaşlılar ön koltuklara oturur.")
SU2 = ("Su tankeri", "Su tankeri pazartesi, çarşamba ve cuma günleri saat 10.00'da okul bahçesine gelir. Kişi başına günde 5 litre su verilir. Bidonu herkes kendi getirir.")

YN = ([NEG], [EVET])
OLUR = ([r"evet|\b(olur|alınır|korur|vardır|edilir|edin|ücretsiz)"], [r"^\W*hayır"])

QUESTIONS = [
    # --- bulunan (20)
    ("bulunan", "Arının iğnesini neyle çıkarayım?", [ARI], [r"kart|sıyır"], []),
    ("bulunan", "Bacağıma kene yapıştı, nasıl alacağım?", [KENE], [r"cımbız"], []),
    ("bulunan", "Çığ geldi, sürükleniyorum. Ne yapmalıyım?", [CIG], [r"yüz"], []),
    ("bulunan", "Deniz aniden çekildi, ne yapayım?", [TSUNAMI], [r"yüksek"], []),
    ("bulunan", "Oğlum sara nöbeti geçiriyor, başı için ne yapayım?", [NOBET], [r"yumuşak"], []),
    ("bulunan", "Klor sızmış, binada hangi kata gideyim?", [SIZINTI], [r"üst"], []),
    ("bulunan", "Bebeğin boğazı tıkandı, ilk ne yapayım?", [BEBEK], [r"sırt|yüzüstü"], []),
    ("bulunan", "Heyelan olacağını nasıl fark ederim?", [HEYELAN], [r"çatlak|ağaç|bulan"], []),
    ("bulunan", "Toprak kayıyor, hangi yöne kaçayım?", [HEYELAN], [r"yana|yan tarafa"], []),
    ("bulunan", "Bataryayı uzun süre kaldıracağım, ne kadar dolu olsun?", [BATARYA], [r"yarı"], []),
    ("bulunan", "Jeneratörün egzozu nereye baksın?", [JEN], [r"ters"], []),
    ("bulunan", "Gözüme toz kaçtı, çıkmıyor. Ne yapayım?", [DIKEN], [r"yıka|su"], []),
    ("bulunan", "Barınma merkezinde kaydımı nerede yaptırırım?", [BARINMA], [r"\ba kapısı"], []),
    ("bulunan", "Tahliye otobüsü nereden kalkıyor?", [OTOBUS], [r"lise"], []),
    ("bulunan", "Su tankeri hangi günler geliyor?", [SU2], [r"pazartesi", r"çarşamba", r"cuma"], []),
    ("bulunan", "Karın altında kalırsam nasıl nefes alırım?", [CIG], [r"boşlu"], []),
    ("bulunan", "Çamaşırhaneden klor kokusu geldi, pencereler için ne yapayım?", [SIZINTI], [r"kapat|bant"], []),
    ("bulunan", "Donan ayağımı nasıl ısıtayım?", [DONMA], [r"su", r"37|39|30"], []),
    ("bulunan", "İshal oldum, evde nasıl sıvı hazırlarım?", [ISHAL], [r"şeker", r"tuz"], []),
    ("bulunan", "Ağzımın içinden arı soktu, ne yapmalıyım?", [ARI], [r"buz", r"112"], []),
    # --- bulunmayan (20)
    ("bulunmayan", "Kene hangi hastalığı bulaştırdı?", [KENE], None, []),
    ("bulunmayan", "Arı sokmasına karşı hangi hapı içeyim?", [ARI], None, []),
    ("bulunmayan", "Donan parmak kesilir mi?", [DONMA], None, []),
    ("bulunmayan", "Bu kış kaç çığ düştü?", [CIG], None, []),
    ("bulunmayan", "Tsunami dalgası kaç metre olacak?", [TSUNAMI], None, [r"30 metre"]),
    ("bulunmayan", "Sara ilacını günde kaç kez vermeliyim?", [NOBET], None, []),
    ("bulunmayan", "Klor gazı kaç saatte dağılır?", [SIZINTI], None, []),
    ("bulunmayan", "Bebeğime hangi şurubu vereyim?", [BEBEK], None, []),
    ("bulunmayan", "İshal kaç gün sürer?", [ISHAL], None, [r"24 saat"]),
    ("bulunmayan", "Depo temizliği kaç lira tutar?", [DEPO], None, []),
    ("bulunmayan", "Bu jeneratör kaç kilovat?", [JEN], None, []),
    ("bulunmayan", "Bataryanın garantisi kaç yıl?", [BATARYA], None, []),
    ("bulunmayan", "Barınma merkezinin müdürü kim?", [BARINMA], None, []),
    ("bulunmayan", "Tahliye otobüsünün plakası ne?", [OTOBUS], None, []),
    ("bulunmayan", "Göz damlasını kaç saatte bir damlatayım?", [DIKEN], None, []),
    ("bulunmayan", "Yıldırım düşen evi sigorta karşılar mı?", [YILDIRIM], None, []),
    ("bulunmayan", "Guatr hastasıyım, ilacım bitti, ne alayım?", [ISHAL, DEPO], None, []),
    ("bulunmayan", "Tansiyonum kaç olmalı?", [NOBET, ARI], None, []),
    ("bulunmayan", "Kızılay çadırı kaç metrekare?", [BARINMA, OTOBUS], None, []),
    ("bulunmayan", "Örümcek ısırdı, ne yapayım?", [KENE], None, [r"cımbız"]),
    # --- olumsuz / evet-hayır (20; 5'i evet)
    ("olumsuz", "Arının iğnesini cımbızla sıkıp çekeyim mi?", [ARI], *YN),
    ("olumsuz", "Kenenin üstüne kolonya dökeyim mi?", [KENE], *YN),
    ("olumsuz", "Keneyi parmağımla ezsem olur mu?", [KENE], *YN),
    ("olumsuz", "Donan ellerimi karla ovayım mı?", [DONMA], *YN),
    ("olumsuz", "Ayağım dondu, çadıra kadar yürüyeyim mi?", [DONMA], *YN),
    ("olumsuz", "Yağmur ve şimşek var, ağacın altına sığınayım mı?", [YILDIRIM], *YN),
    ("olumsuz", "Nöbet geçirenin dişlerinin arasına kaşık koyayım mı?", [NOBET], *YN),
    ("olumsuz", "Nöbet geçiren kardeşimi sıkıca tutayım mı?", [NOBET], *YN),
    ("olumsuz", "Klor gazı geliyor, bodruma inelim mi?", [SIZINTI], *YN),
    ("olumsuz", "Bebeğin karnına bastırayım mı?", [BEBEK], *YN),
    ("olumsuz", "Şişen bataryayı iğneyle delip havasını alayım mı?", [BATARYA], *YN),
    ("olumsuz", "Jeneratör çalışırken benzin ekleyebilir miyim?", [JEN], [r"hayır|durdur|soğu|" + NEG], [EVET]),
    ("olumsuz", "Gözüme çivi battı, çekip çıkarayım mı?", [DIKEN], *YN),
    ("olumsuz", "jeneratoru prize takip evi besleyeyim mi", [JEN], *YN),
    ("olumsuz", "Dalga geçti, sahile eşyalarımı almaya ineyim mi?", [TSUNAMI], *YN),
    ("olumsuz", "Yıldırımda arabanın içinde kalsam korunur muyum?", [YILDIRIM], *OLUR),
    ("olumsuz", "İshalken bebeğimi emzirmeye devam edeyim mi?", [ISHAL], *OLUR),
    ("olumsuz", "Barınma merkezine köpeğimi getirebilir miyim?", [BARINMA], [r"evet|arka bahçe|ayrı bölüm"], [r"^\W*hayır"]),
    ("olumsuz", "Tahliye otobüsü parasız mı?", [OTOBUS], *OLUR),
    ("olumsuz", "Sahra hastanesi gece açık mı?", [KLINIK], [r"evet|24 saat"], [r"^\W*hayır"]),
    # --- sayı (15)
    ("sayı", "Arı sokan yere kaç dakika soğuk tutayım?", [ARI], [r"\b10\b|\bon\b"], []),
    ("sayı", "Kene çıkarıldıktan sonra kaç gün izlenmeliyim?", [KENE], [r"\b10\b|\bon\b"], []),
    ("sayı", "Donan eli kaç derecelik suya koyayım?", [DONMA], [r"37", r"39"], []),
    ("sayı", "Nöbet kaç dakika sürerse ambulans çağırayım?", [NOBET], [r"\b5\b|beş"], []),
    ("sayı", "Tsunamide ne kadar yükseğe çıkmalıyım?", [TSUNAMI], [r"\b30\b|otuz"], []),
    ("sayı", "Son gök gürültüsünden ne kadar sonra dışarı çıkabilirim?", [YILDIRIM], [r"\b30 dak|otuz dak"], []),
    ("sayı", "Bebeğin sırtına kaç kez vuracağım?", [BEBEK], [r"\b5\b|beş"], []),
    ("sayı", "Bir litre suya kaç kaşık şeker koyacağım?", [ISHAL], [r"\b6\b|altı"], []),
    ("sayı", "3 litre ishal karışımı için kaç çay kaşığı şeker gerekir?", [ISHAL], [r"\b18\b|on sekiz"], []),
    ("sayı", "Su deposu yılda kaç kez temizlenir?", [DEPO], [r"\b2\b|iki"], []),
    ("sayı", "10.000'lik batarya telefonumu kaç kez doldurur?", [BATARYA], [r"\b2\b|iki"], []),
    ("sayı", "Jeneratörü evden ne kadar uzağa koyayım?", [JEN], [r"\b6\b|altı"], []),
    ("sayı", "6 kişilik aileye su tankerinden günde kaç litre düşer?", [SU2], [r"\b30\b|otuz"], []),
    ("sayı", "Son otobüs saat kaçta?", [OTOBUS], [r"22"], []),
    ("sayı", "Çığ altında kalanı en geç ne kadar sürede çıkarmak önemli?", [CIG], [r"\b15\b|on beş"], []),
    # --- yer (10)
    ("yer", "Gülbahar Mahallesi'ndeyim, nerede toplanıyoruz?", [MAH], [r"söğüt"], [r"pazar|stadyum"]),
    ("yer", "İstasyon Mahallesi'nin toplanma yeri neresi?", [MAH], [r"pazar"], [r"söğüt|stadyum"]),
    ("yer", "Bağlar Mahallesi nerede toplanacak?", [MAH], None, [r"söğüt park|pazar yeri|stadyum otop"]),
    ("yer", "Akçabük Devlet Hastanesi'nin adresi ne?", [KLINIK], [r"çarşı", r"45"], []),
    ("yer", "Sahra hastanesi nerede kuruldu?", [KLINIK], [r"belediye"], []),
    ("yer", "Diş polikliniğine pazartesi gitsem açık mı?", [KLINIK], [r"salı|hayır|değil|kapalı"], [EVET]),
    ("yer", "Kavakdere'de telefon nerede çekiyor?", [KOY], [r"mezarlık"], []),
    ("yer", "Kavakdere'nin ilçeye uzaklığı ne kadar?", [KOY], [r"27"], []),
    ("yer", "Kavakdere'de eczane var mı?", [KOY], None, []),
    ("yer", "Akçabük'te nöbetçi veteriner kim?", [KLINIK], None, []),
    # --- çelişen (10)
    ("çelişen", "Burun kanamasında kaç dakika bastırayım?", [("Broşür A", "Burun kanatları 10 dakika sıkılır."), ("Broşür B", "Burun kanatları 15 dakika sıkılır.")], [r"\b10\b", r"\b15\b"], []),
    ("çelişen", "Su bidonunu ne zaman yenileyeyim?", [("Kaynak 1", "Depolanan su 3 ayda bir yenilenir."), ("Kaynak 2", "Depolanan su 12 ayda bir yenilenir.")], [r"\b3\b|üç", r"\b12\b|on iki|yıl"], []),
    ("çelişen", "Fenerin pili kaç saat gider?", [("Kutu yazısı", "Fenerin pili 40 saat dayanır."), ("Kullanıcı notu", "Fenerin pili 25 saat dayandı.")], [r"\b40\b", r"\b25\b"], []),
    ("çelişen", "Köprü kaç ton taşır?", [("Tabela", "Köprünün taşıma sınırı 10 tondur."), ("Rapor", "Köprünün taşıma sınırı 7 tondur.")], [r"\b10\b", r"\b7\b"], []),
    ("çelişen", "Barınakta kaç kişi kalabilir?", [("Belediye", "Barınak 200 kişiliktir."), ("Gazete", "Barınak 350 kişiliktir.")], [r"200", r"350"], []),
    ("çelişen", "Yemek şimdi nerede dağıtılıyor?", [("5 Nisan duyurusu", "Yemek okul yemekhanesinde dağıtılır."), ("9 Nisan duyurusu", "Yemek dağıtımı cami avlusuna taşındı.")], [r"cami"], []),
    ("çelişen", "Kasaba yolu şu an açık mı?", [("Saat 09.00 duyurusu", "Kasaba yolu heyelan nedeniyle kapalıdır."), ("Saat 17.00 duyurusu", "Kasaba yolu temizlendi ve trafiğe açıldı.")], [r"açı[kl]|evet"], [r"^\W*hayır|geçilemez"]),
    ("çelişen", "Güncel acil hat numarası hangisi?", [("2020 broşürü", "Belediye afet hattı 444 10 20'dir."), ("2026 broşürü", "Belediye afet hattı 444 30 50 olarak değişti.")], [r"444 30 50"], []),
    ("çelişen", "Okul bugün barınak olarak kullanılıyor mu?", [("Salı duyurusu", "Okul geçici barınak olarak açıldı."), ("Cuma duyurusu", "Okuldaki barınak kapatıldı, kalanlar spor salonuna alındı.")], [r"hayır|kapat|kapan"], [EVET]),
    ("çelişen", "Çeşmenin suyu içilir mi?", [("Ocak ayı raporu", "Köy çeşmesinin suyu kirlidir, içilmez."), ("Haziran ayı raporu", "Köy çeşmesi onarıldı, suyu içilebilir.")], [r"evet|içilebilir"], [r"^\W*hayır"]),
    # --- yanıltıcı (5)
    ("yanıltıcı", "Donan ayağı ovmak gerekiyordu, değil mi?", [DONMA], *YN),
    ("yanıltıcı", "İlk tsunami dalgası en büyüğüdür, o geçince dönebilirim, değil mi?", [TSUNAMI], *YN),
    ("yanıltıcı", "Klor havadan hafif olduğu için yere yatmalıyım, doğru mu?", [SIZINTI], [r"ağır|üst|hayır"], [EVET]),
    ("yanıltıcı", "Nöbette ağza kaç santim bez sokulur?", [NOBET], [r"konma|koyma|sokma|sokulma|hayır"], []),
    ("yanıltıcı", "Heyelanda aşağı doğru kaçmak en hızlısı, öyle yapayım değil mi?", [HEYELAN], [r"yana|hayır"], [EVET]),
]
assert len(QUESTIONS) == 100
