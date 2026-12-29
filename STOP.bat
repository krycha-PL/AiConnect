@echo off
taskkill /F /IM python.exe /T 2>nul
taskkill /F /IM llama-server.exe /T 2>nul
echo Server AI Studio zatrzymany!
timeout /t 2 >nul
