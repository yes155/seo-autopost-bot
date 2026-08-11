@echo off
cd /d "%~dp0"
if exist .venv\Scripts\python.exe (
    start "" http://127.0.0.1:8000
    .venv\Scripts\python.exe dashboard.py
) else (
    echo Virtual environment not found. Please run setup first.
    pause
)
