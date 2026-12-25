import math
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QToolTip, QWidget

PALET = {
    True: {"zemin": "#0b0b0d", "panel": "#151518", "kenar": "#2e2e34", "yazi": "#f2f2f2", "soluk": "#9b9ba3",
           "vurgu": "#ffffff", "iyi": "#3fdc7f", "orta": "#f5b324", "kotu": "#ff5b52", "mor": "#b28cff",
           "koni": (63, 220, 127, 45), "tehdit": (255, 91, 82, 70), "halka": "#2a2a30"},
    False: {"zemin": "#ffffff", "panel": "#f2f4f7", "kenar": "#57606a", "yazi": "#000000", "soluk": "#3d444d",
            "vurgu": "#0a3fb8", "iyi": "#006b1a", "orta": "#8a5300", "kotu": "#c00000", "mor": "#6b2fd6",
            "koni": (0, 107, 26, 45), "tehdit": (192, 0, 0, 55), "halka": "#c3cad3"},
}


def renk(gece: bool, ad: str, alfa: int | None = None) -> QColor:
    d = PALET[gece][ad]
    c = QColor(*d) if isinstance(d, tuple) else QColor(d)
    if alfa is not None:
        c.setAlpha(alfa)
    return c


def yazi_tipi(boy: float, kalin: bool = False, es_genislik: bool = False) -> QFont:
    f = QFont("Consolas" if es_genislik else "Segoe UI")
    if es_genislik:
        f.setStyleHint(QFont.StyleHint.Monospace)
    f.setPointSizeF(boy)
    f.setBold(kalin)
    return f


class TemaliParca(QWidget):
    """Gece / gündüz bilen, kendini çizen parçaların ortak tabanı."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.gece = True

    def tema_ayarla(self, gece: bool):
        if gece != self.gece:
            self.gece = gece
            self.update()

    def r(self, ad, alfa=None) -> QColor:
        return renk(self.gece, ad, alfa)


EVRELER = ["HAZIRLIK", "KALKIŞ", "GÖREV", "KAMİKAZE", "DÖNÜŞ"]


def evre_bul(bagli: bool, arm: bool, irtifa: float, mod: str, kamikaze_aktif: bool, inis_dizisinde: bool) -> int:
    """Uçuşun hangi evresindeyiz? (0..4, EVRELER sırası)"""
    if not bagli or not arm:
        return 0
    if kamikaze_aktif:
        return 3
    if mod in ("RTL", "LAND", "QLAND", "QRTL") or inis_dizisinde:
        return 4
    if mod == "TAKEOFF" or irtifa < 25:
        return 1
    return 2


class EvreSeridi(TemaliParca):
    """Tek satır, sade yazı: o an yapılacak iş (ipucu). Evrenin adı sadece araç ipucunda
    (fareyle üstüne gelince). Ör.  Uçuş Öncesi Kontrol → ARM → TAKEOFF ya da AUTO"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.evre = 0
        self.ipucu = ""
        self.setMinimumHeight(30)
        self.setMinimumWidth(120)

    def sizeHint(self):
        return QSize(640, 30)

    def ayarla(self, evre: int, ipucu: str):
        if (evre, ipucu) != (self.evre, self.ipucu):
            self.evre, self.ipucu = evre, ipucu
            self.setToolTip(f"Uçuş evresi: {EVRELER[evre]}\n{ipucu}")
            self.update()

    def paintEvent(self, olay):
        if not self.ipucu:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        alan = QRectF(4, 0, max(0.0, self.width() - 8), self.height())
        font = yazi_tipi(9, False)
        metin = QFontMetrics(font).elidedText(self.ipucu, Qt.TextElideMode.ElideRight, int(alan.width()))
        p.setFont(font)
        p.setPen(self.r("yazi"))
        p.drawText(alan, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, metin)
        p.end()


