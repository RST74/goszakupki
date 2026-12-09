"""Создать проверенную резервную копию SQLite для восстановления истории."""
import argparse
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path


def backup(source, target):
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb"):
            pass
        try:
            with closing(sqlite3.connect(target)) as dst:
                src.backup(dst)
                if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise ValueError("Проверка целостности копии завершилась ошибкой")
        except BaseException:
            target.unlink(missing_ok=True)
            raise


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    root = Path(__file__).resolve().parent
    cli.add_argument("--db", type=Path, default=root / "history.sqlite3")
    filename = datetime.now().strftime("history-%Y%m%d-%H%M%S.sqlite3")
    cli.add_argument("--output", type=Path, default=root / "backups" / filename)
    args = cli.parse_args()
    try:
        backup(args.db, args.output)
    except (OSError, sqlite3.Error, ValueError) as exc:
        cli.exit(1, f"Ошибка резервного копирования: {exc}\n")
    print(args.output)
