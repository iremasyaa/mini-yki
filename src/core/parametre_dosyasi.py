import os
import re
from datetime import datetime

_AD = re.compile(r"^[A-Z0-9_]{1,16}$")

ATLANAN_ONEKLER = ("STAT_", "SYSID_SW_", "SERIAL")
ATLANAN_ADLAR = ("FORMAT_VERSION", "SYSID_THISMAV")


def atlanir_mi(ad: str) -> bool:
    return ad.startswith(ATLANAN_ONEKLER) or ad in ATLANAN_ADLAR or "_DEVID" in ad


def _deger_yazisi(deger: float) -> str:
    if float(deger).is_integer() and abs(deger) < 1e15:
        return str(int(deger))
    return format(float(deger), ".9g")


def yaz(yol: str, degerler: dict, aciklama: str = "") -> int:
    """Parametreleri ada göre sıralı yazar. Önce geçici dosyaya, sonra adını değiştirir (yarım dosya
    kalmasın). Dönüş: yazılan parametre sayısı."""
    klasor = os.path.dirname(yol)
    if klasor:
        os.makedirs(klasor, exist_ok=True)
    gecici = yol + ".yaziliyor"
    with open(gecici, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(f"# ARES Komuta parameter backup {datetime.now():%Y-%m-%d %H:%M:%S}\n")
        if aciklama:
            f.write(f"# {aciklama.encode('ascii', 'replace').decode()}\n")
        f.write(f"# {len(degerler)} parameters\n")
        for ad in sorted(degerler):
            f.write(f"{ad},{_deger_yazisi(degerler[ad])}\n")
    os.replace(gecici, yol)
    return len(degerler)


def oku(yol: str) -> tuple:
    """Dönüş: ({ad: değer}, [okunamayan satırların açıklaması]). Dosya açılamazsa OSError."""
    degerler, sorunlar = {}, []
    with open(yol, encoding="utf-8-sig", errors="replace") as f:
        for no, satir in enumerate(f, 1):
            metin = satir.strip()
            if not metin or metin.startswith("#"):
                continue
            parcalar = [p for p in re.split(r"[,\t ]+", metin) if p]
            ad = deger = None
            if len(parcalar) >= 5 and parcalar[0].isdigit() and parcalar[1].isdigit():
                ad, deger = parcalar[2], parcalar[3]
            elif len(parcalar) >= 2:
                ad, deger = parcalar[0], parcalar[1]
            if ad is None or not _AD.match(ad):
                sorunlar.append(f"{no}. satır anlaşılmadı: {metin[:40]}")
                continue
            try:
                degerler[ad] = float(deger)
            except ValueError:
                sorunlar.append(f"{no}. satır: {ad} değeri sayı değil ({deger})")
    return degerler, sorunlar


def fark_bul(dosyadaki: dict, uctaki: dict) -> tuple:
    """Uçağa yazılacaklar. Dönüş: (yazilacak {ad: değer}, atlanan [ad], uçakta_yok [ad]).
    Uçakta aynı değerde olan yazılmaz. Uçakta olmayan ad (başka bir ArduPilot sürümünden) yazılmaz."""
    yazilacak, atlanan, yok = {}, [], []
    for ad, deger in sorted(dosyadaki.items()):
        if atlanir_mi(ad):
            if ad in uctaki and abs(uctaki[ad] - deger) > max(1e-4, abs(deger) * 1e-6):
                atlanan.append(ad)
            continue
        if ad not in uctaki:
            yok.append(ad)
            continue
        if abs(uctaki[ad] - deger) > max(1e-4, abs(deger) * 1e-6):
            yazilacak[ad] = deger
    return yazilacak, atlanan, yok
