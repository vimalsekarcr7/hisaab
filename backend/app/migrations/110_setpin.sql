-- 110_setpin: one-time "set your PIN" links sent over WhatsApp. Only a hash of the link's nonce is kept;
-- a link works once (used_at) and for 10 minutes. The PIN itself never travels over WhatsApp.
CREATE TABLE IF NOT EXISTS wa_setpin_links (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  worker_id INTEGER NOT NULL,
  nonce_hash TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  used_at TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_wa_setpin_nonce ON wa_setpin_links(nonce_hash)
