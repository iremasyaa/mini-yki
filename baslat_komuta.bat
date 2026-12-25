@echo off
REM ==========================================================================
REM  baslat_komuta.bat  -  ARES KOMUTA (Surum 4) + SIMULASYON
REM ==========================================================================
REM  Tek tikla simulasyonla calismak icin. Sirasiyla:
REM    1) QGroundControl ve Mission Planner kuruluysa onlari da acar (zaten
REM       aciksa ikinci kez acmaz) ve MP / QGC KOPRUSUNU acar. Ikisi de ucaga
REM       kopru uzerinden KENDILIGINDEN baglanir (QGC UDP 14550, MP UDP 14551).
REM    2) Sanal ortam ve kutuphaneler yoksa kurar (sadece ilk sefer).
REM    3) Simulasyonu (ArduPlane SITL) HER ACILISTA sifirdan Erzurum Havalimani'nda
REM       baslatir: onceki calistirmadan acik kalan simulasyon kapatilir (ucak yerde,
REM       DISARM; eski rota ve sinir ARES Komuta baglaninca silinir).
REM    4) Deneme yarisma sunucusunu ve Jetson taklidini acar.
REM    5) ARES Komuta'yi acar ve simulasyona KENDILIGINDEN baglanir (TCP 5762).
REM
REM  Rota ve sinir ucak uzerinden paylasilir: MP / QGC ucaga yukleyince Komuta
REM  kendiliginden yeniden ceker; Komuta yukleyince MP'de "Read", QGC'de Plan
REM  ekraninda "Download" ile gorunur. Ust cubuktaki QGC / MP dugmeleri o
REM  programi one getirir (kapaliysa acar).
REM
REM  Gercek ucak / yarisma gunu: baslat_komuta_ucak.bat. Kisayollar icin F1.
REM  (Eskiden bu isin simulasyon kismini baslat_mission_planner.bat yapiyordu;
REM   26 Kasim 2026'da buraya tasindi.)
REM ==========================================================================

cd /d "%~dp0"
set PY=venv\Scripts\python.exe

REM ---- Simulasyonun baslayacagi yer ------------------------------------------
REM  Sira: enlem,boylam,yukseklik (metre, deniz seviyesinden),burun yonu (derece)
REM  Erzurum Havalimani: referans noktasi, pist yonu 88 derece
set KONUM=39.955833,41.170556,1757,88
set KONUM_ADI=Erzurum Havalimani
REM  Siirt Havalimani gerekirse ustteki iki satirin yerine sunlari yaz
REM  (06 pistinin basi, pist yonu 62 derece):
REM    set KONUM=37.9750,41.8282,590,62
REM    set KONUM_ADI=Siirt Havalimani

REM ---- 1) Mission Planner ve QGroundControl kurulu mu? ----------------------
REM  Acilmalarini istemiyorsan alttaki satiri  set DIGER_YKI=0  yap.
set DIGER_YKI=1
set EKLER=
set MP_EXE=
if exist "%ProgramFiles(x86)%\Mission Planner\MissionPlanner.exe" set "MP_EXE=%ProgramFiles(x86)%\Mission Planner\MissionPlanner.exe"
if exist "%ProgramFiles%\Mission Planner\MissionPlanner.exe" set "MP_EXE=%ProgramFiles%\Mission Planner\MissionPlanner.exe"
set QGC_EXE=
if exist "%ProgramFiles%\QGroundControl\QGroundControl.exe" set "QGC_EXE=%ProgramFiles%\QGroundControl\QGroundControl.exe"
if exist "%ProgramFiles%\QGroundControl\bin\QGroundControl.exe" set "QGC_EXE=%ProgramFiles%\QGroundControl\bin\QGroundControl.exe"
if exist "%LOCALAPPDATA%\Programs\QGroundControl\QGroundControl.exe" set "QGC_EXE=%LOCALAPPDATA%\Programs\QGroundControl\QGroundControl.exe"
if exist "%LOCALAPPDATA%\Programs\QGroundControl\bin\QGroundControl.exe" set "QGC_EXE=%LOCALAPPDATA%\Programs\QGroundControl\bin\QGroundControl.exe"
if "%DIGER_YKI%"=="0" goto ortam
if not defined MP_EXE if not defined QGC_EXE goto ortam
set EKLER=--kopru
set DIGERLERINI_AC=1

