"""Один обход в рабочее окно с необязательной доставкой событий."""
import argparse
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from delivery import deliver, send_message, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from cabinet import watch_numbers
from main import check_numbers

ROOT = Path(__file__).resolve().parent


def in_window(now, weekdays):
    minute = now.hour * 60 + now.minute
    return 540 <= minute <= 1080 and (not weekdays or now.weekday() < 5)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--weekdays", action="store_true")
    cli.add_argument("--telegram", action="store_true")
    cli.add_argument("--excel", action="store_true")
    args = cli.parse_args()
    now = datetime.now(timezone(timedelta(hours=3)))
    if not in_window(now, args.weekdays):
        return 0
    numbers = watch_numbers(ROOT / "watchlist.txt")
    if not numbers:
        return 0
    if args.telegram and not (TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID):
        cli.error("Для доставки требуются настройки Telegram")
    path = ROOT / "history.sqlite3"
    result = check_numbers(numbers, path)
    if args.telegram:
        with closing(sqlite3.connect(path)) as db:
            result = max(result, deliver(db, send_message))
    if args.excel:
        from report import export_daily
        export_daily(path, ROOT / "reports", now.date())
    return result


if __name__ == "__main__":
    raise SystemExit(main())
