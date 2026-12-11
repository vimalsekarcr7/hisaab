-- 120_hardening: Sarvam usage metering, DB-backed rate limits (multi-instance safe) and the
-- credit/outage circuit breaker. No personal data: IPs are stored only as a salted hash prefix.
-- sarvam_usage.worker_id is 0 when no worker is known (public endpoints, WhatsApp onboarding).
CREATE TABLE IF NOT EXISTS sarvam_usage (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  day TEXT NOT NULL,
  kind TEXT NOT NULL,
  worker_id INTEGER NOT NULL DEFAULT 0,
  calls INTEGER NOT NULL DEFAULT 0,
  units INTEGER NOT NULL DEFAULT 0,
  UNIQUE (day, kind, worker_id)
);
CREATE TABLE IF NOT EXISTS rate_limits (
  bucket TEXT NOT NULL,
  window_start INTEGER NOT NULL,
  count INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (bucket, window_start)
);
CREATE TABLE IF NOT EXISTS sarvam_state (
  key TEXT PRIMARY KEY,
  reason TEXT,
  until_ts INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT
)
