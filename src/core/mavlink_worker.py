import math
import os
import queue
import struct
import threading
import time

os.environ.setdefault("MAVLINK20", "1")

from PySide6.QtCore import QThread, Signal
from pymavlink import mavutil

import config
from core.ardupilot_mesajlari import sitl_kimligi_mi, turkcele
from core.telemetri import TelemetriVerisi

mav = mavutil.mavlink

MAV_CMD_DO_LAND_START = 189
MAV_PARAM_TYPE_REAL32 = 9

# Bağlanınca okunan uçak parametreleri -> TelemetriVerisi alanı
OKUNAN_PARAMETRELER = {
    "AIRSPEED_CRUISE": "seyir_hizi_param",
    "AIRSPEED_MIN": "hiz_min_param",
    "AIRSPEED_MAX": "hiz_max_param",
    "TKOFF_ALT": "kalkis_irtifa_param",
    "ROLL_LIMIT_DEG": "yatis_limiti_param",
    "TECS_CLMB_MAX": "tirmanma_max_param",
    "TECS_SINK_MAX": "alcalma_max_param",
}
# Eski ArduPlane sürümlerindeki adlar (4.4 ve öncesi)
ESKI_PARAMETRE_ADLARI = {"TRIM_ARSPD_CM": ("AIRSPEED_CRUISE", 0.01), "ARSPD_FBW_MIN": ("AIRSPEED_MIN", 1.0),
                         "ARSPD_FBW_MAX": ("AIRSPEED_MAX", 1.0), "LIM_ROLL_CD": ("ROLL_LIMIT_DEG", 0.01)}
# Arayüzün mod listesinde gösterilmeyen modlar (VTOL değilse Q modları da gizlenir)
GIZLI_MODLAR = {"INITIALISING"}
MAV_SYS_STATUS_PREARM_CHECK = 0x10000000
PREARM_GECERLILIK_SN = 35


