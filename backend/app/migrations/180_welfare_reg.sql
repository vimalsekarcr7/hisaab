-- 180_welfare_reg: the worker's own record of government welfare registrations (e-Shram, state
-- construction welfare board / BOCW) and which reminders were already sent.
CREATE TABLE IF NOT EXISTS welfare_regs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  scheme TEXT NOT NULL,
  registered INTEGER NOT NULL DEFAULT 0,
  reg_number TEXT,
  state TEXT,
  registered_on TEXT,
  expires_on TEXT,
  updated_at TEXT NOT NULL,
  UNIQUE (worker_id, scheme)
);
CREATE INDEX IF NOT EXISTS idx_welfare_regs_worker ON welfare_regs (worker_id);

CREATE TABLE IF NOT EXISTS wreg_reminders (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  kind TEXT NOT NULL,
  rkey TEXT NOT NULL,
  sent_at TEXT NOT NULL,
  UNIQUE (worker_id, kind, rkey)
);
