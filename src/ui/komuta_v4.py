import os
import queue
import sys
import time
from collections import deque
from datetime import datetime

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QBrush, QDesktopServices, QIcon, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox,
                               QFileDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
                               QPushButton,
                               QSizePolicy, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import config
from core import prearm
from core.canli_kilitlenme import JetsonAlici
from core.gorev_dosyasi import inis_baslangici
from core.hakem_gozu import HakemGozu
from core import parametre_dosyasi
from core.kanit import KanitIsleri, KanitKaydi, KanitTamponu, MusabakaKaydi, dosya_adi, musabaka_dosya_adi
from core.komuta_sunucu import KomutaSunucuWorker
from core.komuta_taktik import goreli_konumlar, hedef_adaylari, ileri_tasi, kacis_noktasi
from core.mavlink_kopru import KOPRU_KISA_AD, KopruluMavlinkWorker
from core.saglik import batarya_kalan_dk, saglik_cipleri
from core import diger_yki
from core.ucak_sagligi import EKF_ESIK, TITRESIM_ESIK, TitresimIzleyici, ekf_durumu
from core.skor_tahmini import SkorTahmini
from ui.ana_pencere_v3 import KISAYOL_YARDIMI, RENK, S_GOREV, S_UCUS, SEKME_ADLARI, AnaPencereV3
from ui.gorunum_v3 import RENK_GUNDUZ
from ui.komuta_hakem import HakemSekmesi
from ui.komuta_kanit import KanitliKameraWorker, KanitPenceresi
from ui.komuta_parcalari import (DurumCipleri, EvreSeridi, IrtifaTermometresi, KilitKadrani, OlaySeridi,
                                 PuanPanosu, SaglikSeridi, TaktikRadar, TemaliParca, UcakSagligi, evre_bul, olay_turu,
                                 renk,
                                 yazi_tipi)

KOMUTA_YARDIMI = (
    "ARES KOMUTA (Sürüm 4) — ek kısayollar\n"
    "Dizüstü bilgisayarda F tuşları ses / parlaklık değiştiriyorsa Fn ile birlikte basın (ya da Fn kilidini açın)\n"
    "Uçuş kısayolları (RTL, LOITER, ACİL KURTARMA, KAÇIN) başka bir ARES penceresi önündeyken de çalışır\n\n"
    "F5  —  KAÇIN: bize kilitlenebilen rakibin kamera konisinden çık (GUIDED, HSS ve sınırdan uzak)\n"
    "F6  —  sağdaki taktik panelini gizle / göster\n"
    "F12 —  ekran görüntüsü (kayitlar/ekran_*.png: rapor / KTR için)\n"
    "Ctrl+7 — Hakem sekmesi: Hakem Gözü kararları (beklenen puan, sebepler) ve paket denetçisi\n"
    "☰ Diğer → Müsabaka videosu ve kanıtlar — kilitlenme kanıt klipleri (kayitlar/kanit) ve FTP durumu\n"
    "Uçak Logları / Parametreler — sağ alttaki UÇAK bölümünde (uçak DISARM'dayken)\n"
    "SAĞLIK şeridi — Jetson · ısı · tespit FPS · video · MAVLink · sunucu · arayüz (üstüne gel: ayrıntı)\n"
    "ARM olmuyorsa: Uçuş sekmesinde sebebi Türkçe yazar; iniş dizisi sorunu için ☰ Diğer → RTL_AUTOLAND'ı düzelt\n"
    "Radar: tekerlek = menzil, tıkla = hedef seç · Hedef listesinde çift tık = hedefe yönel\n\n"
    "Jetson anlık kilit mesajları: UDP " + str(config.JETSON_UDP_PORTU) + " (biçim: core/canli_kilitlenme.py)\n"
    "MP / QGC köprüsü: ☰ Diğer menüsünde (QGC UDP 14550 kendiliğinden, MP UDP 14551)\n"
    "MP / QGC uçağa rota ya da sınır yükleyince Komuta onu kendiliğinden yeniden çeker\n"
    "Uçuş özeti: DISARM'da kayitlar/ucus_ozeti_*.txt (☰ Diğer → Son uçuş özeti)\n\n"
    "— Sürüm 3 kısayolları —\n" + KISAYOL_YARDIMI)


