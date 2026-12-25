import math

from core.rota_planlayici import (_gorunurluk_yolu, _segment_daire_uzakligi, enlem_boylam, sinir_durumu,
                                  yerel_xy)

OTONOM_MODLAR = ("AUTO", "GUIDED", "LOITER", "RTL", "TAKEOFF", "CIRCLE")
DAIRE_MODLARI = ("GUIDED", "LOITER", "RTL", "CIRCLE")


def _ileri(x, y, yon_derece, mesafe):
    r = math.radians(yon_derece)
    return x + mesafe * math.sin(r), y + mesafe * math.cos(r)


def tehlike_bul(konum, yon, hiz, bolgeler, bakis_sn=8.0, pay_m=20.0,
                daire_merkezi=None, daire_yaricap=80.0, yol_siniri=None):
    """Uçak önümüzdeki `bakis_sn` saniyede (ya da çizdiği dairede) bir HSS'ye girecek mi?

    konum: (enlem, boylam)   yon: derece   hiz: m/s
    bolgeler: [{"enlem","boylam","yaricap"}, ...]
    daire_merkezi: (enlem, boylam) uçak bir noktanın etrafında dönüyorsa, yoksa None
    Döndürür: None (sorun yok) ya da {"sebep": str, "kume": ((x, y), r), "ref": ref, "sure": sn}
    """
    if not bolgeler:
        return None
    ref = konum
    daireler = [(yerel_xy(b["enlem"], b["boylam"], ref), b["yaricap"]) for b in bolgeler]
    x0, y0 = 0.0, 0.0
    hiz = max(hiz, 12.0)

    for c, r in daireler:
        if math.hypot(x0 - c[0], y0 - c[1]) < r:
            return {"sebep": "uçak HSS'nin İÇİNDE", "kume": (c, r), "ref": ref, "sure": 0.0}

    esikler = [min(pay_m, max(math.hypot(c[0], c[1]) - r, 0.0) / 2) for c, r in daireler]

    def yol_kontrol(yon_d, uzunluk):
        adim = 10.0
        m = adim
        while m <= uzunluk + 1e-9:
            x, y = _ileri(x0, y0, yon_d, m)
            for (c, r), esik in zip(daireler, esikler):
                if math.hypot(x - c[0], y - c[1]) < r + esik:
                    sn = m / hiz
                    return {"sebep": f"{sn:.0f} sn içinde HSS'ye girecek", "kume": (c, r), "ref": ref, "sure": sn}
            m += adim
        return None

    if daire_merkezi is not None:
        mx, my = yerel_xy(daire_merkezi[0], daire_merkezi[1], ref)
        uzak = math.hypot(mx, my)
        if uzak > daire_yaricap * 1.6:
            sonuc = yol_kontrol(math.degrees(math.atan2(mx, my)), min(hiz * bakis_sn, uzak))
            if sonuc:
                return sonuc
        for c, r in daireler:
            if math.hypot(mx - c[0], my - c[1]) < r + daire_yaricap + pay_m * 0.5:
                return {"sebep": "dönüş dairesi HSS'ye taşıyor", "kume": (c, r), "ref": ref, "sure": None}
        return None

    uzunluk = hiz * bakis_sn if yol_siniri is None else min(hiz * bakis_sn, yol_siniri)
    return yol_kontrol(yon, uzunluk)


def guvenli_nokta(konum, yon, tehlike, bolgeler, sinir=None, pay_m=40.0, daire_yaricap=80.0):
    """Tehlikeli bölgeden uzakta, dönüş dairesiyle birlikte HİÇBİR HSS'ye değmeyen ve
    yarışma sınırının içinde kalan en yakın nokta. Bulamazsa None.

    Arama: bölge merkezinden uçağa doğru (dışarı çıkmanın en kısa yolu) bir yön alınır,
    sonra bu yönün ±20°, ±40° ... sağı/solu denenir. Uçağın gittiği yöne yakın olanlar
    önce denenir (uçak geri dönmek zorunda kalmasın)."""
    ref = tehlike["ref"]
    (cx, cy), r = tehlike["kume"]
    daireler = [(yerel_xy(b["enlem"], b["boylam"], ref), b["yaricap"]) for b in bolgeler]
    dx, dy = -cx, -cy
    if math.hypot(dx, dy) < 1.0:
        dx, dy = _ileri(0, 0, yon, 1.0)
    temel = math.degrees(math.atan2(dx, dy))
    uzaklik = r + pay_m + daire_yaricap

    adaylar = []
    for kayma in range(0, 181, 20):
        for isaret in ((1,) if kayma in (0, 180) else (1, -1)):
            aci = temel + isaret * kayma
            px, py = _ileri(cx, cy, aci, uzaklik)
            hedef_yon = math.degrees(math.atan2(px, py))
            sapma = abs((hedef_yon - yon + 180) % 360 - 180)
            adaylar.append((kayma * 2 + sapma, px, py))
    adaylar.sort()

    for _, px, py in adaylar:
        if any(math.hypot(px - c[0], py - c[1]) < rr + daire_yaricap + pay_m * 0.5 for c, rr in daireler):
            continue
        if any(_segment_daire_uzakligi((0.0, 0.0), (px, py), c)[0] < rr
               for c, rr in daireler if math.hypot(c[0], c[1]) >= rr):
            continue
        enlem, boylam = enlem_boylam(px, py, ref)
        if sinir and len(sinir) >= 3:
            iceride, kenar = sinir_durumu(enlem, boylam, sinir)
            if not iceride or kenar < daire_yaricap + pay_m:
                continue
        return enlem, boylam
    return None


