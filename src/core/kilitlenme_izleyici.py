import json
import os

from PySide6.QtCore import QObject, QTimer, Signal


class KilitlenmeIzleyici(QObject):

    yeni_kilitlenme = Signal(dict)
    kayit_mesaji = Signal(str, str)

    def __init__(self, klasor: str, parent=None):
        super().__init__(parent)
        self._klasor = klasor
        os.makedirs(klasor, exist_ok=True)
        self._gorulen = set(self._json_dosyalari())
        self.toplam = 0

        self._zamanlayici = QTimer(self)
        self._zamanlayici.timeout.connect(self._kontrol_et)
        self._zamanlayici.start(1000)

    def _json_dosyalari(self):
        try:
            return [d for d in os.listdir(self._klasor) if d.lower().endswith(".json")]
        except OSError:
            return []

    def _kontrol_et(self):
        yeniler = sorted(set(self._json_dosyalari()) - self._gorulen)
        for ad in yeniler:
            yol = os.path.join(self._klasor, ad)
            try:
                with open(yol, encoding="utf-8") as f:
                    veri = json.load(f)
            except (OSError, ValueError):
                continue
            self._gorulen.add(ad)
            if not isinstance(veri, dict):
                continue
            veri["dosya"] = ad
            self.toplam += 1
            self.yeni_kilitlenme.emit(veri)
