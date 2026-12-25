import math
import os
import random
import socket
import sys
import time

os.environ.setdefault("MAVLINK20", "1")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from pymavlink import mavutil

import config

mav = mavutil.mavlink

BAGLANTI_BOZULMASI = True

MODLAR = {"MANUAL": 0, "CIRCLE": 1, "FBWA": 5, "CRUISE": 7, "AUTO": 10,
          "RTL": 11, "LOITER": 12, "TAKEOFF": 13, "GUIDED": 15}
MOD_ADI = {v: k for k, v in MODLAR.items()}

METRE_DERECE = 111_320.0


def mesafe_ve_yon(lat1, lon1, lat2, lon2):
    """Küçük mesafeler için düz-dünya yaklaşımı: (metre, derece) döndürür."""
    dy = (lat2 - lat1) * METRE_DERECE
    dx = (lon2 - lon1) * METRE_DERECE * math.cos(math.radians(lat1))
    return math.hypot(dx, dy), (math.degrees(math.atan2(dx, dy)) + 360) % 360


def aci_farki(a, b):
    """b'den a'ya en kısa dönüş açısı (-180..180)."""
    return (a - b + 180) % 360 - 180


class DenemeUcak:
    def __init__(self, adres):
        self.baglanti = mavutil.mavlink_connection(adres, source_system=1, source_component=1)
        self.ev = (config.HARITA_BASLANGIC_ENLEM, config.HARITA_BASLANGIC_BOYLAM)
        self.enlem, self.boylam = self.ev
        self.irtifa = 0.0
        self.yonelme = 45.0
        self.hiz = 0.0
        self.yatis = 0.0
        self.dikilme = 0.0
        self.arm = False
        self.mod = MODLAR["MANUAL"]
        self.batarya = 100.0
        self.hedef = None
        self.daire_merkezi = None
        self.baslangic = time.monotonic()
        self.gorulen_turler = set()
        self.tirmanma = 0.0
        self.gorev = self.varsayilan_gorev()
        self.gorev_indeks = 1
        self.gelen_gorev = None
        self.gcs = (255, 0)
        self.cit = []
        self.cit_aktif = False
        self.cit_ihlal = False
        self.nav_hedef = None
        self.nav = (0.0, 0.0, 0, 0, 0)
        self.hedef_hiz = 15.0
        self.irtifa_komutu = None
        self.son_hedef_irtifa = 0.0

    def varsayilan_gorev(self):
        """Evin etrafında OVAL (yarış pisti) devriye rotası, 100 m irtifa.
        Sürüm 2.2: eskiden 800x800 m kareydi; sabit kanatlı uçak her köşede 90° dönmek
        zorunda kalıyordu (core/rota_planlayici.py → devriye_rotasi)."""
        from core.rota_planlayici import devriye_rotasi
        ogeler, _ = devriye_rotasi(None, irtifa=100, ev=self.ev)
        return ogeler

    def zaman_ms(self):
        return int((time.monotonic() - self.baslangic) * 1000)

    def statustext(self, metin, seviye=mav.MAV_SEVERITY_INFO):
        self.baglanti.mav.statustext_send(seviye, metin.encode()[:50])
        print("[İHA]", metin)

    def heartbeat_gonder(self):
        base = mav.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED
        if self.arm:
            base |= mav.MAV_MODE_FLAG_SAFETY_ARMED
        self.baglanti.mav.heartbeat_send(
            mav.MAV_TYPE_FIXED_WING, mav.MAV_AUTOPILOT_ARDUPILOTMEGA,
            base, self.mod, mav.MAV_STATE_ACTIVE)

    def kayip_olasiligi(self):
        """Evden uzaklık arttıkça paket kaybı: 500 m'ye kadar 0, 1300 m'de %60 (üst sınır)."""
        if not BAGLANTI_BOZULMASI:
            return 0.0
        mesafe, _ = mesafe_ve_yon(self.enlem, self.boylam, *self.ev)
        return max(0.0, min(0.6, (mesafe - 500) / 800))

    def kaybet_mi(self):
        """Paket kaybedilecekse sıra numarasını yine de ilerlet: YKİ boşluğu görsün
        (gerçek telsizde de kaybolan paketin numarası "harcanmış" olur)."""
        if random.random() < self.kayip_olasiligi():
            self.baglanti.mav.seq = (self.baglanti.mav.seq + 1) % 256
            return True
        return False

    def hizli_mesajlar(self):
        m = self.baglanti.mav
        if self.kaybet_mi():
            return
        m.global_position_int_send(
            self.zaman_ms(), int(self.enlem * 1e7), int(self.boylam * 1e7),
            int((1850 + self.irtifa) * 1000), int(self.irtifa * 1000),
            0, 0, 0, int(self.yonelme * 100))
        m.attitude_send(self.zaman_ms(), math.radians(self.yatis),
                        math.radians(self.dikilme), math.radians(self.yonelme), 0, 0, 0)
        m.vfr_hud_send(self.hiz * 1.05, self.hiz, int(self.yonelme),
                       60 if self.arm and self.hiz > 0 else 0, self.irtifa, self.tirmanma)
        if self.nav_hedef is not None:
            yatis, dikilme, nav_yon, hedef_yon, mesafe = self.nav
            m.nav_controller_output_send(yatis, dikilme, nav_yon, hedef_yon, min(65535, mesafe),
                                         self.son_hedef_irtifa - self.irtifa, self.hedef_hiz - self.hiz * 1.05, 0)

    def yavas_mesajlar(self):
        mesafe, _ = mesafe_ve_yon(self.enlem, self.boylam, *self.ev)
        rssi = int(max(20, min(220, 220 - mesafe * 0.12))) if BAGLANTI_BOZULMASI else 200
        self.baglanti.mav.radio_status_send(rssi, max(0, rssi - 8), 100, 40, 40, 0, 0)
        self.baglanti.mav.rc_channels_send(self.zaman_ms(), 8, 1500, 1500, 1000, 1500, 1100, 1100, 1500, 1500,
                                           *([0] * 10), 255)
        voltaj = int((21.0 + 4.2 * self.batarya / 100) * 1000)
        self.baglanti.mav.sys_status_send(0, 0, 0, 0, voltaj, -1, int(self.batarya),
                                          0, 0, 0, 0, 0, 0)
        self.baglanti.mav.gps_raw_int_send(
            self.zaman_ms() * 1000, 3, int(self.enlem * 1e7), int(self.boylam * 1e7),
            0, 80, 120, int(self.hiz * 100), int(self.yonelme * 100), 14)
        self.baglanti.mav.system_time_send(int(time.time() * 1e6), self.zaman_ms())
        self.ev_konumu_gonder()

    def ev_konumu_gonder(self):
        self.baglanti.mav.home_position_send(
            int(self.ev[0] * 1e7), int(self.ev[1] * 1e7), 1850 * 1000,
            0, 0, 0, [1, 0, 0, 0], 0, 0, 0)

    def ack(self, komut, sonuc):
        self.baglanti.mav.command_ack_send(komut, sonuc)
        print(f"[CEVAP] COMMAND_ACK gönderildi: komut={komut}, sonuç={mav.enums['MAV_RESULT'][sonuc].name}")

    def tcp_kopma_kontrolu(self):
        """TCP modunda arayüz bağlantıyı kapattıysa yeni bağlantı kabul etmeye hazırlan.
        (pymavlink'in tcpin sunucusu bunu kendisi yapmıyor; küçük bir yama.)"""
        b = self.baglanti
        if not b.address.startswith("tcpin") or b.port is None:
            return
        try:
            veri = b.port.recv(1, socket.MSG_PEEK)
        except (BlockingIOError, InterruptedError):
            return
        except OSError:
            veri = b""
        if veri == b"":
            b.port.close()
            b.port = None
            b.fd = b.listen.fileno()
            print("[TCP] Arayüz bağlantıyı kapattı, yeni bağlantı bekleniyor...")

    def gelenleri_isle(self):
        self.tcp_kopma_kontrolu()
        while True:
            try:
                msg = self.baglanti.recv_match(blocking=False)
            except ConnectionResetError:
                continue
            except OSError as hata:
                print(f"[UYARI] Okuma hatası: {hata}")
                return
            if msg is None:
                return
            tur = msg.get_type()
            if tur not in self.gorulen_turler and tur != "BAD_DATA":
                self.gorulen_turler.add(tur)
                print(f"[İLK KEZ ALINDI] {tur}")
            if tur in ("COMMAND_LONG", "COMMAND_INT"):
                print(f"[KOMUT ALINDI] {tur}: komut={msg.command}")
            if tur == "COMMAND_LONG":
                self.command_long(msg)
            elif tur == "COMMAND_INT":
                self.command_int(msg)
            elif tur.startswith("MISSION_"):
                self.gorev_mesaji(tur, msg)

    def gorev_mesaji(self, tur, msg):
        """MAVLink görev (mission) protokolünün uçak tarafı.
        mission_type: 0 = görev rotası, 1 = sınır (fence). Protokol aynı."""
        self.gcs = (msg.get_srcSystem(), msg.get_srcComponent())
        self.gelen_gorev = getattr(self, "gelen_gorev", None)
        m = self.baglanti.mav
        tip = getattr(msg, "mission_type", 0)
        if tip not in (0, 1):
            m.mission_ack_send(self.gcs[0], self.gcs[1], mav.MAV_MISSION_UNSUPPORTED, mission_type=tip)
            return
        if tur == "MISSION_REQUEST_LIST":
            liste = self.gorev if tip == 0 else self.cit_ogeleri()
            m.mission_count_send(self.gcs[0], self.gcs[1], len(liste), mission_type=tip)
            print(f"[{'GÖREV' if tip == 0 else 'SINIR'}] İndirme: {len(liste)} öğe")
        elif tur in ("MISSION_REQUEST_INT", "MISSION_REQUEST"):
            liste = self.gorev if tip == 0 else self.cit_ogeleri()
            if self.gelen_gorev is None and 0 <= msg.seq < len(liste):
                o = liste[msg.seq]
                m.mission_item_int_send(
                    self.gcs[0], self.gcs[1], msg.seq, o.get("frame", 3), o["komut"],
                    0, 1, o.get("p1", 0), o.get("p2", 0), 0, 0, int(o["enlem"] * 1e7), int(o["boylam"] * 1e7),
                    o["irtifa"], mission_type=tip)
        elif tur == "MISSION_CLEAR_ALL":
            if tip == 0:
                self.gorev = self.gorev[:1]
                self.gorev_indeks = 1
            else:
                self.cit = []
                self.cit_ihlal = False
            m.mission_ack_send(self.gcs[0], self.gcs[1], mav.MAV_MISSION_ACCEPTED, mission_type=tip)
            print(f"[{'GÖREV' if tip == 0 else 'SINIR'}] Silindi")
        elif tur == "MISSION_COUNT":
            self.gelen_gorev = {"sayi": msg.count, "liste": [], "tip": tip,
                                "son_istek": time.monotonic(), "son_oge": time.monotonic()}
            print(f"[{'GÖREV' if tip == 0 else 'SINIR'}] Yükleme: {msg.count} öğe bekleniyor")
            if msg.count == 0:
                self.gorev_yukleme_bitti()
            else:
                m.mission_request_int_send(self.gcs[0], self.gcs[1], 0, mission_type=tip)
        elif tur == "MISSION_ITEM_INT" and self.gelen_gorev is None:
            m.mission_ack_send(self.gcs[0], self.gcs[1], mav.MAV_MISSION_ERROR, mission_type=tip)
        elif tur == "MISSION_ITEM_INT" and self.gelen_gorev is not None:
            g = self.gelen_gorev
            if msg.seq != len(g["liste"]) or tip != g["tip"]:
                if msg.seq != len(g["liste"]) - 1:
                    m.mission_ack_send(self.gcs[0], self.gcs[1], mav.MAV_MISSION_INVALID_SEQUENCE,
                                       mission_type=tip)
                return
            g["son_oge"] = g["son_istek"] = time.monotonic()
            g["liste"].append({"komut": msg.command, "frame": msg.frame, "enlem": msg.x / 1e7,
                               "boylam": msg.y / 1e7, "irtifa": msg.z, "p1": msg.param1,
                               "p2": msg.param2})
            if len(g["liste"]) < g["sayi"]:
                m.mission_request_int_send(self.gcs[0], self.gcs[1], len(g["liste"]), mission_type=tip)
            else:
                self.gorev_yukleme_bitti()

    def gorev_yukleme_bekcisi(self):
        """ArduPilot gibi: istenen öğe 1 sn gelmezse yeniden iste, 8 sn hiç öğe gelmezse aktarımı iptal et."""
        g = self.gelen_gorev
        if g is None:
            return
        simdi = time.monotonic()
        if simdi - g["son_oge"] > 8.0:
            self.gelen_gorev = None
            self.baglanti.mav.mission_ack_send(self.gcs[0], self.gcs[1], mav.MAV_MISSION_OPERATION_CANCELLED,
                                               mission_type=g["tip"])
        elif simdi - g["son_istek"] > 1.0:
            g["son_istek"] = simdi
            self.baglanti.mav.mission_request_int_send(self.gcs[0], self.gcs[1], len(g["liste"]),
                                                       mission_type=g["tip"])

    def gorev_yukleme_bitti(self):
        g, self.gelen_gorev = self.gelen_gorev, None
        if g["tip"] == 1:
            if any(o["komut"] != mav.MAV_CMD_NAV_FENCE_POLYGON_VERTEX_INCLUSION for o in g["liste"]) \
                    or 0 < len(g["liste"]) < 3:
                self.baglanti.mav.mission_ack_send(self.gcs[0], self.gcs[1], mav.MAV_MISSION_INVALID,
                                                   mission_type=1)
                return
            self.cit = [(o["enlem"], o["boylam"]) for o in g["liste"]]
            self.cit_ihlal = False
            self.baglanti.mav.mission_ack_send(self.gcs[0], self.gcs[1], mav.MAV_MISSION_ACCEPTED,
                                               mission_type=1)
            self.statustext(f"Fence received: {len(self.cit)} vertices" if self.cit else "Fence cleared")
            return
        self.gorev = g["liste"]
        self.gorev_indeks = 1
        self.baglanti.mav.mission_ack_send(self.gcs[0], self.gcs[1], mav.MAV_MISSION_ACCEPTED,
                                           mission_type=0)
        self.statustext(f"Mission received: {len(self.gorev)} items")

    def cit_ogeleri(self):
        return [{"komut": mav.MAV_CMD_NAV_FENCE_POLYGON_VERTEX_INCLUSION, "frame": 0,
                 "enlem": e, "boylam": b, "irtifa": 0, "p1": len(self.cit)} for e, b in self.cit]

    def citin_icinde_mi(self):
        """Işın atma (ray casting): uçak çokgenin içinde mi?"""
        x, y = self.boylam, self.enlem
        icinde = False
        n = len(self.cit)
        for i in range(n):
            y1, x1 = self.cit[i]
            y2, x2 = self.cit[(i + 1) % n]
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                icinde = not icinde
        return icinde

    def cit_kontrol(self):
        """Gerçek ArduPlane'deki FENCE_ACTION = RTL davranışının taklidi."""
        if not (self.cit_aktif and len(self.cit) >= 3 and self.arm and self.irtifa > 5):
            return
        disarida = not self.citin_icinde_mi()
        if disarida and not self.cit_ihlal:
            self.statustext("Fence breach: RTL", mav.MAV_SEVERITY_CRITICAL)
            print("[SINIR] İHLAL! RTL'e geçiliyor")
            self.mod_ayarla(MODLAR["RTL"], sessiz=True)
        self.cit_ihlal = disarida

    def command_long(self, msg):
        if msg.command == mav.MAV_CMD_COMPONENT_ARM_DISARM:
            self.arm = msg.param1 == 1
            self.statustext("Arming motors" if self.arm else "Disarming motors")
            self.ack(msg.command, mav.MAV_RESULT_ACCEPTED)
        elif msg.command == mav.MAV_CMD_SET_MESSAGE_INTERVAL:
            self.ack(msg.command, mav.MAV_RESULT_ACCEPTED)
        elif msg.command == mav.MAV_CMD_REQUEST_MESSAGE:
            if int(msg.param1) == mav.MAVLINK_MSG_ID_HOME_POSITION:
                self.ev_konumu_gonder()
                self.ack(msg.command, mav.MAV_RESULT_ACCEPTED)
            else:
                self.ack(msg.command, mav.MAV_RESULT_UNSUPPORTED)
        elif msg.command == mav.MAV_CMD_DO_CHANGE_SPEED:
            self.hedef_hiz = max(8.0, min(30.0, msg.param2))
            self.statustext(f"Airspeed target {self.hedef_hiz:.0f} m/s")
            self.ack(msg.command, mav.MAV_RESULT_ACCEPTED)
        elif msg.command == mav.MAV_CMD_DO_CHANGE_ALTITUDE:
            if not self.arm or self.irtifa < 5:
                self.ack(msg.command, mav.MAV_RESULT_DENIED)
                return
            self.irtifa_komutu = msg.param1
            self.statustext(f"Altitude target {msg.param1:.0f} m")
            self.ack(msg.command, mav.MAV_RESULT_ACCEPTED)
        elif msg.command == mav.MAV_CMD_DO_FENCE_ENABLE:
            self.cit_aktif = int(msg.param1) == 1
            self.statustext("Fence enabled" if self.cit_aktif else "Fence disabled")
            print(f"[SINIR] Çit {'AÇIK' if self.cit_aktif else 'KAPALI'} ({len(self.cit)} köşe)")
            self.ack(msg.command, mav.MAV_RESULT_ACCEPTED)
        elif msg.command == mav.MAV_CMD_DO_SET_MODE:
            yeni = int(msg.param2)
            if yeni not in MOD_ADI:
                self.ack(msg.command, mav.MAV_RESULT_DENIED)
                return
            self.mod_ayarla(yeni)
            self.ack(msg.command, mav.MAV_RESULT_ACCEPTED)
        else:
            self.ack(msg.command, mav.MAV_RESULT_UNSUPPORTED)

    def command_int(self, msg):
        if msg.command != mav.MAV_CMD_DO_REPOSITION:
            self.ack(msg.command, mav.MAV_RESULT_UNSUPPORTED)
            return
        if not self.arm or self.irtifa < 5:
            self.statustext("Reposition reddedildi: once kalkis yapin", mav.MAV_SEVERITY_WARNING)
            self.ack(msg.command, mav.MAV_RESULT_DENIED)
            return
        self.hedef = (msg.x / 1e7, msg.y / 1e7, msg.z)
        self.mod_ayarla(MODLAR["GUIDED"], sessiz=True)
        self.ack(msg.command, mav.MAV_RESULT_ACCEPTED)

    def mod_ayarla(self, mod, sessiz=False):
        self.mod = mod
        self.irtifa_komutu = None
        if mod == MODLAR["LOITER"]:
            self.daire_merkezi = (self.enlem, self.boylam, self.irtifa)
        if not sessiz:
            self.statustext(f"Mode {MOD_ADI[mod]}")

    def guncelle(self, dt):
        mod = MOD_ADI[self.mod]
        yerde = self.irtifa < 1.0

        if not self.arm or (yerde and mod not in ("TAKEOFF", "AUTO")):
            self.hiz = max(0.0, self.hiz - 5 * dt)
            self.yatis = self.dikilme = 0.0
            self.tirmanma = 0.0
            if not self.arm:
                self.irtifa = max(0.0, self.irtifa - 3 * dt)
            return

        self.hiz = min(self.hedef_hiz, self.hiz + 4 * dt) if self.hiz < self.hedef_hiz \
            else max(self.hedef_hiz, self.hiz - 4 * dt)
        hedef_irtifa = self.irtifa
        hedef_yon = self.yonelme
        self.nav_hedef = None

        if mod == "TAKEOFF":
            hedef_irtifa = 80
            if self.irtifa > 78:
                self.statustext("Takeoff complete")
                self.mod_ayarla(MODLAR["LOITER"])
        elif mod == "AUTO":
            noktalar = [o for o in self.gorev[1:] if not (o["enlem"] == 0 and o["boylam"] == 0)]
            if noktalar:
                self.gorev_indeks = max(0, min(self.gorev_indeks - 1, len(noktalar) - 1)) + 1
                hedef = noktalar[self.gorev_indeks - 1]
                mesafe, yon = mesafe_ve_yon(self.enlem, self.boylam, hedef["enlem"], hedef["boylam"])
                hedef_yon, hedef_irtifa = yon, hedef["irtifa"] or 100
                self.nav_hedef = (hedef["enlem"], hedef["boylam"])
                if mesafe < 40:
                    self.gorev_indeks = self.gorev_indeks % len(noktalar) + 1
            else:
                hedef_irtifa = 100
                hedef_yon = self.daire_yonu(self.ev[0], self.ev[1], 250)
        elif mod == "RTL":
            hedef_irtifa = 80
            hedef_yon = self.daire_yonu(self.ev[0], self.ev[1], 80)
            self.nav_hedef = self.ev
        elif mod == "GUIDED" and self.hedef:
            hedef_irtifa = self.hedef[2]
            hedef_yon = self.daire_yonu(self.hedef[0], self.hedef[1], 80)
            self.nav_hedef = (self.hedef[0], self.hedef[1])
        elif mod in ("LOITER", "CIRCLE") and self.daire_merkezi:
            hedef_irtifa = self.daire_merkezi[2]
            hedef_yon = self.daire_yonu(self.daire_merkezi[0], self.daire_merkezi[1], 80)
            self.nav_hedef = (self.daire_merkezi[0], self.daire_merkezi[1])

        if self.irtifa_komutu is not None and mod in ("GUIDED", "LOITER", "CIRCLE", "AUTO"):
            hedef_irtifa = self.irtifa_komutu
        self.son_hedef_irtifa = hedef_irtifa

        if self.nav_hedef is not None:
            mesafe, yon = mesafe_ve_yon(self.enlem, self.boylam, *self.nav_hedef)
            fark0 = aci_farki(hedef_yon, self.yonelme)
            self.nav = (max(-45.0, min(45.0, fark0 * 1.2)),
                        max(-15.0, min(15.0, (hedef_irtifa - self.irtifa) * 0.5)),
                        int(hedef_yon) % 360, int(yon) % 360, int(mesafe))

        fark = aci_farki(hedef_yon, self.yonelme)
        donus = max(-25 * dt, min(25 * dt, fark))
        self.yonelme = (self.yonelme + donus) % 360
        self.yatis = max(-45, min(45, math.degrees(math.atan(self.hiz * math.radians(donus / dt) / 9.81))))

        dz = max(-16 * dt, min(4 * dt, hedef_irtifa - self.irtifa))
        self.irtifa += dz
        self.tirmanma = dz / dt
        self.dikilme = math.degrees(math.atan2(dz / dt, max(self.hiz, 1)))

        yol = self.hiz * dt
        self.enlem += yol * math.cos(math.radians(self.yonelme)) / METRE_DERECE
        self.boylam += yol * math.sin(math.radians(self.yonelme)) / (
            METRE_DERECE * math.cos(math.radians(self.enlem)))

        self.batarya = max(0.0, self.batarya - 0.06 * dt)

    def daire_yonu(self, lat, lon, yaricap):
        """Bir merkez etrafında saat yönünde daire çizmek için gereken yön.
        Uzaktaysa merkeze doğru gider, yakındaysa teğet uçar."""
        mesafe, yon_merkeze = mesafe_ve_yon(self.enlem, self.boylam, lat, lon)
        hata = mesafe - yaricap
        duzeltme = max(-90.0, min(90.0, hata / (0.5 * yaricap) * 90.0))
        return (yon_merkeze - 90 + duzeltme) % 360

    def calistir(self):
        print(f"Deneme İHA çalışıyor -> {self.baglanti.address}  (durdurmak için Ctrl+C)")
        surum = getattr(__import__("pymavlink"), "__version__", "?")
        print(f"pymavlink {surum}, MAVLink {'2' if self.baglanti.WIRE_PROTOCOL_VERSION == '2.0' else '1'}")
        if self.baglanti.address.startswith("tcpin"):
            print("TCP modu: arayüzden 'tcp:127.0.0.1:5762' ile bağlanmanız bekleniyor...")
        son = time.monotonic()
        son_hb = son_hizli = son_yavas = 0.0
        while True:
            simdi = time.monotonic()
            dt, son = simdi - son, simdi
            self.gelenleri_isle()
            self.gorev_yukleme_bekcisi()
            self.guncelle(max(dt, 1e-3))
            self.cit_kontrol()
            if simdi - son_hb >= 1.0:
                self.heartbeat_gonder(); son_hb = simdi
            if simdi - son_hizli >= 0.1:
                self.hizli_mesajlar(); son_hizli = simdi
            if simdi - son_yavas >= 1.0:
                self.yavas_mesajlar(); son_yavas = simdi
            time.sleep(0.02)


if __name__ == "__main__":
    adres = sys.argv[1] if len(sys.argv) > 1 else "tcpin:127.0.0.1:5762"
    try:
        DenemeUcak(adres).calistir()
    except KeyboardInterrupt:
        print("\nDeneme İHA kapatıldı.")
