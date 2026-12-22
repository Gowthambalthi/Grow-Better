$ErrorActionPreference = "SilentlyContinue"
$repo = "C:\Users\goutham\openalgo"
$python = "C:\Users\goutham\AppData\Local\Programs\Python\Python312\python.exe"
$outLog = "$repo\data\server_stdout.log"
$errLog = "$repo\data\server_stderr.log"

$healthy = $false
$listening = Get-NetTCPConnection -LocalPort 4000 -State Listen -ErrorAction SilentlyContinue
if ($listening) {
    try {
        $ping = Invoke-RestMethod -Uri "http://127.0.0.1:4000/api/market/indices" -TimeoutSec 5
        if ($ping) { $healthy = $true }
    } catch {}
}

if (-not $healthy) {
    if ($listening) {
        $listening | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
        Start-Sleep -Milliseconds 400
    }
    Set-Location $repo
    & $python -u -m uvicorn backend_py.server:socket_app --host 127.0.0.1 --port 4000 1>> $outLog 2>> $errLog
}
