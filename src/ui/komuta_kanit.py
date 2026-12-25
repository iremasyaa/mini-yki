import os
import time
from datetime import datetime

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QBrush, QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

import config
from core.kanit import kareyi_ekle
from ui.kamera_paneli import KameraWorker
from ui.komuta_parcalari import renk


class KanitliKameraWorker(KameraWorker):
    """KameraWorker + kanıt tamponu. Sınıf düzeyindeki iki değeri Komuta penceresi koyar."""
    tampon = None
    kanit_acik = True
    kilit_durumu = None
    musabaka = None

    def _kaydi_guncelle(self, kare, fps):
        super()._kaydi_guncelle(kare, fps)
        unix = time.time()
        musabaka = type(self).musabaka
        if musabaka is not None:
            try:
                musabaka.kare_ver(kare, unix)
            except Exception:
                pass
        tampon = type(self).tampon
        if tampon is None:
            return
        try:
            if not type(self).kanit_acik:
                tampon.kare_geldi(unix)
                return
            durum = type(self).kilit_durumu
            kareyi_ekle(tampon, kare, unix, durum() if durum is not None else None)
        except Exception:
            pass


DURUM_YAZISI = {"bekliyor": "bekliyor", "yaziliyor": "yazılıyor…", "yazildi": "✔ yazıldı",
                "goruntu_yok": "✘ görüntü yok", "hata": "✘ hata"}


def klip_durumu(k) -> tuple:
    """(yazı, seviye) — tablo ve kayıt için."""
    if k.durum == "yazildi":
        return (f"✔ {k.aciklama}" if k.aciklama else "✔ yazıldı"), "iyi"
    if k.durum in ("goruntu_yok", "hata"):
        return f"✘ {k.aciklama}", "kotu"
    return DURUM_YAZISI.get(k.durum, k.durum), "orta"


class KanitPenceresi(QDialog):
    """Müsabaka videosu + kanıt klipleri. 'yukle' Komuta'nın müsabaka videosunu FTP'ye yükleme
    fonksiyonu. Kanıt klipleri iç inceleme içindir, FTP'ye gitmez."""

    def __init__(self, isler, yukle, gece: bool = True, parent=None, musabaka=None):
        super().__init__(parent)
        self.setWindowTitle("Müsabaka videosu ve kanıt klipleri")
        self.resize(900, 400)
        self._isler, self._yukle, self._gece, self._musabaka = isler, yukle, gece, musabaka
        self._anahtar = None
        d = QVBoxLayout(self)
        self.lbl_bilgi = QLabel()
        self.lbl_bilgi.setWordWrap(True)
        d.addWidget(self.lbl_bilgi)
        self.tablo = QTableWidget(0, 6)
        self.tablo.setHorizontalHeaderLabels(["#", "Saat", "Hedef", "Kilit", "Klip", "Dosya"])
        self.tablo.verticalHeader().setVisible(False)
        self.tablo.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tablo.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tablo.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        baslik = self.tablo.horizontalHeader()
        for i in range(5):
            baslik.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        baslik.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        d.addWidget(self.tablo, 1)
        satir = QHBoxLayout()
        self.btn_yukle = QPushButton("Videoyu FTP'ye Yükle")
        self.btn_yukle.setToolTip("Müsabaka videosunu FTP'ye (yeniden) yükler. FTP bilgileri: parametreler.ini → [ftp]")
        self.btn_yukle.clicked.connect(lambda: self._yukle())
        satir.addWidget(self.btn_yukle)
        btn_klasor = QPushButton("Klasörü Aç")
        btn_klasor.clicked.connect(self._klasoru_ac)
        satir.addWidget(btn_klasor)
        satir.addStretch()
        btn_kapat = QPushButton("Kapat")
        btn_kapat.clicked.connect(self.accept)
        satir.addWidget(btn_kapat)
        d.addLayout(satir)
        self._zamanlayici = QTimer(self)
        self._zamanlayici.timeout.connect(self.yenile)
        self._zamanlayici.start(1000)
        self.yenile()

    def _kayitlar(self) -> list:
        return list(reversed(self._isler.kayitlar))

    def yenile(self):
        m = self._musabaka
        if m is None or not m.yol:
            video = "Müsabaka videosu: yok (ARM'da başlar)"
        elif m.kaydediyor:
            video = f"Müsabaka videosu: kaydediliyor → {os.path.abspath(m.yol)}"
        else:
            video = f"Müsabaka videosu: {os.path.abspath(m.yol)}"
        if getattr(config, "FTP_ACIK", False):
            ftp = f"FTP: {config.FTP_SUNUCU}:{config.FTP_PORT}{config.FTP_KLASOR}"
            if m is not None and m.ftp:
                ftp += " · " + {"yukleniyor": "yükleniyor…"}.get(m.ftp, m.ftp.replace("yuklendi", "✔ yüklendi"))
        else:
            ftp = "FTP kapalı: videoyu elle yükleyip 'FTP ✔'"
        self.lbl_bilgi.setText(f"{video}\n{ftp}\nKanıt klipleri iç inceleme içindir, FTP'ye gitmez")
        kayitlar = self._kayitlar()
        anahtar = [(k.no, k.durum, k.aciklama, k.kabul) for k in kayitlar]
        if anahtar == self._anahtar:
            return
        self._anahtar = anahtar
        self.tablo.setRowCount(len(kayitlar))
        for i, k in enumerate(kayitlar):
            klip, klip_sv = klip_durumu(k)
            hucreler = [(str(k.no), ""), (datetime.fromtimestamp(k.bit).strftime("%H:%M:%S"), ""),
                        (f"T{k.hedef}" if k.hedef is not None else "?", ""), (f"{k.bit - k.bas:.1f} sn", ""),
                        (klip, klip_sv), (os.path.basename(k.yol), "")]
            for s, (metin, seviye) in enumerate(hucreler):
                oge = QTableWidgetItem(metin)
                if seviye:
                    oge.setForeground(QBrush(renk(self._gece, seviye)))
                if s == 5:
                    oge.setToolTip(os.path.abspath(k.yol) if k.yol else "")
                self.tablo.setItem(i, s, oge)

    def _klasoru_ac(self):
        m = self._musabaka
        klasor = os.path.abspath(os.path.dirname(m.yol) if m is not None and m.yol
                                 else getattr(config, "MUSABAKA_VIDEO_KLASORU", "kayitlar/musabaka"))
        os.makedirs(klasor, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(klasor))
