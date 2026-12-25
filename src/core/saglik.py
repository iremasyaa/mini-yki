import config


def _ayar(ad: str, varsayilan):
    return getattr(config, ad, varsayilan)


def _sayi(sozluk: dict, *adlar):
    for ad in adlar:
        if isinstance(sozluk, dict) and sozluk.get(ad) is not None:
            try:
                return float(sozluk[ad])
            except (TypeError, ValueError):
                return None
    return None


def ust_seviye(deger: float, esikler) -> str:
    """Büyüdükçe kötüleşen ölçü (sıcaklık, gecikme): (sarı, kırmızı) eşikleri."""
    sari, kirmizi = esikler
    return "kotu" if deger >= kirmizi else ("orta" if deger >= sari else "iyi")


def alt_seviye(deger: float, esikler) -> str:
    """Küçüldükçe kötüleşen ölçü (FPS): (sarı, kırmızı) eşiklerinin altı."""
    sari, kirmizi = esikler
    return "kotu" if deger < kirmizi else ("orta" if deger < sari else "iyi")


def kotusu(*seviyeler) -> str:
    sira = {"": 0, "iyi": 1, "orta": 2, "kotu": 3}
    return max(seviyeler, key=lambda s: sira.get(s, 0)) if seviyeler else ""


def saglik_cipleri(o: dict) -> list:
    """o: {"ucusta": bool,
           "jetson":  {"dinliyor", "veri_var", "yas" (sn | None), "hz", "saglik": {...}},
           "video":   {"acik", "fps", "yas" (sn | None)},
           "mavlink": {"bagli", "yas" (sn), "kayip" (%)},
           "sunucu":  {"bagli", "rtt_ms" (| None), "tel_yas" (sn | None)},
           "arayuz":  {"gecikme_ms"}}
    Dönüş: [(anahtar, ad, değer, seviye, ipucu)] — seviye "iyi" | "orta" | "kotu" | "" (gri)."""
    ucusta = bool(o.get("ucusta"))
    cipler = []

    j = o.get("jetson") or {}
    sg = j.get("saglik") or {}
    if not j.get("dinliyor", True):
        cipler.append(("jetson", "Jetson", "port kapalı", "kotu", "Anlık kilit portu açılamadı (başka YKİ açık?)"))
    elif not j.get("veri_var"):
        cipler.append(("jetson", "Jetson", "mesaj yok", "kotu" if ucusta else "",
                       "Jetson'dan anlık kilit mesajı gelmiyor: telemetride kilit 0 gider"))
    else:
        yas = j.get("yas") or 0.0
        gecikme = _sayi(sg, "gecikme_ms", "latency_ms")
        deger = f"{j.get('hz', 0.0):.0f} Hz" + (f" · {gecikme:.0f} ms" if gecikme is not None else "")
        fark = j.get("saat_farki")
        cipler.append(("jetson", "Jetson", deger, ust_seviye(yas, _ayar("SAGLIK_JETSON_YAS_SN", (0.6, 2.0))),
                       f"Son mesaj {yas * 1000:.0f} ms önce" +
                       (f" · Jetson'ın işleme gecikmesi {gecikme:.0f} ms" if gecikme is not None else "") +
                       (f"\nJetson saat farkı {fark:+.2f} sn (kilit zamanlarında kendiliğinden düzeltilir)"
                        if fark is not None else "")))
        sicaklik = _sayi(sg, "sicaklik", "temp", "temperature")
        kisitlama = _sayi(sg, "kisitlama", "throttled")
        if sicaklik is not None:
            seviye = ust_seviye(sicaklik, _ayar("SAGLIK_JETSON_SICAKLIK_C", (70.0, 85.0)))
            deger = f"{sicaklik:.0f}°C"
            ipucu = "Jetson sıcaklığı (tegrastats / thermal_zone)"
            if kisitlama:
                seviye, deger = "kotu", deger + " ⚠"
                ipucu += " · ISIL KISITLAMA: Jetson yavaşlıyor (fan / soğutma?)"
            ek = [f"GPU %{_sayi(sg, 'gpu'):.0f}" if _sayi(sg, "gpu") is not None else "",
                  f"CPU %{_sayi(sg, 'cpu'):.0f}" if _sayi(sg, "cpu") is not None else ""]
            ek = [e for e in ek if e]
            cipler.append(("jetson_isi", "Isı", deger, seviye, ipucu + (" · " + " · ".join(ek) if ek else "")))
        fps = _sayi(sg, "fps")
        if fps is not None:
            cipler.append(("tespit", "Tespit", f"{fps:.0f} fps",
                           alt_seviye(fps, _ayar("SAGLIK_JETSON_FPS", (18.0, 10.0))),
                           "Jetson'daki görüntü işlemenin saniyedeki kare sayısı"))

    v = o.get("video") or {}
    if not v.get("acik"):
        cipler.append(("video", "Video", "kapalı", "orta" if ucusta else "",
                       "Kamera kapalı: kilitlenme kanıt klibi çıkmaz ('Kamerayı Başlat')"))
    else:
        yas = v.get("yas")
        fps = float(v.get("fps") or 0.0)
        if yas is None or yas > 2.0:
            cipler.append(("video", "Video", "durdu" if yas is not None else "bekleniyor", "kotu",
                           f"{yas:.0f} sn'dir kare gelmiyor" if yas is not None else "Kameradan henüz kare gelmedi"))
        else:
            cipler.append(("video", "Video", f"{fps:.0f} fps", alt_seviye(fps, _ayar("SAGLIK_VIDEO_FPS", (12.0, 5.0))),
                           "Yer istasyonuna gelen görüntünün kare hızı"))

    m = o.get("mavlink") or {}
    if not m.get("bagli"):
        cipler.append(("mavlink", "MAVLink", "yok", "kotu" if ucusta else "", "Uçaktan HEARTBEAT gelmiyor"))
    else:
        yas, kayip = float(m.get("yas") or 0.0), float(m.get("kayip") or 0.0)
        seviye = kotusu(ust_seviye(yas, _ayar("SAGLIK_MAVLINK_YAS_SN", (1.5, 3.0))),
                        "kotu" if kayip >= 30 else ("orta" if kayip >= 10 else "iyi"))
        cipler.append(("mavlink", "MAVLink", f"{yas:.1f} sn" + (f" · %{kayip:.0f}" if kayip >= 1 else ""), seviye,
                       f"Son HEARTBEAT {yas:.1f} sn önce · paket kaybı %{kayip:.0f}"))

    s = o.get("sunucu") or {}
    if not s.get("bagli"):
        cipler.append(("sunucu", "Sunucu", "yok", "", "Yarışma sunucusuna bağlı değil"))
    else:
        rtt, tel_yas = s.get("rtt_ms"), s.get("tel_yas")
        sinir = float(_ayar("KURAL_TELEMETRI_GECIKME_SN", 1.5))
        if tel_yas is not None and tel_yas > sinir:
            seviye = "kotu" if tel_yas > 5.0 else "orta"
            cipler.append(("sunucu", "Sunucu", f"{tel_yas:.0f} sn sessiz", seviye,
                           f"Son başarılı telemetri {tel_yas:.1f} sn önce: "
                           f"{_ayar('KURAL_TELEMETRI_IHRAC_SN', 10.0):.0f} sn = ihraç"))
        elif rtt is not None:
            cipler.append(("sunucu", "Sunucu", f"{rtt:.0f} ms", ust_seviye(rtt, _ayar("SAGLIK_SUNUCU_RTT_MS",
                                                                                  (300.0, 800.0))),
                           "Telemetri isteğinin gidiş-dönüş süresi"))
        else:
            cipler.append(("sunucu", "Sunucu", "giriş…", "orta", "Giriş yapılıyor / telemetri henüz gitmedi"))

    a = o.get("arayuz") or {}
    gecikme = float(a.get("gecikme_ms") or 0.0)
    cipler.append(("arayuz", "Arayüz", f"{gecikme:.0f} ms",
                   ust_seviye(gecikme, _ayar("SAGLIK_ARAYUZ_GECIKME_MS", (150.0, 500.0))),
                   "Ekran yenilemesinin son 5 sn'deki en büyük gecikmesi (bilgisayar takılıyor mu?)"))
    return cipler


