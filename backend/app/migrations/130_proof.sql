-- 130_proof: "Who is my contractor?" identity fields on an engagement (proof of employer).
-- Plain mutable bookkeeping next to contractor_phone / principal_employer; the hash chain does not cover them.
ALTER TABLE engagements ADD COLUMN contractor_upi_name TEXT;
ALTER TABLE engagements ADD COLUMN contractor_upi_id TEXT;
ALTER TABLE engagements ADD COLUMN contractor_firm TEXT;
ALTER TABLE engagements ADD COLUMN contractor_licence_no TEXT;
ALTER TABLE engagements ADD COLUMN site_rera_no TEXT;
ALTER TABLE engagements ADD COLUMN principal_employer_address TEXT;