def donus_yolu(konum, hedef, bolgeler, sinir=None, pay_m=30.0):
    """Uçak konum'dan hedef'e (AUTO'ya dönünce gideceği rota noktası) düz giderse bir HSS'ye
    girer mi? Girmezse [] döner. Girerse HSS'leri dolaşan ara noktalar [(enlem, boylam), ...];
    dolaşan yol da bulunamazsa None."""
    ref = konum
    b = yerel_xy(hedef[0], hedef[1], ref)
    daireler = [(yerel_xy(z["enlem"], z["boylam"], ref), z["yaricap"] + pay_m) for z in bolgeler]
    engel = [(c, r) for c, r in daireler
             if math.hypot(c[0], c[1]) >= r and math.hypot(b[0] - c[0], b[1] - c[1]) >= r]
    if not any(_segment_daire_uzakligi((0.0, 0.0), b, c)[0] < r for c, r in engel):
        return []
    cokgen = [yerel_xy(e, bb, ref) for e, bb in sinir] if sinir and len(sinir) >= 3 else None
    for kenar_m in (100.0, 40.0):
        yol = _gorunurluk_yolu((0.0, 0.0), b, engel, cokgen, pay_m, kenar_m)
        if yol:
            return [enlem_boylam(x, y, ref) for x, y in yol]
    return None


KALKIS_RULMAN_M = 60.0
KALKIS_EGIM = 2.8


def kalkis_yolu_kontrol(konum, yon, kalkis_irtifa, bolgeler, pay_m=20.0):
    """ArduPlane rotadaki KALKIŞ öğesinde uçağı pist yönünde DÜMDÜZ, öğenin irtifasına kadar
    tırmandırır; ancak sonra ilk rota noktasına döner. Bu düz yol bir HSS'den geçiyor mu?
    Döndürür: None ya da {"bolge": sıra (1'den), "mesafe": bölgeye kaç m sonra girilir,
    "uzunluk": düz yolun uzunluğu, "onerilen": bu yolun HSS'ye değmeyeceği en yüksek kalkış
    irtifası (5 m'ye yuvarlı; 0 = bu yönde kalkış hiç uygun değil)}"""
    if not bolgeler or kalkis_irtifa <= 0:
        return None
    uzunluk = KALKIS_RULMAN_M + KALKIS_EGIM * kalkis_irtifa
    daireler = [(yerel_xy(b["enlem"], b["boylam"], konum), b["yaricap"]) for b in bolgeler]
    m = 10.0
    while m <= uzunluk + 1e-9:
        x, y = _ileri(0.0, 0.0, yon, m)
        for i, (c, r) in enumerate(daireler):
            if math.hypot(x - c[0], y - c[1]) < r + pay_m:
                onerilen = max(0.0, (m - KALKIS_RULMAN_M - 40.0) / KALKIS_EGIM)
                onerilen = math.floor(onerilen / 5.0) * 5.0
                return {"bolge": i + 1, "mesafe": m, "uzunluk": uzunluk,
                        "onerilen": onerilen if onerilen >= 20 else 0.0}
        m += 10.0
    return None


def daire_merkezi_tahmini(v, ev=None):
    """Uçak bir noktanın etrafında dönüyorsa o noktayı tahmin et.
    RTL'de ev; diğer daire modlarında otopilotun bildirdiği hedef (NAV_CONTROLLER_OUTPUT:
    hedef yönü + kalan mesafe) kullanılır."""
    if v.mod not in DAIRE_MODLARI:
        return None
    if v.mod == "RTL" and ev:
        return ev
    if v.nokta_mesafe <= 0:
        return (v.enlem, v.boylam)
    ref = (v.enlem, v.boylam)
    x, y = _ileri(0, 0, v.hedef_yon, v.nokta_mesafe)
    return enlem_boylam(x, y, ref)


