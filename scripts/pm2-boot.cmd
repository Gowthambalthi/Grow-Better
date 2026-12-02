@echo off
rem Keep the GrowBetter server running across logons: restore the PM2 list, verify it is
rem actually serving, and start it from ecosystem.config.js if it is not.
rem Installed as a Startup shortcut so it needs no administrator rights.
cd /d "%~dp0.."
start "" /min "C:\Program Files\nodejs\node.exe" "scripts\pm2-boot.js"
