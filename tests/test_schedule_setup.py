"""Exercise scheduler integration without registering anything on the test PC."""
from contextlib import ExitStack
from datetime import datetime
import os
from pathlib import Path
import shutil
import subprocess
from unittest.mock import Mock, call

import pytest

import launch
import scheduled_run


@pytest.mark.skipif(os.name != "nt", reason="Windows Task Scheduler")
def test_daily_task(tmp_path):
    shutil.copy(launch.ROOT / "install_schedule.ps1", tmp_path)
    test = tmp_path / "test.ps1"
    test.write_text(r"""
$ErrorActionPreference = 'Stop'
Import-Module ScheduledTasks
$global:saved = $null
$global:registrations = 0
function Get-ScheduledTask { param($TaskPath) $global:saved }
function Register-ScheduledTask {
    param($TaskName,$Action,$Trigger,$Principal,$Settings,$ErrorAction)
    if ($TaskName -ne 'GoszakupkiStatusMonitor' -or $Trigger.Count -ne 10) { throw 'Wrong task' }
    if ($Principal.RunLevel -ne 'Limited' -or $Principal.LogonType -ne 'Interactive' -or
        $Principal.UserId -ne [Security.Principal.WindowsIdentity]::GetCurrent().Name) { throw 'Principal' }
    if ($Settings.MultipleInstances -ne 'IgnoreNew') { throw 'Overlap permitted' }
    if ($Action.WorkingDirectory -ne $PSScriptRoot -or $Action.Execute -notlike '*\pythonw.exe') {
        throw 'Wrong working directory or interpreter'
    }
    for ($i=0; $i -lt 10; $i++) {
        $boundary = [DateTimeOffset]::Parse($Trigger[$i].StartBoundary)
        if ($boundary.UtcDateTime.Hour -ne (6+$i) -or $boundary.Minute -ne 0) { throw 'Incorrect time' }
        if (!$global:registrations -and $Trigger[$i].DaysInterval -ne 1) { throw 'Not daily' }
    }
    $global:saved = [pscustomobject]@{TaskName=$TaskName;State='Ready';Actions=@($Action)}
    $global:registrations++
}
foreach ($f in 'venv\Scripts\pythonw.exe','scheduled_run.py') {
    New-Item -ItemType File -Path (Join-Path $PSScriptRoot $f) -Force | Out-Null
}
$scriptFile = Join-Path $PSScriptRoot 'install_schedule.ps1'
& $scriptFile -Ensure -WhatIf
if ($global:registrations) { throw 'WhatIf registered task' }
if ((& $scriptFile -Ensure) -ne 'installed') { throw 'No confirmation' }
if ((& $scriptFile -Ensure) -ne 'existing' -or $global:registrations -ne 1) { throw 'Duplicate' }
if ($global:saved.Actions[0].Arguments -match '--') { throw 'Unrequested options' }
$global:saved = $null
& $scriptFile -Weekdays -Excel -Telegram
if ((& $scriptFile -Ensure) -ne 'existing' -or $global:registrations -ne 2 -or
    $global:saved.Actions[0].Arguments -notlike '*--weekdays --telegram --excel') { throw 'Options lost' }
$global:saved.State = 'Disabled'
if ((& $scriptFile -Ensure) -ne 'disabled') { throw 'Disabled task changed' }
$global:saved.Actions[0].WorkingDirectory = 'C:\Other'
try {
    & $scriptFile -Ensure
    throw 'Unrelated task accepted'
} catch {
    if ($_.Exception.Message -notlike '*different project*') { throw }
}
""", encoding="utf-8-sig")
    result = subprocess.run(["powershell.exe", "-NoProfile", "-File", str(test)],
                            env=launch.windows_env(), capture_output=True, timeout=40)
    assert result.returncode == 0, result.stderr.decode(errors="replace")


@pytest.mark.parametrize("contents", [None, "", "# Empty\n", "auc0003924869\nauc0003924869\n"])
def test_scheduled_first_run(tmp_path, contents, monkeypatch):
    monkeypatch.setattr(scheduled_run, "ROOT", tmp_path)
    monkeypatch.setattr("sys.argv", ["scheduled_run.py"])
    clock = Mock()
    clock.now.return_value = datetime(2026, 12, 12, 9)
    monkeypatch.setattr(scheduled_run, "datetime", clock)
    check = Mock(return_value=0)
    monkeypatch.setattr(scheduled_run, "check_numbers", check)
    if contents is not None:
        (tmp_path / "watchlist.txt").write_text(contents, encoding="utf-8")
    assert scheduled_run.main() == 0
    if contents and "auc" in contents:
        check.assert_called_once_with(["auc0003924869"], tmp_path / "history.sqlite3")
    else:
        check.assert_not_called()
        assert not (tmp_path / "history.sqlite3").exists()


def test_registration_failure_is_recoverable(monkeypatch):
    def denied(*args, **kwargs):
        raise subprocess.CalledProcessError(1, args[0])
    monkeypatch.setattr(subprocess, "run", denied)
    assert launch.ensure_task("install_schedule.ps1", "-Ensure") == "failed"


def test_wait_for_scheduled_listener_and_fallback(tmp_path, monkeypatch):
    path = tmp_path / "mobile-server.json"
    cert, key = launch.issue_certificate(tmp_path, "127.0.0.1")
    cfg = dict(cert=cert, key=key, bind="127.0.0.1", port=8766, url="https://127.0.0.1:8766")

    def configured(profile):
        profile.write_text("same", encoding="ascii")
        return cfg, "test"

    monkeypatch.setattr(launch, "configure", configured)
    task = Mock(side_effect=["installed", "existing", "failed"])
    monkeypatch.setattr(launch, "ensure_task", task)
    probe = Mock(side_effect=[ConnectionRefusedError(), None, None, None])
    monkeypatch.setattr(launch, "check_https", probe)
    server = Mock()
    monkeypatch.setattr(launch, "https_server", server)
    monkeypatch.setattr(launch, "serve", Mock())
    with ExitStack() as stack:
        first = launch.mobile(stack, path, autostart=True)
        assert launch.mobile(stack, path, autostart=True) == first
        server.assert_not_called()
        assert launch.mobile(stack, path, autostart=True) == first
        server.assert_called_once()
    assert task.call_args_list == [call("mobile_autostart.ps1", "Ensure", "-RestartServer"),
                                    call("mobile_autostart.ps1", "Ensure"),
                                    call("mobile_autostart.ps1", "Ensure")]
    assert probe.call_count == 4
