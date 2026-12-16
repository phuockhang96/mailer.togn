@echo off
setlocal
echo ============================================
echo   mailer.togn - Windows EXE Builder
echo ============================================

where python >nul 2>nul
if errorlevel 1 (
    echo [LOI] Khong tim thay Python. Hay cai Python 3.10+ tu https://www.python.org/downloads/
    pause
    exit /b 1
)

if not exist ".venv-win" (
    echo [1/4] Dang tao moi truong ao .venv-win ...
    python -m venv .venv-win
)

echo [2/4] Dang cai dat thu vien ...
.venv-win\Scripts\python.exe -m pip install --upgrade pip
.venv-win\Scripts\pip.exe install -r requirements-dev.txt
if errorlevel 1 (
    echo [LOI] Cai thu vien that bai.
    pause
    exit /b 1
)

echo [3/4] Dang chay kiem thu tu dong ...
.venv-win\Scripts\pytest.exe
if errorlevel 1 (
    echo [LOI] Co test that bai, dung dong goi.
    pause
    exit /b 1
)

echo [4/4] Dang dong goi file dist\mailer.togn.exe ...
.venv-win\Scripts\pyinstaller.exe --clean --noconfirm bulk_mailer.spec
if errorlevel 1 (
    echo [LOI] Dong goi PyInstaller that bai.
    pause
    exit /b 1
)

echo.
echo ============================================
echo   THANH CONG! File EXE nam tai:
echo   dist\mailer.togn.exe
echo ============================================
pause
