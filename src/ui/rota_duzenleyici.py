import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout,
                               QHeaderView, QLabel, QPushButton, QSizePolicy, QSpinBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from core.gorev_dosyasi import (IRTIFASIZ, NAV_LAND, NAV_TAKEOFF, NAV_WAYPOINT,
                                inis_baslangici, kalkis_ogesi, komut_adi, konumlu_mu, oge,
                                rota_uzunlugu_m, wpl_oku, wpl_yaz)
from ui.temalar import durum_ayarla

import config
from core.ucus_zarfi import rota_denetle


VURGU = "QPushButton { border: 2px solid #d21f3c; font-weight: bold; }"
VURGU_GUNDUZ = "QPushButton { border: 3px solid #0a3fb8; font-weight: bold; }"
GECMIS_SINIRI = 50

YESIL = {True: "#3fb950", False: "#006b1a"}
SARI = {True: "#e3b341", False: "#8a5300"}


class RotaPlanlayici(QGroupBox):
    """Rota Planla kutusu. Yukarıdan aşağı sırayla:
      - "Sıradaki: …" satırı: şu an ne yapılacağı tek cümleyle
      - 4 adım düğmesi, yapılacağı sırayla: Haritaya Nokta Ekle · Kalkış Ekle · İniş Ekle… ·
        Uçağa Yükle. Sıradaki adımın düğmesi mavi çerçeveli görünür (numara yazmaz).
      - nokta irtifası (+ Tümüne uygula)
      - boşken: kısa açıklama + "⚡ Örnek Rota Oluştur"; doluyken: öğe tablosu
      - Geri Al · Sil · ▲ · ▼ · Temizle, özet (nokta, km, dakika)
      - Uçaktakini Getir · Dosyadan Aç… · Dosyaya Kaydet…"""

    duzenleme_istendi = Signal(bool)
    degisti = Signal()
    secim_degisti = Signal(int)
    nokta_goster_istendi = Signal(int)
    kalkis_istendi = Signal()
    inis_istendi = Signal()
    ornek_istendi = Signal()
    ucaktaki_istendi = Signal()
    ucaktakini_sil_istendi = Signal()
    yukle_istendi = Signal()
    mesaj = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__("Rota Planla", parent)
        self.ogeler: list = []
        self.ev = None
        self.seyir_hizi = float(config.VARSAYILAN_SEYIR_HIZI_MS)
        self.yatis_derece = float(config.GERCEKCI_YATIS_DERECE)
        self.uyarilar: list = []
        self._yaziliyor = False
        self._gecmis: list = []
        self._duzenleniyor = False
        self._inis_secimi = 0
        self._yuklendi = False
        self._stiller: dict = {}
        self._vurgu = VURGU

        d = QVBoxLayout(self)
        self.lbl_sirada = QLabel()
        self.lbl_sirada.setWordWrap(True)
        d.addWidget(self.lbl_sirada)

        self.btn_duzenle = QPushButton()
        self.btn_duzenle.setCheckable(True)
        self.btn_duzenle.setToolTip(
            "Açıkken haritaya tıkla: nokta ekle (tabloda seçili noktadan sonra girer)\n"
            "noktayı sürükle: taşı · sağ tık ya da Delete: sil · Ctrl+Z: geri al · Esc: bitir.\n"
            "Boş yerde sürüklemek haritayı kaydırır.")
        self.btn_duzenle.toggled.connect(self.duzenleme_istendi)
        self.btn_kalkis = QPushButton()
        self.btn_kalkis.setToolTip("Rotanın başına kalkış ekler: uçak ev noktasından pist yönünde kalkıp\n"
                                   "nokta irtifasına tırmanır, sonra 1. noktaya gider.")
        self.btn_kalkis.clicked.connect(self.kalkis_istendi)
        self.btn_inis = QPushButton()
        self.btn_inis.setToolTip("Rotanın sonuna iniş dizisi ekler: uçak pistin gerisinde daire çizerek\n"
                                 "alçalır, sonra temas noktasına iner. Açılan pencerede OK yeterli;\n"
                                 "kendin seçmek istersen 'Haritada Seç…' (fareyle).")
        self.btn_inis.clicked.connect(self.inis_istendi)
        self.btn_yukle = QPushButton("⬆ Uçağa Yükle")
        self.btn_yukle.setObjectName("onayButonu")
        self.btn_yukle.setToolTip("Rotayı uçağa gönderir (önce onay sorar).\n"
                                  "Uçak kabul edince rota haritada mavi olur.")
        self.btn_yukle.clicked.connect(self.yukle_istendi)
        self._adim_dugmeleri = (self.btn_duzenle, self.btn_kalkis, self.btn_inis, self.btn_yukle)
        for dugme in self._adim_dugmeleri:
            d.addWidget(dugme)

        satir = QHBoxLayout()
        satir.addWidget(QLabel("İrtifa"))
        self.spn_irtifa = QSpinBox()
        self.spn_irtifa.setRange(int(config.IRTIFA_KOMUT_ARALIGI[0]), int(config.IRTIFA_KOMUT_ARALIGI[1]))
        self.spn_irtifa.setSingleStep(10)
        self.spn_irtifa.setSuffix(" m")
        self.spn_irtifa.setValue(int(config.ROTA_VARSAYILAN_IRTIFA_M))
        self.spn_irtifa.setToolTip("Yeni eklenen noktaların irtifası (kalkış noktasına göre).\n"
                                   f"Uçuş sınırı {config.UCUS_MIN_IRTIFA_M}–{config.UCUS_MAX_IRTIFA_M} m "
                                   "(parametreler.ini). Kalkış öğesi en çok "
                                   f"{config.KALKIS_HEDEF_IRTIFA_M} m'ye tırmanır, sonra noktalara yükselir.")
        satir.addWidget(self.spn_irtifa, 1)
        self.btn_tumune = QPushButton("Tümüne")
        self.btn_tumune.setToolTip("Bu irtifayı rotadaki bütün noktalara uygula\n"
                                   "(kalkış ve iniş dizisinin irtifaları değişmez)")
        self.btn_tumune.clicked.connect(self._irtifayi_tumune_uygula)
        satir.addWidget(self.btn_tumune)
        d.addLayout(satir)

        self.bos_kutu = QWidget()
        bk = QVBoxLayout(self.bos_kutu)
        bk.setContentsMargins(0, 8, 0, 8)
        self.lbl_bos = QLabel()
        self.lbl_bos.hide()
        self.btn_ornek = QPushButton("⚡ Örnek Rota Oluştur")
        self.btn_ornek.setToolTip("Pistin çevresinde hazır bir tur çizer: kalkış, 4 nokta ve iniş.\n"
                                  "HSS'lere ve sınıra bakılır. Sonra noktaları haritada sürükleyerek\n"
                                  "değiştirebilir, '⬆ Uçağa Yükle' ile gönderebilirsin.")
        self.btn_ornek.clicked.connect(self.ornek_istendi)
        bk.addWidget(self.btn_ornek)
        bk.addStretch(1)
        d.addWidget(self.bos_kutu, 1)

        self.tablo = QTableWidget(0, 3)
        self.tablo.setHorizontalHeaderLabels(["#", "Tür", "İrtifa (m)"])
        self.tablo.verticalHeader().setVisible(False)
        self.tablo.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tablo.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        baslik = self.tablo.horizontalHeader()
        baslik.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        baslik.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        baslik.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tablo.setMinimumHeight(110)
        self.tablo.setToolTip("Satıra tıkla: nokta haritada büyür (ekran dışındaysa harita oraya gider)\n"
                              "İrtifa hücresine çift tıkla: irtifayı değiştir")
        self.tablo.itemChanged.connect(self._hucre_degisti)
        self.tablo.itemSelectionChanged.connect(self._secim_degisti)
        self.tablo.cellClicked.connect(lambda satir, _sutun: self.nokta_goster_istendi.emit(satir))
        d.addWidget(self.tablo, 1)

        arac = QHBoxLayout()
        self.btn_geri = QPushButton("↶")
        self.btn_geri.setToolTip("Son değişikliği geri al (Ctrl+Z)")
        self.btn_geri.clicked.connect(self.geri_al)
        self.btn_sil = QPushButton("Sil")
        self.btn_sil.setToolTip("Tabloda seçili öğeyi sil (iniş dizisinin bir parçası seçiliyse dizinin tamamı)")
        self.btn_sil.clicked.connect(self._secileni_sil)
        self.btn_yukari = QPushButton("▲")
        self.btn_yukari.setToolTip("Seçili öğeyi bir yukarı taşı")
        self.btn_yukari.clicked.connect(lambda: self._tasi(-1))
        self.btn_asagi = QPushButton("▼")
        self.btn_asagi.setToolTip("Seçili öğeyi bir aşağı taşı")
        self.btn_asagi.clicked.connect(lambda: self._tasi(+1))
        self.btn_temizle = QPushButton("Temizle")
        self.btn_temizle.setToolTip("Bütün taslağı sil ('↶ Geri Al' ile geri gelir)")
        self.btn_temizle.clicked.connect(self._temizle)
        for w in (self.btn_geri, self.btn_sil, self.btn_yukari, self.btn_asagi, self.btn_temizle):
            w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            w.setMinimumWidth(28)
            arac.addWidget(w, 2 if w in (self.btn_sil, self.btn_temizle) else 1)
        d.addLayout(arac)

        self.lbl_ozet = QLabel()
        self.lbl_ozet.setWordWrap(True)
        d.addWidget(self.lbl_ozet)
        self.lbl_uyari = QLabel()
        self.lbl_uyari.setWordWrap(True)
        self.lbl_uyari.setVisible(False)
        d.addWidget(self.lbl_uyari)

        alt = QGridLayout()
        btn_getir = QPushButton("Uçaktakini Getir")
        btn_getir.setToolTip("Uçaktaki rotayı değiştirmek için buraya kopyalar")
        btn_getir.clicked.connect(self.ucaktaki_istendi)
        btn_ac = QPushButton("Dosya Aç…")
        btn_ac.setToolTip("Görev dosyası (.waypoints): Mission Planner ve QGroundControl'ün kaydettiği de açılır")
        btn_ac.clicked.connect(self._dosyadan_ac)
        btn_kaydet = QPushButton("Kaydet…")
        btn_kaydet.setToolTip("QGC WPL 110 biçimi: Mission Planner ve QGroundControl de açar")
        btn_kaydet.clicked.connect(self._dosyaya_kaydet)
        btn_ucak_sil = QPushButton("Uçaktakini Sil")
        btn_ucak_sil.setToolTip("Uçaktaki görev rotasını siler (onay sorulur)")
        btn_ucak_sil.clicked.connect(self.ucaktakini_sil_istendi)
        alt.addWidget(btn_getir, 0, 0)
        alt.addWidget(btn_ucak_sil, 0, 1)
        alt.addWidget(btn_ac, 1, 0)
        alt.addWidget(btn_kaydet, 1, 1)
        d.addLayout(alt)
        self._yenile()


    def ayarla(self, ogeler: list):
        """Taslağı verilen öğelerle değiştir (ev HARİÇ). Önceki hâl Geri Al'a girer."""
        if self.ogeler or ogeler:
            self.gecmise_ekle()
        self.ogeler[:] = [dict(o) for o in ogeler]
        self.tablo.setCurrentCell(-1, -1)
        self._yenile()
        self.degisti.emit()

    def yuklendi_isaretle(self):
        """Ana pencere: taslak uçağa yüklendi ve temizlendi. Boş kutuda ne yapılacağı yazsın."""
        self._yuklendi = True
        self._adimlari_guncelle()

    def gecmise_ekle(self):
        """Bir değişiklikten ÖNCE çağrılır: şimdiki hâlin kopyası Geri Al için saklanır.
        (Harita bir noktayı sürüklemeye başlarken de çağırır.)"""
        self._gecmis.append([dict(o) for o in self.ogeler])
        del self._gecmis[:-GECMIS_SINIRI]
        self._yuklendi = False

    def geri_al(self) -> bool:
        if not self._gecmis:
            self.mesaj.emit("bilgi", "Geri alınacak değişiklik yok")
            return False
        self.ogeler[:] = self._gecmis.pop()
        self.tablo.setCurrentCell(-1, -1)
        self._yenile()
        self.degisti.emit()
        return True

    def nokta_ekle(self, enlem: float, boylam: float):
        """Haritada boş yere tıklandı. Yeni nokta tabloda SEÇİLİ öğeden sonra girer (QGC gibi;
        seçim yoksa sona) ve yeni nokta seçilir: art arda tıklamalar sırayla eklenir.
        İniş dizisi hep sonda kalır: yeni nokta ondan önce girer."""
        self.gecmise_ekle()
        son = self._inis_oncesi()
        secili = self.tablo.currentRow()
        i = secili + 1 if 0 <= secili < son else son
        self.ogeler.insert(i, oge(NAV_WAYPOINT, enlem, boylam, self.spn_irtifa.value()))
        self._yenile(sec=i)
        self.degisti.emit()

    def kalkis_ekle(self, enlem: float, boylam: float):
        if any(int(o["komut"]) == NAV_TAKEOFF for o in self.ogeler):
            self.mesaj.emit("uyari", "Taslakta zaten bir kalkış öğesi var")
            return
        self.gecmise_ekle()
        self.ogeler.insert(0, kalkis_ogesi(enlem, boylam, min(self.spn_irtifa.value(), config.KALKIS_HEDEF_IRTIFA_M)))
        self._yenile(sec=0)
        self.degisti.emit()

    def inis_ekle(self, dizi: list):
        """Varsa eski iniş dizisinin yerine yenisini sona koy."""
        self.gecmise_ekle()
        i = inis_baslangici(self.ogeler)
        if i >= 0:
            del self.ogeler[i:]
        self.ogeler.extend(dict(o) for o in dizi)
        self._yenile(sec=len(self.ogeler) - 1)
        self.degisti.emit()

    def sil(self, i: int):
        if not 0 <= i < len(self.ogeler):
            return
        self.gecmise_ekle()
        bas = inis_baslangici(self.ogeler)
        if 0 <= bas <= i:
            del self.ogeler[bas:]
            self.mesaj.emit("bilgi", "İniş dizisi bütün olarak silindi")
            i = bas
        else:
            del self.ogeler[i]
        self._yenile(sec=min(i, len(self.ogeler) - 1) if self.ogeler else None)
        self.degisti.emit()

    def sec(self, i: int):
        if 0 <= i < self.tablo.rowCount():
            self.tablo.selectRow(i)

    def duzenleme_durumu(self, acik: bool):
        """Harita nokta ekleme modunu açtı / kapattı (Esc). Düğme de ona uysun; sinyal tekrar
        gönderilmesin. Mod açılınca son nokta seçilir: tıklamalar rotanın sonuna eklensin."""
        self._duzenleniyor = acik
        self.btn_duzenle.blockSignals(True)
        self.btn_duzenle.setChecked(acik)
        self.btn_duzenle.blockSignals(False)
        if acik and self._inis_oncesi() > 0:
            self.tablo.selectRow(self._inis_oncesi() - 1)
        self._adimlari_guncelle()

    def inis_secimi_durumu(self, asama: int):
        """Harita fareyle iniş seçimine girdi / adım değişti / bitti: üstteki satır ne yapılacağını söylesin."""
        self._inis_secimi = asama
        self._adimlari_guncelle()

    def yenile(self):
        """Harita bir noktayı taşıdı: tabloyu ve özeti güncelle (seçim korunur)."""
        self._yenile(sec=self.tablo.currentRow() if self.tablo.currentRow() >= 0 else None)

    def tema_ayarla(self, gece: bool):
        """Gece / gündüz (gün ışığı): sıradaki adımın düğmesinin vurgusu temaya göre."""
        self._vurgu = VURGU if gece else VURGU_GUNDUZ
        self._adimlari_guncelle()


    def _inis_oncesi(self) -> int:
        """İniş dizisinin başladığı sıra (yoksa öğe sayısı): yeni noktalar bundan önce girer."""
        i = inis_baslangici(self.ogeler)
        return len(self.ogeler) if i < 0 else i

    def _nokta_sayisi(self) -> int:
        return sum(1 for o in self.ogeler if int(o["komut"]) == NAV_WAYPOINT and konumlu_mu(o))

    def _stil(self, w, stil: str):
        if self._stiller.get(id(w)) != stil:
            self._stiller[id(w)] = stil
            w.setStyleSheet(stil)

    def _yenile(self, sec=None):
        self._yaziliyor = True
        self.tablo.setRowCount(len(self.ogeler))
        for i, o in enumerate(self.ogeler):
            komut = int(o["komut"])
            hucreler = [QTableWidgetItem(str(i + 1)), QTableWidgetItem(komut_adi(komut)),
                        QTableWidgetItem("—" if komut in IRTIFASIZ else f"{o['irtifa']:.0f}")]
            for s, h in enumerate(hucreler):
                if s < 2 or komut in IRTIFASIZ or komut == NAV_LAND:
                    h.setFlags(h.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.tablo.setItem(i, s, h)
        self._yaziliyor = False
        if sec is not None and 0 <= sec < len(self.ogeler):
            self.tablo.selectRow(sec)
        self._ozet_yaz()
        self._adimlari_guncelle()

    def _adimlari_guncelle(self):
        """Sıradaki adımın vurgusu, düğme yazıları, 'Sıradaki' satırı, boş kutu / tablo."""
        nokta = self._nokta_sayisi()
        kalkis = any(int(o["komut"]) == NAV_TAKEOFF for o in self.ogeler)
        inis = inis_baslangici(self.ogeler) >= 0
        sirada = 0 if nokta == 0 else 1 if not kalkis else 2 if not inis else 3
        for i, dugme in enumerate(self._adim_dugmeleri):
            vurgu = i == sirada and not (i == 0 and self._duzenleniyor)
            self._stil(dugme, self._vurgu if vurgu else "")
        self.btn_duzenle.setText("■ Nokta Eklemeyi Bitir" if self._duzenleniyor else "+ Haritaya Nokta Ekle")
        self.btn_kalkis.setText("✓ Kalkış Eklendi" if kalkis else "+ Kalkış Ekle")
        self.btn_kalkis.setEnabled(not kalkis)
        self.btn_inis.setText("İnişi Değiştir…" if inis else "+ İniş Ekle…")
        self.btn_yukle.setEnabled(bool(self.ogeler))

        bos = not self.ogeler
        self.bos_kutu.setVisible(bos)
        self.tablo.setVisible(not bos)
        self.lbl_ozet.setVisible(not bos)
        self.btn_ornek.setVisible(bos and not self._duzenleniyor)
        if bos and self._yuklendi and not self._inis_secimi:
            metin, seviye = "✔ Rota uçakta", "iyi"
        else:
            metin, seviye = "", ""
        self.lbl_sirada.setText(metin)
        self.lbl_sirada.setVisible(bool(metin))
        if metin:
            durum_ayarla(self.lbl_sirada, seviye)
        self._dugmeleri_guncelle()

    def _dugmeleri_guncelle(self):
        """Tablo düğmeleri: yapılamayan iş gri görünsün."""
        i = self.tablo.currentRow()
        secili = 0 <= i < len(self.ogeler)
        son = self._inis_oncesi()
        self.btn_sil.setEnabled(secili)
        self.btn_yukari.setEnabled(secili and 0 < i < son)
        self.btn_asagi.setEnabled(secili and i < son - 1)
        self.btn_temizle.setEnabled(bool(self.ogeler))
        self.btn_geri.setEnabled(bool(self._gecmis))
        self.btn_tumune.setEnabled(any(int(o["komut"]) in (NAV_WAYPOINT, NAV_TAKEOFF) for o in self.ogeler))

    def _ozet_yaz(self):
        if not self.ogeler:
            self.lbl_ozet.setText("")
            return
        uzunluk = rota_uzunlugu_m(self.ogeler, tuple(self.ev[:2]) if self.ev else None)
        dakika = uzunluk / max(self.seyir_hizi, 1.0) / 60
        km = f"{uzunluk / 1000:.1f}".replace(".", ",")
        self.lbl_ozet.setText(f"{self._nokta_sayisi()} nokta · {km} km · ~{dakika:.0f} dk")
        self.lbl_ozet.setToolTip(f"Süre {self.seyir_hizi:.0f} m/s seyir hızıyla hesaplandı")
        self._denetle()

    def _denetle(self):
        """Gerçekçi uçuş zarfı: irtifa sınırı, tırmanma dikliği, dönüş yarıçapı (core/ucus_zarfi.py)."""
        self.uyarilar = rota_denetle(self.ogeler, tuple(self.ev[:2]) if self.ev else None, self.seyir_hizi,
                                     self.yatis_derece, (config.UCUS_MIN_IRTIFA_M, config.UCUS_MAX_IRTIFA_M),
                                     config.ROTA_MAX_TIRMANMA_ACISI_DERECE, config.ROTA_KESKIN_DONUS_DERECE)
        if not self.ogeler:
            self.lbl_uyari.setVisible(False)
            return
        if not self.uyarilar:
            self.lbl_uyari.setText(f"✔ Rota uçulabilir ({self.seyir_hizi:.0f} m/s, en çok {self.yatis_derece:.0f}° yatış)")
            durum_ayarla(self.lbl_uyari, "iyi")
        else:
            ilk = self.uyarilar[:3]
            ek = f"\n(+{len(self.uyarilar) - 3} uyarı daha)" if len(self.uyarilar) > 3 else ""
            self.lbl_uyari.setText("\n".join(f"⚠ {m}" for _s, m in ilk) + ek)
            self.lbl_uyari.setToolTip("\n".join(m for _s, m in self.uyarilar))
            durum_ayarla(self.lbl_uyari, "kotu" if any(s_ == "kotu" for s_, _m in self.uyarilar) else "orta")
        self.lbl_uyari.setVisible(True)

    def _hucre_degisti(self, hucre):
        """İrtifa hücresi elle değişti. Tablo burada YENİDEN KURULMAZ (sinyali gönderen hücre
        silinirdi); sadece aynı hücrenin yazısı düzeltilir."""
        if self._yaziliyor or hucre.column() != 2:
            return
        i = hucre.row()
        try:
            deger = float(hucre.text().replace(",", ".").replace("m", "").strip())
        except ValueError:
            deger = None
        if deger is not None:
            komut = int(self.ogeler[i]["komut"])
            if komut == NAV_WAYPOINT:
                en_az, en_cok = config.IRTIFA_KOMUT_ARALIGI
            elif komut == NAV_TAKEOFF:
                en_az, en_cok = config.KALKIS_IRTIFA_ARALIGI
            else:
                en_az, en_cok = 15.0, float(config.UCUS_MAX_IRTIFA_M)
            if not en_az <= deger <= en_cok:
                self.mesaj.emit("uyari", f"{i + 1}. öğenin irtifası {en_az:.0f}–{en_cok:.0f} m arasında olmalı: "
                                         f"{deger:.0f} yerine {min(max(deger, en_az), en_cok):.0f} m yazıldı")
            deger = min(max(deger, en_az), en_cok)
        self._yaziliyor = True
        if deger is None:
            hucre.setText(f"{self.ogeler[i]['irtifa']:.0f}")
        else:
            self.gecmise_ekle()
            self.ogeler[i]["irtifa"] = deger
            hucre.setText(f"{deger:.0f}")
        self._yaziliyor = False
        if deger is not None:
            self._ozet_yaz()
            self._dugmeleri_guncelle()
            self.degisti.emit()

    def _irtifayi_tumune_uygula(self):
        yeni = float(self.spn_irtifa.value())
        hedefler = [o for o in self.ogeler if int(o["komut"]) == NAV_WAYPOINT]
        if not hedefler:
            return
        self.gecmise_ekle()
        for o in hedefler:
            o["irtifa"] = yeni
        self.yenile()
        self.degisti.emit()
        self.mesaj.emit("bilgi", f"{len(hedefler)} noktanın irtifası {yeni:.0f} m yapıldı (kalkış ve iniş dizisi değişmedi)")

    def _secim_degisti(self):
        self.secim_degisti.emit(self.tablo.currentRow())
        self._dugmeleri_guncelle()

    def _secileni_sil(self):
        self.sil(self.tablo.currentRow())

    def _temizle(self):
        if not self.ogeler:
            return
        self.ayarla([])
        self.mesaj.emit("bilgi", "Rota taslağı temizlendi (geri getirmek için '↶ Geri Al')")

    def _tasi(self, yon: int):
        i = self.tablo.currentRow()
        j = i + yon
        son = self._inis_oncesi()
        if not (0 <= i < son and 0 <= j < son):
            return
        self.gecmise_ekle()
        self.ogeler[i], self.ogeler[j] = self.ogeler[j], self.ogeler[i]
        self._yenile(sec=j)
        self.degisti.emit()

    def _dosyadan_ac(self):
        yol, _ = QFileDialog.getOpenFileName(self, "Görev dosyası aç", "",
                                             "Görev dosyası (*.waypoints *.txt);;Tüm dosyalar (*)")
        if not yol:
            return
        try:
            with open(yol, encoding="utf-8-sig") as f:
                _ev, ogeler = wpl_oku(f.read())
        except (OSError, UnicodeDecodeError, ValueError) as hata:
            self.mesaj.emit("hata", f"Görev dosyası açılamadı: {hata}")
            return
        self.ayarla(ogeler)
        self.mesaj.emit("basari", f"Görev dosyası açıldı: {os.path.basename(yol)} ({len(ogeler)} öğe). "
                                  f"Uçağa göndermek için 'Uçağa Yükle'.")

    def _dosyaya_kaydet(self):
        if not self.ogeler:
            self.mesaj.emit("uyari", "Kaydedilecek rota yok")
            return
        yol, _ = QFileDialog.getSaveFileName(self, "Görevi kaydet", "gorev.waypoints",
                                             "Görev dosyası (*.waypoints)")
        if not yol:
            return
        if not yol.lower().endswith((".waypoints", ".txt")):
            yol += ".waypoints"
        try:
            with open(yol, "w", encoding="utf-8") as f:
                f.write(wpl_yaz(self.ogeler, self.ev))
        except OSError as hata:
            self.mesaj.emit("hata", f"Görev dosyası kaydedilemedi: {hata}")
            return
        self.mesaj.emit("basari", f"Rota kaydedildi: {yol}")


SAKIN_RUZGAR_MS = 1.0


def _aci_farki(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def ruzgar_ipucu(yon: float, ruzgar) -> str:
    """İniş penceresindeki rüzgâr satırı ("" = gösterme). yon: pencerede yazan iniş (pist) yönü.
    Rüzgâra karşı inilir: iniş yönü rüzgârın GELDİĞİ yöne yakın olmalı. Pistin iki ucundan
    (yon ve yon + 180°) rüzgâra karşı olanı sayıyla söylenir."""
    if ruzgar is None:
        return ""
    r_yon, r_hiz = ruzgar
    if r_hiz < SAKIN_RUZGAR_MS:
        return ""
    ters = (yon + 180.0) % 360.0
    if _aci_farki(yon, r_yon) <= _aci_farki(ters, r_yon):
        return (f"Rüzgâr {r_yon:.0f}° yönünden {r_hiz:.1f} m/s esiyor. "
                f"İniş yönü {yon:.0f}° zaten rüzgâra karşı: değiştirme.")
    return (f"Rüzgâr {r_yon:.0f}° yönünden {r_hiz:.1f} m/s esiyor. Rüzgâra karşı inmek için "
            f"iniş yönünü {ters:.0f}° yap (pistin öbür ucu).")


class InisPenceresi(QDialog):
    """Sabit kanat iniş dizisinin ayarları. Uçak, temas noktasının gerisinde daire çizerek
    yaklaşma irtifasına alçalır, sonra iniş yönünde temas noktasına iner."""

    def __init__(self, parent, temas: tuple, temas_aciklama: str, yon: float, mesafe: int,
                 irtifa: int, yaricap: int, ruzgar: tuple | None = None, gece: bool = True):
        super().__init__(parent)
        self.setWindowTitle("İniş dizisi ekle")
        d = QVBoxLayout(self)
        if temas_aciklama.startswith("ev"):
            ust = QLabel("Değerler bu pist için hazır.")
            ust.setStyleSheet(f"color: {YESIL[gece]}; font-weight: bold;")
        else:
            ust = QLabel("Ev konumu bilinmiyor: temas noktası harita merkezi.")
            ust.setStyleSheet(f"color: {SARI[gece]}; font-weight: bold;")
        ust.setWordWrap(True)
        d.addWidget(ust)
        ust.setToolTip("Uçak rotanın son noktasından sonra pistin gerisinde daire çizerek alçalır, "
                       "sonra pist yönünde düz uçup temas noktasına (ev) iner.\n"
                       f"Temas noktası: {temas_aciklama} ({temas[0]:.6f}, {temas[1]:.6f}).\n"
                       "Haritada Seç…: önce temas noktasına, sonra alçalma dairesinin yerine tıklanır.\n"
                       "Ekledikten sonra noktalar haritada sürüklenebilir.")

        form = QFormLayout()
        self.spn_yon = QDoubleSpinBox()
        self.spn_yon.setRange(0, 359)
        self.spn_yon.setDecimals(0)
        self.spn_yon.setWrapping(True)
        self.spn_yon.setSuffix("°")
        self.spn_yon.setValue(yon)
        self.spn_yon.setToolTip("Uçak inerken burnunun baktığı yön (pusula derecesi; 90° = doğu).\n"
                                f"Pistin iki ucu birbirinin tersidir: {yon:.0f}° ya da {(yon + 180) % 360:.0f}°.")
        self.spn_mesafe = self._sayi(150, 3000, 50, mesafe)
        self.spn_mesafe.setToolTip("Alçalma dairesinin temas noktasına uzaklığı.\n"
                                   "Uçak daireden çıkınca bu kadar düz uçup iner.")
        self.spn_irtifa = self._sayi(15, 300, 5, irtifa)
        self.spn_irtifa.setToolTip("Uçağın dairede döne döne ineceği yükseklik (kalkış noktasına göre).\n"
                                   "Buradan piste süzülür.")
        self.spn_yaricap = self._sayi(40, 500, 10, yaricap)
        self.spn_yaricap.setToolTip("Alçalma dairesinin büyüklüğü. Çok küçük olursa uçak o kadar dar dönemez.")
        form.addRow("Pist yönü:", self.spn_yon)
        form.addRow("Yaklaşma mesafesi:", self.spn_mesafe)
        form.addRow("Yaklaşma irtifası:", self.spn_irtifa)
        form.addRow("Alçalma dairesi yarıçapı:", self.spn_yaricap)
        d.addLayout(form)
        ipucu_metni = ruzgar_ipucu(yon, ruzgar)
        if ipucu_metni:
            ipucu = QLabel(ipucu_metni)
            ipucu.setWordWrap(True)
            ipucu.setStyleSheet(f"color: {SARI[gece]};")
            d.addWidget(ipucu)
        kutu = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.haritada_sec = False
        btn_harita = kutu.addButton("Haritada Seç…", QDialogButtonBox.ButtonRole.ActionRole)
        btn_harita.setToolTip("Temas noktasını ve yaklaşma yönünü haritada fareyle seç: önce tekerin\n"
                              "piste değeceği yere, sonra uçağın daire çizip alçalacağı yere tıkla.\n"
                              "Yaklaşma irtifası ve daire yarıçapı bu pencereden alınır.")
        btn_harita.clicked.connect(self._haritada_sec)
        kutu.accepted.connect(self.accept)
        kutu.rejected.connect(self.reject)
        d.addWidget(kutu)

    def _haritada_sec(self):
        self.haritada_sec = True
        self.accept()

    @staticmethod
    def _sayi(en_az: int, en_cok: int, adim: int, deger: int) -> QSpinBox:
        s = QSpinBox()
        s.setRange(en_az, en_cok)
        s.setSingleStep(adim)
        s.setSuffix(" m")
        s.setValue(int(deger))
        return s

    def degerler(self) -> dict:
        return {"yon": self.spn_yon.value(), "mesafe": self.spn_mesafe.value(),
                "irtifa": self.spn_irtifa.value(), "yaricap": self.spn_yaricap.value()}
