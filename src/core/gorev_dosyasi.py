import math

from core.telemetri import mesafe_m

NAV_WAYPOINT = 16
NAV_LOITER_UNLIM = 17
NAV_LOITER_TURNS = 18
NAV_LOITER_TIME = 19
NAV_RETURN_TO_LAUNCH = 20
NAV_LAND = 21
NAV_TAKEOFF = 22
NAV_LOITER_TO_ALT = 31
DO_CHANGE_SPEED = 178
DO_JUMP = 177
DO_LAND_START = 189

FRAME_GLOBAL = 0
FRAME_GLOBAL_RELATIVE_ALT = 3

KOMUT_ADLARI = {
    NAV_WAYPOINT: "Nokta", NAV_TAKEOFF: "Kalkış", NAV_LAND: "İniş (temas)",
    NAV_LOITER_TO_ALT: "Alçalma dairesi", DO_LAND_START: "İniş başlangıcı",
    NAV_LOITER_UNLIM: "Daire (süresiz)", NAV_LOITER_TURNS: "Daire (tur)",
    NAV_LOITER_TIME: "Daire (süre)", NAV_RETURN_TO_LAUNCH: "Eve dön",
    DO_JUMP: "Atla", DO_CHANGE_SPEED: "Hız değiştir",
}
IRTIFASIZ = {DO_LAND_START, DO_JUMP, DO_CHANGE_SPEED, NAV_RETURN_TO_LAUNCH}


def komut_adi(komut) -> str:
    return KOMUT_ADLARI.get(int(komut), f"Komut {int(komut)}")


def konumlu_mu(o: dict) -> bool:
    return not (o.get("enlem", 0) == 0 and o.get("boylam", 0) == 0)


def oge(komut, enlem=0.0, boylam=0.0, irtifa=0.0, p1=0.0, p2=0.0, p3=0.0, p4=0.0,
        frame=FRAME_GLOBAL_RELATIVE_ALT) -> dict:
    return {"komut": int(komut), "frame": int(frame), "enlem": float(enlem), "boylam": float(boylam),
            "irtifa": float(irtifa), "p1": float(p1), "p2": float(p2), "p3": float(p3), "p4": float(p4)}


def nokta_kaydir(enlem: float, boylam: float, yon_derece: float, mesafe: float) -> tuple:
    """Bir noktadan verilen yöne (0 = kuzey, 90 = doğu) 'mesafe' metre git.
    Birkaç km için düz dünya yaklaşımı yeterli (hata santimetre seviyesinde)."""
    a = math.radians(yon_derece)
    d_enlem = mesafe * math.cos(a) / 111_320.0
    d_boylam = mesafe * math.sin(a) / (111_320.0 * math.cos(math.radians(enlem)))
    return enlem + d_enlem, boylam + d_boylam


def yon_ve_mesafe(e1: float, b1: float, e2: float, b2: float) -> tuple:
    """(e1, b1)'den (e2, b2)'ye pusula yönü (0 = kuzey, 90 = doğu) ve mesafe (metre).
    nokta_kaydir'ın tersi; aynı düz dünya yaklaşımı (birkaç km'de hata santimetre seviyesinde)."""
    dy = (e2 - e1) * 111_320.0
    dx = (b2 - b1) * 111_320.0 * math.cos(math.radians(e1))
    return math.degrees(math.atan2(dx, dy)) % 360.0, math.hypot(dx, dy)


INIS_MESAFE_EN_AZ, INIS_MESAFE_EN_COK = 150.0, 3000.0


def kalkis_ogesi(enlem: float, boylam: float, irtifa: float, dikilme: float = 15.0) -> dict:
    """NAV_TAKEOFF. ArduPlane konumu kullanmaz (bulunduğu yönde kalkar); p1 = en az burun açısı.
    Konum haritada görünsün diye ev olarak yazılır."""
    return oge(NAV_TAKEOFF, enlem, boylam, irtifa, p1=dikilme)


def inis_dizisi(enlem: float, boylam: float, yon: float, mesafe: float = 500.0,
                irtifa: float = 40.0, yaricap: float = 80.0) -> list:
    """Sabit kanat iniş dizisi. (enlem, boylam) = temas noktası, yon = iniş yönü (uçağın burnu).
      1) DO_LAND_START    : iniş başlangıcı. "İnişe Geç" komutu buraya atlar; iniş yarıda
                            kalırsa uçak buraya dönüp yeniden dener.
      2) NAV_LOITER_TO_ALT: temas noktasının 'mesafe' kadar GERİSİNDE daire çizerek
                            yaklaşma irtifasına alçal
      3) NAV_LAND         : temas noktası"""
    d_enlem, d_boylam = nokta_kaydir(enlem, boylam, (yon + 180.0) % 360.0, mesafe)
    return [
        oge(DO_LAND_START, d_enlem, d_boylam, 0),
        oge(NAV_LOITER_TO_ALT, d_enlem, d_boylam, irtifa, p2=-abs(yaricap), p4=1),
        oge(NAV_LAND, enlem, boylam, 0),
    ]


def inis_baslangici(ogeler: list) -> int:
    """Listede iniş dizisi varsa DO_LAND_START'ın sırası, yoksa -1."""
    for i, o in enumerate(ogeler):
        if int(o.get("komut", 0)) == DO_LAND_START:
            return i
    return -1


