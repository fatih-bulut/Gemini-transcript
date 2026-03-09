@echo off
chcp 65001 >nul
title Gemini Transkript Cikarici
cd /d "%~dp0"

echo ============================================
echo    Gemini Transkript Cikarici
echo ============================================
echo.

:: ---- Python bul ----
set "PYTHON="

:: Once .venv kontrolü
if exist "%~dp0.venv\Scripts\python.exe" (
    set "PYTHON=%~dp0.venv\Scripts\python.exe"
    echo [OK] .venv bulundu, kullaniliyor.
    goto :kurulum
)

:: Sistem Python
python --version >nul 2>&1
if %errorlevel% equ 0 (
    set "PYTHON=python"
    echo [OK] Sistem Python kullaniliyor.
    goto :kurulum
)

py --version >nul 2>&1
if %errorlevel% equ 0 (
    set "PYTHON=py"
    echo [OK] py launcher kullaniliyor.
    goto :kurulum
)

echo [HATA] Python bulunamadi!
echo Lutfen python.org adresinden Python 3.10+ kurun.
pause
exit /b 1

:kurulum
echo.

:: ---- Bagimliliklar (sadece eksikse kur) ----
"%PYTHON%" -c "import playwright, fpdf, win32crypt, Cryptodome" >nul 2>&1
if %errorlevel% neq 0 (
    echo [1/2] Gerekli paketler kuruluyor... (ilk calisma, bir kez yapilir)
    "%PYTHON%" -m pip install playwright fpdf2 pywin32 pycryptodome
    if %errorlevel% neq 0 (
        echo.
        echo [HATA] Paket kurulumu basarisiz!
        pause
        exit /b 1
    )
    echo.
)

:: ---- Playwright Chromium (sadece eksikse indir) ----
"%PYTHON%" -m playwright install --dry-run chromium >nul 2>&1
if %errorlevel% neq 0 (
    echo [2/2] Playwright Chromium indiriliyor... (ilk calisma, ~120 MB, bir kez yapilir)
    "%PYTHON%" -m playwright install chromium
    echo.
)

:: ---- Basla ----
echo Uygulama baslatiliyor...
echo.
"%PYTHON%" "%~dp0transkript_cikarici.py"

if %errorlevel% neq 0 (
    echo.
    echo [HATA] Uygulama beklenmedik sekilde kapandi.
    pause
)