REM ---- 2) Sanal ortam ve kutuphaneler (sadece ilk sefer) ---------------------
:ortam
if exist %PY% goto kutuphaneler
echo [1/3] Sanal ortam olusturuluyor...
python -m venv venv
if errorlevel 1 goto python_yok

:kutuphaneler
if exist venv\kurulum_tamam.txt goto kontrol
echo [2/3] Kutuphaneler kuruluyor. Ilk seferde birkac dakika surebilir...
%PY% -m pip install -r requirements.txt opencv-python
if errorlevel 1 goto kurulum_hatasi
echo tamam> venv\kurulum_tamam.txt

REM ---- 3) Simulasyon acik mi, 5762'yi kim tutuyor? ---------------------------
:kontrol
REM Onceki calistirmadan acik kalan yardimci pencereleri kapat.
taskkill /fi "WINDOWTITLE eq MiniYKI-yardimci*" /t /f >nul 2>&1
REM Onceki simulasyon da kapatilir: her acilis sifirdan baslasin (yoksa ucak
REM havada, eski rotasiyla kalir). Mission Planner / QGroundControl yeniden baglanir.
tasklist /fi "imagename eq ArduPlane.exe" 2>nul | find /i "ArduPlane.exe" >nul
if errorlevel 1 goto sim_kapali
echo Onceki simulasyon kapatiliyor, ucak sifirdan baslayacak...
taskkill /im ArduPlane.exe /f >nul 2>&1
set /a SAYAC=0
:sim_kapaniyor
timeout /t 1 /nobreak >nul
set /a SAYAC+=1
taskkill /im ArduPlane.exe /f >nul 2>&1
tasklist /fi "imagename eq ArduPlane.exe" 2>nul | find /i "ArduPlane.exe" >nul
if not errorlevel 1 if %SAYAC% lss 15 goto sim_kapaniyor
powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort 5762 -State Listen -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }" >nul 2>&1
if not errorlevel 1 if %SAYAC% lss 15 goto sim_kapaniyor
:sim_kapali
REM PowerShell ile 5762'yi dinleyen programa bakiyoruz (netstat ciktisi Turkce
REM Windows'ta farkli yazilabildigi icin ona guvenmiyoruz).
REM   cikis 0 = simulasyon zaten acik, 1 = kimse dinlemiyor, 2 = bir Python programi
REM   (muhtemelen elle acilmis deneme ucagi) dinliyor
powershell -NoProfile -Command "$l = @(Get-NetTCPConnection -LocalPort 5762 -State Listen -ErrorAction SilentlyContinue); if ($l.Count -eq 0) { exit 1 }; foreach ($c in $l) { $p = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue; if ($p -and $p.ProcessName -like 'python*') { exit 2 } }; exit 0" >nul 2>&1
if errorlevel 2 goto deneme_ucagi_acik
if errorlevel 1 goto simulasyonu_baslat
echo.
echo Simulasyon zaten acik, ARES Komuta ona baglanacak.
goto yardimcilar

:deneme_ucagi_acik
echo.
echo UYARI: 5762 portunu bir Python programi tutuyor (muhtemelen deneme ucagi).
echo ARES Komuta simulasyon yerine ona baglanabilir. O pencereyi kapatip
echo bu pencerede bir tusa bas. (Vazgecmek icin pencereyi kapat.)
pause >nul
goto kontrol