class DurumCipleri(TemaliParca):
    """[(ad, değer, seviye, ipucu)]: seviye "iyi" / "orta" / "kotu" / "" (gri).
    Yer daralınca (küçük ekran, %125 / %150 ölçek) çipler kısalır, pencere ekrandan taşmaz:
    önce değerin "·" sonrası ayrıntısı, sonra değerin kendisi düşer (renkli nokta + ad kalır).
    Tam metin her zaman çipin ipucunda (fareyle üstüne gelince)."""

    BOSLUK = 6
    ONEMLI = ("Kalan", "Süre doldu", "Batarya")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cipler: list = []
        self._kutular: list = []
        self.setMinimumHeight(30)
        self.setMouseTracking(True)

    def _deger(self, ad: str, deger: str, kisalik: int) -> str:
        if kisalik == 0:
            return deger
        if kisalik == 1 or ad in self.ONEMLI:
            return deger.split(" · ")[0]
        return ""

    def _genislikler(self, kisalik: int) -> list:
        fm_ad, fm_deger = QFontMetrics(yazi_tipi(7.5, False)), QFontMetrics(yazi_tipi(8, True))
        sonuc = []
        for ad, deger, _s, _i in self.cipler:
            d = self._deger(ad, deger, kisalik)
            sonuc.append(fm_ad.horizontalAdvance(ad) + (fm_deger.horizontalAdvance(d) + 4 if d else 0) + 24)
        return sonuc

    def _toplam(self, kisalik: int) -> int:
        g = self._genislikler(kisalik)
        return sum(g) + self.BOSLUK * len(g) + 2

    def sizeHint(self):
        return QSize(self._toplam(0), 30)

    def minimumSizeHint(self):
        return QSize(self._toplam(2), 30)

    def ayarla(self, cipler: list):
        if cipler != self.cipler:
            self.cipler = list(cipler)
            self.updateGeometry()
            self.update()

    def kisalik(self) -> int:
        """Şu anki genişliğe sığan en uzun yazım (0: tam, 1: kısa, 2: en kısa)."""
        for k in (0, 1):
            if self._toplam(k) <= self.width():
                return k
        return 2

    def paintEvent(self, olay):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fm_ad = QFontMetrics(yazi_tipi(7.5, False))
        kisalik = self.kisalik()
        genislikler = self._genislikler(kisalik)
        x = float(self.width())
        h = self.height() - 6
        self._kutular = []
        for (ad, deger, seviye, ipucu), w in zip(reversed(self.cipler), reversed(genislikler)):
            x -= w + self.BOSLUK
            if x < 0:
                break
            kutu = QRectF(x, 3, w, h)
            self._kutular.append((kutu, f"{ad}: {deger}\n{ipucu}" if ipucu else f"{ad}: {deger}"))
            kotu = seviye == "kotu"
            p.setPen(QPen(self.r("kotu") if kotu else self.r("kenar"), 1.6 if kotu else 1))
            p.setBrush(QBrush(self.r("kotu", 40) if kotu else self.r("panel")))
            p.drawRoundedRect(kutu, h / 2, h / 2)
            nokta = self.r(seviye) if seviye in ("iyi", "orta", "kotu") else self.r("soluk")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(nokta))
            p.drawEllipse(QPointF(x + 10, 3 + h / 2), 3.5, 3.5)
            p.setPen(self.r("soluk") if kisalik < 2 else self.r("yazi"))
            p.setFont(yazi_tipi(7.5))
            p.drawText(QRectF(x + 17, 3, w, h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, ad)
            d = self._deger(ad, deger, kisalik)
            if d:
                p.setPen(self.r("yazi"))
                p.setFont(yazi_tipi(8, True))
                p.drawText(QRectF(x + 17 + fm_ad.horizontalAdvance(ad) + 4, 3, w, h),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, d)
        p.end()

    def mouseMoveEvent(self, olay):
        nokta = olay.position()
        for kutu, metin in self._kutular:
            if kutu.contains(nokta):
                QToolTip.showText(olay.globalPosition().toPoint(), metin, self)
                return
        QToolTip.hideText()


class SaglikSeridi(DurumCipleri):
    """(4.1) Sistem sağlığı şeridi: soldan sağa çipler, başta 'SAĞLIK' yazısı.
    [(ad, değer, seviye, ipucu)] — core/saglik.py hesaplar. Kırmızı çipin kenarı da kırmızı."""

    ETIKET = "SAĞLIK"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(26)

    def _icerik_genisligi(self) -> int:
        fm_ad, fm_deger = QFontMetrics(yazi_tipi(8, False)), QFontMetrics(yazi_tipi(8.5, True))
        x = 12 + QFontMetrics(yazi_tipi(7.5, True)).horizontalAdvance(self.ETIKET)
        for ad, deger, _s, _i in self.cipler:
            x += fm_ad.horizontalAdvance(ad) + fm_deger.horizontalAdvance(deger) + 36
        return x

    def sizeHint(self):
        return QSize(self._icerik_genisligi(), 26)

    def minimumSizeHint(self):
        return QSize(min(self._icerik_genisligi(), 160), 26)

    def paintEvent(self, olay):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fm_ad, fm_deger = QFontMetrics(yazi_tipi(8, False)), QFontMetrics(yazi_tipi(8.5, True))
        h = self.height() - 4
        p.setPen(self.r("soluk"))
        p.setFont(yazi_tipi(7.5, True))
        p.drawText(QRectF(4, 2, 80, h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.ETIKET)
        x = 12.0 + QFontMetrics(yazi_tipi(7.5, True)).horizontalAdvance(self.ETIKET)
        self._kutular = []
        for ad, deger, seviye, ipucu in self.cipler:
            w = fm_ad.horizontalAdvance(ad) + fm_deger.horizontalAdvance(deger) + 30
            if x + w > self.width():
                break
            kutu = QRectF(x, 2, w, h)
            self._kutular.append((kutu, f"{ad}: {deger}\n{ipucu}" if ipucu else f"{ad}: {deger}"))
            kotu = seviye == "kotu"
            p.setPen(QPen(self.r("kotu") if kotu else self.r("kenar"), 1.6 if kotu else 1))
            p.setBrush(QBrush(self.r("kotu", 40) if kotu else self.r("panel")))
            p.drawRoundedRect(kutu, h / 2, h / 2)
            nokta = self.r(seviye) if seviye in ("iyi", "orta", "kotu") else self.r("soluk")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(nokta))
            p.drawEllipse(QPointF(x + 11, 2 + h / 2), 4, 4)
            p.setPen(self.r("soluk"))
            p.setFont(yazi_tipi(8))
            p.drawText(QRectF(x + 19, 2, w, h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, ad)
            p.setPen(self.r("kotu") if kotu else self.r("yazi"))
            p.setFont(yazi_tipi(8.5, True))
            p.drawText(QRectF(x + 19 + fm_ad.horizontalAdvance(ad) + 4, 2, w, h),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, deger)
            x += w + 6
        p.end()


class KilitKadrani(TemaliParca):
    """4 saniyelik kilitlenme halkası (ALGAN'ın 'Locking Time', GÖK-TEK'in '[Takip Başarılı]'
    satırının görsel hâli). Ortada süre; sağda iki kart: HEDEF ve KİLİT sayısı. Jetson hızı ve
    saat farkı sağlık şeridinde, en iyi süre uçuş özetinde."""

    def __init__(self, gereken: float = 4.0, parent=None):
        super().__init__(parent)
        self.gereken = gereken
        self.veri_var = False
        self.dinliyor = False
        self.kilitli = False
        self.sure = 0.0
        self.takim = None
        self.en_iyi = 0.0
        self.sayi = 0
        self.hz = 0.0
        self.saat_farki = None
        self.son_tamam = 0.0
        self.setMinimumSize(200, 90)

    def sizeHint(self):
        return QSize(320, 120)

    def ayarla(self, **alanlar):
        degisti = False
        for ad, deger in alanlar.items():
            if getattr(self, ad) != deger:
                setattr(self, ad, deger)
                degisti = True
        if degisti:
            self.update()

    def paintEvent(self, olay):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        cap = max(60.0, min(h - 14, w * 0.42, 150))
        kalinlik = max(8.0, cap * 0.09)
        merkez = QPointF(cap / 2 + kalinlik / 2 + 4, h / 2)
        kutu = QRectF(merkez.x() - cap / 2, merkez.y() - cap / 2, cap, cap)
        p.setPen(QPen(self.r("halka"), kalinlik, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        p.drawArc(kutu, 0, 360 * 16)
        p.setPen(QPen(self.r("kenar"), 2))
        for i in range(4):
            a = math.radians(90 - i * 90)
            r1, r2 = cap / 2 - kalinlik * 0.9, cap / 2 + kalinlik * 0.6
            p.drawLine(QPointF(merkez.x() + r1 * math.cos(a), merkez.y() - r1 * math.sin(a)),
                       QPointF(merkez.x() + r2 * math.cos(a), merkez.y() - r2 * math.sin(a)))
        yeni_tamam = time.monotonic() - self.son_tamam < 2.0
        if self.kilitli or yeni_tamam:
            oran = 1.0 if yeni_tamam and not self.kilitli else min(self.sure / self.gereken, 1.0)
            tamam = self.sure >= self.gereken or yeni_tamam
            p.setPen(QPen(self.r("iyi" if tamam else "orta"), kalinlik, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(kutu, 90 * 16, int(-oran * 360 * 16))
        p.setPen(self.r("yazi"))
        if self.kilitli:
            ust, alt = f"{self.sure:.1f}", "sn · KİLİTLİ" if self.sure >= self.gereken else f"/ {self.gereken:.0f} sn"
            renk_ust = self.r("iyi" if self.sure >= self.gereken else "orta")
        elif yeni_tamam:
            ust, alt, renk_ust = "✔", "TAMAM", self.r("iyi")
        elif not self.dinliyor:
            ust, alt, renk_ust = "—", "port kapalı", self.r("soluk")
        elif not self.veri_var:
            ust, alt, renk_ust = "—", "Jetson yok", self.r("soluk")
        else:
            ust, alt, renk_ust = "—", "hedef yok", self.r("soluk")
        p.setFont(yazi_tipi(max(14.0, cap * 0.16), True))
        p.setPen(renk_ust)
        p.drawText(QRectF(kutu.left(), merkez.y() - cap * 0.22, cap, cap * 0.3), Qt.AlignmentFlag.AlignCenter, ust)
        p.setFont(yazi_tipi(8, True))
        p.setPen(self.r("soluk"))
        p.drawText(QRectF(kutu.left(), merkez.y() + cap * 0.08, cap, cap * 0.18), Qt.AlignmentFlag.AlignCenter, alt)
        x0 = kutu.right() + 12
        alan_w = max(60.0, w - x0 - 2)
        satir_h = min(52.0, (h - 8) / 2)
        y0 = (h - 2 * satir_h) / 2
        kutucuklar = [
            ("HEDEF", f"T{self.takim}" if self.kilitli and self.takim is not None else "—"),
            ("KİLİT", str(self.sayi)),
        ]
        for i, (ad, deger) in enumerate(kutucuklar):
            k = QRectF(x0, y0 + i * satir_h, alan_w - 5, satir_h - 5)
            p.setPen(QPen(self.r("kenar"), 1))
            p.setBrush(QBrush(self.r("panel")))
            p.drawRoundedRect(k, 5, 5)
            p.setFont(yazi_tipi(6.5, True))
            p.setPen(self.r("soluk"))
            p.drawText(QRectF(k.left() + 6, k.top() + 2, k.width() - 8, k.height() * 0.42),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, ad)
            p.setFont(yazi_tipi(11, True))
            p.setPen(self.r("yazi"))
            p.drawText(QRectF(k.left() + 6, k.top() + k.height() * 0.38, k.width() - 8, k.height() * 0.6),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, deger)
        p.end()


class TaktikRadar(TemaliParca):
    """Burnumuz yukarıda. Halkalar menzil (tekerlekle 150 m - 2 km). Yeşil dilim kameramızın
    konisi; kırmızı rakip = bize kilitlenebilir (biz onun konisindeyiz). Rakip üçgeni kendi
    yönüne bakar; yanında takım no, mesafe ve irtifa farkı; arkasında son ~10 sn'lik izi
    (nereden geldiği, dönüp dönmediği). Tıkla: hedefi seç."""
    hedef_secildi = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.adaylar: list = []
        self.izler: dict = {}
        self.yon = 0.0
        self.yari_aci = 25.0
        self.koni_menzil = 150.0
        self.menzil = 600.0
        self.secili = None
        self.tarama = 0.0
        self._noktalar: list = []
        self.setMinimumSize(150, 150)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setToolTip("Taktik radar: burnumuz yukarıda, K kuzey. Tekerlek: menzil · tıkla: hedef seç")

    def sizeHint(self):
        return QSize(300, 300)

    def heightForWidth(self, w):
        return w

    def hasHeightForWidth(self):
        return True

    def ayarla(self, adaylar: list, yon: float, secili, izler: dict | None = None):
        self.adaylar, self.yon, self.secili = adaylar, yon, secili
        self.izler = izler if izler is not None else {}
        self.update()

    def wheelEvent(self, olay):
        adim = 1.25 if olay.angleDelta().y() < 0 else 0.8
        self.menzil = min(2000.0, max(150.0, self.menzil * adim))
        self.update()

    def mousePressEvent(self, olay):
        if olay.button() != Qt.MouseButton.LeftButton:
            return
        konum = olay.position()
        en_yakin = None
        for nokta, takim in self._noktalar:
            d = math.hypot(nokta.x() - konum.x(), nokta.y() - konum.y())
            if d < 18 and (en_yakin is None or d < en_yakin[0]):
                en_yakin = (d, takim)
        if en_yakin:
            self.hedef_secildi.emit(en_yakin[1])

    def paintEvent(self, olay):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        R = min(w, h) / 2 - 8
        m = QPointF(w / 2, h / 2)
        p.fillRect(self.rect(), self.r("zemin"))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for k in (0.25, 0.5, 0.75, 1.0):
            p.setPen(QPen(self.r("halka"), 1.2 if k < 1 else 2))
            p.drawEllipse(m, R * k, R * k)
        p.setPen(QPen(self.r("halka"), 1))
        p.drawLine(QPointF(m.x(), m.y() - R), QPointF(m.x(), m.y() + R))
        p.drawLine(QPointF(m.x() - R, m.y()), QPointF(m.x() + R, m.y()))
        p.setFont(yazi_tipi(7, True))
        p.setPen(self.r("soluk"))
        for k in (0.5, 1.0):
            p.drawText(QPointF(m.x() + 14, m.y() - R * k + 11), f"{self.menzil * k:.0f} m")
        kuzey = math.radians(-self.yon)
        kn = QPointF(m.x() + (R - 9) * math.sin(kuzey), m.y() - (R - 9) * math.cos(kuzey))
        p.setPen(self.r("soluk"))
        p.setFont(yazi_tipi(7, True))
        p.drawText(QRectF(kn.x() - 8, kn.y() - 8, 16, 16), Qt.AlignmentFlag.AlignCenter, "K")
        koni_r = R * min(1.0, self.koni_menzil / self.menzil)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(self.r("koni")))
        p.drawPie(QRectF(m.x() - koni_r, m.y() - koni_r, 2 * koni_r, 2 * koni_r),
                  int((90 - self.yari_aci) * 16), int(2 * self.yari_aci * 16))
        p.setPen(QPen(self.r("zemin"), 1.5))
        p.setBrush(QBrush(self.r("vurgu")))
        p.drawPolygon(QPolygonF([QPointF(m.x(), m.y() - 11), QPointF(m.x() + 8, m.y() + 8),
                                 QPointF(m.x(), m.y() + 4), QPointF(m.x() - 8, m.y() + 8)]))
        self._noktalar = []
        for a_ in self.adaylar:
            d = a_["mesafe"]
            disarida = d > self.menzil
            oran = min(d / self.menzil, 1.0)
            aci = math.radians(a_["aci"])
            n = QPointF(m.x() + R * oran * math.sin(aci), m.y() - R * oran * math.cos(aci))
            self._noktalar.append((n, a_["takim"]))
            if a_["tehdit"]:
                c = self.r("kotu")
            elif a_["konide"]:
                c = self.r("iyi")
            elif a_["tekrar"] or a_.get("yerde"):
                c = self.r("soluk")
            else:
                c = self.r("orta")
            iz = [(id_, ia) for id_, ia in self.izler.get(a_["takim"], ()) if id_ <= self.menzil]
            if len(iz) > 1:
                p.setPen(Qt.PenStyle.NoPen)
                for i, (id_, ia) in enumerate(iz):
                    renk_iz = QColor(c)
                    renk_iz.setAlpha(int(60 + 160 * (i + 1) / len(iz)))
                    p.setBrush(QBrush(renk_iz))
                    ir = math.radians(ia)
                    p.drawEllipse(QPointF(m.x() + R * id_ / self.menzil * math.sin(ir),
                                          m.y() - R * id_ / self.menzil * math.cos(ir)), 2.3, 2.3)
            if a_["takim"] == self.secili:
                p.setPen(QPen(self.r("vurgu"), 2.5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(n, 13, 13)
            if a_["tehdit"]:
                p.setPen(QPen(self.r("kotu", 150), 1.5, Qt.PenStyle.DashLine))
                p.drawLine(n, m)
            p.save()
            p.translate(n)
            p.rotate(a_["yon"] - self.yon)
            p.setPen(QPen(self.r("zemin"), 1.2))
            p.setBrush(QBrush(c))
            boy = 6 if disarida else 8
            p.drawPolygon(QPolygonF([QPointF(0, -boy - 2), QPointF(boy * 0.8, boy), QPointF(-boy * 0.8, boy)]))
            p.restore()
            p.setPen(c)
            p.setFont(yazi_tipi(7.5, True))
            dz = a_["dz"]
            p.drawText(QPointF(n.x() + 10, n.y() - 2), f"T{a_['takim']}")
            p.setFont(yazi_tipi(7))
            p.drawText(QPointF(n.x() + 10, n.y() + 9), f"{d:.0f}m {'↑' if dz > 0 else '↓'}{abs(dz):.0f}")
        if not self.adaylar:
            p.setPen(self.r("soluk"))
            p.setFont(yazi_tipi(8.5, True))
            p.drawText(QRectF(8, 4, w - 16, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       "Rakip yok")
        p.end()


class IrtifaTermometresi(TemaliParca):
    """Pencerenin en solunda boydan boya dikey irtifa çubuğu (0 .. en yüksek irtifanın biraz üstü).
    Kırmızı bölgeler hakemin verdiği en düşük / en yüksek irtifanın dışı (şartname 7.2.2: dışında
    uçmak sınır ihlali), kesikli çizgi kamikaze dalışının en az başlama irtifası (6.2: 100 m).
    Uçağın irtifası dolu sütun ve ok: içeride yeşil, sınıra yaklaşınca sarı, dışında kırmızı.
    Üstte sayısal değer; çentikler 10 m'de bir (50 m'de uzun)."""

    GENISLIK = 56

    def __init__(self, parent=None):
        super().__init__(parent)
        self.irtifa = None
        self.en_dusuk = 30.0
        self.en_yuksek = 150.0
        self.kamikaze = 100.0
        self.pay = 10.0
        self.setFixedWidth(self.GENISLIK)

    def sizeHint(self):
        return QSize(self.GENISLIK, 400)

    def minimumSizeHint(self):
        return QSize(self.GENISLIK, 160)

    def ayarla(self, irtifa):
        irtifa = None if irtifa is None else round(float(irtifa), 1)
        if irtifa != self.irtifa:
            self.irtifa = irtifa
            self.update()

    def seviye(self) -> str:
        h = self.irtifa
        if h is None:
            return ""
        if h < self.en_dusuk or h > self.en_yuksek:
            return "kotu"
        if h < self.en_dusuk + self.pay or h > self.en_yuksek - self.pay:
            return "orta"
        return "iyi"

    def paintEvent(self, olay):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QPen(self.r("kenar"), 1))
        p.setBrush(QBrush(self.r("panel")))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 6, 6)
        seviye = self.seviye()
        p.setPen(self.r("soluk"))
        p.setFont(yazi_tipi(7, True))
        p.drawText(QRectF(0, 3, w, 12), Qt.AlignmentFlag.AlignCenter, "İRT m")
        p.setPen(self.r(seviye) if seviye else self.r("soluk"))
        p.setFont(yazi_tipi(12, True))
        p.drawText(QRectF(0, 15, w, 22), Qt.AlignmentFlag.AlignCenter,
                   "—" if self.irtifa is None else f"{self.irtifa:.0f}")
        ust_sinir = max(self.en_yuksek * 1.2, (self.irtifa or 0) + 10)
        ust, alt = 48.0, h - 10.0
        if alt - ust < 40:
            p.end()
            return
        tup = QRectF(w - 20, ust, 11, alt - ust)

        def y_of(m):
            return alt - max(0.0, min(m, ust_sinir)) / ust_sinir * (alt - ust)

        kirmizi = self.r("kotu", 90)
        p.fillRect(QRectF(tup.left(), y_of(ust_sinir), tup.width(), y_of(self.en_yuksek) - y_of(ust_sinir)), kirmizi)
        p.fillRect(QRectF(tup.left(), y_of(self.en_dusuk), tup.width(), alt - y_of(self.en_dusuk)), kirmizi)
        p.setPen(QPen(self.r("soluk"), 1))
        m = 0
        while m <= ust_sinir:
            y = y_of(m)
            uzun = m % 50 == 0
            p.drawLine(QPointF(tup.left() - (6 if uzun else 3), y), QPointF(tup.left(), y))
            m += 10
        p.setPen(QPen(self.r("kenar"), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(tup)
        if self.irtifa is not None:
            renk_ = self.r(seviye or "soluk")
            p.fillRect(QRectF(tup.left() + 2, y_of(self.irtifa), tup.width() - 4, alt - y_of(self.irtifa)),
                       self.r(seviye or "soluk", 150))
            y = y_of(self.irtifa)
            p.setPen(QPen(self.r("zemin"), 1))
            p.setBrush(QBrush(renk_))
            p.drawPolygon(QPolygonF([QPointF(tup.left() - 1, y), QPointF(tup.left() - 10, y - 6),
                                     QPointF(tup.left() - 10, y + 6)]))
        p.setFont(yazi_tipi(7, True))
        # Kamikaze çizgisi "K" ile yazılır: yerdeyken mor "100" kalkış / hedef irtifası sanılıyordu
        for deger, renk_ad, kesikli, on in ((self.en_yuksek, "kotu", False, ""), (self.kamikaze, "mor", True, "K"),
                                            (self.en_dusuk, "kotu", False, "")):
            y = y_of(deger)
            p.setPen(QPen(self.r(renk_ad), 1.5, Qt.PenStyle.DashLine if kesikli else Qt.PenStyle.SolidLine))
            p.drawLine(QPointF(tup.left() - 2, y), QPointF(tup.right() + 2, y))
            p.setPen(self.r(renk_ad))
            p.drawText(QRectF(0, y - 7, tup.left() - 10, 14), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       f"{on}{deger:.0f}")
        p.end()


class UcakSagligi(TemaliParca):
    """EKF ve titreşim (QGC / MP'deki "EKF" ve "Vibe" göstergeleri). Her öğe: renkli nokta, ad,
    kısa durum, eşik çizgili çubuk; ayrıntı ipucunda. yatay=True: öğeler yan yana tek satırda.
    satirlar: [(ad, durum, (üst sınır, (sarı, kırmızı)))]; durum core/ucak_sagligi.py'den."""

    SATIR = 24
    YATAY_OGE = 220

    def __init__(self, parent=None):
        super().__init__(parent)
        self.satirlar: list = []
        self._kutular: list = []
        self.yatay = False
        self.setMouseTracking(True)

    def _adet(self) -> int:
        return max(1, len(self.satirlar) or 2)

    def sizeHint(self):
        if self.yatay:
            return QSize(self._adet() * self.YATAY_OGE, 30)
        return QSize(300, self._adet() * self.SATIR + 4)

    def minimumSizeHint(self):
        if self.yatay:
            return QSize(self._adet() * 150, 28)
        return QSize(200, self._adet() * self.SATIR + 4)

    def ayarla(self, satirlar: list):
        def anahtar(liste):
            return [(ad, d.get("seviye"), d.get("yazi"), None if d.get("deger") is None else round(d["deger"], 2))
                    for ad, d, _o in liste]
        eski = anahtar(self.satirlar)
        self.satirlar = list(satirlar)
        if anahtar(self.satirlar) != eski:
            self.updateGeometry()
            self.update()

    def paintEvent(self, olay):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._kutular = []
        fm = QFontMetrics(yazi_tipi(8.5, True))
        fm_ad = QFontMetrics(yazi_tipi(8))
        adet = len(self.satirlar)
        for i, (ad, d, (ust_sinir, (sari, kirmizi))) in enumerate(self.satirlar):
            if self.yatay:
                genislik = self.width() / max(1, adet)
                kutu = QRectF(i * genislik, 0, genislik - 10, self.height())
            else:
                kutu = QRectF(0, 2 + i * self.SATIR, self.width(), self.SATIR)
            self._kutular.append((kutu, f"{ad}: {d.get('yazi', '')}\n{d.get('ipucu', '')}"))
            seviye = d.get("seviye") or ""
            x0, orta = kutu.left(), kutu.center().y()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(self.r(seviye) if seviye else self.r("soluk")))
            p.drawEllipse(QPointF(x0 + 7, orta), 4, 4)
            p.setPen(self.r("soluk"))
            p.setFont(yazi_tipi(8))
            ad_g = fm_ad.horizontalAdvance(ad) + 8
            p.drawText(QRectF(x0 + 16, kutu.top(), ad_g, kutu.height()),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, ad)
            yazi_x = x0 + 16 + max(ad_g, 0 if self.yatay else 64)
            yazi = d.get("yazi", "")
            p.setPen(self.r(seviye) if seviye in ("orta", "kotu") else self.r("yazi"))
            p.setFont(yazi_tipi(8.5, True))
            yazi_g = min(fm.horizontalAdvance(yazi) + 2, int(kutu.width() * 0.5))
            p.drawText(QRectF(yazi_x, kutu.top(), yazi_g, kutu.height()),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       fm.elidedText(yazi, Qt.TextElideMode.ElideRight, yazi_g))
            sol, sag = yazi_x + yazi_g + 8, kutu.right() - 4
            if sag - sol < 30:
                continue
            cubuk = QRectF(sol, orta - 4, sag - sol, 8)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(self.r("halka")))
            p.drawRoundedRect(cubuk, 3, 3)
            deger = d.get("deger")
            if deger is not None:
                oran = max(0.0, min(1.0, deger / ust_sinir))
                p.setBrush(QBrush(self.r(seviye or "soluk")))
                p.drawRoundedRect(QRectF(cubuk.left(), cubuk.top(), max(3.0, cubuk.width() * oran), cubuk.height()), 3, 3)
            p.setPen(QPen(self.r("soluk"), 1))
            for esik in (sari, kirmizi):
                x = cubuk.left() + cubuk.width() * esik / ust_sinir
                p.drawLine(QPointF(x, cubuk.top() - 2), QPointF(x, cubuk.bottom() + 2))
        p.end()

    def mouseMoveEvent(self, olay):
        nokta = olay.position()
        for kutu, metin in self._kutular:
            if kutu.contains(nokta):
                QToolTip.showText(olay.globalPosition().toPoint(), metin, self)
                return
        QToolTip.hideText()


class PuanPanosu(TemaliParca):
    """core/skor_tahmini.py'nin kalemlerini yan yana çip olarak çizer; toplam hemen yanlarında.
    Sorunsuz kalem (puanı 0, uyarısız) soluk; puan getiren ya da sorunlu kalem renkli."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.kalemler: list = []
        self.toplam = 0.0
        self._kutular: list = []
        self.setMinimumHeight(40)
        self.setMouseTracking(True)

    def sizeHint(self):
        return QSize(900, 42)

    def ayarla(self, kalemler: list, toplam: float):
        anahtar = [(k.ad, k.deger, k.puan, k.seviye) for k in kalemler]
        if anahtar != [(k.ad, k.deger, k.puan, k.seviye) for k in self.kalemler] or toplam != self.toplam:
            self.kalemler, self.toplam = kalemler, toplam
            self.update()

    def paintEvent(self, olay):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h = self.height() - 6
        fm_ad, fm_d = QFontMetrics(yazi_tipi(7.5, True)), QFontMetrics(yazi_tipi(9, True))
        toplam_yazi = f"{self.toplam:+.0f}"
        tw = max(fm_d.horizontalAdvance(toplam_yazi), fm_ad.horizontalAdvance("TAHMİNİ PUAN")) + 22

        def genislik(k):
            puan = "" if k.puan == 0 else f" {k.puan:+.0f}"
            return max(fm_ad.horizontalAdvance(k.ad.upper()), fm_d.horizontalAdvance(k.deger + puan)) + 18

        sinir = self.width() - tw - 10
        gosterilen = list(self.kalemler)
        while gosterilen and sum(genislik(k) + 6 for k in gosterilen) > sinir:
            notr = [k for k in gosterilen if k.puan == 0 and k.seviye not in ("orta", "kotu")]
            gosterilen.remove(notr[-1] if notr else gosterilen[-1])
        self._kutular = []
        x = 2.0
        for k in gosterilen:
            puan = "" if k.puan == 0 else f" {k.puan:+.0f}"
            w = genislik(k)
            kutu = QRectF(x, 3, w, h)
            seviye = k.seviye if k.seviye in ("iyi", "orta", "kotu") else ""
            notr = not seviye and k.puan == 0
            p.setPen(QPen(self.r(seviye) if seviye else self.r("kenar"), 1.6 if seviye else 1))
            p.setBrush(QBrush(self.r(seviye, 38) if seviye else (self.r("zemin") if notr else self.r("panel"))))
            p.drawRoundedRect(kutu, 6, 6)
            p.setFont(yazi_tipi(7.5, True))
            p.setPen(self.r("soluk"))
            p.drawText(QRectF(x + 9, 5, w - 12, h * 0.42), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       k.ad.upper())
            p.setFont(yazi_tipi(9, True))
            p.setPen(self.r(seviye) if seviye else (self.r("soluk") if notr else self.r("yazi")))
            p.drawText(QRectF(x + 9, 3 + h * 0.4, w - 12, h * 0.58),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, k.deger + puan)
            self._kutular.append((kutu, f"{k.ad}: {k.deger}{puan}\n{k.ipucu}"))
            x += w + 6
        tk = QRectF(x + 4, 3, tw, h)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(self.r("vurgu")))
        p.drawRoundedRect(tk, 6, 6)
        p.setPen(QColor("#0b0b0d") if self.gece else QColor("#ffffff"))
        p.setFont(yazi_tipi(7, True))
        p.drawText(QRectF(tk.left(), tk.top() + 2, tk.width(), h * 0.4), Qt.AlignmentFlag.AlignCenter, "TAHMİNİ PUAN")
        p.setFont(yazi_tipi(11, True))
        p.drawText(QRectF(tk.left(), tk.top() + h * 0.36, tk.width(), h * 0.62), Qt.AlignmentFlag.AlignCenter,
                   toplam_yazi)
        dokum = "\n".join(f"{k.ad}: {k.deger}" + (f"  {k.puan:+.0f}" if k.puan else "") for k in self.kalemler)
        self._kutular.append((tk, "Tahmini toplam (hakem puanı değildir)" + (f"\n\n{dokum}" if dokum else "")))
        p.end()

    def mouseMoveEvent(self, olay):
        for kutu, metin in self._kutular:
            if kutu.contains(olay.position()):
                QToolTip.showText(olay.globalPosition().toPoint(), metin, self)
                return
        QToolTip.hideText()


OLAY_TURLERI = {"kilit": "iyi", "hss": "kotu", "sinir": "kotu", "kamikaze": "mor", "mod": "vurgu",
                "uyari": "orta", "baglanti": "soluk", "bilgi": "soluk"}


def olay_turu(seviye: str, metin: str) -> str | None:
    """Olay kaydı satırından şeride düşecek olayın türü (None = şeride koyma)."""
    m = metin.lower()
    if "kilitlenme" in m and ("bildirildi" in m or "kaydı" in m or "tamam" in m):
        return "kilit"
    if "hss" in m and ("ihlal" in m or "içine girdi" in m):
        return "hss"
    if "sınır" in m and "ihlal" in m:
        return "sinir"
    if "kamikaze" in m and ("dalış" in m or "bildirildi" in m or "tamamlandı" in m):
        return "kamikaze"
    if m.startswith("mavlink:"):
        return "baglanti"
    if seviye == "hata":
        return "uyari"
    return None


class OlaySeridi(TemaliParca):
    """Müsabaka süresi ve olaylar. Solda 15 dakikadan geriye sayan süre (şartname 6.1.6: 15 dk;
    süre bitmeden inen takımın puanı geçersiz). Sağda 0'-15' zaman çizelgesi: olaylar renkli
    işaret, HSS'lerin açık olduğu aralıklar kırmızı bant, 15' çizgisi.
    Süre kalkışta kendiliğinden başlar. Resmî süre hakemin talimatıyla başladığı için şeride çift
    tıklayınca o anda yeniden başlar."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.olaylar: list = []
        self.baslangic = time.monotonic()
        self.sure_baslangic = None
        self.musabaka_sn = 15 * 60
        self.hss_araliklari: list = []
        self.setMinimumHeight(30)
        self.setMouseTracking(True)
        self.setToolTip("Müsabaka süresi kalkışta başlar · çift tık: süreyi şimdi başlat (hakem talimatı)")
        self._noktalar: list = []
        zamanlayici = QTimer(self)
        zamanlayici.timeout.connect(self.update)
        zamanlayici.start(500)

    def sizeHint(self):
        return QSize(900, 32)

    def sifirla(self):
        self.olaylar = []
        self.baslangic = time.monotonic()
        self.sure_baslangic = None
        self.hss_araliklari = [[self.baslangic, None]] if self.hss_acik else []
        self.update()

    def sureyi_baslat(self, zaman: float | None = None):
        self.sure_baslangic = time.monotonic() if zaman is None else zaman
        self.update()

    @property
    def hss_acik(self) -> bool:
        return bool(self.hss_araliklari) and self.hss_araliklari[-1][1] is None

    def hss_durumu(self, acik: bool, zaman: float | None = None):
        zaman = time.monotonic() if zaman is None else zaman
        if acik and not self.hss_acik:
            self.hss_araliklari.append([zaman, None])
        elif not acik and self.hss_acik:
            self.hss_araliklari[-1][1] = zaman
        self.update()

    def kalan_sn(self, simdi: float | None = None) -> float | None:
        if self.sure_baslangic is None:
            return None
        simdi = time.monotonic() if simdi is None else simdi
        return self.musabaka_sn - (simdi - self.sure_baslangic)

    def ekle(self, tur: str, metin: str, zaman: float | None = None):
        self.olaylar.append((zaman if zaman is not None else time.monotonic(), tur, metin))
        if len(self.olaylar) > 600:
            self.olaylar = self.olaylar[-600:]
        self.update()

    def mouseDoubleClickEvent(self, olay):
        self.sureyi_baslat()

    def paintEvent(self, olay):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        simdi = time.monotonic()
        bas = self.sure_baslangic if self.sure_baslangic is not None else self.baslangic
        aralik = max(simdi - bas, float(self.musabaka_sn))
        kalan = self.kalan_sn(simdi)
        if kalan is None:
            yazi, seviye = f"{int(self.musabaka_sn // 60):02d}:{int(self.musabaka_sn % 60):02d}", "soluk"
        elif kalan >= 0:
            yazi = f"{int(kalan // 60):02d}:{int(kalan % 60):02d}"
            seviye = "orta" if kalan <= 120 else "yazi"
        else:
            asim = -kalan
            yazi, seviye = f"+{int(asim // 60):02d}:{int(asim % 60):02d}", "iyi"
        p.setFont(yazi_tipi(7, True))
        p.setPen(self.r("soluk"))
        p.drawText(QRectF(4, 1, 60, h * 0.42), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "SÜRE DOLDU" if kalan is not None and kalan < 0 else "KALAN SÜRE")
        p.setFont(yazi_tipi(11, True))
        p.setPen(self.r(seviye))
        p.drawText(QRectF(4, h * 0.36, 70, h * 0.64), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, yazi)
        sol, sag = 84.0, w - 8.0
        orta = h / 2 + 3

        def x_of(t):
            return sol + (t - bas) / aralik * (sag - sol)

        for hb, hs in self.hss_araliklari:
            x1, x2 = max(sol, x_of(hb)), min(sag, x_of(hs if hs is not None else simdi))
            if x2 > x1:
                p.fillRect(QRectF(x1, orta - 7, max(2.0, x2 - x1), 14), self.r("kotu", 60))
        p.setPen(QPen(self.r("kenar"), 2))
        p.drawLine(QPointF(sol, orta), QPointF(sag, orta))
        p.setFont(yazi_tipi(6.5))
        dk = 0
        while dk * 60 <= aralik:
            x = x_of(bas + dk * 60)
            p.setPen(QPen(self.r("kenar"), 1))
            p.drawLine(QPointF(x, orta - 3), QPointF(x, orta + 3))
            if dk % 5 == 0:
                p.setPen(self.r("soluk"))
                p.drawText(QPointF(x + 2 if x + 22 < w else x - 18, h - 1), f"{dk}'")
            dk += 1
        x15 = x_of(bas + self.musabaka_sn)
        p.setPen(QPen(self.r("iyi"), 2, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(x15, 2), QPointF(x15, h - 2))
        self._noktalar = []
        for t, tur, metin in self.olaylar:
            if t < bas:
                continue
            x = x_of(t)
            c = self.r(OLAY_TURLERI.get(tur, "soluk"))
            p.setPen(QPen(self.r("zemin"), 1))
            p.setBrush(QBrush(c))
            if tur in ("kilit", "kamikaze"):
                p.drawPolygon(QPolygonF([QPointF(x, orta - 8), QPointF(x + 6, orta), QPointF(x, orta + 8),
                                         QPointF(x - 6, orta)]))
            else:
                p.drawEllipse(QPointF(x, orta), 4.5, 4.5)
            saat = time.strftime('%H:%M:%S', time.localtime(time.time() - (simdi - t)))
            self._noktalar.append((x, f"{saat}  {metin}"))
        xs = x_of(simdi)
        p.setPen(QPen(self.r("vurgu"), 2))
        p.drawLine(QPointF(xs, orta - 9), QPointF(xs, orta + 9))
        p.end()

    def mouseMoveEvent(self, olay):
        x = olay.position().x()
        yakin = [(abs(nx - x), metin) for nx, metin in self._noktalar if abs(nx - x) < 8]
        if yakin:
            yakin.sort(key=lambda a: a[0])
            QToolTip.showText(olay.globalPosition().toPoint(), "\n".join(m for _, m in yakin[:6]), self)
        else:
            QToolTip.showText(olay.globalPosition().toPoint(), self.toolTip(), self)
