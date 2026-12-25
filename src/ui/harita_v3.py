import math
import re
import sqlite3
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtNetwork import QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QMenu

import config
from core.gorev_dosyasi import (DO_LAND_START, INIS_MESAFE_EN_AZ, INIS_MESAFE_EN_COK, NAV_LAND, NAV_LOITER_TO_ALT,
                                NAV_TAKEOFF, konumlu_mu, nokta_kaydir, yon_ve_mesafe)
from ui.gorunum_v3 import KalinRessam, kalin_cizen
from ui.harita import MAX_ZOOM, MIN_ZOOM, HaritaWidget, dunya_pikselinden_konuma, konumdan_dunya_pikseline

HARITA_KAYNAKLARI = {
    "osm": {"ad": "Sokak haritası (OpenStreetMap)",
            "url": config.HARITA_KARO_URL,
            "atif": "© OpenStreetMap katkıcıları"},
    "uydu": {"ad": "Uydu görüntüsü (Esri World Imagery)",
             "url": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
             "atif": "Görüntü © Esri, Maxar, Earthstar Geographics"},
}

RENK_TASLAK = QColor("#ffffff")
RENK_OGE = {NAV_TAKEOFF: QColor("#2ea043"), NAV_LAND: QColor("#f85149"), NAV_LOITER_TO_ALT: QColor("#a371f7")}


