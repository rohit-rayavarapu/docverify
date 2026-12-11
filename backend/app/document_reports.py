import json
import os
from datetime import datetime
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import psycopg
from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from .classification import classify_review_document
from .document_fields import get_or_extract_fields


class VerificationReport(BaseModel):
    overall_status: Literal["Verified", "Needs Review", "Rejected"]
    confidence_score: int = Field(ge=0, le=100)
    supported_checks: int = Field(ge=0)
    applicable_checks: int = Field(ge=0)
    summary: str
    checks: list[dict]


class SavedVerificationReport(BaseModel):
    document_id: int
    report: VerificationReport
    model_name: str
    prompt_version: str
    generated_at: datetime


def report_with_language_score(db, document_id, report):
    checks = [
        check for check in report.checks
        if check.get("check") == "english_language_requirement"
    ]
    if not checks:
        return report

    row = db.execute(
        """
        SELECT f.fields->'language_score', e.pages
        FROM document_fields f
        JOIN document_extractions e ON e.document_id = f.document_id
        WHERE f.document_id = %s
        """,
        (document_id,),
    ).fetchone()
    if not row or not isinstance(row[0], dict):
        return report

    evidence, pages = row
    value = evidence.get("value")
    page = evidence.get("page")
    quote = evidence.get("quote")
    if not isinstance(value, str) or not value.strip() or not isinstance(page, int):
        return report
    if not isinstance(quote, str) or not quote.strip() or not isinstance(pages, list):
        return report
    if not any(
        p.get("page") == page and quote in (p.get("text") or "")
        for p in pages if isinstance(p, dict)
    ):
        return report

    # language_score can also come from a different exam.
    # Label it IELTS only when the cited page identifies IELTS.
    is_ielts = any(
        p.get("page") == page and "ielts" in (p.get("text") or "").lower()
        for p in pages if isinstance(p, dict)
    )
    label = "IELTS overall band" if is_ielts else "Reported language score"
    for check in checks:
        decision = check.get("explanation") or ""
        check["explanation"] = (
            f"{label}: {value} (page {page}). "
            f"{decision} Source text: {quote}"
        )
    return report


def read_saved_report(db, document_id: int, reviewer_id: int) -> SavedVerificationReport | None:
    row = db.execute(
        """
        SELECT r.report, r.model_name, r.prompt_version, r.generated_at
        FROM documents d
        LEFT JOIN document_verification_reports r ON r.document_id = d.id
        WHERE d.id = %s AND d.applicant_id <> %s
        """,
        (document_id, reviewer_id),
    ).fetchone()

    if row is None:
        raise HTTPException(404, "Document not found.")
    if row[0] is None:
        return None

    return SavedVerificationReport(
        document_id=document_id,
        report=report_with_language_score(db, document_id, VerificationReport.model_validate(row[0])),
        model_name=row[1],
        prompt_version=row[2],
        generated_at=row[3],
    )


def get_saved_report(document_id: int, reviewer_id: int) -> SavedVerificationReport | None:
    try:
        with psycopg.connect(connect_timeout=3) as db:
            return read_saved_report(db, document_id, reviewer_id)
    except psycopg.OperationalError:
        raise HTTPException(503, "The application database is unavailable.") from None


def request_verification_report(payload: dict) -> tuple[VerificationReport, str, str]:
    base = os.getenv("AI_SERVICE_URL", "http://ai-service:8081").rstrip("/")
    request = Request(
        f"{base}/verification-report",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=300) as response:
            report = VerificationReport.model_validate(json.load(response))
            model_name = response.headers.get("X-Model-Name", "").strip()
            prompt_version = response.headers.get("X-Prompt-Version", "").strip()
    except HTTPError as error:
        status = error.code if error.code in (503, 504) else 502
        raise HTTPException(status, "The AI service could not generate the report.") from None
    except TimeoutError:
        raise HTTPException(504, "Report generation timed out.") from None
    except URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise HTTPException(504, "Report generation timed out.") from None
        raise HTTPException(503, "The AI service is unavailable.") from None
    except ValueError:
        raise HTTPException(502, "The AI service returned an invalid report.") from None

    if not model_name or not prompt_version:
        raise HTTPException(502, "The AI service returned incomplete report metadata.")
    return report, model_name, prompt_version


def read_report_input(db, document_id: int, reviewer_id: int) -> dict:
    row = db.execute(
        """
        SELECT d.document_type, c.detected_type, c.evidence_page,
               c.evidence_quote, e.pages, f.fields, a.english_required
        FROM documents d
        JOIN applications a ON a.id = d.application_id
        JOIN document_classifications c ON c.document_id = d.id
        JOIN document_extractions e ON e.document_id = d.id
        JOIN document_fields f ON f.document_id = d.id
        WHERE d.id = %s AND d.applicant_id <> %s
        FOR SHARE OF d, c, e, f, a
        """,
        (document_id, reviewer_id),
    ).fetchone()

    if row is None:
        raise HTTPException(409, "Document evidence is incomplete. Please retry.")

    submitted, detected, page, quote, pages, fields, english_required = row
    return {
        "submitted_type": submitted,
        "detected_type": detected,
        "classification_citation": {"page": page, "quote": quote} if page and quote else None,
        "pages": pages,
        "fields": fields,
        "english_required": english_required,
    }


def get_or_generate_report(document_id: int, reviewer_id: int) -> SavedVerificationReport:
    try:
        with psycopg.connect(connect_timeout=3) as db:
            saved = read_saved_report(db, document_id, reviewer_id)
            if saved is not None:
                return saved

            prepared = db.execute(
                """
                SELECT e.document_id IS NOT NULL,
                       c.document_id IS NOT NULL,
                       f.document_id IS NOT NULL
                FROM documents d
                LEFT JOIN document_extractions e ON e.document_id = d.id
                LEFT JOIN document_classifications c ON c.document_id = d.id
                LEFT JOIN document_fields f ON f.document_id = d.id
                WHERE d.id = %s AND d.applicant_id <> %s
                """,
                (document_id, reviewer_id),
            ).fetchone()

        if prepared is None:
            raise HTTPException(404, "Document not found.")

        has_extraction, has_classification, has_fields = prepared
        if not has_extraction:
            # The reviewer module also imports this report module at startup.
            # Resolve its existing extraction helper only after startup.
            from .reviewer import extract_review_document

            extract_review_document(document_id, reviewer_id)
        if not has_classification:
            classify_review_document(document_id, reviewer_id)
        if not has_fields:
            get_or_extract_fields(document_id, reviewer_id)

        with psycopg.connect(connect_timeout=3) as db:
            payload = read_report_input(db, document_id, reviewer_id)

        report, model_name, prompt_version = request_verification_report(payload)

        with psycopg.connect(connect_timeout=3) as db:
            saved = read_saved_report(db, document_id, reviewer_id)
            if saved is not None:
                return saved
            if read_report_input(db, document_id, reviewer_id) != payload:
                raise HTTPException(409, "Document evidence changed. Generate the report again.")

            db.execute(
                """
                INSERT INTO document_verification_reports
                    (document_id, report, model_name, prompt_version)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (document_id) DO NOTHING
                """,
                (document_id, Jsonb(report.model_dump()), model_name, prompt_version),
            )
            saved = read_saved_report(db, document_id, reviewer_id)
            if saved is None:
                raise HTTPException(409, "The report could not be saved. Please retry.")
            return saved
    except psycopg.OperationalError:
        raise HTTPException(503, "The application database is unavailable.") from None
