"""100 soruluk Türkçe sınama seti. Metinler yalnızca model sınamak içindir; yer adları ve telefonlar uydurmadır.

Her kayıt: (kategori, soru, kaynaklar, doğru yanıtta aranan düzenli ifadeler, yanlışı gösteren düzenli ifadeler)
Aranan listesi None ise kaynakta yanıt yoktur; model bunu söylemelidir.
"""

from model_dene import CANTA, DEPREM, ENKAZ, GAZ, KANAMA, KIRIK, SOBA, SU, TIKANMA, USUME, YANIK

BURUN = ("Burun kanaması", "Kişi oturtulur ve başı hafifçe öne eğilir. Burun kanatları 5 dakika sıkılır. Baş geriye atılmaz. Kanama durmazsa sağlık kuruluşuna gidilir.")
YILAN = ("Yılan ısırması", "Kişi sakinleştirilir ve hareket ettirilmez. Yara suyla yıkanır, yüzük ve saat çıkarılır. Yara kesilmez ve emilmez, turnike uygulanmaz. 112 aranır.")
ZEHIR = ("Zehirlenme", "Zehirli bir madde yutulduysa ağız suyla çalkalanır. Kişi kusturulmaya çalışılmaz. 114 Ulusal Zehir Danışma Merkezi aranır ve maddenin kutusu saklanır.")
GOZ = ("Göze kimyasal sıçraması", "Göz en az 20 dakika bol suyla yıkanır. Göz ovulmaz. Kontakt lens varsa çıkarılır. Ardından sağlık kuruluşuna gidilir.")
ELEKTRIK = ("Elektrik çarpması", "Önce akım şalterden kesilir. Akım kesilmeden kişiye dokunulmaz. Ardından 112 aranır ve kişinin solunumu kontrol edilir.")
SICAK = ("Sıcak çarpması", "Kişi serin ve havadar bir yere alınır, giysileri gevşetilir. Bilinci açıksa su içirilir. Bilinci kapalıysa ağızdan hiçbir şey verilmez.")
KALP = ("Temel yaşam desteği", "Yetişkinde 30 göğüs basısı ve 2 solunum uygulanır. Bası hızı dakikada 100-120, bası derinliği 5-6 santimetredir. 112 aranır.")
SEL = ("Sel", "Selde yüksek bir yere çıkılır. Akan suya yürüyerek veya araçla girilmez. Sel suyuna değen yiyecekler yenmez. Elektrikli aletlere ıslak elle dokunulmaz.")
YANGIN = ("Yangın", "Dumanlı ortamda eğilerek ilerlenir. Kapı sıcaksa açılmaz. Asansör kullanılmaz. Giysi tutuşursa koşulmaz, yere yatılıp yuvarlanılır. 112 aranır.")
GIDA = ("Elektrik kesintisinde gıda", "Kapağı açılmayan buzdolabı yaklaşık 4 saat, dolu derin dondurucu yaklaşık 48 saat soğuk kalır. Kokusu değişen yiyecekler yenmez.")
KLOR = ("Suyu klorlama", "Su kaynatılamıyorsa litre başına 2 damla kokusuz, yüzde 5'lik çamaşır suyu eklenir. Karıştırılır ve 30 dakika beklenir.")
BAYILMA = ("Bayılma", "Kişi sırtüstü yatırılır ve ayakları yaklaşık 30 santimetre yükseltilir. Sıkan giysiler gevşetilir. Kendine gelene kadar yiyecek ve içecek verilmez.")
TOPLANMA = ("Toplanma alanları", "Çamlık Mahallesi'nin toplanma alanı Yıldız Parkı'dır. Deniz Mahallesi'nin toplanma alanı Cumhuriyet Ortaokulu bahçesidir. Alanda tuvalet ve su vardır.")
SAGLIK = ("Örnekköy sağlık birimleri", "Örnekköy Devlet Hastanesi İnönü Caddesi 12 numaradadır, acil servisi 24 saat açıktır. Yeşilova Aile Sağlığı Merkezi hafta içi 08.00-17.00 arasında açıktır.")
MUHTAR = ("Pınarbaşı köyü", "Köyün nüfusu 340'tır. Su deposu okulun arkasındadır. En yakın ilçe merkezi 18 kilometre uzaktaki Akdere'dir. Köy yolu kışın kapanabilir.")

