import os
import time
from datetime import datetime

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
                               QProgressBar, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

LOG_KLASORU = os.path.join("kayitlar", "ucak_loglari")


def boyut_yazisi(bayt: int) -> str:
    if bayt >= 1024 * 1024:
        return f"{bayt / (1024 * 1024):.1f} MB".replace(".", ",")
    return f"{max(0, bayt) / 1024:.0f} KB"


def tarih_yazisi(unix: int) -> str:
    if unix <= 0:
        return "—"
    return datetime.fromtimestamp(unix).strftime("%d.%m.%Y %H:%M")


def dosya_adi(numara: int, unix: int) -> str:
    zaman = datetime.fromtimestamp(unix) if unix > 0 else datetime.now()
    return f"log_{numara:03d}_{zaman:%Y%m%d_%H%M}.bin"


class LogPenceresi(QDialog):
    def __init__(self, mav, telemetri_al, kayit_ekle, parent=None):
        super().__init__(parent)
        self.mav = mav
        self._telemetri_al = telemetri_al
        self._kayit_ekle = kayit_ekle
        self._kayitlar: list = []
        self._indirilen = None
        self.setWindowTitle("Uçak Logları")
        self.resize(560, 420)

        duzen = QVBoxLayout(self)
        self.tablo = QTableWidget(0, 3)
        self.tablo.setHorizontalHeaderLabels(["No", "Tarih", "Boyut"])
        self.tablo.verticalHeader().setVisible(False)
        self.tablo.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tablo.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tablo.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tablo.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tablo.itemSelectionChanged.connect(self._dugmeleri_ayarla)
        self.tablo.cellDoubleClicked.connect(lambda _s, _k: self._indir())
        duzen.addWidget(self.tablo, 1)

        self.ilerleme = QProgressBar()
        self.ilerleme.setRange(0, 1000)
        self.ilerleme.setTextVisible(True)
        self.ilerleme.setVisible(False)
        duzen.addWidget(self.ilerleme)
        self.lbl_durum = QLabel("")
        self.lbl_durum.setWordWrap(True)
        duzen.addWidget(self.lbl_durum)

        satir = QHBoxLayout()
        self.btn_liste = QPushButton("Listeyi Al")
        self.btn_liste.clicked.connect(self._listeyi_iste)
        satir.addWidget(self.btn_liste)
        self.btn_indir = QPushButton("İndir")
        self.btn_indir.clicked.connect(self._indir)
        satir.addWidget(self.btn_indir)
        self.btn_iptal = QPushButton("İptal")
        self.btn_iptal.clicked.connect(self._iptal)
        satir.addWidget(self.btn_iptal)
        satir.addStretch(1)
        self.btn_klasor = QPushButton("Klasörü Aç")
        self.btn_klasor.clicked.connect(self._klasoru_ac)
        satir.addWidget(self.btn_klasor)
        duzen.addLayout(satir)

        mav.log_listesi_geldi.connect(self._liste_geldi)
        mav.log_ilerleme.connect(self._ilerleme)
        mav.log_indirildi.connect(self._indirildi)
        self._liste_bekleniyor = False
        self._dugmeleri_ayarla()

    def _ucusta_mi(self) -> bool:
        try:
            return bool(self._telemetri_al().arm)
        except Exception:
            return False

    def _dugmeleri_ayarla(self):
        indiriyor = self._indirilen is not None
        self.btn_liste.setEnabled(not indiriyor and not self._liste_bekleniyor)
        self.btn_indir.setEnabled(not indiriyor and bool(self.tablo.selectionModel().selectedRows()))
        self.btn_iptal.setEnabled(indiriyor)
        self.ilerleme.setVisible(indiriyor)

    def showEvent(self, olay):
        super().showEvent(olay)
        if not self._kayitlar and not self._liste_bekleniyor and self._indirilen is None:
            self._listeyi_iste()

    def _listeyi_iste(self):
        if self._ucusta_mi():
            self.lbl_durum.setText("Uçak ARM'da: loglar uçak yerdeyken (DISARM) alınır.")
            return
        self._liste_bekleniyor = True
        self.lbl_durum.setText("Log listesi isteniyor…")
        self._dugmeleri_ayarla()
        self.mav.log_listesi_iste()

    def _liste_geldi(self, kayitlar: list, aciklama: str):
        self._liste_bekleniyor = False
        self._kayitlar = list(kayitlar)
        self.tablo.setRowCount(0)
        for numara, unix, bayt in reversed(self._kayitlar):
            sira = self.tablo.rowCount()
            self.tablo.insertRow(sira)
            for sutun, metin in enumerate((str(numara), tarih_yazisi(unix), boyut_yazisi(bayt))):
                oge = QTableWidgetItem(metin)
                oge.setData(Qt.ItemDataRole.UserRole, numara)
                if sutun != 1:
                    oge.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.tablo.setItem(sira, sutun, oge)
        if self.tablo.rowCount():
            self.tablo.selectRow(0)
        if aciklama:
            self.lbl_durum.setText(aciklama)
        else:
            self.lbl_durum.setText(f"{len(self._kayitlar)} log. En yenisi en üstte; çift tıkla ya da İndir.")
        self._dugmeleri_ayarla()

    def _secili(self):
        satirlar = self.tablo.selectionModel().selectedRows()
        if not satirlar:
            return None
        numara = self.tablo.item(satirlar[0].row(), 0).data(Qt.ItemDataRole.UserRole)
        return next((k for k in self._kayitlar if k[0] == numara), None)

    def _indir(self):
        kayit = self._secili()
        if kayit is None or self._indirilen is not None:
            return
        if self._ucusta_mi():
            QMessageBox.warning(self, "Uçak Logları", "Uçak ARM'da. Log indirme telsizi kaplar; uçak yerdeyken indirin.")
            return
        numara, unix, bayt = kayit
        yol = os.path.join(LOG_KLASORU, dosya_adi(numara, unix))
        self._indirilen = (numara, time.monotonic())
        self.ilerleme.setValue(0)
        self.ilerleme.setFormat(f"Log {numara}: %p%")
        self.lbl_durum.setText(f"Log {numara} indiriliyor ({boyut_yazisi(bayt)})…")
        self._dugmeleri_ayarla()
        self.mav.log_indir(numara, bayt, yol)

    def _ilerleme(self, numara: int, gelen: int, toplam: int):
        if self._indirilen is None or numara != self._indirilen[0] or toplam <= 0:
            return
        self.ilerleme.setValue(int(1000 * gelen / toplam))
        gecen = time.monotonic() - self._indirilen[1]
        hiz = gelen / gecen if gecen > 0.5 else 0.0
        kalan = ""
        if hiz > 0 and gelen < toplam:
            kalan_sn = (toplam - gelen) / hiz
            kalan = f" · kalan ~{kalan_sn / 60:.0f} dk" if kalan_sn >= 90 else f" · kalan ~{kalan_sn:.0f} sn"
        hiz_yazisi = f" · {hiz / 1024:.1f} KB/sn".replace(".", ",") if hiz > 0 else ""
        self.lbl_durum.setText(f"Log {numara}: {boyut_yazisi(gelen)} / {boyut_yazisi(toplam)}{hiz_yazisi}{kalan}")

    def _indirildi(self, numara: int, yol: str, hata: str):
        if self._indirilen is None or numara != self._indirilen[0]:
            return
        self._indirilen = None
        if hata:
            self.lbl_durum.setText(f"Log {numara} indirilemedi: {hata}")
        else:
            self.ilerleme.setValue(1000)
            self.lbl_durum.setText(f"Log {numara} indirildi: {os.path.abspath(yol)}")
        self._dugmeleri_ayarla()

    def _iptal(self):
        if self._indirilen is None:
            return
        self.mav.log_iptal()
        numara = self._indirilen[0]
        self._indirilen = None
        self.lbl_durum.setText(f"Log {numara} indirmesi iptal edildi")
        self._dugmeleri_ayarla()

    def _klasoru_ac(self):
        os.makedirs(LOG_KLASORU, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.abspath(LOG_KLASORU)))

    def closeEvent(self, olay):
        if self._indirilen is not None:
            cevap = QMessageBox.question(self, "Uçak Logları", "Log indiriliyor. İptal edilsin mi?")
            if cevap != QMessageBox.StandardButton.Yes:
                olay.ignore()
                return
            self._iptal()
        super().closeEvent(olay)
