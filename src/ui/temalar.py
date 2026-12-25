import os

_SIMGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "simgeler").replace("\\", "/")

KOYU = """
QWidget            { background: #0e0e10; color: #ededed; font-size: 10pt; }
QGroupBox          { border: 1px solid #2e2e34; border-radius: 6px; margin-top: 14px; padding: 6px; }
QGroupBox::title   { subcontrol-origin: margin; left: 8px; padding: 0 4px 0 5px; color: #ffffff; font-weight: bold;
                     border-left: 3px solid #d21f3c; }
QPushButton        { background: #1f1f23; border: 1px solid #3a3a42; border-radius: 4px; padding: 6px 10px; }
QPushButton:hover  { background: #2a2a30; border-color: #d21f3c; }
QPushButton:pressed{ background: #3a3a42; }
QPushButton:disabled { color: #6b6b73; border-color: #2e2e34; background: #17171a; }
QPushButton#tehlikeButonu { background: #3a1216; border-color: #ff5b52; }
QPushButton#tehlikeButonu:hover { background: #551a20; }
QPushButton#onayButonu { background: #13361f; border-color: #3fdc7f; }
QPushButton#onayButonu:hover { background: #1b4a2b; }
QPushButton#acilButonu { background: #c62828; border: 2px solid #ff8a80; color: #ffffff; font-weight: bold; font-size: 11pt; }
QPushButton#acilButonu:hover { background: #e53935; }
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {
    background: #18181b; border: 1px solid #3a3a42; border-radius: 4px; padding: 3px; }
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus { border-color: #d21f3c; }
QComboBox QAbstractItemView { background: #18181b; selection-background-color: #d21f3c; selection-color: #ffffff; }
QMenu              { background: #18181b; border: 1px solid #3a3a42; }
QMenu::item:selected { background: #d21f3c; color: #ffffff; }
QPlainTextEdit     { background: #0a0a0c; border: 1px solid #2e2e34; font-family: Consolas, monospace; }
QLabel#degerEtiketi{ font-family: Consolas, monospace; font-size: 11pt; color: #ffffff; }
QLabel#baslikEtiketi { color: #9b9ba3; }
QLabel#bolumBasligi { color: #ededed; border-left: 3px solid #d21f3c; padding-left: 5px; }
QLabel[durum="iyi"]  { color: #3fdc7f; font-weight: bold; }
QLabel#degerEtiketi[durum="iyi"] { color: #3fdc7f; font-weight: bold; }
QLabel[durum="orta"] { color: #f5b324; font-weight: bold; }
QLabel#degerEtiketi[durum="orta"] { color: #f5b324; font-weight: bold; }
QLabel[durum="kotu"] { color: #ff5b52; font-weight: bold; }
QLabel#degerEtiketi[durum="kotu"] { color: #ff5b52; font-weight: bold; }
QSplitter::handle  { background: #1f1f23; }
QScrollBar:vertical   { background: #121214; width: 10px; margin: 0; border: none; }
QScrollBar:horizontal { background: #121214; height: 10px; margin: 0; border: none; }
QScrollBar::handle    { background: #3a3a42; border-radius: 4px; min-height: 24px; min-width: 24px; }
QScrollBar::handle:hover { background: #55555e; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QTabWidget::pane      { border: 1px solid #2e2e34; border-radius: 4px; top: -1px; }
QTabBar::tab          { background: #141417; color: #9b9ba3; border: 1px solid #2e2e34; border-bottom: 2px solid #141417;
                        padding: 5px 4px; border-top-left-radius: 4px; border-top-right-radius: 4px; }
QTabBar::tab:hover    { color: #ededed; }
QTabBar::tab:selected { background: #0e0e10; color: #ffffff; font-weight: bold; border-bottom: 2px solid #d21f3c; }
QCheckBox::indicator  { width: 14px; height: 14px; border: 1px solid #55555e; border-radius: 3px; background: #18181b; }
QCheckBox::indicator:checked { background: #d21f3c; border-color: #d21f3c; image: url("@SIMGE@/tik_acik.svg"); }
QWidget#komutaSeridi  { border-bottom: 1px solid #d21f3c; }
QWidget#komutaSeridi QPushButton { padding: 4px 6px; }
QToolTip              { background: #18181b; color: #ededed; border: 1px solid #3a3a42; }
QAbstractItemView     { selection-background-color: #34343c; selection-color: #ffffff; }
QProgressBar          { background: #18181b; border: 1px solid #3a3a42; border-radius: 4px; text-align: center; }
QProgressBar::chunk   { background: #d21f3c; border-radius: 3px; }
"""

