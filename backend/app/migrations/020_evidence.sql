-- 020_evidence: preserved original audio, photo evidence, witnesses, custody log, anchors.
CREATE TABLE IF NOT EXISTS evidence (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  kind TEXT NOT NULL,
  subkind TEXT,
  mime TEXT,
  size INTEGER NOT NULL,
  sha256 TEXT NOT NULL,
  client_sha256 TEXT,
  hash_match INTEGER,
  data BLOB NOT NULL,
  caption TEXT,
  entry_id INTEGER,
  engagement_id INTEGER,
  received_at TEXT NOT NULL,
  received_at_ist TEXT NOT NULL,
  withdrawn INTEGER NOT NULL DEFAULT 0,
  withdrawn_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_evidence_worker ON evidence (worker_id, id);
CREATE INDEX IF NOT EXISTS idx_evidence_entry ON evidence (entry_id);

CREATE TABLE IF NOT EXISTS evidence_custody (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  evidence_id INTEGER NOT NULL,
  action TEXT NOT NULL,
  actor TEXT NOT NULL,
  at TEXT NOT NULL,
  note TEXT
);
CREATE INDEX IF NOT EXISTS idx_custody_evidence ON evidence_custody (evidence_id, id);

CREATE TABLE IF NOT EXISTS witnesses (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entry_id INTEGER NOT NULL,
  worker_id INTEGER NOT NULL,
  code TEXT NOT NULL,
  lang TEXT,
  created_at TEXT NOT NULL,
  name TEXT,
  phone_masked TEXT,
  confirmed_at TEXT,
  voice_evidence_id INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_witness_code ON witnesses (code);
CREATE INDEX IF NOT EXISTS idx_witness_entry ON witnesses (entry_id);

CREATE TABLE IF NOT EXISTS anchors (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  anchor_date TEXT NOT NULL,
  merkle_root TEXT NOT NULL,
  leaf_count INTEGER NOT NULL,
  signature TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_anchor_date ON anchors (anchor_date);
