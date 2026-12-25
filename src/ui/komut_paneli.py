from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout,
                               QGroupBox, QHBoxLayout, QLabel, QPushButton, QSpinBox,
                               QTabWidget, QVBoxLayout, QWidget)

SEKME_KAMIKAZE, SEKME_ROTA, SEKME_SINIR = 0, 1, 2
SEKME_ADLARI = {SEKME_KAMIKAZE: "Kamikaze", SEKME_ROTA: "HSS / Rota", SEKME_SINIR: "Sınır"}

import config
from ui.temalar import durum_ayarla

UCAK_MODLARI = ["MANUAL", "CIRCLE", "STABILIZE", "TRAINING", "ACRO", "FBWA", "FBWB", "CRUISE", "AUTOTUNE",
                "AUTO", "RTL", "LOITER", "TAKEOFF", "AVOID_ADSB", "GUIDED", "THERMAL", "AUTOLAND"]

MOD_ACIKLAMALARI = {
    "MANUAL": "Tam elle: kumanda doğrudan kanatçıklara gider, otopilot yok",
    "CIRCLE": "Bulunduğu yerde hafif yatışla daire (GPS'siz de çalışır)",
    "STABILIZE": "Elle; bırakınca kanatları düzler",
    "TRAINING": "Elle; yatış / yunuslama sınırları aşılmaz",
    "ACRO": "Akrobasi: açısal hız kontrolü",
    "FBWA": "Elle ama dengeli: yatış ve yunuslama sınırlı, gaz pilotta",
    "FBWB": "FBWA + irtifa ve hız otopilotta (AIRSPEED_CRUISE)",
    "CRUISE": "FBWB + yön tutma (seyir)",
    "AUTOTUNE": "Uçarken PID ayarı öğrenir",
    "AUTO": "Görev rotasını izler (otonom)",
    "RTL": "Eve dön; RTL_AUTOLAND açıksa iner",
    "LOITER": "Bulunduğu yerde daire çizer, irtifayı tutar",
    "TAKEOFF": "Otonom kalkış: TKOFF_ALT'a tırmanır",
    "AVOID_ADSB": "ADS-B kaçınma (otomatik girilir)",
    "GUIDED": "YKİ'nin verdiği noktaya gider (Buraya git)",
    "THERMAL": "Termik arar (planör)",
    "AUTOLAND": "Kalkış noktasına otomatik iniş",
}


