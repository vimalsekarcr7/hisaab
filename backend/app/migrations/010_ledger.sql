-- 010_ledger: engagements (contractor x site) + hash chain v2 + typed money amounts.
CREATE TABLE IF NOT EXISTS engagements (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL REFERENCES workers(id),
  contractor_name TEXT,
  contractor_phone TEXT,
  principal_employer TEXT,
  site_name TEXT,
  site_address TEXT,
  site_lat REAL,
  site_lng REAL,
  wage_rate REAL,
  rate_unit TEXT NOT NULL DEFAULT 'day',
  piece_unit TEXT,
  piece_basis REAL NOT NULL DEFAULT 1,
  wage_period TEXT NOT NULL DEFAULT 'daily',
  start_date TEXT,
  end_date TEXT,
  status TEXT NOT NULL DEFAULT 'active',
  is_current INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_engagements_worker ON engagements(worker_id, id);
-- v1 rows keep hash_version 1 and verify as before; new rows are written with 2 and also cover
-- entry_type, engagement_id, meta and amount in the hash.
ALTER TABLE entries ADD COLUMN hash_version INTEGER NOT NULL DEFAULT 1;
-- amount: money for kharchi / deduction / withheld / settlement / piece_work (payment uses
-- amount_paid and advance uses advance, as before).
ALTER TABLE entries ADD COLUMN amount REAL;
