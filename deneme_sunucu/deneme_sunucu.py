import math
import random
import time
from datetime import datetime

from flask import Flask, jsonify, request, session

app = Flask(__name__)
app.secret_key = "sadece-test-icin"

KULLANICILAR = {"ares": ("ares123", 1)}
merkez = None
son_telemetri = {}


def sunucu_saati():
    s = datetime.now()
    return {"gun": s.day, "saat": s.hour, "dakika": s.minute, "saniye": s.second,
            "milisaniye": s.microsecond // 1000}


SAAT_ALANLARI = ("saat", "dakika", "saniye", "milisaniye")
TELEMETRI_ALANLARI = ("takim_numarasi", "iha_enlem", "iha_boylam", "iha_irtifa", "iha_dikilme", "iha_yonelme",
                      "iha_yatis", "iha_hiz", "iha_batarya", "iha_otonom", "iha_kilitlenme", "hedef_merkez_X",
                      "hedef_merkez_Y", "hedef_genislik", "hedef_yukseklik", "gps_saati")
_son_telemetri_zamani: dict = {}


def _saat_mi(deger) -> bool:
    return isinstance(deger, dict) and all(isinstance(deger.get(a), int) for a in SAAT_ALANLARI)


def _format_yanlis():
    return "", 204


def _telemetri_aralik_hatasi(v: dict):
    """Doküman 7.1: aralık dışı tek değer bütün paketi hatalı yapar."""
    if not -90 <= v["iha_dikilme"] <= 90:
        return "iha_dikilme"
    if not -90 <= v["iha_yatis"] <= 90:
        return "iha_yatis"
    if not 0 <= v["iha_yonelme"] <= 360:
        return "iha_yonelme"
    if v["iha_otonom"] not in (0, 1) or v["iha_kilitlenme"] not in (0, 1):
        return "iha_otonom / iha_kilitlenme"
    if v["iha_kilitlenme"] == 1 and not all(v[a] for a in ("hedef_merkez_X", "hedef_merkez_Y", "hedef_genislik",
                                                          "hedef_yukseklik")):
        return "kilitlenme 1 iken hedef alanı sıfır"
    return None


def kaydir(enlem, boylam, kuzey_m, dogu_m):
    """Bir noktayı metre cinsinden kuzeye/doğuya kaydır."""
    return (enlem + kuzey_m / 111_320.0,
            boylam + dogu_m / (111_320.0 * math.cos(math.radians(enlem))))


VARSAYILAN_SINIR_M = 600
RAKIP_SINIR_PAYI_M = 40
_sinir_onbellek = {"zaman": 0.0, "koseler": None}


def sinir_koseleri():
    """YKİ'de çizilen sınırı oku (2 sn'de bir). [(enlem, boylam), ...] ya da None."""
    simdi = time.monotonic()
    if simdi - _sinir_onbellek["zaman"] < 2.0:
        return _sinir_onbellek["koseler"]
    _sinir_onbellek["zaman"] = simdi
    koseler = None
    try:
        from PySide6.QtCore import QSettings
        ham = QSettings("ARES", "MiniYKI").value("sinir/koseler", []) or []
        liste = [(float(k[0]), float(k[1])) for k in ham]
        koseler = liste if len(liste) >= 3 else None
    except Exception:
        koseler = None
    _sinir_onbellek["koseler"] = koseler
    return koseler


def _xy(enlem, boylam):
    """Merkeze göre yerel metre (x doğu, y kuzey)."""
    return ((boylam - merkez[1]) * 111_320.0 * math.cos(math.radians(merkez[0])),
            (enlem - merkez[0]) * 111_320.0)


def _cokgen():
    """Sınır çokgeni yerel metre cinsinden."""
    koseler = sinir_koseleri()
    if koseler:
        return [_xy(e, b) for e, b in koseler]
    a = VARSAYILAN_SINIR_M
    return [(-a, -a), (a, -a), (a, a), (-a, a)]


def _icinde(p, cok):
    ic = False
    for i in range(len(cok)):
        (x1, y1), (x2, y2) = cok[i], cok[(i + 1) % len(cok)]
        if (y1 > p[1]) != (y2 > p[1]) and p[0] < x1 + (p[1] - y1) * (x2 - x1) / (y2 - y1):
            ic = not ic
    return ic


def _kenar(p, cok):
    """p'ye en yakın kenar noktası ve uzaklığı."""
    en_iyi = (float("inf"), p)
    for i in range(len(cok)):
        (ax, ay), (bx, by) = cok[i], cok[(i + 1) % len(cok)]
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / ((dx * dx + dy * dy) or 1)))
        q = (ax + t * dx, ay + t * dy)
        d = math.hypot(p[0] - q[0], p[1] - q[1])
        if d < en_iyi[0]:
            en_iyi = (d, q)
    return en_iyi


