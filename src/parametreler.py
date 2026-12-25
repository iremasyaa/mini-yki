import configparser
import os

DOSYA_ADI = "parametreler.ini"

EVET = ("evet", "e", "true", "1", "açık", "acik", "on", "yes")
HAYIR = ("hayır", "hayir", "h", "false", "0", "kapalı", "kapali", "off", "no")


AYARLAR = [
    ("takim", "numara", "TAKIM_NUMARASI", "tam", 1, 999, "hakemlerin verdiği takım numarası"),
    ("takim", "ad", "TAKIM_ADI", "metin", None, None,
     "müsabaka videosunun adında kullanılır (Türkçe harf ve boşluk kendiliğinden düzeltilir)"),

    ("sunucu", "adres", "SUNUCU_URL", "metin", None, None,
     "yarışma sunucusunun adresi, örnek: http://127.0.0.25:5000 (yarışma günü verilir)"),
    ("sunucu", "kullanici_adi", "SUNUCU_KULLANICI_ADI", "metin", None, None, "takıma verilen kullanıcı adı"),
    ("sunucu", "sifre", "SUNUCU_SIFRE", "metin", None, None, "takıma verilen şifre"),
    ("sunucu", "telemetri_hz", "KOMUTA_TELEMETRI_HZ", "sayi_bos", 1.0, 2.0,
     "sunucuya saniyede kaç telemetri: 1 ile 2 arası (şartname); boş: 1"),

    ("ftp", "acik", "FTP_ACIK", "evet_hayir", None, None, "evet: müsabaka videosu bitince kendiliğinden yüklenir"),
    ("ftp", "sunucu", "FTP_SUNUCU", "metin", None, None, "FTP sunucusunun adresi (yarışma günü verilir)"),
    ("ftp", "port", "FTP_PORT", "tam", 1, 65535, "genelde 21"),
    ("ftp", "kullanici", "FTP_KULLANICI", "metin", None, None, "takımın FTP kullanıcı adı"),
    ("ftp", "sifre", "FTP_SIFRE", "metin", None, None, "takımın FTP şifresi"),
    ("ftp", "klasor", "FTP_KLASOR", "metin", None, None, "videonun yükleneceği klasör, kök için /"),
    ("ftp", "pasif", "FTP_PASIF", "evet_hayir", None, None, "pasif mod (genelde evet)"),

    ("ucus", "en_dusuk_irtifa_m", "UCUS_MIN_IRTIFA_M", "sayi", 0.0, 1000.0,
     "hakemlerin bildirdiği en düşük uçuş irtifası (m, kalkışa göre); altı sınır ihlali"),
    ("ucus", "en_yuksek_irtifa_m", "UCUS_MAX_IRTIFA_M", "sayi", 1.0, 2000.0,
     "hakemlerin bildirdiği en yüksek uçuş irtifası (m, kalkışa göre); üstü sınır ihlali"),
    ("ucus", "musabaka_suresi_dk", "UCUS_SURE_LIMITI_SN", "dakika", 1.0, 120.0,
     "müsabaka süresi (dk); şartname 15"),

    ("batarya", "kalkis_icin_en_az_yuzde", "UCUS_ONCESI_MIN_BATARYA", "tam", 0, 100,
     "Uçuş Öncesi Kontrol'ün kalkış için istediği en az batarya"),
    ("batarya", "sari_yuzde", "BATARYA_SARI", "tam", 1, 100, "bunun altı sarı ve bip"),
    ("batarya", "kirmizi_yuzde", "BATARYA_KIRMIZI", "tam", 0, 99, "bunun altı kırmızı ve siren"),

    ("jetson", "udp_portu", "JETSON_UDP_PORTU", "tam", 1, 65535, "Jetson'ın anlık kilit mesajlarını yolladığı port"),

    ("video", "musabaka_videosu", "MUSABAKA_VIDEO_ACIK", "evet_hayir", None, None,
     "evet: ARM'dan DISARM'a müsabaka videosu kaydedilir"),
    ("video", "canli_goruntu_aktarimi", "CANLI_GORUNTU_AKTARIMI", "evet_hayir", None, None,
     "sunucuya canlı görüntü aktarılıyorsa evet (puan tahmininde +50)"),
]

BOLUM_BASLIKLARI = {
    "takim": "TAKIM",
    "sunucu": "YARIŞMA SUNUCUSU (Haberleşme Dokümanı 2026)",
    "ftp": "FTP: müsabaka videosu, müsabaka bitince 10 dk içinde",
    "ucus": "UÇUŞ SINIRLARI (hakemler sahada bildirir)",
    "batarya": "BATARYA",
    "jetson": "JETSON",
    "video": "VİDEO",
}


def _dosyaya_yaz_deger(tur: str, deger) -> str:
    if tur == "evet_hayir":
        return "evet" if deger else "hayır"
    if tur == "dakika":
        return f"{float(deger) / 60:g}"
    if deger is None:
        return ""
    if isinstance(deger, float):
        return f"{deger:g}"
    return str(deger)


def sablon(ayarlar: dict) -> str:
    """Şu anki değerlerle (ayarlar: config'in globals()'ı) açıklamalı bir parametreler.ini metni."""
    satirlar = [
        "; =============================================================================",
        ";  parametreler.ini  —  ARES Komuta yarışma günü ayarları",
        "; =============================================================================",
        ";  Not Defteri ile açıp değiştirin, kaydedin, programı yeniden açın.",
        ";  ';' ile başlayan satırlar açıklamadır. Evet / hayır ayarlarına: evet ya da hayır.",
        ";  Hatalı bir değer programı çökertmez: o ayar varsayılanında kalır ve açılışta",
        ";  Kayıt sekmesinde uyarı çıkar. Diğer (teknik) ayarlar: src\\config.py",
        "; =============================================================================",
    ]
    bolum = None
    for b, anahtar, ad, tur, _alt, _ust, aciklama in AYARLAR:
        if b != bolum:
            bolum = b
            satirlar += ["", f"; --- {BOLUM_BASLIKLARI.get(b, b.upper())} ---", f"[{b}]"]
        satirlar.append(f"; {aciklama}")
        satirlar.append(f"{anahtar} = {_dosyaya_yaz_deger(tur, ayarlar.get(ad))}")
    return "\n".join(satirlar) + "\n"


