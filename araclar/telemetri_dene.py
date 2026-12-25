"""
Telemetri deneme aracı: Cube Orange+ / RFD telsizden MAVLink verisi çekmenin farklı yollarını
dener ve karşılaştırır. ARES Komuta'dan bağımsız, tek dosya, sadece pymavlink kullanır.

Kullanım (C:\\mini-yki klasöründe, cmd'de):

  1) Seri port, doğrudan:
       venv\\Scripts\\python.exe araclar\\telemetri_dene.py seri COM5 57600

  2) UDP'den dinleme (veriyi başka bir program aktarıyor: Mission Planner'ın
     MAVLink Mirror'u, ARES köprüsü, 3. yöntem ...):
       venv\\Scripts\\python.exe araclar\\telemetri_dene.py udp 14560

  3) UDP çoklama: seri portu bu araç açar, gelen her paketi birden çok UDP
     portuna dağıtır (Mission Planner, QGC, başka bir dinleyici aynı anda bağlanır):
       venv\\Scripts\\python.exe araclar\\telemetri_dene.py cokla COM5 57600 14550 14551 14560
     Sonra Mission Planner'da sağ üstten UDP / 14551 ile bağlanın; başka bir cmd'de
     2. yöntemle (udp 14560) dinleyin.

Ekranda her 2 saniyede: HEARTBEAT (mod, ARM), ATTITUDE (roll / pitch / yaw), konum,
batarya, saniyede gelen mesaj sayısı ve kayıp paket yüzdesi (MAVLink sıra numarasındaki
boşluklardan). Ctrl+C ile durunca özet yazılır ve kayitlar\\telemetri_deneme.csv'ye
eklenir: yöntemleri bu tablodan karşılaştırın.

Süre sınırı:  ... --sure 60   (60 saniye sonra kendiliğinden durur)
"""
import csv
import math
import os
import socket
import sys
import time
from collections import Counter

os.environ.setdefault("MAVLINK20", "1")
from pymavlink import mavutil

ISTENEN = {
    "ATTITUDE": 4, "GLOBAL_POSITION_INT": 4, "VFR_HUD": 2, "SYS_STATUS": 1, "GPS_RAW_INT": 1,
}
KAYIT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kayitlar",
                     "telemetri_deneme.csv")


def kullanim():
    print(__doc__)
    sys.exit(1)


def arguman_al():
    a = [x for x in sys.argv[1:]]
    sure = None
    if "--sure" in a:
        i = a.index("--sure")
        sure = float(a[i + 1])
        del a[i:i + 2]
    if not a:
        kullanim()
    yontem = a[0].lower()
    if yontem == "seri" and len(a) >= 2:
        return yontem, a[1], int(a[2]) if len(a) > 2 else 57600, [], sure
    if yontem == "udp" and len(a) >= 2:
        return yontem, f"udpin:0.0.0.0:{int(a[1])}", 0, [], sure
    if yontem == "cokla" and len(a) >= 4:
        return yontem, a[1], int(a[2]), [int(p) for p in a[3:]], sure
    kullanim()


def baglan(yontem, adres, baud):
    print(f"Bağlanılıyor: {adres}" + (f" @ {baud}" if baud else ""))
    if yontem == "udp":
        return mavutil.mavlink_connection(adres, source_system=254)
    return mavutil.mavlink_connection(adres, baud=baud, source_system=254)


def veri_iste(b):
    """Uçaktan istenen mesajları istenen sıklıkta iste (SET_MESSAGE_INTERVAL)."""
    for ad, hz in ISTENEN.items():
        mid = getattr(mavutil.mavlink, f"MAVLINK_MSG_ID_{ad}")
        b.mav.command_long_send(b.target_system, b.target_component,
                                mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL, 0,
                                mid, int(1e6 / hz), 0, 0, 0, 0, 0)


