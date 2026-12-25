import html
import json
import os
import re
import subprocess
import sys
import time

WINDOWS = sys.platform == "win32"
ADLAR = {"QGC": "QGroundControl", "MP": "Mission Planner"}
ISLEMLER = {"QGC": "QGroundControl.exe", "MP": "MissionPlanner.exe"}
QGC_PORTU, MP_PORTU = 14550, 14551


def _adaylar(ad: str) -> list:
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    yerel = os.environ.get("LOCALAPPDATA", "")
    if ad == "QGC":
        kok = [os.path.join(pf, "QGroundControl")] + ([os.path.join(yerel, "Programs", "QGroundControl")] if yerel else [])
        return [os.path.join(k, alt, "QGroundControl.exe") for k in kok for alt in ("bin", "")]
    return [os.path.join(k, "Mission Planner", "MissionPlanner.exe") for k in (pf86, pf)]


def exe_bul(ad: str):
    """Kurulu programın yolu (yoksa None). config.QGC_YOLU / MP_YOLU doluysa önce o."""
    try:
        import config
        ozel = getattr(config, f"{ad}_YOLU", "")
    except ImportError:
        ozel = ""
    for yol in ([ozel] if ozel else []) + _adaylar(ad):
        if yol and os.path.isfile(yol):
            return yol
    return None


def _gizli_calistir(komut: list) -> str:
    bayrak = 0x08000000 if WINDOWS else 0
    try:
        sonuc = subprocess.run(komut, capture_output=True, timeout=6, creationflags=bayrak)
    except (OSError, subprocess.SubprocessError):
        return ""
    return sonuc.stdout.decode("utf-8", "replace") if sonuc.stdout else ""


def pidler(ad: str) -> list:
    """Programın çalışan süreç numaraları (Windows dışında hep boş)."""
    if not WINDOWS:
        return []
    cikti = _gizli_calistir(["tasklist", "/FI", f"IMAGENAME eq {ISLEMLER[ad]}", "/FO", "CSV", "/NH"])
    sonuc = []
    for satir in cikti.splitlines():
        parca = [p.strip('"') for p in satir.split('","')]
        if len(parca) >= 2 and parca[0].lower() == ISLEMLER[ad].lower() and parca[1].strip('"').isdigit():
            sonuc.append(int(parca[1].strip('"')))
    return sonuc


def calisiyor_mu(ad: str) -> bool:
    return bool(pidler(ad))


def udp_dinleyenler(port: int) -> set:
    """Bu bilgisayarda UDP portunu dinleyen süreçlerin numaraları (netstat; Windows dışında boş).
    Portu kendimiz bağlayıp denemiyoruz: o an açılmakta olan QGC portu alamayabilirdi."""
    if not WINDOWS:
        return set()
    sonuc = set()
    for satir in _gizli_calistir(["netstat", "-ano", "-p", "UDP"]).splitlines():
        parca = satir.split()
        if len(parca) >= 4 and parca[0].upper() == "UDP" and parca[1].endswith(f":{port}") and parca[-1].isdigit():
            sonuc.add(int(parca[-1]))
    return sonuc


def belgeler_klasoru() -> str:
    if WINDOWS:
        try:
            import ctypes
            yol = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, yol) == 0:
                return yol.value
        except (AttributeError, OSError):
            pass
    return os.path.join(os.path.expanduser("~"), "Documents")


def mp_ayar_dosyasi() -> str:
    return os.path.join(belgeler_klasoru(), "Mission Planner", "config.xml")


def _mavlink_mi(oge: dict) -> bool:
    return str(oge.get("Format", "")).lower() in ("0", "mavlink")


def _udp_mu(oge: dict) -> bool:
    return str(oge.get("Protocol", "")).lower() in ("1", "udp")


def mp_ayarini_duzelt(yol: str = None) -> tuple:
    """(değişti_mi, açıklama). MP AÇIKKEN ÇAĞRILMAMALI: MP kapanırken dosyayı yeniden yazar."""
    yol = yol or mp_ayar_dosyasi()
    if not os.path.isfile(yol):
        return False, "Mission Planner ayar dosyası henüz yok (ilk açılışta oluşur)"
    try:
        with open(yol, "r", encoding="utf-8-sig") as f:
            metin = f.read()
    except (OSError, UnicodeDecodeError) as hata:
        return False, f"Mission Planner ayar dosyası okunamadı: {hata}"
    m = re.search(r"<AutoConnect>(.*?)</AutoConnect>", metin, re.S)
    if not m:
        return False, "Mission Planner ayarlarında AutoConnect yok (ilk açılışta oluşur)"
    try:
        liste = json.loads(html.unescape(m.group(1)))
    except ValueError:
        return False, "Mission Planner AutoConnect ayarı okunamadı: dokunulmadı"
    if not isinstance(liste, list):
        return False, "Mission Planner AutoConnect ayarı beklenen biçimde değil: dokunulmadı"
    def mavlink_udp(port):
        return [o for o in liste if isinstance(o, dict) and o.get("Port") == port and _mavlink_mi(o) and _udp_mu(o)]
    mp_ogeleri, qgc_ogeleri = mavlink_udp(MP_PORTU), mavlink_udp(QGC_PORTU)
    if not mp_ogeleri:
        return False, "Mission Planner ayarlarında 14551 dinleyicisi yok: dokunulmadı"
    degisti = False
    for oge in mp_ogeleri:
        if oge.get("Enabled") is not True:
            oge["Enabled"] = True
            degisti = True
    for oge in qgc_ogeleri:
        if oge.get("Enabled") is True:
            oge["Enabled"] = False
            degisti = True
    if not degisti:
        return False, "Mission Planner zaten yalnız 14551'den bağlanıyor"
    yeni = html.escape(json.dumps(liste, ensure_ascii=False, separators=(",", ":")), quote=False)
    metin = metin[:m.start(1)] + yeni + metin[m.end(1):]
    try:
        yedek = yol + ".ares_yedek"
        if not os.path.exists(yedek):
            with open(yol, "rb") as kaynak, open(yedek, "wb") as hedef:
                hedef.write(kaynak.read())
        gecici = yol + ".ares_gecici"
        with open(gecici, "w", encoding="utf-8") as f:
            f.write(metin)
        os.replace(gecici, yol)
    except OSError as hata:
        return False, f"Mission Planner ayar dosyası yazılamadı: {hata}"
    return True, "Mission Planner'ın 14550 dinleyicisi kapatıldı (QGC ile çakışmasın); MP 14551'den bağlanır"


