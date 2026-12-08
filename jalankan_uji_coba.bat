@echo off
cd /d "%~dp0"
title Anugrah Keuangan - Uji Coba
where python >nul 2>nul || goto nopython
if not exist anugrah_keuangan.py goto nopy
if not exist config.json goto nocfg
echo Menjalankan Anugrah Keuangan langsung dari kode, tanpa membuat exe atau installer...
echo Tutup jendela aplikasi untuk mengakhiri uji coba.
python anugrah_keuangan.py
if errorlevel 1 goto gagal
goto :eof
:nopython
echo Python belum terpasang atau belum masuk PATH.
echo Pasang Python 3 dari python.org dan centang Add Python to PATH.
goto selesai
:nopy
echo File anugrah_keuangan.py tidak ada di folder ini. Taruh file ini satu folder dengannya.
goto selesai
:nocfg
echo File config.json tidak ada di folder ini. Taruh file ini satu folder dengannya.
goto selesai
:gagal
echo.
echo Aplikasi berhenti dengan error. Kirim tampilan di atas ke saya.
:selesai
pause
