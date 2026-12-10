import sqlite3
import threading
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

import fetcher
import main
from cabinet import journal_rows


@pytest.fixture
def site(monkeypatch):
    seen = []
    replies = []
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            number = parse_qs(urlsplit(self.path).query)["TendersSearch[num]"][0]
            seen.append((number, self.headers.get("Cookie")))
            code, headers, body = replies.pop(0)
            self.send_response(code)
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body.replace("{number}", number).encode("utf-8"))
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        monkeypatch.setattr(fetcher, "SEARCH_URL", f"http://127.0.0.1:{server.server_port}/")
        monkeypatch.setattr(main, "REQUEST_DELAY_MIN", 0)
        monkeypatch.setattr(main, "REQUEST_DELAY_MAX", 0)
        try:
            yield seen, replies
        finally:
            server.shutdown()
            thread.join()


PAGE = '<meta charset="utf-8"><table><tr><th>Номер закупки</th><th>Статус</th></tr><tr><td>{number}</td><td>Этап</td></tr></table>'


def test_cookie_lifetime(site, tmp_path):
    seen, replies = site
    replies.extend([(200, {"Set-Cookie":"sid=demo; Path=/"}, PAGE), (200, {}, PAGE), (200, {}, PAGE)])
    db = tmp_path / "test.sqlite3"
    assert main.check_numbers(["01","02"], db) == main.check_numbers(["01"], db) == 0
    assert seen == [("01", None), ("02", "sid=demo"), ("01", None)]


@pytest.mark.parametrize("code,headers,body,reason", [
    (403, {}, "", "403"), (200, {}, '<input name="captcha">', "CAPTCHA"),
    (503, {}, "<p>Verify you are human</p>", "CAPTCHA"),
    (429, {"Retry-After":"120"}, "", "429")])
def test_restriction_stops_batch(site, tmp_path, code, headers, body, reason):
    seen, replies = site
    db = tmp_path / "state.sqlite3"
    replies.extend([(200, {}, PAGE), (code, headers, body)])
    assert main.check_numbers(["01"], db) == 0
    assert main.check_numbers(["01", "02"], db) == 1
    runs, _ = journal_rows(db)
    assert runs[0][2:5] == (2, 1, 1)
    assert reason in runs[0][-1]
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("SELECT number,status FROM status_history").fetchall() == [("01","Этап")]
    if code == 429:
        assert main.check_numbers(["02"], db) == 1
        assert journal_rows(db)[0][0][2:5] == (1, 0, 0)
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("UPDATE run_stops SET retry_at=0 WHERE retry_at IS NOT NULL")
    assert len(seen) == 2
    replies.append((200, {}, PAGE))
    assert main.check_numbers(["02"], db) == 0


@pytest.mark.parametrize("value,deadline", [("30", 130), ("Thu, 01 Jan 1970 00:03:00 GMT",180),
    ("Thu, 01 Jan 1970 00:00:00 GMT",100), ("0",100), (None,3700), ("bad",3700)])
def test_retry_forms(value, deadline):
    assert fetcher.retry_deadline(value, 100) == deadline