REM ---- 4) Simulasyonu baslat --------------------------------------------------
:simulasyonu_baslat
REM Mission Planner dosyalari Belgeler klasorunde tutar. Belgeler OneDrive'a
REM tasinmis olabilecegi icin gercek yerini Windows'a soruyoruz.
for /f "usebackq delims=" %%D in (`powershell -NoProfile -Command "[Environment]::GetFolderPath('MyDocuments')"`) do set BELGELER=%%D
set SITL=%BELGELER%\Mission Planner\sitl
if not exist "%SITL%\ArduPlane.exe" goto sitl_yok
echo.
echo Simulasyon acik degil, simdi baslatiliyor.
if not exist "%SITL%\plane" mkdir "%SITL%\plane"
REM Mission Planner'in kendi baslattigi simulasyonla ayni yer ve ayarlar:
REM   calisma klasoru sitl\plane (ayarlar eeprom.bin'de saklanir),
REM   varsayilan ayarlar sitl\models\plane.parm,
REM   --serial0 tcp:0 = 5760'i ac ama baglanti beklemeden basla.
start "SITL ArduPlane - simulasyon (kapatma)" /min /d "%SITL%\plane" "%SITL%\ArduPlane.exe" --model plane --speedup 1 --home "%KONUM%" --defaults ../models/plane.parm --serial0 tcp:0
echo Ucak %KONUM_ADI%'nda baslatiliyor, simulasyonun acilmasi bekleniyor...
set /a SAYAC=0
:sitl_bekle
timeout /t 1 /nobreak >nul
set /a SAYAC+=1
powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort 5762 -State Listen -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }" >nul 2>&1
if not errorlevel 1 goto yardimcilar
if %SAYAC% lss 30 goto sitl_bekle
echo.
echo UYARI: Simulasyon acilmadi. Gorev cubugundaki "SITL ArduPlane" penceresinde
echo bir hata yaziyor olabilir, ekran goruntusunu al.
pause
exit /b 1

REM ---- 5) Yardimci programlar -------------------------------------------------
:yardimcilar
echo [3/3] Programlar baslatiliyor...
start "MiniYKI-yardimci Deneme Sunucusu" /min cmd /k %PY% deneme_sunucu\deneme_sunucu.py
REM Jetson taklidi ANLIK kilit mesajlari yollar (UDP 14650)
start "MiniYKI-yardimci Deneme Jetson" /min cmd /k %PY% araclar\deneme_jetson.py
timeout /t 2 /nobreak >nul

REM ---- 6) QGroundControl ve Mission Planner (istendiyse, acik degilse) -------
REM Sira onemli: once QGC (UDP 14550'yi o tutsun), sonra MP (14551). Ayrinti:
REM src\core\diger_yki.py
if not defined DIGERLERINI_AC goto arayuz
echo QGroundControl ve Mission Planner aciliyor...
%PY% araclar\diger_yki.py

REM ---- 7) Arayuz --------------------------------------------------------------
:arayuz
title ARES Komuta arayuz kaydi (simulasyon) - bu pencereyi kapatma
echo.
echo ARES Komuta aciliyor ve simulasyona kendiliginden baglaniyor (TCP 5762).
if defined DIGERLERINI_AC echo QGroundControl ve Mission Planner kopru uzerinden kendiliginden baglanacak.
echo Bu pencereyi kapatma; hata olursa burada yazar.
echo.
REM Bu dosyaya verilen parametreler src\main.py'ye aynen gecer.
REM Temiz baslangic: onceki oturumun siniri ve rota hafizasi gelmez (--temiz),
REM simulasyondaki eski rota ve sinir silinir (--ucagi-temizle). Deneme sunucusuna
REM kendiliginden baglanilir (--sunucu): HSS ve QR oradan gelir.
%PY% src\main.py --v4 --baglan --sunucu --temiz --ucagi-temizle %EKLER% %*

REM ---- 8) Temizlik ------------------------------------------------------------
REM ARES Komuta kapaninca yardimci pencereler kapanir. Simulasyon acik kalir
REM (Mission Planner ve QGroundControl kullanmaya devam edebilsin diye);
REM kapatmak icin "SITL ArduPlane" penceresini kapat.
taskkill /fi "WINDOWTITLE eq MiniYKI-yardimci*" /t /f >nul 2>&1
exit /b 0

:sitl_yok
echo.
echo HATA: Simulasyon dosyasi bulunamadi:
echo   %SITL%\ArduPlane.exe
echo Once Mission Planner'da SIMULASYON sekmesinden Plane'i bir kez calistir,
echo dosyalari o indirir. Sonra bu dosyayi yeniden ac.
pause
exit /b 1

:python_yok
echo.
echo HATA: Python bulunamadi. Python kurulu mu? Kurarken "Add python.exe to PATH"
echo kutusunu isaretlemek gerekiyor.
pause
exit /b 1

:kurulum_hatasi
echo.
echo HATA: Kutuphaneler kurulamadi. Yukaridaki kirmizi yazilarin ekran
echo goruntusunu al.
pause
exit /b 1
