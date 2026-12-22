import json
import sqlite3
from contextlib import closing

import pytest

from mobile_export import export_snapshot
from status_history import record


def test_mobile_export_preserves_history_order_and_previous_snapshot(tmp_path):
    database = tmp_path / "history.sqlite3"
    target = tmp_path / "export" / "mobile.json"
    with closing(sqlite3.connect(database)) as db:
        record(db, "001", "Первый")
        record(db, "001", "Второй")
    export_snapshot(database, target)
    original = target.read_bytes()
    snapshot = json.loads(original)
    assert snapshot["format"] == "goszakupki-history-v1"
    assert snapshot["demo"] is False
    assert [row[:2] for row in snapshot["history"]] == [["001","Второй"],["001","Первый"]]
    with pytest.raises(ValueError):
        export_snapshot(tmp_path / "missing", target)
    assert target.read_bytes() == original


def test_demo_mobile_export_needs_no_db(tmp_path):
    path = tmp_path / "mobile.json"
    export_snapshot(tmp_path / "missing", path, demo=True)
    snapshot = json.loads(path.read_bytes())
    assert snapshot["demo"] is True
    assert snapshot["details"]["ДЕМО-017"]["subject"] == "Сетевое оборудование"
    assert set(snapshot["details"]) == {row[0] for row in snapshot["history"]}


def test_mobile_details_follow_price_even_without_status_change(tmp_path):
    database = tmp_path / "history.sqlite3"
    target = tmp_path / "mobile.json"
    with closing(sqlite3.connect(database)) as db:
        record(db, "001", "Подача предложений", details={"price": "120 BYN"})
        record(db, "001", "Подача предложений", details={"price": "125 BYN"})
    export_snapshot(database, target)
    snapshot = json.loads(target.read_bytes())
    assert snapshot["details"] == {"001": {"price": "125 BYN"}}
    assert len(snapshot["history"]) == 1
