import ipaddress
import socket

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QVBoxLayout)

import config

# (görünen ad, kayıt anahtarı)
TURLER = [("TCP (simülasyon / ağ)", "TCP"), ("UDP dinle (uçak bu bilgisayara yollar)", "UDP"),
          ("UDP gönder (uçak / modem dinliyor)", "UDPOUT"), ("Seri port (USB telemetri modemi)", "Seri port")]
BAUD_SECENEKLERI = ["57600", "115200", "230400", "460800", "921600", "38400", "19200", "9600"]
VARSAYILAN_PORT = {"TCP": 5762, "UDP": 14560, "UDPOUT": 14550}
VARSAYILAN_IP = {"TCP": "127.0.0.1", "UDP": "0.0.0.0", "UDPOUT": "192.168.4.1"}


def seri_portlari() -> list:
    """[(cihaz, açıklama)]: bilgisayardaki seri portlar (COM3, COM5 ...). pyserial yoksa boş."""
    try:
        from serial.tools import list_ports
        return [(p.device, p.description or "") for p in sorted(list_ports.comports(), key=lambda p: p.device)]
    except Exception:
        return []


def kopru_portlari() -> set:
    return {int(p) for _h, p, _a in getattr(config, "KOPRU_HEDEFLERI", [])}


def adres_uret(tur: str, ip: str, port: int, seri: str) -> str:
    if tur == "TCP":
        return f"tcp:{ip}:{port}"
    if tur == "UDP":
        return f"udpin:{ip or '0.0.0.0'}:{port}"
    if tur == "UDPOUT":
        return f"udpout:{ip}:{port}"
    return seri


