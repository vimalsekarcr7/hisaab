-- 210_settle: demand letter (pre-complaint) and the contractor's confirmation link.
-- settle_meta: key/value, holds the link-signing secret (generated on first use, SETTLE_LINK_SECRET overrides it).
CREATE TABLE IF NOT EXISTS settle_meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

-- settle_links: one signed, expiring, revocable public link. snapshot = the short neutral summary the
-- contractor sees (JSON); snapshot_hash = sha256 of it. The token itself is derived (id.exp.hmac), not stored.
CREATE TABLE IF NOT EXISTS settle_links (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  engagement_id INTEGER NOT NULL,
  tid TEXT NOT NULL,
  lang TEXT NOT NULL,
  snapshot TEXT NOT NULL,
  snapshot_hash TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  revoked_at TEXT,
  responded_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_settle_links_tid ON settle_links (tid);
CREATE INDEX IF NOT EXISTS idx_settle_links_worker ON settle_links (worker_id, engagement_id);

-- demand_letters: the letter as generated (numbers copied from the ledger at that moment) and
-- when the worker said "I sent it" (sent_entry_id = the hash-chained note entry).
CREATE TABLE IF NOT EXISTS demand_letters (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  engagement_id INTEGER NOT NULL,
  link_id INTEGER,
  lang TEXT NOT NULL,
  pay_days INTEGER NOT NULL,
  pay_by TEXT NOT NULL,
  amount REAL NOT NULL,
  overdue REAL NOT NULL DEFAULT 0,
  body TEXT NOT NULL,
  text_hash TEXT NOT NULL,
  created_at TEXT NOT NULL,
  sent_at TEXT,
  sent_entry_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_demand_letters_worker ON demand_letters (worker_id, engagement_id);

-- settle_acks: the contractor's answer. ack_hash = sha256 of the canonical record; ip_hash is salted,
-- the raw IP is never stored; entry_id = the hash-chained note entry written for the worker.
CREATE TABLE IF NOT EXISTS settle_acks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  link_id INTEGER NOT NULL,
  worker_id INTEGER NOT NULL,
  engagement_id INTEGER NOT NULL,
  verdict TEXT NOT NULL,
  reason TEXT,
  confirmer_name TEXT,
  confirmer_phone_masked TEXT,
  snapshot_hash TEXT NOT NULL,
  ack_hash TEXT NOT NULL,
  ip_hash TEXT,
  user_agent TEXT,
  created_at TEXT NOT NULL,
  entry_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_settle_acks_worker ON settle_acks (worker_id, engagement_id);
