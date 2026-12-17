@echo off
REM Builds a single-file Windows executable of the GUI with PyInstaller.
REM Run it on a machine where pip is allowed; copy dist\GSBC_BDR_Decoder.exe to the target PC.
cd /d "%~dp0.."
py -m pip install --upgrade pyinstaller
py -m PyInstaller --onefile --windowed --name GSBC_BDR_Decoder --hidden-import bdr_pdf --hidden-import bdr_decoder bdr_gui.py
echo.
echo Done: dist\GSBC_BDR_Decoder.exe
pause
