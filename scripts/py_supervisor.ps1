# Resilient auto-restart supervisor for Grow Better Python Backend (port 4000)
$ErrorActionPreference = "SilentlyContinue"
Set-Location "c:\Users\goutham\openalgo"
$py = "C:\Users\goutham\AppData\Local\Programs\Python\Python312\python.exe"
$logDir = "c:\Users\goutham\openalgo\logs"
if (!(Test-Path $logDir)) { New-Item -ItemType Directory -Path $logDir | Out-Null }

while ($true) {
    $listening = Get-NetTCPConnection -LocalPort 4000 -State Listen -ErrorAction SilentlyContinue
    if (-not $listening) {
        $p = Start-Process -FilePath $py -ArgumentList "-u -m uvicorn backend_py.server:socket_app --host 127.0.0.1 --port 4000" -WorkingDirectory "c:\Users\goutham\openalgo" -WindowStyle Hidden -RedirectStandardOutput "$logDir\server_out.log" -RedirectStandardError "$logDir\server_err.log" -PassThru
        $p.WaitForExit()
    }
    Start-Sleep -Seconds 3
}
