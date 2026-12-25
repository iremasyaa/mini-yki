import queue
import threading
import time
from collections import deque
from urllib.parse import urlparse

from PySide6.QtCore import Signal

import config
from core.sunucu_worker import SunucuWorker

KOD_ANLAMI = {
    200: "tamam",
    204: "paketin formatı yanlış",
    400: "istek hatalı ya da geçersiz",
    401: "oturum açılmamış",
    403: "yönetici yetkisi gerekiyor",
    404: "geçersiz adres",
    500: "sunucu içi hata",
}

TEST_UC_NOKTALARI = ("/api/sunucusaati", "/api/qr_koordinati", "/api/hss_koordinatlari")


def kod_anlami(kod) -> str:
    if kod is None:
        return "cevap yok"
    if kod in KOD_ANLAMI:
        return KOD_ANLAMI[kod]
    return "sunucu hatası" if kod >= 500 else ("istek hatası" if kod >= 400 else "")


class KomutaSunucuWorker(SunucuWorker):

    uc_nokta_sonucu = Signal(list)

    def __init__(self, telemetri_kaynagi):
        super().__init__(telemetri_kaynagi)
        self.paketler = deque(maxlen=600)
        self._paket_kilidi = threading.Lock()
        self.hakem = None
        self.son_rtt_ms = None
        self.istek_sayisi = 0
        self.hata_sayisi = 0
        self._ek_kuyruk: "queue.Queue" = queue.Queue()
        self._izlemeyi_kur()

    def uc_nokta_testi(self):
        """Arayüzden: GET uç noktalarını dene (sonuç uc_nokta_sonucu sinyaliyle)."""
        self._ek_kuyruk.put("test")

    def _istekleri_isle(self):
        while True:
            try:
                istek = self._ek_kuyruk.get_nowait()
            except queue.Empty:
                break
            if istek == "test":
                self._uc_noktalarini_dene()
        super()._istekleri_isle()

    def _uc_noktalarini_dene(self):
        sonuc = []
        for yol in TEST_UC_NOKTALARI:
            t0 = time.monotonic()
            try:
                cevap = self._oturum.get(self._url(yol), timeout=config.SUNUCU_ISTEK_ZAMAN_ASIMI_SN)
                kod, ozet = cevap.status_code, (cevap.text or "").strip().replace("\n", " ")[:90]
            except Exception as hata:
                kod, ozet = None, type(hata).__name__
            sonuc.append({"yol": yol, "kod": kod, "ms": (time.monotonic() - t0) * 1000, "ozet": ozet})
        self.uc_nokta_sonucu.emit(sonuc)

    def _izlemeyi_kur(self):
        orijinal = self._oturum.request

        def izlenen(method, url, *args, **kwargs):
            t0, unix = time.monotonic(), time.time()
            try:
                cevap = orijinal(method, url, *args, **kwargs)
            except Exception as hata:
                self._kaydet(unix, method, url, kwargs.get("json"), None, (time.monotonic() - t0) * 1000,
                             type(hata).__name__)
                raise
            self._kaydet(unix, method, url, kwargs.get("json"), cevap, (time.monotonic() - t0) * 1000, "")
            return cevap

        self._oturum.request = izlenen

    def _kaydet(self, unix, method, url, govde, cevap, ms, hata):
        try:
            yol = urlparse(url).path
            kod = cevap.status_code if cevap is not None else None
            self.istek_sayisi += 1
            if hata or (kod is not None and kod >= 300) or kod == 204:
                self.hata_sayisi += 1
            ozet = ""
            if isinstance(govde, dict):
                if yol.endswith("/telemetri_gonder"):
                    ozet = (f"kilit={govde.get('iha_kilitlenme')} otonom={int(bool(govde.get('iha_otonom')))} "
                            f"irtifa={govde.get('iha_irtifa')}")
                    if self.hakem is not None:
                        self.hakem.telemetri_kaydet(unix, govde.get("iha_kilitlenme", 0),
                                                    govde.get("iha_otonom", 0), govde.get("iha_irtifa", 0),
                                                    basarili=(kod == 200))
                    if kod == 200:
                        self.son_rtt_ms = ms
                elif yol.endswith("/kilitlenme_bilgisi"):
                    s = govde.get("kilitlenmeBitisZamani") or {}
                    ozet = (f"bitiş {s.get('saat', 0):02d}:{s.get('dakika', 0):02d}:{s.get('saniye', 0):02d}."
                            f"{s.get('milisaniye', 0):03d} otonom={govde.get('otonom_kilitlenme')}")
                elif yol.endswith("/kamikaze_bilgisi"):
                    ozet = f"QR={govde.get('qrMetni')!r}"
                elif yol.endswith("/giris"):
                    ozet = f"kullanıcı={govde.get('kadi')!r}"
            if cevap is not None and yol.endswith("/telemetri_gonder") and kod == 200:
                try:
                    rakip = len((cevap.json() or {}).get("konumBilgileri", []))
                    ozet += f" ← {rakip} İHA"
                except (ValueError, AttributeError):
                    pass
            elif cevap is not None:
                metin = (cevap.text or "").strip().replace("\n", " ")
                if metin:
                    ozet = (ozet + " ← " if ozet else "← ") + metin[:80]
            anlam = hata or kod_anlami(kod)
            if (kod == 400 and yol.endswith("/telemetri_gonder") and cevap is not None
                    and (cevap.text or "").strip().strip('"') == "3"):
                anlam = "2 Hz'den sık gönderim"
            kayit = {"zaman": unix, "yontem": method.upper(), "yol": yol, "kod": kod, "ms": ms,
                     "hata": hata, "anlam": anlam, "ozet": ozet}
            with self._paket_kilidi:
                self.paketler.append(kayit)
        except Exception:
            pass

    def paket_listesi(self) -> list:
        with self._paket_kilidi:
            return list(self.paketler)
