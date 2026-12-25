# ARES Mini YKİ — ARES Komuta

Teknofest Savaşan İHA yarışması için geliştirilen yer kontrol istasyonu (YKİ). Python, PySide6 (Qt) ve pymavlink ile yazılmıştır. ArduPilot (ArduPlane) çalıştıran uçağa MAVLink üzerinden bağlanır, yarışma sunucusuyla haberleşir ve Jetson görev bilgisayarından canlı kilitlenme bilgisi alır.

> **Durum:** Eğitim ve geliştirme amaçlıdır; yarışmada kullanılmadan önce ekiple birlikte gerçek donanımda test edilmelidir. Sunucu haberleşmesi, puan / ceza değerleri ve hakem kuralları 2026 şartnamesi v1.4 ve Haberleşme Dokümanı 2026 ile karşılaştırılmıştır; tahmini puan hakemin puanı değildir (bkz. [Doğrulanması gerekenler](#doğrulanması-gerekenler)).

---

## İçindekiler

1. [Özellikler](#özellikler)
2. [Gereksinimler](#gereksinimler)
3. [Kurulum](#kurulum)
4. [Çalıştırma](#çalıştırma)
5. [Mission Planner ve QGroundControl ile birlikte kullanım](#mission-planner-ve-qgroundcontrol-ile-birlikte-kullanım)
6. [Jetson entegrasyonu](#jetson-entegrasyonu)
7. [Yapılandırma](#yapılandırma)
8. [Kısayollar](#kısayollar)
9. [Proje yapısı](#proje-yapısı)
10. [Mimari](#mimari)
11. [Testler](#testler)
12. [Sorun giderme](#sorun-giderme)
13. [Doğrulanması gerekenler](#doğrulanması-gerekenler)

---

## Özellikler

**Uçuş ve görev**
- Harita merkezli arayüz: uçak, rota, HSS bölgeleri, yarışma sınırı, rakipler ve QR hedefi tek haritada; harita ⇄ kamera yer değiştirme
- HUD: hız / irtifa şeritleri, pusula, otopilotun hedefleri, stall ve aşırı yatış uyarıları
- İrtifa çubuğu: pencerenin en solunda boydan boya, hakemin verdiği en düşük / en yüksek irtifa (`parametreler.ini` → `[ucus]`) ve 100 m kamikaze çizgisi; dışına çıkınca uyarı ve sınır ihlali tahmini
- Rota planlama: haritaya tıklayarak nokta ekleme, kalkış ve sabit kanat iniş dizisi, `.waypoints` dosyası açma / kaydetme, uçağa yükleme / uçaktan çekme
- Yarışma sınırı (geofence) çizme, uçağa yükleme ve uçaktan çekme
- HSS kalkanı: otonom modlarda uçağın HSS bölgesine girmesini önleyen otomatik kaçış; HSS kaçış rotası hesaplama
- Kamikaze dalış sırası (hizalanma → 45° dalış → çıkış) ve şartnameye uygun güvenlik kontrolleri
- Uçuş öncesi kontrol listesi; uçağın PreArm mesajlarının Türkçe açıklaması ve çözüm önerisi
- Tek dilli olay kaydı: uçağın sık gönderdiği ArduPilot mesajları Türkçeye çevrilir
- Uçak sağlığı (sol alt): EKF (konum tahmini) ve titreşim, QGroundControl / Mission Planner'daki eşiklerle
- Uçak logları: uçağın SD kartındaki `.bin` logları listelenir ve `kayitlar/ucak_loglari/` klasörüne indirilir (kayıplı telsizde eksik parçalar yeniden istenir; sadece DISARM'da)
- Parametreler penceresi: uçağın bütün parametrelerini oku, ara, değiştir, uçağa yaz (değişenler sarı, yazmadan önce onay, sadece DISARM'da)
- Uçak parametre yedeği: ☰ Diğer → uçaktaki bütün parametreleri `.param` dosyasına kaydet / dosyadan yükle (farkları gösterip onay ister, sadece DISARM'da; Mission Planner ve QGC dosyalarını da açar)
- Kayıtlar `kayitlar/` klasöründe: olay kaydı (`yki_*.log`), ham MAVLink (`mavlink_*.tlog`, Mission Planner / QGC ile oynatılır), telemetri CSV (ARM'da kendiliğinden), hakem kaydı, uçuş özeti, müsabaka videosu

**Yarışma**
- Evre şeridi (Hazırlık ▸ Kalkış ▸ Görev ▸ Kamikaze ▸ Dönüş) ve "şimdi ne yapmalı" ipucu
- Canlı kilit kadranı, taktik radar, hedef adayları, **KAÇIN** (rakibin kamera konisinden çıkış)
- Canlı puan / ceza tahmini, uçuş özeti; 15 dakikadan geriye sayan müsabaka süresi (üst çubukta "Kalan")
- Hakem Gözü: her kilitlenme ve kamikaze paketi gönderilmeden önce kurallara göre denetlenir; kararlar ve sunucu istekleri DISARM'da ve kapanışta `kayitlar/hakem_*.jsonl` dosyasına yazılır
- Sunucuya bağlanınca uç nokta testi kendiliğinden yapılır; sonucu Uçuş Öncesi Kontrol listesinde
- Müsabaka videosu: ARM'dan DISARM'a tek parça kamera kaydı; sağ üstte milisaniyeli sunucu saati, kilitlenme sırasında #FF0000 dörtgen, şartnamedeki adlandırma; müsabaka bitince 10 dk FTP geri sayımı ve isteğe bağlı otomatik yükleme
- Kanıt klibi: her kilitlenmenin kısa klibi, iç inceleme için
- Sistem sağlığı: bağlantılar üst çubukta; Jetson ısısı, tespit hızı, video ve arayüz gecikmesi sorun olunca alt şeritte

**Bağlantı**
- TCP / UDP / seri port bağlantısı; bağlantı kalitesi (paket kaybı, Hz) göstergesi
- Bağlantı önlemleri: uçak cevap vermezse vazgeçmeden yeniden dener (sebebi kayda yazılır); sunucu oturumu düşerse yeniden giriş yapar, kilit / kamikaze paketini bir kez daha gönderir; Uçuş Öncesi Kontrol'de YKİ ve kumanda emniyeti (FS_GCS_ENABL, THR_FAILSAFE) ve Windows güvenlik duvarı; arayüz donarsa uyarı
- **MP / QGC köprüsü:** tek telsizle Mission Planner ve QGroundControl'ün de aynı uçağa çift yönlü bağlanması; onların yüklediği rota ve sınırın otomatik eşitlenmesi
- Çevrimdışı harita (önbellek ve `.mbtiles`), gece / gün ışığı teması, sesli uyarılar

---

## Aralık 2026 düzeltmeleri (saha notları)

Hepsi ArduPlane SITL (Erzurum) ile denendi.

| Not | Ne yapıldı |
|---|---|
| Tüm modlar olsun | Uçuş sekmesindeki açılır liste uçağın desteklediği **bütün** modları uçaktan alır (MANUAL, FBWA, FBWB, CRUISE, AUTO, GUIDED, LOITER, RTL, TAKEOFF, AUTOLAND, CIRCLE, ACRO…), her birinin yanında ne yaptığı yazar. Şu anki mod listenin üstünde görünür. |
| Hız hangi parametreyi değiştiriyor / hız gitmiyor | ArduPlane `DO_CHANGE_SPEED`'i yalnız GUIDED'da ve uçarken AUTO'da kabul ediyor; LOITER, RTL, CRUISE, FBWB, MANUAL'da ve yerde **reddediyordu** (eski hata). "Hızı ayarla" artık **`AIRSPEED_CRUISE`** parametresini yazar (bütün otomatik modların hedef hava hızı, kalıcı) ve uçak AUTO / GUIDED'daysa ayrıca anlık hız komutu gönderir. Kutu uçaktaki değerle dolar, sınırı `AIRSPEED_MIN`–`AIRSPEED_MAX`; altında seyir hızı, hava hızı ve yer hızı ayrı ayrı yazar. |
| Hız ekranlarda farklı | Telemetri kutusundaki "Hedef hız" ArduPlane'in cm/s gönderdiği hız hatasını m/s sanıyordu (yerde **1536 m/s** görünüyordu). Düzeltildi. |
| Kalkış irtifası 100 görünüyor | Soldaki irtifa çubuğundaki mor kesikli **100** çizgisi kamikaze dalışının en düşük irtifasıdır; artık **K100** yazar. Rota planındaki varsayılan irtifa 80 m, kalkış öğesi en çok 50 m (`config.py`). |
| İrtifalar rastgele / gerçekçi değil | Rota irtifası `30–150 m` (uçuş sınırı) dışında girilemez. Yeni **uçuş zarfı denetimi** (`src/core/ucus_zarfi.py`): dönüş yarıçapı `R = V²/(g·tanφ)`, köşe payı, en çok 8° tırmanma / alçalma dikliği. Uyarılar Rota sekmesinde ve "Uçağa Yükle" onayında görünür. MP'den gelen mutlak (deniz seviyesi) irtifalı öğeler için uyarı var. |
| 90° dönüş çok fazla | SITL uçağı `ROLL_LIMIT_DEG = 65` ile dönüşlerde 62°'ye kadar yatıyordu. Bağlanınca bu uyarılır; ☰ Diğer → **Gerçekçi uçuş limitlerini uygula…** 45° yatış, ±20/15° yunuslama, 4 m/s tırmanma / alçalma yazar. Örnek rotanın 90° köşeleri iki yumuşak 45° dönüşe bölündü. |
| Radar izleri | Sağdaki radarda rakiplerin arkasındaki iz çizgileri kaldırıldı (`RADAR_IZ_GOSTER`). |
| Sağ tık waypoint / iniş | Haritanın her yerinde sağ tık: **Buraya rota noktası ekle**, **İniş noktasını buraya koy**, **İniş noktası buraya, yaklaşma yönünü seç…** (ve eskisi gibi Buraya git). |
| Kalkış sıkıntılı | Uçuş sekmesinde **✈ KALKIŞ** (+ irtifa kutusu): GPS / ev / arm engeli / batarya / kalkış yolu denetlenir, onaydan sonra `TKOFF_ALT` yazılır → TAKEOFF modu → ARM. Kalkmazsa sebep yazılır (ARM reddi ve sebebi, mod, 15 sn'de havalanmadı). |
| Acil kurtarma | Eskiden uçağın tam altındaki noktaya 100 m'de gidiyordu: sert geri dönüş, 100 m üstündeyse alçalma, yerdeyken de gönderiliyordu. Şimdi burnun 250 m önüne, alçaktaysa 100 m'ye tırmanarak (yüksekteyse irtifasını koruyarak) GUIDED; reddedilirse LOITER + irtifa komutu; havada değilse gönderilmez. |
| Autoland | **🛬 AUTOLAND**: ArduPlane 4.6+ AUTOLAND modu, kalkışta kaydettiği yönde kalkış noktasına iner (görev gerekmez). Eski sürümde iniş dizisine geçer. |
| MP rotası arayüze gelmiyor | Köprü değişikliği yakalıyordu; artık MP'nin yüklediği rota gelince haritada gösterilir, harita ona sığdırılır, irtifa aralığı yazılır ve taslak boşsa Rota sekmesine de kopyalanır (değiştirip geri yüklenebilir). ARES'in yüklediği rota MP'de **Read** ile görünür. |
| Uçuş süresi | Üst çubuktaki **Uçuş** sayacı uçak gerçekten kalktığında (ARM + 5 m + 8 m/s, 2 sn) başlar, inişte durur; 15 dakikada durmaz, saat:dakika:saniye sayar. Son uçuşun süresi kalır. |
| Bağlantı ayarları | UDP 127.0.0.1'de dinliyordu (dışarıdan veri gelmiyordu) → 0.0.0.0; her türün portu ayrı hatırlanır; MP/QGC köprü portu (14550/14551) çakışma uyarısı; **UDP gönder** (udpout) seçeneği; IP ve baud denetimi; seri port yenile; **Bağlantıyı Dene** düğmesi. |

Değişiklik öncesi kodun yedeği: `yedek/2026-12-25_duzenleme_oncesi/`.

## Gereksinimler

| Bileşen | Sürüm / not |
|---|---|
| İşletim sistemi | Windows 10 / 11 |
| Python | 3.11 (kurarken "Add python.exe to PATH" işaretlenmeli) |
| Python paketleri | `requirements.txt`: PySide6, pymavlink, requests, flask, pyserial; kamera için `opencv-python` |
| Mission Planner | Simülasyon için gerekli: ArduPlane SITL dosyalarını indirir (`Belgeler\Mission Planner\sitl\ArduPlane.exe`) |
| QGroundControl | İsteğe bağlı |

---

## Kurulum

1. Mission Planner'ı kurun ve **SİMULASYON** sekmesinden **Plane**'i bir kez çalıştırın. Bu adım simülasyon dosyalarını indirir.
2. `baslat_komuta.bat` dosyasına çift tıklayın. Yarışma günü ayarları için `parametreler.ini`'yi Not Defteri ile açın (bkz. [Yapılandırma](#yapılandırma)). İlk çalıştırmada sanal ortamı (`venv`) oluşturur ve paketleri kurar; birkaç dakika sürebilir.

Elle kurulum:

```powershell
cd C:\mini-yki
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt opencv-python
```

> `Activate.ps1` hata verirse bir kez çalıştırın: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

---

## Çalıştırma

| Başlatıcı | Kullanım | Ne yapar |
|---|---|---|
| `baslat_komuta.bat` | Simülasyon | Her açılışta sıfırdan başlar: açık kalmış eski simülasyonu kapatır, uçağı Erzurum Havalimanı'nda yerde ve DISARM başlatır, uçaktaki eski rota ve sınırı siler, önceki oturumun çizilmiş sınırını getirmez. Deneme yarışma sunucusunu ve Jetson taklidini açar, ARES Komuta'yı simülasyona ve deneme sunucusuna bağlar (HSS ve QR kendiliğinden gelir). Mission Planner ve QGroundControl kuruluysa onları da açar ve MP / QGC köprüsünü açar (istenmiyorsa dosyadaki `DIGER_YKI=0`) |
| `baslat_komuta_ucak.bat` | Gerçek uçak / yarışma | ARES Komuta'yı (QGroundControl ve Mission Planner kuruluysa onları da) açar. Bağlantı: **Ayarlar...** → telsizin COM portu → **MAVLink Bağlan**. MP / QGC köprüsü açık gelir. Önceki oturumun çizilmiş sınırı gelmez; uçaktaki rotaya dokunulmaz |

**Simülasyonun başlangıç konumu:** `baslat_komuta.bat` içindeki `KONUM` satırı (enlem, boylam, deniz seviyesinden yükseklik m, burun yönü °). Siirt Havalimanı için hazır satır dosyada yorum olarak bulunur.

Simülasyon görev çubuğundaki **"SITL ArduPlane"** penceresinde çalışır ve ARES Komuta kapanınca kapanmaz; `baslat_komuta.bat` bir sonraki açılışta onu kendisi kapatıp yeniden başlatır.

**Kalkış:** ARM tek başına uçağı kaldırmaz (MANUAL'da gazı kumanda verir). ARM'dan sonra **AUTO** (rotanın başında KALKIŞ olmalı) ya da **TAKEOFF**. Kalkışta uçak pist yönünde, KALKIŞ öğesinin irtifasına kadar düz tırmanır; bu yol bir HSS'den geçiyorsa ARM'da Kayıt'a ve Uçuş Öncesi Kontrol'e uyarı düşer ve önerilen kalkış irtifası yazar.

**Uçaktaki rotayı silmek:** Rota sekmesi → **Uçaktakini Sil** (onay sorulur). Taslağı silmek için **Temizle**.

Komut satırından:

```powershell
venv\Scripts\python.exe src\main.py --v4 --baglan           # ARES Komuta, simülasyona otomatik bağlan
venv\Scripts\python.exe src\main.py --v4 --baglan --kopru   # + MP / QGC köprüsü
```

ARES Komuta herhangi bir sebeple açılamazsa hata `kayitlar/komuta_hata.log` dosyasına yazılır ve yedek arayüz açılır; yer istasyonsuz kalınmaz.

---

## Mission Planner ve QGroundControl ile birlikte kullanım

Üç yer istasyonu aynı uçağa bağlanır; uçağa yüklenen rota, sınır, mod ve parametreleri üçü de görür.

İki başlatıcı da QGroundControl ve Mission Planner'ı ARES Komuta ile birlikte açar (`araclar/diger_yki.py`). Tek telemetri telsizini yalnızca ARES Komuta açar; **MP / QGC köprüsü** (☰ Diğer → MP / QGC köprüsü, başlatıcılarda açık gelir) uçaktan gelen her MAVLink mesajını diğer iki programa aktarır, onların komutlarını uçağa iletir. İkisi de **kendiliğinden bağlanır**:

| Program | Köprü üzerinden bağlantı |
|---|---|
| QGroundControl | UDP 14550 (QGC bu portu kendiliğinden dinler) |
| Mission Planner | UDP 14551 (MP bu portu kendiliğinden dinler) |

Mission Planner açılışta 14550'yi de dinler ve QGC ile çakışır (Windows paketi hangisine vereceğini garanti etmez). Bu yüzden başlatıcı önce QGC'yi açar, sonra MP'yi; MP kapalıyken onun ayar dosyasında (`Belgeler\Mission Planner\config.xml`, yedeği `config.xml.ares_yedek`) yalnızca 14550 dinleyicisini kapatır.

Üst çubuktaki **QGC** ve **MP** düğmeleri o programı öne getirir, kapalıysa açar (köprüyü de açar). Düğmedeki nokta yeşilse program köprü üzerinden uçağa bağlıdır.

**Rota eşitleme:** Mission Planner veya QGroundControl uçağa rota ya da sınır yüklediğinde ARES Komuta bunu `MISSION_ACK` ve `MISSION_CURRENT` mesajlarından anlar ve yeni rotayı otomatik çeker. MP ve QGC uçağa bağlanınca uçaktaki rotayı ve sınırı kendileri indirir. Görev protokolünde uçak yer istasyonuna "rotam değişti" diyemez: ARES Komuta yükledikten sonra MP'de **Read**, QGC'de Plan ekranında **Download** gerekir.

**Simülasyonda** MP ve QGC isterse simülasyonun kendi portlarına da bağlanabilir: Mission Planner TCP `127.0.0.1:5760`, QGroundControl TCP `127.0.0.1:5763` (Comm Links).

---

## Jetson entegrasyonu

ARES Komuta, Jetson'dan **UDP 14650** portuna saniyede ~10 kez canlı kilit mesajı bekler. Tam biçim `src/core/canli_kilitlenme.py` dosyasının başındadır. En kısa örnek:

```python
import json, socket, time
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.sendto(json.dumps({"kilitli": 1, "zaman": time.time(), "hedef": [cx, cy, w, h], "takim": 5}).encode(),
         ("YKI_BILGISAYARININ_IP_ADRESI", 14650))
```

Mesaja isteğe bağlı `"saglik"` alanı eklenirse (sıcaklık, tespit FPS, işleme gecikmesi, GPU / CPU) sistem sağlığı şeridinde gösterilir.

Jetson'ın yazdığı kilitlenme JSON dosyaları `kilitlenme_kayitlari/` klasöründen de okunur; aynı kilitlenme bir kez sayılır.

> Windows Güvenlik Duvarı ilk açılışta Python için izin sorarsa **Özel ağlar**'a izin verin; aksi halde Jetson mesajları gelmez.

---

## Yapılandırma

**Yarışma günü ayarları: `parametreler.ini`** (proje klasöründe, Not Defteri ile açılır; kod bilmek gerekmez)

| Bölüm | İçerik |
|---|---|
| `[takim]` | Takım numarası, takım adı (müsabaka videosunun adında) |
| `[sunucu]` | Yarışma sunucusunun adresi, kullanıcı adı, şifre, telemetri hızı (1–2 Hz) |
| `[ftp]` | Müsabaka videosunun yükleneceği FTP: açık mı, sunucu, port, kullanıcı, şifre, klasör |
| `[ucus]` | Hakemin bildirdiği en düşük / en yüksek irtifa, müsabaka süresi |
| `[batarya]` | Kalkış için en az batarya, sarı / kırmızı eşikler |
| `[jetson]` | Jetson'ın anlık kilit mesajlarının portu |
| `[video]` | Müsabaka videosu kaydı, canlı görüntü aktarımı |

Dosyayı değiştirip kaydettikten sonra programı yeniden açın. Hatalı bir değer programı çökertmez: o ayar varsayılanında kalır ve açılışta Kayıt sekmesinde uyarı çıkar. Dosya silinirse varsayılanlarla yeniden oluşturulur.

**Teknik ayarlar: `src/config.py`** (yarışma günü değiştirmek gerekmez)

| Bölüm | İçerik |
|---|---|
| 1. MAVLink bağlantısı | Varsayılan adres, baud hızı, heartbeat ve komut zaman aşımları |
| 3. Yarışma sunucusu | `SUNUCU_URL`, kullanıcı adı, şifre, takım numarası |
| 4. Harita | Başlangıç konumu, karo kaynağı, önbellek klasörü |
| 5. Kamikaze | Dalış irtifaları ve güvenlik sınırları |
| 7. Kısayol tuşları | `KISAYOLLAR` |
| 9. HSS | Kaçış rotası ve HSS kalkanı ayarları |
| 12. ARES Komuta | Jetson portu, köprü hedefleri, KAÇIN mesafesi, `KURAL_*` puan / ceza değerleri |
| 13. Hakem Gözü | Kilit / kamikaze kuralları, kanıt klibi, sağlık eşikleri |

`parametreler.ini`'deki ayarların varsayılanları da `config.py`'dedir; dosyadaki değerler bunların üstüne yazılır (`src/parametreler.py`).

---

## Kısayollar

| Tuş | İşlev |
|---|---|
| **F1** | Kısayol yardımı |
| **F2** / **Ctrl+M** | Harita ⇄ kamera |
| **F3** | Küçük pencereyi gizle / göster |
| **F4** | HUD ve telemetri kutusunu gizle / göster |
| **F5** | KAÇIN |
| **F6** | Taktik paneli gizle / göster |
| **F11** | Tam ekran |
| **F12** | Ekran görüntüsü (`kayitlar/ekran_*.png`) |
| **Ctrl+1 … Ctrl+7** | Uçuş · Görev · Rota · HSS · Sınır · Kayıt · Hakem sekmeleri |
| **Ctrl+K** | ACİL KURTARMA (pull up) |
| **Ctrl+R** / **Ctrl+L** | RTL / LOITER |
| **Ctrl+F** | Uçağı takip et |
| **Ctrl+T** | Tema (gece / gün ışığı) |
| **Ctrl+Z** | Rota taslağında geri al |

ARM gibi tehlikeli komutların bilerek kısayolu yoktur.

---

## Proje yapısı

```
mini-yki/
├── baslat_komuta.bat          Simülasyonla çalıştırma
├── baslat_komuta_ucak.bat     Gerçek uçak / yarışma
├── parametreler.ini           Yarışma günü ayarları (Not Defteri ile)
├── requirements.txt
│
├── src/                       Bütün kod
│   ├── main.py                Giriş noktası
│   ├── config.py              Teknik ayarlar ve varsayılanlar
│   ├── parametreler.py        parametreler.ini'yi okur
│   │
│   ├── core/                  İş mantığı (arayüzden bağımsız)
│   │   ├── mavlink_worker.py      Uçakla haberleşme thread'i, rota / sınır protokolü
│   │   ├── mavlink_kopru.py       MP / QGC köprüsü, rota eşitleme, parametre okuma / yazma, log indirme
│   │   ├── parametre_dosyasi.py   Uçak parametre yedeği (.param)
│   │   ├── sunucu_worker.py       Yarışma sunucusu thread'i
│   │   ├── komuta_sunucu.py       Sunucu paket denetçisi
│   │   ├── canli_kilitlenme.py    Jetson canlı kilit alıcısı
│   │   ├── hakem_gozu.py          Gönderim öncesi kural denetimi
│   │   ├── skor_tahmini.py        Puan / ceza tahmini
│   │   ├── komuta_taktik.py       KAÇIN noktası, hedef adayları
│   │   ├── kanit.py               Müsabaka videosu, kanıt klibi, FTP
│   │   ├── saglik.py, prearm.py   Sistem sağlığı, PreArm açıklamaları
│   │   ├── ucak_sagligi.py        EKF ve titreşim değerlendirmesi
│   │   ├── diger_yki.py           QGroundControl / Mission Planner'ı açma, port çakışması
│   │   ├── ardupilot_mesajlari.py ArduPilot mesajlarının Türkçesi
│   │   ├── kamikaze.py            Kamikaze dalış sırası
│   │   ├── hss_kalkani.py         Otomatik HSS kaçışı
│   │   ├── rota_planlayici.py     Kaçış rotası ve sınır geometrisi
│   │   ├── gorev_dosyasi.py       Görev dosyası, iniş dizisi
│   │   ├── telemetri.py           Uçağın anlık durumu
│   │   └── kaydedici.py, kilitlenme_izleyici.py, tekrar_oynatici.py, rakip_analizi.py
│   │
│   ├── ui/                    Arayüz
│   │   ├── komuta_v4.py           ARES Komuta ana penceresi
│   │   ├── komuta_parcalari.py    Evre şeridi, kilit kadranı, radar, puan panosu, irtifa çubuğu, uçak sağlığı
│   │   ├── log_penceresi.py, parametre_penceresi.py   Uçak logları, parametre düzenleme
│   │   ├── komuta_hakem.py        Hakem sekmesi
│   │   ├── komuta_kanit.py        Kanıt klipleri penceresi
│   │   ├── ana_pencere_v3.py      Temel arayüz (ARES Komuta bunu genişletir; yedek arayüz)
│   │   ├── ana_pencere.py         Çekirdek pencere (bağlantı, komutlar, güvenlik)
│   │   ├── harita_v3.py, harita.py, gorunum_v3.py
│   │   ├── rota_duzenleyici.py, telemetri_paneli.py, komut_paneli.py, kamera_paneli.py, ...
│   │   └── ses.py, sesler/
│
├── araclar/                   Geliştirme araçları
│   ├── deneme_jetson.py       Jetson taklidi (baslat_komuta.bat açar)
│   ├── diger_yki.py           QGroundControl ve Mission Planner'ı sırayla açar (başlatıcılar çalıştırır)
│   ├── deneme_ucak.py         Basit MAVLink deneme uçağı (testler kullanır)
│   ├── test_hss_kalkani.py, test_kamikaze.py
│   └── ses_uret.py            Alarm seslerini üretir
├── deneme_sunucu/
│   └── deneme_sunucu.py       Yarışma sunucusu taklidi (Flask, 127.0.0.1:5000)
│
├── kayitlar/                  Olay, telemetri, MAVLink (.tlog), hata kayıtları, uçuş özetleri, parametre yedekleri, müsabaka videoları, kanıt klipleri
├── kilitlenme_kayitlari/      Jetson kilitlenme JSON'ları (izlenen klasör)
└── harita_onbellek/           Harita karoları önbelleği
```

---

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

| Yön | Yöntem | Neden |
|---|---|---|
| Arayüz → worker | `queue.Queue` | Thread-safe komut kuyruğu |
| Worker → arayüz | Qt `Signal` | Arayüz elemanlarına yalnızca ana thread dokunur |
| Sürekli veri | `threading.Lock` + kopya | Arayüz tutarlı anlık görüntü alır |

`core/` ekranı bilmez; arayüz değişse de iş mantığı aynen kullanılabilir. Komutlar uçağın `COMMAND_ACK` cevabıyla doğrulanır: haritada yalnızca uçağın kabul ettiği hedef gösterilir.

---

## Testler

```powershell
venv\Scripts\python.exe araclar\test_hss_kalkani.py
venv\Scripts\python.exe araclar\test_kamikaze.py
```

Isınan Jetson denemesi: `venv\Scripts\python.exe araclar\deneme_jetson.py --sicak`

---

## Sorun giderme

| Belirti | Olası sebep | Çözüm |
|---|---|---|
| "Simülasyon dosyası bulunamadı" | Mission Planner SITL dosyalarını indirmedi | Mission Planner → SİMULASYON → Plane'i bir kez çalıştırın |
| "5762 portunu bir Python programı tutuyor" | Elle açılmış `deneme_ucak.py` çalışıyor | O pencereyi kapatıp başlatıcı penceresinde bir tuşa basın |
| Açılışta uçak havada / eski rota duruyor, Kayıt'ta "Uçak ARM'da: önceki simülasyon hâlâ açık" | Eski simülasyon kapanmadı | "SITL ArduPlane" penceresini kapatıp `baslat_komuta.bat`'ı yeniden çalıştırın |
| "Mini YKİ'nin başka bir penceresi zaten açık" | Başlatıcı iki kez çalıştırıldı | Bütün ARES pencerelerini kapatıp başlatıcıyı bir kez çalıştırın |
| HEARTBEAT gelmiyor | Simülasyon kapalı ya da 5762'yi başka program tutuyor | "SITL ArduPlane" penceresini kapatıp `baslat_komuta.bat`'ı yeniden çalıştırın |
| Uçak ARM olmuyor, `DO_LAND_START set and RTL_AUTOLAND disabled` | Rotada iniş dizisi var, `RTL_AUTOLAND = 0` | ☰ Diğer → RTL_AUTOLAND'ı düzelt (`RTL_AUTOLAND = 3` yazar) |
| QGroundControl köprüden bağlanmıyor | Köprü kapalı ya da MP, QGC'den önce açılıp 14550'yi tuttu | ☰ Diğer → MP / QGC köprüsü; MP'yi kapatıp üst çubuktaki **QGC** sonra **MP** düğmesine basın |
| Jetson mesajları gelmiyor | Güvenlik Duvarı Python'u engelliyor | Python için "Özel ağlar" izni verin |
| `WinError 10013` | Portu başka bir program tutuyor | Diğer programı kapatın ya da TCP adresi kullanın |
| Harita gri | İnternet yok | Önbellekteki bölgeler gösterilir; yarışma alanı için `.mbtiles` hazırlayın |
| `ModuleNotFoundError: PySide6` | Sanal ortam kurulmamış | `baslat_komuta.bat`'ı çalıştırın ya da `pip install -r requirements.txt` |

---

## Doğrulanması gerekenler

- **Puan / ceza değerleri** (`src/config.py → KURAL_*`) şartname v1.4 Tablo 4 ile, **sunucu adresleri, alan adları ve HTTP kodları** Haberleşme Dokümanı 2026 ile karşılaştırılmıştır. Yeni bir sürüm yayınlanırsa yalnızca `src/config.py` ve `src/core/sunucu_worker.py` güncellenir. Tahmini puan hakemin puanı değildir.
- **Canlı görüntü aktarımı** biçimi ayrı bir dokümanla yayınlanacak; aktarım yapılıyorsa `parametreler.ini` → `[video] canli_goruntu_aktarimi = evet`.
- **Müsabaka videosu** yer istasyonuna gelen kamera görüntüsünden kaydedilir; çözünürlük en az 640x480 olmalıdır. Görüntü bağlantısı zayıfsa Jetson'ın kendi kaydı aynı kurallarla hazırlanıp elle yüklenmelidir.
- **KAÇIN**, **Hedefe Yönel** ve `RTL_AUTOLAND = 3` gerçek uçakta denenmeden önce SITL'de denenmelidir.
- **FTP** sunucu bilgileri yarışmada verilince `parametreler.ini` → `[ftp]` doldurulup `acik = evet` yapılmalıdır. FTP geri sayımı DISARM'da başlar; resmî süre uçuş süresinin bitişinden başladığı için birkaç dakika erken davranın.