def main():
    yontem, adres, baud, portlar, sure = arguman_al()
    b = baglan(yontem, adres, baud)
    cikis = None
    if portlar:
        cikis = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        cikis.setblocking(False)
        print("Çoklama: gelen her paket UDP " + ", ".join(map(str, portlar)) + " portlarına da gönderilecek")
        geri = {}

    print("HEARTBEAT bekleniyor (uçak açık mı, telsizler eşleşti mi?)...")
    t0 = time.monotonic()
    hb = None
    while hb is None:
        hb = b.recv_match(type="HEARTBEAT", blocking=True, timeout=1)
        if hb is not None and (hb.type == mavutil.mavlink.MAV_TYPE_GCS
                               or hb.autopilot == mavutil.mavlink.MAV_AUTOPILOT_INVALID):
            hb = None
        if time.monotonic() - t0 > 30 and hb is None:
            print("30 sn içinde uçaktan HEARTBEAT gelmedi. COM portu, baud ve telsiz eşleşmesini kontrol edin.")
            return
    ilk_sure = time.monotonic() - t0
    b.target_system, b.target_component = hb.get_srcSystem(), hb.get_srcComponent()
    print(f"Uçak bulundu: sistem {b.target_system}, bileşen {b.target_component}, "
          f"{ilk_sure:.1f} sn'de. Veri isteniyor...")
    if yontem != "udp":
        veri_iste(b)

    sayac = Counter()
    son = {}
    son_seq = {}
    kayip = alinan = 0
    baslangic = time.monotonic()
    son_yazim = baslangic
    pencere = Counter()
    try:
        while True:
            if sure and time.monotonic() - baslangic > sure:
                break
            m = b.recv_match(blocking=True, timeout=0.2)
            if cikis is not None:
                try:
                    while True:
                        veri, kim = cikis.recvfrom(4096)
                        geri[kim] = time.monotonic()
                        b.write(veri)
                except (BlockingIOError, OSError):
                    pass
            if m is None:
                pass
            else:
                tur = m.get_type()
                if tur == "BAD_DATA":
                    sayac["BOZUK"] += 1
                    continue
                if cikis is not None:
                    paket = m.get_msgbuf()
                    for p in portlar:
                        try:
                            cikis.sendto(paket, ("127.0.0.1", p))
                        except OSError:
                            pass
                kim = (m.get_srcSystem(), m.get_srcComponent())
                if kim == (b.target_system, b.target_component):
                    seq = m.get_seq()
                    if kim in son_seq:
                        bosluk = (seq - son_seq[kim] - 1) % 256
                        if bosluk < 128:
                            kayip += bosluk
                    son_seq[kim] = seq
                    alinan += 1
                if tur == "HEARTBEAT" and kim != (b.target_system, b.target_component):
                    tur = "HEARTBEAT_DIGER"
                sayac[tur] += 1
                pencere[tur] += 1
                son[tur] = m

            simdi = time.monotonic()
            if simdi - son_yazim >= 2.0:
                gecen = simdi - son_yazim
                son_yazim = simdi
                hbm = son.get("HEARTBEAT")
                att = son.get("ATTITUDE")
                gp = son.get("GLOBAL_POSITION_INT")
                ss = son.get("SYS_STATUS")
                satir = []
                if hbm is not None:
                    arm = bool(hbm.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
                    satir.append(f"mod {mavutil.mode_string_v10(hbm)} {'ARM' if arm else 'DISARM'}")
                if att is not None:
                    satir.append(f"roll {math.degrees(att.roll):6.1f}° pitch {math.degrees(att.pitch):6.1f}° "
                                 f"yaw {math.degrees(att.yaw):6.1f}°")
                if gp is not None:
                    satir.append(f"konum {gp.lat / 1e7:.6f},{gp.lon / 1e7:.6f} irtifa {gp.relative_alt / 1000:.1f} m")
                if ss is not None and ss.voltage_battery != 65535:
                    satir.append(f"batarya {ss.voltage_battery / 1000:.2f} V")
                yuzde = 100.0 * kayip / max(1, kayip + alinan)
                hz = sum(pencere.values()) / gecen
                satir.append(f"{hz:.0f} mesaj/sn, kayıp %{yuzde:.1f}")
                if cikis is not None:
                    satir.append(f"{sum(1 for t in geri.values() if simdi - t < 5)} dinleyici yazıyor")
                print(" | ".join(satir))
                if simdi - son.get("_hb_zamani", simdi) > 3:
                    print("  ⚠ 3 sn'dir HEARTBEAT yok: bağlantı koptu mu?")
                pencere.clear()
            if m is not None and m.get_type() == "HEARTBEAT" \
                    and (m.get_srcSystem(), m.get_srcComponent()) == (b.target_system, b.target_component):
                son["_hb_zamani"] = time.monotonic()
    except KeyboardInterrupt:
        pass
    except OSError as hata:
        print(f"Port hatası: {hata} (USB telsiz çıktı mı?)")

    toplam_sure = time.monotonic() - baslangic
    yuzde = 100.0 * kayip / max(1, kayip + alinan)
    print("\n=== ÖZET ===")
    print(f"Yöntem: {yontem}  Adres: {adres}  Baud: {baud or '-'}")
    print(f"İlk HEARTBEAT: {ilk_sure:.1f} sn  Süre: {toplam_sure:.0f} sn  "
          f"Ortalama: {sum(sayac.values()) / max(1, toplam_sure):.1f} mesaj/sn  Kayıp: %{yuzde:.1f}  "
          f"Bozuk paket: {sayac['BOZUK']}")
    for ad in ("HEARTBEAT", "ATTITUDE", "GLOBAL_POSITION_INT", "VFR_HUD", "SYS_STATUS", "RADIO_STATUS"):
        print(f"  {ad:22s} {sayac[ad] / max(1, toplam_sure):5.1f} Hz")
    try:
        os.makedirs(os.path.dirname(KAYIT), exist_ok=True)
        yeni = not os.path.exists(KAYIT)
        with open(KAYIT, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            if yeni:
                w.writerow(["tarih", "yontem", "adres", "baud", "ilk_heartbeat_sn", "sure_sn", "mesaj_sn",
                            "kayip_yuzde", "bozuk", "attitude_hz", "konum_hz", "heartbeat_hz"])
            w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), yontem, adres, baud or "", f"{ilk_sure:.1f}",
                        f"{toplam_sure:.0f}", f"{sum(sayac.values()) / max(1, toplam_sure):.1f}",
                        f"{yuzde:.1f}", sayac["BOZUK"], f"{sayac['ATTITUDE'] / max(1, toplam_sure):.1f}",
                        f"{sayac['GLOBAL_POSITION_INT'] / max(1, toplam_sure):.1f}",
                        f"{sayac['HEARTBEAT'] / max(1, toplam_sure):.1f}"])
        print(f"Özet eklendi: {KAYIT}")
    except OSError as hata:
        print(f"Özet yazılamadı: {hata}")


if __name__ == "__main__":
    main()
