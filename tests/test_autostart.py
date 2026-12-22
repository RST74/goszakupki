import os
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.skipif(os.name != "nt", reason="Windows Task Scheduler")
def test_autostart_task_lifecycle(tmp_path):
    root = Path(__file__).resolve().parents[1]
    shutil.copy(root / "mobile_autostart.ps1", tmp_path)
    test = tmp_path / "verify.ps1"
    test.write_text(r"""
$ErrorActionPreference = 'Stop'
Import-Module ScheduledTasks
$global:current = $null
$global:starts = 0
$global:stops = 0
# Use the Windows task builders, substituting only persistent scheduler operations.
function Get-ScheduledTask { param($TaskPath) $global:current }
function Register-ScheduledTask {
    param($TaskName,$TaskPath,$Description,$Action,$Trigger,$Settings,$Principal,[switch]$Force)
    if ($Action.Arguments -notlike '*-WindowStyle Hidden -File "*start_mobile_server.ps1"' -or
        $Action.Arguments.Contains('test-secret') -or $Action.WorkingDirectory -ne $PSScriptRoot) {
        throw 'Invalid launch command'
    }
    if ($Trigger.UserId -ne [Security.Principal.WindowsIdentity]::GetCurrent().Name -or
        $Principal.UserId -ne $Trigger.UserId -or $Settings.ExecutionTimeLimit -ne 'PT0S' -or
        $Settings.RestartCount -ne 10) { throw 'Incorrect task settings' }
    $global:current = [pscustomobject]@{TaskName=$TaskName;Description=$Description;State='Ready';Actions=@($Action)}
}
function Start-ScheduledTask { param($TaskName,$TaskPath) $global:starts++; $global:current.State='Running' }
function Stop-ScheduledTask { param($TaskName,$TaskPath) $global:stops++; $global:current.State='Ready' }
function Unregister-ScheduledTask { param($TaskName,$TaskPath,$Confirm) $global:current=$null }
function Get-ScheduledTaskInfo { param($TaskName,$TaskPath) [pscustomobject]@{LastTaskResult=267009} }
$launcher = Join-Path $PSScriptRoot 'mobile_autostart.ps1'
$env:LOCALAPPDATA = $PSScriptRoot
try {
    & $launcher Install
    throw 'Missing profile accepted'
} catch {
    if ($_.Exception.Message -notlike 'Configure HTTPS first*') { throw }
}
$dir = New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot 'Goszakupki')
$key = (New-Item -ItemType File -Path (Join-Path $dir.FullName 'key.pem')).FullName
$sealed = ConvertTo-SecureString 'test-secret' -AsPlainText -Force | ConvertFrom-SecureString
@{key=$key;cert=$key;token=$sealed;url='https://localhost:8766'} | ConvertTo-Json |
    Set-Content -LiteralPath (Join-Path $dir.FullName 'mobile-server.json') -Encoding UTF8
foreach ($file in @('venv\Scripts\python.exe','mobile_api.py','start_mobile_server.ps1')) {
    New-Item -ItemType File -Path (Join-Path $PSScriptRoot $file) -Force | Out-Null
}
& $launcher Install -WhatIf
if ($global:starts) { throw 'WhatIf started the task' }
if ((& $launcher Ensure) -ne 'installed') { throw 'First start failed' }
if ((& $launcher Ensure) -ne 'existing' -or $global:starts -ne 1) { throw 'Repeated start' }
$global:current.State='Disabled'
if ((& $launcher Ensure) -ne 'disabled' -or $global:starts -ne 1) { throw 'Enabled disabled task' }
$global:current.State='Ready'
if ((& $launcher Ensure) -ne 'started' -or $global:starts -ne 2) { throw 'Did not resume' }
if ((& $launcher Ensure -RestartServer) -ne 'started' -or $global:stops -ne 1) { throw 'Restart failed' }
& $launcher Status
& $launcher Install
& $launcher Remove
& $launcher Remove
if ($global:starts -ne 4 -or $global:stops -ne 3 -or $global:current) { throw 'Task lifecycle failed' }
""", encoding="utf-8-sig")
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    result = subprocess.run(["powershell.exe", "-NoProfile", "-File", str(test)],
                            env=env, capture_output=True, timeout=40)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