class BaglantiPenceresi(QDialog):
    """Uçak bağlantı ayarları.

    Düzeltilen hatalar (Aralık 2026):
      - UDP '127.0.0.1'de dinliyordu: başka bilgisayardan / modemden gelen veri hiç alınmıyordu.
        Artık varsayılan 0.0.0.0 (bütün ağ kartları).
      - Tür değişince port eski türde kalıyordu (UDP'de 5762). Her türün kendi portu hatırlanır.
      - UDP 14550 / 14551 MP-QGC köprüsünün portlarıdır; seçilirse çakışma uyarısı verilir.
      - Uçağın dinlediği UDP (udpout) seçeneği yoktu.
      - Baud ve IP denetlenmiyordu: yanlış yazılınca sessizce 57600 / bozuk adres kullanılıyordu.
      - Seri port listesi yenilenemiyordu (modem sonradan takılınca görünmüyordu).
      - Kaydetmeden önce denemek mümkün değildi ('Bağlantıyı Dene').
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Uçak Bağlantısı")
        self.setMinimumWidth(460)
        self._ayarlar = QSettings("ARES", "MiniYKI")
        self._onceki_tur = None

        duzen = QVBoxLayout(self)
        form = QFormLayout()

        self.cmb_tur = QComboBox()
        for ad, anahtar in TURLER:
            self.cmb_tur.addItem(ad, anahtar)
        form.addRow("Bağlantı türü", self.cmb_tur)

        self.txt_ip = QLineEdit()
        self.spn_port = QSpinBox()
        self.spn_port.setRange(1, 65535)
        self.lbl_ip = QLabel("IP adresi")
        self.lbl_port = QLabel("Port")
        form.addRow(self.lbl_ip, self.txt_ip)
        form.addRow(self.lbl_port, self.spn_port)

        self.cmb_seri = QComboBox()
        self.cmb_seri.setEditable(True)
        self.btn_yenile = QPushButton("↻")
        self.btn_yenile.setToolTip("Seri portları yeniden tara (modemi sonradan taktıysanız)")
        self.btn_yenile.setFixedWidth(32)
        self.btn_yenile.clicked.connect(self._portlari_doldur)
        seri_satir = QHBoxLayout()
        seri_satir.addWidget(self.cmb_seri, 1)
        seri_satir.addWidget(self.btn_yenile)
        self.cmb_baud = QComboBox()
        self.cmb_baud.setEditable(True)
        self.cmb_baud.addItems(BAUD_SECENEKLERI)
        self.lbl_seri = QLabel("Seri port")
        self.lbl_baud = QLabel("Baud hızı")
        form.addRow(self.lbl_seri, seri_satir)
        form.addRow(self.lbl_baud, self.cmb_baud)
        duzen.addLayout(form)

        self.lbl_adres = QLabel()
        self.lbl_adres.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        duzen.addWidget(self.lbl_adres)
        self.lbl_ipucu = QLabel()
        self.lbl_ipucu.setWordWrap(True)
        self.lbl_ipucu.setObjectName("baslikEtiketi")
        duzen.addWidget(self.lbl_ipucu)
        self.lbl_uyari = QLabel()
        self.lbl_uyari.setWordWrap(True)
        self.lbl_uyari.setStyleSheet("color: #e3b341; font-weight: bold;")
        duzen.addWidget(self.lbl_uyari)

        butonlar = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                    QDialogButtonBox.StandardButton.Cancel)
        butonlar.button(QDialogButtonBox.StandardButton.Ok).setText("Kaydet")
        butonlar.button(QDialogButtonBox.StandardButton.Cancel).setText("Vazgeç")
        self.btn_dene = butonlar.addButton("Bağlantıyı Dene", QDialogButtonBox.ButtonRole.ActionRole)
        self.btn_dene.setToolTip("Bu ayarlarla 5 sn uçaktan HEARTBEAT bekler (kaydetmez)")
        self.btn_dene.clicked.connect(self._dene)
        butonlar.accepted.connect(self._kaydet)
        butonlar.rejected.connect(self.reject)
        duzen.addWidget(butonlar)

        self._portlari_doldur()
        self.cmb_tur.currentIndexChanged.connect(self._tur_degisti)
        for w in (self.txt_ip,):
            w.textChanged.connect(self._ozet)
        self.spn_port.valueChanged.connect(self._ozet)
        self.cmb_seri.currentTextChanged.connect(self._ozet)
        self.cmb_baud.currentTextChanged.connect(self._ozet)
        self._yukle()

    # ---- alanlar --------------------------------------------------------------------------
    def _tur(self) -> str:
        return self.cmb_tur.currentData() or "TCP"

    def _portlari_doldur(self):
        secili = self.cmb_seri.currentText().strip() if self.cmb_seri.count() else ""
        self.cmb_seri.clear()
        portlar = seri_portlari()
        for cihaz, aciklama in portlar:
            self.cmb_seri.addItem(f"{cihaz}  —  {aciklama}" if aciklama else cihaz, cihaz)
        if not portlar:
            self.cmb_seri.addItem("COM3", "COM3")
        if secili:
            self._seri_ayarla(secili)

    def _seri_ayarla(self, cihaz: str):
        i = self.cmb_seri.findData(cihaz)
        if i >= 0:
            self.cmb_seri.setCurrentIndex(i)
        else:
            self.cmb_seri.setEditText(cihaz)

    def _seri(self) -> str:
        metin = self.cmb_seri.currentText().strip()
        i = self.cmb_seri.findText(metin)
        if i >= 0 and self.cmb_seri.itemData(i):
            return str(self.cmb_seri.itemData(i))
        return metin.split()[0] if metin else ""

    def _yukle(self):
        """Kayıtlı ayarları alanlara doldur (ilk açılışta config'teki varsayılan)."""
        s = self._ayarlar
        tur = str(s.value("baglanti/tur", "TCP"))
        i = self.cmb_tur.findData(tur)
        self.cmb_tur.blockSignals(True)
        self.cmb_tur.setCurrentIndex(max(i, 0))
        self.cmb_tur.blockSignals(False)
        tur = self._tur()
        self.txt_ip.setText(str(s.value(f"baglanti/ip_{tur}", s.value("baglanti/ip", VARSAYILAN_IP.get(tur, "127.0.0.1")))))
        self.spn_port.setValue(int(s.value(f"baglanti/port_{tur}", s.value("baglanti/port", VARSAYILAN_PORT.get(tur, 5762)))))
        self._seri_ayarla(str(s.value("baglanti/seri", "COM3")))
        self.cmb_baud.setCurrentText(str(s.value("baglanti/baud", config.MAVLINK_BAUD)))
        self._onceki_tur = tur
        self._tur_degisti()

    def _tur_degisti(self):
        """Seçilen türe göre alanları göster; türün kendi IP / portunu getir."""
        tur = self._tur()
        onceki = self._onceki_tur
        if onceki is not None and onceki != tur and onceki in VARSAYILAN_PORT:
            self._ayarlar.setValue(f"baglanti/ip_{onceki}", self.txt_ip.text().strip())
            self._ayarlar.setValue(f"baglanti/port_{onceki}", self.spn_port.value())
        if onceki is not None and onceki != tur and tur in VARSAYILAN_PORT:
            self.txt_ip.setText(str(self._ayarlar.value(f"baglanti/ip_{tur}", VARSAYILAN_IP[tur])))
            self.spn_port.setValue(int(self._ayarlar.value(f"baglanti/port_{tur}", VARSAYILAN_PORT[tur])))
        self._onceki_tur = tur
        ag = tur in VARSAYILAN_PORT
        for w in (self.lbl_ip, self.txt_ip, self.lbl_port, self.spn_port):
            w.setVisible(ag)
        for w in (self.lbl_seri, self.cmb_seri, self.btn_yenile, self.lbl_baud, self.cmb_baud):
            w.setVisible(not ag)
        self.lbl_ip.setText("Dinlenecek IP" if tur == "UDP" else "Uçağın IP adresi")
        ipuclari = {
            "TCP": "Simülasyon (ArduPlane SITL): 127.0.0.1, port 5762. (5760 Mission Planner'ın, 5763 "
                   "QGroundControl'ün olabilir: her TCP portuna tek program bağlanır.)",
            "UDP": "Bu bilgisayar verilen portu DİNLER; uçak / modem / başka YKİ bu porta yollar. IP 0.0.0.0 = "
                   "bütün ağ kartları (Wi-Fi modem, Ethernet). 14550 ve 14551'i MP / QGC köprüsü kullanır: "
                   "başka port seçin (ör. 14560).",
            "UDPOUT": "Uçak (ya da Wi-Fi telemetri modemi, ör. ESP8266: 192.168.4.1:14550) belli bir portu "
                      "dinliyorsa: ARES ona yollar, uçak cevabı geri gönderir.",
            "Seri port": "Gerçek uçak: USB'deki telemetri modemi (RFD900 / SiK). Baud, modemin ayarıyla aynı "
                         "olmalı (SiK varsayılanı 57600). Yanlışsa ARES diğer hızları da dener ve doğrusunu yazar.",
        }
        self.lbl_ipucu.setText(ipuclari[tur])
        self._ozet()

    def _hatalar(self) -> tuple:
        """(hatalar, uyarılar) listeleri."""
        tur = self._tur()
        hatalar, uyarilar = [], []
        if tur in VARSAYILAN_PORT:
            ip = self.txt_ip.text().strip()
            try:
                ipaddress.ip_address(ip)
            except ValueError:
                if not ip or " " in ip or (tur == "UDP"):
                    hatalar.append(f"IP adresi geçersiz: '{ip}'")
            port = self.spn_port.value()
            if tur in ("UDP", "UDPOUT") and port in kopru_portlari():
                uyarilar.append(f"UDP {port} MP / QGC köprüsünün portu: köprü açıkken bu port çakışır "
                                f"(Mission Planner ya da QGC veri alamaz). Başka port seçin ya da köprüyü kapatın.")
            if tur == "UDP" and ip.startswith("127."):
                uyarilar.append("127.x sadece bu bilgisayardan gelen veriyi alır; modemden / ağdan veri "
                                "gelecekse 0.0.0.0 yazın.")
        else:
            if not self._seri():
                hatalar.append("Seri port seçilmedi")
            baud = self.cmb_baud.currentText().strip()
            if not baud.isdigit() or not 1200 <= int(baud) <= 3_000_000:
                hatalar.append(f"Baud hızı geçersiz: '{baud}' (ör. 57600)")
        return hatalar, uyarilar

    def _adres(self) -> str:
        return adres_uret(self._tur(), self.txt_ip.text().strip(), self.spn_port.value(), self._seri())

    def _ozet(self, *_):
        tur = self._tur()
        adres = self._adres()
        if tur == "Seri port":
            adres += f" @ {self.cmb_baud.currentText().strip()} baud"
        self.lbl_adres.setText(f"Bağlantı adresi: <b>{adres}</b>")
        hatalar, uyarilar = self._hatalar()
        self.lbl_uyari.setText("\n".join([f"✘ {h}" for h in hatalar] + [f"⚠ {u}" for u in uyarilar]))
        self.lbl_uyari.setVisible(bool(hatalar or uyarilar))

    # ---- deneme / kaydet ------------------------------------------------------------------
    def _dene(self):
        hatalar, _ = self._hatalar()
        if hatalar:
            QMessageBox.warning(self, "Bağlantı ayarları", "\n".join(hatalar))
            return
        adres = self._adres()
        baud = int(self.cmb_baud.currentText()) if self._tur() == "Seri port" else config.MAVLINK_BAUD
        self.btn_dene.setEnabled(False)
        self.btn_dene.setText("Deneniyor…")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        sonuc = ""
        try:
            from pymavlink import mavutil
            if adres.startswith("tcp:"):
                host, port = adres[4:].rsplit(":", 1)
                with socket.create_connection((host, int(port)), timeout=1.5):
                    pass
            baglanti = mavutil.mavlink_connection(adres, baud=baud, source_system=254, **(
                {"retries": 0} if adres.startswith("tcp:") else {}))
            try:
                import time
                bitis = time.monotonic() + 5.0
                hb = None
                while time.monotonic() < bitis:
                    QApplication.processEvents()
                    if adres.startswith("udpout:"):
                        baglanti.mav.heartbeat_send(6, 8, 0, 0, 4)
                    m = baglanti.recv_match(type="HEARTBEAT", blocking=True, timeout=0.3)
                    if m is not None and m.type != 6:
                        hb = m
                        break
                if hb is not None:
                    sonuc = (f"✔ Uçak cevap verdi: sistem {hb.get_srcSystem()}, "
                             f"mod {mavutil.mode_string_v10(hb)}")
                else:
                    sonuc = "✘ 5 sn'de HEARTBEAT gelmedi: adres / port / baud yanlış ya da uçak kapalı"
            finally:
                baglanti.close()
        except OSError as hata:
            sonuc = f"✘ Bağlantı açılamadı: {hata}"
            if adres.startswith("tcp:"):
                sonuc += " (o adreste dinleyen program yok: simülasyon açık mı?)"
            elif "COM" in adres.upper():
                sonuc += " (port başka programda açık olabilir: Mission Planner / QGC telsize doğrudan bağlı mı?)"
        except Exception as hata:
            sonuc = f"✘ {hata}"
        finally:
            QApplication.restoreOverrideCursor()
            self.btn_dene.setEnabled(True)
            self.btn_dene.setText("Bağlantıyı Dene")
        (QMessageBox.information if sonuc.startswith("✔") else QMessageBox.warning)(self, "Bağlantı denemesi", sonuc)

    def _kaydet(self):
        hatalar, uyarilar = self._hatalar()
        if hatalar:
            QMessageBox.warning(self, "Bağlantı ayarları", "Kaydedilmedi:\n" + "\n".join(hatalar))
            return
        if uyarilar and QMessageBox.question(
                self, "Bağlantı ayarları", "\n\n".join(uyarilar) + "\n\nYine de kaydedilsin mi?") \
                != QMessageBox.StandardButton.Yes:
            return
        s = self._ayarlar
        tur = self._tur()
        s.setValue("baglanti/tur", tur)
        if tur in VARSAYILAN_PORT:
            s.setValue("baglanti/ip", self.txt_ip.text().strip())
            s.setValue("baglanti/port", self.spn_port.value())
            s.setValue(f"baglanti/ip_{tur}", self.txt_ip.text().strip())
            s.setValue(f"baglanti/port_{tur}", self.spn_port.value())
        s.setValue("baglanti/seri", self._seri())
        s.setValue("baglanti/baud", self.cmb_baud.currentText().strip())
        s.sync()
        self.accept()


def kayitli_baglanti() -> tuple:
    """Kayıtlı ayarlardan (adres, baud) üretir. Ana pencere bunu kullanır."""
    s = QSettings("ARES", "MiniYKI")
    tur = str(s.value("baglanti/tur", "TCP"))
    ip = str(s.value("baglanti/ip", "127.0.0.1")).strip()
    try:
        port = int(s.value("baglanti/port", 5762))
    except (TypeError, ValueError):
        port = 5762
    try:
        baud = int(s.value("baglanti/baud", config.MAVLINK_BAUD))
    except (TypeError, ValueError):
        baud = config.MAVLINK_BAUD
    if tur == "UDP" and ip.startswith("127."):
        ip = "0.0.0.0"   # eski kayıtlar: 127.0.0.1'de dinlemek dışarıdan gelen veriyi kaçırır
    if tur in ("TCP", "UDP", "UDPOUT"):
        return adres_uret(tur, ip, port, ""), baud
    return str(s.value("baglanti/seri", "COM3")).strip() or "COM3", baud
