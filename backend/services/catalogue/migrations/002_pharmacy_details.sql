ALTER TABLE {schema}.products
    ADD COLUMN IF NOT EXISTS manufacturer varchar(160),
    ADD COLUMN IF NOT EXISTS composition varchar(500),
    ADD COLUMN IF NOT EXISTS strength varchar(100),
    ADD COLUMN IF NOT EXISTS dosage_form varchar(100),
    ADD COLUMN IF NOT EXISTS pack_size varchar(100),
    ADD COLUMN IF NOT EXISTS prescription_required boolean NOT NULL DEFAULT false;
