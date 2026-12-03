@echo off
cd /d "%~dp0"
py -m pip install telethon pyinstaller
py -m PyInstaller --onefile --noconsole --name TelegramDrive telegram_drive.pyw
echo O EXE fica na pasta dist
pause
