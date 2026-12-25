import json
import os
import time
from dataclasses import asdict
from datetime import datetime
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush
from PySide6.QtWidgets import (QAbstractItemView, QFormLayout, QHeaderView, QLabel, QSplitter, QTableWidget,
                               QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget)

import config
from ui.komuta_parcalari import renk


def _baslik(metin: str) -> QLabel:
    etiket = QLabel(metin)
    etiket.setObjectName("baslikEtiketi")
    f = etiket.font()
    f.setBold(True)
    f.setPointSizeF(8.5)
    etiket.setFont(f)
    return etiket


def _tablo(basliklar: list, esnek: int) -> QTableWidget:
    t = QTableWidget(0, len(basliklar))
    t.setHorizontalHeaderLabels(basliklar)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(22)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.setWordWrap(False)
    t.setTextElideMode(Qt.TextElideMode.ElideRight)
    t.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    b = t.horizontalHeader()
    for i in range(len(basliklar)):
        b.setSectionResizeMode(i, QHeaderView.ResizeMode.Stretch if i == esnek
                               else QHeaderView.ResizeMode.ResizeToContents)
    return t


def paketler(sunucu) -> list:
    """Sunucu işçisinin paket denetçisi (Komuta'nın işçisi değilse boş)."""
    al = getattr(sunucu, "paket_listesi", None) if sunucu is not None else None
    liste = al() if callable(al) else []
    return liste if isinstance(liste, list) else []


def _kisa(yol: str) -> str:
    return yol[5:] if yol.startswith("/api/") else yol


def _sayi(deger):
    return deger if isinstance(deger, (int, float)) and not isinstance(deger, bool) else None


def karar_durumu(k) -> tuple:
    """Tablodaki tek sütun: Hakem Gözü kararı + sunucunun cevabı. (yazı, seviye)"""
    if not k.gonder:
        return ("✘ gitmedi" if not k.sonuc or k.sonuc.startswith("gönder") else f"✘ {k.sonuc}"), "kotu"
    if k.sonuc.startswith(("red", "hata")):
        return "✘ sunucu reddetti", "kotu"
    simge = "✔" if k.seviye == "iyi" else "⚠"
    if k.sonuc.startswith("kabul"):
        metin = f"{simge} kabul" + ("" if k.seviye == "iyi" else " (riskli)")
    elif k.sonuc:
        metin = f"{simge} {k.sonuc}"
    else:
        metin = f"{simge} gönderildi…"
    return metin + (" · telemetri…" if k.telemetri_bekliyor else ""), k.seviye


def paket_hatali_mi(p: dict) -> bool:
    kod = p.get("kod")
    return bool(p.get("hata")) or kod is None or kod == 204 or kod >= 300


def nedenler_html(karar, gece: bool) -> str:
    satirlar = []
    for n in karar.nedenler:
        seviye = {"✔": "iyi", "⚠": "orta", "✘": "kotu"}.get(n[:1], "soluk")
        satirlar.append(f"<div style='color:{renk(gece, seviye).name()}'>{escape(n)}</div>")
    if karar.sonuc:
        seviye = "iyi" if karar.sonuc.startswith("kabul") else ("soluk" if karar.sonuc.startswith("gönder")
                                                                else "kotu")
        satirlar.append(f"<div style='color:{renk(gece, seviye).name()}'><b>Sunucu:</b> {escape(karar.sonuc)}</div>")
    return "".join(satirlar)


