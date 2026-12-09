import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from cabinet import observations, render
from status_history import record


class CabinetTest(unittest.TestCase):
    def test_demo_and_empty_leave_disk_untouched(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "missing.sqlite3"
            self.assertTrue(observations(path, True))
            self.assertEqual(observations(path, False), [])
            self.assertFalse(path.exists())

    def test_history_from_collector(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "history.sqlite3"
            with closing(sqlite3.connect(path)) as db:
                record(db, "001", "Старый")
                record(db, "001", "<Новый>")
                record(db, "002", "Другой")
            rows = observations(path, False)
            html = render(rows, "001", False)
            self.assertIn("&lt;Новый&gt;", html)
            self.assertLess(html.index("&lt;Новый&gt;"), html.index("Старый"))
            self.assertNotIn("Другой", html)
