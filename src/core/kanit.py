import ftplib
import os
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime

import config

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None


def _ayar(ad: str, varsayilan):
    return getattr(config, ad, varsayilan)


class KanitTamponu:
    """Son KANIT_TAMPON_SN saniyenin kareleri: (unix, jpeg, (g, y), (kaynak_g, kaynak_y), kilit).
    'kilit': karenin geldiği andaki Jetson durumu (core.canli_kilitlenme.KilitDurumu) ya da None.
    Kamera thread'i yazar, kanıt thread'i okur: her erişim kilitli."""

    def __init__(self, sure_sn: float | None = None, maks_fps: float | None = None):
        self.sure_sn = float(sure_sn if sure_sn is not None else _ayar("KANIT_TAMPON_SN", 25.0))
        self.maks_fps = max(1.0, float(maks_fps if maks_fps is not None else _ayar("KANIT_MAKS_FPS", 15)))
        self._kilit = threading.Lock()
        self._kareler: deque = deque()
        self._gelisler: deque = deque(maxlen=90)
        self._son_ekleme = -1e9

    def kare_geldi(self, unix: float) -> bool:
        """Kameradan gelen her karede çağrılır. Dönüş: bu kare tampona eklensin mi (KANIT_MAKS_FPS)."""
        with self._kilit:
            self._gelisler.append(unix)
            if unix - self._son_ekleme >= 1.0 / self.maks_fps - 0.004:
                self._son_ekleme = unix
                return True
            return False

    def ekle(self, unix: float, jpeg: bytes, boyut: tuple, kaynak_boyut: tuple, kilit=None):
        with self._kilit:
            self._kareler.append((unix, jpeg, boyut, kaynak_boyut, kilit))
            while self._kareler and unix - self._kareler[0][0] > self.sure_sn:
                self._kareler.popleft()

    def kareler(self, bas: float, bit: float) -> list:
        with self._kilit:
            return [k for k in self._kareler if bas <= k[0] <= bit]

    def fps(self, simdi: float, pencere: float = 3.0) -> float:
        """Son 'pencere' saniyede kameradan gelen kare hızı."""
        with self._kilit:
            zamanlar = [t for t in self._gelisler if simdi - t <= pencere]
        if len(zamanlar) < 2 or zamanlar[-1] <= zamanlar[0]:
            return 0.0
        return (len(zamanlar) - 1) / (zamanlar[-1] - zamanlar[0])

    def son_kare_yasi(self, simdi: float) -> float | None:
        with self._kilit:
            return simdi - self._gelisler[-1] if self._gelisler else None

    def bellek_mb(self) -> float:
        with self._kilit:
            return sum(len(k[1]) for k in self._kareler) / 1e6

    def temizle(self):
        with self._kilit:
            self._kareler.clear()
            self._gelisler.clear()


def kareyi_ekle(tampon: KanitTamponu, kare, unix: float, kilit=None):
    """Kamera thread'inden: BGR kareyi küçült, JPEG'e çevir, tampona koy (OpenCV gerekli)."""
    if cv2 is None or tampon is None or not tampon.kare_geldi(unix):
        return
    y, g = kare.shape[:2]
    genislik = int(_ayar("KANIT_GENISLIK", 640))
    if g > genislik:
        kucuk = cv2.resize(kare, (genislik, max(2, int(round(y * genislik / g)))), interpolation=cv2.INTER_AREA)
    else:
        kucuk = kare
    tamam, jpeg = cv2.imencode(".jpg", kucuk, [cv2.IMWRITE_JPEG_QUALITY, int(_ayar("KANIT_JPEG_KALITE", 80))])
    if tamam:
        tampon.ekle(unix, jpeg.tobytes(), (kucuk.shape[1], kucuk.shape[0]), (g, y), kilit)


def _fourcc(kod: str):
    if hasattr(cv2, "VideoWriter") and hasattr(cv2.VideoWriter, "fourcc"):
        return cv2.VideoWriter.fourcc(*kod)
    return cv2.VideoWriter_fourcc(*kod)


def saat_yazisi(unix: float, saat_farki: float | None) -> str:
    """Kare anı: sunucu saatiyle (fark biliniyorsa) ya da bilgisayar saatiyle."""
    z = datetime.fromtimestamp(unix + (saat_farki or 0.0))
    return f"{'SUNUCU' if saat_farki is not None else 'PC'} {z:%H:%M:%S}.{z.microsecond // 1000:03d}"


