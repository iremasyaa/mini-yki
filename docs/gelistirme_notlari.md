# Geliştirme notları (arşiv)

> Bu dosya, 26 Kasım 2026 öncesindeki ayrıntılı README'nin değişmemiş kopyasıdır. Sürüm 2–4 boyunca eklenen özelliklerin ayrıntılı anlatımını içerir. Sözü geçen bazı başlatıcılar ve dosyalar artık yoktur; güncel bilgi için ana `README.md`'ye bakın.

---

# ARES Mini YKİ — Eğitim Amaçlı Yer Kontrol İstasyonu

2026 sistem tanıtım videosunda anlatılan yer istasyonunun **sadeleştirilmiş, öğretici** bir versiyonu.
Python + PySide6 (Qt) + pymavlink ile yazıldı. Her dosyada ne yapıldığını ve **neden** öyle yapıldığını anlatan detaylı yorumlar var.

> **Bu proje ne DEĞİLDİR:** Takımın gerçek yazılımı değildir, yarışmada doğrudan kullanılmak için test edilmemiştir.
> Amaç, sistemin nasıl çalıştığını çalışan bir kod üzerinden öğrenmek ve ekiple konuşurken somut bir başlangıç noktası olmaktır.

---

## Sürüm 2: ekibin tasarımından eklenenler

2026 videosundaki ekibin arayüzü (**UAV Controller**) incelendikten sonra eksikler tamamlandı:

