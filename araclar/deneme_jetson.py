import json
import math
import os
import random
import socket
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import requests

import config
from core.rakip_analizi import gorus_konisinde

ARALIK_SN = 0.1
GENISLIK, YUKSEKLIK = 1280, 720
QR_METNI = "ARES-DENEME-QR"


def saglik_bilgisi(baslangic: float, sicak: bool = False) -> dict:
    """Jetson'ın kendi sağlığı (taklit). Gerçek Jetson'da: sıcaklık /sys/devices/virtual/thermal/
    thermal_zone*/temp (milidereceden), GPU / CPU yükü ve kısıtlama tegrastats'tan (README'de örnek)."""
    t = time.time() - baslangic
    sicaklik = 55 + 6 * math.sin(t / 40) + (min(36.0, t / 4) if sicak else 0.0)
    kisitlama = sicaklik > 85
    fps = (16.0 if kisitlama else 28.0) + random.uniform(-1.5, 1.5)
    return {"sicaklik": round(sicaklik, 1), "fps": round(fps, 1), "gecikme_ms": round(random.uniform(30, 45)),
            "gpu": round(random.uniform(55, 80)), "cpu": round(random.uniform(30, 50)), "kisitlama": int(kisitlama)}


def main():
    hedef_ip = next((a for a in sys.argv[1:] if not a.startswith("--")), "127.0.0.1")
    sicak = "--sicak" in sys.argv
    acilis = time.time()
    dosya_yaz = "--dosya" in sys.argv
    adres = (hedef_ip, config.JETSON_UDP_PORTU)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    print(f"Deneme Jetson: anlık kilit mesajları -> {adres[0]}:{adres[1]} (UDP, 10 Hz). Durdurmak için Ctrl+C")
    kilit = None
    son_durum = 0.0
    durum = None
    son_irtifa = None
    son_kilit_takim = None
    yazildi = False
    while True:
        simdi = time.time()
        if simdi - son_durum >= 0.25:
            son_durum = simdi
            try:
                durum = requests.get(config.SUNUCU_URL + "/api/deneme_durum", timeout=0.5).json()
            except (requests.RequestException, ValueError):
                durum = None
        mesaj = {"kilitli": 0, "zaman": simdi, "saglik": saglik_bilgisi(acilis, sicak)}
        biz = (durum or {}).get("biz")
        if biz and float(biz.get("iha_irtifa", 0)) > 10:
            konum = (biz["iha_enlem"], biz["iha_boylam"])
            yon = float(biz["iha_yonelme"])
            en_iyi = None
            for r in durum.get("rakipler", []):
                ici, mesafe, fark = gorus_konisinde(konum, yon, (r["iha_enlem"], r["iha_boylam"]),
                                                    config.RAKIP_KAMERA_YARI_ACI, config.RAKIP_TEHDIT_MESAFE_M)
                dikey = abs(float(biz["iha_irtifa"]) - float(r.get("iha_irtifa", biz["iha_irtifa"])))
                if ici and dikey <= config.RAKIP_TEHDIT_DIKEY_M and (en_iyi is None or mesafe < en_iyi[1]):
                    en_iyi = (r["takim_numarasi"], mesafe, fark)
            if en_iyi:
                takim, mesafe, fark = en_iyi
                if kilit is None or kilit[0] != takim:
                    kilit = (takim, simdi)
                    yazildi = False
                    print(f"   Takım {takim} kamerada ({mesafe:.0f} m) — kilitleniyor")
                boy = max(24, min(300, 9000 / max(mesafe, 10)))
                mesaj.update({"kilitli": 1, "baslangic": kilit[1], "takim": takim,
                              "hedef": [int(GENISLIK / 2 + fark / config.RAKIP_KAMERA_YARI_ACI * GENISLIK * 0.3),
                                        YUKSEKLIK // 2, int(boy * 1.5), int(boy)],
                              "guven": round(max(0.4, 1.0 - mesafe / 300), 2)})
                sure = simdi - kilit[1]
                if sure >= config.KILITLENME_SURESI_SN and not yazildi:
                    yazildi = True
                    tekrar = " (aynı İHA üst üste: Komuta göndermeyecek)" if takim == son_kilit_takim else ""
                    print(f"🔴 Takım {takim}: {config.KILITLENME_SURESI_SN:.0f} SANİYE KİLİTLENME TAMAMLANDI{tekrar}")
                    son_kilit_takim = takim
                    if dosya_yaz:
                        dosya_kaydi(kilit[1], simdi, takim, mesaj["hedef"])
            elif kilit is not None:
                print(f"   Takım {kilit[0]} kameradan çıktı ({simdi - kilit[1]:.1f} sn)")
                kilit = None
            irtifa = float(biz["iha_irtifa"])
            if son_irtifa is not None and son_irtifa - irtifa > 0.4 and irtifa < 90:
                mesaj["qr"] = QR_METNI
            son_irtifa = irtifa
        else:
            kilit = None
        try:
            s.sendto(json.dumps(mesaj).encode("utf-8"), adres)
        except OSError:
            pass
        time.sleep(ARALIK_SN)


def dosya_kaydi(baslangic, bitis, takim, hedef):
    klasor = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), config.KILITLENME_KLASORU)
    os.makedirs(klasor, exist_ok=True)
    kayit = {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"), "start_time": baslangic, "end_time": bitis,
             "duration": round(bitis - baslangic, 3),
             "target_info": {"center": hedef[:2], "confidence": 0.8, "takim_numarasi": takim}, "frame_count": 0}
    ad = time.strftime("lock_event_%Y%m%d_%H%M%S.json")
    gecici = os.path.join(klasor, ad + ".tmp")
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump(kayit, f, indent=2)
    os.replace(gecici, os.path.join(klasor, ad))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nDurduruldu.")
