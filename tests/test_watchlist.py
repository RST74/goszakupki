import sqlite3
from contextlib import closing
from unittest.mock import patch

import main


def test_watchlist_bom_comments_and_duplicates(tmp_path):
    path = tmp_path / "list.txt"
    path.write_text("# список\n 001 \n\n002\n001", encoding="utf-8-sig")
    assert main.load_numbers(path) == ["001", "002"]


def test_batch_continues_after_timeout(tmp_path):
    path = tmp_path / "history.sqlite3"
    with patch.object(main, "fetch_results", side_effect=[TimeoutError(), b"html"]), \
         patch.object(main, "extract_tender", return_value=("Этап", {})), \
         patch.object(main.time, "sleep") as pause:
        assert main.check_numbers(["001", "002"], path) == 1
        pause.assert_called_once()
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT number FROM status_history").fetchall() == [("002",)]
