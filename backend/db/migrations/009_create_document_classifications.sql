BEGIN;

CREATE TABLE document_classifications (
    document_id bigint PRIMARY KEY
        REFERENCES document_extractions(document_id) ON DELETE CASCADE,

    detected_type text NOT NULL
        CHECK (detected_type IN (
            'Transcript', 'Degree certificate', 'Language certificate',
            'Other', 'Unknown'
        )),

    evidence_page integer,
    evidence_quote text,
    model_name text NOT NULL,
    prompt_version text NOT NULL,
    classified_at timestamptz NOT NULL DEFAULT now(),

    CHECK (
        (detected_type = 'Unknown'
            AND evidence_page IS NULL
            AND evidence_quote IS NULL)
        OR
        (detected_type <> 'Unknown'
            AND evidence_page IS NOT NULL
            AND evidence_page >= 1
            AND evidence_quote IS NOT NULL
            AND btrim(evidence_quote) <> '')
    )
);

COMMIT;