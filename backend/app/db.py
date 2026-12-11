"""Database access: SQLite (default, zero setup) or Postgres (DATABASE_URL).

All application SQL is written with `?` placeholders in SQLite-compatible syntax;
the `Conn` wrapper rewrites it for Postgres. Rows come back as plain dicts.

Schema lives in backend/app/migrations/NNN_name.sql (SQLite dialect), applied
once each, in filename order, and recorded in `schema_migrations`.
"""
import logging
import re
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from .config import settings

log = logging.getLogger("hisaab.db")

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"

_init_lock = threading.Lock()
_initialised: set = set()


# --------------------------------------------------------------- SQL helpers

def split_statements(sql: str) -> list:
    """Split a migration file into statements. Handles -- comments and quoted
    strings (so a ';' inside '...' does not split). No support for $$ bodies/triggers."""
    out, buf = [], []
    i, n = 0, len(sql)
    quote = None
    while i < n:
        c = sql[i]
        if quote:
            buf.append(c)
            if c == quote:
                if i + 1 < n and sql[i + 1] == quote:  # escaped '' inside a string
                    buf.append(sql[i + 1]); i += 1
                else:
                    quote = None
        elif c in ("'", '"'):
            quote = c; buf.append(c)
        elif c == "-" and sql[i:i + 2] == "--":
            while i < n and sql[i] != "\n":
                i += 1
            continue
        elif c == ";":
            stmt = "".join(buf).strip()
            if stmt:
                out.append(stmt)
            buf = []
        else:
            buf.append(c)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        out.append(tail)
    return out


def to_postgres_ddl(stmt: str) -> str:
    """Translate SQLite-dialect DDL to Postgres."""
    stmt = re.sub(r"\bINTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b", "BIGSERIAL PRIMARY KEY", stmt, flags=re.I)
    stmt = re.sub(r"\bBLOB\b", "BYTEA", stmt, flags=re.I)
    stmt = re.sub(r"\bREAL\b", "DOUBLE PRECISION", stmt, flags=re.I)
    return stmt


def _pg_params(sql: str) -> str:
    """`?` -> `%s` (and literal % -> %%). Do not put a literal `?` inside SQL strings."""
    return sql.replace("%", "%%").replace("?", "%s")


def migration_files() -> list:
    return sorted(MIGRATIONS_DIR.glob("[0-9][0-9][0-9]_*.sql"), key=lambda p: p.name)


# --------------------------------------------------------------- wrapper

class Result:
    """Result of Conn.execute: fetchone()/fetchall() return dicts, rowcount, iterable."""

    def __init__(self, cur):
        self._cur = cur
        self.rowcount = cur.rowcount

    def fetchone(self):
        row = self._cur.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self):
        return [dict(r) for r in self._cur.fetchall()]

    def __iter__(self):
        return iter(self.fetchall())


class Conn:
    """Thin uniform wrapper over sqlite3 / psycopg connections (autocommit mode)."""

    def __init__(self, raw, dialect: str):
        self.raw = raw
        self.dialect = dialect            # "sqlite" | "postgres"
        self._depth = 0

    @property
    def is_postgres(self) -> bool:
        return self.dialect == "postgres"

    def _sql(self, sql: str) -> str:
        return _pg_params(sql) if self.is_postgres else sql

    def execute(self, sql: str, params=()) -> Result:
        p = tuple(params)
        if self.is_postgres:
            # psycopg only parses %s placeholders when params are given
            cur = self.raw.execute(self._sql(sql) if p else sql, p or None)
        else:
            cur = self.raw.execute(sql, p)
        return Result(cur)

    def insert(self, sql: str, params=()) -> int:
        """Run an INSERT and return the new row id."""
        if self.is_postgres:
            cur = self.raw.execute(self._sql(sql) + " RETURNING id", tuple(params))
            return cur.fetchone()["id"]
        return self.raw.execute(sql, tuple(params)).lastrowid

    @contextmanager
    def transaction(self):
        """BEGIN (IMMEDIATE on SQLite) ... COMMIT, ROLLBACK on error. Nested use
        joins the outer transaction (no savepoints)."""
        if self._depth:
            self._depth += 1
            try:
                yield self
            finally:
                self._depth -= 1
            return
        self.raw.execute("BEGIN IMMEDIATE" if not self.is_postgres else "BEGIN")
        self._depth = 1
        try:
            yield self
            self.raw.execute("COMMIT")
        except BaseException:
            try:
                self.raw.execute("ROLLBACK")
            except Exception:  # connection already broken
                pass
            raise
        finally:
            self._depth = 0

    def lock_worker(self, worker_id: int) -> None:
        """Serialise writers of one worker's hash chain. Call inside transaction().
        SQLite: BEGIN IMMEDIATE already holds the single write lock (no-op).
        Postgres: row lock on the worker row until the transaction ends."""
        if self.is_postgres:
            self.raw.execute("SELECT id FROM workers WHERE id=%s FOR UPDATE", (worker_id,))

    def close(self):
        self.raw.close()


