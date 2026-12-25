import os
import sys
from collections import deque
from datetime import datetime
from html import escape

from PySide6.QtCore import QEvent, QRect, Qt, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtGui import (QAction, QActionGroup, QColor, QCursor, QFont, QFontMetrics, QKeySequence, QPainter, QPen, QShortcut,
                           QTextBlockFormat, QTextCursor)
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QGraphicsOpacityEffect, QGroupBox,
                               QHBoxLayout, QLabel, QMenu, QMessageBox, QPushButton, QScrollArea, QSplitter,
                               QTabBar, QTabWidget, QTextEdit, QVBoxLayout, QWidget, QWidgetAction)

import config
from core.gorev_dosyasi import (DO_LAND_START, FRAME_GLOBAL, NAV_TAKEOFF, NAV_WAYPOINT, inis_dizisi,
                                konumlu_mu, oge, ornek_rota, rota_uzunlugu_m)
from core.rota_planlayici import rota_ihlal_ediyor_mu, rota_sinir_disinda_mi
from core.telemetri import mesafe_m
from ui.ana_pencere import AnaPencere, KisalanEtiket
from ui.baglanti_penceresi import kayitli_baglanti
from ui.gorunum_v3 import (HARITA_CIZGI_CARPANI, HUD_CIZGI_CARPANI, HUD_SAYDAMLIK, KAYIT_RENKLERI_GUNDUZ,
                           RENK_GUNDUZ, VARSAYILAN_TON, GorunumPaneli, KalinRessam, kalin_cizen, tema_qss)
from ui.harita_v3 import HARITA_KAYNAKLARI, HaritaWidgetV3
from ui.kamera_paneli import KameraPaneli
from ui.kayit_paneli import RENKLER as KAYIT_RENKLERI
from ui.kilitlenme_paneli import KilitlenmePaneli
from ui.komut_paneli import SEKME_KAMIKAZE, SEKME_ROTA, KomutPaneli
from ui.komut_paneli import SEKME_SINIR as IC_SEKME_SINIR
from ui.rota_duzenleyici import InisPenceresi, RotaPlanlayici
from ui.tekrar_paneli import TekrarPaneli
from ui.telemetri_paneli import ALANLAR, TelemetriPaneli, YapayUfuk
from ui.temalar import durum_ayarla

TEK_PENCERE_ADI = "ARES-MiniYKI-yeni-arayuz"

S_UCUS, S_GOREV, S_ROTA, S_HSS, S_SINIR, S_KAYIT = range(6)
SEKME_ADLARI = ["Uçuş", "Görev", "Rota", "HSS", "Sınır", "Kayıt"]

IC_SEKME_HEDEF = {SEKME_KAMIKAZE: S_GOREV, SEKME_ROTA: S_HSS, IC_SEKME_SINIR: S_SINIR}

UYARI_SEKMESI = {"sinir": S_SINIR, "hss": S_HSS, "kalkan": S_HSS, "rtl": S_HSS,
                 "rakip": S_UCUS, "baglanti": S_UCUS, "sure": S_UCUS, "tehdit": S_GOREV}

RENK = {"iyi": "#3fdc7f", "orta": "#f5b324", "kotu": "#ff5b52", "soluk": "#9b9ba3"}
GPS_ADI = {0: "yok", 1: "yok", 2: "2D", 3: "3D", 4: "DGPS", 5: "RTK float", 6: "RTK fix"}

TELEMETRI_ALANLARI_V3 = ["yatis", "dikilme", "hedef_irtifa", "hedef_hiz", "gaz", "enlem", "boylam",
                         "gps_saati", "rc"]
KUTU_TEMEL_ALANLAR = {"batarya", "voltaj", "gps", "uydu", "eve"}

KISAYOL_YARDIMI = (
    "F1  —  bu yardım\n"
    "F2 / Ctrl+M  —  harita ⇄ kamera (küçük pencereye çift tık da aynı)\n"
    "F3  —  küçük pencereyi gizle / göster\n"
    "F4  —  HUD'u ve telemetri kutusunu gizle / göster\n"
    "T  —  telemetri kutusunu açık tut / kapat (kutuya tıklamak da aynı;\n"
    "         fare kutunun üstünde yarım saniye durunca da açılır)\n"
    "F11  —  tam ekran\n"
    "Ctrl+1 … Ctrl+6  —  Uçuş · Görev · Rota · HSS · Sınır · Kayıt\n"
    "Rota planlama (Rota sekmesi → + Haritaya Nokta Ekle):\n"
    "         haritaya tıkla: nokta ekle · sürükle: taşı · sağ tık / Delete: sil · Esc: bitir\n"
    "Ctrl+Z  —  rota taslağında son değişikliği geri al\n"
    "Uçaktaki rotanın bir noktasına sağ tık  —  görevi o noktadan sürdür\n"
    f"{config.KISAYOLLAR.get('rtl', '')}  —  RTL   ·   {config.KISAYOLLAR.get('loiter', '')}  —  LOITER\n"
    f"{config.KISAYOLLAR.get('kamikaze_iptal', '')}  —  ACİL KURTARMA (PULL UP)\n"
    f"{config.KISAYOLLAR.get('takip', '')}  —  uçağı takip et   ·   "
    f"{config.KISAYOLLAR.get('tema', '')}  —  tema: açık / koyu (☰ Diğer'de: tema anahtarı + arka plan rengi)")


class KalanMenu(QMenu):
    """İşaretlenebilir öğeye tıklayınca KAPANMAYAN menü: telemetri kutusundaki alanlardan
    birkaçını art arda açıp kapatmak için. (Normal QMenu her tıklamada kapanır; her alan için
    menüyü baştan açmak gerekiyordu.) Dışarı tıklayınca ya da Esc'ye basınca kapanır.
    data() == "kalsin" olan düz öğeler de (ör. "Tümünü işaretle") menüyü kapatmaz."""

    @staticmethod
    def _kalsin_mi(eylem) -> bool:
        return (eylem is not None and eylem.isEnabled()
                and (eylem.isCheckable() or eylem.data() == "kalsin"))

    def mouseReleaseEvent(self, olay):
        eylem = self.activeAction()
        if not self._kalsin_mi(eylem):
            super().mouseReleaseEvent(olay)
            return
        eylem.setEnabled(False)
        super().mouseReleaseEvent(olay)
        eylem.setEnabled(True)
        eylem.trigger()

    def keyPressEvent(self, olay):
        eylem = self.activeAction()
        if olay.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and self._kalsin_mi(eylem):
            eylem.trigger()
            return
        super().keyPressEvent(olay)


class KayitPaneliV3(QTextEdit):
    """Olay kaydı (eski KayitPaneli'nin yerine; QTextEdit, çünkü satır girintisini o destekliyor).
    Dosyaya eskisi gibi yazar (milisaniyeli saat + seviye); ekranda ise:
      - saat saniyeye kadar, uzun mesajın alt satırı mesajın hizasından başlar
      - art arda gelen aynı mesaj tek satırda birleşir (×3)
    Her satırda bir sinyal yayınlar (sekmelerin altındaki satır ve okunmamış sayacı için)."""
    satir_eklendi = Signal(str, str)
    ESKI_ACILIS = "Mini YKİ (Sürüm 2) başlatıldı"
    YENI_ACILIS = "ARES YKİ başlatıldı"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        os.makedirs(config.KAYIT_KLASORU, exist_ok=True)
        self._dosya = open(os.path.join(config.KAYIT_KLASORU, datetime.now().strftime("yki_%Y%m%d_%H%M%S.log")),
                           "a", encoding="utf-8", buffering=1)
        self._gece = True
        self._satirlar = deque(maxlen=1000)
        self.setObjectName("kayitPaneli")
        self.setPlaceholderText("Kayıt yok")
        self._stil_uygula()

    def _stil_uygula(self):
        zemin, kenar = ("#0a0a0c", "#2e2e34") if self._gece else ("#ffffff", "#57606a")
        self.setStyleSheet(f"QTextEdit#kayitPaneli {{ background: {zemin}; border: 1px solid {kenar};"
                           " font-family: 'Segoe UI', 'Noto Sans', sans-serif; font-size: 9pt; }")

    def _satir_html(self, satir) -> str:
        zaman, seviye, metin, adet = satir
        renkler = KAYIT_RENKLERI if self._gece else KAYIT_RENKLERI_GUNDUZ
        renk = renkler.get(seviye, renkler["bilgi"])
        soluk = "#7d8590" if self._gece else "#57606a"
        tekrar = f' <span style="color:{soluk}">×{adet}</span>' if adet > 1 else ""
        return (f'<span style="color:{soluk}">{zaman}</span>&nbsp;&nbsp;'
                f'<span style="color:{renk}">{escape(metin)}</span>{tekrar}')

    def _satir_yaz(self, satir):
        """Satırı sona ekler. Asılı girinti: alt satırlar saatin değil mesajın hizasından başlar."""
        fm = self.fontMetrics()
        en = fm.horizontalAdvance("00:00:00") + fm.horizontalAdvance("\u00a0") * 2
        bicim = QTextBlockFormat()
        bicim.setLeftMargin(en)
        bicim.setTextIndent(-en)
        bicim.setBottomMargin(2)
        imlec = QTextCursor(self.document())
        imlec.movePosition(QTextCursor.MoveOperation.End)
        if self.document().isEmpty():
            imlec.setBlockFormat(bicim)
        else:
            imlec.insertBlock(bicim)
        imlec.insertHtml(self._satir_html(satir))
        imlec.setBlockFormat(bicim)
        if self.document().blockCount() > 1000:
            bas = QTextCursor(self.document().firstBlock())
            bas.select(QTextCursor.SelectionType.BlockUnderCursor)
            bas.movePosition(QTextCursor.MoveOperation.NextCharacter, QTextCursor.MoveMode.KeepAnchor)
            bas.removeSelectedText()
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    def _son_satiri_sil(self):
        belge = self.document()
        if belge.blockCount() <= 1:
            self.clear()
            return
        imlec = QTextCursor(belge.lastBlock())
        imlec.select(QTextCursor.SelectionType.BlockUnderCursor)
        imlec.removeSelectedText()

    def _yeniden_ciz(self):
        self.clear()
        for satir in self._satirlar:
            self._satir_yaz(satir)

    def ekle(self, seviye: str, metin: str):
        """Ekrana satır + dosyaya satır. Dosya biçimi değişmedi (milisaniye, seviye)."""
        if metin.startswith(self.ESKI_ACILIS):
            metin = self.YENI_ACILIS
        simdi = datetime.now()
        if not self._dosya.closed:
            self._dosya.write(f"{simdi.strftime('%H:%M:%S.%f')[:-3]} [{seviye.upper():6}] {metin}\n")
        zaman = simdi.strftime("%H:%M:%S")
        son = self._satirlar[-1] if self._satirlar else None
        if son is not None and son[1] == seviye and son[2] == metin:
            son[0] = zaman
            son[3] += 1
            self._son_satiri_sil()
            self._satir_yaz(son)
        else:
            satir = [zaman, seviye, metin, 1]
            self._satirlar.append(satir)
            self._satir_yaz(satir)
        self.satir_eklendi.emit(seviye, metin)

    def kapat(self):
        self._dosya.close()

    def tema_ayarla(self, gece: bool):
        if gece == self._gece:
            return
        self._gece = gece
        self._stil_uygula()
        self._yeniden_ciz()


