from dataclasses import dataclass, replace


@dataclass
class TelemetriVerisi:
    bagli: bool = False
    mod: str = "-"
    arm: bool = False
    son_heartbeat: float = 0.0

    enlem: float = 0.0
    boylam: float = 0.0
    irtifa: float = 0.0
    konum_var: bool = False

    yatis: float = 0.0
    dikilme: float = 0.0
    yonelme: float = 0.0

    hava_hizi: float = 0.0
    yer_hizi: float = 0.0
    gaz: int = 0

    batarya_voltaj: float = 0.0
    batarya_yuzde: int = -1
    batarya_akim: float = -1.0

    gps_fix: int = 0
    uydu_sayisi: int = 0

    tirmanma: float = 0.0
    gps_saati_us: int = 0
    ev_enlem: float = 0.0
    ev_boylam: float = 0.0
    ev_var: bool = False

    hedef_yatis: float = 0.0
    hedef_dikilme: float = 0.0
    hedef_yon: float = 0.0
    nokta_mesafe: float = 0.0
    nav_zaman: float = 0.0
    irtifa_hatasi: float = 0.0
    hiz_hatasi: float = 0.0
    rc_kanallari: tuple = ()

    paket_kaybi: float = 0.0
    mesaj_hizi: float = 0.0
    rssi: int = -1
    uzak_rssi: int = -1
    son_mesaj: float = 0.0

    ruzgar_yon: float = 0.0
    ruzgar_hiz: float = -1.0
    gorev_sira: int = -1
    gorev_toplam: int = 0
    hazir: int = -1
    prearm_mesajlari: tuple = ()

    ekf_bayrak: int = 0
    ekf_hiz: float = 0.0
    ekf_yatay: float = 0.0
    ekf_dikey: float = 0.0
    ekf_pusula: float = 0.0
    ekf_arazi: float = 0.0
    ekf_zaman: float = 0.0
    titresim_x: float = 0.0
    titresim_y: float = 0.0
    titresim_z: float = 0.0
    kirpma: int = 0
    titresim_zaman: float = 0.0

    # Uçaktan okunan parametreler (okunmadıysa -1). Hız / kalkış / dönüş ayarları bunları gösterir.
    seyir_hizi_param: float = -1.0
    hiz_min_param: float = -1.0
    hiz_max_param: float = -1.0
    kalkis_irtifa_param: float = -1.0
    yatis_limiti_param: float = -1.0
    tirmanma_max_param: float = -1.0
    alcalma_max_param: float = -1.0
    modlar: tuple = ()

    def kopya(self) -> "TelemetriVerisi":
        """Bu nesnenin birebir kopyasını döndürür.

        Neden kopya? MAVLink thread'i bu nesneyi sürekli güncelliyor.
        Arayüz okurken değerler yarıda değişirse (ör. enlem yeni, boylam eski)
        tutarsız bir konum görürüz. Bu yüzden arayüze hep bir "fotoğraf"
        (snapshot) veriyoruz; arayüz o fotoğrafla rahatça çalışır.
        """
        return replace(self)

    @property
    def otonom_mu(self) -> bool:
        """Uçak otonom bir modda mı? (Sunucuya 'iha_otonom' olarak gidiyor.)

        @property sayesinde bunu fonksiyon gibi değil alan gibi okuruz:
            veri.otonom_mu   (parantez yok)
        """
        return self.mod in ("AUTO", "GUIDED", "RTL", "LOITER", "TAKEOFF", "CIRCLE")

    @property
    def eve_uzaklik_m(self) -> float:
        """Uçağın eve (kalkış noktasına) uzaklığı, metre. Ev bilinmiyorsa -1."""
        if not (self.ev_var and self.konum_var):
            return -1.0
        return mesafe_m(self.enlem, self.boylam, self.ev_enlem, self.ev_boylam)


def mesafe_m(enlem1: float, boylam1: float, enlem2: float, boylam2: float) -> float:
    """İki GPS noktası arası mesafe (metre), haversine formülü.

    Dünya'yı yarıçapı 6.371 km olan bir küre kabul eder. Birkaç km'lik
    yarışma alanında hata santimetre seviyesindedir.
    """
    import math
    r = 6_371_000.0
    p1, p2 = math.radians(enlem1), math.radians(enlem2)
    dp = p2 - p1
    dl = math.radians(boylam2 - boylam1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
