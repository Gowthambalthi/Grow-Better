@echo off
title GrowBetter OpenAlgo - Auto-Restart Engine
cd /d "c:\Users\goutham\openalgo"

echo ========================================================
echo GROWBETTER OPENALGO - RESILIENT AUTO-RESTART ENGINE
echo ========================================================
echo.
echo If the server stops or crashes, it will automatically restart!
echo To stop completely, press Ctrl+C.
echo.

node scripts/server_supervisor.js

pause