def _coz(tur: str, ham: str, alt, ust):
    """Metni türüne göre çöz. Hata: ValueError (açıklamasıyla)."""
    metin = ham.strip()
    if tur == "metin":
        return metin
    if tur == "evet_hayir":
        kucuk = metin.lower()
        if kucuk in EVET:
            return True
        if kucuk in HAYIR:
            return False
        raise ValueError("evet ya da hayır olmalı")
    if tur == "sayi_bos" and metin == "":
        return None
    try:
        if tur == "tam":
            deger = int(metin)
        else:
            deger = float(metin.replace(",", "."))
    except ValueError:
        raise ValueError("tam sayı olmalı" if tur == "tam" else "sayı olmalı") from None
    if alt is not None and deger < alt or ust is not None and deger > ust:
        raise ValueError(f"{alt:g} ile {ust:g} arasında olmalı")
    if tur == "dakika":
        saniye = deger * 60.0
        return int(saniye) if saniye == int(saniye) else saniye
    return deger


def uygula(ayarlar: dict, yol: str) -> list:
    """parametreler.ini'yi oku ve ayarlar sözlüğüne (config'in globals()'ı) yaz.
    Dönüş: [(seviye, metin)] açılışta Kayıt sekmesine yazılacak uyarılar."""
    uyarilar = []
    if not os.path.exists(yol):
        try:
            with open(yol, "w", encoding="utf-8") as f:
                f.write(sablon(ayarlar))
            uyarilar.append(("bilgi", f"{DOSYA_ADI} yoktu: varsayılan ayarlarla oluşturuldu ({yol})"))
        except OSError as hata:
            uyarilar.append(("uyari", f"{DOSYA_ADI} oluşturulamadı, varsayılan ayarlar kullanılıyor: {hata}"))
        return uyarilar
    okuyucu = configparser.ConfigParser(interpolation=None, strict=False)
    okuyucu.optionxform = str.lower
    try:
        try:
            with open(yol, encoding="utf-8-sig") as f:
                metin = f.read()
        except UnicodeDecodeError:
            with open(yol, encoding="cp1254") as f:
                metin = f.read()
        okuyucu.read_string(metin, source=yol)
    except (OSError, UnicodeDecodeError, configparser.Error) as hata:
        ilk = str(hata).splitlines()[0] if str(hata) else type(hata).__name__
        uyarilar.append(("hata", f"{DOSYA_ADI} okunamadı, varsayılan ayarlar kullanılıyor: {ilk}"))
        return uyarilar
    bilinen = set()
    yeni = {}
    for bolum, anahtar, ad, tur, alt, ust, _aciklama in AYARLAR:
        bilinen.add((bolum, anahtar))
        if not okuyucu.has_option(bolum, anahtar):
            continue
        ham = okuyucu.get(bolum, anahtar)
        try:
            yeni[ad] = _coz(tur, ham, alt, ust)
        except ValueError as hata:
            uyarilar.append(("uyari", f"{DOSYA_ADI} [{bolum}] {anahtar} = {ham.strip()!r}: {hata}; varsayılan "
                                      f"{_dosyaya_yaz_deger(tur, ayarlar.get(ad)) or 'boş'} kullanıldı"))
    en_dusuk = yeni.get("UCUS_MIN_IRTIFA_M", ayarlar.get("UCUS_MIN_IRTIFA_M"))
    en_yuksek = yeni.get("UCUS_MAX_IRTIFA_M", ayarlar.get("UCUS_MAX_IRTIFA_M"))
    if en_dusuk is not None and en_yuksek is not None and en_dusuk >= en_yuksek:
        uyarilar.append(("uyari", f"{DOSYA_ADI} [ucus]: en düşük irtifa ({en_dusuk:g}) en yüksekten ({en_yuksek:g}) "
                                  f"küçük olmalı; ikisi de varsayılanında kaldı"))
        yeni.pop("UCUS_MIN_IRTIFA_M", None)
        yeni.pop("UCUS_MAX_IRTIFA_M", None)
    sari = yeni.get("BATARYA_SARI", ayarlar.get("BATARYA_SARI"))
    kirmizi = yeni.get("BATARYA_KIRMIZI", ayarlar.get("BATARYA_KIRMIZI"))
    if sari is not None and kirmizi is not None and kirmizi >= sari:
        uyarilar.append(("uyari", f"{DOSYA_ADI} [batarya]: kırmızı ({kirmizi}) sarıdan ({sari}) küçük olmalı; "
                                  f"ikisi de varsayılanında kaldı"))
        yeni.pop("BATARYA_SARI", None)
        yeni.pop("BATARYA_KIRMIZI", None)
    for bolum in okuyucu.sections():
        for anahtar in okuyucu.options(bolum):
            if (bolum, anahtar) not in bilinen:
                uyarilar.append(("uyari", f"{DOSYA_ADI} [{bolum}] {anahtar}: bilinmeyen ayar, kullanılmadı "
                                          f"(yazım hatası olabilir)"))
    ayarlar.update(yeni)
    return uyarilar
