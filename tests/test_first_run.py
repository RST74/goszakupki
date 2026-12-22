import json
import os
from contextlib import ExitStack
from pathlib import Path
import shutil
import socket
import subprocess
from unittest.mock import Mock, patch

import pytest

import launch


def test_address_selection(monkeypatch):
    assert launch.choose_ip(["192.168.1.9"]) == "192.168.1.9"
    options = ["192.168.1.9", "10.1.0.4"]
    assert launch.choose_ip(options, options[1]) == options[1]
    with pytest.raises(RuntimeError):
        launch.choose_ip([])
    monkeypatch.setattr("builtins.input", lambda _: "2")
    assert launch.choose_ip(options) == options[1]
    monkeypatch.setattr("builtins.input", lambda _: "")
    with pytest.raises(RuntimeError):
        launch.choose_ip(options[:1], options[1])


def test_skip_virtual_or_public_addresses(monkeypatch):
    monkeypatch.setattr(launch, "powershell", lambda command:
                        "192.168.2.3\n127.0.0.1\n169.254.1.1\n8.8.8.8\n192.168.2.3")
    assert launch.local_addresses() == ["192.168.2.3"]


def test_install_checks_entire_list(tmp_path, monkeypatch):
    monkeypatch.setattr(launch, "ROOT", tmp_path)
    (tmp_path / "requirements.txt").write_text("first==1\nsecond==2\n")
    runner = Mock(return_value=subprocess.CompletedProcess([], 0))
    monkeypatch.setattr(subprocess, "run", runner)
    with patch("importlib.metadata.version", side_effect=["1", "1"]):
        launch.dependencies()
    assert runner.call_args_list[0].args[0][3:5] == ["install", "-r"]
    runner.reset_mock()
    with patch("importlib.metadata.version", side_effect=["1", "2"]):
        launch.dependencies()
    assert runner.call_count == 1
    assert runner.call_args.args[0][-1] == "check"


def test_invalid_profile_not_replaced(tmp_path):
    path = tmp_path / "mobile-server.json"
    path.write_text("{bad")
    with pytest.raises(ValueError):
        launch.configure(path)
    assert path.read_text() == "{bad"


def test_cabinet_survives_no_network(monkeypatch, tmp_path):
    from urllib.request import urlopen
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(launch, "DB", tmp_path / "test.sqlite3")
    monkeypatch.setattr(launch, "dependencies", lambda: None)
    schedule = Mock(return_value="installed")
    monkeypatch.setattr(launch, "ensure_task", schedule)
    monkeypatch.setattr(launch, "local_addresses", lambda: [])
    opened = []
    monkeypatch.setattr(launch.webbrowser, "open", opened.append)

    def verify(pairing):
        assert pairing is None
        assert opened[0].startswith("http://127.0.0.1:")
        with urlopen(opened[0], timeout=3) as response:
            assert "Мои закупки" in response.read().decode()
        raise KeyboardInterrupt

    monkeypatch.setattr(launch, "wait_for_exit", verify)
    with pytest.raises(KeyboardInterrupt):
        launch.main()
    schedule.assert_called_once_with("install_schedule.ps1", "-Ensure")
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(os.name != "nt", reason="DPAPI and Windows PowerShell")
def test_first_run_and_existing_https(tmp_path, monkeypatch, capsys):
    import sqlite3
    from contextlib import closing
    from status_history import record

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(launch, "DB", tmp_path / "test.sqlite3")
    monkeypatch.setattr(launch, "local_addresses", lambda: ["127.0.0.1"])
    path = tmp_path / "Goszakupki/mobile-server.json"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    monkeypatch.setattr(launch, "DEFAULT_PORT", port)
    with ExitStack() as owner:
        url, token, pin = launch.mobile(owner, path)
        assert url == f"https://127.0.0.1:{port}"
        assert len(pin) == 64
        before = path.read_bytes()
        assert token.encode() not in before
        with closing(sqlite3.connect(launch.DB)) as db:
            record(db, "TEST", "First")
        with ExitStack() as second:
            assert launch.mobile(second, path) == (url, token, pin)
        assert path.read_bytes() == before
        # The existing PowerShell tools must be able to read the new DPAPI configuration.
        source = Path(launch.ROOT) / "start_mobile_server.ps1"
        monkeypatch.delenv("PSModulePath", raising=False)
        shutil.copy(source, tmp_path)
        result = subprocess.run(["powershell.exe", "-NoProfile", "-File",
                                 str(tmp_path / source.name), "-ShowConnection"],
                                capture_output=True, check=True, timeout=30)
        assert token.encode() in result.stdout and pin.encode() in result.stdout
        config = json.loads(before)
        config["cert"], config["key"] = launch.issue_certificate(path.parent, "127.0.0.1")
        path.write_text(json.dumps(config))
        with ExitStack() as wrong, pytest.raises((OSError, RuntimeError)):
            launch.mobile(wrong, path)
    captured = capsys.readouterr()
    assert token not in captured.out + captured.err
