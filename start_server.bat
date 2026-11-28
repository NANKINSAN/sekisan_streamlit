@echo off
chcp 65001 > nul
cd /d "%~dp0"
echo Sekisan App (サーバー共有モード: ポート 8501) を起動します...
echo 他のPCからは http://<このPCのIPアドレス>:8501 でアクセスできます。
uv run streamlit run app.py --server.address 0.0.0.0 --server.port 8501 --server.headless true --browser.gatherUsageStats=false
pause
