-- 070_gang: jodi / gang (team) mode. Members are people the recorder works with who may not have
-- the app. entry_members credits one work entry to several people individually; the same
-- allocation is also written into entries.meta (hashed in v2) so it is tamper-evident.
CREATE TABLE IF NOT EXISTS gang_members (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  name TEXT NOT NULL,
  relation TEXT,
  gender TEXT,
  phone TEXT,
  wage_rate REAL,
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gang_members_worker ON gang_members(worker_id);
CREATE TABLE IF NOT EXISTS entry_members (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entry_id INTEGER NOT NULL,
  member_id INTEGER NOT NULL,
  hours REAL,
  amount_paid REAL NOT NULL DEFAULT 0,
  amount_pending REAL NOT NULL DEFAULT 0,
  share_of_amount REAL
);
CREATE INDEX IF NOT EXISTS idx_entry_members_entry ON entry_members(entry_id);
CREATE INDEX IF NOT EXISTS idx_entry_members_member ON entry_members(member_id);
