import math

NAV_KOMUTLARI = {
    16,
    17,
    18,
    19,
    21,
    31,
}
WAYPOINT = 16
TASIMA_SINIRI_M = 150.0
FRAME_GORECELI_IRTIFA = 3

METRE_DERECE = 111_320.0


def yerel_xy(enlem, boylam, ref):
    x = (boylam - ref[1]) * METRE_DERECE * math.cos(math.radians(ref[0]))
    y = (enlem - ref[0]) * METRE_DERECE
    return x, y


def enlem_boylam(x, y, ref):
    enlem = ref[0] + y / METRE_DERECE
    boylam = ref[1] + x / (METRE_DERECE * math.cos(math.radians(ref[0])))
    return enlem, boylam


def _segment_daire_uzakligi(a, b, c):
    """c noktasının a-b doğru PARÇASINA en kısa uzaklığı ve en yakın noktanın
    parça üzerindeki konumu (t: 0 = a'da, 1 = b'de)."""
    abx, aby = b[0] - a[0], b[1] - a[1]
    uzunluk2 = abx * abx + aby * aby
    if uzunluk2 == 0:
        return math.hypot(c[0] - a[0], c[1] - a[1]), 0.0
    t = max(0.0, min(1.0, ((c[0] - a[0]) * abx + (c[1] - a[1]) * aby) / uzunluk2))
    px, py = a[0] + t * abx, a[1] + t * aby
    return math.hypot(c[0] - px, c[1] - py), t


def _teget_yay_noktalari(p, q, c, r, adim_rad, gecerli=None):
    """p'den q'ya, merkezi c yarıçapı r olan daireyi teğet-yay-teğet ile dolanan
    ara noktalar. p veya q dairenin içindeyse boş liste.

    gecerli: (Sürüm 2.1) noktalar listesini alıp True/False döndüren fonksiyon.
             Verilirse önce KISA taraf denenir; o taraf geçersizse (ör. yarışma
             sınırının dışına taşıyorsa) uzun taraf denenir. İkisi de geçersizse
             kısa taraf döner ve çağıran tarafa (None yerine) ikinci değer False gelir."""
    dp = math.hypot(p[0] - c[0], p[1] - c[1])
    dq = math.hypot(q[0] - c[0], q[1] - c[1])
    if dp <= r or dq <= r:
        return []

    ap = math.atan2(p[1] - c[1], p[0] - c[0])
    aq = math.atan2(q[1] - c[1], q[0] - c[0])
    tp = math.acos(r / dp)
    tq = math.acos(r / dq)

    secenekler = []
    for s in (+1, -1):
        giris = ap + s * tp
        cikis = aq - s * tq
        yay = ((cikis - giris) * s) % (2 * math.pi)
        secenekler.append((yay, s, giris))
    secenekler.sort()

    def noktalari_uret(yay, s, giris):
        parca = max(1, math.ceil(yay / adim_rad))
        adim = yay / parca
        r_kose = r / math.cos(adim / 2) if adim < math.pi else r * 1.5
        return [(c[0] + r_kose * math.cos(giris + s * adim * k),
                 c[1] + r_kose * math.sin(giris + s * adim * k)) for k in range(parca + 1)]

    adaylar = [noktalari_uret(*sec) for sec in secenekler]
    if gecerli is None:
        return adaylar[0]
    for aday in adaylar:
        if gecerli([p[:2]] + aday + [q[:2]]):
            return aday
    return None


def nokta_cokgende_mi(p, cokgen) -> bool:
    """'Işın atma' (ray casting) yöntemi: p'den sağa doğru sonsuz bir ışın çiz;
    çokgenin kenarlarını TEK sayıda kesiyorsa nokta içeridedir.
    (Frontend'de bir tıklamanın bir SVG şeklinin içinde olup olmadığı da böyle bulunur.)"""
    x, y = p
    icinde = False
    n = len(cokgen)
    for i in range(n):
        x1, y1 = cokgen[i]
        x2, y2 = cokgen[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            kesisim_x = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < kesisim_x:
                icinde = not icinde
    return icinde


def _parcalar_kesisiyor_mu(a, b, c, d) -> bool:
    """a-b parçası ile c-d parçası birbirini kesiyor mu? (çapraz çarpım işaretleri)"""
    def capraz(o, p, q):
        return (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])
    d1, d2 = capraz(c, d, a), capraz(c, d, b)
    d3, d4 = capraz(a, b, c), capraz(a, b, d)
    return (d1 > 0) != (d2 > 0) and (d3 > 0) != (d4 > 0)


def parca_cokgende_mi(a, b, cokgen) -> bool:
    """a-b doğru parçası TAMAMEN çokgenin içinde mi? (uçlar içeride ve hiçbir kenarı kesmiyor)"""
    if not (nokta_cokgende_mi(a, cokgen) and nokta_cokgende_mi(b, cokgen)):
        return False
    n = len(cokgen)
    return not any(_parcalar_kesisiyor_mu(a, b, cokgen[i], cokgen[(i + 1) % n]) for i in range(n))


def kenara_uzaklik(p, cokgen) -> float:
    """p noktasının çokgenin en yakın kenarına uzaklığı (metre, yerel xy)."""
    n = len(cokgen)
    return min(_segment_daire_uzakligi(cokgen[i], cokgen[(i + 1) % n], p)[0] for i in range(n))


def sinir_durumu(enlem, boylam, sinir):
    """Uçak yarışma sınırının içinde mi, en yakın kenara kaç metre?
    sinir: [(enlem, boylam), ...] köşeler.  Döndürür: (içeride_mi, kenara_uzaklık_m)"""
    ref = sinir[0]
    cokgen = [yerel_xy(e, b, ref) for e, b in sinir]
    p = yerel_xy(enlem, boylam, ref)
    return nokta_cokgende_mi(p, cokgen), kenara_uzaklik(p, cokgen)


def cokgen_alani_m2(sinir) -> float:
    """Ayakkabı bağı (shoelace) formülüyle çokgenin alanı (m²)."""
    ref = sinir[0]
    k = [yerel_xy(e, b, ref) for e, b in sinir]
    return abs(sum(k[i][0] * k[(i + 1) % len(k)][1] - k[(i + 1) % len(k)][0] * k[i][1]
                   for i in range(len(k)))) / 2


def _kumele(daireler):
    """Birbirine değen/üst üste binen daireleri, hepsini içine alan TEK daireye
    birleştir. [(merkez, yarıçap), ...] -> [(merkez, yarıçap), ...]

    Neden? İki daire arasındaki boşluk uçağın geçemeyeceği kadar dar olabilir;
    algoritma birinin etrafından dolanırken ötekine girer. Kümeyi tek engel
    saymak biraz daha uzun ama GÜVENLİ bir rota verir."""
    kumeler = [[d] for d in daireler]
    birlesti = True
    while birlesti:
        birlesti = False
        for i in range(len(kumeler)):
            for j in range(i + 1, len(kumeler)):
                if any(math.hypot(a[0][0] - b[0][0], a[0][1] - b[0][1]) < a[1] + b[1]
                       for a in kumeler[i] for b in kumeler[j]):
                    kumeler[i] += kumeler.pop(j)
                    birlesti = True
                    break
            if birlesti:
                break
    sonuc = []
    for kume in kumeler:
        if len(kume) == 1:
            sonuc.append(kume[0])
            continue
        toplam = sum(r for _, r in kume)
        mx = sum(c[0] * r for c, r in kume) / toplam
        my = sum(c[1] * r for c, r in kume) / toplam
        yaricap = max(math.hypot(c[0] - mx, c[1] - my) + r for c, r in kume)
        sonuc.append(((mx, my), yaricap))
    return sonuc


