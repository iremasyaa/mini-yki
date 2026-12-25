"""Gerçekçi uçuş zarfı: bir sabit kanat İHA'nın rotayı gerçekten uçup uçamayacağını denetler.

Neden? Rastgele irtifalar ve keskin köşeler uçakta sert yatış (60°+), stall ya da irtifa
kaybına yol açar. Burada fizikle denetlenir:

  Dönüş yarıçapı   R = V² / (g · tan φ)          (V hava hızı, φ yatış açısı)
  Köşe payı        d = R · tan(Δψ / 2)           (Δψ yön değişimi: uçak dönüşe bu kadar
                                                  önce başlamalı, sonra bu kadar uzakta biter)
  Uçuş yolu açısı  γ = atan(Δh / bacak uzunluğu)  (tırmanma / alçalma dikliği)

Örnek: 22 m/s, 40° yatış → R ≈ 59 m. 90° köşe için iki bacakta da ~59 m pay gerekir.
"""
import math

from core.gorev_dosyasi import (DO_JUMP, DO_LAND_START, NAV_LAND, NAV_LOITER_TO_ALT, NAV_TAKEOFF,
                                NAV_WAYPOINT, konumlu_mu, yon_ve_mesafe)

G = 9.81


def donus_yaricapi_m(hiz_ms: float, yatis_derece: float) -> float:
    yatis = max(5.0, min(float(yatis_derece), 80.0))
    return float(hiz_ms) ** 2 / (G * math.tan(math.radians(yatis)))


def gereken_yatis_derece(hiz_ms: float, yaricap_m: float) -> float:
    """Verilen yarıçapta dönmek için gereken yatış açısı."""
    if yaricap_m <= 0:
        return 90.0
    return math.degrees(math.atan(float(hiz_ms) ** 2 / (G * yaricap_m)))


def _aci_farki(a: float, b: float) -> float:
    return abs((b - a + 180.0) % 360.0 - 180.0)


def rota_denetle(ogeler: list, ev=None, hiz_ms: float = 22.0, yatis_derece: float = 40.0,
                 irtifa_araligi=(30.0, 150.0), max_tirmanma_derece: float = 8.0,
                 keskin_donus_derece: float = 120.0) -> list:
    """Rota (ev HARİÇ öğeler) için uyarı listesi: [(seviye, metin)], seviye "kotu" ya da "orta".
    ev: (enlem, boylam) ya da None. Boş liste = rota bu uçakla uçulabilir."""
    uyarilar = []
    R = donus_yaricapi_m(hiz_ms, yatis_derece)
    en_az, en_cok = irtifa_araligi
    # İniş dizisindeki öğeler (alçalma dairesi, temas) irtifa sınırına tabi değil
    inis_bas = next((i for i, o in enumerate(ogeler) if int(o["komut"]) == DO_LAND_START), len(ogeler))
    noktalar = []  # (sıra no, enlem, boylam, irtifa, komut)
    if ev is not None:
        noktalar.append((0, ev[0], ev[1], 0.0, NAV_TAKEOFF))
    for i, o in enumerate(ogeler):
        komut = int(o["komut"])
        if komut in (DO_JUMP, DO_LAND_START) or not konumlu_mu(o):
            continue
        if komut == NAV_TAKEOFF:
            if not en_az * 0.5 <= o["irtifa"] <= en_cok:
                uyarilar.append(("orta", f"{i + 1}. öğe (kalkış) irtifası {o['irtifa']:.0f} m: "
                                         f"{en_az * 0.5:.0f}–{en_cok:.0f} m önerilir"))
            continue  # kalkışın konumu kullanılmaz (uçak bulunduğu yönde kalkar)
        if komut == NAV_WAYPOINT and i < inis_bas and not en_az <= o["irtifa"] <= en_cok:
            uyarilar.append(("kotu", f"{i + 1}. nokta {o['irtifa']:.0f} m: uçuş sınırı {en_az:.0f}–{en_cok:.0f} m"))
        noktalar.append((i + 1, o["enlem"], o["boylam"], float(o["irtifa"]), komut))

    tirmanma_siniri = math.tan(math.radians(max_tirmanma_derece))
    bacaklar = []
    for a, b in zip(noktalar, noktalar[1:]):
        yon, uzunluk = yon_ve_mesafe(a[1], a[2], b[1], b[2])
        bacaklar.append((yon, uzunluk, a, b))
        if b[4] in (NAV_LAND, NAV_LOITER_TO_ALT) or a[0] == 0:
            continue  # iniş süzülüşü ve kalkış tırmanışı ArduPlane'in kendi profiliyle uçulur
        dh = b[3] - a[3]
        if uzunluk > 1 and abs(dh) / uzunluk > tirmanma_siniri:
            gereken = abs(dh) / tirmanma_siniri
            ne = "tırmanma" if dh > 0 else "alçalma"
            uyarilar.append(("kotu", f"{a[0]}→{b[0]}. nokta: {uzunluk:.0f} m'de {abs(dh):.0f} m {ne} "
                                     f"({math.degrees(math.atan(abs(dh) / uzunluk)):.0f}°, en çok "
                                     f"{max_tirmanma_derece:.0f}°): noktalar en az {gereken:.0f} m arayla olmalı"))
        if 1 < uzunluk < 2 * R and b[4] == NAV_WAYPOINT:
            uyarilar.append(("orta", f"{a[0]}→{b[0]}. nokta arası {uzunluk:.0f} m: dönüş çapından "
                                     f"({2 * R:.0f} m) kısa, uçak noktayı ıskalayıp tur atabilir"))

    for (y1, l1, _a, b), (y2, l2, _b, c) in zip(bacaklar, bacaklar[1:]):
        if b[4] != NAV_WAYPOINT:
            continue
        donus = _aci_farki(y1, y2)
        if donus < 5:
            continue
        pay = R * math.tan(math.radians(min(donus, 170.0)) / 2)
        if donus >= keskin_donus_derece:
            uyarilar.append(("kotu", f"{b[0]}. noktada {donus:.0f}° geri dönüş: uçak {R:.0f} m yarıçapla "
                                     f"tur atarak döner; araya bir nokta ekleyip dönüşü ikiye bölün"))
        elif pay > min(l1, l2) * 0.9:
            yatis = gereken_yatis_derece(hiz_ms, min(l1, l2) * 0.9 / math.tan(math.radians(donus) / 2))
            uyarilar.append(("orta", f"{b[0]}. noktada {donus:.0f}° dönüş için bacak kısa: {hiz_ms:.0f} m/s'de "
                                     f"~{min(yatis, 89):.0f}° yatış gerekir (sınır {yatis_derece:.0f}°)"))
    return uyarilar


def koseleri_yumusat(noktalar: list, pay_m: float) -> list:
    """[(enlem, boylam)] çokgen yolunun köşelerini pah kırar: her köşe yerine köşeden pay_m
    önce ve sonra iki nokta (90° dönüş iki 45° dönüşe bölünür). İlk ve son nokta kalır."""
    if len(noktalar) < 3:
        return list(noktalar)
    sonuc = [noktalar[0]]
    for onceki, kose, sonraki in zip(noktalar, noktalar[1:], noktalar[2:]):
        for uc in (onceki, sonraki):
            _yon, uzunluk = yon_ve_mesafe(kose[0], kose[1], uc[0], uc[1])
            oran = min(pay_m, uzunluk * 0.4) / max(uzunluk, 1e-6)
            sonuc.append((kose[0] + (uc[0] - kose[0]) * oran, kose[1] + (uc[1] - kose[1]) * oran))
    sonuc.append(noktalar[-1])
    return sonuc
