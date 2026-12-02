# scripts/keep-awake.ps1
# Prevents Windows from sleeping or idling while trading engine is running

try {
    Add-Type -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);' -Name 'SleepPreventer' -Namespace 'Win32' -ErrorAction Stop
} catch {
    # Type might already be defined in this process
}

# 0x80000001 = ES_CONTINUOUS (0x80000000) | ES_SYSTEM_REQUIRED (0x00000001)
# 0x80000041 adds ES_AWAYMODE_REQUIRED (0x00000040) for modern standby laptops
$flags = [uint32]2147483713 # 0x80000041

while ($true) {
    try {
        [Win32.SleepPreventer]::SetThreadExecutionState($flags) | Out-Null
    } catch {}
    Start-Sleep -Seconds 60
}
