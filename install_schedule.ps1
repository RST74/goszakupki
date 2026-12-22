[CmdletBinding(SupportsShouldProcess)]
param([switch]$Weekdays, [switch]$Telegram, [switch]$Excel, [switch]$Ensure)
$ErrorActionPreference = 'Stop'
$name = 'GoszakupkiStatusMonitor'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$python = Join-Path $PSScriptRoot 'venv\Scripts\pythonw.exe'
$runner = Join-Path $PSScriptRoot 'scheduled_run.py'
if (!(Test-Path -LiteralPath $python)) { $python = Join-Path $PSScriptRoot 'venv\Scripts\python.exe' }
if (!(Test-Path -LiteralPath $python) -or !(Test-Path -LiteralPath $runner)) {
    throw 'Prepare venv and scheduled_run.py before installing the task.'
}
$existing = Get-ScheduledTask -TaskPath '\' | Where-Object TaskName -eq $name
if ($existing) {
    if (!$Ensure) { throw 'Task already exists. Review it before changing the schedule.' }
    $taskAction = $existing.Actions | Select-Object -First 1
    if ($taskAction.WorkingDirectory -ne $PSScriptRoot -or
        !$taskAction.Arguments -or !$taskAction.Arguments.Contains('"' + $runner + '"')) {
        throw 'GoszakupkiStatusMonitor belongs to a different project.'
    }
    if ($existing.State -eq 'Disabled') { return 'disabled' }
    # Keep manual schedules, including weekdays, Telegram and Excel.
    return 'existing'
}

$arguments = '-X utf8 "' + $runner + '"'
if ($Weekdays) { $arguments += ' --weekdays' }
if ($Telegram) { $arguments += ' --telegram' }
if ($Excel) { $arguments += ' --excel' }
$action = New-ScheduledTaskAction -Execute $python -Argument $arguments -WorkingDirectory $PSScriptRoot
$day = [datetime]::UtcNow.AddHours(3).Date
$triggers = foreach ($hour in 9..18) {
    $at = $day.AddHours($hour)
    if ($Weekdays) {
        $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At $at
    } else {
        $trigger = New-ScheduledTaskTrigger -Daily -At $at
    }
    # Without the explicit offset Windows treats the boundary as the PC's local time.
    $trigger.StartBoundary = $at.ToString("yyyy-MM-dd'T'HH:mm:ss", [Globalization.CultureInfo]::InvariantCulture) + '+03:00'
    $trigger
}
$principal = New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
if ($PSCmdlet.ShouldProcess($name, 'Register scheduled task for current user')) {
    Register-ScheduledTask -TaskName $name -Action $action -Trigger $triggers -Principal $principal -Settings $settings -ErrorAction Stop | Out-Null
    if ($Ensure) { return 'installed' }
    Write-Output "Installed $name (09:00-18:00 Minsk)"
}
