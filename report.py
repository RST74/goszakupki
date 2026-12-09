"""Выгрузка текущих статусов и истории по отслеживаемым номерам."""
import argparse
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from shutil import copyfile

from openpyxl import Workbook
from openpyxl.styles import Font
from cabinet import observations


def export(db_path, target):
    rows = observations(db_path, False)
    if not rows:
        raise ValueError("Для отчёта нужна хотя бы одна запись истории")
    book = Workbook()
    current = book.active
    current.title = "Текущие статусы"
    history = book.create_sheet("История")
    seen = set()
    next_row = {current: 2, history: 2}
    for sheet in book:
        sheet.append(["Номер закупки", "Статус", "Обнаружено по Минску"])
        sheet.freeze_panes = "A2"
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for column, width in zip("ABC", [25, 55, 24]):
            sheet.column_dimensions[column].width = width
    for row in rows:
        sheets = [history] if row[0] in seen else [current, history]
        seen.add(row[0])
        for sheet in sheets:
            index = next_row[sheet]
            next_row[sheet] += 1
            for col, value in enumerate(row, start=1):
                cell = sheet.cell(index, col, value)
                cell.data_type = "s"
    for sheet in book:
        sheet.auto_filter.ref = sheet.dimensions
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, suffix=".xlsx", delete=False) as tmp:
        name = tmp.name
    try:
        book.save(name)
        os.replace(name, target)
    finally:
        Path(name).unlink(missing_ok=True)
        book.close()


def export_daily(db_path, folder, day):
    latest = folder / "report_latest.xlsx"
    export(db_path, latest)
    archive = folder / f"report_{day.isoformat()}.xlsx"
    with NamedTemporaryFile(dir=folder, delete=False) as tmp:
        staging = Path(tmp.name)
    try:
        copyfile(latest, staging)
        staging.replace(archive)
    finally:
        staging.unlink(missing_ok=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    root = Path(__file__).resolve().parent
    cli.add_argument("--db", type=Path, default=root / "history.sqlite3")
    cli.add_argument("--output", type=Path, default=root / "reports" / "report_latest.xlsx")
    args = cli.parse_args()
    try:
        export(args.db, args.output)
    except (ValueError, OSError) as exc:
        cli.exit(1, f"Ошибка выгрузки: {exc}\n")
    print(args.output)