def yol_kontrol(bas, hedef, bolgeler, sinir=None):
    """Tek bir düz yolun (bas -> hedef) sorunlarını listeler.
    bas, hedef: (enlem, boylam). bolgeler: HSS listesi. sinir: köşeler ya da None.
    Döndürür: ["Hedef bir HSS bölgesinin İÇİNDE", ...]  (boş liste = sorun yok)

    Kullanıldığı yerler: 'Buraya git', kamikaze yaklaşması, RTL yolu izleme."""
    sorunlar = []
    ref = bas
    a, b = yerel_xy(*bas, ref), yerel_xy(*hedef, ref)
    for i, bolge in enumerate(bolgeler):
        c = yerel_xy(bolge["enlem"], bolge["boylam"], ref)
        r = bolge["yaricap"]
        ad = f"HSS-{i + 1} ({bolge.get('kaynak', 'sunucu')}, {r:.0f} m)"
        if math.hypot(b[0] - c[0], b[1] - c[1]) < r:
            sorunlar.append(f"Hedef nokta {ad} bölgesinin İÇİNDE")
        elif math.hypot(a[0] - c[0], a[1] - c[1]) >= r and _segment_daire_uzakligi(a, b, c)[0] < r:
            sorunlar.append(f"Düz yol {ad} bölgesinin içinden geçiyor")
    if sinir and len(sinir) >= 3:
        cokgen = [yerel_xy(e, bb, ref) for e, bb in sinir]
        if not nokta_cokgende_mi(b, cokgen):
            sorunlar.append("Hedef nokta YARIŞMA SINIRININ DIŞINDA")
        elif nokta_cokgende_mi(a, cokgen) and not parca_cokgende_mi(a, b, cokgen):
            sorunlar.append("Düz yol yarışma sınırının dışına taşıyor")
    return sorunlar


def kacis_rotasi_hesapla(ogeler, bolgeler, pay_m=40.0, adim_derece=30.0, sinir=None):
    """Kaçış rotası. Sürüm 2.2: birkaç yöntem denenir, GÜVENLİ olanların içinden EN AZ BOZANI seçilir:
      1) bölgeler ayrı ayrı dolanılır (teğet-yay)
      2) üst üste binen bölgeler tek engel sayılır (teğet-yay)
      3) sınırın içinden en kısa yol (görünürlük grafı)
      4) aynısı, güvenlik payı yarıya indirilmiş
    "En az bozan": orijinal noktalardan en azını kaybeden; eşitse listede önce gelen yöntem.
    Hiçbiri güvenli değilse ilk denemenin raporu (cozulemedi=True) döner."""
    denemeler = [
        (lambda: _kacis_ic(ogeler, bolgeler, pay_m, adim_derece, sinir, False), ""),
        (lambda: _kacis_dongu(ogeler, bolgeler, pay_m, sinir),
         "kapalı rota, HSS'lere değmeyecek şekilde içeriden daraltıldı"),
        (lambda: _kacis_itme(ogeler, bolgeler, pay_m, sinir),
         "rota şekli korunarak bölgelerin kenarına itildi"),
        (lambda: _kacis_graf(ogeler, bolgeler, pay_m, sinir),
         "HSS içindeki noktalar çıkarıldı, rota bölgelerin çevresinden en kısa yolla dolaştırıldı"),
        (lambda: _kacis_graf(ogeler, bolgeler, pay_m / 2, sinir),
         f"dar geçit: güvenlik payı {pay_m / 2:.0f} m'ye indirildi"),
        (lambda: _kacis_ic(ogeler, bolgeler, pay_m, adim_derece, sinir, True),
         "üst üste binen bölgeler tek engel sayıldı"),
    ]
    orijinal = len(_nav_noktalari(ogeler))
    ilk = None
    en_iyi = None
    for sira, (dene, aciklama) in enumerate(denemeler):
        sonuc = dene()
        if ilk is None:
            ilk = sonuc
        if sonuc[1]["cozulemedi"]:
            continue
        korunan = sum(1 for o in _nav_noktalari(sonuc[0]) if not o.get("kacis"))
        if sira == 0 and (orijinal - korunan > 0 or sonuc[1]["tasinan"] > 2):
            continue
        puan = (sira, orijinal - korunan, _rota_uzunlugu(sonuc[0]))
        if en_iyi is None or puan < en_iyi[0]:
            en_iyi = (puan, sonuc, aciklama)
        break
    if en_iyi is None:
        return ilk
    _, sonuc, aciklama = en_iyi
    if aciklama:
        sonuc[1]["uyarilar"].append(f"Seçilen yöntem: {aciklama}")
    return sonuc


def _rota_uzunlugu(ogeler):
    n = _nav_noktalari(ogeler)
    if len(n) < 2:
        return 0.0
    ref = (n[0]["enlem"], n[0]["boylam"])
    p = [yerel_xy(o["enlem"], o["boylam"], ref) for o in n]
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(p, p[1:]))


