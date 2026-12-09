"""Отправка накопленных событий в настроенный Telegram-чат."""
import argparse
import json
import sqlite3
from contextlib import closing
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID


def send_message(text):
    data = urlencode({"chat_id": TELEGRAM_CHAT_ID, "text": text}).encode()
    with urlopen(f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
                 data=data, timeout=20) as response:
        if not json.load(response).get("ok"):
            raise ValueError("Telegram отклонил сообщение")


def deliver(db, send):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='notifications'").fetchone():
        return 0
    while True:
        with db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT n.event_id,h.number,n.previous,h.status,
                    datetime(h.observed_utc,'+3 hours'),n.lease_until > CURRENT_TIMESTAMP
                FROM notifications n JOIN status_history h ON h.id=n.event_id
                WHERE n.delivered IS NULL ORDER BY n.event_id LIMIT 1""").fetchone()
            if not row or row[5]:
                return 0
            event, number, old, new, observed, _ = row
            attempt = db.execute("""UPDATE notifications SET attempts=attempts+1,
                lease_until=datetime('now','+5 minutes') WHERE event_id=?
                RETURNING attempts""", (event,)).fetchone()[0]
        link = "https://goszakupki.by/tenders/posted?" + urlencode({"TendersSearch[num]": number})
        try:
            send(f"{number}\n{old} → {new}\n{observed} по Минску\n{link}")
        except (OSError, HTTPException, ValueError) as exc:
            with db:
                db.execute("""UPDATE notifications SET error=?,lease_until=NULL
                    WHERE event_id=? AND attempts=?""", (type(exc).__name__, event, attempt))
            return 1
        with db:
            db.execute("""UPDATE notifications SET delivered=CURRENT_TIMESTAMP,
                lease_until=NULL,error=NULL WHERE event_id=? AND attempts=?""", (event, attempt))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--db", type=Path, default=Path(__file__).with_name("history.sqlite3"))
    args = cli.parse_args()
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        cli.error("Заполните TELEGRAM_BOT_TOKEN и TELEGRAM_CHAT_ID в .env")
    if not args.db.is_file():
        cli.error("База наблюдений ещё не создана")
    with closing(sqlite3.connect(args.db)) as connection:
        result = deliver(connection, send_message)
        if result:
            cli.exit(result, "Доставка не подтверждена. Событие осталось в очереди.\n")
