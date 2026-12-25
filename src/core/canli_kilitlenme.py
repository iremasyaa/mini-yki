import json
import socket
import statistics
import time
from collections import deque
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal

import config


@dataclass(frozen=True)
class KilitDurumu:
    """Anlık durumun değişmez kopyası. Sunucu thread'i bunu okurken arayüz yenisini yazabilir:
    nesne hiç değişmediği için ikisi çakışmaz (yeni durum = yeni nesne)."""
    veri_var: bool = False
    kilitli: bool = False
    sure: float = 0.0
    hedef: tuple = (0, 0, 0, 0)
    takim: int | None = None
    guven: float | None = None


def _sayi(ham: dict, *adlar, varsayilan=None):
    for ad in adlar:
        if ad in ham and ham[ad] is not None:
            return ham[ad]
    return varsayilan


def mesaj_coz(veri: bytes) -> dict | None:
    """UDP verisi -> sözlük; bozuksa None."""
    try:
        ham = json.loads(veri.decode("utf-8", errors="replace"))
    except (ValueError, UnicodeDecodeError):
        return None
    return ham if isinstance(ham, dict) else None


class CanliKilitlenme:
    """Jetson mesajlarından kilitlenme durumunu çıkaran durum makinesi (Qt bilmez).

    mesaj_isle() ve zaman_asimi() olay listesi döndürür:
        ("basladi", takim) · ("tamamlandi", olay_sozlugu) · ("bitti", sure) · ("qr", metin)
    olay_sozlugu Jetson'ın kayıt dosyasıyla aynı biçimdedir (start_time, end_time, duration,
    target_info) + "yerel_baslangic" / "yerel_bitis" (bilgisayar saatiyle) + "kaynak": "canli"."""

    def __init__(self, gereken_sure: float = 4.0, zaman_asimi: float = 0.6):
        self.gereken_sure = gereken_sure
        self.zaman_asimi_sn = zaman_asimi
        self.durum = KilitDurumu()
        self.en_iyi = 0.0
        self.tamamlanan = 0
        self.saat_farki = None
        self.son_qr = ""
        self.saglik = {}
        self.mesaj_sayisi = 0
        self._farklar = deque(maxlen=31)
        self._zamanlar = deque(maxlen=25)
        self._son_mesaj = None
        self._bas_mono = None
        self._bas_jetson = None
        self._son_jetson = None
        self._olay_uretildi = False

    def hz(self) -> float:
        if len(self._zamanlar) < 2:
            return 0.0
        aralik = self._zamanlar[-1] - self._zamanlar[0]
        return (len(self._zamanlar) - 1) / aralik if aralik > 0 else 0.0

    def son_mesaj_yasi(self, simdi_mono: float) -> float | None:
        """(4.1) Son Jetson mesajından bu yana geçen süre (sn); hiç mesaj gelmediyse None."""
        return None if self._son_mesaj is None else max(0.0, simdi_mono - self._son_mesaj)

    def jetson_to_yerel(self, jetson_unix: float) -> float:
        """Jetson saatiyle bir anı bilgisayarın saatine çevir (fark bilinmiyorsa aynen)."""
        return jetson_unix + (self.saat_farki or 0.0)

    def telemetri_alanlari(self) -> dict:
        """Sunucu telemetrisindeki kilitlenme alanları (sunucu thread'inden çağrılır)."""
        d = self.durum
        if not (d.veri_var and d.kilitli):
            return {"kilitli": 0, "x": 0, "y": 0, "w": 0, "h": 0}
        x, y, w, h = (int(round(v)) for v in d.hedef)
        return {"kilitli": 1, "x": x, "y": y, "w": w, "h": h}

    def mesaj_isle(self, ham: dict, simdi_mono: float, simdi_unix: float) -> list:
        olaylar = []
        self.mesaj_sayisi += 1
        self._son_mesaj = simdi_mono
        self._zamanlar.append(simdi_mono)
        jetson = _sayi(ham, "zaman", "time", "timestamp")
        try:
            jetson = float(jetson) if jetson is not None else None
        except (TypeError, ValueError):
            jetson = None
        if jetson is not None:
            self._farklar.append(simdi_unix - jetson)
            self.saat_farki = statistics.median(self._farklar)
            self._son_jetson = jetson
        else:
            self._son_jetson = simdi_unix - (self.saat_farki or 0.0)

        kilitli = bool(_sayi(ham, "kilitli", "locked", "is_locked", "kilit", varsayilan=0))
        hedef = _sayi(ham, "hedef", "bbox", "box", varsayilan=None)
        if hedef is None and "merkez_x" in ham:
            hedef = [ham.get("merkez_x", 0), ham.get("merkez_y", 0), ham.get("genislik", 0),
                     ham.get("yukseklik", 0)]
        saglik = ham.get("saglik")
        if isinstance(saglik, dict):
            self.saglik = saglik
        if isinstance(hedef, dict):
            hedef = [hedef.get("x", 0), hedef.get("y", 0), hedef.get("w", 0), hedef.get("h", 0)]
        try:
            hedef = tuple(float(v) for v in hedef)[:4] if hedef else (0.0, 0.0, 0.0, 0.0)
            if len(hedef) < 4:
                hedef = (0.0, 0.0, 0.0, 0.0)
        except (TypeError, ValueError):
            hedef = (0.0, 0.0, 0.0, 0.0)
        takim = _sayi(ham, "takim", "team", "takim_numarasi")
        try:
            takim = int(takim) if takim is not None else None
        except (TypeError, ValueError):
            takim = None
        guven = _sayi(ham, "guven", "conf", "confidence")
        try:
            guven = float(guven) if guven is not None else None
        except (TypeError, ValueError):
            guven = None
        qr = str(_sayi(ham, "qr", "qr_text", "qrMetni", varsayilan="") or "").strip()
        if qr and qr != self.son_qr:
            self.son_qr = qr
            olaylar.append(("qr", qr))

        if kilitli:
            if self._bas_mono is None:
                bas_j = _sayi(ham, "baslangic", "start", "start_time")
                try:
                    bas_j = float(bas_j) if bas_j is not None else None
                    if bas_j is None and _sayi(ham, "sure", "duration") is not None:
                        bas_j = self._son_jetson - float(_sayi(ham, "sure", "duration"))
                except (TypeError, ValueError):
                    bas_j = None
                if bas_j is not None and self._son_jetson is not None and 0 <= self._son_jetson - bas_j < 30:
                    self._bas_jetson = bas_j
                    self._bas_mono = simdi_mono - (self._son_jetson - bas_j)
                else:
                    self._bas_jetson = self._son_jetson
                    self._bas_mono = simdi_mono
                self._olay_uretildi = False
                olaylar.append(("basladi", takim))
            sure = simdi_mono - self._bas_mono
            self.durum = KilitDurumu(True, True, sure, hedef, takim, guven)
            if sure >= self.gereken_sure and not self._olay_uretildi:
                self._olay_uretildi = True
                olaylar.append(("tamamlandi", self._olay(sure, hedef, takim, guven)))
        else:
            olaylar += self._bitir()
            self.durum = KilitDurumu(True, False, 0.0, (0, 0, 0, 0), None, None)
        return olaylar

    def zaman_asimi(self, simdi_mono: float) -> list:
        """Periyodik: mesaj kesildiyse 'veri yok' de, sürmekte olan kilitlenmeyi bitir."""
        if self._son_mesaj is None or simdi_mono - self._son_mesaj <= self.zaman_asimi_sn:
            return []
        if not self.durum.veri_var:
            return []
        olaylar = self._bitir()
        self.durum = KilitDurumu()
        return olaylar

    def _bitir(self) -> list:
        if self._bas_mono is None:
            return []
        sure = self.durum.sure
        self._bas_mono = self._bas_jetson = None
        self.en_iyi = max(self.en_iyi, sure)
        return [("bitti", sure)]

    def _olay(self, sure, hedef, takim, guven) -> dict:
        self.tamamlanan += 1
        bitis_j = self._son_jetson if self._son_jetson is not None else time.time()
        baslangic_j = self._bas_jetson if self._bas_jetson is not None else bitis_j - sure
        return {
            "start_time": baslangic_j, "end_time": bitis_j, "duration": round(sure, 3),
            "target_info": {"center": [int(hedef[0]), int(hedef[1])], "size": [int(hedef[2]), int(hedef[3])],
                            "confidence": guven, "takim_numarasi": takim},
            "yerel_baslangic": self.jetson_to_yerel(baslangic_j), "yerel_bitis": self.jetson_to_yerel(bitis_j),
            "kaynak": "canli", "dosya": "canlı (Jetson UDP)",
        }


