[CmdletBinding(SupportsShouldProcess)]
param([ValidateSet('Install', 'Status', 'Remove')][string]$Action = 'Install')

$ErrorActionPreference = 'Stop'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$name = 'GoszakupkiHTTPS-' + $identity.User.Value
$description = 'Goszakupki mobile HTTPS server for ' + $identity.User.Value
$existing = Get-ScheduledTask -TaskPath '\' | Where-Object TaskName -eq $name
if ($Action -eq 'Status') {
    if (!$existing) { Write-Output 'Not installed'; return }
    $existing | Select-Object TaskName, State
    Get-ScheduledTaskInfo -TaskName $name -TaskPath '\' |
        Select-Object LastRunTime, LastTaskResult
    return
}
if ($existing -and $existing.Description -ne $description) {
    throw 'Task name already in use by another application.'
}
if ($Action -eq 'Remove') {
    if ($existing -and $PSCmdlet.ShouldProcess($name, 'Stop and remove HTTPS task')) {
        if ($existing.State -in @('Running','Queued')) {
            Stop-ScheduledTask -TaskName $name -TaskPath '\'
        }
        Unregister-ScheduledTask -TaskName $name -TaskPath '\' -Confirm:$false
    }
    return
}

$configPath = Join-Path $env:LOCALAPPDATA 'Goszakupki\mobile-server.json'
if (!(Test-Path -LiteralPath $configPath -PathType Leaf)) {
    throw 'Configure HTTPS first with start_mobile_server.ps1 -Setup in this Windows account.'
}
$config = Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
$null = ConvertTo-SecureString $config.token
$launcher = Join-Path $PSScriptRoot 'start_mobile_server.ps1'
foreach ($path in @($launcher, (Join-Path $PSScriptRoot 'venv\Scripts\python.exe'),
                    (Join-Path $PSScriptRoot 'mobile_api.py'), $config.cert, $config.key)) {
    if (!(Test-Path -LiteralPath $path -PathType Leaf)) { throw "Required file missing: $path" }
}
$shell = Join-Path $PSHOME 'powershell.exe'
if ($PSVersionTable.PSEdition -eq 'Core') { $shell = Join-Path $PSHOME 'pwsh.exe' }
$arguments = '-NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -File "' + $launcher + '"'
$command = New-ScheduledTaskAction -Execute $shell -Argument $arguments -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity.Name
$principal = New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1)
if ($PSCmdlet.ShouldProcess($name, 'Register and start HTTPS server at sign-in')) {
    Register-ScheduledTask -TaskName $name -TaskPath '\' -Description $description -Action $command -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
    if ($existing -and $existing.State -in @('Running','Queued')) {
        Stop-ScheduledTask -TaskName $name -TaskPath '\'
    }
    Start-ScheduledTask -TaskName $name -TaskPath '\'
    Write-Output "Start requested for $($config.url). Check with .\mobile_autostart.ps1 Status"
}