def _yazi(kare, metin, x, y, olcek, renk, kalin=1):
    """Okunaklı yazı: arkasındaki görüntü koyulaştırılır (yarı saydam zemin), üstüne renkli yazı."""
    (w, h), taban = cv2.getTextSize(metin, cv2.FONT_HERSHEY_SIMPLEX, olcek, kalin)
    x0, y0 = max(0, x - 4), max(0, y - h - 4)
    x1, y1 = min(kare.shape[1], x + w + 4), min(kare.shape[0], y + taban + 3)
    if x1 > x0 and y1 > y0:
        alan = kare[y0:y1, x0:x1]
        alan[:] = alan // 3
    cv2.putText(kare, metin, (x, y), cv2.FONT_HERSHEY_SIMPLEX, olcek, renk, kalin, cv2.LINE_AA)


def bindirme_ciz(kare, unix: float, kaynak_boyut, kilit, bilgi: dict):
    """Klibin bir karesinin üstüne bilgileri çiz (yerinde değiştirir)."""
    y, g = kare.shape[:2]
    bas, bit = bilgi["bas"], bilgi["bit"]
    gereken = float(bilgi.get("gereken", 4.0))
    kilit_aninda = bas <= unix <= bit
    jetson_kilitli = bool(kilit is not None and getattr(kilit, "kilitli", False))
    kirmizi, sari, yesil, beyaz = (40, 40, 235), (0, 200, 255), (80, 220, 80), (240, 240, 240)
    if kilit_aninda or jetson_kilitli:
        cv2.rectangle(kare, (0, 0), (g - 1, y - 1), kirmizi, 4)
    av = bilgi.get("vurus_alani")
    if av:
        cv2.rectangle(kare, (int(av[0] * g), int(av[1] * y)), (int(av[2] * g), int(av[3] * y)), beyaz, 1)
    if kilit is not None and getattr(kilit, "veri_var", False):
        cx, cy, w, h = (float(v) for v in getattr(kilit, "hedef", (0, 0, 0, 0)))
        if w > 0 and h > 0:
            kg, ky = bilgi.get("jetson_boyut") or kaynak_boyut or (g, y)
            sx, sy = g / float(kg or g), y / float(ky or y)
            p1 = (int((cx - w / 2) * sx), int((cy - h / 2) * sy))
            p2 = (int((cx + w / 2) * sx), int((cy + h / 2) * sy))
            cv2.rectangle(kare, p1, p2, kirmizi if jetson_kilitli else sari, 2)
    olcek = max(0.4, min(0.8, g / 1100.0))
    satir = int(26 * olcek / 0.6)
    hedef = bilgi.get("hedef")
    ust = f"ARES T{bilgi.get('takim', '?')}  KILIT #{bilgi.get('no', 0)}" + (f"  HEDEF T{hedef}" if hedef is not None
                                                                             else "")
    _yazi(kare, ust, 8, satir, olcek, beyaz)
    saat = saat_yazisi(unix, bilgi.get("saat_farki"))
    (sw, _sh), _ = cv2.getTextSize(saat, cv2.FONT_HERSHEY_SIMPLEX, olcek, 1)
    _yazi(kare, saat, g - sw - 10, satir, olcek, beyaz)
    cubuk_y, cubuk_h = y - int(22 * olcek / 0.6), max(8, int(10 * olcek / 0.6))
    x0, x1 = 10, g - 10
    gecen = min(max(unix - bas, 0.0), max(bit - bas, 0.0))
    oran = min(1.0, gecen / gereken) if gereken > 0 else 1.0
    cv2.rectangle(kare, (x0, cubuk_y), (x1, cubuk_y + cubuk_h), (60, 60, 60), -1)
    if unix >= bas:
        renk = yesil if oran >= 1.0 else (kirmizi if kilit_aninda else sari)
        cv2.rectangle(kare, (x0, cubuk_y), (x0 + int((x1 - x0) * oran), cubuk_y + cubuk_h), renk, -1)
    if unix < bas:
        durum = "KILIT ONCESI"
    elif unix <= bit:
        durum = f"KILIT {gecen:.1f} / {gereken:.1f} s"
    else:
        durum = f"KILIT TAMAM {bit - bas:.1f} s"
    _yazi(kare, durum, x0, cubuk_y - 6, olcek, beyaz)


