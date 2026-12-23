@echo off
cd /d "%~dp0"
set PYTHONPATH=
echo Daftar job:
dir /b /ad projects
echo.
set JOB=
set CLIP=
set GAME2=
set /p JOB=Nama job: 
set /p CLIP=Nama clip (Enter = clip01): 
if "%CLIP%"=="" set CLIP=clip01
set /p GAME2=Waktu mulai game kedua, mis. 00:12:30 (Enter = cuma 1 game): 
if "%GAME2%"=="" (
  .venv\Scripts\python.exe tools\pick_layout.py "projects\%JOB%" %CLIP%
) else (
  .venv\Scripts\python.exe tools\pick_layout.py "projects\%JOB%" %CLIP% --game2-in %GAME2%
)
pause
