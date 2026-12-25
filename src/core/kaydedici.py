import csv
import os
from datetime import datetime

from core.telemetri import TelemetriVerisi

SUTUNLAR = [
    ("enlem", lambda v: f"{v.enlem:.7f}"),
    ("boylam", lambda v: f"{v.boylam:.7f}"),
    ("irtifa_m", lambda v: f"{v.irtifa:.2f}"),
    ("hava_hizi_ms", lambda v: f"{v.hava_hizi:.2f}"),
    ("yer_hizi_ms", lambda v: f"{v.yer_hizi:.2f}"),
    ("tirmanma_ms", lambda v: f"{v.tirmanma:.2f}"),
    ("yatis_derece", lambda v: f"{v.yatis:.1f}"),
    ("dikilme_derece", lambda v: f"{v.dikilme:.1f}"),
    ("yonelme_derece", lambda v: f"{v.yonelme:.1f}"),
    ("gaz_yuzde", lambda v: v.gaz),
    ("mod", lambda v: v.mod),
    ("arm", lambda v: int(v.arm)),
    ("batarya_v", lambda v: f"{v.batarya_voltaj:.2f}"),
    ("batarya_yuzde", lambda v: v.batarya_yuzde),
    ("gps_fix", lambda v: v.gps_fix),
    ("uydu", lambda v: v.uydu_sayisi),
    ("bagli", lambda v: int(v.bagli)),
    ("paket_kaybi_yuzde", lambda v: f"{v.paket_kaybi:.1f}"),
    ("rssi_yuzde", lambda v: v.rssi),
]


class TelemetriKaydedici:
    """Kullanım:
        k = TelemetriKaydedici("kayitlar")
        k.baslat()          # yeni dosya açar, yolunu döndürür
        k.yaz(veri)         # her güncellemede bir satır
        k.durdur()          # dosyayı kapatır
    """

    def __init__(self, klasor: str):
        self._klasor = klasor
        self._dosya = None
        self._yazici = None
        self.satir_sayisi = 0
        self.yol = ""

    @property
    def aktif(self) -> bool:
        return self._dosya is not None

    def baslat(self) -> str:
        os.makedirs(self._klasor, exist_ok=True)
        self.yol = os.path.join(self._klasor, datetime.now().strftime("telemetri_%Y%m%d_%H%M%S.csv"))
        self._dosya = open(self.yol, "w", newline="", encoding="utf-8-sig")
        self._yazici = csv.writer(self._dosya)
        self._yazici.writerow(["zaman"] + [ad for ad, _ in SUTUNLAR])
        self.satir_sayisi = 0
        return self.yol

    def yaz(self, v: TelemetriVerisi):
        if self._yazici is None:
            return
        zaman = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        self._yazici.writerow([zaman] + [f(v) for _, f in SUTUNLAR])
        self.satir_sayisi += 1
        if self.satir_sayisi % 50 == 0:
            self._dosya.flush()

    def durdur(self):
        if self._dosya is not None:
            self._dosya.close()
        self._dosya = None
        self._yazici = None