ACIK = """
QWidget            { background: #f3f4f6; color: #1f2328; font-size: 10pt; }
QGroupBox          { border: 1px solid #c8ccd2; border-radius: 6px; margin-top: 14px; padding: 6px; }
QGroupBox::title   { subcontrol-origin: margin; left: 8px; padding: 0 4px; color: #2457c5; font-weight: bold; }
QPushButton        { background: #ffffff; border: 1px solid #b8bec7; border-radius: 4px; padding: 6px 10px; }
QPushButton:hover  { background: #e8ebef; }
QPushButton:pressed{ background: #d6dae0; }
QPushButton:disabled { color: #9aa0a8; }
QPushButton#tehlikeButonu { background: #fde2e4; border-color: #c94f5b; }
QPushButton#onayButonu { background: #e3f4e6; border-color: #4f9a5f; }
QPushButton#acilButonu { background: #c62828; border: 2px solid #8e0000; color: #ffffff; font-weight: bold; font-size: 11pt; }
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {
    background: #ffffff; border: 1px solid #b8bec7; border-radius: 4px; padding: 3px; }
QPlainTextEdit     { background: #ffffff; border: 1px solid #c8ccd2; font-family: Consolas, monospace; }
QLabel#degerEtiketi{ font-family: Consolas, monospace; font-size: 11pt; color: #000000; }
QLabel#baslikEtiketi { color: #5b636e; }
QLabel[durum="iyi"]  { color: #2e7d3a; font-weight: bold; }
QLabel#degerEtiketi[durum="iyi"] { color: #2e7d3a; font-weight: bold; }
QLabel[durum="orta"] { color: #a86b00; font-weight: bold; }
QLabel#degerEtiketi[durum="orta"] { color: #a86b00; font-weight: bold; }
QLabel[durum="kotu"] { color: #c62828; font-weight: bold; }
QLabel#degerEtiketi[durum="kotu"] { color: #c62828; font-weight: bold; }
QSplitter::handle  { background: #d6dae0; }
QScrollBar:vertical   { background: #e6e8eb; width: 10px; margin: 0; border: none; }
QScrollBar:horizontal { background: #e6e8eb; height: 10px; margin: 0; border: none; }
QScrollBar::handle    { background: #b8bec7; border-radius: 4px; min-height: 24px; min-width: 24px; }
QScrollBar::handle:hover { background: #8f97a3; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QTabWidget::pane      { border: 1px solid #c8ccd2; border-radius: 4px; top: -1px; }
QTabBar::tab          { background: #e8ebef; color: #5b636e; border: 1px solid #c8ccd2; border-bottom: none;
                        padding: 5px 9px; border-top-left-radius: 4px; border-top-right-radius: 4px; }
QTabBar::tab:selected { background: #f3f4f6; color: #2457c5; font-weight: bold; }
QCheckBox::indicator  { width: 14px; height: 14px; border: 1px solid #8f97a3; border-radius: 3px; background: #e8ebef; }
QCheckBox::indicator:checked { background: #2457c5; border-color: #2457c5; image: url("@SIMGE@/tik_acik.svg"); }
"""

TEMALAR = {"koyu": KOYU.replace("@SIMGE@", _SIMGE), "acik": ACIK.replace("@SIMGE@", _SIMGE)}


def durum_ayarla(etiket, durum: str):
    """Bir QLabel'ın 'durum' özelliğini değiştirip rengini güncellemek için.

    QSS'teki [durum="iyi"] seçicisi bu özelliğe bakar. Özellik değişince Qt
    stili kendiliğinden yeniden uygulamaz; unpolish/polish ile 'yeniden boya'
    demek gerekir. (Bu Qt'nin bilinen bir inceliğidir.)
    """
    etiket.setProperty("durum", durum)
    etiket.style().unpolish(etiket)
    etiket.style().polish(etiket)