def batarya_kalan_dk(gecmis, esik: float, pencere_sn: float = 120.0) -> float | None:
    """Uçuştaki batarya yüzdesinin düşüş hızından, 'esik' yüzdesine kaç dakika kaldığı.
    gecmis: [(monotonic, yüzde)] eskiden yeniye. En az 60 sn veri ve %1 düşüş yoksa None.
    Doğrusal uydurma (en küçük kareler): yüzdenin 1'lik adımlarla gelmesi tahmini oynatmasın."""
    if not gecmis:
        return None
    son_t = gecmis[-1][0]
    noktalar = [(t, y) for t, y in gecmis if son_t - t <= pencere_sn]
    if len(noktalar) < 3 or son_t - noktalar[0][0] < 60.0 or noktalar[0][1] - noktalar[-1][1] < 1:
        return None
    n = len(noktalar)
    ort_t = sum(t for t, _ in noktalar) / n
    ort_y = sum(y for _, y in noktalar) / n
    pay = sum((t - ort_t) * (y - ort_y) for t, y in noktalar)
    payda = sum((t - ort_t) ** 2 for t, _ in noktalar)
    if payda <= 0:
        return None
    egim = pay / payda
    if egim >= -1e-4:
        return None
    return max(0.0, (noktalar[-1][1] - esik) / -egim / 60.0)