def baslat(ad: str) -> tuple:
    """(başarılı, açıklama). Zaten açıksa yeniden açmaz."""
    if calisiyor_mu(ad):
        return True, f"{ADLAR[ad]} zaten açık"
    exe = exe_bul(ad)
    if exe is None:
        return False, f"{ADLAR[ad]} kurulu bulunamadı (config.py → {ad}_YOLU ile yolu verebilirsiniz)"
    if ad == "MP":
        _degisti, aciklama = mp_ayarini_duzelt()
    else:
        aciklama = ""
    bayrak = (0x00000008 | 0x00000200) if WINDOWS else 0
    try:
        subprocess.Popen([exe], cwd=os.path.dirname(exe), creationflags=bayrak, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as hata:
        return False, f"{ADLAR[ad]} açılamadı: {hata}"
    return True, f"{ADLAR[ad]} açılıyor" + (f" · {aciklama}" if aciklama else "")


def one_getir(ad: str) -> bool:
    """Açık programın penceresini öne getir (küçültülmüşse geri aç). Windows dışında False."""
    if not WINDOWS:
        return False
    hedefler = set(pidler(ad))
    if not hedefler:
        return False
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        bulunan = []
        geri_cagir = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def tek(hwnd, _):
            if not user32.IsWindowVisible(hwnd) or user32.GetWindowTextLengthW(hwnd) == 0:
                return True
            if user32.GetWindow(hwnd, 4):
                return True
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in hedefler:
                bulunan.append(hwnd)
            return True

        user32.EnumWindows(geri_cagir(tek), 0)
        if not bulunan:
            return False
        hwnd = bulunan[0]
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)
        user32.SetForegroundWindow(hwnd)
        return True
    except (AttributeError, OSError):
        return False


def hepsini_ac(yaz=print, qgc_bekleme_sn: float = 20.0, qgc: bool = True) -> None:
    """Başlatıcılar için: önce QGC (14550'yi o tutsun), sonra MP. Açık olanı yeniden açmaz.
    qgc=False: yalnız MP (gerçek uçak: tek telsizden iki programın birden parametre indirmesi
    57600 baud hattı uzun süre doldurur; QGC gerekirse üst çubuktaki QGC düğmesiyle açılır)."""
    qgc_var, mp_var = (qgc and exe_bul("QGC") is not None), exe_bul("MP") is not None
    if not qgc_var and not mp_var:
        yaz("QGroundControl ve Mission Planner kurulu bulunamadı: yalnız ARES Komuta açılacak.")
        return
    mp_acik = calisiyor_mu("MP")
    if mp_var and not mp_acik:
        _d, aciklama = mp_ayarini_duzelt()
        yaz(aciklama)
    if qgc_var:
        qgc_acik = calisiyor_mu("QGC")
        if not qgc_acik and mp_acik and set(pidler("MP")) & udp_dinleyenler(QGC_PORTU):
            yaz("UYARI: Mission Planner QGroundControl'den önce açılmış ve 14550'yi tutuyor olabilir;\n"
                "       QGC veri alamazsa MP'yi kapatıp bu başlatıcıyı yeniden çalıştırın.")
        ok, aciklama = baslat("QGC")
        yaz(aciklama)
        if ok and not qgc_acik:
            bitis = time.monotonic() + (min(8.0, qgc_bekleme_sn) if mp_acik else qgc_bekleme_sn)
            yaz("QGroundControl'ün UDP 14550'yi açması bekleniyor...")
            while time.monotonic() < bitis and not set(pidler("QGC")) & udp_dinleyenler(QGC_PORTU):
                time.sleep(0.5)
            if WINDOWS and not set(pidler("QGC")) & udp_dinleyenler(QGC_PORTU):
                yaz("QGroundControl 14550'yi açmadı (QGC ayarlarında AutoConnect → UDP kapalı olabilir); devam ediliyor")
    if mp_var:
        yaz(baslat("MP")[1])
