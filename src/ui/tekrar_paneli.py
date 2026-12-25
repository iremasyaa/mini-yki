import os

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QSlider, QWidget

from core.tekrar_oynatici import TekrarOynatici


def _dk_sn(t: float) -> str:
    return f"{int(t // 60):02d}:{int(t % 60):02d}"


class TekrarPaneli(QWidget):
    kare_degisti = Signal(object)
    kapatildi = Signal()

    ADIM_MS = 100

    def __init__(self, parent=None):
        super().__init__(parent)
        self.oynatici: TekrarOynatici | None = None
        self._t = 0.0
        satir = QHBoxLayout(self)
        satir.setContentsMargins(4, 2, 4, 2)
        self.lbl_dosya = QLabel()
        self.lbl_dosya.setObjectName("baslikEtiketi")
        satir.addWidget(self.lbl_dosya)
        self.btn_basa = QPushButton("⏮")
        self.btn_basa.setToolTip("Başa sar")
        self.btn_basa.clicked.connect(lambda: self._git(0.0))
        satir.addWidget(self.btn_basa)
        self.btn_oynat = QPushButton("▶")
        self.btn_oynat.setFixedWidth(44)
        self.btn_oynat.clicked.connect(self._oynat_duraklat)
        satir.addWidget(self.btn_oynat)
        self.kaydirici = QSlider(Qt.Orientation.Horizontal)
        self.kaydirici.setRange(0, 1000)
        self.kaydirici.sliderMoved.connect(lambda d: self._git(d / 1000 * self._sure()))
        satir.addWidget(self.kaydirici, 1)
        self.cmb_hiz = QComboBox()
        self.cmb_hiz.addItems(["0.5x", "1x", "2x", "5x", "10x"])
        self.cmb_hiz.setCurrentText("1x")
        satir.addWidget(self.cmb_hiz)
        self.lbl_zaman = QLabel("00:00 / 00:00")
        self.lbl_zaman.setObjectName("degerEtiketi")
        satir.addWidget(self.lbl_zaman)
        btn_kapat = QPushButton("✕ Tekrarı Kapat")
        btn_kapat.clicked.connect(self.kapat)
        satir.addWidget(btn_kapat)

        self._zamanlayici = QTimer(self)
        self._zamanlayici.timeout.connect(self._ilerle)
        self.hide()

    def _sure(self) -> float:
        return self.oynatici.sure if self.oynatici else 0.0

    def yukle(self, oynatici: TekrarOynatici):
        self.oynatici = oynatici
        self.lbl_dosya.setText(os.path.basename(oynatici.yol))
        self.show()
        self._git(0.0)
        self._oynat_duraklat()

    def _oynat_duraklat(self):
        if self._zamanlayici.isActive():
            self._zamanlayici.stop()
            self.btn_oynat.setText("▶")
        else:
            if self._t >= self._sure():
                self._t = 0.0
            self._zamanlayici.start(self.ADIM_MS)
            self.btn_oynat.setText("⏸")

    def _ilerle(self):
        hiz = float(self.cmb_hiz.currentText().rstrip("x"))
        self._git(self._t + self.ADIM_MS / 1000 * hiz)
        if self._t >= self._sure():
            self._oynat_duraklat()

    def _git(self, t: float):
        if self.oynatici is None:
            return
        self._t = max(0.0, min(self._sure(), t))
        if not self.kaydirici.isSliderDown():
            self.kaydirici.setValue(int(self._t / max(self._sure(), 0.001) * 1000))
        self.lbl_zaman.setText(f"{_dk_sn(self._t)} / {_dk_sn(self._sure())}")
        self.kare_degisti.emit(self.oynatici.veri_al(self._t))

    def kapat(self):
        self._zamanlayici.stop()
        self.oynatici = None
        self.hide()
        self.kapatildi.emit()
