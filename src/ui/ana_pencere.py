import json
import os
import sys
import time
from time import monotonic as time_monotonic

from PySide6.QtCore import QEvent, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QLabel,
                               QMenu,
                               QMainWindow, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
                               QSplitter, QVBoxLayout, QWidget)

import config
from core.kaydedici import TelemetriKaydedici
from core.hss_kalkani import HssKalkani, kalkis_yolu_kontrol
from core.kamikaze import KamikazeSirasi
from core.kilitlenme_izleyici import KilitlenmeIzleyici
from core.mavlink_worker import MavlinkWorker
from core.rota_planlayici import (NAV_KOMUTLARI, cokgen_alani_m2, kacis_rotasi_hesapla, rota_ihlal_ediyor_mu,
                                  rota_sinir_disinda_mi, sinir_durumu, yol_kontrol)
from core.telemetri import mesafe_m
from core.rakip_analizi import gorus_konisinde
from core.sunucu_worker import SunucuWorker
from core.tekrar_oynatici import TekrarOynatici
from core.telemetri import TelemetriVerisi
from ui.baglanti_penceresi import BaglantiPenceresi, kayitli_baglanti
from ui.harita import HaritaWidget
from ui.hss_penceresi import HssPenceresi
from ui.kamera_paneli import KameraPaneli
from ui.kayit_paneli import KayitPaneli
from ui.kilitlenme_paneli import KilitlenmePaneli
from ui.komut_paneli import KomutPaneli
from ui.kontrol_listesi import KontrolListesi
from ui.tekrar_paneli import TekrarPaneli
from ui.telemetri_paneli import TelemetriPaneli
from ui.temalar import TEMALAR, durum_ayarla


