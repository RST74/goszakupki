"""Учёт обходов и проверок в базе истории."""


def begin_run(db, total):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS runs (
            id INTEGER PRIMARY KEY, started TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            finished TEXT, total INTEGER NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS checks (
            run_id INTEGER NOT NULL, number TEXT NOT NULL,
            checked TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, error TEXT,
            PRIMARY KEY(run_id, number))""")
        db.execute("CREATE INDEX IF NOT EXISTS checks_number ON checks(number, run_id)")
        db.execute("""CREATE TABLE IF NOT EXISTS run_stops (
            run_id INTEGER PRIMARY KEY, reason TEXT NOT NULL, retry_at INTEGER)""")
        return db.execute("INSERT INTO runs(total) VALUES (?)", (total,)).lastrowid


def save_check(db, run_id, number, error=None):
    db.execute("INSERT INTO checks(run_id, number, error) VALUES (?, ?, ?)",
               (run_id, number, error))


def finish_run(db, run_id):
    with db:
        db.execute("UPDATE runs SET finished=CURRENT_TIMESTAMP WHERE id=?", (run_id,))
