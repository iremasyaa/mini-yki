import math
import time
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, QSettings, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QLinearGradient, QPainter,
                           QPen, QPolygonF)
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QMenu,
                               QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

import config
from core.telemetri import TelemetriVerisi

RENKLER = {"iyi": QColor("#3fb950"), "orta": QColor("#d29922"), "kotu": QColor("#f85149")}


def _aci(derece: float) -> float:
    """Açıyı -180..+180 aralığına getir. Örn: 309.75 -> -50.25"""
    return (derece + 180) % 360 - 180


def _gps(v):
    adlar = {0: "Yok", 1: "Yok", 2: "2D", 3: "3D", 4: "DGPS", 5: "RTK Float", 6: "RTK Fix"}
    return adlar.get(v.gps_fix, str(v.gps_fix)), "iyi" if v.gps_fix >= 3 else "kotu"


def _batarya(v):
    if v.batarya_yuzde < 0:
        return "ölçüm yok", "orta"
    durum = "iyi" if v.batarya_yuzde > 40 else ("orta" if v.batarya_yuzde > 20 else "kotu")
    return f"%{v.batarya_yuzde}", durum


def _gps_saati(v):
    if v.gps_saati_us <= 0:
        return "GPS saati yok", "orta"
    return datetime.fromtimestamp(v.gps_saati_us / 1e6).strftime("%H:%M:%S"), None


def _hedef(v, deger, birim):
    """Otopilotun hedefi: sadece otonom modlarda (NAV_CONTROLLER_OUTPUT taze iken) anlamlı."""
    if v.nav_zaman <= 0 or time.monotonic() - v.nav_zaman > 2.0:
        return "- (otonom modda değil)", None
    return f"{deger:.1f} {birim}", None


def _eve(v):
    m = v.eve_uzaklik_m
    return ("-", None) if m < 0 else (f"{m:,.0f} m".replace(",", "."), None)


ALANLAR = {
    "mod":        ("Mod", "h", lambda v: (v.mod, None)),
    "arm":        ("Motor", "h", lambda v: ("ARMED", "kotu") if v.arm else ("DISARMED", "iyi")),
    "irtifa":     ("İrtifa", "h", lambda v: (f"{v.irtifa:.1f} m", None)),
    "hava_hizi":  ("Hava hızı", "h", lambda v: (f"{v.hava_hizi:.1f} m/s", None)),
    "yer_hizi":   ("Yer hızı", "h", lambda v: (f"{v.yer_hizi:.1f} m/s", None)),
    "tirmanma":   ("Tırmanma", "h", lambda v: (f"{v.tirmanma:+.1f} m/s", None)),
    "gaz":        ("Gaz", "h", lambda v: (f"%{v.gaz}", None)),
    "yatis":      ("Yatış", "h", lambda v: (f"{_aci(v.yatis):+.1f}°", None)),
    "dikilme":    ("Dikilme", "h", lambda v: (f"{_aci(v.dikilme):+.1f}°", None)),
    "yonelme":    ("Yönelme", "h", lambda v: (f"{v.yonelme:.0f}°", None)),
    "enlem":      ("Enlem", "h", lambda v: (f"{v.enlem:.7f}", None)),
    "boylam":     ("Boylam", "h", lambda v: (f"{v.boylam:.7f}", None)),
    "eve":        ("Eve uzaklık", "h", _eve),
    "gps":        ("GPS", "y", _gps),
    "uydu":       ("Uydu", "y", lambda v: (str(v.uydu_sayisi), "iyi" if v.uydu_sayisi >= 8 else "orta")),
    "gps_saati":  ("GPS saati", "y", _gps_saati),
    "voltaj":     ("Voltaj", "y", lambda v: (f"{v.batarya_voltaj:.2f} V", None)),
    "batarya":    ("Batarya", "y", _batarya),
    "hedef_irtifa": ("Hedef irtifa", "h", lambda v: _hedef(v, v.irtifa + v.irtifa_hatasi, "m")),
    "hedef_hiz":    ("Hedef hız", "h", lambda v: _hedef(v, v.hava_hizi + v.hiz_hatasi, "m/s")),
    "rc":           ("RC 1-4", "y", lambda v: ("kumanda verisi yok", None) if not v.rc_kanallari
                     else (" ".join(str(k) for k in v.rc_kanallari[:4]), None)),
    "kayip":      ("Paket kaybı", "y", lambda v: (f"%{v.paket_kaybi:.0f}", "kotu" if v.paket_kaybi >= 30
                                                  else ("orta" if v.paket_kaybi >= 10 else "iyi"))),
    "rssi":       ("Telsiz sinyali", "y", lambda v: ("telsiz bilgisi yok", None) if v.rssi < 0
                   else (f"%{v.rssi} / uçak %{v.uzak_rssi}", "orta" if v.rssi < 35 else "iyi")),
}
VARSAYILAN = ["mod", "arm", "irtifa", "hedef_irtifa", "hava_hizi", "yer_hizi", "tirmanma", "yatis",
              "dikilme", "yonelme", "eve", "gps", "uydu", "gps_saati", "voltaj", "batarya"]


