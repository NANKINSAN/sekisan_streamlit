@echo off
chcp 65001 > nul
cd /d "%~dp0"
echo Sekisan App (ローカルモード) を起動します...
uv run streamlit run app.py --browser.gatherUsageStats=false
pause
