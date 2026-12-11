-- 002_foundation: extension columns on entries. NOT covered by the ledger hash
-- (HASHED_FIELDS in ledger.py is unchanged); see docs/dev/FEATURE_CONTRACT.md.
ALTER TABLE entries ADD COLUMN entry_type TEXT NOT NULL DEFAULT 'work';
ALTER TABLE entries ADD COLUMN engagement_id INTEGER;
ALTER TABLE entries ADD COLUMN audio_id INTEGER;
ALTER TABLE entries ADD COLUMN meta TEXT;
