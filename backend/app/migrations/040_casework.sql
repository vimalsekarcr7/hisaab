-- 040_casework: helpdesk links (worker consent), cases, notes, status history, minimum-wage dataset.
CREATE TABLE IF NOT EXISTS helpdesks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  org_key TEXT NOT NULL,
  code TEXT NOT NULL,
  name TEXT NOT NULL,
  city TEXT,
  active INTEGER NOT NULL DEFAULT 1,
  listed INTEGER NOT NULL DEFAULT 0
);
-- listed = shown in the worker app's list; unlisted helpdesks are reached by typing their code
INSERT INTO helpdesks (org_key, code, name, city, active, listed) VALUES ('demo', 'DEMO', 'Demo Helpdesk', 'Bengaluru', 1, 1);

-- org_id holds the caseworker's org key as lower-case text; a link is active while revoked_at IS NULL
CREATE TABLE IF NOT EXISTS worker_org_links (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  org_id TEXT NOT NULL,
  consented_at TEXT NOT NULL,
  revoked_at TEXT,
  org_name TEXT,
  scope TEXT
);
CREATE INDEX IF NOT EXISTS idx_wol_worker ON worker_org_links(worker_id, org_id);
CREATE INDEX IF NOT EXISTS idx_wol_org ON worker_org_links(org_id);

CREATE TABLE IF NOT EXISTS cases (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  org_id TEXT NOT NULL,
  engagement_id INTEGER,
  title TEXT NOT NULL,
  claimed_amount REAL NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'new',
  recovered_amount REAL NOT NULL DEFAULT 0,
  opened_at TEXT NOT NULL,
  resolved_at TEXT,
  next_action TEXT,
  next_action_date TEXT,
  resolution TEXT,
  source TEXT NOT NULL DEFAULT 'caseworker',
  created_by TEXT
);
CREATE INDEX IF NOT EXISTS idx_cases_org ON cases(org_id, status);
CREATE INDEX IF NOT EXISTS idx_cases_worker ON cases(worker_id);

CREATE TABLE IF NOT EXISTS case_notes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  case_id INTEGER NOT NULL,
  author TEXT NOT NULL,
  text TEXT NOT NULL,
  at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_case_notes_case ON case_notes(case_id);

CREATE TABLE IF NOT EXISTS case_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  case_id INTEGER NOT NULL,
  kind TEXT NOT NULL DEFAULT 'status',
  status TEXT,
  by_name TEXT,
  note TEXT,
  amount REAL,
  at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_case_events_case ON case_events(case_id);

-- worker-reported indicators that route to the bonded-labour pathway instead of a wage claim
CREATE TABLE IF NOT EXISTS worker_flags (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  confinement INTEGER NOT NULL DEFAULT 0,
  documents_withheld INTEGER NOT NULL DEFAULT 0,
  debt_bondage INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_worker_flags_worker ON worker_flags(worker_id);

CREATE TABLE IF NOT EXISTS casework_access_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  org_id TEXT,
  caseworker_id TEXT,
  worker_id INTEGER,
  case_id INTEGER,
  action TEXT NOT NULL,
  at TEXT NOT NULL
);

-- versioned minimum-wage dataset: state x employment x zone x skill x effective date
CREATE TABLE IF NOT EXISTS min_wages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  state TEXT NOT NULL,
  employment TEXT NOT NULL,
  zone TEXT NOT NULL,
  skill TEXT NOT NULL,
  effective_from TEXT NOT NULL,
  basic REAL,
  vda REAL,
  total REAL NOT NULL,
  source TEXT,
  verified INTEGER NOT NULL DEFAULT 0,
  notes TEXT
);
CREATE INDEX IF NOT EXISTS idx_min_wages_lookup ON min_wages(state, employment, skill, effective_from);

-- Karnataka: 22 May 2026 consolidated revision (zone-wise). Reported rates, reported under court challenge.
INSERT INTO min_wages (state, employment, zone, skill, effective_from, basic, vda, total, source, verified, notes) VALUES
 ('Karnataka', 'construction', 'Zone 1', 'unskilled', '2026-05-22', 899.09, 0, 899.09, 'Secondary compilations (TeamLease RegTech, Keka, AscentHR) of the notification of 22 May 2026', 0, 'Reported under court challenge (Karnataka HC) - verify before use. One source puts the Greater Bengaluru unskilled construction rate at 938.73/day including VDA.'),
 ('Karnataka', 'construction', 'Zone 2', 'unskilled', '2026-05-22', 817.35, 0, 817.35, 'Secondary compilations of the notification of 22 May 2026', 0, 'Reported under court challenge - verify before use.'),
 ('Karnataka', 'construction', 'Zone 3', 'unskilled', '2026-05-22', 743.05, 0, 743.05, 'Secondary compilations of the notification of 22 May 2026', 0, 'Reported under court challenge - verify before use.'),
 ('Karnataka', 'construction', 'Zone 1', 'unskilled', '2020-01-01', NULL, NULL, 650, 'Hisaab placeholder', 0, 'Placeholder used before the 2026 revision - verify. The official site reportedly still served the superseded 2023 schedule.');

-- Central sphere (Chief Labour Commissioner), construction, Area A / B / C
INSERT INTO min_wages (state, employment, zone, skill, effective_from, basic, vda, total, source, verified, notes) VALUES
 ('Central', 'construction', 'Area A', 'unskilled', '2026-04-01', NULL, NULL, 827, 'Secondary compilations (HRTailor, Digiliance)', 0, 'Secondary source - verify against the CLC order.'),
 ('Central', 'construction', 'Area A', 'unskilled', '2026-10-01', 523, 317, 840, 'Secondary compilations (HRTailor, Digiliance, IndianPayCalculator) of the CLC VDA order', 0, 'Secondary source - verify against the CLC order.'),
 ('Central', 'construction', 'Area B', 'unskilled', '2026-10-01', NULL, NULL, 704, 'Secondary compilations', 0, 'Secondary source - verify.'),
 ('Central', 'construction', 'Area C', 'unskilled', '2026-10-01', NULL, NULL, 565, 'Secondary compilations', 0, 'Secondary source - verify.'),
 ('Central', 'construction', 'Area A', 'semi-skilled', '2026-10-01', NULL, NULL, 933, 'Secondary compilations', 0, 'Secondary source - verify.'),
 ('Central', 'construction', 'Area A', 'skilled', '2026-10-01', NULL, NULL, 1024, 'Secondary compilations', 0, 'Secondary source - verify.'),
 ('Central', 'construction', 'Area A', 'highly-skilled', '2026-10-01', NULL, NULL, 1111, 'Secondary compilations', 0, 'Secondary source - verify.');

-- Telangana, Tamil Nadu, Kerala: current 2026 notifications were not retrieved. Placeholders only.
INSERT INTO min_wages (state, employment, zone, skill, effective_from, basic, vda, total, source, verified, notes) VALUES
 ('Telangana', 'construction', 'All', 'unskilled', '2020-01-01', NULL, NULL, 600, 'Hisaab placeholder', 0, 'PLACEHOLDER - the current notification was not retrieved. Do not rely on it.'),
 ('Tamil Nadu', 'construction', 'All', 'unskilled', '2020-01-01', NULL, NULL, 650, 'Hisaab placeholder', 0, 'PLACEHOLDER - the current notification was not retrieved. Do not rely on it.'),
 ('Kerala', 'construction', 'All', 'unskilled', '2020-01-01', NULL, NULL, 800, 'Hisaab placeholder', 0, 'PLACEHOLDER - the current notification was not retrieved. Do not rely on it.');