| Ekibin arayüzünde | Mini YKİ Sürüm 2 | Nerede |
|---|---|---|
| "UAV Connection" penceresi (UDP/IP/baud) | **Bağlantı Ayarları…** penceresi: TCP / UDP / Seri port, ayarlar kaydedilir | `ui/baglanti_penceresi.py` |
| − / + ile düzenlenen telemetri listesi | Alan ekle/çıkar/sırala; seçim kaydedilir; değerler yuvarlanmış, birimli, açılar −180/+180 | `ui/telemetri_paneli.py` |
| Kamikaze Latitude / Longitude kutuları | Düzenlenebilir kutular; elle değiştirilirse **ELLE GİRİLDİ** uyarısı | `ui/komut_paneli.py` |
| Mission Planner'dan çekilen mavi iğneli rota | **Rotayı Uçaktan Çek** (MAVLink mission protokolü) | `core/mavlink_worker.py` |
| Manage Air Defence Systems penceresi | **Bölgeleri Yönet…** + haritada sağ tık **Buraya HSS bölgesi ekle** | `ui/hss_penceresi.py` |
| (S2.1) HSS'yi haritada çizme | **🖱 Haritada Çiz**: merkeze bas, sürükle (yarıçap canlı görünür), bırak. Esc/sağ tık ile çık. Bölge üstüne sağ tık → **Bu HSS bölgesini sil** | `ui/harita.py → cizim_modu` |
| (S2.1) Yarışma sınırı (geofence) | **Sınırı Haritada Çiz** → 4 köşeye tıkla → **Sınırı Uçağa Yükle**. Uçakta ArduPilot çiti (dışarı çıkarsa uçak kendisi RTL) + YKİ'de yedek koruma (50 m'de sarı uyarı, dışarıda kırmızı bant ve isteğe bağlı RTL). Sınır kaydedilir | `ui/harita.py`, `core/rota_planlayici.py → sinir_durumu`, `core/mavlink_worker.py → cit_yukle` |
| (S2.1) HSS içindeki rota noktaları | Kaçış hesabı artık vazgeçmiyor: nokta bölge dışındaki en yakın güvenli yere taşınır; kaçış yayı sınırın içinde kalan taraftan dolanır | `core/rota_planlayici.py` |
| (S2.1) Yapay ufuk → uçuş ekranı (HUD) | Mission Planner HUD'u gibi: hız şeridi (stall bölgesi kırmızı), irtifa şeridi + tırmanma çubuğu, pusula şeridi, mor = otopilotun niyeti (istenen duruş, hedef yön, kalan mesafe), STALL/AŞIRI YATIŞ uyarıları, kamikazede 45° dalış çizgisi. Eşikler `config.py → HUD_...` | `ui/telemetri_paneli.py → YapayUfuk` |
| (S2.1) Uyum ve güvenlik kontrolleri | **Buraya git** ve **kamikaze** göndermeden önce yol HSS/sınır kontrolü (sorun varsa onay sorulur). Uçuşta: HSS'ye girme/yaklaşma, RTL yolunun HSS'den geçmesi, rakiple çarpışma riski (80 m yatay + 25 m dikey) haritada bant + log + bip. İç içe HSS'ler tek engel sayılır; kaçış rotası son kontrolden geçmezse öneri sunulmaz | `core/rota_planlayici.py → yol_kontrol, _kumele`, `ui/ana_pencere.py → _hss_izle, _rtl_izle, _rakip_izle` |
| (S2.1) Bağlantı kalitesi | Üst çubukta **Link: sinyal % · kayıp % · Hz**. Paket kaybı MAVLink sıra numaralarından ölçülür; %10'da sarı, %30'da kırmızı uyarı. Deneme uçağı evden 500 m'den uzaklaşınca paket kaybetmeye başlar | `core/mavlink_worker.py → _kalite_say` |
| (S2.1) Arkamızda rakip (kilitlenme tehdidi) | Rakiplerin önünde kamera konisi çizilir; biz bir konidesek koni kırmızı + sarı bant "ARKAMIZDA RAKİP". Bizim konimizdeki rakip yeşil halkayla işaretlenir (fırsat) | `core/rakip_analizi.py`, `ui/harita.py → _koni_ciz` |
| (S2.1) Uçuş öncesi kontrol listesi | **✓ Uçuş Öncesi Kontrol** ya da ARM'a basınca: 12 otomatik madde (GPS, batarya, sınır, HSS, rota, sunucu, bağlantı…) + 5 elle madde. Kırmızı varsa ARM için ek onay | `ui/kontrol_listesi.py` |
| (S2.1) Uçuş tekrarı | **☰ Diğer → ▶ Uçuşu Oynat…** → kayıt CSV'si seç → haritanın altında oynatıcı (oynat/duraklat, kaydırıcı, 0.5x–10x) | `core/tekrar_oynatici.py`, `ui/tekrar_paneli.py` |
| (S2.1) İTÜ ATA arayüzünden: hız/irtifa, uçuş süresi, hedefler, ACİL KURTARMA | Uçuş Modu grubunda **Hızı ayarla / İrtifayı ayarla** (otonom moddaysa onay + log). Üst çubukta ve HUD'da **⏱ uçuş süresi / limit** (config: `UCUS_SURE_LIMITI_SN`, son 2 dk sarı, aşınca kırmızı). Tabloda **Hedef irtifa / Hedef hız / RC 1-4**, HUD şeritlerinde mor hedef üçgenleri. Panelin en üstünde onay sormayan kırmızı **ACİL KURTARMA — PULL UP** (Ctrl+K) | `ui/komut_paneli.py`, `ui/ana_pencere.py → _ucus_suresi_izle` |
| (S2.2) Ekrana sığma | Pencere ekranın kullanılabilir alanına göre açılır (küçük ekranda/Windows ölçeği %125–150'de tam ekran). Üst çubuktaki durum yazıları yer daralınca "…" ile kısalır, tam hali fareyle üstüne gelince görünür. Az kullanılan tuşlar (Uçuşu Oynat, Uçağı takip et, Harita ⇄ Kamera, Tema) **☰ Diğer** menüsünde | `ui/ana_pencere.py → KisalanEtiket, _ekrana_sigdir` |
| (S2.2) Yerde kilitlenme gönderilmez | Jetson/deneme kaydı uçak DISARM ya da 10 m altındayken gelirse panelde görünür ama **sunucuya gönderilmez** (şartname: hatalı kilitlenme −30, paket sonrası 10 dk'da video yüklenmezse alan işgal −150). Log dakikada en fazla bir satır yazar. Eşik: `config.py → KILIT_GONDERIM_MIN_IRTIFA_M` | `ui/ana_pencere.py → _kilit_gonderim_engeli` |
| (S2.2) Kontrol listesi sadeleşti | Fiziksel (elle) kontroller listeden çıkarıldı; liste sadece programın kendisi doğrulayabildiği maddeleri gösterir. İşaretli kutularda artık ✓ görünür | `ui/kontrol_listesi.py`, `ui/temalar.py` |
| (S2.2) QR hedefi kontrolü | QR gelince ve HSS'ler değişince: hedef bir HSS'nin içinde/100 m yakınında ya da sınırın dışında/kenarında ise log'da uyarı; kamikaze onayında da gösterilir. Deneme sunucusu QR'ı sınırın içine, kenardan ve HSS'lerden uzağa koyar | `ui/ana_pencere.py → _qr_sorunlari`, `deneme_sunucu.py → qr_konumu` |
| (S2.2) Kamikaze dalış sırası | **KAMİKAZE BAŞLAT** artık uçağı QR'ın üstünde döndürmüyor: 1) QR'ın gerisindeki hizalanma noktasına git 2) QR'a düz bacak (eksene oturamazsa dalmaz, yeniden yaklaşır) 3) 45° süzülme çizgisiyle `KAMIKAZE_CIKIS_IRTIFA_M` (45 m) irtifaya dal 4) QR'ı geçince yaklaşma irtifasına tırman 5) önceki mod AUTO ise rotaya dön. ACİL KURTARMA, başka mod seçmek ya da HSS kalkanı sırayı iptal eder. QR bir HSS'nin içindeyse başlatılmaz. Dalış ekseni HSS'ye/sınıra değiyorsa 30°'lik adımlarla döndürülür. Plan haritada mor kesikli çizgiyle (1 HİZALANMA · 2 DALIŞ · 3 ÇIKIŞ) ve aşama yazısıyla görünür; yeşil nişangah o an gidilen ara noktadır, QR değil. Test: `python araclar/test_kamikaze.py` | `core/kamikaze.py` |
| (S2.2) Kamikaze şartnameye uygun | Şartname 6.2: dalış başlangıcı kalkış pistine göre **en az 100 m** (yaklaşma varsayılanı 110 m, kutuya 100'den azı girilemez); dalış noktasına 100 m'nin altında gelinirse dalınmaz, tırmanıp yeniden yaklaşılır. En alçak nokta `KAMIKAZE_CIKIS_IRTIFA_M` (45 m) ve her zaman `UCUS_MIN_IRTIFA_M` + 10 m'nin üstünde (irtifa limitinin altı = alan dışı). Log'a dalış başlangıç/bitiş saati ve irtifası yazılır (kamikaze paketi bitişten en geç 2 sn sonra gitmeli — Jetson). Dalıştaki sık irtifa komutları log'u doldurmaz | `core/kamikaze.py`, `config.py → KAMIKAZE_...` |
| (S2.2) Gerçekçi deneme kilitlenmesi | `araclar/deneme_kilitlenme.py` artık 15 sn'de bir rastgele kayıt üretmiyor: deneme sunucusundan konumları okur, rakip kameramızın konisinde (±25°, 150 m, irtifa farkı < 40 m) ve uçak havadayken **kesintisiz 4 sn** kalırsa kayıt yazar; aynı İHA'ya üst üste kilitlenmez (şartname). Eski davranış: `python araclar/deneme_kilitlenme.py --rastgele 15` | `araclar/deneme_kilitlenme.py`, `deneme_sunucu.py → /api/deneme_durum` |
| (S2.2) Orijinal rota hafızası | Kaçış rotası artık hep ORİJİNAL rotadan hesaplanır: uçaktaki rota bizim yüklediğimiz kaçış rotasıysa YKİ onun türediği rotayı (QSettings'te saklı) kullanır. Böylece HSS'ler değişince eski dolanmalar rotada birikmez; bölgeler rotadan çekildiyse orijinal rota öneri olarak gelir | `ui/ana_pencere.py → _hesap_icin_temel_rota` |
| (S2.2) Kaçış rotası: en az bozan seçilir | Dört yöntem denenir (bölgeleri ayrı ayrı dolanmak, üst üste binenleri tek engel saymak, sınırın içinden en kısa yol, payı yarıya indirip en kısa yol); güvenli olanların içinden orijinal noktalardan en azını kaybeden ve en kısa olan seçilir. HSS'nin derinindeki nokta yüzlerce metre öteye taşınmaz (rota zikzak oluyordu) | `core/rota_planlayici.py → kacis_rotasi_hesapla` |
| (S2.2) Kaçış rotası: kapalı rota daraltma | Oval/kapalı rotada HSS'ler rotaya değiyorsa rota, çevrelediği alanın HSS'lere ve sınıra değmeyen kısmının kenarından geçecek şekilde İÇERİDEN daraltılır. HSS'ye değmeyen orijinal noktalar aynen korunur, sadece bozulan uç kenardan döner; rota kendi üstünden geçmez. Olmazsa şekli koruyarak bölge kenarına itme, en son en kısa yol yöntemi denenir | `core/rota_planlayici.py → _kacis_dongu, _kacis_itme` |
| (S2.2) Kamikaze: güvenli yaklaşma | Uçak hizalanma noktasına giderken yol üstündeki HSS'ler ara noktalarla dolaşılır; yol her saniye uçağın o anki konumundan yeniden planlanır (haritada noktalı mor çizgi). Hizalanma noktasındaki dönüş alanı da HSS/sınırdan uzak seçilir; burun dalış yönüne bakmadan ve yeterli düz bacak yokken hizalanmaya geçilmez. HSS kalkanı araya girerse kamikaze İPTAL OLMAZ, bekler ve tehlike geçince kendiliğinden devam eder (3 kez üst üste olursa iptal). Kalkan GUIDED'da da burun yerine hedef kerterizine bakar (dönüşte yanlış alarm yok). 200 rastgele senaryoda her seferinde dalış yapıldı | `core/kamikaze.py`, `core/hss_kalkani.py` |
| (S2.2) ⛨ HSS kalkanı | HSS / Rota sekmesinde (yeni arayüzde HSS sekmesinde) **⛨ HSS kalkanı (otomatik kaçış)** (varsayılan açık). Otonom modlarda (TAKEOFF, AUTO, GUIDED, LOITER, RTL) uçağın önümüzdeki 8 sn'lik yolu ya da döndüğü daire bir HSS'ye girecekse uçak en yakın güvenli noktaya (GUIDED) gönderilir; nokta sınırın içinde ve dairesiyle birlikte hiçbir HSS'ye değmez. Tehlike geçince rota temizse AUTO'ya döner, değilse bekler ve kaçış rotası önerisi hazırlanır. MANUAL/FBWA'da müdahale etmez. Ayarlar: `config.py → HSS_KALKAN_...`. Test: `python araclar/test_hss_kalkani.py` | `core/hss_kalkani.py`, `ui/ana_pencere.py → _kalkan_calistir` |
| (S2.2) Deneme rakipleri kurallara uyar | Deneme sunucusundaki rakipler **yarışma sınırının içinde** ve sunucunun HSS'lerine değmeyen dairelerde döner. Sınırı YKİ'de çizdiğin sınırdan okur (QSettings; ikisi aynı bilgisayarda ve aynı venv'de çalışmalı); sınır yoksa ±600 m kare. Sunucunun 3 HSS'si de sınırın **içine** yerleşir (tamamen içeride, kalkış noktasından ve birbirinden uzak; sınırı yeniden çizince **HSS Bölgelerini Sunucudan Çek** ile yenile). YKİ, sınıra taşan bölge görürse log'da uyarır. YKİ'de elle eklenen HSS'leri sunucu bilemez | `deneme_sunucu/deneme_sunucu.py → rakip_konumu` |
| (S2.2) Oval deneme rotası | Deneme uçağının varsayılan rotası artık kare değil oval (yarış pisti): sabit kanatlı uçak köşelerde 90° dönmek zorunda kalmıyor | `araclar/deneme_ucak.py`, `core/rota_planlayici.py → devriye_rotasi` |
| Yeşil bypass rotası | **Kaçış Rotası Hesapla** (teğet–yay–teğet) + **Uçağa Yükle** (uçak kabul edince aktif olur) | `core/rota_planlayici.py` |
| Kırmızı kayıt butonu | **● Kayıt Başlat**: telemetri CSV + kamera açıksa MP4 | `core/kaydedici.py`, `ui/kamera_paneli.py` |
| "No Video Stream Found" | Görüntü yokken büyük "!" ve **Video akışı yok** uyarısı | `ui/kamera_paneli.py` |
| Kilitlenme JSON kayıtları (Jetson) | Klasörü izleyen **Kilitlenme paneli** + sunucuya `/api/kilitlenme_bilgisi` bildirimi | `core/kilitlenme_izleyici.py`, `ui/kilitlenme_paneli.py` |
| "Message interval successfully set" | Mesaj başına hız (`SET_MESSAGE_INTERVAL`), desteklenmezse eski yönteme düşer | `core/mavlink_worker.py` |
| — (incelemede bulunan eksikler) | Ev konumu `HOME_POSITION`'dan, GPS saati `SYSTEM_TIME`'dan; sunucuya GPS saati gider | `core/mavlink_worker.py`, `core/sunucu_worker.py` |
| Rust deneme sunucusundaki alan adları | JSON alan adları `config.py`'den ayarlanabilir (`hedef_merkez_X/x`, `iha_otonom` 0/1 / true/false) | `config.py` |

### Sürüm 2 deneme senaryosu

Dört terminal: 1) `python deneme_sunucu\deneme_sunucu.py`, 2) `python araclar\deneme_ucak.py`, 3) `python main.py`, 4) `python araclar\deneme_kilitlenme.py` (isteğe bağlı, 15 sn'de bir deneme kilitlenme kaydı yazar).

1. **Bağlantı Ayarları…** → TCP, 127.0.0.1, 5762 → Kaydet → **MAVLink Bağlan**. Logda "Veri akışı ayarlandı: 7 mesaj türü" görmelisin.
2. Sağdaki telemetri listesinde **+** ile "Gaz" ekle, **−** ile bir alanı çıkar, **▲▼** ile sırala. Programı kapatıp açınca liste aynı kalır.
3. **Rotayı Uçaktan Çek** → haritada evin etrafında 800×800 m'lik kare rota (mavi numaralı iğneler).
4. **Sunucuya Bağlan** → **HSS Bölgelerini Sunucudan Çek** → üç kırmızı daire; rota bilgisinde "⚠ rota HSS bölgelerine giriyor".
5. Haritada boş bir yere sağ tık → **Buraya HSS bölgesi ekle…** → yarıçap ver → Tamam → sarı daire.
6. **Kaçış Rotası Hesapla** → kesikli yeşil öneri rota, bölgelerin etrafından teğet dolaşır.
7. **Kaçış Rotasını Uçağa Yükle** → onay → uçak kabul edince öneri, mavi "aktif rota" olur. (Reddedilirse öneri olarak kalır.)
8. **ARM** → **AUTO**: uçak yeni rotayı izler, HSS'lere girmez.
9. **Kamerayı Başlat** → **● Kayıt Başlat** → bir süre sonra **■ Kaydı Durdur**: `kayitlar/` altında `telemetri_….csv` ve `video_….mp4`.
10. 4. terminal açıksa sağ alttaki **Kilitlenme** paneli dolar, logda "Kilitlenme sunucuya bildirildi" görünür.
11. Kamikaze kutusuna elle bir koordinat yaz → "⚠ ELLE GİRİLDİ" uyarısı; **QR Koordinatını Sunucudan Çek** → "✔ Sunucudan alındı".

---

### Sürüm 2.1 test senaryosu (yarışma sınırı)

1. `baslat.bat` ile aç → **MAVLink Bağlan**.
2. **Sınırı Haritada Çiz (4 köşe)** → evin etrafında ~300×300 m'lik küçük bir dörtgenin köşelerine sırayla tıkla. Turuncu kesikli sınır, dışarısı karartılmış görünür.
3. **Sınırı Uçağa Yükle** → log: "Uçak 4 köşeli sınırı kabul etti" ve "SINIRI ETKİNLEŞTİR: Kabul edildi". Sınır **yeşile** döner.
4. **ARM** → **TAKEOFF** → **AUTO**: varsayılan rota ±400 m olduğu için uçak sınırı aşar → haritada kırmızı **SINIR İHLALİ** bandı, deneme uçağı terminalinde "Fence breach: RTL", uçak eve döner.
5. Haritaya sağ tık → **Yarışma sınırını sil** (uçaktaki çit de kaldırılır).

---

### Sürüm 2.3: Mission Planner simülasyonuna bağlanma

Deneme uçağı yerine Mission Planner'ın simülasyonundaki (SITL) gerçek ArduPlane yazılımına bağlanmak için:

1. Mini YKİ klasöründe **`baslat_mission_planner.bat`** dosyasına çift tıkla. Simülasyon açık değilse onu **kendisi başlatır** ve uçak her seferinde **Erzurum Havalimanı**'nda başlar. Simülasyon zaten açıksa (ör. Mission Planner'ın SİMULASYON sekmesinden başlattıysan) ona bağlanır. Deneme uçağını açmaz: o da 5762 portunu kullandığı için birlikte açılırsa Mini YKİ yanlış uçağa bağlanabilir.
2. Mini YKİ'de **Bağlantı Ayarları…** → TCP, 127.0.0.1, **5762** → Kaydet → **MAVLink Bağlan**. Harita uçağın olduğu havalimanına gider. Uçak havalimanında değil de Erzurum şehir merkezinde görünüyorsa deneme uçağına bağlanmışsın demektir.
3. Mission Planner: sağ üstte **TCP** seçiliyken **BAĞLAN** → adres 127.0.0.1 → port **5760**.
4. QGroundControl: Comm Links → SITL (TCP 127.0.0.1, **5763**) → Connect.

Simülasyon, Mission Planner'ın indirdiği `Belgeler\Mission Planner\sitl\ArduPlane.exe` ile ve Mission Planner'ın kullandığı ayarlarla (`sitl\plane\eeprom.bin`, `sitl\models\plane.parm`) çalışır; bu dosya yoksa önce Mission Planner'da SİMULASYON → Plane'i bir kez çalıştır. Simülasyon görev çubuğundaki **"SITL ArduPlane"** penceresinde çalışır ve Mini YKİ kapanınca kapanmaz (Mission Planner ve QGroundControl kullanmaya devam edebilsin diye); kapatmak için o pencereyi kapat. Başlangıç konumu `baslat_mission_planner.bat`'ın başındaki `KONUM` satırında (enlem, boylam, deniz seviyesinden yükseklik m, burun yönü °); Siirt Havalimanı için hazır satırlar hemen altında yorum olarak duruyor.

