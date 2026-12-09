"""Локальная история наблюдений за статусом закупки по её номеру."""
import argparse
import sqlite3
from pathlib import Path


def record(db, number, status):
    number = number.strip()
    status = " ".join(status.split())
    if not number or not status:
        raise ValueError("Нужны номер закупки и непустой статус")
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""
            CREATE TABLE IF NOT EXISTS status_history (
                id INTEGER PRIMARY KEY,
                number TEXT NOT NULL,
                status TEXT NOT NULL,
                observed_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS history_number ON status_history(number, id)")
        previous = db.execute(
            "SELECT status FROM status_history WHERE number=? ORDER BY id DESC LIMIT 1",
            (number,),
        ).fetchone()
        if previous and previous[0] == status:
            return "Без изменений"
        db.execute("INSERT INTO status_history(number, status) VALUES (?, ?)", (number, status))
        if previous:
            return f"{number}: {previous[0]} → {status}"
        return f"{number}: первое наблюдение — {status}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("number", help="Номер закупки, включая ведущие нули")
    parser.add_argument("status", help="Текст из поля «Статус»")
    parser.add_argument("--db", type=Path, default=Path(__file__).with_name("history.sqlite3"))
    args = parser.parse_args()
    db = sqlite3.connect(args.db)
    try:
        print(record(db, args.number, args.status))
    finally:
        db.close()


if __name__ == "__main__":
    main()
