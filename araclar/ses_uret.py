import math
import os
import struct
import wave

ORNEK = 22050
KLASOR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "ui", "sesler")


def yaz(ad, ornekler):
    os.makedirs(KLASOR, exist_ok=True)
    with wave.open(os.path.join(KLASOR, ad), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(ORNEK)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, s)) * 32000)) for s in ornekler))


def siren(sure=1.6, alt=520, ust=1100, dongu=0.8):
    """Kırmızı alarm: frekansı yükselip alçalan siren (üçgen dalga, biraz sert)."""
    faz = 0.0
    for i in range(int(sure * ORNEK)):
        t = i / ORNEK
        k = (t % dongu) / dongu
        f = alt + (ust - alt) * (2 * k if k < 0.5 else 2 - 2 * k)
        faz += 2 * math.pi * f / ORNEK
        dalga = 2 / math.pi * math.asin(math.sin(faz))
        zarf = min(1.0, t * 20, (sure - t) * 20)
        yield 0.55 * dalga * zarf


def bip(sure=0.5, f=880):
    """Sarı uyarı: iki kısa bip."""
    for i in range(int(sure * ORNEK)):
        t = i / ORNEK
        acik = (t % 0.25) < 0.12
        zarf = min(1.0, (t % 0.25) * 200, (0.12 - (t % 0.25)) * 200) if acik else 0
        yield 0.45 * math.sin(2 * math.pi * f * t) * zarf


if __name__ == "__main__":
    yaz("kirmizi_alarm.wav", siren())
    yaz("uyari.wav", bip())
    print("Sesler üretildi ->", KLASOR)
