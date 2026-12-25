import math

from core.gorev_dosyasi import nokta_kaydir
from core.rakip_analizi import gorus_konisinde
from core.rota_planlayici import sinir_durumu, yerel_xy
from core.telemetri import mesafe_m


def aci_farki(a: float, b: float) -> float:
    """a'dan b'ye işaretli en kısa açı (-180..180)."""
    return (b - a + 180.0) % 360.0 - 180.0


def ileri_tasi(rakipler: list, yas_sn: float = 0.0, en_fazla_sn: float = 3.0) -> list:
    """Her rakibi (zaman_farki + listenin yaşı) kadar kendi hızı ve yönüyle ileri taşınmış
    kopyasıyla döndürür. Hız ya da yön yoksa olduğu gibi kalır. Sunucuya giden veriye dokunmaz."""
    sonuc = []
    for r in rakipler:
        try:
            hiz = float(r.get("iha_hizi", r.get("iha_hiz", 0.0)) or 0.0)
            yon = float(r["iha_yonelme"])
            sure = min(max(float(r.get("zaman_farki", 0.0) or 0.0) / 1000.0 + yas_sn, 0.0), en_fazla_sn)
            enlem, boylam = float(r["iha_enlem"]), float(r["iha_boylam"])
        except (KeyError, TypeError, ValueError):
            sonuc.append(r)
            continue
        if hiz <= 0 or sure <= 0:
            sonuc.append(r)
            continue
        yeni_enlem, yeni_boylam = nokta_kaydir(enlem, boylam, yon, hiz * sure)
        sonuc.append(dict(r, iha_enlem=yeni_enlem, iha_boylam=yeni_boylam))
    return sonuc


def hedef_adaylari(biz: tuple, rakipler: list, son_kilit_takim=None, yari_aci: float = 25.0,
                   menzil: float = 150.0, dikey_sinir: float = 40.0, yerde_irtifa: float = 10.0) -> list:
    """biz: (enlem, boylam, irtifa, yon). rakipler: sunucunun konumBilgileri listesi.
    Dönen liste uygunluğa göre sıralı; her öğe:
      takim, mesafe, kerteriz (rakibin bize göre pusula yönü), aci (burnumuza göre, - sol / + sağ),
      dz (rakip irtifası - bizim), konide (kameramızda mı), tehdit (biz onun konisinde miyiz),
      tekrar (son kilitlenilen takım), yerde (kilitlenilemez), puan (0-100), enlem, boylam, yon"""
    enlem, boylam, irtifa, yon = biz
    sonuc = []
    for r in rakipler:
        try:
            re_, rb = float(r["iha_enlem"]), float(r["iha_boylam"])
            rz = float(r.get("iha_irtifa", irtifa))
            ryon = float(r.get("iha_yonelme", 0.0))
            no = r.get("takim_numarasi")
        except (KeyError, TypeError, ValueError):
            continue
        x, y = yerel_xy(re_, rb, (enlem, boylam))
        mesafe = math.hypot(x, y)
        kerteriz = math.degrees(math.atan2(x, y)) % 360.0
        aci = aci_farki(yon, kerteriz)
        dz = rz - irtifa
        dikey_uygun = abs(dz) <= dikey_sinir
        konide = abs(aci) <= yari_aci and mesafe <= menzil and dikey_uygun
        tehdit = dikey_uygun and gorus_konisinde((re_, rb), ryon, (enlem, boylam), yari_aci, menzil)[0]
        tekrar = son_kilit_takim is not None and no == son_kilit_takim
        yerde = rz < yerde_irtifa
        puan = (55.0 * max(0.0, 1.0 - abs(aci) / 180.0) + 35.0 * max(0.0, 1.0 - mesafe / (4.0 * menzil))
                + 10.0 * max(0.0, 1.0 - abs(dz) / (2.0 * dikey_sinir)))
        if konide:
            puan += 25.0
        if tekrar or yerde:
            puan *= 0.3
        sonuc.append({"takim": no, "mesafe": mesafe, "kerteriz": kerteriz, "aci": aci, "dz": dz,
                      "konide": konide, "tehdit": tehdit, "tekrar": tekrar, "yerde": yerde, "puan": min(100.0, puan),
                      "enlem": re_, "boylam": rb, "yon": ryon, "irtifa": rz})
    sonuc.sort(key=lambda a: (a["tekrar"] or a["yerde"], not a["konide"], -a["puan"]))
    return sonuc


def goreli_konumlar(biz: tuple, noktalar) -> list:
    """Geçmiş konumları (enlem, boylam) bugünkü konumumuza ve burnumuza göre (mesafe, açı) yap:
    radardaki rakip izi için. biz: (enlem, boylam, irtifa, yon)."""
    enlem, boylam, _irtifa, yon = biz
    sonuc = []
    for ne, nb in noktalar:
        x, y = yerel_xy(ne, nb, (enlem, boylam))
        sonuc.append((math.hypot(x, y), aci_farki(yon, math.degrees(math.atan2(x, y)) % 360.0)))
    return sonuc


def _guvenli_mi(enlem, boylam, hss: list, sinir: list, hss_payi: float, sinir_payi: float) -> bool:
    for b in hss:
        if mesafe_m(enlem, boylam, b["enlem"], b["boylam"]) < b["yaricap"] + hss_payi:
            return False
    if len(sinir) >= 3:
        iceride, kenar = sinir_durumu(enlem, boylam, sinir)
        if not iceride or kenar < sinir_payi:
            return False
    return True


def kacis_noktasi(biz: tuple, tehdit: dict, hss: list = (), sinir: list = (), mesafe: float = 250.0,
                  irtifa_farki: float = 25.0, min_irtifa: float = 60.0, max_irtifa: float = 150.0,
                  hss_payi: float = 40.0, sinir_payi: float = 50.0):
    """Tehdit eden rakibin konisinden en hızlı çıkış noktası: rakibin burnuna DİK iki yön ve
    onların ±30°'si denenir; yol boyunca (her 25 m) HSS'ye / sınır dışına girmeyen ve uçağın
    şu anki yönünden en az dönüş gerektiren seçilir. İrtifa rakipten uzaklaşacak yöne değişir.
    biz: (enlem, boylam, irtifa, yon). Döndürür (enlem, boylam, irtifa, yon_derece) ya da None."""
    enlem, boylam, irtifa, yon = biz
    ryon = float(tehdit.get("yon", 0.0))
    adaylar = []
    for taban in (ryon + 90.0, ryon - 90.0):
        for ek in (0.0, 30.0, -30.0):
            adaylar.append((taban + ek) % 360.0)
    en_iyi = None
    for h in adaylar:
        nokta = nokta_kaydir(enlem, boylam, h, mesafe)
        guvenli = all(_guvenli_mi(*nokta_kaydir(enlem, boylam, h, d), hss, sinir, hss_payi, sinir_payi)
                      for d in range(25, int(mesafe) + 1, 25))
        if not guvenli:
            continue
        donus = abs(aci_farki(yon, h))
        if en_iyi is None or donus < en_iyi[0]:
            en_iyi = (donus, nokta, h)
    if en_iyi is None:
        return None
    rz = float(tehdit.get("irtifa", irtifa))
    hedef_irtifa = irtifa + irtifa_farki if rz <= irtifa else irtifa - irtifa_farki
    hedef_irtifa = min(max(hedef_irtifa, min_irtifa), max_irtifa)
    return (en_iyi[1][0], en_iyi[1][1], hedef_irtifa, en_iyi[2])
