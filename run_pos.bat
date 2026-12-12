@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Please run install.bat first.
    pause
    exit /b 1
)
if exist ".env" (
    set "RODDY_POS_STARTED=1"
    start "Roddy's Coffee Telegram Bot" /min ".venv\Scripts\python.exe" "telegram_bot.py"
    set "RODDY_POS_STARTED="
) else (
    echo Telegram bot not configured. Copy .env.example to .env and fill in the bot settings.
)
.venv\Scripts\python.exe -m streamlit run pos_app.py --server.address localhost --server.port 8502