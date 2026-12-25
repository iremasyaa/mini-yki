import math
from datetime import datetime

from core.rota_planlayici import (_gorunurluk_yolu, _segment_daire_uzakligi, enlem_boylam, kenara_uzaklik,
                                  nokta_cokgende_mi, yerel_xy)

HIZALANMA_BACAGI_M = 250
CIKIS_UZAKLIGI_M = 300
ZAMAN_ASIMI_SN = 180
DALIS_ONCESI_PAY_M = 25
DONUS_YARICAPI_M = 80
ARA_NOKTA_VARIS_M = 60


class KamikazeSirasi:

    def __init__(self):
        self.asama = ""
        self.qr: tuple = (0.0, 0.0)
        self.ref: tuple = (0.0, 0.0)
        self.yon = (0.0, 1.0)
        self.yaklasma_irtifa = 80.0
        self.cikis_irtifa = 40.0
        self.onceki_mod = ""
        self.baslangic = 0.0
        self.son_komut = 0.0
        self.dalis_mesafesi = 40.0
        self._son_dalis_komutu = -1e9
        self.bacak = float(HIZALANMA_BACAGI_M)
        self.cikis_m = float(CIKIS_UZAKLIGI_M)
        self.min_dalis_irtifa = 100.0
        self.dalis_baslangic = None
        self.en_alcak = 1e9
        self.ara_noktalar: list = []
        self.daireler: list = []
        self.cokgen = None
        self._son_hedef = None
        self.duraklatildi = False
        self.duraklama_sayisi = 0
        self.geri_ek = 0.0

    @property
    def aktif(self) -> bool:
        return bool(self.asama)

    def plan(self):
        """Haritada çizmek için: {"hizalanma", "dalis", "qr", "cikis": (enlem, boylam), "asama": str}
        ya da sıra çalışmıyorsa None."""
        if not self.aktif:
            return None
        asama = self.asama + (" — BEKLİYOR (HSS kalkanı)" if self.duraklatildi else "")
        yaklasma = ([enlem_boylam(x, y, self.ref) for x, y in self.ara_noktalar] + [enlem_boylam(*self._yaklasma_noktasi(), self.ref)]
                    if self.asama == "YAKLAŞMA" else [])
        return {"hizalanma": self._nokta(-(self.dalis_mesafesi + self.bacak)),
                "dalis": self._nokta(-self.dalis_mesafesi - DALIS_ONCESI_PAY_M),
                "qr": self.qr, "cikis": self._nokta(self.cikis_m), "asama": asama,
                "yaklasma": yaklasma}

    def _nokta(self, uzaklik):
        """QR'dan dalış yönünde `uzaklik` metre (eksi = gerisinde) nokta."""
        x, y = self.yon[0] * uzaklik, self.yon[1] * uzaklik
        return enlem_boylam(x, y, self.ref)

    def baslat(self, v, qr_enlem, qr_boylam, yaklasma_irtifa, cikis_irtifa, simdi, bolgeler=(), sinir=None,
               hss_payi=40.0, min_dalis_irtifa=100.0):
        """Dalışı planla ve ilk eylemleri döndür.

        Dalış ekseni önce "uçaktan QR'a" yönünde denenir. Hizalanma ya da çıkış noktası bir
        HSS'ye/sınır dışına düşüyorsa, ya da eksen bir HSS'yi kesiyorsa eksen 30°'lik adımlarla
        döndürülür. Hiçbir yön uygun değilse sıra başlamaz (log'da sebebi yazar)."""
        self.qr = (qr_enlem, qr_boylam)
        self.ref = self.qr
        self.min_dalis_irtifa = float(min_dalis_irtifa)
        yaklasma_irtifa = max(float(yaklasma_irtifa), self.min_dalis_irtifa + 10.0)
        self.dalis_baslangic = None
        self.duraklatildi = False
        self.duraklama_sayisi = 0
        self.en_alcak = 1e9
        px, py = yerel_xy(v.enlem, v.boylam, self.ref)
        d = math.hypot(px, py) or 1.0
        self.dalis_mesafesi = max(30.0, float(yaklasma_irtifa) - float(cikis_irtifa))
        cokgen = [yerel_xy(e, b, self.ref) for e, b in sinir] if sinir and len(sinir) >= 3 else None

        def uygun(yx, yy, geri, cikis, daireler):
            a, e = (-yx * geri, -yy * geri), (yx * cikis, yy * cikis)
            for p in (a, e):
                if cokgen and (not nokta_cokgende_mi(p, cokgen) or kenara_uzaklik(p, cokgen) < 30):
                    return False
            for c, r in daireler:
                if (_segment_daire_uzakligi(a, (0.0, 0.0), c)[0] < r
                        or _segment_daire_uzakligi((0.0, 0.0), e, c)[0] < r):
                    return False
                if not gevsek and math.hypot(a[0] - c[0], a[1] - c[1]) < r + DONUS_YARICAPI_M:
                    return False
            if (cokgen and not gevsek and
                    kenara_uzaklik(a, cokgen) < (DONUS_YARICAPI_M + 30 if pay >= hss_payi else DONUS_YARICAPI_M * 0.6)):
                return False
            return True

        temel = math.atan2(-py / d, -px / d)
        secilen = None
        for bacak, cikis, pay, gevsek in ((HIZALANMA_BACAGI_M, CIKIS_UZAKLIGI_M, hss_payi, False),
                                          (180, 200, hss_payi, False), (120, 140, hss_payi, False),
                                          (120, 140, hss_payi / 2, False), (80, 100, hss_payi / 2, False),
                                          (80, 100, hss_payi / 2, True)):
            daireler = [(yerel_xy(b["enlem"], b["boylam"], self.ref), b["yaricap"] + pay) for b in bolgeler]
            geri = self.dalis_mesafesi + bacak
            for kayma in (0, 30, -30, 60, -60, 90, -90, 120, -120, 150, -150, 180):
                aci = temel + math.radians(kayma)
                if uygun(math.cos(aci), math.sin(aci), geri, cikis, daireler):
                    secilen = (math.cos(aci), math.sin(aci), kayma, bacak, cikis, pay, gevsek)
                    break
            if secilen:
                break
        if secilen is None:
            en_kisa = self.dalis_mesafesi + 80 + 100
            return [("log", "hata", f"Kamikaze başlatılmadı: QR'ın çevresinde HSS'lere ve sınıra değmeyen düz bir "
                                    f"dalış ekseni yok (en kısa denenen: {en_kisa:.0f} m, 12 farklı yönde). "
                                    f"QR'ın sınıra/HSS'lere çok yakın olup olmadığını kontrol edin.")]
        self.bacak, self.cikis_m = float(secilen[3]), float(secilen[4])
        geri = self.dalis_mesafesi + self.bacak
        self.yon = (secilen[0], secilen[1])
        notlar = []
        if secilen[2] != 0:
            notlar.append(f"eksen {secilen[2]:+d}° döndürüldü")
        if secilen[3] < HIZALANMA_BACAGI_M:
            notlar.append(f"alan dar: hizalanma bacağı {secilen[3]} m, çıkış {secilen[4]} m")
        if secilen[5] < hss_payi:
            notlar.append(f"HSS payı {secilen[5]:.0f} m'ye indirildi")
        if secilen[6]:
            notlar.append("hizalanma noktasında dönüş alanı dar: HSS kalkanı araya girerse kamikaze bekleyip devam eder")
        yon_notu = f" ({'; '.join(notlar)})" if notlar else ""
        self.yaklasma_irtifa = float(yaklasma_irtifa)
        self.cikis_irtifa = float(cikis_irtifa)
        self.onceki_mod = v.mod
        self.baslangic = simdi
        a = self._nokta(-geri)
        self.asama = "YAKLAŞMA"
        self.son_komut = simdi
        self.daireler = [(yerel_xy(b["enlem"], b["boylam"], self.ref), b["yaricap"] + secilen[5]) for b in bolgeler]
        self.cokgen = cokgen
        self.geri_ek = 0.0
        for ek in (120.0, 80.0, 40.0):
            b = (-self.yon[0] * (geri + ek), -self.yon[1] * (geri + ek))
            if any(math.hypot(b[0] - c[0], b[1] - c[1]) < r + DONUS_YARICAPI_M or
                   _segment_daire_uzakligi(b, (0.0, 0.0), c)[0] < r for c, r in self.daireler):
                continue
            if cokgen and (not nokta_cokgende_mi(b, cokgen) or kenara_uzaklik(b, cokgen) < DONUS_YARICAPI_M + 30):
                continue
            self.geri_ek = ek
            break
        self._son_dalis_komutu = simdi
        self._son_hedef = self._yaklasma_hedefi((px, py))
        ilk = enlem_boylam(*self._son_hedef, self.ref)
        if self.ara_noktalar:
            yon_notu += f"; yol üstündeki HSS'ler {len(self.ara_noktalar)} ara noktayla dolaşılıyor"
        eylemler = [("git", ilk[0], ilk[1], self.yaklasma_irtifa),
                    ("log", "bilgi", f"Kamikaze 1/4 YAKLAŞMA: önce QR'ın {geri:.0f} m gerisindeki hizalanma "
                                     f"noktasına ({self.yaklasma_irtifa:.0f} m){yon_notu}. Haritada mor kesikli çizgi = dalış ekseni")]
        if d < geri:
            eylemler.append(("log", "uyari", f"Uçak QR'a çok yakın ({d:.0f} m): düz bir dalış bacağı için önce "
                                             f"geri çekilecek, bu yüzden QR'dan uzaklaşıyor gibi görünebilir"))
        return eylemler

    def _yaklasma_noktasi(self):
        """YAKLAŞMA'nın hedefi (yerel): hizalanma noktası + (yer varsa) geri_ek metre gerisi."""
        geri = self.dalis_mesafesi + self.bacak + self.geri_ek
        return (-self.yon[0] * geri, -self.yon[1] * geri)

    def _efektif_daireler(self, p):
        """HSS daireleri (+pay). Uçak bir bölgenin güvenlik payının içindeyse (kalkan kaçışından yeni
        çıktıysa) o bölge YOK SAYILMAZ, payı uçağın bulunduğu yere kadar daraltılır."""
        sonuc = []
        for c, r in self.daireler:
            dp = math.hypot(p[0] - c[0], p[1] - c[1])
            sonuc.append((c, r if dp >= r else max(dp - 5.0, 1.0)))
        return sonuc

    def _yaklasma_yolu(self, p):
        """p'den (yerel, ref = QR) hizalanma noktasına HSS'leri kesmeyen yolun ARA noktaları
        (düz yol temizse boş liste). Yol bulunamazsa da boş liste: kalkan son güvencedir."""
        a = self._yaklasma_noktasi()
        daireler = self._efektif_daireler(p)
        if not any(_segment_daire_uzakligi(p, a, c)[0] < r for c, r in daireler):
            return []
        yol = (_gorunurluk_yolu(p, a, daireler, self.cokgen, 40.0, kenar_m=60.0)
               or _gorunurluk_yolu(p, a, daireler, self.cokgen, 40.0))
        return list(yol) if yol else []

    def _yaklasma_hedefi(self, p):
        """YAKLAŞMA'da uçağa verilecek GUIDED hedefi (yerel x, y).
        Yol üzerindeki noktalardan, uçaktan DÜZ ÇİZGİYLE HSS'ye değmeden görülebilen EN İLERİDEKİ seçilir
        (hizalanma noktası görülebiliyorsa doğrudan o). Ara noktaysa hedef onun 100 m İLERİSİNE verilir:
        ArduPlane GUIDED hedefe varınca etrafında ~80 m'lik daire çizer; HSS'nin yanındaki ara noktada
        bu daire HSS'ye taşar. Hedef ileride olunca uçak noktanın üstünden düz geçer."""
        a = self._yaklasma_noktasi()
        daireler = self._efektif_daireler(p)

        def gorunur(q, t=None):
            bas = p if t is None else q
            son = q if t is None else t
            return not any(_segment_daire_uzakligi(bas, son, c)[0] < r for c, r in daireler)

        yol = self._yaklasma_yolu(p)
        self.ara_noktalar = list(yol)
        sira = list(yol) + [a]
        secilen = None
        for k, q in enumerate(sira):
            if gorunur(q):
                secilen = k
        if secilen is None:
            secilen = 0
        q = sira[secilen]
        self.ara_noktalar = list(yol[secilen:]) if secilen < len(yol) else []
        if secilen == len(sira) - 1:
            return a
        dx, dy = q[0] - p[0], q[1] - p[1]
        n = math.hypot(dx, dy) or 1.0
        for uzat in (100.0, 50.0):
            t = (q[0] + dx / n * uzat, q[1] + dy / n * uzat)
            if not gorunur(q, t):
                continue
            if self.cokgen and (not nokta_cokgende_mi(t, self.cokgen) or kenara_uzaklik(t, self.cokgen) < 60):
                continue
            return t
        return q

    MAKS_DURAKLAMA = 3

    def duraklat(self, sebep):
        """HSS kalkanı araya girdi: sıra iptal edilmez, BEKLER (komut göndermez). Tehlike geçince
        devam() ile uçağın yeni konumundan yeniden planlanır. Çok tekrarlarsa iptal."""
        if not self.aktif or self.duraklatildi:
            return []
        self.duraklama_sayisi += 1
        if self.duraklama_sayisi > self.MAKS_DURAKLAMA:
            return self.iptal(f"iptal: {sebep} ({self.MAKS_DURAKLAMA} kez üst üste) — QR çevresi çok sıkışık, "
                              f"QR'a uzak bir yerden yeniden başlatın")
        self.duraklatildi = True
        return [("log", "uyari", f"Kamikaze DURAKLATILDI: {sebep}. Tehlike geçince kendiliğinden devam edecek "
                                 f"({self.duraklama_sayisi}/{self.MAKS_DURAKLAMA})")]

    def devam(self, v, simdi):
        if not self.aktif or not self.duraklatildi:
            return []
        self.duraklatildi = False
        self.asama = "YAKLAŞMA"
        self.baslangic = self.son_komut = self._son_dalis_komutu = simdi
        px, py = yerel_xy(v.enlem, v.boylam, self.ref)
        self._son_hedef = self._yaklasma_hedefi((px, py))
        n = enlem_boylam(*self._son_hedef, self.ref)
        return [("git", n[0], n[1], self.yaklasma_irtifa),
                ("log", "bilgi", "Kamikaze DEVAM: tehlike geçti, hizalanma noktasına yeniden yaklaşılıyor")]

    def iptal(self, sebep="iptal edildi"):
        if not self.aktif:
            return []
        self.duraklatildi = False
        self.asama = ""
        return [("log", "uyari", f"Kamikaze {sebep}")]

    def adim(self, v, simdi):
        eylemler = self._adim(v, simdi)
        if any(e[0] in ("git", "mod") for e in eylemler):
            self.son_komut = simdi
        return eylemler

    def _adim(self, v, simdi):
        if not self.aktif:
            return []
        if self.duraklatildi:
            if not v.arm or v.mod not in ("GUIDED",):
                return self.iptal(f"durduruldu: uçak {v.mod} moduna geçti")
            return []
        if not v.arm or (v.mod != "GUIDED" and simdi - self.son_komut > 3.0):
            return self.iptal(f"durduruldu: uçak {v.mod} moduna geçti")
        if simdi - self.baslangic > ZAMAN_ASIMI_SN:
            return self.iptal("zaman aşımı (3 dk) — durduruldu")

        px, py = yerel_xy(v.enlem, v.boylam, self.ref)
        ileri = px * self.yon[0] + py * self.yon[1]
        yanal = abs(-px * self.yon[1] + py * self.yon[0])

        e = self._nokta(self.cikis_m)

        def havuc(irtifa, sessiz=False):
            """Eksen üzerinde uçağın 150 m önündeki nokta ("havuç"): GUIDED'a bu verilir.
            Uçak yana kaymışsa havuca dönerken kendiliğinden eksene oturur."""
            n = self._nokta(min(ileri + 150.0, self.cikis_m))
            return ("git", n[0], n[1], irtifa, sessiz)

        periyodik = simdi - self._son_dalis_komutu >= 1.0
        if self.asama == "YAKLAŞMA" and simdi - self._son_dalis_komutu >= 1.0:
            self._son_dalis_komutu = simdi
            hedef = self._yaklasma_hedefi((px, py))
            onceki = self._son_hedef
            if onceki is None or math.hypot(hedef[0] - onceki[0], hedef[1] - onceki[1]) > 10:
                self._son_hedef = hedef
                n = enlem_boylam(*hedef, self.ref)
                return [("git", n[0], n[1], self.yaklasma_irtifa, True)]
        if self.asama == "YAKLAŞMA":
            bx, by = math.sin(math.radians(v.yonelme)), math.cos(math.radians(v.yonelme))
            hizali = bx * self.yon[0] + by * self.yon[1] > 0.0
            dalis_noktasi = -self.dalis_mesafesi - DALIS_ONCESI_PAY_M
            yakin = min(math.hypot(ileri + self.dalis_mesafesi + self.bacak + self.geri_ek, yanal),
                        math.hypot(ileri + self.dalis_mesafesi + self.bacak, yanal)) < 110.0
            if (not self.ara_noktalar and yakin and hizali
                    and ileri < dalis_noktasi - max(60.0, 1.5 * yanal)):
                self.asama = "HİZALANMA"
                self._son_dalis_komutu = simdi
                return [havuc(self.yaklasma_irtifa),
                        ("log", "bilgi", "Kamikaze 2/4 HİZALANMA: burun QR'a, düz bacak")]
        elif self.asama == "HİZALANMA":
            if ileri > -self.dalis_mesafesi - DALIS_ONCESI_PAY_M:
                bx, by = math.sin(math.radians(v.yonelme)), math.cos(math.radians(v.yonelme))
                aci_farki = math.degrees(math.acos(max(-1.0, min(1.0, bx * self.yon[0] + by * self.yon[1]))))
                if yanal > 40 or aci_farki > 25:
                    self.asama = "YAKLAŞMA"
                    self._son_hedef = self._yaklasma_hedefi((px, py))
                    a = enlem_boylam(*self._son_hedef, self.ref)
                    return [("git", a[0], a[1], self.yaklasma_irtifa),
                            ("log", "uyari", f"Kamikaze: eksenden {yanal:.0f} m / burun {aci_farki:.0f}° sapma, dalış yapılmadı — "
                                             f"yeniden yaklaşılıyor")]
                if v.irtifa < self.min_dalis_irtifa:
                    self.asama = "YAKLAŞMA"
                    self._son_hedef = self._yaklasma_hedefi((px, py))
                    a = enlem_boylam(*self._son_hedef, self.ref)
                    return [("git", a[0], a[1], self.yaklasma_irtifa),
                            ("log", "uyari", f"Kamikaze: dalış noktasında irtifa {v.irtifa:.0f} m < "
                                             f"{self.min_dalis_irtifa:.0f} m (şartname) — dalış yapılmadı, "
                                             f"{self.yaklasma_irtifa:.0f} m'ye tırmanıp yeniden yaklaşılıyor")]
                self.asama = "DALIŞ"
                self._son_dalis_komutu = -1e9
                self.dalis_baslangic = (datetime.now(), v.irtifa)
                return [("log", "hata", f"Kamikaze 3/4 DALIŞ BAŞLADI {self.dalis_baslangic[0]:%H:%M:%S.%f}"[:-3] +
                                        f" — başlangıç irtifası {v.irtifa:.0f} m (şartname ≥ "
                                        f"{self.min_dalis_irtifa:.0f} m ✔), 45° ile {self.cikis_irtifa:.0f} m'ye")]
            if periyodik:
                self._son_dalis_komutu = simdi
                return [havuc(self.yaklasma_irtifa, True)]
        if self.asama == "DALIŞ":
            self.en_alcak = min(self.en_alcak, v.irtifa)
            if ileri > -5:
                self.asama = "ÇIKIŞ"
                bitis = datetime.now()
                return [("git", e[0], e[1], self.yaklasma_irtifa),
                        ("log", "basari", f"Kamikaze 4/4 DALIŞ BİTTİ {bitis:%H:%M:%S.%f}"[:-3] +
                                          f" — en alçak {self.en_alcak:.0f} m. Kamikaze paketi (dalış bitiş zamanı + QR "
                                          f"metni) EN GEÇ 2 sn içinde sunucuya gitmeli (Jetson). "
                                          f"Pas geçiliyor: {self.yaklasma_irtifa:.0f} m'ye tırmanış")]
            if simdi - self._son_dalis_komutu >= 0.5:
                self._son_dalis_komutu = simdi
                kalan = max(0.0, -ileri - DALIS_ONCESI_PAY_M)
                hedef = max(self.cikis_irtifa, min(self.yaklasma_irtifa, self.cikis_irtifa + kalan))
                return [havuc(hedef, True)]
        elif self.asama == "ÇIKIŞ":
            if ileri > self.cikis_m - min(120.0, self.cikis_m * 0.4) or (ileri > 60 and v.irtifa >= self.yaklasma_irtifa - 5):
                self.asama = ""
                eylemler: list[tuple] = [("log", "basari", "✔ Kamikaze tamamlandı")]
                if self.onceki_mod == "AUTO":
                    eylemler.insert(0, ("mod", "AUTO"))
                    eylemler.append(("log", "bilgi", "Görev rotasına (AUTO) dönülüyor"))
                return eylemler
        return []
