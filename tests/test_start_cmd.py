"""The bytes in GitHub source ZIPs come from Git, without checkout conversion."""
import os
from pathlib import Path
import subprocess
import venv

import pytest


ROOT = Path(__file__).resolve().parents[1]


def test_cmd_windows_line_endings():
    data = (ROOT / "Start.cmd").read_bytes()
    assert data.endswith(b"\r\n")
    assert b"\n" not in data.replace(b"\r\n", b"")
    if (ROOT / ".git").exists():
        # A local autocrlf checkout can conceal a broken LF-only download.
        index = subprocess.check_output(["git", "show", ":Start.cmd"], cwd=ROOT)
        assert b"\n" not in index.replace(b"\r\n", b"")


@pytest.mark.skipif(os.name != "nt", reason="Windows command processor")
def test_cmd_from_zip(tmp_path):
    project = tmp_path / "Проект из ZIP"
    project.mkdir()
    (project / "Start.cmd").write_bytes((ROOT / "Start.cmd").read_bytes())
    (project / "launch.py").write_text("print('BOOT_OK')", encoding="ascii")
    # Keep WinGet, py.exe and installed user Python off the simulated clean machine.
    env = dict(os.environ, PATH=str(Path(os.environ["SystemRoot"]) / "System32"),
               LOCALAPPDATA=str(tmp_path))

    def run():
        return subprocess.run(["cmd.exe", "/d", "/c", "Start.cmd"], input=b"x\r\n",
                              cwd=project, env=env, capture_output=True, timeout=30)

    missing = run()
    assert missing.returncode == 1
    assert b"https://www.python.org/downloads/release/python-31210/" in missing.stdout
    assert not missing.stderr
    venv.EnvBuilder(with_pip=False).create(project / "venv")
    ready = run()
    assert ready.returncode == 0 and b"BOOT_OK" in ready.stdout
    assert not ready.stderr
