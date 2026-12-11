-- 140_access: assisted onboarding, nominee / family access, account recovery.
-- Temporary PIN marker: pin_fp = sha256 of the credentials pin_hash at issue time. The temp PIN counts as
-- "still in force" only while that hash is unchanged, so any PIN change (any route) ends the obligation.
CREATE TABLE IF NOT EXISTS access_temp_pins (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  pin_fp TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  issued_by INTEGER,
  created_at TEXT NOT NULL,
  cleared_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_access_temp_worker ON access_temp_pins(worker_id);

-- who registered the worker, the attestation and the itemised consents the worker chose
CREATE TABLE IF NOT EXISTS access_onboardings (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  caseworker_id INTEGER NOT NULL,
  org_key TEXT NOT NULL,
  home_state TEXT,
  home_district TEXT,
  notice_language TEXT NOT NULL,
  worker_present INTEGER NOT NULL DEFAULT 1,
  notice_read INTEGER NOT NULL DEFAULT 1,
  consents TEXT NOT NULL,
  attested_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_access_onb_org ON access_onboardings(org_key, id);
CREATE INDEX IF NOT EXISTS idx_access_onb_worker ON access_onboardings(worker_id);

ALTER TABLE orgs ADD COLUMN phone TEXT;

CREATE TABLE IF NOT EXISTS access_nominees (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  name TEXT NOT NULL,
  relation TEXT NOT NULL,
  phone TEXT,
  created_at TEXT NOT NULL,
  removed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_access_nom_worker ON access_nominees(worker_id);

-- status: pending (step 1 recorded) | confirmed (step 2 done, code issued) | rejected | cancelled
CREATE TABLE IF NOT EXISTS access_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  nominee_id INTEGER NOT NULL,
  org_key TEXT NOT NULL,
  opened_by INTEGER NOT NULL,
  reason TEXT NOT NULL,
  proof_notes TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  created_at TEXT NOT NULL,
  confirmed_by INTEGER,
  confirmed_at TEXT,
  confirm_note TEXT,
  closed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_access_req_worker ON access_requests(worker_id, id);
CREATE INDEX IF NOT EXISTS idx_access_req_org ON access_requests(org_key, id);

CREATE TABLE IF NOT EXISTS access_codes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  request_id INTEGER NOT NULL,
  worker_id INTEGER NOT NULL,
  nominee_id INTEGER NOT NULL,
  code_hash TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  revoked_at TEXT,
  revoked_by TEXT,
  last_used_at TEXT,
  uses INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_access_codes_hash ON access_codes(code_hash);
CREATE INDEX IF NOT EXISTS idx_access_codes_worker ON access_codes(worker_id);

-- recovery by a caseworker: one-time reset code (hash only), checklist kept for the audit trail
CREATE TABLE IF NOT EXISTS access_reset_codes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  caseworker_id INTEGER NOT NULL,
  code_hash TEXT NOT NULL,
  checklist TEXT NOT NULL,
  note TEXT,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  used_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_access_reset_worker ON access_reset_codes(worker_id, id)
