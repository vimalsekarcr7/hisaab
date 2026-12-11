-- 150_chain: contractor chain per engagement, what was promised at hiring, bonded-labour signals.
-- The chain is ordered (position 1 = top: principal employer). Hiring terms are append-only
-- versions (active=1 is the current one); real captures also write a hash-chained `note` entry
-- (entry_id) whose meta holds the same terms.
CREATE TABLE IF NOT EXISTS chain_links (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  engagement_id INTEGER,
  seq INTEGER NOT NULL DEFAULT 1,
  role TEXT NOT NULL DEFAULT 'contractor',
  name TEXT NOT NULL,
  phone TEXT,
  how_paid TEXT,
  is_demo INTEGER NOT NULL DEFAULT 0,
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chain_links_worker ON chain_links(worker_id, engagement_id);
CREATE TABLE IF NOT EXISTS hiring_terms (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  engagement_id INTEGER,
  entry_id INTEGER,
  terms_hash TEXT,
  source_village TEXT,
  source_district TEXT,
  source_state TEXT,
  hired_on TEXT,
  recruiter_name TEXT,
  recruiter_role TEXT,
  promised_rate REAL,
  rate_unit TEXT,
  advance_amount REAL,
  repay_terms TEXT,
  food TEXT,
  food_deduction REAL,
  room TEXT,
  travel TEXT,
  deductions_agreed TEXT,
  pay_period TEXT,
  expected_days INTEGER,
  note TEXT,
  is_demo INTEGER NOT NULL DEFAULT 0,
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_hiring_terms_worker ON hiring_terms(worker_id, active);
CREATE TABLE IF NOT EXISTS chain_signals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  kind TEXT NOT NULL,
  source TEXT,
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chain_signals_worker ON chain_signals(worker_id, active);