class YapayUfuk(QWidget):
    """YAPAY UFUK + UÇUŞ EKRANI (HUD)  —  Sürüm 2.1

    Ekibin uçuşta baktığı Mission Planner HUD'unun sade bir benzeri. Tek bakışta:

        ┌──────────── PUSULA ŞERİDİ (yön + mor hedef yön işareti) ────────────┐
        │ HIZ   │          yatış ölçeği ▼                          │ İRTİFA  │
        │ şeridi│     — 10 —                   — 10 —             │ şeridi  │
        │ ┌───┐ │   ═══════  ◄ ARES uçak ►  ═══════  (ufuk)       │ ┌────┐ │
        │ │15 │ │        mor çubuk = otopilotun istediği duruş    │ │ 80 │ ↑ tırmanma
        │ └───┘ │     — 10 —                   — 10 —             │ └────┘ │
        │       │            (uyarılar: STALL / AŞIRI YATIŞ)       │        │
        └── MOD ───────────────── ARMED ──────────────── Nokta 230 m ────────┘

    Renk dili:
      SARI  = uçağın kendisi (sabit)        MOR     = otopilotun NİYETİ
      KIRMIZI = tehlike (stall, aşırı açı)  TURUNCU = kamikaze dalış açısı çizgisi

    paintEvent büyük ama bölümlere ayrıldı; her bölüm ayrı bir _ciz_... fonksiyonu.
    """

    UST, ALT, SOL, SAG = 26, 22, 54, 60
    GORUNEN_DERECE = 22.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(280, 250)
        self.v = TelemetriVerisi()
        self.kamikaze = False
        self.arm_suresi = None
        self.arm_seviye = ""

    def veri_ayarla(self, v: TelemetriVerisi):
        self.v = v
        self.update()

    def aci_ayarla(self, yatis: float, dikilme: float):
        """Eski arayüz (geri uyumluluk): sadece açıları güncelle."""
        self.v.yatis, self.v.dikilme = yatis, dikilme
        self.update()

    def arm_suresi_ayarla(self, saniye, seviye: str = ""):
        self.arm_suresi, self.arm_seviye = saniye, seviye

    def kamikaze_ayarla(self, acik: bool):
        self.kamikaze = acik
        self.update()

    def _nav_var(self) -> bool:
        """Otopilotun niyet verisi taze mi? (son 2 saniyede geldi mi)"""
        return self.v.nav_zaman > 0 and time.monotonic() - self.v.nav_zaman < 2.0

    def _alan(self) -> QRectF:
        """Şeritlerin arasında kalan ufuk alanı."""
        return QRectF(self.SOL, self.UST, self.width() - self.SOL - self.SAG,
                      self.height() - self.UST - self.ALT)

    @staticmethod
    def _yazi(p: QPainter, boyut: float, kalin=True):
        f = QFont()
        f.setPointSizeF(boyut)
        f.setBold(kalin)
        p.setFont(f)

    def paintEvent(self, olay):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        yatis, dikilme = _aci(self.v.yatis), _aci(self.v.dikilme)
        alan = self._alan()
        merkez = alan.center()
        piksel = (alan.height() / 2) / self.GORUNEN_DERECE

        self._ciz_ufuk(p, merkez, piksel, yatis, dikilme)
        self._ciz_yatis_olcegi(p, alan, merkez, yatis)
        self._ciz_ucak_sembolu(p, merkez, alan)
        if self._nav_var():
            self._ciz_niyet(p, merkez, piksel, yatis, dikilme)
        self._ciz_hiz_seridi(p)
        self._ciz_irtifa_seridi(p)
        self._ciz_pusula(p)
        self._ciz_durum_satiri(p)
        self._ciz_uyarilar(p, alan, yatis, dikilme)
        p.end()

    def _ciz_ufuk(self, p, merkez, piksel, yatis, dikilme):
        r = max(self.width(), self.height())
        p.save()
        p.translate(merkez)
        p.rotate(-yatis)
        kayma = dikilme * piksel
        gok = QLinearGradient(0, -2 * r + kayma, 0, kayma)
        gok.setColorAt(0, QColor("#28323e"))
        gok.setColorAt(1, QColor("#5c6a7a"))
        yer = QLinearGradient(0, kayma, 0, 2 * r + kayma)
        yer.setColorAt(0, QColor("#4a3a2e"))
        yer.setColorAt(1, QColor("#221b16"))
        p.fillRect(QRectF(-2 * r, -2 * r + kayma, 4 * r, 2 * r), QBrush(gok))
        p.fillRect(QRectF(-2 * r, kayma, 4 * r, 2 * r), QBrush(yer))
        p.setPen(QPen(Qt.GlobalColor.white, 2))
        p.drawLine(QPointF(-2 * r, kayma), QPointF(2 * r, kayma))

        self._yazi(p, 7.5)
        for derece in range(-90, 91, 5):
            if derece == 0:
                continue
            y = kayma - derece * piksel
            if abs(y - 0) > self.height():
                continue
            uzun = derece % 10 == 0
            yari = 34 if uzun else 14
            kalem = QPen(Qt.GlobalColor.white, 1.6 if uzun else 1)
            if derece < 0:
                kalem.setStyle(Qt.PenStyle.DashLine)
            p.setPen(kalem)
            p.drawLine(QPointF(-yari, y), QPointF(yari, y))
            if uzun:
                p.drawText(QRectF(-yari - 26, y - 8, 22, 16),
                           Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(abs(derece)))
                p.drawText(QRectF(yari + 4, y - 8, 22, 16),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, str(abs(derece)))

        if self.kamikaze or dikilme < -15:
            y = kayma + config.KAMIKAZE_DALIS_ACISI * piksel
            p.setPen(QPen(QColor("#ff8c1a"), 2.5))
            p.drawLine(QPointF(-55, y), QPointF(55, y))
            self._yazi(p, 7.5)
            p.drawText(QRectF(-55, y + 2, 110, 14), Qt.AlignmentFlag.AlignCenter,
                       f"DALIŞ {config.KAMIKAZE_DALIS_ACISI:.0f}°")
        p.restore()

    def _ciz_yatis_olcegi(self, p, alan, merkez, yatis):
        """Üstte sabit yay ölçeği; beyaz üçgen dünyayla birlikte döner."""
        r = min(alan.width(), alan.height()) / 2 - 4
        p.save()
        p.translate(merkez)
        for derece in (-60, -45, -30, -20, -10, 0, 10, 20, 30, 45, 60):
            p.save()
            p.rotate(derece)
            buyuk = derece in (0, -30, 30, -60, 60)
            p.setPen(QPen(Qt.GlobalColor.white, 2.5 if buyuk else 1.5))
            p.drawLine(QPointF(0, -r), QPointF(0, -r + (12 if buyuk else 7)))
            p.restore()
        p.save()
        p.rotate(-yatis)
        p.setPen(QPen(Qt.GlobalColor.black, 1))
        p.setBrush(QBrush(Qt.GlobalColor.white))
        p.drawPolygon(QPolygonF([QPointF(0, -r + 14), QPointF(-7, -r + 26), QPointF(7, -r + 26)]))
        p.restore()
        p.setBrush(QBrush(QColor("#ff3b52")))
        p.drawPolygon(QPolygonF([QPointF(0, -r - 1), QPointF(-7, -r - 11), QPointF(7, -r - 11)]))
        self._yazi(p, 8)
        p.setPen(RENKLER["kotu"] if abs(yatis) > config.HUD_MAKS_YATIS else Qt.GlobalColor.white)
        p.drawText(QRectF(-30, -r + 28, 60, 14), Qt.AlignmentFlag.AlignCenter, f"{yatis:+.0f}°")
        p.restore()

    def _ciz_niyet(self, p, merkez, piksel, yatis, dikilme):
        """FLIGHT DIRECTOR (mor çubuk): otopilotun istediği duruş.
        Mor çubuk kırmızı uçak sembolünün üstündeyse otopilot burnu kaldırmak istiyor; sağa
        eğikse sağa yatmak istiyor. Kırmızı sembol mor çubuğu takip ediyorsa otopilot
        uçağı iyi kontrol ediyor demektir; sürekli ayrı duruyorlarsa ayar sorunu var."""
        dy = -(self.v.hedef_dikilme - dikilme) * piksel
        dy = max(-merkez.y() + self.UST + 10, min(self.height() - self.ALT - 10 - merkez.y(), dy))
        p.save()
        p.translate(merkez + QPointF(0, dy))
        p.rotate(self.v.hedef_yatis - yatis)
        kalem = QPen(QColor("#e040fb"), 3.5)
        kalem.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(kalem)
        p.drawLine(QPointF(-48, 0), QPointF(-12, 0))
        p.drawLine(QPointF(12, 0), QPointF(48, 0))
        p.restore()

    def _ciz_ucak_sembolu(self, p, merkez, alan):
        sari, siyah = QColor("#ff3b52"), QColor("#000000")
        sol = [merkez + QPointF(-60, 0), merkez + QPointF(-20, 0), merkez + QPointF(-10, 9)]
        sag = [merkez + QPointF(60, 0), merkez + QPointF(20, 0), merkez + QPointF(10, 9)]
        for kalem in (QPen(siyah, 6.5), QPen(sari, 3.5)):
            kalem.setCapStyle(Qt.PenCapStyle.RoundCap)
            kalem.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(kalem)
            p.drawPolyline(QPolygonF(sol))
            p.drawPolyline(QPolygonF(sag))
        p.setPen(QPen(siyah, 1))
        p.setBrush(QBrush(sari))
        p.drawEllipse(merkez, 4, 4)

    def _serit(self, p, kutu: QRectF, deger: float, aralik: float, kucuk: float, buyuk: float,
               birim: str, sag_taraf: bool, tehlike_alti: float | None = None,
               hedef: float | None = None):
        """Ortası `deger` olan dikey kayan cetvel. aralik: yarı yükseklik kaç birim.
        kucuk/buyuk: çentik ve numara aralıkları. tehlike_alti: bu değerin altı kırmızı."""
        p.save()
        p.setClipRect(kutu)
        p.fillRect(kutu, QColor(10, 10, 12, 170))
        orta_y = kutu.center().y()
        olcek = (kutu.height() / 2) / aralik
        if tehlike_alti is not None:
            y = orta_y - (tehlike_alti - deger) * olcek
            if y < kutu.bottom():
                bant_x = kutu.left() if sag_taraf else kutu.right() - 5
                p.fillRect(QRectF(bant_x, max(kutu.top(), y), 5, kutu.bottom() - max(kutu.top(), y)),
                           RENKLER["kotu"])
        self._yazi(p, 7.5, kalin=False)
        ilk = math.floor((deger - aralik) / kucuk) * kucuk
        d = ilk
        while d <= deger + aralik:
            y = orta_y - (d - deger) * olcek
            numarali = abs(d / buyuk - round(d / buyuk)) < 1e-6
            boy = 9 if numarali else 5
            p.setPen(QPen(QColor("#e6e6e6"), 1))
            if sag_taraf:
                p.drawLine(QPointF(kutu.left(), y), QPointF(kutu.left() + boy, y))
                if numarali:
                    p.drawText(QRectF(kutu.left() + 11, y - 7, kutu.width() - 12, 14),
                               Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"{d:.0f}")
            else:
                p.drawLine(QPointF(kutu.right() - boy, y), QPointF(kutu.right(), y))
                if numarali:
                    p.drawText(QRectF(kutu.left() + 1, y - 7, kutu.width() - 12, 14),
                               Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{d:.0f}")
            d += kucuk
        if hedef is not None:
            y = orta_y - (hedef - deger) * olcek
            y = max(kutu.top() + 14, min(kutu.bottom() - 6, y))
            x = kutu.left() if sag_taraf else kutu.right()
            yon = 1 if sag_taraf else -1
            p.setPen(QPen(Qt.GlobalColor.black, 1))
            p.setBrush(QBrush(QColor("#e040fb")))
            p.drawPolygon(QPolygonF([QPointF(x, y), QPointF(x + yon * 9, y - 6), QPointF(x + yon * 9, y + 6)]))
        p.restore()
        h = 22
        if sag_taraf:
            sekil = QPolygonF([QPointF(kutu.left() - 2, orta_y), QPointF(kutu.left() + 8, orta_y - h / 2),
                               QPointF(kutu.right(), orta_y - h / 2), QPointF(kutu.right(), orta_y + h / 2),
                               QPointF(kutu.left() + 8, orta_y + h / 2)])
        else:
            sekil = QPolygonF([QPointF(kutu.right() + 2, orta_y), QPointF(kutu.right() - 8, orta_y - h / 2),
                               QPointF(kutu.left(), orta_y - h / 2), QPointF(kutu.left(), orta_y + h / 2),
                               QPointF(kutu.right() - 8, orta_y + h / 2)])
        p.setPen(QPen(QColor("#e6e6e6"), 1))
        p.setBrush(QBrush(QColor("#000000")))
        p.drawPolygon(sekil)
        self._yazi(p, 9.5)
        tehlikede = tehlike_alti is not None and deger < tehlike_alti and self.v.arm
        p.setPen(RENKLER["kotu"] if tehlikede else Qt.GlobalColor.white)
        metin_kutu = QRectF(kutu.left() + (8 if sag_taraf else 0), orta_y - h / 2, kutu.width() - 8, h)
        p.drawText(metin_kutu, Qt.AlignmentFlag.AlignCenter, f"{deger:.0f}")
        etiket = QRectF(kutu.left(), kutu.top(), kutu.width(), 13)
        p.fillRect(etiket, QColor(10, 10, 12, 235))
        self._yazi(p, 7, kalin=False)
        p.setPen(QColor("#9b9ba3"))
        p.drawText(etiket, Qt.AlignmentFlag.AlignCenter, birim)

    def _ciz_hiz_seridi(self, p):
        kutu = QRectF(0, self.UST, self.SOL, self.height() - self.UST - self.ALT)
        self._serit(p, kutu, self.v.hava_hizi, 10, 1, 5, "HH m/s", sag_taraf=False,
                    tehlike_alti=config.HUD_STALL_HIZI_MS,
                    hedef=self.v.hava_hizi + self.v.hiz_hatasi if self._nav_var() else None)
        alt = QRectF(0, kutu.bottom() - 13, self.SOL, 13)
        p.fillRect(alt, QColor(10, 10, 12, 235))
        self._yazi(p, 7, kalin=False)
        p.setPen(QColor("#9b9ba3"))
        p.drawText(alt, Qt.AlignmentFlag.AlignCenter, f"YH {self.v.yer_hizi:.1f}")

    def _ciz_irtifa_seridi(self, p):
        x = self.width() - self.SAG
        kutu = QRectF(x, self.UST, self.SAG - 10, self.height() - self.UST - self.ALT)
        self._serit(p, kutu, self.v.irtifa, 50, 5, 10, "İRT m", sag_taraf=True,
                    hedef=self.v.irtifa + self.v.irtifa_hatasi if self._nav_var() else None)
        orta_y = kutu.center().y()
        boy = max(-1.0, min(1.0, self.v.tirmanma / 5.0)) * (kutu.height() / 2 - 14)
        p.fillRect(QRectF(self.width() - 8, self.UST, 8, kutu.height()), QColor(10, 10, 12, 170))
        p.fillRect(QRectF(self.width() - 7, min(orta_y, orta_y - boy), 6, abs(boy)),
                   RENKLER["iyi"] if boy >= 0 else RENKLER["orta"])
        alt = QRectF(x, kutu.bottom() - 13, self.SAG - 10, 13)
        p.fillRect(alt, QColor(10, 10, 12, 235))
        self._yazi(p, 6.5, kalin=False)
        p.setPen(QColor("#9b9ba3"))
        p.drawText(alt, Qt.AlignmentFlag.AlignCenter, f"{self.v.tirmanma:+.1f}↕")

    def _ciz_pusula(self, p):
        """Üst şerit: ortada burnun yönü; mor üçgen = gidilen noktanın yönü."""
        kutu = QRectF(0, 0, self.width(), self.UST)
        p.fillRect(kutu, QColor(10, 10, 12, 200))
        yon = self.v.yonelme % 360
        aralik = 45.0
        olcek = (kutu.width() / 2) / aralik
        orta_x = kutu.center().x()
        harfler = {0: "K", 90: "D", 180: "G", 270: "B"}
        self._yazi(p, 7.5)
        for d in range(int(yon - aralik) // 5 * 5, int(yon + aralik) + 5, 5):
            x = orta_x + aci_farki_d(d, yon) * olcek
            if not (kutu.left() <= x <= kutu.right()):
                continue
            dd = d % 360
            buyuk = dd % 30 == 0
            p.setPen(QPen(QColor("#e6e6e6"), 1))
            p.drawLine(QPointF(x, kutu.bottom()), QPointF(x, kutu.bottom() - (8 if buyuk else 4)))
            if buyuk:
                metin = harfler.get(dd, f"{dd // 10:02d}")
                p.setPen(QColor("#ff3b52") if dd in harfler else QColor("#e6e6e6"))
                p.drawText(QRectF(x - 14, 1, 28, 13), Qt.AlignmentFlag.AlignCenter, metin)
        if self._nav_var():
            fark = aci_farki_d(self.v.hedef_yon, yon)
            x = orta_x + max(-aralik, min(aralik, fark)) * olcek
            x = max(8.0, min(kutu.width() - 8, x))
            p.setPen(QPen(Qt.GlobalColor.black, 1))
            p.setBrush(QBrush(QColor("#e040fb")))
            p.drawPolygon(QPolygonF([QPointF(x, kutu.bottom() - 9), QPointF(x - 7, kutu.bottom()),
                                     QPointF(x + 7, kutu.bottom())]))
        p.setPen(QPen(QColor("#e6e6e6"), 1))
        p.setBrush(QBrush(QColor("#000000")))
        p.drawRect(QRectF(orta_x - 22, 0, 44, 15))
        self._yazi(p, 9)
        p.setPen(Qt.GlobalColor.white)
        p.drawText(QRectF(orta_x - 22, 0, 44, 15), Qt.AlignmentFlag.AlignCenter, f"{yon:03.0f}°")

    def _ciz_durum_satiri(self, p):
        kutu = QRectF(0, self.height() - self.ALT, self.width(), self.ALT)
        p.fillRect(kutu, QColor(10, 10, 12, 220))
        self._yazi(p, 8.5)
        p.setPen(Qt.GlobalColor.white)
        p.drawText(kutu.adjusted(6, 0, 0, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   self.v.mod)
        p.setPen(RENKLER["kotu"] if self.v.arm else RENKLER["iyi"])
        if self.v.arm and self.arm_suresi is not None:
            dk, sn = divmod(int(self.arm_suresi), 60)
            if self.arm_seviye:
                p.setPen(RENKLER[self.arm_seviye])
            p.drawText(kutu, Qt.AlignmentFlag.AlignCenter, f"ARMED  {dk:02d}:{sn:02d}")
        else:
            p.drawText(kutu, Qt.AlignmentFlag.AlignCenter, "ARMED" if self.v.arm else "DISARMED")
        if self._nav_var():
            p.setPen(QColor("#e040fb"))
            p.drawText(kutu.adjusted(0, 0, -6, 0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       f"Nokta {self.v.nokta_mesafe:.0f} m")

    def _ciz_uyarilar(self, p, alan, yatis, dikilme):
        """Öncelik sırasıyla TEK uyarı gösterilir (aynı anda üç yazı okunmaz)."""
        if not self.v.bagli:
            p.fillRect(alan, QColor(30, 30, 30, 170))
            self._yazi(p, 13)
            p.setPen(QColor("#e6e6e6"))
            p.drawText(alan, Qt.AlignmentFlag.AlignCenter, "VERİ YOK")
            return
        havada = self.v.arm and self.v.irtifa > 5
        uyari = ""
        if havada and self.v.hava_hizi < config.HUD_STALL_HIZI_MS:
            uyari = "STALL — HIZ DÜŞÜK"
        elif abs(yatis) > config.HUD_MAKS_YATIS:
            uyari = "AŞIRI YATIŞ"
        elif abs(dikilme) > config.HUD_MAKS_DIKILME and not (self.kamikaze and dikilme < 0):
            uyari = "AŞIRI DİKİLME"
        if not uyari:
            return
        p.setPen(QPen(RENKLER["kotu"], 4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(alan.adjusted(2, 2, -2, -2))
        kutu = QRectF(alan.center().x() - 80, alan.bottom() - 34, 160, 24)
        p.fillRect(kutu, RENKLER["kotu"])
        self._yazi(p, 10)
        p.setPen(Qt.GlobalColor.white)
        p.drawText(kutu, Qt.AlignmentFlag.AlignCenter, uyari)


def aci_farki_d(a: float, b: float) -> float:
    """b'den a'ya en kısa açı farkı (-180..180). Pusula için: 350° ile 10° arası 20°."""
    return (a - b + 180) % 360 - 180


class TelemetriPaneli(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ayarlar = QSettings("ARES", "MiniYKI")
        self._son_veri = TelemetriVerisi()

        duzen = QVBoxLayout(self)
        self.ufuk = YapayUfuk()
        duzen.addWidget(self.ufuk)

        self.tablo = QTableWidget(0, 2)
        self.tablo.setHorizontalHeaderLabels(["Alan", "Değer"])
        self.tablo.verticalHeader().setVisible(False)
        self.tablo.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tablo.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tablo.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        baslik = self.tablo.horizontalHeader()
        baslik.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        baslik.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        duzen.addWidget(self.tablo, 1)

        satir = QHBoxLayout()
        self.btn_cikar = QPushButton("−")
        self.btn_cikar.setToolTip("Seçili alanı listeden çıkar")
        self.btn_yukari = QPushButton("▲")
        self.btn_asagi = QPushButton("▼")
        self.btn_ekle = QPushButton("+ Alan ekle")
        self.btn_ekle.setToolTip("Listeye alan ekle")
        self._ekle_menu = QMenu(self)
        self.btn_ekle.setMenu(self._ekle_menu)
        self._ekle_menu.aboutToShow.connect(self._menuyu_doldur)
        for b in (self.btn_cikar, self.btn_yukari, self.btn_asagi):
            b.setFixedWidth(36)
        satir.addWidget(self.btn_cikar)
        satir.addWidget(self.btn_yukari)
        satir.addWidget(self.btn_asagi)
        satir.addStretch()
        satir.addWidget(self.btn_ekle)
        duzen.addLayout(satir)

        self.btn_cikar.clicked.connect(self._cikar)
        self.btn_yukari.clicked.connect(lambda: self._tasi(-1))
        self.btn_asagi.clicked.connect(lambda: self._tasi(+1))

        self._alanlar = self._kayitli_alanlar()
        self._tabloyu_kur()


    def _kayitli_alanlar(self) -> list:
        deger = self._ayarlar.value("telemetri/alanlar", VARSAYILAN)
        if isinstance(deger, str):
            deger = [deger]
        alanlar = [a for a in (deger or []) if a in ALANLAR]
        return alanlar or list(VARSAYILAN)

    def _kaydet(self):
        self._ayarlar.setValue("telemetri/alanlar", self._alanlar)

    def _tabloyu_kur(self):
        self.tablo.setRowCount(len(self._alanlar))
        for satir, anahtar in enumerate(self._alanlar):
            self.tablo.setItem(satir, 0, QTableWidgetItem(ALANLAR[anahtar][0]))
            self.tablo.setItem(satir, 1, QTableWidgetItem("-"))
        self._satirlari_yaz(self._son_veri, hepsi=True)


    def _menuyu_doldur(self):
        self._ekle_menu.clear()
        eklenebilir = [k for k in ALANLAR if k not in self._alanlar]
        if not eklenebilir:
            self._ekle_menu.addAction("Tüm alanlar ekli").setEnabled(False)
        for anahtar in eklenebilir:
            eylem = self._ekle_menu.addAction(ALANLAR[anahtar][0])
            eylem.triggered.connect(lambda _=False, k=anahtar: self._ekle(k))

    def _ekle(self, anahtar: str):
        self._alanlar.append(anahtar)
        self._kaydet()
        self._tabloyu_kur()

    def _cikar(self):
        satir = self.tablo.currentRow()
        if 0 <= satir < len(self._alanlar):
            self._alanlar.pop(satir)
            self._kaydet()
            self._tabloyu_kur()

    def _tasi(self, yon: int):
        satir = self.tablo.currentRow()
        hedef = satir + yon
        if 0 <= satir < len(self._alanlar) and 0 <= hedef < len(self._alanlar):
            a = self._alanlar
            a[satir], a[hedef] = a[hedef], a[satir]
            self._kaydet()
            self._tabloyu_kur()
            self.tablo.selectRow(hedef)


    def _satirlari_yaz(self, v: TelemetriVerisi, hiz: str = "", hepsi: bool = False):
        for satir, anahtar in enumerate(self._alanlar):
            _, alan_hizi, fonksiyon = ALANLAR[anahtar]
            if not hepsi and alan_hizi != hiz:
                continue
            metin, durum = fonksiyon(v)
            hucre = self.tablo.item(satir, 1)
            if hucre is None:
                continue
            if hucre.text() != metin:
                hucre.setText(metin)
            hucre.setData(Qt.ItemDataRole.ForegroundRole,
                          QBrush(RENKLER[durum]) if durum else None)

    def hizli_guncelle(self, v: TelemetriVerisi):
        """Saniyede 10 kez çağrılır."""
        self._son_veri = v
        self.ufuk.veri_ayarla(v)
        self._satirlari_yaz(v, "h")

    def yavas_guncelle(self, v: TelemetriVerisi):
        """Saniyede 1 kez çağrılır."""
        self._son_veri = v
        self._satirlari_yaz(v, "y")
