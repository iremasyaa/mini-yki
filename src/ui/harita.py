import math
import os
import time
from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtNetwork import (QNetworkAccessManager, QNetworkDiskCache,
                               QNetworkReply, QNetworkRequest)
from PySide6.QtWidgets import QMenu, QWidget

import config
from core.telemetri import mesafe_m

KARO_BOYUTU = 256
MIN_ZOOM, MAX_ZOOM = 3, 19


def konumdan_dunya_pikseline(enlem: float, boylam: float, zoom: int):
    """Enlem/boylam -> o zoom seviyesindeki dünya pikseli (x, y)."""
    n = KARO_BOYUTU * (2 ** zoom)
    x = (boylam + 180.0) / 360.0 * n
    enlem = max(-85.0511, min(85.0511, enlem))
    lat_rad = math.radians(enlem)
    y = (1.0 - math.log(math.tan(lat_rad) + 1.0 / math.cos(lat_rad)) / math.pi) / 2.0 * n
    return x, y


def dunya_pikselinden_konuma(x: float, y: float, zoom: int):
    """Yukarıdaki fonksiyonun tersi: dünya pikseli -> (enlem, boylam)."""
    n = KARO_BOYUTU * (2 ** zoom)
    boylam = x / n * 360.0 - 180.0
    enlem = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * y / n))))
    return enlem, boylam


def piksel_basina_metre(enlem: float, zoom: int) -> float:
    """O enlem ve zoom'da 1 pikselin kaç metreye denk geldiği.
    (Ekvatorda zoom 0'da 1 piksel ≈ 156 km; kutuplara gidildikçe küçülür.)"""
    return 156543.03392 * math.cos(math.radians(enlem)) / (2 ** zoom)


