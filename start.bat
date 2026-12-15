@echo off
REM Starts the app on Windows: uses .venv if it exists, then opens http://localhost:8000
cd /d "%~dp0"
if exist .venv\Scripts\activate.bat call .venv\Scripts\activate.bat
python server.py
