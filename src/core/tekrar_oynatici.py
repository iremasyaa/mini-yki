import bisect
import csv
from typing import Any, Callable

from core.telemetri import TelemetriVerisi

ESLESME: dict[str, tuple[str, Callable[[str], Any]]] = {
    "enlem": ("enlem", float), "boylam": ("boylam", float), "irtifa_m": ("irtifa", float),
    "hava_hizi_ms": ("hava_hizi", float), "yer_hizi_ms": ("yer_hizi", float),
    "tirmanma_ms": ("tirmanma", float), "yatis_derece": ("yatis", float),
    "dikilme_derece": ("dikilme", float), "yonelme_derece": ("yonelme", float),
    "gaz_yuzde": ("gaz", int), "mod": ("mod", str), "arm": ("arm", lambda s: s == "1"),
    "batarya_v": ("batarya_voltaj", float), "batarya_yuzde": ("batarya_yuzde", int),
    "gps_fix": ("gps_fix", int), "uydu": ("uydu_sayisi", int), "bagli": ("bagli", lambda s: s == "1"),
    "paket_kaybi_yuzde": ("paket_kaybi", float), "rssi_yuzde": ("rssi", int),
}


def _saniye(zaman: str) -> float:
    """'12:01:05.100' -> 43265.1 (gece yarısından beri saniye)"""
    s, d, sn = zaman.split(":")
    return int(s) * 3600 + int(d) * 60 + float(sn)


class TekrarOynatici:
    """Kullanım:
        o = TekrarOynatici("kayitlar/telemetri_20261017_120301.csv")
        o.sure                      # toplam süre (saniye)
        v = o.veri_al(42.5)         # uçuşun 42,5. saniyesindeki durum
    """

    def __init__(self, yol: str):
        self.yol = yol
        self.zamanlar: list[float] = []
        self.kareler: list[TelemetriVerisi] = []
        with open(yol, newline="", encoding="utf-8-sig") as f:
            ilk = None
            gun = 0.0
            onceki = None
            for satir in csv.DictReader(f):
                try:
                    t = _saniye(satir["zaman"])
                except (KeyError, ValueError):
                    continue
                if onceki is not None and t + gun < onceki - 3600:
                    gun += 86400
                t += gun
                ilk = t if ilk is None else ilk
                v = TelemetriVerisi()
                for sutun, (alan, cevir) in ESLESME.items():
                    if satir.get(sutun) not in (None, ""):
                        try:
                            setattr(v, alan, cevir(satir[sutun]))
                        except ValueError:
                            pass
                v.konum_var = not (v.enlem == 0 and v.boylam == 0)
                self.zamanlar.append(t - ilk)
                self.kareler.append(v)
                onceki = t
        if not self.kareler:
            raise ValueError("Dosyada okunabilir telemetri satırı yok")

    @property
    def sure(self) -> float:
        return self.zamanlar[-1]

    def indeks(self, t: float) -> int:
        """t saniyesine denk gelen (ya da hemen önceki) satırın sırası. bisect: ikili arama."""
        return max(0, min(len(self.zamanlar) - 1, bisect.bisect_right(self.zamanlar, t) - 1))

    def veri_al(self, t: float) -> TelemetriVerisi:
        return self.kareler[self.indeks(t)]
