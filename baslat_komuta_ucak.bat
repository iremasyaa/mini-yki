@echo off
REM ==========================================================================
REM  baslat_komuta_ucak.bat  -  ARES KOMUTA (Surum 4), GERCEK UCAK / YARISMA
REM ==========================================================================
REM  Simulasyon, deneme sunucusu ve Jetson taklidi ACILMAZ; sadece Komuta acilir.
REM  Ucaga baglanmak: "Ayarlar..." (telsizin COM portu / UDP) -> "MAVLink Baglan".
REM  Yarisma gunu ayarlari (sunucu adresi, sifre, takim no, FTP, irtifa
REM  sinirlari): parametreler.ini (Not Defteri ile acilir).
REM  Jetson anlik kilit mesajlari: UDP 14650. Windows Guvenlik Duvari Python
REM  icin izin sorarsa "Ozel ag"a izin verin.
REM
REM  Mission Planner kuruluysa onu da acar (zaten aciksa ikinci kez acmaz).
REM  QGroundControl ACILMAZ: tek telsizden iki program birden parametre
REM  indirirse 57600 baud hat uzun sure dolar. Gerekirse ust cubuktaki QGC
REM  dugmesi acar. MP de acilmasin istiyorsan:  set DIGER_YKI=0
REM  MP / QGC koprusu ACIK gelir (tek telsizle uc yer istasyonu); ikisi de
REM  KENDILIGINDEN baglanir: QGroundControl UDP 14550, Mission Planner UDP 14551.
REM  Ust cubuktaki QGC / MP dugmeleri o programi one getirir (kapaliysa acar).
REM  Kopruyu kapatmak icin: Diger menusu -> MP / QGC koprusu.
REM  Rota ve sinir ucak uzerinden paylasilir: MP / QGC ucaga yukleyince
REM  Komuta kendiliginden yeniden ceker; Komuta yukleyince MP'de "Read",
REM  QGC'de Plan ekraninda "Download" ile gorunur.
REM
REM  Simulasyonla denemek icin: baslat_komuta.bat
REM ==========================================================================
cd /d "%~dp0"
set PY=venv\Scripts\python.exe
if exist %PY% goto ac
echo.
echo HATA: Sanal ortam bulunamadi. Once bir kez baslat_komuta.bat
echo calistirin; kutuphaneleri o kurar.
pause
exit /b 1
:ac
set DIGER_YKI=1
if "%DIGER_YKI%"=="0" goto arayuz
REM Sira onemli: once QGC (UDP 14550'yi o tutsun), sonra MP (14551). Ayrinti:
REM src\core\diger_yki.py
echo Mission Planner aciliyor...
%PY% araclar\diger_yki.py --sadece-mp
:arayuz
title ARES Komuta - gercek ucak - bu pencereyi kapatma, hata olursa burada yazar
REM Temiz baslangic (--temiz): onceki oturumun siniri ve rota hafizasi gelmez. Ucaktaki
REM rotaya dokunulmaz (ucagin ucacagi rota odur); haritada o gorunur.
%PY% src\main.py --v4 --kopru --temiz %*
exit /b 0
