# Mini YKİ (ARES Komuta)

Teknofest Savaşan İHA yarışması için yazdığım yer kontrol istasyonu. Python, PySide6 ve pymavlink kullanıyor. ArduPlane çalıştıran uçağa MAVLink ile bağlanıyor, yarışma sunucusuyla haberleşiyor ve Jetson görev bilgisayarından canlı kilitlenme bilgisini alıyor.

Proje eğitim ve geliştirme amaçlı. Yarışmada kullanmadan önce ekiple gerçek donanımda denenmesi gerekiyor. Sunucu haberleşmesini, puan ve ceza değerlerini, hakem kurallarını 2026 şartnamesi v1.4 ve Haberleşme Dokümanı 2026 ile karşılaştırdım. Programın gösterdiği puan bir tahmin, hakemin vereceği puan değil.

## Özellikler

### Uçuş ve görev

- Uçak, rota, HSS bölgeleri, yarışma sınırı, rakipler ve QR hedefi aynı haritada görünür. Harita ile kamera görüntüsünün yeri değiştirilebilir.
- HUD'da hız ve irtifa şeritleri, pusula, otopilotun hedefleri, stall ve aşırı yatış uyarıları var.
- Pencerenin solundaki irtifa çubuğu hakemin verdiği en düşük ve en yüksek irtifayı (`parametreler.ini` → `[ucus]`) ve 100 m kamikaze çizgisini gösterir. Uçak bu aralığın dışına çıkınca uyarı verir ve sınır ihlali cezasını tahmine ekler.
- Rota haritaya tıklanarak çizilir. Kalkış ve sabit kanat iniş dizisi eklenebilir, `.waypoints` dosyası açılıp kaydedilebilir, rota uçağa yüklenip uçaktan çekilebilir. Yarışma sınırı (geofence) için de aynısı geçerli.
- HSS kalkanı, otonom modlarda uçak HSS bölgesine yaklaşınca kaçış rotası hesaplayıp uçağı bölgeden uzak tutar.
- Kamikaze dalışı hizalanma, 45° dalış ve çıkış adımlarıyla yapılır. Şartnamedeki güvenlik kuralları dalıştan önce denetlenir.
- Uçuş öncesi kontrol listesi var. Uçağın PreArm mesajları Türkçe açıklama ve çözüm önerisiyle gösterilir.
- ArduPilot'un sık gönderdiği mesajlar olay kaydında Türkçeye çevrilir.
- Sol altta EKF (konum tahmini) ve titreşim durumu, QGroundControl ve Mission Planner'daki eşiklere göre gösterilir.
- Uçağın SD kartındaki `.bin` logları listelenip `kayitlar/ucak_loglari/` klasörüne indirilebilir. Telsiz paket kaybederse eksik parçalar yeniden istenir. Bu işlem yalnızca DISARM'da yapılır.
- Parametreler penceresinde uçağın bütün parametreleri okunur, aranır, değiştirilir ve uçağa yazılır. Değişen değerler sarı görünür, yazmadan önce onay istenir.
- ☰ Diğer menüsünden uçağın parametreleri `.param` dosyasına kaydedilip geri yüklenebilir. Yüklemeden önce farklar gösterilir. Mission Planner ve QGC'nin parametre dosyaları da açılır.
- `kayitlar/` klasörüne olay kaydı (`yki_*.log`), ham MAVLink kaydı (`mavlink_*.tlog`, Mission Planner veya QGC ile oynatılabilir), telemetri CSV'si, hakem kaydı, uçuş özeti ve müsabaka videosu yazılır.

### Yarışma

