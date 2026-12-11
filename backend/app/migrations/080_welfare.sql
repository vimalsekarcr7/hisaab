-- 080_welfare: injury log (each injury also has a hash-chained ledger entry of type 'injury')
-- and the worker's own marking of which engagements were construction work.
CREATE TABLE IF NOT EXISTS injuries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  entry_id INTEGER,
  entry_hash TEXT,
  engagement_id INTEGER,
  injury_date TEXT NOT NULL,
  injury_time TEXT,
  site TEXT,
  contractor TEXT,
  what_happened TEXT NOT NULL,
  body_part TEXT,
  told_name TEXT,
  told_role TEXT,
  first_aid INTEGER NOT NULL DEFAULT 0,
  hospital INTEGER NOT NULL DEFAULT 0,
  hospital_name TEXT,
  medical_cost REAL NOT NULL DEFAULT 0,
  medical_paid_by TEXT NOT NULL DEFAULT 'none',
  days_lost INTEGER NOT NULL DEFAULT 0,
  language TEXT,
  transcript TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_injuries_worker ON injuries (worker_id, injury_date);
CREATE INDEX IF NOT EXISTS idx_injuries_entry ON injuries (entry_id);

CREATE TABLE IF NOT EXISTS welfare_work_types (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  engagement_id INTEGER,
  work_type TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_welfare_wt_worker ON welfare_work_types (worker_id, engagement_id);