def klip_yaz(kareler: list, yol: str, bilgi: dict) -> dict:
    """kareler: KanitTamponu.kareler(...) · bilgi: {"bas", "bit", "takim", "hedef", "no", "gereken",
    "saat_farki", "vurus_alani", "jetson_boyut"}. Dönüş: {"kare", "sure", "fps", "boyut"}.
    Önce geçici dosyaya yazar, bitince adını değiştirir (yarım dosya asla yüklenmez)."""
    if cv2 is None:
        raise RuntimeError("OpenCV yüklü değil (pip install opencv-python)")
    if len(kareler) < 2:
        raise RuntimeError("tamponda bu aralığa ait görüntü yok")
    sure = kareler[-1][0] - kareler[0][0]
    fps = (len(kareler) - 1) / sure if sure > 0 else 10.0
    fps = max(2.0, min(30.0, fps))
    ilk = cv2.imdecode(np.frombuffer(kareler[0][1], np.uint8), cv2.IMREAD_COLOR)
    if ilk is None:
        raise RuntimeError("kare çözülemedi")
    y, g = ilk.shape[:2]
    klasor = os.path.dirname(yol)
    if klasor:
        os.makedirs(klasor, exist_ok=True)
    kok, uzanti = os.path.splitext(yol)
    gecici = f"{kok}_yaziliyor{uzanti or '.mp4'}"
    yazici = cv2.VideoWriter(gecici, _fourcc("mp4v"), fps, (g, y))
    if not yazici.isOpened():
        raise RuntimeError("video dosyası açılamadı (mp4v kodlayıcı)")
    adet = 0
    try:
        for unix, jpeg, _boyut, kaynak, kilit in kareler:
            kare = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
            if kare is None:
                continue
            if kare.shape[:2] != (y, g):
                kare = cv2.resize(kare, (g, y))
            bindirme_ciz(kare, unix, kaynak, kilit, bilgi)
            yazici.write(kare)
            adet += 1
    finally:
        yazici.release()
    if adet < 2 or not os.path.exists(gecici):
        raise RuntimeError("video yazılamadı")
    os.replace(gecici, yol)
    return {"kare": adet, "sure": sure, "fps": fps, "boyut": os.path.getsize(yol)}


def dosya_adi(no: int, hedef, unix: float) -> str:
    """config.KANIT_DOSYA_ADI'na göre: {takim} bizim takım, {hedef}, {no}, {zaman}."""
    kalip = _ayar("KANIT_DOSYA_ADI", "takim{takim}_kilit{no:02d}_{zaman}.mp4")
    alanlar = {"takim": _ayar("TAKIM_NUMARASI", 0), "hedef": hedef if hedef is not None else "x", "no": int(no),
               "zaman": datetime.fromtimestamp(unix).strftime("%Y%m%d_%H%M%S")}
    try:
        ad = kalip.format(**alanlar)
    except (KeyError, IndexError, ValueError):
        ad = "takim{takim}_kilit{no:02d}_{zaman}.mp4".format(**alanlar)
    ad = "".join(c for c in ad if c not in '<>:"/\\|?*').strip() or f"kilit{int(no):02d}.mp4"
    return ad if ad.lower().endswith(".mp4") else ad + ".mp4"


def ftp_ayarlari() -> dict:
    return {"sunucu": _ayar("FTP_SUNUCU", "127.0.0.1"), "port": int(_ayar("FTP_PORT", 21)),
            "kullanici": _ayar("FTP_KULLANICI", ""), "sifre": _ayar("FTP_SIFRE", ""),
            "klasor": _ayar("FTP_KLASOR", "/"), "pasif": bool(_ayar("FTP_PASIF", True)),
            "zaman_asimi": float(_ayar("FTP_ZAMAN_ASIMI_SN", 15.0))}


