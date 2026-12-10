import sqlite3
from contextlib import closing
from datetime import datetime
from unittest.mock import Mock

import pytest
from openpyxl import load_workbook

from backup import backup
from cabinet import journal_rows
from delivery import deliver
from main import check_numbers
from report import export_daily
from scheduled_run import in_window
from status_history import record


def test_offline_pilot(tmp_path, monkeypatch):
    path = tmp_path / "old.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        db.execute("""CREATE TABLE status_history(id INTEGER PRIMARY KEY, number TEXT,
                   status TEXT, observed_utc TEXT DEFAULT CURRENT_TIMESTAMP)""")
        db.execute("INSERT INTO status_history(number,status) VALUES ('001','Первый')")
        db.commit()
    def page(number, session):
        if number == "002":
            raise TimeoutError("timeout")
        return """<table><tr><th>Номер закупки</th><th>Статус</th></tr>
            <tr><td>001</td><td>Новый</td></tr></table>"""
    monkeypatch.setattr("main.fetch_results", page)
    monkeypatch.setattr("main.time.sleep", lambda _: None)
    assert check_numbers(["001", "002"], path) == 1
    assert check_numbers(["001"], path) == 0
    runs, checks = journal_rows(path)
    assert [r[2:] for r in runs] == [(1, 1, 0, None), (2, 2, 1, None)]
    assert checks[0][2] and checks[1][2] is None
    with closing(sqlite3.connect(path)) as db:
        assert deliver(db, Mock(side_effect=TimeoutError())) == 1
        sender = Mock()
        assert deliver(db, sender) == deliver(db, sender) == 0
        sender.assert_called_once()
        assert "Первый → Новый" in sender.call_args.args[0]
        assert db.execute("SELECT attempts FROM notifications").fetchone() == (2,)
        record(db, "003", "=sample")
    copy = tmp_path / "copy.sqlite3"
    backup(path, copy)
    assert journal_rows(copy) == (runs, checks)
    with pytest.raises(FileExistsError):
        backup(path, copy)
    output = tmp_path / "report_latest.xlsx"
    export_daily(copy, tmp_path, datetime(2026, 12, 9).date())
    assert output.read_bytes() == (tmp_path / "report_2026-12-09.xlsx").read_bytes()
    book = load_workbook(output)
    assert book.worksheets[0].max_row == 3 and book.worksheets[1].max_row == 4
    assert book.worksheets[0]["B2"].data_type == "s"
    book.close()


@pytest.mark.parametrize("hour,minute,expected", [(8,59,False),(9,0,True),(10,30,True),
                                                   (18,0,True),(18,1,False)])
def test_schedule_window(hour, minute, expected):
    assert in_window(datetime(2026,12,9,hour,minute), True) == expected


def test_weekend():
    assert not in_window(datetime(2026,12,12,12), True)
    assert in_window(datetime(2026,12,12,12), False)
