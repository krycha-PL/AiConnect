@echo off
cd /d C:\AI_System\app
powershell -WindowStyle Hidden -Command "Start-Process -FilePath 'C:\AI_System\app\venv\Scripts\python.exe' -ArgumentList '-m uvicorn main:app --host 0.0.0.0 --port 8000' -WorkingDirectory 'C:\AI_System\app' -WindowStyle Hidden"
echo Server AI Studio uruchomiony w tle!
timeout /t 2 >nul
