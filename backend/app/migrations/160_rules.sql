-- 160_rules: wage-rule checks (overtime, piece-rate measurement, deductions, equal pay) and the
-- data-driven minimum-wage rate table. Nothing here touches the hash-chained entries.

-- Minimum wage per day by state, category (scheduled employment), skill level and optional zone.
-- Lookups pick the newest row whose effective_from <= the entry date. Rows are only ever added.
CREATE TABLE IF NOT EXISTS min_wage_rates (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  state TEXT NOT NULL,
  category TEXT NOT NULL DEFAULT 'construction',
  skill TEXT NOT NULL DEFAULT 'unskilled',
  zone TEXT,
  amount_per_day REAL NOT NULL,
  effective_from TEXT NOT NULL,
  source_url TEXT,
  verified INTEGER NOT NULL DEFAULT 0,
  note TEXT,
  created_at TEXT NOT NULL,
  created_by TEXT
);
CREATE INDEX IF NOT EXISTS idx_mwr_lookup ON min_wage_rates(state, category, skill, effective_from);

-- The figures the ledger has always used (wages.CITIES), moved here unchanged. Not sourced: verified = 0.
INSERT INTO min_wage_rates (state, category, skill, zone, amount_per_day, effective_from, source_url, verified, note, created_at, created_by) VALUES
 ('Karnataka', 'construction', 'unskilled', NULL, 650, '2000-01-01', NULL, 0, 'Illustrative placeholder carried over from the first release. Verify against the current state notification.', '2026-12-11', 'seed'),
 ('Telangana', 'construction', 'unskilled', NULL, 600, '2000-01-01', NULL, 0, 'Illustrative placeholder carried over from the first release. Verify against the current state notification.', '2026-12-11', 'seed'),
 ('Tamil Nadu', 'construction', 'unskilled', NULL, 650, '2000-01-01', NULL, 0, 'Illustrative placeholder carried over from the first release. Verify against the current state notification.', '2026-12-11', 'seed'),
 ('Kerala', 'construction', 'unskilled', NULL, 800, '2000-01-01', NULL, 0, 'Illustrative placeholder carried over from the first release. Verify against the current state notification.', '2026-12-11', 'seed');

-- Legal thresholds kept as data so they can be corrected without a release. verify = 1 means
-- "not yet checked against the current rules; show a verify flag".
CREATE TABLE IF NOT EXISTS rules_config (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cfg_key TEXT NOT NULL UNIQUE,
  value REAL NOT NULL,
  verify INTEGER NOT NULL DEFAULT 1,
  note TEXT
);
INSERT INTO rules_config (cfg_key, value, verify, note) VALUES
 ('overtime_daily_hours', 9, 1, 'Normal working day, hours. Hours beyond this count as overtime.'),
 ('overtime_weekly_hours', 48, 1, 'Normal working week, hours.'),
 ('overtime_multiplier', 2, 1, 'Overtime is paid at not less than twice the ordinary rate (Code on Wages, 2019).'),
 ('overtime_hours_per_day_basis', 8, 1, 'Hours that a day wage covers; hourly rate = day wage / this.'),
 ('deduction_cap_pct', 50, 1, 'Total deductions in a wage period should not go above this share of the wages.'),
 ('measurement_tolerance_pct', 2, 0, 'Differences in counted units below this share are not flagged.'),
 ('equal_pay_tolerance_pct', 5, 0, 'Pay per hour differences below this share are not flagged.');

-- Per-engagement choices for the rules: skill level and what food/room deduction was agreed.
CREATE TABLE IF NOT EXISTS engagement_rules (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  engagement_id INTEGER NOT NULL UNIQUE,
  worker_id INTEGER NOT NULL,
  skill TEXT NOT NULL DEFAULT 'unskilled',
  zone TEXT,
  agreed_food_room_per_day REAL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_engagement_rules_worker ON engagement_rules(worker_id);

-- Optional, worker-entered gender of the diary owner (team members already have gang_members.gender).
CREATE TABLE IF NOT EXISTS rules_worker_gender (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL UNIQUE,
  gender TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

-- Piece-rate counting: what the worker counted against what the contractor counted.
CREATE TABLE IF NOT EXISTS piece_measurements (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  engagement_id INTEGER,
  work_date TEXT NOT NULL,
  item TEXT,
  unit TEXT,
  worker_units REAL NOT NULL,
  contractor_units REAL NOT NULL,
  unit_rate REAL NOT NULL,
  evidence_id INTEGER,
  note TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_piece_meas_worker ON piece_measurements(worker_id, work_date);
