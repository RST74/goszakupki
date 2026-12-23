import json
from functools import partial
from http.server import ThreadingHTTPServer
from threading import Thread

import pytest
import requests
from bs4 import BeautifulSoup

import main
from cabinet import CabinetHandler, diagnostic
from tender_parser import extract_tender

NUMBER = "auc0003961920"
OTHER = "auc0003924869"
PAGE = """<table><tr><th>Номер закупки ↓</th><th>Организация / Предмет закупки</th>
<th>Статус</th></tr><tr><td>auc0003961920<br>в ГИАС: 123</td>
<td>Центр культуры<br><a href="/detail">Стул</a></td><td>Подача документов/сведений</td></tr></table>"""


@pytest.mark.parametrize("html,reason", [
    ("<html></html>", "нет таблицы"),
    ("<table></table>", "нет заголовков"),
    (PAGE.replace(NUMBER, NUMBER+"1"), "точное совпадение"),
    (PAGE*2, "несколько строк"),
    (PAGE.replace("Подача документов/сведений", "—"), "не заполнен"),
    (PAGE.replace("<td>Подача документов/сведений</td>", ""), "отсутствует ячейка"),
])
def test_parser_failure(html, reason):
    with pytest.raises(ValueError, match=reason):
        extract_tender(html, NUMBER)


@pytest.mark.parametrize("error,title", [
    ("[WinError 10060]", "время"), ("SSLError", "TLS"), ("getaddrinfo failed", "DNS"),
    ("HTTP 403", "запрещён"), ("HTTP 429", "Лимит"), ("CAPTCHA", "CAPTCHA"),
])
def test_diagnostics(error, title):
    issue = diagnostic(error + " https://user:secret@example.com/?token=secret")
    assert title in issue["title"] and "secret" not in issue["detail"]


def test_retry_and_recovery(tmp_path, monkeypatch):
    path = tmp_path / "history.sqlite3"
    path.with_name("watchlist.txt").write_text(NUMBER+"\n"+OTHER)
    calls = []

    def fetch(number, session):
        calls.append(number)
        if len(calls) in (1, 3):
            raise TimeoutError("timeout <script>bad()</script>")
        return PAGE

    monkeypatch.setattr(main, "fetch_results", fetch)
    assert main.check_numbers([NUMBER], path) == 1
    handler = partial(CabinetHandler, db_path=path, demo=False)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}"

        def state():
            html = requests.get(url, timeout=5).text
            assert "<script>bad()" not in html
            return json.loads(BeautifulSoup(html, "html.parser").body["data-state"])

        def retry(number=NUMBER):
            return requests.post(url+"/check", headers={"Origin": url, "X-Cabinet": "1"},
                                 data=number, timeout=5)

        try:
            assert "timeout" in state()["cards"][0]["checked"][2]["detail"]
            for invalid in ("auc0000000000", NUMBER+" ", " ", "x"*65):
                assert retry(invalid).status_code == 400
            assert retry().ok
            data = state()
            assert data["cards"][0]["checked"][2] is None
            assert data["runs"][1][-1][0][0] == NUMBER
            assert retry().headers["X-Open-Journal"] == "1"
            card = state()["cards"][0]
            assert card["customer"] == "Центр культуры" and card["checked"][2]
            assert retry().ok
            card = state()["cards"][0]
            assert card["checked"][2] is None and len(card["history"]) == 1
            assert calls == [NUMBER]*4
        finally:
            server.shutdown()