**Bu sürümde düzeltilen hata:** Uçak, bağlı yer istasyonlarının HEARTBEAT'lerini birbirine iletir. pymavlink de her heartbeat'te hedef kimliği (`target_system`) o mesajı gönderene çevirir. Bu yüzden Mission Planner da bağlıyken Mini YKİ'nin komutlarının bir kısmı uçak yerine Mission Planner'a gidip "Zaman aşımı"na düşebiliyordu. `core/mavlink_worker.py → _mesaji_isle` artık her heartbeat'ten sonra hedefi uçağın kimliğine geri sabitliyor.

> Daha önce deneme uçağıyla (Erzurum'da) **yarışma sınırı** çizdiysen simülasyondaki uçak o sınırın çok dışında kalır ve sınır uyarısı verir. Haritaya sağ tık → **Yarışma sınırını sil**.

#### Üç yer istasyonu birlikte (Mission Planner + QGroundControl + Mini YKİ)

Simülasyon üç ayrı TCP portu açar; her program kendi portundan **aynı uçağa** bağlanır:

| Program | Bağlantı |
|---|---|
| Mission Planner | 5760 (TCP seçiliyken BAĞLAN → 127.0.0.1 → 5760; simülasyonu SİMULASYON sekmesinden başlattıysan kendisi bağlanır) |
| Mini YKİ | `tcp:127.0.0.1:5762` |
| QGroundControl | Comm Links → TCP, 127.0.0.1, 5763 |

Programlar birbirine doğrudan bağlanmaz. **Rota ve sınır uçakta saklanır**: biri uçağa yükler, diğerleri uçaktan çeker. Konum komutları (Buraya git / Fly To Here / Go to location) doğrudan uçağa gider; üç program da uçağın hareketini görür.

| İş | Mission Planner | QGroundControl | Mini YKİ |
|---|---|---|---|
| Konuma gönder | Haritada sağ tık → Fly To Here | Haritaya tıkla → Go to location | Haritada sağ tık → Buraya git |
| Rotayı yükle / çek | UÇUŞ PLANI → Write / Read | Plan → Upload / Download | Kaçış Rotasını Uçağa Yükle / Rotayı Uçaktan Çek |
| Sınırı yükle / çek | UÇUŞ PLANI → listeyi MISSION'dan FENCE'e çevir → çiz → Write / Read | Plan → GeoFence → Polygon Fence → Upload | Sınırı Uçağa Yükle / **Sınırı Uçaktan Çek** (S2.3) |

**Sınırı Uçaktan Çek** (Sürüm 2.3): uçaktaki sınırı indirir; ilk "içinde kal" çokgenini yarışma alanı yapar. Uçakta ek çokgen ya da daire varsa log'da yazar. İndirme, çitin uçakta açık olup olmadığını söylemez; emin olmak için ardından **Sınırı Uçağa Yükle**'ye bas (aynı sınırı yükleyip çiti açar, uçak onaylayınca sınır yeşile döner).

> **Gerçek uçakta:** tek telemetri modemi = tek COM portu ve bir COM portunu aynı anda tek program açabilir. Üç programı birlikte kullanmak için araya MAVProxy gibi bir dağıtıcı (router) gerekir: `mavproxy --master=COMx --out 127.0.0.1:14550 --out 127.0.0.1:14551 ...` gibi her programa ayrı bir çıkış.

---

### Sürüm 3 (deneme): yeni arayüz

Eski arayüz **aynen duruyor**; yeni arayüz ayrı açılır: **`baslat_yeni_arayuz.bat`** (ya da `python main.py --yeni`). Simülasyon ve deneme sunucusu `baslat_mission_planner.bat` ile aynı şekilde başlar (simülasyon açık değilse uçak Erzurum Havalimanı'nda başlar). Yeni arayüz .bat ile açılınca simülasyona **kendiliğinden bağlanır** (`--baglan`, TCP 5762; "MAVLink Bağlan"a basmak gerekmez; kayıtlı bağlantı adresi başkaysa, ör. gerçek uçağın seri portu, bağlanmaz). Mission Planner (TCP 127.0.0.1:5760) ve QGroundControl (TCP 127.0.0.1:5763) aynı simülasyon uçağına kendi portlarından bağlanır: üç program birbirine değil, aynı uçağa bağlıdır; uçağa yüklenen rota, sınır, mod ve ayarları üçü de görür. Simülasyon her portu aynı anda **tek programa** verir: Mini YKİ'nin ikinci bir penceresi açılırsa uyarır ve bağlanmaya çalışmaz. HEARTBEAT gelmezse kayıtta sebebi yazar: simülasyon kapalıysa baslat_yeni_arayuz.bat'ı çalıştır; port açık ama cevap yoksa 5762'yi başka bir program tutuyordur (açık kalmış eski bir Mini YKİ, yanlış porta bağlanmış QGroundControl ya da Mission Planner). Olmazsa "SITL ArduPlane" penceresini kapatıp .bat'ı yeniden çalıştır.

| Özellik | Nasıl |
|---|---|
| Harita merkezli düzen | Solda sekmeler, sağda büyük harita; kamera haritanın sağ altında tek parça siyah küçük pencere. Küçük pencereye **çift tık**, **F2** ya da **Ctrl+M**: ikisi yer değiştirir (fare küçük pencerenin üstüne gelince adı ve "çift tık: büyüt" yazar). **F3**: küçük pencereyi gizle/göster. İmlecin koordinatı haritanın sol altında gri şerit olmadan yazar |
| Her bilgi tek yerde | Mod, ARM, irtifa, hızlar, yön, tırmanma ve hedef **HUD**'da (haritanın sağ üstü, yarı saydam). Batarya, GPS ve eve uzaklık haritanın sol altındaki **telemetri kutusunda**. Bağlantı, link kalitesi ve uçuş süresi **üst çubukta**. Aynı bilgi ekranda ikinci kez yazmaz. **F4**: HUD'u ve telemetri kutusunu gizle/göster |
| Telemetri kutusu | Normalde küçük ve yarı saydam (batarya, GPS, eve uzaklık). Fare üstünde **yarım saniye** durunca büyür ve matlaşır: yatış, dikilme, hedef irtifa/hız, gaz, koordinat, GPS saati, RC. Fare çekilince küçülür. **Tıklayınca** ya da **T** ile açık kalır, tekrar tıklayınca kapanır. Hangi alanların görüneceği **☰ Diğer → Telemetri kutusundaki alanlar** menüsünden seçilir: menü her tıklamada kapanmaz, birkaç alan art arda açılıp kapatılır; **Tümünü işaretle / Tümünü kaldır** da var (liste eski arayüzünkinden ayrı saklanır). Ayrı Telemetri sekmesi yok: telemetriye bakarken Uçuş sekmesi ve ACİL KURTARMA ekranda kalır |
| Bağlı değilken sade | Uçak bağlı değilken HUD ve telemetri kutusu görünmez; "Bağlı değil" sadece üst çubukta yazar. Bağlanınca ikisi de belirir |
| Sekmeler | Solda Uçuş · Görev · Rota · HSS · Sınır · Kayıt (**Ctrl+1…6**). Rota sekmesinde sadece Rota Planla var, HSS sekmesinde HSS bölgeleri, kalkan ve kaçış rotası: ikisi de aşağı kaydırmadan ekrana sığar (açık sekme adıyla hatırlanır). Sorun olan sekmenin üstü **kırmızı** (yanıp söner) ya da **sarı** (dikkat, ör. bağlantı zayıf) olur; fareyle üstüne gelince sebebi yazar. Kayıt sekmesi okunmamış her hata ve uyarıda **sabit kırmızı** olur (yanıp sönmez), sekme açılınca söner |
| Kritik çerçeve | Kırmızı bir uyarı (ya da kritik batarya) varken görünümün kenarında kırmızı çerçeve (göz başka yerdeyken de fark edilsin) |
| Diğer uyarılar | En önemli uyarı haritanın üstündeki bantta yazar. Aynı anda başka uyarılar da varsa onlar Uçuş sekmesinde listelenir; yoksa bu kutu hiç görünmez |
| Son olay satırı | Sekmelerin altında son olay; tıklayınca Kayıt sekmesi açılır. Kayıt sekmesi açıkken gizlenir (aynı satır iki kez görünmesin). Kayıt sekmesi açılmadan gelen hata/uyarılar sekme adında sayılır: "Kayıt (3)" |
| Hafıza | Hangi görünümün büyük olduğu, küçük pencere, HUD/telemetri kutusu (açık bırakıldıysa açık), sol panel genişliği, seçili sekme ve harita kaynağı kaydedilir |
| Tema | **☰ Diğer** menüsünde **Tema** yazısının yanında iPhone'daki gibi kaydırmalı anahtar: güneş = **gün ışığı teması**, ay = koyu tema; **Ctrl+T** de aynı işi yapar (eski "Tema değiştir" sadece eski arayüzde). Gün ışığı teması yarışma sahasında güneş altında okunmak için: zemin bembeyaz, yazılar siyah ve yarı kalın, yazı 10 pt yerine 11 pt; düğme ve kutu çerçeveleri 2 piksel ve koyu; kaydırma çubukları ve onay kutuları büyük; yeşil / sarı / kırmızı durum renkleri tam doygun ve koyu (beyazda en az 6:1 karşıtlık); haritadaki bütün çizgiler 1,75 kat, HUD çizgileri 1,5 kat kalın ve HUD yazıları kalın, HUD tam opak; telemetri kutusu beyaz zemin, siyah kalın yazı; sekme uyarı şeritleri ve kritik kırmızı çerçeve daha kalın ve doygun. Tema **sadece elle** değişir (uçuşta kendi kendine değişmez). Altında **Arka plan rengi** skalası: gökkuşağında bir renge tıkla ya da sürükle, zeminler ve çerçeveler o renge boyanır (gündüzde beyaz da açık bir renge döner). Yazılar ve uyarı renkleri (kırmızı, yeşil, sarı, mavi) değişmez; her renkte yazı okunur kalır (en düşük karşıtlık ~11:1). **Varsayılan** temanın kendi zeminine (gündüz bembeyaz) döndürür. Mod ve renk kapanışta hatırlanır; kayıt satırları ve alttaki son olay satırı da moda göre renk alır. Kod: `ui/gorunum_v3.py`; harita ve HUD'un eski çizim kodu değişmedi, gündüzde kalemi kalınlaştıran bir ressam vekiliyle (`KalinRessam`) çağrılır. Eski arayüzün açık / koyu teması (`ui/temalar.py`) aynen duruyor |
| Kısayollar | **F1** |

**QGroundControl'den alınanlar (yeni arayüzde):**

| Özellik | Nasıl |
|---|---|
| Rota planlama | **Rota** sekmesinde **Rota Planla** (sekmeyi doldurur; ekran küçükse tablosu kısalır): 4 adım düğmesi yapılacağı sırayla alt alta durur (numara yazmaz), en üstteki **"Sıradaki: …"** satırı her an ne yapılacağını söyler, sıradaki adımın düğmesi mavi çerçeveli görünür. **+ Haritaya Nokta Ekle** (düğme "■ Nokta Eklemeyi Bitir (Esc)" olur): haritaya tıkla: nokta ekle (tabloda seçili noktadan sonra girer, QGC gibi); noktayı sürükle: taşı; sağ tık ya da Delete: sil; Esc: bitir. Boş yerde sürüklemek haritayı kaydırır; düzenlerken "uçağı takip et" duraklar. **+ Kalkış Ekle** başa kalkış öğesi ekler. **+ İniş Ekle…** (aşağıda). **⬆ Uçağa Yükle** onay sorar (kalkış / iniş eksikse, rota HSS'ye giriyor ya da sınır dışına çıkıyorsa uyarır); uçak kabul edince rota mavi olur ve "Uçurmak için: ARM → AUTO" yazar. Başka bir adıma basınca nokta ekleme kendiliğinden biter. Taslak boşken **⚡ Örnek Rota Oluştur**: pistin çevresinde kalkış + 4 noktalık tur + iniş (tur HSS'ye giriyorsa ya da sınırı aşıyorsa pistin öbür yanına çizilir). **↶ Geri Al** (Ctrl+Z) her değişikliği geri alır (Temizle dahil). **Tümüne uygula**: nokta irtifasını bütün noktalara ve kalkışa uygular. Tabloda irtifaya çift tıklayıp değiştir, ▲▼ ile sırala; satıra tıklayınca nokta ekran dışındaysa harita oraya gider. Taslak haritada turuncu kesikli, uçaktaki rota mavi çizilir. **Uçaktakini Getir**: uçaktaki rotayı düzenlemek için taslağa kopyalar |
| Uçaktaki rota | QGroundControl ve Mission Planner gibi, uçağa bağlanınca kendiliğinden çekilir. Uçaktan tek öğe gelirse o öğe ev noktasıdır: uçakta görev rotası yoktur ve durum satırı bunu açıkça yazar (eskiden "✔ 0 nokta" yazıyordu). HSS sekmesindeki eski "Görev Rotası" kutusunun adı artık **Kaçış Rotası (uçaktaki rotayı HSS'den kaçır)**: oradaki düğmeler rota oluşturmaz, uçakta zaten olan rotayı HSS'lerden kaçırır |
| Görev dosyası | **Dosyadan Aç… / Dosyaya Kaydet…**: "QGC WPL 110" (.waypoints). Mission Planner ve QGroundControl de bu dosyayı açar |
| İniş dizisi | **+ İniş Ekle…** (eklendikten sonra adı "İnişi Değiştir…" olur): temas noktası ev (kalkış noktası); iniş yönü, yaklaşma mesafesi / irtifası ve daire yarıçapı sorulur. Değerler pist için hazır gelir, çoğu zaman sadece **OK** yeter (iniş yönü 88° = Erzurum pisti, doğuya doğru). Rüzgâr 1 m/s'den güçlüyse pistin rüzgâra karşı ucu sayıyla önerilir (ör. "iniş yönünü 268° yap"); rüzgâr yokken öneri çıkmaz. **Fareyle seçmek için** pencerede **Haritada Seç…**: önce temas noktasına (tekerin piste değeceği yer), sonra uçağın daire çizip alçalacağı yere tıklanır; fare oynadıkça daire, yaklaşma çizgisi, yön oku ve "iniş yönü 91° · 700 m" yazısı haritada görünür (mesafe 150–3000 m'ye çekilir; Esc / sağ tık: vazgeç). Nokta eklerken haritada sağ tık → **İnişi buraya koy** da aynı seçimi o noktadan başlatır. Yaklaşma irtifası ve daire yarıçapı pencereden alınır; seçilen yön ve mesafe pencere için hatırlanır. Uçak temas noktasının gerisinde daire çizerek alçalır, sonra iniş yönünde iner (DO_LAND_START → NAV_LOITER_TO_ALT → NAV_LAND; QGC'nin sabit kanat iniş deseni). Yeni noktalar hep iniş dizisinden önce girer |
| İnişe Geç | Uçuş sekmesinde, Uçuş Modu'nun altında: uçak görevdeki iniş dizisine atlar (MAV_CMD_DO_LAND_START). Onay sorar |
| Uçuşa hazır mı? | Uçuş sekmesinin en üstünde, ARM düğmesinin üstünde: "✔ Uçuşa hazır" ya da "✘ Uçuşa hazır değil: sebep" (uçağın PreArm mesajları; fareyle üstüne gelince hepsi). Bağlıyken ve ARM değilken görünür. PreArm mesajları Kayıt sekmesine yine yazılır ama alttaki satırı ve Kayıt sayacını doldurmaz |
| Görevde gidilen nokta | AUTO'da gidilen nokta haritada sarı halkayla işaretlenir, telemetri kutusunda "NKT 3 / 7" yazar. Uçaktaki rotanın bir noktasına sağ tık: **Görevi bu noktadan sürdür** |
| Rüzgâr | Telemetri kutusunda "RÜZ → 270° · 6.5 m/s": derece rüzgârın geldiği yön, ok estiği yön (ArduPilot'un WIND mesajı) |
| Harita kaynağı | ☰ Diğer → Harita: sokak haritası (OpenStreetMap), uydu görüntüsü (Esri) ya da **çevrimdışı harita dosyası (.mbtiles)**. İnternet yokken daha önce görülen yerler, süresi dolmuş olsa da diskteki önbellekten gösterilir. OpenStreetMap'in sunucusundan bir bölgeyi toplu indirmek kullanım koşullarına aykırıdır; yarışma alanı için .mbtiles dosyası hazırlanır (ör. QGIS → İşleme Araç Kutusu → "Generate XYZ tiles (MBTiles)"). Uydu görüntüsünün kullanım koşulları Esri'ye aittir |

Kod: `ui/ana_pencere_v3.py`. Eski `AnaPencere`'den miras alır ve aynı panelleri (harita, kamera, komut, telemetri, kayıt…) aynı adlarla oluşturup sadece başka yerlere koyar; harita, kamera, telemetri ve kayıt panelleri için eskilerinden türetilmiş küçük sürümler kullanır (eski dosyalar değişmedi). Bağlantı, komut ve güvenlik kodu ortaktır. `main.py` sadece `--yeni` parametresine bakar. Yeni dosyalar: `ui/harita_v3.py` (rota düzenleme, harita kaynağı), `ui/rota_duzenleyici.py` (Rota Planla kutusu, iniş penceresi), `core/gorev_dosyasi.py` (görev dosyası, iniş dizisi, örnek rota). `core/mavlink_worker.py`'ye eklenenler (eski arayüz kullanmaz, etkilenmez): WIND, MISSION_CURRENT ve arm öncesi kontrol bilgisi okunur; "görevi şu noktadan sürdür" ve "inişe geç" komutları.

## İçindekiler

1. [Klasör yapısı](#1-klasör-yapısı)
2. [Kurulum (Windows)](#2-kurulum-windows)
3. [Çalıştırma ve deneme senaryosu](#3-çalıştırma-ve-deneme-senaryosu)
4. [Mimari: büyük resim](#4-mimari-büyük-resim)
5. [Bir verinin ve bir komutun yolculuğu](#5-bir-verinin-ve-bir-komutun-yolculuğu)
6. [Dosya dosya rehber (okuma sırası)](#6-dosya-dosya-rehber-okuma-sırası)
7. [2026 videosundaki özellikler → kodda nerede?](#7-2026-videosundaki-özellikler--kodda-nerede)
8. [Bu sade sürümde neler eksik?](#8-bu-sade-sürümde-neler-eksik)
9. [Kendini geliştirmek için alıştırmalar](#9-kendini-geliştirmek-için-alıştırmalar)
10. [Sık karşılaşılan hatalar](#10-sık-karşılaşılan-hatalar)
11. [ARES Komuta (Sürüm 4) — baslat_komuta.bat](#ares-komuta-sürüm-4--baslat_komutabat)

---

## 1. Klasör yapısı

```
mini-yki/
├── main.py                  ← Programı başlatan dosya (buradan çalıştır)
├── config.py                ← TÜM ayarlar: portlar, sunucu adresi, hızlar, kısayollar
├── requirements.txt         ← Gerekli kütüphaneler
│
├── core/                    ← "Beyin": arayüzden bağımsız iş mantığı
│   ├── telemetri.py         ← Uçağın anlık durumunu tutan veri yapısı
│   ├── mavlink_worker.py    ← Uçakla konuşan thread (EN ÖNEMLİ DOSYA) + rota protokolü
│   ├── sunucu_worker.py     ← Yarışma sunucusuyla konuşan thread
│   ├── rota_planlayici.py   ← (S2) HSS kaçış rotası: teğet–yay–teğet geometrisi
│   ├── kaydedici.py         ← (S2) Telemetriyi CSV'ye kaydetme
│   └── kilitlenme_izleyici.py ← (S2) Jetson'ın kilitlenme JSON'larını izleme
│
├── ui/                      ← "Yüz": ekranda görünen her şey
│   ├── ana_pencere.py       ← Her şeyi birbirine bağlayan orkestra şefi
│   ├── harita.py            ← Sıfırdan yazılmış OpenStreetMap haritası
│   ├── telemetri_paneli.py  ← Sağdaki değerler + yapay ufuk
│   ├── komut_paneli.py      ← Soldaki butonlar
│   ├── kamera_paneli.py     ← Canlı görüntü (opsiyonel, OpenCV)
│   ├── kayit_paneli.py      ← Alttaki renkli olay kaydı (log)
│   ├── baglanti_penceresi.py← (S2) TCP / UDP / Seri bağlantı ayarları
│   ├── hss_penceresi.py     ← (S2) HSS bölgelerini yönetme penceresi
│   ├── kilitlenme_paneli.py ← (S2) Son kilitlenme bilgisi
│   └── temalar.py           ← Koyu/açık tema (QSS = Qt'nin CSS'i)
│
├── araclar/
│   ├── deneme_ucak.py        ← Mission Planner olmadan test için deneme İHA (S2: görev rotası destekli)
│   └── deneme_kilitlenme.py  ← (S2) Jetson gibi kilitlenme JSON'u üretir
└── deneme_sunucu/
    └── deneme_sunucu.py      ← Yarışma sunucusunun taklidi (Flask)
```

**Neden `core/` ve `ui/` ayrı?** `core/` içindeki kod ekranı hiç bilmez. Yarın arayüzü tamamen değiştirsen bile (ör. web arayüzü yapsan) `core/` aynen kullanılabilir. Bu ayrıma **katmanlı mimari** denir.

---

## 2. Kurulum (Windows)

> **En kolay yol:** klasördeki `baslat.bat` dosyasına çift tıkla. İlk seferde sanal ortamı ve kütüphaneleri kurar, sonra deneme uçağı/sunucu/kilitlenme ile arayüzü kendisi açar. Aşağıdaki adımlar elle yapmak isteyenler için.

Python, VS Code ve Git kuruluysa (önceki adımlarda anlatıldı):

```powershell
cd C:\Projeler
# mini-yki klasörünü buraya çıkar (zip'ten)
cd mini-yki
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install opencv-python        # opsiyonel: kamera paneli için
```

> `Activate.ps1` hata verirse bir kez şunu çalıştır: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

---

## 3. Çalıştırma ve deneme senaryosu

Üç ayrı PowerShell penceresi aç (hepsinde `cd mini-yki` ve `.\venv\Scripts\Activate.ps1` yap):

| Pencere | Komut | Ne işe yarar |
|---|---|---|
| 1 | `python deneme_sunucu\deneme_sunucu.py` | Yarışma sunucusu taklidi (127.0.0.1:5000) |
| 2 | `python araclar\deneme_ucak.py` | Deneme İHA (TCP 5762'de arayüzü bekler) |
| 3 | `python main.py` | Yer istasyonu arayüzü |

> Arayüzdeki varsayılan adres `tcp:127.0.0.1:5762`'dir; deneme uçağı da varsayılan olarak bu portta bekler.
>
> **Neden TCP?** Windows'ta UDP ile denendiğinde uçaktan veri gelirken arayüzden uçağa giden komutların ulaşmadığı görüldü (komutlar "zaman aşımı"na düşüyordu). TCP iki yönlü, kurulu bir bağlantı olduğu için bu sorunu yaşamaz.
>
> **Mission Planner ile denemek istersen:** 2. pencere yerine Mission Planner → SIMULATION → Plane'i başlat; arayüzde adres yine `tcp:127.0.0.1:5762` (SITL'in ek portu). Deneme uçağıyla aynı portu kullandıkları için ikisini aynı anda çalıştırma. Tek tıkla açmak için `baslat_mission_planner.bat` (deneme uçağını açmaz; ayrıntılar yukarıda, Sürüm 2.3).

### Adım adım deneme

1. **MAVLink Bağlan** → Üstte yeşil "Bağlandı" yazısı, sağ panelde değerler, haritada mavi uçak.
2. Haritaya **sağ tık → Buraya git** → Uçak yerde olduğu için **reddedilir**. Log'da kırmızı `✘ KONUMA GİT: Reddedildi` görürsün ve **haritada hedef işareti çıkmaz**. (2026 ilkesi: sadece kabul edilen komut gösterilir.)
3. **ARM** → onay ver → **TAKEOFF** → uçak 80 m'ye tırmanır, sonra kendiliğinden LOITER'a geçer.
4. Tekrar **sağ tık → Buraya git** → bu sefer **kabul edilir**, yeşil nişangah belirir, uçak oraya gider.
5. **Sunucuya Bağlan** → Turuncu rakip uçaklar haritada belirir, üstte gecikme (ms) ve sunucu saati görünür.
6. **QR Koordinatını Çek** → Mor "QR" karesi haritada.
7. İrtifa 60 m'nin altındayken **KAMİKAZE BAŞLAT** dene → 4 kontrolün hangisinin geçmediğini gösteren uyarı.
   Uçak havadayken tekrar dene → onay sonrası uçak QR'a yönelir.
8. **Ctrl+K** (iptal) → uçak bulunduğu yerde 80 m'ye çıkar.
9. **HSS Bölgelerini Çek** → kırmızı daireler.
10. **Ctrl+M** → kamera paneli büyür. **Ctrl+T** → tema değişir. **Ctrl+R** → RTL.
11. Deneme uçağı penceresinde `Ctrl+C` ile uçağı "düşür" → 3 sn sonra "HEARTBEAT kesildi" uyarısı. Tekrar bağlanmak için deneme uçağını yeniden başlat, arayüzde **Bağlantıyı Kes** → **MAVLink Bağlan** yap.
12. `kayitlar/` klasöründeki `.log` dosyasını aç: her şey zaman damgasıyla orada.

---

## 4. Mimari: büyük resim

Program **4 thread** ile çalışır:

```
┌─────────────────────────── ANA THREAD (Qt olay döngüsü) ───────────────────────────┐
│  Pencere, butonlar, harita çizimi, zamanlayıcılar (100 ms ve 1000 ms)              │
│                                                                                    │
│    ▲ Sinyaller (olaylar)          │ queue.Queue (komutlar)     ▲ anlik_veri()      │
└────┼──────────────────────────────┼────────────────────────────┼───────────────────┘
     │                              ▼                            │ (kilitli kopya)
┌────┴──────────── MavlinkWorker thread ─────────────────────────┴───┐
│  Uçaktan mesaj oku → TelemetriVerisi'ni güncelle                   │ ◄──UDP/TCP/COM──► İHA
│  Kuyruktaki komutları gönder → COMMAND_ACK bekle                   │
│  Bekçi: heartbeat kesildi mi? komut cevabı geldi mi?               │
└────────────────────────────────────────────────────────────────────┘
┌──────────────── SunucuWorker thread ───────────────────────────────┐
│  Saniyede 1: telemetri gönder → rakip konumlarını al               │ ◄──HTTP/JSON──► Yarışma sunucusu
│  İstek gelince: QR / HSS koordinatlarını çek                       │
└────────────────────────────────────────────────────────────────────┘
┌──────────────── KameraWorker thread (opsiyonel) ───────────────────┐
│  Kamera karesi oku → QImage'e çevir → sinyal ile gönder            │ ◄── Kamera / video akışı
└────────────────────────────────────────────────────────────────────┘
```

### Thread'ler arası iletişimin 3 kuralı

| Yön | Yöntem | Neden |
|---|---|---|
| Arayüz → İşçi | `queue.Queue` | Thread-safe kuyruk. Arayüz komutu bırakır, işçi kendi zamanında alır. |
| İşçi → Arayüz (olaylar) | Qt `Signal` | Qt sinyali otomatik olarak ana thread'e taşır. **Arayüz elemanlarına sadece ana thread dokunabilir.** |
| Sürekli veri | `threading.Lock` + kopya | Arayüz saniyede 10 kez "fotoğraf" alır, tutarsız veri görmez. |

---

## 5. Bir verinin ve bir komutun yolculuğu

### A) Uçağın irtifası ekrana nasıl geliyor?

1. İHA, `GLOBAL_POSITION_INT` mesajı yayınlar (irtifa **milimetre** cinsinden).
2. `mavlink_worker.py → run()` döngüsündeki `recv_match()` mesajı yakalar.
3. `_mesaji_isle()` kilidi alır, `irtifa = relative_alt / 1000` yazar.
4. `ana_pencere.py → _hizli_guncelle()` her 100 ms'de `anlik_veri()` ile kopyayı alır.
5. `telemetri_paneli.py → hizli_guncelle()` etiketi günceller; `harita.py → ucak_guncelle()` uçağı taşır.

### B) "Buraya git" komutu nasıl işliyor?

1. Haritada sağ tık → `harita.py → contextMenuEvent()` → `buraya_git_istendi` sinyali. **Hedef işareti henüz çizilmez!**
2. `ana_pencere.py → _buraya_git()` bağlantıyı kontrol eder → `mav.konuma_git()`.
3. `konuma_git()` sadece kuyruğa bir sözlük bırakır (ana thread'de çalışıyor, sokete dokunmaz).
4. `MavlinkWorker` döngüsü kuyruğu boşaltır → `_git_gonder()` → `MAV_CMD_DO_REPOSITION` gönderir ve komutu "ACK bekleyenler" listesine yazar.
5. İHA cevap verir: `COMMAND_ACK (result = ACCEPTED veya DENIED)`.
6. `_ack_isle()` → `komut_sonucu` sinyali.
7. `ana_pencere.py → _komut_sonucu()`: **sadece kabul edildiyse** `harita.hedef_ayarla()` çağrılır.
8. 3 saniye içinde cevap gelmezse bekçi "Zaman aşımı" bildirir.

---

## 6. Dosya dosya rehber (okuma sırası)

Bu sırayla oku; her dosya bir öncekinin üstüne kurulu:

| Sıra | Dosya | Odaklan | Öğreneceğin kavram |
|---|---|---|---|
| 1 | `config.py` | Hangi ayarlar var? | Sabitler, bağlantı adresleri |
| 2 | `core/telemetri.py` | Hangi veriler tutuluyor? | `@dataclass`, `@property` |
| 3 | `araclar/deneme_ucak.py` | Uçak ne gönderir, neye cevap verir? | MAVLink mesajları (karşı taraftan bakış) |
| 4 | `core/mavlink_worker.py` | `run()` döngüsü, `_mesaji_isle`, `_ack_isle` | QThread, Signal, Queue, Lock, MAVLink |
| 5 | `core/sunucu_worker.py` | `_telemetri_paketi`, `_telemetri_gonder` | REST, JSON, requests.Session |
| 6 | `deneme_sunucu/deneme_sunucu.py` | Sunucunun beklediği formatlar | Flask (Express.js benzeri) |
| 7 | `ui/komut_paneli.py` | Butonlar sinyal yayınlıyor, iş yapmıyor | Widget, layout, lambda tuzağı |
| 8 | `ui/telemetri_paneli.py` | İki güncelleme fonksiyonu | QFormLayout, QPainter ile çizim |
| 9 | `ui/harita.py` | Koordinat dönüşümü, karo indirme | Web Mercator, asenkron HTTP |
| 10 | `ui/ana_pencere.py` | `_sinyalleri_bagla`, `_komut_sonucu`, `_kamikaze_baslat` | Her şeyin nasıl birleştiği |
| 11 (S2) | `core/rota_planlayici.py` | `kacis_rotasi_hesapla` | Geometri: teğet, yay, yerel koordinat |
| 12 (S2) | `core/kilitlenme_izleyici.py` + `ui/kilitlenme_paneli.py` | Klasör izleme, JSON okuma | QTimer, dosya işlemleri |
| 13 (S2) | `ui/baglanti_penceresi.py`, `ui/hss_penceresi.py` | Diyalog pencereleri | QDialog, QSettings |

---

## 7. 2026 videosundaki özellikler → kodda nerede?

| Videodaki ifade | Bu projede | Dosya / fonksiyon |
|---|---|---|
| "Python ve Qt ile geliştirilmiş, MAVLink kullanıyor" | ✅ | Tüm proje |
| "Otopilot, görüntü işleme ve sunucu verileri ayrı iş parçacıklarında" | ✅ 3 ayrı thread | `MavlinkWorker`, `SunucuWorker`, `KameraWorker` |
| "Uçuş verisi saniyede 10 kez, batarya saniyede 1 kez" | ✅ | `ana_pencere.py → _zamanlayicilari_kur` |
| "OpenStreetMap, harici tarayıcı yok" | ✅ (QPainter ile, Qt Location yerine) | `ui/harita.py` |
| "Rota harita üzerinden sağ tıkla değiştirilebilir" | ✅ | `harita.py → contextMenuEvent` |
| "İHA komutu reddederse hedef işareti değişmez" | ✅ | `ana_pencere.py → _komut_sonucu` |
| "Kısayol tuşları ve renk temaları özelleştirilebilir" | ✅ (config.py'den) | `config.KISAYOLLAR`, `ui/temalar.py` |
| "Kamera veya harita paneli öne çıkarılabilir" | ✅ | `_panel_degistir` (Ctrl+M) |
| "QR koordinatı sunucudan tek tuşla çekilir" | ✅ | `sunucu_worker.py → _qr_cek` |
| "Dört ayrı güvenlik aşaması" | ✅ | `ana_pencere.py → _kamikaze_baslat` |
| "Dalış tek tuşla iptal, güvenli irtifaya" | ✅ | `_kamikaze_iptal` (Ctrl+K) |
| "Sunucuya JSON gönderir, dönen veriler eşzamanlı görüntülenir" | ✅ | `_telemetri_gonder` → rakipler haritada |
| "Widget'lar özelleştirilebilir" | ✅ (S2) telemetri alanları ekle/çıkar/sırala | `ui/telemetri_paneli.py` |
| "Kilitlenme anı canlı görüntüyle aktarılır, YOLOv8" | ⚠️ (S2) Jetson'ın kayıt dosyaları okunup gösteriliyor; YOLO Jetson'da | `kilitlenme_izleyici.py` |
| "HSS bölgesinde Jetson optimal bypass rotası oluşturur" | ✅ (S2) kaçış rotası YKİ'de hesaplanıp uçağa yükleniyor | `rota_planlayici.py` |
| "Jetson arızası / 10 sn iletişim kaybında fallback" | ⚠️ Sadece uyarı (3 sn) | Uçak tarafında: ArduPilot failsafe parametreleri |

---

## 8. Bu sade sürümde neler eksik?

Ekiple konuşurken bunların farkında olmak önemli:

- **Görüntü işleme yok.** Kilitlenme (YOLO + takip) ve QR okuma Jetson'da çalışır. Sürüm 2 sadece Jetson'ın yazdığı `lock_event_*.json` dosyalarını okuyor; gerçek uçuşta bu dosyaların YKİ'ye nasıl geleceği (ağ paylaşımı, UDP vb.) ekiple konuşulmalı.
- **Kamikaze dalışı yok.** Arayüz sadece uçağı QR'a yönlendiriyor. 45° dalış, okuma ve çıkış Jetson + Pixhawk tarafında.
- **Saat:** (S2) GPS saati varsa o kullanılıyor; yoksa bilgisayar saatine düşüyor.
- **Kamikaze bilgisi sunucuya gönderilmiyor** (`/api/kamikaze_bilgisi`). Kilitlenme bilgisi (S2) gönderiliyor.
- **Kaçış rotası basit:** daireleri tek tek dolaşıyor; iç içe geçen HSS'ler veya rüzgâr/dönüş yarıçapı hesaba katılmıyor.
- **Sunucu API'si geçmiş yıllara benzetildi.** Güncel şartnamedeki doküman esas alınmalı.
- **Harita karoları internetten iniyor.** Sahada internet yoksa önceden önbelleğe alınmalı (önbellek klasörü: `harita_onbellek/`).

---

## 9. Kendini geliştirmek için alıştırmalar

Kolaydan zora:

1. **Yeni veri:** `VFR_HUD` içindeki `climb` (tırmanma hızı) alanını telemetri paneline ekle. (`telemetri.py` → `mavlink_worker.py` → `telemetri_paneli.py`)
2. **Uyarı:** Batarya %20'nin altına düşünce log'a bir kez kırmızı uyarı yaz ve sesli bip çal (`QApplication.beep()`).
3. **Yeni buton:** "İzi Temizle" ve "Haritayı Eve Ortala" butonları ekle.
4. **Sunucuya kamikaze bilgisi:** Kamikaze yaklaşması kabul edildiğinde başlangıç zamanını kaydet, iptal/bitişte `/api/kamikaze_bilgisi`'ne JSON gönder (2025 raporundaki format).
5. **HOME_POSITION:** Ev konumunu uçağın gönderdiği `HOME_POSITION` mesajından al.
6. **Ayarlanabilir arayüz:** Panelleri `QDockWidget`'a çevir (sürükle-bırak taşınabilir), düzeni `QSettings` ile kaydet.
7. **HSS kaçınma (zor):** Uçak bir HSS dairesine 50 m yaklaşırsa dairenin teğetinden geçen bir ara nokta hesapla ve `konuma_git` ile gönder. Önce sadece hesaplanan noktayı haritada yeşil çizgiyle göster.
8. **Jetson simülasyonu (zor):** Ayrı bir script, UDP ile `{"kilitlendi": true, "hedef_takim": 3}` gibi mesajlar göndersin; arayüz bunu dinleyip ekranda göstersin.

---

## 10. Sık karşılaşılan hatalar

| Belirti | Olası sebep | Çözüm |
|---|---|---|
| "HEARTBEAT gelmedi" / "Bağlantı açılamadı" (TCP) | Deneme uçağı çalışmıyor ya da adres yanlış | Önce deneme uçağını başlat, adresin `tcp:127.0.0.1:5762` olduğunu kontrol et |
| `WinError 10013` (UDP) | Başka bir program (Mission Planner?) portu tutuyor | TCP adresini kullan ya da diğer programı kapat |
| Komutlar "Zaman aşımı" (UDP) | Windows'ta UDP'de komutlar uçağa ulaşmıyor | TCP'ye geç: `tcp:127.0.0.1:5762` |
| Mission Planner da bağlıyken komutların bir kısmı "Zaman aşımı" | Sürüm 2.3 öncesi: pymavlink hedefi Mission Planner'ın heartbeat'ine çevirebiliyordu | Sürüm 2.3'te düzeltildi (`_mesaji_isle`) |
| Mini YKİ'de uçak havalimanında değil, Erzurum şehir merkezinde | `baslat.bat` deneme uçağını da açtı; o da 5762'yi kullanıyor | `baslat_mission_planner.bat` ile aç |
| `baslat_mission_planner.bat` "Simülasyon dosyası bulunamadı" diyor | Mission Planner simülasyon dosyalarını henüz indirmedi | Mission Planner'da SİMULASYON → Plane'i bir kez çalıştır |
| Harita gri ızgara | İnternet yok veya OSM erişilemiyor | Normal; uçak yine çizilir. İnternetteyken bölgeyi gezip önbelleğe al |
| "Sunucuya ulaşılamıyor" | Deneme sunucusu çalışmıyor | 1. pencereyi kontrol et |
| `ModuleNotFoundError: PySide6` | Sanal ortam aktif değil | `.\venv\Scripts\Activate.ps1` |
| Kamera paneli "OpenCV yüklü değil" | opencv-python kurulmamış | `pip install opencv-python` |
| Kontrol listesi yeşil ama uçak **ARM olmuyor**; kayıtta `✘ ARM: Reddedildi (MAV_RESULT_FAILED)` ve `PreArm: DO_LAND_START set and RTL_AUTOLAND disable(d)` | Rotada **iniş dizisi** (DO_LAND_START; Sürüm 3'ün "İniş dizisi ekle"si) var ama uçakta `RTL_AUTOLAND = 0`. ArduPlane bu durumda ARM'ı reddeder | Mission Planner → Config → Full Parameter List → `RTL_AUTOLAND = 3` → Write Params (simülasyonda kalıcıdır; gerçek uçakta da yapın). Komuta (Sürüm 4.1) bunu kendisi görür ve tek tuşla düzeltir. `3` = sadece pas geçme: RTL eskisi gibi eve dönüp tur atar, "İnişe Geç" çalışır |

---

## ARES Komuta (Sürüm 4) — `baslat_komuta.bat`

Yarışma günü için tasarlanmış komuta arayüzü. Sürüm 3'ün her şeyini (harita, kamera, HUD, rota planlama, iniş, HSS kalkanı, kamikaze, sınır, gece / gün ışığı teması) miras alır ve çevresine Savaşan İHA'ya özel bir **komuta kabuğu** ekler. **Eski arayüz, Sürüm 3 ve ARES Taktik taslağı değişmedi.** Yeni dosyalar: `ui/komuta_v4.py`, `ui/komuta_parcalari.py`, `core/canli_kilitlenme.py`, `core/skor_tahmini.py`, `core/komuta_taktik.py`, `core/mavlink_kopru.py`, `araclar/deneme_jetson.py`, `baslat_komuta.bat`, `baslat_komuta_ucak.bat` (kilitlenme sesi `ui/sesler/kilit_tamam.wav` ilk açılışta kendisi üretilir). Eski dosyalara yapılan küçük ekler sadece Komuta açılınca devreye girer (aşağıda).

**Başlatma:** `baslat_komuta.bat` çift tık → simülasyon açık değilse Erzurum Havalimanı'nda başlar, deneme sunucusu ve Jetson taklidi açılır, Komuta açılıp simülasyona kendiliğinden bağlanır (TCP 5762). Mission Planner / QGroundControl kuruluysa "açılsın mı?" diye sorar (8 sn içinde cevap yoksa açmaz). Simülasyonda MP 5760, QGC 5763 portundan bağlanır. Komuta herhangi bir sebeple açılamazsa hata `kayitlar/komuta_hata.log` dosyasına yazılır ve Sürüm 3 açılır: yer istasyonsuz kalınmaz.

**Gerçek uçak / yarışma günü:** `baslat_komuta_ucak.bat` → simülasyon ve deneme programları açılmaz, sadece Komuta açılır; bağlantı "Ayarlar..." (telsizin COM portu) → "MAVLink Bağlan". MP / QGC köprüsü açık gelir: QGroundControl kendiliğinden bağlanır, Mission Planner'da UDP → BAĞLAN → 14551.

```
┌ ARES KOMUTA │ HAZIRLIK ▸ KALKIŞ ▸ GÖREV ▸ KAMİKAZE ▸ DÖNÜŞ · "şimdi ne yapmalı" │ MAVLink · Sunucu · Jetson · Köprü · Saat ┐
│ sekmeler │            HARİTA / KAMERA / HUD            │ KİLİT KADRANI (0 → 4 sn)        │
│ (Uçuş,   │                                             │ TAKTİK RADAR · ⚠ tehdit · KAÇIN │
│  Görev…) │                                             │ HEDEF ADAYLARI                  │
├ PUAN / CEZA TAHMİNİ: Kilit · Kamikaze · HSS · Sınır · Elle geçiş · Otonomi · Telemetri · FTP │ TAHMİNİ PUAN ┤
└ OLAY ŞERİDİ: uçuşun zaman çizelgesi                                                                       ┘
```

| Parça | Ne yapar | Fikir nereden | Kod |
|---|---|---|---|
| Evre şeridi | Uçuşun evresini telemetriden bulur (HAZIRLIK ▸ KALKIŞ ▸ GÖREV ▸ KAMİKAZE ▸ DÖNÜŞ) ve yanında **o an ne yapılmalı** yazar: "Takım 3 kamerada — 4 sn tut", "⚠ Takım 4 bize kilitlenebilir — F5 KAÇIN", "Tırmanış 40 m — güvenli irtifada AUTO" | KTR raporlarındaki görev akışı ekranları | `EvreSeridi`, `evre_bul`, `_evre_ve_ipucu` |
| Durum çipleri | MAVLink · Sunucu (son başarılı telemetrinin yaşı; 10 sn kesinti = ihraç) · Jetson (Hz / KİLİTLİ) · MP / QGC köprüsü · sunucu saat farkı. Fareyle üstüne gel: açıklama | — | `DurumCipleri`, `_cipler` |
| Kilit kadranı | Jetson'dan **canlı** kilit süresi: 0 → 4 sn halkası, hedef takım, en iyi süre, kilit sayısı, Jetson mesaj hızı, Jetson saat farkı | ALGAN (Locking Time / Best Locking Time) | `KilitKadrani`, `core/canli_kilitlenme.py` |
| Canlı kilit → sunucu | Kilit sürerken sunucuya giden telemetride `iha_kilitlenme = 1` ve hedef dörtgeni gider (eskiden hep 0). 4 sn dolunca kilitlenme paketi dosya beklenmeden gider; Jetson'ın dosyası da gelirse **bir kez** sayılır. Aynı İHA'ya üst üste kilitlenme ve 4 sn'den kısa kayıt gönderilmez (hatalı kilitlenme cezasına karşı). `otonom_kilitlenme` kilit boyunca uçağın gerçek moduna göre | Şartname | `_kilitlenme_geldi`, `core/sunucu_worker.py` |
| Taktik radar | Burnumuz yukarıda. Kırmızı = **bize kilitlenebilir** (biz onun kamera konisindeyiz), yeşil = bizim konimizde, gri = tekrar sayılmaz. Rakiplerin arkasında son ~10 sn'lik izi (nereden geldi, dönüyor mu). Tekerlek: menzil (150 m – 2 km), tık: hedef seç | GÖK-TEK (sanal rakip radarı) | `TaktikRadar` |
| KAÇIN (F5) | En yakın tehdidin konisinden **en kısa dönüşle** çıkaran, HSS'ye girmeyen, sınırdan çıkmayan noktaya GUIDED (irtifa da değişir). Kamikaze sırasında çalışmaz. Sonra görev için AUTO | RACLAB GRIFFIN ("İHA'ya Kilitlenildi" + "Kaçın") | `_kacin`, `core/komuta_taktik.py → kacis_noktasi` |
| Hedef adayları | Rakipler kilitlenmeye uygunluk sırasıyla: önce kameramızın konisindekiler, sonra burnumuza yakın ve yakın olanlar. Tık: haritada "HEDEF T3" halkası · çift tık / **Hedefe Yönel**: GUIDED | KOUSTECH ("Olası Kilitlenilebilecek Takımlar") | `hedef_adaylari`, `_hedefe_yonel` |
| Puan / ceza tahmini | Kilitlenme, kamikaze, HSS (iniş geri sayımı), sınır (çıkış sayısı, dışarıda geçen süre), elle moda geçiş (3 hak), otonomi %, telemetri kaybı, **FTP 10 dk geri sayımı** (videoyu yükleyince "FTP ✔") ve TAHMİNİ PUAN | KOUSTECH ("Görüntü Kaydı Takip") | `core/skor_tahmini.py`, `PuanPanosu` |
| Olay şeridi | Uçuşun zaman çizelgesi: kilitlenme, kopan kilit, HSS, sınır, mod değişimi, tehdit, KAÇIN, kamikaze, rota eşitleme. Fareyle üstüne gel: ne oldu | — | `OlaySeridi` |
| Kamikaze bildirimi | Görev sekmesinde: QR metni (Jetson okuyunca kendiliğinden dolar, okunamazsa elle), dalış başlangıç / bitiş zamanı (YKİ'nin kamikaze sırasından kendiliğinden, ya da "Şimdi"). Dalış bitince `/api/kamikaze_bilgisi` kendiliğinden gider | Şartname | `_kamikaze_kutusunu_kur`, `_kamikaze_izle` |
| Sunucu saati | Sunucu saat farkı her telemetri cevabıyla ölçülür (gidiş-dönüş süresinin yarısı düzeltilerek); kilitlenme ve kamikaze zamanları sunucu saatine çevrilip gider. Jetson saati ayarsız olsa bile (Jetson ↔ bilgisayar farkı ayrıca ölçülür) | GÖK-TEK (sunucu saatiyle kalibrasyon) | `_saat_farki_olc`, `CanliKilitlenme.saat_farki` |
| HSS yoklaması | Sunucudaki HSS'ler 5 sn'de bir sessizce yoklanır; yeni duyuru: uyarı + olay şeridi, kalkan yeni bölgelerle çalışır | Şartname | `hss_yoklama_sn`, `_hss_geldi` |
| MP / QGC köprüsü | ☰ Diğer → **MP / QGC köprüsü** (başlatıcıda MP / QGC'yi açarsan kendiliğinden): uçaktan gelen MAVLink QGroundControl'e (UDP 14550, kendiliğinden bağlanır) ve Mission Planner'a (UDP 14551) aktarılır, onların komutları uçağa iletilir (MAVProxy `--out` gibi). Gerçek uçakta **tek telsizle üç yer istasyonu** | — | `core/mavlink_kopru.py` |
| Rota eşitleme | MP ya da QGC uçağa rota / sınır yükleyince Komuta yeniden çeker: köprüden geçen kabul cevabından (MISSION_ACK) ya da uçağın her saniye yolladığı rota kimliğinden / öğe sayısından (MISSION_CURRENT) anlar. Kendi yüklemelerimiz sayılmaz | — | `dis_gorev_degisti`, `_gorevi_esitle` |
| Sesli uyarı | Uçuşta yeni kırmızı uyarıda ve yeni tehditte siren, sarıda bip; kilitlenme tamamlanınca kısa iki notalı "tamam" sesi. Yerde (DISARM) siren çalmaz. ☰ Diğer'den kapatılır | — | `ui/ses.py`, `_ses_cal` |
| Uçuş özeti | DISARM olunca: süre, otonomi, kilitlenmeler, kamikaze, puan / ceza kalemleri ve olay şeridi `kayitlar/ucus_ozeti_*.txt` dosyasına (debrief ve rapor için). ☰ Diğer → **Son uçuş özeti** | — | `_ucus_ozeti_yaz` |

Kısayollar: **F5** KAÇIN · **F6** taktik paneli gizle / göster · **F12** ekran görüntüsü (`kayitlar/ekran_*.png`, rapor için) · **F1** yardım (Sürüm 3'ün kısayolları aynen). Bütün yeni parçalar gece ve beyaz gündüz temasına uyar.

**Jetson ekibi için (canlı kilit mesajı):** UDP **14650** (`config.JETSON_UDP_PORTU`), saniyede ~10 küçük JSON. Biçim `core/canli_kilitlenme.py` başında; en kısası:

```python
import json, socket, time
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.sendto(json.dumps({"kilitli": 1, "zaman": time.time(), "hedef": [cx, cy, w, h], "takim": 5}).encode(),
         ("YKI_BILGISAYARININ_IP_ADRESI", 14650))
```

ARES Taktik taslağının paketi (`{"kilit": 1, "sure": 2.7, "merkez_x": …}`) de olduğu gibi anlaşılır. Deneme için `araclar/deneme_jetson.py` (başlatıcı açar; simülasyondaki rakip kameramızın konisine girince kilit yollar). **Windows Güvenlik Duvarı** ilk açılışta Python için izin sorarsa "Özel ağlar"a izin verin; yoksa Jetson mesajları gelmez.

**Eski dosyalara yapılan ekler** (hepsi sadece Komuta açılınca devrede; Sürüm 2 / 3 aynı çalışır): `main.py` (`--v4` ve güvenlik ağı), `baslat_mission_planner.bat` (`--v4` ile çağrılınca Jetson taklidini açar), `core/sunucu_worker.py` (kilit bilgisi kaynağı, saat farkı, kamikaze bildirimi, HSS yoklaması; varsayılanları kapalı), `ui/harita_v3.py` (seçili hedefin halkası), `config.py` (12. bölüm: Jetson portu, köprü hedefleri, `KURAL_*` puan / ceza değerleri).

**Doğrulanması gerekenler:** Puan / ceza değerleri (`config.py → KURAL_*`) ve sunucu alan adları **resmî değil**: açık kaynak bir 2026 sunucu simülatöründen alındı. Resmî şartname ve haberleşme dokümanıyla karşılaştırıp sadece `config.py`'de düzeltin. Tahmini puan hakemin puanı değildir, erken uyarıdır. KAÇIN ve Hedefe Yönel gerçek uçakta denenmeden önce SITL'de denenmeli.

**Nasıl denendi:** gerçek PySide6 6.8 ile (ekransız): davranış testi 33 adım, ekler testi 27 adım (rota eşitleme, ses, uçuş özeti, radar izi, F12, güvenlik ağı, eski paket biçimi, ARES Taktik taslağının hâlâ açılması), çekirdek testi 25 adım ve zorlama testi 413 adım (bütün sekmeler, iki tema, 6 pencere boyutu, bütün menü öğeleri, açılan her pencere, bozuk Jetson paketleri, radar / şerit fare olayları): yakalanmamış hata 0. Sürüm 3 duman testi (226 adım), ARES Taktik testleri ve eski çekirdek testleri de geçiyor. Çalışırken beklenmeyen bir hata olursa program kapanmaz; ayrıntı `kayitlar/komuta_hata.log` dosyasına yazılır.

## ARES Komuta 4.1 — Hakem Gözü · kanıt klibi · sistem sağlığı · ARM sorunu

Aynı başlatıcı (`baslat_komuta.bat`). Yeni dosyalar: `core/prearm.py`, `core/hakem_gozu.py`, `core/komuta_sunucu.py`, `core/kanit.py`, `core/saglik.py`, `ui/komuta_hakem.py`, `ui/komuta_kanit.py`. Değişenler sadece Komuta'nın dosyaları (`ui/komuta_v4.py`, `ui/komuta_parcalari.py`, `core/mavlink_kopru.py`, `core/canli_kilitlenme.py`, `araclar/deneme_jetson.py`) ve `config.py`'nin sonuna eklenen **13. bölüm**. **Sürüm 2, Sürüm 3 ve ARES Taktik taslağı değişmedi.**

| Parça | Ne yapar | Kod |
|---|---|---|
| **ARM sorunu** | Uçağın kendi arm öncesi kontrolleri (PreArm) artık **kontrol listesinde** ("Uçağın ARM kontrolleri") ve Uçuş sekmesinde **Türkçe ve çözümüyle**: "✘ ARM olmaz: Rotada iniş dizisi (DO_LAND_START) var ama RTL_AUTOLAND = 0 → RTL_AUTOLAND = 3 yapın…". ARM reddedilince sebepler kayda yazılır. Rotada iniş dizisi varken `RTL_AUTOLAND = 0` görülünce (bağlanınca okunur) bir kez sorar ve onayla **`RTL_AUTOLAND = 3`** yazar; uçağın cevabıyla doğrular. Her zaman: ☰ Diğer → **RTL_AUTOLAND'ı düzelt** | `core/prearm.py`, `_ucus_oncesi_durum`, `_hazirlik_yaz`, `_rtl_autoland_duzelt`, `parametre_ayarla` |
| **Hakem Gözü** | Her kilitlenme / kamikaze paketi gitmeden önce hakemin kurallarıyla denetlenir: 4 sn dolmuş mu, aynı İHA'ya üst üste mi, kilit boyunca otonom mu (500 / 50), paket bitişten en geç 2 sn sonra mı gidiyor, **hakem kilidi bizim telemetrimizde görecek mi** (bitişten 5 sn önce … 1 sn sonrası, 0,5 sn pay), kamikaze dalışı 100 m'nin üstünde mi başladı, QR boş mu, daha önce bildirildi mi. Beklenen puan ve sebepler **Hakem** sekmesinde (Ctrl+7) ve üstteki "Hakem" çipinde. ✘ olan kamikaze kendiliğinden gitmez; elle gönderimde sorar | `core/hakem_gozu.py`, `ui/komuta_hakem.py` |
| **Paket denetçisi** | Sunucuya giden her istek: uç nokta, HTTP kodu ve **anlamı** (204 biçim hatası, 400 değer hatası / telemetri 2 Hz'den sık, 401 oturum, 403 IP…), süre, kısa özet. Süzgeç, **uç nokta testi** (sadece GET: sunucu saati, QR, HSS — kilit / kamikaze POST'u deneme için asla gönderilmez), `kayitlar/hakem_*.jsonl` dışa aktarım (itiraz / rapor için). Şifre hiçbir yere yazılmaz | `core/komuta_sunucu.py` |
| **Kanıt klibi** | Sunucuya giden her kilitlenme için kamera görüntüsünden **kilitten 2 sn önce … bittikten 1 sn sonrası** MP4 (`kayitlar/kanit/`): sunucu saati, hedef vuruş alanı, Jetson'ın hedef dörtgeni, kilit çubuğu. `FTP_ACIK = True` ise FTP'ye yükler, sunucudaki boyutu kontrol eder ve **10 dk geri sayımını kendisi kapatır**. Kamera kapalıysa "Jetson'ın kaydını yükleyin" der. **Kanıtlar** düğmesi: klipler, FTP durumu, yeniden yükleme, klasörü aç. Jetson'ın uçaktaki kaydı esastır; bu klip yedek ve hızlı kanıt | `core/kanit.py`, `ui/komuta_kanit.py` |
| **Sistem sağlığı şeridi** | Puan panosunun üstünde: Jetson (mesaj hızı, işleme gecikmesi) · ısı · tespit FPS · video FPS · MAVLink (son HEARTBEAT, paket kaybı) · sunucu (gidiş-dönüş, sessiz kalma) · arayüz gecikmesi. Yeni kırmızıda kayıt + olay şeridi + bip (uçuşta). Eşikler `config.py → SAGLIK_*` | `core/saglik.py`, `SaglikSeridi` |

**Jetson ekibi için (sağlık bilgisi):** anlık kilit mesajına isteğe bağlı `"saglik"` alanı eklenir (saniyede bir yeter):

```python
import glob
def sicaklik():                       # en sıcak bölge, °C
    return max(int(open(y).read()) / 1000 for y in glob.glob("/sys/devices/virtual/thermal/thermal_zone*/temp"))
mesaj["saglik"] = {"sicaklik": sicaklik(), "fps": tespit_fps, "gecikme_ms": kare_isleme_ms,
                   "gpu": gpu_yuzde, "cpu": cpu_yuzde, "kisitlama": 0}   # gpu / cpu / kısıtlama: tegrastats'tan
```

Deneme: `python araclar/deneme_jetson.py --sicak` (Jetson'ın ısınıp kısıtlamaya girmesini taklit eder).

**Ayarlar (`config.py` 13. bölüm):** `KURAL_KILIT_PENCERE_*`, `KURAL_ORNEKLEME_PAYI_SN`, `KURAL_KILIT_GONDERIM_SN`, `KURAL_KAMIKAZE_MIN_IRTIFA_M` (Hakem Gözü) · `KOMUTA_TELEMETRI_HZ` (varsayılan `None` = 1 Hz aynen; 4 sn'lik kilit 1 Hz'de ancak 4-5 pakete sığar, hakem sınırda görebilir: haberleşme dokümanı izin veriyorsa `2`) · `RTL_AUTOLAND_ONERI = 3` · `KANIT_*` (klip süresi, boyutu, dosya adı `takim{takim}_kilit{no:02d}_{zaman}.mp4`, hedef vuruş alanı) · `FTP_*` (yarışmada verilen bilgiler; varsayılan kapalı) · `SAGLIK_*` eşikleri.

**Doğrulanması gerekenler:** Hakem Gözü'nün kuralları da **resmî değildir** (açık kaynak 2026 hakem simülatörünün yorumu); resmî şartname ve haberleşme dokümanıyla karşılaştırıp `config.py`'de düzeltin. Beklenen puan hakemin puanı değildir. FTP sunucusunun adı / klasör yapısı / dosya adı kuralı yarışmada öğrenilince `FTP_*` ve `KANIT_DOSYA_ADI` doldurulmalı. `RTL_AUTOLAND = 3` önce SITL'de denenmeli (RTL'de inmediğini, "İnişe Geç"in çalıştığını görün).

**Nasıl denendi:** gerçek PySide6 6.8 (ekransız) + sahte yarışma sunucusu (HTTP) + sahte FTP: çekirdek testi 49 adım (PreArm Türkçesi, parametre okuma / yazma / yeniden deneme, Hakem kuralları 1 Hz ve 2 Hz, kamikaze, sağlık eşikleri, sentetik kameradan klip, FTP boyut doğrulaması), pencere testi 57 adım (ARM reddi → Türkçe sebep → RTL_AUTOLAND önerisi → uçak kaydetti → "Uçuşa hazır"; Jetson UDP ile canlı kilit → Hakem Gözü → sunucu kabul → telemetri doğrulaması → kanıt klibi → FTP → geri sayım kapandı; 400 reddi denetçide; kamikaze 80 m / 130 m; sağlık şeridinde ısınma; Hakem sekmesi, dışa aktarım, Kanıtlar penceresi, kapanış). Önceki testlerin hepsi (Komuta davranış / ekler / çekirdek / zorlama 419 adım, Sürüm 3 duman 226 adım, ARES Taktik testleri) yine geçiyor; yakalanmamış hata 0.

## ARES Taktik (16 Kasım taslağı) — `baslat_ares.bat`

> Yarım kalan 16 Kasım çalışmasıdır; yerini yukarıdaki **ARES Komuta** aldı. Silinmedi, çalışır durumda bırakıldı.


Sürüm 3 arayüzünün her şeyi + Savaşan İHA müsabakasına özel katman. **Eski arayüz ve Sürüm 3 değişmedi**; bu sürüm onlardan miras alan yeni dosyalardır (`ares.py`, `ui/ana_pencere_v4.py`, `ui/taktik_v4.py`, `core/taktik.py`, `core/gorev_baglantisi.py`, `core/isciler_v4.py`). ARES Taktik açılamazsa hata `kayitlar/ares_hata.log` dosyasına yazılır ve Sürüm 3 açılır.

**Başlatıcı tek tıkla şunları açar:** simülasyon (Erzurum), deneme sunucusu, deneme görev bilgisayarı, kuruluysa Mission Planner ve QGroundControl, sonra ARES Taktik (simülasyona kendiliğinden bağlanır). Üçü aynı uçağa bağlanır: ARES 5762, Mission Planner 5760, QGroundControl 5763. MP / QGC'nin açılmasını istemiyorsan bat dosyasında `set DIGER_YKI=0` yap.

| Yeni | Ne yapar | Kod |
|---|---|---|
| Görev şeridi | Üst çubuğun altında: uçuşun aşaması (HAZIRLIK ▸ KALKIŞ ▸ AV ▸ KİLİT ▸ KAMİKAZE ▸ İNİŞ; telemetriden kendisi bulur), uçuş süresi ve kalan süre çubuğu, sayaçlar: KİLİT, KAMİKAZE, HSS'de geçen saniye, SINIR çıkışı, ELLE moda geçiş, OTONOM yüzdesi, görev bilgisayarı (GB), bağlı öteki yer istasyonları (MP/QGC), sunucu saat farkı, iniş sonrası video → FTP geri sayımı. Sığmayan sayaçlar ipucunda (fareyle üstüne gel). Yerdeyken (DISARM) en başta **HAZIR 9/13 · eksik: …** rozeti: uçuş öncesi kontrollerin kaçı tamam, ilk eksik ne. **Aşamaya tıklanır:** HAZIRLIK → uçuş öncesi kontrol listesi, AV / KİLİT / KAMİKAZE → Görev sekmesi, KALKIŞ / İNİŞ → Uçuş sekmesi | `ui/taktik_v4.py → GorevSeridi`, `core/taktik.py → CezaSayaci` |
| Taktik radar (F6) | Haritanın sol üstünde burun-yukarı ekran: rakipler bize göre nerede (saat yönü, mesafe, irtifa farkı), yeşil = bizim kamera konimizde, kırmızı = biz onun konisindeyiz; HSS ve sınır; kenarda saat çentikleri. Altındaki kutu: canlı kilit sayacı, **en kolay kilitlenilecek 3 rakip sıralı** (● konimizde · ⚠ biz onun konisindeyiz; saat yönü · mesafe · irtifa farkı) ve tehdit satırı | `TaktikRadar`, `core/taktik.py → hedefleri_sirala` |
| Canlı kilit | Görev bilgisayarı kilit sürerken UDP ile bildirir (port 14650, JSON; biçimi `core/gorev_baglantisi.py` başında). Radarın ortasındaki halka 0 → 4 sn dolar; **sunucuya giden telemetride `iha_kilitlenme` artık 1 olur** ve hedef kutusu doldurulur (eskiden hep 0 gidiyordu) | `core/gorev_baglantisi.py`, `core/isciler_v4.py` |
| KAÇIN (F8) | Bir rakip bize kilitlenebilecek konumdayken etkinleşir: uçağı rakibin kamerasından çıkaracak güvenli noktaya yollar (HSS'ye girmez, sınırdan çıkmaz, irtifa değiştirir). Tehdit 3 sn yoksa ve kaçıştan önceki mod AUTO idiyse göreve kendisi döner | `ana_pencere_v4.py → _kacin`, `core/taktik.py → kacis_noktasi` |
| Kamikaze bildirimi | Dalış bitince okunan QR metni ve dalış saatleri sunucuya gider (`/api/kamikaze_bilgisi`). Metin gelmediyse: ☰ Diğer → "Kamikaze: QR metnini elle bildir…" | `_kamikaze_bildir` |
| Otomatik HSS | Sunucudaki HSS bölgeleri 5 sn'de bir sessizce yoklanır; değişince harita güncellenir, "YENİ HSS DUYURUSU" uyarısı ve ses gelir | `_hss_otomatik_geldi` |
| MP / QGC eşitleme | Mission Planner ya da QGroundControl uçağa rota yükleyince ("Flight plan received") harita kendiliğinden güncellenir; şeritte kaç yer istasyonunun daha bağlı olduğu yazar | `_kayit_eklendi`, `MavlinkWorkerV4` |
| Sesli uyarı | Uçuşta (ARM) yeni kırmızı uyarıda siren, sarıda bip; yerde çalmaz (☰ Diğer'den kapatılır) | `ui/ses.py` |
| Uçuş özeti | DISARM olunca havada geçen süre, kilitlenme, kamikaze, HSS süresi, sınır çıkışı, elle geçiş ve otonomi oranı Kayıt sekmesine ve `kayitlar/ucus_ozeti_*.txt` dosyasına yazılır. Kısa bağlantı kesintisi sayaçları sıfırlamaz | `_ucus_ozeti_yaz` |
| Bağlantı rehberi | ☰ Diğer → **Bağlantı rehberi (Jetson · MP · QGC)…**: Jetson'ın paket yollayacağı adres (bu bilgisayarın IP'si) ve port, simülasyonda MP / QGC portları, gerçek uçakta tek telsizle üç yer istasyonu (Mission Planner aynalaması ya da MAVProxy) | `_baglanti_rehberi` |
| Kontrol listesi | Uçuş öncesi kontrol listesine "Görev bilgisayarı (canlı kilit)" maddesi eklendi | `_ucus_oncesi_durum` |

**Jetson ekibi için:** canlı kilit paketini göndermek 3 satır (`core/gorev_baglantisi.py` başındaki örnek). Simülasyonda aynı paketleri `araclar/deneme_gorev_bilgisayari.py` üretir (`deneme_kilitlenme.py` ile birlikte çalıştırma: kayıtlar iki kez yazılır).

**Doğrulanması gerekenler:** sayaç sınırları (elle geçiş 3, sınır çıkışı 3 / 10 sn, otonomi %75, FTP 10 dk) ve sunucu alan adları açık kaynak 2026 sunucu simülatöründen alındı; resmî şartname ve haberleşme dokümanıyla karşılaştırıp `core/taktik.py` ve `core/isciler_v4.py` içinde düzeltin. KAÇIN ve otomatik dönüş gerçek uçakta denenmeden önce SITL'de denenmeli.

**Nasıl denendi:** gerçek PySide6 ile (ekransız) pencere kuruldu; sahte uçak, rakipler, HSS, sınır, bozuk görev bilgisayarı paketleri, bütün sekmeler, iki tema, 5 pencere boyutu, bütün menü öğeleri ve açılan her pencere dahil 300'den fazla adım çalıştırıldı; yakalanmamış hata kalmadı. Eski arayüzün ve Sürüm 3'ün testleri de geçiyor. Çalışırken beklenmeyen bir hata olursa program kapanmaz, ayrıntı `kayitlar/ares_hata.log` dosyasına yazılır.
