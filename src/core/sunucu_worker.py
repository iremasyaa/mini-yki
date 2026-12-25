import queue
import statistics
import time
from collections import deque
from datetime import datetime, timezone

import requests
from PySide6.QtCore import QThread, Signal

import config


HTTP_KODLARI = {
    200: "istek başarılı",
    204: "paketin formatı yanlış",
    400: "istek hatalı ya da geçersiz",
    401: "oturum açılmamış",
    403: "yönetici yetkisi gerekiyor",
    404: "geçersiz adres",
    500: "sunucu içi hata",
}


def cevap_aciklamasi(cevap, telemetri: bool = False) -> str:
    """HTTP cevabını kısa Türkçe açıklamaya çevirir. 400'de sunucu hata kodunu içerik olarak
    yollar; telemetride "3" = 2 Hz'den sık gönderim (doküman bölüm 7)."""
    kod = cevap.status_code
    icerik = (cevap.text or "").strip().strip('"')
    if telemetri and kod == 400 and icerik == "3":
        return "400 · 2 Hz'den sık gönderim"
    metin = f"{kod} · {HTTP_KODLARI.get(kod, 'beklenmeyen kod')}"
    if kod == 400 and icerik:
        metin += f" · hata kodu {icerik[:40]}"
    return metin


def ulasilamama_sebebi(hata) -> str:
    """requests hatasını sahada işe yarar bir açıklamaya çevirir (doküman bölüm 2: tek IP, kablo,
    güvenlik duvarı kapalı)."""
    adres = config.SUNUCU_URL
    if isinstance(hata, requests.exceptions.ConnectTimeout):
        return (f"{adres} cevap vermiyor (zaman aşımı): ethernet kablosu, bilgisayarın IP adresi "
                f"(hakemin verdiği IP) ve Windows güvenlik duvarı kontrol edilmeli")
    if isinstance(hata, requests.exceptions.ConnectionError):
        return f"{adres} bağlantıyı reddetti: adres / port doğru mu, sunucu açık mı (parametreler.ini → [sunucu] adres)"
    if isinstance(hata, requests.exceptions.Timeout):
        return f"{adres} geç cevap verdi (zaman aşımı {config.SUNUCU_ISTEK_ZAMAN_ASIMI_SN:g} sn)"
    return type(hata).__name__


def _takim_no(cevap):
    """Giriş cevabındaki takım numarası (düz sayı ya da JSON). Okunamazsa None."""
    try:
        veri = cevap.json()
    except ValueError:
        veri = (cevap.text or "").strip()
    if isinstance(veri, dict):
        veri = veri.get("takim_numarasi", veri.get("takim"))
    try:
        return int(str(veri).strip().strip('"'))
    except (TypeError, ValueError):
        return None


def _sinirla(deger, alt, ust):
    try:
        return max(alt, min(ust, float(deger)))
    except (TypeError, ValueError):
        return alt


