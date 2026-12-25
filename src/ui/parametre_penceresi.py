import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from core.mavlink_kopru import _ayni_deger
from ui.komuta_parcalari import renk

ISLEM_EN_UZUN_SN = 150.0


def deger_yazisi(deger: float) -> str:
    if float(deger).is_integer() and abs(deger) < 1e15:
        return str(int(deger))
    return f"{deger:.7g}"


def deger_oku(metin: str):
    """'0,5' ya da '0.5' -> 0.5; sayı değilse None."""
    metin = metin.strip().replace(",", ".")
    try:
        deger = float(metin)
    except ValueError:
        return None
    if deger != deger or deger in (float("inf"), float("-inf")):
        return None
    return deger


class ParametrePenceresi(QDialog):
    SUTUN_AD, SUTUN_DEGER = 0, 1

    def __init__(self, mav, telemetri_al, kayit_ekle, ana=None):
        super().__init__(ana)
        self.mav = mav
        self._ana = ana
        self._telemetri_al = telemetri_al
        self._kayit_ekle = kayit_ekle
        self._uctaki: dict = {}
        self._islem = None
        self._islem_zamani = 0.0
        self._yazilan: dict = {}
        self._doldururken = False
        self.setWindowTitle("Parametreler")
        self.resize(520, 640)

        duzen = QVBoxLayout(self)
        ust = QHBoxLayout()
        self.ara = QLineEdit()
        self.ara.setPlaceholderText("Ara (ör. FS_, RTL, ARSPD)")
        self.ara.setClearButtonEnabled(True)
        self.ara.textChanged.connect(self._suz)
        ust.addWidget(self.ara, 1)
        self.btn_oku = QPushButton("Uçaktan Oku")
        self.btn_oku.clicked.connect(self._oku)
        ust.addWidget(self.btn_oku)
        duzen.addLayout(ust)

        self.tablo = QTableWidget(0, 2)
        self.tablo.setHorizontalHeaderLabels(["Parametre", "Değer"])
        self.tablo.verticalHeader().setVisible(False)
        self.tablo.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tablo.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tablo.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked
                                   | QAbstractItemView.EditTrigger.EditKeyPressed
                                   | QAbstractItemView.EditTrigger.AnyKeyPressed)
        self.tablo.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tablo.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tablo.itemChanged.connect(self._degisti)
        duzen.addWidget(self.tablo, 1)

        self.lbl_durum = QLabel("")
        self.lbl_durum.setWordWrap(True)
        duzen.addWidget(self.lbl_durum)
        alt = QHBoxLayout()
        self.btn_geri = QPushButton("Değişiklikleri Geri Al")
        self.btn_geri.clicked.connect(self._geri_al)
        alt.addWidget(self.btn_geri)
        alt.addStretch(1)
        self.btn_yaz = QPushButton("Uçağa Yaz")
        self.btn_yaz.setObjectName("onayButonu")
        self.btn_yaz.clicked.connect(self._yaz)
        alt.addWidget(self.btn_yaz)
        duzen.addLayout(alt)

        mav.tum_parametreler_geldi.connect(self._okundu)
        mav.toplu_yazma_bitti.connect(self._yazildi)
        self._bekci = QTimer(self)
        self._bekci.timeout.connect(self._takilma_denetle)
        self._bekci.start(1000)
        self._dugmeleri_ayarla()

    def _takilma_denetle(self):
        if self._islem is not None and time.monotonic() - self._islem_zamani > ISLEM_EN_UZUN_SN:
            self.lbl_durum.setText("Uçaktan cevap gelmedi (bağlantı koptu mu?). Yeniden deneyin.")
            self._islem_bitir()

    def _degisik_renk(self) -> QColor:
        gece = True
        if self._ana is not None and hasattr(self._ana, "_gece_mi"):
            gece = bool(self._ana._gece_mi())
        return renk(gece, "orta")

    def degisenler(self) -> dict:
        """{ad: yeni değer} — uçaktakinden farklı girilen değerler."""
        sonuc = {}
        for sira in range(self.tablo.rowCount()):
            ad = self.tablo.item(sira, self.SUTUN_AD).text()
            deger = deger_oku(self.tablo.item(sira, self.SUTUN_DEGER).text())
            if deger is not None and ad in self._uctaki and not _ayni_deger(deger, self._uctaki[ad]):
                sonuc[ad] = deger
        return sonuc

    def _dugmeleri_ayarla(self):
        sayi = len(self.degisenler())
        bos = self._islem is None
        self.btn_oku.setEnabled(bos)
        self.btn_yaz.setEnabled(bos and sayi > 0)
        self.btn_geri.setEnabled(bos and sayi > 0)
        self.btn_yaz.setText(f"Uçağa Yaz ({sayi})" if sayi else "Uçağa Yaz")
        self.tablo.setEnabled(bos)

    def _islem_baslat(self, ad: str, yazma: bool) -> bool:
        ana = self._ana
        if ana is not None and hasattr(ana, "_param_hazir_mi"):
            if not ana._param_hazir_mi(yazma=yazma):
                return False
            ana._param_islem, ana._param_islem_zamani = "duzenleyici", time.monotonic()
        self._islem = ad
        self._islem_zamani = time.monotonic()
        self._dugmeleri_ayarla()
        return True

    def _islem_bitir(self):
        self._islem = None
        ana = self._ana
        if ana is not None and getattr(ana, "_param_islem", None) == "duzenleyici":
            ana._param_islem = None
        self._dugmeleri_ayarla()

    def showEvent(self, olay):
        super().showEvent(olay)
        if not self._uctaki and self._islem is None:
            self._oku()

    def _oku(self):
        if self.degisenler():
            cevap = QMessageBox.question(self, "Parametreler",
                                         "Yazılmamış değişiklikler var. Uçaktan yeniden okunursa kaybolacak. Devam?")
            if cevap != QMessageBox.StandardButton.Yes:
                return
        if not self._islem_baslat("oku", yazma=False):
            return
        self.lbl_durum.setText("Uçağın parametreleri okunuyor…")
        self.mav.tum_parametreleri_iste()

    def _okundu(self, degerler: dict, aciklama: str):
        if self._islem != "oku":
            return
        self._islem_bitir()
        if not degerler:
            self.lbl_durum.setText(f"Okunamadı: {aciklama}")
            return
        self._uctaki = dict(degerler)
        self._doldur()
        self.lbl_durum.setText(f"{len(degerler)} parametre. Değeri çift tıklayıp değiştirin, sonra Uçağa Yaz.")

    def _doldur(self):
        self._doldururken = True
        self.tablo.setRowCount(0)
        self.tablo.setRowCount(len(self._uctaki))
        for sira, ad in enumerate(sorted(self._uctaki)):
            oge_ad = QTableWidgetItem(ad)
            oge_ad.setFlags(oge_ad.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.tablo.setItem(sira, self.SUTUN_AD, oge_ad)
            self.tablo.setItem(sira, self.SUTUN_DEGER, QTableWidgetItem(deger_yazisi(self._uctaki[ad])))
        self._doldururken = False
        self._suz(self.ara.text())
        self._dugmeleri_ayarla()

    def _suz(self, metin: str):
        aranan = metin.strip().upper()
        for sira in range(self.tablo.rowCount()):
            ad = self.tablo.item(sira, self.SUTUN_AD).text()
            self.tablo.setRowHidden(sira, bool(aranan) and aranan not in ad)

    def _degisti(self, oge):
        if self._doldururken or oge.column() != self.SUTUN_DEGER:
            return
        ad = self.tablo.item(oge.row(), self.SUTUN_AD).text()
        uctaki = self._uctaki.get(ad)
        deger = deger_oku(oge.text())
        self._doldururken = True
        if deger is None:
            oge.setText(deger_yazisi(uctaki) if uctaki is not None else "")
            self.lbl_durum.setText(f"{ad}: sayı girin (ondalık için virgül ya da nokta)")
            deger = uctaki
        degisti = uctaki is not None and deger is not None and not _ayni_deger(deger, uctaki)
        font = QFont(oge.font())
        font.setBold(degisti)
        oge.setFont(font)
        if degisti:
            oge.setForeground(self._degisik_renk())
        else:
            oge.setData(Qt.ItemDataRole.ForegroundRole, None)
        oge.setToolTip(f"Uçaktaki: {deger_yazisi(uctaki)}" if degisti and uctaki is not None else "")
        self._doldururken = False
        self._dugmeleri_ayarla()

    def _geri_al(self):
        self._doldur()
        self.lbl_durum.setText("Değişiklikler geri alındı.")

    def _yaz(self):
        degisen = self.degisenler()
        if not degisen:
            return
        satirlar = "\n".join(f"{ad}: {deger_yazisi(self._uctaki[ad])} → {deger_yazisi(d)}"
                             for ad, d in list(degisen.items())[:15])
        if len(degisen) > 15:
            satirlar += f"\n… ve {len(degisen) - 15} parametre daha"
        cevap = QMessageBox.question(self, "Parametreler", f"{len(degisen)} parametre uçağa yazılsın mı?\n\n{satirlar}")
        if cevap != QMessageBox.StandardButton.Yes:
            return
        if not self._islem_baslat("yaz", yazma=True):
            return
        self._yazilan = dict(degisen)
        self.lbl_durum.setText(f"{len(degisen)} parametre yazılıyor…")
        self.mav.parametreleri_yaz(degisen)

    def _yazildi(self, adet: int, hatalar: list):
        if self._islem != "yaz":
            return
        self._islem_bitir()
        hatali = {ad for ad, _sebep in hatalar}
        for ad, deger in self._yazilan.items():
            if ad not in hatali:
                self._uctaki[ad] = deger
        ozet = ", ".join(f"{ad} ({sebep})" for ad, sebep in hatalar[:5])
        if hatalar:
            self.lbl_durum.setText(f"{adet} yazıldı, {len(hatalar)} yazılamadı: {ozet}")
            self._kayit_ekle("hata", f"Parametre: {adet} yazıldı, {len(hatalar)} yazılamadı ({ozet})")
        else:
            self.lbl_durum.setText(f"{adet} parametre uçağa yazıldı ve uçak kaydetti.")
            self._kayit_ekle("basari", "Parametre yazıldı: " + ", ".join(
                f"{ad} = {deger_yazisi(d)}" for ad, d in list(self._yazilan.items())[:8]))
        bekleyen = {ad: d for ad, d in self._yazilan.items() if ad in hatali}
        self._doldur()
        if bekleyen:
            self._doldururken = True
            for sira in range(self.tablo.rowCount()):
                ad = self.tablo.item(sira, self.SUTUN_AD).text()
                if ad in bekleyen:
                    self.tablo.item(sira, self.SUTUN_DEGER).setText(deger_yazisi(bekleyen[ad]))
            self._doldururken = False
            for sira in range(self.tablo.rowCount()):
                if self.tablo.item(sira, self.SUTUN_AD).text() in bekleyen:
                    self._degisti(self.tablo.item(sira, self.SUTUN_DEGER))
        self._yazilan = {}
        self._dugmeleri_ayarla()

    def closeEvent(self, olay):
        if self.degisenler() and self._islem is None:
            cevap = QMessageBox.question(self, "Parametreler", "Yazılmamış değişiklikler var. Pencere kapansın mı?")
            if cevap != QMessageBox.StandardButton.Yes:
                olay.ignore()
                return
        super().closeEvent(olay)
