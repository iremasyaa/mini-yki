import os
import time

from PySide6.QtCore import QObject, QSettings, QTimer, QUrl
from PySide6.QtWidgets import QApplication

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QSoundEffect
    MULTIMEDIA_VAR = True
except ImportError:
    MULTIMEDIA_VAR = False

SES_KLASORU = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sesler")
MUZIK_MODLARI = ("kapali", "surekli", "alarm")


class SesYoneticisi(QObject):

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ayarlar = QSettings("ARES", "MiniYKI")
        self.alarm_acik: bool = bool(self._ayarlar.value("ses/alarm", True, type=bool))
        self.muzik_modu: str = str(self._ayarlar.value("ses/muzik_modu", "kapali"))
        if self.muzik_modu not in MUZIK_MODLARI:
            self.muzik_modu = "kapali"
        self.muzik_dosyasi: str = str(self._ayarlar.value("ses/muzik_dosyasi", "") or "")
        self.acilista: bool = bool(self._ayarlar.value("ses/acilista", False, type=bool))
        self._acilis_caliyor = False
        self._son_calma: dict = {}
        self._kirmizi = False

        self._efektler = {}
        self._oynatici = None
        if MULTIMEDIA_VAR:
            for ad in ("kirmizi_alarm", "uyari"):
                efekt = QSoundEffect(self)
                efekt.setSource(QUrl.fromLocalFile(os.path.join(SES_KLASORU, ad + ".wav")))
                efekt.setVolume(0.8)
                self._efektler[ad] = efekt
            self._cikis = QAudioOutput(self)
            self._cikis.setVolume(0.35)
            self._oynatici = QMediaPlayer(self)
            self._oynatici.setAudioOutput(self._cikis)
            self._oynatici.setLoops(QMediaPlayer.Loops.Infinite)
            if self.muzik_dosyasi:
                self._oynatici.setSource(QUrl.fromLocalFile(self.muzik_dosyasi))

        self._susturucu = QTimer(self)
        self._susturucu.setSingleShot(True)
        self._susturucu.setInterval(5000)
        self._susturucu.timeout.connect(self._muzigi_durdur_alarm)
        if self._oynatici is not None:
            self._oynatici.mediaStatusChanged.connect(self._medya_durumu)
        self._muzigi_uygula()
        if self.acilista and self.muzik_dosyasi:
            QTimer.singleShot(500, self.acilis_muzigi)

    def alarm(self, seviye: str = "kotu"):
        """Kırmızı ("kotu") için siren, sarı ("orta") için bip. 3 sn içinde tekrar çalmaz."""
        if not self.alarm_acik:
            return
        ad = "kirmizi_alarm" if seviye == "kotu" else "uyari"
        simdi = time.monotonic()
        if simdi - self._son_calma.get(ad, -1e9) < 3.0:
            return
        self._son_calma[ad] = simdi
        efekt = self._efektler.get(ad)
        if efekt is not None and efekt.isLoaded():
            efekt.play()
        else:
            QApplication.beep()

    def dene(self):
        """Menüdeki "Alarm sesini dene": bekleme süresine takılmadan çal."""
        self._son_calma.clear()
        self.alarm("kotu")

    def alarm_ayarla(self, acik: bool):
        self.alarm_acik = acik
        self._ayarlar.setValue("ses/alarm", acik)

    @property
    def muzik_kullanilabilir(self) -> bool:
        return self._oynatici is not None

    def muzik_dosyasi_ayarla(self, yol: str):
        self.muzik_dosyasi = yol
        self._ayarlar.setValue("ses/muzik_dosyasi", yol)
        if self._oynatici is not None:
            self._oynatici.stop()
            self._oynatici.setSource(QUrl.fromLocalFile(yol))
        self._muzigi_uygula()

    def muzik_modu_ayarla(self, mod: str):
        self.muzik_modu = mod if mod in MUZIK_MODLARI else "kapali"
        self._ayarlar.setValue("ses/muzik_modu", self.muzik_modu)
        self._muzigi_uygula()

    def acilista_ayarla(self, acik: bool):
        self.acilista = acik
        self._ayarlar.setValue("ses/acilista", acik)

    def acilis_muzigi(self):
        """Program açılınca parçayı BİR KEZ baştan sona çal (mod "sürekli" ise döngüde devam eder)."""
        if self._oynatici is None or not self.muzik_dosyasi:
            return
        self._acilis_caliyor = True
        self._oynatici.setLoops(QMediaPlayer.Loops.Infinite if self.muzik_modu == "surekli"
                                else QMediaPlayer.Loops.Once)
        self._oynatici.setPosition(0)
        self._oynatici.play()

    def durdur(self):
        """Menüdeki "■ Müziği durdur": o an çalan müziği sustur (ayarları değiştirmez)."""
        self._acilis_caliyor = False
        if self._oynatici is not None:
            self._oynatici.stop()

    def _medya_durumu(self, durum):
        if durum == QMediaPlayer.MediaStatus.EndOfMedia and self._acilis_caliyor:
            self._acilis_caliyor = False
            self._oynatici.setLoops(QMediaPlayer.Loops.Infinite)

    def kirmizi_durum(self, kirmizi: bool):
        """Ana pencere her uyarı güncellemesinde çağırır: haritada kırmızı bant var mı?"""
        if kirmizi == self._kirmizi:
            return
        self._kirmizi = kirmizi
        if kirmizi:
            self._susturucu.stop()
            self._muzigi_uygula()
        elif self.muzik_modu == "alarm":
            self._susturucu.start()

    def _muzigi_uygula(self):
        if self._oynatici is None or not self.muzik_dosyasi:
            return
        calmali = self.muzik_modu == "surekli" or (self.muzik_modu == "alarm" and self._kirmizi)
        caliyor = self._oynatici.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        if calmali and not caliyor:
            self._oynatici.play()
        elif (not calmali and caliyor and not self._acilis_caliyor
              and not (self.muzik_modu == "alarm" and self._susturucu.isActive())):
            self._oynatici.pause()

    def _muzigi_durdur_alarm(self):
        if (self.muzik_modu == "alarm" and not self._kirmizi and self._oynatici is not None
                and not self._acilis_caliyor):
            self._oynatici.pause()