def _icerde_tut(p, cok, pay):
    """p sınırın dışındaysa ya da kenara paydan yakınsa, içeri doğru it."""
    d, q = _kenar(p, cok)
    if _icinde(p, cok) and d >= pay:
        return p
    cx = sum(x for x, _ in cok) / len(cok)
    cy = sum(y for _, y in cok) / len(cok)
    ux, uy = cx - q[0], cy - q[1]
    n = math.hypot(ux, uy) or 1.0
    return (q[0] + ux / n * pay, q[1] + uy / n * pay)


def _metre_to_enlem_boylam(x, y):
    return (merkez[0] + y / 111_320.0,
            merkez[1] + x / (111_320.0 * math.cos(math.radians(merkez[0]))))


HSS_YERLESIMI = [(0, 400, 120), (400, 0, 80), (-380, -150, 60)]
RAKIP_HSS_PAYI_M = 60


HSS_YARICAPLARI = (120, 80, 60)
HSS_SINIR_PAYI_M = 30
HSS_EV_PAYI_M = 150
_hss_onbellek: dict = {}


def hss_listesi():
    """[(enlem, boylam, yarıçap), ...] — 3 bölge.

    Sürüm 2.2: Bölgeler YARIŞMA SINIRININ İÇİNE yerleştirilir (gerçek yarışmada da HSS'ler
    uçuş alanının içindedir): her daire tamamen sınırın içinde, kalkış noktasından ve
    birbirinden uzak. Yerleşim sınırdan türetilen sabit bir tohumla seçilir; aynı sınırda
    hep aynı bölgeler çıkar, sınırı yeniden çizince bölgeler de yeniden yerleşir.
    Sınır çizilmemişse eski sabit yerleşim (merkez ±400 m) kullanılır."""
    if merkez is None:
        return []
    if not sinir_koseleri():
        return [(*kaydir(*merkez, k, d), r) for k, d, r in HSS_YERLESIMI]
    cok = _cokgen()
    anahtar = tuple((round(x), round(y)) for x, y in cok)
    if anahtar in _hss_onbellek:
        return _hss_onbellek[anahtar]
    rng = random.Random(hash(anahtar))
    xs, ys = [x for x, _ in cok], [y for _, y in cok]
    secilen = []
    for r0 in HSS_YARICAPLARI:
        for r in (r0, r0 * 0.8, r0 * 0.6):
            en_iyi = None
            for _ in range(600):
                p = (rng.uniform(min(xs), max(xs)), rng.uniform(min(ys), max(ys)))
                if not _icinde(p, cok) or _kenar(p, cok)[0] < r + HSS_SINIR_PAYI_M:
                    continue
                if math.hypot(*p) < r + HSS_EV_PAYI_M:
                    continue
                if any(math.hypot(p[0] - x, p[1] - y) < r + rr + 60 for x, y, rr in secilen):
                    continue
                puan = min([math.hypot(p[0] - x, p[1] - y) for x, y, _ in secilen] or [0.0])
                if en_iyi is None or puan > en_iyi[0]:
                    en_iyi = (puan, p)
                    if not secilen:
                        break
            if en_iyi is not None:
                secilen.append((en_iyi[1][0], en_iyi[1][1], round(r)))
                break
    sonuc = [(*_metre_to_enlem_boylam(x, y), r) for x, y, r in secilen]
    _hss_onbellek[anahtar] = sonuc
    return sonuc


_yorunge_onbellek: dict = {}