class SunucuWorker(QThread):

    sunucu_durumu = Signal(bool, str)

    rakipler_guncellendi = Signal(list)

    qr_geldi = Signal(float, float)

    hss_geldi = Signal(list)

    sunucu_saati = Signal(str)

    kayit_mesaji = Signal(str, str)

    saat_farki = Signal(float)
    kamikaze_sonucu = Signal(bool, str)
    kilitlenme_sonucu = Signal(bool, dict)

    def __init__(self, telemetri_kaynagi):
        """
        telemetri_kaynagi: Çağrıldığında TelemetriVerisi döndüren bir FONKSİYON.
        Burada MavlinkWorker.anlik_veri fonksiyonunu veriyoruz.

        Python'da fonksiyonlar da değişken gibi aktarılabilir (JS'teki callback
        mantığı). Böylece bu sınıf MavlinkWorker'ı hiç tanımadan veri alabilir;
        sadece "bana telemetri veren bir fonksiyon ver" der. Buna 'gevşek bağlılık'
        (loose coupling) denir ve test etmeyi kolaylaştırır.
        """
        super().__init__()
        self._telemetri_kaynagi = telemetri_kaynagi
        self._calisiyor = False
        self._istek_kuyrugu: "queue.Queue" = queue.Queue()

        self._oturum = requests.Session()
        self._giris_yapildi = False

        self.kilit_bilgisi = None
        self.sunucu_saatiyle = False
        self.hss_yoklama_sn = 0.0
        self.saat_farki_sn = None
        self.telemetri_son_basari = None
        self._saat_farklari = deque(maxlen=15)
        self._son_hss = None
        self._son_hss_yoklama = 0.0


    def qr_iste(self):
        self._istek_kuyrugu.put("qr")

    def hss_iste(self):
        self._istek_kuyrugu.put("hss")

    def kilitlenme_gonder(self, olay: dict):
        """Jetson'ın yazdığı kilitlenme kaydını sunucuya bildir."""
        self._istek_kuyrugu.put(("kilitlenme", olay))

    def kamikaze_gonder(self, paket: dict):
        """(Sürüm 4) {"baslangic": unix, "bitis": unix, "qr": metin} -> /api/kamikaze_bilgisi"""
        self._istek_kuyrugu.put(("kamikaze", paket))

    def durdur(self):
        self._calisiyor = False


    def run(self):
        self._calisiyor = True
        periyot = 1.0 / config.SUNUCU_TELEMETRI_HZ
        son_gonderim = 0.0
        son_giris_denemesi = 0.0

        while self._calisiyor:
            simdi = time.monotonic()

            if not self._giris_yapildi:
                if simdi - son_giris_denemesi >= 3.0:
                    son_giris_denemesi = simdi
                    self._giris_yap()
                time.sleep(0.05)
                continue

            self._istekleri_isle()

            if self.hss_yoklama_sn > 0 and simdi - self._son_hss_yoklama >= self.hss_yoklama_sn:
                self._son_hss_yoklama = simdi
                self._hss_cek(yoklama=True)

            if simdi - son_gonderim >= periyot:
                son_gonderim = simdi
                self._telemetri_gonder()

            time.sleep(0.02)

        self._oturum.close()
        self.sunucu_durumu.emit(False, "Sunucu bağlantısı kapatıldı")


    def _url(self, yol: str) -> str:
        return config.SUNUCU_URL.rstrip("/") + yol

    def _giris_yap(self):
        try:
            cevap = self._oturum.post(
                self._url("/api/giris"),
                json={"kadi": config.SUNUCU_KULLANICI_ADI, "sifre": config.SUNUCU_SIFRE},
                timeout=config.SUNUCU_ISTEK_ZAMAN_ASIMI_SN,
            )
        except requests.RequestException as hata:
            self.sunucu_durumu.emit(False, "Sunucuya ulaşılamıyor")
            self.kayit_mesaji.emit("uyari", f"Sunucu girişi başarısız: {ulasilamama_sebebi(hata)}")
            return

        if cevap.status_code == 200:
            self._giris_yapildi = True
            self.sunucu_durumu.emit(True, "Giriş yapıldı")
            takim = _takim_no(cevap)
            if takim is None:
                self.kayit_mesaji.emit("basari", "Sunucuya giriş yapıldı")
            elif takim != config.TAKIM_NUMARASI:
                self.kayit_mesaji.emit("hata", f"Sunucuya giriş yapıldı: sunucuya göre takım {takim}, "
                                               f"parametreler.ini'de [takim] numara = {config.TAKIM_NUMARASI}")
            else:
                self.kayit_mesaji.emit("basari", f"Sunucuya giriş yapıldı · takım {takim}")
        elif cevap.status_code == 400:
            self.sunucu_durumu.emit(False, "Giriş reddedildi")
            self.kayit_mesaji.emit("hata", "Sunucu girişi reddedildi: kullanıcı adı ya da şifre hatalı")
        else:
            self.sunucu_durumu.emit(False, f"Giriş reddedildi ({cevap.status_code})")
            self.kayit_mesaji.emit("hata", f"Sunucu girişi reddedildi: HTTP {cevap.status_code}")

    def _oturum_dustu(self):
        """401: oturum düşmüş (sunucu yeniden başlamış ya da bağlantı kopmuş). Doküman: bağlantı
        kopunca yeniden oturum açılabilir. Ana döngü bir sonraki turda yeniden giriş yapar."""
        if self._giris_yapildi:
            self._giris_yapildi = False
            self.sunucu_durumu.emit(False, "Oturum düştü")
            self.kayit_mesaji.emit("uyari", "Sunucu oturumu düştü (401): yeniden giriş yapılıyor")

    def _yeniden_girisle_post(self, yol: str, govde: dict):
        """Kilitlenme / kamikaze paketi: 401 gelirse hemen yeniden giriş yapıp BİR kez daha gönderir
        (paket bitişten en geç 2 sn içinde gitmeli; 3 sn'lik giriş döngüsünü bekleyemez)."""
        cevap = self._oturum.post(self._url(yol), json=govde, timeout=config.SUNUCU_ISTEK_ZAMAN_ASIMI_SN)
        if cevap.status_code == 401:
            self._giris_yapildi = False
            self._giris_yap()
            if self._giris_yapildi:
                cevap = self._oturum.post(self._url(yol), json=govde, timeout=config.SUNUCU_ISTEK_ZAMAN_ASIMI_SN)
        return cevap

    def _telemetri_paketi(self, v) -> dict:
        """TelemetriVerisi -> sunucunun beklediği JSON sözlüğü.

        Sağdaki isimler (iha_enlem vb.) SUNUCU DOKÜMANINDAN gelir, bizim
        değişken isimlerimizle aynı olmak zorunda değil. Bu fonksiyon iki
        dünya arasında 'tercüman' görevi görür.
        """
        if v.gps_saati_us > 0:
            simdi = datetime.fromtimestamp(v.gps_saati_us / 1e6, tz=timezone.utc)
        else:
            simdi = datetime.now(timezone.utc)
        otonom = v.otonom_mu if config.SUNUCU_OTONOM_BOOL else (1 if v.otonom_mu else 0)
        kilit = {"kilitli": 0, "x": 0, "y": 0, "w": 0, "h": 0}
        if self.kilit_bilgisi is not None:
            try:
                kilit = self.kilit_bilgisi()
            except Exception:
                pass
        hx, hy = int(kilit.get("x", 0)), int(kilit.get("y", 0))
        hw, hh = int(kilit.get("w", 0)), int(kilit.get("h", 0))
        kilitli = int(bool(kilit.get("kilitli", 0)) and hx > 0 and hy > 0 and hw > 0 and hh > 0)
        if not kilitli:
            hx = hy = hw = hh = 0
        return {
            "takim_numarasi": config.TAKIM_NUMARASI,
            "iha_enlem": round(v.enlem, 7),
            "iha_boylam": round(v.boylam, 7),
            "iha_irtifa": round(v.irtifa, 1),
            "iha_dikilme": round(_sinirla(v.dikilme, -90.0, 90.0), 1),
            "iha_yonelme": round(v.yonelme % 360.0, 1),
            "iha_yatis": round(_sinirla(v.yatis, -90.0, 90.0), 1),
            "iha_hiz": round(abs(v.yer_hizi), 1),
            "iha_batarya": int(_sinirla(v.batarya_yuzde, 0, 100)),
            "iha_otonom": otonom,
            "iha_kilitlenme": kilitli,
            config.SUNUCU_HEDEF_X_ALANI: hx, config.SUNUCU_HEDEF_Y_ALANI: hy,
            "hedef_genislik": hw, "hedef_yukseklik": hh,
            "gps_saati": {
                "saat": simdi.hour, "dakika": simdi.minute,
                "saniye": simdi.second, "milisaniye": simdi.microsecond // 1000,
            },
        }

    def _telemetri_gonder(self):
        v = self._telemetri_kaynagi()
        if not v.bagli or not v.konum_var:
            return

        baslangic = time.monotonic()
        try:
            cevap = self._oturum.post(
                self._url("/api/telemetri_gonder"),
                json=self._telemetri_paketi(v),
                timeout=config.SUNUCU_ISTEK_ZAMAN_ASIMI_SN,
            )
        except requests.RequestException as hata:
            self.sunucu_durumu.emit(False, "Telemetri gönderilemedi")
            self.kayit_mesaji.emit("uyari", f"Telemetri gönderim hatası: {type(hata).__name__}")
            return
        if cevap.status_code == 401:
            self._oturum_dustu()
            return
        if cevap.status_code != 200:
            self.sunucu_durumu.emit(False, "Telemetri reddedildi")
            self.kayit_mesaji.emit("uyari", f"Telemetri reddedildi: {cevap_aciklamasi(cevap, telemetri=True)}")
            return
        try:
            veri = cevap.json()
        except ValueError:
            self.kayit_mesaji.emit("uyari", "Telemetri cevabı JSON değil")
            return

        gecikme_ms = (time.monotonic() - baslangic) * 1000
        self.telemetri_son_basari = time.monotonic()
        self.sunucu_durumu.emit(True, f"Bağlı • {gecikme_ms:.0f} ms")

        saat = veri.get("sunucusaati")
        if isinstance(saat, dict):
            self._saat_farki_olc(saat, gecikme_ms / 1000.0)
            self.sunucu_saati.emit(
                f"{saat.get('saat', 0):02d}:{saat.get('dakika', 0):02d}:"
                f"{saat.get('saniye', 0):02d}.{saat.get('milisaniye', 0):03d}"
            )

        rakipler = [
            r for r in veri.get("konumBilgileri", [])
            if r.get("takim_numarasi") != config.TAKIM_NUMARASI
        ]
        self.rakipler_guncellendi.emit(rakipler)

    def _istekleri_isle(self):
        while True:
            try:
                istek = self._istek_kuyrugu.get_nowait()
            except queue.Empty:
                return
            if istek == "qr":
                self._qr_cek()
            elif istek == "hss":
                self._hss_cek()
            elif isinstance(istek, tuple) and istek[0] == "kilitlenme":
                self._kilitlenme_bildir(istek[1])
            elif isinstance(istek, tuple) and istek[0] == "kamikaze":
                self._kamikaze_bildir(istek[1])

    def _saat_farki_olc(self, saat: dict, gidis_donus_sn: float):
        """Sunucu saati - bilgisayar saati. Cevap yolun yarısında üretildi sayılır (gecikme / 2).
        Sunucu sadece günün saatini verir; gece yarısı dönümünde ±12 saati düzelt."""
        try:
            sunucu = (int(saat.get("saat", 0)) * 3600 + int(saat.get("dakika", 0)) * 60
                      + int(saat.get("saniye", 0)) + int(saat.get("milisaniye", 0)) / 1000.0)
        except (TypeError, ValueError):
            return
        simdi = datetime.now()
        yerel = (simdi.hour * 3600 + simdi.minute * 60 + simdi.second + simdi.microsecond / 1e6
                 - gidis_donus_sn / 2.0)
        fark = sunucu - yerel
        if fark > 43200:
            fark -= 86400
        elif fark < -43200:
            fark += 86400
        self._saat_farklari.append(fark)
        self.saat_farki_sn = statistics.median(self._saat_farklari)
        self.saat_farki.emit(self.saat_farki_sn)

    def _saat_sozlugu(self, unix_sn: float) -> dict:
        """Unix zamanını (1970'ten beri saniye) sunucunun saat formatına çevir. Sürüm 4: istenirse
        (sunucu_saatiyle) ölçülen sunucu-bilgisayar farkı eklenir: hakem sunucunun saatine bakar."""
        if self.sunucu_saatiyle and self.saat_farki_sn is not None:
            unix_sn += self.saat_farki_sn
        z = datetime.fromtimestamp(unix_sn)
        return {"saat": z.hour, "dakika": z.minute, "saniye": z.second,
                "milisaniye": z.microsecond // 1000}

    def _kilitlenme_bildir(self, olay: dict):
        """POST /api/kilitlenme_bilgisi

        ⚠️ Alan adları geçmiş yılların dokümanına benzetildi; güncel dokümanla
        karşılaştır. Jetson saati ayarlı değilse (1970 tarihli kayıtlar) burada
        yanlış saat gider: Jetson'ın saat senkronizasyonu bu yüzden önemli.
        """
        try:
            baslangic = float(olay.get("yerel_baslangic", olay["start_time"]))
            bitis = float(olay.get("yerel_bitis", olay["end_time"]))
        except (KeyError, TypeError, ValueError):
            self.kayit_mesaji.emit("hata", "Kilitlenme kaydında start_time/end_time yok, sunucuya gönderilmedi")
            return
        paket = {
            "kilitlenmeBitisZamani": self._saat_sozlugu(bitis),
            "otonom_kilitlenme": int(olay.get("otonom", 1)),
        }
        try:
            cevap = self._yeniden_girisle_post("/api/kilitlenme_bilgisi", paket)
        except requests.RequestException as hata:
            self.kayit_mesaji.emit("hata", f"Kilitlenme bilgisi gönderilemedi: {type(hata).__name__}")
            self.kilitlenme_sonucu.emit(False, olay)
            return
        if cevap.status_code != 200:
            self.kayit_mesaji.emit("hata", f"Kilitlenme bilgisi reddedildi: {cevap_aciklamasi(cevap)}")
            self.kilitlenme_sonucu.emit(False, olay)
            return
        self.kayit_mesaji.emit("basari", f"Kilitlenme sunucuya bildirildi ({bitis - baslangic:.1f} sn)")
        self.kilitlenme_sonucu.emit(True, olay)

    def _kamikaze_bildir(self, paket: dict):
        """POST /api/kamikaze_bilgisi: dalış başlangıç / bitiş zamanı + okunan QR metni."""
        try:
            govde = {
                "kamikazeBaslangicZamani": self._saat_sozlugu(float(paket["baslangic"])),
                "kamikazeBitisZamani": self._saat_sozlugu(float(paket["bitis"])),
                "qrMetni": str(paket.get("qr", "")),
            }
        except (KeyError, TypeError, ValueError):
            self.kamikaze_sonucu.emit(False, "Kamikaze bilgisi eksik (başlangıç / bitiş zamanı)")
            return
        try:
            cevap = self._yeniden_girisle_post("/api/kamikaze_bilgisi", govde)
        except requests.RequestException as hata:
            self.kayit_mesaji.emit("hata", f"Kamikaze bilgisi gönderilemedi: {type(hata).__name__}")
            self.kamikaze_sonucu.emit(False, f"gönderilemedi ({type(hata).__name__})")
            return
        if cevap.status_code != 200:
            aciklama = cevap_aciklamasi(cevap)
            self.kayit_mesaji.emit("hata", f"Kamikaze bilgisi reddedildi: {aciklama}")
            self.kamikaze_sonucu.emit(False, f"reddedildi ({aciklama})")
            return
        self.kayit_mesaji.emit("basari", f"Kamikaze bilgisi sunucuya bildirildi (QR: {govde['qrMetni']!r})")
        self.kamikaze_sonucu.emit(True, govde["qrMetni"])

    def _get_json(self, yol: str):
        """GET isteği at, JSON döndür. Hata olursa None döndür ve kaydet."""
        try:
            cevap = self._oturum.get(self._url(yol), timeout=config.SUNUCU_ISTEK_ZAMAN_ASIMI_SN)
        except requests.RequestException as hata:
            self.kayit_mesaji.emit("hata", f"{yol} isteği başarısız: {type(hata).__name__}")
            return None
        if cevap.status_code == 401:
            self._oturum_dustu()
            return None
        if cevap.status_code != 200:
            self.kayit_mesaji.emit("hata", f"{yol} isteği reddedildi: {cevap_aciklamasi(cevap)}")
            return None
        try:
            return cevap.json()
        except ValueError:
            self.kayit_mesaji.emit("hata", f"{yol} cevabı JSON değil")
            return None

    def _qr_cek(self):
        veri = self._get_json("/api/qr_koordinati")
        if veri is None:
            return
        try:
            enlem, boylam = float(veri["qrEnlem"]), float(veri["qrBoylam"])
        except (KeyError, TypeError, ValueError):
            self.kayit_mesaji.emit("hata", f"QR cevabı beklenen formatta değil: {veri}")
            return
        self.qr_geldi.emit(enlem, boylam)

    def _hss_cek(self, yoklama: bool = False):
        """yoklama=True (Sürüm 4, birkaç saniyede bir): sadece bölgeler DEĞİŞTİYSE bildir, hata
        olursa her seferinde log yazma."""
        if yoklama:
            try:
                cevap = self._oturum.get(self._url("/api/hss_koordinatlari"),
                                         timeout=config.SUNUCU_ISTEK_ZAMAN_ASIMI_SN)
                if cevap.status_code == 401:
                    self._oturum_dustu()
                if cevap.status_code != 200:
                    return
                veri = cevap.json()
            except (requests.RequestException, ValueError):
                return
        else:
            veri = self._get_json("/api/hss_koordinatlari")
        if veri is None:
            return
        bolgeler = []
        for b in veri.get("hss_koordinat_bilgileri", []):
            try:
                bolgeler.append({
                    "enlem": float(b["hssEnlem"]),
                    "boylam": float(b["hssBoylam"]),
                    "yaricap": float(b["hssYaricap"]),
                })
            except (KeyError, TypeError, ValueError):
                continue
        if yoklama and bolgeler == self._son_hss:
            return
        self._son_hss = bolgeler
        self.hss_geldi.emit(bolgeler)