def _kacis_dongu(ogeler, bolgeler, pay_m, sinir, hucre_m=6.0):
    """Sürüm 2.2 — KAPALI DEVRİYE ROTALARI için "döngüyü daralt" yöntemi.

    Oval/kapalı rota bir alanı çevreler. HSS'ler bu rotaya değiyorsa yeni rota:
        (rotanın çevrelediği alan) ∩ (güvenli alan: sınırın içi, HSS+pay dışı)
    bölgesinin DIŞ KENARIDIR. Yani rota, bölgeye değdiği yerde bölgenin kenarından içeri
    kıvrılır; bir uç tamamen kapanmışsa döngü o ucun önünden döner. Rota kendi üstünden
    geçmez, şekil korunur. (Hesap, alan 6 m'lik ızgaraya bölünerek yapılır.)
    Kapalı olmayan rotalarda ya da güvenli alan çok küçük kalırsa cozulemedi=True döner.
    """
    rapor = {"eklenen": 0, "dolasilan": 0, "tasinan": 0, "uyarilar": [], "cozulemedi": True}
    nav_i = [i for i, o in enumerate(ogeler) if i >= 1 and o["komut"] in NAV_KOMUTLARI
             and not (o["enlem"] == 0 and o["boylam"] == 0)]
    if len(nav_i) < 4:
        return [dict(o) for o in ogeler], rapor
    ref = (ogeler[nav_i[0]]["enlem"], ogeler[nav_i[0]]["boylam"])
    yol = [yerel_xy(ogeler[i]["enlem"], ogeler[i]["boylam"], ref) for i in nav_i]
    kapali = math.hypot(yol[0][0] - yol[-1][0], yol[0][1] - yol[-1][1]) < 30 or \
        any(o["komut"] == DO_JUMP for o in ogeler)
    if not kapali:
        return [dict(o) for o in ogeler], rapor
    if math.hypot(yol[0][0] - yol[-1][0], yol[0][1] - yol[-1][1]) < 1:
        yol = yol[:-1]
    daireler = [(yerel_xy(b["enlem"], b["boylam"], ref), b["yaricap"] + pay_m) for b in bolgeler]
    cokgen = [yerel_xy(e, b, ref) for e, b in sinir] if sinir and len(sinir) >= 3 else None

    xs, ys = [x for x, _ in yol], [y for _, y in yol]
    x0, y0 = min(xs) - 2 * hucre_m, min(ys) - 2 * hucre_m
    nx = int((max(xs) - x0) / hucre_m) + 3
    ny = int((max(ys) - y0) / hucre_m) + 3
    if nx * ny > 250000:
        return [dict(o) for o in ogeler], rapor

    def merkez(ix, iy):
        return x0 + (ix + 0.5) * hucre_m, y0 + (iy + 0.5) * hucre_m

    izgara = [[False] * nx for _ in range(ny)]
    toplam = 0
    for iy in range(ny):
        for ix in range(nx):
            p = merkez(ix, iy)
            if not nokta_cokgende_mi(p, yol):
                continue
            toplam += 1
            if any(math.hypot(p[0] - c[0], p[1] - c[1]) < r for c, r in daireler):
                continue
            if cokgen is not None and (not nokta_cokgende_mi(p, cokgen) or kenara_uzaklik(p, cokgen) < 20):
                continue
            izgara[iy][ix] = True
    gorulen = [[False] * nx for _ in range(ny)]
    en_buyuk: list = []
    for iy in range(ny):
        for ix in range(nx):
            if izgara[iy][ix] and not gorulen[iy][ix]:
                parca, yigin = [], [(ix, iy)]
                gorulen[iy][ix] = True
                while yigin:
                    cx, cy = yigin.pop()
                    parca.append((cx, cy))
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        qx, qy = cx + dx, cy + dy
                        if 0 <= qx < nx and 0 <= qy < ny and izgara[qy][qx] and not gorulen[qy][qx]:
                            gorulen[qy][qx] = True
                            yigin.append((qx, qy))
                if len(parca) > len(en_buyuk):
                    en_buyuk = parca
    if toplam == 0 or len(en_buyuk) < 0.25 * toplam or len(en_buyuk) < 30:
        rapor["uyarilar"].append("Döngü daraltma: güvenli alan rotanın çevrelediği alanın çok küçük bir kısmı")
        return [dict(o) for o in ogeler], rapor
    secili = set(en_buyuk)
    bas = min(secili, key=lambda c: (c[1], c[0]))
    komsular = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]
    kenar = [bas]
    onceki_yon = 6
    akim = bas
    for _ in range(len(secili) * 4):
        bulundu = False
        for k in range(8):
            yon = (onceki_yon + 6 + k) % 8
            q = (akim[0] + komsular[yon][0], akim[1] + komsular[yon][1])
            if q in secili:
                akim, onceki_yon, bulundu = q, yon, True
                break
        if not bulundu or akim == bas:
            break
        kenar.append(akim)
    if len(kenar) < 8:
        return [dict(o) for o in ogeler], rapor
    pts = [merkez(*c) for c in kenar]

    def dp(p, tol):
        if len(p) <= 2:
            return p
        a, b = p[0], p[-1]
        en, idx = -1.0, 0
        for k in range(1, len(p) - 1):
            d = _segment_daire_uzakligi(a, b, p[k])[0]
            if d > en:
                en, idx = d, k
        if en <= tol:
            return [a, b]
        return dp(p[:idx + 1], tol)[:-1] + dp(p[idx:], tol)
    gercek = [(yerel_xy(b["enlem"], b["boylam"], ref), b["yaricap"] + pay_m * 0.5) for b in bolgeler]

    def guvenli(dongu):
        for a, b in zip(dongu, dongu[1:] + dongu[:1]):
            if any(_segment_daire_uzakligi(a, b, c)[0] < r for c, r in gercek):
                return False
            if cokgen is not None and not parca_cokgende_mi(a, b, cokgen):
                return False
        return True
    yari = len(pts) // 2
    sade = None
    capa = _dongu_capalari(pts, yol, gercek, cokgen, hucre_m)
    if capa is not None:
        for tol in (12.0, 8.0, 5.0, 3.0):
            aday_c = _capali_dongu(pts, yol, capa, dp, tol, hucre_m)
            if len(aday_c) >= 4 and guvenli([q[:2] for q in aday_c]):
                sade = aday_c
                break
    if sade is None:
        for tol in (12.0, 8.0, 5.0, 3.0):
            aday = dp(pts[:yari + 1], tol)[:-1] + dp(pts[yari:] + pts[:1], tol)[:-1]
            if len(aday) >= 4 and guvenli(aday):
                sade = [(x, y, None) for x, y in aday]
                break
    if sade is None:
        return [dict(o) for o in ogeler], rapor

    def alan(p):
        return sum(p[k][0] * p[(k + 1) % len(p)][1] - p[(k + 1) % len(p)][0] * p[k][1] for k in range(len(p)))
    if (alan([q[:2] for q in sade]) > 0) != (alan(yol) > 0):
        sade = sade[::-1]
    k0 = min(range(len(sade)), key=lambda k: math.hypot(sade[k][0] - yol[0][0], sade[k][1] - yol[0][1]))
    sade = sade[k0:] + sade[:k0]
    sade.append(sade[0])

    irtifa = ogeler[nav_i[0]]["irtifa"]
    sonuc = [dict(ogeler[0])]
    korunan = 0
    for x, y, oi in sade:
        if oi is not None:
            o = dict(ogeler[nav_i[oi]])
            o.pop("kacis", None)
            sonuc.append(o)
            korunan += 1
            continue
        e, b = enlem_boylam(x, y, ref)
        sonuc.append({"komut": WAYPOINT, "frame": FRAME_GORECELI_IRTIFA, "enlem": e, "boylam": b,
                      "irtifa": irtifa, "p1": 0, "p2": 0, "p3": 0, "p4": 0, "kacis": True})
    sonuc.append({"komut": DO_JUMP, "frame": FRAME_GORECELI_IRTIFA, "enlem": 0.0, "boylam": 0.0, "irtifa": 0,
                  "p1": 1, "p2": -1, "p3": 0, "p4": 0})
    for j, o in enumerate(sonuc):
        o["seq"] = j
    rapor["eklenen"] = len(sade) - korunan
    rapor["uyarilar"].append(f"Kapalı rota HSS'lere değmeyecek şekilde daraltıldı ({len(sade) - 1} noktalı döngü, "
                             f"{len(set(q[2] for q in sade if q[2] is not None))} orijinal nokta aynen korundu)")
    rapor["cozulemedi"] = bool(rota_ihlal_ediyor_mu(sonuc, bolgeler) or
                               (sinir and len(sinir) >= 3 and rota_sinir_disinda_mi(sonuc, sinir)))
    return sonuc, rapor


def _dongu_capalari(pts, yol, gercek, cokgen, hucre_m):
    """Döngü daraltmada korunacak orijinal noktalar: güvenli ve izlenen kenarın üstünde kalanlar.
    [(iz_indeksi, orijinal_indeks), ...] iz sırasına göre; sıra orijinalle tutarsızsa None."""
    capa = []
    for oi, v in enumerate(yol):
        if any(math.hypot(v[0] - c[0], v[1] - c[1]) < r + 3 for c, r in gercek):
            continue
        if cokgen is not None and (not nokta_cokgende_mi(v, cokgen) or kenara_uzaklik(v, cokgen) < 20):
            continue
        k = min(range(len(pts)), key=lambda j: math.hypot(pts[j][0] - v[0], pts[j][1] - v[1]))
        if math.hypot(pts[k][0] - v[0], pts[k][1] - v[1]) <= 2.0 * hucre_m:
            capa.append((k, oi))
    if len(capa) < 2:
        return None
    capa.sort()
    n = len(yol)
    for yon in (1, -1):
        adim = [((capa[(i + 1) % len(capa)][1] - capa[i][1]) * yon) % n for i in range(len(capa))]
        if sum(adim) == n:
            return capa
    return None


def _capali_dongu(pts, yol, capa, dp, tol, hucre_m):
    """Çapalar (orijinal noktalar) arasında: orijinal kenar bozulmamışsa düz kenar,
    bozulmuşsa izlenen güvenli kenarın sadeleştirilmiş hali. [(x, y, orijinal_indeks|None), ...]"""
    m = len(pts)
    sonuc = []
    for i in range(len(capa)):
        k1, o1 = capa[i]
        k2, o2 = capa[(i + 1) % len(capa)]
        sonuc.append((yol[o1][0], yol[o1][1], o1))
        ara = [pts[(k1 + j) % m] for j in range(1, (k2 - k1) % m or m)]
        if not ara:
            continue
        a, b = yol[o1], yol[o2]
        if all(_segment_daire_uzakligi(a, b, q)[0] <= 1.5 * hucre_m for q in ara):
            continue
        parca = dp([a] + ara + [b], tol)[1:-1]
        sonuc.extend((x, y, None) for x, y in parca)
    return sonuc


