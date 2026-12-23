"""Локальный кабинет для просмотра истории статусов закупок."""
import argparse
import json
import re
import threading
import webbrowser
from tempfile import NamedTemporaryFile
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


def diagnostic(error):
    if error is None:
        return None
    detail = re.sub(r"https?://\S+|/tenders/posted\?\S+", "[адрес]", error, flags=re.I)
    detail = re.sub(r"(?i)(token|password|authorization|cookie)\s*[:=].*", r"\1=[скрыто]", detail)
    detail = re.sub(r"(?i)([a-z]:\\users\\)[^\\]+", r"\1…", detail)
    if len(detail) > 800:
        detail = detail[:400] + " … " + detail[-380:]
    rules = [
        ("captcha", "Площадка запросила CAPTCHA", "Обход остановлен. Откройте площадку в браузере и проверьте доступ."),
        (r"\b403\b", "Доступ запрещён", "Площадка отказала в доступе. Проверьте доступ с этого ПК перед повтором."),
        (r"\b429\b", "Лимит запросов", "Дождитесь указанного срока. Время с +00:00 указано по UTC."),
        ("ssl|certificate|tls", "Ошибка TLS", "Проверьте время Windows и сертификат goszakupki.by в браузере."),
        ("getaddrinfo|nameresolution|name resolution|11001", "Ошибка DNS", "Проверьте, открывается ли goszakupki.by в этой сети."),
        ("timed out|timeout|10060", "Истекло время ожидания", "Проверьте доступ к goszakupki.by с этого ПК, настройки VPN и прокси."),
        ("connection|proxy|10061|10054", "Сбой соединения", "Проверьте подключение к сети и настройки прокси."),
        (r"\b[45]\d\d\b", "Ошибка HTTP", "Откройте площадку в браузере и проверьте её доступность."),
        ("точн.*номер|номер.*найден", "Нет точного совпадения", "Сверьте номер auc с первой колонкой на площадке. Номер ГИАС вводится отдельно на сайте."),
        ("таблиц|статус|строк|разметк", "Ошибка разбора страницы", "Сравните строку на площадке с карточкой. Если данные есть, проверьте формат таблицы."),
        ("database|sqlite", "Ошибка базы данных", "Проверьте доступ к файлу истории и свободное место на диске."),
    ]
    for pattern, title, hint in rules:
        if re.search(pattern, detail, re.I):
            break
    else:
        title, hint = "Ошибка проверки", "Сверьте данные на площадке. Если сбой повторится, сохраните текст ошибки."
    return dict(title=title, hint=hint, detail=detail or "Причина не записана")


def journal_rows(path, *, detailed=False):
    if not path.exists():
        return [], []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='runs'").fetchone():
            return [], []
        db.execute("BEGIN")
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
        if detailed:
            failures = {}
            for run_id, number, stamp, error in db.execute("""
                    SELECT run_id,number,datetime(checked,'+3 hours'),error FROM checks
                    WHERE error IS NOT NULL AND run_id IN (SELECT id FROM runs ORDER BY id DESC LIMIT 10)
                    ORDER BY run_id DESC, checked, number"""):
                failures.setdefault(run_id, []).append((number, stamp, diagnostic(error)))
            runs = [(*run, failures.get(raw[0], [])) for run, raw in zip(runs, raw_runs)]
            latest = dict(db.execute("""SELECT c.number,c.error FROM checks c
                JOIN (SELECT number,max(run_id) AS last_id FROM checks GROUP BY number) x
                ON c.number=x.number AND c.run_id=x.last_id WHERE c.error IS NOT NULL"""))
            checks = [(*row, diagnostic(latest.get(row[0]))) for row in checks]
        return runs, checks


def read_details(path):
    if not path.exists():
        return {}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='tender_details'").fetchone():
            return {}
        return {n: json.loads(data) for n, data in db.execute("SELECT * FROM tender_details")}


def demo_data(rows):
    samples = [
        ("017", "Сетевое оборудование", "Центр информационных технологий", "Подача предложений", "16", "68 000"),
        ("024", "Поставка офисной мебели", "Городская библиотека", "Подача документов/сведений", "18", "12 480"),
        ("031", "Техническое обслуживание лифтов", "Районная больница", "Завершен", "05", "34 570"),
        ("036", "Бумага для печати", "Управление образования", "Подача предложений", "24", "2 140"),
        ("042", "Ремонт учебных помещений", "Колледж строительства", "Отменен", "07", ""),
        ("053", "Поставка светильников", "Центр культуры", "Различен по лотам", "04", "8 300"),
        ("065", "Компьютерная техника", "Проектный институт", "Признан несостоявшимся", "03", "21 650"),
    ]
    details = {}
    for i, (code, subject, customer, status, day, price) in enumerate(samples):
        n = "ДЕМО-" + code
        if i >= 2:
            rows.append((n, status, f"2026-12-09 09:{50-i:02}:00"))
        details[n] = dict(subject=subject, customer=customer, external=f"ГИАС: 49552{code}",
                          procedure=["Открытый конкурс", "Закупка из одного источника на ЭТП",
                                     "Электронный аукцион"][i % 3],
                          deadline=day+".12.2026", price=price+" BYN" if price else "")
    stamp = "2026-12-09 14:05:00"
    return details, [(stamp, True, 7, 7, 0, None)], [(n, stamp, stamp) for n in details]