def ftp_yukle(yol: str, ayar: dict | None = None) -> tuple:
    """Dosyayı FTP'ye yükle; sunucudaki boyutu yereliyle karşılaştır.
    Dönüş: (sunucudaki yol, doğrulandı mı). Hata olursa açıklamalı istisna."""
    a = ayar or ftp_ayarlari()
    boyut = os.path.getsize(yol)
    ad = os.path.basename(yol)
    ftp = ftplib.FTP(timeout=a["zaman_asimi"])
    try:
        ftp.connect(a["sunucu"], int(a["port"]))
        ftp.login(a["kullanici"] or "anonymous", a["sifre"] or "")
        ftp.set_pasv(bool(a["pasif"]))
        klasor = str(a.get("klasor") or "/")
        if klasor not in ("", "/", "."):
            ftp.cwd(klasor)
        with open(yol, "rb") as f:
            ftp.storbinary(f"STOR {ad}", f)
        try:
            ftp.voidcmd("TYPE I")
            uzak = ftp.size(ad)
        except ftplib.error_perm:
            uzak = None
        if uzak is not None and int(uzak) != boyut:
            raise OSError(f"boyut tutmadı: bilgisayarda {boyut}, sunucuda {uzak} bayt")
    finally:
        try:
            ftp.quit()
        except Exception:
            ftp.close()
    return f"{klasor.rstrip('/')}/{ad}", uzak is not None


@dataclass
class KanitKaydi:
    no: int
    hedef: object
    bas: float
    bit: float
    yol: str = ""
    durum: str = "bekliyor"
    aciklama: str = ""
    kare: int = 0
    boyut: int = 0
    ftp: str = ""
    ftp_yol: str = ""
    kabul: bool | None = None
    sayac_kapandi: bool = False
    zaman: float = field(default_factory=time.time)


class KanitIsleri:
    """Klip yazma ve FTP yükleme işleri: tek bir arka plan thread'i, sırayla.
    Sonuçlar 'sonuclar' kuyruğuna (kayit, olay) olarak düşer; arayüz QTimer ile okur.
    olay: "yazildi" | "goruntu_yok" | "hata" | "yuklendi" | "ftp_hatasi"."""

    def __init__(self, tampon: KanitTamponu):
        self.tampon = tampon
        self.kayitlar: list = []
        self.sonuclar: "queue.Queue" = queue.Queue()
        self._isler: "queue.Queue" = queue.Queue()
        self._thread = threading.Thread(target=self._calis, name="kanit", daemon=True)
        self._thread.start()

    def klip_iste(self, kayit: KanitKaydi, bilgi: dict, ftp: bool = False):
        self._isler.put(("klip", kayit, bilgi, ftp))

    def yukle_iste(self, kayit: KanitKaydi):
        self._isler.put(("ftp", kayit, None, True))

    def durdur(self):
        self._isler.put(None)

    def _calis(self):
        while True:
            is_ = self._isler.get()
            if is_ is None:
                return
            tur, kayit, bilgi, ftp = is_
            if tur == "klip":
                if not self._klip(kayit, bilgi):
                    continue
            if ftp:
                self._ftp(kayit)

    def _klip(self, kayit: KanitKaydi, bilgi: dict) -> bool:
        once, sonra = float(_ayar("KANIT_ONCE_SN", 2.0)), float(_ayar("KANIT_SONRA_SN", 1.0))
        kareler = self.tampon.kareler(kayit.bas - once, kayit.bit + sonra)
        if len(kareler) < 2:
            kayit.durum = "goruntu_yok"
            kayit.aciklama = "bu aralıkta kamera görüntüsü yok"
            self.sonuclar.put((kayit, "goruntu_yok"))
            return False
        kayit.durum = "yaziliyor"
        try:
            sonuc = klip_yaz(kareler, kayit.yol, bilgi)
        except Exception as hata:
            kayit.durum = "hata"
            kayit.aciklama = str(hata) or type(hata).__name__
            self.sonuclar.put((kayit, "hata"))
            return False
        kayit.kare, kayit.boyut = sonuc["kare"], sonuc["boyut"]
        kayit.durum = "yazildi"
        kayit.aciklama = f"{sonuc['kare']} kare · {sonuc['sure']:.1f} sn · {sonuc['boyut'] / 1e6:.1f} MB"
        self.sonuclar.put((kayit, "yazildi"))
        return True

    def _ftp(self, kayit: KanitKaydi):
        if not kayit.yol or not os.path.exists(kayit.yol):
            kayit.ftp = "hata: dosya yok"
            self.sonuclar.put((kayit, "ftp_hatasi"))
            return
        kayit.ftp = "yukleniyor"
        try:
            uzak, dogrulandi = ftp_yukle(kayit.yol)
        except Exception as hata:
            kayit.ftp = f"hata: {str(hata) or type(hata).__name__}"
            self.sonuclar.put((kayit, "ftp_hatasi"))
            return
        kayit.ftp = "yuklendi" if dogrulandi else "yuklendi (boyut doğrulanamadı)"
        kayit.ftp_yol = uzak
        self.sonuclar.put((kayit, "yuklendi"))


