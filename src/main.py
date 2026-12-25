import os
import sys

os.environ.setdefault("MAVLINK20", "1")

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

KOD_KLASORU = os.path.dirname(os.path.abspath(__file__))
os.chdir(os.path.dirname(KOD_KLASORU))
if KOD_KLASORU not in sys.path:
    sys.path.insert(0, KOD_KLASORU)

import config
from ui.ana_pencere import AnaPencere
from ui.temalar import TEMALAR


KOMUTA_HATA_DOSYASI = os.path.join("kayitlar", "komuta_hata.log")


def _komuta_hata_yaz(baslik: str, metin: str):
    """ARES Komuta (Sürüm 4) hatalarını konsola ve kayitlar/komuta_hata.log'a yaz."""
    from datetime import datetime
    satir = f"\n=== {datetime.now():%Y-%m-%d %H:%M:%S} · {baslik} ===\n{metin}\n"
    print(satir, file=sys.stderr)
    try:
        os.makedirs(os.path.dirname(KOMUTA_HATA_DOSYASI), exist_ok=True)
        with open(KOMUTA_HATA_DOSYASI, "a", encoding="utf-8") as f:
            f.write(satir)
    except OSError:
        pass


def _komuta_ac(app):
    """Sürüm 4 penceresini aç; olmazsa Sürüm 3'e düş (yer istasyonsuz kalınmasın)."""
    import gc
    import traceback
    try:
        from ui.komuta_v4 import KomutaPenceresi
        pencere = KomutaPenceresi()
    except Exception:
        hata = traceback.format_exc()
    else:
        def kanca(tur, deger, iz):
            _komuta_hata_yaz("çalışma sırasında hata", "".join(traceback.format_exception(tur, deger, iz)))
        sys.excepthook = kanca
        return pencere
    _komuta_hata_yaz("ARES Komuta açılamadı, Sürüm 3 açılıyor", hata)
    gc.collect()
    app.processEvents()
    from PySide6.QtWidgets import QMessageBox
    from ui.ana_pencere_v3 import AnaPencereV3
    pencere = AnaPencereV3()
    QMessageBox.warning(pencere, "ARES Komuta açılamadı",
                        "ARES Komuta (Sürüm 4) açılırken hata oluştu; Sürüm 3 arayüzü açıldı.\n"
                        f"Ayrıntı: {KOMUTA_HATA_DOSYASI}\n\n" + (hata.strip().splitlines() or [""])[-1])
    return pencere


def main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ARES.MiniYKI")
        except (AttributeError, OSError):
            pass
    app = QApplication(sys.argv)
    app.setApplicationName("ARES Mini YKİ")
    app.setWindowIcon(QIcon(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui", "simgeler", "ares_ikon.png")))
    app.setStyleSheet(TEMALAR[config.VARSAYILAN_TEMA])

    if "--v4" in sys.argv:
        pencere = _komuta_ac(app)
    elif "--yeni" in sys.argv:
        from ui.ana_pencere_v3 import AnaPencereV3
        pencere = AnaPencereV3()
    else:
        pencere = AnaPencere()
    pencere.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
