"""Telemetri Testi penceresi: uçağa hangi yolla bağlanıldığını, gelen veriyi (HEARTBEAT,
ATTITUDE ...) ve hattın kalitesini gösterir. Farklı bağlantı yollarını (seri port doğrudan,
ARES köprüsüyle UDP çoklama, Mission Planner'ın MAVLink Mirror'undan UDP) karşılaştırmak için
her denemenin sonucu kayitlar/telemetri_deneme.csv'ye eklenir."""
import csv
import os
import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

import config

KAYIT = os.path.join(config.KAYIT_KLASORU, "telemetri_deneme.csv")
ONEMLI = ("HEARTBEAT", "ATTITUDE", "GLOBAL_POSITION_INT", "VFR_HUD", "SYS_STATUS", "GPS_RAW_INT")


def yontem_adi(mav) -> str:
    """Bağlantının nasıl kurulduğu, kısa."""
    adres = getattr(mav, "_adres", "") or ""
    baud = getattr(mav, "_baud", 0)
    if adres.lower().startswith("udp"):
        port = adres.rsplit(":", 1)[-1]
        yol = f"UDP dinleme · port {port}"
    elif adres.lower().startswith("tcp"):
        yol = f"TCP · {adres[4:]}"
    else:
        yol = f"Seri port · {adres} · {baud}"
    if getattr(mav, "kopru_acik", False):
        yol += " · çoklama MP 14551, QGC 14550"
    return yol


