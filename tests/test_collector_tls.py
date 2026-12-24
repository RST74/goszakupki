import ssl
import subprocess
import sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
import requests
import truststore

import fetcher
import launch
import main
import scheduled_run


@pytest.mark.parametrize("scheduled", [False, True])
def test_system_trust_in_each_run(tmp_path, monkeypatch, scheduled):
    seen = []

    def fetch(number, session):
        req = requests.Request("GET", fetcher.SEARCH_URL).prepare()
        adapter = session.get_adapter(req.url)
        _, options = adapter.build_connection_pool_key_attributes(req, session.verify)
        context = options["ssl_context"]
        assert isinstance(context, truststore.SSLContext)
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname
        assert options["cert_reqs"] == "CERT_REQUIRED"
        _, custom = adapter.build_connection_pool_key_attributes(req, "custom.pem")
        assert custom["ca_certs"] == "custom.pem" and "ssl_context" not in custom
        seen.append(context)
        return ("<table><tr><th>Номер закупки</th><th>Статус</th></tr>"
                f"<tr><td>{number}</td><td>Подача предложений</td></tr></table>")

    monkeypatch.setattr(main, "fetch_results", fetch)
    monkeypatch.setattr(main.time, "sleep", lambda _: None)
    numbers = ["auc0003961920", "auc0003924869"]
    original = ssl.SSLContext
    if scheduled:
        class Clock:
            @staticmethod
            def now(tz):
                return datetime(2026, 12, 24, 10, tzinfo=tz)

        monkeypatch.setattr(scheduled_run, "datetime", Clock)
        monkeypatch.setattr(scheduled_run, "ROOT", tmp_path)
        monkeypatch.setattr(sys, "argv", ["scheduled_run.py"])
        (tmp_path / "watchlist.txt").write_text("\n".join(numbers))
        assert scheduled_run.main() == 0
    else:
        assert main.check_numbers(numbers, tmp_path / "history.sqlite3") == 0
    assert len(seen) == 2 and seen[0] is seen[1]
    assert ssl.SSLContext is original


def test_untrusted_https_rejected(tmp_path):
    server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_tls.load_cert_chain(*launch.issue_certificate(tmp_path, "127.0.0.1"))
    with ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as server:
        server.socket = server_tls.wrap_socket(server.socket, server_side=True)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with fetcher.collector_session() as session:
                session.trust_env = False
                with pytest.raises(requests.exceptions.SSLError):
                    session.get(f"https://127.0.0.1:{server.server_port}/", timeout=5)
        finally:
            server.shutdown()
            thread.join()


def test_show_scheduler_error(monkeypatch, capsys):
    def failure(*args, **kwargs):
        raise subprocess.CalledProcessError(1, args[0], stderr="Отказано в доступе".encode())

    monkeypatch.setattr(launch.subprocess, "run", failure)
    assert launch.ensure_task("install_schedule.ps1", "-Ensure") == "failed"
    assert "Отказано в доступе" in capsys.readouterr().out
