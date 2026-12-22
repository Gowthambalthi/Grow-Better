@echo off
title GrowBetter OpenAlgo Persistent Background Service Manager
cd /d "c:\Users\goutham\openalgo"

echo ========================================================
echo GROWBETTER OPENALGO BACKGROUND SERVICE CONTROLLER
echo ========================================================
echo.
echo Starting Node Server in 100%% Silent Background Mode...
wscript.exe "c:\Users\goutham\openalgo\start_background.vbs"

timeout /t 3 /nobreak >nul
echo.
echo Checking server status on http://localhost:4000...
powershell -Command "try { $res = Invoke-RestMethod -Uri 'http://localhost:4000/health'; Write-Host '[SUCCESS] GrowBetter Broker Server is ACTIVE and running silently in the background!' -ForegroundColor Green } catch { Write-Host '[NOTE] Server is booting up...' -ForegroundColor Yellow }"

echo.
echo You can open http://localhost:4000 in your browser.
echo Press any key to exit this window. The server will CONTINUE RUNNING in the background.
pause >nul