def render(rows, query, demo, runs=(), checks=(), details=None, watch=(), demo_only=False, readonly=False):
    items = {}
    for number, status, time in rows:
        items.setdefault(number, []).append([status, time])
    for number in watch:
        items.setdefault(number, [])
    audit = {n: values for n, *values in checks}
    cards = []
    for n, history in items.items():
        fields = (details or {}).get(n, {})
        if query.casefold() not in " ".join([n, *fields.values()]).casefold():
            continue
        cards.append(dict(fields, number=n, history=history, checked=audit.get(n), watched=n in watch))
    payload = dict(cards=cards, demo=demo, runs=runs, checks=checks, demoOnly=demo_only,
                   readonly=readonly, query=query)
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    return template.replace("@DATA@", escape(json.dumps(payload, ensure_ascii=False)))


LOCK = threading.Lock()


def watch_numbers(path):
    if not path.exists():
        return []
    return list(dict.fromkeys(s.strip() for s in path.read_text(encoding="utf-8-sig").splitlines()
                              if s.strip() and not s.lstrip().startswith("#")))


def add_number(path, number):
    number = number.strip().lower()
    if not re.fullmatch(r"auc[0-9]{10}", number):
        raise ValueError("Введите номер в формате auc0003924869.")
    if number in watch_numbers(path):
        raise ValueError("Этот номер уже в списке.")
    original = path.read_bytes() if path.exists() else b""
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(original + (b"\n" if original else b"") + number.encode() + b"\n")
    Path(temp.name).replace(path)


class CabinetHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, db_path, demo, readonly=False, **kwargs):
        self.readonly = readonly
        self.db_path = db_path
        self.watch = db_path.with_name("watchlist.txt")
        self.demo = demo
        super().__init__(*args, **kwargs)

    def reply(self, body, code=200, mime="text/plain", *, journal=False):
        body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", str(len(body)))
        if journal:
            self.send_header("X-Open-Journal", "1")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        host = f"127.0.0.1:{self.server.server_port}"
        if (self.demo or self.readonly or self.headers.get("Host") != host
                or self.headers.get("Origin") != "http://" + host
                or self.headers.get("X-Cabinet") != "1" or self.path not in ("/add", "/check")):
            return self.send_error(403)
        if not LOCK.acquire(False):
            return self.reply("Уже идёт проверка. Дождитесь её окончания.", 409)
        try:
            lengths = self.headers.get_all("Content-Length", [])
            if (self.headers.get("Transfer-Encoding") or len(lengths) != 1
                    or not re.fullmatch(r"[0-9]{1,2}", lengths[0]) or int(lengths[0]) > 64):
                return self.reply("Недопустимый размер запроса.", 400)
            size = int(lengths[0])
            body = self.rfile.read(size).decode()
            if self.path == "/add":
                add_number(self.watch, body)
                return self.reply("Номер добавлен. Нажмите «Проверить», чтобы получить данные.")
            numbers = watch_numbers(self.watch)
            if not numbers:
                return self.reply("Сначала добавьте номер закупки.", 400)
            if size:
                if not re.fullmatch(r"auc[0-9]{10}", body) or body not in numbers:
                    return self.reply("Номер отсутствует в списке проверок или указан неверно.", 400)
                numbers = [body]
            from main import check_numbers
            if check_numbers(numbers, self.db_path):
                return self.reply("Не все данные получены. Подробности в журнале ниже.", journal=True)
            self.reply("Проверка завершена.")
        except ValueError as exc:
            self.reply(str(exc), 400)
        except (OSError, sqlite3.Error, ImportError):
            self.reply("Проверьте доступ к файлам и зависимости проекта.", 503)
        finally:
            LOCK.release()

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path != "/":
            return self.send_error(404)
        params = parse_qs(url.query)
        demo = self.demo or params.get("demo") == ["1"]
        try:
            rows = observations(self.db_path, demo)
            if demo:
                details, runs, checks = demo_data(rows)
                watch = list(details)
            else:
                details = read_details(self.db_path)
                runs, checks = journal_rows(self.db_path, detailed=True)
                watch = [] if self.readonly else watch_numbers(self.watch)
            self.reply(render(rows, params.get("q", [""])[0].strip(), demo, runs, checks,
                              details, watch, self.demo, self.readonly), mime="text/html")
        except (sqlite3.Error, OSError, ValueError):
            self.reply("Не удалось открыть историю или файлы кабинета.", 503)



def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--demo", action="store_true", help="Показать пример без подключения к площадке")
    cli.add_argument("--db", type=Path, help="Открыть другую базу только для чтения")
    cli.add_argument("--port", type=int, default=8765)
    cli.add_argument('--open', action='store_true')
    args = cli.parse_args()
    handler = partial(CabinetHandler, db_path=args.db or Path(__file__).with_name("history.sqlite3"),
                      demo=args.demo, readonly=args.db is not None)
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        print(f"Откройте http://127.0.0.1:{server.server_port}/ · Ctrl+C для остановки", flush=True)
        try:
            if args.open:
                webbrowser.open(f'http://127.0.0.1:{server.server_port}/')
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
