$candles = (Get-Content C:\Users\goutham\openalgo\data\ohlcv_3y\NIFTY1.json -Raw | ConvertFrom-Json).candles
$closes = $candles | ForEach-Object {$_[4]}
$dates = $candles | ForEach-Object {$_[0]}
$vols = @{}
$counts = @{}

for ($i=20; $i -lt $closes.Count; $i++) {
    $returns = @()
    for ($j=$i-19; $j -le $i; $j++) {
        $ret = ($closes[$j] - $closes[$j-1]) / $closes[$j-1]
        $returns += $ret
    }
    $mean = ($returns | Measure-Object -Average).Average
    $var = ($returns | ForEach-Object {($_ - $mean) * ($_ - $mean)} | Measure-Object -Sum).Sum / 19
    $vol = [Math]::Sqrt($var) * [Math]::Sqrt(252) * 100
    $year = $dates[$i].Substring(0,4)
    if (-not $vols.ContainsKey($year)) { $vols[$year] = 0; $counts[$year] = 0 }
    $vols[$year] += $vol
    $counts[$year]++
}

$vols.Keys | Sort-Object | ForEach-Object {
    "$_ : $([Math]::Round($vols[$_]/$counts[$_],2))% avg realized vol over $($counts[$_]) days"
}
