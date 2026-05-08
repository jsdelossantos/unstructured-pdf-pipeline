@echo off
echo ============================================
echo  Saan sa UdD - EXE Builder
echo ============================================
echo.

REM Check if pyinstaller is installed
python -m PyInstaller --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [!] PyInstaller not found. Installing now...
    pip install pyinstaller
    echo.
)

REM Check if pdfplumber is installed
python -c "import pdfplumber" >nul 2>&1
if %errorlevel% neq 0 (
    echo [!] pdfplumber not found. Installing now...
    pip install pdfplumber
    echo.
)

echo [*] Building EXE... (this may take 1-2 minutes)
echo.

python -m PyInstaller ^
    --onefile ^
    --windowed ^
    --name "SaanSaUdD_Tool" ^
    --icon NONE ^
    app.py

echo.
if exist "dist\SaanSaUdD_Tool.exe" (
    echo ============================================
    echo  SUCCESS! EXE is ready:
    echo  dist\SaanSaUdD_Tool.exe
    echo ============================================
) else (
    echo [!] Build may have failed. Check the output above for errors.
)

pause
