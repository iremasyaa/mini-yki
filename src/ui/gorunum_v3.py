import colorsys
import math
import re
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ui.temalar import TEMALAR

VARSAYILAN_TON = -1

RENK_GUNDUZ = {"iyi": "#006b1a", "orta": "#8a5300", "kotu": "#c00000", "soluk": "#3d444d"}
KAYIT_RENKLERI_GUNDUZ = {"bilgi": "#000000", "basari": "#006b1a", "uyari": "#8a5300", "hata": "#c00000"}

HARITA_CIZGI_CARPANI = {True: 1.0, False: 1.75}
HUD_CIZGI_CARPANI = {True: 1.0, False: 1.5}
HUD_SAYDAMLIK = {True: 0.85, False: 1.0}

_SIMGE = (Path(__file__).resolve().parent / "simgeler").as_posix()

GUNES_QSS = """
QWidget            { background: #ffffff; color: #000000; font-size: 11pt; font-weight: 600; }
QGroupBox          { border: 2px solid #57606a; border-radius: 6px; margin-top: 16px; padding: 6px; }
QGroupBox::title   { subcontrol-origin: margin; left: 8px; padding: 0 4px; color: #0a3fb8; font-weight: bold; }
QPushButton        { background: #f2f4f7; border: 2px solid #1f2328; border-radius: 5px; padding: 6px 10px; }
QPushButton:hover  { background: #dde6f3; }
QPushButton:pressed{ background: #c3d1e6; }
QPushButton:disabled { color: #57606a; background: #f6f8fa; border-color: #afb8c1; }
QPushButton#tehlikeButonu { background: #ffd9d6; border-color: #c00000; }
QPushButton#tehlikeButonu:hover { background: #ffc2bd; }
QPushButton#tehlikeButonu:disabled { background: #f6f8fa; border-color: #afb8c1; }
QPushButton#onayButonu { background: #d3f5dc; border-color: #006b1a; }
QPushButton#onayButonu:hover { background: #b9eec7; }
QPushButton#onayButonu:disabled { background: #f6f8fa; border-color: #afb8c1; }
QPushButton#acilButonu { background: #d00000; border: 3px solid #5c0000; color: white;
                         font-weight: bold; font-size: 12pt; }
QPushButton#acilButonu:hover { background: #e60000; }
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {
    background: #ffffff; border: 2px solid #1f2328; border-radius: 4px; padding: 3px; }
QPlainTextEdit     { background: #ffffff; border: 2px solid #57606a; font-family: Consolas, monospace; }
QLabel#degerEtiketi{ font-family: Consolas, monospace; font-size: 12pt; font-weight: bold; color: #000000; }
QLabel#baslikEtiketi { color: #32383f; }
QLabel#bolumBasligi { color: #32383f; }
QWidget#komutaSeridi QPushButton { padding: 4px 5px; }
QLabel[durum="iyi"]  { color: #006b1a; font-weight: bold; }
QLabel#degerEtiketi[durum="iyi"] { color: #006b1a; font-weight: bold; }
QLabel[durum="orta"] { color: #8a5300; font-weight: bold; }
QLabel#degerEtiketi[durum="orta"] { color: #8a5300; font-weight: bold; }
QLabel[durum="kotu"] { color: #c00000; font-weight: bold; }
QLabel#degerEtiketi[durum="kotu"] { color: #c00000; font-weight: bold; }
QSplitter::handle  { background: #afb8c1; }
QScrollBar:vertical   { background: #e6e8eb; width: 16px; margin: 0; border: none; }
QScrollBar:horizontal { background: #e6e8eb; height: 16px; margin: 0; border: none; }
QScrollBar::handle    { background: #57606a; border-radius: 6px; min-height: 32px; min-width: 32px; }
QScrollBar::handle:hover { background: #32383f; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QTabWidget::pane      { border: 2px solid #57606a; border-radius: 4px; top: -2px; }
QTabBar::tab          { background: #e6e8eb; color: #32383f; border: 2px solid #8c959f; border-bottom: none;
                        padding: 5px 3px; border-top-left-radius: 4px; border-top-right-radius: 4px; }
QTabBar::tab:selected { background: #ffffff; color: #0a3fb8; border-color: #57606a; font-weight: bold; }
QCheckBox::indicator  { width: 18px; height: 18px; border: 2px solid #1f2328; border-radius: 3px;
                        background: #ffffff; }
QCheckBox::indicator:checked { background: #0a3fb8; border-color: #0a3fb8; image: url("@SIMGE@/tik_acik.svg"); }
QHeaderView::section  { background: #e6e8eb; color: #000000; border: 1px solid #8c959f; padding: 3px 5px;
                        font-weight: bold; }
QTableView            { gridline-color: #8c959f; }
QToolTip              { background: #ffffff; color: #000000; border: 2px solid #1f2328; padding: 3px; }
"""
GUNES = GUNES_QSS.replace("@SIMGE@", _SIMGE)