class YapayUfukV3(YapayUfuk):
    """Eski HUD'un (yapay ufuk) aynısı. Tek fark: gündüz (gün ışığı) modunda çizgileri kalın ve
    bütün yazıları kalın çizer; parlak güneşte ince beyaz çizgiler ve ince yazılar seçilmiyordu.
    Çizim kodu eski dosyada (ui/telemetri_paneli.py) aynen duruyor: paintEvent'in çağırdığı her
    bölüm burada 'kalınlaştıran ressam' (KalinRessam) ile çağrılır. Gece modunda hiçbir şey değişmez."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cizgi_carpani = 1.0

    def cizgi_carpani_ayarla(self, carpan: float):
        if carpan != self.cizgi_carpani:
            self.cizgi_carpani = carpan
            self.update()

    def _ressam(self, p):
        if self.cizgi_carpani == 1.0 or isinstance(p, KalinRessam):
            return p
        return KalinRessam(p, self.cizgi_carpani, kalin_yazi=True)

    _ciz_ufuk = kalin_cizen(YapayUfuk._ciz_ufuk)
    _ciz_yatis_olcegi = kalin_cizen(YapayUfuk._ciz_yatis_olcegi)
    _ciz_ucak_sembolu = kalin_cizen(YapayUfuk._ciz_ucak_sembolu)
    _ciz_niyet = kalin_cizen(YapayUfuk._ciz_niyet)
    _ciz_hiz_seridi = kalin_cizen(YapayUfuk._ciz_hiz_seridi)
    _ciz_irtifa_seridi = kalin_cizen(YapayUfuk._ciz_irtifa_seridi)
    _ciz_pusula = kalin_cizen(YapayUfuk._ciz_pusula)
    _ciz_durum_satiri = kalin_cizen(YapayUfuk._ciz_durum_satiri)
    _ciz_uyarilar = kalin_cizen(YapayUfuk._ciz_uyarilar)


class TelemetriPaneliV3(TelemetriPaneli):
    """Eski telemetri panelinin aynısı; bu arayüzde EKRANDA DURMAZ. Eski kod HUD'u (self.telemetri.ufuk)
    ve güncellemeleri buradan yaptığı için nesne yaşıyor; HUD haritaya taşındı, değerler haritadaki
    telemetri kutusunda. Buradan kullanılan tek şey alan listesi: kutu büyüyünce hangi alanları
    gösterecek? Liste ayrı bir anahtarla saklanır, böylece eski arayüzün tablosu değişmez.
    HUD bu arayüzde YapayUfukV3'tür (gündüzde kalın çizer); eski kod ona aynı adla (ufuk) ulaşır."""
    ANAHTAR = "v3/telemetri_alanlar"

    def __init__(self, parent=None):
        super().__init__(parent)
        eski, self.ufuk = self.ufuk, YapayUfukV3()
        self.layout().replaceWidget(eski, self.ufuk)
        eski.deleteLater()

    def _kayitli_alanlar(self) -> list:
        deger = self._ayarlar.value(self.ANAHTAR, TELEMETRI_ALANLARI_V3)
        if isinstance(deger, str):
            deger = [deger]
        alanlar = [a for a in (deger or []) if a in ALANLAR]
        return alanlar or list(TELEMETRI_ALANLARI_V3)

    def _kaydet(self):
        self._ayarlar.setValue(self.ANAHTAR, self._alanlar)

    def alan_ac_kapa(self, anahtar: str):
        """Menüden: alan listede varsa çıkar, yoksa sona ekle; kaydet."""
        if anahtar in self._alanlar:
            self._alanlar.remove(anahtar)
        elif anahtar in ALANLAR:
            self._alanlar.append(anahtar)
        self._kaydet()
        self._tabloyu_kur()


class KameraPaneliV3(KameraPaneli):
    """Eski kamera panelinin aynısı; küçük pencereye uygun iki fark:
      - zemini opak: yoksa alttaki buton satırının arkasında harita görünüyor, satır havada
        duruyormuş gibi oluyordu
      - görüntü yokken yazı kısa: "Kamera kapalı" zaten görüntü olmadığını söylüyor; büyük
        ünlem ve "Video akışı yok" sadece gerçek bir hata varken çıkar."""
    KAPALI = "Kamera kapalı"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("kucukKamera")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("QWidget#kucukKamera { background: #000000; }")
        self.layout().setContentsMargins(4, 4, 4, 4)
        self.lbl_kayit.setStyleSheet("color:#f85149; font-weight:bold; background: transparent;")

    def _akis_yok(self, detay: str):
        self.ekran.clear()
        if detay == self.KAPALI:
            self.ekran.setText(f"<span style='font-size:11pt; color:#9aa3b0'>{self.KAPALI}</span>")
        else:
            self.ekran.setText(
                "<div style='font-size:12pt; font-weight:bold; color:#ebcb8b'>⚠ Video akışı yok</div>"
                f"<div style='font-size:9pt; color:#9aa3b0'>{escape(detay)}</div>")


