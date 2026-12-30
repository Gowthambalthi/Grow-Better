$ErrorActionPreference = "SilentlyContinue"
$repo = "C:\Users\goutham\openalgo"
$python = "C:\Users\goutham\AppData\Local\Programs\Python\Python312\python.exe"
$outLog = "$repo\data\server_stdout.log"
$errLog = "$repo\data\server_stderr.log"

function Test-Healthy {
    try {
        $ping = Invoke-RestMethod -Uri "http://127.0.0.1:4000/api/market/indices" -TimeoutSec 6
        if ($ping) { return $true }
    } catch {}
    return $false
}

function Test-Listening {
    $c = Get-NetTCPConnection -LocalPort 4000 -State Listen -ErrorAction SilentlyContinue
    return [bool]$c
}

# Quick health check. A busy scan can make one call slow, so try a few times.
for ($i = 0; $i -lt 3; $i++) {
    if (Test-Healthy) { exit 0 }
    if ($i -lt 2) { Start-Sleep -Seconds 4 }
}

# If the port is listening, the server is up or starting/busy. NEVER kill it:
# a cold start takes about a minute and a full history call can hold the loop for a while.
# Killing here is what stopped the server every few minutes. Let the next run check again.
if (Test-Listening) { exit 0 }

# Port is free: start the server DETACHED through WMI, so the server is not a child of this
# script or of the keep-alive task. Windows stops the task on idle end / battery change.
$started = $false
try {
    $inner = "`"$python`" `"$repo\scripts\run_server_detached.py`""
    $res = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $inner; CurrentDirectory = $repo }
    if ($res -and $res.ReturnValue -eq 0) { $started = $true }
} catch {}

if (-not $started) {
    # Fallback: start the windowless launcher, detached from this script's process tree.
    Start-Process -FilePath $python -ArgumentList "$repo\scripts\run_server_detached.py" -WorkingDirectory $repo -WindowStyle Hidden
}
exit 0