def ornek_rota(enlem: float, boylam: float, yon: float = 88.0, irtifa: float = 100.0, taraf: int = 1,
               inis_mesafe: float = 500.0, inis_irtifa: float = 40.0, inis_yaricap: float = 80.0,
               kalkis_irtifa: float | None = None) -> list:
    """Tek tuşla deneme rotası (ev HARİÇ): pistin çevresinde dikdörtgen bir tur, havaalanı
    trafik düzeni gibi. (enlem, boylam) = ev (pist), yon = pist / iniş yönü.
        kalkış → pist yönünde 800 m ileri → yana 600 m → pist boyunca 1700 m geri →
        pist hizasına dön → iniş dizisi (pistin gerisinde daire, sonra pist yönünde iniş)
    taraf: +1 tur pistin solunda (yon - 90°), -1 sağında. Dönüşler geniş: sabit kanat rahat döner."""
    yan = (yon - 90.0 * taraf) % 360.0
    geri = (yon + 180.0) % 360.0

    def nokta(ileri_m: float, yana_m: float) -> dict:
        e, b = nokta_kaydir(enlem, boylam, yon if ileri_m >= 0 else geri, abs(ileri_m))
        e, b = nokta_kaydir(e, b, yan, yana_m)
        return oge(NAV_WAYPOINT, e, b, irtifa)

    from core.ucus_zarfi import koseleri_yumusat
    inis = inis_dizisi(enlem, boylam, yon, inis_mesafe, inis_irtifa, inis_yaricap)
    koseler = [(o["enlem"], o["boylam"]) for o in
               (nokta(800, 0), nokta(800, 600), nokta(-900, 600), nokta(-900, 0))]
    # 90° köşeler pah kırılır: her dönüş iki yumuşak 45° dönüşe bölünür (gerçek trafik düzeni)
    yumusak = koseleri_yumusat([(enlem, boylam)] + koseler + [(inis[1]["enlem"], inis[1]["boylam"])], 180.0)[1:-1]
    kalkis_irtifasi = min(irtifa, float(kalkis_irtifa)) if kalkis_irtifa else irtifa
    return ([kalkis_ogesi(enlem, boylam, kalkis_irtifasi)]
            + [oge(NAV_WAYPOINT, e, b, irtifa) for e, b in yumusak]
            + inis)


def rota_uzunlugu_m(ogeler: list, baslangic: tuple | None = None) -> float:
    """Konumlu öğeler arasındaki toplam mesafe (metre). baslangic: (enlem, boylam), ör. ev."""
    noktalar = [(o["enlem"], o["boylam"]) for o in ogeler
                if konumlu_mu(o) and int(o["komut"]) != DO_LAND_START]
    if baslangic is not None:
        noktalar.insert(0, baslangic)
    return sum(mesafe_m(*noktalar[i - 1], *noktalar[i]) for i in range(1, len(noktalar)))


def wpl_yaz(ogeler: list, ev: tuple | None = None) -> str:
    """ev: (enlem, boylam, irtifa) ya da None. ogeler: ev HARİÇ."""
    e, b, i = ev if ev else (0.0, 0.0, 0.0)
    satirlar = ["QGC WPL 110", f"0\t1\t{FRAME_GLOBAL}\t{NAV_WAYPOINT}\t0\t0\t0\t0\t{e:.8f}\t{b:.8f}\t{i:.2f}\t1"]
    for n, o in enumerate(ogeler, start=1):
        p = [f"{float(o.get(k, 0)):.8g}" for k in ("p1", "p2", "p3", "p4")]
        satirlar.append("\t".join([str(n), "0", str(int(o.get("frame", FRAME_GLOBAL_RELATIVE_ALT))),
                                   str(int(o["komut"])), *p,
                                   f"{o['enlem']:.8f}", f"{o['boylam']:.8f}", f"{o['irtifa']:.2f}", "1"]))
    return "\n".join(satirlar) + "\n"


def wpl_oku(metin: str) -> tuple:
    """'QGC WPL 110' metnini okur → (ev, ogeler). ev = (enlem, boylam, irtifa) ya da None.
    Biçim bozuksa ValueError."""
    satirlar = [s.strip() for s in metin.splitlines() if s.strip()]
    if not satirlar or not satirlar[0].upper().startswith("QGC WPL"):
        raise ValueError("Bu bir 'QGC WPL 110' görev dosyası değil "
                         "(Mission Planner: 'Save WP File', QGC: .waypoints)")
    ev, ogeler = None, []
    for s in satirlar[1:]:
        p = s.split()
        if len(p) < 12:
            raise ValueError(f"Bozuk satır: {s[:50]}")
        try:
            sira, frame, komut = int(p[0]), int(p[2]), int(p[3])
            p1, p2, p3, p4, x, y, z = (float(t) for t in p[4:11])
        except ValueError:
            raise ValueError(f"Bozuk satır: {s[:50]}") from None
        if sira == 0:
            ev = (x, y, z)
            continue
        ogeler.append(oge(komut, x, y, z, p1, p2, p3, p4, frame))
    return ev, ogeler
