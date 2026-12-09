import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from urllib.error import URLError

from fetcher import fetch_results
from tender_parser import extract_status
from status_history import record


def main():
    cli = argparse.ArgumentParser(description="Проверить опубликованный статус закупки")
    cli.add_argument("number")
    cli.add_argument("--db", type=Path, default=Path(__file__).with_name("history.sqlite3"))
    args = cli.parse_args()
    number = args.number.strip()
    if not number:
        cli.error("Введите номер закупки")
    try:
        status = extract_status(fetch_results(number), number)
        with closing(sqlite3.connect(args.db)) as db:
            print(record(db, number, status))
    except (URLError, TimeoutError, ValueError, sqlite3.Error) as exc:
        cli.exit(1, f"Ошибка проверки: {exc}\n")


if __name__ == "__main__":
    main()

