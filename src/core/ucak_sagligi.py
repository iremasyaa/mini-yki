EKF_ESIK = (0.5, 0.8)
TITRESIM_ESIK = (30.0, 60.0)
VERI_ESKI_SN = 5.0
KIRPMA_PENCERE_SN = 30.0

EKF_ATTITUDE = 1
EKF_POS_HORIZ_ABS = 16
EKF_UNINITIALIZED = 1024
EKF_GPS_GLITCH = 32768

EKF_ADLARI = (("ekf_hiz", "hız"), ("ekf_yatay", "yatay konum"), ("ekf_dikey", "dikey konum"),
              ("ekf_pusula", "pusula"), ("ekf_arazi", "arazi"))


def _seviye(deger: float, esik) -> str:
    sari, kirmizi = esik
    return "kotu" if deger >= kirmizi else ("orta" if deger >= sari else "iyi")


def _ondalik(deger: float) -> str:
    return f"{deger:.2f}".replace(".", ",")


def ekf_durumu(v, simdi: float) -> dict:
    """{"seviye", "deger" (0..1, en kötü varyans), "yazi", "ipucu"} — seviye "" = veri yok."""
    if not getattr(v, "ekf_zaman", 0) or simdi - v.ekf_zaman > VERI_ESKI_SN:
        return {"seviye": "", "deger": None, "yazi": "veri yok",
                "ipucu": "Uçaktan EKF_STATUS_REPORT gelmiyor (bağlantı yok ya da uçak göndermiyor)"}
    degerler = [(ad, float(getattr(v, alan, 0.0))) for alan, ad in EKF_ADLARI]
    en_kotu_ad, en_kotu = max(degerler, key=lambda x: x[1])
    seviye = _seviye(en_kotu, EKF_ESIK)
    bayrak = int(getattr(v, "ekf_bayrak", 0))
    sorunlar = []
    if bayrak & EKF_UNINITIALIZED:
        sorunlar.append("EKF başlamadı")
    if not bayrak & EKF_ATTITUDE:
        sorunlar.append("yön tahmini yok")
    if bayrak & EKF_GPS_GLITCH:
        sorunlar.append("GPS sıçraması")
    if sorunlar:
        seviye = "kotu"
    elif getattr(v, "gps_fix", 0) >= 3 and not bayrak & EKF_POS_HORIZ_ABS and seviye == "iyi":
        seviye = "orta"
        sorunlar.append("konum hazır değil")
    yazi = {"iyi": "iyi", "orta": "dikkat", "kotu": "kötü"}[seviye]
    if sorunlar:
        yazi = sorunlar[0]
    ipucu = ("EKF varyansları (0 = emin, 1 = güvenilmez; 0,5 sarı, 0,8 kırmızı):\n"
             + "\n".join(f"  {ad}: {_ondalik(d)}" for ad, d in degerler)
             + f"\nEn kötüsü: {en_kotu_ad}"
             + (f"\nSorun: {', '.join(sorunlar)}" if sorunlar else "")
             + ("\n(konum hazır değil: GPS var ama EKF mutlak konumu henüz kullanmıyor; kalkıştan önce düzelmeli)"
                if "konum hazır değil" in sorunlar else ""))
    return {"seviye": seviye, "deger": min(1.0, max(0.0, en_kotu)), "yazi": yazi, "ipucu": ipucu}


class TitresimIzleyici:
    """Kırpma sayısının son KIRPMA_PENCERE_SN içinde artıp artmadığını izler."""

    def __init__(self):
        self._gecmis: list = []

    def durum(self, v, simdi: float) -> dict:
        if not getattr(v, "titresim_zaman", 0) or simdi - v.titresim_zaman > VERI_ESKI_SN:
            return {"seviye": "", "deger": None, "yazi": "veri yok",
                    "ipucu": "Uçaktan VIBRATION gelmiyor (bağlantı yok ya da uçak göndermiyor)"}
        eksenler = (("X", float(v.titresim_x)), ("Y", float(v.titresim_y)), ("Z", float(v.titresim_z)))
        eksen, en_kotu = max(eksenler, key=lambda x: x[1])
        kirpma = int(getattr(v, "kirpma", 0))
        if not self._gecmis or self._gecmis[-1][1] != kirpma:
            self._gecmis.append((simdi, kirpma))
        self._gecmis = [g for g in self._gecmis if simdi - g[0] <= KIRPMA_PENCERE_SN] or [(simdi, kirpma)]
        artti = kirpma > self._gecmis[0][1]
        seviye = _seviye(en_kotu, TITRESIM_ESIK)
        if artti and seviye == "iyi":
            seviye = "orta"
        yazi = f"{en_kotu:.0f} m/s²" + (" · kırpma artıyor" if artti else "")
        ipucu = ("İvmeölçer titreşimi (30 m/s² sarı, 60 kırmızı):\n"
                 + "\n".join(f"  {ad}: {d:.1f} m/s²" for ad, d in eksenler)
                 + f"\nKırpma (ivmeölçer doyması) toplam: {kirpma}"
                 + (f", son {KIRPMA_PENCERE_SN:.0f} sn'de arttı: sarsıntı fazla" if artti else ""))
        return {"seviye": seviye, "deger": en_kotu, "yazi": yazi, "ipucu": ipucu}
