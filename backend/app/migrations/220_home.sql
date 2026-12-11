-- 220_home: monthly summary to the family, callback requests to a linked helpdesk.
-- The family-summary consent is a row in `consents` (purpose 'family_summary'), not a column here.

-- one family contact per worker (nominee_id set when the contact was copied from a nominee)
CREATE TABLE IF NOT EXISTS home_family (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  nominee_id INTEGER,
  name TEXT NOT NULL,
  relation TEXT NOT NULL,
  phone TEXT,
  include_contractor INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  removed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_home_family_worker ON home_family(worker_id);

-- one-time code the family member sends to the bot (FAMILY 123456); only a hash is kept
CREATE TABLE IF NOT EXISTS home_family_codes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  code_hash TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  used_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_home_family_codes_hash ON home_family_codes(code_hash);

-- the family number that messaged the bot and was linked (FAMILY_SUMMARY_BOT only)
CREATE TABLE IF NOT EXISTS home_family_wa (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  wa_id TEXT NOT NULL,
  language TEXT NOT NULL DEFAULT 'hi-IN',
  linked_at TEXT NOT NULL,
  last_inbound_at TEXT,
  active INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_home_family_wa_wa ON home_family_wa(wa_id, active);
CREATE INDEX IF NOT EXISTS idx_home_family_wa_worker ON home_family_wa(worker_id, active);

-- every summary prepared for sending. channel: share (worker taps send in her own WhatsApp) | bot.
-- status: shared | sent | queued | failed. text is kept so the worker can see exactly what went home.
CREATE TABLE IF NOT EXISTS home_summaries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  month TEXT NOT NULL,
  channel TEXT NOT NULL,
  status TEXT NOT NULL,
  recipient TEXT,
  wa_id TEXT,
  days INTEGER,
  received REAL,
  pending REAL,
  overdue REAL,
  with_contractor INTEGER NOT NULL DEFAULT 0,
  text TEXT NOT NULL,
  created_at TEXT NOT NULL,
  sent_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_home_summaries_worker ON home_summaries(worker_id, id);
CREATE INDEX IF NOT EXISTS idx_home_summaries_queue ON home_summaries(status, wa_id);

-- "call me back". window: now | morning | evening. reason: wages | injury | safety | other.
-- status: requested | called | no_answer | cancelled
CREATE TABLE IF NOT EXISTS home_callbacks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  org_id TEXT NOT NULL,
  call_window TEXT NOT NULL,
  reason TEXT NOT NULL DEFAULT 'other',
  phone TEXT,
  discreet INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'requested',
  created_at TEXT NOT NULL,
  handled_by INTEGER,
  handled_at TEXT,
  note TEXT
);
CREATE INDEX IF NOT EXISTS idx_home_callbacks_org ON home_callbacks(org_id, status, id);
CREATE INDEX IF NOT EXISTS idx_home_callbacks_worker ON home_callbacks(worker_id, id)