class HaritaWidget(QWidget):
    """Uçağı, rotasını, rakipleri, HSS bölgelerini ve QR hedefini gösteren harita."""

    buraya_git_istendi = Signal(float, float)
    hss_ekle_istendi = Signal(float, float)
    takip_degisti = Signal(bool)
    hss_cizildi = Signal(float, float, float)
    hss_sil_istendi = Signal(int)
    cizim_modu_degisti = Signal(str)
    sinir_cizildi = Signal(list)
    sinir_sil_istendi = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(400, 300)
        self.setMouseTracking(True)

        self.merkez_enlem = config.HARITA_BASLANGIC_ENLEM
        self.merkez_boylam = config.HARITA_BASLANGIC_BOYLAM
        self.zoom = config.HARITA_BASLANGIC_ZOOM
        self.takip_modu = True
        self._ilk_konum_geldi = False

        self.ucak = None
        self.iz = deque(maxlen=600)
        self.ev = None
        self.hedef = None
        self.qr = None
        self.kamikaze_plani = None
        self.rakipler = []
        self.tehditler: set = set()
        self.firsatlar: set = set()
        self.hss_bolgeleri = []
        self.rota = []
        self.oneri_rota = []

        self._surukleme_noktasi = None
        self._fare_konumu = None

        self.cizim_modu = ""
        self._cizim_merkezi = None
        self._cizim_yaricap = 0.0
        self._sinir_koseleri: list = []
        self.sinir: list = []
        self.sinir_ucakta = False
        self._uyari = ("", "")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._ag = QNetworkAccessManager(self)

        onbellek = QNetworkDiskCache(self)
        onbellek.setCacheDirectory(os.path.abspath(config.HARITA_ONBELLEK_KLASORU))
        onbellek.setMaximumCacheSize(300 * 1024 * 1024)
        self._ag.setCache(onbellek)

        self._karolar: dict = {}
        self._bekleyenler: set = set()
        self._basarisizlar: dict = {}


    def ucak_guncelle(self, enlem: float, boylam: float, yonelme: float):
        self.ucak = (enlem, boylam, yonelme)

        if not self.iz or abs(self.iz[-1][0] - enlem) + abs(self.iz[-1][1] - boylam) > 3e-5:
            self.iz.append((enlem, boylam))

        if not self._ilk_konum_geldi or self.takip_modu:
            self.merkez_enlem, self.merkez_boylam = enlem, boylam
            self._ilk_konum_geldi = True
        self.update()

    def ev_ayarla(self, enlem, boylam):
        self.ev = (enlem, boylam)
        self.update()

    def hedef_ayarla(self, enlem, boylam):
        """SADECE uçak komutu kabul ettiğinde çağrılmalı (2026 ilkesi)."""
        self.hedef = (enlem, boylam)
        self.update()

    def kamikaze_ayarla(self, plan):
        if plan != self.kamikaze_plani:
            self.kamikaze_plani = plan
            self.update()

    def qr_ayarla(self, enlem, boylam):
        self.qr = (enlem, boylam)
        self.update()

    def rakipler_ayarla(self, rakipler: list):
        self.rakipler = rakipler
        self.update()

    def rakip_durumu_ayarla(self, tehditler: set, firsatlar: set):
        """Hangi rakip bize kilitlenebilir (tehdit), hangisine biz kilitlenebiliriz (fırsat)."""
        if (tehditler, firsatlar) != (self.tehditler, self.firsatlar):
            self.tehditler, self.firsatlar = set(tehditler), set(firsatlar)
            self.update()

    def _koni_ciz(self, p: QPainter, nokta: QPointF, yon: float, enlem: float, renk: QColor):
        """Uçağın burnundan ileri bakan kamera konisi (pasta dilimi şekli).
        Qt'de açı 0 = saat 3 yönü ve saat yönünün TERSİ pozitif; pusulada 0 = kuzey ve
        saat yönü pozitif. Dönüşüm: qt_açısı = 90 - pusula_açısı."""
        r = self._metre_piksel(config.RAKIP_TEHDIT_MESAFE_M, enlem)
        yari = config.RAKIP_KAMERA_YARI_ACI
        yol = QPainterPath()
        yol.moveTo(nokta)
        yol.arcTo(QRectF(nokta.x() - r, nokta.y() - r, 2 * r, 2 * r), 90 - yon - yari, 2 * yari)
        yol.closeSubpath()
        p.setPen(QPen(QColor(renk.red(), renk.green(), renk.blue(), 160), 1))
        p.setBrush(QBrush(renk))
        p.drawPath(yol)

    def rota_ayarla(self, ogeler: list):
        """Uçakta yüklü olan rota. SADECE uçaktan indirildiğinde ya da uçak bir
        yüklemeyi kabul ettiğinde çağrılmalı (2026 ilkesi: ekranda gördüğün = uçaktaki)."""
        self.rota = list(ogeler)
        self.update()

    def oneri_rota_ayarla(self, ogeler: list):
        """Hesaplanan kaçış rotası: kesikli yeşil çizgiyle 'öneri' olarak gösterilir."""
        self.oneri_rota = list(ogeler)
        self.update()

    def hss_ayarla(self, bolgeler: list):
        self.hss_bolgeleri = bolgeler
        self.update()

    def cizim_modu_ayarla(self, acik: bool):
        """HSS çizim modunu aç/kapat. Komut panelindeki buton ve HSS penceresi çağırır."""
        self._mod_degistir("hss" if acik else ("" if self.cizim_modu == "hss" else self.cizim_modu))

    def sinir_cizimi_ayarla(self, acik: bool):
        """Yarışma sınırı çizim modunu aç/kapat."""
        self._mod_degistir("sinir" if acik else ("" if self.cizim_modu == "sinir" else self.cizim_modu))

    def _mod_degistir(self, mod: str):
        if self.cizim_modu == mod:
            return
        self.cizim_modu = mod
        self._cizim_merkezi = None
        self._sinir_koseleri = []
        self.setCursor(Qt.CursorShape.CrossCursor if mod else Qt.CursorShape.ArrowCursor)
        if mod:
            self.setFocus()
        self.cizim_modu_degisti.emit(mod)
        self.update()

    def uyari_ayarla(self, metin: str, seviye: str = "kotu"):
        """Haritanın üstünde renkli uyarı bandı (ör. SINIR İHLALİ). Boş metin = kaldır."""
        if self._uyari != (metin, seviye):
            self._uyari = (metin, seviye)
            self.update()

    def sinir_ayarla(self, koseler: list, ucakta: bool = False):
        """Kayıtlı yarışma sınırını göster. ucakta: uçağa yüklenip kabul edildi mi?"""
        self.sinir = [tuple(k) for k in koseler]
        self.sinir_ucakta = ucakta
        self.update()

    def izi_temizle(self):
        self.iz.clear()
        self.update()

    def takip_ayarla(self, acik: bool):
        if self.takip_modu != acik:
            self.takip_modu = acik
            self.takip_degisti.emit(acik)
            if acik and self.ucak:
                self.merkez_enlem, self.merkez_boylam = self.ucak[0], self.ucak[1]
            self.update()


    def _merkez_dunya(self):
        return konumdan_dunya_pikseline(self.merkez_enlem, self.merkez_boylam, self.zoom)

    def ekran_noktasi(self, enlem, boylam) -> QPointF:
        """(enlem, boylam) -> widget üzerindeki piksel."""
        wx, wy = konumdan_dunya_pikseline(enlem, boylam, self.zoom)
        mx, my = self._merkez_dunya()
        return QPointF(wx - mx + self.width() / 2, wy - my + self.height() / 2)

    def ekrandan_konuma(self, px, py):
        """Widget pikseli -> (enlem, boylam). Sağ tık konumunu bulmak için."""
        mx, my = self._merkez_dunya()
        return dunya_pikselinden_konuma(mx - self.width() / 2 + px,
                                        my - self.height() / 2 + py, self.zoom)


    def _karo_al(self, z, x, y):
        """Karo bellekte varsa döndürür; yoksa indirmeyi başlatır ve None döner."""
        anahtar = (z, x, y)
        if anahtar in self._karolar:
            return self._karolar[anahtar]
        if anahtar in self._bekleyenler:
            return None
        if time.monotonic() - self._basarisizlar.get(anahtar, -1e9) < 30:
            return None

        url = config.HARITA_KARO_URL.format(z=z, x=x, y=y)
        istek = QNetworkRequest(QUrl(url))
        istek.setRawHeader(b"User-Agent", config.HARITA_USER_AGENT.encode())
        istek.setAttribute(QNetworkRequest.Attribute.CacheLoadControlAttribute,
                           QNetworkRequest.CacheLoadControl.PreferCache)
        cevap = self._ag.get(istek)
        self._bekleyenler.add(anahtar)
        cevap.finished.connect(lambda c=cevap, a=anahtar: self._karo_geldi(c, a))
        return None

    def _karo_geldi(self, cevap: QNetworkReply, anahtar):
        self._bekleyenler.discard(anahtar)
        if cevap.error() == QNetworkReply.NetworkError.NoError:
            resim = QPixmap()
            if resim.loadFromData(cevap.readAll()):
                self._karolar[anahtar] = resim
                if len(self._karolar) > 400:
                    self._karolar.pop(next(iter(self._karolar)))
                self.update()
        else:
            self._basarisizlar[anahtar] = time.monotonic()
        cevap.deleteLater()


    def paintEvent(self, olay):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#1c1c20"))

        self._karolari_ciz(p)
        self._sinir_ciz(p)
        self._hss_ciz(p)
        self._rota_ciz(p)
        self._oneri_rota_ciz(p)
        self._iz_ciz(p)
        self._ev_ciz(p)
        self._kamikaze_ciz(p)
        self._qr_ciz(p)
        self._hedef_ciz(p)
        self._rakipleri_ciz(p)
        self._ucagi_ciz(p)
        self._cizim_onizleme_ciz(p)
        self._bilgi_yazilari_ciz(p)
        p.end()

    def _karolari_ciz(self, p: QPainter):
        mx, my = self._merkez_dunya()
        sol = mx - self.width() / 2
        ust = my - self.height() / 2
        n = 2 ** self.zoom

        x0, x1 = int(sol // KARO_BOYUTU), int((sol + self.width()) // KARO_BOYUTU)
        y0, y1 = int(ust // KARO_BOYUTU), int((ust + self.height()) // KARO_BOYUTU)

        izgara = QPen(QColor(255, 255, 255, 25))
        for kx in range(x0, x1 + 1):
            for ky in range(y0, y1 + 1):
                if ky < 0 or ky >= n:
                    continue
                ex = kx * KARO_BOYUTU - sol
                ey = ky * KARO_BOYUTU - ust
                resim = self._karo_al(self.zoom, kx % n, ky)
                if resim is not None:
                    p.drawPixmap(int(ex), int(ey), resim)
                else:
                    p.setPen(izgara)
                    p.drawRect(QRectF(ex, ey, KARO_BOYUTU, KARO_BOYUTU))

    def _metre_piksel(self, metre, enlem):
        return metre / piksel_basina_metre(enlem, self.zoom)

    def _hss_ciz(self, p: QPainter):
        """Hava savunma bölgeleri: sunucudan gelenler kırmızı, elle eklenenler
        sarı (ekibin arayüzündeki gibi) yarı saydam daireler."""
        for b in self.hss_bolgeleri:
            if b.get("kaynak") == "elle":
                p.setPen(QPen(QColor("#e3b341"), 2))
                p.setBrush(QBrush(QColor(240, 200, 40, 80)))
            else:
                p.setPen(QPen(QColor("#ff5b52"), 2))
                p.setBrush(QBrush(QColor(255, 91, 82, 70)))
            merkez = self.ekran_noktasi(b["enlem"], b["boylam"])
            r = self._metre_piksel(b["yaricap"], b["enlem"])
            p.drawEllipse(merkez, r, r)
            p.drawText(merkez + QPointF(-14, 4), "HSS")

    def _sinir_ciz(self, p: QPainter):
        """Yarışma sınırı: DIŞARISI karartılır, kenar kalın kesikli çizgi.
        ARES kırmızısı; kesikli = sadece arayüzde (uçağa yüklenmedi), düz = uçakta yüklü ve aktif
        (rotadaki gibi: taslak kesikli, uçaktaki düz)."""
        if len(self.sinir) < 3:
            return
        cokgen = QPolygonF([self.ekran_noktasi(e, b) for e, b in self.sinir])
        disari = QPainterPath()
        disari.setFillRule(Qt.FillRule.OddEvenFill)
        disari.addRect(QRectF(self.rect()))
        disari.addPolygon(cokgen)
        p.fillPath(disari, QColor(0, 0, 0, 90))
        renk = QColor("#ff3b52")
        cizgi = Qt.PenStyle.SolidLine if self.sinir_ucakta else Qt.PenStyle.DashLine
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0, 150), 5, cizgi))
        p.drawPolygon(cokgen)
        p.setPen(QPen(renk, 3, cizgi))
        p.drawPolygon(cokgen)
        p.setFont(QFont("Arial", 8, QFont.Weight.Bold))
        for i, nokta in enumerate(cokgen):
            p.setPen(QPen(Qt.GlobalColor.white, 1.5))
            p.setBrush(QBrush(renk))
            p.drawEllipse(nokta, 8, 8)
            p.setPen(Qt.GlobalColor.white)
            p.drawText(QRectF(nokta.x() - 8, nokta.y() - 8, 16, 16), Qt.AlignmentFlag.AlignCenter, str(i + 1))

    def _cizim_onizleme_ciz(self, p: QPainter):
        """Çizim modundayken: üstte talimat bandı + çizilen şeklin önizlemesi.
        Çizim yokken: varsa sınır uyarısı bandı."""
        if not self.cizim_modu:
            metin, seviye = self._uyari
            if metin:
                p.fillRect(QRectF(0, 0, self.width(), 28),
                           QColor(220, 40, 40, 230) if seviye == "kotu" else QColor(227, 179, 65, 230))
                p.setPen(Qt.GlobalColor.white if seviye == "kotu" else Qt.GlobalColor.black)
                p.setFont(QFont("Arial", 10, QFont.Weight.Bold))
                p.drawText(QRectF(0, 0, self.width(), 28), Qt.AlignmentFlag.AlignCenter, metin)
            return
        if self.cizim_modu == "sinir":
            metin = (f"YARIŞMA SINIRI ÇİZİMİ  —  köşelere sırayla tıkla "
                     f"({len(self._sinir_koseleri)}/4)   |   Esc / sağ tık: iptal")
        else:
            metin = "HSS ÇİZİM MODU  —  merkeze bas, yarıçap için sürükle, bırak   |   Esc / sağ tık: çık"
        p.fillRect(QRectF(0, 0, self.width(), 26), QColor(210, 31, 60, 225))
        p.setPen(Qt.GlobalColor.white)
        p.setFont(QFont("Arial", 9, QFont.Weight.Bold))
        p.drawText(QRectF(0, 0, self.width(), 26), Qt.AlignmentFlag.AlignCenter, metin)

        if self.cizim_modu == "sinir":
            noktalar = [self.ekran_noktasi(e, b) for e, b in self._sinir_koseleri]
            if self._fare_konumu and noktalar:
                noktalar.append(self.ekran_noktasi(*self._fare_konumu))
            p.setPen(QPen(QColor("#ff3b52"), 2, Qt.PenStyle.DashLine))
            p.setBrush(QBrush(QColor(255, 59, 82, 40)))
            if len(noktalar) >= 3:
                p.drawPolygon(QPolygonF(noktalar))
            elif len(noktalar) == 2:
                p.drawLine(noktalar[0], noktalar[1])
            p.setBrush(QBrush(QColor("#ff3b52")))
            for nokta in noktalar[:len(self._sinir_koseleri)]:
                p.drawEllipse(nokta, 5, 5)
            return

        if self._cizim_merkezi is None:
            return
        enlem, boylam = self._cizim_merkezi
        merkez = self.ekran_noktasi(enlem, boylam)
        r = self._metre_piksel(self._cizim_yaricap, enlem)
        kalem = QPen(QColor("#e3b341"), 2, Qt.PenStyle.DashLine)
        p.setPen(kalem)
        p.setBrush(QBrush(QColor(240, 200, 40, 60)))
        p.drawEllipse(merkez, r, r)
        p.drawLine(merkez, merkez + QPointF(r, 0))
        p.setBrush(QBrush(QColor("#e3b341")))
        p.drawEllipse(merkez, 3, 3)
        metin = f"R = {self._cizim_yaricap:.0f} m"
        kutu = QRectF(merkez.x() + r / 2 - 40, merkez.y() - 24, 80, 18)
        p.fillRect(kutu, QColor(0, 0, 0, 170))
        p.setPen(Qt.GlobalColor.white)
        p.drawText(kutu, Qt.AlignmentFlag.AlignCenter, metin)

    def _hss_bul(self, px: float, py: float) -> int:
        """Ekrandaki (px, py) noktası hangi HSS dairesinin içinde? Sıra no ya da -1."""
        for i in range(len(self.hss_bolgeleri) - 1, -1, -1):
            b = self.hss_bolgeleri[i]
            m = self.ekran_noktasi(b["enlem"], b["boylam"])
            if math.hypot(px - m.x(), py - m.y()) <= self._metre_piksel(b["yaricap"], b["enlem"]):
                return i
        return -1

    @staticmethod
    def _konumlu(ogeler):
        """Rotadaki, haritada çizilebilecek (konumu olan) öğeler. 0 = ev, atlanır."""
        return [o for o in ogeler[1:] if not (o["enlem"] == 0 and o["boylam"] == 0)]

    def _rota_ciz(self, p: QPainter):
        """Uçaktaki görev rotası (ARES teması): koyu haleli beyaz çizgi + numaralı siyah iğneler
        (beyaz kenar: uydu görüntüsünde de seçilir). Kaçış noktaları küçük yeşil noktalar."""
        noktalar = self._konumlu(self.rota)
        if not noktalar:
            return
        cizgi = QPolygonF([self.ekran_noktasi(o["enlem"], o["boylam"]) for o in noktalar])
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0, 140), 4.5))
        p.drawPolyline(cizgi)
        p.setPen(QPen(QColor(255, 255, 255, 235), 2))
        p.drawPolyline(cizgi)
        p.setFont(QFont("Arial", 8, QFont.Weight.Bold))
        for o in noktalar:
            n = self.ekran_noktasi(o["enlem"], o["boylam"])
            if o.get("kacis"):
                p.setPen(QPen(Qt.GlobalColor.white, 1))
                p.setBrush(QBrush(QColor("#2ea043")))
                p.drawEllipse(n, 4, 4)
                continue
            p.setPen(QPen(Qt.GlobalColor.white, 1.8))
            p.setBrush(QBrush(QColor("#0e0e10")))
            p.drawPolygon(QPolygonF([n, n + QPointF(-5, -10), n + QPointF(5, -10)]))
            p.drawEllipse(n + QPointF(0, -15), 8, 8)
            p.setPen(Qt.GlobalColor.white)
            p.drawText(QRectF(n.x() - 8, n.y() - 23, 16, 16), Qt.AlignmentFlag.AlignCenter, str(o["seq"]))

    def _oneri_rota_ciz(self, p: QPainter):
        """Hesaplanmış ama uçağa yüklenmemiş kaçış rotası: kalın, kesikli yeşil."""
        noktalar = self._konumlu(self.oneri_rota)
        if len(noktalar) < 2:
            return
        p.setPen(QPen(QColor(46, 160, 67, 230), 3, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolyline(QPolygonF([self.ekran_noktasi(o["enlem"], o["boylam"]) for o in noktalar]))
        p.setPen(QPen(QColor("#2ea043"), 1))
        p.setBrush(QBrush(QColor(46, 160, 67, 160)))
        for o in noktalar:
            if o.get("kacis"):
                p.drawEllipse(self.ekran_noktasi(o["enlem"], o["boylam"]), 4, 4)

    def _iz_ciz(self, p: QPainter):
        if len(self.iz) < 2:
            return
        p.setPen(QPen(QColor(232, 54, 79, 190), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolyline(QPolygonF([self.ekran_noktasi(e, b) for e, b in self.iz]))

    def _ev_ciz(self, p: QPainter):
        if not self.ev:
            return
        n = self.ekran_noktasi(*self.ev)
        p.setPen(QPen(Qt.GlobalColor.white, 2))
        p.setBrush(QBrush(QColor("#2e7d32")))
        p.drawEllipse(n, 10, 10)
        p.setFont(QFont("Arial", 9, QFont.Weight.Bold))
        p.drawText(QRectF(n.x() - 10, n.y() - 10, 20, 20), Qt.AlignmentFlag.AlignCenter, "H")

    def _kamikaze_ciz(self, p: QPainter):
        """(S2.2) Kamikaze planı: hizalanma → QR → çıkış ekseni (mor kesikli) ve aşama noktaları."""
        plan = self.kamikaze_plani
        if not plan:
            return
        a, d, q, c = (self.ekran_noktasi(*plan[k]) for k in ("hizalanma", "dalis", "qr", "cikis"))
        p.setPen(QPen(QColor(224, 64, 251, 220), 2.5, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolyline(QPolygonF([a, q, c]))
        yaklasma = plan.get("yaklasma") or []
        if yaklasma and self.ucak:
            noktalar = [self.ekran_noktasi(self.ucak[0], self.ucak[1])] + [self.ekran_noktasi(*n) for n in yaklasma]
            p.setPen(QPen(QColor(224, 64, 251, 140), 1.5, Qt.PenStyle.DotLine))
            p.drawPolyline(QPolygonF(noktalar))
        p.setFont(QFont("Arial", 8, QFont.Weight.Bold))
        for nokta, yazi in ((a, "1 HİZALANMA"), (d, "2 DALIŞ"), (c, "3 ÇIKIŞ")):
            p.setPen(QPen(Qt.GlobalColor.white, 1.5))
            p.setBrush(QBrush(QColor(224, 64, 251)))
            p.drawEllipse(nokta, 5, 5)
            p.setPen(QColor(224, 64, 251))
            p.drawText(QRectF(nokta.x() + 8, nokta.y() - 8, 110, 16), Qt.AlignmentFlag.AlignLeft, yazi)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(q.x() - 130, q.y() + 14, 260, 16), Qt.AlignmentFlag.AlignCenter,
                   f"KAMİKAZE: {plan['asama']}")

    def _qr_ciz(self, p: QPainter):
        if not self.qr:
            return
        n = self.ekran_noktasi(*self.qr)
        p.setPen(QPen(Qt.GlobalColor.white, 2))
        p.setBrush(QBrush(QColor("#7b1fa2")))
        p.drawRect(QRectF(n.x() - 11, n.y() - 11, 22, 22))
        p.setFont(QFont("Arial", 8, QFont.Weight.Bold))
        p.drawText(QRectF(n.x() - 11, n.y() - 11, 22, 22), Qt.AlignmentFlag.AlignCenter, "QR")

    def _hedef_ciz(self, p: QPainter):
        """Uçağın KABUL ETTİĞİ hedef: yeşil nişangah + uçaktan hedefe kesikli çizgi."""
        if not self.hedef:
            return
        n = self.ekran_noktasi(*self.hedef)
        if self.ucak:
            p.setPen(QPen(QColor(0, 230, 118, 160), 1.5, Qt.PenStyle.DashLine))
            p.drawLine(self.ekran_noktasi(self.ucak[0], self.ucak[1]), n)
        p.setPen(QPen(QColor("#00e676"), 2.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(n, 12, 12)
        p.drawLine(n + QPointF(-18, 0), n + QPointF(-6, 0))
        p.drawLine(n + QPointF(6, 0), n + QPointF(18, 0))
        p.drawLine(n + QPointF(0, -18), n + QPointF(0, -6))
        p.drawLine(n + QPointF(0, 6), n + QPointF(0, 18))

    def _ucak_sekli(self, boyut: float) -> QPolygonF:
        """Burnu YUKARI bakan basit bir uçak silüeti (merkez = 0,0)."""
        s = boyut
        return QPolygonF([
            QPointF(0, -s), QPointF(s * 0.15, -s * 0.3), QPointF(s, s * 0.1),
            QPointF(s * 0.15, s * 0.15), QPointF(s * 0.12, s * 0.6), QPointF(s * 0.4, s * 0.85),
            QPointF(-s * 0.4, s * 0.85), QPointF(-s * 0.12, s * 0.6), QPointF(-s * 0.15, s * 0.15),
            QPointF(-s, s * 0.1), QPointF(-s * 0.15, -s * 0.3),
        ])

    def _ciz_dondurulmus(self, p: QPainter, nokta: QPointF, yonelme: float, sekil: QPolygonF):
        """Şekli verilen noktaya taşı ve yönelme açısı kadar döndürerek çiz.
        save/restore: koordinat sistemini değiştirip sonra eski haline döndürür."""
        p.save()
        p.translate(nokta)
        p.rotate(yonelme)
        p.drawPolygon(sekil)
        p.restore()

    def _rakipleri_ciz(self, p: QPainter):
        p.setFont(QFont("Arial", 8, QFont.Weight.Bold))
        for r in self.rakipler:
            try:
                n = self.ekran_noktasi(r["iha_enlem"], r["iha_boylam"])
            except (KeyError, TypeError):
                continue
            no = r.get("takim_numarasi")
            tehdit = no in self.tehditler
            self._koni_ciz(p, n, float(r.get("iha_yonelme", 0)), r["iha_enlem"],
                           QColor(255, 60, 60, 80) if tehdit else QColor(200, 200, 200, 28))
            if no in self.firsatlar:
                p.setPen(QPen(QColor("#3fb950"), 3))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(n, 15, 15)
            p.setPen(QPen(Qt.GlobalColor.black, 1))
            p.setBrush(QBrush(QColor("#ff9800")))
            self._ciz_dondurulmus(p, n, float(r.get("iha_yonelme", 0)), self._ucak_sekli(11))
            p.setPen(QPen(QColor("#ffcc80")))
            p.drawText(n + QPointF(12, -6), f"T{r.get('takim_numarasi', '?')}  {r.get('iha_irtifa', 0):.0f}m")

    def _ucagi_ciz(self, p: QPainter):
        if not self.ucak:
            return
        enlem, boylam, yonelme = self.ucak
        n = self.ekran_noktasi(enlem, boylam)
        if self.rakipler:
            self._koni_ciz(p, n, yonelme, enlem, QColor(255, 255, 255, 36))
        p.setPen(QPen(Qt.GlobalColor.black, 1.5))
        p.setBrush(QBrush(QColor("#ffffff")))
        self._ciz_dondurulmus(p, n, yonelme, self._ucak_sekli(16))

    def _bilgi_yazilari_ciz(self, p: QPainter):
        p.setFont(QFont("Arial", 8))
        metin = f"zoom {self.zoom}"
        if self._fare_konumu:
            metin = f"{self._fare_konumu[0]:.6f}, {self._fare_konumu[1]:.6f}   |   " + metin
        if self.takip_modu:
            metin += "   |   TAKİP AÇIK"
        p.fillRect(QRectF(0, self.height() - 18, 360, 18), QColor(0, 0, 0, 140))
        p.setPen(Qt.GlobalColor.white)
        p.drawText(QPointF(6, self.height() - 5), metin)
        atif = "© OpenStreetMap katkıcıları"
        p.fillRect(QRectF(self.width() - 165, self.height() - 18, 165, 18), QColor(255, 255, 255, 170))
        p.setPen(Qt.GlobalColor.black)
        p.drawText(QPointF(self.width() - 160, self.height() - 5), atif)


    def mousePressEvent(self, olay):
        if olay.button() == Qt.MouseButton.LeftButton:
            if self.cizim_modu == "sinir":
                k = olay.position()
                self._sinir_koseleri.append(self.ekrandan_konuma(k.x(), k.y()))
                if len(self._sinir_koseleri) == 4:
                    koseler = list(self._sinir_koseleri)
                    self._mod_degistir("")
                    self.sinir_cizildi.emit(koseler)
                self.update()
                return
            if self.cizim_modu == "hss":
                k = olay.position()
                self._cizim_merkezi = self.ekrandan_konuma(k.x(), k.y())
                self._cizim_yaricap = 0.0
                self.update()
                return
            self._surukleme_noktasi = olay.position()

    def mouseMoveEvent(self, olay):
        konum = olay.position()
        self._fare_konumu = self.ekrandan_konuma(konum.x(), konum.y())
        if self.cizim_modu == "sinir":
            self.update()
            return
        if self.cizim_modu == "hss" and self._cizim_merkezi is not None:
            self._cizim_yaricap = mesafe_m(*self._cizim_merkezi, *self._fare_konumu)
            self.update()
            return
        if self._surukleme_noktasi is not None:
            dx = konum.x() - self._surukleme_noktasi.x()
            dy = konum.y() - self._surukleme_noktasi.y()
            self._surukleme_noktasi = konum
            mx, my = self._merkez_dunya()
            self.merkez_enlem, self.merkez_boylam = dunya_pikselinden_konuma(mx - dx, my - dy, self.zoom)
            self.takip_ayarla(False)
        self.update()

    def mouseReleaseEvent(self, olay):
        self._surukleme_noktasi = None
        if self.cizim_modu == "hss" and self._cizim_merkezi is not None and olay.button() == Qt.MouseButton.LeftButton:
            enlem, boylam = self._cizim_merkezi
            yaricap = self._cizim_yaricap if self._cizim_yaricap >= 10 else config.HSS_VARSAYILAN_YARICAP_M
            self._cizim_merkezi = None
            self.hss_cizildi.emit(enlem, boylam, round(yaricap))
            self.update()

    def keyPressEvent(self, olay):
        if olay.key() == Qt.Key.Key_Escape and self.cizim_modu:
            self._mod_degistir("")
        else:
            super().keyPressEvent(olay)

    def wheelEvent(self, olay):
        adim = 1 if olay.angleDelta().y() > 0 else -1
        yeni = max(MIN_ZOOM, min(MAX_ZOOM, self.zoom + adim))
        if yeni != self.zoom:
            self.zoom = yeni
            self.update()

    def _ek_menu_eylemleri(self, menu, enlem: float, boylam: float) -> dict:
        """Alt sınıflar sağ tık menüsüne eylem ekler: {QAction: çağrılacak fonksiyon}."""
        return {}

    def contextMenuEvent(self, olay):
        """Sağ tık menüsü."""
        if self.cizim_modu:
            self._mod_degistir("")
            return
        enlem, boylam = self.ekrandan_konuma(olay.pos().x(), olay.pos().y())
        menu = QMenu(self)
        git = menu.addAction(f"✈  Buraya git  ({enlem:.5f}, {boylam:.5f})")
        ekler = self._ek_menu_eylemleri(menu, enlem, boylam)
        menu.addSeparator()
        hss = menu.addAction("Buraya HSS bölgesi ekle…")
        ciz = menu.addAction("HSS bölgesi çiz (tıkla-sürükle)")
        sinir_ciz = menu.addAction("Yarışma sınırını çiz (4 köşe)")
        sinir_sil = menu.addAction("Yarışma sınırını sil") if self.sinir else None
        sil = None
        bolge_no = self._hss_bul(olay.pos().x(), olay.pos().y())
        if bolge_no >= 0:
            b = self.hss_bolgeleri[bolge_no]
            sil = menu.addAction(f"✘  Bu HSS bölgesini sil  ({b.get('kaynak', 'elle')}, {b['yaricap']:.0f} m)")
        ortala = menu.addAction("Haritayı buraya ortala")
        menu.addSeparator()
        iz = menu.addAction("Uçuş izini temizle")
        secilen = menu.exec(olay.globalPos())

        if secilen is not None and secilen in ekler:
            ekler[secilen]()
        elif secilen == git:
            self.buraya_git_istendi.emit(enlem, boylam)
        elif secilen == hss:
            self.hss_ekle_istendi.emit(enlem, boylam)
        elif secilen == ciz:
            self.cizim_modu_ayarla(True)
        elif secilen == sinir_ciz:
            self.sinir_cizimi_ayarla(True)
        elif sinir_sil is not None and secilen == sinir_sil:
            self.sinir_sil_istendi.emit()
        elif sil is not None and secilen == sil:
            self.hss_sil_istendi.emit(bolge_no)
        elif secilen == ortala:
            self.takip_ayarla(False)
            self.merkez_enlem, self.merkez_boylam = enlem, boylam
            self.update()
        elif secilen == iz:
            self.izi_temizle()
