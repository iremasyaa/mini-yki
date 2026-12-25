from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFormLayout, QHBoxLayout, QHeaderView, QLabel, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)


class HssPenceresi(QDialog):

    def __init__(self, bolgeler: list, onerilen=None, parent=None):
        """bolgeler: [{"enlem","boylam","yaricap","kaynak"}, ...]
        onerilen: (enlem, boylam) — haritada sağ tıklanan nokta (alanlara önceden yazılır)"""
        super().__init__(parent)
        self.setWindowTitle("Hava Savunma Bölgeleri (HSS)")
        self.setMinimumSize(520, 420)
        self.bolgeler = [dict(b) for b in bolgeler]
        self.cizim_istendi = False

        duzen = QVBoxLayout(self)

        btn_ciz = QPushButton("Haritada Çiz")
        btn_ciz.setToolTip("Merkeze bas, yarıçap için sürükle. Yarıçap tablodan çift tıklayarak da düzeltilebilir.")
        btn_ciz.setObjectName("onayButonu")
        btn_ciz.setMinimumHeight(34)
        btn_ciz.clicked.connect(self._haritada_ciz)
        duzen.addWidget(btn_ciz)

        self.tablo = QTableWidget(0, 4)
        self.tablo.setHorizontalHeaderLabels(["Kaynak", "Enlem", "Boylam", "Yarıçap (m)"])
        self.tablo.verticalHeader().setVisible(False)
        self.tablo.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked)
        self.tablo.itemChanged.connect(self._hucre_degisti)
        self.tablo.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tablo.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        duzen.addWidget(self.tablo, 1)

        btn_sil = QPushButton("Seçili bölgeyi sil")
        btn_sil.clicked.connect(self._sil)
        duzen.addWidget(btn_sil)


        duzen.addWidget(QLabel("Koordinatla ekle"))
        form = QFormLayout()
        self.spn_enlem = self._derece_kutusu(-90, 90)
        self.spn_boylam = self._derece_kutusu(-180, 180)
        self.spn_yaricap = QDoubleSpinBox()
        self.spn_yaricap.setRange(10, 5000)
        self.spn_yaricap.setDecimals(0)
        self.spn_yaricap.setSuffix(" m")
        self.spn_yaricap.setValue(100)
        form.addRow("Enlem", self.spn_enlem)
        form.addRow("Boylam", self.spn_boylam)
        form.addRow("Yarıçap", self.spn_yaricap)
        duzen.addLayout(form)
        if onerilen:
            self.spn_enlem.setValue(onerilen[0])
            self.spn_boylam.setValue(onerilen[1])

        satir = QHBoxLayout()
        btn_ekle = QPushButton("Bölge Ekle")
        btn_ekle.setObjectName("onayButonu")
        btn_ekle.clicked.connect(self._ekle)
        satir.addWidget(btn_ekle)
        satir.addStretch()
        duzen.addLayout(satir)

        butonlar = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                    QDialogButtonBox.StandardButton.Cancel)
        butonlar.button(QDialogButtonBox.StandardButton.Ok).setText("Tamam")
        butonlar.button(QDialogButtonBox.StandardButton.Cancel).setText("Vazgeç")
        butonlar.accepted.connect(self.accept)
        butonlar.rejected.connect(self.reject)
        duzen.addWidget(butonlar)

        self._tabloyu_doldur()

    @staticmethod
    def _derece_kutusu(alt, ust):
        k = QDoubleSpinBox()
        k.setRange(alt, ust)
        k.setDecimals(7)
        k.setSingleStep(0.0001)
        return k

    def _tabloyu_doldur(self):
        self.tablo.blockSignals(True)
        self.tablo.setRowCount(len(self.bolgeler))
        for i, b in enumerate(self.bolgeler):
            degerler = [b.get("kaynak", "elle"), f"{b['enlem']:.6f}", f"{b['boylam']:.6f}",
                        f"{b['yaricap']:.0f}"]
            for j, d in enumerate(degerler):
                hucre = QTableWidgetItem(d)
                if j != 3:
                    hucre.setFlags(hucre.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.tablo.setItem(i, j, hucre)
        self.tablo.blockSignals(False)

    def _hucre_degisti(self, hucre: QTableWidgetItem):
        """Kullanıcı Yarıçap hücresini düzenledi."""
        satir = hucre.row()
        try:
            yeni = float(hucre.text().replace(",", "."))
            if not 10 <= yeni <= 5000:
                raise ValueError
            self.bolgeler[satir]["yaricap"] = yeni
        except ValueError:
            pass
        self._tabloyu_doldur()

    def _haritada_ciz(self):
        """Pencereyi (şimdiye kadarki değişiklikleri KABUL ederek) kapat; ana pencere
        cizim_istendi'yi görünce haritada çizim modunu açar."""
        self.cizim_istendi = True
        self.accept()

    def _ekle(self):
        self.bolgeler.append({"enlem": self.spn_enlem.value(), "boylam": self.spn_boylam.value(),
                              "yaricap": self.spn_yaricap.value(), "kaynak": "elle"})
        self._tabloyu_doldur()

    def _sil(self):
        satir = self.tablo.currentRow()
        if 0 <= satir < len(self.bolgeler):
            self.bolgeler.pop(satir)
            self._tabloyu_doldur()