_TURKCE = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def musabaka_dosya_adi(musabaka_no: int, takim_adi: str, unix: float | None = None) -> str:
    """Örnek (şartname): 2_Anadolu_IHA_Takimi_14_07_2026.mp4"""
    ad = str(takim_adi or "Takim").translate(_TURKCE)
    ad = "".join(c if c.isascii() and c.isalnum() else "_" for c in ad)
    ad = "_".join(p for p in ad.split("_") if p) or "Takim"
    tarih = datetime.fromtimestamp(unix if unix is not None else time.time()).strftime("%d_%m_%Y")
    return f"{int(musabaka_no)}_{ad}_{tarih}.mp4"


def sunucu_saati_yazisi(unix: float, saat_farki: float | None) -> str:
    z = datetime.fromtimestamp(unix + (saat_farki or 0.0))
    return f"{z:%H:%M:%S}.{z.microsecond // 1000:03d}"


def musabaka_karesi_ciz(kare, unix: float, saat_farki, kilit, jetson_boyut=None):
    """Yalnızca şartnamenin istediği iki çizim (yerinde değiştirir)."""
    y, g = kare.shape[:2]
    if kilit is not None and getattr(kilit, "veri_var", False) and getattr(kilit, "kilitli", False):
        cx, cy, w, h = (float(v) for v in getattr(kilit, "hedef", (0, 0, 0, 0)))
        if w > 0 and h > 0:
            kg, ky = jetson_boyut or (g, y)
            sx, sy = g / float(kg or g), y / float(ky or y)
            p1 = (int((cx - w / 2) * sx), int((cy - h / 2) * sy))
            p2 = (int((cx + w / 2) * sx), int((cy + h / 2) * sy))
            cv2.rectangle(kare, p1, p2, (0, 0, 255), 2)
    metin = sunucu_saati_yazisi(unix, saat_farki)
    olcek = max(0.5, min(1.0, g / 900.0))
    (sw, sh), _ = cv2.getTextSize(metin, cv2.FONT_HERSHEY_SIMPLEX, olcek, 2)
    x, yy = g - sw - 10, sh + 10
    cv2.putText(kare, metin, (x, yy), cv2.FONT_HERSHEY_SIMPLEX, olcek, (0, 0, 0), 4, cv2.LINE_AA)
    cv2.putText(kare, metin, (x, yy), cv2.FONT_HERSHEY_SIMPLEX, olcek, (255, 255, 255), 2, cv2.LINE_AA)


def _video_yazici(yol: str, fps: float, boyut: tuple):
    for kod in ("avc1", "mp4v"):
        yazici = cv2.VideoWriter(yol, _fourcc(kod), fps, boyut)
        if yazici.isOpened():
            return yazici, kod
        yazici.release()
    raise RuntimeError("video dosyası açılamadı (avc1 / mp4v kodlayıcı yok)")


