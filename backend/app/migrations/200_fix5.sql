-- 200_fix5: hearing reminders already sent (once each), and the family-access cooling-off start time.
CREATE TABLE IF NOT EXISTS hearing_reminders (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  case_id INTEGER NOT NULL,
  hearing_date TEXT NOT NULL,
  kind TEXT NOT NULL,
  sent_at TEXT NOT NULL,
  UNIQUE (worker_id, case_id, hearing_date, kind)
);
CREATE INDEX IF NOT EXISTS idx_hearing_reminders_worker ON hearing_reminders (worker_id);

-- a family access code is not usable before active_from (NULL = usable at once, as before)
ALTER TABLE access_codes ADD COLUMN active_from TEXT;
