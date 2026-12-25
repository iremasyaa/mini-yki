import os
KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys_path_ekle = [os.path.join(KOK, "src"), os.path.join(KOK, "araclar")]
import sys
for y in sys_path_ekle:
    sys.path.insert(0, y)
import types, math
from pymavlink import mavutil
class D:
    def __getattr__(s,n): return lambda *a,**k: None
mavutil.mavlink_connection=lambda *a,**k: types.SimpleNamespace(mav=D())
import deneme_ucak as du
from core.kamikaze import KamikazeSirasi
from core.hss_kalkani import HssKalkani
from core.telemetri import TelemetriVerisi
from core.rota_planlayici import enlem_boylam, yerel_xy
def tv(u):
    v=TelemetriVerisi(); v.bagli=v.konum_var=True
    v.enlem,v.boylam,v.irtifa,v.yonelme=u.enlem,u.boylam,u.irtifa,u.yonelme
    v.yer_hizi=v.hava_hizi=u.hiz; v.arm=u.arm; v.mod=du.MOD_ADI[u.mod]
    if u.nav_hedef is not None: v.hedef_yon,v.nokta_mesafe=u.nav[3],u.nav[4]
    return v
for qr_k,qr_d,bas in [(-200,250,30),(250,-300,30),(0,0,30),(100,100,80),(-150,-200,55)]:
    u=du.DenemeUcak("x"); u.arm=True; u.irtifa=100; u.hiz=15; u.mod_ayarla(du.MODLAR["AUTO"])
    for _ in range(int(bas*10)): u.guncelle(0.1)
    qr=enlem_boylam(qr_d,qr_k,u.ev)
    k=KamikazeSirasi(); kal=HssKalkani(8,20,40,80,20,60)
    hss=[dict(zip(("enlem","boylam"),enlem_boylam(250,250,u.ev)),yaricap=60)]
    t=float(bas); log=[]; prof=[]
    def uygula(es):
        for e in es:
            if e[0]=="git": u.hedef=(e[1],e[2],e[3]); u.mod_ayarla(du.MODLAR["GUIDED"],sessiz=True)
            elif e[0]=="mod": u.mod_ayarla(du.MODLAR[e[1]],sessiz=True)
            elif e[0]=="log": log.append(f"{t:5.1f}s irt {u.irtifa:5.1f}: {e[2]}")
    uygula(k.baslat(tv(u),*qr,110,45,t))
    hssde=0; geciste=None
    while t<bas+240:
        u.guncelle(0.1); t+=0.1
        uygula(k.adim(tv(u),t))
        if abs(t-round(t))<1e-6:
            es=kal.adim(tv(u),t,hss,None,u.ev,True,daire_kontrolu=not k.aktif,yol_siniri_m=(u.nav[4]+10) if k.aktif else None)
            if k.aktif and any(e[0]=="git" for e in es): uygula(k.iptal("kalkan"))
            uygula(es)
        x,y=yerel_xy(u.enlem,u.boylam,qr); d=math.hypot(x,y)
        if k.asama in ("DALIŞ","ÇIKIŞ") and (geciste is None or d<geciste[0]): geciste=(d,u.irtifa)
        if math.hypot(*yerel_xy(u.enlem,u.boylam,(hss[0]["enlem"],hss[0]["boylam"])))<60: hssde+=0.1
    print(f"QR ({qr_k},{qr_d}): QR'a en yakın geçiş {geciste[0] if geciste else -1:.0f} m, o anda irtifa {geciste[1] if geciste else -1:.0f} m; HSS'de {hssde:.1f}s; son mod {du.MOD_ADI[u.mod]}")
    for l in log: print("   ",l)