def _yorunge_sec(i, yaricap, cok, hss):
    """i. rakibin dönme dairesini (merkez, yarıçap) seç: daire tamamen sınırın İÇİNDE
    olmalı ve hiçbir HSS'ye değmemeli. Önce tercih edilen merkez denenir; olmazsa
    yarıçap küçültülür, o da olmazsa merkez 50 m'lik ızgarada en yakın uygun yere kaydırılır.
    Sonuç önbelleğe alınır (sınır/HSS değişmedikçe yeniden hesaplanmaz)."""
    anahtar = (i, yaricap, tuple(cok), tuple(hss))
    if anahtar in _yorunge_onbellek:
        return _yorunge_onbellek[anahtar]
    cx = sum(x for x, _ in cok) / len(cok)
    cy = sum(y for _, y in cok) / len(cok)
    tercih = (cx + 200 * (1 - i), cy + 150 * (i - 1))

    def uygun_yaricap(m):
        if not _icinde(m, cok):
            return 0.0
        r = min(yaricap, _kenar(m, cok)[0] - RAKIP_SINIR_PAYI_M)
        while r >= 60:
            if all(abs(math.hypot(m[0] - hx, m[1] - hy) - r) >= hr + RAKIP_HSS_PAYI_M
                   and math.hypot(m[0] - hx, m[1] - hy) >= hr + RAKIP_HSS_PAYI_M
                   for hx, hy, hr in hss):
                return r
            r -= 20
        return 0.0

    secim = (tercih, uygun_yaricap(tercih))
    if secim[1] < 60:
        xs = [x for x, _ in cok]
        ys = [y for _, y in cok]
        adaylar = []
        x = min(xs)
        while x <= max(xs):
            y = min(ys)
            while y <= max(ys):
                r = uygun_yaricap((x, y))
                if r >= 60:
                    adaylar.append((math.hypot(x - tercih[0], y - tercih[1]) - r, (x, y), r))
                y += 50
            x += 50
        if adaylar:
            _, m, r = min(adaylar)
            secim = (m, r)
        else:
            secim = ((cx, cy), 40.0)
    _yorunge_onbellek[anahtar] = secim
    return secim


def rakip_konumu(i, yaricap, hiz, t):
    """i. rakibin t anındaki konumu: sınırın içinde, HSS'lere değmeyen kendi dairesinde döner."""
    cok = _cokgen()
    hss = [(*_xy(e, b), r) for e, b, r in hss_listesi()]
    (mx, my), r = _yorunge_sec(i, yaricap, cok, hss)
    aci = t * hiz * (yaricap / r) + i * 2.1
    p = (mx + r * math.sin(aci), my + r * math.cos(aci))
    p = _icerde_tut(p, cok, RAKIP_SINIR_PAYI_M * 0.5)
    return _metre_to_enlem_boylam(*p)


def giris_gerekli():
    return "takim" not in session


@app.post("/api/giris")
def giris():
    veri = request.get_json(silent=True) or {}
    kayit = KULLANICILAR.get(veri.get("kadi"))
    if kayit is None or kayit[0] != veri.get("sifre"):
        return jsonify({"hata": "Kullanıcı adı veya şifre hatalı"}), 400
    session["takim"] = kayit[1]
    return jsonify(kayit[1]), 200


@app.get("/api/sunucusaati")
def saat():
    if giris_gerekli():
        return jsonify({"hata": "Önce giriş yapın"}), 401
    return jsonify(sunucu_saati())


@app.post("/api/telemetri_gonder")
def telemetri():
    global merkez
    if giris_gerekli():
        return jsonify({"hata": "Önce giriş yapın"}), 401
    veri = request.get_json(silent=True)
    if not isinstance(veri, dict) or any(a not in veri for a in TELEMETRI_ALANLARI) or not _saat_mi(veri["gps_saati"]):
        return _format_yanlis()
    simdi = time.monotonic()
    onceki = _son_telemetri_zamani.get(session["takim"])
    _son_telemetri_zamani[session["takim"]] = simdi
    if onceki is not None and simdi - onceki < 0.45:
        return "3", 400
    try:
        hata = _telemetri_aralik_hatasi(veri)
    except TypeError:
        return _format_yanlis()
    if hata:
        return jsonify({"hata": f"aralık dışı: {hata}"}), 400
    son_telemetri[session["takim"]] = veri
    if merkez is None and veri.get("iha_enlem"):
        merkez = (veri["iha_enlem"], veri["iha_boylam"])
        print(f"Merkez belirlendi: {merkez}")

    rakipler = rakipleri_hesapla()
    return jsonify({"sunucusaati": sunucu_saati(), "konumBilgileri": rakipler})


def rakipleri_hesapla():
    """Rakiplerin ŞU ANKİ konumları (sunucunun telemetri cevabındaki formatta)."""
    rakipler = []
    if merkez:
        t = time.time()
        for i, (yaricap, hiz) in enumerate([(300, 0.05), (450, -0.035), (200, 0.08)]):
            enlem, boylam = rakip_konumu(i, yaricap, hiz, t)
            e0, b0 = rakip_konumu(i, yaricap, hiz, t - 1.0)
            yon = math.degrees(math.atan2((boylam - b0) * math.cos(math.radians(enlem)), enlem - e0)) % 360
            rakipler.append({
                "takim_numarasi": i + 2,
                "iha_enlem": round(enlem, 7), "iha_boylam": round(boylam, 7),
                "iha_irtifa": 60 + 15 * i, "iha_dikilme": 0,
                "iha_yonelme": round(yon, 1), "iha_yatis": 20,
                "iha_hizi": round(abs(hiz) * yaricap, 1),
                "zaman_farki": 100 + 50 * i,
            })
    return rakipler


