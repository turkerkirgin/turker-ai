@echo off
rem Turker AI'i kaynak koddan baslatir. Ilk calistirmada gerekenleri kurar.
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  where py >nul 2>nul && (py -3 -m venv .venv) || (python -m venv .venv)
  if errorlevel 1 (
    echo Python 3.11 veya daha yenisi gerekli: https://www.python.org/downloads/
    pause
    exit /b 1
  )
)
if not exist ".venv\kurulum-tamam" (
  echo Gerekli paketler kuruluyor...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -e .
  if errorlevel 1 (
    echo Kurulum tamamlanamadi. Internet baglantini kontrol edip yeniden dene.
    pause
    exit /b 1
  )
  echo tamam> ".venv\kurulum-tamam"
)
start "" ".venv\Scripts\pythonw.exe" -m turkerai %*