class JetsonAlici(QObject):
    """UDP portunu dinleyip CanliKilitlenme'yi süren küçük Qt nesnesi. Arayüz thread'inde
    çalışır: 50 ms'de bir soketi okur (bloklamayan Python soketi; Qt'nin ağ modülüne gerek yok)."""
    durum_degisti = Signal()
    kilitlenme_tamamlandi = Signal(dict)
    kilitlenme_basladi = Signal(object)
    kilitlenme_bitti = Signal(float)
    qr_okundu = Signal(str)
    kayit_mesaji = Signal(str, str)

    def __init__(self, port: int = None, parent=None):
        super().__init__(parent)
        self.port = int(port if port is not None else config.JETSON_UDP_PORTU)
        self.mantik = CanliKilitlenme(config.KILITLENME_SURESI_SN)
        self.dinliyor = False
        self._soket = None
        self._zamanlayici = QTimer(self)
        self._zamanlayici.timeout.connect(self._turla)

    def baslat(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setblocking(False)
            s.bind(("0.0.0.0", self.port))
        except OSError as hata:
            self.kayit_mesaji.emit("uyari", f"Jetson kilitlenme portu ({self.port}/UDP) açılamadı: {hata}. "
                                            f"Başka bir YKİ penceresi açık olabilir.")
            return False
        self._soket = s
        self.dinliyor = True
        self._zamanlayici.start(50)
        return True

    def durdur(self):
        self._zamanlayici.stop()
        if self._soket is not None:
            self._soket.close()
            self._soket = None
        self.dinliyor = False

    @property
    def durum(self) -> KilitDurumu:
        return self.mantik.durum

    def _turla(self):
        olaylar = []
        onceki = self.mantik.durum
        simdi_mono, simdi_unix = time.monotonic(), time.time()
        for _ in range(200):
            try:
                veri, _adres = self._soket.recvfrom(65535)
            except (BlockingIOError, InterruptedError):
                break
            except OSError:
                break
            ham = mesaj_coz(veri)
            if ham is not None:
                olaylar += self.mantik.mesaj_isle(ham, simdi_mono, simdi_unix)
        olaylar += self.mantik.zaman_asimi(simdi_mono)
        for tur, deger in olaylar:
            if tur == "tamamlandi":
                self.kilitlenme_tamamlandi.emit(deger)
            elif tur == "basladi":
                self.kilitlenme_basladi.emit(deger)
            elif tur == "bitti":
                self.kilitlenme_bitti.emit(float(deger))
            elif tur == "qr":
                self.qr_okundu.emit(deger)
        if olaylar or self.mantik.durum != onceki:
            self.durum_degisti.emit()
