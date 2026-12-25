SEBEPLER = (
    (("do_land_start",), "rtl_autoland",
     "Rotada iniş dizisi (DO_LAND_START) var ama RTL_AUTOLAND = 0 (kapalı)",
     "RTL_AUTOLAND = 3 yapın: ☰ Diğer → \"RTL_AUTOLAND'ı düzelt\" (ya da Mission Planner → "
     "Config → Full Parameter List). Rotadan iniş dizisini silmek de çözer."),
    (("throttle",), "gaz",
     "Gaz kolu en altta değil (ya da gaz kanalı yüksek)",
     "Kumandada gazı en alta indirin; simülasyonda RC gerekmez"),
    (("radio failsafe",), "rc",
     "Kumanda (RC) bağlantısı yok: radyo failsafe",
     "Kumandayı açın, alıcının bağlı olduğunu kontrol edin"),
    (("rc not",), "rc",
     "Kumanda (RC) bulunamadı ya da kalibre değil",
     "Mission Planner → Setup → Radio Calibration"),
    (("waiting for rc",), "rc",
     "Kumanda (RC) sinyali bekleniyor",
     "Kumandayı açın; alıcının bağlı olduğunu kontrol edin"),
    (("radio",), "rc",
     "Kumanda (RC) ayarlarında sorun var",
     "Mission Planner → Setup → Radio Calibration"),
    (("compass",), "pusula",
     "Pusula kalibre değil ya da pusulalar tutarsız",
     "Mission Planner → Setup → Mandatory Hardware → Compass kalibrasyonu"),
    (("mag",), "pusula",
     "Manyetik alan beklenenden farklı (yakında metal / mıknatıs olabilir)",
     "Uçağı metalden uzaklaştırın; sürerse pusula kalibrasyonu"),
    (("gps",), "gps",
     "GPS kilidi yok ya da zayıf",
     "Açık alanda 3D fix ve yeterli uydu bekleyin"),
    (("waiting for home",), "ekf",
     "Ev konumu henüz belli değil (GPS bekleniyor)",
     "Birkaç saniye bekleyin; GPS kilitlenince düzelir"),
    (("ekf",), "ekf",
     "Konum / yön tahmini (EKF) hazır değil",
     "Birkaç saniye bekleyin; uçağı hareket ettirmeyin"),
    (("ahrs",), "ekf",
     "Duruş tahmini (AHRS) hazır değil",
     "Birkaç saniye bekleyin; uçağı hareket ettirmeyin"),
    (("airspeed",), "pitot",
     "Hava hızı sensörü (pitot) sağlıksız",
     "Pitot kapağını çıkarın, borusunu kontrol edin"),
    (("safety",), "safety",
     "Güvenlik düğmesine basılmadı",
     "Pixhawk'ın güvenlik düğmesine basılı tutun (ya da BRD_SAFETY_DEFLT = 0)"),
    (("batt",), "batarya",
     "Batarya düşük ya da ölçülmüyor",
     "Bataryayı değiştirin; BATT_ ayarlarını kontrol edin"),
    (("fence",), "sinir",
     "Sınır (geofence) sorunu: uçak sınırın dışında, sınır geçersiz ya da konum yok",
     "Uçağı sınırın içine alın ya da sınırı yeniden yükleyin (Sınır sekmesi)"),
    (("mode",), "mod",
     "Bu uçuş modunda ARM olunmuyor",
     "MANUAL, FBWA ya da AUTO'ya geçip yeniden deneyin"),
    (("log",), "log",
     "Kayıt (log) hatası",
     "SD kartı kontrol edin"),
    (("gyro",), "imu",
     "Jiroskop kalibre değil ya da tutarsız",
     "Uçağı hareketsiz tutup yeniden başlatın; sürerse Accel kalibrasyonu"),
    (("accel",), "imu",
     "İvmeölçer kalibre değil ya da tutarsız",
     "Mission Planner → Setup → Accel Calibration"),
    (("ins not",), "imu",
     "IMU (jiroskop / ivmeölçer) hazır değil",
     "Uçağı hareketsiz tutup bekleyin"),
    (("mission",), "rota",
     "Görev rotasında sorun var",
     "Rotayı yeniden oluşturup uçağa yükleyin"),
    (("voltage",), "voltaj",
     "Kart voltajı uygun değil",
     "Güç modülünü ve kabloları kontrol edin"),
)


def cevir(sebep: str) -> tuple:
    """'PreArm: ...' sebebi -> (Türkçe açıklama, çözüm, kod). Bilinmeyen: (sebep, "", "")."""
    metin = str(sebep or "").strip()
    if metin.lower().startswith("prearm:"):
        metin = metin[7:].strip()
    kucuk = metin.lower()
    for parcalar, kod, aciklama, cozum in SEBEPLER:
        if all(p in kucuk for p in parcalar):
            return aciklama, cozum, kod
    return metin, "", ""


def ozet(sebepler) -> list:
    """Sebep listesi -> [(Türkçe açıklama, çözüm, kod, orijinal)] (aynı kod bir kez)."""
    sonuc, gorulen = [], set()
    for s in sebepler or ():
        aciklama, cozum, kod = cevir(s)
        anahtar = kod or aciklama
        if anahtar in gorulen:
            continue
        gorulen.add(anahtar)
        sonuc.append((aciklama, cozum, kod, s))
    return sonuc
