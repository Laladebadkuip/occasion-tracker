@echo off
cd /d "%~dp0"
where python >nul 2>nul || (echo Python is not installed. Get it from https://www.python.org/downloads/ and tick "Add python.exe to PATH". & pause & exit /b)
python -m pip install --quiet --disable-pip-version-check -r requirements.txt
start "" http://localhost:8642
python server.py
pause
