import json
import os
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import psycopg
from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError, model_validator


class AIClassification(BaseModel):
    document_type: Literal[
        "Transcript", "Degree certificate", "Language certificate", "Other", "Unknown"
    ]
    page: int | None = Field(ge=1)
    quote: str | None
    model_name: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)

    @model_validator(mode="after")
    def check_evidence(self):
        if self.document_type == "Unknown":
            if self.page is not None or self.quote is not None:
                raise ValueError("Unknown classifications must have empty evidence.")
        elif self.page is None or not self.quote or not self.quote.strip():
            raise ValueError("A detected type requires a page and a quote.")
        return self


class ReviewerClassification(AIClassification):
    document_id: int
    submitted_type: str
    category_mismatch: bool | None


def call_classifier(pages: list[dict]) -> AIClassification:
    base = os.getenv("AI_SERVICE_URL", "http://ai-service:8081").rstrip("/")
    request = Request(
        f"{base}/classify",
        data=json.dumps({"pages": pages}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=200) as response:
            result = AIClassification.model_validate_json(response.read())
    except HTTPError as error:
        status = error.code if error.code in (503, 504) else 502
        raise HTTPException(status, "The AI service could not classify the document.") from None
    except TimeoutError:
        raise HTTPException(504, "Document classification timed out.") from None
    except URLError:
        raise HTTPException(503, "The AI service is unavailable.") from None
    except ValidationError:
        raise HTTPException(502, "The AI service returned invalid classification data.") from None

    if result.page is not None:
        source = next((p for p in pages if p["page"] == result.page), None)
        if source is None or result.quote not in (source.get("text") or ""):
            raise HTTPException(502, "The classification quote does not match the cited page.")
    return result


def read_saved(db, document_id: int, reviewer_id: int):
    row = db.execute(
        """
        SELECT d.document_type, c.detected_type, c.evidence_page,
               c.evidence_quote, c.model_name, c.prompt_version
        FROM documents d
        LEFT JOIN document_classifications c ON c.document_id = d.id
        WHERE d.id = %s AND d.applicant_id <> %s
        """,
        (document_id, reviewer_id),
    ).fetchone()

    if row is None:
        raise HTTPException(404, "Document not found.")
    submitted, detected, page, quote, model, version = row
    if detected is None:
        return None

    return ReviewerClassification(
        document_id=document_id,
        submitted_type=submitted,
        document_type=detected,
        category_mismatch=None if detected == "Unknown" else detected != submitted,
        page=page,
        quote=quote,
        model_name=model,
        prompt_version=version,
    )


def classify_review_document(document_id: int, reviewer_id: int) -> ReviewerClassification:
    try:
        with psycopg.connect(connect_timeout=3) as db:
            saved = read_saved(db, document_id, reviewer_id)
            if saved is not None:
                return saved

            extraction = db.execute(
                """
                SELECT e.pages FROM document_extractions e
                JOIN documents d ON d.id = e.document_id
                WHERE d.id = %s AND d.applicant_id <> %s
                """,
                (document_id, reviewer_id),
            ).fetchone()

        if extraction is None:
            raise HTTPException(409, "Run document extraction before classification.")

        result = call_classifier(extraction[0])

        with psycopg.connect(connect_timeout=3) as db:
            db.execute(
                """
                INSERT INTO document_classifications
                    (document_id, detected_type, evidence_page, evidence_quote,
                     model_name, prompt_version)
                SELECT d.id, %s, %s, %s, %s, %s
                FROM documents d
                WHERE d.id = %s AND d.applicant_id <> %s
                ON CONFLICT (document_id) DO NOTHING
                """,
                (result.document_type, result.page, result.quote, result.model_name,
                 result.prompt_version, document_id, reviewer_id),
            )
            saved = read_saved(db, document_id, reviewer_id)
            if saved is None:
                raise HTTPException(409, "Classification could not be saved. Please retry.")
            return saved

    except psycopg.OperationalError:
        raise HTTPException(503, "The application database is unavailable.") from None