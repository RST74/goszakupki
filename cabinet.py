"""Локальный кабинет для просмотра истории статусов закупок."""
import argparse
import sqlite3
from contextlib import closing
from functools import partial
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


def observations(path, demo):
    if demo:
        return [
            ("ДЕМО-017", "Подача предложений", "2026-12-09 14:00:00"),
            ("ДЕМО-024", "Подача документов/сведений", "2026-12-09 10:00:00"),
            ("ДЕМО-017", "Подача документов/сведений", "2026-12-09 09:00:00"),
        ]
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='status_history'").fetchone():
            return []
        return db.execute("""
            SELECT number, status, datetime(observed_utc, '+3 hours')
            FROM status_history ORDER BY id DESC
        """).fetchall()


def journal_rows(path):
    if not path.exists():
        return [], []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='runs'").fetchone():
            return [], []
        stops = {}
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='run_stops'").fetchone():
            stops = dict(db.execute("""SELECT run_id,reason FROM run_stops WHERE run_id IN
                (SELECT id FROM runs ORDER BY id DESC LIMIT 10)"""))
        raw_runs = db.execute("""SELECT r.id,datetime(r.started,'+3 hours'),r.finished,r.total,
            count(c.number),count(c.error) FROM runs r LEFT JOIN checks c ON c.run_id=r.id
            GROUP BY r.id ORDER BY r.id DESC LIMIT 10""").fetchall()
        runs = [(*row[1:], stops.get(row[0])) for row in raw_runs]
        checks = db.execute("""SELECT number,datetime(max(checked),'+3 hours'),
            datetime(max(CASE WHEN error IS NULL THEN checked END),'+3 hours')
            FROM checks GROUP BY number ORDER BY number""").fetchall()
        return runs, checks


def render(rows, query, demo, runs=(), checks=()):
    histories = {}
    for number, status, time in rows:
        if query.casefold() in number.casefold():
            histories.setdefault(number, []).append((status, time))
    sections = []
    for number, history in histories.items():
        status, time = history[0]
        entries = "".join(
            f"<li><time>{escape(t)}</time> {escape(s)}</li>" for s, t in history
        )
        sections.append(f"""<details><summary><strong>{escape(number)}</strong>
            <span>{escape(status)}</span><small>{escape(time)} · запись статуса</small></summary>
            <h2>История статусов</h2><ol>{entries}</ol></details>""")
    empty = "Совпадений нет." if query else "История появится после первой успешной проверки закупки."
    listing = "".join(sections) or f"<p>{empty}</p>"
    audit = []
    for number, attempt, success in checks:
        if query.casefold() in number.casefold():
            audit.append(f"<li>{escape(number)} · попытка {escape(attempt)} · "
                         f"успешная проверка: {escape(success or 'пока нет')}</li>")
    monitoring = "<h2>Проверки по номерам</h2><ul>" + "".join(audit) + "</ul>" if audit else ""
    if runs:
        items = []
        for start, finish, total, checked, errors, reason in runs:
            state = "завершён" if finish else "без отметки завершения"
            if reason:
                state = "остановлен · " + escape(reason)
            items.append(f"<li>{escape(start)} · {state} · проверено {checked}/{total} · ошибок {errors}</li>")
        monitoring += "<h2>Последние обходы</h2><ul>" + "".join(items) + "</ul>"
    mode = "Демонстрационные данные" if demo else "Локальная история"
    return f"""<!doctype html><html lang="ru"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>Мои закупки</title>
    <style>
    *{{box-sizing:border-box}}body{{margin:0;color:#153932;background:#f4f7f5;font:16px/1.5 system-ui,sans-serif}}
    header{{background:#163e35;color:white;padding:1rem max(5vw,1rem)}}main{{max-width:54rem;margin:3rem auto;padding:0 1rem}}
    h1{{font-size:2rem;margin-bottom:.3rem}}h2{{font-size:1rem}}p,small,time{{color:#465f57}}
    form{{display:flex;flex-wrap:wrap;gap:.5rem;margin:1.5rem 0}}input,button{{font:inherit;padding:.6rem;border:1px solid #718a81;border-radius:.35rem}}
    input{{min-width:0;flex:1}}button{{background:#205847;color:white;cursor:pointer}}
    details{{padding:1rem;background:white;border-bottom:1px solid #c5d5ce}}summary{{cursor:pointer}}
    summary span{{margin-left:.7rem}}small{{display:block}}ol{{padding-left:1.4rem}}li{{margin:.4rem 0}}
    </style><header>Кабинет закупок · {mode}</header><main><h1>Мои закупки</h1>
    <p>Время записей по Минску. Обновите страницу, чтобы увидеть новые статусы.</p>
    <form action="/"><input type="search" aria-label="Номер закупки" placeholder="Номер закупки"
    name="q" value="{escape(query, quote=True)}"><button>Найти</button></form>{listing}{monitoring}</main></html>"""


class CabinetHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, db_path, demo, **kwargs):
        self.db_path = db_path
        self.demo = demo
        super().__init__(*args, **kwargs)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path != "/":
            self.send_error(404)
            return
        query = parse_qs(url.query).get("q", [""])[0].strip()
        try:
            rows = observations(self.db_path, self.demo)
            runs, checks = ([], []) if self.demo else journal_rows(self.db_path)
        except sqlite3.Error:
            self.send_error(503, "History database unavailable")
            return
        body = render(rows, query, self.demo, runs, checks).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--demo", action="store_true", help="Показать пример без подключения к площадке")
    cli.add_argument("--db", type=Path, default=Path(__file__).with_name("history.sqlite3"))
    cli.add_argument("--port", type=int, default=8765)
    args = cli.parse_args()
    handler = partial(CabinetHandler, db_path=args.db, demo=args.demo)
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        print(f"Откройте http://127.0.0.1:{server.server_port}/ · Ctrl+C для остановки", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
