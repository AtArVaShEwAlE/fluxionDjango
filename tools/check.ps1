param([string]$Only = '')
$total = [Diagnostics.Stopwatch]::StartNew()
foreach ($t in Get-ChildItem tools -Filter "test_*$Only*.py") {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $out = python $t.FullName 2>$null | Select-String 'FAIL|checks,' -CaseSensitive
    if (-not $out) { $out = 'CRASH or no summary' }
    '{0,6:N1}s  {1}: {2}' -f $sw.Elapsed.TotalSeconds, $t.BaseName, ($out -join ' | ')
}
'Total {0:N0}s' -f $total.Elapsed.TotalSeconds
