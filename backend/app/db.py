"""SQLite access using only the stdlib. One short-lived connection per call."""
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS workers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  language TEXT NOT NULL,
  city TEXT NOT NULL,
  phone TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS entries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL REFERENCES workers(id),
  work_date TEXT NOT NULL,
  site TEXT, contractor TEXT,
  start_time TEXT, end_time TEXT, hours REAL,
  amount_paid REAL NOT NULL DEFAULT 0,
  amount_pending REAL NOT NULL DEFAULT 0,
  advance REAL NOT NULL DEFAULT 0,
  notes TEXT, transcript TEXT, language TEXT,
  latitude REAL, longitude REAL,
  expected_wage REAL,
  shortfall REAL NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  prev_hash TEXT NOT NULL,
  hash TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_entries_worker ON entries(worker_id, id);
"""

_init_lock = threading.Lock()
_initialised: set = set()


def init_db() -> None:
    path = settings.database_path
    with _init_lock:
        if path in _initialised and Path(path).exists():
            return
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path)
        try:
            conn.executescript(SCHEMA)
            conn.commit()
        finally:
            conn.close()
        _initialised.add(path)


@contextmanager
def get_conn():
    """Yield a connection with Row factory; commit on success, rollback on error."""
    init_db()
    # isolation_level=None -> we control transactions explicitly (BEGIN IMMEDIATE
    # in the ledger so two writers cannot fork a worker's hash chain).
    conn = sqlite3.connect(settings.database_path, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
    finally:
        conn.close()


def row_to_dict(row):
    return dict(row) if row is not None else None


def get_worker(conn, worker_id: int):
    return row_to_dict(conn.execute("SELECT * FROM workers WHERE id=?", (worker_id,)).fetchone())


def worker_count(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM workers").fetchone()[0]
