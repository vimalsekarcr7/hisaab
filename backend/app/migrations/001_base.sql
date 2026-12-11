-- 001_base: the original Hisaab schema (workers + hash-chained entries).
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
