import math

from core.rota_planlayici import yerel_xy


def gorus_konisinde(gozlemci, yon_derece, hedef, yari_aci, menzil_m):
    """hedef, gözlemcinin burnundan ileri bakan koninin içinde mi?

    gozlemci, hedef : (enlem, boylam)
    yon_derece      : gözlemcinin burnunun yönü (0 = kuzey, 90 = doğu)
    yari_aci        : koninin yarı açısı (derece)  — kameranın görüş açısının yarısı
    menzil_m        : bu mesafeden uzaktakiler sayılmaz (hedef çok küçük görünür)

    Döndürür: (içinde_mi, mesafe_m, açı_farkı_derece)
    """
    x, y = yerel_xy(hedef[0], hedef[1], gozlemci)
    mesafe = math.hypot(x, y)
    if mesafe < 1e-6:
        return False, 0.0, 0.0
    hedefin_yonu = math.degrees(math.atan2(x, y)) % 360
    fark = abs((hedefin_yonu - yon_derece + 180) % 360 - 180)
    return (fark <= yari_aci and mesafe <= menzil_m), mesafe, fark
