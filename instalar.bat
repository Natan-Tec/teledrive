@echo off
cd /d "%~dp0"
py -m pip install telethon
if errorlevel 1 (echo Falhou. Confira se o Python esta instalado.) else (echo Pronto! Abra o telegram_drive.pyw)
pause