class MusabakaKaydi:
    """Uçuş boyunca kameradan tek parça değerlendirme videosu.
    kare_ver(): kamera thread'inden her kare · baslat() / bitir(): arayüzden (ARM / DISARM).
    Sonuçlar 'sonuclar' kuyruğuna: ("bitti", yol, bilgi) | ("hata", metin) | ("yuklendi", uzak) |
    ("ftp_hatasi", metin)."""

    def __init__(self):
        self.sonuclar: "queue.Queue" = queue.Queue()
        self.yol = ""
        self.ftp = ""
        self.uyari = ""
        self._kilit = threading.Lock()
        self._son_kare = None
        self._thread = None
        self._dur = threading.Event()
        self.saat_farki = None
        self.kilit_durumu = None

    @property
    def kaydediyor(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def kare_ver(self, kare, unix: float):
        if self._thread is None:
            return
        with self._kilit:
            self._son_kare = (kare.copy(), unix)

    def baslat(self, yol: str) -> bool:
        if cv2 is None or self.kaydediyor:
            return False
        klasor = os.path.dirname(yol)
        if klasor:
            os.makedirs(klasor, exist_ok=True)
        self.yol, self.ftp, self.uyari = yol, "", ""
        with self._kilit:
            self._son_kare = None
        self._dur.clear()
        self._thread = threading.Thread(target=self._yaz, args=(yol,), name="musabaka_videosu", daemon=True)
        self._thread.start()
        return True

    def bitir(self, bekle_sn: float = 0.0):
        """Kaydı kapatır; sonuç 'sonuclar' kuyruğuna düşer (dosya kapanınca). bekle_sn > 0:
        dosya kapanana kadar bekler (program kapanırken video yarım kalmasın)."""
        self._dur.set()
        t = self._thread
        if bekle_sn > 0 and t is not None:
            t.join(bekle_sn)

    def _yaz(self, yol: str):
        fps = max(15.0, float(_ayar("MUSABAKA_VIDEO_FPS", 15)))
        aralik = 1.0 / fps
        kok, uzanti = os.path.splitext(yol)
        gecici = f"{kok}_yaziliyor{uzanti or '.mp4'}"
        yazici, boyut, adet, bas = None, None, 0, None
        try:
            sonraki = time.monotonic()
            while not self._dur.is_set():
                with self._kilit:
                    son = self._son_kare
                if son is not None:
                    kare, _gelis = son
                    if yazici is None:
                        boyut = (kare.shape[1], kare.shape[0])
                        if boyut[0] < 640 or boyut[1] < 480:
                            self.uyari = f"çözünürlük {boyut[0]}x{boyut[1]}: şartname en az 640x480 ister"
                        yazici, _kod = _video_yazici(gecici, fps, boyut)
                        bas = time.time()
                    cizilecek = kare.copy()
                    if (cizilecek.shape[1], cizilecek.shape[0]) != boyut:
                        cizilecek = cv2.resize(cizilecek, boyut)
                    farki = self.saat_farki() if self.saat_farki is not None else None
                    kilit = self.kilit_durumu() if self.kilit_durumu is not None else None
                    musabaka_karesi_ciz(cizilecek, time.time(), farki, kilit, _ayar("KANIT_JETSON_GORUNTU", None))
                    yazici.write(cizilecek)
                    adet += 1
                sonraki += aralik
                time.sleep(max(0.0, sonraki - time.monotonic()))
                if time.monotonic() - sonraki > 1.0:
                    sonraki = time.monotonic()
        except Exception as hata:
            if yazici is not None:
                yazici.release()
            self.sonuclar.put(("hata", str(hata) or type(hata).__name__))
            self._thread = None
            return
        if yazici is None:
            self.sonuclar.put(("hata", "kameradan görüntü gelmedi"))
            self._thread = None
            return
        yazici.release()
        os.replace(gecici, yol)
        sure = time.time() - (bas or time.time())
        self.sonuclar.put(("bitti", yol, {"kare": adet, "sure": sure, "fps": fps, "boyut": os.path.getsize(yol),
                                          "cozunurluk": boyut}))
        self._thread = None

    def adlandir(self, yeni_yol: str) -> str:
        """Kayıt bittikten sonra adı değiştir (müsabaka numarası sonradan girilirse)."""
        if self.yol and os.path.exists(self.yol) and yeni_yol != self.yol:
            os.replace(self.yol, yeni_yol)
            self.yol = yeni_yol
        return self.yol

    def ftp_yukle(self):
        """Videoyu arka planda FTP'ye yükler."""
        if not self.yol or not os.path.exists(self.yol):
            self.sonuclar.put(("ftp_hatasi", "video dosyası yok"))
            return
        self.ftp = "yukleniyor"

        def is_():
            try:
                uzak, dogrulandi = ftp_yukle(self.yol)
            except Exception as hata:
                self.ftp = f"hata: {str(hata) or type(hata).__name__}"
                self.sonuclar.put(("ftp_hatasi", self.ftp[6:]))
                return
            self.ftp = "yuklendi" if dogrulandi else "yuklendi (boyut doğrulanamadı)"
            self.sonuclar.put(("yuklendi", uzak))

        threading.Thread(target=is_, name="musabaka_ftp", daemon=True).start()
