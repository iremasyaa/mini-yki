import math
import os
import sys
import types
KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KOK, "src"))
from pymavlink import mavutil
class D:
    def __getattr__(s, n): return lambda *a, **k: None
mavutil.mavlink_connection = lambda *a, **k: types.SimpleNamespace(mav=D())
sys.path.insert(0, os.path.join(KOK, 'araclar'))
import deneme_ucak as du
from core.hss_kalkani import HssKalkani
from core.telemetri import TelemetriVerisi
from core.rota_planlayici import rota_ihlal_ediyor_mu
M = du.METRE_DERECE

def nokta(ev, k, d):
    return (ev[0] + k / M, ev[1] + d / (M * math.cos(math.radians(ev[0]))))

def calistir(ad, bolgeler_kd, kurulum, sure=240, kalkan_acik=True, sinir=None, aktivasyon=0):
    u = du.DenemeUcak("x")
    ev = u.ev
    bolgeler = [dict(zip(("enlem", "boylam"), nokta(ev, k, d)), yaricap=r) for k, d, r in bolgeler_kd]
    k = HssKalkani(8, 20, 40, 80, 20, 60)
    kurulum(u)
    icerde = 0.0; olaylar = []; dt = 0.1; t = 0.0
    while t < sure:
        u.guncelle(dt); t += dt
        aktif = bolgeler if t >= aktivasyon else []
        if u.irtifa > 5 and any(du.mesafe_ve_yon(u.enlem, u.boylam, b["enlem"], b["boylam"])[0] < b["yaricap"] for b in aktif):
            icerde += dt
        if kalkan_acik and abs(t - round(t)) < 1e-6:
            v = TelemetriVerisi(); v.bagli = True; v.konum_var = True
            v.enlem, v.boylam, v.irtifa, v.yonelme = u.enlem, u.boylam, u.irtifa, u.yonelme
            v.yer_hizi = v.hava_hizi = u.hiz; v.arm = u.arm; v.mod = du.MOD_ADI[u.mod]
            if u.nav_hedef is not None:
                v.hedef_yon, v.nokta_mesafe = u.nav[3], u.nav[4]
            temiz = not rota_ihlal_ediyor_mu(u.gorev, aktif) if aktif else True
            for e in k.adim(v, t, aktif, sinir, ev, temiz):
                if e[0] == "git":
                    u.hedef = (e[1], e[2], e[3]); u.mod_ayarla(du.MODLAR["GUIDED"], sessiz=True)
                elif e[0] == "mod":
                    u.mod_ayarla(du.MODLAR[e[1]], sessiz=True)
                elif e[0] == "log":
                    olaylar.append(f"{t:5.0f}s {e[2]}")
    print(f"--- {ad}: kalkan={'AÇIK' if kalkan_acik else 'kapalı'}  HSS içinde {icerde:.1f} sn, kaçış {k.kacis_sayisi}, son mod {du.MOD_ADI[u.mod]}")
    for o in olaylar[:6]: print("   ", o)
    return icerde

def takeoff(u):
    u.arm = True; u.mod_ayarla(du.MODLAR["TAKEOFF"])
def auto(u):
    u.arm = True; u.irtifa = 100; u.hiz = 15; u.mod_ayarla(du.MODLAR["AUTO"])
def guided_ici(u):
    u.arm = True; u.irtifa = 80; u.hiz = 15
    u.hedef = (*nokta(u.ev, 300, 300), 80); u.mod_ayarla(du.MODLAR["GUIDED"])

senaryolar = [
    ("A kalkış yönünde HSS (NE 250 m)", [(180, 180, 80)], takeoff, 0),
    ("B kalkış sonrası LOITER dairesi HSS'ye taşıyor", [(330, 330, 60)], takeoff, 0),
    ("C AUTO oval rota, sunucu HSS'leri rotanın üstünde", [(0, 400, 120), (400, 0, 80), (-380, -150, 60)], auto, 0),
    ("D 'Buraya git' hedefi HSS içinde", [(300, 300, 90)], guided_ici, 0),
    ("E HSS uçuşta, uçağın önünde aniden açılıyor", [(150, 0, 120), (-150, 250, 90)], auto, 30),
    ("F iç içe 3 HSS (ekran görüntüsündeki gibi)", [(200, 120, 90), (260, 230, 70), (120, 260, 70)], takeoff, 0),
]
for ad, b, kur, akt in senaryolar:
    a = calistir(ad, b, kur, kalkan_acik=False, aktivasyon=akt)
    c = calistir(ad, b, kur, kalkan_acik=True, aktivasyon=akt)

from core.rota_planlayici import kacis_rotasi_hesapla
def auto_temiz_rota(u):
    auto(u)
    b = [dict(zip(("enlem", "boylam"), nokta(u.ev, k, d)), yaricap=r) for k, d, r in [(0, 400, 120), (400, 0, 80), (-380, -150, 60)]]
    yeni, rap = kacis_rotasi_hesapla(u.gorev, b, 40, 30)
    u.gorev = yeni
calistir("G AUTO, kaçış rotası yüklü (yanlış alarm olmamalı)", [(0, 400, 120), (400, 0, 80), (-380, -150, 60)], auto_temiz_rota, sure=400)
def loiter_yakin(u):
    u.arm=True; u.irtifa=80; u.hiz=15
    u.enlem,u.boylam = nokta(u.ev,0,0); u.mod_ayarla(du.MODLAR["LOITER"])
calistir("H LOITER, HSS 230 m ötede (daire temiz, alarm olmamalı)", [(0, 230, 40)], loiter_yakin, sure=300)

ev=(du.config.HARITA_BASLANGIC_ENLEM, du.config.HARITA_BASLANGIC_BOYLAM)
kare=[nokta(ev,k,d) for k,d in [(500,-500),(500,500),(-500,500),(-500,-500)]]
calistir("I sınır ±500 m, HSS sınıra yakın + AUTO", [(380, 0, 100), (0, 400, 90)], auto, sure=300, sinir=kare)

from core.rota_planlayici import devriye_rotasi
def auto_devriye(u):
    auto(u)
    b = [dict(zip(("enlem", "boylam"), nokta(u.ev, k, d)), yaricap=r) for k, d, r in [(200, -250, 90), (-300, 300, 80)]]
    s = [nokta(u.ev, k, d) for k, d in [(500, -600), (500, 600), (-500, 600), (-500, -600)]]
    u.gorev, _ = devriye_rotasi(s, 100, 80, u.ev, hss=b)
    u.hedef_sinir = s
calistir("J YKİ'nin devriye rotası (HSS'leri kendisi dolaşıyor)", [(200, -250, 90), (-300, 300, 80)], auto_devriye, sure=400)