def _mesafe(a, b):
    x, y = yerel_xy(b[0], b[1], a)
    return math.hypot(x, y)


class HssKalkani:
    """Kalkanın "hafızası" (durum makinesi). Ana pencere her saniye adim() çağırır;
    adim() ne yapılması gerektiğini EYLEM listesi olarak döndürür, kendisi komut göndermez:
        ("git", enlem, boylam, irtifa)   -> GUIDED ile bu noktaya git
        ("mod", "AUTO")                  -> moda geri dön
        ("log", seviye, metin)           -> olay kaydına yaz
        ("rota_duzelt",)                 -> AUTO rotası HSS'den geçiyor: kaçış rotası önerisi hazırla
    Böylece aynı sınıf hem arayüzde hem testte (deneme uçağıyla) kullanılır.

    Durumlar:
        BEKLİYOR : sorun yok, sadece izliyor
        KAÇIYOR  : uçağı güvenli noktaya gönderdi; uçak oraya varınca (ya da 25 sn sonra)
                   önceki görevine döner (AUTO ise ve rota temizse) veya orada bekler.
    """

    def __init__(self, bakis_sn=8.0, tetik_payi_m=20.0, kacis_payi_m=40.0,
                 daire_yaricap_m=80.0, min_irtifa_m=10.0, kacis_irtifa_m=60.0,
                 kalkis_irtifa_m=80.0):
        self.bakis_sn = bakis_sn
        self.tetik_payi_m = tetik_payi_m
        self.kacis_payi_m = kacis_payi_m
        self.daire_yaricap_m = daire_yaricap_m
        self.min_irtifa_m = min_irtifa_m
        self.kacis_irtifa_m = kacis_irtifa_m
        self.kalkis_irtifa_m = kalkis_irtifa_m
        self.sifirla()

    def sifirla(self):
        self.kaciyor = False
        self.hedef = None
        self.onceki_mod = ""
        self.baslangic = 0.0
        self.son_komut = -1e9
        self.son_hata = -1e9
        self.kacis_sayisi = 0
        self.dolasiyor = False

    def adim(self, v, simdi, bolgeler, sinir=None, ev=None, rota_temiz=None, daire_kontrolu=True,
             yol_siniri_m=None, devam=None):
        """devam: AUTO'ya dönünce uçağın gideceği rota noktası (enlem, boylam, atla). atla bir
        sıra numarasıysa önce o öğeye geçilir (ör. rota KALKIŞ öğesindeyken: AUTO'ya dönen uçak
        kalkışı baştan yapıp pist yönünde düz uçardı, yine HSS'ye girerdi)."""
        eylemler: list[tuple] = []
        havada = v.arm and v.irtifa >= self.min_irtifa_m
        if not bolgeler or not havada or not v.konum_var:
            if self.kaciyor:
                self.sifirla()
            return eylemler

        if v.mod not in OTONOM_MODLAR:
            if self.kaciyor:
                eylemler.append(("log", "uyari", f"HSS kalkanı: pilot {v.mod} moduna aldı, kalkan devreden çıktı"))
                self.sifirla()
            return eylemler

        if self.kaciyor and v.mod != "GUIDED" and simdi - self.son_komut > 3.0:
            eylemler.append(("log", "uyari", f"HSS kalkanı: mod elle {v.mod} yapıldı, kaçış iptal"))
            self.sifirla()

        konum = (v.enlem, v.boylam)
        if self.kaciyor and self.dolasiyor:
            merkez = None
        elif self.kaciyor:
            merkez = self.hedef
        else:
            merkez = daire_merkezi_tahmini(v, ev) if daire_kontrolu else None
        hedefli = v.mod == "AUTO" or (v.mod == "GUIDED" and yol_siniri_m is not None)
        yon = v.hedef_yon if (hedefli and v.nokta_mesafe > 0) else v.yonelme
        hiz = max(v.yer_hizi, v.hava_hizi)
        sinir_m = v.nokta_mesafe + 10 if (v.mod == "AUTO" and v.nokta_mesafe > 0) else None
        if yol_siniri_m is not None:
            sinir_m = yol_siniri_m
        if self.kaciyor and self.dolasiyor and self.hedef:
            hx, hy = yerel_xy(self.hedef[0], self.hedef[1], konum)
            yon, sinir_m = math.degrees(math.atan2(hx, hy)), math.hypot(hx, hy) + 10
        tehlike = tehlike_bul(konum, yon, hiz, bolgeler, self.bakis_sn, self.tetik_payi_m,
                              merkez, self.daire_yaricap_m, sinir_m)

        if tehlike is not None:
            if self.kaciyor and simdi - self.son_komut < 4.0:
                return eylemler
            nokta = guvenli_nokta(konum, v.yonelme, tehlike, bolgeler, sinir,
                                  self.kacis_payi_m, self.daire_yaricap_m)
            if nokta is None:
                if simdi - self.son_hata > 10.0:
                    self.son_hata = simdi
                    eylemler.append(("log", "hata", "HSS kalkanı: güvenli nokta BULUNAMADI "
                                                    "(bölgeler/sınır çok sıkışık). Elle müdahale edin!"))
                return eylemler
            if self.kaciyor and self.hedef and _mesafe(self.hedef, nokta) < 50:
                return eylemler
            hedef_irtifa = v.irtifa + v.irtifa_hatasi if v.nav_zaman > 0 else v.irtifa
            irtifa = max(v.irtifa, hedef_irtifa, self.kacis_irtifa_m)
            if v.mod == "TAKEOFF" or self.onceki_mod == "TAKEOFF":
                irtifa = max(irtifa, self.kalkis_irtifa_m)
            if not self.kaciyor:
                self.onceki_mod = v.mod
                self.baslangic = simdi
                self.kacis_sayisi += 1
            self.kaciyor = True
            self.dolasiyor = False
            self.hedef = nokta
            self.son_komut = simdi
            eylemler.append(("git", nokta[0], nokta[1], irtifa))
            eylemler.append(("log", "hata", f"⛨ HSS KALKANI: {tehlike['sebep']} ({self.onceki_mod}) → "
                                            f"güvenli noktaya yönlendirildi ({_mesafe(konum, nokta):.0f} m)"))
            return eylemler

        if self.kaciyor:
            vardi = _mesafe(konum, self.hedef) < self.daire_yaricap_m * 1.6
            if vardi or simdi - self.baslangic > 25.0:
                if self.onceki_mod in ("AUTO", "TAKEOFF") and rota_temiz and devam is not None:
                    yol = donus_yolu(konum, devam[:2], bolgeler, sinir, self.tetik_payi_m + 15.0)
                    if yol:
                        ileri = [p for p in yol if _mesafe(konum, p) > self.daire_yaricap_m * 1.6] or yol[-1:]
                        nokta = ileri[0]
                        if not self.dolasiyor:
                            eylemler.append(("log", "uyari", "HSS kalkanı: rotaya dönüş yolu HSS'den geçiyor, "
                                                             "bölge dolaşılıyor"))
                        self.dolasiyor = True
                        self.hedef = nokta
                        self.baslangic = self.son_komut = simdi
                        hedef_irtifa = v.irtifa + v.irtifa_hatasi if v.nav_zaman > 0 else v.irtifa
                        eylemler.append(("git", nokta[0], nokta[1], max(v.irtifa, hedef_irtifa, self.kacis_irtifa_m), True))
                        return eylemler
                    if yol is None:
                        if simdi - self.son_hata > 10.0:
                            self.son_hata = simdi
                            eylemler.append(("log", "hata", "HSS kalkanı: rotaya HSS'ye girmeden dönülemiyor, uçak "
                                                            "güvenli noktada bekliyor. Kaçış Rotası Hesapla → Yükle → AUTO"))
                        if not self.dolasiyor:
                            self.baslangic = simdi
                        return eylemler
                    if len(devam) > 2 and devam[2] is not None:
                        eylemler.append(("atla", int(devam[2])))
                    eylemler.append(("mod", "AUTO"))
                    eylemler.append(("log", "basari", "HSS kalkanı: tehlike geçti, AUTO rotaya dönülüyor"))
                elif self.onceki_mod in ("AUTO", "TAKEOFF") and rota_temiz:
                    eylemler.append(("mod", "AUTO"))
                    eylemler.append(("log", "basari", "HSS kalkanı: tehlike geçti, AUTO rotaya dönülüyor"))
                elif self.onceki_mod in ("AUTO", "TAKEOFF"):
                    eylemler.append(("rota_duzelt",))
                    eylemler.append(("log", "uyari", "HSS kalkanı: uçaktaki ROTA HSS'den geçiyor; uçak güvenli "
                                                     "noktada bekliyor. Kaçış Rotası Hesapla → Yükle → AUTO"))
                else:
                    eylemler.append(("log", "basari", f"HSS kalkanı: uçak güvenli noktada bekliyor (GUIDED). "
                                                      f"Önceki mod: {self.onceki_mod}"))
                sayi = self.kacis_sayisi
                self.sifirla()
                self.kacis_sayisi = sayi
        return eylemler
