from PySide6.QtCore import QTimer
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QHBoxLayout, QHeaderView,
                               QLabel, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout)

from ui.temalar import durum_ayarla

SIMGE = {"iyi": "✔", "orta": "⚠", "kotu": "✘"}
RENK = {"iyi": "#3fb950", "orta": "#d29922", "kotu": "#f85149"}


class KontrolListesi(QDialog):

    def __init__(self, durum_fonksiyonu, arm_mumkun: bool, parent=None):
        """durum_fonksiyonu() -> [(kontrol_adı, "iyi"|"orta"|"kotu", ayrıntı), ...]
        arm_mumkun: uçağa bağlı değilsek ARM butonu kapalı (liste yine incelenebilir)."""
        super().__init__(parent)
        self.setWindowTitle("Uçuş Öncesi Kontrol Listesi")
        self.setMinimumSize(600, 380)
        self.resize(640, 480)
        self._durum_fonksiyonu = durum_fonksiyonu
        self._kotu_sayisi = 0
        self.arm_istendi = False

        duzen = QVBoxLayout(self)
        duzen.addWidget(QLabel("<b>Otomatik kontroller</b>"))
        self.tablo = QTableWidget(0, 3)
        self.tablo.setHorizontalHeaderLabels(["", "Kontrol", "Ayrıntı"])
        self.tablo.verticalHeader().setVisible(False)
        self.tablo.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tablo.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        baslik = self.tablo.horizontalHeader()
        baslik.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        baslik.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        baslik.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        duzen.addWidget(self.tablo, 1)

        self.lbl_ozet = QLabel()
        self.lbl_ozet.setWordWrap(True)
        duzen.addWidget(self.lbl_ozet)

        satir = QHBoxLayout()
        satir.addStretch()
        btn_kapat = QPushButton("Kapat")
        btn_kapat.clicked.connect(self.reject)
        satir.addWidget(btn_kapat)
        self.btn_arm = QPushButton("ARM ET")
        self.btn_arm.setEnabled(arm_mumkun)
        self.btn_arm.setMinimumWidth(200)
        self.btn_arm.clicked.connect(self._arm)
        satir.addWidget(self.btn_arm)
        duzen.addLayout(satir)

        self._zamanlayici = QTimer(self)
        self._zamanlayici.timeout.connect(self._yenile)
        self._zamanlayici.start(1000)
        self._yenile()

    def _yenile(self):
        durumlar = self._durum_fonksiyonu()
        self.tablo.setRowCount(len(durumlar))
        for i, (ad, seviye, ayrinti) in enumerate(durumlar):
            hucreler = [QTableWidgetItem(SIMGE[seviye]), QTableWidgetItem(ad), QTableWidgetItem(ayrinti)]
            hucreler[0].setForeground(QBrush(QColor(RENK[seviye])))
            hucreler[1].setForeground(QBrush(QColor(RENK[seviye])))
            for j, h in enumerate(hucreler):
                self.tablo.setItem(i, j, h)
        self._kotu_sayisi = sum(1 for _, s, _ in durumlar if s == "kotu")
        orta = sum(1 for _, s, _ in durumlar if s == "orta")
        if self._kotu_sayisi == 0:
            self.lbl_ozet.setText("✔ Kalkışa hazır" + (f" ({orta} uyarı var, kontrol edin)" if orta else ""))
            durum_ayarla(self.lbl_ozet, "iyi" if orta == 0 else "orta")
            self.btn_arm.setText("ARM ET")
            self.btn_arm.setObjectName("onayButonu")
        else:
            self.lbl_ozet.setText(f"✘ Hazır değil: {self._kotu_sayisi} kırmızı madde")
            durum_ayarla(self.lbl_ozet, "kotu")
            self.btn_arm.setText("Yine de ARM ET…")
            self.btn_arm.setObjectName("tehlikeButonu")
        self.btn_arm.style().unpolish(self.btn_arm)
        self.btn_arm.style().polish(self.btn_arm)

    def _arm(self):
        if self._kotu_sayisi:
            cevap = QMessageBox.warning(
                self, "Hazır değil",
                f"{self._kotu_sayisi} kırmızı madde var.\n\n"
                "Yine de motorlar silahlansın mı?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if cevap != QMessageBox.StandardButton.Yes:
                return
        self.arm_istendi = True
        self.accept()
