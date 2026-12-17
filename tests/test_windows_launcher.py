import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import ssl
import subprocess
import time
import venv
from contextlib import closing
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import pytest

from status_history import record


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell and DPAPI")
def test_launcher_https_and_persistent_pairing(tmp_path):
    root = Path(__file__).resolve().parents[1]
    project = tmp_path / "pilot pc"
    project.mkdir()
    for name in ("start_mobile_server.ps1", "mobile_api.py", "mobile_export.py", "cabinet.py"):
        shutil.copy(root / name, project)
    venv.EnvBuilder().create(project / "venv")
    openssl = shutil.which("openssl") or Path(os.environ["ProgramFiles"]) / "Git/usr/bin/openssl.exe"
    if not Path(openssl).is_file():
        pytest.skip("OpenSSL required to generate temporary test certificate")
    cert, key = tmp_path / "test chain.pem", tmp_path / "test key.pem"
    subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                    "-keyout", key, "-out", cert], check=True, capture_output=True)
    env = dict(os.environ, LOCALAPPDATA=str(tmp_path / "profile"))
    # Start Windows PowerShell with its own modules even when pytest runs from pwsh 7.
    env.pop("PSMODULEPATH", None)
    env.pop("PSModulePath", None)
    command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
               str(project / "start_mobile_server.ps1")]
    def run(*args, check=True):
        result = subprocess.run(command + list(args), env=env, capture_output=True,
                                text=True, timeout=30)
        if check:
            assert result.returncode == 0, result.stderr
        return result
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    setup = ["-Setup", "-ServerName", "localhost", "-BindAddress", "127.0.0.1",
             "-Port", str(port), "-Certificate", str(cert), "-PrivateKey", str(key)]
    assert run(check=False).returncode != 0
    first = run(*setup)
    pairing = run("-ShowConnection").stdout
    url, bearer = [line.split(": ", 1)[1] for line in pairing.strip().splitlines()]
    assert url == f"https://localhost:{port}"
    assert bearer not in first.stdout
    settings = tmp_path / "profile" / "Goszakupki/mobile-server.json"
    assert bearer not in settings.read_text("utf-8")
    run(*setup)
    assert run("-ShowConnection").stdout == pairing
    assert run(*setup[:-1], str(cert), check=False).returncode != 0
    assert run("-ShowConnection").stdout == pairing
    with closing(sqlite3.connect(project / "history.sqlite3")) as db:
        record(db, "pilot-01", "Проверено")
    proc = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        tls = ssl.create_default_context(cafile=str(cert))
        request = Request(url + "/v1/history", headers={"Authorization": "Bearer " + bearer})
        for attempt in range(40):
            try:
                with urlopen(request, context=tls, timeout=2) as reply:
                    assert json.load(reply)["history"][0][:2] == ["pilot-01", "Проверено"]
                break
            except URLError:
                if attempt == 39 or proc.poll() is not None:
                    raise
                time.sleep(.15)
        with pytest.raises(HTTPError) as error:
            urlopen(url + "/v1/history", context=tls, timeout=2)
        assert error.value.code == 401
        error.value.close()
    finally:
        if proc.poll() is None:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
        proc.communicate(timeout=10)
