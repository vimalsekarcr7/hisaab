-- 100_whatsapp: WhatsApp channel (Meta Cloud API). Nothing here stores wage content.
-- wa_messages: idempotency log of inbound message ids (no message bodies are kept).
CREATE TABLE IF NOT EXISTS wa_messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  wa_message_id TEXT NOT NULL UNIQUE,
  wa_id TEXT,
  kind TEXT,
  received_at TEXT NOT NULL
);
-- wa_links: which WhatsApp number speaks for which worker (one number may serve several workers).
CREATE TABLE IF NOT EXISTS wa_links (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  wa_id TEXT NOT NULL,
  worker_id INTEGER NOT NULL,
  language TEXT NOT NULL DEFAULT 'hi-IN',
  linked_at TEXT NOT NULL,
  last_inbound_at TEXT,
  active INTEGER NOT NULL DEFAULT 1,
  UNIQUE (wa_id, worker_id)
);
CREATE INDEX IF NOT EXISTS idx_wa_links_wa ON wa_links(wa_id, active);
-- wa_sessions: per-number conversation state (onboarding step, who is speaking, pending photo).
CREATE TABLE IF NOT EXISTS wa_sessions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  wa_id TEXT NOT NULL UNIQUE,
  state TEXT NOT NULL DEFAULT '{}',
  agent_session_id TEXT,
  updated_at TEXT NOT NULL
);
-- wa_link_codes: one-time 6-digit codes shown in the app (Link WhatsApp); only a hash is kept.
CREATE TABLE IF NOT EXISTS wa_link_codes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  code_hash TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  used_at TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_wa_link_codes_hash ON wa_link_codes(code_hash);
-- wa_reminders: at most one overdue-wage reminder per worker per day.
CREATE TABLE IF NOT EXISTS wa_reminders (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  wa_id TEXT NOT NULL,
  day TEXT NOT NULL,
  mode TEXT,
  sent_at TEXT NOT NULL,
  UNIQUE (worker_id, day)
);
-- wa_meta: last webhook time and last error for the status endpoint.
CREATE TABLE IF NOT EXISTS wa_meta (
  k TEXT PRIMARY KEY,
  v TEXT,
  updated_at TEXT
);
