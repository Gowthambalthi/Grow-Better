param([switch]$Verify, [switch]$TestAlert)

$ErrorActionPreference = "SilentlyContinue"
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch {}
$repo = "C:\Users\goutham\openalgo"
$python = "C:\Users\goutham\AppData\Local\Programs\Python\Python312\python.exe"
$outLog = "$repo\data\server_stdout.log"
$errLog = "$repo\data\server_stderr.log"

function Get-IstClock {
    return (Get-Date).ToString("dd-MMM HH:mm") + " IST"
}

function Get-TelegramCreds {
    $tok = $env:TELEGRAM_BOT_TOKEN
    $cid = $env:TELEGRAM_CHAT_ID
    if (-not $tok -or -not $cid) {
        $envFile = Join-Path $repo ".env"
        if (Test-Path $envFile) {
            foreach ($line in (Get-Content -Path $envFile -ErrorAction SilentlyContinue)) {
                if ($line -match '^\s*TELEGRAM_BOT_TOKEN\s*=\s*(.*)\s*$') { $tok = $Matches[1].Trim().Trim('"').Trim("'") }
                elseif ($line -match '^\s*TELEGRAM_CHAT_ID\s*=\s*(.*)\s*$') { $cid = $Matches[1].Trim().Trim('"').Trim("'") }
            }
        }
    }
    return @($tok, $cid)
}

function Send-TelegramAlert {
    param([string]$Text)
    $creds = Get-TelegramCreds
    $tok = $creds[0]
    $cid = $creds[1]
    if (-not $tok -or -not $cid) { return $false }
    try {
        $payload = @{ chat_id = $cid; text = $Text; parse_mode = "HTML"; disable_web_page_preview = $true } | ConvertTo-Json -Compress
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($payload)
        Invoke-RestMethod -Uri "https://api.telegram.org/bot$tok/sendMessage" -Method Post -ContentType "application/json; charset=utf-8" -Body $bytes -TimeoutSec 10 | Out-Null
        return $true
    } catch { return $false }
}

function Test-AlertAllowed {
    param([string]$Name, [int]$Minutes = 10)
    $path = Join-Path $repo ("data\keepalive_{0}.last" -f $Name)
    $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    if (Test-Path $path) {
        try {
            $last = [int64](Get-Content -Path $path -TotalCount 1 -ErrorAction Stop)
            if (($now - $last) -lt ($Minutes * 60)) { return $false }
        } catch {}
    }
    Set-Content -Path $path -Value $now -Encoding ASCII -ErrorAction SilentlyContinue
    return $true
}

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

if ($TestAlert) {
    $sent = Send-TelegramAlert ("<b>OK: Grow Better alert test</b>`nThe keep-alive watchdog sent this message. You will get alerts when the server is down, unhealthy, or a restart fails. Time: {0}." -f (Get-IstClock))
    if ($sent) { Write-Output "telegram_test=ok" } else { Write-Output "telegram_test=failed" }
    exit 0
}

# Verify mode runs in a hidden background process after a restart.
# A cold start takes 1-3 minutes, so this waits before reporting the result.
if ($Verify) {
    $ok = $false
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 5
        if (Test-Healthy) { $ok = $true; break }
    }
    if ($ok) {
        Send-TelegramAlert ("<b>OK: Grow Better engine is UP</b>`nRestarted and healthy on port 4000 at {0}." -f (Get-IstClock))
    } else {
        Send-TelegramAlert ("<b>ALERT: Grow Better engine restart FAILED</b>`nPort 4000 did not become healthy within 2.5 minutes at {0}.`nCheck logs/server_live.log." -f (Get-IstClock))
    }
    exit 0
}

# Quick health check. A busy scan can make one call slow, so try a few times.
$healthy = $false
for ($i = 0; $i -lt 3; $i++) {
    if (Test-Healthy) { $healthy = $true; break }
    if ($i -lt 2) { Start-Sleep -Seconds 4 }
}
if ($healthy) {
    Remove-Item (Join-Path $repo "data\keepalive_unhealthy.count") -ErrorAction SilentlyContinue
    exit 0
}

# If the port is listening, the server is up or starting/busy. NEVER kill it:
# a cold start takes about a minute and a full history call can hold the loop for a while.
# Killing here is what stopped the server every few minutes. Let the next run check again.
if (Test-Listening) {
    $countFile = Join-Path $repo "data\keepalive_unhealthy.count"
    $count = 0
    if (Test-Path $countFile) {
        try { $count = [int](Get-Content -Path $countFile -TotalCount 1 -ErrorAction Stop) } catch {}
    }
    $count = $count + 1
    Set-Content -Path $countFile -Value $count -Encoding ASCII -ErrorAction SilentlyContinue
    if ($count -ge 2) {
        if (Test-AlertAllowed "unhealthy" 30) {
            Send-TelegramAlert ("<b>WARNING: Grow Better engine is not healthy</b>`nPort 4000 is open, but the health check failed {0} times in a row at {1}.`nCheck logs/server_live.log." -f $count, (Get-IstClock))
        }
    }
    exit 0
}

# Port is free: the server is down. Alert, then start it DETACHED through WMI, so the server is
# not a child of this script or of the keep-alive task. Windows stops the task on idle end / battery change.
Remove-Item (Join-Path $repo "data\keepalive_unhealthy.count") -ErrorAction SilentlyContinue
if (Test-AlertAllowed "down" 10) {
    Send-TelegramAlert ("<b>ALERT: Grow Better engine is DOWN</b>`nPort 4000 is not running at {0}.`nRestarting the server now..." -f (Get-IstClock))
}

$started = $false
try {
    $inner = "`"$python`" `"$repo\scripts\run_server_detached.py`""
    $res = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $inner; CurrentDirectory = $repo }
    if ($res -and $res.ReturnValue -eq 0) { $started = $true }
} catch {}

if (-not $started) {
    # Fallback: start the windowless launcher, detached from this script's process tree.
    try {
        Start-Process -FilePath $python -ArgumentList "$repo\scripts\run_server_detached.py" -WorkingDirectory $repo -WindowStyle Hidden
        $started = $true
    } catch {}
}

if (-not $started) {
    Send-TelegramAlert ("<b>ALERT: Grow Better engine restart FAILED</b>`nCould not launch the server at {0}.`nCheck logs/server_live.log." -f (Get-IstClock))
    exit 0
}

# Start the result checker in the background; it sends a Telegram message after the cold start.
try {
    Start-Process -FilePath "powershell.exe" -ArgumentList "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Verify" -WindowStyle Hidden
} catch {}
exit 0
