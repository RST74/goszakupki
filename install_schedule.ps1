[CmdletBinding(SupportsShouldProcess)]
param([switch]$Weekdays, [switch]$Telegram, [switch]$Excel)
$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot 'venv\Scripts\python.exe'
$watchlist = Join-Path $PSScriptRoot 'watchlist.txt'
if (!(Test-Path -LiteralPath $python) -or !(Test-Path -LiteralPath $watchlist)) {
    throw 'Prepare venv and watchlist.txt before installing the task.'
}
$zone = [TimeZoneInfo]::Local
$otherOffsets = 1..12 | Where-Object { $zone.GetUtcOffset([datetime]::new([datetime]::Today.Year, $_, 15)).TotalHours -ne 3 }
if ($otherOffsets) {
    throw 'Configure this task on a PC using Minsk time (UTC+3 year-round).'
}
$runner = Join-Path $PSScriptRoot 'scheduled_run.py'
$arguments = '-X utf8 "' + $runner + '"'
if ($Weekdays) { $arguments += ' --weekdays' }
if ($Telegram) { $arguments += ' --telegram' }
if ($Excel) { $arguments += ' --excel' }
$action = New-ScheduledTaskAction -Execute $python -Argument $arguments -WorkingDirectory $PSScriptRoot
$triggers = foreach ($hour in 9..18) {
    $at = [DateTime]::Today.AddHours($hour)
    if ($Weekdays) {
        New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At $at
    } else {
        New-ScheduledTaskTrigger -Daily -At $at
    }
}
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
if ($PSCmdlet.ShouldProcess('GoszakupkiStatusMonitor', 'Register scheduled task for current user')) {
    Register-ScheduledTask -TaskName 'GoszakupkiStatusMonitor' -Action $action -Trigger $triggers -Settings $settings -ErrorAction Stop
}