class HaritaWidgetV3(HaritaWidget):
    KENAR = 10

    taslak_nokta_istendi = Signal(float, float)
    taslak_degisti = Signal()
    taslak_degisecek = Signal()
    taslak_secildi = Signal(int)
    taslak_sil_istendi = Signal(int)
    rota_modu_degisti = Signal(bool)
    nokta_atla_istendi = Signal(int)
    inis_secildi = Signal(float, float, float, float)
    inis_secimi_degisti = Signal(int)
    inis_secimi_istendi = Signal(float, float)
    inis_noktasi_istendi = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rota_modu = False
        self.taslak: list = []
        self.taslak_secili = -1
        self.gecerli_sira = -1
        self._tutulan = -1
        self._basilan = None
        self._tutma_noktasi = None
        self._suruklendi = False
        self._takip_onceki = False
        self.inis_secimi = 0
        self._inis_temas = None
        self._inis_ayar = (40.0, 80.0)
        self._inis_takip_onceki = False
        self.kaynak = "osm"
        self._mbtiles = None
        self._mbtiles_atif = ""
        self.cizgi_carpani = 1.0
        self.vurgulu_takim = None


    def rota_modu_ayarla(self, acik: bool):
        if acik == self.rota_modu:
            return
        if acik:
            self._mod_degistir("")
            self.inis_secimi_bitir()
        self.rota_modu = acik
        self._tutulan, self._basilan, self._suruklendi = -1, None, False
        if acik:
            self._takip_onceki = self.takip_modu
            self.takip_ayarla(False)
        elif self._takip_onceki:
            self._takip_onceki = False
            self.takip_ayarla(True)
        self.setCursor(Qt.CursorShape.CrossCursor if acik else Qt.CursorShape.ArrowCursor)
        if acik:
            self.setFocus()
        self.rota_modu_degisti.emit(acik)
        self.update()

    def _mod_degistir(self, mod: str):
        if mod and self.rota_modu:
            self.rota_modu_ayarla(False)
        if mod:
            self.inis_secimi_bitir()
        super()._mod_degistir(mod)

    def inis_secimi_baslat(self, irtifa: float, yaricap: float, temas: tuple | None = None):
        """İnişi fareyle seç: önce temas noktasına (tekerin piste değeceği yer), sonra uçağın
        daire çizip alçalacağı yere tıklanır. İniş yönü = daireden temas noktasına; mesafe =
        aralarındaki uzaklık. temas verilirse (sağ tık 'İnişi buraya koy') doğrudan 2. adımdan başlar."""
        self.rota_modu_ayarla(False)
        self._mod_degistir("")
        if not self.inis_secimi:
            self._inis_takip_onceki = self.takip_modu
            self.takip_ayarla(False)
        self._inis_ayar = (float(irtifa), float(yaricap))
        self._inis_temas = tuple(temas) if temas else None
        self._basilan = None
        self.inis_secimi = 2 if temas else 1
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setFocus()
        self.inis_secimi_degisti.emit(self.inis_secimi)
        self.update()

    def inis_secimi_bitir(self):
        """Seçim tamamlandı ya da vazgeçildi (Esc / sağ tık)."""
        if not self.inis_secimi:
            return
        self.inis_secimi, self._inis_temas, self._basilan = 0, None, None
        self.setCursor(Qt.CursorShape.ArrowCursor)
        if self._inis_takip_onceki:
            self._inis_takip_onceki = False
            self.takip_ayarla(True)
        self.inis_secimi_degisti.emit(0)
        self.update()

    def _inis_hesap(self, enlem: float, boylam: float):
        """İmleç (enlem, boylam) dairenin yeriyse: (iniş yönü, mesafe, dairenin merkezi, sınırlandı mı).
        Mesafe penceredeki sınırlara çekilir (150–3000 m); önizleme de bunu gösterir."""
        yon, mesafe = yon_ve_mesafe(enlem, boylam, *self._inis_temas)
        sinirli = min(max(mesafe, INIS_MESAFE_EN_AZ), INIS_MESAFE_EN_COK)
        daire = nokta_kaydir(*self._inis_temas, (yon + 180.0) % 360.0, sinirli)
        return yon, sinirli, daire, abs(sinirli - mesafe) > 0.5

    def _inis_tiklandi(self, enlem: float, boylam: float):
        if self.inis_secimi == 1:
            self._inis_temas = (enlem, boylam)
            self.inis_secimi = 2
            self.inis_secimi_degisti.emit(2)
            self.update()
            return
        yon, mesafe, _daire, _ = self._inis_hesap(enlem, boylam)
        temas = self._inis_temas
        self.inis_secimi_bitir()
        self.inis_secildi.emit(temas[0], temas[1], yon, mesafe)

    def gecerli_sira_ayarla(self, sira: int):
        if sira != self.gecerli_sira:
            self.gecerli_sira = sira
            self.update()

    def gorunur_mu(self, enlem: float, boylam: float) -> bool:
        n = self.ekran_noktasi(enlem, boylam)
        return 0 <= n.x() <= self.width() and 0 <= n.y() <= self.height()

    def merkeze_al(self, enlem: float, boylam: float):
        """Haritayı bu noktaya kaydır (takip kapanır: yoksa harita hemen uçağa geri döner)."""
        self.takip_ayarla(False)
        self.merkez_enlem, self.merkez_boylam = enlem, boylam
        self.update()

    def sigdir(self, noktalar: list, kenar_px: int = 60, en_yakin: int = 17):
        """Verilen (enlem, boylam) noktalarının hepsi ekrana sığsın: merkez ve zoom ayarlanır."""
        if not noktalar:
            return
        gen, yuk = max(self.width() - 2 * kenar_px, 100), max(self.height() - 2 * kenar_px, 100)
        zoom = MIN_ZOOM
        for z in range(min(MAX_ZOOM, en_yakin), MIN_ZOOM - 1, -1):
            xs, ys = zip(*(konumdan_dunya_pikseline(e, b, z) for e, b in noktalar), strict=True)
            if max(xs) - min(xs) <= gen and max(ys) - min(ys) <= yuk:
                zoom = z
                break
        xs, ys = zip(*(konumdan_dunya_pikseline(e, b, zoom) for e, b in noktalar), strict=True)
        self.zoom = zoom
        self.merkeze_al(*dunya_pikselinden_konuma((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, zoom))

    def kaynak_ayarla(self, kaynak: str):
        if kaynak not in HARITA_KAYNAKLARI:
            return
        self._mbtiles_kapat()
        self.kaynak = kaynak
        self._karolari_unut()

    def mbtiles_ac(self, yol: str) -> str:
        """Çevrimdışı harita dosyasını aç. Açıklama döndürür; okunamazsa ValueError."""
        try:
            bag = sqlite3.connect(Path(yol).resolve().as_uri() + "?mode=ro", uri=True)
            bag.execute("SELECT zoom_level, tile_column, tile_row, tile_data FROM tiles LIMIT 1").fetchall()
        except sqlite3.Error as hata:
            raise ValueError(f"Harita dosyası okunamadı ({hata}). .mbtiles dosyası mı?") from None
        try:
            meta = {str(a): str(d) for a, d in bag.execute("SELECT name, value FROM metadata").fetchall()}
        except sqlite3.Error:
            meta = {}
        self._mbtiles_kapat()
        self._mbtiles = bag
        self.kaynak = "dosya"
        self._mbtiles_atif = re.sub(r"<[^>]+>", "", meta.get("attribution", "")).strip()
        self._karolari_unut()
        return (f"{meta.get('name') or Path(yol).name} "
                f"(zoom {meta.get('minzoom', '?')}–{meta.get('maxzoom', '?')})")

    def _mbtiles_kapat(self):
        if self._mbtiles is not None:
            self._mbtiles.close()
            self._mbtiles = None

    def _karolari_unut(self):
        self._karolar.clear()
        self._basarisizlar.clear()
        self.update()


    def _karo_al(self, z, x, y):
        anahtar = (self.kaynak, z, x, y)
        if anahtar in self._karolar:
            return self._karolar[anahtar]
        if self._mbtiles is not None:
            resim = self._mbtiles_karo(z, x, y)
            if resim is not None:
                self._karolar[anahtar] = resim
                if len(self._karolar) > 400:
                    self._karolar.pop(next(iter(self._karolar)))
                return resim
        if anahtar in self._bekleyenler:
            return None
        if time.monotonic() - self._basarisizlar.get(anahtar, -1e9) < 30:
            return None
        url = HARITA_KAYNAKLARI.get(self.kaynak, HARITA_KAYNAKLARI["osm"])["url"].format(z=z, x=x, y=y)
        istek = QNetworkRequest(QUrl(url))
        istek.setRawHeader(b"User-Agent", config.HARITA_USER_AGENT.encode())
        istek.setAttribute(QNetworkRequest.Attribute.CacheLoadControlAttribute,
                           QNetworkRequest.CacheLoadControl.PreferCache)
        cevap = self._ag.get(istek)
        self._bekleyenler.add(anahtar)
        cevap.finished.connect(lambda c=cevap, a=anahtar: self._karo_geldi(c, a))
        return None

    def _mbtiles_karo(self, z, x, y):
        try:
            satir = self._mbtiles.execute(
                "SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=?",
                (z, x, (1 << z) - 1 - y)).fetchone()
        except sqlite3.Error:
            return None
        if not satir:
            return None
        resim = QPixmap()
        return resim if resim.loadFromData(bytes(satir[0])) else None

    def _karo_geldi(self, cevap, anahtar):
        if cevap.error() != QNetworkReply.NetworkError.NoError:
            onbellek = self._ag.cache()
            veri = onbellek.data(cevap.url()) if onbellek is not None else None
            if veri is not None:
                resim = QPixmap()
                if resim.loadFromData(veri.readAll()):
                    self._bekleyenler.discard(anahtar)
                    self._karolar[anahtar] = resim
                    if len(self._karolar) > 400:
                        self._karolar.pop(next(iter(self._karolar)))
                    cevap.deleteLater()
                    self.update()
                    return
        super()._karo_geldi(cevap, anahtar)

    def _atif(self) -> str:
        if self.kaynak == "dosya":
            return f"{self._mbtiles_atif or 'Çevrimdışı harita'} | © OpenStreetMap katkıcıları"
        return HARITA_KAYNAKLARI[self.kaynak]["atif"]


    def cizgi_carpani_ayarla(self, carpan: float):
        """Gündüz (gün ışığı) modu: bütün çizgiler bu kadar kat kalın. 1 = eski hâli."""
        if carpan != self.cizgi_carpani:
            self.cizgi_carpani = carpan
            self.update()

    def _ressam(self, p):
        """Çizim fonksiyonlarına verilecek ressam: gece p'nin kendisi, gündüz kalınlaştıran vekil."""
        if self.cizgi_carpani == 1.0 or isinstance(p, KalinRessam):
            return p
        return KalinRessam(p, self.cizgi_carpani)

    _sinir_ciz = kalin_cizen(HaritaWidget._sinir_ciz)
    _hss_ciz = kalin_cizen(HaritaWidget._hss_ciz)
    _rota_ciz = kalin_cizen(HaritaWidget._rota_ciz)
    _oneri_rota_ciz = kalin_cizen(HaritaWidget._oneri_rota_ciz)
    _iz_ciz = kalin_cizen(HaritaWidget._iz_ciz)
    _ev_ciz = kalin_cizen(HaritaWidget._ev_ciz)
    _kamikaze_ciz = kalin_cizen(HaritaWidget._kamikaze_ciz)
    _qr_ciz = kalin_cizen(HaritaWidget._qr_ciz)
    _hedef_ciz = kalin_cizen(HaritaWidget._hedef_ciz)
    _rakipleri_ciz = kalin_cizen(HaritaWidget._rakipleri_ciz)
    _ucagi_ciz = kalin_cizen(HaritaWidget._ucagi_ciz)
    _cizim_onizleme_ciz = kalin_cizen(HaritaWidget._cizim_onizleme_ciz)

    def paintEvent(self, olay):
        super().paintEvent(olay)
        p = self._ressam(QPainter(self))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._gecerli_nokta_ciz(p)
        self._taslak_ciz(p)
        self._vurgulu_rakip_ciz(p)
        if self.inis_secimi:
            self._inis_onizleme_ciz(p)
            self._inis_bandi_ciz(p)
        elif self.rota_modu:
            self._rota_bandi_ciz(p)
        p.end()

    def _bilgi_yazilari_ciz(self, p: QPainter):
        """Sol alt: imleç koordinatı ve zoom, ŞERİTSİZ (eski harita sabit 360 piksellik gri şerit
        çiziyordu; batarya kutusunun altından gölge gibi taşıyordu). Okunsun diye beyaz kenarlı.
        Sağ alt: harita kaynağının atıf yazısı (lisans gereği zorunlu), kutusu yazısı kadar."""
        p.setFont(QFont("Arial", 8))
        metin = f"zoom {self.zoom}"
        if self._fare_konumu:
            metin = f"{self._fare_konumu[0]:.6f}, {self._fare_konumu[1]:.6f}   |   " + metin
        if self.takip_modu:
            metin += "   |   TAKİP AÇIK"
        en_ = p.fontMetrics().horizontalAdvance(metin) + 12
        x = self.KENAR
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(10, 10, 12, 170))
        p.drawRoundedRect(QRectF(x - 6, self.height() - 19, en_, 17), 4, 4)
        p.setPen(QColor("#f2f2f2"))
        p.drawText(QPointF(x, self.height() - 6), metin)

        atif = self._atif()
        en = p.fontMetrics().horizontalAdvance(atif) + 10
        p.fillRect(QRectF(self.width() - en, self.height() - 18, en, 18), QColor(255, 255, 255, 170))
        p.setPen(Qt.GlobalColor.black)
        p.drawText(QPointF(self.width() - en + 5, self.height() - 5), atif)

    def _vurgulu_rakip_ciz(self, p: QPainter):
        """(Sürüm 4) Komuta'nın hedef listesinde seçilen rakip: çift halka ve 'HEDEF' yazısı."""
        if self.vurgulu_takim is None:
            return
        for r in self.rakipler:
            if r.get("takim_numarasi") != self.vurgulu_takim:
                continue
            try:
                n = self.ekran_noktasi(float(r["iha_enlem"]), float(r["iha_boylam"]))
            except (KeyError, TypeError, ValueError):
                return
            renk = QColor("#ffffff")
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(0, 0, 0, 160), 5))
            p.drawEllipse(n, 20, 20)
            p.setPen(QPen(renk, 2.5))
            p.drawEllipse(n, 20, 20)
            p.drawEllipse(n, 27, 27)
            self._etiket_ciz(p, n.x() + 24, n.y() - 30, f"HEDEF T{self.vurgulu_takim}")
            return

    def _gecerli_nokta_ciz(self, p: QPainter):
        """Uçağın görevde şu an gittiği nokta: ARES kırmızısı halka."""
        if self.gecerli_sira < 1:
            return
        for o in self._konumlu(self.rota):
            if o.get("seq") == self.gecerli_sira:
                n = self.ekran_noktasi(o["enlem"], o["boylam"])
                merkez = n if o.get("kacis") else n + QPointF(0, -15)
                p.setPen(QPen(QColor("#ff3b52"), 3))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(merkez, 13, 13)
                return

    def _taslak_ciz(self, p: QPainter):
        """Düzenlenen (henüz uçağa yüklenmemiş) rota: koyu haleli beyaz kesikli çizgi, numaralı beyaz daireler
        (uçaktaki rota düz çizgi ve siyah iğne: ikisi karışmaz)."""
        noktalar = [(i, o) for i, o in enumerate(self.taslak)
                    if konumlu_mu(o) and int(o["komut"]) != DO_LAND_START]
        if not noktalar:
            return
        yol = [self.ekran_noktasi(*self.ev)] if self.ev else []
        yol += [self.ekran_noktasi(o["enlem"], o["boylam"]) for _, o in noktalar]
        if len(yol) >= 2:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(0, 0, 0, 140), 4.5))
            p.drawPolyline(QPolygonF(yol))
            p.setPen(QPen(QColor(255, 255, 255, 235), 2.5, Qt.PenStyle.DashLine))
            p.drawPolyline(QPolygonF(yol))
        for i, o in noktalar:
            n = self.ekran_noktasi(o["enlem"], o["boylam"])
            komut = int(o["komut"])
            if komut == NAV_LOITER_TO_ALT:
                r = self._metre_piksel(abs(o.get("p2", 0)) or 80.0, o["enlem"])
                p.setPen(QPen(QColor(163, 113, 247, 220), 2, Qt.PenStyle.DotLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(n, r, r)
            secili = i == self.taslak_secili
            yaricap = 11 if secili else 9
            if komut in RENK_OGE:
                p.setPen(QPen(Qt.GlobalColor.white, 3 if secili else 1.5))
            else:
                p.setPen(QPen(QColor("#d21f3c") if secili else Qt.GlobalColor.black, 3 if secili else 1.5))
            p.setBrush(QBrush(RENK_OGE.get(komut, RENK_TASLAK)))
            p.drawEllipse(n, yaricap, yaricap)
            p.setFont(QFont("Arial", 8, QFont.Weight.Bold))
            p.setPen(Qt.GlobalColor.white if komut in RENK_OGE else Qt.GlobalColor.black)
            p.drawText(QRectF(n.x() - 11, n.y() - 11, 22, 22), Qt.AlignmentFlag.AlignCenter, str(i + 1))
            if komut != NAV_LAND:
                etiket = f"{o['irtifa']:.0f} m"
                p.setFont(QFont("Arial", 7))
                kutu = QRectF(n.x() + 11, n.y() - 7, p.fontMetrics().horizontalAdvance(etiket) + 6, 14)
                p.fillRect(kutu, QColor(0, 0, 0, 150))
                p.setPen(Qt.GlobalColor.white)
                p.drawText(kutu, Qt.AlignmentFlag.AlignCenter, etiket)

    def _inis_onizleme_ciz(self, p: QPainter):
        """İniş seçerken: imleçteki temas noktası; temas seçilince imleci izleyen alçalma dairesi,
        yaklaşma çizgisi, iniş yönü oku ve 'iniş yönü 88° · 500 m' yazısı (sonuç tam olarak bu)."""
        kirmizi, mor, turuncu = QColor("#f85149"), QColor(163, 113, 247, 235), QColor(255, 140, 26, 240)
        fare = self._fare_konumu
        if self.inis_secimi == 1:
            if fare:
                n = self.ekran_noktasi(*fare)
                p.setPen(QPen(Qt.GlobalColor.white, 2))
                p.setBrush(QBrush(kirmizi))
                p.drawEllipse(n, 8, 8)
                self._etiket_ciz(p, n.x() + 12, n.y() - 8, "temas noktası (teker burada piste değer)")
            return
        nt = self.ekran_noktasi(*self._inis_temas)
        if fare:
            yon, mesafe, daire, sinirli = self._inis_hesap(*fare)
            nd = self.ekran_noktasi(*daire)
            r = self._metre_piksel(self._inis_ayar[1], daire[0])
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(mor, 2.5, Qt.PenStyle.DotLine))
            p.drawEllipse(nd, r, r)
            p.setPen(QPen(turuncu, 3))
            p.drawLine(nd, nt)
            aci = math.atan2(nt.y() - nd.y(), nt.x() - nd.x())
            uc = [nt] + [QPointF(nt.x() - 16 * math.cos(aci + d), nt.y() - 16 * math.sin(aci + d))
                         for d in (0.45, -0.45)]
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(turuncu))
            p.drawPolygon(QPolygonF(uc))
            metin = f"iniş yönü {yon:.0f}° · {mesafe:.0f} m · {self._inis_ayar[0]:.0f} m'ye alçalır"
            if sinirli:
                metin += f"  (mesafe {INIS_MESAFE_EN_AZ:.0f}–{INIS_MESAFE_EN_COK:.0f} m olmalı)"
            self._etiket_ciz(p, nd.x() + r + 8, nd.y() - 8, metin)
        p.setPen(QPen(Qt.GlobalColor.white, 2))
        p.setBrush(QBrush(kirmizi))
        p.drawEllipse(nt, 8, 8)

    @staticmethod
    def _etiket_ciz(p: QPainter, x: float, y: float, metin: str):
        p.setFont(QFont("Arial", 9, QFont.Weight.Bold))
        kutu = QRectF(x, y, p.fontMetrics().horizontalAdvance(metin) + 10, 18)
        p.fillRect(kutu, QColor(0, 0, 0, 170))
        p.setPen(Qt.GlobalColor.white)
        p.drawText(kutu, Qt.AlignmentFlag.AlignCenter, metin)

    def _inis_bandi_ciz(self, p: QPainter):
        if self.inis_secimi == 1:
            metin = "İNİŞ SEÇİMİ  ·  TEMAS NOKTASI"
        else:
            metin = "İNİŞ SEÇİMİ  ·  ALÇALMA DAİRESİ"
        p.fillRect(QRectF(0, 0, self.width(), 26), QColor(210, 31, 60, 225))
        p.setPen(Qt.GlobalColor.white)
        p.setFont(QFont("Arial", 9, QFont.Weight.Bold))
        p.drawText(QRectF(0, 0, self.width(), 26), Qt.AlignmentFlag.AlignCenter, metin)

    def _rota_bandi_ciz(self, p: QPainter):
        metin = "ROTA DÜZENLEME"
        p.fillRect(QRectF(0, 0, self.width(), 26), QColor(210, 31, 60, 225))
        p.setPen(Qt.GlobalColor.white)
        p.setFont(QFont("Arial", 9, QFont.Weight.Bold))
        p.drawText(QRectF(0, 0, self.width(), 26), Qt.AlignmentFlag.AlignCenter, metin)


    def _taslak_bul(self, x: float, y: float) -> int:
        """Ekrandaki (x, y)'ye en yakın taslak noktası (13 piksel içinde) ya da -1."""
        bulunan, en_yakin = -1, 13.0
        for i, o in enumerate(self.taslak):
            if not konumlu_mu(o) or int(o["komut"]) == DO_LAND_START:
                continue
            n = self.ekran_noktasi(o["enlem"], o["boylam"])
            d = math.hypot(x - n.x(), y - n.y())
            if d < en_yakin:
                bulunan, en_yakin = i, d
        return bulunan

    def _rota_noktasi_bul(self, x: float, y: float) -> int:
        """Uçaktaki rotada (x, y)'deki noktanın sıra numarası ya da -1. İğnenin başı ya da ucu."""
        for o in reversed(self._konumlu(self.rota)):
            n = self.ekran_noktasi(o["enlem"], o["boylam"])
            bas = n if o.get("kacis") else n + QPointF(0, -15)
            if math.hypot(x - bas.x(), y - bas.y()) <= 11 or math.hypot(x - n.x(), y - n.y()) <= 6:
                return int(o.get("seq", -1))
        return -1

    def _taslak_tasi(self, i: int, enlem: float, boylam: float):
        o = self.taslak[i]
        eski = (o["enlem"], o["boylam"])
        o["enlem"], o["boylam"] = enlem, boylam
        if int(o["komut"]) == NAV_LOITER_TO_ALT and i > 0:
            onceki = self.taslak[i - 1]
            if int(onceki["komut"]) == DO_LAND_START and (onceki["enlem"], onceki["boylam"]) == eski:
                onceki["enlem"], onceki["boylam"] = enlem, boylam

    def mousePressEvent(self, olay):
        if self.inis_secimi and olay.button() == Qt.MouseButton.LeftButton:
            self._basilan = olay.position()
            super().mousePressEvent(olay)
            return
        if not self.rota_modu or olay.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(olay)
            return
        k = olay.position()
        i = self._taslak_bul(k.x(), k.y())
        if i >= 0:
            self._tutulan = i
            self._tutma_noktasi, self._suruklendi = k, False
            self.taslak_secili = i
            self.taslak_secildi.emit(i)
            self.update()
            return
        self._basilan = k
        super().mousePressEvent(olay)

    def mouseMoveEvent(self, olay):
        if self.rota_modu and self._tutulan >= 0:
            k = olay.position()
            if not self._suruklendi:
                t = self._tutma_noktasi
                if t is not None and abs(k.x() - t.x()) + abs(k.y() - t.y()) < 4:
                    return
                self._suruklendi = True
                self.taslak_degisecek.emit()
            enlem, boylam = self.ekrandan_konuma(k.x(), k.y())
            self._taslak_tasi(self._tutulan, enlem, boylam)
            self._fare_konumu = (enlem, boylam)
            self.update()
            return
        super().mouseMoveEvent(olay)

    def mouseReleaseEvent(self, olay):
        if self.inis_secimi and olay.button() == Qt.MouseButton.LeftButton:
            k, b = olay.position(), self._basilan
            self._basilan = None
            super().mouseReleaseEvent(olay)
            if b is not None and abs(k.x() - b.x()) + abs(k.y() - b.y()) < 6:
                self._inis_tiklandi(*self.ekrandan_konuma(k.x(), k.y()))
            return
        if self.rota_modu and olay.button() == Qt.MouseButton.LeftButton:
            if self._tutulan >= 0:
                self._tutulan = -1
                if self._suruklendi:
                    self._suruklendi = False
                    self.taslak_degisti.emit()
            elif self._basilan is not None:
                k = olay.position()
                if abs(k.x() - self._basilan.x()) + abs(k.y() - self._basilan.y()) < 6:
                    self.taslak_nokta_istendi.emit(*self.ekrandan_konuma(k.x(), k.y()))
            self._basilan = None
        super().mouseReleaseEvent(olay)

    def mouseDoubleClickEvent(self, olay):
        if self.rota_modu or self.inis_secimi:
            olay.accept()
            return
        super().mouseDoubleClickEvent(olay)

    def keyPressEvent(self, olay):
        if self.inis_secimi and olay.key() == Qt.Key.Key_Escape:
            self.inis_secimi_bitir()
            return
        if self.rota_modu:
            if olay.key() == Qt.Key.Key_Escape:
                self.rota_modu_ayarla(False)
                return
            if olay.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and \
                    0 <= self.taslak_secili < len(self.taslak):
                self.taslak_sil_istendi.emit(self.taslak_secili)
                return
        super().keyPressEvent(olay)

    def _ek_menu_eylemleri(self, menu, enlem: float, boylam: float) -> dict:
        """Haritanın her yerinde sağ tık: rota noktası ve iniş noktası ekleme."""
        nokta = menu.addAction("➕  Buraya rota noktası (waypoint) ekle")
        nokta.setToolTip("Rota taslağının sonuna (iniş dizisinden önce) eklenir; '⬆ Uçağa Yükle' ile gider")
        inis = menu.addAction("🛬  İniş noktasını buraya koy")
        inis_sec = menu.addAction("🛬  İniş noktası buraya, yaklaşma yönünü seç…")
        return {nokta: lambda: self.taslak_nokta_istendi.emit(enlem, boylam),
                inis: lambda: self.inis_noktasi_istendi.emit(enlem, boylam),
                inis_sec: lambda: self.inis_secimi_istendi.emit(enlem, boylam)}

    def contextMenuEvent(self, olay):
        x, y = olay.pos().x(), olay.pos().y()
        if self.inis_secimi:
            self.inis_secimi_bitir()
            return
        if self.rota_modu:
            i = self._taslak_bul(x, y)
            menu = QMenu(self)
            sil = menu.addAction(f"✘  {i + 1}. öğeyi sil") if i >= 0 else None
            ekle = menu.addAction("➕  Buraya nokta ekle") if i < 0 else None
            inis = menu.addAction("İnişi buraya koy…")
            bitir = menu.addAction("Düzenlemeyi bitir\tEsc")
            secilen = menu.exec(olay.globalPos())
            if sil is not None and secilen == sil:
                self.taslak_sil_istendi.emit(i)
            elif ekle is not None and secilen == ekle:
                self.taslak_nokta_istendi.emit(*self.ekrandan_konuma(x, y))
            elif secilen == inis:
                self.inis_secimi_istendi.emit(*self.ekrandan_konuma(x, y))
            elif secilen == bitir:
                self.rota_modu_ayarla(False)
            return
        sira = -1 if self.cizim_modu else self._rota_noktasi_bul(x, y)
        if sira >= 1:
            o = next(o for o in self.rota if o.get("seq") == sira)
            menu = QMenu(self)
            atla = menu.addAction(f"Görevi {sira}. noktadan sürdür")
            git = menu.addAction("Buraya git")
            secilen = menu.exec(olay.globalPos())
            if secilen == atla:
                self.nokta_atla_istendi.emit(sira)
            elif secilen == git:
                self.buraya_git_istendi.emit(o["enlem"], o["boylam"])
            return
        super().contextMenuEvent(olay)
