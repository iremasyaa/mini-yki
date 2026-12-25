from datetime import datetime

from PySide6.QtWidgets import QFormLayout, QGroupBox, QLabel, QVBoxLayout

import config
from ui.temalar import durum_ayarla


class KilitlenmePaneli(QGroupBox):

    def __init__(self, parent=None):
        super().__init__("Kilitlenme (Jetson)", parent)
        duzen = QVBoxLayout(self)
        form = QFormLayout()
        self._etiketler = {}
        for anahtar, ad in [("sayi", "Toplam"), ("sure", "Son süre"), ("guven", "YOLO güveni"),
                            ("merkez", "Hedef merkezi"), ("saat", "Saat")]:
            deger = QLabel("-")
            deger.setObjectName("degerEtiketi")
            isim = QLabel(ad)
            isim.setObjectName("baslikEtiketi")
            form.addRow(isim, deger)
            self._etiketler[anahtar] = deger
        duzen.addLayout(form)
        self._etiketler["sayi"].setText("0")

        self.lbl_not = QLabel(f"İzlenen klasör: {config.KILITLENME_KLASORU}/")
        self.lbl_not.setObjectName("baslikEtiketi")
        self.lbl_not.setWordWrap(True)
        duzen.addWidget(self.lbl_not)

    def goster(self, olay: dict, toplam: int):
        e = self._etiketler
        e["sayi"].setText(str(toplam))

        sure = float(olay.get("duration", 0))
        e["sure"].setText(f"{sure:.2f} sn")
        durum_ayarla(e["sure"], "iyi" if sure >= config.KILITLENME_SURESI_SN else "kotu")

        hedef = olay.get("target_info", {}) or {}
        guven = hedef.get("confidence")
        e["guven"].setText(f"%{guven * 100:.0f}" if isinstance(guven, (int, float)) else "-")
        merkez = hedef.get("center")
        e["merkez"].setText(f"{merkez[0]}, {merkez[1]} px" if isinstance(merkez, list) and len(merkez) == 2 else "-")

        bitis = olay.get("end_time")
        if isinstance(bitis, (int, float)):
            z = datetime.fromtimestamp(bitis)
            e["saat"].setText(z.strftime("%d.%m.%Y %H:%M:%S"))
            durum_ayarla(e["saat"], "kotu" if z.year < 2000 else "iyi")
            if z.year < 2000:
                self.lbl_not.setText("⚠ Kayıttaki saat 1970'e yakın: Jetson'ın saati ayarlanmamış "
                                     "olabilir. Sunucuya yanlış saat gider!")
        else:
            e["saat"].setText("-")
