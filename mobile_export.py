"""Подготовить автономную копию истории для Android."""
import argparse
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from cabinet import demo_data, observations, read_details


def snapshot_bytes(db_path, demo=False):
    rows = observations(db_path, demo)
    if not rows:
        raise ValueError("Сначала выполните успешную проверку или выберите --demo")
    details = demo_data(rows)[0] if demo else read_details(db_path)
    snapshot = {
        "format": "goszakupki-history-v1",
        "exported": datetime.now(timezone(timedelta(hours=3))).isoformat(timespec="seconds"),
        "demo": demo,
        "history": rows,
        "details": details,
    }
    data = json.dumps(snapshot, ensure_ascii=False).encode("utf-8")
    if len(data) > 4 * 1024 * 1024:
        raise ValueError("История превышает предел мобильного импорта (4 МиБ)")
    return data


def export_snapshot(db_path, target, demo=False):
    data = snapshot_bytes(db_path, demo)
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        name = Path(tmp.name)
    try:
        name.write_bytes(data)
        os.replace(name, target)
    finally:
        name.unlink(missing_ok=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    root = Path(__file__).resolve().parent
    cli.add_argument("--db", type=Path, default=root / "history.sqlite3")
    cli.add_argument("--output", type=Path, default=root / "reports" / "mobile.json")
    cli.add_argument("--demo", action="store_true")
    args = cli.parse_args()
    try:
        export_snapshot(args.db, args.output, args.demo)
    except (ValueError, OSError, sqlite3.Error) as exc:
        cli.exit(1, f"Ошибка экспорта: {exc}\n")
    print(args.output)
