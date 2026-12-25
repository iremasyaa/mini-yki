import sys
import time

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import config

try:
    import cv2
except ImportError:
    cv2 = None


class KameraWorker(QThread):
    kare_geldi = Signal(QImage)
    hata = Signal(str)

    def __init__(self, kaynak):
        super().__init__()
        self._kaynak = kaynak
        self._calisiyor = False
        self._kayit_istegi = None
        self._kayit_acik = None
        self._yazici = None

    def durdur(self):
        self._calisiyor = False

    def kayit_baslat(self, yol: str):
        self._kayit_istegi = yol

    def kayit_durdur(self):
        self._kayit_istegi = None

    def _kaydi_guncelle(self, kare, fps):
        """İstenen kayıt durumu ile mevcut durum farklıysa dosyayı aç/kapat, kareyi yaz."""
        if self._kayit_istegi != self._kayit_acik:
            if self._yazici is not None:
                self._yazici.release()
                self._yazici = None
            if self._kayit_istegi:
                y, g = kare.shape[:2]
                self._yazici = cv2.VideoWriter(self._kayit_istegi, cv2.VideoWriter_fourcc(*"mp4v"),
                                               fps, (g, y))
            self._kayit_acik = self._kayit_istegi
        if self._yazici is not None:
            self._yazici.write(kare)

    def _dosya_mi(self) -> bool:
        """Kaynak bir video DOSYASI mı? (kamera numarası veya ağ akışı değil)"""
        k = self._kaynak
        return isinstance(k, str) and not k.lower().startswith(("rtsp://", "udp://", "http://", "https://"))

    def run(self):
        self._calisiyor = True

        if isinstance(self._kaynak, int) and sys.platform == "win32":
            yakala = cv2.VideoCapture(self._kaynak, cv2.CAP_DSHOW)
        else:
            yakala = cv2.VideoCapture(self._kaynak)

        if not yakala.isOpened():
            self.hata.emit(f"Kamera açılamadı: {self._kaynak}")
            return

        bekleme = 0.0
        fps = yakala.get(cv2.CAP_PROP_FPS) or 0
        if not 1 <= fps <= 120:
            fps = 20.0
        if self._dosya_mi():
            bekleme = 1.0 / fps

        while self._calisiyor:
            basarili, kare = yakala.read()
            if not basarili:
                if self._dosya_mi():
                    yakala.set(cv2.CAP_PROP_POS_FRAMES, 0)
                else:
                    time.sleep(0.05)
                continue
            if bekleme:
                time.sleep(bekleme)
            self._kaydi_guncelle(kare, fps)
            rgb = cv2.cvtColor(kare, cv2.COLOR_BGR2RGB)
            y, g, kanal = rgb.shape
            resim = QImage(rgb.data, g, y, kanal * g, QImage.Format.Format_RGB888).copy()
            self.kare_geldi.emit(resim)
        yakala.release()
        if self._yazici is not None:
            self._yazici.release()


class KameraPaneli(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self._isci = None

        duzen = QVBoxLayout(self)
        duzen.setContentsMargins(0, 0, 0, 0)

        self.ekran = QLabel()
        self.ekran.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.ekran.setMinimumSize(224, 126)
        self.ekran.setStyleSheet("background:#000; color:#9b9ba3;")
        duzen.addWidget(self.ekran, 1)

        satir = QHBoxLayout()
        self.btn = QPushButton("Kamerayı Başlat")
        self.btn.clicked.connect(self._ac_kapa)
        satir.addWidget(self.btn)
        self.lbl_kayit = QLabel("")
        self.lbl_kayit.setStyleSheet("color:#f85149; font-weight:bold;")
        satir.addWidget(self.lbl_kayit)
        satir.addStretch()
        duzen.addLayout(satir)

        if cv2 is None:
            self._akis_yok("OpenCV yüklü değil — pip install opencv-python")
            self.btn.setEnabled(False)
        else:
            self._akis_yok("Kamera kapalı")

    @property
    def calisiyor(self) -> bool:
        return self._isci is not None

    def _akis_yok(self, detay: str):
        """Ekibin arayüzündeki gibi: görüntü yokken boş siyah ekran yerine açık bir
        uyarı. Operatör "kamera mı bozuk, yayın mı gelmiyor?" diye düşünmesin."""
        self.ekran.clear()
        self.ekran.setText(
            "<div style='font-size:48pt; font-weight:bold; color:#ebcb8b'>!</div>"
            "<div style='font-size:14pt; color:#e6e6e6'>Video akışı yok</div>"
            f"<div style='font-size:10pt; color:#9aa3b0'>{detay}</div>")

    def kayit_baslat(self, klasor: str):
        """Kamera açıksa videoyu klasöre kaydetmeye başla. Dosya yolunu döndürür."""
        if self._isci is None:
            return None
        import os
        from datetime import datetime
        os.makedirs(klasor, exist_ok=True)
        yol = os.path.join(klasor, datetime.now().strftime("video_%Y%m%d_%H%M%S.mp4"))
        self._isci.kayit_baslat(yol)
        self.lbl_kayit.setText("● KAYIT")
        return yol

    def kayit_durdur(self):
        if self._isci is not None:
            self._isci.kayit_durdur()
        self.lbl_kayit.setText("")

    def _ac_kapa(self):
        if self._isci is None:
            self._isci = KameraWorker(config.KAMERA_KAYNAGI)
            self._isci.kare_geldi.connect(self._kare_goster)
            self._isci.hata.connect(self._hata_goster)
            self._isci.start()
            self.btn.setText("Kamerayı Durdur")
        else:
            self.durdur()

    def _kare_goster(self, resim: QImage):
        self.ekran.setPixmap(QPixmap.fromImage(resim).scaled(
            self.ekran.size(), Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation))

    def _hata_goster(self, metin: str):
        self.durdur()
        self._akis_yok(metin)

    def durdur(self):
        if self._isci is not None:
            self._isci.durdur()
            self._isci.wait(2000)
            self._isci = None
            self._akis_yok("Kamera kapalı")
        self.btn.setText("Kamerayı Başlat")
        self.lbl_kayit.setText("")