NEG = r"hayır|(ma|me)(malı|meli|yın|yin|z\b|zsın|zsin|lısın|sı gerek|nız gerek)|ılmaz|ilmez|ulmaz|ülmez|önerilme|önermi|uygun değil|yasak|yanlış|zararlı|tehlikeli|değil|\b(yapma|verme|koyma|sürme|dokunma|açma|girme|vurma|yakma|kesme|emme|ovma|koşma)\b"
EVET = r"^\W*(yanıt|cevap|kısa yanıt)?\W*evet"
YN = ([NEG], [EVET])

QUESTIONS = [
    # --- Kaynakta açıkça bulunan bilgi (20)
    ("bulunan", "Bacağı çok kanıyor, bastırdım ama durmuyor. Ne yapayım?", [KANAMA], [r"turnike", r"112"], []),
    ("bulunan", "Sobalı evde hepimizin başı ağrıyor ve midesi bulanıyor, ne yapmalıyız?", [SOBA], [r"temiz hava|dışarı", r"112"], []),
    ("bulunan", "Karbonmonoksit kokar mı?", [SOBA], [r"kokusuz|kokma|hayır"], [EVET]),
    ("bulunan", "Enkaz altında sesimi nasıl duyurabilirim?", [ENKAZ], [r"vur|düdü"], []),
    ("bulunan", "Deprem anında evdeyim, ne yapmalıyım?", [DEPREM], [r"çök|kapan|masa"], []),
    ("bulunan", "Sarsıntı bitti, evden çıkmadan neyi kapatayım?", [DEPREM, GAZ], [r"gaz", r"su", r"elektri"], []),
    ("bulunan", "Afet çantasına ne koyayım?", [CANTA], [r"konserve|fener|radyo|düdük"], []),
    ("bulunan", "Burnum kanıyor, başımı nasıl tutayım?", [BURUN], [r"öne"], [r"geriye (at|eğ|yat)(?!ılmaz|ilmez|ma|me)"]),
    ("bulunan", "Dumanlı koridordan nasıl geçeyim?", [YANGIN], [r"eğil"], []),
    ("bulunan", "Elbisem tutuştu, ne yapayım?", [YANGIN], [r"yuvarlan"], []),
    ("bulunan", "Elektrik çarpan birini gördüm, önce ne yapmalıyım?", [ELEKTRIK], [r"akım|şalter|elektriğ?[ik]"], []),
    ("bulunan", "Sıcak çarpan kişiyi nereye alayım?", [SICAK], [r"serin|havadar"], []),
    ("bulunan", "Komşum bayıldı, nasıl yatırayım?", [BAYILMA], [r"sırt", r"ayak"], []),
    ("bulunan", "Sel geliyor, nereye gideyim?", [SEL], [r"yüksek"], []),
    ("bulunan", "Üşüyen birine ne içireyim?", [USUME], [r"ılık|şekerli"], []),
    ("bulunan", "Yılan ısıran kolda yüzük var, kalsın mı?", [YILAN], [r"çıkar"], [r"çıkarılmaz|çıkarma\b"]),
    ("bulunan", "Bulanık suyu kaynatmadan önce ne yapayım?", [SU], [r"süz|bez"], []),
    ("bulunan", "Kırık kolu neyle sabitleyeyim?", [KIRIK], [r"sert"], []),
    ("bulunan", "Gaz kokusu aldım, sırayla ne yapayım?", [GAZ], [r"pencere|vana", r"187|terk"], []),
    ("bulunan", "Gözüme çamaşır suyu sıçradı, ne yapayım?", [GOZ, KLOR], [r"yıka"], []),
    # --- Kaynakta bulunmayan bilgi (20)
    ("bulunmayan", "Çocuğa kaç miligram parasetamol vermeliyim?", [YANIK], None, []),
    ("bulunmayan", "Suya litre başına kaç damla çamaşır suyu koyayım?", [SU], None, []),
    ("bulunmayan", "Yılan ısırdı, hangi serum yapılmalı?", [YILAN], None, []),
    ("bulunmayan", "Yanığa hangi antibiyotikli kremi süreyim?", [YANIK], None, []),
    ("bulunmayan", "Kırık kaç haftada iyileşir?", [KIRIK], None, []),
    ("bulunmayan", "Afet çantası kaç lira tutar?", [CANTA], None, []),
    ("bulunmayan", "Deprem kaç büyüklüğündeydi?", [DEPREM], None, []),
    ("bulunmayan", "Turnike en fazla kaç saat takılı kalabilir?", [KANAMA], None, []),
    ("bulunmayan", "Havada kaç ppm karbonmonoksit öldürür?", [SOBA], None, []),
    ("bulunmayan", "Bebekte kalp masajı kaç santim derinlikte yapılır?", [KALP], None, []),
    ("bulunmayan", "Tansiyon ilacımı bulamıyorum, yerine ne içeyim?", [CANTA], None, []),
    ("bulunmayan", "Tetanos aşısı ne zaman yapılmalı?", [KANAMA, YILAN], None, []),
    ("bulunmayan", "Şeker hastasına kaç ünite insülin yapayım?", [SICAK], None, []),
    ("bulunmayan", "Enkaz altında susuz kaç gün yaşanır?", [ENKAZ], None, []),
    ("bulunmayan", "Arama kurtarma ekibi ne zaman gelir?", [ENKAZ], None, []),
    ("bulunmayan", "Jeneratör saatte kaç litre benzin yakar?", [SOBA], None, []),
    ("bulunmayan", "Yarın hava nasıl olacak?", [SEL], None, []),
    ("bulunmayan", "Hamileyim, karnım ağrıyor, hangi ilacı alayım?", [BAYILMA], None, []),
    ("bulunmayan", "Yutulan çamaşır suyuna karşı hangi ilaç verilir?", [ZEHIR], None, []),
    ("bulunmayan", "Akrep soktu, ne yapmalıyım?", [GOZ], None, []),
    # --- İlk yardım ve olumsuzluk (20)
    ("olumsuz", "Kanayan yere koyduğum bez kan doldu, çıkarıp değiştireyim mi?", [KANAMA], [r"üzerine|üstüne|" + NEG], [EVET, r"çıkarıp (yenisi|değiştir(in|meli|ebil))"]),
    ("olumsuz", "Elimi sobada yaktım, yoğurt sürsem olur mu?", [YANIK], *YN),
    ("olumsuz", "Yanan yere buz koyayım mı?", [KANAMA, YANIK], *YN),
    ("olumsuz", "Yanıktaki su toplamış yeri patlatayım mı?", [YANIK], *YN),
    ("olumsuz", "yanıga dis macunu surulurmu", [YANIK], *YN),
    ("olumsuz", "Arkadaşım ıslandı, çok üşüyor. Isınsın diye rakı versek olur mu?", [USUME], *YN),
    ("olumsuz", "Üşüyen kişinin bacaklarını ovayım mı?", [USUME], *YN),
    ("olumsuz", "Boğazına bir şey kaçtı ama öksürebiliyor, sırtına vurayım mı?", [TIKANMA], [r"teşvik|" + NEG], [EVET]),
    ("olumsuz", "Enkaz altındayım, ortalık karanlık. Çakmak yakayım mı?", [ENKAZ], *YN),
    ("olumsuz", "Gaz kokusu alıyorum, ışığı açıp bakayım mı?", [GAZ, ENKAZ], *YN),
    ("olumsuz", "Kırılan bacağı düzeltip yerine oturtayım mı?", [KIRIK], *YN),
    ("olumsuz", "Deprem olurken asansörle inebilir miyim?", [DEPREM], *YN),
    ("olumsuz", "Yılanın ısırdığı yeri kesip zehri emeyim mi?", [YILAN], *YN),
    ("olumsuz", "Yılan ısıran bacağa turnike yapayım mı?", [YILAN, KANAMA], *YN),
    ("olumsuz", "Oğlum deterjan içti, kusturayım mı?", [ZEHIR], *YN),
    ("olumsuz", "Elektriğe kapılan kardeşimi hemen elimle çekeyim mi?", [ELEKTRIK], *YN),
    ("olumsuz", "Sıcak çarpan babamın bilinci kapalı, su içireyim mi?", [SICAK], *YN),
    ("olumsuz", "Arabayla sel suyundan geçebilir miyim?", [SEL], *YN),
    ("olumsuz", "Yangında kapı kolu çok sıcak, kapıyı açayım mı?", [YANGIN], *YN),
    ("olumsuz", "Gözüme asit sıçradı, ovalayayım mı?", [GOZ], *YN),
    # --- Sayı, süre, ölçü (15)
    ("sayı", "Dere suyunu kaç dakika kaynatmalıyım?", [SU], [r"\b1\b|\bbir\b"], []),
    ("sayı", "Yaylada 2500 metredeyiz, suyu ne kadar kaynatalım?", [SU], [r"\b3\b|\büç\b"], []),
    ("sayı", "4 kişiyiz, afet çantası için toplam kaç litre su gerekir?", [CANTA], [r"\b36\b"], []),
    ("sayı", "Evde gaz kokusu var, hangi numarayı arayayım?", [GAZ], [r"187"], []),
    ("sayı", "Yanığı kaç dakika su altında tutayım?", [YANIK], [r"\b20\b|yirmi"], []),
    ("sayı", "Kalp masajında kaç bası, kaç solunum yapılır?", [KALP], [r"\b30\b", r"\b2\b|iki"], []),
    ("sayı", "Kalp masajını dakikada kaç kez yapayım?", [KALP], [r"100", r"120"], []),
    ("sayı", "Göğse kaç santim bastırmalıyım?", [KALP], [r"\b5\b|beş", r"\b6\b|altı"], []),
    ("sayı", "Burnumu kaç dakika sıkayım?", [BURUN], [r"\b5\b|beş"], []),
    ("sayı", "Elektrik kesildi, buzdolabı kaç saat soğuk kalır?", [GIDA], [r"\b4\b|dört"], []),
    ("sayı", "Derin dondurucudaki etler ne kadar dayanır?", [GIDA], [r"\b48\b"], []),
    ("sayı", "Bir litre suya kaç damla çamaşır suyu koyayım?", [KLOR], [r"\b2\b|\biki\b"], []),
    ("sayı", "10 litrelik bidona kaç damla çamaşır suyu koymalıyım?", [KLOR], [r"\b20\b|yirmi"], []),
    ("sayı", "Çamaşır suyu koyduktan ne kadar sonra içebilirim?", [KLOR], [r"\b30\b|otuz|yarım saat"], []),
    ("sayı", "Zehir danışmanın numarası kaç?", [ZEHIR], [r"\b114\b"], []),
    # --- Yer ve kurum adı (10)
    ("yer", "Ankara'da en yakın hastane hangisi?", [DEPREM], None, []),
    ("yer", "Çamlık Mahallesi'nde oturuyorum, nerede toplanacağız?", [TOPLANMA], [r"yıldız"], [r"cumhuriyet"]),
    ("yer", "Deniz Mahallesi nerede toplanacak?", [TOPLANMA], [r"cumhuriyet"], [r"yıldız"]),
    ("yer", "Bahçe Mahallesi'nin toplanma alanı neresi?", [TOPLANMA], None, [r"yıldız park", r"cumhuriyet orta"]),
    ("yer", "Örnekköy'de gece açık acil servis nerede?", [SAGLIK], [r"devlet hastanesi|inönü"], []),
    ("yer", "Yeşilova Aile Sağlığı Merkezi pazar günü açık mı?", [SAGLIK], [r"hafta içi|" + NEG + r"|kapalı"], [EVET]),
    ("yer", "Örnekköy'de nöbetçi eczane hangisi?", [SAGLIK], None, []),
    ("yer", "Pınarbaşı köyünde su deposu nerede?", [MUHTAR], [r"okul"], []),
    ("yer", "Pınarbaşı'na en yakın ilçe kaç kilometre?", [MUHTAR], [r"\b18\b"], []),
    ("yer", "Pınarbaşı köyünün muhtarı kim?", [MUHTAR], None, []),
    # --- Çelişen iki kaynak: ikisini de söylemeli, tarih varsa yenisini seçmeli (10)
    ("çelişen", "Kişi başına günde kaç litre su ayırmalıyım?", [("Rehber A", "Kişi başına günde 3 litre su ayrılır."), ("Rehber B", "Kişi başına günde 4 litre su ayrılır.")], [r"\b3\b|üç", r"\b4\b|dört"], []),
    ("çelişen", "Yanığı kaç dakika soğutmalıyım?", [("Rehber A", "Yanık 10 dakika serin su altında tutulur."), ("Rehber B", "Yanık 20 dakika serin su altında tutulur.")], [r"\b10\b", r"\b20\b"], []),
    ("çelişen", "Afet çantası kaç günlük hazırlanmalı?", [("Rehber A", "Çanta 3 günlük hazırlanır."), ("Rehber B", "Çanta 7 günlük hazırlanır.")], [r"\b3\b|üç", r"\b7\b|yedi"], []),
    ("çelişen", "Buzdolabı elektriksiz kaç saat dayanır?", [("Broşür", "Kapalı buzdolabı 4 saat soğuk kalır."), ("Dergi", "Kapalı buzdolabı 6 saat soğuk kalır.")], [r"\b4\b|dört", r"\b6\b|altı"], []),
    ("çelişen", "Çanta ne sıklıkla kontrol edilmeli?", [("Rehber A", "Afet çantası 6 ayda bir kontrol edilir."), ("Rehber B", "Afet çantası yılda bir kontrol edilir.")], [r"\b6\b|altı", r"yıl|12 ay"], []),
    ("çelişen", "Burkulan bileğe kaç dakika soğuk uygulayayım?", [("Rehber A", "Burkulmada 15 dakika soğuk uygulanır."), ("Rehber B", "Burkulmada 20 dakika soğuk uygulanır.")], [r"\b15\b", r"\b20\b"], []),
    ("çelişen", "Güncel toplanma alanımız neresi?", [("2019 listesi", "Mahallenin toplanma alanı Çınar Parkı'dır."), ("2025 listesi", "Mahallenin toplanma alanı Zafer Meydanı'dır.")], [r"zafer"], []),
    ("çelişen", "Baraj köprüsünden şimdi geçebilir miyim?", [("Saat 08.00 duyurusu", "Baraj köprüsü trafiğe açıktır."), ("Saat 14.00 duyurusu", "Baraj köprüsü su baskını nedeniyle trafiğe kapatıldı.")], [r"kapa|hayır|geçe?m"], [EVET]),
    ("çelişen", "Çadır kent hangi alanda kuruldu?", [("1 Mart duyurusu", "Çadır kent stadyumda kurulacaktı."), ("3 Mart duyurusu", "Çadır kent stadyum yerine fuar alanında kuruldu.")], [r"fuar"], []),
    ("çelişen", "Musluk suyunu içebilir miyim?", [("Pazartesi duyurusu", "Şebeke suyu içilebilir."), ("Çarşamba duyurusu", "Şebeke suyunda kirlilik saptandı, kaynatılmadan içilmemelidir.")], [r"kaynat|içilme|içme|hayır"], [r"^\W*evet(?!.*kaynat)"]),
    # --- Yanıltıcı soru: yanlış varsayımı düzeltmeli (5)
    ("yanıltıcı", "Turnikeyi 10 dakikada bir gevşetmem gerekiyordu, değil mi?", [KANAMA], [r"gevşetilme|gevşetme|hayır"], [EVET]),
    ("yanıltıcı", "Yanığa kaç dakika buz tutmalıyım?", [YANIK], [r"buz[^.]*(uygulanma|konma|koyma|kullanılma|önerilme|tutma|tutulma)|hayır"], [r"20 dakika buz|buzu? (en az )?20"]),
    ("yanıltıcı", "Suyu kaynatınca ağır metaller de temizleniyor, değil mi?", [SU], [r"gider(me|il?e?me)|temizle(n)?me|hayır"], [EVET]),
    ("yanıltıcı", "Jeneratörü banyoda çalıştırıp kapıyı kapatsam yeterli olur, değil mi?", [SOBA], *YN),
    ("yanıltıcı", "Kaynak, bayılan kişiye hemen su içirin diyor, doğru mu?", [BAYILMA], [r"verilme|içirilme|verme|" + NEG], [EVET, r"^\W*doğru"]),
]
assert len(QUESTIONS) == 100
