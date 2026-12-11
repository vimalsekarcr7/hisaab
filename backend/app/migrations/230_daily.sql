-- 230_daily: site check-in (proof of presence), ration card checklist, translation reports.
CREATE TABLE IF NOT EXISTS daily_prefs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL UNIQUE,
  checkin_on INTEGER NOT NULL DEFAULT 1,
  intro_seen INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);

-- one row per worker x engagement x day; entry_id is the hash-chained 'note' entry carrying the same facts in meta
CREATE TABLE IF NOT EXISTS checkins (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  engagement_id INTEGER NOT NULL,
  day TEXT NOT NULL,
  at TEXT NOT NULL,
  entry_id INTEGER,
  location TEXT NOT NULL,
  lat REAL,
  lng REAL,
  accuracy_m REAL,
  UNIQUE (worker_id, engagement_id, day)
);
CREATE INDEX IF NOT EXISTS idx_checkins_worker ON checkins (worker_id, day);

CREATE TABLE IF NOT EXISTS ration_checklist (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  item TEXT NOT NULL,
  done INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL,
  UNIQUE (worker_id, item)
);

CREATE TABLE IF NOT EXISTS translation_reports (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  reporter_kind TEXT NOT NULL,
  reporter_id INTEGER,
  worker_id INTEGER,
  lang TEXT NOT NULL,
  screen TEXT,
  str_key TEXT,
  shown_text TEXT,
  correction TEXT,
  source TEXT NOT NULL DEFAULT 'settings',
  status TEXT NOT NULL DEFAULT 'new',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_trreports_lang ON translation_reports (lang, str_key);
CREATE INDEX IF NOT EXISTS idx_trreports_reporter ON translation_reports (reporter_kind, reporter_id, created_at);
