@echo off
chcp 65001 > nul
cd /d "%~dp0"
echo ========================================================
echo  Sekisan App 軽量化フォルダ配布ビルド (--onedir)
echo ========================================================

uv run pyinstaller ^
  --noconfirm ^
  --clean ^
  --onedir ^
  --name "SekisanApp" ^
  --collect-all streamlit ^
  --copy-metadata streamlit ^
  --add-data "app.py;." ^
  --add-data "utils;utils" ^
  --add-data "models;models" ^
  --add-data "controllers;controllers" ^
  --add-data "views;views" ^
  --exclude-module tkinter ^
  --exclude-module _tkinter ^
  --exclude-module unittest ^
  --exclude-module pytest ^
  --exclude-module matplotlib ^
  --exclude-module scipy ^
  --exclude-module IPython ^
  --exclude-module jupyter ^
  --exclude-module notebook ^
  --exclude-module PySide6 ^
  --exclude-module PyQt5 ^
  --exclude-module PyQt6 ^
  --exclude-module PIL.ImageQt ^
  --exclude-module sphinx ^
  --exclude-module docutils ^
  run_app.py

echo.
echo ビルド完了: dist\SekisanApp\ フォルダをZIP圧縮して配布してください。
pause
