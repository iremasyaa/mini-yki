import os
import queue
import socket
import time

from PySide6.QtCore import Signal
from pymavlink import mavutil

import config
from core.mavlink_worker import MavlinkWorker

IZLENEN_PARAMETRELER = ("RTL_AUTOLAND", "FS_GCS_ENABL", "FS_SHORT_ACTN", "FS_LONG_ACTN",
                        "FS_LONG_TIMEOUT", "THR_FAILSAFE")
TOPLU_OKUMA_BEKLEME_SN = 2.0
TOPLU_OKUMA_TUR = 4
TOPLU_OKUMA_EN_UZUN_SN = 90.0
TOPLU_YAZMA_AYNI_ANDA = 8
PARAM_ZAMAN_ASIMI_SN = 2.0
PARAM_DENEME = 3
LOG_PARCA = 90
LOG_LISTE_BEKLEME_SN = 3.0
LOG_DURMA_SN = 0.6
LOG_DENEME = 25
LOG_TEK_ISTEK_PARCA = 4096
LOG_BIRLESTIR_PARCA = 8
LOG_ILERLEME_ARALIK_SN = 0.25


KOPRU_KISA_AD = {"QGroundControl": "QGC", "Mission Planner": "MP"}


def _ayni_deger(a: float, b: float) -> bool:
    """Uçağın döndürdüğü değer yazdığımızla aynı mı? (float32 yuvarlaması payıyla)"""
    return abs(a - b) <= max(1e-4, abs(b) * 1e-6)

