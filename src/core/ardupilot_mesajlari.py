import getpass
import os
import re

from core.prearm import cevir as prearm_cevir

_CEVIRILER = [
    (r"ArduPilot Ready", "ArduPilot hazır"),
    (r"Init ArduPlane", "ArduPlane başlatılıyor"),
    (r"Initialising ArduPilot", "ArduPilot başlatılıyor"),
    (r"Ground start complete", "Yer başlatması tamamlandı"),
    (r"Beginning INS calibration.*", "IMU kalibrasyonu başladı, uçağı oynatmayın"),
    (r"Calibrating barometer", "Barometre kalibre ediliyor"),
    (r"Barometer (\d+) calibration complete", r"Barometre \1 kalibre edildi"),
    (r"Barometer calibration complete", "Barometre kalibre edildi"),
    (r"Airspeed (\d+) calibration started", r"Hava hızı sensörü \1 kalibre ediliyor"),
    (r"Airspeed (\d+) calibrated", r"Hava hızı sensörü \1 kalibre edildi"),
    (r"Airspeed sensor calibrated", "Hava hızı sensörü kalibre edildi"),
    (r"Param space used: (.*)", r"Parametre alanı: \1"),
    (r"IMU(\d+): fast sampling enabled (.*)", r"IMU\1 hızlı örnekleme açık \2"),
    (r"Field Elevation Set: (-?\d+)m", r"Saha yüksekliği: \1 m"),
    (r"GPS (\d+): probing for (.*) at (\d+) baud", r"GPS \1 aranıyor: \2, \3 baud"),
    (r"GPS (\d+): detected (?:as )?(.*)", r"GPS \1 bulundu: \2"),
    (r"GPS (\d+): specified as (.*)", r"GPS \1: \2"),
    (r"GPS Glitch cleared", "GPS bozulması geçti"),
    (r"GPS Glitch", "GPS bozulması"),
    (r"GPS (\d+) lost", r"GPS \1 kayboldu"),
    (r"EKF(\d) IMU(\d) MAG(\d) initial yaw alignment complete", r"EKF\1 IMU\2: ilk yön hizalaması tamam"),
    (r"EKF(\d) IMU(\d) MAG(\d) in-flight yaw alignment complete", r"EKF\1 IMU\2: uçuşta yön hizalaması tamam"),
    (r"EKF(\d) IMU(\d) in-flight yaw alignment complete", r"EKF\1 IMU\2: uçuşta yön hizalaması tamam"),
    (r"EKF(\d) IMU(\d) tilt alignment complete", r"EKF\1 IMU\2: eğim hizalaması tamam"),
    (r"EKF(\d) IMU(\d) initialised", r"EKF\1 IMU\2 başlatıldı"),
    (r"EKF(\d) IMU(\d) is using GPS", r"EKF\1 IMU\2 GPS kullanıyor"),
    (r"EKF(\d) IMU(\d) origin set", r"EKF\1 IMU\2 başlangıç noktası ayarlandı"),
    (r"EKF(\d) IMU(\d) forced reset", r"EKF\1 IMU\2 sıfırlandı"),
    (r"EKF(\d) IMU(\d) ground mag anomaly, yaw re-aligned", r"EKF\1 IMU\2: yerde pusula sapması, yön yeniden hizalandı"),
    (r"EKF primary changed:\s*(\d+)", r"Ana EKF değişti: \1"),
    (r"EKF variance", "EKF tutarsızlığı"),
    (r"AHRS: EKF(\d) active", r"AHRS: EKF\1 kullanılıyor"),
    (r"AHRS: DCM active", "AHRS: DCM kullanılıyor"),
    (r"Arming motors", "Motorlar arm ediliyor"),
    (r"Throttle armed", "Motor arm edildi"),
    (r"Throttle disarmed", "Motor disarm edildi"),
    (r"Disarming motors", "Motorlar disarm ediliyor"),
    (r"Throttle failsafe off", "Gaz emniyeti normale döndü"),
    (r"Throttle failsafe on", "Gaz emniyeti devrede"),
    (r"Failsafe\. Short event on: (.*)", r"Kısa emniyet olayı: \1"),
    (r"Failsafe\. Long event on: (.*)", r"Uzun emniyet olayı: \1"),
    (r"Short failsafe cleared", "Kısa emniyet olayı bitti"),
    (r"Long failsafe cleared", "Uzun emniyet olayı bitti"),
    (r"Short Failsafe Cleared", "Kısa emniyet olayı bitti"),
    (r"Long Failsafe Cleared", "Uzun emniyet olayı bitti"),
    (r"Battery (\d+) is low (.*)", r"Batarya \1 düşük \2"),
    (r"Battery (\d+) is critical (.*)", r"Batarya \1 kritik \2"),
    (r"GCS Failsafe On", "Yer istasyonu emniyeti devrede"),
    (r"GCS Failsafe Off", "Yer istasyonu emniyeti bitti"),
    (r"Fence breached", "Sınır ihlali"),
    (r"Fence Breach.*", "Sınır ihlali"),
    (r"Fence enabled", "Sınır açık"),
    (r"Fence disabled", "Sınır kapalı"),
    (r"Flight plan received", "Rota alındı"),
    (r"Mission: (\d+) Takeoff", r"Görev \1: kalkış"),
    (r"Mission: (\d+) WP", r"Görev \1: nokta"),
    (r"Mission: (\d+) Land", r"Görev \1: iniş"),
    (r"Mission: (\d+) RTL", r"Görev \1: eve dönüş"),
    (r"Mission: (\d+) LandStart", r"Görev \1: iniş başlangıcı"),
    (r"Mission: (\d+) (.*)", r"Görev \1: \2"),
    (r"Reached waypoint #(\d+) dist (\d+)m", r"\1. noktaya ulaşıldı (\2 m)"),
    (r"Passed waypoint #(\d+) dist (\d+)m", r"\1. nokta geçildi (\2 m)"),
    (r"Reached command #(\d+)", r"\1. komut tamamlandı"),
    (r"Executing nav command ID #(\d+)", r"Görev komutu uygulanıyor: \1"),
    (r"Takeoff complete at (.*)", r"Kalkış tamamlandı: \1"),
    (r"Takeoff to (.*)", r"Kalkış: \1"),
    (r"Flare (.*)", r"İniş düzlemesi: \1"),
    (r"Land complete", "İniş tamamlandı"),
    (r"Landed", "İndi"),
    (r"Mode change to (\S+) failed: (.*)", r"\1 moduna geçilemedi: \2"),
    (r"Mode change to (\S+) failed", r"\1 moduna geçilemedi"),
]
_DERLI = [(re.compile(rf"^{desen}$"), karsilik) for desen, karsilik in _CEVIRILER]


def turkcele(metin: str) -> str:
    """Bilinen ArduPilot mesajını Türkçeye çevirir; bilinmiyorsa aynen döner."""
    metin = metin.strip()
    for onek, bas in (("prearm:", "Arm engeli"), ("arm:", "Arm reddedildi")):
        if metin.lower().startswith(onek):
            return f"{bas}: {prearm_cevir(metin[len(onek):])[0]}"
    for desen, karsilik in _DERLI:
        eslesme = desen.match(metin)
        if eslesme:
            return eslesme.expand(karsilik)
    return metin


def _kullanici_adlari() -> tuple:
    adlar = {os.environ.get("USERNAME", ""), os.environ.get("USER", "")}
    try:
        adlar.add(getpass.getuser())
    except Exception:
        pass
    return tuple(a.lower() for a in adlar if a)


_KULLANICI = _kullanici_adlari()


def sitl_kimligi_mi(metin: str) -> bool:
    """Simülasyon bağlanırken kimlik olarak bilgisayarın kullanıcı adını yazar
    (ör. 'iremasya_...'). Kayda bir şey katmadığı için gösterilmez."""
    kucuk = metin.strip().lower()
    return bool(kucuk) and any(kucuk.startswith(ad) for ad in _KULLANICI)
