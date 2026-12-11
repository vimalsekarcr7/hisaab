-- 060_platform: offline sync idempotency. The phone generates client_id (UUID) when it queues an
-- entry; the server refuses a second entry with the same id (HTTP 409), so a retry never doubles.
-- Nullable: older entries and server-side saves have no client_id (NULLs never collide).
ALTER TABLE entries ADD COLUMN client_id TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS idx_entries_client_id ON entries(client_id);
