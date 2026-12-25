import os
from datetime import datetime
from html import escape

from PySide6.QtWidgets import QPlainTextEdit

import config

RENKLER = {"bilgi": "#d4d4d8", "basari": "#3fdc7f", "uyari": "#f5b324", "hata": "#ff5b52"}


class KayitPaneli(QPlainTextEdit):
    """QPlainTextEdit'ten TÜRETİLMİŞ bir sınıf: onun tüm özelliklerini alır,
    üstüne kendi 'ekle' fonksiyonumuzu koyarız. (Kalıtım / inheritance)"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setMaximumBlockCount(1000)
        self.setPlaceholderText("Olay kaydı: bağlantılar, komutlar ve uçağın cevapları burada görünür")

        os.makedirs(config.KAYIT_KLASORU, exist_ok=True)
        dosya_adi = datetime.now().strftime("yki_%Y%m%d_%H%M%S.log")
        self._dosya = open(os.path.join(config.KAYIT_KLASORU, dosya_adi),
                           "a", encoding="utf-8", buffering=1)

    def ekle(self, seviye: str, metin: str):
        zaman = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        renk = RENKLER.get(seviye, RENKLER["bilgi"])
        self.appendHtml(f'<span style="color:#7d8590">{zaman}</span> '
                        f'<span style="color:{renk}">{escape(metin)}</span>')
        self._dosya.write(f"{zaman} [{seviye.upper():6}] {metin}\n")

    def kapat(self):
        self._dosya.close()
