ALTER TABLE documents ADD COLUMN IF NOT EXISTS is_ielts boolean;
CREATE UNIQUE INDEX IF NOT EXISTS documents_one_ielts_per_application
    ON documents (application_id) WHERE is_ielts IS TRUE;