class MavlinkWorker(QThread):
    """Uçakla tüm MAVLink haberleşmesini yöneten thread.

    Kullanım (ana pencereden):
        worker = MavlinkWorker("udpin:0.0.0.0:14550")
        worker.baglanti_durumu.connect(fonksiyon)   # sinyallere abone ol
        worker.start()                              # run() ayrı thread'de başlar
        ...
        worker.mod_degistir("RTL")                  # komut gönder
        veri = worker.anlik_veri()                  # anlık telemetri al
        ...
        worker.durdur(); worker.wait()              # kapat
    """


    baglanti_durumu = Signal(bool, str)

    komut_sonucu = Signal(str, bool, str, object)

    kayit_mesaji = Signal(str, str)

    rota_geldi = Signal(list)
    rota_yukleme_sonucu = Signal(bool, str, object)
    cit_yukleme_sonucu = Signal(bool, str)
    cit_geldi = Signal(list)

    def __init__(self, adres: str, baud: int = config.MAVLINK_BAUD):
        super().__init__()
        self._adres = adres
        self._baud = baud

        self._calisiyor = False

        self._baglanti = None
        self._ardupilot = True
        self.ucagi_temizle = False
        self._tlog_yolu = None

        self._veri = TelemetriVerisi()
        self._kilit = threading.Lock()

        self._komut_kuyrugu: "queue.Queue[dict]" = queue.Queue()

        self._ack_bekleyenler: dict[int, dict] = {}

        self._son_gcs_heartbeat = 0.0

        self._hedef_sistem = 1
        self._hedef_bilesen = 1
        self._baglanti_zamani = 0.0
        self._son_yeniden_deneme = 0.0
        self._son_hata = ("", 0.0)

        self._rota: dict | None = None

        self._son_seq: dict = {}
        self._kalite = {"alinan": 0, "kayip": 0, "zaman": time.monotonic()}
        self._acilis = time.monotonic()
        self.test_sifirla()

        self._akis = {"gonderilen": 0, "kabul": 0, "ret": 0, "zaman": 0.0, "bitti": True}

        self._prearm: dict[str, float] = {}
        self._atlanan: tuple | None = None

        self._param_yaz: dict[str, dict] = {}
        self._param_okuma = 0.0
        self._vtol = False
        self._kalkis = None


    def anlik_veri(self) -> TelemetriVerisi:
        """Telemetrinin o anki fotoğrafını (kopyasını) döndürür. Thread-safe."""
        with self._kilit:
            return self._veri.kopya()

    def arm_et(self, arm: bool):
        """Motorları silahlandır (True) veya silahsızlandır (False)."""
        self._komut_kuyrugu.put({"tur": "arm", "arm": arm})

    def mod_degistir(self, mod_adi: str):
        """Uçuş modunu değiştir. Örn: "RTL", "GUIDED", "AUTO", "LOITER"."""
        self._komut_kuyrugu.put({"tur": "mod", "mod": mod_adi.upper()})

    def konuma_git(self, enlem: float, boylam: float, irtifa: float, ad: str = "KONUMA GİT"):
        """Uçağı verilen noktaya yönlendir (GUIDED modda).

        `ad` parametresi sadece kayıtlarda/arayüzde görünecek etikettir.
        Örn. kamikaze yaklaşması da aslında bir "konuma git" komutudur.
        """
        self._komut_kuyrugu.put({
            "tur": "git", "enlem": enlem, "boylam": boylam,
            "irtifa": irtifa, "ad": ad,
        })

    def rota_indir(self):
        """Uçaktaki görev rotasını (mission) indir. Sonuç rota_geldi sinyaliyle gelir.

        Ekibin arayüzünde rota Mission Planner'da çizilip MAVLink ile arayüze
        çekiliyordu (2026 videosu). Bu fonksiyon o işi yapar."""
        self._komut_kuyrugu.put({"tur": "rota_indir"})

    def rota_yukle(self, ogeler: list):
        """Verilen rotayı uçağa yükle (eskisinin yerine geçer).
        ogeler: rota_geldi'nin verdiği formatta sözlük listesi (seq 0 = ev)."""
        self._komut_kuyrugu.put({"tur": "rota_yukle", "ogeler": list(ogeler)})

    def cit_yukle(self, koseler: list):
        """Yarışma sınırını (çokgen) uçağa GEOFENCE olarak yükle ve etkinleştir.
        koseler: [(enlem, boylam), ...]. Boş liste = uçaktaki sınırı kaldır.

        Uçakta (ArduPilot) çit, rota ile AYNI el sıkışma protokolüyle yüklenir;
        tek fark mesajlardaki mission_type = MAV_MISSION_TYPE_FENCE (1) alanıdır.
        Her köşe bir MAV_CMD_NAV_FENCE_POLYGON_VERTEX_INCLUSION öğesidir
        ("bu çokgenin İÇİNDE kal"); param1 = toplam köşe sayısı."""
        ogeler = [{"komut": mav.MAV_CMD_NAV_FENCE_POLYGON_VERTEX_INCLUSION,
                   "frame": mav.MAV_FRAME_GLOBAL, "enlem": e, "boylam": b, "irtifa": 0,
                   "p1": len(koseler)} for e, b in koseler]
        self._komut_kuyrugu.put({"tur": "cit_yukle", "ogeler": ogeler})

    def cit_indir(self):
        """(S2.3) Uçaktaki sınırı (fence) indir. Sonuç cit_geldi sinyaliyle gelir.

        Rota indirmeyle aynı el sıkışma; tek fark mission_type = FENCE. Böylece Mission
        Planner'da ya da QGroundControl'de çizilip uçağa yüklenen sınır Mini YKİ'de de görünür.
        Üç yer istasyonu birbirine doğrudan bağlanmaz: hepsi UÇAĞA bağlanır, rota ve sınır
        uçakta saklanır. Biri yükler, diğerleri uçaktan çeker."""
        self._komut_kuyrugu.put({"tur": "cit_indir"})

    def hiz_degistir(self, hiz_ms: float):
        """Seyir (hedef hava) hızını değiştir.

        ArduPlane'de bütün otomatik modların (AUTO, GUIDED, LOITER, RTL, CRUISE, FBWB, TAKEOFF
        sonrası) hedef hava hızı AIRSPEED_CRUISE parametresidir. Bu yüzden önce o parametre yazılır
        (uçak kaydedip aynı değeri döndürünce kabul sayılır). Uçak GUIDED ya da AUTO'daysa ek olarak
        MAV_CMD_DO_CHANGE_SPEED gönderilir: görevdeki / önceki bir hız komutu parametreyi
        bastırıyor olabilir. (SITL'de denendi: DO_CHANGE_SPEED tek başına LOITER, RTL, CRUISE,
        FBWB, MANUAL'da ve yerde REDDEDİLİYOR; eski 'hız veri göndermiyor' hatası buydu.)"""
        self._komut_kuyrugu.put({"tur": "hiz", "deger": float(hiz_ms)})

    def parametre_yaz(self, ad: str, deger: float, etiket: str = ""):
        """Tek parametreyi yaz; uçak aynı değeri döndürünce komut_sonucu(etiket, True, ...)."""
        self._komut_kuyrugu.put({"tur": "param", "ad": str(ad), "deger": float(deger), "etiket": etiket or ad})

    def kalkis_yap(self, irtifa_m: float):
        """Kalkış: TKOFF_ALT yaz -> TAKEOFF modu -> ARM. ArduPlane TAKEOFF modunda ARM olunca
        gazı açar, pist yönünde kalkar ve TKOFF_ALT'a tırmanıp orada daire çizer.
        Sonuç (kalktı / kalkmadı ve sebebi) kayıt ve komut_sonucu ile bildirilir."""
        self._komut_kuyrugu.put({"tur": "kalkis", "irtifa": float(irtifa_m)})

    def otomatik_inis(self):
        """AUTOLAND: kalkış noktasına (eve) otomatik iniş. Uçakta AUTOLAND modu varsa (ArduPlane
        4.6+) o kullanılır: kalkışta kaydettiği pist yönünde yaklaşıp iner, görev gerekmez.
        Yoksa görevdeki iniş dizisine (DO_LAND_START), o da yoksa RTL'ye geçilir."""
        self._komut_kuyrugu.put({"tur": "autoland"})

    def acil_kurtar(self, irtifa_m: float, ileri_m: float = 250.0):
        """ACİL KURTARMA: burnun önündeki bir noktaya (keskin dönüş yapmadan) güvenli irtifada
        GUIDED git. Uçak reddederse LOITER + irtifa değiştirme ile aynı iş yapılır."""
        self._komut_kuyrugu.put({"tur": "kurtar", "irtifa": float(irtifa_m), "ileri": float(ileri_m)})

    def parametreleri_tazele(self):
        """Hız / kalkış / dönüş parametrelerini uçaktan yeniden oku."""
        self._komut_kuyrugu.put({"tur": "param_oku"})

    def irtifa_degistir(self, irtifa_m: float):
        """Hedef irtifayı değiştir (MAV_CMD_DO_CHANGE_ALTITUDE, kalkışa göre). GUIDED/LOITER'da geçerli;
        AUTO'da bir sonraki rota noktası kendi irtifasını yeniden dayatır."""
        self._komut_kuyrugu.put({"tur": "irtifa", "deger": float(irtifa_m)})

    def gorev_noktasina_atla(self, sira: int):
        """(S3) Görevi verilen öğeden sürdür (QGC'deki "Jump to item"). AUTO'daysa uçak hemen
        o noktaya döner; değilse AUTO'ya geçince oradan başlar. Onay: MISSION_CURRENT."""
        self._komut_kuyrugu.put({"tur": "nokta_atla", "sira": int(sira)})

    def inise_gec(self):
        """(S3) Görevdeki iniş dizisine geç (MAV_CMD_DO_LAND_START). Görevde DO_LAND_START
        öğesi yoksa uçak reddeder. Sonuç komut_sonucu sinyaliyle gelir."""
        self._komut_kuyrugu.put({"tur": "inis"})

    def durdur(self):
        """Thread'e 'kapan' der. Hemen kapanmaz; döngünün o turu biter, sonra çıkar.
        Çağıran taraf ardından worker.wait() ile bitmesini bekler."""
        self._calisiyor = False


    def test_sifirla(self):
        """Telemetri Testi penceresinin sayaçları (bağlantı yöntemlerini karşılaştırmak için).
        Sözlük bir kerede değiştirilir; arayüz okurken yarım kalmış bir hal görmez."""
        eski = getattr(self, "test", None)
        self.test = {"baslangic": time.monotonic(), "tur": {}, "alinan": 0, "kayip": 0, "bozuk": 0,
                     "kopma": 0, "ilk_hb_sn": eski["ilk_hb_sn"] if eski else None}

    def run(self):
        """worker.start() çağrılınca Qt bu fonksiyonu YENİ bir thread'de çalıştırır.
        Fonksiyon bittiğinde thread de biter."""
        self._calisiyor = True
        self._acilis = time.monotonic()

        bekleme = float(getattr(config, "MAVLINK_ILK_BEKLEME_SN", 15.0))
        surekli = bool(getattr(config, "MAVLINK_SUREKLI_DENE", True))
        deneme = 0
        bauds = [self._baud] + [b for b in (57600, 115200, 921600, 230400)
                                if b != self._baud]
        baud_sira = 0
        if self._seri_mi():
            bekleme = min(bekleme, 6.0)
        while True:
            if self._baglanti is None:
                try:
                    if deneme == 0:
                        self._kayit("bilgi", f"Bağlantı açılıyor: {self._adres}")
                    self._baglanti = mavutil.mavlink_connection(
                        self._adres, baud=self._baud, source_system=255, **({"retries": 0} if deneme else {})
                    )
                except Exception as hata:
                    self._baglanti = None
                    hata = self._acilis_hatasi_metni(hata)
                    deneme += 1
                    if not surekli:
                        self.baglanti_durumu.emit(False, f"Bağlantı açılamadı: {hata}")
                        return
                    if deneme == 1 or deneme % 10 == 0:
                        self.baglanti_durumu.emit(False, f"Bağlantı açılamadı: {hata} · yeniden deneniyor")
                    for _ in range(30):
                        if not self._calisiyor:
                            return
                        time.sleep(0.1)
                    continue
                self._tcp_kancalarini_tak()
                self._tlog_bagla()
                if deneme == 0:
                    self._kayit("bilgi", "Uçak bekleniyor")
            if self._ilk_heartbeat_bekle(zaman_asimi=bekleme):
                break
            if not self._calisiyor:
                self._baglantiyi_kapat()
                return
            deneme += 1
            if not surekli:
                self.baglanti_durumu.emit(False, "Uçak cevap vermedi")
                self._baglantiyi_kapat()
                return
            if self._seri_mi():
                self.baglanti_durumu.emit(False, f"Telsizden veri gelmiyor: uçak açık mı, telsizler eşleşti mi? "
                                                 f"· yeniden deneniyor ({deneme})")
            else:
                self.baglanti_durumu.emit(False, f"Uçak cevap vermedi · yeniden deneniyor ({deneme})")
            if self._tcp_mi() or getattr(self, "_port_hatasi", False):
                self._port_hatasi = False
                self._baglantiyi_kapat()
            elif self._seri_mi() and self._baglanti is not None:
                baud_sira = (baud_sira + 1) % len(bauds)
                self._baud = bauds[baud_sira]
                self._kayit("bilgi", f"Telsizden veri yok; baud {self._baud} deneniyor")
                self._baglantiyi_kapat()
        if deneme:
            self._kayit("basari", f"Uçak {deneme}. denemeden sonra cevap verdi")
        if self._seri_mi() and self._baud != bauds[0]:
            self._kayit("uyari", f"Telsiz baud hızı {self._baud} çıktı (ayarlarda {bauds[0]} yazıyor). "
                                 f"Ayarlar'da {self._baud} seçerseniz bir dahakine hemen bağlanır")
        if self.ucagi_temizle:
            self.ucagi_temizle = False
            try:
                self._ucagi_temizle()
            except Exception as hata:
                self._kayit("uyari", f"Uçaktaki eski rota / sınır silinemedi: {hata}")

        with self._kilit:
            self._veri.bagli = True
        self.baglanti_durumu.emit(
            True, f"Bağlandı · sistem {self._baglanti.target_system}"
        )

        self._veri_akisi_iste()
        self._modlari_yaz()
        self._parametreleri_oku()

        while self._calisiyor:
            if self._baglanti is None:
                self._yeniden_baglanmayi_dene()
            else:
                try:
                    self._komut_kuyrugunu_isle()

                    mesaj = self._baglanti.recv_match(blocking=True, timeout=0.05)
                    if mesaj is not None:
                        self._mesaji_isle(mesaj)

                    self._gcs_heartbeat_gonder()
                except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError) as hata:
                    if self._tcp_mi():
                        self._tcp_koptu(hata)
                    elif self._seri_mi():
                        self._seri_koptu(hata)
                except OSError as hata:
                    if self._seri_mi():
                        self._seri_koptu(hata)
                    else:
                        self._hata_kaydet(f"MAVLink döngü hatası: {hata}")
                        time.sleep(0.1)
                except Exception as hata:
                    self._hata_kaydet(f"MAVLink döngü hatası: {hata}")
                    time.sleep(0.1)

            if self._baglanti is not None and self._seri_mi() and getattr(self._baglanti, "portdead", False):
                self._seri_koptu("yazılamıyor")

            self._bekcileri_kontrol_et()

            if self._baglanti is not None and self._tcp_mi() and not self.anlik_veri().bagli \
                    and time.monotonic() - self._son_heartbeat_zamani() > 2 * config.HEARTBEAT_ZAMAN_ASIMI_SN:
                self._tcp_koptu("heartbeat uzun süredir yok")

        self._baglantiyi_kapat()
        with self._kilit:
            self._veri.bagli = False
        self.baglanti_durumu.emit(False, "Bağlantı kapatıldı")


    def _ucagi_temizle(self):
        """Temiz başlangıç (simülasyon başlatıcısı, --ucagi-temizle): ilk bağlantıda, köprü açılıp
        QGC / MP uçağı görmeden ÖNCE uçaktaki eski görev rotasını ve sınırı sil (MISSION_CLEAR_ALL)
        ve çiti kapat. Uçak ARM'daysa (havada olabilir) dokunulmaz."""
        with self._kilit:
            arm = self._veri.arm
        if arm:
            self._kayit("hata", "Uçak ARM'da: önceki simülasyon hâlâ açık, rota ve sınır silinmedi. "
                                "Görev çubuğundaki 'SITL ArduPlane' penceresini kapatıp baslat_komuta.bat'ı "
                                "yeniden çalıştırın")
            return
        silinen = []
        for tip, ad in ((mav.MAV_MISSION_TYPE_MISSION, "rota"), (mav.MAV_MISSION_TYPE_FENCE, "sınır")):
            self._baglanti.mav.mission_clear_all_send(self._baglanti.target_system,
                                                      self._baglanti.target_component, mission_type=tip)
            bitis = time.monotonic() + 3.0
            while self._calisiyor and time.monotonic() < bitis:
                m = self._baglanti.recv_match(type="MISSION_ACK", blocking=True, timeout=0.3)
                if m is not None and getattr(m, "mission_type", 0) == tip:
                    if m.type == mav.MAV_MISSION_ACCEPTED:
                        silinen.append(ad)
                    break
        self._baglanti.mav.command_long_send(self._baglanti.target_system, self._baglanti.target_component,
                                             mav.MAV_CMD_DO_FENCE_ENABLE, 0, 0, 0, 0, 0, 0, 0, 0)
        if len(silinen) == 2:
            self._kayit("basari", "Temiz başlangıç: uçaktaki eski rota ve sınır silindi")
        else:
            eksik = ", ".join(a for a in ("rota", "sınır") if a not in silinen)
            self._kayit("uyari", f"Temiz başlangıç: uçaktaki eski {eksik} silinemedi (uçak cevap vermedi)")

    def _ucak_turunu_denetle(self, hb):
        """ARES ArduPilot'lu sabit kanat (ArduPlane) için yazıldı. Başka donanım / yazılım
        bağlanırsa operatör baştan bilsin: modlar, rota ve kalkan farklı çalışabilir."""
        self._ardupilot = hb.autopilot == mav.MAV_AUTOPILOT_ARDUPILOTMEGA
        self._vtol = hb.type != mav.MAV_TYPE_FIXED_WING
        if hb.autopilot != mav.MAV_AUTOPILOT_ARDUPILOTMEGA:
            ad = {mav.MAV_AUTOPILOT_PX4: "PX4"}.get(hb.autopilot, f"otopilot {hb.autopilot}")
            self._kayit("hata", f"Bağlanan uçak ArduPilot değil ({ad}). ARES ArduPlane için yazıldı: "
                                f"mod değiştirme, rota ve HSS kalkanı yanlış çalışabilir; Mission Planner / "
                                f"QGC ile uçun")
            return
        sabit_kanat = {mav.MAV_TYPE_FIXED_WING} | {getattr(mav, f"MAV_TYPE_VTOL_{a}", -1) for a in (
            "DUOROTOR", "QUADROTOR", "TILTROTOR", "FIXEDROTOR", "TAILSITTER", "TILTWING", "RESERVED5")}
        if hb.type not in sabit_kanat:
            self._kayit("hata", f"Bağlanan araç sabit kanat değil (MAVLink tipi {hb.type}). ARES ArduPlane "
                                f"için yazıldı: mod adları ve komutlar farklı olabilir")

    def _ilk_heartbeat_bekle(self, zaman_asimi: float) -> bool:
        """Kısa aralıklarla HEARTBEAT arar. Bu sırada durdur() çağrılırsa vazgeçer."""
        bitis = time.monotonic() + zaman_asimi
        son_hb = 0.0
        while self._calisiyor and time.monotonic() < bitis:
            if self._adres.startswith("udpout:") and time.monotonic() - son_hb > 1.0:
                # Uçak dinliyorsa önce biz yollamalıyız: cevabı bu porta gönderir
                son_hb = time.monotonic()
                try:
                    self._baglanti.mav.heartbeat_send(mav.MAV_TYPE_GCS, mav.MAV_AUTOPILOT_INVALID, 0, 0,
                                                      mav.MAV_STATE_ACTIVE)
                except OSError:
                    pass
            try:
                hb = self._baglanti.recv_match(type="HEARTBEAT", blocking=True, timeout=0.5)
            except OSError:
                self._port_hatasi = True
                return False
            if hb is not None and hb.type != mav.MAV_TYPE_GCS and hb.autopilot != mav.MAV_AUTOPILOT_INVALID:
                self._baglanti.target_system = hb.get_srcSystem()
                self._baglanti.target_component = hb.get_srcComponent()
                self._hedef_sistem = hb.get_srcSystem()
                self._hedef_bilesen = hb.get_srcComponent()
                self._baglanti_zamani = time.monotonic()
                if self.test["ilk_hb_sn"] is None:
                    self.test["ilk_hb_sn"] = self._baglanti_zamani - self._acilis
                self._mesaji_isle(hb)
                self._ucak_turunu_denetle(hb)
                return True
        return False


    def _tcp_mi(self) -> bool:
        return self._adres.startswith("tcp:")

    def _acilis_hatasi_metni(self, hata) -> str:
        """Seri port açılamadıysa sebebi anlaşılır yaz (Windows'un İngilizce / Türkçe mesajları)."""
        metin = str(hata)
        if not self._seri_mi():
            return metin
        kucuk = metin.lower()
        if "permission" in kucuk or "erişim" in kucuk or "access is denied" in kucuk or "busy" in kucuk:
            return (f"{self._adres} başka bir program tarafından kullanılıyor (Mission Planner / QGC telsize "
                    f"doğrudan bağlı mı?)")
        if "filenotfound" in kucuk or "cannot find" in kucuk or "no such file" in kucuk or "bulunamıyor" in kucuk:
            return f"{self._adres} bulunamadı: telsiz takılı mı, COM numarası doğru mu?"
        if "semaphore" in kucuk or "semafor" in kucuk or "timeout" in kucuk:
            return f"{self._adres} cevap vermiyor: telsizi USB'den çıkarıp yeniden takın"
        return metin

    def _seri_mi(self) -> bool:
        """Telsiz / USB seri port mu (COM5, /dev/ttyUSB0)? Ağ adresleri 'tcp:' / 'udp...' ile başlar."""
        return not self._adres.lower().startswith(("tcp", "udp"))

    def _seri_koptu(self, sebep):
        """USB telsiz çıktı ya da sürücü takıldı (titreşim, gevşek kablo, parazit): portu kapat,
        birkaç saniyede bir yeniden aç. Takılınca kendiliğinden bağlanır. Eskiden döngü her
        turda hata alıp duruyordu: telsiz geri takılsa bile ARES (ve köprüdeki MP) uçağı
        bir daha görmüyordu."""
        self._kayit("hata", f"Telsiz portu ({self._adres}) koptu: {sebep}. Kablo / USB kontrol edin; "
                            f"takılınca kendiliğinden yeniden bağlanılacak")
        self._tcp_koptu(sebep, sessiz=True)

    def _tcp_kancalarini_tak(self):
        """pymavlink'in TCP sınıfı, karşı taraf bağlantıyı kapatınca terminale sürekli
        "EOF on TCP socket" yazıp kendi kendine yeniden bağlanmaya çalışır. Biz bu
        durumu kendimiz yönetmek istiyoruz: o fonksiyonları, hata FIRLATAN küçük bir
        fonksiyonla değiştiriyoruz. Hata, ana döngüdeki except bloğuna düşer ve
        _tcp_koptu() çalışır. (Python'da bir nesnenin metodunu çalışırken değiştirmek
        mümkündür; buna 'monkey patching' denir. Dikkatli kullanılmalı!)"""
        if not self._tcp_mi() or self._baglanti is None:
            return

        def koptu():
            raise ConnectionAbortedError("uçak bağlantıyı kapattı")

        self._baglanti.handle_eof = koptu
        self._baglanti.handle_disconnect = koptu

    def _son_heartbeat_zamani(self) -> float:
        with self._kilit:
            return max(self._veri.son_heartbeat, self._baglanti_zamani)

    def _tcp_koptu(self, sebep, sessiz: bool = False):
        """TCP bağlantısı (ya da seri port) koptu: kapat, yeniden deneme moduna geç."""
        self._son_seq = {}
        if not sessiz:
            self._kayit("uyari", f"Uçakla TCP bağlantısı koptu ({sebep}). "
                                 f"Birkaç saniyede bir yeniden bağlanılacak...")
        self._baglantiyi_kapat()
        self._son_yeniden_deneme = time.monotonic()
        if self._rota is not None:
            if self._rota["yon"] == "yukle" and self._rota["tip"] == mav.MAV_MISSION_TYPE_FENCE:
                self.cit_yukleme_sonucu.emit(False, "Bağlantı koptu, sınır yüklenemedi")
            elif self._rota["yon"] == "yukle":
                self.rota_yukleme_sonucu.emit(False, "Bağlantı koptu, rota yüklenemedi", self._rota["liste"])
            self._rota = None

    def _yeniden_baglanmayi_dene(self):
        """Uçak (ör. deneme uçağı) yeniden başlatıldığında otomatik bağlanmak için."""
        time.sleep(0.05)
        simdi = time.monotonic()
        if simdi - self._son_yeniden_deneme < 3.0:
            return
        self._son_yeniden_deneme = simdi
        try:
            if self._seri_mi():
                self._baglanti = mavutil.mavlink_connection(self._adres, baud=self._baud, source_system=255)
            else:
                self._baglanti = mavutil.mavlink_connection(self._adres, source_system=255, retries=0)
        except Exception:
            self._baglanti = None
            return
        self._tcp_kancalarini_tak()
        self._tlog_bagla()
        self._baglanti.target_system = self._hedef_sistem
        self._baglanti.target_component = self._hedef_bilesen
        self._baglanti_zamani = time.monotonic()
        self._veri_akisi_iste()
        self._kayit("basari", "Telsiz portu yeniden açıldı" if self._seri_mi() else "Uçağa yeniden bağlanıldı")

    def _hata_kaydet(self, metin: str):
        """Aynı hata metnini en fazla 5 saniyede bir log'a yazar."""
        simdi = time.monotonic()
        onceki_metin, onceki_zaman = self._son_hata
        if metin != onceki_metin or simdi - onceki_zaman > 5.0:
            self._kayit("hata", metin)
            self._son_hata = (metin, simdi)

    def _veri_akisi_iste(self):
        """Uçaktan hangi mesajı saniyede kaç kez göndereceğini ister.

        MODERN YÖNTEM (ekibin kullandığı): Her mesaj türü için ayrı bir
        MAV_CMD_SET_MESSAGE_INTERVAL komutu. param1 = mesaj numarası,
        param2 = iki mesaj arası süre (MİKROsaniye). 10 Hz -> 100.000 µs.
        Avantajı: batarya için 1 Hz, konum için 10 Hz gibi ince ayar yapılabilir.

        Uçak bu komutu desteklemezse (ya da 3 sn içinde cevap gelmezse) bekçi
        eski yönteme (REQUEST_DATA_STREAM) düşer: _eski_veri_akisi_iste().
        """
        self._akis = {"gonderilen": 0, "kabul": 0, "ret": 0,
                      "zaman": time.monotonic(), "bitti": False}
        for mesaj_adi, hz in config.MAVLINK_MESAJ_HIZLARI.items():
            mesaj_id = getattr(mav, f"MAVLINK_MSG_ID_{mesaj_adi}", None)
            if mesaj_id is None or hz <= 0:
                continue
            if self._seri_mi():
                hz = min(hz, config.MAVLINK_SERI_AZAMI_HZ)
            self._sessiz_komut_gonder(mav.MAV_CMD_SET_MESSAGE_INTERVAL,
                                      [mesaj_id, 1_000_000 / hz])
            self._akis["gonderilen"] += 1

        self._sessiz_komut_gonder(mav.MAV_CMD_REQUEST_MESSAGE, [mav.MAVLINK_MSG_ID_HOME_POSITION])

    def _sessiz_komut_gonder(self, komut: int, parametreler: list):
        """Cevabı tek tek arayüze bildirilmeyecek 'arka plan' komutları için.
        (Aynı türden 7 komut art arda gidiyor; her birinin sonucunu log'a
        yazmak kalabalık yapardı. Özet _ack_isle'de tutuluyor.)"""
        p = (parametreler + [0] * 7)[:7]
        self._baglanti.mav.command_long_send(
            self._baglanti.target_system, self._baglanti.target_component,
            komut, 0, *p)

    def _eski_veri_akisi_iste(self):
        """ESKİ YÖNTEM: Tüm veri gruplarını tek komutla saniyede N kez iste.

        REQUEST_DATA_STREAM eski ama ArduPilot'ta hâlâ çalışan basit bir yöntem.
        Modern yöntem çalışmazsa yedek olarak kullanılıyor.
        """
        self._baglanti.mav.request_data_stream_send(
            self._baglanti.target_system,
            self._baglanti.target_component,
            mav.MAV_DATA_STREAM_ALL,
            min(config.MAVLINK_VERI_HIZI_HZ, config.MAVLINK_SERI_AZAMI_HZ) if self._seri_mi()
            else config.MAVLINK_VERI_HIZI_HZ,
            1,
        )

    def _gcs_heartbeat_gonder(self):
        """Biz de saniyede bir HEARTBEAT göndeririz: "Yer istasyonu burada".

        Neden önemli? ArduPilot'ta "GCS failsafe" özelliği açıksa, uçak yer
        istasyonunun heartbeat'ini belli bir süre duymazsa eve dönüşe (RTL)
        geçer. Yani bu sinyal uçağın güvenlik sisteminin bir parçasıdır.
        """
        simdi = time.monotonic()
        if simdi - self._son_gcs_heartbeat >= 1.0:
            self._baglanti.mav.heartbeat_send(
                mav.MAV_TYPE_GCS,
                mav.MAV_AUTOPILOT_INVALID,
                0, 0, mav.MAV_STATE_ACTIVE,
            )
            self._son_gcs_heartbeat = simdi


    def _mesaji_isle(self, mesaj):
        """Gelen her MAVLink mesajını türüne göre ilgili alanlara yazar.

        MAVLink'te her mesajın bir türü (get_type) ve alanları vardır.
        Mesaj tanımları: https://mavlink.io/en/messages/common.html
        Not: MAVLink tam sayı kullanmayı sever; bu yüzden birim dönüşümleri var
        (enlem 1e7 ile çarpılmış gelir, irtifa milimetre gelir vb.).
        """
        tur = mesaj.get_type()

        if tur == "HEARTBEAT" and self._baglanti is not None:
            self._baglanti.target_system = self._hedef_sistem
            self._baglanti.target_component = self._hedef_bilesen

        if tur == "BAD_DATA":
            self.test["bozuk"] += 1
            return
        self._kalite_say(mesaj, tur)

        if tur == "COMMAND_ACK":
            self._ack_isle(mesaj)
            return
        if tur == "PARAM_VALUE":
            self._param_degeri_isle(mesaj)
        if tur == "STATUSTEXT":
            self._statustext_isle(mesaj)
            return
        if tur in ("MISSION_COUNT", "MISSION_ITEM_INT", "MISSION_ITEM",
                   "MISSION_REQUEST_INT", "MISSION_REQUEST", "MISSION_ACK"):
            self._rota_mesaji_isle(tur, mesaj)
            return

        with self._kilit:
            v = self._veri

            if tur == "HEARTBEAT":
                if mesaj.type == mav.MAV_TYPE_GCS:
                    return
                if self._hedef_sistem is not None and (mesaj.get_srcSystem(), mesaj.get_srcComponent()) \
                        != (self._hedef_sistem, self._hedef_bilesen):
                    return
                v.mod = mavutil.mode_string_v10(mesaj)
                v.arm = bool(mesaj.base_mode & mav.MAV_MODE_FLAG_SAFETY_ARMED)
                v.son_heartbeat = time.monotonic()

            elif tur == "GLOBAL_POSITION_INT":
                v.enlem = mesaj.lat / 1e7
                v.boylam = mesaj.lon / 1e7
                v.irtifa = mesaj.relative_alt / 1000.0
                if mesaj.hdg != 65535:
                    v.yonelme = mesaj.hdg / 100.0
                v.konum_var = not (mesaj.lat == 0 and mesaj.lon == 0)

            elif tur == "ATTITUDE":
                v.yatis = math.degrees(mesaj.roll)
                v.dikilme = math.degrees(mesaj.pitch)

            elif tur == "VFR_HUD":
                v.hava_hizi = mesaj.airspeed
                v.yer_hizi = mesaj.groundspeed
                v.gaz = mesaj.throttle
                v.tirmanma = mesaj.climb

            elif tur == "RADIO_STATUS":
                v.rssi = round(mesaj.rssi / 2.55)
                v.uzak_rssi = round(mesaj.remrssi / 2.55)

            elif tur == "NAV_CONTROLLER_OUTPUT":
                v.hedef_yatis = mesaj.nav_roll
                v.hedef_dikilme = mesaj.nav_pitch
                v.hedef_yon = mesaj.target_bearing % 360
                v.nokta_mesafe = mesaj.wp_dist
                v.irtifa_hatasi = mesaj.alt_error
                # ArduPlane aspd_error'u cm/s gönderir (MAVLink tanımı m/s dese de). Eskiden
                # 'Hedef hız 1536 m/s' görünüyordu.
                v.hiz_hatasi = mesaj.aspd_error / 100.0 if self._ardupilot else mesaj.aspd_error
                v.nav_zaman = time.monotonic()

            elif tur == "RC_CHANNELS":
                v.rc_kanallari = tuple(getattr(mesaj, f"chan{i}_raw") for i in range(1, 9))

            elif tur == "SYSTEM_TIME":
                if mesaj.time_unix_usec > 0:
                    v.gps_saati_us = mesaj.time_unix_usec

            elif tur == "HOME_POSITION":
                v.ev_enlem = mesaj.latitude / 1e7
                v.ev_boylam = mesaj.longitude / 1e7
                v.ev_var = not (mesaj.latitude == 0 and mesaj.longitude == 0)

            elif tur == "SYS_STATUS":
                if mesaj.voltage_battery != 65535:
                    v.batarya_voltaj = mesaj.voltage_battery / 1000.0
                v.batarya_yuzde = mesaj.battery_remaining
                v.batarya_akim = mesaj.current_battery / 100.0 if mesaj.current_battery >= 0 else -1.0
                if mesaj.onboard_control_sensors_present & MAV_SYS_STATUS_PREARM_CHECK:
                    v.hazir = 1 if mesaj.onboard_control_sensors_health & MAV_SYS_STATUS_PREARM_CHECK else 0
                simdi = time.monotonic()
                self._prearm = {m: t for m, t in self._prearm.items() if simdi - t < PREARM_GECERLILIK_SN}
                v.prearm_mesajlari = tuple(sorted(self._prearm, key=self._prearm.get, reverse=True))

            elif tur == "WIND":
                v.ruzgar_yon = mesaj.direction % 360
                v.ruzgar_hiz = mesaj.speed

            elif tur == "MISSION_CURRENT":
                a = self._atlanan
                if a is not None and time.monotonic() - a[1] < 5.0 and mesaj.seq == a[0]:
                    self._kayit("basari", f"✔ Uçak görevi {mesaj.seq}. noktadan sürdürüyor")
                    self._atlanan = None
                v.gorev_sira = mesaj.seq
                toplam = getattr(mesaj, "total", 0) or 0
                v.gorev_toplam = toplam if toplam != 65535 else 0

            elif tur == "GPS_RAW_INT":
                v.gps_fix = mesaj.fix_type
                v.uydu_sayisi = mesaj.satellites_visible

            elif tur == "EKF_STATUS_REPORT":
                v.ekf_bayrak = int(mesaj.flags)
                v.ekf_hiz = float(mesaj.velocity_variance)
                v.ekf_yatay = float(mesaj.pos_horiz_variance)
                v.ekf_dikey = float(mesaj.pos_vert_variance)
                v.ekf_pusula = float(mesaj.compass_variance)
                v.ekf_arazi = float(mesaj.terrain_alt_variance)
                v.ekf_zaman = time.monotonic()

            elif tur == "VIBRATION":
                v.titresim_x = float(mesaj.vibration_x)
                v.titresim_y = float(mesaj.vibration_y)
                v.titresim_z = float(mesaj.vibration_z)
                v.kirpma = int(mesaj.clipping_0) + int(mesaj.clipping_1) + int(mesaj.clipping_2)
                v.titresim_zaman = time.monotonic()

    def _statustext_isle(self, mesaj):
        """Uçağın yazdığı metin mesajlarını (ör. "Arming motors") kayda geçirir."""
        if mesaj.severity <= mav.MAV_SEVERITY_ERROR:
            seviye = "hata"
        elif mesaj.severity <= mav.MAV_SEVERITY_WARNING:
            seviye = "uyari"
        else:
            seviye = "bilgi"
        metin = str(mesaj.text).strip()
        simdi_ = time.monotonic()
        son_metinler = self.__dict__.setdefault("_son_statustext", {})
        tekrar = simdi_ - son_metinler.get(metin, -1e9) < (15.0 if seviye != "bilgi" else 120.0)
        son_metinler[metin] = simdi_
        if len(son_metinler) > 200:
            son_metinler.clear()
        if not sitl_kimligi_mi(metin) and not tekrar:
            self._kayit(seviye, f"İHA: {turkcele(metin)}")
        if metin.lower().startswith("prearm:"):
            sebep = metin[7:].strip()
            with self._kilit:
                self._prearm[sebep] = time.monotonic()
                self._veri.prearm_mesajlari = tuple(sorted(self._prearm, key=self._prearm.get, reverse=True))

    def _kalite_say(self, mesaj, tur: str):
        """Her gelen pakette: sıra numarası boşluğu var mı? (paket kaybı ölçümü)"""
        kaynak = (mesaj.get_srcSystem(), mesaj.get_srcComponent())
        if kaynak[0] != self._hedef_sistem:
            return
        seq = mesaj.get_seq()
        son = self._son_seq.get(kaynak)
        if son is not None:
            bosluk = (seq - son - 1) % 256
            if bosluk < 128:
                self._kalite["kayip"] += bosluk
        self._son_seq[kaynak] = seq
        self._kalite["alinan"] += 1
        t = self.test
        t["alinan"] += 1
        if son is not None and bosluk < 128:
            t["kayip"] += bosluk
        ad = tur if kaynak[1] == self._hedef_bilesen else f"{tur} (bileşen {kaynak[1]})"
        t["tur"][ad] = t["tur"].get(ad, 0) + 1
        with self._kilit:
            self._veri.son_mesaj = time.monotonic()

    def _kaliteyi_hesapla(self, simdi: float):
        """2 saniyede bir: kayıp yüzdesi ve mesaj hızı. Sayaçlar sıfırlanır (kayan pencere)."""
        k = self._kalite
        gecen = simdi - k["zaman"]
        if gecen < 2.0:
            return
        toplam = k["alinan"] + k["kayip"]
        with self._kilit:
            self._veri.paket_kaybi = 100.0 * k["kayip"] / toplam if toplam else 0.0
            self._veri.mesaj_hizi = k["alinan"] / gecen
        self._kalite = {"alinan": 0, "kayip": 0, "zaman": simdi}

    def _ack_isle(self, mesaj):
        """COMMAND_ACK geldiğinde: bu cevap hangi komuta ait? Sonucu bildir.

        2026 videosundaki ilke: "İHA komutu reddederse haritadaki hedef işareti
        değişmez. Operatör sadece aracın fiilen kabul ettiği komutları görür."
        -> Arayüz, harita işaretini SADECE burada 'basarili=True' gelirse günceller.
        """
        if mesaj.command == mav.MAV_CMD_SET_MESSAGE_INTERVAL:
            if mesaj.result == mav.MAV_RESULT_ACCEPTED:
                self._akis["kabul"] += 1
            else:
                self._akis["ret"] += 1
            a = self._akis
            if not a["bitti"] and a["kabul"] + a["ret"] >= a["gonderilen"]:
                a["bitti"] = True
                if a["ret"] == 0:
                    self._kayit("basari", f"Veri akışı ayarlandı: {a['kabul']} mesaj türü")
                else:
                    self._kayit("uyari", f"{a['ret']} mesaj hızı reddedildi, eski yönteme geçiliyor")
                    self._eski_veri_akisi_iste()
            return
        if mesaj.command == mav.MAV_CMD_REQUEST_MESSAGE:
            return

        bekleyen = self._ack_bekleyenler.pop(mesaj.command, None)
        if bekleyen is None:
            if not getattr(self, "_kopru", None):
                self._kayit("bilgi", f"Beklenmeyen komut cevabı: komut {mesaj.command}, sonuç {mesaj.result}")
            return

        basarili = mesaj.result == mav.MAV_RESULT_ACCEPTED
        if not basarili and bekleyen["ad"] == "ACİL KURTARMA":
            self._kayit("uyari", "Uçak GUIDED noktasını reddetti: LOITER + irtifa değiştirme deneniyor")
            tablo = self._baglanti.mode_mapping() or {}
            if "LOITER" in tablo:
                self._command_long_gonder("ACİL KURTARMA (LOITER)", mav.MAV_CMD_DO_SET_MODE,
                                          [mav.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, tablo["LOITER"]])
                irtifa = getattr(self, "_kurtarma", {}).get("irtifa", config.GUVENLI_IRTIFA_M)
                self._baglanti.mav.command_long_send(self._baglanti.target_system, self._baglanti.target_component,
                                                     mav.MAV_CMD_DO_CHANGE_ALTITUDE, 0, irtifa,
                                                     mav.MAV_FRAME_GLOBAL_RELATIVE_ALT, 0, 0, 0, 0, 0)
        if bekleyen["ad"].startswith("~HIZ") and not basarili:
            return
        sonuc_adi = mav.enums["MAV_RESULT"][mesaj.result].name if \
            mesaj.result in mav.enums["MAV_RESULT"] else str(mesaj.result)
        aciklama = "Kabul edildi" if basarili else f"Reddedildi ({sonuc_adi})"
        self.komut_sonucu.emit(bekleyen["ad"], basarili, aciklama, bekleyen["ekstra"])


    def _komut_kuyrugunu_isle(self):
        """Kuyrukta bekleyen tüm komutları sırayla uçağa gönderir."""
        while True:
            try:
                is_ = self._komut_kuyrugu.get_nowait()
            except queue.Empty:
                return

            tur = is_["tur"]
            if tur == "arm":
                self._arm_gonder(is_["arm"])
            elif tur == "mod":
                self._mod_gonder(is_["mod"])
            elif tur == "git":
                self._git_gonder(is_["enlem"], is_["boylam"], is_["irtifa"], is_["ad"])
            elif tur == "rota_indir":
                self._rota_indirmeyi_baslat()
            elif tur == "rota_yukle":
                self._rota_yuklemeyi_baslat(is_["ogeler"])
            elif tur == "hiz":
                self._hiz_gonder(is_["deger"])
            elif tur == "param":
                self._param_gonder(is_["ad"], is_["deger"], is_["etiket"])
            elif tur == "param_oku":
                self._parametreleri_oku()
            elif tur == "kalkis":
                self._kalkis_baslat(is_["irtifa"])
            elif tur == "autoland":
                self._autoland_gonder()
            elif tur == "kurtar":
                self._kurtarma_gonder(is_["irtifa"], is_["ileri"])
            elif tur == "irtifa":
                self._command_long_gonder(f"İRTİFA: {is_['deger']:.0f} m", mav.MAV_CMD_DO_CHANGE_ALTITUDE,
                                          [is_["deger"], mav.MAV_FRAME_GLOBAL_RELATIVE_ALT])
            elif tur == "cit_yukle":
                self._rota_yuklemeyi_baslat(is_["ogeler"], tip=mav.MAV_MISSION_TYPE_FENCE)
            elif tur == "cit_indir":
                self._rota_indirmeyi_baslat(tip=mav.MAV_MISSION_TYPE_FENCE)
            elif tur == "nokta_atla":
                self._atlanan = (is_["sira"], time.monotonic())
                self._baglanti.mav.mission_set_current_send(
                    self._baglanti.target_system, self._baglanti.target_component, is_["sira"])
                self._kayit("bilgi", f"Komut gönderildi: görevi {is_['sira']}. noktadan sürdür")
            elif tur == "inis":
                self._command_long_gonder("İNİŞE GEÇ", MAV_CMD_DO_LAND_START, [0])

    def _command_long_gonder(self, ad: str, komut: int, parametreler: list, ekstra=None):
        """COMMAND_LONG: 7 adet ondalık parametre taşıyan genel amaçlı komut mesajı.
        Gönderdikten sonra komutu 'ACK bekleyenler' listesine ekler."""
        p = (parametreler + [0] * 7)[:7]
        self._baglanti.mav.command_long_send(
            self._baglanti.target_system,
            self._baglanti.target_component,
            komut,
            0,
            *p,
        )
        self._ack_bekleyenler[komut] = {"ad": ad, "zaman": time.monotonic(), "ekstra": ekstra}
        self._kayit("bilgi", f"Komut gönderildi: {ad}")

    # ---- parametreler -------------------------------------------------------------------
    def _parametreleri_oku(self):
        if self._baglanti is None:
            return
        self._param_okuma = time.monotonic()
        for ad in list(OKUNAN_PARAMETRELER) + list(ESKI_PARAMETRE_ADLARI):
            self._baglanti.mav.param_request_read_send(self._baglanti.target_system,
                                                       self._baglanti.target_component, ad.encode("ascii"), -1)

    def _modlari_yaz(self):
        """Uçağın desteklediği bütün modlar (arayüzdeki açılır liste bunu gösterir)."""
        try:
            tablo = self._baglanti.mode_mapping() or {}
        except Exception:
            tablo = {}
        modlar = [ad for ad, _ in sorted(tablo.items(), key=lambda x: x[1])
                  if ad not in GIZLI_MODLAR and (self._vtol or not ad.startswith("Q") and ad != "LOITERALTQLAND")]
        with self._kilit:
            self._veri.modlar = tuple(modlar)

    def _param_degeri_isle(self, mesaj):
        ad = getattr(mesaj, "param_id", "")
        if isinstance(ad, (bytes, bytearray)):
            ad = bytes(ad).decode("ascii", "ignore")
        ad = str(ad).split("\x00")[0].strip()
        deger = float(mesaj.param_value)
        hedef_ad, carpan = ad, 1.0
        if ad in ESKI_PARAMETRE_ADLARI:
            hedef_ad, carpan = ESKI_PARAMETRE_ADLARI[ad]
        alan = OKUNAN_PARAMETRELER.get(hedef_ad)
        if alan is not None:
            with self._kilit:
                setattr(self._veri, alan, deger * carpan)
        b = self._param_yaz.get(ad)
        if b is not None and abs(deger - b["deger"]) <= max(1e-3, abs(b["deger"]) * 1e-5):
            del self._param_yaz[ad]
            self.komut_sonucu.emit(b["etiket"], True, f"{ad} = {deger:g} (uçak kaydetti)", None)
            sonra = b.get("sonra")
            if sonra is not None:
                sonra()

    def _param_gonder(self, ad: str, deger: float, etiket: str, sonra=None, sessiz: bool = False):
        self._param_yaz[ad] = {"deger": float(deger), "etiket": etiket, "zaman": time.monotonic(),
                               "deneme": 1, "sonra": sonra}
        self._baglanti.mav.param_set_send(self._baglanti.target_system, self._baglanti.target_component,
                                          ad.encode("ascii"), float(deger), MAV_PARAM_TYPE_REAL32)
        if not sessiz:
            self._kayit("bilgi", f"Parametre gönderildi: {ad} = {deger:g}")

    def _param_zaman_asimi(self, simdi: float):
        for ad, b in list(self._param_yaz.items()):
            if simdi - b["zaman"] < 1.5:
                continue
            if b["deneme"] >= 3:
                del self._param_yaz[ad]
                self.komut_sonucu.emit(b["etiket"], False, f"{ad} yazılamadı (uçak cevap vermedi)", None)
                continue
            b["deneme"] += 1
            b["zaman"] = simdi
            self._baglanti.mav.param_set_send(self._baglanti.target_system, self._baglanti.target_component,
                                              ad.encode("ascii"), b["deger"], MAV_PARAM_TYPE_REAL32)

    # ---- hız ------------------------------------------------------------------------------
    def _hiz_gonder(self, hiz: float):
        with self._kilit:
            v = self._veri
            en_az, en_cok, mod = v.hiz_min_param, v.hiz_max_param, v.mod
        if en_az > 0 and en_cok > 0 and not en_az <= hiz <= en_cok:
            self.komut_sonucu.emit(f"HIZ: {hiz:.0f} m/s", False,
                                   f"uçağın sınırı dışında (AIRSPEED_MIN {en_az:g} – AIRSPEED_MAX {en_cok:g} m/s)", None)
            return
        self._param_gonder("AIRSPEED_CRUISE", hiz, f"HIZ: {hiz:.0f} m/s (AIRSPEED_CRUISE)")
        if mod in ("GUIDED", "AUTO"):
            self._command_long_gonder(f"~HIZ (anlık, {mod})", mav.MAV_CMD_DO_CHANGE_SPEED, [0, hiz, -1])

    # ---- kalkış ---------------------------------------------------------------------------
    def _kalkis_baslat(self, irtifa: float):
        with self._kilit:
            v = self._veri.kopya()
        if v.arm and v.irtifa > 5:
            self.komut_sonucu.emit("KALKIŞ", False, "uçak zaten havada", None)
            return
        tablo = self._baglanti.mode_mapping() or {}
        if "TAKEOFF" not in tablo:
            self.komut_sonucu.emit("KALKIŞ", False, "bu uçakta TAKEOFF modu yok", None)
            return
        self._kalkis = {"zaman": time.monotonic(), "asama": "param", "irtifa": irtifa}

        def mod_ve_arm():
            self._command_long_gonder("MOD: TAKEOFF", mav.MAV_CMD_DO_SET_MODE,
                                      [mav.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, tablo["TAKEOFF"]])
            if not v.arm:
                self._baglanti.mav.command_long_send(self._baglanti.target_system, self._baglanti.target_component,
                                                     mav.MAV_CMD_COMPONENT_ARM_DISARM, 0, 1, 0, 0, 0, 0, 0, 0)
                self._ack_bekleyenler[mav.MAV_CMD_COMPONENT_ARM_DISARM] = {
                    "ad": "ARM (kalkış)", "zaman": time.monotonic(), "ekstra": None}
            if self._kalkis is not None:
                self._kalkis.update(asama="kalkiyor", zaman=time.monotonic())

        self._kayit("bilgi", f"Kalkış başlıyor: TKOFF_ALT = {irtifa:.0f} m, TAKEOFF modu, ARM")
        self._param_gonder("TKOFF_ALT", irtifa, "~TKOFF_ALT", sonra=mod_ve_arm, sessiz=True)

    def _kalkisi_izle(self, simdi: float):
        k = self._kalkis
        if k is None:
            return
        with self._kilit:
            v = self._veri.kopya()
        gecen = simdi - k["zaman"]
        if k["asama"] == "param":
            if gecen > 5.0:
                self._kalkis = None
                self.komut_sonucu.emit("KALKIŞ", False, "uçak TKOFF_ALT parametresine cevap vermedi", None)
            return
        if v.arm and v.mod == "TAKEOFF" and v.irtifa > 3 and v.hava_hizi > 8:
            if not k.get("havada"):
                k["havada"] = True
                self._kayit("basari", f"✈ Uçak kalktı: {v.irtifa:.0f} m, hava hızı {v.hava_hizi:.0f} m/s")
            if v.irtifa >= k["irtifa"] - 5:
                self._kalkis = None
                self.komut_sonucu.emit("KALKIŞ", True, f"kalkış irtifasına ({k['irtifa']:.0f} m) ulaşıldı; "
                                                       f"uçak orada daire çiziyor. Göreve: AUTO", None)
            return
        if gecen > 4.0 and not v.arm:
            self._kalkis = None
            sebep = v.prearm_mesajlari[0] if v.prearm_mesajlari else "uçak ARM'ı reddetti (Uçuş sekmesindeki sebeplere bakın)"
            self.komut_sonucu.emit("KALKIŞ", False, f"ARM olmadı: {sebep}", None)
        elif gecen > 4.0 and v.mod != "TAKEOFF" and not k.get("havada"):
            self._kalkis = None
            self.komut_sonucu.emit("KALKIŞ", False, f"uçak TAKEOFF moduna geçmedi (şu an {v.mod})", None)
        elif gecen > 15.0 and not k.get("havada"):
            self._kalkis = None
            self.komut_sonucu.emit("KALKIŞ", False, f"15 sn'de havalanmadı (irtifa {v.irtifa:.1f} m, hız "
                                                    f"{v.hava_hizi:.1f} m/s). Gaz / pervane / TKOFF_THR_* ayarlarına bakın", None)
        elif gecen > 90.0:
            self._kalkis = None

    # ---- iniş / kurtarma ------------------------------------------------------------------
    def _autoland_gonder(self):
        tablo = self._baglanti.mode_mapping() or {}
        if "AUTOLAND" in tablo:
            self._command_long_gonder("AUTOLAND (kalkış noktasına iniş)", mav.MAV_CMD_DO_SET_MODE,
                                      [mav.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, tablo["AUTOLAND"]])
            return
        self._kayit("uyari", "Uçakta AUTOLAND modu yok (ArduPlane 4.6 öncesi): görevdeki iniş dizisi deneniyor")
        self._command_long_gonder("AUTOLAND (iniş dizisi)", MAV_CMD_DO_LAND_START, [0])

    def _kurtarma_gonder(self, irtifa: float, ileri: float):
        with self._kilit:
            v = self._veri.kopya()
        if not v.konum_var:
            self.komut_sonucu.emit("ACİL KURTARMA", False, "uçağın konumu bilinmiyor", None)
            return
        a = math.radians(v.yonelme)
        enlem = v.enlem + ileri * math.cos(a) / 111_320.0
        boylam = v.boylam + ileri * math.sin(a) / (111_320.0 * math.cos(math.radians(v.enlem)))
        self._kurtarma = {"zaman": time.monotonic(), "irtifa": irtifa}
        self._git_gonder(enlem, boylam, irtifa, "ACİL KURTARMA")

    def _arm_gonder(self, arm: bool):
        self._command_long_gonder(
            "ARM" if arm else "DISARM",
            mav.MAV_CMD_COMPONENT_ARM_DISARM,
            [1 if arm else 0],
        )

    def _mod_gonder(self, mod_adi: str):
        mod_tablosu = self._baglanti.mode_mapping() or {}
        if mod_adi not in mod_tablosu:
            self.komut_sonucu.emit(f"MOD: {mod_adi}", False, "Bu uçak tipinde böyle bir mod yok", None)
            return
        self._command_long_gonder(
            f"MOD: {mod_adi}",
            mav.MAV_CMD_DO_SET_MODE,
            [mav.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, mod_tablosu[mod_adi]],
        )

    def _git_gonder(self, enlem: float, boylam: float, irtifa: float, ad: str):
        """MAV_CMD_DO_REPOSITION ile uçağı bir noktaya yönlendirir.

        COMMAND_INT kullanıyoruz çünkü koordinatlar tam sayı (x1e7) olarak gider;
        COMMAND_LONG'daki float'a göre çok daha hassastır (santimetre seviyesi).
        param2'deki CHANGE_MODE bayrağı: "gerekirse GUIDED moda kendin geç".
        """
        ekstra = {"enlem": enlem, "boylam": boylam, "irtifa": irtifa}
        self._baglanti.mav.command_int_send(
            self._baglanti.target_system,
            self._baglanti.target_component,
            mav.MAV_FRAME_GLOBAL_RELATIVE_ALT_INT,
            mav.MAV_CMD_DO_REPOSITION,
            0, 0,
            -1,
            mav.MAV_DO_REPOSITION_FLAGS_CHANGE_MODE,
            0,
            math.nan,
            int(enlem * 1e7),
            int(boylam * 1e7),
            float(irtifa),
        )
        self._ack_bekleyenler[mav.MAV_CMD_DO_REPOSITION] = {
            "ad": ad, "zaman": time.monotonic(), "ekstra": ekstra,
        }
        if not ad.startswith("~"):
            self._kayit("bilgi", f"Komut gönderildi: {ad} -> {enlem:.6f}, {boylam:.6f}, {irtifa:.0f} m")


    def _rota_indirmeyi_baslat(self, tip: int = mav.MAV_MISSION_TYPE_MISSION):
        """tip: MAV_MISSION_TYPE_MISSION (0) = görev rotası, MAV_MISSION_TYPE_FENCE (1) = sınır"""
        if self._rota is not None:
            self._kayit("uyari", "Devam eden bir rota aktarımı var, bitmesini bekleyin")
            return
        self._rota = {"yon": "indir", "liste": [], "sayi": -1, "beklenen": -1,
                      "zaman": time.monotonic(), "deneme": 0, "tip": tip}
        self._baglanti.mav.mission_request_list_send(
            self._baglanti.target_system, self._baglanti.target_component,
            mission_type=tip)
        ne = "Sınır" if tip == mav.MAV_MISSION_TYPE_FENCE else "Rota"
        self._kayit("bilgi", f"{ne} isteniyor")

    def _rota_yuklemeyi_baslat(self, ogeler: list, tip: int = mav.MAV_MISSION_TYPE_MISSION):
        """tip: MAV_MISSION_TYPE_MISSION (0) = görev rotası, MAV_MISSION_TYPE_FENCE (1) = sınır"""
        if self._rota is not None:
            self._kayit("uyari", "Devam eden bir rota aktarımı var, bitmesini bekleyin")
            if tip == mav.MAV_MISSION_TYPE_FENCE:
                self.cit_yukleme_sonucu.emit(False, "Başka bir aktarım sürüyor, tekrar deneyin")
            return
        liste = [dict(o, seq=i) for i, o in enumerate(ogeler)]
        self._rota = {"yon": "yukle", "liste": liste, "sayi": len(liste), "beklenen": 0,
                      "zaman": time.monotonic(), "deneme": 0, "tip": tip}
        self._baglanti.mav.mission_count_send(
            self._baglanti.target_system, self._baglanti.target_component, len(liste),
            mission_type=tip)
        ne = "Sınır" if tip == mav.MAV_MISSION_TYPE_FENCE else "Rota"
        self._kayit("bilgi", f"{ne} yükleniyor: {len(liste)} öğe")

    def _oge_iste(self, seq: int):
        """İndirmede bir sonraki öğeyi iste."""
        self._rota["beklenen"] = seq
        self._rota["zaman"] = time.monotonic()
        self._baglanti.mav.mission_request_int_send(
            self._baglanti.target_system, self._baglanti.target_component, seq,
            mission_type=self._rota["tip"])

    def _oge_gonder(self, seq: int):
        """Yüklemede uçağın istediği öğeyi gönder."""
        o = self._rota["liste"][seq]
        self._baglanti.mav.mission_item_int_send(
            self._baglanti.target_system, self._baglanti.target_component,
            seq,
            o.get("frame", mav.MAV_FRAME_GLOBAL_RELATIVE_ALT_INT),
            o["komut"],
            0,
            1,
            o.get("p1", 0), o.get("p2", 0), o.get("p3", 0), o.get("p4", 0),
            int(o["enlem"] * 1e7), int(o["boylam"] * 1e7), float(o["irtifa"]),
            mission_type=self._rota["tip"])
        self._rota["zaman"] = time.monotonic()

    def _rota_mesaji_isle(self, tur: str, mesaj):
        r = self._rota
        if r is None:
            return
        if getattr(mesaj, "mission_type", 0) != r["tip"]:
            return

        if r["yon"] == "indir":
            if tur == "MISSION_COUNT" and r["sayi"] >= 0:
                return
            if tur == "MISSION_COUNT":
                r["sayi"] = mesaj.count
                r["deneme"] = 0
                if mesaj.count == 0:
                    self._rota = None
                    if r.get("dogrula") is not None:
                        self._yukleme_dogrulandi(r["dogrula"], [])
                    elif r["tip"] == mav.MAV_MISSION_TYPE_FENCE:
                        self._kayit("uyari", "Uçakta yüklü sınır yok; Mini YKİ'deki sınır değiştirilmedi")
                    else:
                        self._kayit("uyari", "Uçakta yüklü rota yok")
                        self.rota_geldi.emit([])
                else:
                    self._oge_iste(0)
            elif tur in ("MISSION_ITEM_INT", "MISSION_ITEM") and mesaj.seq == r["beklenen"]:
                bolen = 1e7 if tur == "MISSION_ITEM_INT" else 1.0
                r["liste"].append({
                    "seq": mesaj.seq, "komut": mesaj.command, "frame": mesaj.frame,
                    "enlem": mesaj.x / bolen, "boylam": mesaj.y / bolen, "irtifa": mesaj.z,
                    "p1": mesaj.param1, "p2": mesaj.param2, "p3": mesaj.param3, "p4": mesaj.param4,
                })
                r["deneme"] = 0
                if mesaj.seq + 1 < r["sayi"]:
                    self._oge_iste(mesaj.seq + 1)
                else:
                    self._baglanti.mav.mission_ack_send(
                        self._baglanti.target_system, self._baglanti.target_component,
                        mav.MAV_MISSION_ACCEPTED, mission_type=r["tip"])
                    liste = r["liste"]
                    self._rota = None
                    if r.get("dogrula") is not None:
                        self._yukleme_dogrulandi(r["dogrula"], liste)
                    elif r["tip"] == mav.MAV_MISSION_TYPE_FENCE:
                        self._cit_indirildi(liste)
                    else:
                        self._kayit("basari", f"Rota indirildi: {len(liste)} öğe")
                        self.rota_geldi.emit(liste)

        elif r["yon"] == "yukle":
            if tur in ("MISSION_REQUEST_INT", "MISSION_REQUEST"):
                if 0 <= mesaj.seq < r["sayi"]:
                    r["deneme"] = 0
                    r["istenen"] = mesaj.seq
                    self._oge_gonder(mesaj.seq)
            elif tur == "MISSION_ACK":
                liste = r["liste"]
                if mesaj.type == mav.MAV_MISSION_INVALID_SEQUENCE:
                    return
                if (mesaj.type != mav.MAV_MISSION_ACCEPTED and r["tip"] == mav.MAV_MISSION_TYPE_MISSION
                        and r.get("istenen") == r["sayi"] - 1 and r["deneme"] > 0):
                    self._kayit("bilgi", "Rota onayı belirsiz; uçaktaki rota indirilip doğrulanıyor")
                    self._rota = {"yon": "indir", "liste": [], "sayi": -1, "beklenen": -1,
                                  "zaman": time.monotonic(), "deneme": 0, "tip": r["tip"], "dogrula": liste}
                    self._baglanti.mav.mission_request_list_send(
                        self._baglanti.target_system, self._baglanti.target_component, mission_type=r["tip"])
                    return
                self._rota = None
                if r["tip"] == mav.MAV_MISSION_TYPE_FENCE:
                    self._cit_ack_isle(mesaj, len(liste))
                    return
                if mesaj.type == mav.MAV_MISSION_ACCEPTED:
                    self.rota_yukleme_sonucu.emit(True, f"Uçak {len(liste)} öğelik rotayı kabul etti", liste)
                else:
                    ad = mav.enums["MAV_MISSION_RESULT"][mesaj.type].name \
                        if mesaj.type in mav.enums["MAV_MISSION_RESULT"] else str(mesaj.type)
                    self.rota_yukleme_sonucu.emit(False, f"Uçak rotayı reddetti ({ad})", liste)

    def _cit_indirildi(self, ogeler: list):
        """(S2.3) Uçaktan indirilen sınır öğelerini çokgenlere ayırır.

        ArduPilot'ta sınır birkaç parçadan oluşabilir; Mission Planner ve QGroundControl
        hepsini çizebilir: İÇİNDE kalınacak çokgenler, DIŞINDA kalınacak çokgenler,
        daireler ve bir dönüş noktası. Çokgenin her köşesi ayrı bir öğedir ve
        param1 (p1) o çokgenin köşe sayısını taşır: 5 köşeli çokgen = p1'i 5 olan 5 öğe.
        Mini YKİ tek bir yarışma alanı tuttuğu için İLK "içinde kal" çokgenini kullanır;
        geri kalanları log'da bildirir ki gözden kaçmasın."""
        ICINDE = mav.MAV_CMD_NAV_FENCE_POLYGON_VERTEX_INCLUSION
        DISINDA = mav.MAV_CMD_NAV_FENCE_POLYGON_VERTEX_EXCLUSION
        DAIRELER = (mav.MAV_CMD_NAV_FENCE_CIRCLE_INCLUSION, mav.MAV_CMD_NAV_FENCE_CIRCLE_EXCLUSION)
        icinde, disinda, daire = [], 0, 0
        i = 0
        while i < len(ogeler):
            komut = ogeler[i]["komut"]
            if komut in (ICINDE, DISINDA):
                n = max(int(ogeler[i]["p1"]), 1)
                parca = [o for o in ogeler[i:i + n] if o["komut"] == komut]
                if komut == ICINDE:
                    icinde.append([(o["enlem"], o["boylam"]) for o in parca])
                else:
                    disinda += 1
                i += max(len(parca), 1)
                continue
            if komut in DAIRELER:
                daire += 1
            i += 1

        diger = []
        if len(icinde) > 1:
            diger.append(f"{len(icinde) - 1} ek 'içinde kal' çokgeni")
        if disinda:
            diger.append(f"{disinda} 'dışında kal' çokgeni")
        if daire:
            diger.append(f"{daire} daire")
        kullanilabilir = [c for c in icinde if len(c) >= 3]
        if not kullanilabilir:
            self._kayit("uyari", "Uçaktaki sınırda en az 3 köşeli bir 'içinde kal' çokgeni yok"
                                 + (f" ({', '.join(diger)} var)" if diger else "")
                                 + "; Mini YKİ'deki sınır değiştirilmedi")
            return
        koseler = kullanilabilir[0]
        self._kayit("basari", f"Sınır indirildi: {len(koseler)} köşeli çokgen")
        if diger:
            self._kayit("uyari", f"Uçaktaki sınırda ayrıca {', '.join(diger)} var; "
                                 f"Mini YKİ sadece ilk çokgeni gösteriyor")
        self.cit_geldi.emit(koseler)

    def _cit_ack_isle(self, mesaj, kose_sayisi: int):
        """Uçak sınırı kabul ettiyse çiti ETKİNLEŞTİR (yüklemek tek başına yetmez).
        MAV_CMD_DO_FENCE_ENABLE: param1 = 1 aç, 0 kapat. Sonucu komut_sonucu ile gelir."""
        if mesaj.type != mav.MAV_MISSION_ACCEPTED:
            ad = mav.enums["MAV_MISSION_RESULT"][mesaj.type].name \
                if mesaj.type in mav.enums["MAV_MISSION_RESULT"] else str(mesaj.type)
            self.cit_yukleme_sonucu.emit(False, f"Uçak sınırı reddetti ({ad})")
            return
        if kose_sayisi == 0:
            self.cit_yukleme_sonucu.emit(True, "Uçaktaki sınır kaldırıldı")
            self._command_long_gonder("SINIRI KAPAT", mav.MAV_CMD_DO_FENCE_ENABLE, [0])
        else:
            self.cit_yukleme_sonucu.emit(True, f"Uçak {kose_sayisi} köşeli sınırı kabul etti")
            self._command_long_gonder("SINIRI ETKİNLEŞTİR", mav.MAV_CMD_DO_FENCE_ENABLE, [1])

    def _rota_zaman_asimi(self, simdi: float):
        """Rota aktarımında cevap gelmezse son isteği tekrarla, olmazsa vazgeç."""
        r = self._rota
        if r is None or simdi - r["zaman"] < config.ROTA_ZAMAN_ASIMI_SN:
            return
        r["deneme"] += 1
        if r["deneme"] > config.ROTA_TEKRAR_SAYISI:
            self._rota = None
            if (r["yon"] == "yukle" and r["tip"] == mav.MAV_MISSION_TYPE_MISSION
                    and r.get("istenen") == r["sayi"] - 1):
                self._kayit("bilgi", "Rota onayı gelmedi; uçaktaki rota indirilip doğrulanıyor")
                self._rota = {"yon": "indir", "liste": [], "sayi": -1, "beklenen": -1, "zaman": simdi,
                              "deneme": 0, "tip": r["tip"], "dogrula": r["liste"]}
                self._baglanti.mav.mission_request_list_send(
                    self._baglanti.target_system, self._baglanti.target_component, mission_type=r["tip"])
                return
            if r.get("dogrula") is not None:
                self.rota_yukleme_sonucu.emit(False, "Rota yüklendi mi doğrulanamadı: uçak cevap vermiyor. "
                                                     "Uçaktakini Getir ile kontrol edin", r["dogrula"])
            elif r["yon"] == "indir":
                ne = "Sınır" if r["tip"] == mav.MAV_MISSION_TYPE_FENCE else "Rota"
                self._kayit("hata", f"{ne} indirilemedi: uçak cevap vermiyor")
            elif r["tip"] == mav.MAV_MISSION_TYPE_FENCE:
                self.cit_yukleme_sonucu.emit(False, "Zaman aşımı: uçak sınırı istemedi/onaylamadı")
            else:
                self.rota_yukleme_sonucu.emit(False, "Zaman aşımı: uçak rotayı istemedi/onaylamadı", r["liste"])
            return
        self._kayit("bilgi", f"Rota aktarımında cevap yok, tekrar deneniyor ({r['deneme']})")
        r["zaman"] = simdi
        if r["yon"] == "indir":
            if r["sayi"] < 0:
                self._baglanti.mav.mission_request_list_send(
                    self._baglanti.target_system, self._baglanti.target_component,
                    mission_type=r["tip"])
            else:
                self._oge_iste(r["beklenen"])
        elif r.get("istenen") is not None:
            self._oge_gonder(r["istenen"])
        else:
            self._baglanti.mav.mission_count_send(
                self._baglanti.target_system, self._baglanti.target_component, r["sayi"],
                mission_type=r["tip"])

    def _yukleme_dogrulandi(self, yuklenen: list, uctaki: list):
        """Onayı kaybolan yüklemeden sonra indirilen rota, yüklenenle aynı mı?"""
        def ayni(a, b):
            return (a["komut"] == b["komut"] and abs(a["enlem"] - b["enlem"]) < 2e-7
                    and abs(a["boylam"] - b["boylam"]) < 2e-7 and abs(a["irtifa"] - b["irtifa"]) < 0.05)
        if len(uctaki) == len(yuklenen) and all(ayni(a, b) for a, b in zip(yuklenen[1:], uctaki[1:])):
            self.rota_yukleme_sonucu.emit(True, f"Uçak {len(yuklenen)} öğelik rotayı kabul etti "
                                                f"(onay kayboldu, indirilip doğrulandı)", yuklenen)
        else:
            self.rota_yukleme_sonucu.emit(False, f"Uçaktaki rota yüklenenle aynı değil ({len(uctaki)} öğe). "
                                                 f"Tekrar yükleyin", yuklenen)


    def _bekcileri_kontrol_et(self):
        simdi = time.monotonic()
        self._kaliteyi_hesapla(simdi)

        if self._baglanti is not None:
            try:
                self._rota_zaman_asimi(simdi)
                self._param_zaman_asimi(simdi)
                self._kalkisi_izle(simdi)
                if simdi - self._param_okuma > 30.0:
                    self._parametreleri_oku()
            except OSError:
                pass
            a = self._akis
            if not a["bitti"] and simdi - a["zaman"] > 3.0:
                a["bitti"] = True
                self._kayit("uyari", "Veri akışı ayarı cevapsız kaldı, eski yöntemle isteniyor")
                try:
                    self._eski_veri_akisi_iste()
                except OSError:
                    pass

        for komut_id, bilgi in list(self._ack_bekleyenler.items()):
            if simdi - bilgi["zaman"] > config.KOMUT_ACK_ZAMAN_ASIMI_SN:
                del self._ack_bekleyenler[komut_id]
                self.komut_sonucu.emit(bilgi["ad"], False, "Zaman aşımı (cevap gelmedi)", bilgi["ekstra"])

        with self._kilit:
            gecen = simdi - self._veri.son_heartbeat
            onceki = self._veri.bagli
            simdiki = gecen < config.HEARTBEAT_ZAMAN_ASIMI_SN
            self._veri.bagli = simdiki

        if onceki and not simdiki:
            self.test["kopma"] += 1
            self._son_seq = {}
            self.baglanti_durumu.emit(False, f"HEARTBEAT kesildi ({gecen:.1f} sn)")
        elif not onceki and simdiki:
            self.baglanti_durumu.emit(True, "HEARTBEAT geri geldi")


    def _tlog_bagla(self):
        """Uçaktan gelen her MAVLink mesajını zaman damgasıyla .tlog'a yaz (Mission Planner ve
        QGroundControl'ün standart kaydı: ikisi de açıp uçuşu baştan oynatır). Yeniden bağlanınca
        aynı dosyaya devam edilir. pymavlink'in kendi logfile'ı UDP bağlantıda yazmadığı için
        mesaj kancasıyla yazılır (TCP, UDP ve seri port aynı)."""
        if not getattr(config, "TLOG_ACIK", True) or self._baglanti is None:
            return
        try:
            if self._tlog_yolu is None:
                klasor = getattr(config, "KAYIT_KLASORU", "kayitlar")
                os.makedirs(klasor, exist_ok=True)
                self._tlog_yolu = os.path.join(klasor, time.strftime("mavlink_%Y%m%d_%H%M%S.tlog"))
                self._kayit("bilgi", f"MAVLink kaydı: {self._tlog_yolu}")
            dosya = open(self._tlog_yolu, "ab")
        except OSError as hata:
            self._kayit("uyari", f"MAVLink kaydı açılamadı: {hata}")
            return
        self._tlog_dosyasi = dosya

        def yaz(_baglanti, mesaj):
            if mesaj.get_type() == "BAD_DATA":
                return
            try:
                dosya.write(struct.pack(">Q", int(time.time() * 1.0e6) & ~3) + mesaj.get_msgbuf())
            except (OSError, ValueError):
                pass

        self._tlog_kancasi = yaz
        self._baglanti.message_hooks.append(yaz)

    def _baglantiyi_kapat(self):
        if self._baglanti is not None:
            dosya = getattr(self, "_tlog_dosyasi", None)
            if dosya is not None:
                if getattr(self, "_tlog_kancasi", None) in self._baglanti.message_hooks:
                    self._baglanti.message_hooks.remove(self._tlog_kancasi)
                try:
                    dosya.close()
                except OSError:
                    pass
                self._tlog_dosyasi = None
            try:
                self._baglanti.close()
            except Exception:
                pass
            self._baglanti = None

    def _kayit(self, seviye: str, metin: str):
        """Kısa yol: kayıt sinyalini yayınla."""
        self.kayit_mesaji.emit(seviye, metin)
