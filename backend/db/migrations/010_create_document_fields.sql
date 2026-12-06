BEGIN;

CREATE TABLE document_fields (
    document_id bigint PRIMARY KEY
        REFERENCES document_extractions(document_id) ON DELETE CASCADE,

    fields jsonb NOT NULL
        CHECK (jsonb_typeof(fields) = 'object'),

    model_name text NOT NULL,
    prompt_version text NOT NULL,
    extracted_at timestamptz NOT NULL DEFAULT now()
);

COMMIT;