- Üstteki evre şeridi (Hazırlık, Kalkış, Görev, Kamikaze, Dönüş) o an ne yapılması gerektiğini söyler.
- Canlı kilit kadranı, taktik radar ve hedef adayları var. KAÇIN düğmesi uçağı rakibin kamera görüş alanından çıkarır.
- Puan ve ceza tahmini canlı hesaplanır. Üst çubuktaki "Kalan" sayacı 15 dakikadan geri sayar.
- Hakem Gözü her kilitlenme ve kamikaze paketini sunucuya göndermeden önce kurallara göre denetler. Kararlar ve sunucu istekleri DISARM'da ve program kapanırken `kayitlar/hakem_*.jsonl` dosyasına yazılır.
- Sunucuya bağlanınca uç noktalar kendiliğinden test edilir, sonuç Uçuş Öncesi Kontrol listesinde görünür.
- Müsabaka videosu ARM'dan DISARM'a kadar tek parça kaydedilir. Sağ üstte milisaniyeli sunucu saati, kilitlenme sırasında #FF0000 dörtgen bulunur ve dosya şartnamedeki gibi adlandırılır. Müsabaka bitince 10 dakikalık FTP geri sayımı başlar, istenirse video kendiliğinden yüklenir.
- Her kilitlenmenin kısa bir klibi iç inceleme için ayrıca kaydedilir.
- Bağlantıların durumu üst çubukta görünür. Jetson ısısı, tespit hızı, video ve arayüz gecikmesinde sorun olursa alt şeritte uyarı çıkar.

### Bağlantı

- TCP, UDP ve seri port ile bağlanılabilir. Paket kaybı ve mesaj sıklığı (Hz) ekranda görünür.
- Uçak cevap vermezse program yeniden dener ve sebebi kayda yazar. Sunucu oturumu düşerse yeniden giriş yapar ve kilit ya da kamikaze paketini bir kez daha gönderir. Arayüz donarsa uyarı verir.
- Uçuş Öncesi Kontrol'de YKİ ve kumanda kaybı emniyet ayarları (`FS_GCS_ENABL`, `THR_FAILSAFE`) ile Windows güvenlik duvarı da denetlenir.
- MP / QGC köprüsü sayesinde tek telsizle Mission Planner ve QGroundControl de aynı uçağa iki yönlü bağlanır. Onların yüklediği rota ve sınır ARES Komuta'ya kendiliğinden gelir.
- Çevrimdışı harita (önbellek ve `.mbtiles`), gece ve gündüz teması, sesli uyarılar var.

## Aralık 2026 değişiklikleri

Hepsini Erzurum konumunda ArduPlane SITL ile denedim.

