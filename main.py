import argparse
import random
import sqlite3
import sys
import time
from contextlib import closing
from http.client import HTTPException
from pathlib import Path

from config import REQUEST_DELAY_MAX, REQUEST_DELAY_MIN
from fetcher import fetch_results
from status_history import record
from tender_parser import extract_status
from journal import begin_run, finish_run, save_check


def load_numbers(path):
    numbers = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        number = line.strip()
        if number and not number.startswith("#"):
            numbers[number] = None
    if not numbers:
        raise ValueError("Список пуст. Добавьте номер закупки на отдельной строке.")
    return list(numbers)


def check_numbers(numbers, db_path):
    with closing(sqlite3.connect(db_path)) as db:
        run_id = begin_run(db, len(numbers))
        result = check_run(numbers, db, run_id)
        finish_run(db, run_id)
        return result


def check_run(numbers, db, run_id):
    failed = False
    for index, number in enumerate(numbers):
        if index:
            time.sleep(random.uniform(REQUEST_DELAY_MIN, REQUEST_DELAY_MAX))
        try:
            status = extract_status(fetch_results(number), number)
            message = record(db, number, status, run_id)
            print(f"{number}: {message}" if message == "Без изменений" else message)
        except (OSError, HTTPException, ValueError, sqlite3.Error) as exc:
            with db:
                save_check(db, run_id, number, str(exc) or type(exc).__name__)
            print(f"Ошибка проверки {number}: {exc}", file=sys.stderr)
            failed = True
    return int(failed)


def main():
    cli = argparse.ArgumentParser(description="Проверить опубликованные статусы закупок")
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument("number", nargs="?", help="Номер одной закупки")
    source.add_argument("--watchlist", type=Path, help="Список номеров в UTF-8")
    cli.add_argument("--list-only", action="store_true", help="Показать номера без запроса к сайту")
    cli.add_argument("--db", type=Path, default=Path(__file__).with_name("history.sqlite3"))
    args = cli.parse_args()
    try:
        numbers = load_numbers(args.watchlist) if args.watchlist else [args.number.strip()]
    except (OSError, ValueError) as exc:
        cli.error(str(exc))
    if not numbers[0]:
        cli.error("Введите номер закупки")
    if args.list_only:
        print(*numbers, sep="\n")
        return 0
    try:
        return check_numbers(numbers, args.db)
    except sqlite3.Error as exc:
        cli.exit(1, f"Ошибка журнала проверок: {exc}\n")


if __name__ == "__main__":
    sys.exit(main())
