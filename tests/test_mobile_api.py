import json
import sqlite3
import threading
from contextlib import closing
from functools import partial
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from mobile_api import SnapshotHandler
from status_history import record


def test_mobile_endpoint_reads_current_db_without_writing(tmp_path):
    path = tmp_path / "source.sqlite3"
    key = "test-key-not-for-deployment"
    handler = partial(SnapshotHandler, db_path=path, token=key)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as srv:
        thread = threading.Thread(target=srv.serve_forever)
        thread.start()
        def request(route="/v1/history", token=key):
            req = Request(f"http://127.0.0.1:{srv.server_port}{route}")
            if token:
                req.add_header("Authorization", "Bearer " + token)
            return urlopen(req, timeout=3)
        try:
            for route, token, expected in [("/v1/history", "", 401), ("/v1/history", "wrong", 401),
                                           ("/other", key, 404), ("/v1/history", key, 503)]:
                with pytest.raises(HTTPError) as err:
                    request(route, token)
                assert err.value.code == expected
                err.value.close()
            assert not path.exists()
            for status in ("Первый", "Второй"):
                with closing(sqlite3.connect(path)) as db:
                    record(db, "001", status)
                with request() as response:
                    assert response.headers["Cache-Control"] == "no-store"
                    assert json.load(response)["history"][0][:2] == ["001", status]
        finally:
            srv.shutdown()
            thread.join()