_DOYGUN_SINIR = 0.30
_BOYA_DOYGUNLUK = {True: 0.34, False: 0.50}
_GUNDUZ_AYDINLIK = 0.94
_RENK = re.compile(r"#([0-9a-fA-F]{6})\b")


def _hls(hex6: str):
    r, g, b = (int(hex6[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return colorsys.rgb_to_hls(r, g, b)


def renk_tonla(hex_renk: str, ton: int, gece: bool) -> str:
    """'#rrggbb' bir tema rengini 'ton' (0–359 derece) rengine boya. Zemin / çerçeve değilse aynen döner."""
    if ton is None or ton < 0:
        return hex_renk
    h, aydinlik, doygunluk = _hls(hex_renk.lstrip("#"))
    if doygunluk > _DOYGUN_SINIR:
        return hex_renk
    if (gece and aydinlik > 0.45) or (not gece and aydinlik < 0.55):
        return hex_renk
    if not gece:
        aydinlik *= _GUNDUZ_AYDINLIK
    r, g, b = colorsys.hls_to_rgb((ton % 360) / 360.0, aydinlik, _BOYA_DOYGUNLUK[gece])
    return "#{:02x}{:02x}{:02x}".format(*(round(v * 255) for v in (r, g, b)))


def tema_qss(gece: bool, ton: int = VARSAYILAN_TON) -> str:
    """Uygulamanın stil sayfası: gece (koyu) ya da gündüz (gün ışığı) teması, istenirse arka plan rengiyle."""
    temel = TEMALAR["koyu"] if gece else GUNES
    if ton is None or ton < 0:
        return temel
    return _RENK.sub(lambda m: renk_tonla(m.group(0), ton, gece), temel)


def zemin_rengi(gece: bool, ton: int = VARSAYILAN_TON) -> str:
    """Pencere zemininin rengi (önizleme ve testler için)."""
    return renk_tonla("#1e2228" if gece else "#ffffff", ton, gece)


def karsitlik(a: str, b: str) -> float:
    """İki rengin WCAG karşıtlık oranı (1–21). Yazı / zemin için 4,5 ve üstü okunur sayılır."""
    def parlaklik(h):
        kanallar = []
        for i in (1, 3, 5):
            c = int(h[i:i + 2], 16) / 255.0
            kanallar.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
        return 0.2126 * kanallar[0] + 0.7152 * kanallar[1] + 0.0722 * kanallar[2]
    la, lb = sorted((parlaklik(a), parlaklik(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


class KalinRessam:
    """QPainter'ın yerine geçen ince bir vekil. Her çağrıyı asıl ressama (QPainter) iletir;
    yalnız setPen'de kalemin kalınlığını 'carpan' kadar büyütür, istenirse (kalin_yazi)
    setFont'ta yazıyı kalın yapar. Harita ve HUD'un eski dosyalardaki çizim fonksiyonları
    'p' diye gelen ressama çizdiği için onlara bu vekil verilince çizgileri kalın çıkar.
    Sadece kalınlık değişir: renkler, yazı boyutları ve şekiller aynen kalır."""

    def __init__(self, ressam, carpan: float, kalin_yazi: bool = False):
        self._ressam = ressam
        self._carpan = carpan
        self._kalin_yazi = kalin_yazi

    def __getattr__(self, ad):
        return getattr(self._ressam, ad)

    def setPen(self, kalem):
        if isinstance(kalem, QPen):
            kalem = QPen(kalem)
            kalem.setWidthF(max(kalem.widthF(), 1.0) * self._carpan)
        self._ressam.setPen(kalem)

    def setFont(self, yazi):
        if self._kalin_yazi and not yazi.bold():
            yazi = QFont(yazi)
            yazi.setBold(True)
        self._ressam.setFont(yazi)


def kalin_cizen(cizim_fonksiyonu):
    """(self, p, ...) imzalı bir çizim fonksiyonunun, p yerine self._ressam(p) ile çağrılan
    sürümü. Sınıfta: _rota_ciz = kalin_cizen(HaritaWidget._rota_ciz). self._ressam(p) gece
    modunda p'nin kendisini, gündüzde KalinRessam'ı döndürür."""
    def sarili(self, p, *args, **kwargs):
        return cizim_fonksiyonu(self, self._ressam(p), *args, **kwargs)
    sarili.__name__ = cizim_fonksiyonu.__name__
    sarili.__doc__ = cizim_fonksiyonu.__doc__
    return sarili


class GeceGunduzAnahtari(QAbstractButton):
    """Kaydırmalı anahtar. İşaretli = gece (topuz sağda, ay); işaretsiz = gündüz (solda, güneş).
    Tıklayınca ya da boşluk tuşuyla değişir; topuz 0,18 sn'de kayar."""

    GUNDUZ_ZEMIN, GECE_ZEMIN = QColor("#79c0ff"), QColor("#2d3561")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(54, 28)
        self.setToolTip("Tema: güneş = gün ışığı (beyaz zemin, kalın ve büyük yazı, kalın çizgi)\n"
                        "ay = koyu tema   ·   Ctrl+T")
        self._konum = 0.0
        self._kayma = QVariantAnimation(self)
        self._kayma.setDuration(180)
        self._kayma.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._kayma.valueChanged.connect(self._konum_ayarla)
        self.toggled.connect(self._kaydir)

    def sizeHint(self):
        return QSize(54, 28)

    def anlik_ayarla(self, gece: bool):
        """Animasyonsuz ve sinyalsiz (açılışta kayıtlı modu göstermek için)."""
        self.blockSignals(True)
        self.setChecked(gece)
        self.blockSignals(False)
        self._kayma.stop()
        self._konum_ayarla(1.0 if gece else 0.0)

    def _kaydir(self, gece: bool):
        self._kayma.stop()
        self._kayma.setStartValue(float(self._konum))
        self._kayma.setEndValue(1.0 if gece else 0.0)
        self._kayma.start()

    def _konum_ayarla(self, deger):
        self._konum = float(deger)
        self.update()

    def paintEvent(self, olay):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, t = self.width(), self.height(), self._konum
        a, b = self.GUNDUZ_ZEMIN, self.GECE_ZEMIN
        zemin = QColor.fromRgbF(a.redF() + (b.redF() - a.redF()) * t, a.greenF() + (b.greenF() - a.greenF()) * t,
                                a.blueF() + (b.blueF() - a.blueF()) * t)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(zemin))
        p.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
        d = h - 6
        x = 3 + t * (w - d - 6)
        p.setBrush(QBrush(QColor(0, 0, 0, 45)))
        p.drawEllipse(QRectF(x, 4, d, d))
        p.setBrush(QBrush(QColor("#ffffff")))
        p.drawEllipse(QRectF(x, 3, d, d))
        merkez = QPointF(x + d / 2, 3 + d / 2)
        if t < 0.5:
            p.setBrush(QBrush(QColor("#f5a623")))
            p.drawEllipse(merkez, d * 0.2, d * 0.2)
            p.setPen(QPen(QColor("#f5a623"), 1.6))
            for i in range(8):
                aci = i * math.pi / 4
                ic, dis = d * 0.29, d * 0.39
                p.drawLine(QPointF(merkez.x() + ic * math.cos(aci), merkez.y() + ic * math.sin(aci)),
                           QPointF(merkez.x() + dis * math.cos(aci), merkez.y() + dis * math.sin(aci)))
        else:
            p.setBrush(QBrush(QColor("#5b6b8c")))
            p.drawEllipse(merkez, d * 0.3, d * 0.3)
            p.setBrush(QBrush(QColor("#ffffff")))
            p.drawEllipse(QPointF(merkez.x() + d * 0.13, merkez.y() - d * 0.09), d * 0.26, d * 0.26)
        p.end()


class RenkSkalasi(QWidget):
    """Gökkuşağı skalası: tıkla ya da sürükle, arka plan o renge döner. degisti(ton) sürüklerken,
    secildi(ton) bırakınca gelir. ton: 0–359 derece; -1 = renk yok (temanın zemini, topuz görünmez)."""
    degisti = Signal(int)
    secildi = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ton = VARSAYILAN_TON
        self.setMinimumSize(200, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Arka plan rengini seç: tıkla ya da sürükle. 'Varsayılan' temanın kendi zeminine "
                        "döndürür (gündüz: beyaz).")

    def sizeHint(self):
        return QSize(240, 24)

    def ton_ayarla(self, ton: int):
        self.ton = int(ton)
        self.update()

    def _tondan(self, x: float) -> int:
        kenar = 9
        oran = (x - kenar) / max(self.width() - 2 * kenar, 1)
        return int(round(min(max(oran, 0.0), 1.0) * 359))

    def mousePressEvent(self, olay):
        if olay.button() == Qt.MouseButton.LeftButton:
            self.ton = self._tondan(olay.position().x())
            self.update()
            self.degisti.emit(self.ton)

    def mouseMoveEvent(self, olay):
        if olay.buttons() & Qt.MouseButton.LeftButton:
            yeni = self._tondan(olay.position().x())
            if yeni != self.ton:
                self.ton = yeni
                self.update()
                self.degisti.emit(self.ton)

    def mouseReleaseEvent(self, olay):
        if olay.button() == Qt.MouseButton.LeftButton:
            self.secildi.emit(self.ton)

    def paintEvent(self, olay):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        kenar, w, h = 9, self.width(), self.height()
        serit = QRectF(kenar, h / 2 - 6, w - 2 * kenar, 12)
        egim = QLinearGradient(serit.left(), 0, serit.right(), 0)
        for i in range(7):
            egim.setColorAt(i / 6, QColor.fromHsvF((i / 6) % 1.0, 0.6, 0.95))
        p.setPen(QPen(QColor(0, 0, 0, 60), 1))
        p.setBrush(QBrush(egim))
        p.drawRoundedRect(serit, 6, 6)
        if self.ton >= 0:
            x = kenar + self.ton / 359 * serit.width()
            p.setPen(QPen(QColor("#ffffff"), 2.5))
            p.setBrush(QBrush(QColor.fromHsvF(self.ton / 360.0, 0.6, 0.95)))
            p.drawEllipse(QPointF(x, h / 2), 9, 9)
        p.end()


class GorunumPaneli(QWidget):
    """'☰ Diğer' menüsünün içindeki panel: 'Tema' anahtarı (gün ışığı / koyu) + arka plan rengi skalası."""
    gece_degisti = Signal(bool)
    ton_degisti = Signal(int)
    ton_secildi = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        d = QVBoxLayout(self)
        d.setContentsMargins(12, 8, 12, 8)
        d.setSpacing(6)
        satir = QHBoxLayout()
        satir.addWidget(QLabel("Tema"))
        satir.addStretch(1)
        self.anahtar = GeceGunduzAnahtari()
        self.anahtar.toggled.connect(self.gece_degisti)
        satir.addWidget(self.anahtar)
        d.addLayout(satir)
        satir = QHBoxLayout()
        satir.addWidget(QLabel("Arka plan rengi"))
        satir.addStretch(1)
        self.btn_varsayilan = QPushButton("Varsayılan")
        self.btn_varsayilan.setToolTip("Renk verme: temanın kendi zemini (gündüz bembeyaz, gece koyu gri)")
        self.btn_varsayilan.clicked.connect(self._varsayilan)
        satir.addWidget(self.btn_varsayilan)
        d.addLayout(satir)
        self.skala = RenkSkalasi()
        self.skala.degisti.connect(self.ton_degisti)
        self.skala.secildi.connect(self.ton_secildi)
        d.addWidget(self.skala)

    def gece(self) -> bool:
        return self.anahtar.isChecked()

    def ton(self) -> int:
        return self.skala.ton

    def ayarla(self, gece: bool, ton: int):
        """Kayıtlı ayarları sinyal göndermeden göster."""
        self.anahtar.anlik_ayarla(gece)
        self.skala.ton_ayarla(ton)

    def _varsayilan(self):
        self.skala.ton_ayarla(VARSAYILAN_TON)
        self.ton_secildi.emit(VARSAYILAN_TON)
