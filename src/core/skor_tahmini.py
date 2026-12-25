from dataclasses import dataclass

import config


@dataclass
class Kalem:
    ad: str
    deger: str
    puan: float
    seviye: str = ""
    ipucu: str = ""


@dataclass
class SkorTahmini:
    kilit_otonom: int = 0
    kilit_elle: int = 0
    hatali_kilit: int = 0
    kamikaze_yapildi: bool = False
    hss_sn: float = 0.0
    hss_kesintisiz: float = 0.0
    sinir_cikis: int = 0
    sinir_cezasi: int = 0
    sinir_disinda_sn: float = 0.0
    manuel_gecis: int = 0
    ucus_sn: float = 0.0
    otonom_sn: float = 0.0
    telemetri_kayip_sn: float = 0.0
    telemetri_en_uzun: float = 0.0
    kalkis_otonom: bool | None = None
    inis_otonom: bool | None = None
    ihrac: bool = False
    paket_gonderildi: bool = False
    ftp_son_tarih: float | None = None
    ftp_yapildi: bool = False
    ftp_kacirildi: bool = False
    _havada: bool = False
    _son: float | None = None
    _disarida: bool = False
    _cikis_cezali: bool = False
    _otonom: bool | None = None
    _kayip_suren: float = 0.0

    def sifirla(self):
        self.__init__()

    def guncelle(self, simdi: float, havada: bool, otonom: bool, hss_icinde: bool, sinir_disinda: bool,
                 telemetri_yasi: float | None):
        """simdi: monotonic saniye. telemetri_yasi: son BAŞARILI telemetri paketinden beri geçen süre
        (sunucuya bağlı değilken None)."""
        dt = 0.0 if self._son is None else min(max(simdi - self._son, 0.0), 1.0)
        self._son = simdi
        if havada and not self._havada and self.kalkis_otonom is None:
            self.kalkis_otonom = otonom
        if not havada and self._havada and self.ucus_sn > 10:
            self.inis_otonom = otonom
        self._havada = havada
        if havada:
            self.ucus_sn += dt
            if otonom:
                self.otonom_sn += dt
            if self._otonom is True and not otonom:
                self.manuel_gecis += 1
            self._otonom = otonom
            if hss_icinde:
                self.hss_sn += dt
                self.hss_kesintisiz += dt
            else:
                self.hss_kesintisiz = 0.0
            if sinir_disinda and not self._disarida:
                self.sinir_cikis += 1
                self._cikis_cezali = False
                self.sinir_disinda_sn = 0.0
                if self.sinir_cikis > config.KURAL_SINIR_HAK and not self._cikis_cezali:
                    self.sinir_cezasi += 1
                    self._cikis_cezali = True
            if sinir_disinda:
                self.sinir_disinda_sn += dt
                if self.sinir_disinda_sn > config.KURAL_SINIR_SURE_SN and not self._cikis_cezali:
                    self.sinir_cezasi += 1
                    self._cikis_cezali = True
            self._disarida = sinir_disinda
            if telemetri_yasi is not None and telemetri_yasi > config.KURAL_TELEMETRI_GECIKME_SN:
                self.telemetri_kayip_sn += dt
                self._kayip_suren += dt
                self.telemetri_en_uzun = max(self.telemetri_en_uzun, self._kayip_suren)
                if self._kayip_suren > config.KURAL_TELEMETRI_IHRAC_SN:
                    self.ihrac = True
            else:
                self._kayip_suren = 0.0
        else:
            self._disarida = False
            self.hss_kesintisiz = 0.0
            self._kayip_suren = 0.0
        if self.ftp_son_tarih is not None and simdi >= self.ftp_son_tarih:
            self.ftp_son_tarih = None
            self.ftp_kacirildi = True

    def kilitlenme(self, otonom: bool, simdi: float):
        """Sunucuya kabul edilen bir kilitlenme paketi gitti."""
        if otonom:
            self.kilit_otonom += 1
        else:
            self.kilit_elle += 1
        self.paket_gonderildi = True

    def kamikaze(self):
        self.kamikaze_yapildi = True
        self.paket_gonderildi = True

    def musabaka_bitti(self, simdi: float) -> bool:
        """DISARM: paket gönderildiyse FTP geri sayımı başlar (bir kez). Dönüş: sayım başladı mı."""
        if self.paket_gonderildi and self.ftp_son_tarih is None and not (self.ftp_yapildi or self.ftp_kacirildi):
            self.ftp_son_tarih = simdi + config.KURAL_FTP_SURE_SN
            return True
        return False

    @property
    def ftp_bekliyor(self) -> bool:
        return self.ftp_son_tarih is not None

    def ftp_yuklendi(self):
        """Müsabaka videosu FTP'ye yüklendi (otomatik ya da operatör)."""
        self.ftp_son_tarih = None
        self.ftp_yapildi = True

    @property
    def otonomi(self) -> float:
        return self.otonom_sn / self.ucus_sn if self.ucus_sn > 1 else 1.0

    def kalemler(self, simdi: float) -> list:
        k = config
        kalemler = []
        kilit_puan = self.kilit_otonom * k.KURAL_PUAN_OTONOM_KILIT + self.kilit_elle * k.KURAL_PUAN_ELLE_KILIT
        toplam_kilit = self.kilit_otonom + self.kilit_elle
        elle = f" ({self.kilit_elle} elle)" if self.kilit_elle else ""
        kalemler.append(Kalem("Kilitlenme", f"{toplam_kilit}{elle}",
                              kilit_puan, "iyi" if toplam_kilit else "",
                              f"Otonom +{k.KURAL_PUAN_OTONOM_KILIT}, elle +{k.KURAL_PUAN_ELLE_KILIT}"))
        kalemler.append(Kalem("Kamikaze", "✔" if self.kamikaze_yapildi else "—",
                              k.KURAL_PUAN_KAMIKAZE if self.kamikaze_yapildi else 0,
                              "iyi" if self.kamikaze_yapildi else "", f"Bir kez +{k.KURAL_PUAN_KAMIKAZE}"))
        if self.kalkis_otonom is not None:
            kalemler.append(Kalem("Kalkış", "otonom" if self.kalkis_otonom else "elle",
                                  k.KURAL_PUAN_OTONOM_KALKIS if self.kalkis_otonom else 0,
                                  "iyi" if self.kalkis_otonom else "orta", f"Otonom kalkış +{k.KURAL_PUAN_OTONOM_KALKIS}"))
        if self.inis_otonom is not None:
            kalemler.append(Kalem("İniş", "otonom" if self.inis_otonom else "elle",
                                  k.KURAL_PUAN_OTONOM_INIS if self.inis_otonom else 0,
                                  "iyi" if self.inis_otonom else "orta", f"Otonom iniş +{k.KURAL_PUAN_OTONOM_INIS}"))
        if getattr(k, "CANLI_GORUNTU_AKTARIMI", False):
            kalemler.append(Kalem("Canlı görüntü", "aktarılıyor", k.KURAL_PUAN_CANLI_GORUNTU, "iyi",
                                  f"Sunucuya canlı video +{k.KURAL_PUAN_CANLI_GORUNTU}"))
        if self.hatali_kilit:
            kalemler.append(Kalem("Hatalı kilit", str(self.hatali_kilit), self.hatali_kilit * k.KURAL_CEZA_HATALI_KILIT,
                                  "kotu", "Reddedilen kilitlenme paketi"))
        hss_seviye = "kotu" if self.hss_kesintisiz > 0 else ("orta" if self.hss_sn else "")
        hss_deger = f"{self.hss_sn:.0f} sn"
        if self.hss_kesintisiz > 0:
            hss_deger += f" · iniş {max(0.0, k.KURAL_HSS_INIS_SN - self.hss_kesintisiz):.0f} sn"
        kalemler.append(Kalem("HSS", hss_deger, round(self.hss_sn) * k.KURAL_CEZA_HSS_SANIYE, hss_seviye,
                              f"Her saniye {k.KURAL_CEZA_HSS_SANIYE}; {k.KURAL_HSS_INIS_SN:.0f} sn'de iniş istenir"))
        sinir_deger = f"{self.sinir_cikis} çıkış"
        if self._disarida:
            sinir_deger += f" · {self.sinir_disinda_sn:.0f}/{k.KURAL_SINIR_SURE_SN:.0f} sn"
        sinir_seviye = "kotu" if self._disarida or self.sinir_cezasi else ("orta" if self.sinir_cikis else "")
        kalemler.append(Kalem("Sınır", sinir_deger, self.sinir_cezasi * k.KURAL_CEZA_SINIR, sinir_seviye,
                              f"Tek çıkışta {k.KURAL_SINIR_SURE_SN:.0f} sn'den uzun ya da "
                              f"{k.KURAL_SINIR_HAK + 1}. çıkış "
                              f"{k.KURAL_CEZA_SINIR}"))
        fazla = max(0, self.manuel_gecis - k.KURAL_MANUEL_HAK)
        kalemler.append(Kalem("Elle geçiş", f"{self.manuel_gecis} / {k.KURAL_MANUEL_HAK}", fazla * k.KURAL_CEZA_MANUEL,
                              "kotu" if fazla else ("orta" if self.manuel_gecis >= k.KURAL_MANUEL_HAK else ""),
                              f"{k.KURAL_MANUEL_HAK} hak; sonrakiler {k.KURAL_CEZA_MANUEL}"))
        otonomi = self.otonomi
        dusuk = self.ucus_sn > 30 and otonomi < k.KURAL_OTONOMI_ESIK
        self._otonomi_dusuk = dusuk
        kalemler.append(Kalem("Otonomi", f"%{otonomi * 100:.0f}", k.KURAL_CEZA_OTONOMI if dusuk else 0,
                              "kotu" if dusuk else ("orta" if otonomi < k.KURAL_OTONOMI_ESIK + 0.1 else "iyi"),
                              f"%{k.KURAL_OTONOMI_ESIK * 100:.0f}'in altı: {k.KURAL_CEZA_OTONOMI} ve puanlar "
                              f"alınmaz"))
        tel_seviye = ("kotu" if self._kayip_suren > k.KURAL_TELEMETRI_IHRAC_SN / 2
                      else ("orta" if self.telemetri_kayip_sn > 0 else ""))
        tel_deger = f"{self.telemetri_kayip_sn:.0f} sn kayıp"
        if self._kayip_suren > 0:
            tel_deger += f" · şu an {self._kayip_suren:.0f} sn"
        kalemler.append(Kalem("Telemetri", tel_deger,
                              round(self.telemetri_kayip_sn * k.KURAL_CEZA_TELEMETRI_SANIYE, 1) or 0.0,
                              tel_seviye, f"Her saniye {k.KURAL_CEZA_TELEMETRI_SANIYE}; "
                                          f"{k.KURAL_TELEMETRI_IHRAC_SN:.0f} sn'den uzun kesinti ihraç"))
        if self.ihrac:
            kalemler.append(Kalem("İhraç", f"> {k.KURAL_TELEMETRI_IHRAC_SN:.0f} sn kesinti", k.KURAL_CEZA_IHRAC, "kotu",
                                  f"{k.KURAL_TELEMETRI_IHRAC_SN:.0f} sn'den uzun eksik ya da sabit telemetri "
                                  f"{k.KURAL_CEZA_IHRAC}"))
        if self.ftp_son_tarih is not None or self.ftp_kacirildi or self.ftp_yapildi:
            if self.ftp_son_tarih is not None:
                kalan = max(0.0, self.ftp_son_tarih - simdi)
                deger, seviye = f"{int(kalan // 60):02d}:{int(kalan % 60):02d}", "kotu" if kalan < 120 else "orta"
            else:
                deger, seviye = ("süre geçti", "kotu") if self.ftp_kacirildi else ("yüklendi", "iyi")
            kalemler.append(Kalem("FTP", deger, k.KURAL_CEZA_FTP if self.ftp_kacirildi else 0, seviye,
                                  f"Müsabaka bitince {k.KURAL_FTP_SURE_SN // 60:.0f} dk içinde müsabaka videosu "
                                  f"FTP'ye; yoksa {k.KURAL_CEZA_FTP}"))
        return kalemler

    def toplam(self, simdi: float) -> float:
        kalemler = self.kalemler(simdi)
        arti = sum(k.puan for k in kalemler if k.puan > 0)
        if getattr(self, "_otonomi_dusuk", False):
            arti = 0
        eksi = sum(k.puan for k in kalemler if k.puan < 0)
        if config.KURAL_CEZA_TAVANI:
            eksi = max(eksi, -abs(config.KURAL_CEZA_TAVANI))
        return arti + eksi
