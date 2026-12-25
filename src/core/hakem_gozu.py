import threading
import time
from collections import deque
from dataclasses import dataclass, field

import config


def _ayar(ad: str, varsayilan):
    return getattr(config, ad, varsayilan)


@dataclass
class Karar:
    tur: str
    zaman: float
    puan: int
    seviye: str
    gonder: bool
    ozet: str
    nedenler: list = field(default_factory=list)
    hedef: str = ""
    sonuc: str = ""
    bas: float = 0.0
    bit: float = 0.0
    telemetri_bekliyor: bool = False


TELEMETRI_BEKLENIYOR = "… Telemetri doğrulaması: hakemin penceresi kilit bitiminden 1 sn sonra kapanınca"


def _kotulestir(karar: Karar, yeni: str):
    if yeni == "kotu" or (yeni == "orta" and karar.seviye == "iyi"):
        karar.seviye = yeni


class HakemGozu:

    def __init__(self):
        self._kilit = threading.Lock()
        self._ornekler = deque(maxlen=3600)
        self.kararlar = deque(maxlen=200)
        self.kamikaze_bildirildi = False

    def telemetri_kaydet(self, zaman: float, kilitli, otonom, irtifa, basarili: bool = True):
        try:
            ornek = (float(zaman), int(bool(kilitli)), int(bool(otonom)), float(irtifa or 0.0), bool(basarili))
        except (TypeError, ValueError):
            return
        with self._kilit:
            self._ornekler.append(ornek)

    def ornekler(self, bas: float | None = None, bit: float | None = None, sadece_basarili: bool = True) -> list:
        with self._kilit:
            liste = list(self._ornekler)
        return [o for o in liste if (bas is None or o[0] >= bas) and (bit is None or o[0] <= bit)
                and (o[4] or not sadece_basarili)]

    def telemetri_ozeti(self, simdi: float, pencere: float = 30.0) -> dict:
        """Son 'pencere' saniyede: başarılı paket hızı (Hz), en kısa aralık, en uzun boşluk, hata sayısı."""
        with self._kilit:
            liste = [o for o in self._ornekler if o[0] >= simdi - pencere]
        basarili = [o[0] for o in liste if o[4]]
        hatali = sum(1 for o in liste if not o[4])
        araliklar = [b - a for a, b in zip(basarili, basarili[1:], strict=False)]
        hz = 0.0
        if len(basarili) > 1 and basarili[-1] > basarili[0]:
            hz = (len(basarili) - 1) / (basarili[-1] - basarili[0])
        bosluk = max(araliklar) if araliklar else 0.0
        if basarili:
            bosluk = max(bosluk, simdi - basarili[-1])
        return {"hz": hz, "en_kisa": min(araliklar) if araliklar else None, "en_uzun_bosluk": bosluk,
                "hata": hatali, "adet": len(basarili)}

    def telemetride_gorulen(self, bas: float, bit: float) -> tuple:
        """Hakemin baktığı pencerede (bitişten KURAL_KILIT_PENCERE_ONCE_SN önce ... SONRA_SN sonra)
        iha_kilitlenme = 1 olan en uzun kesintisiz dizinin süresi ve örnek aralığı.
        Dönüş: (görülen_sn, örnek_sayısı, ortalama_aralık_sn) — telemetri yoksa (None, 0, None)."""
        once = _ayar("KURAL_KILIT_PENCERE_ONCE_SN", 5.0)
        sonra = _ayar("KURAL_KILIT_PENCERE_SONRA_SN", 1.0)
        liste = self.ornekler(bit - once, bit + sonra)
        if not liste:
            return None, 0, None
        araliklar = [b[0] - a[0] for a, b in zip(liste, liste[1:], strict=False)]
        ortalama = sum(araliklar) / len(araliklar) if araliklar else 1.0
        bosluk_siniri = max(1.6, 1.6 * ortalama)
        en_uzun, ilk, son, adet, en_adet = 0.0, None, None, 0, 0
        for z, kilitli, _o, _i, _b in liste:
            if kilitli and (son is None or z - son <= bosluk_siniri):
                ilk = z if ilk is None else ilk
                son = z
                adet += 1
            elif kilitli:
                ilk, son, adet = z, z, 1
            else:
                ilk, son, adet = None, None, 0
            if ilk is not None and son - ilk >= en_uzun:
                en_uzun, en_adet = son - ilk, adet
        return en_uzun, en_adet, ortalama

    def kilit_denetle(self, bas: float, bit: float, otonom: bool, takim=None, son_takim=None,
                      simdi: float | None = None, telemetri_bekleniyor: bool = True) -> Karar:
        """bas / bit: kilitlenmenin bilgisayar saatiyle başlangıç / bitişi (Unix).
        otonom: kilit boyunca uçak otonom muydu. telemetri_bekleniyor: sunucuya bağlıysak True.
        Hakemin telemetri penceresi (bitiş + 1 sn) henüz kapanmadıysa o denetim sonraya kalır:
        arayüz o an telemetri_dogrula(karar) çağırır. Gönderme kararı onu beklemez."""
        simdi = time.time() if simdi is None else simdi
        gerekli = _ayar("KILITLENME_SURESI_SN", 4.0)
        gec_sinir = _ayar("KURAL_KILIT_GONDERIM_SN", 2.0)
        hedef = f"T{takim}" if takim is not None else "?"
        puan = _ayar("KURAL_PUAN_OTONOM_KILIT", 500) if otonom else _ayar("KURAL_PUAN_ELLE_KILIT", 50)
        karar = Karar("kilit", simdi, puan, "iyi", True, "", [], hedef, bas=bas, bit=bit)
        nedenler = karar.nedenler

        sure = bit - bas
        if sure < gerekli - 0.05:
            nedenler.append(f"✘ Kilit {sure:.1f} sn: {gerekli:.0f} sn'den kısa (hatalı kilitlenme sayılır)")
            _kotulestir(karar, "kotu")
            karar.gonder, karar.puan = False, 0
        else:
            nedenler.append(f"✔ Kilit süresi {sure:.1f} sn (en az {gerekli:.0f})")
        if takim is not None and takim == son_takim:
            nedenler.append(f"✘ Takım {takim}'e üst üste kilitlenme: önce başka bir İHA'ya kilitlenilmeli")
            _kotulestir(karar, "kotu")
            karar.gonder, karar.puan = False, 0
        if otonom:
            nedenler.append("✔ Kilit boyunca otonom (otonom_kilitlenme = 1)")
        else:
            nedenler.append(f"⚠ Kilit sırasında elle mod vardı: {karar.puan} puan (otonom olsaydı "
                            f"{_ayar('KURAL_PUAN_OTONOM_KILIT', 500)})")
            _kotulestir(karar, "orta")
        gecikme = simdi - bit
        if gecikme > gec_sinir:
            nedenler.append(f"⚠ Paket kilit bitiminden {gecikme:.1f} sn sonra gidiyor: {gec_sinir:.0f} sn'den geç "
                            f"gelen paketi hakem saymayabilir (Jetson kayıt dosyası geç geldi)")
            _kotulestir(karar, "orta")
            if karar.gonder:
                karar.puan = 0
        else:
            nedenler.append(f"✔ Paket bitişten {max(gecikme, 0.0):.1f} sn sonra gidiyor (en geç {gec_sinir:.0f})")
        if telemetri_bekleniyor and karar.gonder:
            if simdi >= bit + _ayar("KURAL_KILIT_PENCERE_SONRA_SN", 1.0):
                self._telemetri_nedeni(karar)
            else:
                nedenler.append(TELEMETRI_BEKLENIYOR)
                karar.telemetri_bekliyor = True
        self._ozet_yaz(karar)
        self.kararlar.append(karar)
        return karar

    def telemetri_dogrula(self, karar: Karar) -> Karar:
        """Hakemin penceresi kapandıktan sonra: telemetride kilit görülüyor mu? (karar güncellenir)"""
        if karar.tur != "kilit" or not karar.telemetri_bekliyor:
            return karar
        karar.nedenler = [n for n in karar.nedenler if n != TELEMETRI_BEKLENIYOR]
        karar.telemetri_bekliyor = False
        self._telemetri_nedeni(karar)
        self._ozet_yaz(karar)
        return karar

    def _telemetri_nedeni(self, karar: Karar):
        gerekli = _ayar("KILITLENME_SURESI_SN", 4.0)
        pay = _ayar("KURAL_ORNEKLEME_PAYI_SN", 0.5)
        gorulen, adet, aralik = self.telemetride_gorulen(karar.bas, karar.bit)
        if gorulen is None:
            karar.nedenler.append("⚠ Bu aralıkta sunucuya giden telemetri yok: hakem kilidi doğrulayamaz")
            _kotulestir(karar, "orta")
        elif gorulen + pay >= gerekli:
            karar.nedenler.append(f"✔ Telemetride {gorulen:.1f} sn kesintisiz iha_kilitlenme = 1 ({adet} paket)")
        else:
            hz = 1.0 / aralik if aralik else 0.0
            ek = (f" — telemetri {hz:.1f} Hz: kilidi 4 sn'den biraz uzun tutun ya da parametreler.ini → "
                  f"[sunucu] telemetri_hz = 1.8 (doküman en fazla 2 Hz'e izin verir)" if hz and hz < 1.5 else "")
            karar.nedenler.append(f"⚠ Hakem telemetride sadece {gorulen:.1f} sn kilit görebilir "
                                  f"({adet} paket, en az {gerekli - pay:.1f} sn gerekli){ek}")
            _kotulestir(karar, "orta")

    @staticmethod
    def _ozet_yaz(karar: Karar):
        sure = karar.bit - karar.bas
        if karar.gonder:
            durum = "Kabul beklenir" if karar.seviye == "iyi" else "Riskli"
            karar.ozet = f"{durum}: kilit {karar.hedef} {sure:.1f} sn → +{karar.puan}"
        else:
            karar.ozet = f"Gönderilmedi: kilit {karar.hedef} {sure:.1f} sn"

    def dalis_irtifasi(self, bas: float) -> float | None:
        """Dalış başlangıcına en yakın (±2 sn) telemetri örneğinin irtifası."""
        liste = self.ornekler(bas - 2.0, bas + 2.0, sadece_basarili=False)
        if not liste:
            return None
        return min(liste, key=lambda o: abs(o[0] - bas))[3]

    def kamikaze_denetle(self, bas, bit, qr: str, dalis_irtifa: float | None = None,
                         simdi: float | None = None) -> Karar:
        simdi = time.time() if simdi is None else simdi
        min_irtifa = _ayar("KURAL_KAMIKAZE_MIN_IRTIFA_M", 100.0)
        puan = _ayar("KURAL_PUAN_KAMIKAZE", 300)
        nedenler, seviye, gonder = [], "iyi", True
        if bas is None or bit is None or bit <= bas:
            nedenler.append("✘ Dalış başlangıç / bitiş zamanı eksik ya da ters")
            return self._kamikaze_karari(simdi, 0, "kotu", False, nedenler, bas, bit)
        nedenler.append(f"✔ Dalış süresi {bit - bas:.1f} sn")
        if dalis_irtifa is None:
            dalis_irtifa = self.dalis_irtifasi(bas)
        if dalis_irtifa is None:
            nedenler.append(f"⚠ Dalışın başladığı irtifa bilinmiyor (en az {min_irtifa:.0f} m olmalı)")
            seviye = "orta"
        elif dalis_irtifa + 0.5 < min_irtifa:
            nedenler.append(f"✘ Dalış {dalis_irtifa:.0f} m'de başladı: {min_irtifa:.0f} m'nin altı puan almaz")
            seviye, gonder, puan = "kotu", False, 0
        else:
            nedenler.append(f"✔ Dalış {dalis_irtifa:.0f} m'de başladı (en az {min_irtifa:.0f})")
        qr = (qr or "").strip()
        if not qr:
            nedenler.append("✘ QR metni boş: puan almaz (boş / yanlış bildirim hatalı sayılabilir)")
            seviye, gonder, puan = "kotu", False, 0
        else:
            nedenler.append(f"✔ QR metni: {qr!r}")
        gec_sinir = _ayar("KURAL_KILIT_GONDERIM_SN", 2.0)
        gecikme = simdi - bit
        if gecikme > gec_sinir:
            nedenler.append(f"⚠ Paket dalış bitiminden {gecikme:.1f} sn sonra gidiyor: en geç {gec_sinir:.0f} sn")
            seviye = "kotu" if seviye == "kotu" else "orta"
        else:
            nedenler.append(f"✔ Paket dalış bitiminden {max(gecikme, 0.0):.1f} sn sonra gidiyor (en geç "
                            f"{gec_sinir:.0f})")
        if self.kamikaze_bildirildi:
            nedenler.append("⚠ Kamikaze puanı bir kez verilir: daha önce bildirildi")
            seviye = "kotu" if seviye == "kotu" else "orta"
            gonder, puan = False, 0
        return self._kamikaze_karari(simdi, puan, seviye, gonder, nedenler, bas, bit)

    def _kamikaze_karari(self, simdi, puan, seviye, gonder, nedenler, bas, bit) -> Karar:
        ozet = (f"{'Kabul beklenir' if seviye == 'iyi' else 'Riskli'}: kamikaze → +{puan}" if gonder
                else "Gönderilmedi: kamikaze (onayla gönderilebilir)")
        karar = Karar("kamikaze", simdi, puan, seviye, gonder, ozet, nedenler, "QR",
                      bas=float(bas or 0.0), bit=float(bit or 0.0))
        self.kararlar.append(karar)
        return karar

    def son_karar(self) -> Karar | None:
        return self.kararlar[-1] if self.kararlar else None