class KomutPaneli(QWidget):

    arm_istendi = Signal(bool)
    mod_istendi = Signal(str)
    qr_cek_istendi = Signal()
    kamikaze_baslat_istendi = Signal(int)
    kamikaze_iptal_istendi = Signal()
    hiz_istendi = Signal(float)
    kalkis_istendi = Signal(float)
    autoland_istendi = Signal()
    irtifa_istendi = Signal(float)
    rota_cek_istendi = Signal()
    kacis_hesapla_istendi = Signal()
    rota_yukle_istendi = Signal()
    hss_cek_istendi = Signal()
    hss_yonet_istendi = Signal()
    hss_ciz_istendi = Signal(bool)
    sinir_ciz_istendi = Signal(bool)
    sinir_yukle_istendi = Signal()
    sinir_sil_istendi = Signal()
    sinir_cek_istendi = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(260)
        duzen = QVBoxLayout(self)
        self._kaynak = ""

        kutu = QGroupBox("Motor")
        satir = QHBoxLayout(kutu)
        self.btn_arm = QPushButton("ARM")
        self.btn_arm.setObjectName("tehlikeButonu")
        self.btn_disarm = QPushButton("DISARM")
        self.btn_disarm.setObjectName("onayButonu")
        self.btn_arm.clicked.connect(lambda: self.arm_istendi.emit(True))
        self.btn_disarm.clicked.connect(lambda: self.arm_istendi.emit(False))
        satir.addWidget(self.btn_arm)
        satir.addWidget(self.btn_disarm)
        duzen.addWidget(kutu)

        self.btn_acil = QPushButton("ACİL KURTARMA")
        self.btn_acil.setObjectName("acilButonu")
        self.btn_acil.setMinimumHeight(44)
        self.btn_acil.setToolTip(f"Kısayol: {config.KISAYOLLAR['kamikaze_iptal']}\n"
                                 f"Onay sormadan: kamikaze / kaçış iptal edilir, uçak burnunun "
                                 f"{config.ACIL_KURTARMA_ILERI_M:.0f} m önündeki noktaya keskin dönüş yapmadan\n"
                                 f"en az {config.GUVENLI_IRTIFA_M} m'ye (alçaktaysa) tırmanarak GUIDED gider "
                                 f"ve orada daire çizer.\nUçak reddederse LOITER + irtifa komutu gönderilir.")
        self.btn_acil.clicked.connect(self.kamikaze_iptal_istendi)
        duzen.addWidget(self.btn_acil)

        kutu = QGroupBox("Kalkış / İniş")
        izgara = QGridLayout(kutu)
        self.btn_kalkis = QPushButton("✈ KALKIŞ")
        self.btn_kalkis.setObjectName("tehlikeButonu")
        self.btn_kalkis.setMinimumHeight(34)
        self.btn_kalkis.setToolTip("Tek tuşla otonom kalkış (onay sorar):\n"
                                   "1) TKOFF_ALT = yandaki irtifa yazılır\n2) uçak TAKEOFF moduna alınır\n"
                                   "3) ARM edilir. ArduPlane gazı açar, burnunun baktığı yönde kalkar,\n"
                                   "kalkış irtifasına tırmanır ve orada daire çizer. Göreve başlamak için AUTO.\n"
                                   "Kalkmazsa sebebi (ARM reddi, mod, hız) kayda yazılır.")
        self.btn_kalkis.clicked.connect(lambda: self.kalkis_istendi.emit(float(self.spn_kalkis.value())))
        self.spn_kalkis = QSpinBox()
        self.spn_kalkis.setRange(int(config.KALKIS_IRTIFA_ARALIGI[0]), int(config.KALKIS_IRTIFA_ARALIGI[1]))
        self.spn_kalkis.setSingleStep(5)
        self.spn_kalkis.setSuffix(" m")
        self.spn_kalkis.setValue(int(config.KALKIS_HEDEF_IRTIFA_M))
        self.spn_kalkis.setToolTip("Kalkış irtifası (TKOFF_ALT, kalkış noktasına göre)")
        self.btn_autoland = QPushButton("🛬 AUTOLAND")
        self.btn_autoland.setObjectName("onayButonu")
        self.btn_autoland.setMinimumHeight(34)
        self.btn_autoland.setToolTip("Kalkış noktasına otomatik iniş (onay sorar).\n"
                                     "ArduPlane 4.6+ AUTOLAND modu: kalkışta kaydettiği pist yönünde\n"
                                     "alçalma dairesinden yaklaşıp iner; görevde iniş dizisi gerekmez.\n"
                                     "Eski sürümlerde görevdeki iniş dizisine (DO_LAND_START) geçer.")
        self.btn_autoland.clicked.connect(self.autoland_istendi)
        izgara.addWidget(self.btn_kalkis, 0, 0)
        izgara.addWidget(self.spn_kalkis, 0, 1)
        izgara.addWidget(self.btn_autoland, 1, 0, 1, 2)
        duzen.addWidget(kutu)

        kutu = QGroupBox("Uçuş Modu")
        dikey = QVBoxLayout(kutu)
        self.lbl_mod = QLabel("Şu anki mod: —")
        self.lbl_mod.setObjectName("degerEtiketi")
        dikey.addWidget(self.lbl_mod)
        satir = QHBoxLayout()
        self.cmb_mod = QComboBox()
        self.cmb_mod.setToolTip("Uçağın desteklediği bütün modlar (bağlanınca uçaktan alınır).\n"
                                "Seçip 'Uygula'ya basın.")
        self._mod_listesi: tuple = ()
        self.mod_listesi_ayarla(tuple(UCAK_MODLARI))
        btn_uygula = QPushButton("Uygula")
        btn_uygula.setToolTip("Seçili modu uçağa gönder")
        btn_uygula.clicked.connect(lambda: self.mod_istendi.emit(self.cmb_mod.currentData() or self.cmb_mod.currentText()))
        satir.addWidget(self.cmb_mod, 1)
        satir.addWidget(btn_uygula)
        dikey.addLayout(satir)

        hizli = QGridLayout()
        for i, mod in enumerate(("AUTO", "LOITER", "RTL", "FBWA")):
            b = QPushButton(mod)
            b.setToolTip(MOD_ACIKLAMALARI.get(mod, ""))
            b.clicked.connect(lambda _=False, m=mod: self.mod_istendi.emit(m))
            hizli.addWidget(b, i // 2, i % 2)
        dikey.addLayout(hizli)
        duzen.addWidget(kutu)

        kutu = QGroupBox("Hız ve İrtifa")
        dikey = QVBoxLayout(kutu)
        form = QGridLayout()
        self.spn_hiz = QDoubleSpinBox()
        self.spn_hiz.setRange(*config.HIZ_KOMUT_ARALIGI)
        self.spn_hiz.setDecimals(0)
        self.spn_hiz.setSuffix(" m/s")
        self.spn_hiz.setValue(float(config.VARSAYILAN_SEYIR_HIZI_MS))
        self.spn_hiz.setToolTip("Seyir hızı (hava hızı). Uçağa bağlanınca uçaktaki AIRSPEED_CRUISE ile dolar.")
        self._hiz_ucaktan = False
        btn_hiz = QPushButton("Hızı ayarla")
        btn_hiz.setToolTip("Uçağın AIRSPEED_CRUISE parametresini yazar: AUTO, GUIDED, LOITER, RTL, CRUISE,\n"
                           "FBWB'nin hedef hava hızı budur (kalıcıdır, uçak yeniden açılınca da geçerli).\n"
                           "Uçak AUTO / GUIDED'daysa ayrıca anlık hız komutu (DO_CHANGE_SPEED) gider.\n"
                           "MANUAL / FBWA'da hızı pilotun gazı belirler.")
        btn_hiz.clicked.connect(lambda: self.hiz_istendi.emit(self.spn_hiz.value()))
        self.spn_irtifa_komut = QDoubleSpinBox()
        self.spn_irtifa_komut.setRange(*config.IRTIFA_KOMUT_ARALIGI)
        self.spn_irtifa_komut.setDecimals(0)
        self.spn_irtifa_komut.setSingleStep(5)
        self.spn_irtifa_komut.setSuffix(" m")
        self.spn_irtifa_komut.setValue(float(config.ROTA_VARSAYILAN_IRTIFA_M))
        btn_irtifa = QPushButton("İrtifayı ayarla")
        btn_irtifa.setToolTip("Hedef irtifa (kalkış noktasına göre, MAV_CMD_DO_CHANGE_ALTITUDE).\n"
                              "GUIDED ve LOITER'da geçerli; AUTO'da bir sonraki rota noktası kendi\n"
                              "irtifasını dayatır; MANUAL / FBWA'da etkisizdir.")
        btn_irtifa.clicked.connect(lambda: self.irtifa_istendi.emit(self.spn_irtifa_komut.value()))
        form.addWidget(self.spn_hiz, 0, 0)
        form.addWidget(btn_hiz, 0, 1)
        form.addWidget(self.spn_irtifa_komut, 1, 0)
        form.addWidget(btn_irtifa, 1, 1)
        dikey.addLayout(form)
        self.lbl_hiz_bilgi = QLabel("Uçağa bağlanınca seyir hızı ve sınırları uçaktan okunur.")
        self.lbl_hiz_bilgi.setWordWrap(True)
        dikey.addWidget(self.lbl_hiz_bilgi)
        duzen.addWidget(kutu)

        self.sekmeler = QTabWidget()
        duzen.addWidget(self.sekmeler, 1)

        def yeni_sayfa(sira):
            sayfa = QWidget()
            sayfa_duzeni = QVBoxLayout(sayfa)
            sayfa_duzeni.setContentsMargins(2, 6, 2, 2)
            self.sekmeler.addTab(sayfa, SEKME_ADLARI[sira])
            return sayfa_duzeni

        duzen = yeni_sayfa(SEKME_KAMIKAZE)

        kutu = QGroupBox("Kamikaze Görevi")
        dikey = QVBoxLayout(kutu)

        btn_qr = QPushButton("QR Koordinatını Sunucudan Çek")
        btn_qr.clicked.connect(self.qr_cek_istendi)
        dikey.addWidget(btn_qr)

        form = QFormLayout()
        self.spn_qr_enlem = self._derece_kutusu(-90, 90)
        self.spn_qr_boylam = self._derece_kutusu(-180, 180)
        form.addRow("QR enlem", self.spn_qr_enlem)
        form.addRow("QR boylam", self.spn_qr_boylam)
        self.spn_irtifa = QSpinBox()
        self.spn_irtifa.setRange(config.KAMIKAZE_MIN_DALIS_IRTIFA_M, 200)
        self.spn_irtifa.setSuffix(" m")
        self.spn_irtifa.setValue(config.KAMIKAZE_YAKLASMA_IRTIFA_M)
        form.addRow("Yaklaşma irtifası", self.spn_irtifa)
        dikey.addLayout(form)

        self.spn_qr_enlem.valueChanged.connect(self._elle_degisti)
        self.spn_qr_boylam.valueChanged.connect(self._elle_degisti)

        self.lbl_qr_kaynak = QLabel("QR: henüz alınmadı")
        self.lbl_qr_kaynak.setWordWrap(True)
        dikey.addWidget(self.lbl_qr_kaynak)

        self.btn_kamikaze = QPushButton("KAMİKAZE BAŞLAT")
        self.btn_kamikaze.setObjectName("tehlikeButonu")
        self.btn_kamikaze.clicked.connect(
            lambda: self.kamikaze_baslat_istendi.emit(self.spn_irtifa.value()))
        dikey.addWidget(self.btn_kamikaze)

        duzen.addWidget(kutu)

        duzen.addStretch()
        duzen = yeni_sayfa(SEKME_ROTA)

        kutu = QGroupBox("HSS")
        dikey = QVBoxLayout(kutu)
        btn_hss = QPushButton("HSS Bölgelerini Sunucudan Çek")
        btn_hss.clicked.connect(self.hss_cek_istendi)
        dikey.addWidget(btn_hss)
        self.btn_hss_ciz = QPushButton("Haritada Bölge Çiz")
        self.btn_hss_ciz.setCheckable(True)
        self.btn_hss_ciz.setToolTip("Haritada merkeze bas, yarıçap için sürükle, bırak. Esc ile çık.")
        self.btn_hss_ciz.toggled.connect(self.hss_ciz_istendi)
        dikey.addWidget(self.btn_hss_ciz)
        btn_yonet = QPushButton("Bölgeleri Yönet…")
        btn_yonet.clicked.connect(self.hss_yonet_istendi)
        dikey.addWidget(btn_yonet)
        self.lbl_hss = QLabel("Bölge yok")
        self.lbl_hss.setWordWrap(True)
        dikey.addWidget(self.lbl_hss)
        self.chk_hss_kalkani = QCheckBox("Otomatik HSS kaçışı")
        self.chk_hss_kalkani.setToolTip(
            "Otonom modlarda uçağın önündeki yol ya da döndüğü daire bir HSS'ye\n"
            "girecekse uçağı en yakın güvenli noktaya (GUIDED) gönderir.\n"
            "Pilot MANUAL/FBWA'dayken müdahale etmez, sadece uyarır.")
        self.chk_hss_kalkani.setChecked(config.HSS_KALKANI_VARSAYILAN)
        dikey.addWidget(self.chk_hss_kalkani)
        duzen.addWidget(kutu)

        kutu = QGroupBox("Görev Rotası")
        dikey = QVBoxLayout(kutu)
        for metin, sinyal in [("1) Rotayı Uçaktan Çek", self.rota_cek_istendi),
                              ("2) Kaçış Rotası Hesapla", self.kacis_hesapla_istendi),
                              ("3) Kaçış Rotasını Uçağa Yükle", self.rota_yukle_istendi)]:
            b = QPushButton(metin)
            b.clicked.connect(sinyal)
            dikey.addWidget(b)
        self.lbl_rota = QLabel("Rota yok")
        self.lbl_rota.setWordWrap(True)
        dikey.addWidget(self.lbl_rota)
        duzen.addWidget(kutu)

        duzen.addStretch()
        duzen = yeni_sayfa(SEKME_SINIR)

        kutu = QGroupBox("Yarışma Sınırı")
        dikey = QVBoxLayout(kutu)
        self.btn_sinir_ciz = QPushButton("Sınırı Çiz")
        self.btn_sinir_ciz.setCheckable(True)
        self.btn_sinir_ciz.setToolTip("Haritada sınırın 4 köşesine sırayla tıkla. Esc ile iptal.")
        self.btn_sinir_ciz.toggled.connect(self.sinir_ciz_istendi)
        dikey.addWidget(self.btn_sinir_ciz)
        btn_yukle = QPushButton("Sınırı Uçağa Yükle")
        btn_yukle.setObjectName("onayButonu")
        btn_yukle.clicked.connect(self.sinir_yukle_istendi)
        dikey.addWidget(btn_yukle)
        btn_cek = QPushButton("Sınırı Uçaktan Çek")
        btn_cek.setToolTip("Mission Planner ya da QGroundControl'de çizilip uçağa yüklenen sınırı al")
        btn_cek.clicked.connect(self.sinir_cek_istendi)
        dikey.addWidget(btn_cek)
        btn_sil = QPushButton("Sınırı Sil")
        btn_sil.clicked.connect(self.sinir_sil_istendi)
        dikey.addWidget(btn_sil)
        self.chk_sinir_rtl = QCheckBox("İhlalde YKİ de RTL göndersin")
        self.chk_sinir_rtl.setToolTip("Uçağın kendi çitine ek, yedek koruma")
        self.chk_sinir_rtl.setChecked(True)
        dikey.addWidget(self.chk_sinir_rtl)
        self.lbl_sinir = QLabel("Sınır yok")
        self.lbl_sinir.setWordWrap(True)
        dikey.addWidget(self.lbl_sinir)
        duzen.addWidget(kutu)

        duzen.addStretch()


    def mod_listesi_ayarla(self, modlar: tuple):
        """Açılır listeyi uçağın modlarıyla doldur (seçim korunur)."""
        modlar = tuple(modlar)
        if not modlar or modlar == self._mod_listesi:
            return
        self._mod_listesi = modlar
        secili = self.cmb_mod.currentData() or "FBWA"
        self.cmb_mod.blockSignals(True)
        self.cmb_mod.clear()
        for m in modlar:
            aciklama = MOD_ACIKLAMALARI.get(m, "")
            self.cmb_mod.addItem(f"{m}  —  {aciklama}" if aciklama else m, m)
            self.cmb_mod.setItemData(self.cmb_mod.count() - 1, aciklama, 3)
        i = self.cmb_mod.findData(secili)
        self.cmb_mod.setCurrentIndex(max(i, 0))
        self.cmb_mod.blockSignals(False)

    def ucak_durumu_goster(self, v):
        """Saniyede bir: şu anki mod, uçağın mod listesi, hız parametreleri."""
        if v is None or not v.bagli:
            self.lbl_mod.setText("Şu anki mod: — (bağlı değil)")
            return
        self.lbl_mod.setText(f"Şu anki mod: {v.mod}" + ("  ·  ARMED" if v.arm else "  ·  disarm"))
        self.mod_listesi_ayarla(v.modlar)
        en_az, en_cok, seyir = v.hiz_min_param, v.hiz_max_param, v.seyir_hizi_param
        if en_az > 0 and en_cok > en_az:
            self.spn_hiz.setRange(en_az, en_cok)
        if seyir > 0 and not self._hiz_ucaktan:
            self._hiz_ucaktan = True
            self.spn_hiz.setValue(round(seyir))
        parcalar = []
        if seyir > 0:
            parcalar.append(f"Uçaktaki seyir hızı (AIRSPEED_CRUISE): <b>{seyir:.0f} m/s</b>")
        if en_az > 0 and en_cok > 0:
            parcalar.append(f"sınır {en_az:.0f}–{en_cok:.0f} m/s")
        parcalar.append(f"şu an hava hızı {v.hava_hizi:.0f} · yer hızı {v.yer_hizi:.0f} m/s")
        if v.mod in ("MANUAL", "FBWA", "STABILIZE", "TRAINING", "ACRO"):
            parcalar.append(f"{v.mod}'da hız gazla belirlenir")
        self.lbl_hiz_bilgi.setText(" · ".join(parcalar))

    def seyir_hizi_yazildi(self, deger: float):
        self._hiz_ucaktan = True
        self.spn_hiz.setValue(round(deger))

    @staticmethod
    def _derece_kutusu(alt, ust):
        k = QDoubleSpinBox()
        k.setRange(alt, ust)
        k.setDecimals(7)
        k.setSingleStep(0.0001)
        return k

    def _elle_degisti(self):
        self._kaynak = "elle"
        self.lbl_qr_kaynak.setText("⚠ ELLE GİRİLDİ — koordinatı iki kez kontrol edin")
        durum_ayarla(self.lbl_qr_kaynak, "orta")


    def qr_goster(self, enlem: float, boylam: float):
        """Sunucudan gelen koordinatı kutulara yaz. blockSignals: bu yazma işlemi
        'kullanıcı elle değiştirdi' sinyalini tetiklemesin."""
        for kutu, deger in ((self.spn_qr_enlem, enlem), (self.spn_qr_boylam, boylam)):
            kutu.blockSignals(True)
            kutu.setValue(deger)
            kutu.blockSignals(False)
        self._kaynak = "sunucu"
        self.lbl_qr_kaynak.setText("✔ Sunucudan alındı")
        durum_ayarla(self.lbl_qr_kaynak, "iyi")

    def kamikaze_hedefi(self):
        """(enlem, boylam, kaynak) ya da koordinat girilmemişse None."""
        enlem, boylam = self.spn_qr_enlem.value(), self.spn_qr_boylam.value()
        if enlem == 0 and boylam == 0:
            return None
        return enlem, boylam, self._kaynak or "elle"

    def rota_bilgisi(self, metin: str, durum: str = ""):
        self.lbl_rota.setText(metin)
        if durum:
            durum_ayarla(self.lbl_rota, durum)
            self.sekme_uyarisi(SEKME_ROTA, durum == "kotu")

    def cizim_modu_goster(self, mod: str):
        """Haritadaki çizim modu değişince ("" | "hss" | "sinir") butonların basılı
        görünümünü güncelle. blockSignals: bu değişiklik tekrar sinyal yayınlamasın
        (yoksa buton -> harita -> buton ... sonsuz döngü olurdu)."""
        for buton, ad, normal, acik in (
                (self.btn_hss_ciz, "hss", "Haritada Bölge Çiz", "■ Çizimi Bitir"),
                (self.btn_sinir_ciz, "sinir", "Sınırı Çiz", "■ Çizimi Bitir")):
            buton.blockSignals(True)
            buton.setChecked(mod == ad)
            buton.setText(acik if mod == ad else normal)
            buton.blockSignals(False)

    def sinir_bilgisi(self, metin: str, durum: str = ""):
        self.lbl_sinir.setText(metin)
        durum_ayarla(self.lbl_sinir, durum)
        self.sekme_uyarisi(SEKME_SINIR, durum == "kotu")

    def sekme_uyarisi(self, sira: int, var: bool):
        """Sekme adına ⚠ ekle/kaldır: başka sekmedeyken de sorun gözden kaçmasın."""
        self.sekmeler.setTabText(sira, ("⚠ " if var else "") + SEKME_ADLARI[sira])

    def hss_goster(self, sunucu: int, elle: int):
        toplam = sunucu + elle
        self.lbl_hss.setText(f"{toplam} bölge (sunucu: {sunucu}, elle: {elle})" if toplam else "Bölge yok")
