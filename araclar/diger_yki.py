import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from core.diger_yki import hepsini_ac

if __name__ == "__main__":
    hepsini_ac(lambda metin: print("  " + metin), qgc="--sadece-mp" not in sys.argv)