- Uçuş sekmesindeki mod listesi artık uçağın desteklediği bütün modları uçaktan alıyor (MANUAL, FBWA, FBWB, CRUISE, AUTO, GUIDED, LOITER, RTL, TAKEOFF, AUTOLAND, CIRCLE, ACRO vb.) ve her modun yanında ne yaptığı yazıyor. O anki mod listenin üstünde görünüyor.
- ArduPlane `DO_CHANGE_SPEED` komutunu yalnızca GUIDED'da ve uçarken AUTO'da kabul ediyor, diğer modlarda ve yerde reddediyordu. "Hızı ayarla" artık `AIRSPEED_CRUISE` parametresini yazıyor, uçak AUTO ya da GUIDED'daysa ayrıca anlık hız komutu gönderiyor. Kutu uçaktaki değerle açılıyor ve `AIRSPEED_MIN` ile `AIRSPEED_MAX` arasında bir değer kabul ediyor. Altında seyir hızı, hava hızı ve yer hızı ayrı ayrı yazıyor.
- Telemetri kutusundaki "Hedef hız", ArduPlane'in cm/s gönderdiği hız hatasını m/s sanıyordu (yerde 1536 m/s görünüyordu). Düzeltildi.
- İrtifa çubuğundaki 100 çizgisi kalkış irtifası sanılıyordu, oysa kamikaze dalışının en düşük irtifası. Artık yanında K100 yazıyor. Rotada varsayılan irtifa 80 m, kalkış öğesi en fazla 50 m (`config.py`).
- Rota irtifası 30–150 m dışında girilemiyor. Yeni uçuş zarfı denetimi (`src/core/ucus_zarfi.py`) dönüş yarıçapını `R = V²/(g·tanφ)` ile hesaplıyor, köşeleri ve en fazla 8° tırmanma/alçalma eğimini kontrol ediyor. Uyarılar Rota sekmesinde ve "Uçağa Yükle" onayında çıkıyor. MP'den deniz seviyesine göre irtifalı öğeler gelirse de uyarı veriyor.
- SITL uçağı `ROLL_LIMIT_DEG = 65` yüzünden dönüşlerde 62°'ye kadar yatıyordu. Bağlanınca bu uyarılıyor. ☰ Diğer → Gerçekçi uçuş limitlerini uygula seçeneği 45° yatış, ±20/15° yunuslama ve 4 m/s tırmanma/alçalma sınırı yazıyor. Örnek rotadaki 90° köşeler ikişer 45° dönüşe bölündü.
- Radardaki rakip iz çizgileri kaldırıldı (`RADAR_IZ_GOSTER`).
- Haritada sağ tıkla rota noktası ve iniş noktası eklenebiliyor, iniş için yaklaşma yönü seçilebiliyor.
- Uçuş sekmesine KALKIŞ düğmesi ve irtifa kutusu eklendi. GPS, ev konumu, ARM engelleri, batarya ve kalkış yolu kontrol ediliyor, onaydan sonra `TKOFF_ALT` yazılıp TAKEOFF moduna geçiliyor ve uçak ARM ediliyor. Uçak kalkmazsa sebebi yazılıyor.
- Acil kurtarma eskiden uçağı tam altındaki noktaya 100 m'de gönderiyordu. Bu sert bir geri dönüşe yol açıyordu, uçak yüksekteyse alçaltıyordu, uçak yerdeyken bile gönderiliyordu. Şimdi uçak burnunun 250 m önündeki noktaya GUIDED ile gidiyor. Alçaktaysa 100 m'ye tırmanıyor, yüksekteyse irtifasını koruyor. Komut reddedilirse LOITER ve irtifa komutu gönderiliyor. Uçak havada değilse hiçbir şey gönderilmiyor.
- AUTOLAND düğmesi ArduPlane 4.6 ve sonrasında AUTOLAND moduna geçiyor. Uçak kalkışta kaydettiği yönden kalkış noktasına iniyor. Eski sürümlerde iniş dizisi kullanılıyor.
- Mission Planner'ın yüklediği rota artık haritada gösteriliyor, harita rotaya göre yakınlaşıyor ve irtifa aralığı yazılıyor. Taslak boşsa rota Rota sekmesine kopyalanıyor, orada değiştirilip geri yüklenebiliyor. ARES Komuta'nın yüklediği rota MP'de Read ile görünüyor.
- Üst çubuktaki Uçuş sayacı uçak gerçekten havalanınca başlıyor (ARM, 5 m irtifa ve 8 m/s hız, 2 saniye boyunca) ve inişte duruyor. 15 dakikada durmuyor, saat:dakika:saniye olarak sayıyor. Son uçuşun süresi ekranda kalıyor.
- UDP bağlantısı 127.0.0.1'i dinlediği için dışarıdan veri gelmiyordu, artık 0.0.0.0 kullanılıyor. Her bağlantı türünün portu ayrı hatırlanıyor, köprü portlarıyla (14550/14551) çakışma olursa uyarı çıkıyor. UDP gönder (udpout) seçeneği, IP ve baud denetimi, seri port listesini yenileme ve Bağlantıyı Dene düğmesi eklendi.

## Gereksinimler

| Bileşen | Not |
|---|---|
| İşletim sistemi | Windows 10 / 11 |
| Python | 3.11 (kurulumda "Add python.exe to PATH" işaretlenmeli) |
| Python paketleri | `requirements.txt` içinde: PySide6, pymavlink, requests, flask, pyserial. Kamera için `opencv-python` |
| Mission Planner | Simülasyon için gerekli, ArduPlane SITL dosyalarını o indiriyor (`Belgeler\Mission Planner\sitl\ArduPlane.exe`) |
| QGroundControl | İsteğe bağlı |