class HakemSekmesi(QWidget):
    """hakem: core.hakem_gozu.HakemGozu · sunucu_al(): KomutaSunucuWorker ya da None ·
    kayit_ekle(seviye, metin): Komuta'nın kayıt fonksiyonu."""

    def __init__(self, hakem, sunucu_al, kayit_ekle, parent=None):
        super().__init__(parent)
        self.hakem = hakem
        self._sunucu_al = sunucu_al
        self._kayit_ekle = kayit_ekle
        self.gece = True
        self._karar_anahtari = None
        self._paket_anahtari = None
        self._kararlar: list = []
        self.test_sonuclari: list | None = None
        self._kayit_yolu = os.path.join(getattr(config, "KAYIT_KLASORU", "kayitlar"),
                                        f"hakem_{datetime.now():%Y%m%d_%H%M%S}.jsonl")

        d = QVBoxLayout(self)
        d.setContentsMargins(4, 4, 4, 4)
        d.setSpacing(4)
        durum = QFormLayout()
        durum.setContentsMargins(2, 2, 2, 4)
        durum.setHorizontalSpacing(10)
        durum.setVerticalSpacing(3)
        self.lbl_sunucu = self._deger_etiketi()
        self.lbl_telemetri = self._deger_etiketi()
        self.lbl_uc_nokta = self._deger_etiketi()
        durum.addRow(self._ad_etiketi("Sunucu"), self.lbl_sunucu)
        durum.addRow(self._ad_etiketi("Telemetri"), self.lbl_telemetri)
        durum.addRow(self._ad_etiketi("Uç noktalar"), self.lbl_uc_nokta)
        d.addLayout(durum)

        bolucu = QSplitter(Qt.Orientation.Vertical)
        ust = QWidget()
        ud = QVBoxLayout(ust)
        ud.setContentsMargins(0, 0, 0, 0)
        ud.addWidget(_baslik("KİLİTLENME VE KAMİKAZE BİLDİRİMLERİ"))
        self.karar_tablosu = _tablo(["Saat", "Bildirim", "Puan", "Sonuç"], 3)
        self.karar_tablosu.setToolTip("Her paket gitmeden önce şartname kurallarıyla denetlenir. "
                                      "Satıra tıkla: sebepler aşağıda.")
        self.karar_tablosu.itemSelectionChanged.connect(self._nedenleri_goster)
        ud.addWidget(self.karar_tablosu, 1)
        self.lbl_karar_bos = self._bos_etiketi("Henüz bildirim yok")
        ud.addWidget(self.lbl_karar_bos, 1)
        self.lbl_nedenler = QTextBrowser()
        self.lbl_nedenler.setOpenLinks(False)
        self.lbl_nedenler.setMaximumHeight(118)
        ud.addWidget(self.lbl_nedenler)
        bolucu.addWidget(ust)

        alt = QWidget()
        ad = QVBoxLayout(alt)
        ad.setContentsMargins(0, 0, 0, 0)
        ad.addWidget(_baslik("SUNUCU İSTEKLERİ"))
        self.paket_tablosu = _tablo(["Saat", "İstek", "Kod", "Ayrıntı"], 3)
        self.paket_tablosu.setToolTip("Sunucuya giden her istek, en yenisi üstte\n204: paketin formatı yanlış · "
                                      "400: istek hatalı (telemetride \"3\": 2 Hz'den sık)\n401: oturum açılmamış · "
                                      "403: yönetici yetkisi · 404: geçersiz adres · 500: sunucu hatası")
        ad.addWidget(self.paket_tablosu, 1)
        self.lbl_paket_bos = self._bos_etiketi("Henüz istek yok")
        ad.addWidget(self.lbl_paket_bos, 1)
        bolucu.addWidget(alt)
        bolucu.setStretchFactor(0, 3)
        bolucu.setStretchFactor(1, 2)
        d.addWidget(bolucu, 1)
        self.yenile()

    @staticmethod
    def _ad_etiketi(metin: str) -> QLabel:
        etiket = QLabel(metin)
        f = etiket.font()
        f.setBold(True)
        etiket.setFont(f)
        return etiket

    @staticmethod
    def _deger_etiketi() -> QLabel:
        etiket = QLabel()
        etiket.setWordWrap(True)
        etiket.setTextFormat(Qt.TextFormat.RichText)
        return etiket

    @staticmethod
    def _bos_etiketi(metin: str) -> QLabel:
        etiket = QLabel(metin)
        etiket.setAlignment(Qt.AlignmentFlag.AlignCenter)
        etiket.setStyleSheet("color: #8b949e;")
        return etiket

    def tema_ayarla(self, gece: bool):
        if gece != self.gece:
            self.gece = gece
            self.yenile(zorla=True)

    def _renkli(self, metin: str, seviye: str) -> str:
        return f"<span style='color:{renk(self.gece, seviye).name()}'>{escape(metin)}</span>"

    def yenile(self, zorla: bool = False):
        if zorla:
            self._karar_anahtari = self._paket_anahtari = None
        self._telemetri_yaz()
        self._kararlari_yaz()
        self._paketleri_yaz()

    def _telemetri_yaz(self):
        s = self._sunucu_al()
        if s is None:
            self.lbl_sunucu.setText(self._renkli("Bağlı değil", "soluk"))
            self.lbl_telemetri.setText(self._renkli("—", "soluk"))
            self.lbl_uc_nokta.setText(self._renkli("—", "soluk"))
            return
        sunucu = ["Bağlı"]
        rtt = _sayi(getattr(s, "son_rtt_ms", None))
        if rtt is not None:
            sunucu.append(f"{rtt:.0f} ms")
        istek = _sayi(getattr(s, "istek_sayisi", None))
        if istek is not None:
            sunucu.append(f"{istek:.0f} istek")
        self.lbl_sunucu.setText(self._renkli(" · ".join(sunucu), "iyi"))
        seviye, ayrinti = self.test_durumu()
        self.lbl_uc_nokta.setText(self._renkli(ayrinti, seviye))
        o = self.hakem.telemetri_ozeti(time.time(), 30.0)
        if not o["adet"]:
            self.lbl_telemetri.setText(self._renkli("Gönderilmedi", "orta"))
            return
        parcalar = [f"<b>{o['hz']:.1f} Hz</b>"]
        seviye = "iyi"
        if o["en_kisa"] is not None:
            parcalar.append(f"en kısa aralık {o['en_kisa']:.2f} sn")
            if o["en_kisa"] < 0.45:
                seviye = "kotu"
                parcalar.append("⚠ 2 Hz'i aşan gönderim: sunucu 400 verir")
        parcalar.append(f"en uzun boşluk {o['en_uzun_bosluk']:.1f} sn")
        if o["en_uzun_bosluk"] >= config.KURAL_TELEMETRI_IHRAC_SN:
            seviye = "kotu"
            parcalar.append(f"⚠ {config.KURAL_TELEMETRI_IHRAC_SN:.0f} sn boşluk: ihraç sebebi")
        elif o["en_uzun_bosluk"] > max(2.5, 2.5 / max(o["hz"], 0.1)) and seviye == "iyi":
            seviye = "orta"
        if o["hata"]:
            parcalar.append(f"hatalı {o['hata']}")
            seviye = "orta" if seviye == "iyi" else seviye
        renkli = renk(self.gece, seviye).name()
        self.lbl_telemetri.setText(f"<span style='color:{renkli}'>" + " · ".join(parcalar) + "</span>")

    def _kararlari_yaz(self):
        kararlar = list(reversed(self.hakem.kararlar))
        anahtar = [(id(k), k.seviye, k.sonuc, len(k.nedenler), k.puan, k.gonder) for k in kararlar]
        if anahtar == self._karar_anahtari:
            return
        self._karar_anahtari = anahtar
        secili = self.karar_tablosu.currentRow()
        secili_karar = self._kararlar[secili] if 0 <= secili < len(self._kararlar) else None
        self._kararlar = kararlar
        t = self.karar_tablosu
        t.setVisible(bool(kararlar))
        self.lbl_karar_bos.setVisible(not kararlar)
        self.lbl_nedenler.setVisible(bool(kararlar))
        t.blockSignals(True)
        t.setRowCount(len(kararlar))
        for i, k in enumerate(kararlar):
            hucreler = [(datetime.fromtimestamp(k.zaman).strftime("%H:%M:%S"), ""),
                        ("Kilit " + k.hedef if k.tur == "kilit" else "Kamikaze", ""),
                        (f"+{k.puan}" if k.puan else "0", k.seviye if k.puan else ""),
                        karar_durumu(k)]
            for s, (metin, seviye) in enumerate(hucreler):
                oge = t.item(i, s)
                if oge is None:
                    oge = QTableWidgetItem()
                    t.setItem(i, s, oge)
                oge.setText(metin)
                oge.setData(Qt.ItemDataRole.ForegroundRole, QBrush(renk(self.gece, seviye)) if seviye else None)
                oge.setToolTip(k.ozet + (f"\nSunucu: {k.sonuc}" if k.sonuc else ""))
        hedef_satir = kararlar.index(secili_karar) if secili_karar in kararlar else (0 if kararlar else -1)
        if hedef_satir >= 0:
            t.selectRow(hedef_satir)
        t.blockSignals(False)
        self._nedenleri_goster()

    def _nedenleri_goster(self):
        satir = self.karar_tablosu.currentRow()
        if not (0 <= satir < len(self._kararlar)):
            return
        k = self._kararlar[satir]
        self.lbl_nedenler.setHtml(f"<b>{escape(k.ozet)}</b>" + nedenler_html(k, self.gece))

    def _paketleri_yaz(self):
        liste = paketler(self._sunucu_al())
        liste = [p for p in liste if not p["yol"].endswith("/telemetri_gonder") or paket_hatali_mi(p)]
        liste = list(reversed(liste[-200:]))
        anahtar = (len(liste), liste[0]["zaman"] if liste else 0)
        if anahtar == self._paket_anahtari:
            return
        self._paket_anahtari = anahtar
        t = self.paket_tablosu
        t.setVisible(bool(liste))
        self.lbl_paket_bos.setVisible(not liste)
        t.setRowCount(len(liste))
        for i, p in enumerate(liste):
            hatali = paket_hatali_mi(p)
            seviye = "kotu" if hatali else ""
            z = datetime.fromtimestamp(p["zaman"])
            kod = str(p["kod"]) if p["kod"] is not None else "—"
            anlam = p["anlam"] + f" · {p['ms']:.0f} ms" + (f" · {p['ozet']}" if p["ozet"] else "")
            istek = p["yol"][5:] if p["yol"].startswith("/api/") else p["yol"]
            hucreler = [f"{z:%H:%M:%S}.{z.microsecond // 100000}", f"{p['yontem']} {istek}", kod, anlam]
            for sutun, metin in enumerate(hucreler):
                oge = t.item(i, sutun)
                if oge is None:
                    oge = QTableWidgetItem()
                    t.setItem(i, sutun, oge)
                oge.setText(metin)
                oge.setData(Qt.ItemDataRole.ForegroundRole,
                            QBrush(renk(self.gece, seviye)) if seviye and sutun in (2, 3) else None)
                if sutun == 3:
                    oge.setToolTip(f"{p['yontem']} {p['yol']}\n{anlam}")

    def test_sonucu(self, sonuclar: list):
        """Sunucu işçisinden: uç nokta testinin sonucu (bağlanınca kendiliğinden yapılır)."""
        self.test_sonuclari = sonuclar
        for r in sonuclar:
            kod = r.get("kod")
            iyi = kod == 200
            self._kayit_ekle("basari" if iyi else "uyari",
                             f"Uç nokta testi: GET {r['yol']} → {kod if kod is not None else 'cevap yok'} "
                             f"({r['ms']:.0f} ms)")

    def test_durumu(self) -> tuple:
        """Uçuş Öncesi Kontrol satırı: (seviye, ayrıntı)."""
        if not self.test_sonuclari:
            return "orta", "Test bekleniyor"
        def kotu_mu(kod):
            return kod is None or kod in (401, 403) or kod >= 500
        kotu = [r for r in self.test_sonuclari if kotu_mu(r.get("kod"))]
        orta = [r for r in self.test_sonuclari if r.get("kod") != 200 and r not in kotu]
        if kotu:
            return "kotu", "Ulaşılamıyor · " + ", ".join(
                f"{_kisa(r['yol'])} {r.get('kod') if r.get('kod') is not None else 'cevapsız'}" for r in kotu)
        if orta:
            return "orta", "Veri yok · " + ", ".join(f"{_kisa(r['yol'])} {r.get('kod')}" for r in orta)
        en_uzun = max(r["ms"] for r in self.test_sonuclari)
        return "iyi", f"{len(self.test_sonuclari)}/{len(self.test_sonuclari)} cevap veriyor · en yavaş {en_uzun:.0f} ms"

    def disari_aktar(self, sessiz: bool = False) -> str:
        """Kararları ve istekleri kayitlar/hakem_*.jsonl dosyasına yazar (oturum başına tek dosya,
        her çağrıda güncellenir). DISARM'da ve kapanışta kendiliğinden çağrılır."""
        yol = self._kayit_yolu
        klasor = os.path.dirname(yol)
        liste = paketler(self._sunucu_al())
        if not liste and not self.hakem.kararlar:
            return ""
        try:
            os.makedirs(klasor, exist_ok=True)
            with open(yol, "w", encoding="utf-8") as f:
                for k in list(self.hakem.kararlar):
                    f.write(json.dumps({"kayit": "karar", **asdict(k)}, ensure_ascii=False) + "\n")
                for p in liste:
                    f.write(json.dumps({"kayit": "paket", **p}, ensure_ascii=False) + "\n")
        except OSError as hata:
            self._kayit_ekle("uyari", f"Hakem kaydı yazılamadı: {hata}")
            return ""
        if not sessiz:
            self._kayit_ekle("basari", f"Hakem kaydı: {yol} ({len(self.hakem.kararlar)} karar, {len(liste)} istek)")
        return yol