class UyariSekmeCubugu(QTabBar):
    """Sorunlu sekmenin ÜSTÜNE renkli bir çizgi çizen ve sekmeyi hafifçe boyayan sekme çubuğu.
    Kırmızı (kotu) yanıp söner, sarı (orta) sabit durur. Seçili sekmede de renk kalır:
    sorun çözülene kadar kaybolmasın diye. 'sabit' kümesindeki sekmeler (Kayıt) kırmızıyken
    yanıp sönmez: okunmamış kayıt tehlike değil, yanıp sönme tehlikeli durumlara ayrıldı.
    Gündüz (gün ışığı) modunda renkler tam doygun ve üstteki şerit daha kalın."""
    RENKLER = {"kotu": QColor("#f85149"), "orta": QColor("#d29922")}
    RENKLER_GUNDUZ = {"kotu": QColor("#e60000"), "orta": QColor("#ff8c00")}
    SERIT = {True: 4, False: 6}

    def __init__(self, parent=None):
        super().__init__(parent)
        self._seviyeler: dict[int, str] = {}
        self._rozetler: dict[int, int] = {}
        self.sabit: set[int] = set()
        self._parlak = True
        self.gece = True
        self._nabiz = QTimer(self)
        self._nabiz.timeout.connect(self._nabiz_at)
        self._nabiz.start(600)

    def tema_ayarla(self, gece: bool):
        if gece != self.gece:
            self.gece = gece
            self.update()

    def seviye_ayarla(self, sira: int, seviye: str):
        if self._seviyeler.get(sira, "") == seviye:
            return
        if seviye:
            self._seviyeler[sira] = seviye
        else:
            self._seviyeler.pop(sira, None)
        self.update()

    def tabSizeHint(self, sira):
        """Sekmeler birlikte çubuğun tamamını doldursun (kaydırma oku yok). Genişlik sekme adının
        uzunluğuyla orantılı: eşit bölünce uzun adlar ("Hakem") kalın yazıyla sığmıyordu."""
        boyut = super().tabSizeHint(sira)
        ebeveyn = self.parentWidget()
        if self.count() and ebeveyn is not None:
            kalin = QFont(self.font())
            kalin.setBold(True)
            fm = QFontMetrics(kalin)
            genislikler = [fm.horizontalAdvance(self.tabText(i)) + 10 for i in range(self.count())]
            toplam = max(1, ebeveyn.width() - 4)
            boyut.setWidth(max(1, int(toplam * genislikler[sira] / max(1, sum(genislikler)))))
        return boyut

    def minimumTabSizeHint(self, sira):
        boyut = super().minimumTabSizeHint(sira)
        boyut.setWidth(10)
        return boyut

    def rozet_ayarla(self, sira: int, sayi: int):
        if self._rozetler.get(sira, 0) == sayi:
            return
        if sayi > 0:
            self._rozetler[sira] = sayi
        else:
            self._rozetler.pop(sira, None)
        self.update()

    def yanip_sonen_var(self) -> bool:
        return any(s == "kotu" and i not in self.sabit for i, s in self._seviyeler.items())

    def _nabiz_at(self):
        if self.yanip_sonen_var():
            self._parlak = not self._parlak
            self.update()
        elif not self._parlak:
            self._parlak = True
            self.update()

    def paintEvent(self, olay):
        super().paintEvent(olay)
        if not self._seviyeler and not self._rozetler:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        renkler = self.RENKLER if self.gece else self.RENKLER_GUNDUZ
        for sira, seviye in self._seviyeler.items():
            if sira >= self.count():
                continue
            r = self.tabRect(sira)
            renk = renkler.get(seviye, renkler["orta"])
            soluk = seviye == "kotu" and not self._parlak and sira not in self.sabit
            zemin = QColor("#141417") if self.gece else QColor("#ffffff")
            oran = 0.12 if soluk else 0.32
            dolgu = QColor(round(zemin.red() + (renk.red() - zemin.red()) * oran),
                           round(zemin.green() + (renk.green() - zemin.green()) * oran),
                           round(zemin.blue() + (renk.blue() - zemin.blue()) * oran))
            p.fillRect(r.adjusted(1, 1, -1, 0), dolgu)
            p.fillRect(QRect(r.left() + 1, r.top(), r.width() - 2, self.SERIT[self.gece]), renk)
            yazi_fontu = QFont(self.font())
            yazi_fontu.setBold(sira == self.currentIndex())
            p.setFont(yazi_fontu)
            p.setPen(QColor("#ffffff") if self.gece else QColor("#000000"))
            sag = 12 if sira in self._rozetler else 0
            p.drawText(r.adjusted(0, self.SERIT[self.gece] // 2, -sag, 0), Qt.AlignmentFlag.AlignCenter,
                       self.tabText(sira))
        for sira, sayi in self._rozetler.items():
            if sira >= self.count():
                continue
            r = self.tabRect(sira)
            metin = str(sayi) if sayi < 100 else "99+"
            font = QFont(self.font())
            font.setPointSizeF(6.5)
            font.setBold(True)
            p.setFont(font)
            gen = max(12, p.fontMetrics().horizontalAdvance(metin) + 6)
            kutu = QRect(r.right() - gen - 2, r.top() + 1, gen, 12)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#f85149") if self.gece else QColor("#c00000"))
            p.drawRoundedRect(kutu, 6, 6)
            p.setPen(QColor("#ffffff"))
            p.drawText(kutu, Qt.AlignmentFlag.AlignCenter, metin)
        p.end()


class UyariSekmeleri(QTabWidget):
    """Sekme çubuğu UyariSekmeCubugu olan QTabWidget. (setTabBar korumalı bir fonksiyon;
    sadece alt sınıfın içinden çağrılabiliyor, bu yüzden küçük bir sınıf yazdık.)"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cubuk = UyariSekmeCubugu(self)
        self.setTabBar(self.cubuk)

    def resizeEvent(self, olay):
        super().resizeEvent(olay)
        self.cubuk.setIconSize(self.cubuk.iconSize())

    def uyari(self, sira: int, seviye: str, aciklama: str = ""):
        self.cubuk.seviye_ayarla(sira, seviye)
        self.setTabToolTip(sira, aciklama)


class Bindirme(QLabel):
    """Haritanın (ya da büyük kameranın) üstünde duran yarı saydam yazı kutusu.
    Fareyi geçirir: altındaki haritayı sürüklemeye engel olmaz.
    Gece: koyu yarı saydam zemin, açık yazı. Gündüz (gün ışığı): BEYAZ zemin, siyah kalın ve
    büyük yazı, koyu kalın çerçeve (güneşte koyu yarı saydam kutu parlıyor, okunmuyordu)."""
    STILLER = {
        True: ("QLabel#bindirme {{ background: rgba(10, 10, 12, {zemin}); color: #f2f2f2;"
               " border: 1px solid rgba(255, 255, 255, {kenar}); border-radius: 6px; padding: 5px 9px;"
               " font-family: Consolas, 'Courier New', monospace; font-size: 10pt; }}"),
        False: ("QLabel#bindirme {{ background: rgba(255, 255, 255, {zemin}); color: #000000;"
                " border: 2px solid rgba(31, 35, 40, {kenar}); border-radius: 6px; padding: 5px 9px;"
                " font-family: Consolas, 'Courier New', monospace; font-size: 11pt; font-weight: bold; }}"),
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("bindirme")
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.gece = True
        self._stil_uygula()

    def _saydamlik(self) -> tuple:
        """(zemin, çerçeve) opaklığı 0–255."""
        return (170, 45) if self.gece else (235, 220)

    def _stil_uygula(self):
        zemin, kenar = self._saydamlik()
        self.setStyleSheet(self.STILLER[self.gece].format(zemin=zemin, kenar=kenar))

    def tema_ayarla(self, gece: bool):
        if gece == self.gece:
            return
        self.gece = gece
        self.setMinimumWidth(0)
        self._stil_uygula()
        self.adjustSize()

    def metin_ayarla(self, html: str) -> bool:
        """Metni değiştirir; kutunun boyutu değiştiyse True döner (yeniden konumlamak için)."""
        if html == self.text():
            return False
        eski = self.size()
        self.setText(html)
        self.adjustSize()
        return self.size() != eski


class TelemetriKutusu(Bindirme):
    """Haritanın sol altındaki kutu (Bindirme'nin tıklanabilen hâli).
      - normalde KÜÇÜK ve yarı saydam: batarya, GPS, eve uzaklık
      - fare üstünde yarım saniye durunca BÜYÜR ve matlaşır: seçilen bütün telemetri alanları;
        fare çekilince küçülür (bekleme: harita üstünde gezinirken yanlışlıkla açılmasın)
      - tıklayınca (ya da T) açık KALIR; tekrar tıklayınca kapanır
    İçeriği ana pencere yazar; kutu sadece "açık mı, sabit mi?" bilgisini tutar ve değişince
    durum_degisti yayınlar. Tekerlek olayını alttaki haritaya iletir (yakınlaştırma bozulmasın)."""
    durum_degisti = Signal()
    BEKLEME_MS = 500

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.acik = False
        self.sabit = False
        self.tehlike = False
        self._bekleme = QTimer(self)
        self._bekleme.setSingleShot(True)
        self._bekleme.setInterval(self.BEKLEME_MS)
        self._bekleme.timeout.connect(self._bekleme_doldu)

    def _saydamlik(self) -> tuple:
        acik = getattr(self, "acik", False)
        if self.gece:
            return (238, 90) if acik else (170, 45)
        return (250, 255) if acik else (235, 220)

    def _ayarla(self, acik: bool):
        if acik == self.acik:
            return
        self.acik = acik
        if not acik:
            self.setMinimumWidth(0)
        self._stil_uygula()
        self.durum_degisti.emit()

    def sabitle(self, sabit: bool):
        self.sabit = sabit
        self._bekleme.stop()
        self._ayarla(sabit)

    def _bekleme_doldu(self):
        self._ayarla(True)

    def tehlike_ayarla(self, var: bool):
        """Batarya ya da GPS kırmızıyken kutu kendiliğinden büyüyüp matlaşır (küçük ve saydamken
        gözden kaçmasın); sorun geçince fare üstünde değilse ve sabit değilse eski hâline döner."""
        if var == self.tehlike:
            return
        self.tehlike = var
        if var:
            self._ayarla(True)
        elif not self.sabit and not self.underMouse():
            self._ayarla(False)

    def metin_ayarla(self, html: str) -> bool:
        degisti = super().metin_ayarla(html)
        if self.acik and self.width() > self.minimumWidth():
            self.setMinimumWidth(self.width())
        return degisti

    def enterEvent(self, olay):
        super().enterEvent(olay)
        if not self.acik:
            self._bekleme.start()

    def leaveEvent(self, olay):
        super().leaveEvent(olay)
        self._bekleme.stop()
        if not self.sabit and not self.tehlike:
            self._ayarla(False)

    def hideEvent(self, olay):
        super().hideEvent(olay)
        self._bekleme.stop()
        self.tehlike = False
        if self.acik and not self.sabit:
            self.acik = False
            self.setMinimumWidth(0)
            self._stil_uygula()

    def mousePressEvent(self, olay):
        if olay.button() == Qt.MouseButton.LeftButton:
            self.sabitle(not self.sabit)
            olay.accept()
        else:
            super().mousePressEvent(olay)

    def mouseDoubleClickEvent(self, olay):
        olay.accept()

    def wheelEvent(self, olay):
        hedef = getattr(self.parent(), "birincil", None)
        if hedef is not None:
            hedef.wheelEvent(olay)


class CerceveKatmani(QWidget):
    """En üstte duran, fareyi geçiren şeffaf katman. Sadece çizgi çizer:
      - küçük pencerenin beyaz çerçevesi; fare üstüne gelince adı ve "çift tık: büyüt"
        (bu etiket hep dursaydı ekranda boşuna yer kaplıyordu)
      - kritik uyarı varken bütün görünümün çevresinde kırmızı (sarıda sarı) çerçeve
    Kenardaki renk, göz başka yerdeyken bile fark edilir (çevresel görüş).
    Gündüz (gün ışığı) modunda çerçeve daha kalın ve tam doygun renkte; küçük pencerenin
    çerçevesi beyaz yerine koyu (açık renkli haritanın üstünde beyaz çizgi seçilmiyor)."""

    def __init__(self, kutu):
        super().__init__(kutu)
        self.kutu = kutu
        self.seviye = ""
        self.vurgu = False
        self.gece = True
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def tema_ayarla(self, gece: bool):
        if gece != self.gece:
            self.gece = gece
            self.update()

    def seviye_ayarla(self, seviye: str):
        if seviye != self.seviye:
            self.seviye = seviye
            self.update()

    def vurgu_ayarla(self, var: bool):
        if var != self.vurgu:
            self.vurgu = var
            self.update()

    def paintEvent(self, olay):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        iki = self.kutu.ikincil
        if self.kutu.pip_gorunur and iki.isVisible():
            g = iki.geometry()
            if self.gece:
                p.setPen(QPen(QColor(255, 255, 255, 210), 2))
            else:
                p.setPen(QPen(QColor(0, 0, 0, 230), 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(g.adjusted(-1, -1, 1, 1))
            if self.vurgu:
                ad = "KAMERA" if self.kutu.ikincil_adi == "kamera" else "HARİTA"
                yazi = f" {ad} · çift tık: büyüt (F2) "
                en = p.fontMetrics().horizontalAdvance(yazi) + 6
                boy = p.fontMetrics().height() + 2
                kutu = QRect(g.left(), g.top() - boy - 2, en, boy)
                p.fillRect(kutu, QColor(12, 16, 22, 190) if self.gece else QColor(255, 255, 255, 245))
                p.setPen(QColor("#e6edf3") if self.gece else QColor("#000000"))
                p.drawText(kutu, Qt.AlignmentFlag.AlignCenter, yazi)
        if self.seviye:
            if self.gece:
                renk = QColor("#f85149") if self.seviye == "kotu" else QColor("#d29922")
            else:
                renk = QColor("#e60000") if self.seviye == "kotu" else QColor("#ff8c00")
            kalinlik = 4 if self.gece else 7
            p.setPen(QPen(renk, kalinlik))
            p.setBrush(Qt.BrushStyle.NoBrush)
            yari = (kalinlik + 1) // 2
            p.drawRect(self.rect().adjusted(yari, yari, -yari, -yari))
        p.end()


class GorunumKutusu(QWidget):
    """Harita ve kamerayı birlikte tutan kutu: biri BÜYÜK (birincil), öteki sağ altta KÜÇÜK.

    İki görünüm de bu kutunun çocuğudur; yer değiştirmek sadece boyut/konum değiştirmektir
    (widget'ları başka yere taşımaya gerek yok). Yazı kutusu ve HUD da bu kutunun
    çocuklarıdır ve hep birincil görünümün üstünde durur.

    HUD ve yazı kutusu iki şarta bağlı görünür: kullanıcı açık istiyor (F4) VE gösterecek
    verisi var (uçak bağlı değilken ikisi de gizli; "Bağlı değil" üst çubukta zaten yazıyor)."""
    degisti = Signal(str)
    BOSLUK = 10
    UST_PAY = 34
    ALT_PAY = 26

    def __init__(self, harita: QWidget, kamera: QWidget, parent=None):
        super().__init__(parent)
        self.gorunumler = {"harita": harita, "kamera": kamera}
        self.birincil_adi = "harita"
        self.pip_gorunur = True
        self.bindirme_gorunur = True
        self._hud_var = False
        self._bilgi_var = False
        self.hud = None
        self.hud_yani = None
        self._hud_etki = None
        self.bilgi = TelemetriKutusu(self)
        self.bilgi.hide()
        self.cerceve = CerceveKatmani(self)
        for w in self.gorunumler.values():
            w.setParent(self)
            w.installEventFilter(self)
        ekran = getattr(kamera, "ekran", None)
        if ekran is not None:
            ekran.installEventFilter(self)
        self.setMinimumSize(480, 360)

    @property
    def ikincil_adi(self) -> str:
        return "kamera" if self.birincil_adi == "harita" else "harita"

    @property
    def birincil(self) -> QWidget:
        return self.gorunumler[self.birincil_adi]

    @property
    def ikincil(self) -> QWidget:
        return self.gorunumler[self.ikincil_adi]

    def hud_ayarla(self, hud: QWidget, saydamlik: float = 0.85):
        """Yapay ufku (HUD) sağ üst köşeye yarı saydam olarak yerleştir."""
        self.hud = hud
        hud.setParent(self)
        hud.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._hud_etki = QGraphicsOpacityEffect(hud)
        hud.setGraphicsEffect(self._hud_etki)
        self.hud_saydamlik_ayarla(saydamlik)
        self._gorunurlukleri_uygula()
        self.yerlestir()

    def hud_saydamlik_ayarla(self, saydamlik: float):
        """1 = tam opak (gündüz: güneşte altındaki harita HUD'u karıştırmasın)."""
        if self._hud_etki is not None:
            self._hud_etki.setOpacity(saydamlik)
            self._hud_etki.setEnabled(saydamlik < 1.0)

    def veri_ayarla(self, hud_var: bool, bilgi_html: str):
        """Telemetri geldikçe çağrılır. HUD'un verisi var mı, yazı kutusunda ne yazacak
        ("" = gösterecek bir şey yok)? Sadece bir şey değiştiyse yerleri günceller."""
        bilgi_var = bool(bilgi_html)
        degisti = self.bilgi.metin_ayarla(bilgi_html) if bilgi_var else False
        if (hud_var, bilgi_var) != (self._hud_var, self._bilgi_var):
            self._hud_var, self._bilgi_var = hud_var, bilgi_var
            self._gorunurlukleri_uygula()
            degisti = True
        if degisti:
            self.bindirmeleri_konumla()

    def birincil_ayarla(self, ad: str):
        if ad in self.gorunumler and ad != self.birincil_adi:
            self.birincil_adi = ad
            self.yerlestir()
            self.degisti.emit(ad)

    def degistir(self):
        self.birincil_ayarla(self.ikincil_adi)

    def pip_ayarla(self, gorunur: bool):
        self.pip_gorunur = gorunur
        self.yerlestir()

    def bindirmeleri_ayarla(self, gorunur: bool):
        self.bindirme_gorunur = gorunur
        self._gorunurlukleri_uygula()
        self.yerlestir()

    def _gorunurlukleri_uygula(self):
        self.bilgi.setVisible(self.bindirme_gorunur and self._bilgi_var)
        if self.hud is not None:
            self.hud.setVisible(self.bindirme_gorunur and self._hud_var)
        if self.hud_yani is not None:
            self.hud_yani.setVisible(self.bindirme_gorunur and self._hud_var)

    @staticmethod
    def _en_az(w: QWidget) -> tuple:
        a, b = w.minimumSize(), w.minimumSizeHint()
        return max(a.width(), b.width(), 0), max(a.height(), b.height(), 0)

    def resizeEvent(self, olay):
        super().resizeEvent(olay)
        if hasattr(self, "cerceve"):
            self.yerlestir()

    def bindirmeleri_konumla(self):
        """Sadece yazı kutusunun yeri (metni değişince çağrılır, ucuz)."""
        y = self.height() - self.bilgi.height() - self.ALT_PAY
        self.bilgi.move(self.BOSLUK, max(self.UST_PAY, y))

    def yerlestir(self):
        W, H = self.width(), self.height()
        b = self.BOSLUK
        bir, iki = self.birincil, self.ikincil
        bir.setGeometry(0, 0, W, H)
        bir.show()
        bir.lower()

        pip_ust = H
        if self.pip_gorunur:
            min_en, min_boy = self._en_az(iki)
            en = min(max(int(W * 0.34), min_en), 440, max(W - 2 * b, 1))
            boy = min(max(int(en * 0.6), min_boy), max(H - self.UST_PAY - self.ALT_PAY, 1))
            x, y = W - en - b, H - boy - self.ALT_PAY
            iki.setGeometry(x, y, en, boy)
            iki.show()
            pip_ust = y
            self.cerceve.vurgu_ayarla(QRect(x, y, en, boy).contains(self.mapFromGlobal(QCursor.pos())))
        else:
            iki.hide()
            self.cerceve.vurgu_ayarla(False)

        self.bindirmeleri_konumla()
        if self.hud is not None:
            en = min(max(int(W * 0.24), 240), 340)
            boy = int(en * 0.74)
            if self.pip_gorunur and self.UST_PAY + boy + 24 > pip_ust:
                boy = max(150, pip_ust - self.UST_PAY - 24)
                en = int(boy / 0.74)
            self.hud.setGeometry(W - en - b, self.UST_PAY, en, boy)
            if self.hud_yani is not None:
                genislik = self.hud_yani.sizeHint().width()
                self.hud_yani.setGeometry(W - en - b - genislik - 4, self.UST_PAY, genislik, boy)

        for w in (self.bilgi, self.hud, self.hud_yani):
            if w is not None:
                w.raise_()
        if self.pip_gorunur:
            iki.raise_()
        self.cerceve.setGeometry(0, 0, W, H)
        self.cerceve.raise_()
        self.cerceve.update()

    def eventFilter(self, nesne, olay):
        tur = olay.type()
        iki = self.ikincil
        if self.pip_gorunur and (nesne is iki or nesne is getattr(iki, "ekran", None)):
            if tur == QEvent.Type.MouseButtonDblClick:
                self.degistir()
                return True
        if nesne is iki and tur in (QEvent.Type.Enter, QEvent.Type.Leave):
            self.cerceve.vurgu_ayarla(self.pip_gorunur and tur == QEvent.Type.Enter)
        return super().eventFilter(nesne, olay)


class SonOlaySeridi(KisalanEtiket):
    """Sekmelerin altındaki tek satır: son olay kaydı. Tıklayınca Kayıt sekmesi açılır.
    KisalanEtiket: uzun mesajlar "…" ile kısalır, paneli genişletmez (tamamı ipucunda)."""
    tiklandi = Signal()
    RENKLER = {"bilgi": "#d4d4d8", "basari": "#3fdc7f", "uyari": "#f5b324", "hata": "#ff5b52"}

    def __init__(self):
        super().__init__("")
        self.ipucu_eki = f"Son olay. Tıkla: Kayıt sekmesi (Ctrl+{S_KAYIT + 1})"
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._gece = True
        self.goster("bilgi", "Olay kaydı burada akar")

    def goster(self, seviye: str, metin: str):
        self._son = (seviye, f"{datetime.now().strftime('%H:%M:%S')}   {metin}")
        self._ciz()

    def tema_ayarla(self, gece: bool):
        self._gece = gece
        self._ciz()

    def _ciz(self):
        seviye, yazi = self._son
        renkler = self.RENKLER if self._gece else KAYIT_RENKLERI_GUNDUZ
        renk = renkler.get(seviye, renkler["bilgi"])
        self.setStyleSheet(f"color: {renk}; font-family: Consolas, 'Courier New', monospace;")
        self.setText(yazi)

    def mousePressEvent(self, olay):
        self.tiklandi.emit()
        super().mousePressEvent(olay)


class AnaPencereV3(AnaPencere):
    """Eski AnaPencere'nin bütün davranışı + yeni yerleşim.

    Miras alırken dikkat edilen kural: eski kod widget'lara self.harita, self.komut,
    self.kayit, self.lbl_mav ... adlarıyla ulaşıyor. Bu sınıf aynı adlarla AYNI (ya da
    onlardan türetilmiş) sınıflardan widget'lar oluşturur, sadece ekranda başka yerlere
    koyar. Bu yüzden bağlantı, komut ve güvenlik kodunun hiçbir satırı değişmedi."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("ARES Mini YKİ — Yeni Arayüz (Sürüm 3, deneme)")
        self._sekme_zamanlayici = QTimer(self)
        self._sekme_zamanlayici.timeout.connect(self._sekmeleri_guncelle)
        self._sekme_zamanlayici.start(1000)
        self._bindirmeleri_guncelle()


    def _arayuzu_kur(self):
        self._ic_uyarilar: dict[int, bool] = {}
        self._okunmamis = {"hata": 0, "uyari": 0}
        self._bindirme_acik = self._ayarlar.value("v3/bindirme", True, type=bool)
        self._son_tekrar = None

        merkez = QWidget()
        self.setCentralWidget(merkez)
        ana = QVBoxLayout(merkez)
        ana.setContentsMargins(6, 4, 6, 4)
        ana.setSpacing(4)
        ana.addLayout(self._ust_cubugu_kur())

        self.komut = KomutPaneli()
        self.harita = HaritaWidgetV3()
        self.kamera = KameraPaneliV3()
        self.telemetri = TelemetriPaneliV3()
        self.kilitlenme = KilitlenmePaneli()
        self.kayit = KayitPaneliV3()
        self.tekrar = TekrarPaneli()

        self.sekmeler = UyariSekmeleri()
        self.sekmeler.setUsesScrollButtons(False)
        self.sekmeler.cubuk.setExpanding(True)
        self.sekmeler.cubuk.setElideMode(Qt.TextElideMode.ElideNone)
        self.sekmeler.cubuk.setStyleSheet("QTabBar::tab { padding: 5px 2px; min-width: 0px; }")
        self.sekmeler.cubuk.sabit = {S_KAYIT}
        self._sekmeleri_kur()
        self.son_olay = SonOlaySeridi()
        self.son_olay.tiklandi.connect(lambda: self.sekmeler.setCurrentIndex(S_KAYIT))
        self.sol_panel = QWidget()
        sd = QVBoxLayout(self.sol_panel)
        sd.setContentsMargins(0, 0, 0, 0)
        sd.setSpacing(2)
        sd.addWidget(self.sekmeler, 1)
        self.son_olay.setParent(self.sol_panel)
        self.son_olay.hide()
        self.sol_panel.setMinimumWidth(320)

        self.gorunum = GorunumKutusu(self.harita, self.kamera)
        ufuk = self.telemetri.ufuk
        ufuk.setMinimumSize(200, 150)
        self.gorunum.hud_ayarla(ufuk)
        self.sag_alan = QWidget()
        od = QVBoxLayout(self.sag_alan)
        od.setContentsMargins(0, 0, 0, 0)
        od.setSpacing(2)
        od.addWidget(self.gorunum, 1)
        od.addWidget(self.tekrar)

        self.yatay = QSplitter(Qt.Orientation.Horizontal)
        self.yatay.addWidget(self.sol_panel)
        self.yatay.addWidget(self.sag_alan)
        self.yatay.setStretchFactor(0, 0)
        self.yatay.setStretchFactor(1, 1)
        self.yatay.setCollapsible(0, False)
        self.yatay.setCollapsible(1, False)
        eski = self._ayarlar.value("v3/sag_genislik", 390, type=int)
        genislik = self._ayarlar.value("v3/panel_genislik", eski, type=int)
        self.yatay.setSizes([max(320, min(genislik, 700)), 1100])
        ana.addWidget(self.yatay, 1)

        self.kayit.satir_eklendi.connect(self._kayit_eklendi)
        self.sekmeler.currentChanged.connect(self._sekme_degisti)
        self.gorunum.degisti.connect(lambda _ad: self._sekmeleri_guncelle())
        self.gorunum.bilgi.durum_degisti.connect(lambda: self._bindirmeleri_guncelle())
        self._rota_planini_bagla()
        self._harita_kaynagini_geri_yukle()

        self.gorunum.birincil_ayarla(self._ayarlar.value("v3/birincil", "harita"))
        self.gorunum.pip_ayarla(self._ayarlar.value("v3/pip", True, type=bool))
        self.gorunum.bindirmeleri_ayarla(self._bindirme_acik)
        self.act_pip.setChecked(self.gorunum.pip_gorunur)
        self.act_bindirme.setChecked(self._bindirme_acik)
        if self._ayarlar.value("v3/telemetri_sabit", False, type=bool):
            self.gorunum.bilgi.sabitle(True)
        sekme = str(self._ayarlar.value("v3/sekme_adi", "") or "")
        if sekme in SEKME_ADLARI:
            self.sekmeler.setCurrentIndex(SEKME_ADLARI.index(sekme))
        self.gorunum_paneli.ayarla(self._ayarlar.value("v3/gece", self._tema == "koyu", type=bool),
                                   self._ayarlar.value("v3/ton_ares", VARSAYILAN_TON, type=int))
        self._gorunum_uygula(kaydet=False)
        for seviye, metin in getattr(config, "PARAMETRE_UYARILARI", []):
            self.kayit.ekle(seviye, metin)
        self._tek_pencere = None
        self._baska_pencere_acik = self._tek_pencere_denetle()
        if self._baska_pencere_acik:
            self.kayit.ekle("hata", "Mini YKİ'nin başka bir penceresi zaten açık: uçağa o bağlı olduğu için bu "
                                    "pencere bağlanamaz. Eski pencereyi kapatıp burada 'MAVLink Bağlan'a basın.")
            QTimer.singleShot(400, self._ikinci_pencere_uyarisi)
        else:
            if "--baglan" in sys.argv:
                QTimer.singleShot(600, self._otomatik_baglan)
            if "--sunucu" in sys.argv:
                QTimer.singleShot(1500, self._otomatik_sunucu)

    def _otomatik_sunucu(self):
        if self.sunucu is None:
            self._sunucu_ac_kapa()
        QTimer.singleShot(8000, self._otomatik_qr)

    def _otomatik_qr(self):
        if self.sunucu is not None and self._sunucu_bagli:
            self.sunucu.qr_iste()
        elif self.sunucu is not None:
            QTimer.singleShot(4000, self._otomatik_qr)

    def _tek_pencere_denetle(self) -> bool:
        """Başka bir Mini YKİ (yeni arayüz) penceresi açık mı? Değilse bu pencere 'buradayım' der."""
        yoklama = QLocalSocket(self)
        yoklama.connectToServer(TEK_PENCERE_ADI)
        baska = bool(yoklama.waitForConnected(200))
        yoklama.abort()
        if baska:
            return True
        QLocalServer.removeServer(TEK_PENCERE_ADI)
        self._tek_pencere = QLocalServer(self)
        self._tek_pencere.listen(TEK_PENCERE_ADI)
        return False

    def _ikinci_pencere_uyarisi(self):
        QMessageBox.warning(
            self, "Mini YKİ zaten açık",
            "Mini YKİ'nin başka bir penceresi zaten açık ve uçağa (simülasyonun 5762 portuna) o bağlı.\n"
            "Simülasyon bu portu aynı anda tek programa verir; bu pencere bağlanamaz (HEARTBEAT gelmez).\n\n"
            "Görev çubuğunda iki 'ARES Mini YKİ' penceresi olmalı: eskisini kapatıp burada 'MAVLink Bağlan'a "
            "basın. Eski pencereyi bulamazsanız Görev Yöneticisi'nde (Ctrl+Shift+Esc) 'Python' işlemlerini "
            "sonlandırıp baslat_komuta.bat'ı yeniden çalıştırın.")

    def _otomatik_baglan(self):
        """Simülasyona kendiliğinden bağlan. Mission Planner (TCP 5760) ve QGroundControl (TCP 5763)
        aynı simülasyon uçağına kendi portlarından bağlanır; üçü de aynı uçağı görür.
        Kayıtlı adres simülasyonun adresi değilse (ör. gerçek uçağın seri portu) bağlanmaz."""
        if self.mav is not None:
            return
        adres, _ = kayitli_baglanti()
        if adres != config.MAVLINK_VARSAYILAN_ADRES:
            self.kayit.ekle("uyari", f"Simülasyona kendiliğinden bağlanılmadı: kayıtlı bağlantı adresi {adres}, "
                                     f"simülasyonunki {config.MAVLINK_VARSAYILAN_ADRES}. 'Ayarlar…'dan TCP, "
                                     f"127.0.0.1, 5762 seçip 'MAVLink Bağlan'a basın.")
            return
        self.kayit.ekle("bilgi", "Simülasyona bağlanılıyor: TCP 5762")
        self._mavlink_ac_kapa()

    def _ust_cubugu_kur(self) -> QHBoxLayout:
        """Üst çubuk eski arayüzdekiyle aynı widget'lar (eski kod bunlara adlarıyla ulaşıyor).
        Farklar: baştaki "MAVLink:" yazısı yok (hemen yanındaki buton zaten "MAVLink Bağlan"
        diyor) ve '☰ Diğer' menüsünde yeni görünüm seçenekleri var."""
        ust = QHBoxLayout()
        ust.setSpacing(6)
        self.lbl_adres = KisalanEtiket()
        self.lbl_adres.setObjectName("degerEtiketi")
        self.lbl_adres.ipucu_eki = "MAVLink bağlantı adresi (değiştirmek için: Ayarlar…)"
        ust.addWidget(self.lbl_adres, 1)
        self.btn_ayar = QPushButton("Ayarlar…")
        self.btn_ayar.setToolTip("Bağlantı ayarları (port, baud, sunucu adresi)")
        ust.addWidget(self.btn_ayar)
        self.btn_mav = QPushButton("MAVLink Bağlan")
        ust.addWidget(self.btn_mav)
        self.lbl_mav = KisalanEtiket("● Bağlı değil")
        durum_ayarla(self.lbl_mav, "kotu")
        ust.addWidget(self.lbl_mav, 2)
        self.lbl_link = KisalanEtiket("")
        self.lbl_link.ipucu_eki = ("Telsiz sinyali · paket kaybı · saniyede gelen mesaj.\n"
                                   "Bağlantı kopmadan ÖNCE zayıfladığını görmek için.")
        ust.addWidget(self.lbl_link, 3)
        self.lbl_sure = QLabel("")
        self.lbl_sure.setObjectName("degerEtiketi")
        self.lbl_sure.setToolTip(f"ARM'dan beri geçen süre / yarışma limiti "
                                 f"({config.UCUS_SURE_LIMITI_SN // 60:g} dk, parametreler.ini)")
        ust.addWidget(self.lbl_sure)

        ust.addSpacing(10)
        self.btn_sunucu = QPushButton("Sunucuya Bağlan")
        ust.addWidget(self.btn_sunucu)
        self.lbl_sunucu = KisalanEtiket("● Sunucu yok")
        durum_ayarla(self.lbl_sunucu, "kotu")
        ust.addWidget(self.lbl_sunucu, 2)
        self.lbl_saat = KisalanEtiket("")
        ust.addWidget(self.lbl_saat, 2)

        self.btn_kontrol = QPushButton("✓ Uçuş Öncesi Kontrol")
        ust.addWidget(self.btn_kontrol)
        self.btn_kayit = QPushButton("● Kayıt Başlat")
        self.btn_kayit.setToolTip("Telemetriyi CSV'ye, kamera açıksa görüntüyü MP4'e kaydeder")
        ust.addWidget(self.btn_kayit)

        self.btn_diger = QPushButton("☰ Diğer")
        menu = QMenu(self.btn_diger)
        self.btn_panel = menu.addAction("Harita ⇄ Kamera\tF2")
        self.act_pip = menu.addAction("Küçük pencere\tF3")
        self.act_pip.setCheckable(True)
        self.act_pip.setChecked(True)
        self.act_pip.toggled.connect(self._pip_degisti)
        self.act_bindirme = menu.addAction("HUD ve telemetri kutusu\tF4")
        self.act_bindirme.setCheckable(True)
        self.act_bindirme.setChecked(True)
        self.act_bindirme.toggled.connect(self._bindirme_degisti)
        act_telemetri = menu.addAction("Telemetri kutusunu sabitle\tT")
        act_telemetri.setToolTip("Telemetri kutusunu açık tutar / kapatır (kutuya tıklamak da aynı)")
        act_telemetri.triggered.connect(self._telemetri_kutusu_ac_kapa)
        self.menu_alanlar = KalanMenu("Telemetri alanları", menu)
        menu.addMenu(self.menu_alanlar)
        self.menu_alanlar.aboutToShow.connect(self._alan_menusunu_doldur)
        menu_harita = menu.addMenu("Harita")
        grup = QActionGroup(menu_harita)
        grup.setExclusive(True)
        self._kaynak_eylemleri = {}
        for anahtar, bilgi in HARITA_KAYNAKLARI.items():
            eylem = menu_harita.addAction(bilgi["ad"])
            eylem.setData(f"harita:{anahtar}")
            eylem.triggered.connect(lambda _=False, k=anahtar: self._harita_kaynagi(k))
            self._kaynak_eylemleri[anahtar] = eylem
        eylem = menu_harita.addAction("Çevrimdışı harita…")
        eylem.setData("harita:dosya")
        eylem.triggered.connect(self._mbtiles_sec)
        self._kaynak_eylemleri["dosya"] = eylem
        for eylem in self._kaynak_eylemleri.values():
            eylem.setCheckable(True)
            grup.addAction(eylem)
        act_tam = menu.addAction("Tam ekran\tF11")
        act_tam.triggered.connect(self._tam_ekran)
        menu.addSeparator()
        self.chk_takip = menu.addAction("Uçağı takip et")
        self.chk_takip.setCheckable(True)
        self.chk_takip.setChecked(True)
        self.btn_tekrar = menu.addAction("Uçuşu oynat…")
        self.btn_tekrar.setToolTip("Kaydedilen bir telemetri CSV'sini haritada ve HUD'da geri oynat")
        self.btn_tema = QAction("Tema", self)
        menu.addSeparator()
        self.gorunum_paneli = GorunumPaneli()
        self._ton_zamanlayici = QTimer(self)
        self._ton_zamanlayici.setSingleShot(True)
        self._ton_zamanlayici.setInterval(180)
        self._ton_zamanlayici.timeout.connect(self._gorunum_uygula)
        self.gorunum_paneli.gece_degisti.connect(lambda _g: self._gorunum_uygula())
        self.gorunum_paneli.ton_degisti.connect(lambda _t: self._ton_zamanlayici.start())
        self.gorunum_paneli.ton_secildi.connect(lambda _t: self._gorunum_uygula())
        eylem = QWidgetAction(menu)
        eylem.setDefaultWidget(self.gorunum_paneli)
        menu.addAction(eylem)
        menu.addSeparator()
        act_yardim = menu.addAction("Kısayollar\tF1")
        act_yardim.triggered.connect(self._yardim)
        self.btn_diger.setMenu(menu)
        ust.addWidget(self.btn_diger)
        self._adres_etiketini_guncelle()
        return ust

    @staticmethod
    def _kaydirilabilir(w: QWidget) -> QScrollArea:
        """Küçük ekranda sekme içeriği sığmazsa kaydırılabilsin."""
        alan = QScrollArea()
        alan.setWidget(w)
        alan.setWidgetResizable(True)
        alan.setFrameShape(QFrame.Shape.NoFrame)
        alan.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        return alan

    def _sekmeleri_kur(self):
        """Eski komut panelinin iç sekmelerini (Kamikaze, HSS/Rota, Sınır) dışarı alıp
        yeni sekmelere taşır. Panelin kendisi (Motor, ACİL KURTARMA, Uçuş Modu) Uçuş
        sekmesinde kalır. Butonların sinyalleri aynen çalışır: widget'ın yeri değişir,
        bağlantıları değişmez."""
        k = self.komut
        ic = k.sekmeler
        sayfalar = [ic.widget(i) for i in range(ic.count())]
        while ic.count():
            ic.removeTab(0)
        ic.hide()
        k.sekme_uyarisi = self._ic_sekme_uyarisi

        ucus = QWidget()
        ud = QVBoxLayout(ucus)
        ud.setContentsMargins(0, 0, 0, 0)
        self.lbl_hazir = QLabel()
        self.lbl_hazir.setWordWrap(True)
        self.lbl_hazir.setVisible(False)
        self._hazir_son = None
        ud.addWidget(self.lbl_hazir)
        ud.addWidget(k)
        self.btn_inis = QPushButton("İnişe Geç")
        self.btn_inis.setToolTip("Uçak görevdeki iniş dizisine atlar (MAV_CMD_DO_LAND_START):\n"
                                 "pistin gerisinde alçalır ve iner. İniş dizisi Rota sekmesinde\n"
                                 "'+ İniş Ekle…' ile eklenip uçağa yüklenir.")
        self.btn_inis.clicked.connect(self._inise_gec)
        ud.addWidget(self.btn_inis)
        self.kutu_uyarilar = QGroupBox("Diğer Uyarılar")
        self.kutu_uyarilar.setToolTip("En önemli uyarı haritanın üstündeki bantta yazar; burada\n"
                                      "aynı anda geçerli olan öteki uyarılar listelenir.")
        kd = QVBoxLayout(self.kutu_uyarilar)
        self.lbl_uyarilar = QLabel()
        self.lbl_uyarilar.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_uyarilar.setWordWrap(True)
        kd.addWidget(self.lbl_uyarilar)
        self.kutu_uyarilar.setVisible(False)
        ud.addWidget(self.kutu_uyarilar)
        ud.addStretch(1)

        gorev = QWidget()
        gd = QVBoxLayout(gorev)
        gd.setContentsMargins(0, 0, 0, 0)
        gd.addWidget(sayfalar[SEKME_KAMIKAZE])
        gd.addWidget(self.kilitlenme)
        gd.addStretch(1)

        rota_sayfasi = QWidget()
        rd = QVBoxLayout(rota_sayfasi)
        rd.setContentsMargins(0, 0, 0, 0)
        self.rota_plan = RotaPlanlayici()
        rd.addWidget(self.rota_plan)
        for kutu in sayfalar[SEKME_ROTA].findChildren(QGroupBox):
            if kutu.title() == "Görev Rotası":
                kutu.setTitle("Kaçış Rotası")

        self.sekmeler.addTab(self._kaydirilabilir(ucus), SEKME_ADLARI[S_UCUS])
        self.sekmeler.addTab(self._kaydirilabilir(gorev), SEKME_ADLARI[S_GOREV])
        self.sekmeler.addTab(self._kaydirilabilir(rota_sayfasi), SEKME_ADLARI[S_ROTA])
        self.sekmeler.addTab(self._kaydirilabilir(sayfalar[SEKME_ROTA]), SEKME_ADLARI[S_HSS])
        self.sekmeler.addTab(self._kaydirilabilir(sayfalar[IC_SEKME_SINIR]), SEKME_ADLARI[S_SINIR])
        self.sekmeler.addTab(self.kayit, SEKME_ADLARI[S_KAYIT])
        for sayfa in sayfalar:
            sayfa.setVisible(True)

    def _kisayollari_kur(self):
        super()._kisayollari_kur()
        eylemler = {
            "F1": self._yardim,
            "F2": self._panel_degistir,
            "F3": lambda: self.act_pip.setChecked(not self.act_pip.isChecked()),
            "F4": lambda: self.act_bindirme.setChecked(not self.act_bindirme.isChecked()),
            "T": self._telemetri_kutusu_ac_kapa,
            "F11": self._tam_ekran,
            "Ctrl+Z": self._rota_geri_al,
        }
        for i in range(len(SEKME_ADLARI)):
            eylemler[f"Ctrl+{i + 1}"] = (lambda sira=i: self.sekmeler.setCurrentIndex(sira))
        for tus, eylem in eylemler.items():
            kisayol = QShortcut(QKeySequence(tus), self)
            if tus not in ("T", "Ctrl+Z"):
                kisayol.setContext(Qt.ShortcutContext.ApplicationShortcut)
            kisayol.activated.connect(eylem)


    def _panel_degistir(self):
        """Eski arayüzde bölücüyü kaydırıyordu; burada büyük/küçük pencere yer değiştirir."""
        self.gorunum.degistir()

    def _pip_degisti(self, acik: bool):
        self.gorunum.pip_ayarla(acik)

    def _bindirme_degisti(self, acik: bool):
        self._bindirme_acik = acik
        self.gorunum.bindirmeleri_ayarla(acik)
        if acik:
            self._bindirmeleri_guncelle()
        self._sekmeleri_guncelle()

    def _telemetri_kutusu_ac_kapa(self):
        """T tuşu / menü: telemetri kutusunu açık tut ya da kapat (kutuya tıklamakla aynı)."""
        kutu = self.gorunum.bilgi
        if not kutu.sabit and not self._bindirme_acik:
            self.act_bindirme.setChecked(True)
            if not self._bindirme_acik:
                self._bindirme_degisti(True)
        kutu.sabitle(not kutu.sabit)

    def _alan_menusunu_doldur(self):
        """'☰ Diğer → Telemetri kutusundaki alanlar': işaretli alanlar kutu büyüyünce görünür."""
        m = self.menu_alanlar
        m.clear()
        for etiket, acik in (("Tümünü işaretle", True), ("Tümünü kaldır", False)):
            eylem = m.addAction(etiket)
            eylem.setData("kalsin")
            eylem.triggered.connect(lambda _=False, a=acik: self._tum_alanlar(a))
        m.addSeparator()
        self._alan_eylemleri = {}
        for anahtar, (ad, _hiz, _f) in ALANLAR.items():
            if anahtar in KUTU_TEMEL_ALANLAR:
                continue
            eylem = m.addAction(ad)
            eylem.setCheckable(True)
            eylem.setChecked(anahtar in self.telemetri._alanlar)
            self._alan_eylemleri[anahtar] = eylem
            eylem.toggled.connect(lambda _=False, k=anahtar: self._telemetri_alani_degisti(k))

    def _telemetri_alani_degisti(self, anahtar: str):
        self.telemetri.alan_ac_kapa(anahtar)
        self._bindirmeleri_guncelle()

    def _tum_alanlar(self, acik: bool):
        """Menüde 'Tümünü işaretle / kaldır'. İşaretler sinyalsiz değişir (yoksa her işaret
        alanı bir kez daha açıp kapatırdı)."""
        for anahtar, eylem in getattr(self, "_alan_eylemleri", {}).items():
            if (anahtar in self.telemetri._alanlar) != acik:
                self.telemetri.alan_ac_kapa(anahtar)
            eylem.blockSignals(True)
            eylem.setChecked(acik)
            eylem.blockSignals(False)
        self._bindirmeleri_guncelle()

    def _tema_degistir(self):
        """Ctrl+T (eski kısayol): anahtarı çevir; anahtar da modu uygular."""
        anahtar = self.gorunum_paneli.anahtar
        anahtar.setChecked(not anahtar.isChecked())

    def _gorunum_uygula(self, kaydet: bool = True):
        """Tema anahtarı / renk skalası değişince: stil sayfası + kendi çizen parçalar.
        Gündüz = gün ışığı teması: beyaz zemin, siyah kalın büyük yazı, doygun uyarı renkleri,
        haritada ve HUD'da kalın çizgi, beyaz telemetri kutusu (bkz. ui/gorunum_v3.py)."""
        self._ton_zamanlayici.stop()
        gece, ton = self.gorunum_paneli.gece(), self.gorunum_paneli.ton()
        self._tema = "koyu" if gece else "acik"
        self._gece = gece
        uygulama = QApplication.instance()
        qss = tema_qss(gece, ton)
        if uygulama is not None and uygulama.styleSheet() != qss:
            uygulama.setStyleSheet(qss)
        self.son_olay.tema_ayarla(gece)
        self.kayit.tema_ayarla(gece)
        self.sekmeler.cubuk.tema_ayarla(gece)
        self.gorunum.cerceve.tema_ayarla(gece)
        self.gorunum.bilgi.tema_ayarla(gece)
        self.gorunum.hud_saydamlik_ayarla(HUD_SAYDAMLIK[gece])
        self.telemetri.ufuk.cizgi_carpani_ayarla(HUD_CIZGI_CARPANI[gece])
        self.harita.cizgi_carpani_ayarla(HARITA_CIZGI_CARPANI[gece])
        self.rota_plan.tema_ayarla(gece)
        self._hazir_son = None
        self._hazirlik_yaz()
        self._bindirmeleri_guncelle()
        self.gorunum.bindirmeleri_konumla()
        self._sekmeleri_guncelle()
        if kaydet:
            self._ayarlar.setValue("v3/gece", gece)
            self._ayarlar.setValue("v3/ton_ares", ton)

    def _tam_ekran(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _yardim(self):
        QMessageBox.information(self, "Kısayollar (Sürüm 3)", KISAYOL_YARDIMI)


    def _hizli_guncelle(self):
        super()._hizli_guncelle()
        if self._tekrar_aktif:
            return
        v = self._telemetri_al()
        canli = self.mav is not None and v.bagli
        self.harita.gecerli_sira_ayarla(v.gorev_sira if canli and v.mod == "AUTO" else -1)
        if v.ev_var:
            self.rota_plan.ev = (v.ev_enlem, v.ev_boylam, 0.0)
        self._bindirmeleri_guncelle(v)

    def _yavas_guncelle(self):
        super()._yavas_guncelle()
        self._hazirlik_yaz()
        self._ucus_zarfini_guncelle()

    def _ucus_zarfini_guncelle(self):
        """Rota denetiminin hızı ve yatışı uçağın kendi ayarlarından: AIRSPEED_CRUISE ve
        ROLL_LIMIT_DEG (planlamada en çok GERCEKCI_YATIS_DERECE kullanılır: limite kadar
        yatmak gerçek uçakta güvenli değil). Uçak ROLL_LIMIT_DEG'i çok yüksekse bir kez uyar."""
        v = self._telemetri_al()
        r = self.rota_plan
        hiz = v.seyir_hizi_param if v.seyir_hizi_param > 0 else float(self.komut.spn_hiz.value())
        yatis = float(config.GERCEKCI_YATIS_DERECE)
        if v.yatis_limiti_param > 0:
            yatis = min(yatis, v.yatis_limiti_param)
        if abs(r.seyir_hizi - hiz) > 0.4 or abs(r.yatis_derece - yatis) > 0.4:
            r.seyir_hizi, r.yatis_derece = hiz, yatis
            r.yenile()
        if v.bagli and v.yatis_limiti_param > config.YATIS_LIMITI_UYARI_DERECE \
                and not getattr(self, "_yatis_uyarildi", False):
            self._yatis_uyarildi = True
            self.kayit.ekle("uyari", f"Uçağın yatış sınırı ROLL_LIMIT_DEG = {v.yatis_limiti_param:.0f}°: dönüşlerde "
                                     f"{v.yatis_limiti_param:.0f}°'ye kadar yatar (gerçek küçük İHA için fazla, "
                                     f"stall / irtifa kaybı riski). ☰ Diğer → 'Gerçekçi uçuş limitlerini uygula…' "
                                     f"ile {config.ONERILEN_YATIS_LIMITI_DERECE:.0f}° yapılabilir.")

    def _tekrar_kare(self, v):
        super()._tekrar_kare(v)
        self._bindirmeleri_guncelle(v)

    def _bant_guncelle(self):
        super()._bant_guncelle()
        self._sekmeleri_guncelle()

    def _ucus_suresi_izle(self, v):
        super()._ucus_suresi_izle(v)
        self.telemetri.ufuk.arm_suresi_ayarla(None)


    def _renkli(self, metin: str, durum: str = "") -> str:
        """Renkli yazı (HTML). Gece: koyu zemin renkleri; gündüz: beyaz zemin için doygun koyu renkler."""
        if not durum:
            return metin
        renkler = RENK if getattr(self, "_gece", True) else RENK_GUNDUZ
        return f"<span style='color:{renkler[durum]}'>{metin}</span>"

    def _bindirmeleri_guncelle(self, v=None):
        if not getattr(self, "_bindirme_acik", False) or not hasattr(self, "gorunum"):
            return
        if v is not None and self._tekrar_aktif:
            self._son_tekrar = v
        elif v is None:
            v = (self._son_tekrar if self._tekrar_aktif and self._son_tekrar is not None
                 else self._telemetri_al())
        canli = self.mav is not None
        hud_var = canli or self._tekrar_aktif
        veri_var = self._tekrar_aktif or (canli and v.bagli)
        if veri_var:
            self.gorunum.bilgi.tehlike_ayarla(bool(self._telemetri_uyarilari(v)))
        metin = self._bilgi_metni(v, self.gorunum.bilgi.acik) if veri_var else ""
        self.gorunum.veri_ayarla(hud_var, metin)

    def _bilgi_metni(self, v, genis: bool = False) -> str:
        """Sol alttaki telemetri kutusu.
        Küçük hâli: HUD'da ve üst çubukta OLMAYAN temel bilgiler (batarya, GPS, eve uzaklık).
        Büyük hâli (fare üstünde / tık / T): başlık + bunlar + seçilen telemetri alanları."""
        r = self._renkli
        if v.batarya_yuzde < 0:
            bat = r(f"{v.batarya_voltaj:.1f} V", "orta")
        else:
            d = ("iyi" if v.batarya_yuzde > config.BATARYA_SARI else
                 ("orta" if v.batarya_yuzde > config.BATARYA_KIRMIZI else "kotu"))
            bat = r(f"%{v.batarya_yuzde} · {v.batarya_voltaj:.1f} V", d)
        gps = r(f"{GPS_ADI.get(v.gps_fix, v.gps_fix)} · {v.uydu_sayisi} uydu",
                "iyi" if v.gps_fix >= 3 else "kotu")
        satirlar = [f"BAT {bat}", f"GPS {gps}"]
        eve = v.eve_uzaklik_m
        if eve >= 0:
            satirlar.append(f"EVE {eve:,.0f} m".replace(",", "."))
        if v.ruzgar_hiz >= 0:
            ok = "↑↗→↘↓↙←↖"[int(((v.ruzgar_yon + 180) % 360 + 22.5) // 45) % 8]
            satirlar.append(f"RÜZ {ok} {v.ruzgar_yon:03.0f}° · {v.ruzgar_hiz:.1f} m/s")
        if v.mod == "AUTO" and v.gorev_sira >= 1:
            toplam = v.gorev_toplam or (len(self._rota) - 1 if self._rota else 0)
            satirlar.append(f"NKT {v.gorev_sira}" + (f" / {toplam}" if toplam > 0 else ""))
        if not genis:
            return "<br>".join(satirlar)

        sabit = self.gorunum.bilgi.sabit
        ipucu = "açık · tık/T: kapat" if sabit else "tık/T: açık tut"
        baslik = f"<b>TELEMETRİ</b> &nbsp;{r(ipucu, 'soluk')}"
        alanlar = [a for a in self.telemetri._alanlar if a in ALANLAR and a not in KUTU_TEMEL_ALANLAR]
        if not alanlar:
            return "<br>".join([baslik] + satirlar + [r("(alan seçilmedi: ☰ Diğer menüsü)", "soluk")])
        n = max(len(ALANLAR[a][0]) for a in alanlar)
        ayrinti = []
        for a in alanlar:
            ad, _hiz, fonksiyon = ALANLAR[a]
            deger, durum = fonksiyon(v)
            ad = escape(ad.ljust(n)).replace(" ", "&nbsp;")
            ayrinti.append(f"{r(ad, 'soluk')} {r(escape(str(deger)), durum if durum in RENK else '')}")
        cizgi = r("─" * max(n + 8, 18), "soluk")
        return "<br>".join([baslik] + satirlar + [cizgi] + ayrinti)


    def _ic_sekme_uyarisi(self, sira: int, var: bool):
        """Eski komut paneli kendi iç sekmesine ⚠ koymak istediğinde buraya gelir."""
        self._ic_uyarilar[sira] = var
        self._sekmeleri_guncelle()

    @staticmethod
    def _telemetri_uyarilari(v) -> list:
        """Telemetriden çıkan uyarılar [(metin, seviye)]: batarya ve GPS."""
        if not v.bagli:
            return []
        uyarilar = []
        if 0 <= v.batarya_yuzde <= config.BATARYA_KIRMIZI:
            uyarilar.append((f"Batarya %{v.batarya_yuzde}", "kotu"))
        if v.gps_fix < 3:
            uyarilar.append(("GPS konumu yok (3D fix değil)", "kotu"))
        return uyarilar

    def _sekmeleri_guncelle(self):
        if not hasattr(self, "sekmeler") or not hasattr(self, "gorunum"):
            return
        sonuc = {i: ["", []] for i in range(len(SEKME_ADLARI))}

        def ekle(sira: int, seviye: str, neden: str):
            s = sonuc[sira]
            if seviye == "kotu" or (seviye == "orta" and s[0] != "kotu"):
                s[0] = seviye
            s[1].append(neden)

        cerceve = ""
        for ad, (metin, seviye) in self._uyarilar.items():
            if ad in UYARI_SEKMESI:
                ekle(UYARI_SEKMESI[ad], seviye, metin)
            if seviye == "kotu" or (seviye == "orta" and cerceve != "kotu"):
                cerceve = seviye
        for ic_sira, var in self._ic_uyarilar.items():
            if var and ic_sira in IC_SEKME_HEDEF:
                ekle(IC_SEKME_HEDEF[ic_sira], "kotu", "Bu sekmede çözülmesi gereken bir sorun var")
        v = self._telemetri_al()
        if v.bagli and 0 <= v.batarya_yuzde <= config.BATARYA_KIRMIZI:
            cerceve = "kotu"
        gizli = [] if self._bindirme_acik else self._telemetri_uyarilari(v)
        for metin, seviye in gizli:
            ekle(S_UCUS, seviye, metin)
        okunmamis = [f"{n} okunmamış {ad}" for ad, n in (("hata", self._okunmamis["hata"]),
                                                          ("uyarı", self._okunmamis["uyari"])) if n]
        if okunmamis:
            ekle(S_KAYIT, "kotu", " · ".join(okunmamis))

        for sira, (seviye, nedenler) in sonuc.items():
            self.sekmeler.uyari(sira, seviye, "\n".join(nedenler))
        self.gorunum.cerceve.seviye_ayarla(cerceve)
        self._diger_uyarilari_yaz(gizli)

    def _diger_uyarilari_yaz(self, ek: list):
        """Uçuş sekmesindeki kutu: haritanın üstündeki bantta GÖRÜNMEYEN uyarılar. Bant en
        önemlisini zaten yazıyor; aynısı burada ikinci kez yazmaz. Liste boşsa kutu gizlenir.
        (Kamera büyükken bant küçük pencerede kalır; o zaman bütün uyarılar listelenir.)"""
        bant = ""
        if self.gorunum.birincil_adi == "harita":
            bant = getattr(self.harita, "_uyari", ("", ""))[0]
        liste = [u for u in self._uyarilar.values() if u[0] != bant] + list(ek)
        liste.sort(key=lambda u: 0 if u[1] == "kotu" else 1)
        metin = "<br>".join(self._renkli(f"● {m}", s) for m, s in liste)
        if metin != self.lbl_uyarilar.text():
            self.lbl_uyarilar.setText(metin)
        self.kutu_uyarilar.setTitle("Diğer Uyarılar" if bant else "Uyarılar")
        self.kutu_uyarilar.setVisible(bool(liste))


    def _kayit_eklendi(self, seviye: str, metin: str):
        if metin.startswith("İHA: Arm engeli:"):
            return
        self.son_olay.goster(seviye, metin)
        if seviye in self._okunmamis and self.sekmeler.currentIndex() != S_KAYIT:
            self._okunmamis[seviye] += 1
            self._kayit_sekme_adi()

    def _kayit_sekme_adi(self):
        n = self._okunmamis["hata"] + self._okunmamis["uyari"]
        self.sekmeler.cubuk.rozet_ayarla(S_KAYIT, n)
        self.sekmeler.setTabToolTip(S_KAYIT, f"{n} okunmamış uyarı / hata" if n else "")

    def _sekme_degisti(self, sira: int):
        if sira == S_KAYIT:
            self._okunmamis = {"hata": 0, "uyari": 0}
            self._kayit_sekme_adi()
            self._sekmeleri_guncelle()


    def _nav_nokta_sayisi(self) -> int:
        return sum(1 for o in (self._rota or [])[1:] if not (o["enlem"] == 0 and o["boylam"] == 0))

    def _rota_durumunu_yaz(self):
        if not getattr(self, "_rota_cekildi", False):
            self.komut.rota_bilgisi("Uçaktaki rota henüz çekilmedi (uçağa bağlanınca kendiliğinden çekilir).", "orta")
            return
        if self._nav_nokta_sayisi() == 0:
            self.komut.rota_bilgisi("Uçakta görev rotası yok (sadece ev noktası var). Rota sekmesindeki 'Rota Planla' "
                                    "ile oluşturup '⬆ Uçağa Yükle' ya da Mission Planner'da çizip yükleyin "
                                    "(UÇUŞ PLANI → Write), sonra '1) Rotayı Uçaktan Çek'.", "orta")
            return
        super()._rota_durumunu_yaz()

    def _rota_geldi(self, ogeler: list):
        self._rota_cekildi = True
        super()._rota_geldi(ogeler)
        if ogeler and self._nav_nokta_sayisi() == 0:
            self.kayit.ekle("bilgi", "Uçakta görev rotası yok: gelen tek öğe ev noktası. "
                                     "Rota sekmesi → 'Rota Planla' ile rota oluşturup uçağa yükleyebilirsiniz.")

    def _kacis_hesapla(self):
        if self._rota and self._nav_nokta_sayisi() == 0:
            self.kayit.ekle("uyari", "Kaçış rotası hesaplanamaz: uçakta görev rotası yok. "
                                     "Önce 'Rota Planla' ile rota oluşturup '⬆ Uçağa Yükle'.")
            return
        super()._kacis_hesapla()

    def _rota_yukle(self):
        """'3) Kaçış Rotasını Uçağa Yükle'. Uçakta rota hiç yoksa doğru yeri göster."""
        if not self._oneri and getattr(self, "_rota_cekildi", False) and self._nav_nokta_sayisi() == 0:
            self.kayit.ekle("uyari", "Bu düğme HSS'den kaçan rotayı yükler; uçakta henüz rota yok. Yeni rota için: "
                                     "'Rota Planla' → noktaları ekle → '⬆ Uçağa Yükle'.")
            return
        super()._rota_yukle()

    def _mavlink_durumu(self, bagli: bool, aciklama: str):
        super()._mavlink_durumu(bagli, aciklama)
        if bagli and aciklama.startswith("Bağlandı") and getattr(self, "_tek_pencere", 1) is None:
            self._baska_pencere_acik = self._tek_pencere_denetle()
        if bagli and aciklama.startswith("Bağlandı"):
            QTimer.singleShot(1500, self._rotayi_kendiliginden_cek)

    def _baglanti_teshisi(self):
        """HEARTBEAT gelmedi: sebebi tahmin et ve ne yapılacağını söyle. (Eski arayüzün mesajı deneme
        uçağı içindi; burada uçak simülasyon: Mission Planner'ın indirdiği ArduPlane SITL.)"""
        import socket
        adres = getattr(self.mav, "_adres", None) or kayitli_baglanti()[0]
        if not adres.startswith("tcp:"):
            super()._baglanti_teshisi()
            return
        try:
            host, port = adres[4:].rsplit(":", 1)
            with socket.create_connection((host, int(port)), timeout=1.0):
                acik = True
        except (OSError, ValueError):
            acik = False
        if not acik:
            self.kayit.ekle("hata", f"Teşhis: {adres} adresinde simülasyon yok ('SITL ArduPlane' penceresi kapalı ya "
                                    f"da açılmadı). baslat_komuta.bat'ı çalıştırın: simülasyonu Erzurum'da açar "
                                    f"ve kendiliğinden bağlanır.")
        elif getattr(self, "_baska_pencere_acik", False):
            self.kayit.ekle("hata", "Teşhis: Mini YKİ'nin başka bir penceresi açık ve bu porta o bağlı. Eski pencereyi "
                                    "kapatıp 'MAVLink Bağlan'a basın.")
        else:
            self.kayit.ekle("hata", f"Teşhis: {adres} portu açık ama uçak cevap vermiyor. Simülasyon her portu aynı "
                                    f"anda tek programa verir; bu porta başka bir program bağlı olabilir: 1) açık "
                                    f"kalmış başka bir Mini YKİ (görev çubuğuna bakın; bulamazsanız Görev "
                                    f"Yöneticisi'nde 'Python' işlemlerini sonlandırın), 2) yanlış porta bağlanmış "
                                    f"QGroundControl ya "
                                    f"da Mission Planner (QGC 5763, MP 5760 olmalı). Olmazsa 'SITL ArduPlane' "
                                    f"penceresini kapatıp baslat_komuta.bat'ı yeniden çalıştırın.")

    def _rotayi_kendiliginden_cek(self):
        if self.mav is not None and self.mav.anlik_veri().bagli:
            self.mav.rota_indir()

    def _rota_planini_bagla(self):
        h, r = self.harita, self.rota_plan
        h.taslak = r.ogeler
        r.duzenleme_istendi.connect(h.rota_modu_ayarla)
        h.rota_modu_degisti.connect(r.duzenleme_durumu)
        h.rota_modu_degisti.connect(self._rota_modu_degisti)
        h.taslak_nokta_istendi.connect(r.nokta_ekle)
        h.taslak_degisti.connect(r.yenile)
        h.taslak_degisecek.connect(r.gecmise_ekle)
        h.taslak_secildi.connect(r.sec)
        h.taslak_sil_istendi.connect(r.sil)
        h.nokta_atla_istendi.connect(self._nokta_atla)
        r.degisti.connect(h.update)
        r.secim_degisti.connect(self._taslak_secimi)
        r.nokta_goster_istendi.connect(self._taslak_noktasini_goster)
        r.ornek_istendi.connect(self._ornek_rota_olustur)
        h.inis_secildi.connect(self._inis_haritadan)
        h.inis_secimi_degisti.connect(r.inis_secimi_durumu)
        h.inis_secimi_istendi.connect(self._inis_secimini_baslat)
        h.inis_noktasi_istendi.connect(self._inis_noktasi_ekle)
        h.taslak_nokta_istendi.connect(self._taslak_noktasi_eklendi)
        r.kalkis_istendi.connect(self._kalkis_ekle)
        r.inis_istendi.connect(self._inis_dizisi_ekle)
        r.ucaktaki_istendi.connect(self._ucaktaki_rotayi_getir)
        r.ucaktakini_sil_istendi.connect(self._ucaktaki_rotayi_sil)
        r.yukle_istendi.connect(self._taslagi_yukle)
        r.mesaj.connect(self.kayit.ekle)
        r.seyir_hizi = float(self.komut.spn_hiz.value())


    def _rota_modu_degisti(self, acik: bool):
        if acik:
            self.gorunum.birincil_ayarla("harita")

    def _taslak_secimi(self, i: int):
        self.harita.taslak_secili = i
        self.harita.update()

    def _taslak_noktasini_goster(self, i: int):
        """Tabloda satıra tıklandı: nokta ekranın dışındaysa harita oraya kaysın."""
        ogeler = self.rota_plan.ogeler
        if 0 <= i < len(ogeler) and konumlu_mu(ogeler[i]):
            o = ogeler[i]
            if not self.harita.gorunur_mu(o["enlem"], o["boylam"]):
                self.harita.merkeze_al(o["enlem"], o["boylam"])

    def _taslagi_goster(self):
        """Taslağın bir kısmı ekran dışındaysa haritayı (ev dahil) hepsi görünecek şekilde ayarla."""
        noktalar = [(o["enlem"], o["boylam"]) for o in self.rota_plan.ogeler if konumlu_mu(o)]
        if noktalar and not all(self.harita.gorunur_mu(e, b) for e, b in noktalar):
            enlem, boylam, _ = self._ev_konumu()
            self.harita.sigdir(noktalar + [(enlem, boylam)])

    def _rota_geri_al(self):
        """Ctrl+Z: nokta eklerken ya da Rota sekmesindeyken rota taslağında geri al."""
        if self.harita.rota_modu or self.sekmeler.currentIndex() == S_ROTA:
            self.rota_plan.geri_al()

    def _ornek_rota_olustur(self):
        """'⚡ Örnek Rota Oluştur': pistin çevresinde kalkış + 4 noktalık tur + iniş. Tur önce
        pistin bir yanına çizilir; orada HSS'ye giriyor ya da sınırı aşıyorsa öbür yanı denenir."""
        self.harita.rota_modu_ayarla(False)
        enlem, boylam, aciklama = self._ev_konumu()
        a = self._ayarlar
        secenekler = []
        for taraf in (1, -1):
            ogeler = ornek_rota(enlem, boylam, a.value("v3/inis/yon", 88, type=float),
                                float(self.rota_plan.spn_irtifa.value()), taraf,
                                a.value("v3/inis/mesafe", 500, type=int), a.value("v3/inis/irtifa", 40, type=int),
                                a.value("v3/inis/yaricap", 80, type=int),
                                kalkis_irtifa=float(self.komut.spn_kalkis.value()))
            liste = [oge(NAV_WAYPOINT, enlem, boylam, 0, frame=FRAME_GLOBAL)] + ogeler
            sorunlar = []
            if self._hss and rota_ihlal_ediyor_mu(liste, self._hss):
                sorunlar.append("HSS bölgelerine giriyor")
            if rota_sinir_disinda_mi(liste, self._sinir):
                sorunlar.append("yarışma sınırının dışına çıkıyor")
            secenekler.append((ogeler, sorunlar))
        ogeler, sorunlar = next((s for s in secenekler if not s[1]), secenekler[0])
        self.rota_plan.ayarla(ogeler)
        self._taslagi_goster()
        km = f"{rota_uzunlugu_m(ogeler, (enlem, boylam)) / 1000:.1f}".replace(".", ",")
        self.kayit.ekle("basari", f"Örnek rota oluşturuldu: kalkış, yumuşak köşeli tur ve iniş (~{km} km). Noktaları "
                                  f"haritada sürükleyerek değiştirebilirsin; göndermek için '⬆ Uçağa Yükle'.")
        if not aciklama.startswith("ev"):
            self.kayit.ekle("uyari", "Ev konumu bilinmiyor: örnek rota haritanın ortasına çizildi. "
                                     "Uçağa bağlanınca yeniden oluşturun.")
        if sorunlar:
            self.kayit.ekle("uyari", f"⚠ Örnek rota {' ve '.join(sorunlar)}: noktaları haritada "
                                     f"sürükleyerek düzeltin.")

    def _ev_konumu(self):
        """(enlem, boylam, açıklama): uçağın bildirdiği ev; bilinmiyorsa haritanın ortası."""
        v = self._telemetri_al()
        if v.ev_var:
            return v.ev_enlem, v.ev_boylam, "ev (kalkış noktası)"
        if self.harita.ev:
            return self.harita.ev[0], self.harita.ev[1], "ev (kalkış noktası)"
        return (self.harita.merkez_enlem, self.harita.merkez_boylam,
                "haritanın ortası (ev konumu bilinmiyor: uçağa bağlanınca ev kullanılır)")

    def _kalkis_ekle(self):
        self.harita.rota_modu_ayarla(False)
        enlem, boylam, _ = self._ev_konumu()
        self.rota_plan.kalkis_ekle(enlem, boylam)

    def _inis_dizisi_ekle(self):
        self.harita.rota_modu_ayarla(False)
        enlem, boylam, aciklama = self._ev_konumu()
        v = self._telemetri_al()
        a = self._ayarlar
        pencere = InisPenceresi(self, (enlem, boylam), aciklama,
                                a.value("v3/inis/yon", 88, type=float), a.value("v3/inis/mesafe", 500, type=int),
                                a.value("v3/inis/irtifa", 40, type=int), a.value("v3/inis/yaricap", 80, type=int),
                                (v.ruzgar_yon, v.ruzgar_hiz) if v.ruzgar_hiz >= 0 else None,
                                gece=getattr(self, "_gece", True))
        if not pencere.exec():
            return
        d = pencere.degerler()
        if getattr(pencere, "haritada_sec", False):
            a.setValue("v3/inis/irtifa", d["irtifa"])
            a.setValue("v3/inis/yaricap", d["yaricap"])
            self._inis_secimini_baslat()
            return
        for anahtar, deger in d.items():
            a.setValue(f"v3/inis/{anahtar}", deger)
        self.rota_plan.inis_ekle(inis_dizisi(enlem, boylam, d["yon"], d["mesafe"], d["irtifa"], d["yaricap"]))
        self.kayit.ekle("basari", f"İniş dizisi eklendi: {d['yon']:.0f}° yönünde, {d['mesafe']} m gerisinde "
                                  f"{d['irtifa']} m'ye alçalıp inecek. Uçağa göndermek için 'Uçağa Yükle'.")

    def _inis_secimini_baslat(self, enlem=None, boylam=None):
        """Haritada fareyle iniş seçimi. (enlem, boylam) verilirse temas noktası odur (nokta eklerken
        sağ tık → 'İnişi buraya koy'); yoksa önce temas noktasına tıklanır."""
        a = self._ayarlar
        temas = (enlem, boylam) if enlem is not None else None
        self.gorunum.birincil_ayarla("harita")
        self.harita.inis_secimi_baslat(a.value("v3/inis/irtifa", 40, type=int),
                                       a.value("v3/inis/yaricap", 80, type=int), temas)
        self.kayit.ekle("bilgi", ("İniş seçimi: " if temas else "İniş seçimi: önce temas noktasına (tekerin piste "
                                 "değeceği yere), sonra ") + "uçağın daire çizip alçalacağı yere tıkla. "
                                 "Esc ya da sağ tık: vazgeç")

    def _taslak_noktasi_eklendi(self, enlem: float, boylam: float):
        """Sağ tıkla (rota düzenleme kapalıyken de) nokta eklendi: Rota sekmesini göster."""
        if not self.harita.rota_modu:
            self.sekmeler.setCurrentIndex(S_ROTA)
            n = self.rota_plan._nokta_sayisi()
            self.kayit.ekle("bilgi", f"Rota taslağına nokta eklendi ({n}. nokta, "
                                     f"{self.rota_plan.spn_irtifa.value()} m). Uçağa göndermek için '⬆ Uçağa Yükle'.")

    def _inis_noktasi_ekle(self, enlem: float, boylam: float):
        """Sağ tık → 'İniş noktasını buraya koy': temas noktası tıklanan yer, yaklaşma yönü son
        kullanılan pist yönü. İniş dizisi rotanın sonuna girer (varsa eskisinin yerine)."""
        a = self._ayarlar
        yon = a.value("v3/inis/yon", 88, type=float)
        mesafe = a.value("v3/inis/mesafe", 500, type=int)
        irtifa, yaricap = a.value("v3/inis/irtifa", 40, type=int), a.value("v3/inis/yaricap", 80, type=int)
        self.rota_plan.inis_ekle(inis_dizisi(enlem, boylam, yon, mesafe, irtifa, yaricap))
        self.sekmeler.setCurrentIndex(S_ROTA)
        self.kayit.ekle("basari", f"İniş noktası eklendi: {yon:.0f}° yönünde inecek, {mesafe} m gerisinde {irtifa} m'ye "
                                  f"alçalacak. Yönü değiştirmek için 'İnişi Değiştir…' ya da sağ tık → "
                                  f"'yaklaşma yönünü seç'. Göndermek için '⬆ Uçağa Yükle'.")

    def _inis_haritadan(self, enlem: float, boylam: float, yon: float, mesafe: float):
        """Haritada iniş seçildi: iniş dizisini rotanın sonuna koy (varsa eskisinin yerine)."""
        a = self._ayarlar
        irtifa, yaricap = a.value("v3/inis/irtifa", 40, type=int), a.value("v3/inis/yaricap", 80, type=int)
        a.setValue("v3/inis/yon", round(yon))
        a.setValue("v3/inis/mesafe", int(round(mesafe / 10.0) * 10))
        self.rota_plan.inis_ekle(inis_dizisi(enlem, boylam, yon, mesafe, irtifa, yaricap))
        self.kayit.ekle("basari", f"İniş dizisi haritadan eklendi: {yon:.0f}° yönünde, {mesafe:.0f} m gerisinde "
                                  f"{irtifa} m'ye alçalıp inecek. Noktaları sürükleyerek düzeltebilirsin.")
        ev_e, ev_b, aciklama = self._ev_konumu()
        uzaklik = mesafe_m(enlem, boylam, ev_e, ev_b)
        if aciklama.startswith("ev") and uzaklik > 300:
            self.kayit.ekle("uyari", f"Temas noktası ev noktasından {uzaklik:.0f} m uzakta: pistin üstünde "
                                     f"olduğundan emin ol.")

    def _ucaktaki_rotayi_getir(self):
        if not self._rota:
            self.kayit.ekle("uyari", "Mini YKİ'de uçaktan alınmış rota yok: önce '1) Rotayı Uçaktan Çek'")
            return
        self.harita.rota_modu_ayarla(False)
        self.rota_plan.ayarla([dict(o) for o in self._rota[1:]])
        self._taslagi_goster()
        self.kayit.ekle("bilgi", f"Uçaktaki rota düzenlemek için taslağa kopyalandı ({len(self._rota) - 1} öğe)")

    def _ucaktaki_rotayi_sil(self):
        """Uçaktaki görev rotasını sil: uçağa sadece ev öğesi yüklenir (MP / QGC'nin "Clear"ı gibi)."""
        if not self._bagli_mi():
            return
        nokta = len(self._rota or []) - 1
        if nokta <= 0:
            self.kayit.ekle("bilgi", "Uçakta silinecek rota yok")
            return
        v = self._telemetri_al()
        metin = (f"Uçaktaki {nokta} öğelik rota silinecek. QGroundControl ve Mission Planner'da da "
                 f"boş görünür.")
        if v.arm and v.irtifa > 5:
            metin += ("\n\n⚠ Uçak havada. AUTO moddaysa izleyeceği rota kalmaz ve eve döner. "
                      "Önce LOITER ya da RTL'ye almanız önerilir.")
        cevap = QMessageBox.question(self, "Uçaktaki rotayı sil", metin + "\n\nDevam edilsin mi?",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                     QMessageBox.StandardButton.No)
        if cevap == QMessageBox.StandardButton.Yes:
            self._rota_siliniyor = True
            self.mav.rota_yukle([dict(self._rota[0])])

    def _taslagi_yukle(self):
        self.harita.rota_modu_ayarla(False)
        ogeler = self.rota_plan.ogeler
        if not ogeler:
            self.kayit.ekle("uyari", "Yüklenecek rota yok: önce haritada nokta ekleyin")
            return
        if not self._bagli_mi():
            return
        enlem, boylam, _ = self._ev_konumu()
        liste = [oge(NAV_WAYPOINT, enlem, boylam, 0, frame=FRAME_GLOBAL)] + [dict(o) for o in ogeler]
        notlar = []
        if not any(int(o["komut"]) == NAV_TAKEOFF for o in ogeler):
            notlar.append("• Kalkış öğesi yok: uçak yerdeyken AUTO'ya geçerse kalkmaz.")
        if not any(int(o["komut"]) == DO_LAND_START for o in ogeler):
            notlar.append("• İniş dizisi yok: 'İnişe Geç' çalışmaz.")
        if self._hss and rota_ihlal_ediyor_mu(liste, self._hss):
            notlar.append("• ⚠ Rota HSS bölgelerine giriyor!")
        if rota_sinir_disinda_mi(liste, self._sinir):
            notlar.append("• ⚠ Rota yarışma sınırının dışına çıkıyor!")
        self.rota_plan.ev = (enlem, boylam, 0.0)
        self.rota_plan.yenile()
        for seviye, metin in self.rota_plan.uyarilar[:6]:
            notlar.append(f"• {'⚠ ' if seviye == 'kotu' else ''}{metin}")
        if len(self.rota_plan.uyarilar) > 6:
            notlar.append(f"• (+{len(self.rota_plan.uyarilar) - 6} uyarı daha, Rota sekmesine bakın)")
        cevap = QMessageBox.question(
            self, "Rotayı uçağa yükle",
            f"Uçaktaki rota, planlanan {len(ogeler)} öğelik rotayla DEĞİŞTİRİLECEK.\n"
            + ("\n".join(notlar) + "\n" if notlar else "")
            + "Uçak AUTO moddaysa yeni rotayı hemen izlemeye başlar. Devam edilsin mi?")
        if cevap == QMessageBox.StandardButton.Yes:
            self._taslak_yukleniyor = True
            self.mav.rota_yukle(liste)

    def _rota_yukleme_sonucu(self, basarili: bool, aciklama: str, liste):
        siliniyor = getattr(self, "_rota_siliniyor", False)
        self._rota_siliniyor = False
        if siliniyor:
            if not basarili:
                self.kayit.ekle("hata", f"✘ Uçaktaki rota silinemedi: {aciklama}")
                return
            self._rota_cekildi = True
            self._rota = list(liste)
            self._oneri = []
            self._temel_rota = self._yuklenen_kacis = None
            self._temel_rota_kaydet()
            self.harita.rota_ayarla(self._rota)
            self.harita.oneri_rota_ayarla([])
            self.kayit.ekle("basari", "✔ Uçaktaki rota silindi")
            self._rota_durumunu_yaz()
            return
        taslaktan = getattr(self, "_taslak_yukleniyor", False)
        self._taslak_yukleniyor = False
        if basarili:
            self._rota_cekildi = True
        super()._rota_yukleme_sonucu(basarili, aciklama, liste)
        if taslaktan and basarili:
            self.harita.rota_modu_ayarla(False)
            self.rota_plan.ayarla([])
            self.rota_plan.yuklendi_isaretle()
            self.kayit.ekle("bilgi", "Planlanan rota uçakta (haritada mavi). Tekrar düzenlemek için "
                                     "'Uçaktakini Getir'.")

    def _nokta_atla(self, sira: int):
        if not self._bagli_mi():
            return
        cevap = QMessageBox.question(self, "Görev noktası",
                                     f"Görev {sira}. noktadan sürdürülsün mü?\n"
                                     f"Uçak AUTO moddaysa hemen bu noktaya yönelir.")
        if cevap == QMessageBox.StandardButton.Yes:
            self.mav.gorev_noktasina_atla(sira)

    def _inise_gec(self):
        if not self._bagli_mi():
            return
        bilinen = any(int(o.get("komut", 0)) == DO_LAND_START for o in (self._rota or []))
        if bilinen:
            metin = ("Uçak görevdeki iniş dizisine geçecek (AUTO): pistin gerisinde alçalıp inecek.\n"
                     "Devam edilsin mi?")
        else:
            metin = ("Mini YKİ'nin bildiği rotada iniş dizisi yok. (Rota Mission Planner'dan yüklendiyse "
                     "olabilir; emin olmak için '1) Rotayı Uçaktan Çek'.)\nUçakta iniş dizisi yoksa komut "
                     "reddedilir.\n\nYine de gönderilsin mi?")
        if QMessageBox.question(self, "İnişe geç", metin) == QMessageBox.StandardButton.Yes:
            self.mav.inise_gec()

    def _hazirlik_yaz(self):
        """Uçuş sekmesinin en üstü: 'Uçuşa hazır' / 'Uçuşa hazır değil: sebep'. Sadece bağlıyken
        ve uçak ARM değilken görünür (ARM'dan sonra HUD zaten ARMED yazıyor)."""
        if not hasattr(self, "lbl_hazir"):
            return
        v = self._telemetri_al()
        sebepler = list(v.prearm_mesajlari)
        if self.mav is None or not v.bagli or v.arm:
            durum = None
        elif v.hazir == 1 and not sebepler:
            durum = ("✔ Uçuşa hazır: arm öncesi kontroller geçti", "iyi", "")
        elif v.hazir == 0 or sebepler:
            ilk = sebepler[0] if sebepler else "uçak sebebi birazdan yazar (ARM'a basınca hemen yazar)"
            ek = f"  (+{len(sebepler) - 1} sebep daha)" if len(sebepler) > 1 else ""
            ipucu = ("Uçağın arm engelleri (en yenisi üstte):\n" + "\n".join(sebepler)) if sebepler else ""
            durum = (f"✘ Uçuşa hazır değil: {ilk}{ek}", "kotu", ipucu)
        else:
            durum = None
        if durum == self._hazir_son:
            return
        self._hazir_son = durum
        if durum is None:
            self.lbl_hazir.setVisible(False)
            return
        metin, seviye, ipucu = durum
        zemin = "rgba(46, 160, 67, 45)" if seviye == "iyi" else "rgba(248, 81, 73, 50)"
        gece = getattr(self, "_gece", True)
        renk = (RENK if gece else RENK_GUNDUZ)[seviye]
        kenar = "" if gece else f"border: 2px solid {renk}; "
        self.lbl_hazir.setStyleSheet(f"QLabel {{ color: {renk}; background: {zemin}; {kenar}"
                                     "border-radius: 5px; padding: 6px 8px; font-weight: bold; }")
        self.lbl_hazir.setText(metin)
        self.lbl_hazir.setToolTip(ipucu)
        self.lbl_hazir.setVisible(True)

    def _harita_kaynagi(self, kaynak: str):
        self.harita.kaynak_ayarla(kaynak)
        self._mbtiles_yolu = ""
        self.kayit.ekle("bilgi", f"Harita: {HARITA_KAYNAKLARI[kaynak]['ad']}")
        self._kaynak_isaretle()

    def _mbtiles_sec(self):
        yol, _ = QFileDialog.getOpenFileName(self, "Çevrimdışı harita dosyası", "",
                                             "Harita dosyası (*.mbtiles);;Tüm dosyalar (*)")
        if yol:
            self._mbtiles_ac(yol)
        self._kaynak_isaretle()

    def _mbtiles_ac(self, yol: str) -> bool:
        try:
            aciklama = self.harita.mbtiles_ac(yol)
        except ValueError as hata:
            self.kayit.ekle("hata", str(hata))
            return False
        self._mbtiles_yolu = yol
        self.kayit.ekle("basari", f"Çevrimdışı harita açıldı: {aciklama}. Dosyada olmayan yerler "
                                  f"internet varsa OpenStreetMap'ten gelir.")
        return True

    def _kaynak_isaretle(self):
        """Seçili harita kaynağını menüde işaretle. Eylemler menüden aranır: Komuta üst çubuğu
        yeniden kurunca saklanan Python sarmalayıcıları geçersiz kalabiliyordu."""
        hedef = f"harita:{self.harita.kaynak}"
        menu = self.btn_diger.menu() if hasattr(self, "btn_diger") else None
        bekleyen = [menu] if menu is not None else []
        while bekleyen:
            m = bekleyen.pop()
            for eylem in m.actions():
                if eylem.menu() is not None:
                    bekleyen.append(eylem.menu())
                elif eylem.data() == hedef:
                    eylem.setChecked(True)
                    return

    def _harita_kaynagini_geri_yukle(self):
        self._mbtiles_yolu = ""
        varsayilan = getattr(config, "HARITA_VARSAYILAN", "uydu")
        kaynak = str(self._ayarlar.value("v3/harita_kaynak", varsayilan) or varsayilan)
        if kaynak == "dosya":
            yol = str(self._ayarlar.value("v3/mbtiles", "") or "")
            if not (yol and os.path.exists(yol) and self._mbtiles_ac(yol)):
                kaynak = varsayilan
        if kaynak in HARITA_KAYNAKLARI:
            self.harita.kaynak_ayarla(kaynak)
        self._kaynak_isaretle()


    def closeEvent(self, olay):
        a = self._ayarlar
        a.setValue("v3/birincil", self.gorunum.birincil_adi)
        a.setValue("v3/pip", self.gorunum.pip_gorunur)
        a.setValue("v3/bindirme", self._bindirme_acik)
        a.setValue("v3/telemetri_sabit", self.gorunum.bilgi.sabit)
        a.setValue("v3/sekme_adi", SEKME_ADLARI[self.sekmeler.currentIndex()])
        a.setValue("v3/panel_genislik", self.yatay.sizes()[0])
        a.setValue("v3/harita_kaynak", self.harita.kaynak)
        a.setValue("v3/mbtiles", self._mbtiles_yolu)
        a.sync()
        super().closeEvent(olay)