def _gorunurluk_yolu(a, b, daireler, cokgen, pay_m, kenar_m=10.0):
    """a'dan b'ye, daireleri kesmeyen ve sınırın içinde kalan en kısa yol (ara noktalar) ya da None.
    Düğümler: dairelerin 15°'lik dış çokgen köşeleri + sınırın içe çekilmiş köşeleri."""
    merkez = ((sum(x for x, _ in cokgen) / len(cokgen), sum(y for _, y in cokgen) / len(cokgen))
              if cokgen else None)

    def nokta_ok(p):
        if any(math.hypot(p[0] - c[0], p[1] - c[1]) < r for c, r in daireler):
            return False
        return cokgen is None or (nokta_cokgende_mi(p, cokgen) and kenara_uzaklik(p, cokgen) >= kenar_m)

    def parca_ok(p, q):
        if any(_segment_daire_uzakligi(p, q, c)[0] < r - 0.5 for c, r in daireler):
            return False
        return cokgen is None or parca_cokgende_mi(p, q, cokgen)

    dugum = []
    for c, r in daireler:
        rk = r / math.cos(math.radians(7.5)) + 2
        for k in range(24):
            t = math.radians(15 * k)
            q = (c[0] + rk * math.cos(t), c[1] + rk * math.sin(t))
            if nokta_ok(q):
                dugum.append(q)
    if cokgen:
        for q in cokgen:
            ux, uy = merkez[0] - q[0], merkez[1] - q[1]
            n = math.hypot(ux, uy) or 1.0
            q2 = (q[0] + ux / n * max(pay_m, 30, kenar_m * 1.5), q[1] + uy / n * max(pay_m, 30, kenar_m * 1.5))
            if nokta_ok(q2):
                dugum.append(q2)
    noktalar = [a, b] + dugum
    n = len(noktalar)
    uzak = [float("inf")] * n
    onceki = [-1] * n
    ziyaret = [False] * n
    uzak[0] = 0.0
    while True:
        u = min((i for i in range(n) if not ziyaret[i]), key=lambda i: uzak[i], default=None)
        if u is None or uzak[u] == float("inf") or u == 1:
            break
        ziyaret[u] = True
        for v in range(n):
            if ziyaret[v]:
                continue
            d = math.hypot(noktalar[u][0] - noktalar[v][0], noktalar[u][1] - noktalar[v][1])
            if uzak[u] + d < uzak[v] and parca_ok(noktalar[u], noktalar[v]):
                uzak[v] = uzak[u] + d
                onceki[v] = u
    if uzak[1] == float("inf"):
        return None
    yol, u = [], onceki[1]
    while u not in (0, -1):
        yol.append(noktalar[u])
        u = onceki[u]
    return yol[::-1]


