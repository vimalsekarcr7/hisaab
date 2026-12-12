-- 250_sandbox: "Try it yourself" sandbox copies of the demo diary. A sandbox worker is an ordinary
-- worker row flagged is_sandbox=1; it is deleted (with every row keyed to it) 24 h after created_at.
ALTER TABLE workers ADD COLUMN is_sandbox INTEGER NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS idx_workers_sandbox ON workers(is_sandbox, created_at)
