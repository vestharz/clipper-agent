@echo off
cd /d "%~dp0"
set PYTHONPATH=
set HF_HUB_DISABLE_SYMLINKS=1
set JOB=
set URL=
set NAMA=
set /p JOB=Nama job (huruf/angka, mis. xqc1): 
set /p URL=Link video: 
set /p NAMA=Nama atau istilah penting, pisah koma (boleh kosong): 
if "%JOB%"=="" goto gagal
ver >nul
if not exist "projects\%JOB%" powershell -NoProfile -ExecutionPolicy Bypass -File new-project.ps1 -Name "%JOB%"
if errorlevel 1 goto gagal
if not exist "projects\%JOB%\source\video.mp4" .venv\Scripts\python.exe tools\fetch_video.py "projects\%JOB%" "%URL%"
if errorlevel 1 goto gagal
.venv\Scripts\python.exe tools\draft_transcript.py "projects\%JOB%" --hotwords "%NAMA%"
if not errorlevel 1 goto selesai
echo.
echo Draf subtitle tidak bisa dibuat, jadi transkrip penuh pakai WhisperX (lebih lama)...
.venv\Scripts\python.exe tools\transcribe.py "projects\%JOB%"
if errorlevel 1 goto gagal
:selesai
echo.
echo SELESAI. Sekarang bilang ke agent:
echo    lanjutkan job %JOB%, pilih 5 kandidat
pause
exit /b 0
:gagal
echo.
echo GAGAL. Foto atau copy pesan error di atas.
pause
exit /b 1
