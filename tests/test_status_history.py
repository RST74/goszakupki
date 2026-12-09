import sqlite3
import unittest

from status_history import record


class HistoryTest(unittest.TestCase):
    def test_observations(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        record(db, "001", "Подача предложения")
        self.assertEqual(record(db, "001", "Подача  предложения"), "Без изменений")
        record(db, "1", "Подача документов/сведений")
        self.assertEqual(record(db, "001", "Новый статус"), "001: Подача предложения → Новый статус")
        with self.assertRaises(ValueError):
            record(db, "001", " ")
        self.assertEqual(db.execute("SELECT COUNT(*) FROM status_history").fetchone()[0], 3)