# --------------------------------------------------------------- connect / migrate

def _pg_connect():
    import psycopg
    from psycopg.rows import dict_row
    # prepare_threshold=None: no server-side prepared statements (Neon's pooler is pgbouncer)
    return psycopg.connect(settings.database_url, autocommit=True, row_factory=dict_row,
                           prepare_threshold=None)


def _sqlite_connect():
    conn = sqlite3.connect(settings.database_path, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _open() -> Conn:
    if settings.database_url:
        return Conn(_pg_connect(), "postgres")
    return Conn(_sqlite_connect(), "sqlite")


def run_migrations(conn: Conn) -> list:
    """Apply pending migrations; returns the names applied now."""
    # Transaction-level advisory locks (not session locks): they are safe behind a
    # transaction-pooling proxy such as Neon's pooler, and are released on COMMIT/ROLLBACK.
    def _lock():
        if conn.is_postgres:
            conn.execute("SELECT pg_advisory_xact_lock(727274)")  # several workers booting at once

    with conn.transaction():
        _lock()
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations "
                     "(name TEXT PRIMARY KEY, applied_at TEXT)")
    done = {r["name"] for r in conn.execute("SELECT name FROM schema_migrations").fetchall()}
    applied = []
    for path in migration_files():
        if path.name in done:
            continue
        stmts = split_statements(path.read_text(encoding="utf-8"))
        with conn.transaction():
            _lock()
            if conn.execute("SELECT 1 AS x FROM schema_migrations WHERE name=?",
                            (path.name,)).fetchone():
                continue  # another process applied it while we waited for the lock
            for stmt in stmts:
                conn.execute(to_postgres_ddl(stmt) if conn.is_postgres else stmt)
            conn.execute("INSERT INTO schema_migrations (name, applied_at) VALUES (?, ?)",
                         (path.name, _utc_now()))
        applied.append(path.name)
        log.info("applied migration %s", path.name)
    return applied


def _utc_now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _init_key() -> str:
    return settings.database_url or settings.database_path


def init_db() -> None:
    key = _init_key()
    with _init_lock:
        if key in _initialised and (settings.database_url or Path(key).exists()):
            return
        if not settings.database_url:
            Path(key).parent.mkdir(parents=True, exist_ok=True)
        conn = _open()
        try:
            run_migrations(conn)
        finally:
            conn.close()
        _initialised.add(key)


@contextmanager
def get_conn():
    """Yield a `Conn` (autocommit; use conn.transaction() for atomic groups)."""
    init_db()
    conn = _open()
    try:
        yield conn
    finally:
        conn.close()


def row_to_dict(row):
    return dict(row) if row is not None else None


def get_worker(conn, worker_id: int):
    return conn.execute("SELECT * FROM workers WHERE id=?", (worker_id,)).fetchone()


def worker_count(conn) -> int:
    return conn.execute("SELECT COUNT(*) AS n FROM workers").fetchone()["n"]