## Kurulum

1. Mission Planner'ı kurun ve SİMULASYON sekmesinden Plane'i bir kez çalıştırın. Simülasyon dosyaları bu adımda iniyor.
2. `baslat_komuta.bat` dosyasına çift tıklayın. İlk açılışta sanal ortamı (`venv`) oluşturup paketleri kurduğu için birkaç dakika sürebilir. Yarışma günü ayarları `parametreler.ini` dosyasında (bkz. [Yapılandırma](#yapılandırma)).

Elle kurmak için:

```powershell
cd C:\mini-yki
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt opencv-python
```

`Activate.ps1` hata verirse bir kez şunu çalıştırın: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

## Çalıştırma

`baslat_komuta.bat` simülasyon içindir ve her açılışta sıfırdan başlar. Açık kalmış eski simülasyonu kapatır, uçağı Erzurum Havalimanı'nda yerde ve DISARM durumda başlatır, uçaktaki eski rotayı ve sınırı siler. Deneme yarışma sunucusunu ve Jetson taklidini açar, ARES Komuta'yı ikisine bağlar. HSS ve QR bilgisi sunucudan kendiliğinden gelir. Mission Planner ve QGroundControl kuruluysa onları da açar ve köprüyü başlatır. Bunu istemiyorsanız dosyada `DIGER_YKI=0` yapın.

`baslat_komuta_ucak.bat` gerçek uçak ve yarışma içindir. ARES Komuta'yı, kuruluysa QGroundControl ve Mission Planner'ı açar. Bağlanmak için Ayarlar'dan telsizin COM portunu seçip MAVLink Bağlan'a basın. Uçaktaki rotaya dokunmaz.

İki başlatıcı da önceki oturumda çizilen sınırı geri getirmez.

Simülasyonun başlangıç konumu `baslat_komuta.bat` içindeki `KONUM` satırında (enlem, boylam, deniz seviyesinden yükseklik, burun yönü). Siirt Havalimanı için hazır satır dosyada yorum olarak duruyor.

Simülasyon görev çubuğundaki "SITL ArduPlane" penceresinde çalışır ve ARES Komuta kapanınca kapanmaz. `baslat_komuta.bat` sonraki açılışta onu kapatıp yeniden başlatır.

ARM tek başına uçağı kaldırmaz, MANUAL'da gazı kumanda verir. ARM'dan sonra AUTO'ya (rotanın başında KALKIŞ öğesi olmalı) ya da TAKEOFF'a geçin. Uçak kalkışta pist yönünde, KALKIŞ öğesinin irtifasına kadar düz tırmanır. Bu yol bir HSS bölgesinden geçiyorsa ARM'da Kayıt sekmesine ve Uçuş Öncesi Kontrol'e uyarı düşer, önerilen kalkış irtifası yazılır.

Uçaktaki rotayı silmek için Rota sekmesinde Uçaktakini Sil'e basın. Taslağı silmek için Temizle yeterli.

Komut satırından:

```powershell
venv\Scripts\python.exe src\main.py --v4 --baglan           # simülasyona kendiliğinden bağlanır
venv\Scripts\python.exe src\main.py --v4 --baglan --kopru   # köprüyü de açar
```

ARES Komuta açılamazsa hata `kayitlar/komuta_hata.log` dosyasına yazılır ve yedek arayüz açılır.

## Mission Planner ve QGroundControl ile birlikte kullanım

Üç yer istasyonu aynı uçağa bağlanır ve uçağa yüklenen rota, sınır, mod ve parametreleri üçü de görür.

Başlatıcılar QGroundControl ve Mission Planner'ı ARES Komuta ile birlikte açar (`araclar/diger_yki.py`). Telsize yalnızca ARES Komuta bağlanır. Köprü (☰ Diğer → MP / QGC köprüsü) uçaktan gelen her MAVLink mesajını iki programa aktarır, onların komutlarını da uçağa iletir. İki program da kendiliğinden bağlanır:

| Program | Port |
|---|---|
| QGroundControl | UDP 14550 |
| Mission Planner | UDP 14551 |

Mission Planner açılışta 14550'yi de dinlediği için QGC ile çakışır ve Windows paketi hangisine vereceğini seçemez. Bu yüzden başlatıcı önce QGC'yi, sonra MP'yi açar. MP kapalıyken onun ayar dosyasında (`Belgeler\Mission Planner\config.xml`, yedeği `config.xml.ares_yedek`) 14550 dinleyicisini kapatır.

Üst çubuktaki QGC ve MP düğmeleri o programı öne getirir, kapalıysa açar. Düğmedeki nokta yeşilse program köprü üzerinden uçağa bağlıdır.

Mission Planner veya QGroundControl uçağa rota ya da sınır yüklediğinde ARES Komuta bunu `MISSION_ACK` ve `MISSION_CURRENT` mesajlarından anlar ve yeni rotayı çeker. Ters yönde bu kendiliğinden olmaz, çünkü görev protokolünde uçak yer istasyonuna rotanın değiştiğini bildiremez. ARES Komuta rota yükledikten sonra MP'de Read, QGC'de Plan ekranında Download yapmak gerekir.

Simülasyonda MP ve QGC simülasyonun kendi portlarına da bağlanabilir: Mission Planner TCP `127.0.0.1:5760`, QGroundControl TCP `127.0.0.1:5763`.

## Jetson bağlantısı

ARES Komuta, Jetson'dan UDP 14650 portuna saniyede yaklaşık 10 canlı kilit mesajı bekler. Mesajın tam biçimi `src/core/canli_kilitlenme.py` dosyasının başında. En kısa örnek:

```python
import json, socket, time
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.sendto(json.dumps({"kilitli": 1, "zaman": time.time(), "hedef": [cx, cy, w, h], "takim": 5}).encode(),
         ("YKI_BILGISAYARININ_IP_ADRESI", 14650))
```

Mesaja `"saglik"` alanı eklenirse (sıcaklık, tespit FPS, işleme gecikmesi, GPU / CPU kullanımı) bu değerler sistem sağlığı şeridinde gösterilir.

Jetson'ın `kilitlenme_kayitlari/` klasörüne yazdığı JSON dosyaları da okunur. Aynı kilitlenme iki kez sayılmaz.

Windows Güvenlik Duvarı ilk açılışta Python için izin sorarsa Özel ağlar'a izin verin. Yoksa Jetson mesajları gelmez.

## Yapılandırma

Yarışma günü değişebilecek ayarlar proje klasöründeki `parametreler.ini` dosyasında. Not Defteri ile açılıyor, kod bilmek gerekmiyor.

| Bölüm | İçerik |
|---|---|
| `[takim]` | Takım numarası ve adı (müsabaka videosunun adında kullanılır) |
| `[sunucu]` | Yarışma sunucusunun adresi, kullanıcı adı, şifre, telemetri sıklığı (1–2 Hz) |
| `[ftp]` | Müsabaka videosunun yükleneceği FTP: açık mı, sunucu, port, kullanıcı, şifre, klasör |
| `[ucus]` | Hakemin bildirdiği en düşük ve en yüksek irtifa, müsabaka süresi |
| `[batarya]` | Kalkış için en düşük batarya, sarı ve kırmızı eşikler |
| `[jetson]` | Canlı kilit mesajlarının portu |
| `[video]` | Müsabaka videosu kaydı, canlı görüntü aktarımı |

Dosyayı kaydettikten sonra programı yeniden açın. Hatalı bir değer programı çökertmez, o ayar varsayılan değerinde kalır ve Kayıt sekmesinde uyarı çıkar. Dosya silinirse varsayılanlarla yeniden oluşturulur.

Teknik ayarlar `src/config.py` dosyasında, bunları yarışma günü değiştirmek gerekmiyor:

| Bölüm | İçerik |
|---|---|
| 1. MAVLink bağlantısı | Varsayılan adres, baud hızı, heartbeat ve komut zaman aşımları |
| 3. Yarışma sunucusu | `SUNUCU_URL`, kullanıcı adı, şifre, takım numarası |
| 4. Harita | Başlangıç konumu, karo kaynağı, önbellek klasörü |
| 5. Kamikaze | Dalış irtifaları ve güvenlik sınırları |
| 7. Kısayol tuşları | `KISAYOLLAR` |
| 9. HSS | Kaçış rotası ve HSS kalkanı ayarları |
| 12. ARES Komuta | Jetson portu, köprü hedefleri, KAÇIN mesafesi, `KURAL_*` puan ve ceza değerleri |
| 13. Hakem Gözü | Kilit ve kamikaze kuralları, kanıt klibi, sağlık eşikleri |

`parametreler.ini` ayarlarının varsayılanları da `config.py` içinde. Dosyadaki değerler bunların yerine geçer (`src/parametreler.py`).

## Kısayollar

| Tuş | İşlev |
|---|---|
| F1 | Kısayol yardımı |
| F2 / Ctrl+M | Harita ile kamerayı değiştir |
| F3 | Küçük pencereyi gizle / göster |
| F4 | HUD ve telemetri kutusunu gizle / göster |
| F5 | KAÇIN |
| F6 | Taktik paneli gizle / göster |
| F11 | Tam ekran |
| F12 | Ekran görüntüsü (`kayitlar/ekran_*.png`) |
| Ctrl+1 … Ctrl+7 | Uçuş, Görev, Rota, HSS, Sınır, Kayıt ve Hakem sekmeleri |
| Ctrl+K | Acil kurtarma (pull up) |
| Ctrl+R / Ctrl+L | RTL / LOITER |
| Ctrl+F | Uçağı takip et |
| Ctrl+T | Gece / gündüz teması |
| Ctrl+Z | Rota taslağında geri al |

ARM gibi tehlikeli komutlara bilerek kısayol konmadı.

## Proje yapısı

```
mini-yki/
├── baslat_komuta.bat          Simülasyonla çalıştırma
├── baslat_komuta_ucak.bat     Gerçek uçak / yarışma
├── parametreler.ini           Yarışma günü ayarları
├── requirements.txt
│
├── src/
│   ├── main.py                Giriş noktası
│   ├── config.py              Teknik ayarlar ve varsayılanlar
│   ├── parametreler.py        parametreler.ini'yi okur
│   │
│   ├── core/                  Arayüzden bağımsız kod
│   │   ├── mavlink_worker.py      Uçakla haberleşme thread'i, rota / sınır protokolü
│   │   ├── mavlink_kopru.py       MP / QGC köprüsü, rota eşitleme, parametre okuma / yazma, log indirme
│   │   ├── parametre_dosyasi.py   Uçak parametre yedeği (.param)
│   │   ├── sunucu_worker.py       Yarışma sunucusu thread'i
│   │   ├── komuta_sunucu.py       Sunucu paketlerinin denetimi
│   │   ├── canli_kilitlenme.py    Jetson'dan canlı kilit alma
│   │   ├── hakem_gozu.py          Gönderim öncesi kural denetimi
│   │   ├── skor_tahmini.py        Puan / ceza tahmini
│   │   ├── komuta_taktik.py       KAÇIN noktası, hedef adayları
│   │   ├── kanit.py               Müsabaka videosu, kanıt klibi, FTP
│   │   ├── saglik.py, prearm.py   Sistem sağlığı, PreArm açıklamaları
│   │   ├── ucak_sagligi.py        EKF ve titreşim değerlendirmesi
│   │   ├── diger_yki.py           QGroundControl / Mission Planner'ı açma, port çakışması
│   │   ├── ardupilot_mesajlari.py ArduPilot mesajlarının Türkçesi
│   │   ├── kamikaze.py            Kamikaze dalışı
│   │   ├── hss_kalkani.py         Otomatik HSS kaçışı
│   │   ├── rota_planlayici.py     Kaçış rotası ve sınır geometrisi
│   │   ├── gorev_dosyasi.py       Görev dosyası, iniş dizisi
│   │   ├── telemetri.py           Uçağın anlık durumu
│   │   └── kaydedici.py, kilitlenme_izleyici.py, tekrar_oynatici.py, rakip_analizi.py
│   │
│   └── ui/                    Arayüz
│       ├── komuta_v4.py           ARES Komuta ana penceresi
│       ├── komuta_parcalari.py    Evre şeridi, kilit kadranı, radar, puan panosu, irtifa çubuğu, uçak sağlığı
│       ├── log_penceresi.py, parametre_penceresi.py   Uçak logları, parametre düzenleme
│       ├── komuta_hakem.py        Hakem sekmesi
│       ├── komuta_kanit.py        Kanıt klipleri penceresi
│       ├── ana_pencere_v3.py      Temel arayüz (ARES Komuta bunun üstüne kurulu, yedek arayüz olarak da açılır)
│       ├── ana_pencere.py         Çekirdek pencere (bağlantı, komutlar, güvenlik)
│       ├── harita_v3.py, harita.py, gorunum_v3.py
│       ├── rota_duzenleyici.py, telemetri_paneli.py, komut_paneli.py, kamera_paneli.py, ...
│       └── ses.py, sesler/
│
├── araclar/
│   ├── deneme_jetson.py       Jetson taklidi (baslat_komuta.bat açar)
│   ├── diger_yki.py           QGroundControl ve Mission Planner'ı sırayla açar
│   ├── deneme_ucak.py         Basit MAVLink deneme uçağı (testlerde kullanılır)
│   ├── test_hss_kalkani.py, test_kamikaze.py
│   └── ses_uret.py            Alarm seslerini üretir
├── deneme_sunucu/
│   └── deneme_sunucu.py       Yarışma sunucusu taklidi (Flask, 127.0.0.1:5000)
│
├── kayitlar/                  Program çalışınca oluşur: olay, telemetri, MAVLink, hata kayıtları, videolar
├── kilitlenme_kayitlari/      Jetson'ın kilitlenme JSON'ları
└── harita_onbellek/           Harita karoları
```

## Mimari

```
┌─────────────── ANA THREAD (Qt olay döngüsü) ───────────────┐
│  Pencere, harita, HUD, zamanlayıcılar (100 ms / 1000 ms)    │
│      ▲ Qt Signal            │ queue.Queue        ▲ kilitli   │
└──────┼──────────────────────┼────────────────────┼ kopya ────┘
┌──────┴──── MAVLink worker (+ köprü) ─────────────┴──┐ ◄─ TCP / UDP / COM ─► Uçak
│  Mesaj oku → telemetriyi güncelle, komut gönder     │ ◄─ UDP 14550/14551 ─► QGC / MP
└─────────────────────────────────────────────────────┘
┌─────────── Sunucu worker ───────────────────────────┐ ◄─ HTTP / JSON ─► Yarışma sunucusu
┌─────────── Jetson alıcısı (UDP 14650) ──────────────┐ ◄─ UDP ─► Jetson
┌─────────── Kamera worker (isteğe bağlı) ────────────┐ ◄─ Kamera / video akışı
```

Arayüz worker'lara komutları `queue.Queue` ile gönderir. Worker'lar arayüze Qt `Signal` ile döner, çünkü arayüz elemanlarına yalnızca ana thread dokunabilir. Sürekli değişen veri `threading.Lock` ile korunur ve arayüz her seferinde bir kopyasını okur.

`core/` klasöründeki kod arayüzü bilmez, arayüz değişse de aynen kullanılabilir. Komutlar uçağın `COMMAND_ACK` cevabıyla doğrulanır. Haritada yalnızca uçağın kabul ettiği hedef gösterilir.

## Testler

```powershell
venv\Scripts\python.exe araclar\test_hss_kalkani.py
venv\Scripts\python.exe araclar\test_kamikaze.py
```

Jetson'ın ısındığı durumu denemek için: `venv\Scripts\python.exe araclar\deneme_jetson.py --sicak`

## Sorun giderme

| Belirti | Sebep | Çözüm |
|---|---|---|
| "Simülasyon dosyası bulunamadı" | Mission Planner SITL dosyalarını indirmemiş | Mission Planner → SİMULASYON → Plane'i bir kez çalıştırın |
| "5762 portunu bir Python programı tutuyor" | Elle açılmış `deneme_ucak.py` çalışıyor | O pencereyi kapatıp başlatıcı penceresinde bir tuşa basın |
| Açılışta uçak havada ya da eski rota duruyor, Kayıt'ta "Uçak ARM'da: önceki simülasyon hâlâ açık" | Eski simülasyon kapanmamış | "SITL ArduPlane" penceresini kapatıp `baslat_komuta.bat`'ı yeniden çalıştırın |
| "Mini YKİ'nin başka bir penceresi zaten açık" | Başlatıcı iki kez çalıştırılmış | Bütün ARES pencerelerini kapatıp başlatıcıyı bir kez çalıştırın |
| HEARTBEAT gelmiyor | Simülasyon kapalı ya da 5762'yi başka program tutuyor | "SITL ArduPlane" penceresini kapatıp `baslat_komuta.bat`'ı yeniden çalıştırın |
| Uçak ARM olmuyor, `DO_LAND_START set and RTL_AUTOLAND disabled` | Rotada iniş dizisi var ama `RTL_AUTOLAND = 0` | ☰ Diğer → RTL_AUTOLAND'ı düzelt (`RTL_AUTOLAND = 3` yazar) |
| QGroundControl köprüden bağlanmıyor | Köprü kapalı ya da MP, QGC'den önce açılıp 14550'yi almış | Köprüyü açın. MP'yi kapatıp üst çubukta önce QGC, sonra MP düğmesine basın |
| Jetson mesajları gelmiyor | Güvenlik duvarı Python'u engelliyor | Python için Özel ağlar izni verin |
| `WinError 10013` | Portu başka bir program tutuyor | O programı kapatın ya da TCP adresi kullanın |
| Harita gri | İnternet yok | Önbellekteki bölgeler yine görünür. Yarışma alanı için önceden `.mbtiles` hazırlayın |
| `ModuleNotFoundError: PySide6` | Sanal ortam kurulmamış | `baslat_komuta.bat`'ı çalıştırın ya da `pip install -r requirements.txt` |

## Doğrulanması gerekenler

- Puan ve ceza değerlerini (`src/config.py` → `KURAL_*`) şartname v1.4 Tablo 4 ile, sunucu adreslerini, alan adlarını ve HTTP kodlarını Haberleşme Dokümanı 2026 ile karşılaştırdım. Yeni sürüm çıkarsa yalnızca `src/config.py` ve `src/core/sunucu_worker.py` güncellenmeli.
- Canlı görüntü aktarımının biçimi ayrı bir dokümanla yayımlanacak. Aktarım yapılacaksa `parametreler.ini` → `[video]` bölümünde `canli_goruntu_aktarimi = evet` yapılmalı.
- Müsabaka videosu yer istasyonuna gelen kamera görüntüsünden kaydediliyor ve en az 640x480 olmalı. Görüntü bağlantısı zayıfsa Jetson'ın kendi kaydı aynı kurallarla hazırlanıp elle yüklenmeli.
- KAÇIN, Hedefe Yönel ve `RTL_AUTOLAND = 3` gerçek uçakta kullanılmadan önce SITL'de denenmeli.
- FTP bilgileri yarışmada verilince `parametreler.ini` → `[ftp]` doldurulup `acik = evet` yapılmalı. Geri sayım DISARM'da başlıyor ama resmî süre uçuş süresinin bitiminden başladığı için birkaç dakika erken davranmak gerekiyor.
