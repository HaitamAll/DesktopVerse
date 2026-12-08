param(
    [int]$TargetPid,
    [int]$Samples = 3,
    [int]$Interval = 1
)

$sets = Get-Counter '\GPU Engine(*)\Utilization Percentage' `
    -SampleInterval $Interval `
    -MaxSamples $Samples `
    -ErrorAction SilentlyContinue

foreach ($set in $sets) {
    $values = $set.CounterSamples |
        Where-Object { $_.InstanceName -like "*pid_$TargetPid*engtype_3d*" } |
        ForEach-Object { $_.CookedValue }
    if ($values) {
        [math]::Round((($values | Measure-Object -Sum).Sum), 2)
    } else {
        0
    }
}
