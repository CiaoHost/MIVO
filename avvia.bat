@echo off
chcp 65001 >nul
cd /d "%~dp0"
title MIVO
echo Installo/aggiorno le librerie di MIVO...
py -m pip install -U -r requirements.txt
if errorlevel 1 (
  echo.
  echo Errore durante l'installazione. Controlla la connessione internet.
  pause
  exit /b 1
)
echo.
echo Avvio MIVO... si aprira' nel browser. Per chiudere: Ctrl+C in questa finestra.
py -m streamlit run streamlit_app.py --server.fileWatcherType none
pause