class TelemetriTestiPenceresi(QDialog):
    def __init__(self, ana):
        super().__init__(ana)
        self.ana = ana
        self.setWindowTitle("Telemetri Testi")
        self.resize(520, 560)
        self._onceki = ({}, time.monotonic())

        duzen = QVBoxLayout(self)
        form = QFormLayout()
        self.lbl = {}
        for anahtar, ad in (("yol", "Bağlantı"), ("ucak", "Uçak"), ("ilk", "İlk HEARTBEAT"),
                            ("son", "Son HEARTBEAT"), ("acilar", "Roll / Pitch / Yaw"), ("konum", "Konum"),
                            ("batarya", "Batarya"), ("hat", "Hat"), ("ortalama", "Ortalama"), ("sinyal", "Sinyal"), ("kopma", "Kopma"),
                            ("sure", "Ölçüm süresi")):
            self.lbl[anahtar] = QLabel("—")
            form.addRow(ad, self.lbl[anahtar])
        duzen.addLayout(form)

        self.tablo = QTableWidget(0, 3)
        self.tablo.setHorizontalHeaderLabels(["Mesaj", "Hz", "Toplam"])
        self.tablo.verticalHeader().setVisible(False)
        self.tablo.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tablo.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        duzen.addWidget(self.tablo, 1)

        alt = QHBoxLayout()
        self.btn_sifirla = QPushButton("Sıfırla")
        self.btn_sifirla.clicked.connect(self._sifirla)
        self.btn_kaydet = QPushButton("Sonucu Kaydet")
        self.btn_kaydet.clicked.connect(self._kaydet)
        alt.addWidget(self.btn_sifirla)
        alt.addStretch(1)
        alt.addWidget(self.btn_kaydet)
        duzen.addLayout(alt)

        self._zaman = QTimer(self)
        self._zaman.timeout.connect(self._yenile)
        self._zaman.start(1000)
        self._yenile()

    def _mav(self):
        return getattr(self.ana, "mav", None)

    def _sifirla(self):
        mav = self._mav()
        if mav is not None:
            mav.test_sifirla()
        self._onceki = ({}, time.monotonic())
        self._yenile()

    def _ozet(self):
        mav = self._mav()
        t = mav.test
        sure = max(1e-6, time.monotonic() - t["baslangic"])
        toplam = t["alinan"] + t["kayip"]
        return {
            "yontem": yontem_adi(mav), "sure": sure, "ilk": t["ilk_hb_sn"],
            "mesaj_sn": t["alinan"] / sure, "kayip": 100.0 * t["kayip"] / toplam if toplam else 0.0,
            "bozuk": t["bozuk"], "kopma": t["kopma"], "tur": dict(t["tur"]),
        }

    def _yenile(self):
        mav = self._mav()
        if mav is None:
            for lbl in self.lbl.values():
                lbl.setText("—")
            self.lbl["yol"].setText("Bağlı değil: MAVLink Bağlan")
            self.tablo.setRowCount(0)
            self.btn_kaydet.setEnabled(False)
            return
        self.btn_kaydet.setEnabled(True)
        v = mav.anlik_veri()
        o = self._ozet()
        simdi = time.monotonic()
        self.lbl["yol"].setText(o["yontem"])
        self.lbl["ucak"].setText(f"sistem {mav._hedef_sistem}, bileşen {mav._hedef_bilesen} · {v.mod or '—'} · "
                                 f"{'ARM' if v.arm else 'DISARM'}" if v.bagli else "bekleniyor")
        self.lbl["ilk"].setText(f"{o['ilk']:.1f} sn" if o["ilk"] is not None else "—")
        self.lbl["son"].setText(f"{simdi - v.son_heartbeat:.1f} sn" if v.son_heartbeat else "—")
        self.lbl["acilar"].setText(f"{v.yatis:6.1f}°   {v.dikilme:6.1f}°   {v.yonelme:6.1f}°")
        self.lbl["konum"].setText(f"{v.enlem:.6f}, {v.boylam:.6f} · {v.irtifa:.1f} m" if v.konum_var else "—")
        self.lbl["batarya"].setText((f"{v.batarya_voltaj:.2f} V" + (f" · %{v.batarya_yuzde}" if v.batarya_yuzde >= 0 else ""))
                                    if v.batarya_voltaj else "—")
        self.lbl["hat"].setText(f"{v.mesaj_hizi:.0f} mesaj/sn · kayıp %{v.paket_kaybi:.1f}")
        self.lbl["ortalama"].setText(f"{o['mesaj_sn']:.0f} mesaj/sn · kayıp %{o['kayip']:.1f} · bozuk {o['bozuk']}")
        self.lbl["sinyal"].setText(f"yer %{v.rssi} · uçak %{v.uzak_rssi}" if v.rssi >= 0 else "—")
        self.lbl["kopma"].setText(str(o["kopma"]))
        self.lbl["sure"].setText(f"{o['sure']:.0f} sn")

        onceki, t0 = self._onceki
        gecen = max(1e-6, simdi - t0)
        turler = sorted(o["tur"].items(), key=lambda x: (x[0] not in ONEMLI, x[0]))
        self.tablo.setRowCount(len(turler))
        for i, (ad, sayi) in enumerate(turler):
            hz = (sayi - onceki.get(ad, sayi)) / gecen
            for j, metin in enumerate((ad, f"{hz:.1f}", str(sayi))):
                hucre = self.tablo.item(i, j)
                if hucre is None:
                    hucre = QTableWidgetItem()
                    self.tablo.setItem(i, j, hucre)
                hucre.setText(metin)
        self._onceki = (o["tur"], simdi)

    def _kaydet(self):
        mav = self._mav()
        if mav is None:
            return
        o = self._ozet()
        tur = o["tur"]
        try:
            os.makedirs(config.KAYIT_KLASORU, exist_ok=True)
            yeni = not os.path.exists(KAYIT)
            with open(KAYIT, "a", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f, delimiter=";")
                if yeni:
                    w.writerow(["tarih", "yontem", "ilk_heartbeat_sn", "sure_sn", "mesaj_sn", "kayip_yuzde",
                                "bozuk", "kopma", "heartbeat_hz", "attitude_hz", "konum_hz"])
                s = o["sure"]
                w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), o["yontem"],
                            f"{o['ilk']:.1f}" if o["ilk"] is not None else "", f"{s:.0f}", f"{o['mesaj_sn']:.1f}",
                            f"{o['kayip']:.1f}", o["bozuk"], o["kopma"],
                            f"{tur.get('HEARTBEAT', 0) / s:.1f}", f"{tur.get('ATTITUDE', 0) / s:.1f}",
                            f"{tur.get('GLOBAL_POSITION_INT', 0) / s:.1f}"])
        except OSError as hata:
            self.ana.kayit.ekle("hata", f"Telemetri testi kaydedilemedi: {hata}")
            return
        self.ana.kayit.ekle("basari", f"Telemetri testi kaydedildi ({o['yontem']}): {KAYIT}")
