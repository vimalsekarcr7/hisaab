-- 170_claim: where-to-file directory, case updates for the worker, org handover, private safety notes.
-- authorities: kind = labour_office | inter_state_migrant_cell | bocw_board | legal_aid | helpline | ngo.
-- state/district empty = national. verified=0 entries are shown with "check before going".
CREATE TABLE IF NOT EXISTS authorities (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,
  state TEXT,
  district TEXT,
  name TEXT NOT NULL,
  address TEXT,
  phone TEXT,
  hours TEXT,
  source_url TEXT,
  verified INTEGER NOT NULL DEFAULT 0,
  last_checked TEXT,
  note TEXT,
  active INTEGER NOT NULL DEFAULT 1,
  updated_by TEXT,
  updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_authorities_state ON authorities(state, kind);

-- case_updates: only what the caseworker chose to show the worker (status changes, hearing dates,
-- notes marked "share with worker"). Private caseworker notes never go in here.
CREATE TABLE IF NOT EXISTS case_updates (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  case_id INTEGER NOT NULL,
  worker_id INTEGER NOT NULL,
  kind TEXT NOT NULL,
  status TEXT,
  text TEXT,
  hearing_date TEXT,
  by_name TEXT,
  created_at TEXT NOT NULL,
  notify_state TEXT
);
CREATE INDEX IF NOT EXISTS idx_case_updates_case ON case_updates(case_id);
CREATE INDEX IF NOT EXISTS idx_case_updates_worker ON case_updates(worker_id);

-- WhatsApp texts waiting for the worker's next inbound message (outside the 24 h window)
CREATE TABLE IF NOT EXISTS claim_wa_queue (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  wa_id TEXT NOT NULL,
  update_id INTEGER,
  text TEXT NOT NULL,
  created_at TEXT NOT NULL,
  sent_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_claim_wa_queue_wa ON claim_wa_queue(wa_id, sent_at);

-- case_handovers: state requested -> consented (worker agreed in the app) -> done; or declined / cancelled
CREATE TABLE IF NOT EXISTS case_handovers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  case_id INTEGER NOT NULL,
  worker_id INTEGER NOT NULL,
  from_org TEXT NOT NULL,
  to_org TEXT NOT NULL,
  to_org_name TEXT,
  mode TEXT NOT NULL DEFAULT 'share',
  state TEXT NOT NULL DEFAULT 'requested',
  requested_by TEXT,
  requested_at TEXT NOT NULL,
  consented_at TEXT,
  done_at TEXT,
  declined_at TEXT,
  new_case_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_case_handovers_case ON case_handovers(case_id);

CREATE TABLE IF NOT EXISTS claim_audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL,
  actor_kind TEXT NOT NULL,
  actor TEXT,
  worker_id INTEGER,
  case_id INTEGER,
  action TEXT NOT NULL,
  detail TEXT
);
CREATE INDEX IF NOT EXISTS idx_claim_audit_case ON claim_audit(case_id);

-- safety_notes: the worker's private notes. Not part of any caseworker, packet or export view
-- unless she shares one note with one linked org (shared_org / shared_at).
CREATE TABLE IF NOT EXISTS safety_notes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  kind TEXT NOT NULL DEFAULT 'text',
  text TEXT NOT NULL,
  created_at TEXT NOT NULL,
  shared_org TEXT,
  shared_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_safety_notes_worker ON safety_notes(worker_id);

-- Directory seed. Only rows with verified=1 were read from the official page named in source_url
-- on 2026-12-11. Everything else is a pointer to the official site and says "check before going".
INSERT INTO authorities (kind, state, district, name, address, phone, hours, source_url, verified, last_checked, note, updated_by, updated_at) VALUES
('helpline', NULL, NULL, 'NALSA legal aid helpline', NULL, '15100', NULL, 'https://nalsa.gov.in/', 1, '2026-12-11', 'National Legal Services Authority toll-free number, listed on the NALSA home page.', 'seed', '2026-12-11'),
('legal_aid', NULL, NULL, 'NALSA Centre for Citizen Services', 'Jaisalmer House, Man Singh Road, New Delhi 110011', NULL, 'Office hours on working days', 'https://nalsa.gov.in/', 1, '2026-12-11', 'Your District Legal Services Authority is the nearest free legal aid office; ask the helpline for its address.', 'seed', '2026-12-11'),
('helpline', NULL, NULL, 'National Commission for Women helpline', NULL, '14490', '24 hours', 'https://ncw.gov.in/', 1, '2026-12-11', 'Listed on the NCW home page as a 24x7 helpline.', 'seed', '2026-12-11'),
('labour_office', NULL, NULL, 'Chief Labour Commissioner (Central)', NULL, NULL, NULL, 'https://clc.gov.in/', 1, '2026-12-11', 'Central labour enforcement. Its site links a Workers Grievances and Claim portal (samadhan.labour.gov.in). No phone number was listed on the page.', 'seed', '2026-12-11'),
('labour_office', 'Telangana', NULL, 'Department of Labour, Telangana', 'Taks Bhavan, RTC Cross Road, near Devi Theatre, Chikkadpally, Hyderabad 500020', NULL, NULL, 'https://labour.telangana.gov.in/', 1, '2026-12-11', 'Address read from the department site; no office phone number was listed.', 'seed', '2026-12-11'),
('labour_office', 'Karnataka', NULL, 'Karnataka Labour Department', NULL, NULL, NULL, 'https://labour.karnataka.gov.in/', 0, NULL, 'Official site could not be opened when checked. Ask which office handles your area.', 'seed', '2026-12-11'),
('labour_office', 'Tamil Nadu', NULL, 'Tamil Nadu Labour Department', NULL, NULL, NULL, 'https://labour.tn.gov.in/', 0, NULL, 'Official site opens but lists no office address or phone on its home page.', 'seed', '2026-12-11'),
('labour_office', 'Kerala', NULL, 'Kerala Labour Department', NULL, NULL, NULL, 'https://lc.kerala.gov.in/', 0, NULL, 'Official site could not be opened when checked.', 'seed', '2026-12-11'),
('bocw_board', 'Karnataka', NULL, 'Karnataka Building and Other Construction Workers Welfare Board', NULL, NULL, NULL, 'https://kbocwwb.karnataka.gov.in/', 0, NULL, 'Site opens but no address or phone was listed on the page checked.', 'seed', '2026-12-11');
