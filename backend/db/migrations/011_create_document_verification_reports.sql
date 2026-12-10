CREATE TABLE IF NOT EXISTS public.document_verification_reports (
    document_id BIGINT PRIMARY KEY
        REFERENCES public.documents(id) ON DELETE CASCADE,
    report JSONB NOT NULL,
    model_name TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    generated_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    CHECK (jsonb_typeof(report) = 'object'),
    CHECK (
        report ? 'overall_status'
        AND jsonb_typeof(report -> 'overall_status') = 'string'
        AND report ->> 'overall_status' IN ('Verified', 'Needs Review', 'Rejected')
    ),
    CHECK (
        report ? 'confidence_score'
        AND jsonb_typeof(report -> 'confidence_score') = 'number'
        AND (report ->> 'confidence_score')::numeric BETWEEN 0 AND 100
    ),
    CHECK (report ? 'checks' AND jsonb_typeof(report -> 'checks') = 'array'),
    CHECK (report ? 'summary' AND jsonb_typeof(report -> 'summary') = 'string')
);