def kilit_sesi_verisi() -> bytes:
    """Kilitlenme tamamlandı sesi: iki kısa nota (La5 → Mi6), yumuşak açılış, sönümlenme.
    WAV, 16 bit, mono, 22050 Hz (~0,36 sn). Dosya olarak dağıtılmaz: ilk açılışta üretilir."""
    import io
    import math
    import struct
    import wave
    oran = 22050

    def nota(frekans, sure, ses=0.55):
        for i in range(int(oran * sure)):
            t = i / oran
            zarf = min(1.0, i / (0.008 * oran)) * math.exp(-3.2 * t / sure)
            deger = math.sin(2 * math.pi * frekans * t) + 0.25 * math.sin(4 * math.pi * frekans * t)
            yield int(32767 * ses * zarf * deger / 1.25)
    ornekler = list(nota(880.0, 0.11)) + [0] * int(oran * 0.025) + list(nota(1318.5, 0.22))
    tampon = io.BytesIO()
    with wave.open(tampon, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(oran)
        w.writeframes(b"".join(struct.pack("<h", max(-32767, min(32767, o))) for o in ornekler))
    return tampon.getvalue()


_GUVENLIK_DUVARI = {"zaman": -1e9, "durum": None}


def guvenlik_duvari_durumu() -> dict | None:
    """Windows güvenlik duvarı profilleri açık mı? {"Etki alanı": True, ...} · Windows değilse ya
    da okunamazsa None. 30 sn önbellek (kontrol listesi sık yenilenir, komut ~0,2 sn sürer)."""
    if sys.platform != "win32":
        return None
    simdi = time.monotonic()
    if simdi - _GUVENLIK_DUVARI["zaman"] < 30.0:
        return _GUVENLIK_DUVARI["durum"]
    _GUVENLIK_DUVARI["zaman"] = simdi
    try:
        import subprocess
        cikti = subprocess.run(["netsh", "advfirewall", "show", "allprofiles", "state"], capture_output=True,
                               timeout=3, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        metin = cikti.decode("utf-8", errors="ignore") + cikti.decode("cp857", errors="ignore")
    except (OSError, ValueError, Exception):
        _GUVENLIK_DUVARI["durum"] = None
        return None
    durum, profil = {}, None
    adlar = {"domain": "Etki alanı", "etki": "Etki alanı", "private": "Özel", "özel": "Özel", "ozel": "Özel",
             "public": "Ortak", "ortak": "Ortak", "genel": "Ortak"}
    for satir in metin.splitlines():
        kucuk = satir.strip().lower()
        for anahtar, ad in adlar.items():
            if kucuk.startswith(anahtar) and ("profil" in kucuk or "profile" in kucuk):
                profil = ad
        if profil and (kucuk.startswith("state") or kucuk.startswith("durum")):
            deger = kucuk.split()[-1] if kucuk.split() else ""
            durum[profil] = deger in ("on", "açık", "açik", "acik")
            profil = None
    _GUVENLIK_DUVARI["durum"] = durum or None
    return _GUVENLIK_DUVARI["durum"]


def sayi_mi(deger) -> float | None:
    """(4.1) Sayıysa float, değilse None (işçilerin alanları okunurken: eksik / beklenmedik değer düşürmesin)."""
    return float(deger) if isinstance(deger, (int, float)) and not isinstance(deger, bool) else None


def wav_saglam_mi(yol: str) -> bool:
    """Dosya eksiksiz bir 16 bit mono WAV mı? (bozuk / yarım kopyalanmışsa yeniden üretilir)"""
    import wave
    try:
        with wave.open(yol, "rb") as w:
            uygun = w.getnchannels() == 1 and w.getsampwidth() == 2 and w.getnframes() > 1000
            beklenen = 44 + w.getnframes() * 2
        return uygun and os.path.getsize(yol) == beklenen
    except (OSError, EOFError, wave.Error):
        return False


class Amblem(TemaliParca):
    """Sol üstteki takım logosu: amblem ve ARES yazısı yan yana (ui/simgeler/ares_logo_yatay*.png)."""
    DOSYALAR = {True: "ares_logo_yatay.png", False: "ares_logo_yatay_gunduz.png"}
    YUKSEKLIK = 22

    def _genislik(self) -> int:
        resim = self._resimler[True]
        if resim.isNull() or resim.height() == 0:
            return 0
        return round(self.YUKSEKLIK * resim.width() / resim.height()) + 4

    AMBLEM_ORANI = 0.49

    def __init__(self, parent=None):
        super().__init__(parent)
        klasor = os.path.join(os.path.dirname(os.path.abspath(__file__)), "simgeler")
        self._resimler = {g: QPixmap(os.path.join(klasor, ad)) for g, ad in self.DOSYALAR.items()}
        self.kompakt = True
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def tam_genislik(self) -> int:
        return self._genislik()

    def kucuk_genislik(self) -> int:
        return round((self._genislik() - 4) * self.AMBLEM_ORANI) + 4

    def kompakt_ayarla(self, kompakt: bool):
        if kompakt != self.kompakt:
            self.kompakt = kompakt
            self.updateGeometry()
            self.update()

    def sizeHint(self):
        return QSize(self.kucuk_genislik() if self.kompakt else self.tam_genislik(), 30)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, olay):
        resim = self._resimler[self.gece]
        if resim.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rh = min(self.height() - 2, self.YUKSEKLIK)
        rw = rh * resim.width() / resim.height()
        kaynak = QRectF(resim.rect())
        if self.kompakt:
            rw *= self.AMBLEM_ORANI
            kaynak.setWidth(kaynak.width() * self.AMBLEM_ORANI)
        p.drawPixmap(QRectF(2, (self.height() - rh) / 2, rw, rh), resim, kaynak)
        p.end()


class BolumBasligi(QLabel):
    """Taktik paneldeki küçük bölüm başlıkları (KİLİTLENME, TAKTİK RADAR...)."""

    def __init__(self, metin: str, parent=None):
        super().__init__(metin, parent)
        self.setObjectName("bolumBasligi")
        f = self.font()
        f.setBold(True)
        f.setPointSizeF(8.5)
        self.setFont(f)


class KomutaPenceresi(AnaPencereV3):
    """Sürüm 3 + komuta kabuğu. Eski kodun widget adları aynen durur; yeni parçalar Sürüm 3'ün
    kurduğu pencerenin çevresine eklenir (Sürüm 3'ün hiçbir satırı değişmedi)."""

    TAKTIK_GENISLIK = 330

    def __init__(self):
        super().__init__()
        self.setWindowTitle("ARES KOMUTA — Savaşan İHA Yer Kontrol İstasyonu (Sürüm 4)")
        self._komuta_zamanlayici = QTimer(self)
        self._komuta_zamanlayici.timeout.connect(self._komuta_yenile)
        self._komuta_zamanlayici.start(500)
        self._komuta_yenile()


    def _arayuzu_kur(self):
        self.jetson = JetsonAlici(config.JETSON_UDP_PORTU, self)
        self.skor = SkorTahmini()
        self._otonom_gecmisi = deque(maxlen=1500)
        self._islenen_kilitler = deque(maxlen=60)
        self._son_kilit_takim = None
        self._toplam_kilit = 0
        self._secili_hedef = None
        self._adaylar: list = []
        self._onceki_arm = False
        self._onceki_mod = ""
        self._onceki_kamikaze = ""
        self._kamikaze_zaman = [None, None]
        self._tehdit_zamani: dict = {}
        self._rakip_izi: dict = {}
        self._rakip_gelis = time.monotonic()
        self._batarya_gecmisi = deque(maxlen=400)
        self._batarya_seviye = "iyi"
        self._onceki_kirmizi: set = set()
        self._onceki_sari: set = set()
        self._esitlenecek: set = set()
        self._ucus_baslangic = None
        self._ucus_kilit_baslangic = 0
        self._son_ozet = ""
        self.ses = None
        self._kilit_sesi = None
        self.hakem = HakemGozu()
        self.kanit_tamponu = KanitTamponu()
        self.kanit = KanitIsleri(self.kanit_tamponu)
        self.musabaka_videosu = MusabakaKaydi()
        self._hakem_no = 0
        self._hakem_bekleyen: dict = {}
        self._kamikaze_karari = None
        self._kamikaze_irtifa = None
        self._kanit_no = 0
        self._kanit_penceresi = None
        self._saglik_kirmizi: set = set()
        self._saglik_son_uyari: dict = {}
        self._arayuz_gecikme = deque(maxlen=80)
        self._son_hizli = None
        self._acilis = time.monotonic()
        self._rtl_oneri_soruldu = False
        self._rtl_autoland_uyarildi = False
        self._kamerayi_kanitli_yap()
        super()._arayuzu_kur()
        self._komuta_kur()
        self._gorunum_uygula(kaydet=False)

    def _ust_cubugu_birlestir(self, ana, kd):
        """Sürüm 3'ün üst çubuğunu bu şeritle birleştirir (tek çubuk):
        - Butonlar (Ayarlar, MAVLink Bağlan / Kes, Sunucuya Bağlan, Kontrol, Kayıt, ☰ Diğer)
          şeridin sağına taşınır. Aynı nesneler: işlevleri değişmez.
        - Lambalarla çakışan yazılar gizlenir: adres (Ayarlar'da var), "● Bağlandı" (MAVLink
          lambası), "● Sunucu yok" (Sunucu lambası). Link kalitesi MAVLink lambasına, uçuş süresi
          "Süre" lambasına, sunucu saati "Saat" lambasının açıklamasına taşındı (_cipler).
        Eski kod bu widget'lara adlarıyla ulaştığı için hiçbiri silinmez, sadece gizlenir."""
        butonlar = (self.btn_ayar, self.btn_mav, self.btn_sunucu, self.btn_kontrol, self.btn_kayit, self.btn_diger)
        ust = None
        for i in range(ana.count()):
            alt = ana.itemAt(i).layout()
            if alt is not None and alt.indexOf(self.btn_mav) >= 0:
                ust = alt
                break
        if ust is None:
            return
        kd.addSpacing(6)
        self.yki_dugmeleri = {}
        for ad, yazi in (("QGC", "QGC"), ("MP", "MP")):
            b = QPushButton(yazi)
            b.setObjectName("yanYki")
            b.clicked.connect(lambda _=False, a=ad: self._diger_yki(a))
            b.setVisible(diger_yki.exe_bul(ad) is not None)
            self.yki_dugmeleri[ad] = b
            kd.addWidget(b)
        self._yki_durum = {}
        for b in butonlar:
            ust.removeWidget(b)
            kd.addWidget(b)
        for w in (self.lbl_adres, self.lbl_mav, self.lbl_link, self.lbl_sunucu, self.lbl_sure, self.lbl_saat):
            ust.removeWidget(w)
            w.hide()
        for i in range(ana.count()):
            if ana.itemAt(i).layout() is ust:
                self._eski_ust_cubuk = ana.takeAt(i)
                break
        self.btn_kontrol.setText("✓ Kontrol")
        self.btn_kontrol.setToolTip("Uçuş öncesi kontrol listesi")

    def _komuta_kur(self):
        merkez = self.centralWidget()
        ana = merkez.layout()

        t = IrtifaTermometresi()
        t.en_dusuk, t.en_yuksek = float(config.UCUS_MIN_IRTIFA_M), float(config.UCUS_MAX_IRTIFA_M)
        t.kamikaze = float(config.KAMIKAZE_MIN_DALIS_IRTIFA_M)
        t.pay = float(getattr(config, "IRTIFA_UYARI_PAYI_M", 10))
        t.setToolTip(f"İrtifa: en düşük {t.en_dusuk:.0f} m, en yüksek {t.en_yuksek:.0f} m (dışı sınır ihlali), "
                     f"kamikaze dalışı en az {t.kamikaze:.0f} m")
        self.irtifa_termometresi = t
        self._irtifa_disarida = False
        self._min_irtifa_asildi = False
        sira = ana.indexOf(self.yatay)
        if sira >= 0:
            ana.removeWidget(self.yatay)
            govde = QWidget()
            gd = QHBoxLayout(govde)
            gd.setContentsMargins(0, 0, 0, 0)
            gd.setSpacing(4)
            gd.addWidget(t)
            gd.addWidget(self.yatay, 1)
            ana.insertWidget(sira, govde, 1)
        else:
            t.setParent(self.gorunum)
            t.setFixedWidth(46)
            t.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.gorunum.hud_yani = t
            self.gorunum._gorunurlukleri_uygula()
            self.gorunum.yerlestir()

        self.komuta_seridi = QWidget()
        kd = QHBoxLayout(self.komuta_seridi)
        kd.setContentsMargins(2, 0, 2, 0)
        kd.setSpacing(6)
        self.komuta_seridi.setObjectName("komutaSeridi")
        self.komuta_seridi.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.amblem = Amblem()
        kd.addWidget(self.amblem)
        self.evre_seridi = EvreSeridi()
        self.evre_seridi.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.evre_seridi.setMinimumWidth(60)
        kd.addWidget(self.evre_seridi, 1)
        self.durum_cipleri = DurumCipleri()
        kd.addWidget(self.durum_cipleri)
        ana.insertWidget(0, self.komuta_seridi)
        self._ust_cubugu_birlestir(ana, kd)

        self.taktik = QWidget()
        self.taktik.setObjectName("taktikPaneli")
        td = QVBoxLayout(self.taktik)
        td.setContentsMargins(6, 2, 2, 2)
        td.setSpacing(4)
        td.addWidget(BolumBasligi("KİLİTLENME"))
        self.kadran = KilitKadrani(config.KILITLENME_SURESI_SN)
        td.addWidget(self.kadran)
        td.addWidget(BolumBasligi("RADAR"))
        self.radar = TaktikRadar()
        self.radar.yari_aci = config.RAKIP_KAMERA_YARI_ACI
        self.radar.koni_menzil = config.RAKIP_TEHDIT_MESAFE_M
        self.radar.hedef_secildi.connect(self._hedef_sec)
        self.radar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        td.addWidget(self.radar, 2)
        self.lbl_tehdit = QLabel()
        self.lbl_tehdit.setWordWrap(True)
        self.lbl_tehdit.setVisible(False)
        td.addWidget(self.lbl_tehdit)
        self.btn_kacin = QPushButton("KAÇIN")
        self.btn_kacin.setToolTip("Kısayol: F5\nBize kilitlenebilen rakibin kamera konisinden en kısa dönüşle çık:\n"
                                  "rakibin burnuna dik yönde, HSS'lere ve sınıra girmeyen bir noktaya GUIDED\n"
                                  "gider (şartname 6.1.7: YKİ'den nokta göndermek otonomiyi bozmaz).\n"
                                  "Sonra görevi sürdürmek için AUTO.")
        self.btn_kacin.clicked.connect(self._kacin)
        self.btn_kacin.setEnabled(False)
        td.addWidget(self.btn_kacin)
        self.lbl_hedef_baslik = BolumBasligi("HEDEF ADAYLARI")
        td.addWidget(self.lbl_hedef_baslik)
        self.hedef_tablosu = QTableWidget(0, 5)
        self.hedef_tablosu.setHorizontalHeaderLabels(["Takım", "Mesafe", "Açı", "İrtifa", "Durum"])
        self.hedef_tablosu.verticalHeader().setVisible(False)
        self.hedef_tablosu.verticalHeader().setDefaultSectionSize(24)
        self.hedef_tablosu.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.hedef_tablosu.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.hedef_tablosu.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.hedef_tablosu.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.hedef_tablosu.setMinimumHeight(70)
        self.hedef_tablosu.cellClicked.connect(lambda satir, _s: self._hedef_satiri(satir))
        self.hedef_tablosu.cellDoubleClicked.connect(lambda satir, _s: self._hedefe_yonel(satir))
        self.hedef_tablosu.setToolTip("Rakipler kilitlenmeye uygunluğa göre sıralı: önce kameramızın konisindekiler,\n"
                                      "sonra burnumuza yakın ve yakın olanlar. Açı: - sol, + sağ.\n"
                                      "Tıkla: haritada ve radarda işaretle · çift tık: hedefe yönel (GUIDED)")
        td.addWidget(self.hedef_tablosu, 3)
        satir = QHBoxLayout()
        self.btn_yonel = QPushButton("Hedefe Yönel")
        self.btn_yonel.setToolTip("Seçili rakibin şu anki konumuna git (GUIDED, yol HSS / sınır için denetlenir)")
        self.btn_yonel.clicked.connect(lambda: self._hedefe_yonel(None))
        satir.addWidget(self.btn_yonel)
        self.btn_hedef_birak = QPushButton("Seçimi Bırak")
        self.btn_hedef_birak.clicked.connect(lambda: self._hedef_sec(None))
        satir.addWidget(self.btn_hedef_birak)
        td.addLayout(satir)
        td.addStretch(0)
        self._tehdit_gorunumu = None
        self._kacin_gorunumu(False)
        self.yatay.addWidget(self.taktik)
        self.yatay.setCollapsible(2, True)
        self.yatay.setStretchFactor(2, 0)
        sol = self.yatay.sizes()[0] if self.yatay.sizes() else 390
        sag = self._ayarlar.value("v4/taktik_genislik", self.TAKTIK_GENISLIK, type=int)
        self.yatay.setSizes([max(320, sol), 900, max(260, min(sag, 520))])
        self.taktik.setVisible(self._ayarlar.value("v4/taktik", True, type=bool))

        self.alt_pano = QWidget()
        ad = QVBoxLayout(self.alt_pano)
        ad.setContentsMargins(0, 0, 0, 0)
        ad.setSpacing(2)
        satir = QHBoxLayout()
        satir.setSpacing(6)
        self.saglik_seridi = SaglikSeridi()
        self.saglik_seridi.setToolTip("Sistem sağlığı: zincirin her halkası (üstüne gel: ayrıntı). Yeni kırmızıda "
                                      "kayıt + bip. Eşikler: config.py → SAGLIK_...")
        satir.addWidget(self.saglik_seridi)
        self.ucak_sagligi = UcakSagligi()
        self.ucak_sagligi.yatay = True
        satir.addWidget(self.ucak_sagligi)
        self._titresim_izleyici = TitresimIzleyici()
        self.btn_loglar = QPushButton("Uçak Logları")
        self.btn_loglar.setToolTip("Uçağın SD kartındaki uçuş loglarını (.bin) indir: kaza / tuhaf davranış sonrası\n"
                                   "sebep bu dosyada bulunur (Mission Planner / UAV Log Viewer ile açılır)")
        self.btn_loglar.clicked.connect(self._loglari_ac)
        satir.addWidget(self.btn_loglar)
        self.btn_parametreler = QPushButton("Parametreler")
        self.btn_parametreler.setToolTip("Uçağın parametrelerini ara, değiştir, uçağa yaz")
        self.btn_parametreler.clicked.connect(self._parametre_duzenleyiciyi_ac)
        satir.addWidget(self.btn_parametreler)
        satir.addSpacing(10)
        self.puan_panosu = PuanPanosu()
        satir.addWidget(self.puan_panosu, 1)
        self.btn_ftp = QPushButton("FTP ✔")
        self.btn_ftp.setToolTip("Müsabaka videosunu FTP'ye elle yükledim: geri sayımı kapat")
        self.btn_ftp.clicked.connect(self._ftp_yuklendi)
        satir.addWidget(self.btn_ftp)
        self.btn_ftp.setVisible(False)
        satir.addStretch(0)
        self.btn_kanit = QPushButton("Kanıtlar")
        self.btn_kanit.clicked.connect(self._kanitlari_goster)
        self.btn_kanit.setVisible(False)
        ad.addLayout(satir)
        self.olay_seridi = OlaySeridi()
        self.olay_seridi.musabaka_sn = float(config.UCUS_SURE_LIMITI_SN)
        self.olay_seridi.setParent(self.alt_pano)
        self.olay_seridi.hide()
        ana.addWidget(self.alt_pano)

        self._kamikaze_kutusunu_kur()

        self.hakem_sekmesi = HakemSekmesi(self.hakem, lambda: self.sunucu, self.kayit.ekle)
        self.sekmeler.addTab(self.hakem_sekmesi, "Hakem")
        self.sekmeler.setTabToolTip(self.sekmeler.count() - 1, "Hakem Gözü kararları ve paket denetçisi (Ctrl+7)")
        if self._ayarlar.value("v4/hakem_sekmesi", False, type=bool):
            self.sekmeler.setCurrentWidget(self.hakem_sekmesi)

        menu = self.btn_diger.menu()
        ilk = menu.actions()[0] if menu.actions() else None
        self.act_kopru = QAction("MP / QGC köprüsü", self)
        self.act_kopru.setCheckable(True)
        self.act_kopru.setChecked(self._ayarlar.value("v4/kopru", False, type=bool) or "--kopru" in sys.argv)
        self.act_kopru.setToolTip("Uçaktan gelen MAVLink'i QGroundControl'e (UDP 14550, kendiliğinden bağlanır) ve "
                                  "Mission Planner'a (UDP 14551) aktarır; komutlarını uçağa iletir.")
        self.act_kopru.toggled.connect(self._kopru_degisti)
        self.act_taktik = QAction("Taktik paneli\tF6", self)
        self.act_taktik.setCheckable(True)
        self.act_taktik.setChecked(self.taktik.isVisible() or self._ayarlar.value("v4/taktik", True, type=bool))
        self.act_taktik.toggled.connect(self._taktik_goster)
        menu.insertAction(ilk, self.act_kopru)
        menu.insertAction(ilk, self.act_taktik)
        try:
            from ui.ses import SesYoneticisi
            self.ses = SesYoneticisi(self)
        except Exception:
            self.ses = None
        if self.ses is not None:
            self.act_ses = QAction("Sesli uyarı", self)
            self.act_ses.setToolTip("Tehdit, kırmızı uyarı ve kilitlenme sesleri")
            self.act_ses.setCheckable(True)
            self.act_ses.setChecked(bool(self.ses.alarm_acik))
            self.act_ses.toggled.connect(self.ses.alarm_ayarla)
            menu.insertAction(ilk, self.act_ses)
            self._kilit_sesi = self._kilit_sesi_kur()
        self.act_ozet = QAction("Son uçuş özeti…", self)
        self.act_ozet.triggered.connect(self._ozeti_goster)
        menu.insertAction(ilk, self.act_ozet)
        self.act_kanit = QAction("Müsabaka videosu ve kanıtlar…", self)
        self.act_kanit.triggered.connect(self._kanitlari_goster)
        menu.insertAction(ilk, self.act_kanit)
        self.act_tel_test = QAction("Telemetri Testi…", self)
        self.act_tel_test.triggered.connect(self._telemetri_testi)
        menu.insertAction(ilk, self.act_tel_test)
        self.act_klasor = QAction("Kayıt klasörünü aç", self)
        self.act_klasor.setToolTip("Uçuş özetleri, ekran görüntüleri (F12), kanıt klipleri, telemetri ve hata kayıtları")
        self.act_klasor.triggered.connect(self._kayit_klasorunu_ac)
        menu.insertAction(ilk, self.act_klasor)
        self.act_param_kaydet = QAction("Uçak parametrelerini kaydet…", self)
        self.act_param_kaydet.setToolTip("Uçaktaki bütün parametreleri kayitlar\\parametreler\\ altına .param "
                                         "dosyası olarak yedekler (Mission Planner ve QGC de açar)")
        self.act_param_kaydet.triggered.connect(self._parametreleri_kaydet)
        menu.insertAction(ilk, self.act_param_kaydet)
        self.act_param_yukle = QAction("Uçak parametrelerini yükle…", self)
        self.act_param_yukle.setToolTip("Bir .param dosyasındaki değerleri uçağa yazar: önce farkları gösterip onay "
                                        "ister. Sadece uçak DISARM'dayken.")
        self.act_param_yukle.triggered.connect(self._parametreleri_yukle)
        menu.insertAction(ilk, self.act_param_yukle)
        self.act_rtl = QAction("RTL_AUTOLAND'ı düzelt…", self)
        self.act_rtl.setToolTip("Rotada iniş dizisi (DO_LAND_START) varken RTL_AUTOLAND = 0 ise ArduPlane ARM olmaz. "
                                f"Bu, RTL_AUTOLAND = {config.RTL_AUTOLAND_ONERI} yazar.")
        self.act_rtl.triggered.connect(lambda: self._rtl_autoland_duzelt(sor=True))
        menu.insertAction(ilk, self.act_rtl)
        self.act_zarf = QAction("Gerçekçi uçuş limitlerini uygula…", self)
        self.act_zarf.setToolTip("Küçük sabit kanat İHA için gerçekçi limitleri uçağa yazar: en çok 45° yatış, "
                                 "±20/15° yunuslama, 4 m/s tırmanma / alçalma, yumuşak yön düzeltme")
        self.act_zarf.triggered.connect(self._gercekci_limitleri_uygula)
        menu.insertAction(ilk, self.act_zarf)
        menu.insertSeparator(ilk)

        self._kanit_zamanlayici = QTimer(self)
        self._kanit_zamanlayici.timeout.connect(self._kanit_sonuclarini_isle)
        self._kanit_zamanlayici.start(300)

        self._esitle_zamanlayici = QTimer(self)
        self._esitle_zamanlayici.setSingleShot(True)
        self._esitle_zamanlayici.timeout.connect(self._gorevi_esitle)

        self.jetson.kayit_mesaji.connect(self.kayit.ekle)
        self.jetson.durum_degisti.connect(self._kilit_ekranini_guncelle)
        self.jetson.kilitlenme_tamamlandi.connect(self._kilitlenme_geldi)
        self.jetson.kilitlenme_bitti.connect(self._kilit_koptu)
        self.jetson.qr_okundu.connect(self._qr_okundu)
        if self.jetson.baslat():
            self.kayit.ekle("bilgi", f"Jetson bekleniyor: UDP {self.jetson.port}")
        self._kilit_ekranini_guncelle()
        self.kayit.satir_eklendi.connect(self._olay_seridine)

    def _kamikaze_kutusunu_kur(self):
        kutu = QGroupBox("Kamikaze Bildirimi")
        kutu.setToolTip("Şartname: kamikaze puanı için dalış başlangıç / bitiş zamanı ve okunan QR metni\n"
                        "sunucuya bildirilir (/api/kamikaze_bilgisi). QR metnini Jetson okuyunca kendiliğinden\n"
                        "dolar; okunamadıysa videodan bakıp elle yazın.")
        f = QFormLayout(kutu)
        self.kamikaze_qr = QLineEdit()
        self.kamikaze_qr.setPlaceholderText("Jetson okuyunca dolar ya da elle yaz")
        f.addRow("QR metni:", self.kamikaze_qr)
        self.lbl_dalis = []
        for i, ad in enumerate(("Dalış başlangıcı:", "Dalış bitişi:")):
            satir = QHBoxLayout()
            etiket = QLabel("—")
            etiket.setObjectName("degerEtiketi")
            satir.addWidget(etiket, 1)
            dugme = QPushButton("Şimdi")
            dugme.setToolTip("Bu anı yaz (Jetson dalışı kendisi yaptıysa operatör işaretler)")
            dugme.clicked.connect(lambda _=False, sira=i: self._dalis_zamani(sira, time.time()))
            satir.addWidget(dugme)
            f.addRow(ad, satir)
            self.lbl_dalis.append(etiket)
        self.chk_kamikaze_oto = QCheckBox("Dalış bitince otomatik bildir")
        self.chk_kamikaze_oto.setToolTip("Kamikaze dalışı bitince QR metni varsa sunucuya kendiliğinden bildirilir")
        self.chk_kamikaze_oto.setChecked(True)
        f.addRow(self.chk_kamikaze_oto)
        self.btn_kamikaze_bildir = QPushButton("Kamikazeyi Sunucuya Bildir")
        self.btn_kamikaze_bildir.setObjectName("onayButonu")
        self.btn_kamikaze_bildir.clicked.connect(self._kamikaze_bildir)
        f.addRow(self.btn_kamikaze_bildir)
        self.lbl_kamikaze_durum = QLabel("")
        self.lbl_kamikaze_durum.setWordWrap(True)
        f.addRow(self.lbl_kamikaze_durum)
        sayfa = self.sekmeler.widget(S_GOREV)
        icerik = sayfa.widget() if hasattr(sayfa, "widget") else sayfa
        duzen = icerik.layout() if icerik is not None else None
        if duzen is not None:
            duzen.insertWidget(max(0, duzen.count() - 1), kutu)
        self.kamikaze_kutusu = kutu

    def _kisayollari_kur(self):
        super()._kisayollari_kur()
        for tus, eylem in (("F5", self._kacin), ("F12", self._ekran_goruntusu),
                           ("F6", lambda: self.act_taktik.setChecked(not self.act_taktik.isChecked())),
                           ("Ctrl+7", lambda: self.sekmeler.setCurrentWidget(self.hakem_sekmesi))):
            kisayol = QShortcut(QKeySequence(tus), self)
            kisayol.setContext(Qt.ShortcutContext.ApplicationShortcut)
            kisayol.activated.connect(eylem)

    def _yardim(self):
        QMessageBox.information(self, "Kısayollar (ARES Komuta)", KOMUTA_YARDIMI)


    def _mavlink_ac_kapa(self):
        """Eski fonksiyon işçiyi 'MavlinkWorker' adıyla kurar. Bu çağrı süresince o ad köprülü
        işçiyi gösterir; böylece bağlantı kodunun hiçbir satırı değişmeden köprü eklenir."""
        import ui.ana_pencere as taban
        yeni = self.mav is None
        onceki = taban.MavlinkWorker
        taban.MavlinkWorker = KopruluMavlinkWorker
        try:
            super()._mavlink_ac_kapa()
        finally:
            taban.MavlinkWorker = onceki
        if yeni and isinstance(self.mav, KopruluMavlinkWorker):
            self.mav.kopru_ayarla(self.act_kopru.isChecked())
            self.mav.dis_gorev_degisti.connect(self._dis_gorev_degisti)
            self.mav.parametre_geldi.connect(self._parametre_geldi)
            self.mav.parametre_yazildi.connect(self._parametre_yazildi)
            self.mav.tum_parametreler_geldi.connect(self._tum_parametreler_geldi)
            self.mav.toplu_yazma_bitti.connect(self._toplu_yazma_bitti)
            self._param_islem = None

    def _mavlink_durumu(self, bagli: bool, aciklama: str):
        super()._mavlink_durumu(bagli, aciklama)
        if not bagli and "HEARTBEAT kesildi" in aciklama and self.mav is not None and self.mav.anlik_veri().arm:
            self.kayit.ekle("hata", "UÇUŞTA BAĞLANTI KOPTU: uçak kendi failsafe'ini uygular (FS_SHORT / FS_LONG). "
                                    "Telsizi ve anteni kontrol edin; bağlantı dönünce kendiliğinden bağlanır.")
            self.olay_seridi.ekle("uyari", "Bağlantı koptu")
            self._ses_cal("kotu")
        if bagli and isinstance(self.mav, KopruluMavlinkWorker):
            self._rtl_autoland_uyarildi = False
            mav = self.mav
            QTimer.singleShot(2500, self, lambda: self._parametreleri_oku(mav))

    EMNIYET_PARAMETRELERI = ("RTL_AUTOLAND", "FS_GCS_ENABL", "FS_SHORT_ACTN", "FS_LONG_ACTN",
                             "FS_LONG_TIMEOUT", "THR_FAILSAFE")

    def _parametreleri_oku(self, mav):
        if mav is not self.mav or not isinstance(mav, KopruluMavlinkWorker):
            return
        for ad in self.EMNIYET_PARAMETRELERI:
            mav.parametre_iste(ad)

    def _yki_dugmelerini_yenile(self):
        """QGC / MP düğmelerinin noktası: yeşil = köprü üzerinden uçağa bağlı, gri = değil."""
        dugmeler = getattr(self, "yki_dugmeleri", None)
        if not dugmeler:
            return
        bagli = {}
        if self.act_kopru.isChecked() and isinstance(self.mav, KopruluMavlinkWorker):
            try:
                bagli = {KOPRU_KISA_AD.get(ad, ad): durum for ad, durum in self.mav.kopru_durumlari()}
            except Exception:
                bagli = {}
        gece = self._gece_mi()
        for ad, b in dugmeler.items():
            durum = ("iyi" if bagli.get(ad) else "", gece)
            if self._yki_durum.get(ad) == durum:
                continue
            self._yki_durum[ad] = durum
            pm = QPixmap(10, 10)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(renk(gece, durum[0] or "soluk"))
            p.drawEllipse(1, 1, 8, 8)
            p.end()
            b.setIcon(QIcon(pm))
            tam = diger_yki.ADLAR[ad]
            port = diger_yki.QGC_PORTU if ad == "QGC" else diger_yki.MP_PORTU
            b.setToolTip(f"{tam}: " + (f"köprü üzerinden uçağa bağlı (UDP {port})" if durum[0] else
                                       f"bağlı değil (köprü UDP {port})")
                         + "\nTıkla: öne getir, kapalıysa aç")

    def _diger_yki(self, ad: str):
        """Üst çubuktaki QGC / MP düğmesi: köprüyü aç, program açıksa öne getir, değilse aç."""
        if not self.act_kopru.isChecked():
            self.act_kopru.setChecked(True)
        tam = diger_yki.ADLAR[ad]
        if diger_yki.calisiyor_mu(ad):
            if not diger_yki.one_getir(ad):
                self.kayit.ekle("bilgi", f"{tam} açık (penceresi öne getirilemedi: görev çubuğundan açın)")
            return
        tamam, aciklama = diger_yki.baslat(ad)
        self.kayit.ekle("bilgi" if tamam else "uyari", aciklama)

    def _kopru_degisti(self, acik: bool):
        self._ayarlar.setValue("v4/kopru", acik)
        if isinstance(self.mav, KopruluMavlinkWorker):
            self.mav.kopru_ayarla(acik)
        elif acik:
            self.kayit.ekle("bilgi", "MP / QGC köprüsü uçağa bağlanınca açılacak")
        self._komuta_yenile()

    def _dis_gorev_degisti(self, tip: int, kaynak: str):
        """MP / QGC uçağın rotasını (0) ya da sınırını (1) değiştirdi: kısa bekleyip yeniden çek."""
        self._esitlenecek.add(int(tip))
        if not self._esitle_zamanlayici.isActive():
            self._esitle_zamanlayici.start(1200)

    def _gorevi_esitle(self):
        turler, self._esitlenecek = self._esitlenecek, set()
        if self.mav is None or not self.mav.anlik_veri().bagli:
            return
        if 0 in turler:
            self.kayit.ekle("bilgi", "Uçaktaki rota başka bir yer istasyonundan (Mission Planner / QGroundControl) "
                                     "değişti: rota uçaktan yeniden çekiliyor")
            self.olay_seridi.ekle("bilgi", "Rota MP / QGC'den güncellendi")
            self._dis_rota_bekleniyor = True
            self._rotayi_kendiliginden_cek()
        if 1 in turler:
            self.kayit.ekle("bilgi", "Uçaktaki sınır başka bir yer istasyonundan değişti: sınır çekiliyor")
            QTimer.singleShot(3000 if 0 in turler else 0,
                              lambda: self.mav.cit_indir() if self.mav is not None else None)

    def _sunucu_ac_kapa(self):
        """Eski fonksiyon işçiyi 'SunucuWorker' adıyla kurar. Bu çağrı süresince o ad Komuta'nın
        işçisini (paket denetçili, Hakem Gözü'ne telemetri yazan) kuran fonksiyonu gösterir."""
        import ui.ana_pencere as taban
        yeni = self.sunucu is None
        onceki = taban.SunucuWorker
        taban.SunucuWorker = self._sunucu_iscisi_kur
        try:
            super()._sunucu_ac_kapa()
        finally:
            taban.SunucuWorker = onceki
        s = self.sunucu
        if yeni and s is not None:
            s.kamikaze_sonucu.connect(self._kamikaze_sonucu)
            s.kilitlenme_sonucu.connect(self._kilitlenme_sonucu)
            if isinstance(s, KomutaSunucuWorker):
                s.uc_nokta_sonucu.connect(self.hakem_sekmesi.test_sonucu)
                self.hakem_sekmesi.test_sonuclari = None
                s.uc_nokta_testi()

    def _sunucu_iscisi_kur(self, telemetri_kaynagi):
        """İşçi başlamadan (start) önce Sürüm 4 ayarları yapılır: ilk pakette de geçerli olsun."""
        hz = getattr(config, "KOMUTA_TELEMETRI_HZ", None)
        try:
            hz = float(hz) if hz else 0.0
        except (TypeError, ValueError):
            hz = 0.0
        if hz > 0:
            istenen, hz = hz, min(max(hz, 1.0), 2.0)
            config.SUNUCU_TELEMETRI_HZ = hz
            if istenen != hz:
                self.kayit.ekle("uyari", f"Telemetri hızı {istenen:g} Hz izin verilen 1-2 Hz dışında: "
                                         f"{hz:g} Hz kullanılıyor")
            else:
                self.kayit.ekle("bilgi", f"Komuta telemetri hızı: {hz:g} Hz")
        s = KomutaSunucuWorker(telemetri_kaynagi)
        s.hakem = self.hakem
        s.kilit_bilgisi = self.jetson.mantik.telemetri_alanlari
        s.sunucu_saatiyle = True
        s.hss_yoklama_sn = config.SUNUCU_HSS_YOKLAMA_SN
        return s

    def _hss_geldi(self, bolgeler: list):
        onceki = sum(1 for b in self._hss if b.get("kaynak") == "sunucu")
        super()._hss_geldi(bolgeler)
        if hasattr(self, "olay_seridi"):
            self.olay_seridi.hss_durumu(bool(bolgeler))
        if len(bolgeler) != onceki and hasattr(self, "olay_seridi"):
            metin = f"HSS duyurusu: {len(bolgeler)} bölge" if bolgeler else "HSS duyurusu kalktı"
            self.olay_seridi.ekle("uyari", metin)
            if len(bolgeler) > onceki:
                self.kayit.ekle("uyari", f"⚠ YENİ HSS DUYURUSU: {len(bolgeler)} bölge haritada (kalkan ve rota "
                                         f"kontrolü yeni bölgelerle çalışıyor)")


    def _kilit_araligi(self, olay: dict):
        try:
            if "yerel_bitis" in olay:
                return float(olay["yerel_baslangic"]), float(olay["yerel_bitis"])
            bas, bit = float(olay["start_time"]), float(olay["end_time"])
        except (KeyError, TypeError, ValueError):
            return None
        return (bas, bit) if bit > 1e9 else None

    def _ayni_kilit(self, aralik, takim) -> bool:
        """Zaman aralıkları çakışıyor ve takım aynıysa (ya da biri bilinmiyorsa) aynı kilitlenmedir."""
        bas, bit = aralik
        return any(bas <= b2 + 1.0 and b1 - 1.0 <= bit and (takim is None or t is None or takim == t)
                   for b1, b2, t in self._islenen_kilitler)

    def _otonom_miydi(self, sure: float) -> bool:
        """Kilitlenme boyunca uçak otonom moddaydı mı? (otonom_kilitlenme 1 / 0)"""
        simdi = time.monotonic()
        ornekler = [o for t, o in self._otonom_gecmisi if t >= simdi - sure - 1.5]
        if ornekler:
            return all(ornekler)
        return bool(self._telemetri_al().otonom_mu)

    def _kilitlenme_geldi(self, olay: dict):
        if not hasattr(self, "jetson"):
            super()._kilitlenme_geldi(olay)
            return
        olay = dict(olay)
        fark = self.jetson.mantik.saat_farki
        if "yerel_bitis" not in olay and fark is not None:
            try:
                olay["yerel_baslangic"] = float(olay["start_time"]) + fark
                olay["yerel_bitis"] = float(olay["end_time"]) + fark
            except (KeyError, TypeError, ValueError):
                pass
        aralik = self._kilit_araligi(olay)
        takim = (olay.get("target_info") or {}).get("takim_numarasi")
        if aralik and self._ayni_kilit(aralik, takim):
            self.kayit.ekle("bilgi", "Aynı kilitlenme Jetson'ın kayıt dosyasından da geldi: bir kez sayıldı")
            return
        if aralik:
            self._islenen_kilitler.append((aralik[0], aralik[1], takim))
        try:
            sure = float(olay.get("duration") or 0)
        except (TypeError, ValueError):
            sure = 0.0
        if sure <= 0:
            try:
                sure = max(0.0, float(olay["end_time"]) - float(olay["start_time"]))
            except (KeyError, TypeError, ValueError):
                sure = 0.0
        olay["duration"] = round(sure, 3)
        engel = self._kilit_gonderim_engeli()
        otonom = self._otonom_miydi(sure)
        bas, bit = aralik if aralik else (time.time() - sure, time.time())
        karar = None
        if not engel:
            karar = self.hakem.kilit_denetle(bas, bit, otonom, takim, self._son_kilit_takim,
                                             telemetri_bekleniyor=self.sunucu is not None)
            if not karar.gonder:
                karar.sonuc = "gönderilmedi"
                self._hakem_yenile()
        if sure < config.KILITLENME_SURESI_SN - 0.05:
            self.kilitlenme.goster(olay, self._toplam_kilit)
            self.kayit.ekle("uyari", f"Kilitlenme kaydı {sure:.1f} sn: {config.KILITLENME_SURESI_SN:.0f} sn'den kısa, "
                                     f"sunucuya GÖNDERİLMEDİ (hatalı kilitlenme cezası riski)")
            self.olay_seridi.ekle("uyari", f"Kısa kilit {sure:.1f} sn: gönderilmedi")
            return
        if not engel and takim is not None and takim == self._son_kilit_takim:
            self.kilitlenme.goster(olay, self._toplam_kilit)
            self.kayit.ekle("uyari", f"Takım {takim}'e üst üste kilitlenme sayılmaz (şartname: önce başka bir İHA'ya "
                                     f"kilitlenin). Hatalı kilitlenme cezası almamak için sunucuya GÖNDERİLMEDİ.")
            self.olay_seridi.ekle("uyari", f"Takım {takim} tekrar: gönderilmedi")
            return
        olay["otonom"] = 1 if otonom else 0
        if karar is not None:
            self._hakem_no += 1
            olay["hakem_no"] = self._hakem_no
        super()._kilitlenme_geldi(olay)
        if not engel:
            self._toplam_kilit += 1
            if takim is not None and sure >= config.KILITLENME_SURESI_SN:
                self._son_kilit_takim = takim
            self.kilitlenme.goster(olay, self._toplam_kilit)
            hedef = f" · Takım {takim}" if takim is not None else ""
            self.olay_seridi.ekle("kilit", f"Kilitlenme{hedef} · {sure:.1f} sn" + ("" if olay["otonom"] else " (elle)"))
            self.kadran.ayarla(son_tamam=time.monotonic())
            self._ses_cal("kilit")
            kanit = self._kanit_planla(bas, bit, takim)
            if self.sunucu is None:
                self.kayit.ekle("uyari", "Kilitlenme sunucuya gitmedi: önce 'Sunucuya Bağlan'")
                karar.sonuc = "gönderilmedi (sunucu yok)"
            else:
                self._hakem_bekleyen[self._hakem_no] = (karar, kanit)
            self._hakem_bildir(karar)
            if karar.telemetri_bekliyor:
                bekle = max(0.0, bit + float(getattr(config, "KURAL_KILIT_PENCERE_SONRA_SN", 1.0)) + 0.4 - time.time())
                QTimer.singleShot(int(bekle * 1000), self, lambda k=karar: self._hakem_telemetri(k))

    def _kilitlenme_sonucu(self, basarili: bool, olay: dict):
        if basarili:
            self.skor.kilitlenme(bool(olay.get("otonom", 1)), time.monotonic())
        try:
            no = int(olay.get("hakem_no") or 0)
        except (TypeError, ValueError):
            no = 0
        karar, kanit = self._hakem_bekleyen.pop(no, (None, None))
        if karar is not None:
            karar.sonuc = "kabul" if basarili else f"red / hata: {self._son_paket_anlami('/api/kilitlenme_bilgisi')}"
            self._hakem_yenile()
        if kanit is not None:
            kanit.kabul = basarili

    def _hakem_bildir(self, karar):
        seviye = {"iyi": "basari", "orta": "uyari", "kotu": "hata"}.get(karar.seviye, "bilgi")
        sorunlar = [n[2:] for n in karar.nedenler if n[:1] in ("⚠", "✘")]
        self.kayit.ekle(seviye, f"Hakem Gözü: {karar.ozet}" + (" — " + "; ".join(sorunlar) if sorunlar else ""))
        self._hakem_yenile()

    def _hakem_telemetri(self, karar):
        """Hakemin telemetri penceresi kapandı: kilit telemetride görünüyor muydu?"""
        self.hakem.telemetri_dogrula(karar)
        son = karar.nedenler[-1] if karar.nedenler else ""
        if son.startswith("⚠"):
            self.kayit.ekle("uyari", f"Hakem Gözü (telemetri): {son[2:]}")
        self._hakem_yenile()

    def _hakem_yenile(self):
        if hasattr(self, "hakem_sekmesi") and self.sekmeler.currentWidget() is self.hakem_sekmesi:
            self.hakem_sekmesi.yenile()

    def _son_paket_anlami(self, yol_sonu: str) -> str:
        s = self.sunucu
        paketler = s.paket_listesi() if isinstance(s, KomutaSunucuWorker) else []
        for p in reversed(paketler):
            if p["yol"].endswith(yol_sonu):
                return f"HTTP {p['kod']} {p['anlam']}" if p["kod"] is not None else p["anlam"]
        return "cevap yok"

    def _kamerayi_kanitli_yap(self):
        """Kamera işçisini kanıt tamponlu olanla değiştir (ui/komuta_kanit.py). Sadece bu (Komuta)
        işleminde: eski arayüzler kendi işlemlerinde eski işçiyi kullanır."""
        import ui.kamera_paneli as kamera_modulu
        onceki = kamera_modulu.KameraWorker
        self._eski_kamera_iscisi = onceki.__mro__[1] if onceki is KanitliKameraWorker else onceki
        jetson = self.jetson
        KanitliKameraWorker.tampon = self.kanit_tamponu
        KanitliKameraWorker.kanit_acik = bool(getattr(config, "KANIT_ACIK", True))
        KanitliKameraWorker.kilit_durumu = lambda: jetson.durum
        KanitliKameraWorker.musabaka = self.musabaka_videosu
        self.musabaka_videosu.kilit_durumu = lambda: jetson.durum
        self.musabaka_videosu.saat_farki = lambda: (sayi_mi(getattr(self.sunucu, "saat_farki_sn", None))
                                                    if self.sunucu is not None else None)
        kamera_modulu.KameraWorker = KanitliKameraWorker

    def _kanit_planla(self, bas: float, bit: float, takim):
        """Kilit bittikten KANIT_SONRA_SN sonra klibi yazdır (arka planda). KanitKaydi ya da None."""
        if not getattr(config, "KANIT_ACIK", True):
            return None
        self._kanit_no += 1
        no = self._kanit_no
        klasor = getattr(config, "KANIT_KLASORU", os.path.join("kayitlar", "kanit"))
        kayit = KanitKaydi(no, takim, bas, bit, yol=os.path.join(klasor, dosya_adi(no, takim, bit)))
        self.kanit.kayitlar.append(kayit)
        if not self.kamera.calisiyor:
            kayit.durum, kayit.aciklama = "goruntu_yok", "kamera kapalı"
            self.kayit.ekle("uyari", f"Kanıt klibi #{no} çıkmadı: kamera kapalı")
            return kayit
        saat_farki = sayi_mi(getattr(self.sunucu, "saat_farki_sn", None)) if self.sunucu is not None else None
        bilgi = {"bas": bas, "bit": bit, "takim": config.TAKIM_NUMARASI, "hedef": takim, "no": no,
                 "gereken": config.KILITLENME_SURESI_SN, "saat_farki": saat_farki,
                 "vurus_alani": getattr(config, "KANIT_VURUS_ALANI", None),
                 "jetson_boyut": getattr(config, "KANIT_JETSON_GORUNTU", None)}
        bekle = max(0.0, bit + float(getattr(config, "KANIT_SONRA_SN", 1.0)) + 0.3 - time.time())
        QTimer.singleShot(int(bekle * 1000), self, lambda: self.kanit.klip_iste(kayit, bilgi, ftp=False))
        return kayit

    def _kanit_sonuclarini_isle(self):
        while True:
            try:
                kayit, olay = self.kanit.sonuclar.get_nowait()
            except queue.Empty:
                break
            if olay == "yazildi":
                self.kayit.ekle("basari", f"Kanıt klibi #{kayit.no} yazıldı: {kayit.yol} ({kayit.aciklama})")
            elif olay == "goruntu_yok":
                self.kayit.ekle("uyari", f"Kanıt klibi #{kayit.no} çıkmadı: {kayit.aciklama}")
            elif olay == "hata":
                self.kayit.ekle("uyari", f"Kanıt klibi #{kayit.no} yazılamadı: {kayit.aciklama}")
        self._musabaka_sonuclarini_isle()
        n = len(self.kanit.kayitlar)
        metin = f"Kanıtlar ({n})" if n else "Kanıtlar"
        if self.btn_kanit.text() != metin:
            self.btn_kanit.setText(metin)

    def _musabaka_no(self) -> int:
        try:
            return int(self._ayarlar.value("v4/musabaka_no", getattr(config, "MUSABAKA_NO", 1)))
        except (TypeError, ValueError):
            return int(getattr(config, "MUSABAKA_NO", 1))

    def _musabaka_video_yolu(self, no: int) -> str:
        klasor = getattr(config, "MUSABAKA_VIDEO_KLASORU", os.path.join("kayitlar", "musabaka"))
        return os.path.join(klasor, musabaka_dosya_adi(no, getattr(config, "TAKIM_ADI", "ARES")))

    def _musabaka_videosunu_baslat(self):
        if not getattr(config, "MUSABAKA_VIDEO_ACIK", True) or self.musabaka_videosu.kaydediyor:
            return
        if self.musabaka_videosu.baslat(self._musabaka_video_yolu(self._musabaka_no())):
            self.kayit.ekle("bilgi", f"Müsabaka videosu kaydediliyor: {self.musabaka_videosu.yol}")
            if not self.kamera.calisiyor:
                self.kayit.ekle("uyari", "Kamera kapalı: müsabaka videosu görüntü gelince başlar")
        else:
            self.kayit.ekle("hata", "Müsabaka videosu başlatılamadı: OpenCV yüklü değil")

    def _musabaka_bitti(self, simdi: float):
        if self.musabaka_videosu.kaydediyor:
            self.musabaka_videosu.bitir()
        if self.skor.ucus_sn >= 10 and self.skor.musabaka_bitti(simdi):
            dk = config.KURAL_FTP_SURE_SN // 60
            self.kayit.ekle("uyari", f"Müsabaka bitti: müsabaka videosu {dk:.0f} dk içinde FTP'de olmalı")
            self.olay_seridi.ekle("bilgi", f"FTP geri sayımı: {dk:.0f} dk")

    def _musabaka_sonuclarini_isle(self):
        mv = self.musabaka_videosu
        while True:
            try:
                sonuc = mv.sonuclar.get_nowait()
            except queue.Empty:
                return
            if sonuc[0] == "bitti":
                _tur, yol, b = sonuc
                no, tamam = QInputDialog.getInt(self, "Müsabaka videosu", "Müsabaka no:", self._musabaka_no(), 1, 999)
                if tamam:
                    try:
                        mv.adlandir(self._musabaka_video_yolu(no))
                    except OSError as hata:
                        self.kayit.ekle("hata", f"Müsabaka videosunun adı değiştirilemedi: {hata}")
                    self._ayarlar.setValue("v4/musabaka_no", no + 1)
                g, y = b["cozunurluk"]
                self.kayit.ekle("basari", f"Müsabaka videosu hazır: {mv.yol} · {b['sure'] / 60:.1f} dk · {g}x{y} · "
                                          f"{b['fps']:.0f} fps")
                if mv.uyari:
                    self.kayit.ekle("uyari", f"Müsabaka videosu: {mv.uyari}")
                if getattr(config, "FTP_ACIK", False):
                    mv.ftp_yukle()
                    self.kayit.ekle("bilgi", "Müsabaka videosu FTP'ye yükleniyor")
            elif sonuc[0] == "hata":
                self.kayit.ekle("hata", f"Müsabaka videosu yazılamadı: {sonuc[1]}")
            elif sonuc[0] == "yuklendi":
                self.skor.ftp_yuklendi()
                self.kayit.ekle("basari", f"Müsabaka videosu FTP'ye yüklendi: {sonuc[1]} ({mv.ftp})")
                self.olay_seridi.ekle("bilgi", "FTP: müsabaka videosu yüklendi")
                self._komuta_yenile()
            elif sonuc[0] == "ftp_hatasi":
                self.kayit.ekle("hata", f"Müsabaka videosu FTP'ye yüklenemedi: {sonuc[1]}")

    def _kanit_yukle(self, _kayit=None):
        """Kanıtlar penceresinden: müsabaka videosunu FTP'ye (yeniden) yükle."""
        if not getattr(config, "FTP_ACIK", False):
            QMessageBox.information(self, "FTP kapalı",
                                    "parametreler.ini'de [ftp] acik = hayır. Yarışmada verilen FTP bilgilerini "
                                    "(sunucu, kullanici, sifre, klasor) yazıp acik = evet yapın ve programı "
                                    "yeniden açın.\n\nŞimdilik videoyu elle yükleyip 'FTP ✔' ile geri sayımı "
                                    "kapatabilirsiniz.")
            return
        if self.musabaka_videosu.kaydediyor or not os.path.exists(self.musabaka_videosu.yol or ""):
            self.kayit.ekle("uyari", "Yüklenecek müsabaka videosu yok (kayıt DISARM'da kapanır)")
            return
        self.musabaka_videosu.ftp_yukle()
        self.kayit.ekle("bilgi", "Müsabaka videosu FTP'ye yükleniyor")

    def _kanitlari_goster(self):
        if self._kanit_penceresi is not None and self._kanit_penceresi.isVisible():
            self._kanit_penceresi.raise_()
            self._kanit_penceresi.activateWindow()
            return
        self._kanit_penceresi = KanitPenceresi(self.kanit, self._kanit_yukle, self._gece_mi(), self,
                                               musabaka=self.musabaka_videosu)
        self._kanit_penceresi.show()

    def _kilit_koptu(self, sure: float):
        if sure < config.KILITLENME_SURESI_SN and sure > 0.5:
            self.olay_seridi.ekle("bilgi", f"Kilit {sure:.1f} sn'de koptu")

    def _kilit_ekranini_guncelle(self):
        d, m = self.jetson.durum, self.jetson.mantik
        self.kadran.ayarla(veri_var=d.veri_var, dinliyor=self.jetson.dinliyor, kilitli=d.kilitli, sure=d.sure,
                           takim=d.takim, en_iyi=max(m.en_iyi, d.sure if d.kilitli else 0.0), sayi=self._toplam_kilit,
                           hz=round(m.hz()), saat_farki=m.saat_farki)


    def _qr_okundu(self, metin: str):
        self.kamikaze_qr.setText(metin)
        self.kayit.ekle("basari", f"Jetson QR okudu: {metin!r}")
        self.olay_seridi.ekle("kamikaze", f"QR okundu: {metin}")

    def _dalis_zamani(self, sira: int, unix: float, irtifa: float | None = None):
        self._kamikaze_zaman[sira] = unix
        self.lbl_dalis[sira].setText(time.strftime("%H:%M:%S", time.localtime(unix)) + f".{int(unix % 1 * 1000):03d}")
        if sira == 0:
            if irtifa is None:
                v = self._telemetri_al()
                irtifa = v.irtifa if self.mav is not None and v.bagli else None
            self._kamikaze_irtifa = irtifa

    def _kamikaze_izle(self):
        """YKİ'nin kamikaze sırası (core/kamikaze.py) dalışa girip çıkınca zamanları yazar."""
        asama = self.kamikaze.asama
        if asama == self._onceki_kamikaze:
            return
        if asama == "DALIŞ":
            db = self.kamikaze.dalis_baslangic
            bas = db[0].timestamp() if db else time.time()
            self._dalis_zamani(0, bas, db[1] if db else None)
            self.lbl_dalis[1].setText("—")
            self._kamikaze_zaman[1] = None
        elif self._onceki_kamikaze == "DALIŞ":
            self._dalis_zamani(1, time.time())
            self.olay_seridi.ekle("kamikaze", "Kamikaze dalışı bitti")
            if self.chk_kamikaze_oto.isChecked() and self.kamikaze_qr.text().strip() and self.sunucu is not None:
                self._kamikaze_bildir(onaysiz=True)
            else:
                self.lbl_kamikaze_durum.setText("Dalış bitti: QR metnini kontrol edip "
                                                "'Kamikazeyi Sunucuya Bildir'e basın")
        self._onceki_kamikaze = asama

    def _kamikaze_bildir(self, onaysiz: bool = False):
        if not self._sunucu_hazir_mi():
            return
        bas, bit = self._kamikaze_zaman
        if bas is None or bit is None or bit <= bas:
            self.kayit.ekle("uyari", "Kamikaze bildirimi: dalış başlangıç ve bitiş zamanı gerekli ('Şimdi' düğmeleri)")
            return
        qr = self.kamikaze_qr.text().strip()
        karar = self.hakem.kamikaze_denetle(bas, bit, qr, dalis_irtifa=self._kamikaze_irtifa)
        if not karar.gonder:
            sorunlar = [n[2:] for n in karar.nedenler if n[:1] in ("✘", "⚠")]
            if onaysiz:
                karar.sonuc = "gönderilmedi"
                self.kayit.ekle("uyari", "Kamikaze kendiliğinden GÖNDERİLMEDİ (Hakem Gözü): " + "; ".join(sorunlar))
                self.lbl_kamikaze_durum.setText("Hakem Gözü göndermedi: " + "; ".join(sorunlar) +
                                                ". Yine de göndermek için 'Kamikazeyi Sunucuya Bildir'.")
                self._hakem_yenile()
                return
            cevap = QMessageBox.question(self, "Kamikaze bildirimi — Hakem Gözü",
                                         "Hakem bu bildirime puan vermeyebilir:\n\n" + "\n".join(karar.nedenler) +
                                         "\n\nYine de gönderilsin mi?")
            if cevap != QMessageBox.StandardButton.Yes:
                karar.sonuc = "gönderilmedi"
                self._hakem_yenile()
                return
            karar.nedenler.append("⚠ Operatör onayıyla gönderildi")
        self._kamikaze_karari = karar
        self.sunucu.kamikaze_gonder({"baslangic": bas, "bitis": bit, "qr": qr})
        self.lbl_kamikaze_durum.setText(f"Gönderiliyor… (Hakem Gözü: {karar.ozet})")
        self._hakem_yenile()

    def _kamikaze_sonucu(self, basarili: bool, metin: str):
        karar, self._kamikaze_karari = self._kamikaze_karari, None
        if basarili:
            self.skor.kamikaze()
            self.hakem.kamikaze_bildirildi = True
            if karar is not None:
                karar.sonuc = "kabul"
            self.lbl_kamikaze_durum.setText(f"✔ Sunucuya bildirildi (QR: {metin!r})")
            self.olay_seridi.ekle("kamikaze", f"Kamikaze bildirildi: {metin}")
        else:
            if karar is not None:
                karar.sonuc = f"red / hata: {metin}"
            self.lbl_kamikaze_durum.setText(f"✘ Gönderilemedi: {metin}")
        self._hakem_yenile()

    def _ftp_yuklendi(self):
        if self.skor.ftp_bekliyor:
            self.skor.ftp_yuklendi()
            self.kayit.ekle("basari", "Müsabaka videosu FTP'ye yüklendi olarak işaretlendi")
        else:
            self.kayit.ekle("bilgi", "Bekleyen FTP yüklemesi yok")
        self._komuta_yenile()


    def _hedef_sec(self, takim):
        self._secili_hedef = takim
        self.harita.vurgulu_takim = takim
        self.harita.update()
        self._komuta_yenile()

    def _hedef_satiri(self, satir: int):
        if 0 <= satir < len(self._adaylar):
            self._hedef_sec(self._adaylar[satir]["takim"])

    def _hedefe_yonel(self, satir):
        if satir is not None:
            self._hedef_satiri(satir)
        hedef = next((a for a in self._adaylar if a["takim"] == self._secili_hedef), None)
        if hedef is None:
            self.kayit.ekle("uyari", "Önce hedef listesinden ya da radardan bir rakip seçin")
            return
        self._buraya_git(hedef["enlem"], hedef["boylam"])

    def _irtifa_izle(self, v, havada: bool) -> bool:
        """Termometreyi günceller; uçuşta en düşük / en yüksek irtifa dışına çıkınca bir kez uyarır.
        Dönüş: şu an irtifa sınırı dışında mı (puan tahmininde sınır çıkışı sayılır). En düşük sınır,
        uçak o irtifayı bir kez geçtikten sonra ve müsabaka süresi bitmeden geçerlidir: kalkış ve
        iniş sırasında doğal olarak altındadır."""
        self.irtifa_termometresi.ayarla(v.irtifa if v.bagli else None)
        if not (v.bagli and v.arm):
            self._min_irtifa_asildi = False
            self._irtifa_disarida = False
            return False
        if v.irtifa >= config.UCUS_MIN_IRTIFA_M:
            self._min_irtifa_asildi = True
        kalan = self.olay_seridi.kalan_sn()
        alcak = self._min_irtifa_asildi and (kalan is None or kalan > 0) and v.irtifa < config.UCUS_MIN_IRTIFA_M
        yuksek = v.irtifa > config.UCUS_MAX_IRTIFA_M
        disarida = havada and (alcak or yuksek)
        if disarida and not self._irtifa_disarida:
            sinir = config.UCUS_MAX_IRTIFA_M if yuksek else config.UCUS_MIN_IRTIFA_M
            self.kayit.ekle("hata", f"İrtifa sınırı dışında: {v.irtifa:.0f} m ({'en yüksek' if yuksek else 'en düşük'} "
                                    f"{sinir:.0f} m) — sınır ihlali sayılır")
            self.olay_seridi.ekle("sinir", f"İrtifa sınırı ihlali: {v.irtifa:.0f} m")
            self._ses_cal("kotu")
        self._irtifa_disarida = disarida
        return disarida

    def _otomatik_kayit_baslat(self):
        """ARM: telemetri CSV kaydı kendiliğinden başlar (düğmeye basmayı unutmak kayıp uçuş demek).
        Kamera görüntüsü burada kaydedilmez: müsabaka videosu zaten kaydediliyor."""
        if not getattr(config, "OTOMATIK_TELEMETRI_KAYDI", True) or self.kaydedici.aktif:
            return
        yol = self.kaydedici.baslat()
        self._otomatik_kayit = True
        self.kayit.ekle("basari", f"Telemetri kaydı başladı: {yol}")
        self.btn_kayit.setObjectName("tehlikeButonu")
        self.btn_kayit.style().unpolish(self.btn_kayit)
        self.btn_kayit.style().polish(self.btn_kayit)

    def _otomatik_kayit_durdur(self):
        if getattr(self, "_otomatik_kayit", False) and self.kaydedici.aktif:
            self._kayit_ac_kapa()
        self._otomatik_kayit = False

    def _batarya_seviyesi(self, yuzde: int) -> str:
        if yuzde < 0:
            return ""
        if yuzde <= config.BATARYA_KIRMIZI:
            return "kotu"
        return "orta" if yuzde <= config.BATARYA_SARI else "iyi"

    def _batarya_izle(self, v, simdi: float, havada: bool):
        """Uçuşta yüzde geçmişi (kalan süre için) ve eşik geçişlerinde ses + kayıt."""
        if not v.arm:
            self._batarya_gecmisi.clear()
            self._batarya_seviye = "iyi"
            return
        if havada and v.batarya_yuzde >= 0:
            if not self._batarya_gecmisi or simdi - self._batarya_gecmisi[-1][0] >= 1.0:
                self._batarya_gecmisi.append((simdi, v.batarya_yuzde))
        seviye = self._batarya_seviyesi(v.batarya_yuzde)
        sira = {"": 0, "iyi": 0, "orta": 1, "kotu": 2}
        if sira[seviye] > sira[self._batarya_seviye]:
            esik = config.BATARYA_KIRMIZI if seviye == "kotu" else config.BATARYA_SARI
            self.kayit.ekle("hata" if seviye == "kotu" else "uyari",
                            f"Batarya %{v.batarya_yuzde}: {'kırmızı' if seviye == 'kotu' else 'sarı'} eşiğin "
                            f"(%{esik}) altında")
            self.olay_seridi.ekle("uyari", f"Batarya %{v.batarya_yuzde}")
            self._ses_cal(seviye)
        if seviye:
            self._batarya_seviye = seviye

    def _batarya_cipi(self, v) -> tuple:
        if v.batarya_yuzde < 0:
            return ("Batarya", f"{v.batarya_voltaj:.1f} V", "", "Uçak batarya yüzdesi göndermiyor; voltajı kontrol edin")
        seviye = self._batarya_seviyesi(v.batarya_yuzde)
        deger = f"%{v.batarya_yuzde} · {v.batarya_voltaj:.1f} V"
        ipucu = (f"Sarı %{config.BATARYA_SARI}, kırmızı %{config.BATARYA_KIRMIZI}" +
                 (f" · akım {v.batarya_akim:.1f} A" if v.batarya_akim >= 0 else ""))
        kalan = batarya_kalan_dk(list(self._batarya_gecmisi), config.BATARYA_KIRMIZI,
                                 config.BATARYA_TAHMIN_PENCERE_SN)
        if kalan is not None:
            deger += f" · ~{kalan:.0f} dk"
            ipucu += (f"\nTahmini uçuş süresi: kırmızı eşiğe (%{config.BATARYA_KIRMIZI}) ~{kalan:.0f} dk, "
                      f"son düşüş hızından")
            musabaka = self.olay_seridi.kalan_sn()
            if musabaka is not None and musabaka > 0 and kalan * 60 < musabaka:
                seviye = "kotu"
                ipucu += (f"\nMüsabakanın kalan {musabaka / 60:.0f} dk'sına yetmiyor: süre bitmeden inen "
                          f"takımın puanı geçersiz")
        return ("Batarya", deger, seviye, ipucu)

    def _kacin_gorunumu(self, tehdit: bool):
        """KAÇIN tehdit yokken sade ve pasif; biri bize kilitlenebilecekken kırmızı ve etkin."""
        if tehdit == self._tehdit_gorunumu:
            return
        self._tehdit_gorunumu = tehdit
        self.btn_kacin.setObjectName("acilButonu" if tehdit else "")
        self.btn_kacin.style().unpolish(self.btn_kacin)
        self.btn_kacin.style().polish(self.btn_kacin)
        self.btn_kacin.setEnabled(tehdit)

    def _rakipler_geldi(self, rakipler: list):
        super()._rakipler_geldi(rakipler)
        self._rakip_gelis = time.monotonic()

    def _kacin(self):
        if not self._bagli_mi():
            return
        v = self.mav.anlik_veri()
        if self.kamikaze.aktif:
            self.kayit.ekle("uyari", "Kamikaze sırasında KAÇIN uygulanmadı (önce kamikazeyi iptal edin: Ctrl+K)")
            return
        tehditler = [a for a in self._adaylar if a["tehdit"]]
        if not tehditler:
            self.kayit.ekle("bilgi", "KAÇIN: şu an bize kilitlenebilen rakip yok")
            return
        tehdit = min(tehditler, key=lambda a: a["mesafe"])
        nokta = kacis_noktasi((v.enlem, v.boylam, v.irtifa, v.yonelme), tehdit, self._hss, self._sinir,
                              config.KACIS_MESAFESI_M, config.KACIS_IRTIFA_FARKI_M,
                              min_irtifa=max(config.IRTIFA_KOMUT_ARALIGI[0], config.UCUS_MIN_IRTIFA_M + 20),
                              max_irtifa=config.IRTIFA_KOMUT_ARALIGI[1],
                              hss_payi=config.HSS_GUVENLIK_PAYI_M)
        if nokta is None:
            self.kayit.ekle("hata", "KAÇIN: HSS ve sınır dışında kalan güvenli bir kaçış noktası bulunamadı — "
                                    "elle kaçın")
            return
        enlem, boylam, irtifa, yon = nokta
        self.mav.konuma_git(enlem, boylam, irtifa, ad="KAÇIŞ")
        self.kayit.ekle("uyari", f"KAÇIN: Takım {tehdit['takim']} ({tehdit['mesafe']:.0f} m) konisinden çıkılıyor → "
                                 f"{yon:.0f}° yönüne {config.KACIS_MESAFESI_M:.0f} m, {irtifa:.0f} m irtifa (GUIDED). "
                                 f"Görevi sürdürmek için AUTO.")
        self.olay_seridi.ekle("uyari", f"KAÇIN: Takım {tehdit['takim']}")

    def _hedef_tablosunu_doldur(self):
        t = self.hedef_tablosu
        satirlar = self._adaylar[:8]
        t.setRowCount(len(satirlar))
        secili_satir = -1
        for i, a in enumerate(satirlar):
            if a["tehdit"]:
                durum, seviye = "TEHDİT", "kotu"
            elif a["konide"]:
                durum, seviye = "KONİDE", "iyi"
            elif a["tekrar"]:
                durum, seviye = "Son kilit", "soluk"
            elif a.get("yerde"):
                durum, seviye = "Yerde", "soluk"
            else:
                durum, seviye = "", ""
            hucreler = [f"T{a['takim']}", f"{a['mesafe']:.0f} m", f"{a['aci']:+.0f}°", f"{a['dz']:+.0f} m", durum]
            for s, metin in enumerate(hucreler):
                oge = t.item(i, s)
                if oge is None:
                    oge = QTableWidgetItem()
                    t.setItem(i, s, oge)
                if oge.text() != metin:
                    oge.setText(metin)
                oge.setData(Qt.ItemDataRole.ForegroundRole,
                            QBrush(renk(self._gece_mi(), seviye)) if seviye and s == 4 else None)
            if a["takim"] == self._secili_hedef:
                secili_satir = i
        if secili_satir >= 0:
            if t.currentRow() != secili_satir:
                t.selectRow(secili_satir)
        else:
            t.clearSelection()

    def _gece_mi(self) -> bool:
        return getattr(self, "_gece", True)


    def _hizli_guncelle(self):
        simdi = time.monotonic()
        onceki, self._son_hizli = getattr(self, "_son_hizli", None), simdi
        if onceki is not None and hasattr(self, "_arayuz_gecikme") and simdi - self._acilis > 5.0:
            self._arayuz_gecikme.append((simdi, max(0.0, (simdi - onceki) * 1000 - config.HIZLI_YENILEME_MS)))
            donma = simdi - onceki
            if donma >= float(getattr(config, "ARAYUZ_DONMA_SN", 2.0)):
                self.kayit.ekle("hata", f"Arayüz {donma:.1f} sn dondu: bu sürede ekran güncellenmedi")
                if hasattr(self, "olay_seridi"):
                    self.olay_seridi.ekle("uyari", f"Arayüz {donma:.1f} sn dondu")
                self._ses_cal("orta")
        super()._hizli_guncelle()
        if not hasattr(self, "skor") or self._tekrar_aktif:
            return
        v = self._telemetri_al()
        simdi = time.monotonic()
        if self.mav is not None and v.bagli:
            otonom = bool(v.otonom_mu)
            self._otonom_gecmisi.append((simdi, otonom))
            if v.arm and not self._onceki_arm:
                self.skor.sifirla()
                self.olay_seridi.sifirla()
                self.olay_seridi.ekle("mod", "ARM — uçuş başladı")
                self._ucus_baslangic = datetime.now()
                self._ucus_kilit_baslangic = self._toplam_kilit
                self._musabaka_videosunu_baslat()
                self._otomatik_kayit_baslat()
            elif self._onceki_arm and not v.arm:
                self.olay_seridi.ekle("mod", "DISARM")
                self._ucus_ozeti_yaz()
                self.hakem_sekmesi.disari_aktar(sessiz=True)
                self._musabaka_bitti(simdi)
                self._otomatik_kayit_durdur()
            self._onceki_arm = v.arm
            if v.mod and v.mod != self._onceki_mod:
                if self._onceki_mod:
                    self.olay_seridi.ekle("mod", f"Mod: {v.mod}")
                self._onceki_mod = v.mod
            yas = None
            if self.sunucu is not None and getattr(self.sunucu, "telemetri_son_basari", None):
                yas = simdi - self.sunucu.telemetri_son_basari
            havada = v.arm and v.irtifa > 5
            self._batarya_izle(v, simdi, havada)
            if havada and self.olay_seridi.sure_baslangic is None:
                self.olay_seridi.sureyi_baslat(simdi)
            irtifa_disarida = self._irtifa_izle(v, havada)
            self.skor.guncelle(simdi, havada, otonom, bool(self._hss_icinde),
                               self._sinir_durum == "disarida" or irtifa_disarida, yas)
        puan_goster = bool((self.mav is not None and v.bagli and v.arm) or self.skor.ucus_sn > 0
                           or self.skor.ftp_bekliyor)
        if self.puan_panosu.isVisible() != puan_goster and self.alt_pano.isVisible():
            self.puan_panosu.setVisible(puan_goster)
        self._kamikaze_izle()

    def _evre_ve_ipucu(self, v) -> tuple:
        bagli = self.mav is not None and v.bagli
        inis = False
        if bagli and v.mod == "AUTO" and self._rota:
            i = inis_baslangici(self._rota)
            inis = i >= 0 and v.gorev_sira >= i
        evre = evre_bul(bagli, v.arm, v.irtifa, v.mod, self.kamikaze.aktif, inis)
        if evre == 0:
            if self.mav is None:
                ipucu = "MAVLink Bağlan ile uçağa bağlanın"
            elif not v.bagli:
                ipucu = "Uçaktan veri bekleniyor…"
            else:
                hazir = getattr(self, "_hazir_son", None)
                ipucu = (hazir[0].split("\n")[0] if hazir and hazir[1] == "kotu"
                         else "Uçuş Öncesi Kontrol → ARM → TAKEOFF ya da AUTO")
        elif evre == 1:
            ipucu = f"Tırmanış: {v.irtifa:.0f} m — güvenli irtifada AUTO'ya geç"
        elif evre == 2:
            konide = next((a for a in self._adaylar if a["konide"] and not a["tekrar"]), None)
            tehdit = next((a for a in self._adaylar if a["tehdit"]), None)
            if tehdit:
                ipucu = f"⚠ Takım {tehdit['takim']} bize kilitlenebilir ({tehdit['mesafe']:.0f} m) — F5 KAÇIN"
            elif konide:
                ipucu = f"Takım {konide['takim']} kamerada ({konide['mesafe']:.0f} m) — 4 sn tut"
            elif self._adaylar:
                a = self._adaylar[0]
                ipucu = f"En uygun hedef: Takım {a['takim']} · {a['mesafe']:.0f} m · {a['aci']:+.0f}°"
            else:
                ipucu = "Av: rakip bekleniyor (sunucuya bağlı mı?)"
        elif evre == 3:
            qr = self.kamikaze_qr.text()
            ipucu = f"Kamikaze: {self.kamikaze.asama}" + (f" · QR {qr!r}" if qr else "")
        else:
            ipucu = "Dönüş / iniş: pist yönü ve rüzgâr · inişten sonra DISARM"
        return evre, ipucu

    def _komuta_yenile(self):
        if not hasattr(self, "radar"):
            return
        v = self._telemetri_al()
        simdi = time.monotonic()
        canli = self.mav is not None and v.bagli and v.konum_var
        self._arm_modu_ipucu(v)
        if canli and self._rakipler:
            rakipler = ileri_tasi(self._rakipler, simdi - self._rakip_gelis,
                                  getattr(config, "RAKIP_ILERI_TASIMA_SN", 3.0))
            self._adaylar = hedef_adaylari((v.enlem, v.boylam, v.irtifa, v.yonelme), rakipler,
                                           self._son_kilit_takim, config.RAKIP_KAMERA_YARI_ACI,
                                           config.RAKIP_TEHDIT_MESAFE_M, config.RAKIP_TEHDIT_DIKEY_M,
                                           getattr(config, "RAKIP_YERDE_IRTIFA_M", 10.0))
        else:
            self._adaylar = []
        if self._secili_hedef is not None and not any(a["takim"] == self._secili_hedef for a in self._adaylar):
            if not self._rakipler:
                self._secili_hedef = None
                self.harita.vurgulu_takim = None
        izler = {}
        if canli:
            biz = (v.enlem, v.boylam, v.irtifa, v.yonelme)
            gorulen = set()
            for a in self._adaylar:
                iz = self._rakip_izi.setdefault(a["takim"], deque(maxlen=14))
                if not iz or iz[-1] != (a["enlem"], a["boylam"]):
                    iz.append((a["enlem"], a["boylam"]))
                gorulen.add(a["takim"])
                if len(iz) > 1:
                    izler[a["takim"]] = goreli_konumlar(biz, list(iz)[:-1])
            for takim in [t for t in self._rakip_izi if t not in gorulen]:
                del self._rakip_izi[takim]
        if not getattr(config, "RADAR_IZ_GOSTER", False):
            izler = {}
        self.radar.ayarla(self._adaylar, v.yonelme if canli else 0.0, self._secili_hedef, izler)
        self._hedef_tablosunu_doldur()
        tehditler = sorted((a for a in self._adaylar if a["tehdit"]), key=lambda a: a["mesafe"])
        yeni_tehdit = [a["takim"] for a in tehditler if simdi - self._tehdit_zamani.get(a["takim"], -1e9) > 10.0]
        for a in tehditler:
            self._tehdit_zamani[a["takim"]] = simdi
        if yeni_tehdit and v.arm:
            self._ses_cal("kotu")
            for takim in yeni_tehdit:
                self.olay_seridi.ekle("uyari", f"Takım {takim} bize kilitlenebilir")
        if tehditler:
            a = tehditler[0]
            c = renk(self._gece_mi(), "kotu").name()
            self.lbl_tehdit.setText(f"<b style='color:{c}'>⚠ BİZE KİLİTLENEBİLİR:</b> Takım {a['takim']} · "
                                    f"{a['mesafe']:.0f} m · " + ("arkamızda" if abs(a['aci']) > 120 else "yanımızda"))
        self.lbl_tehdit.setVisible(bool(tehditler))
        self._kacin_gorunumu(bool(tehditler) and canli)
        self.btn_yonel.setEnabled(canli and self._secili_hedef is not None)
        self.btn_hedef_birak.setEnabled(self._secili_hedef is not None)
        self.radar.setMaximumHeight(max(170, self.taktik.width() - 40))
        ftp_var = self.skor.ftp_bekliyor
        if self.btn_ftp.isVisible() != ftp_var:
            self.btn_ftp.setVisible(ftp_var)
        evre, ipucu = self._evre_ve_ipucu(v)
        self.evre_seridi.ayarla(evre, ipucu)
        self.durum_cipleri.ayarla(self._cipler(v, simdi))
        self._ucak_sagligini_yenile(v, simdi)
        self._amblemi_sigdir()
        self.puan_panosu.ayarla(self.skor.kalemler(simdi), self.skor.toplam(simdi))
        self._kilit_ekranini_guncelle()
        self._saglik_yenile(v, simdi)
        self._hakem_yenile()

    def _saglik_yenile(self, v, simdi: float):
        """(4.1) Sistem sağlığı şeridi; yeni kırmızıda kayıt + olay şeridi + bip (uçuşta)."""
        m, s, unix = self.jetson.mantik, self.sunucu, time.time()
        gecikmeler = [ms for t, ms in self._arayuz_gecikme if simdi - t <= 5.0]
        son_basari = sayi_mi(getattr(s, "telemetri_son_basari", None)) if s is not None else None
        bagli = self.mav is not None and v.bagli
        olcum = {
            "ucusta": bool(bagli and v.arm),
            "jetson": {"dinliyor": self.jetson.dinliyor, "veri_var": self.jetson.durum.veri_var,
                       "yas": m.son_mesaj_yasi(simdi), "hz": m.hz(), "saglik": m.saglik,
                       "saat_farki": m.saat_farki},
            "video": {"acik": self.kamera.calisiyor, "fps": self.kanit_tamponu.fps(unix),
                      "yas": self.kanit_tamponu.son_kare_yasi(unix)},
            "mavlink": {"bagli": bagli, "yas": max(0.0, simdi - v.son_heartbeat) if v.son_heartbeat else 0.0,
                        "kayip": v.paket_kaybi},
            "sunucu": {"bagli": s is not None, "rtt_ms": sayi_mi(getattr(s, "son_rtt_ms", None)),
                       "tel_yas": simdi - son_basari if son_basari else None},
            "arayuz": {"gecikme_ms": max(gecikmeler) if gecikmeler else 0.0},
        }
        cipler = saglik_cipleri(olcum)
        self._saglik = {a: (ad, deger, sv, ipucu) for a, ad, deger, sv, ipucu in cipler}
        gorunen = [(ad, deger, sv, ipucu) for a, ad, deger, sv, ipucu in cipler
                   if a in ("jetson_isi", "tespit", "video", "arayuz") and sv
                   and (a != "arayuz" or sv in ("orta", "kotu"))]
        self.saglik_seridi.ayarla(gorunen)
        if self.saglik_seridi.isVisible() != bool(gorunen) and self.alt_pano.isVisible():
            self.saglik_seridi.setVisible(bool(gorunen))
        kirmizi = {a: (ad, deger, ipucu) for a, ad, deger, sv, ipucu in cipler if sv == "kotu"}
        for anahtar in sorted(set(kirmizi) - self._saglik_kirmizi):
            if simdi - self._saglik_son_uyari.get(anahtar, -1e9) < config.SAGLIK_UYARI_ARALIGI_SN:
                continue
            self._saglik_son_uyari[anahtar] = simdi
            ad, deger, ipucu = kirmizi[anahtar]
            self.kayit.ekle("uyari", f"Sistem sağlığı: {ad} {deger} — {ipucu}")
            self.olay_seridi.ekle("uyari", f"Sağlık: {ad} {deger}")
            self._ses_cal("orta")
        self._saglik_kirmizi = set(kirmizi)

    def resizeEvent(self, olay):
        super().resizeEvent(olay)
        self._amblemi_sigdir()

    def _amblemi_sigdir(self):
        """Üst şeritte yer varsa tam logo (amblem + ARES), yoksa yalnız amblem. Çipler en kısa
        yazımlarıyla bile sığmıyorsa logo küçülür: pencere ekrandan taşmasın."""
        a = getattr(self, "amblem", None)
        if a is None:
            return
        en_az = self.komuta_seridi.minimumSizeHint().width()
        fark = a.tam_genislik() - a.kucuk_genislik()
        tam_icin = en_az + (fark if a.kompakt else 0)
        genislik = self.komuta_seridi.width()
        if a.kompakt and genislik >= tam_icin + 8:
            a.kompakt_ayarla(False)
        elif not a.kompakt and genislik < tam_icin:
            a.kompakt_ayarla(True)

    def _ucak_sagligini_yenile(self, v, simdi: float):
        bagli = self.mav is not None and v.bagli
        if bagli:
            ekf, titresim = ekf_durumu(v, simdi), self._titresim_izleyici.durum(v, simdi)
        else:
            yok = {"seviye": "", "deger": None, "yazi": "—", "ipucu": "Uçağa bağlı değil"}
            ekf, titresim = yok, yok
        self.ucak_sagligi.ayarla([("EKF", ekf, (1.0, EKF_ESIK)), ("Titreşim", titresim, (90.0, TITRESIM_ESIK))])
        if bagli:
            self._ucak_sagligi_uyarilari(v, simdi, ekf, titresim)
        else:
            self._saglik_onceki = {}
        bagli_ve_yerde = bagli and not v.arm
        for b in (self.btn_loglar, self.btn_parametreler):
            if b.isEnabled() != bagli:
                b.setEnabled(bagli)
        self.btn_loglar.setToolTip("Uçağın SD kartındaki uçuş loglarını (.bin) indir: kaza / tuhaf davranış sonrası\n"
                                   "sebep bu dosyada bulunur (Mission Planner / UAV Log Viewer ile açılır)"
                                   + ("" if bagli_ve_yerde or not bagli else "\nUçuşta indirilmez (telsizi boğar)"))

    EL_MODLARI = ("MANUAL", "STABILIZE", "FBWA", "FBWB", "ACRO", "TRAINING", "CRUISE")

    def _arm_modu_ipucu(self, v):
        """ARM olunca uçak el modundaysa (MANUAL, FBWA ...) kendi başına kalkmaz: gazı kumanda verir.
        Simülasyonda kumanda olmadığı için uçak pistte bekler. Bir kez söyle."""
        arm = bool(self.mav is not None and v.bagli and v.arm)
        onceki, self._onceki_arm = getattr(self, "_onceki_arm", False), arm
        if not arm or onceki:
            return
        kalkis = self._kalkis_yolu_sorunu(v)
        if kalkis:
            self.kayit.ekle("hata", f"⚠ KALKIŞ YOLU HSS'DEN GEÇİYOR: {kalkis}")
        if str(v.mod).upper() in self.EL_MODLARI and v.irtifa < 5:
            self.kayit.ekle("uyari", f"Uçak ARM'da ama {v.mod} modunda: bu modda gazı kumanda verir, uçak kendi "
                                     f"başına kalkmaz. Kalkmak için Uçuş sekmesinde AUTO (rotanın başında KALKIŞ "
                                     f"olmalı) ya da TAKEOFF'a basın.")

    def _ucak_sagligi_uyarilari(self, v, simdi: float, ekf: dict, titresim: dict):
        """EKF, titreşim ve GPS kötüye dönünce (ve düzelince) Kayıt'a yaz; uçuştaysa bip.
        Sadece DURUM DEĞİŞİNCE yazılır; aynı uyarı en sık 20 sn'de bir."""
        onceki = getattr(self, "_saglik_onceki", None)
        if onceki is None:
            onceki = self._saglik_onceki = {}
        son_uyari = getattr(self, "_saglik_uyari_zamani", None)
        if son_uyari is None:
            son_uyari = self._saglik_uyari_zamani = {}
        gps = "iyi" if v.gps_fix >= 3 else "kotu"
        durumlar = {
            "EKF": (ekf.get("seviye", ""), f"EKF (konum tahmini) kötü: {ekf.get('yazi', '')} — otonom uçuş ve RTL "
                                           f"yanlış yere gidebilir; uçağı gözle izleyin"),
            "Titreşim": (titresim.get("seviye", ""), f"Titreşim çok yüksek: {titresim.get('yazi', '')} — EKF "
                                                     f"bozulabilir (pervane / motor bağlantısı)"),
            "GPS": (gps, f"GPS konumu kayboldu: fix {v.gps_fix}, {v.uydu_sayisi} uydu — otonom uçuş ve RTL "
                         f"güvenilmez"),
        }
        for ad, (seviye, metin) in durumlar.items():
            eski = onceki.get(ad)
            onceki[ad] = seviye
            if not seviye or eski is None or eski == seviye:
                continue
            if ad == "GPS" and not v.arm and seviye == "kotu":
                continue
            if seviye == "kotu":
                if simdi - son_uyari.get(ad, -1e9) < 20.0:
                    continue
                son_uyari[ad] = simdi
                self.kayit.ekle("hata", metin)
                self.olay_seridi.ekle("uyari", f"{ad} kötü")
                if v.arm:
                    self._ses_cal("kotu" if ad in ("EKF", "GPS") else "orta")
            elif eski == "kotu":
                self.kayit.ekle("basari", f"{ad} düzeldi" + (f": {v.uydu_sayisi} uydu" if ad == "GPS" else ""))

    def _loglari_ac(self):
        if self.mav is None:
            return
        from ui.log_penceresi import LogPenceresi
        p = getattr(self, "_log_penceresi", None)
        if p is None or p.mav is not self.mav:
            p = LogPenceresi(self.mav, self._telemetri_al, self.kayit.ekle, self)
            self._log_penceresi = p
        p.show()
        p.raise_()
        p.activateWindow()

    def _parametre_duzenleyiciyi_ac(self):
        if self.mav is None:
            return
        from ui.parametre_penceresi import ParametrePenceresi
        p = getattr(self, "_parametre_penceresi", None)
        if p is None or p.mav is not self.mav:
            p = ParametrePenceresi(self.mav, self._telemetri_al, self.kayit.ekle, self)
            self._parametre_penceresi = p
        p.show()
        p.raise_()
        p.activateWindow()

    def _sure_cipi(self, simdi: float) -> tuple:
        """Uçuş süresi: uçak düzgün kalktığı andan (ARM + 5 m + uçuş hızı) itibaren ileri sayar,
        15 dakikada durmaz. Müsabaka süresi ipucunda ve dolunca turuncu renkte görünür."""
        toplam = float(self.olay_seridi.musabaka_sn)
        gecen = self.ucus_suresi_sn()
        kalan = self.olay_seridi.kalan_sn(simdi)
        ipucu = ("Uçuş süresi: kalkış algılanınca (ARM, irtifa > 5 m, hız > 8 m/s) başlar, inişte durur; "
                 "sınırı yoktur.\n"
                 f"Müsabaka süresi {toplam / 60:g} dk (parametreler.ini: musabaka_suresi_dk)")
        if kalan is not None:
            ipucu += (f" · kalan {int(kalan // 60):02d}:{int(kalan % 60):02d}" if kalan >= 0 else
                      f" · {int(-kalan // 60):02d}:{int(-kalan % 60):02d} aşıldı")
        if gecen is None:
            son = getattr(self, "_son_ucus_suresi", None)
            return ("Uçuş", self._sure_metni(son) if son else "00:00", "", ipucu +
                    ("\nSon uçuşun süresi gösteriliyor" if son else ""))
        seviye = "orta" if gecen >= toplam else "iyi"
        return ("Uçuş", self._sure_metni(gecen), seviye, ipucu)

    def _cipler(self, v, simdi) -> list:
        cipler = []
        k = self.hakem.son_karar()
        if k is not None:
            simge = {"iyi": "✔", "orta": "⚠", "kotu": "✘"}.get(k.seviye, "")
            deger = f"{simge} +{k.puan}" if k.gonder else "✘ gitmedi"
            cipler.append(("Hakem", deger, k.seviye, k.ozet + (f" · sunucu: {k.sonuc}" if k.sonuc else "") +
                           "\nAyrıntı: Hakem sekmesi (Ctrl+7)"))
        cipler.append(self._sure_cipi(simdi))
        if self.mav is not None and v.bagli:
            cipler.append(self._batarya_cipi(v))
        if self.mav is None:
            cipler.append(("MAVLink", "yok", "kotu", "'MAVLink Bağlan' (simülasyon: TCP 5762)"))
        elif v.bagli:
            sessizlik = (time.monotonic() - v.son_mesaj) if v.son_mesaj else 0.0
            if v.paket_kaybi >= config.BAGLANTI_KAYIP_KOTU:
                seviye = "kotu"
            elif (v.paket_kaybi >= config.BAGLANTI_KAYIP_ORTA or sessizlik > config.BAGLANTI_SESSIZLIK_SN
                  or 0 <= v.rssi < config.BAGLANTI_RSSI_ORTA):
                seviye = "orta"
            else:
                seviye = "iyi"
            ipucu = (f"Uçaktan veri geliyor ({self.lbl_adres.text()})\n"
                     f"Paket kaybı %{v.paket_kaybi:.0f} · saniyede {v.mesaj_hizi:.0f} mesaj"
                     + (f" · telsiz sinyali %{v.rssi}" if v.rssi >= 0 else "") +
                     f"\nKayıp %{config.BAGLANTI_KAYIP_ORTA:.0f}'u geçince sarı, "
                     f"%{config.BAGLANTI_KAYIP_KOTU:.0f}'u geçince kırmızı")
            sg = getattr(self, "_saglik", {}).get("mavlink")
            if sg is not None and sg[2] in ("orta", "kotu"):
                seviye = "kotu" if "kotu" in (seviye, sg[2]) else ("orta" if seviye != "kotu" else seviye)
                ipucu += f"\n{sg[3]}"
            cipler.append(("MAVLink", f"bağlı · %{v.paket_kaybi:.0f} · {v.mesaj_hizi:.0f} Hz", seviye, ipucu))
        elif v.arm:
            cipler.append(("MAVLink", "KOPTU", "kotu", "Uçuşta bağlantı kesildi. Uçak kendi failsafe'ini uygular "
                           "(ArduPlane: FS_SHORT / FS_LONG, çoğunlukla RTL). Telsizi, anteni, kabloyu kontrol edin; "
                           "bağlantı dönünce kendiliğinden bağlanır."))
        else:
            cipler.append(("MAVLink", "bekleniyor", "orta", "Bağlantı açık, uçaktan HEARTBEAT bekleniyor"))
        s = self.sunucu
        if s is None:
            cipler.append(("Sunucu", "yok", "", "'Sunucuya Bağlan'"))
        else:
            yas = simdi - s.telemetri_son_basari if getattr(s, "telemetri_son_basari", None) else None
            if yas is None:
                cipler.append(("Sunucu", "giriş…", "orta", "Giriş yapılıyor / telemetri henüz gitmedi"))
            elif yas > config.KURAL_TELEMETRI_GECIKME_SN:
                cipler.append(("Sunucu", f"{yas:.0f} sn", "kotu",
                               f"Son başarılı telemetri {yas:.0f} sn önce: "
                               f"{config.KURAL_TELEMETRI_IHRAC_SN:.0f} sn = ihraç"))
            else:
                rtt = sayi_mi(getattr(s, "son_rtt_ms", None))
                sg = getattr(self, "_saglik", {}).get("sunucu")
                cipler.append(("Sunucu", f"bağlı · {rtt:.0f} ms" if rtt is not None else "bağlı",
                               sg[2] if sg is not None and sg[2] else "iyi",
                               "Telemetri gidiyor" + (f"\n{sg[3]}" if sg is not None else "")))
        d = self.jetson.durum
        if not self.jetson.dinliyor:
            cipler.append(("Jetson", "port kapalı", "kotu", f"UDP {self.jetson.port} açılamadı"))
        elif d.veri_var:
            sg = getattr(self, "_saglik", {}).get("jetson")
            deger = sg[1] if sg is not None else f"{self.jetson.mantik.hz():.0f} Hz"
            cipler.append(("Jetson", "KİLİTLİ" if d.kilitli else deger,
                           (sg[2] if sg is not None and sg[2] else "iyi"),
                           f"Anlık kilit mesajları geliyor (UDP {self.jetson.port})" +
                           (f"\n{sg[3]}" if sg is not None else "")))
        else:
            ucusta = self.mav is not None and v.bagli and v.arm
            cipler.append(("Jetson", "yok", "kotu" if ucusta else "",
                           f"UDP {self.jetson.port} dinleniyor; mesaj yok (telemetride kilit 0 gider)"))
        self._yki_dugmelerini_yenile()
        fark = getattr(s, "saat_farki_sn", None) if s is not None else None
        if fark is not None:
            seviye = "iyi" if abs(fark) < 0.5 else ("orta" if abs(fark) < 2 else "kotu")
            saat = self.lbl_saat.text()
            cipler.append(("Saat", f"{fark:+.2f} sn", seviye, (saat + "\n" if saat else "") +
                           "Sunucu saati - bilgisayar saati. Kilitlenme ve "
                           "kamikaze zamanları sunucu saatine çevrilip gönderiliyor."))
        return cipler


    def _rtl_autoland(self):
        """Uçaktaki RTL_AUTOLAND (okunduysa) ya da None."""
        parametreler = getattr(self.mav, "parametreler", None) if self.mav is not None else None
        return sayi_mi(parametreler.get("RTL_AUTOLAND")) if isinstance(parametreler, dict) else None

    def _rotada_inis_dizisi(self) -> bool:
        return bool(self._rota) and inis_baslangici(self._rota) >= 0

    def _prearm_sebepleri(self, v) -> list:
        """[(Türkçe açıklama, çözüm, kod, orijinal)]. RTL_AUTOLAND sonradan düzeltildiyse o sebebin
        eski yazısı (uçak 30 sn'de bir tekrarlar) gösterilmez."""
        sebepler = prearm.ozet(v.prearm_mesajlari)
        rtl = self._rtl_autoland()
        if rtl is not None and rtl != 0:
            sebepler = [x for x in sebepler if x[2] != "rtl_autoland"]
        return sebepler

    def _emniyet_satirlari(self) -> list:
        """Bağlantı koparsa uçak ne yapar? (ArduPlane failsafe parametreleri, bağlanınca okunur)"""
        p = getattr(self.mav, "parametreler", None) if self.mav is not None else None
        p = p if isinstance(p, dict) else {}
        satirlar = []
        gcs = sayi_mi(p.get("FS_GCS_ENABL"))
        if gcs is None:
            satirlar.append(("YKİ bağlantı emniyeti", "orta", "FS_GCS_ENABL okunmadı"))
        elif gcs == 0:
            satirlar.append(("YKİ bağlantı emniyeti", "orta",
                             "kapalı (FS_GCS_ENABL = 0): YKİ bağlantısı koparsa uçak görevine devam eder"))
        else:
            sure = sayi_mi(p.get("FS_LONG_TIMEOUT"))
            eylem = {0: "devam eder", 1: "eve döner (RTL)", 2: "süzülür", 3: "paraşüt açar"}.get(
                int(sayi_mi(p.get("FS_LONG_ACTN")) or 0), "?")
            satirlar.append(("YKİ bağlantı emniyeti", "iyi",
                             f"açık: bağlantı {sure:g} sn koparsa uçak {eylem}" if sure is not None
                             else f"açık: bağlantı uzun süre koparsa uçak {eylem}"))
        thr = sayi_mi(p.get("THR_FAILSAFE"))
        if thr is None:
            satirlar.append(("Kumanda emniyeti", "orta", "THR_FAILSAFE okunmadı"))
        elif thr == 0:
            satirlar.append(("Kumanda emniyeti", "kotu",
                             "kapalı (THR_FAILSAFE = 0): kumanda sinyali koparsa uçak fark etmez"))
        else:
            satirlar.append(("Kumanda emniyeti", "iyi", "açık: kumanda sinyali koparsa emniyet devreye girer"))
        return satirlar

    def _ucus_oncesi_durum(self) -> list:
        d = super()._ucus_oncesi_durum()
        if self.sunucu is not None:
            seviye, ayrinti = self.hakem_sekmesi.test_durumu()
            d.append(("Sunucu uç noktaları", seviye, ayrinti))
        guvenlik_duvari = guvenlik_duvari_durumu()
        if guvenlik_duvari is not None:
            acik = [ad for ad, durum in guvenlik_duvari.items() if durum]
            d.append(("Windows güvenlik duvarı", "orta" if acik else "iyi",
                      ("açık: " + ", ".join(acik) + " — haberleşme dokümanı sunucuya bağlanan bilgisayarda "
                       "kapatılmasını istiyor") if acik else "kapalı"))
        v = self._telemetri_al()
        if self.mav is None or not v.bagli:
            return d
        ek = []
        sebepler = self._prearm_sebepleri(v)
        if sebepler:
            aciklama, cozum, _kod, _ham = sebepler[0]
            ayrinti = aciklama + (f" → {cozum}" if cozum else "")
            if len(sebepler) > 1:
                ayrinti += f"  (+{len(sebepler) - 1} sebep daha: " + "; ".join(x[0] for x in sebepler[1:]) + ")"
            ek.append(("Uçağın ARM kontrolleri", "kotu", ayrinti))
        elif v.hazir == 1:
            ek.append(("Uçağın ARM kontrolleri", "iyi", "uçak arm öncesi kontrollerini geçti"))
        elif v.hazir == 0:
            ek.append(("Uçağın ARM kontrolleri", "kotu", "uçak 'hazır değilim' diyor; sebebi birazdan yazar "
                                                         "(ARM'a basınca hemen yazar)"))
        else:
            ek.append(("Uçağın ARM kontrolleri", "orta", "uçak bu bilgiyi göndermiyor"))
        ek += self._emniyet_satirlari()
        if v.gps_saati_us > 0:
            ek.append(("GPS saati", "iyi", "uçaktan geliyor"))
        else:
            ek.append(("GPS saati", "kotu", "uçaktan gelmiyor: telemetriye bilgisayar saati gider"))
        if self._rotada_inis_dizisi():
            rtl = self._rtl_autoland()
            if rtl is None:
                ek.append(("İniş dizisi / RTL_AUTOLAND", "orta",
                           "rotada iniş dizisi var; RTL_AUTOLAND henüz okunmadı (0 ise uçak ARM olmaz)"))
            elif rtl == 0:
                ek.append(("İniş dizisi / RTL_AUTOLAND", "kotu",
                           f"rotada iniş dizisi var ama RTL_AUTOLAND = 0: uçak ARM OLMAZ → ☰ Diğer → "
                           f"RTL_AUTOLAND'ı düzelt ({config.RTL_AUTOLAND_ONERI} yapar)"))
            else:
                ek.append(("İniş dizisi / RTL_AUTOLAND", "iyi", f"RTL_AUTOLAND = {rtl:g}: iniş dizisi kullanılabilir"))
        return d[:1] + ek + d[1:]

    def _hazirlik_yaz(self):
        """Sürüm 3'ün 'Uçuşa hazır / değil' satırı; sebepler Türkçe ve çözümüyle."""
        if not hasattr(self, "lbl_hazir"):
            return
        v = self._telemetri_al()
        sebepler = self._prearm_sebepleri(v)
        if self.mav is None or not v.bagli or v.arm:
            durum = None
        elif v.hazir == 1 and not sebepler:
            durum = ("✔ Uçuşa hazır: arm öncesi kontroller geçti", "iyi", "")
        elif v.hazir == 0 or sebepler:
            if sebepler:
                aciklama, cozum, _kod, _ham = sebepler[0]
                metin = f"✘ ARM olmaz: {aciklama}" + (f"\n→ {cozum}" if cozum else "")
                if len(sebepler) > 1:
                    metin += f"\n(+{len(sebepler) - 1} sebep daha: üstüne gelin)"
                ipucu = "Uçağın ARM engelleri (en yenisi üstte):\n" + "\n".join(
                    f"• {a}" + (f"\n   → {c}" if c else "") + f"\n   [{h}]" for a, c, _k, h in sebepler)
            else:
                metin, ipucu = "✘ Uçuşa hazır değil: uçak sebebi birazdan yazar (ARM'a basınca hemen yazar)", ""
            durum = (metin, "kotu", ipucu)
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
        renk_kodu = (RENK if gece else RENK_GUNDUZ)[seviye]
        kenar = "" if gece else f"border: 2px solid {renk_kodu}; "
        self.lbl_hazir.setStyleSheet(f"QLabel {{ color: {renk_kodu}; background: {zemin}; {kenar}"
                                     "border-radius: 5px; padding: 6px 8px; font-weight: bold; }")
        self.lbl_hazir.setText(metin)
        self.lbl_hazir.setToolTip(ipucu)
        self.lbl_hazir.setVisible(True)

    def _komut_sonucu(self, ad: str, basarili: bool, aciklama: str, ekstra):
        super()._komut_sonucu(ad, basarili, aciklama, ekstra)
        if ad.lstrip("~") == "ARM" and not basarili and self.mav is not None:
            QTimer.singleShot(300, self, self._arm_reddi_acikla)

    def _arm_reddi_acikla(self):
        """ARM reddedildi: uçağın sebeplerini Türkçe yaz; RTL_AUTOLAND sorunuysa düzeltmeyi öner."""
        v = self._telemetri_al()
        sebepler = self._prearm_sebepleri(v)
        if not sebepler:
            self.kayit.ekle("uyari", "ARM reddedildi ama uçak sebep yazmadı: Mission Planner → Messages'a bakın")
        for i, (a, c, _k, _h) in enumerate(sebepler, 1):
            self.kayit.ekle("hata", f"ARM olmadı — sebep {i}: {a}" + (f" → {c}" if c else ""))
        if any(x[2] == "rtl_autoland" for x in sebepler) or (self._rotada_inis_dizisi() and self._rtl_autoland() == 0):
            self._rtl_autoland_duzelt(sor=True, kendiliginden=True)
        self._hazir_son = None
        self._hazirlik_yaz()

    def _rtl_autoland_kontrol(self):
        """Rota uçağa yüklendi / uçaktan geldi ya da parametre okundu: iniş dizisi + RTL_AUTOLAND = 0 mı?"""
        if not (self._rotada_inis_dizisi() and self._rtl_autoland() == 0) or self._rtl_autoland_uyarildi:
            return
        self._rtl_autoland_uyarildi = True
        self.kayit.ekle("uyari", "⚠ Rotada iniş dizisi (DO_LAND_START) var ama uçakta RTL_AUTOLAND = 0: uçak ARM "
                                 "OLMAZ. Düzeltmek için: ☰ Diğer → RTL_AUTOLAND'ı düzelt")
        v = self._telemetri_al()
        if not v.arm:
            QTimer.singleShot(0, self, lambda: self._rtl_autoland_duzelt(sor=True, kendiliginden=True))

    def _rtl_autoland_duzelt(self, sor: bool = True, kendiliginden: bool = False):
        """RTL_AUTOLAND = config.RTL_AUTOLAND_ONERI yaz (önce sorar). kendiliginden: oturumda bir kez."""
        if kendiliginden and self._rtl_oneri_soruldu:
            return
        if not isinstance(self.mav, KopruluMavlinkWorker) or not self.mav.anlik_veri().bagli:
            if not kendiliginden:
                self.kayit.ekle("uyari", "RTL_AUTOLAND yazılamadı: önce uçağa bağlanın ('MAVLink Bağlan')")
            return
        self._rtl_oneri_soruldu = True
        hedef = int(getattr(config, "RTL_AUTOLAND_ONERI", 3))
        rtl = self._rtl_autoland()
        if sor:
            metin = ("ArduPlane, rotada iniş dizisi (DO_LAND_START) varken RTL_AUTOLAND = 0 ise ARM olmaz:\n"
                     "\"PreArm: DO_LAND_START set and RTL_AUTOLAND disabled\"\n\n"
                     f"Uçaktaki değer: {'bilinmiyor' if rtl is None else format(rtl, 'g')}. "
                     f"RTL_AUTOLAND = {hedef} yazılsın mı?\n\n"
                     f"{hedef} = sadece pas geçme (go-around) için:\n"
                     "  • RTL eskisi gibi eve dönüp tur atar (kendiliğinden inmez)\n"
                     "  • 'İnişe Geç' rotadaki iniş dizisini yine çalıştırır\n"
                     "  • Değer uçağa kalıcı kaydedilir (simülasyonda da). Gerçek uçakta da aynısını yapın.\n\n"
                     "Diğer çözüm: rotadaki iniş dizisini silip rotayı yeniden yüklemek.")
            cevap = QMessageBox.question(self, "ARM sorunu: RTL_AUTOLAND", metin)
            if cevap != QMessageBox.StandardButton.Yes:
                self.kayit.ekle("bilgi", f"RTL_AUTOLAND değiştirilmedi. Elle: Mission Planner → Config → Full "
                                         f"Parameter List → RTL_AUTOLAND = {hedef} → Write Params")
                return
        self.mav.parametre_ayarla("RTL_AUTOLAND", hedef)

    def _gercekci_limitleri_uygula(self):
        if not self._bagli_mi():
            return
        hedef = dict(getattr(config, "GERCEKCI_UCUS_PARAMETRELERI", {}))
        if not hedef:
            return
        aciklama = {"ROLL_LIMIT_DEG": "en çok yatış (°)", "PTCH_LIM_MAX_DEG": "en çok burun yukarı (°)",
                    "PTCH_LIM_MIN_DEG": "en çok burun aşağı (°)", "TECS_CLMB_MAX": "en çok tırmanma (m/s)",
                    "TECS_SINK_MAX": "en çok alçalma (m/s)", "NAVL1_PERIOD": "yön düzeltme yumuşaklığı (sn)",
                    "WP_RADIUS": "noktaya varış yarıçapı (m)"}
        v = self.mav.anlik_veri()
        simdiki = {"ROLL_LIMIT_DEG": v.yatis_limiti_param, "TECS_CLMB_MAX": v.tirmanma_max_param,
                   "TECS_SINK_MAX": v.alcalma_max_param}
        satirlar = []
        for ad, deger in hedef.items():
            eski = simdiki.get(ad, -1)
            satirlar.append(f"  {ad} = {deger:g}   ({aciklama.get(ad, '')}"
                            + (f", şu an {eski:g})" if eski is not None and eski >= 0 else ")"))
        cevap = QMessageBox.question(self, "Gerçekçi uçuş limitleri",
                                     "Şu parametreler uçağa yazılacak:\n\n" + "\n".join(satirlar) +
                                     "\n\nDönüşler en çok 45° yatışla, tırmanma / alçalma yumuşak yapılır "
                                     "(SITL varsayılanı 65° yatışa izin veriyor). Devam edilsin mi?",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                     QMessageBox.StandardButton.No)
        if cevap != QMessageBox.StandardButton.Yes:
            return
        for ad, deger in hedef.items():
            self.mav.parametre_yaz(ad, deger, f"LİMİT: {ad}")
        QTimer.singleShot(4000, lambda: self.mav.parametreleri_tazele() if self.mav is not None else None)

    def _param_klasoru(self) -> str:
        return os.path.join(getattr(config, "KAYIT_KLASORU", "kayitlar"), "parametreler")

    def _param_hazir_mi(self, yazma: bool) -> bool:
        if not isinstance(self.mav, KopruluMavlinkWorker) or not self.mav.anlik_veri().bagli:
            QMessageBox.information(self, "Uçak parametreleri", "Önce uçağa bağlanın (MAVLink Bağlan).")
            return False
        if getattr(self, "_param_islem", None) and time.monotonic() - getattr(self, "_param_islem_zamani", 0) > 180:
            self._param_islem = None
        if getattr(self, "_param_islem", None):
            QMessageBox.information(self, "Uçak parametreleri", "Bir parametre işlemi zaten sürüyor, bitmesini bekleyin.")
            return False
        if yazma and self.mav.anlik_veri().arm:
            QMessageBox.warning(self, "Uçak parametreleri",
                                "Uçak ARM'da. Parametreler sadece uçak DISARM'dayken yüklenebilir.")
            return False
        return True

    def _parametreleri_kaydet(self):
        if not self._param_hazir_mi(yazma=False):
            return
        if self.mav.anlik_veri().arm:
            cevap = QMessageBox.question(self, "Uçak parametreleri",
                                         "Uçak ARM'da. Bütün parametreleri okumak telsizi birkaç saniye meşgul eder. "
                                         "Yine de okunsun mu?")
            if cevap != QMessageBox.StandardButton.Yes:
                return
        self._param_islem, self._param_islem_zamani = "kaydet", time.monotonic()
        self.mav.tum_parametreleri_iste()

    def _parametreleri_yukle(self):
        if not self._param_hazir_mi(yazma=True):
            return
        klasor = self._param_klasoru()
        os.makedirs(klasor, exist_ok=True)
        yol, _ = QFileDialog.getOpenFileName(self, "Uçağa yüklenecek parametre dosyası", klasor,
                                             "Parametre dosyası (*.param *.parm *.params *.txt);;Tüm dosyalar (*)")
        if not yol:
            return
        try:
            degerler, sorunlar = parametre_dosyasi.oku(yol)
        except OSError as hata:
            QMessageBox.warning(self, "Uçak parametreleri", f"Dosya açılamadı:\n{hata}")
            return
        if not degerler:
            QMessageBox.warning(self, "Uçak parametreleri", "Dosyada parametre bulunamadı.")
            return
        self._yuklenecek = (yol, degerler, sorunlar)
        self._param_islem, self._param_islem_zamani = "yukle", time.monotonic()
        self.mav.tum_parametreleri_iste()

    def _tum_parametreler_geldi(self, degerler: dict, aciklama: str):
        islem = getattr(self, "_param_islem", None)
        if islem not in ("kaydet", "yukle"):
            return
        self._param_islem = None
        if not degerler:
            self.kayit.ekle("hata", f"Uçak parametreleri okunamadı: {aciklama}")
            if islem:
                QMessageBox.warning(self, "Uçak parametreleri", f"Uçak parametreleri okunamadı:\n{aciklama}")
            return
        if islem == "kaydet":
            yol = os.path.join(self._param_klasoru(), f"ucak_{datetime.now():%Y%m%d_%H%M%S}.param")
            try:
                adet = parametre_dosyasi.yaz(yol, degerler, "read from vehicle")
            except OSError as hata:
                self.kayit.ekle("hata", f"Parametre yedeği yazılamadı: {hata}")
                QMessageBox.warning(self, "Uçak parametreleri", f"Dosya yazılamadı:\n{hata}")
                return
            self.kayit.ekle("basari", f"Uçak parametreleri kaydedildi: {yol} ({adet} parametre)")
            QMessageBox.information(self, "Uçak parametreleri", f"{adet} parametre kaydedildi:\n{os.path.abspath(yol)}")
        elif islem == "yukle":
            self._yuklemeyi_onayla(degerler)

    def _yuklemeyi_onayla(self, uctaki: dict):
        yol, dosyadaki, sorunlar = self._yuklenecek
        yazilacak, atlanan, yok = parametre_dosyasi.fark_bul(dosyadaki, uctaki)
        ad = os.path.basename(yol)
        if not yazilacak:
            QMessageBox.information(self, "Uçak parametreleri",
                                    f"{ad}: uçaktaki değerlerle aynı, yazılacak bir şey yok." +
                                    (f"\n\nAtlanan (bağlantıyı koparabilir ya da salt okunur): {', '.join(atlanan)}"
                                     if atlanan else ""))
            return
        satirlar = [f"{k}: {uctaki[k]:g} → {v:g}" for k, v in list(yazilacak.items())[:20]]
        if len(yazilacak) > 20:
            satirlar.append(f"… ve {len(yazilacak) - 20} parametre daha")
        notlar = []
        if atlanan:
            notlar.append(f"Yazılmayacak ({len(atlanan)}; bağlantıyı koparabilir ya da salt okunur): "
                          + ", ".join(atlanan[:8]) + (" …" if len(atlanan) > 8 else ""))
        if yok:
            notlar.append(f"Uçakta olmayan {len(yok)} parametre atlanacak (başka bir ArduPilot sürümünden olabilir)")
        if sorunlar:
            notlar.append(f"Dosyada okunamayan {len(sorunlar)} satır atlanacak")
        metin = (f"{ad} dosyasından {len(yazilacak)} parametre uçağa yazılacak:\n\n" + "\n".join(satirlar) +
                 ("\n\n" + "\n".join(notlar) if notlar else "") + "\n\nYazılsın mı?")
        cevap = QMessageBox.question(self, "Uçak parametrelerini yükle", metin)
        if cevap != QMessageBox.StandardButton.Yes:
            self.kayit.ekle("bilgi", "Parametre yükleme iptal edildi")
            return
        if self.mav is None or self.mav.anlik_veri().arm:
            self.kayit.ekle("uyari", "Parametre yükleme yapılmadı: uçak ARM'da ya da bağlantı yok")
            return
        self._param_islem, self._param_islem_zamani = "yaz", time.monotonic()
        self.mav.parametreleri_yaz(yazilacak)

    def _toplu_yazma_bitti(self, adet: int, hatalar: list):
        if getattr(self, "_param_islem", None) != "yaz":
            return
        self._param_islem = None
        if hatalar:
            ozet = ", ".join(f"{ad}" for ad, _sebep in hatalar[:10]) + (" …" if len(hatalar) > 10 else "")
            self.kayit.ekle("hata", f"Parametre yükleme: {adet} yazıldı, {len(hatalar)} yazılamadı ({ozet})")
            QMessageBox.warning(self, "Uçak parametreleri",
                                f"{adet} parametre yazıldı, {len(hatalar)} parametre yazılamadı:\n{ozet}\n\n"
                                f"Yükleme yeniden denenebilir.")
        else:
            self.kayit.ekle("basari", f"Parametre yükleme tamamlandı: {adet} parametre uçağa yazıldı")
            QMessageBox.information(self, "Uçak parametreleri",
                                    f"{adet} parametre uçağa yazıldı. Bazı ayarlar (sensör, seri port, çerçeve) "
                                    f"uçak yeniden başlatılınca geçerli olur.")
        self._hazir_son = None

    def _parametre_geldi(self, ad: str, deger: float):
        if ad == "RTL_AUTOLAND":
            self._hazir_son = None
            self._rtl_autoland_kontrol()

    def _parametre_yazildi(self, ad: str, basarili: bool, aciklama: str):
        if basarili:
            self.kayit.ekle("basari", f"✔ {aciklama}. Uçak birkaç saniyede 'uçuşa hazır' der; ARM'ı yeniden deneyin.")
            self.olay_seridi.ekle("bilgi", f"{ad} düzeltildi")
        else:
            self.kayit.ekle("hata", f"✘ {ad} yazılamadı: {aciklama}. Elle: Mission Planner → Config → Full "
                                    f"Parameter List → {ad} → Write Params")
        self._hazir_son = None
        self._hazirlik_yaz()

    def _rota_geldi(self, ogeler: list):
        super()._rota_geldi(ogeler)
        if hasattr(self, "hakem"):
            self._rtl_autoland_kontrol()
        if getattr(self, "_dis_rota_bekleniyor", False):
            self._dis_rota_bekleniyor = False
            self._dis_rotayi_goster(ogeler)

    def _dis_rotayi_goster(self, ogeler: list):
        """Mission Planner / QGC'nin uçağa yüklediği rota geldi: haritada göster, özetini yaz;
        rota taslağı boşsa düzenlenebilsin diye taslağa da kopyala."""
        from core.gorev_dosyasi import konumlu_mu
        noktalar = [o for o in ogeler[1:] if konumlu_mu(o)]
        if not noktalar:
            self.kayit.ekle("bilgi", "Mission Planner / QGC uçaktaki rotayı sildi")
            return
        irtifalar = [o["irtifa"] for o in noktalar if int(o["komut"]) in (16, 22)]
        aralik = f", irtifa {min(irtifalar):.0f}–{max(irtifalar):.0f} m" if irtifalar else ""
        mutlak = [o for o in ogeler[1:] if int(o.get("frame", 3)) in (0, 5)]
        self.kayit.ekle("basari", f"✔ Mission Planner / QGC rotası alındı: {len(ogeler) - 1} öğe{aralik}. "
                                  f"Haritada mavi çizgi.")
        if mutlak:
            self.kayit.ekle("uyari", f"{len(mutlak)} öğe MUTLAK irtifalı (deniz seviyesinden, MP'de 'Absolute'): "
                                     f"ARES bunları kalkışa göre değil deniz seviyesine göre gösterir. MP'de irtifa "
                                     f"türünü 'Relative' seçin.")
        try:
            self.harita.sigdir([(o["enlem"], o["boylam"]) for o in noktalar] +
                               ([self.harita.ev] if self.harita.ev else []))
        except Exception:
            pass
        if hasattr(self, "rota_plan") and not self.rota_plan.ogeler and not self.harita.rota_modu:
            self.rota_plan.ayarla([dict(o) for o in ogeler[1:]])
            self.rota_plan.yuklendi_isaretle()
            self.kayit.ekle("bilgi", "Rota sekmesindeki taslağa da kopyalandı: değiştirip '⬆ Uçağa Yükle' "
                                     "ile geri gönderebilirsiniz (MP'de 'Read WPs' ile görünür).")

    def _rota_yukleme_sonucu(self, basarili: bool, aciklama: str, liste):
        super()._rota_yukleme_sonucu(basarili, aciklama, liste)
        if basarili and self.act_kopru.isChecked():
            self.kayit.ekle("bilgi", "Rota uçakta. Mission Planner'da görmek için PLAN ekranında 'Read' "
                                     "(QGC: Plan → Download). MP'den yüklenen rota ARES'e kendiliğinden gelir.")
        if basarili and hasattr(self, "hakem"):
            self._rtl_autoland_uyarildi = False
            self._rtl_autoland_kontrol()


    def _kilit_sesi_kur(self):
        """Kilitlenme tamamlanınca çalan kısa iki notalı ses (ui/sesler/kilit_tamam.wav, yoksa üretilir)."""
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtMultimedia import QSoundEffect

            from ui.ses import SES_KLASORU
        except ImportError:
            return None
        yol = os.path.join(SES_KLASORU, "kilit_tamam.wav")
        if not wav_saglam_mi(yol):
            try:
                os.makedirs(SES_KLASORU, exist_ok=True)
                with open(yol, "wb") as f:
                    f.write(kilit_sesi_verisi())
            except OSError:
                return None
        efekt = QSoundEffect(self)
        efekt.setSource(QUrl.fromLocalFile(yol))
        efekt.setVolume(0.8)
        return efekt

    def _ses_cal(self, seviye: str):
        """'kotu' siren · 'orta' bip · 'kilit' kilitlenme sesi. Siren ve bip sadece uçuşta (ARM)."""
        if self.ses is None or not self.ses.alarm_acik:
            return
        if seviye == "kilit":
            if self._kilit_sesi is not None and self._kilit_sesi.isLoaded():
                self._kilit_sesi.play()
            else:
                self.ses.alarm("orta")
        elif self._onceki_arm:
            self.ses.alarm(seviye)

    def _bant_guncelle(self):
        super()._bant_guncelle()
        uyarilar = getattr(self, "_uyarilar", None)
        if not isinstance(uyarilar, dict):
            return
        kirmizi = {ad for ad, (_m, sv) in uyarilar.items() if sv == "kotu"}
        sari = {ad for ad, (_m, sv) in uyarilar.items() if sv == "orta"}
        if kirmizi - self._onceki_kirmizi:
            self._ses_cal("kotu")
        elif sari - self._onceki_sari:
            self._ses_cal("orta")
        self._onceki_kirmizi, self._onceki_sari = kirmizi, sari

    def _ozet_metni(self) -> str:
        sk, simdi = self.skor, time.monotonic()
        bas = self._ucus_baslangic or datetime.now()
        dk, sn = int(sk.ucus_sn // 60), int(sk.ucus_sn % 60)
        satirlar = [
            "ARES KOMUTA — UÇUŞ ÖZETİ",
            f"Tarih      : {bas:%d.%m.%Y}   ARM {bas:%H:%M:%S} → {datetime.now():%H:%M:%S}",
            f"Uçuş       : {dk} dk {sn:02d} sn havada · otonomi %{sk.otonomi * 100:.0f} · "
            f"elle moda geçiş {sk.manuel_gecis}",
            f"Kilitlenme : Jetson {self._toplam_kilit - self._ucus_kilit_baslangic} · sunucu kabul "
            f"{sk.kilit_otonom} otonom + {sk.kilit_elle} elle · en iyi {self.jetson.mantik.en_iyi:.1f} sn",
            f"Kamikaze   : {'bildirildi (' + self.kamikaze_qr.text().strip() + ')' if sk.kamikaze_yapildi else 'yok'}",
            "",
            "PUAN / CEZA TAHMİNİ  (hakem puanı değildir)",
        ]
        for k in sk.kalemler(simdi):
            satirlar.append(f"  {k.ad:<13}{k.deger:<30}{k.puan:+9.1f}")
        satirlar.append(f"  {'TOPLAM':<43}{sk.toplam(simdi):+9.1f}")
        satirlar += ["", "OLAY ŞERİDİ"]
        bas_mono = self.olay_seridi.baslangic
        for zaman, _tur, metin in self.olay_seridi.olaylar:
            t = max(0.0, zaman - bas_mono)
            satirlar.append(f"  +{int(t // 60):02d}:{int(t % 60):02d}  {metin}")
        return "\n".join(satirlar)

    def _ucus_ozeti_yaz(self):
        """DISARM: uçuşun özetini kayitlar/ucus_ozeti_YYYYAAGG_SSDDss.txt dosyasına yaz."""
        if self.skor.ucus_sn < 10:
            return
        metin = self._ozet_metni()
        self._son_ozet = metin
        bas = self._ucus_baslangic or datetime.now()
        klasor = getattr(config, "KAYIT_KLASORU", "kayitlar")
        yol = os.path.join(klasor, f"ucus_ozeti_{bas:%Y%m%d_%H%M%S}.txt")
        try:
            os.makedirs(klasor, exist_ok=True)
            with open(yol, "w", encoding="utf-8") as f:
                f.write(metin + "\n")
        except OSError as hata:
            self.kayit.ekle("uyari", f"Uçuş özeti yazılamadı: {hata}")
            return
        self.kayit.ekle("basari", f"Uçuş özeti kaydedildi: {yol} (tahmini puan "
                                  f"{self.skor.toplam(time.monotonic()):+.0f}) — ☰ Diğer → Son uçuş özeti")

    def _telemetri_testi(self):
        from ui.telemetri_testi import TelemetriTestiPenceresi
        p = getattr(self, "_tel_test_penceresi", None)
        if p is None:
            p = self._tel_test_penceresi = TelemetriTestiPenceresi(self)
        p.show()
        p.raise_()
        p.activateWindow()

    def _kayit_klasorunu_ac(self):
        """☰ Diğer → Kayıt klasörünü aç: kayitlar/ klasörünü Dosya Gezgini'nde açar (yoksa oluşturur)."""
        klasor = os.path.abspath(getattr(config, "KAYIT_KLASORU", "kayitlar"))
        try:
            os.makedirs(klasor, exist_ok=True)
        except OSError as hata:
            self.kayit.ekle("uyari", f"Kayıt klasörü açılamadı: {hata}")
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(klasor)):
            self.kayit.ekle("uyari", f"Kayıt klasörü açılamadı: {klasor}")

    def _ekran_goruntusu(self):
        """F12: pencerenin görüntüsünü kayitlar/ekran_YYYYAAGG_SSDDss.png olarak kaydet (rapor için)."""
        klasor = getattr(config, "KAYIT_KLASORU", "kayitlar")
        yol = os.path.join(klasor, f"ekran_{datetime.now():%Y%m%d_%H%M%S}.png")
        try:
            os.makedirs(klasor, exist_ok=True)
            tamam = self.grab().save(yol)
        except OSError:
            tamam = False
        if tamam:
            self.kayit.ekle("basari", f"Ekran görüntüsü kaydedildi: {yol}")
        else:
            self.kayit.ekle("uyari", f"Ekran görüntüsü kaydedilemedi: {yol}")

    def _ozeti_goster(self):
        metin = self._son_ozet or (self._ozet_metni() if self.skor.ucus_sn > 0 else "")
        if not metin:
            QMessageBox.information(self, "Uçuş özeti", "Henüz uçuş yok. Özet, uçuş DISARM ile bitince hazırlanır ve "
                                                        "kayitlar klasörüne yazılır.")
            return
        pencere = QDialog(self)
        pencere.setWindowTitle("Son uçuş özeti" if self._son_ozet else "Uçuş özeti (sürüyor)")
        pencere.resize(720, 560)
        duzen = QVBoxLayout(pencere)
        yazi = QPlainTextEdit(metin)
        yazi.setReadOnly(True)
        yazi.setFont(yazi_tipi(10, False, True))
        duzen.addWidget(yazi)
        dugmeler = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        dugmeler.rejected.connect(pencere.reject)
        duzen.addWidget(dugmeler)
        pencere.exec()


    def _gorunum_uygula(self, kaydet: bool = True):
        super()._gorunum_uygula(kaydet)
        if not hasattr(self, "radar"):
            return
        gece = self._gece_mi()
        for parca in (self.amblem, self.evre_seridi, self.durum_cipleri, self.kadran, self.radar,
                      self.puan_panosu, self.olay_seridi, self.saglik_seridi, self.irtifa_termometresi,
                      self.ucak_sagligi):
            parca.tema_ayarla(gece)
        self.hakem_sekmesi.tema_ayarla(gece)
        self._hazir_son = None
        self._komuta_yenile()

    def _olay_seridine(self, seviye: str, metin: str):
        tur = olay_turu(seviye, metin)
        if tur and tur != "kilit":
            self.olay_seridi.ekle(tur, metin)

    def _taktik_goster(self, goster: bool):
        self.taktik.setVisible(goster)
        self._ayarlar.setValue("v4/taktik", goster)

    def closeEvent(self, olay):
        if self.taktik.isVisible() and len(self.yatay.sizes()) > 2:
            self._ayarlar.setValue("v4/taktik_genislik", self.yatay.sizes()[2])
        hakem_acik = self.sekmeler.currentWidget() is self.hakem_sekmesi
        self._ayarlar.setValue("v4/hakem_sekmesi", hakem_acik)
        if self.sekmeler.currentIndex() >= len(SEKME_ADLARI):
            self.sekmeler.setCurrentIndex(S_UCUS)
        self.hakem_sekmesi.disari_aktar(sessiz=True)
        self.jetson.durdur()
        self.kanit.durdur()
        self.musabaka_videosu.bitir(bekle_sn=5.0)
        if self._kanit_penceresi is not None:
            self._kanit_penceresi.close()
        super().closeEvent(olay)
        import ui.kamera_paneli as kamera_modulu
        kamera_modulu.KameraWorker = self._eski_kamera_iscisi
        KanitliKameraWorker.kilit_durumu = None
        KanitliKameraWorker.musabaka = None