class KisalanEtiket(QLabel):
    """Yer daralınca metni "…" ile kısaltan etiket.

    Normal QLabel en az metni kadar geniş olmak ister; üst çubuktaki uzun durum yazıları
    toplanınca pencere ekrandan taşıyordu. Bu etiket 40 piksele kadar daralabilir,
    kısaldığında tam metni fare üstündeyken ipucu (tooltip) olarak gösterir.
    """

    def __init__(self, metin: str = ""):
        super().__init__()
        self._tam = ""
        self.ipucu_eki = ""
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.setText(metin)

    def setText(self, metin: str):
        self._tam = metin or ""
        self._kisalt()

    def text(self) -> str:
        return self._tam

    def sizeHint(self) -> QSize:
        return QSize(self.fontMetrics().horizontalAdvance(self._tam) + 8, super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return QSize(40 if self._tam else 0, super().minimumSizeHint().height())

    def resizeEvent(self, olay):
        super().resizeEvent(olay)
        self._kisalt()

    def changeEvent(self, olay):
        super().changeEvent(olay)
        if olay.type() == QEvent.Type.FontChange:
            self._kisalt()
            self.updateGeometry()

    def _kisalt(self):
        kisa = self.fontMetrics().elidedText(self._tam, Qt.TextElideMode.ElideRight, max(self.width() - 4, 0))
        QLabel.setText(self, kisa)
        ipucu = self._tam if kisa != self._tam else ""
        if self.ipucu_eki:
            ipucu = (ipucu + "\n\n" if ipucu else "") + self.ipucu_eki
        self.setToolTip(ipucu)


class AnaPencere(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("ARES Mini YKİ — Eğitim Projesi (Sürüm 2.2)")
        self._ekrana_sigdir()

        self.mav: MavlinkWorker | None = None
        self.sunucu: SunucuWorker | None = None

        self._ev_ayarlandi = False
        self._tema = config.VARSAYILAN_TEMA

        self._hss: list[dict] = []
        self._rota: list[dict] = []
        self._temel_rota: list | None = None
        self._yuklenen_kacis: list | None = None
        self._oneri_temel: list | None = None
        self._yukleniyor_temel: list | None = None
        self._oneri: list[dict] = []
        self.kaydedici = TelemetriKaydedici(config.KAYIT_KLASORU)

        self._ayarlar = QSettings("ARES", "MiniYKI")
        if "--temiz" in sys.argv:
            for anahtar in ("sinir/koseler", "rota/temel", "rota/yuklenen_kacis"):
                self._ayarlar.remove(anahtar)
            self._ayarlar.sync()
        self._acilista_ucagi_temizle = "--ucagi-temizle" in sys.argv
        self._temel_rota_yukle_ayarlardan()
        kayitli = self._ayarlar.value("sinir/koseler", []) or []
        try:
            self._sinir: list = [(float(k[0]), float(k[1])) for k in kayitli]
        except (TypeError, ValueError, IndexError):
            self._sinir = []
        self._sinir_ucakta = False
        self._sinir_ucaktan_alindi = False
        self._sinir_durum = ""

        self._uyarilar: dict[str, tuple[str, str]] = {}
        self._hss_icinde: set = set()
        self._rtl_uyarildi = False
        self.kamikaze = KamikazeSirasi()
        self.kalkan = HssKalkani(config.HSS_KALKAN_BAKIS_SN, config.HSS_KALKAN_TETIK_PAYI_M,
                                 config.HSS_GUVENLIK_PAYI_M, config.HSS_KALKAN_DAIRE_M,
                                 config.HSS_KALKAN_MIN_IRTIFA_M, config.HSS_KALKAN_IRTIFA_M,
                                 config.KALKIS_IRTIFA_M)
        self._rakipler: list = []
        self._yakin_rakipler: set = set()
        self._tehditler: set = set()
        self._baglanti_seviye = "iyi"
        self._sunucu_bagli = False
        self._tekrar_aktif = False
        self._arm_basi: float | None = None
        self._sure_seviye = ""
        self._arayuzu_kur()
        self._sinyalleri_bagla()
        self._kisayollari_kur()
        self._zamanlayicilari_kur()

        self.izleyici = KilitlenmeIzleyici(config.KILITLENME_KLASORU, self)
        self.izleyici.yeni_kilitlenme.connect(self._kilitlenme_geldi)

        self._sinir_guncellendi()
        self.kayit.ekle("bilgi", "Mini YKİ (Sürüm 2) başlatıldı. 'MAVLink Bağlan' ile uçağa bağlanın.")


    def _arayuzu_kur(self):
        merkez = QWidget()
        self.setCentralWidget(merkez)
        ana_duzen = QVBoxLayout(merkez)

        ust = QHBoxLayout()
        ust.setSpacing(6)
        ust.addWidget(QLabel("MAVLink:"))
        self.lbl_adres = KisalanEtiket()
        self.lbl_adres.setObjectName("degerEtiketi")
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
        self.lbl_sure.setToolTip(f"ARM'dan beri geçen süre / yarışma limiti ({config.UCUS_SURE_LIMITI_SN // 60:g} dk, parametreler.ini)")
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
        self.btn_tekrar = menu.addAction("▶ Uçuşu Oynat…")
        self.btn_tekrar.setToolTip("Kaydedilen bir telemetri CSV'sini haritada ve HUD'da geri oynat")
        self.chk_takip = menu.addAction("Uçağı takip et")
        self.chk_takip.setCheckable(True)
        self.chk_takip.setChecked(True)
        self.btn_panel = menu.addAction("Harita ⇄ Kamera")
        self.btn_tema = menu.addAction("Tema değiştir")
        self.btn_diger.setMenu(menu)
        ust.addWidget(self.btn_diger)
        ana_duzen.addLayout(ust)
        self._adres_etiketini_guncelle()

        self.komut = KomutPaneli()
        self.harita = HaritaWidget()
        self.kamera = KameraPaneli()
        self.telemetri = TelemetriPaneli()
        self.kilitlenme = KilitlenmePaneli()
        self.kayit = KayitPaneli()

        kaydirma = QScrollArea()
        kaydirma.setWidget(self.komut)
        kaydirma.setWidgetResizable(True)
        kaydirma.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        kaydirma.setMinimumWidth(290)
        kaydirma.setMaximumWidth(360)

        self.tekrar = TekrarPaneli()
        harita_kutusu = QWidget()
        hk = QVBoxLayout(harita_kutusu)
        hk.setContentsMargins(0, 0, 0, 0)
        hk.setSpacing(2)
        hk.addWidget(self.harita, 1)
        hk.addWidget(self.tekrar)

        self.orta_bolucu = QSplitter(Qt.Orientation.Vertical)
        self.orta_bolucu.addWidget(harita_kutusu)
        self.orta_bolucu.addWidget(self.kamera)
        self.orta_bolucu.setSizes([650, 220])

        sag = QSplitter(Qt.Orientation.Vertical)
        sag.addWidget(self.telemetri)
        sag.addWidget(self.kilitlenme)
        sag.setSizes([650, 220])

        yatay = QSplitter(Qt.Orientation.Horizontal)
        yatay.addWidget(kaydirma)
        yatay.addWidget(self.orta_bolucu)
        yatay.addWidget(sag)
        yatay.setSizes([300, 880, 320])

        dikey = QSplitter(Qt.Orientation.Vertical)
        dikey.addWidget(yatay)
        dikey.addWidget(self.kayit)
        dikey.setSizes([740, 150])
        self.kayit.setMinimumHeight(90)
        dikey.setCollapsible(0, False)
        dikey.setCollapsible(1, False)
        dikey.setStretchFactor(0, 1)
        sag.setCollapsible(0, False)
        sag.setCollapsible(1, False)
        ana_duzen.addWidget(dikey, 1)

    def _ekrana_sigdir(self):
        """Pencereyi ekranın KULLANILABİLİR alanına göre boyutlandırır.

        Eskiden sabit resize(1500, 900) vardı. Windows'ta ekran ölçeği %125 ise 1920 piksellik
        ekran Qt'ye 1536 "mantıksal" piksel görünür; %150'de 1280. Pencere ekrandan büyük
        açılınca sağ taraf kesiliyordu. Küçük ekranda tam ekran (maximize) açıyoruz.
        """
        ekran = QApplication.primaryScreen()
        if ekran is None:
            self.resize(1500, 900)
            return
        alan = ekran.availableGeometry()
        if alan.width() < 1600 or alan.height() < 950:
            self.resize(alan.width(), alan.height())
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)
        else:
            self.resize(1500, 900)

    def _adres_etiketini_guncelle(self):
        adres, baud = kayitli_baglanti()
        self.lbl_adres.setText(adres if adres.startswith(("tcp", "udp")) else f"{adres} @ {baud}")


    def _sinyalleri_bagla(self):
        self.btn_ayar.clicked.connect(self._baglanti_ayarlari)
        self.btn_mav.clicked.connect(self._mavlink_ac_kapa)
        self.btn_sunucu.clicked.connect(self._sunucu_ac_kapa)
        self.btn_kayit.clicked.connect(self._kayit_ac_kapa)
        self.btn_tema.triggered.connect(self._tema_degistir)
        self.btn_panel.triggered.connect(self._panel_degistir)

        self.chk_takip.toggled.connect(self.harita.takip_ayarla)
        self.harita.takip_degisti.connect(self.chk_takip.setChecked)

        self.harita.buraya_git_istendi.connect(self._buraya_git)
        self.harita.hss_ekle_istendi.connect(lambda e, b: self._hss_yonet((e, b)))
        self.harita.hss_cizildi.connect(self._hss_cizildi)
        self.harita.hss_sil_istendi.connect(self._hss_sil)
        self.harita.cizim_modu_degisti.connect(self.komut.cizim_modu_goster)
        self.harita.sinir_cizildi.connect(self._sinir_cizildi)
        self.btn_kontrol.clicked.connect(lambda: self._kontrol_listesi(arm_icin=False))
        self.btn_tekrar.triggered.connect(self._tekrar_ac)
        self.tekrar.kare_degisti.connect(self._tekrar_kare)
        self.tekrar.kapatildi.connect(self._tekrar_kapandi)
        self.harita.sinir_sil_istendi.connect(self._sinir_sil)

        k = self.komut
        k.arm_istendi.connect(self._arm)
        k.mod_istendi.connect(self._mod)
        k.qr_cek_istendi.connect(self._qr_cek)
        k.kamikaze_baslat_istendi.connect(self._kamikaze_baslat)
        k.kamikaze_iptal_istendi.connect(self._kamikaze_iptal)
        k.rota_cek_istendi.connect(self._rota_cek)
        k.kacis_hesapla_istendi.connect(self._kacis_hesapla)
        k.rota_yukle_istendi.connect(self._rota_yukle)
        k.hss_cek_istendi.connect(self._hss_cek)
        k.hss_yonet_istendi.connect(lambda: self._hss_yonet(None))
        k.hss_ciz_istendi.connect(self.harita.cizim_modu_ayarla)
        k.sinir_ciz_istendi.connect(self.harita.sinir_cizimi_ayarla)
        k.hiz_istendi.connect(self._hiz_degistir)
        k.kalkis_istendi.connect(self._kalkis)
        k.autoland_istendi.connect(self._autoland)
        k.irtifa_istendi.connect(self._irtifa_degistir)
        k.sinir_yukle_istendi.connect(self._sinir_yukle)
        k.sinir_sil_istendi.connect(self._sinir_sil)
        k.sinir_cek_istendi.connect(self._sinir_cek)

    def _kisayollari_kur(self):
        eylemler = {
            "rtl": lambda: self._mod("RTL"),
            "loiter": lambda: self._mod("LOITER"),
            "kamikaze_iptal": self._kamikaze_iptal,
            "panel_degistir": self._panel_degistir,
            "tema": self._tema_degistir,
            "takip": lambda: self.harita.takip_ayarla(not self.harita.takip_modu),
        }
        for ad, tus in config.KISAYOLLAR.items():
            if ad in eylemler:
                kisayol = QShortcut(QKeySequence(tus), self)
                kisayol.setContext(Qt.ShortcutContext.ApplicationShortcut)
                kisayol.activated.connect(eylemler[ad])


    def _zamanlayicilari_kur(self):
        self.hizli_zamanlayici = QTimer(self)
        self.hizli_zamanlayici.timeout.connect(self._hizli_guncelle)
        self.hizli_zamanlayici.start(config.HIZLI_YENILEME_MS)

        self.yavas_zamanlayici = QTimer(self)
        self.yavas_zamanlayici.timeout.connect(self._yavas_guncelle)
        self.yavas_zamanlayici.start(config.YAVAS_YENILEME_MS)

    def _telemetri_al(self) -> TelemetriVerisi:
        """O anki telemetri. Bağlı değilsek boş (varsayılan) veri döner.
        Not: Bu fonksiyon SunucuWorker'ın thread'inden de çağrılıyor. Sadece
        self.mav referansını okuyup kilitli anlik_veri()'yi çağırdığı için güvenli."""
        mav = self.mav
        return mav.anlik_veri() if mav is not None else TelemetriVerisi()

    def _hizli_guncelle(self):
        """Saniyede 10 kez: telemetri paneli + harita + (açıksa) kayıt."""
        if self.mav is None:
            return
        v = self.mav.anlik_veri()
        self.telemetri.hizli_guncelle(v)
        if v.konum_var:
            self.harita.ucak_guncelle(v.enlem, v.boylam, v.yonelme)
        if v.ev_var:
            if self.harita.ev != (v.ev_enlem, v.ev_boylam):
                self.harita.ev_ayarla(v.ev_enlem, v.ev_boylam)
            self._ev_ayarlandi = True
        elif v.konum_var and not self._ev_ayarlandi:
            self.harita.ev_ayarla(v.enlem, v.boylam)
            self._ev_ayarlandi = True
        self._ucus_suresi_izle(v)
        if self.kamikaze.aktif:
            self._eylemleri_uygula(self.kamikaze.adim(v, time.monotonic()), "KAMİKAZE")
        self.harita.kamikaze_ayarla(self.kamikaze.plan())
        self.telemetri.ufuk.kamikaze_ayarla(self.kamikaze.aktif)
        if v.konum_var:
            self._sinir_izle(v)
            self._hss_izle(v)
            self._rtl_izle(v)
            self._rakip_izle(v)
            self._bant_guncelle()
        if self.kaydedici.aktif:
            self.kaydedici.yaz(v)

    def _yavas_guncelle(self):
        """Saniyede 1 kez: batarya, GPS, kayıt süresi."""
        if self.kaydedici.aktif:
            sn = self.kaydedici.satir_sayisi * config.HIZLI_YENILEME_MS / 1000
            self.btn_kayit.setText(f"■ Kaydı Durdur ({int(sn // 60):02d}:{int(sn % 60):02d})")
        if self.mav is None:
            if not self._tekrar_aktif:
                self.lbl_link.setText("")
            return
        v = self.mav.anlik_veri()
        self.telemetri.yavas_guncelle(v)
        self.komut.ucak_durumu_goster(v)
        self._baglanti_izle(v)
        self._kalkan_calistir(v)
        self._bant_guncelle()


    def _baglanti_ayarlari(self):
        bagliydi = self.mav is not None
        if bagliydi:
            v = self.mav.anlik_veri()
            if v.bagli and v.arm:
                cevap = QMessageBox.question(
                    self, "Bağlantı ayarları",
                    "Uçak ARM'da. Ayarları değiştirmek için bağlantı kesilecek; köprüdeki Mission Planner da "
                    "bir süre veri alamaz.\n\nDevam edilsin mi?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
                if cevap != QMessageBox.StandardButton.Yes:
                    return
            eski = self.mav
            self._mavlink_ac_kapa()
            QApplication.processEvents()
            if self.mav is eski and eski.isFinished():
                try:
                    eski.finished.disconnect(self._mavlink_bitti)
                except (RuntimeError, TypeError):
                    pass
                self._mavlink_bitti()
            if self.mav is not None:
                self.kayit.ekle("uyari", "Bağlantı kesilemedi; birkaç saniye sonra tekrar deneyin")
                return
        pencere = BaglantiPenceresi(self)
        kaydedildi = pencere.exec()
        if kaydedildi:
            self._adres_etiketini_guncelle()
        if bagliydi and self.mav is None:
            self._mavlink_ac_kapa()
            if kaydedildi:
                self.kayit.ekle("bilgi", "Yeni bağlantı ayarlarıyla yeniden bağlanılıyor")

    def _mavlink_ac_kapa(self):
        if self.mav is None:
            adres, baud = kayitli_baglanti()
            self.mav = MavlinkWorker(adres, baud)
            if getattr(self, "_acilista_ucagi_temizle", False):
                self.mav.ucagi_temizle = True
                self._acilista_ucagi_temizle = False
            self.mav.baglanti_durumu.connect(self._mavlink_durumu)
            self.mav.komut_sonucu.connect(self._komut_sonucu)
            self.mav.kayit_mesaji.connect(self.kayit.ekle)
            self.mav.rota_geldi.connect(self._rota_geldi)
            self.mav.rota_yukleme_sonucu.connect(self._rota_yukleme_sonucu)
            self.mav.cit_yukleme_sonucu.connect(self._cit_yukleme_sonucu)
            self.mav.cit_geldi.connect(self._cit_geldi)
            self.mav.finished.connect(self._mavlink_bitti)
            self._ev_ayarlandi = False
            self.mav.start()
            self.btn_mav.setText("Bağlantıyı Kes")
            self.lbl_mav.setText("● Bağlanıyor...")
            durum_ayarla(self.lbl_mav, "orta")
        else:
            self.mav.durdur()
            self.mav.wait(2000)

    def _mavlink_durumu(self, bagli: bool, aciklama: str):
        self.lbl_mav.setText(f"● {aciklama}")
        durum_ayarla(self.lbl_mav, "iyi" if bagli else "kotu")
        self.kayit.ekle("basari" if bagli else "uyari", f"MAVLink: {aciklama}")
        if not bagli and ("HEARTBEAT" in aciklama or aciklama == "Uçak cevap vermedi"
                          or "(1)" in aciklama or aciklama.startswith("Bağlantı açılamadı")):
            self._baglanti_teshisi()

    def _baglanti_teshisi(self):
        """Sürüm 2.2: HEARTBEAT gelmeyince sebebi tahmin et ve ne yapılacağını söyle."""
        import socket
        adres = getattr(self.mav, "_adres", None) or kayitli_baglanti()[0]
        if not adres.startswith("tcp:"):
            self.kayit.ekle("bilgi", "İpucu: seri port / UDP adresini ve baud hızını 'Ayarlar…'dan kontrol edin")
            return
        try:
            host, port = adres[4:].rsplit(":", 1)
            with socket.create_connection((host, int(port)), timeout=1.0):
                acik = True
        except (OSError, ValueError):
            acik = False
        if not acik:
            self.kayit.ekle("hata", f"Teşhis: {adres} adresinde dinleyen program YOK. Deneme uçağı çalışmıyor: "
                                    f"görev çubuğundaki 'MiniYKI-yardimci Deneme Ucagi' penceresine bakın (hata "
                                    f"yazıyorsa ekran görüntüsünü alın) ya da her şeyi baslat_komuta.bat ile yeniden başlatın.")
        else:
            self.kayit.ekle("hata", f"Teşhis: {adres} portu açık ama HEARTBEAT gelmiyor. O portu başka bir program "
                                    f"(eski bir deneme uçağı penceresi, Mission Planner) tutuyor olabilir: açık "
                                    f"'MiniYKI-yardimci' pencerelerini kapatıp baslat_komuta.bat ile yeniden başlatın.")

    def _mavlink_bitti(self):
        self.mav = None
        self._arm_basi = None
        self.lbl_sure.setText("")
        self.btn_mav.setText("MAVLink Bağlan")
        self.btn_ayar.setEnabled(True)

    def _komut_sonucu(self, ad: str, basarili: bool, aciklama: str, ekstra):
        """2026 İLKESİ: Haritadaki hedef işareti SADECE uçak komutu KABUL ettiyse güncellenir."""
        sessiz = ad.startswith("~")
        ad = ad.lstrip("~")
        if basarili:
            if not sessiz:
                self.kayit.ekle("basari", f"✔ {ad}: {aciklama}")
            if isinstance(ekstra, dict) and "enlem" in ekstra:
                self.harita.hedef_ayarla(ekstra["enlem"], ekstra["boylam"])
        else:
            self.kayit.ekle("hata", f"✘ {ad}: {aciklama}")
        if basarili and ad == "KAMİKAZE YAKLAŞMA":
            self.telemetri.ufuk.kamikaze_ayarla(True)
        elif basarili and (ad == "KAMİKAZE İPTAL" or ad.startswith("MOD:")):
            self.telemetri.ufuk.kamikaze_ayarla(False)
        if ad == "SINIRI ETKİNLEŞTİR":
            self._sinir_ucakta = basarili
            self._sinir_guncellendi()
        elif ad == "SINIRI KAPAT" and basarili:
            self._sinir_ucakta = False
            self._sinir_guncellendi()
        self.statusBar().showMessage(f"{ad}: {aciklama}", 5000)

    def _bagli_mi(self) -> bool:
        if self.mav is None or not self.mav.anlik_veri().bagli:
            self.kayit.ekle("uyari", "Komut gönderilemedi: uçağa bağlı değilsiniz")
            return False
        return True


    def _arm(self, arm: bool):
        if not self._bagli_mi():
            return
        if arm and config.UCUS_ONCESI_ZORUNLU:
            self._kontrol_listesi(arm_icin=True)
            return
        if arm:
            cevap = QMessageBox.question(self, "ARM onayı",
                                         "Motorlar silahlanacak. Pervane çevresi güvenli mi?")
            if cevap != QMessageBox.StandardButton.Yes:
                return
        self.mav.arm_et(arm)


    def _kontrol_listesi(self, arm_icin: bool):
        bagli = self.mav is not None and self.mav.anlik_veri().bagli
        pencere = KontrolListesi(self._ucus_oncesi_durum, arm_mumkun=bagli, parent=self)
        if pencere.exec() and pencere.arm_istendi and self.mav is not None:
            self.kayit.ekle("bilgi", "Uçuş öncesi kontrol listesinden ARM istendi")
            self.mav.arm_et(True)
        elif arm_icin:
            self.kayit.ekle("uyari", "ARM iptal edildi (kontrol listesi kapatıldı)")

    def _ucus_oncesi_durum(self) -> list:
        """Kontrol listesinin otomatik maddeleri: [(ad, "iyi"|"orta"|"kotu", ayrıntı), ...]
        Saniyede bir çağrılır; her madde o anki duruma bakar."""
        v = self._telemetri_al()
        d = []
        d.append(("MAVLink bağlantısı", "iyi" if v.bagli else "kotu",
                  "uçaktan HEARTBEAT geliyor" if v.bagli else "uçağa bağlı değil"))
        gps_iyi = v.gps_fix >= 3 and v.uydu_sayisi >= config.UCUS_ONCESI_MIN_UYDU
        d.append(("GPS", "iyi" if gps_iyi else ("orta" if v.gps_fix >= 3 else "kotu"),
                  f"fix={v.gps_fix} (3 = 3D), {v.uydu_sayisi} uydu (en az {config.UCUS_ONCESI_MIN_UYDU})"))
        if v.batarya_yuzde < 0:
            d.append(("Batarya", "orta", f"yüzde ölçülmüyor; voltaj {v.batarya_voltaj:.1f} V — elle kontrol edin"))
        else:
            d.append(("Batarya", "iyi" if v.batarya_yuzde >= config.UCUS_ONCESI_MIN_BATARYA else "kotu",
                      f"%{v.batarya_yuzde} (en az %{config.UCUS_ONCESI_MIN_BATARYA}), {v.batarya_voltaj:.1f} V"))
        d.append(("Ev (kalkış) konumu", "iyi" if v.ev_var else "kotu",
                  "uçak bildirdi" if v.ev_var else "HOME_POSITION gelmedi (GPS kilidini bekleyin)"))
        d.append(("Bağlantı kalitesi", self._baglanti_seviye if v.bagli else "kotu",
                  f"paket kaybı %{v.paket_kaybi:.0f}" + (f", sinyal %{v.rssi}" if v.rssi >= 0 else "")))
        d.append(("Yarışma sunucusu", "iyi" if self._sunucu_bagli else "kotu",
                  "bağlı" if self._sunucu_bagli else "'Sunucuya Bağlan' ile bağlanın"))
        if self._sinir_ucakta:
            d.append(("Yarışma sınırı", "iyi", "uçakta yüklü ve aktif"))
        elif self._sinir:
            d.append(("Yarışma sınırı", "kotu", "çizildi ama uçağa YÜKLENMEDİ (Sınır sekmesi → 2)"))
        else:
            d.append(("Yarışma sınırı", "kotu", "çizilmedi (Sınır sekmesi → 1)"))
        sunucu_hss = sum(1 for b in self._hss if b.get("kaynak") == "sunucu")
        d.append(("HSS bölgeleri", "iyi" if sunucu_hss else "orta",
                  f"sunucudan {sunucu_hss} bölge" if sunucu_hss else "sunucudan çekilmedi (HSS / Rota sekmesi)"))
        if not self._rota:
            d.append(("Görev rotası", "orta", "uçaktan çekilmedi (HSS / Rota → 1)"))
        elif self._hss and rota_ihlal_ediyor_mu(self._rota, self._hss):
            d.append(("Görev rotası", "kotu", "rota bir HSS bölgesine giriyor"))
        elif rota_sinir_disinda_mi(self._rota, self._sinir):
            d.append(("Görev rotası", "kotu", "rota yarışma sınırının dışına çıkıyor"))
        else:
            d.append(("Görev rotası", "iyi", f"{len(self._rota) - 1} nokta, ihlal yok"))
        kalkis = self._kalkis_yolu_sorunu(v)
        if kalkis:
            d.append(("Kalkış yolu", "kotu", kalkis))
        d.append(("Kamera akışı", "iyi" if self.kamera.calisiyor else "orta",
                  "görüntü geliyor" if self.kamera.calisiyor else "'Kamerayı Başlat' (video kaydı için)"))
        d.append(("Telemetri kaydı", "iyi" if self.kaydedici.aktif else "orta",
                  "kaydediliyor" if self.kaydedici.aktif else "'Kayıt Başlat' önerilir (uçuş sonrası analiz)"))
        d.append(("Kilitlenme klasörü", "iyi" if os.path.isdir(config.KILITLENME_KLASORU) else "orta",
                  f"{config.KILITLENME_KLASORU}/ izleniyor"))
        return d

    def _mod(self, mod: str):
        if not self._bagli_mi():
            return
        if mod == "RTL":
            v = self.mav.anlik_veri()
            ev = (v.ev_enlem, v.ev_boylam) if v.ev_var else self.harita.ev
            if ev and v.konum_var:
                for sorun in yol_kontrol((v.enlem, v.boylam), ev, self._hss):
                    self.kayit.ekle("uyari", f"RTL uyarısı: eve dönüş yolu — {sorun}")
        self.mav.mod_degistir(mod)


    def _elle_mudahale_onayi(self, ne: str) -> bool:
        """Otonom uçuşta elle müdahale puanı etkileyebilir: kısa bir onay + log kaydı."""
        v = self.mav.anlik_veri()
        if v.mod in ("AUTO", "GUIDED", "RTL", "LOITER"):
            cevap = QMessageBox.question(self, "Elle müdahale",
                                         f"Uçak {v.mod} modunda (otonom).\n{ne} gönderilsin mi?\n\n"
                                         "Not: Yarışmada elle müdahale otonom puanını etkileyebilir.")
            if cevap != QMessageBox.StandardButton.Yes:
                return False
        self.kayit.ekle("uyari", f"Elle müdahale: {ne}")
        return True

    def _hiz_degistir(self, hiz: float):
        if self._bagli_mi() and self._elle_mudahale_onayi(f"hedef hava hızı {hiz:.0f} m/s"):
            self.mav.hiz_degistir(hiz)

    def _irtifa_degistir(self, irtifa: float):
        if self._bagli_mi() and self._elle_mudahale_onayi(f"hedef irtifa {irtifa:.0f} m"):
            self.mav.irtifa_degistir(irtifa)

    def _havada_mi(self, v: TelemetriVerisi) -> bool:
        """Düzgün kalkış: ARM, irtifa > 5 m ve hava/yer hızı uçuş hızında."""
        return v.arm and v.irtifa > 5.0 and max(v.hava_hizi, v.yer_hizi) > 8.0

    def _ucus_suresi_izle(self, v: TelemetriVerisi):
        """Uçuş süresi: uçak DÜZGÜN KALKTIĞI andan (ARM + 5 m + uçuş hızı, 2 sn boyunca) itibaren
        sayar; iniş (DISARM ya da 10 sn yerde) olunca durur. Sınırı yoktur: 15 dakikada durmaz,
        sadece müsabaka süresi dolunca bir kez bilgi verir."""
        simdi = time_monotonic()
        havada = self._havada_mi(v)
        if self._arm_basi is None:
            if havada:
                self._kalkis_aday = getattr(self, "_kalkis_aday", None) or simdi
                if simdi - self._kalkis_aday >= 2.0:
                    self._arm_basi = self._kalkis_aday
                    self._yerde_basi = None
                    self._sure_seviye = ""
                    self.kayit.ekle("basari", f"✈ Kalkış algılandı: uçuş süresi sayılıyor ({v.irtifa:.0f} m, "
                                              f"{max(v.hava_hizi, v.yer_hizi):.0f} m/s)")
            else:
                self._kalkis_aday = None
        else:
            yerde = not v.arm or (v.irtifa < 2.0 and v.yer_hizi < 3.0)
            if yerde:
                self._yerde_basi = getattr(self, "_yerde_basi", None) or simdi
            else:
                self._yerde_basi = None
            if yerde and (not v.arm or simdi - self._yerde_basi >= 10.0):
                gecen = (self._yerde_basi if v.arm else simdi) - self._arm_basi
                self._son_ucus_suresi = gecen
                self.kayit.ekle("bilgi", f"🛬 İniş: uçuş süresi {self._sure_metni(gecen)}")
                self._arm_basi = None
                self._kalkis_aday = None
                self._sure_seviye = ""
        if self._arm_basi is None:
            son = getattr(self, "_son_ucus_suresi", None)
            self.lbl_sure.setText(f"⏱ son uçuş {self._sure_metni(son)}" if son else "")
            self.telemetri.ufuk.arm_suresi_ayarla(None)
            self._uyarilar.pop("sure", None)
            return
        gecen = simdi - self._arm_basi
        metin = f"⏱ {self._sure_metni(gecen)}"
        self.lbl_sure.setText(metin)
        durum_ayarla(self.lbl_sure, "iyi")
        self.telemetri.ufuk.arm_suresi_ayarla(gecen, "")
        limit = config.UCUS_SURE_LIMITI_SN
        if gecen >= limit and self._sure_seviye != "bilgi":
            self._sure_seviye = "bilgi"
            self.kayit.ekle("bilgi", f"Müsabaka süresi ({int(limit // 60)} dk) doldu; uçuş süresi sayılmaya devam ediyor")
        self._uyarilar.pop("sure", None)

    @staticmethod
    def _sure_metni(sn) -> str:
        if sn is None:
            return "--:--"
        sn = int(max(0, sn))
        sa, kalan = divmod(sn, 3600)
        return f"{sa}:{kalan // 60:02d}:{kalan % 60:02d}" if sa else f"{kalan // 60:02d}:{kalan % 60:02d}"

    def ucus_suresi_sn(self):
        """Şu anki uçuşun süresi (sn) ya da havada değilse None."""
        return None if self._arm_basi is None else time_monotonic() - self._arm_basi

    def _yol_onayi(self, baslik: str, bas, hedef) -> bool:
        """Sürüm 2.1: GUIDED komutlarından ÖNCE yolu HSS ve sınıra göre kontrol et.
        Sorun varsa operatöre listeyi gösterip sor; varsayılan cevap HAYIR.
        (Tamamen engellemiyoruz: sahada operatörün bilerek karar vermesi gerekebilir.)"""
        sorunlar = yol_kontrol(bas, hedef, self._hss, self._sinir or None)
        if not sorunlar:
            return True
        liste = "\n".join(f"⚠  {s}" for s in sorunlar)
        cevap = QMessageBox.warning(
            self, baslik, f"Bu komutta sorun var:\n\n{liste}\n\nYine de gönderilsin mi?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if cevap != QMessageBox.StandardButton.Yes:
            self.kayit.ekle("uyari", f"{baslik}: komut gönderilmedi ({sorunlar[0]})")
            return False
        self.kayit.ekle("uyari", f"{baslik}: uyarılara rağmen operatör onayıyla gönderiliyor")
        return True

    def _buraya_git(self, enlem: float, boylam: float):
        if not self._bagli_mi():
            return
        v = self.mav.anlik_veri()
        if not self._yol_onayi("Konuma git", (v.enlem, v.boylam), (enlem, boylam)):
            return
        alt_sinir = float(config.UCUS_MIN_IRTIFA_M) + float(getattr(config, "IRTIFA_UYARI_PAYI_M", 10))
        ust_sinir = float(config.UCUS_MAX_IRTIFA_M) - float(getattr(config, "IRTIFA_UYARI_PAYI_M", 10))
        irtifa = min(max(v.irtifa, alt_sinir), ust_sinir) if v.arm and v.irtifa > 5 else float(config.ROTA_VARSAYILAN_IRTIFA_M)
        self.mav.konuma_git(enlem, boylam, round(irtifa), ad="KONUMA GİT")


    def _kamikaze_baslat(self, yaklasma_irtifasi: int):
        """⚠️ Bu sade sürümde arayüz uçağı QR hedefine YÖNLENDİRİR. Gerçek sistemde
        dalış (45°), QR okuma ve çıkış Jetson'daki görev yazılımının işi."""
        v = self._telemetri_al()
        hedef = self.komut.kamikaze_hedefi()
        kontroller = [
            ("1. Uçakla MAVLink bağlantısı var", v.bagli),
            ("2. Motorlar ARM durumda", v.arm),
            (f"3. İrtifa ≥ {config.KAMIKAZE_MIN_IRTIFA_M} m (şu an {v.irtifa:.0f} m)",
             v.irtifa >= config.KAMIKAZE_MIN_IRTIFA_M),
            ("4. QR koordinatı girildi" + (f" ({hedef[2]})" if hedef else ""), hedef is not None),
        ]
        rapor = "\n".join(f"{'✔' if gecti else '✘'}  {ad}" for ad, gecti in kontroller)

        if not all(gecti for _, gecti in kontroller):
            self.kayit.ekle("hata", "Kamikaze başlatılamadı: güvenlik kontrolleri geçilemedi")
            QMessageBox.warning(self, "Kamikaze başlatılamadı", rapor)
            return

        enlem, boylam, kaynak = hedef
        uyari = "\n\n⚠ Koordinat ELLE girildi; sunucudakiyle aynı olduğundan emin misiniz?" \
            if kaynak == "elle" else ""
        yol_sorunlari = yol_kontrol((v.enlem, v.boylam), (enlem, boylam), self._hss, self._sinir or None)
        yol_sorunlari += [f"QR hedefi {s}" for s in self._qr_sorunlari(enlem, boylam)]
        if yol_sorunlari:
            uyari += "\n\n⚠ YAKLAŞMA YOLU:\n" + "\n".join(f"   • {s}" for s in yol_sorunlari)
            self.kayit.ekle("uyari", f"Kamikaze yaklaşma yolu: {yol_sorunlari[0]}")
        ici = [sorun for sorun in self._qr_sorunlari(enlem, boylam) if "İÇİNDE" in sorun or "DIŞINDA" in sorun]
        if ici:
            self.kayit.ekle("hata", f"Kamikaze başlatılmadı: QR hedefi {ici[0]}")
            QMessageBox.warning(self, "Kamikaze başlatılamadı",
                                "QR hedefi " + "\n".join(ici) + "\n\nDalış ceza getirir. Koordinatı ve bölgeleri kontrol edin.")
            return
        cevap = QMessageBox.question(
            self, "Kamikaze onayı",
            f"{rapor}\n\nQR hedefine ({enlem:.6f}, {boylam:.6f}) {yaklasma_irtifasi} m "
            f"irtifada yaklaşma başlatılsın mı?{uyari}")
        if cevap != QMessageBox.StandardButton.Yes:
            return
        self.harita.qr_ayarla(enlem, boylam)
        cikis = max(config.KAMIKAZE_CIKIS_IRTIFA_M, config.UCUS_MIN_IRTIFA_M + 10)
        eylemler = self.kamikaze.baslat(v, enlem, boylam, yaklasma_irtifasi, cikis,
                                        time.monotonic(), self._hss, self._sinir or None, config.HSS_GUVENLIK_PAYI_M,
                                        config.KAMIKAZE_MIN_DALIS_IRTIFA_M)
        self._eylemleri_uygula(eylemler, "KAMİKAZE")
        if not self.kamikaze.aktif:
            QMessageBox.warning(self, "Kamikaze başlatılamadı",
                                "\n".join(e[2] for e in eylemler if e[0] == "log") +
                                "\n\nUçağa yeni bir komut gönderilmedi; uçak önceki hedefine devam ediyor.")

    def _kamikaze_iptal(self):
        """Tek tuşla ACİL KURTARMA ("Force End Task" / pull up).

        Eskiden uçağın TAM ALTINDAKİ noktaya 100 m'de GUIDED gönderiyordu: uçak o noktanın
        üstünden geçip sert (60°+) yatışla geri dönüyordu; 100 m'nin üstündeyse ALÇALIYORDU;
        yerdeyken de gönderiliyordu. Şimdi: burnun önündeki noktaya, alçaktaysa güvenli
        irtifaya tırmanarak (yüksekteyse irtifasını koruyarak) gider; uçak reddederse
        LOITER + irtifa komutu (mavlink_worker)."""
        if not self._bagli_mi():
            return
        v = self.mav.anlik_veri()
        for e in self.kamikaze.iptal("iptal edildi (ACİL KURTARMA)"):
            self.kayit.ekle(e[1], e[2])
        if not v.arm or v.irtifa < 5:
            self.kayit.ekle("uyari", "ACİL KURTARMA: uçak havada değil (ARM yok ya da irtifa < 5 m), komut gönderilmedi")
            return
        tavan = float(config.UCUS_MAX_IRTIFA_M) - float(getattr(config, "IRTIFA_UYARI_PAYI_M", 10))
        irtifa = min(max(float(v.irtifa), float(config.GUVENLI_IRTIFA_M)), tavan)
        self.mav.acil_kurtar(irtifa, float(config.ACIL_KURTARMA_ILERI_M))
        self.kayit.ekle("hata", f"⚠ ACİL KURTARMA: burnun {config.ACIL_KURTARMA_ILERI_M:.0f} m önüne, "
                                f"{irtifa:.0f} m irtifaya GUIDED gönderildi")

    def _kalkis(self, irtifa: float):
        """✈ KALKIŞ: koşulları denetle, onay al, uçağa TKOFF_ALT + TAKEOFF + ARM gönder."""
        if not self._bagli_mi():
            return
        v = self.mav.anlik_veri()
        if v.arm and v.irtifa > 5:
            self.kayit.ekle("uyari", "Uçak zaten havada")
            return
        sorunlar = []
        if v.gps_fix < 3:
            sorunlar.append(f"GPS 3D fix yok (fix={v.gps_fix})")
        if not v.ev_var:
            sorunlar.append("ev (kalkış) konumu gelmedi")
        if v.hazir == 0 or v.prearm_mesajlari:
            sorunlar.append("arm öncesi engel: " + (v.prearm_mesajlari[0] if v.prearm_mesajlari else "uçak hazır değil"))
        if 0 <= v.batarya_yuzde < config.UCUS_ONCESI_MIN_BATARYA:
            sorunlar.append(f"batarya %{v.batarya_yuzde}")
        kalkis_yolu = self._kalkis_yolu_sorunu(v)
        if kalkis_yolu:
            sorunlar.append(f"kalkış yolu: {kalkis_yolu}")
        metin = (f"Uçak TAKEOFF moduna alınıp ARM edilecek ve hemen kalkacak:\n"
                 f"burnunun baktığı yönde ({v.yonelme:.0f}°) {irtifa:.0f} m'ye tırmanıp orada daire çizecek.\n\n"
                 "Pist / kalkış yönü boş ve güvenli mi?")
        if sorunlar:
            metin += "\n\n⚠ " + "\n⚠ ".join(sorunlar)
        cevap = QMessageBox.question(self, "Kalkış onayı", metin,
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                     QMessageBox.StandardButton.No)
        if cevap != QMessageBox.StandardButton.Yes:
            return
        self.mav.kalkis_yap(irtifa)

    def _autoland(self):
        if not self._bagli_mi():
            return
        v = self.mav.anlik_veri()
        if not v.arm:
            self.kayit.ekle("uyari", "AUTOLAND: uçak ARM değil")
            return
        modlar = set(v.modlar)
        nasil = ("AUTOLAND modu: kalkışta kaydettiği pist yönünde, kalkış noktasının gerisinde alçalıp "
                 "kalkış noktasına iner" if "AUTOLAND" in modlar or not modlar else
                 "uçakta AUTOLAND modu yok: görevdeki iniş dizisine (DO_LAND_START) geçilecek")
        uzak = f"\nKalkış noktasına uzaklık: {v.eve_uzaklik_m:.0f} m" if v.eve_uzaklik_m >= 0 else ""
        if QMessageBox.question(self, "AUTOLAND", f"Uçak inişe geçecek ({nasil}).{uzak}\n\nDevam edilsin mi?") \
                == QMessageBox.StandardButton.Yes:
            self.mav.otomatik_inis()


    def _rota_cek(self):
        if self._bagli_mi():
            self.mav.rota_indir()

    def _rota_geldi(self, ogeler: list):
        """Uçaktan rota indirildi: haritada 'uçaktaki rota' olarak göster."""
        self._rota = ogeler
        self.harita.rota_ayarla(ogeler)
        self._rota_durumunu_yaz()

    def _rota_durumunu_yaz(self):
        if not self._rota:
            self.komut.rota_bilgisi("Rota yok", "orta")
            return
        nokta = sum(1 for o in self._rota[1:] if not (o["enlem"] == 0 and o["boylam"] == 0))
        if self._hss and rota_ihlal_ediyor_mu(self._rota, self._hss):
            self.komut.rota_bilgisi(f"⚠ {nokta} noktalık rota HSS bölgelerine giriyor. "
                                    f"'Kaçış Rotası Hesapla' ile düzeltin.", "kotu")
        elif rota_sinir_disinda_mi(self._rota, self._sinir):
            self.komut.rota_bilgisi(f"⚠ {nokta} noktalık rota YARIŞMA SINIRININ DIŞINA çıkıyor. "
                                    f"'Kaçış Rotası Hesapla' ile düzeltin.", "kotu")
        else:
            self.komut.rota_bilgisi(f"✔ Uçaktaki rota: {nokta} nokta, HSS ihlali yok", "iyi")


    @staticmethod
    def _ayni_rota(a: list, b: list) -> bool:
        """İki rota aynı mı? (Uçak koordinatı 1e-7 hassasiyetle saklar; küçük farka tolerans.)"""
        na = [o for o in a[1:] if not (o["enlem"] == 0 and o["boylam"] == 0)]
        nb = [o for o in b[1:] if not (o["enlem"] == 0 and o["boylam"] == 0)]
        if len(na) != len(nb):
            return False
        return all(abs(x["enlem"] - y["enlem"]) < 3e-6 and abs(x["boylam"] - y["boylam"]) < 3e-6
                   for x, y in zip(na, nb))

    def _temel_rota_yukle_ayarlardan(self):
        try:
            self._temel_rota = json.loads(str(self._ayarlar.value("rota/temel", "") or "null"))
            self._yuklenen_kacis = json.loads(str(self._ayarlar.value("rota/yuklenen_kacis", "") or "null"))
        except (TypeError, ValueError):
            self._temel_rota = self._yuklenen_kacis = None

    def _temel_rota_kaydet(self):
        self._ayarlar.setValue("rota/temel", json.dumps(self._temel_rota))
        self._ayarlar.setValue("rota/yuklenen_kacis", json.dumps(self._yuklenen_kacis))

    def _hesap_icin_temel_rota(self) -> list:
        """Kaçış hangi rotadan hesaplanmalı? Uçaktaki rota bizim yüklediğimiz kaçış rotasıysa
        onun ORİJİNALİ; değilse (Mission Planner'dan yeni rota yüklenmiş) uçaktaki rota."""
        if (self._temel_rota and self._yuklenen_kacis
                and self._ayni_rota(self._rota, self._yuklenen_kacis)):
            return self._temel_rota
        return self._rota

    def _kacis_hesapla(self):
        if not self._rota:
            self.kayit.ekle("uyari", "Önce 'Rotayı Uçaktan Çek' ile rotayı indirin")
            return
        if not self._hss:
            self.kayit.ekle("uyari", "HSS bölgesi yok: sunucudan çekin ya da elle ekleyin")
            return
        temel = self._hesap_icin_temel_rota()
        temelden = temel is not self._rota
        if temelden:
            self.kayit.ekle("bilgi", "Uçaktaki rota daha önce yüklenen kaçış rotası: hesap ORİJİNAL rotadan "
                                     "yapılıyor (eski dolanmalar birikmesin)")
        yeni, rapor = kacis_rotasi_hesapla(temel, self._hss, config.HSS_GUVENLIK_PAYI_M,
                                           config.HSS_YAY_ADIMI_DERECE, self._sinir or None)
        for uyari in rapor["uyarilar"]:
            self.kayit.ekle("uyari", f"Kaçış rotası: {uyari}")
        if rapor["cozulemedi"]:
            self.kayit.ekle("hata", "✘ Kaçış rotası güvenli değil (son kontrol başarısız); öneri sunulmadı. "
                                    "HSS'leri/rotayı kontrol edin.")
            self.komut.rota_bilgisi("✘ Kaçış rotası hesaplanamadı. HSS'leri/sınırı kontrol edin ya da "
                                    "rotayı Mission Planner'da sadeleştirin.", "kotu")
            self._oneri = []
            self.harita.oneri_rota_ayarla([])
            return
        if rapor["eklenen"] == 0 and rapor["tasinan"] == 0 and not rapor.get("cikarilan"):
            if rota_ihlal_ediyor_mu(temel, self._hss):
                self.kayit.ekle("hata", "Kaçış rotası hesaplanamadı (yukarıdaki uyarılara bakın)")
                self._oneri = []
                self.harita.oneri_rota_ayarla([])
                return
            if temelden and not self._ayni_rota(temel, self._rota):
                self._oneri = [dict(o) for o in temel]
                self._oneri_temel = temel
                self.harita.oneri_rota_ayarla(self._oneri)
                self.kayit.ekle("basari", "Orijinal rota artık hiçbir HSS'ye girmiyor: eski kaçış noktalarına gerek "
                                          "yok. Orijinal rota öneri olarak hazır (haritada kesikli yeşil)")
                self.komut.rota_bilgisi("Öneri: ORİJİNAL rotaya dön. Uygunsa uçağa yükleyin.", "orta")
                return
            self.kayit.ekle("bilgi", "Kaçış rotası: rota hiçbir bölgeye girmiyor, değişiklik yok")
            self._oneri = []
            self.harita.oneri_rota_ayarla([])
            return
        if any("atlandı" in u for u in rapor["uyarilar"]):
            self.kayit.ekle("uyari", "Bazı rota noktalarına sınırın içinden ulaşılamadığı için atlandı; "
                                     "haritadaki öneriyi yüklemeden önce kontrol edin")
        self._oneri = yeni
        self._oneri_temel = temel
        self.harita.oneri_rota_ayarla(yeni)
        self.kayit.ekle("basari", f"Kaçış rotası hesaplandı: {rapor['dolasilan']} bölge dolaşıldı, "
                                  f"{rapor['eklenen']} ara nokta eklendi, {rapor['tasinan']} nokta taşındı, "
                                  f"{rapor.get('cikarilan', 0)} nokta çıkarıldı (haritada kesikli yeşil)")
        self.komut.rota_bilgisi(f"Öneri hazır: +{rapor['eklenen']} nokta, {rapor['tasinan']} taşınan. "
                                f"Uygunsa uçağa yükleyin.", "orta")

    def _rota_yukle(self):
        if not self._oneri:
            self.kayit.ekle("uyari", "Yüklenecek kaçış rotası yok: önce 'Kaçış Rotası Hesapla'")
            return
        if not self._bagli_mi():
            return
        cevap = QMessageBox.question(
            self, "Rota yükleme onayı",
            f"Uçaktaki rota, {len(self._oneri)} öğelik kaçış rotasıyla DEĞİŞTİRİLECEK.\n"
            f"Uçak AUTO moddaysa yeni rotayı hemen izlemeye başlar. Devam edilsin mi?")
        if cevap == QMessageBox.StandardButton.Yes:
            self._yukleniyor_temel = self._oneri_temel
            self.mav.rota_yukle(self._oneri)

    def _rota_yukleme_sonucu(self, basarili: bool, aciklama: str, liste):
        """2026 ilkesi: yeni rota haritada 'aktif' olarak SADECE uçak kabul edince görünür."""
        if basarili:
            self._rota = list(liste)
            self._oneri = []
            if self._yukleniyor_temel is not None:
                self._temel_rota = [dict(o) for o in self._yukleniyor_temel]
                self._yuklenen_kacis = [dict(o) for o in liste]
                self._temel_rota_kaydet()
                self._yukleniyor_temel = None
            self.harita.rota_ayarla(self._rota)
            self.harita.oneri_rota_ayarla([])
            self.kayit.ekle("basari", f"✔ Rota yüklendi: {aciklama}")
            self._rota_durumunu_yaz()
        else:
            self._yukleniyor_temel = None
            self.kayit.ekle("hata", f"✘ Rota yüklenemedi: {aciklama} (öneri haritada duruyor)")


    def _hss_cek(self):
        if self._sunucu_hazir_mi():
            self.sunucu.hss_iste()

    def _hss_geldi(self, bolgeler: list):
        """Sunucudan gelen bölgeler, eski SUNUCU bölgelerinin yerini alır; elle
        eklenenler korunur."""
        elle = [b for b in self._hss if b.get("kaynak") == "elle"]
        self._hss = elle + [dict(b, kaynak="sunucu") for b in bolgeler]
        self.kayit.ekle("basari", f"{len(bolgeler)} HSS bölgesi sunucudan alındı")
        self._hss_guncellendi()

    def _hss_yonet(self, onerilen):
        if onerilen is None:
            onerilen = (self.harita.merkez_enlem, self.harita.merkez_boylam)
        pencere = HssPenceresi(self._hss, onerilen, self)
        if pencere.exec():
            self._hss = pencere.bolgeler
            self._hss_guncellendi()
            if pencere.cizim_istendi:
                self.harita.cizim_modu_ayarla(True)
                self.kayit.ekle("bilgi", "HSS çizim modu: haritada merkeze bas, sürükle, bırak (Esc ile çık)")

    def _hss_cizildi(self, enlem: float, boylam: float, yaricap: float):
        """Haritada tıkla-sürükle ile yeni bölge çizildi."""
        self._hss.append({"enlem": enlem, "boylam": boylam, "yaricap": yaricap, "kaynak": "elle"})
        self.kayit.ekle("basari", f"HSS bölgesi eklendi: {enlem:.6f}, {boylam:.6f}  R={yaricap:.0f} m")
        self._hss_guncellendi()

    def _hss_sil(self, sira: int):
        if 0 <= sira < len(self._hss):
            b = self._hss.pop(sira)
            self.kayit.ekle("uyari", f"HSS bölgesi silindi ({b.get('kaynak', 'elle')}, R={b['yaricap']:.0f} m)")
            self._hss_guncellendi()

    def _hss_guncellendi(self):
        self._hss_icinde = set()
        if len(self._sinir) >= 3:
            for i, b in enumerate(self._hss):
                iceride, kenar = sinir_durumu(b["enlem"], b["boylam"], self._sinir)
                if not iceride or kenar < b["yaricap"]:
                    self.kayit.ekle("uyari", f"HSS-{i + 1} ({b.get('kaynak', 'elle')}) yarışma sınırının "
                                             f"{'DIŞINDA' if not iceride else 'kenarına taşıyor'}; sınırı ve "
                                             f"bölgeyi kontrol edin")
        self.harita.hss_ayarla(self._hss)
        hedef = self.komut.kamikaze_hedefi()
        if hedef:
            for sorun in self._qr_sorunlari(hedef[0], hedef[1]):
                self.kayit.ekle("uyari", f"QR hedefi: {sorun}")
        sunucu = sum(1 for b in self._hss if b.get("kaynak") == "sunucu")
        self.komut.hss_goster(sunucu, len(self._hss) - sunucu)
        if self._oneri:
            self._oneri = []
            self.harita.oneri_rota_ayarla([])
            self.kayit.ekle("bilgi", "HSS bölgeleri değişti; kaçış rotasını yeniden hesaplayın")
        self._rota_durumunu_yaz()


    def _sinir_cizildi(self, koseler: list):
        self._sinir = koseler
        self._sinir_ucakta = False
        self._sinir_ucaktan_alindi = False
        self._sinir_durum = ""
        self._ayarlar.setValue("sinir/koseler", [list(k) for k in koseler])
        self._ayarlar.sync()
        alan = cokgen_alani_m2(koseler) / 1e6
        self.kayit.ekle("basari", f"Yarışma sınırı çizildi: 4 köşe, {alan:.2f} km². "
                                  f"Uçağın da uyması için 'Sınırı Uçağa Yükle'ye basın.")
        self._sinir_guncellendi()

    def _sinir_sil(self):
        if not self._sinir:
            return
        if self._sinir_ucakta and self._bagli_mi():
            self.mav.cit_yukle([])
        self._sinir = []
        self._sinir_ucaktan_alindi = False
        self._sinir_durum = ""
        self._ayarlar.setValue("sinir/koseler", [])
        self._ayarlar.sync()
        self._uyarilar.pop("sinir", None)
        self._bant_guncelle()
        self.kayit.ekle("uyari", "Yarışma sınırı silindi")
        self._sinir_guncellendi()

    def _sinir_yukle(self):
        if len(self._sinir) < 3:
            self.kayit.ekle("uyari", "Önce 'Sınırı Haritada Çiz' ile sınırı çizin")
            return
        if not self._bagli_mi():
            return
        v = self.mav.anlik_veri()
        if v.ev_var and not sinir_durumu(v.ev_enlem, v.ev_boylam, self._sinir)[0]:
            self.kayit.ekle("hata", "Ev (kalkış) noktası sınırın DIŞINDA. Sınırı yeniden çizin.")
            return
        self.mav.cit_yukle(self._sinir)

    def _sinir_cek(self):
        """(S2.3) 'Sınırı Uçaktan Çek': uçakta kayıtlı sınırı indir."""
        if self._bagli_mi():
            self.mav.cit_indir()

    def _cit_geldi(self, koseler: list):
        """(S2.3) Uçaktaki sınır indirildi. Mission Planner ya da QGroundControl'de çizilip
        yüklenmiş olabilir. Arayüzdeki sınırın yerine geçer ve kaydedilir (deneme sunucusu da okur).

        Çitin uçakta AÇIK olup olmadığını bu indirme söylemez: çiti diğer program açmamış
        olabilir. O yüzden aktif (düz çizgi) göstermiyoruz; 'Sınırı Uçağa Yükle' aynı sınırı
        yeniden yükleyip çiti açar ve uçak onaylayınca sınır düz çizgiye döner."""
        self._sinir = [tuple(k) for k in koseler]
        self._sinir_ucakta = False
        self._sinir_ucaktan_alindi = True
        self._sinir_durum = ""
        self._ayarlar.setValue("sinir/koseler", [list(k) for k in self._sinir])
        self._ayarlar.sync()
        alan = cokgen_alani_m2(self._sinir) / 1e6
        self.kayit.ekle("basari", f"Yarışma sınırı uçaktan alındı: {len(self._sinir)} köşe, {alan:.2f} km²")
        self._sinir_guncellendi()

    def _cit_yukleme_sonucu(self, basarili: bool, aciklama: str):
        self.kayit.ekle("basari" if basarili else "hata", f"{'✔' if basarili else '✘'} Sınır: {aciklama}")
        if not basarili:
            self._sinir_ucakta = False
            self._sinir_guncellendi()

    def _sinir_guncellendi(self):
        self.harita.sinir_ayarla(self._sinir, self._sinir_ucakta)
        if not self._sinir:
            self.komut.sinir_bilgisi("Sınır yok", "orta")
        elif self._sinir_ucakta:
            self.komut.sinir_bilgisi("✔ Sınır uçakta yüklü ve AKTİF (uçak dışarı çıkarsa kendisi RTL yapar)", "iyi")
        elif self._sinir_ucaktan_alindi:
            self.komut.sinir_bilgisi("Sınır uçaktan alındı. Çitin açık olduğundan emin olmak için "
                                     "'Sınırı Uçağa Yükle'ye bas.", "orta")
        else:
            alan = cokgen_alani_m2(self._sinir) / 1e6
            self.komut.sinir_bilgisi(f"⚠ Sınır sadece arayüzde ({alan:.2f} km²). "
                                     f"Uçağa yüklenmedi.", "orta")
        self._rota_durumunu_yaz()

    def _sinir_izle(self, v: TelemetriVerisi):
        """Saniyede 10 kez: uçak sınırın neresinde? İkinci (yedek) koruma katmanı."""
        if len(self._sinir) < 3:
            return
        iceride, uzaklik = sinir_durumu(v.enlem, v.boylam, self._sinir)
        if not iceride:
            durum = "disarida"
        elif uzaklik < config.SINIR_UYARI_MESAFESI_M:
            durum = "yakin"
        else:
            durum = "iceride"

        if durum == "disarida":
            self._uyarilar["sinir"] = (f"⚠ SINIR İHLALİ — uçak yarışma alanının {uzaklik:.0f} m DIŞINDA", "kotu")
        elif durum == "yakin":
            self._uyarilar["sinir"] = (f"Sınıra yaklaşılıyor: {uzaklik:.0f} m", "orta")
        else:
            self._uyarilar.pop("sinir", None)

        if durum == self._sinir_durum:
            return
        onceki, self._sinir_durum = self._sinir_durum, durum
        if durum == "disarida":
            self.kayit.ekle("hata", "⚠ SINIR İHLALİ: uçak yarışma sınırının dışına çıktı!")
            QApplication.beep()
            havada = v.arm and v.irtifa > 5
            if self.komut.chk_sinir_rtl.isChecked() and havada and v.mod != "RTL":
                self.kayit.ekle("uyari", "Yedek koruma: YKİ RTL komutu gönderiyor")
                self._mod("RTL")
        elif durum == "yakin" and onceki == "iceride":
            self.kayit.ekle("uyari", f"Uçak sınıra {config.SINIR_UYARI_MESAFESI_M} m'den fazla yaklaştı")
        elif durum == "iceride" and onceki == "disarida":
            self.kayit.ekle("basari", "Uçak yarışma alanına geri döndü")

    def _hss_izle(self, v: TelemetriVerisi):
        """Uçak bir HSS'nin içinde mi / kenarına yakın mı? (rota düzgün olsa bile
        dönüşte savrulup girebilir). Girişte bir kez log + bip."""
        icinde, yakin = set(), None
        for i, b in enumerate(self._hss):
            d = mesafe_m(v.enlem, v.boylam, b["enlem"], b["boylam"])
            if d < b["yaricap"]:
                icinde.add(i)
            elif d < b["yaricap"] + config.HSS_GUVENLIK_PAYI_M and yakin is None:
                yakin = (i, d - b["yaricap"])
        for i in icinde - self._hss_icinde:
            self.kayit.ekle("hata", f"⚠ HSS İHLALİ: uçak HSS-{i + 1} bölgesinin içine girdi!")
            QApplication.beep()
        for i in self._hss_icinde - icinde:
            self.kayit.ekle("basari", f"Uçak HSS-{i + 1} bölgesinden çıktı")
        self._hss_icinde = icinde
        if icinde:
            self._uyarilar["hss"] = (f"⚠ HSS İHLALİ — uçak {len(icinde)} bölgenin İÇİNDE", "kotu")
        elif yakin:
            self._uyarilar["hss"] = (f"HSS-{yakin[0] + 1} bölgesine {yakin[1]:.0f} m", "orta")
        else:
            self._uyarilar.pop("hss", None)

    def _kalkan_calistir(self, v: TelemetriVerisi):
        """Saniyede bir: HSS kalkanı ne diyor? Eylemleri uygula (core/hss_kalkani.py)."""
        if not self.komut.chk_hss_kalkani.isChecked():
            if self.kalkan.kaciyor:
                self.kalkan.sifirla()
                self.kayit.ekle("uyari", "HSS kalkanı kapatıldı")
            return
        ev = (v.ev_enlem, v.ev_boylam) if v.ev_var else self.harita.ev
        rota_temiz = bool(self._rota) and not rota_ihlal_ediyor_mu(self._rota, self._hss)
        kamikaze = self.kamikaze.aktif and not self.kamikaze.duraklatildi
        simdi = time.monotonic()
        eylemler = self.kalkan.adim(v, simdi, self._hss, self._sinir or None, ev, rota_temiz,
                                    daire_kontrolu=not kamikaze,
                                    yol_siniri_m=(v.nokta_mesafe + 10) if kamikaze else None,
                                    devam=self._rotaya_donus_noktasi(v))
        if kamikaze and any(e[0] == "git" for e in eylemler):
            for e in self.kamikaze.duraklat("HSS kalkanı devreye girdi, uçak güvenli noktaya gidiyor"):
                self.kayit.ekle(e[1], e[2])
        self._eylemleri_uygula(eylemler, "HSS KALKANI")
        if self.kamikaze.aktif and self.kamikaze.duraklatildi and not self.kalkan.kaciyor:
            self._eylemleri_uygula(self.kamikaze.devam(v, simdi), "KAMİKAZE")

    def _kalkis_yolu_sorunu(self, v: TelemetriVerisi) -> str:
        """Uçak yerdeyken: rotanın KALKIŞ öğesindeki düz tırmanış bir HSS'den geçiyor mu?
        Sorun varsa kısa açıklama, yoksa boş metin."""
        if not (self._rota and self._hss and v.konum_var) or v.irtifa > 5:
            return ""
        kalkis = next((o for o in self._rota[1:] if o.get("komut") == 22), None)
        if kalkis is None:
            return ""
        sonuc = kalkis_yolu_kontrol((v.enlem, v.boylam), v.yonelme, float(kalkis.get("irtifa") or 0), self._hss)
        if not sonuc:
            return ""
        metin = (f"uçak kalkışta {v.yonelme:.0f}° yönünde {kalkis.get('irtifa', 0):.0f} m'ye kadar düz tırmanır "
                 f"(~{sonuc['uzunluk']:.0f} m) ve {sonuc['mesafe']:.0f} m sonra HSS-{sonuc['bolge']}'e girer. ")
        if sonuc["onerilen"]:
            metin += f"Kalkış irtifasını {sonuc['onerilen']:.0f} m'ye düşürün."
        else:
            metin += "Bu yönde kalkış uygun değil: HSS kalkışın hemen önünde."
        return metin

    def _rotaya_donus_noktasi(self, v: TelemetriVerisi):
        """AUTO'ya dönülünce uçağın gideceği rota noktası: (enlem, boylam, atlanacak sıra ya da None).
        Uçak rotanın KALKIŞ öğesindeyse bir sonraki noktaya atlanır: yoksa AUTO kalkışı baştan
        yapar (pist yönünde düz tırmanır) ve uçak yine aynı HSS'ye yönelir."""
        rota = self._rota or []
        sira = v.gorev_sira
        if not rota or sira < 1 or sira >= len(rota):
            return None
        atla = None
        if rota[sira].get("komut") == 22:
            sira += 1
            atla = sira
        for i in range(sira, len(rota)):
            o = rota[i]
            if o.get("komut") in NAV_KOMUTLARI and not (o.get("enlem") == 0 and o.get("boylam") == 0):
                if atla is not None:
                    atla = i
                return (o["enlem"], o["boylam"], atla)
        return None

    def _eylemleri_uygula(self, eylemler: list, ad: str):
        """HSS kalkanı ve kamikaze sırasının döndürdüğü eylemleri uygula."""
        for eylem in eylemler:
            if eylem[0] == "git":
                sessiz = len(eylem) > 4 and eylem[4]
                self.mav.konuma_git(eylem[1], eylem[2], eylem[3], ad=("~" + ad) if sessiz else ad)
                if ad == "HSS KALKANI":
                    QApplication.beep()
            elif eylem[0] == "mod":
                self.mav.mod_degistir(eylem[1])
            elif eylem[0] == "atla":
                self.mav.gorev_noktasina_atla(eylem[1])
            elif eylem[0] == "log":
                self.kayit.ekle(eylem[1], eylem[2])
            elif eylem[0] == "rota_duzelt" and self._rota:
                self._kacis_hesapla()
        if self.kalkan.kaciyor:
            self._uyarilar["kalkan"] = ("⛨ HSS KALKANI: uçak güvenli noktaya yönlendiriliyor", "orta")
        else:
            self._uyarilar.pop("kalkan", None)

    def _rtl_izle(self, v: TelemetriVerisi):
        """Uçak RTL'deyken eve giden düz yol bir HSS'den geçiyor mu?"""
        ev = (v.ev_enlem, v.ev_boylam) if v.ev_var else self.harita.ev
        sorunlar = yol_kontrol((v.enlem, v.boylam), ev, self._hss) if (v.mod == "RTL" and ev) else []
        if sorunlar:
            self._uyarilar["rtl"] = ("⚠ RTL yolu bir HSS'den geçiyor — 'Buraya git' ile dolaştırın", "kotu")
            if not self._rtl_uyarildi:
                self.kayit.ekle("hata", f"⚠ RTL: {sorunlar[0]}")
                self._rtl_uyarildi = True
        else:
            self._uyarilar.pop("rtl", None)
            self._rtl_uyarildi = False

    def _rakipler_geldi(self, rakipler: list):
        self._rakipler = rakipler

    def _rakip_izle(self, v: TelemetriVerisi):
        """Çarpışma riski: yatayda VE dikeyde çok yakın rakip var mı?
        (Rakipler bizim için engel değil hedef; ama çok yaklaşmak tehlikeli.)"""
        en_yakin = None
        yakinlar = set()
        for rk in self._rakipler:
            try:
                yatay = mesafe_m(v.enlem, v.boylam, rk["iha_enlem"], rk["iha_boylam"])
                dikey = abs(v.irtifa - float(rk.get("iha_irtifa", v.irtifa)))
            except (KeyError, TypeError, ValueError):
                continue
            if yatay < config.RAKIP_YATAY_UYARI_M and dikey < config.RAKIP_DIKEY_UYARI_M:
                no = rk.get("takim_numarasi", "?")
                yakinlar.add(no)
                if en_yakin is None or yatay < en_yakin[1]:
                    en_yakin = (no, yatay, dikey)
        for no in yakinlar - self._yakin_rakipler:
            self.kayit.ekle("hata", f"⚠ ÇARPIŞMA RİSKİ: Takım {no} çok yakın")
            QApplication.beep()
        self._yakin_rakipler = yakinlar
        self._tehdit_izle(v)
        if en_yakin:
            self._uyarilar["rakip"] = (f"⚠ ÇARPIŞMA RİSKİ — Takım {en_yakin[0]}: "
                                       f"{en_yakin[1]:.0f} m yatay, {en_yakin[2]:.0f} m dikey", "kotu")
        else:
            self._uyarilar.pop("rakip", None)

    def _tehdit_izle(self, v: TelemetriVerisi):
        """KİLİTLENME TEHDİDİ: biz bir rakibin kamera konisinde miyiz? (2026: kilitlenmekten kaç!)
        Ayrıca FIRSAT: rakip bizim konimizde mi? Haritada kırmızı koni / yeşil halka."""
        tehditler, firsatlar, en_yakin = set(), set(), None
        for rk in self._rakipler:
            try:
                rakip = (rk["iha_enlem"], rk["iha_boylam"])
                dikey = abs(v.irtifa - float(rk.get("iha_irtifa", v.irtifa)))
                rakip_yon = float(rk.get("iha_yonelme", 0))
            except (KeyError, TypeError, ValueError):
                continue
            if dikey > config.RAKIP_TEHDIT_DIKEY_M:
                continue
            no = rk.get("takim_numarasi", "?")
            ici, mesafe, _ = gorus_konisinde(rakip, rakip_yon, (v.enlem, v.boylam),
                                             config.RAKIP_KAMERA_YARI_ACI, config.RAKIP_TEHDIT_MESAFE_M)
            if ici:
                tehditler.add(no)
                if en_yakin is None or mesafe < en_yakin[1]:
                    en_yakin = (no, mesafe)
            if gorus_konisinde((v.enlem, v.boylam), v.yonelme, rakip,
                               config.RAKIP_KAMERA_YARI_ACI, config.RAKIP_TEHDIT_MESAFE_M)[0]:
                firsatlar.add(no)
        for no in tehditler - self._tehditler:
            self.kayit.ekle("uyari", f"⚠ Takım {no} arkamızda: bize kilitlenebilir, manevra yapın")
        self._tehditler = tehditler
        self.harita.rakip_durumu_ayarla(tehditler, firsatlar)
        if en_yakin:
            self._uyarilar["tehdit"] = (f"⚠ ARKAMIZDA RAKİP — Takım {en_yakin[0]}, {en_yakin[1]:.0f} m: "
                                        f"kilitlenme riski", "orta")
        else:
            self._uyarilar.pop("tehdit", None)

    def _baglanti_izle(self, v: TelemetriVerisi):
        """Saniyede bir: bağlantı kalitesini üst çubuğa yaz, kötüleşince uyar.
        Amaç: bağlantı KOPMADAN önce fark etmek (İTÜNOM 2026 dersi)."""
        if not v.bagli:
            self.lbl_link.setText("Link: —")
            durum_ayarla(self.lbl_link, "kotu")
            self._baglanti_seviye = "iyi"
            self._uyarilar.pop("baglanti", None)
            return
        sessizlik = (time_monotonic() - v.son_mesaj) if v.son_mesaj else 0.0
        if v.paket_kaybi >= config.BAGLANTI_KAYIP_KOTU:
            seviye = "kotu"
        elif (v.paket_kaybi >= config.BAGLANTI_KAYIP_ORTA or sessizlik > config.BAGLANTI_SESSIZLIK_SN
              or 0 <= v.rssi < config.BAGLANTI_RSSI_ORTA):
            seviye = "orta"
        else:
            seviye = "iyi"
        parcalar = []
        if v.rssi >= 0:
            parcalar.append(f"sinyal %{v.rssi}")
        parcalar.append(f"kayıp %{v.paket_kaybi:.0f}")
        parcalar.append(f"{v.mesaj_hizi:.0f} Hz")
        if sessizlik > config.BAGLANTI_SESSIZLIK_SN:
            parcalar.append(f"{sessizlik:.0f} sn veri yok")
        self.lbl_link.setText("Link: " + " · ".join(parcalar))
        durum_ayarla(self.lbl_link, seviye)

        if seviye != self._baglanti_seviye:
            if seviye == "iyi":
                self.kayit.ekle("basari", "Bağlantı kalitesi düzeldi")
            else:
                self.kayit.ekle("uyari" if seviye == "orta" else "hata",
                                f"Bağlantı zayıflıyor: {' · '.join(parcalar)}")
            self._baglanti_seviye = seviye
        if seviye == "iyi":
            self._uyarilar.pop("baglanti", None)
        else:
            self._uyarilar["baglanti"] = (f"Bağlantı zayıf — {' · '.join(parcalar)}",
                                          "kotu" if seviye == "kotu" else "orta")

    def _bant_guncelle(self):
        """Haritadaki tek uyarı bandı: önce kırmızılar (öncelik sırasıyla), sonra sarılar."""
        for seviye in ("kotu", "orta"):
            for ad in ("rakip", "hss", "sinir", "rtl", "kalkan", "baglanti", "sure", "tehdit"):
                if ad in self._uyarilar and self._uyarilar[ad][1] == seviye:
                    self.harita.uyari_ayarla(*self._uyarilar[ad])
                    return
        self.harita.uyari_ayarla("")


    def _kayit_ac_kapa(self):
        if not self.kaydedici.aktif:
            yol = self.kaydedici.baslat()
            self.kayit.ekle("basari", f"Telemetri kaydı başladı: {yol}")
            video = self.kamera.kayit_baslat(config.KAYIT_KLASORU)
            if video:
                self.kayit.ekle("basari", f"Video kaydı başladı: {video}")
            else:
                self.kayit.ekle("bilgi", "Kamera kapalı olduğu için video kaydedilmiyor")
            self.btn_kayit.setObjectName("tehlikeButonu")
        else:
            satir = self.kaydedici.satir_sayisi
            self.kaydedici.durdur()
            self.kamera.kayit_durdur()
            self.kayit.ekle("basari", f"Kayıt durduruldu: {satir} satır → {self.kaydedici.yol}")
            self.btn_kayit.setText("● Kayıt Başlat")
            self.btn_kayit.setObjectName("")
        self.btn_kayit.style().unpolish(self.btn_kayit)
        self.btn_kayit.style().polish(self.btn_kayit)

    def _kilit_gonderim_engeli(self) -> str:
        """Kilitlenme sunucuya gönderilebilir mi? Gönderilemezse SEBEBİNİ döndürür, olursa "".

        Neden önemli: yerdeyken Jetson (ya da deneme_kilitlenme.py) kayıt üretirse ve biz
        bunu sunucuya iletirsek hakem bunu HATALI KİLİTLENME sayar (-30), üstelik paket
        gönderdiğimiz için 10 dk içinde video yükleme zorunluluğu doğar (yoksa -150).
        """
        if self.mav is None:
            return "uçağa bağlı değil"
        v = self.mav.anlik_veri()
        if not v.bagli:
            return "uçak bağlantısı yok"
        if not v.arm:
            return "motorlar DISARM"
        if v.irtifa < config.KILIT_GONDERIM_MIN_IRTIFA_M:
            return f"uçak yerde (irtifa {v.irtifa:.0f} m < {config.KILIT_GONDERIM_MIN_IRTIFA_M} m)"
        return ""

    def _kilitlenme_geldi(self, olay: dict):
        self.kilitlenme.goster(olay, self.izleyici.toplam)
        sure = float(olay.get("duration", 0))
        engel = self._kilit_gonderim_engeli()
        if engel:
            self._yer_kilit_sayisi = getattr(self, "_yer_kilit_sayisi", 0) + 1
            simdi = time.monotonic()
            if simdi - getattr(self, "_yer_kilit_son_log", -1e9) >= config.KILIT_YER_OZET_ARALIGI_SN:
                self._yer_kilit_son_log = simdi
                self.kayit.ekle("bilgi", f"Kilitlenme kaydı sunucuya GÖNDERİLMEDİ ({engel}) · "
                                         f"yerde gelen kayıt: {self._yer_kilit_sayisi}")
            return
        seviye = "basari" if sure >= config.KILITLENME_SURESI_SN else "uyari"
        takim = (olay.get("target_info") or {}).get("takim_numarasi")
        hedef = f"Takım {takim}, " if takim else ""
        self.kayit.ekle(seviye, f"Kilitlenme kaydı: {hedef}{sure:.1f} sn ({olay.get('dosya', '')})")
        if self.sunucu is not None:
            self.sunucu.kilitlenme_gonder(olay)


    def _sunucu_ac_kapa(self):
        if self.sunucu is None:
            self.sunucu = SunucuWorker(self._telemetri_al)
            self.sunucu.sunucu_durumu.connect(self._sunucu_durumu)
            self.sunucu.kayit_mesaji.connect(self.kayit.ekle)
            self.sunucu.rakipler_guncellendi.connect(self.harita.rakipler_ayarla)
            self.sunucu.rakipler_guncellendi.connect(self._rakipler_geldi)
            self.sunucu.sunucu_saati.connect(lambda s: self.lbl_saat.setText(f"Sunucu saati {s}"))
            self.sunucu.qr_geldi.connect(self._qr_geldi)
            self.sunucu.hss_geldi.connect(self._hss_geldi)
            self.sunucu.finished.connect(self._sunucu_bitti)
            self.sunucu.start()
            self.btn_sunucu.setText("Sunucudan Ayrıl")
        else:
            self.sunucu.durdur()
            self.sunucu.wait(3000)

    def _sunucu_durumu(self, bagli: bool, aciklama: str):
        self._sunucu_bagli = bagli
        self.lbl_sunucu.setText(f"● {aciklama}")
        durum_ayarla(self.lbl_sunucu, "iyi" if bagli else "kotu")

    def _sunucu_bitti(self):
        self.sunucu = None
        self._sunucu_bagli = False
        self.btn_sunucu.setText("Sunucuya Bağlan")
        self.harita.rakipler_ayarla([])
        self._rakipler = []

    def _sunucu_hazir_mi(self) -> bool:
        if self.sunucu is None:
            self.kayit.ekle("bilgi", "Sunucuya bağlanılıyor; istek giriş yapılınca gönderilecek")
            self._sunucu_ac_kapa()
        return self.sunucu is not None

    def _qr_cek(self):
        if self._sunucu_hazir_mi():
            self.sunucu.qr_iste()

    def _qr_geldi(self, enlem: float, boylam: float):
        self.komut.qr_goster(enlem, boylam)
        self.harita.qr_ayarla(enlem, boylam)
        self.kayit.ekle("basari", f"QR koordinatı alındı: {enlem:.6f}, {boylam:.6f}")
        for sorun in self._qr_sorunlari(enlem, boylam):
            self.kayit.ekle("uyari", f"QR hedefi: {sorun}")

    def _qr_sorunlari(self, enlem: float, boylam: float) -> list:
        """Sürüm 2.2: QR hedefi bir HSS'nin içinde/çok yakınında ya da sınırın dışında mı?
        Kamikaze dalışı ~80 m'den 45° ile yapılır; hedefin çevresinde en az bu kadar boşluk gerekir.
        (HSS kalkanı açıkken HSS'nin içindeki bir hedefe dalış zaten engellenir.)"""
        sorunlar = []
        for i, b in enumerate(self._hss):
            d = mesafe_m(enlem, boylam, b["enlem"], b["boylam"]) - b["yaricap"]
            if d < 0:
                sorunlar.append(f"HSS-{i + 1} ({b.get('kaynak', 'elle')}) bölgesinin İÇİNDE — dalış HSS ihlali olur")
            elif d < config.KAMIKAZE_HSS_PAYI_M:
                sorunlar.append(f"HSS-{i + 1} ({b.get('kaynak', 'elle')}) bölgesine {d:.0f} m — dalış/çıkış "
                                f"manevrası bölgeye taşabilir")
        if len(self._sinir) >= 3:
            iceride, kenar = sinir_durumu(enlem, boylam, self._sinir)
            if not iceride:
                sorunlar.append("yarışma sınırının DIŞINDA")
            elif kenar < config.KAMIKAZE_HSS_PAYI_M:
                sorunlar.append(f"sınıra {kenar:.0f} m — dalış/çıkış sınırı aşabilir")
        return sorunlar


    def _tema_degistir(self):
        self._tema = "acik" if self._tema == "koyu" else "koyu"
        QApplication.instance().setStyleSheet(TEMALAR[self._tema])


    def _tekrar_ac(self):
        if self.mav is not None:
            QMessageBox.information(self, "Uçuş tekrarı",
                                    "Canlı veriyle karışmaması için önce MAVLink bağlantısını kesin.")
            return
        yol, _ = QFileDialog.getOpenFileName(self, "Oynatılacak uçuş kaydı",
                                             os.path.abspath(config.KAYIT_KLASORU),
                                             "Telemetri kaydı (*.csv)")
        if not yol:
            return
        try:
            oynatici = TekrarOynatici(yol)
        except (OSError, ValueError) as hata:
            QMessageBox.warning(self, "Uçuş tekrarı", f"Kayıt okunamadı:\n{hata}")
            return
        self._tekrar_aktif = True
        self.harita.izi_temizle()
        ilk = next((k for k in oynatici.kareler if k.konum_var), None)
        if ilk:
            self.harita.ev_ayarla(ilk.enlem, ilk.boylam)
        self.kayit.ekle("bilgi", f"Uçuş tekrarı: {os.path.basename(yol)} "
                                 f"({len(oynatici.kareler)} satır, {oynatici.sure / 60:.1f} dk)")
        self.btn_mav.setEnabled(False)
        self.tekrar.yukle(oynatici)

    def _tekrar_kare(self, v: TelemetriVerisi):
        """Tekrar çubuğundan gelen her kare: canlı veri gibi HUD'a, tabloya ve haritaya ver."""
        self.telemetri.hizli_guncelle(v)
        self.telemetri.yavas_guncelle(v)
        if v.konum_var:
            self.harita.ucak_guncelle(v.enlem, v.boylam, v.yonelme)
        self.lbl_link.setText(f"TEKRAR · kayıp %{v.paket_kaybi:.0f}")
        durum_ayarla(self.lbl_link, "orta")

    def _tekrar_kapandi(self):
        self._tekrar_aktif = False
        self.btn_mav.setEnabled(True)
        self.lbl_link.setText("")
        self.kayit.ekle("bilgi", "Uçuş tekrarı kapatıldı")

    def _panel_degistir(self):
        """Görev dinamiklerine göre kamera veya harita paneli öne çıkarılır."""
        harita, kamera = self.orta_bolucu.sizes()
        toplam = harita + kamera
        if harita >= kamera:
            self.orta_bolucu.setSizes([int(toplam * 0.25), int(toplam * 0.75)])
        else:
            self.orta_bolucu.setSizes([int(toplam * 0.75), int(toplam * 0.25)])


    def closeEvent(self, olay):
        if self.kaydedici.aktif:
            self.kaydedici.durdur()
        for isci in (self.mav, self.sunucu):
            if isci is not None:
                isci.durdur()
                isci.wait(3000)
        self.kamera.durdur()
        self.kayit.kapat()
        olay.accept()