@app.get("/api/deneme_durum")
def deneme_durum():
    """SADECE DENEME İÇİN (gerçek sunucuda yok): bizim son telemetrimiz + rakipler.
    araclar/deneme_kilitlenme.py bunu okuyup "kamerada rakip var mı?" diye bakar."""
    biz = next(iter(son_telemetri.values()), None)
    return jsonify({"biz": biz, "rakipler": rakipleri_hesapla()})


@app.get("/api/qr_koordinati")
def qr():
    if giris_gerekli():
        return jsonify({"hata": "Önce giriş yapın"}), 401
    if merkez is None:
        return jsonify({"hata": "Henüz telemetri gelmedi"}), 400
    enlem, boylam = qr_konumu()
    return jsonify({"qrEnlem": round(enlem, 7), "qrBoylam": round(boylam, 7)})


QR_SINIR_PAYI_M = 150
QR_HSS_PAYI_M = 150
_qr_onbellek: dict = {}


def qr_konumu():
    """QR hedefi (Sürüm 2.2): sınırın İÇİNDE, kenardan ve sunucunun HSS'lerinden uzak.
    Sınır yoksa eski sabit yer (merkezin 350 m kuzeyi, 250 m batısı)."""
    if not sinir_koseleri():
        return kaydir(*merkez, 350, -250)
    cok = _cokgen()
    hss = [(*_xy(e, b), r) for e, b, r in hss_listesi()]
    anahtar = (tuple((round(x), round(y)) for x, y in cok), tuple(hss))
    if anahtar in _qr_onbellek:
        return _qr_onbellek[anahtar]
    rng = random.Random(hash(anahtar[0]) + 7)
    xs, ys = [x for x, _ in cok], [y for _, y in cok]
    en_iyi = None
    for _ in range(1500):
        p = (rng.uniform(min(xs), max(xs)), rng.uniform(min(ys), max(ys)))
        if not _icinde(p, cok):
            continue
        kenar = _kenar(p, cok)[0]
        hss_uzaklik = min([math.hypot(p[0] - x, p[1] - y) - r for x, y, r in hss] or [1e9])
        if math.hypot(*p) < 150:
            continue
        puan = min(kenar - QR_SINIR_PAYI_M, hss_uzaklik - QR_HSS_PAYI_M)
        if en_iyi is None or puan > en_iyi[0]:
            en_iyi = (puan, p)
    sonuc = _metre_to_enlem_boylam(*en_iyi[1]) if en_iyi else kaydir(*merkez, 350, -250)
    _qr_onbellek[anahtar] = sonuc
    return sonuc


@app.get("/api/hss_koordinatlari")
def hss():
    if giris_gerekli():
        return jsonify({"hata": "Önce giriş yapın"}), 401
    if merkez is None:
        return jsonify({"sunucusaati": sunucu_saati(), "hss_koordinat_bilgileri": []})
    bolgeler = [{"id": i, "hssEnlem": round(e, 7), "hssBoylam": round(b, 7), "hssYaricap": r}
                for i, (e, b, r) in enumerate(hss_listesi())]
    return jsonify({"sunucusaati": sunucu_saati(), "hss_koordinat_bilgileri": bolgeler})


@app.post("/api/kilitlenme_bilgisi")
def kilitlenme_bilgisi():
    if giris_gerekli():
        return jsonify({"hata": "Önce giriş yapın"}), 401
    veri = request.get_json(silent=True)
    print(f"{request.path} <- ", veri)
    if (not isinstance(veri, dict) or not _saat_mi(veri.get("kilitlenmeBitisZamani"))
            or veri.get("otonom_kilitlenme") not in (0, 1)):
        return _format_yanlis()
    return jsonify({"durum": "alındı"}), 200


@app.post("/api/kamikaze_bilgisi")
def kamikaze_bilgisi():
    if giris_gerekli():
        return jsonify({"hata": "Önce giriş yapın"}), 401
    veri = request.get_json(silent=True)
    print(f"{request.path} <- ", veri)
    if (not isinstance(veri, dict) or not _saat_mi(veri.get("kamikazeBaslangicZamani"))
            or not _saat_mi(veri.get("kamikazeBitisZamani")) or not isinstance(veri.get("qrMetni"), str)):
        return _format_yanlis()
    return jsonify({"durum": "alındı"}), 200


if __name__ == "__main__":
    print("Deneme yarışma sunucusu: http://127.0.0.1:5000  (kullanıcı: ares / ares123)")
    app.run(host="127.0.0.1", port=5000, debug=False)
