import json
import sqlite3
from contextlib import closing
from functools import partial
from http.server import ThreadingHTTPServer
from threading import Thread

import pytest
import requests
from bs4 import BeautifulSoup

import main
from cabinet import CabinetHandler, read_details, add_number
from tender_parser import extract_tender


NUMBER = "auc0003924869"
PAGE = """<table><tr><th>Номер закупки</th><th>Организация / Предмет закупки</th>
<th>Вид процедуры закупки</th><th><a>Статус</a></th><th>Предложения,<br>документы до</th>
<th>Ориентировочная/<br>предельная стоимость</th></tr>
<tr><td>auc0003924869<br>в ГИАС: <span>4955216</span></td>
<td>Библиотека<br><a href="/detail">Сетевой накопитель</a></td><td>Электронный аукцион</td>
<td><span>Различен по лотам</span></td><td>12.07.2019</td><td>16&nbsp;000 BYN</td></tr></table>"""


def test_details_updated_without_duplicate_event(tmp_path, monkeypatch):
    status, data = extract_tender(PAGE, NUMBER)
    assert status == "Различен по лотам"
    assert data == dict(external="в ГИАС: 4955216", subject="Сетевой накопитель",
                        customer="Библиотека", procedure="Электронный аукцион",
                        deadline="12.07.2019", price="16 000 BYN")
    db = tmp_path / "test.sqlite3"
    for html in [PAGE, PAGE.replace("16&nbsp;000 BYN", "-")]:
        monkeypatch.setattr(main, "fetch_results", lambda *args: html)
        assert main.check_numbers([NUMBER], db) == 0
    assert read_details(db)[NUMBER]["price"] == ""
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM status_history").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM checks").fetchone()[0] == 2


def test_add_preserves_existing_file(tmp_path):
    path = tmp_path / "watchlist.txt"
    path.write_text("# список\n001", encoding="utf-8-sig")
    add_number(path, NUMBER.upper())
    for bad in [NUMBER, "4955216", NUMBER+"\n002", "auc00000000001"]:
        with pytest.raises(ValueError):
            add_number(path, bad)
    assert main.load_numbers(path) == ["001", NUMBER]


@pytest.mark.parametrize("demo,readonly", [(True, False), (False, True), (False, False)])
def test_browser_flow(tmp_path, monkeypatch, demo, readonly):
    db = tmp_path / "history.sqlite3"
    monkeypatch.setattr(main, "fetch_results", lambda *args: PAGE)
    handler = partial(CabinetHandler, db_path=db, demo=demo, readonly=readonly)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}"
        headers = {"Origin": url, "X-Cabinet": "1"}
        try:
            def state(path=""):
                page = requests.get(url + "/" + path, timeout=5)
                return json.loads(BeautifulSoup(page.text, "html.parser").body["data-state"])
            assert len(state("?demo=1")["cards"]) == 7
            assert requests.post(url+"/add", data=NUMBER, timeout=5).status_code == 403
            reply = requests.post(url+"/add", headers=headers, data=NUMBER, timeout=5)
            if demo or readonly:
                assert reply.status_code == 403
                assert not list(tmp_path.iterdir())
                return
            assert reply.ok
            assert state()["cards"][0]["history"] == []
            assert requests.post(url+"/check", headers=headers, timeout=5).ok
            assert state()["cards"][0]["customer"] == "Библиотека"
        finally:
            server.shutdown()