class KopruluMavlinkWorker(MavlinkWorker):
    """MavlinkWorker + MP / QGC köprüsü. kopru_acik arayüzden değiştirilir; soketler worker'ın
    kendi thread'inde açılıp kapanır (aynı thread: kilit gerekmez)."""

    dis_gorev_degisti = Signal(int, str)
    parametre_geldi = Signal(str, float)
    tum_parametreler_geldi = Signal(dict, str)
    toplu_yazma_bitti = Signal(int, list)
    parametre_yazildi = Signal(str, bool, str)
    log_listesi_geldi = Signal(list, str)
    log_ilerleme = Signal(int, int, int)
    log_indirildi = Signal(int, str, str)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.parametreler: dict = {}
        self._param_kuyrugu: "queue.Queue" = queue.Queue()
        self._param_bekleyen: dict = {}
        self._toplu_okuma = None
        self._toplu_yazma = None
        self._gorev_imza = None
        self._imza_tazele = False
        self.kopru_acik = False
        self.kopru_ozet = ""
        self._kopru: list = []
        self._kopru_ozet_zamani = 0.0
        self._log_kuyrugu: "queue.Queue" = queue.Queue()
        self._log_liste = None
        self._log_indirme = None

    def kopru_ayarla(self, acik: bool):
        self.kopru_acik = bool(acik)

    def parametre_iste(self, ad: str):
        """Arayüzden: parametreyi uçaktan oku (sonuç parametre_geldi sinyaliyle)."""
        self._param_kuyrugu.put((str(ad), None))

    def tum_parametreleri_iste(self):
        """Arayüzden: uçaktaki bütün parametreleri oku (sonuç tum_parametreler_geldi)."""
        self._param_kuyrugu.put(("*hepsi", None))

    def parametreleri_yaz(self, degerler: dict):
        """Arayüzden: {ad: değer} uçağa yaz (sonuç toplu_yazma_bitti). Uçuşta çağrılmamalı."""
        self._param_kuyrugu.put(("*yaz", dict(degerler)))

    def parametre_ayarla(self, ad: str, deger: float):
        """Arayüzden: parametreyi yaz. Uçak kaydedip PARAM_VALUE ile aynı değeri döndürünce
        parametre_yazildi(ad, True, ...) gelir; 3 denemede olmazsa (ad, False, sebep)."""
        self._param_kuyrugu.put((str(ad), float(deger)))

    def log_listesi_iste(self):
        self._log_kuyrugu.put(("liste",))

    def log_indir(self, numara: int, boyut: int, yol: str):
        """Logu indir ve 'yol'a yaz (sonuç log_indirildi). Aynı anda tek indirme olur."""
        self._log_kuyrugu.put(("indir", int(numara), int(boyut), str(yol)))

    def log_iptal(self):
        self._log_kuyrugu.put(("iptal",))

    def log_indiriliyor_mu(self) -> bool:
        return self._log_indirme is not None

    def kopru_durumlari(self) -> list:
        """[(ad, baglı_mı)] — son 5 sn içinde o programdan mesaj geldiyse bağlı."""
        simdi = time.monotonic()
        return [(h["ad"], simdi - h["son_gelen"] < 5.0) for h in self._kopru]

    def _mesaji_isle(self, mesaj):
        try:
            self._gorev_degisti_mi(mesaj)
        except Exception:
            pass
        try:
            self._ek_mesaj_isle(mesaj)
        except Exception:
            pass
        if self._kopru:
            try:
                tur = mesaj.get_type()
                veri = mesaj.get_msgbuf() if tur != "BAD_DATA" else None
            except Exception:
                veri = None
            if veri:
                for h in self._kopru:
                    try:
                        h["soket"].sendto(bytes(veri), h["adres"])
                    except OSError:
                        pass
        super()._mesaji_isle(mesaj)

    def _komut_kuyrugunu_isle(self):
        self._kopru_pompala()
        self._parametreleri_isle()
        self._loglari_isle()
        super()._komut_kuyrugunu_isle()

    def _ek_mesaj_isle(self, mesaj):
        tur = mesaj.get_type()
        if tur == "LOG_DATA":
            self._log_verisi(mesaj)
            return
        if tur == "LOG_ENTRY":
            self._log_kaydi(mesaj)
            return
        if tur == "PARAM_VALUE":
            ad = getattr(mesaj, "param_id", "")
            if isinstance(ad, (bytes, bytearray)):
                ad = bytes(ad).decode("ascii", "ignore")
            ad = str(ad).split("\x00")[0].strip()
            deger = float(mesaj.param_value)
            t = self._toplu_okuma
            if t is not None and ad:
                t["degerler"][ad] = deger
                sira = int(getattr(mesaj, "param_index", -1))
                if 0 <= sira < 65535:
                    t["siralar"].add(sira)
                sayi = int(getattr(mesaj, "param_count", 0) or 0)
                if sayi > 0:
                    t["sayi"] = sayi
                t["son"] = time.monotonic()
            b = self._param_bekleyen.get(ad)
            if ad not in IZLENEN_PARAMETRELER and b is None:
                return
            if ad in IZLENEN_PARAMETRELER:
                self.parametreler[ad] = deger
            if b is not None:
                if b["yaz"] is None:
                    del self._param_bekleyen[ad]
                elif _ayni_deger(deger, b["yaz"]):
                    del self._param_bekleyen[ad]
                    if b.get("toplu"):
                        self._toplu_yazma["tamam"] += 1
                    else:
                        self.parametre_yazildi.emit(ad, True, f"{ad} = {deger:g} (uçak kaydetti)")
                else:
                    b["gelen"] = deger
            if ad in IZLENEN_PARAMETRELER:
                self.parametre_geldi.emit(ad, deger)
        elif tur == "STATUSTEXT":
            metin = str(getattr(mesaj, "text", "")).strip()
            if metin.lower().startswith("arm:"):
                sebep = metin[4:].strip()
                if sebep:
                    with self._kilit:
                        self._prearm[sebep] = time.monotonic()
                        self._veri.prearm_mesajlari = tuple(sorted(self._prearm, key=self._prearm.get,
                                                                   reverse=True))

    def _parametreleri_isle(self):
        if self._baglanti is None:
            return
        while True:
            try:
                ad, deger = self._param_kuyrugu.get_nowait()
            except queue.Empty:
                break
            if ad == "*hepsi":
                self._toplu_okumayi_baslat()
                continue
            if ad == "*yaz":
                self._toplu_yazmayi_baslat(deger)
                continue
            self._param_bekleyen[ad] = {"yaz": deger, "zaman": -1e9, "deneme": 0}
        self._toplu_okumayi_surdur()
        if not self._param_bekleyen:
            self._toplu_yazmayi_bitir()
            return
        simdi = time.monotonic()
        yolda = sum(1 for b in self._param_bekleyen.values()
                    if b.get("toplu") and b["deneme"] > 0 and simdi - b["zaman"] < PARAM_ZAMAN_ASIMI_SN)
        for ad, b in list(self._param_bekleyen.items()):
            if simdi - b["zaman"] < PARAM_ZAMAN_ASIMI_SN:
                continue
            if b["deneme"] >= PARAM_DENEME:
                del self._param_bekleyen[ad]
                simdiki = self.parametreler.get(ad)
                if b.get("toplu"):
                    sebep = (f"uçak değeri kabul etmedi (şu an {b['gelen']:g})" if "gelen" in b
                             else "uçak cevap vermedi")
                    self._toplu_yazma["hatalar"].append((ad, sebep))
                elif b["yaz"] is None:
                    self._kayit("bilgi", f"{ad} parametresi okunamadı (uçakta yok ya da cevap vermedi)")
                else:
                    self.parametre_yazildi.emit(ad, False, "uçak cevap vermedi" if simdiki is None
                                                else f"uçak değeri değiştirmedi (şu an {simdiki:g})")
                continue
            if b.get("toplu"):
                if b["deneme"] == 0 and yolda >= TOPLU_YAZMA_AYNI_ANDA:
                    continue
                if b["deneme"] == 0:
                    yolda += 1
            b["deneme"] += 1
            b["zaman"] = simdi
            isim = ad.encode("ascii")
            hedef = (self._baglanti.target_system, self._baglanti.target_component)
            if b["yaz"] is None:
                self._baglanti.mav.param_request_read_send(*hedef, isim, -1)
            else:
                tip = getattr(mavutil.mavlink, "MAV_PARAM_TYPE_INT8", 2)
                self._baglanti.mav.param_set_send(*hedef, isim, float(b["yaz"]), tip)
                if b["deneme"] == 1 and not b.get("toplu"):
                    self._kayit("bilgi", f"Parametre gönderildi: {ad} = {b['yaz']:g}")
        self._toplu_yazmayi_bitir()

    def _toplu_okumayi_baslat(self):
        simdi = time.monotonic()
        self._toplu_okuma = {"degerler": {}, "siralar": set(), "sayi": 0, "basla": simdi, "son": simdi, "tur": 0}
        self._baglanti.mav.param_request_list_send(self._baglanti.target_system, self._baglanti.target_component)
        self._kayit("bilgi", "Uçağın bütün parametreleri okunuyor")

    def _toplu_okumayi_surdur(self):
        t = self._toplu_okuma
        if t is None:
            return
        simdi = time.monotonic()
        if t["sayi"] and len(t["siralar"]) >= t["sayi"]:
            self._toplu_okuma = None
            self.tum_parametreler_geldi.emit(dict(t["degerler"]), f"{len(t['degerler'])} parametre okundu")
            return
        if simdi - t["basla"] > TOPLU_OKUMA_EN_UZUN_SN or (t["tur"] >= TOPLU_OKUMA_TUR
                                                            and simdi - t["son"] > TOPLU_OKUMA_BEKLEME_SN):
            self._toplu_okuma = None
            if not t["degerler"]:
                self.tum_parametreler_geldi.emit({}, "uçak parametre göndermedi")
            else:
                eksik = t["sayi"] - len(t["siralar"]) if t["sayi"] else 0
                self.tum_parametreler_geldi.emit({}, f"{len(t['degerler'])} / {t['sayi'] or '?'} parametre geldi, "
                                                     f"{eksik} eksik: yedek güvenilir olmaz, yeniden deneyin")
            return
        if simdi - t["son"] < TOPLU_OKUMA_BEKLEME_SN:
            return
        t["tur"] += 1
        t["son"] = simdi
        hedef = (self._baglanti.target_system, self._baglanti.target_component)
        if not t["sayi"]:
            self._baglanti.mav.param_request_list_send(*hedef)
            return
        eksikler = [i for i in range(t["sayi"]) if i not in t["siralar"]][:40]
        for i in eksikler:
            self._baglanti.mav.param_request_read_send(*hedef, b"", i)

    def _toplu_yazmayi_baslat(self, degerler: dict):
        self._toplu_yazma = {"tamam": 0, "hatalar": []}
        for ad, deger in degerler.items():
            self._param_bekleyen[str(ad)] = {"yaz": float(deger), "zaman": -1e9, "deneme": 0, "toplu": True}
        self._kayit("bilgi", f"{len(degerler)} parametre uçağa yazılıyor")

    def _toplu_yazmayi_bitir(self):
        y = self._toplu_yazma
        if y is None or any(b.get("toplu") for b in self._param_bekleyen.values()):
            return
        self._toplu_yazma = None
        self.toplu_yazma_bitti.emit(y["tamam"], list(y["hatalar"]))

    def _loglari_isle(self):
        while True:
            try:
                istek = self._log_kuyrugu.get_nowait()
            except queue.Empty:
                break
            if istek[0] == "iptal":
                self._log_indirmeyi_bitir("iptal edildi")
            elif self._baglanti is None:
                if istek[0] == "liste":
                    self.log_listesi_geldi.emit([], "uçağa bağlı değil")
                else:
                    self.log_indirildi.emit(istek[1], "", "uçağa bağlı değil")
            elif istek[0] == "liste":
                if self._log_indirme is not None:
                    self.log_listesi_geldi.emit([], "bir log indiriliyor: önce bitmesini bekleyin ya da iptal edin")
                    continue
                self._log_liste = {"kayitlar": {}, "sayi": None, "son": time.monotonic(), "tur": 0}
                self._baglanti.mav.log_request_list_send(self._baglanti.target_system,
                                                         self._baglanti.target_component, 0, 0xFFFF)
            elif istek[0] == "indir":
                self._log_indirmeyi_baslat(*istek[1:])
        if self._baglanti is None:
            return
        simdi = time.monotonic()
        lst = self._log_liste
        if lst is not None and simdi - lst["son"] > LOG_LISTE_BEKLEME_SN:
            if lst["sayi"] is None and lst["tur"] < 1 and not lst["kayitlar"]:
                lst["tur"] += 1
                lst["son"] = simdi
                self._baglanti.mav.log_request_list_send(self._baglanti.target_system,
                                                         self._baglanti.target_component, 0, 0xFFFF)
            else:
                self._log_listesini_bitir()
        self._log_indirmeyi_surdur(simdi)

    def _log_kaydi(self, mesaj):
        lst = self._log_liste
        if lst is None:
            return
        lst["son"] = time.monotonic()
        sayi = int(getattr(mesaj, "num_logs", 0) or 0)
        lst["sayi"] = sayi
        if sayi == 0:
            self._log_listesini_bitir()
            return
        numara = int(mesaj.id)
        lst["kayitlar"][numara] = (numara, int(mesaj.time_utc), int(mesaj.size))
        if len(lst["kayitlar"]) >= sayi:
            self._log_listesini_bitir()

    def _log_listesini_bitir(self):
        lst, self._log_liste = self._log_liste, None
        if lst is None:
            return
        kayitlar = sorted(lst["kayitlar"].values())
        if lst["sayi"] == 0:
            self.log_listesi_geldi.emit([], "uçakta log yok")
        elif not kayitlar:
            self.log_listesi_geldi.emit([], "uçak cevap vermedi")
        elif lst["sayi"] is not None and len(kayitlar) < lst["sayi"]:
            self.log_listesi_geldi.emit(kayitlar, f"{lst['sayi']} logdan {len(kayitlar)} tanesinin bilgisi geldi")
        else:
            self.log_listesi_geldi.emit(kayitlar, "")

    def _log_indirmeyi_baslat(self, numara: int, boyut: int, yol: str):
        if self._log_indirme is not None:
            self.log_indirildi.emit(numara, "", "başka bir log indiriliyor")
            return
        if boyut <= 0:
            self.log_indirildi.emit(numara, "", "log boş (0 bayt)")
            return
        parca = (boyut + LOG_PARCA - 1) // LOG_PARCA
        simdi = time.monotonic()
        self._log_indirme = {"numara": numara, "boyut": boyut, "yol": yol, "veri": bytearray(boyut),
                             "gelen": bytearray(parca), "gelen_sayi": 0, "parca": parca, "son_veri": simdi,
                             "son_istek": simdi, "deneme": 0, "ilerleme_zamani": 0.0, "basla": simdi,
                             "istek": (0, parca), "istek_eksik": parca}
        self._log_iste(0, parca)
        self._kayit("bilgi", f"Uçak logu {numara} indiriliyor ({boyut / 1024:.0f} KB)")

    def _log_iste(self, ilk_parca: int, parca_sayisi: int):
        d = self._log_indirme
        d["istek"] = (ilk_parca, ilk_parca + parca_sayisi)
        d["istek_eksik"] = sum(1 for i in range(ilk_parca, ilk_parca + parca_sayisi) if not d["gelen"][i])
        ofs = ilk_parca * LOG_PARCA
        adet = min(parca_sayisi * LOG_PARCA, d["boyut"] - ofs)
        d["son_istek"] = time.monotonic()
        self._baglanti.mav.log_request_data_send(self._baglanti.target_system, self._baglanti.target_component,
                                                 d["numara"], ofs, adet)

    def _log_verisi(self, mesaj):
        d = self._log_indirme
        if d is None or int(mesaj.id) != d["numara"]:
            return
        adet = int(mesaj.count)
        ofs = int(mesaj.ofs)
        if adet <= 0 or ofs >= d["boyut"]:
            return
        adet = min(adet, d["boyut"] - ofs, LOG_PARCA)
        veri = bytes(mesaj.data[:adet]) if not isinstance(mesaj.data, (bytes, bytearray)) else bytes(mesaj.data)[:adet]
        d["veri"][ofs:ofs + adet] = veri
        d["son_veri"] = time.monotonic()
        ilk = (ofs + LOG_PARCA - 1) // LOG_PARCA
        son = (ofs + adet) // LOG_PARCA if ofs + adet < d["boyut"] else d["parca"]
        istek_ilk, istek_son = d["istek"]
        for i in range(ilk, son):
            if not d["gelen"][i]:
                d["gelen"][i] = 1
                d["gelen_sayi"] += 1
                d["deneme"] = 0
                if istek_ilk <= i < istek_son:
                    d["istek_eksik"] -= 1
        if d["gelen_sayi"] >= d["parca"]:
            self._log_indirmeyi_bitir("")
        elif d["istek_eksik"] <= 0:
            self._eksikleri_iste()

    def _log_indirmeyi_surdur(self, simdi: float):
        d = self._log_indirme
        if d is None:
            return
        if simdi - d["ilerleme_zamani"] >= LOG_ILERLEME_ARALIK_SN:
            d["ilerleme_zamani"] = simdi
            self.log_ilerleme.emit(d["numara"], min(d["boyut"], d["gelen_sayi"] * LOG_PARCA), d["boyut"])
        if simdi - d["son_veri"] < LOG_DURMA_SN or simdi - d["son_istek"] < LOG_DURMA_SN:
            return
        d["deneme"] += 1
        if d["deneme"] > LOG_DENEME:
            self._log_indirmeyi_bitir("uçak cevap vermiyor (bağlantıyı kontrol edin)")
            return
        self._eksikleri_iste()

    def _eksikleri_iste(self):
        """İlk eksik parçadan başlayan aralığı iste. Aradaki gelmiş parça sayısı
        LOG_BIRLESTIR_PARCA'yı geçmeyen eksikler aynı isteğe katılır."""
        d = self._log_indirme
        gelen = d["gelen"]
        try:
            ilk = gelen.index(0)
        except ValueError:
            self._log_indirmeyi_bitir("")
            return
        son = ilk + 1
        i = son
        sinir = min(d["parca"], ilk + LOG_TEK_ISTEK_PARCA)
        while i < sinir:
            if not gelen[i]:
                son = i + 1
                i += 1
                continue
            sonraki = gelen.find(0, i, min(sinir, i + LOG_BIRLESTIR_PARCA + 1))
            if sonraki < 0:
                break
            i = sonraki
        self._log_iste(ilk, son - ilk)

    def _log_indirmeyi_bitir(self, hata: str):
        d, self._log_indirme = self._log_indirme, None
        if d is None:
            return
        if self._baglanti is not None:
            try:
                self._baglanti.mav.log_request_end_send(self._baglanti.target_system, self._baglanti.target_component)
            except Exception:
                pass
        if hata:
            self._kayit("uyari", f"Uçak logu {d['numara']} indirilemedi: {hata}")
            self.log_indirildi.emit(d["numara"], "", hata)
            return
        try:
            klasor = os.path.dirname(d["yol"])
            if klasor:
                os.makedirs(klasor, exist_ok=True)
            gecici = d["yol"] + ".yarim"
            with open(gecici, "wb") as f:
                f.write(d["veri"])
            os.replace(gecici, d["yol"])
        except OSError as hata_:
            self.log_indirildi.emit(d["numara"], "", f"dosya yazılamadı: {hata_}")
            return
        sure = time.monotonic() - d["basla"]
        self._kayit("basari", f"Uçak logu {d['numara']} indirildi: {d['yol']} "
                              f"({d['boyut'] / 1024:.0f} KB, {sure:.0f} sn)")
        self.log_indirildi.emit(d["numara"], d["yol"], "")

    def _gorev_degisti_mi(self, mesaj):
        """MP / QGC rota ya da sınır yükledi mi? (açıklama dosyanın başında)"""
        if getattr(self, "_rota", None) is not None:
            self._imza_tazele = True
            self._kendi_aktarim_zamani = time.monotonic()
            return
        tur = mesaj.get_type()
        if tur == "MISSION_ACK":
            if int(getattr(mesaj, "type", -1)) == 0:
                tip = int(getattr(mesaj, "mission_type", 0) or 0)
                if tip in (0, 1):
                    self._imza_tazele = True
                    self.dis_gorev_degisti.emit(tip, "köprü")
        elif tur == "MISSION_CURRENT":
            kimlik = int(getattr(mesaj, "mission_id", 0) or 0)
            sayi = int(getattr(mesaj, "total", 0) or 0)
            if sayi == 65535:
                sayi = 0
            imza = (kimlik, sayi)
            if imza == (0, 0) and self._gorev_imza is None:
                return
            if self._gorev_imza is None or self._imza_tazele:
                self._gorev_imza = imza
                self._imza_tazele = False
            elif imza != self._gorev_imza:
                self._gorev_imza = imza
                self.dis_gorev_degisti.emit(0, "uçak")
        elif tur == "STATUSTEXT":
            if "flight plan received" in str(getattr(mesaj, "text", "")).lower() \
                    and time.monotonic() - getattr(self, "_kendi_aktarim_zamani", -1e9) > 3.0:
                self.dis_gorev_degisti.emit(0, "uçak")

    def _kopru_pompala(self):
        if self.kopru_acik and not self._kopru:
            self._kopru_ac()
        elif not self.kopru_acik and self._kopru:
            self._kopru_kapat()
        for h in self._kopru:
            for _ in range(100):
                try:
                    veri, _adres = h["soket"].recvfrom(65535)
                except (BlockingIOError, InterruptedError):
                    break
                except OSError:
                    break
                h["son_gelen"] = time.monotonic()
                if self._baglanti is not None and veri:
                    try:
                        self._baglanti.write(veri)
                    except Exception:
                        pass
        simdi = time.monotonic()
        if self._kopru and simdi - self._kopru_ozet_zamani > 1.0:
            self._kopru_ozet_zamani = simdi
            self.kopru_ozet = " · ".join(f"{ad} {'✓' if bagli else '–'}" for ad, bagli in self.kopru_durumlari())

    def _kopru_ac(self):
        for host, port, ad in config.KOPRU_HEDEFLERI:
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.setblocking(False)
                s.bind(("0.0.0.0", 0))
            except OSError as hata:
                self._kayit("uyari", f"Köprü soketi açılamadı ({ad}): {hata}")
                continue
            self._kopru.append({"soket": s, "adres": (host, int(port)), "ad": ad, "son_gelen": -1e9})
        if self._kopru:
            hedefler = " · ".join(f"{KOPRU_KISA_AD.get(h['ad'], h['ad'])} {h['adres'][1]}" for h in self._kopru)
            self._kayit("basari", f"MP / QGC köprüsü açık · {hedefler}")

    def _kopru_kapat(self):
        for h in self._kopru:
            try:
                h["soket"].close()
            except OSError:
                pass
        self._kopru = []
        self.kopru_ozet = ""
        self._kayit("bilgi", "MP / QGC köprüsü kapatıldı")

    def _baglantiyi_kapat(self):
        super()._baglantiyi_kapat()
        if self._kopru and not self._calisiyor:
            self._kopru_kapat()
