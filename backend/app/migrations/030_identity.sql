-- 030_identity: Hisaab ID + PIN, sessions, caseworker auth, consent, audit log, deletion escrow.
ALTER TABLE workers ADD COLUMN hisaab_id TEXT;
ALTER TABLE workers ADD COLUMN deletion_requested_at TEXT;
ALTER TABLE workers ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0;
CREATE UNIQUE INDEX IF NOT EXISTS idx_workers_hisaab_id ON workers(hisaab_id);

-- credentials live apart from workers so SELECT * FROM workers never leaks hashes
CREATE TABLE IF NOT EXISTS worker_credentials (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  pin_hash TEXT NOT NULL,
  salt TEXT NOT NULL,
  duress_hash TEXT,
  duress_salt TEXT,
  decoy_worker_id INTEGER,
  discreet INTEGER NOT NULL DEFAULT 0,
  over18 INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_worker_credentials_worker ON worker_credentials(worker_id);

CREATE TABLE IF NOT EXISTS orgs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  code TEXT NOT NULL,
  name TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_orgs_code ON orgs(code);

CREATE TABLE IF NOT EXISTS caseworkers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  org_id INTEGER NOT NULL,
  name TEXT NOT NULL,
  pin_hash TEXT NOT NULL,
  salt TEXT NOT NULL,
  is_admin INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  token_hash TEXT NOT NULL,
  kind TEXT NOT NULL,
  subject_id INTEGER NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_sessions_token ON sessions(token_hash);

CREATE TABLE IF NOT EXISTS auth_lockouts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  lock_key TEXT NOT NULL,
  failed_attempts INTEGER NOT NULL DEFAULT 0,
  locked_until TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_auth_lockouts_key ON auth_lockouts(lock_key);

-- append-only: rows are only ever inserted
CREATE TABLE IF NOT EXISTS consents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  purpose TEXT NOT NULL,
  granted INTEGER NOT NULL,
  notice_version TEXT NOT NULL,
  language TEXT,
  at TEXT NOT NULL,
  method TEXT NOT NULL DEFAULT 'tap'
);
CREATE INDEX IF NOT EXISTS idx_consents_worker ON consents(worker_id, purpose, id);

-- append-only: rows are only ever inserted
CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  actor_type TEXT NOT NULL,
  actor_id INTEGER,
  worker_id INTEGER,
  action TEXT NOT NULL,
  detail TEXT,
  at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_worker ON audit_log(worker_id, id);