def _kacis_itme(ogeler, bolgeler, pay_m, sinir, ornek_m=20.0, sadelestirme_m=12.0):
    """Sürüm 2.2 — "İTME" yöntemi: rotanın ŞEKLİNİ korur.

    1) Rota 20 m'de bir örneklenir (orijinal noktalar dahil).
    2) Bir HSS'nin (+pay) içine düşen her örnek, o dairenin kenarına RADYAL olarak itilir:
       rota bölgenin içinden geçiyorsa, geçtiği taraftaki kenarı izleyen bir yaya dönüşür.
       Üst üste binen bölgelerde örnek, içinde kalmadığı ilk yere kadar tekrar itilir.
       Sınırın dışına düşen örnek sınırın içine alınır.
    3) Gereksiz ara noktalar sadeleştirilir (Douglas-Peucker); orijinal noktalar mümkünse korunur.
    4) Hâlâ bir bölgeyi kesen parça kalırsa (rota tam merkezden geçiyorsa) graf ile dolaştırılır.
    """
    rapor = {"eklenen": 0, "dolasilan": 0, "tasinan": 0, "uyarilar": [], "cozulemedi": False}
    nav = [i for i, o in enumerate(ogeler) if i >= 1 and o["komut"] in NAV_KOMUTLARI
           and not (o["enlem"] == 0 and o["boylam"] == 0)]
    if len(nav) < 2:
        rapor["cozulemedi"] = True
        return [dict(o) for o in ogeler], rapor
    ref = (ogeler[nav[0]]["enlem"], ogeler[nav[0]]["boylam"])
    daireler = [(yerel_xy(b["enlem"], b["boylam"], ref), b["yaricap"] + pay_m) for b in bolgeler]
    cokgen = [yerel_xy(e, b, ref) for e, b in sinir] if sinir and len(sinir) >= 3 else None
    merkez = ((sum(x for x, _ in cokgen) / len(cokgen), sum(y for _, y in cokgen) / len(cokgen))
              if cokgen else None)

    def gecerli(q):
        if any(math.hypot(q[0] - c[0], q[1] - c[1]) < r for c, r in daireler):
            return False
        return cokgen is None or (nokta_cokgende_mi(q, cokgen) and kenara_uzaklik(q, cokgen) >= 15)

    kesisimler = []
    for k1 in range(len(daireler)):
        for k2 in range(k1 + 1, len(daireler)):
            (c1, r1), (c2, r2) = daireler[k1], daireler[k2]
            d = math.hypot(c2[0] - c1[0], c2[1] - c1[1])
            if d >= r1 + r2 or d <= abs(r1 - r2) or d == 0:
                continue
            a_ = (r1 * r1 - r2 * r2 + d * d) / (2 * d)
            h = math.sqrt(max(0.0, r1 * r1 - a_ * a_))
            mx, my = c1[0] + a_ * (c2[0] - c1[0]) / d, c1[1] + a_ * (c2[1] - c1[1]) / d
            for sgn in (1, -1):
                qx = mx + sgn * h * (c2[1] - c1[1]) / d
                qy = my - sgn * h * (c2[0] - c1[0]) / d
                ux, uy = qx - mx, qy - my
                n = math.hypot(ux, uy) or 1.0
                kesisimler.append((qx + ux / n * 2.0, qy + uy / n * 2.0))

    def it(p):
        """Noktanın birleşik HSS alanının (+pay) dışındaki EN YAKIN güvenli yeri. Gerekmezse aynısı;
        bulunamazsa None. Adaylar: her dairenin radyal izdüşümü + daire kesişim köşeleri; sınırın
        dışında kalan aday kullanılmaz (bölgenin sınıra dayalı tarafından dolaşılmaz)."""
        if gecerli(p):
            return p
        if cokgen is not None and not any(math.hypot(p[0] - c[0], p[1] - c[1]) < r for c, r in daireler):
            q = _iceri_al(p, cokgen, merkez, 30.0)
            return q if q is not None and gecerli(q) else None
        adaylar = []
        for c, r in daireler:
            d = math.hypot(p[0] - c[0], p[1] - c[1])
            if d < 1e-6 or d > r * 3:
                continue
            adaylar.append((c[0] + (p[0] - c[0]) / d * (r + 1.0), c[1] + (p[1] - c[1]) / d * (r + 1.0)))
        adaylar += kesisimler
        adaylar = [q for q in adaylar if gecerli(q)]
        if not adaylar:
            return None
        return min(adaylar, key=lambda q: math.hypot(q[0] - p[0], q[1] - p[1]))

    orjinal_xy = {i: yerel_xy(ogeler[i]["enlem"], ogeler[i]["boylam"], ref) for i in nav}
    ornekler = []
    for k, i in enumerate(nav):
        a = orjinal_xy[i]
        pa = it(a)
        if pa is not None:
            ornekler.append((pa[0], pa[1], i, math.hypot(pa[0] - a[0], pa[1] - a[1]) > 1.0))
        if k + 1 < len(nav):
            b = orjinal_xy[nav[k + 1]]
            n = int(math.hypot(b[0] - a[0], b[1] - a[1]) // ornek_m)
            for j in range(1, n + 1):
                t = j / (n + 1)
                q = it((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
                if q is not None:
                    ornekler.append((q[0], q[1], None, True))
    if len(ornekler) < 2:
        rapor["cozulemedi"] = True
        return [dict(o) for o in ogeler], rapor

    def dp(pts):
        if len(pts) <= 2:
            return pts
        a, b = pts[0], pts[-1]
        en, idx = -1.0, 0
        for k in range(1, len(pts) - 1):
            d = _segment_daire_uzakligi(a[:2], b[:2], pts[k][:2])[0]
            if pts[k][2] is not None and not pts[k][3]:
                d = max(d, sadelestirme_m + 1)
            if d > en:
                en, idx = d, k
        if en <= sadelestirme_m:
            return [a, b]
        return dp(pts[:idx + 1])[:-1] + dp(pts[idx:])
    yol = dp(ornekler)

    def parca_ok(a, b):
        if any(_segment_daire_uzakligi(a, b, c)[0] < r - 0.5 for c, r in daireler):
            return False
        return cokgen is None or parca_cokgende_mi(a, b, cokgen)
    if not all(parca_ok(p[:2], q[:2]) for p, q in zip(yol, yol[1:])):
        yol = ornekler
    onarilan = [yol[0]]
    for p, q in zip(yol, yol[1:]):
        if not parca_ok(onarilan[-1][:2], q[:2]):
            ara = _gorunurluk_yolu(onarilan[-1][:2], q[:2], daireler, cokgen, pay_m)
            if ara is None:
                rapor["cozulemedi"] = True
                return [dict(o) for o in ogeler], rapor
            onarilan.extend((x, y, None, True) for x, y in ara)
        onarilan.append(q)
    yol = dp(onarilan) if all(parca_ok(p[:2], q[:2]) for p, q in zip(dp(onarilan), dp(onarilan)[1:])) else onarilan

    kullanilan = {p[2] for p in yol if p[2] is not None}
    eklenecek: dict = {}
    bekleyen = []
    for x, y, i, tasindi in yol:
        if i is None:
            bekleyen.append((x, y))
        else:
            eklenecek[i] = (bekleyen, (x, y), tasindi)
            bekleyen = []
    son_kacislar = bekleyen
    sonuc, eski_yeni = [], {}
    son_nav = max(kullanilan) if kullanilan else None
    for i, o in enumerate(ogeler):
        if i in nav and i not in kullanilan:
            rapor["uyarilar"].append(f"{i}. nokta HSS içindeydi; yerine bölgenin kenarını izleyen noktalar kondu")
            continue
        if i in eklenecek:
            onceki, (x, y), tasindi = eklenecek[i]
            for kx, ky in onceki:
                e, b = enlem_boylam(kx, ky, ref)
                sonuc.append({"komut": WAYPOINT, "frame": FRAME_GORECELI_IRTIFA, "enlem": e, "boylam": b,
                              "irtifa": o["irtifa"], "p1": 0, "p2": 0, "p3": 0, "p4": 0, "kacis": True})
                rapor["eklenen"] += 1
            o = dict(o)
            if tasindi:
                o["enlem"], o["boylam"] = enlem_boylam(x, y, ref)
                o["tasindi"] = True
                rapor["tasinan"] += 1
            eski_yeni[i] = len(sonuc)
            sonuc.append(o)
            if i == son_nav:
                for kx, ky in son_kacislar:
                    e, b = enlem_boylam(kx, ky, ref)
                    sonuc.append({"komut": WAYPOINT, "frame": FRAME_GORECELI_IRTIFA, "enlem": e, "boylam": b,
                                  "irtifa": o["irtifa"], "p1": 0, "p2": 0, "p3": 0, "p4": 0, "kacis": True})
                    rapor["eklenen"] += 1
            continue
        eski_yeni[i] = len(sonuc)
        sonuc.append(dict(o))
    ilk_nav = min((eski_yeni[i] for i in kullanilan if i in eski_yeni), default=1)
    for o in sonuc:
        if o["komut"] == DO_JUMP:
            o["p1"] = eski_yeni.get(int(o.get("p1", 0)), ilk_nav)
    for j, o in enumerate(sonuc):
        o["seq"] = j
    if rota_ihlal_ediyor_mu(sonuc, bolgeler) or (cokgen and rota_sinir_disinda_mi(sonuc, sinir)):
        rapor["cozulemedi"] = True
    return sonuc, rapor


def _kacis_graf(ogeler, bolgeler, pay_m, sinir):
    """Yedek yöntem (Sürüm 2.2): GÖRÜNÜRLÜK GRAFI ile en kısa güvenli yol.

    Teğet-yay yöntemi tek tek bölgelerin etrafından dolanır; bölgeler sınıra dayanınca
    (köşeyi kapatınca) iki taraf da sınır dışına çıkabilir. Burada:
      * Düğümler: her bölgenin çevresinde 30°'de bir nokta + sınırın içe çekilmiş köşeleri
      * Kenar: iki düğüm arasındaki düz çizgi sınırın içinde ve hiçbir bölgeyi kesmiyorsa
      * Engellenen her rota parçası için Dijkstra ile en kısa yol bulunur.
      * Ulaşılamayan (bölge ile sınır arasında sıkışmış) rota noktası ATLANIR ve raporlanır.
    """
    rapor = {"eklenen": 0, "dolasilan": 0, "tasinan": 0, "uyarilar": [], "cozulemedi": False}
    nav = [i for i, o in enumerate(ogeler) if i >= 1 and o["komut"] in NAV_KOMUTLARI
           and not (o["enlem"] == 0 and o["boylam"] == 0)]
    if len(nav) < 2:
        rapor["cozulemedi"] = True
        return [dict(o) for o in ogeler], rapor
    ref = (ogeler[nav[0]]["enlem"], ogeler[nav[0]]["boylam"])
    daireler = [(yerel_xy(b["enlem"], b["boylam"], ref), b["yaricap"] + pay_m) for b in bolgeler]
    cokgen = [yerel_xy(e, b, ref) for e, b in sinir] if sinir and len(sinir) >= 3 else None
    merkez = ((sum(x for x, _ in cokgen) / len(cokgen), sum(y for _, y in cokgen) / len(cokgen))
              if cokgen else None)
    kenar_m = 10.0

    def nokta_gecerli(p):
        if any(math.hypot(p[0] - c[0], p[1] - c[1]) < r for c, r in daireler):
            return False
        return cokgen is None or (nokta_cokgende_mi(p, cokgen) and kenara_uzaklik(p, cokgen) >= kenar_m)

    def parca_gecerli(a, b):
        if any(_segment_daire_uzakligi(a, b, c)[0] < r - 1e-6 for c, r in daireler):
            return False
        return cokgen is None or parca_cokgende_mi(a, b, cokgen)

    dugumler = []
    for c, r in daireler:
        r_kose = r / math.cos(math.radians(7.5)) + 2
        for k in range(24):
            a = math.radians(15 * k)
            p = (c[0] + r_kose * math.cos(a), c[1] + r_kose * math.sin(a))
            if nokta_gecerli(p):
                dugumler.append(p)
    if cokgen:
        for q in cokgen:
            ux, uy = merkez[0] - q[0], merkez[1] - q[1]
            n = math.hypot(ux, uy) or 1.0
            p = (q[0] + ux / n * max(pay_m, 30), q[1] + uy / n * max(pay_m, 30))
            if nokta_gecerli(p):
                dugumler.append(p)

    def en_kisa_yol(a, b):
        """a'dan b'ye düğümler üzerinden en kısa geçerli yol (ara noktalar) ya da None."""
        noktalar = [a, b] + dugumler
        n = len(noktalar)
        uzak = [float("inf")] * n
        onceki = [-1] * n
        uzak[0] = 0.0
        ziyaret = [False] * n
        for _ in range(n):
            u = min((i for i in range(n) if not ziyaret[i]), key=lambda i: uzak[i], default=None)
            if u is None or uzak[u] == float("inf"):
                break
            if u == 1:
                break
            ziyaret[u] = True
            for v in range(n):
                if ziyaret[v] or v == u:
                    continue
                d = math.hypot(noktalar[u][0] - noktalar[v][0], noktalar[u][1] - noktalar[v][1])
                if uzak[u] + d < uzak[v] and parca_gecerli(noktalar[u], noktalar[v]):
                    uzak[v] = uzak[u] + d
                    onceki[v] = u
        if uzak[1] == float("inf"):
            return None
        yol, u = [], onceki[1]
        while u not in (0, -1):
            yol.append(noktalar[u])
            u = onceki[u]
        return yol[::-1]

    ogeler = [dict(o) for o in ogeler]
    gecerli_nav = []
    for i in nav:
        o = ogeler[i]
        p = yerel_xy(o["enlem"], o["boylam"], ref)
        if cokgen and not (nokta_cokgende_mi(p, cokgen) and kenara_uzaklik(p, cokgen) >= 10):
            p2 = _iceri_al(p, cokgen, merkez, max(pay_m, 30))
            if p2 is not None:
                p = p2
        if not nokta_gecerli(p):
            rapor["cikarilan"] = rapor.get("cikarilan", 0) + 1
            rapor["uyarilar"].append(f"{i}. nokta HSS (+{pay_m:.0f} m pay) içindeydi; çıkarıldı, "
                                     f"rota bölgenin çevresinden dolaşacak")
            continue
        eski = yerel_xy(o["enlem"], o["boylam"], ref)
        if math.hypot(p[0] - eski[0], p[1] - eski[1]) > 1:
            o["enlem"], o["boylam"] = enlem_boylam(p[0], p[1], ref)
            o["tasindi"] = True
            rapor["tasinan"] += 1
            rapor["uyarilar"].append(f"{i}. nokta {math.hypot(p[0] - eski[0], p[1] - eski[1]):.0f} m taşındı "
                                     f"(sınır dışı ya da HSS içindeydi)")
        gecerli_nav.append(i)

    secilen = [gecerli_nav[0]]
    eklenecek = {}
    for i in gecerli_nav[1:]:
        a = yerel_xy(ogeler[secilen[-1]]["enlem"], ogeler[secilen[-1]]["boylam"], ref)
        b = yerel_xy(ogeler[i]["enlem"], ogeler[i]["boylam"], ref)
        if parca_gecerli(a, b):
            secilen.append(i)
            continue
        ara = en_kisa_yol(a, b)
        if ara is None:
            rapor["uyarilar"].append(f"{i}. noktaya sınırın içinden güvenli yol yok (bölge ile sınır arasında "
                                     f"sıkışmış); nokta atlandı")
            continue
        eklenecek[i] = ara
        secilen.append(i)
        rapor["dolasilan"] += 1
    if len(secilen) < 2:
        rapor["cozulemedi"] = True
        return ogeler, rapor

    atlanan = set(nav) - set(secilen)
    sonuc, eski_yeni = [], {}
    for i, o in enumerate(ogeler):
        if i in atlanan:
            continue
        for x, y in eklenecek.get(i, []):
            enlem, boylam = enlem_boylam(x, y, ref)
            sonuc.append({"komut": WAYPOINT, "frame": FRAME_GORECELI_IRTIFA, "enlem": enlem, "boylam": boylam,
                          "irtifa": o["irtifa"], "p1": 0, "p2": 0, "p3": 0, "p4": 0, "kacis": True})
            rapor["eklenen"] += 1
        eski_yeni[i] = len(sonuc)
        sonuc.append(dict(o))
    ilk_nav = min((eski_yeni[i] for i in secilen if i in eski_yeni), default=1)
    for o in sonuc:
        if o["komut"] == DO_JUMP:
            o["p1"] = eski_yeni.get(int(o.get("p1", 0)), ilk_nav)
    for j, o in enumerate(sonuc):
        o["seq"] = j
    if rota_ihlal_ediyor_mu(sonuc, bolgeler) or (cokgen and rota_sinir_disinda_mi(sonuc, sinir)):
        rapor["cozulemedi"] = True
    return sonuc, rapor


def _kacis_ic(ogeler, bolgeler, pay_m, adim_derece, sinir, kumele):
    """Görev rotasındaki HSS ihlallerini, araya kaçış noktaları ekleyerek giderir.

    ogeler  : MavlinkWorker.rota_geldi formatında liste (0 = ev, uçuş 1'den başlar)
    bolgeler: [{"enlem", "boylam", "yaricap"}, ...]
    pay_m   : yarıçapa eklenecek güvenlik payı (metre)
    sinir   : (Sürüm 2.1) yarışma sınırı köşeleri [(enlem, boylam), ...] ya da None

    Döndürür: (yeni_ogeler, rapor)
      yeni_ogeler: araya "kacis": True işaretli WAYPOINT'ler eklenmiş yeni liste;
                   HSS içinden taşınan noktalar "tasindi": True işaretli
      rapor      : {"eklenen", "dolasilan", "tasinan": int, "uyarilar": [str, ...],
                    "cozulemedi": bool}  -> True ise rota hâlâ bir HSS'ye giriyor
    """
    rapor = {"eklenen": 0, "dolasilan": 0, "tasinan": 0, "uyarilar": [], "cozulemedi": False}
    orijinal_bolgeler = bolgeler
    if not ogeler or (not bolgeler and not sinir):
        return [dict(o) for o in ogeler], rapor
    ogeler = [dict(o) for o in ogeler]

    def konumlu(o):
        return o["komut"] in NAV_KOMUTLARI and not (o["enlem"] == 0 and o["boylam"] == 0)

    nav_indeksler = [i for i, o in enumerate(ogeler) if i >= 1 and konumlu(o)]
    if len(nav_indeksler) < 2:
        return [dict(o) for o in ogeler], rapor

    ilk = ogeler[nav_indeksler[0]]
    ref = (ilk["enlem"], ilk["boylam"])
    daireler = []
    for b in bolgeler:
        daireler.append((yerel_xy(b["enlem"], b["boylam"], ref), b["yaricap"] + pay_m))
    once = len(daireler)
    if kumele:
        daireler = _kumele(daireler)
    if len(daireler) < once:
        rapor["uyarilar"].append(f"İç içe geçen {once - len(daireler) + 1} bölge tek engel gibi dolanılacak")
    cokgen = [yerel_xy(e, b, ref) for e, b in sinir] if sinir and len(sinir) >= 3 else None

    def daire_icinde(p):
        return any(math.hypot(p[0] - c[0], p[1] - c[1]) <= r for c, r in daireler)

    def sinirda(p):
        return cokgen is None or nokta_cokgende_mi(p, cokgen)

    def zincir_gecerli(noktalar):
        """Kaçış yayı yarışma sınırının içinde kalıyor mu?"""
        if cokgen is None:
            return True
        return all(parca_cokgende_mi(a, b, cokgen) for a, b in zip(noktalar, noktalar[1:]))

    if cokgen is not None:
        merkez = (sum(x for x, _ in cokgen) / len(cokgen), sum(y for _, y in cokgen) / len(cokgen))
        for i in nav_indeksler:
            o = ogeler[i]
            p = yerel_xy(o["enlem"], o["boylam"], ref)
            if sinirda(p) and kenara_uzaklik(p, cokgen) >= min(pay_m, 30.0):
                continue
            yeni_p = _iceri_al(p, cokgen, merkez, pay_m)
            if yeni_p is None:
                rapor["uyarilar"].append(f"{i}. nokta yarışma sınırının dışında ve içeri alınamadı")
                continue
            o["enlem"], o["boylam"] = enlem_boylam(yeni_p[0], yeni_p[1], ref)
            o["tasindi"] = True
            rapor["tasinan"] += 1
            rapor["uyarilar"].append(f"{i}. nokta yarışma sınırının dışındaydı; "
                                     f"{math.hypot(yeni_p[0] - p[0], yeni_p[1] - p[1]):.0f} m içeri alındı")

    atlanan: set = set()
    for sira, i in enumerate(nav_indeksler):
        o = ogeler[i]
        p = yerel_xy(o["enlem"], o["boylam"], ref)
        komsular = [yerel_xy(ogeler[j]["enlem"], ogeler[j]["boylam"], ref)
                    for j in nav_indeksler[max(0, sira - 1):sira + 2] if j != i]
        orta = (sum(k[0] for k in komsular) / len(komsular), sum(k[1] for k in komsular) / len(komsular)) \
            if komsular else (p[0] + 1, p[1])
        for _ in range(3):
            icinde = [(c, r) for c, r in daireler if math.hypot(p[0] - c[0], p[1] - c[1]) <= r]
            if not icinde:
                break
            c, r = icinde[0]
            if math.hypot(p[0] - c[0], p[1] - c[1]) > 1.0:
                yon = math.atan2(p[1] - c[1], p[0] - c[0])
            else:
                yon = math.atan2(orta[1] - c[1], orta[0] - c[0])
            yeni_p = None
            for sapma in sorted(range(-180, 181, 5), key=abs):
                a = yon + math.radians(sapma)
                aday = (c[0] + r * 1.02 * math.cos(a), c[1] + r * 1.02 * math.sin(a))
                if not daire_icinde(aday) and sinirda(aday):
                    yeni_p = aday
                    break
            if yeni_p is None:
                break
            p = yeni_p
        eski = yerel_xy(o["enlem"], o["boylam"], ref)
        if daire_icinde(p):
            rapor["uyarilar"].append(f"{i}. nokta HSS içinde ve dışarıda güvenli yer bulunamadı")
            continue
        if p != eski:
            mesafe = math.hypot(p[0] - eski[0], p[1] - eski[1])
            if mesafe > TASIMA_SINIRI_M and len(nav_indeksler) - len(atlanan) > 3:
                atlanan.add(i)
                rapor["cikarilan"] = rapor.get("cikarilan", 0) + 1
                rapor["uyarilar"].append(f"{i}. nokta HSS bölgesinin derinindeydi ({mesafe:.0f} m taşımak "
                                         f"gerekiyordu); nokta çıkarıldı, rota bölgenin etrafından dolaşacak")
                continue
            o["enlem"], o["boylam"] = enlem_boylam(p[0], p[1], ref)
            o["tasindi"] = True
            rapor["tasinan"] += 1
            rapor["uyarilar"].append(
                f"{i}. nokta bir HSS bölgesinin (+{pay_m:.0f} m pay) içindeydi; "
                f"{mesafe:.0f} m taşınarak bölge dışına alındı")
    nav_indeksler = [i for i in nav_indeksler if i not in atlanan]

    yol = [(*yerel_xy(ogeler[i]["enlem"], ogeler[i]["boylam"], ref), i) for i in nav_indeksler]
    adim_rad = math.radians(adim_derece)
    dolasilan = set()

    for _tur in range(4):
        degisti = False
        yeni = [yol[0]]
        for a, b in zip(yol, yol[1:]):
            kesenler = []
            for k, (c, r) in enumerate(daireler):
                uzaklik, t = _segment_daire_uzakligi(a, b, c)
                if uzaklik < r - 1e-6:
                    kesenler.append((t, k))
            if kesenler:
                _, k = min(kesenler)
                c, r = daireler[k]
                ara = _teget_yay_noktalari(a, b, c, r, adim_rad, zincir_gecerli if cokgen else None)
                if ara is None:
                    ara = _teget_yay_noktalari(a, b, c, r, adim_rad)
                    mesaj = ("Bir HSS sınıra çok yakın: iki taraftan dolanmak da yarışma sınırının "
                             "dışına çıkarıyor")
                    if mesaj not in rapor["uyarilar"]:
                        rapor["uyarilar"].append(mesaj)
                if ara:
                    yeni.extend((x, y, None) for x, y in ara)
                    dolasilan.add(k)
                    degisti = True
            yeni.append(b)
        yol = yeni
        if not degisti:
            break

    once_eklenecek = {}
    bekleyen = []
    for x, y, i in yol:
        if i is None:
            bekleyen.append((x, y))
        else:
            if bekleyen:
                once_eklenecek[i] = bekleyen
            bekleyen = []

    sonuc = []
    eski_yeni = {}
    for i, o in enumerate(ogeler):
        if i in atlanan:
            continue
        if i in once_eklenecek:
            onceki_nav = max((j for j in nav_indeksler if j < i), default=i)
            irtifa = max(ogeler[onceki_nav]["irtifa"], o["irtifa"])
            for x, y in once_eklenecek[i]:
                enlem, boylam = enlem_boylam(x, y, ref)
                sonuc.append({"komut": WAYPOINT, "frame": FRAME_GORECELI_IRTIFA,
                              "enlem": enlem, "boylam": boylam, "irtifa": irtifa,
                              "p1": 0, "p2": 0, "p3": 0, "p4": 0, "kacis": True})
                rapor["eklenen"] += 1
        eski_yeni[i] = len(sonuc)
        sonuc.append(dict(o))

    for o in sonuc:
        if o["komut"] == DO_JUMP and int(o.get("p1", 0)) in eski_yeni:
            o["p1"] = eski_yeni[int(o["p1"])]
    for j, o in enumerate(sonuc):
        o["seq"] = j
    rapor["dolasilan"] = len(dolasilan)

    if rota_ihlal_ediyor_mu(sonuc, orijinal_bolgeler):
        rapor["cozulemedi"] = True
        rapor["uyarilar"].append("SON KONTROL BAŞARISIZ: hesaplanan rota hâlâ bir HSS'ye giriyor")
    if sinir and len(sinir) >= 3 and rota_sinir_disinda_mi(sonuc, sinir):
        rapor["cozulemedi"] = True
        rapor["uyarilar"].append("SON KONTROL BAŞARISIZ: hesaplanan rota yarışma sınırının dışına çıkıyor")
    return sonuc, rapor


def _iceri_al(p, cokgen, merkez, pay):
    """Sınır dışındaki (ya da kenara çok yakın) noktayı en yakın kenarın `pay` metre içine taşı."""
    en_iyi = None
    for i in range(len(cokgen)):
        a, b = cokgen[i], cokgen[(i + 1) % len(cokgen)]
        d, t = _segment_daire_uzakligi(a, b, p)
        if en_iyi is None or d < en_iyi[0]:
            en_iyi = (d, (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
    q = en_iyi[1]
    for oran in (1.0, 0.6, 0.3):
        ux, uy = merkez[0] - q[0], merkez[1] - q[1]
        n = math.hypot(ux, uy) or 1.0
        aday = (q[0] + ux / n * pay * oran, q[1] + uy / n * pay * oran)
        if nokta_cokgende_mi(aday, cokgen):
            return aday
    return None


def _nav_noktalari(ogeler):
    return [o for i, o in enumerate(ogeler)
            if i >= 1 and o["komut"] in NAV_KOMUTLARI and not (o["enlem"] == 0 and o["boylam"] == 0)]


def rota_ihlal_ediyor_mu(ogeler, bolgeler, pay_m=0.0):
    """Rotanın herhangi bir noktası ya da parçası bir HSS bölgesine giriyor mu?
    (Sürüm 2.1: doğrudan geometri ile; önceden kaçış hesabını çalıştırıyordu.)"""
    noktalar = _nav_noktalari(ogeler)
    if not noktalar or not bolgeler:
        return False
    ref = (noktalar[0]["enlem"], noktalar[0]["boylam"])
    yol = [yerel_xy(o["enlem"], o["boylam"], ref) for o in noktalar]
    for b in bolgeler:
        c, r = yerel_xy(b["enlem"], b["boylam"], ref), b["yaricap"] + pay_m
        if any(math.hypot(p[0] - c[0], p[1] - c[1]) < r for p in yol):
            return True
        if any(_segment_daire_uzakligi(a, q, c)[0] < r for a, q in zip(yol, yol[1:])):
            return True
    return False


def rota_sinir_disinda_mi(ogeler, sinir):
    """Rotanın bir noktası ya da parçası yarışma sınırının dışına çıkıyor mu?"""
    noktalar = _nav_noktalari(ogeler)
    if not noktalar or not sinir or len(sinir) < 3:
        return False
    ref = sinir[0]
    cokgen = [yerel_xy(e, b, ref) for e, b in sinir]
    yol = [yerel_xy(o["enlem"], o["boylam"], ref) for o in noktalar]
    if len(yol) == 1:
        return not nokta_cokgende_mi(yol[0], cokgen)
    return not all(parca_cokgende_mi(a, q, cokgen) for a, q in zip(yol, yol[1:]))


DO_JUMP = 177


def _oval_noktalari(cx, cy, aci, yari_uzunluk, yaricap, adim=30):
    """Yerel düzlemde ovalin köşe noktaları (saat yönünün tersine)."""
    ca, sa = math.cos(aci), math.sin(aci)

    def dondur(x, y):
        return cx + x * ca - y * sa, cy + x * sa + y * ca
    noktalar = []
    for derece in range(-90, 91, adim):
        t = math.radians(derece)
        noktalar.append(dondur(yari_uzunluk + yaricap * math.cos(t), yaricap * math.sin(t)))
    for derece in range(90, 271, adim):
        t = math.radians(derece)
        noktalar.append(dondur(-yari_uzunluk + yaricap * math.cos(t), yaricap * math.sin(t)))
    return noktalar


def devriye_rotasi(sinir, irtifa=100.0, pay_m=80.0, ev=None, min_yaricap=90.0, max_yaricap=180.0,
                   hss=None, hss_payi_m=40.0):
    """Sınırın içine oturan, HSS'lere değmeyen oval devriye rotası.

    sinir: [(enlem, boylam), ...] (en az 3 köşe). Sınır yoksa ev etrafında 900x500 m oval.
    hss  : [{"enlem","boylam","yaricap"}, ...] — oval bunlara `hss_payi_m`'den fazla yaklaşmaz.
           Hiç sığmazsa HSS'siz en iyi oval döner ve bilgi["hss_ihlal"] = True olur
           (o zaman kaçış rotası algoritması devreye girmeli).
    Döndürür: (ogeler, bilgi) — ogeler rota_yukle formatında (0 = ev), sonunda DO_JUMP;
              bilgi = {"uzunluk_m", "yaricap_m", "nokta", "hss_ihlal"} ya da {"hata": str}
    """
    hss = hss or []
    if sinir and len(sinir) >= 3:
        ref = (sum(e for e, _ in sinir) / len(sinir), sum(b for _, b in sinir) / len(sinir))
        cok = [yerel_xy(e, b, ref) for e, b in sinir]
        engeller = [(yerel_xy(h["enlem"], h["boylam"], ref), h["yaricap"] + hss_payi_m) for h in hss]
        mx = sum(x for x, _ in cok) / len(cok)
        my = sum(y for _, y in cok) / len(cok)
        sxx = sum((x - mx) ** 2 for x, _ in cok)
        syy = sum((y - my) ** 2 for _, y in cok)
        sxy = sum((x - mx) * (y - my) for x, y in cok)
        ana_eksen = 0.5 * math.atan2(2 * sxy, sxx - syy)
        cap = max(math.hypot(x - mx, y - my) for x, y in cok)

        def sinira_sigar(cx, cy, aci, L, R, pay):
            return all(nokta_cokgende_mi(p, cok) and kenara_uzaklik(p, cok) >= pay
                       for p in _oval_noktalari(cx, cy, aci, L, R, adim=15))

        def hss_temiz(cx, cy, aci, L, R):
            if not engeller:
                return True
            yol = _oval_noktalari(cx, cy, aci, L, R, adim=15)
            return all(_segment_daire_uzakligi(a, b, c)[0] >= r
                       for a, b in zip(yol, yol[1:] + yol[:1]) for c, r in engeller)

        def en_uzun_L(cx, cy, aci, R, pay):
            """Sınıra sığan en uzun düz bacak (ikili arama: uzadıkça sığmaz hale gelir)."""
            if not sinira_sigar(cx, cy, aci, 0, R, pay):
                return None
            alt, ust = 0.0, cap
            while ust - alt > 10:
                orta = (alt + ust) / 2
                if sinira_sigar(cx, cy, aci, orta, R, pay):
                    alt = orta
                else:
                    ust = orta
            return alt

        def ara(pay, hss_dikkate):
            en_iyi = None
            for derece in (0, 30, -30, 60, -60, 90):
                aci = ana_eksen + math.radians(derece)
                for dx in range(-200, 201, 50):
                    for dy in range(-200, 201, 50):
                        cx, cy = mx + dx, my + dy
                        R = max_yaricap
                        while R >= min_yaricap:
                            L = en_uzun_L(cx, cy, aci, R, pay)
                            if L is not None:
                                while hss_dikkate and L >= 0 and not hss_temiz(cx, cy, aci, L, R):
                                    L -= 40
                                if L >= 0:
                                    puan = 4 * L + 2 * math.pi * R - (0 if derece == 0 else 50)
                                    if en_iyi is None or puan > en_iyi[0]:
                                        en_iyi = (puan, cx, cy, aci, L, R)
                            R -= 30
            return en_iyi

        en_iyi, hss_ihlal = None, False
        for pay in (pay_m, pay_m * 0.75, pay_m * 0.5):
            en_iyi = ara(pay, True)
            if en_iyi is not None:
                break
        if en_iyi is None and engeller:
            for pay in (pay_m, pay_m * 0.75, pay_m * 0.5):
                en_iyi = ara(pay, False)
                if en_iyi is not None:
                    hss_ihlal = True
                    break
        if en_iyi is None:
            return [], {"hata": f"Sınır çok dar: en az {min_yaricap:.0f} m dönüş yarıçaplı oval sığmıyor"}
        _, cx, cy, eksen, L, R = en_iyi
    else:
        if ev is None:
            return [], {"hata": "Sınır da ev konumu da yok"}
        ref, cx, cy, eksen, L, R, hss_ihlal = ev, 0.0, 0.0, 0.0, 200.0, 150.0, False

    noktalar = _oval_noktalari(cx, cy, eksen, L, R)
    ev_nokta = ev if ev else enlem_boylam(cx, cy, ref)
    ogeler = [{"komut": 16, "frame": 0, "enlem": ev_nokta[0], "boylam": ev_nokta[1], "irtifa": 0}]
    for x, y in noktalar + noktalar[:1]:
        e, b = enlem_boylam(x, y, ref)
        ogeler.append({"komut": 16, "frame": 3, "enlem": e, "boylam": b, "irtifa": irtifa})
    ogeler.append({"komut": DO_JUMP, "frame": 3, "enlem": 0.0, "boylam": 0.0, "irtifa": 0, "p1": 1, "p2": -1})
    return ogeler, {"uzunluk_m": 4 * L + 2 * math.pi * R, "yaricap_m": R, "nokta": len(noktalar),
                    "hss_ihlal": hss_ihlal}
